"""Flusso della richiesta: creazione, invito pronto, presa in carico, ritiro del codice, chiusura.

Ogni passaggio di stato è un ``UPDATE … WHERE stato = <atteso>`` dentro una transazione con la riga bloccata:
su SQL Server basta il blocco, su SQLite (test) decide la condizione. Chi arriva secondo non passa.
"""
from __future__ import annotations

import logging
import re
import secrets
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from . import segreti
from .models import RichiestaAssistenza

logger = logging.getLogger(__name__)
Stato = RichiestaAssistenza.Stato

DURATA_TOKEN = timedelta(minutes=5)
DURATA_INVITO = timedelta(hours=1)
DURATA_COLLEGAMENTO = timedelta(hours=8)
RITARDO_SCRIPT = timedelta(seconds=60)
ESITO_VISIBILE = timedelta(minutes=15)
CHIAVE_SESSIONE = "assistenza_remota"

_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
_CODICE = re.compile(r"[A-Za-z0-9]{12}\Z")
_NOME_FILE = re.compile(r"cn-[0-9a-f]{32}\.msrcincident\Z")
_NOME_PC = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\Z")
_UTENTE = re.compile(r"[\w.@\\' -]{1,120}\Z")

DOPPIA = "Su questo PC c'è già una richiesta aperta."


class RichiestaNonValida(Exception):
    """Token errato, usato o scaduto, oppure dati fuori formato: verso l'esterno è sempre lo stesso errore."""


class PcGiaInUso(Exception):
    """Sul PC c'è già una richiesta aperta."""


class NonDisponibile(Exception):
    """Un altro tecnico è arrivato prima o la richiesta non è più da prendere. Il testo si può mostrare."""


def nome_file_valido(nome: str) -> bool:
    return bool(_NOME_FILE.match(nome or ""))


def _nome(user) -> str:
    from core.impersonation import display_name_for_user
    from core.legacy_utils import get_legacy_user

    return display_name_for_user(django_user=user, legacy_user=get_legacy_user(user))[:200]


# ── scadenze e fine ───────────────────────────────────────────────────────────

def _fine(stato: str, motivo: str = "") -> dict:
    """Campi di ogni richiesta che finisce: nessun segreto e nessuna chiave di unicità restano."""
    return {
        "stato": stato, "motivo": motivo[:200], "chiusa_il": timezone.now(), "codice_cifrato": "",
        "token_client_hash": "", "token_tecnico_hash": "", "chiave_richiedente": None, "chiave_pc": None,
    }


def scadi_passate(qs=None) -> int:
    """Applica le scadenze. Non dipende dal job: la chiama anche ogni lettura che decide qualcosa."""
    qs = RichiestaAssistenza.objects.all() if qs is None else qs
    ora = timezone.now()
    quante = qs.filter(stato=Stato.IN_ATTESA_CLIENT, scade_il__lte=ora).update(
        **_fine(Stato.SCADUTA, "Il PC non ha completato l'invito."))
    quante += qs.filter(stato=Stato.PRONTA, scade_il__lte=ora).update(
        **_fine(Stato.SCADUTA, "Nessun tecnico si è collegato in tempo."))
    # Presa in carico: l'invito scade dopo un'ora, il collegamento può continuare.
    qs.filter(stato=Stato.PRESA_IN_CARICO, scade_il__lte=ora).exclude(codice_cifrato="").update(
        codice_cifrato="", token_tecnico_hash="")
    quante += qs.filter(stato=Stato.PRESA_IN_CARICO, presa_in_carico_il__lte=ora - DURATA_COLLEGAMENTO).update(
        **_fine(Stato.SCADUTA, "Chiusa in automatico."))
    return quante


# ── richiedente ───────────────────────────────────────────────────────────────

def _miei(request) -> Q | None:
    """Le richieste di chi guarda: l'utente collegato e la sessione del browser."""
    filtro = None
    if request.user.is_authenticated:
        filtro = Q(richiedente=request.user)
    segno = request.session.get(CHIAVE_SESSIONE)
    if segno:
        della_sessione = Q(sessione_hash=segreti.impronta(segno))
        # Da collegati la sessione vale solo per le richieste senza login: niente richieste di un altro utente.
        if filtro is not None:
            della_sessione &= Q(richiedente__isnull=True)
        filtro = della_sessione if filtro is None else filtro | della_sessione
    return filtro


def richiesta_corrente(request) -> RichiestaAssistenza | None:
    """La richiesta aperta di chi guarda o, se appena finita, l'ultima."""
    filtro = _miei(request)
    if filtro is None:
        return None
    mie = RichiestaAssistenza.objects.filter(filtro)
    scadi_passate(mie)
    aperta = mie.filter(stato__in=RichiestaAssistenza.STATI_APERTI).order_by("-creata_il").first()
    return aperta or mie.filter(chiusa_il__gte=timezone.now() - ESITO_VISIBILE).order_by("-creata_il").first()


def crea(request, *, ip: str | None) -> tuple[RichiestaAssistenza, str]:
    """(richiesta, token). Token vuoto se ce n'era già una aperta: si mostra quella."""
    attuale = richiesta_corrente(request)
    if attuale is not None and attuale.aperta:
        return attuale, ""
    utente = request.user if request.user.is_authenticated else None
    segno = request.session.get(CHIAVE_SESSIONE)
    if not segno:
        segno = request.session[CHIAVE_SESSIONE] = secrets.token_urlsafe(32)
    sessione_hash = segreti.impronta(segno)
    chiave = f"u:{utente.pk}" if utente else f"s:{sessione_hash}"
    token, token_hash = segreti.nuovo_token()
    scade = timezone.now() + DURATA_TOKEN
    try:
        with transaction.atomic():
            richiesta = RichiestaAssistenza.objects.create(
                richiedente=utente, richiedente_nome=_nome(utente) if utente else "", ip=ip,
                sessione_hash=sessione_hash, chiave_richiedente=chiave,
                token_client_hash=token_hash, token_client_scade_il=scade, scade_il=scade,
            )
    except IntegrityError:  # due clic insieme: ha vinto l'altro
        return RichiestaAssistenza.objects.get(chiave_richiedente=chiave), ""
    return richiesta, token


def annulla(richiesta: RichiestaAssistenza) -> bool:
    """Annullata dal richiedente, solo finché nessun tecnico l'ha presa."""
    return bool(RichiestaAssistenza.objects.filter(
        pk=richiesta.pk, stato__in=(Stato.IN_ATTESA_CLIENT, Stato.PRONTA),
    ).update(**_fine(Stato.ANNULLATA, "Annullata da chi l'ha aperta.")))


# ── script del dipendente ─────────────────────────────────────────────────────

def completa_invito(*, token: str, codice: str, nome_pc: str, nome_file: str, utente: str) -> RichiestaAssistenza:
    """Lo script ha creato l'invito: la richiesta diventa «pronta» e partono gli avvisi."""
    formati = {
        "token": _TOKEN.match(token or ""), "codice": _CODICE.match(codice or ""),
        "nome file": nome_file_valido(nome_file), "nome PC": _NOME_PC.match(nome_pc or ""),
        "utente": _UTENTE.match(utente or ""),
    }
    sbagliati = [campo for campo, valido in formati.items() if not valido]
    if sbagliati:
        raise RichiestaNonValida("formato non valido: " + ", ".join(sbagliati))
    cifrato = segreti.cifra_codice(codice)
    ora = timezone.now()
    pc = nome_pc.upper()
    impronta = segreti.impronta(token)
    trovata = RichiestaAssistenza.objects.filter(token_client_hash=impronta).only("pk").first()
    if trovata is None:
        raise RichiestaNonValida
    scadi_passate(RichiestaAssistenza.objects.filter(Q(chiave_pc=pc) | Q(pk=trovata.pk)))
    try:
        with transaction.atomic():
            valide = RichiestaAssistenza.objects.filter(
                pk=trovata.pk, token_client_hash=impronta, stato=Stato.IN_ATTESA_CLIENT, token_client_scade_il__gt=ora)
            richiesta = valide.select_for_update().first()
            if richiesta is None:
                raise RichiestaNonValida
            if richiesta.verificata:
                # Il nome del PC è dichiarato: una richiesta senza login non deve bloccare chi si è identificato.
                RichiestaAssistenza.objects.filter(
                    chiave_pc=pc, richiedente__isnull=True, stato=Stato.PRONTA,
                ).update(**_fine(Stato.ANNULLATA, "Sostituita da una richiesta fatta dopo il login."))
            passata = valide.update(
                stato=Stato.PRONTA, pronta_il=ora, scade_il=ora + DURATA_INVITO, token_client_hash="",
                codice_cifrato=cifrato, nome_pc=pc, chiave_pc=pc, nome_file=nome_file, utente_windows=utente)
            if not passata:
                raise RichiestaNonValida
            transaction.on_commit(lambda: _avvisa(richiesta.pk))
    except IntegrityError:
        # ``nome_file`` si conserva: se lo script non riesce a toglierlo lo toglie la pulizia.
        RichiestaAssistenza.objects.filter(pk=trovata.pk, stato=Stato.IN_ATTESA_CLIENT).update(
            nome_file=nome_file, **_fine(Stato.ANNULLATA, DOPPIA))
        raise PcGiaInUso from None
    richiesta.refresh_from_db()
    return richiesta


def _avvisa(pk: int) -> None:
    from .avvisi import avvisa_pronta

    try:
        avvisa_pronta(pk)
    except Exception:
        logger.exception("Assistenza remota n. %s: avvisi non partiti", pk)


# ── tecnico ───────────────────────────────────────────────────────────────────

def prendi_in_carico(pk: int, tecnico) -> tuple[RichiestaAssistenza, str]:
    """Assegna la richiesta al tecnico e gli dà un token monouso per lo script.

    Se è già sua e il codice non è stato ancora ritirato (es. finestra del browser chiusa) il token si rifà.
    """
    scadi_passate(RichiestaAssistenza.objects.filter(pk=pk))
    token, token_hash = segreti.nuovo_token()
    ora = timezone.now()
    nuovi = {"token_tecnico_hash": token_hash, "token_tecnico_scade_il": ora + DURATA_TOKEN}
    with transaction.atomic():
        righe = RichiestaAssistenza.objects.filter(pk=pk)
        richiesta = righe.select_for_update().first()
        if richiesta is None:
            raise NonDisponibile("La richiesta non esiste più.")
        presa = righe.filter(stato=Stato.PRONTA).update(
            stato=Stato.PRESA_IN_CARICO, operatore=tecnico, operatore_nome=_nome(tecnico), presa_in_carico_il=ora,
            **nuovi)
        if not presa:
            presa = righe.filter(stato=Stato.PRESA_IN_CARICO, operatore=tecnico).exclude(
                codice_cifrato="").update(**nuovi)
        richiesta.refresh_from_db()
        if not presa:
            if richiesta.stato != Stato.PRESA_IN_CARICO:
                raise NonDisponibile(f"La richiesta non è più disponibile: {richiesta.get_stato_display().lower()}.")
            if richiesta.operatore_id == tecnico.pk:
                raise NonDisponibile("Il codice è già stato usato o è scaduto: serve una nuova richiesta dal PC.")
            raise NonDisponibile(f"Già presa in carico da {richiesta.operatore_nome or 'un altro tecnico'}.")
    return richiesta, token


def ritira_codice(token: str) -> tuple[RichiestaAssistenza, str]:
    """(richiesta, codice in chiaro) una volta sola: codice e token spariscono nella stessa transazione."""
    if not _TOKEN.match(token or ""):
        raise RichiestaNonValida
    ora = timezone.now()
    with transaction.atomic():
        valide = RichiestaAssistenza.objects.filter(
            token_tecnico_hash=segreti.impronta(token), token_tecnico_scade_il__gt=ora,
            stato=Stato.PRESA_IN_CARICO, scade_il__gt=ora,
        ).exclude(codice_cifrato="")
        richiesta = valide.select_for_update().first()
        if richiesta is None:
            raise RichiestaNonValida
        codice = segreti.decifra_codice(richiesta.codice_cifrato)
        if not valide.update(codice_cifrato="", token_tecnico_hash="", collegata_il=ora):
            raise RichiestaNonValida
    # L'invito serve allo script per aprire il collegamento: il file si toglie alla chiusura o alla scadenza.
    return richiesta, codice


def chiudi(pk: int, tecnico) -> bool:
    return bool(RichiestaAssistenza.objects.filter(
        pk=pk, stato=Stato.PRESA_IN_CARICO, operatore=tecnico,
    ).update(**_fine(Stato.CHIUSA)))
