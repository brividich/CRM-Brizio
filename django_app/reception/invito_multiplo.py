"""Invito multiplo: più persone invitate insieme, un codice a testa, stesso valore in ``Preregistrazione.gruppo``.

Chi del gruppo entra per primo al chiosco (codice, QR o nome) vede «Sei insieme a…?» con gli altri già
spuntati: alla conferma entrano anche loro, ognuno con il suo cartellino. L'informativa la accetta chi
conferma, per tutti (evento ``INFORMATIVA_PER_CONTO`` sulle loro visite). Chi non viene spuntato tiene il
suo codice. All'uscita, con il cartellino di uno escono anche gli altri ancora dentro (spuntati di base).

Diverso dai gruppi da Excel (``reception.gruppi``): lì i partecipanti non hanno codice né cartellino ed
entrano sempre con il capogruppo.
"""
from __future__ import annotations

import logging
import secrets

from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Preregistrazione, Visita

log = logging.getLogger(__name__)

MAX_PERSONE = 20
CHIAVE_SALE = "reception.invito_multiplo"
CHIAVE_SECONDI = 600
# L'avviso al referente aspetta al massimo questi secondi chi del gruppo sta ancora per essere confermato,
# così riceve una mail sola con tutti i nomi.
ATTESA_AVVISO_SECONDI = 120
CREATA_DA = "INVITO_GRUPPO"


def nuovo_gruppo() -> str:
    return secrets.token_hex(6)


def crea_inviti(persone: list[dict], **comuni) -> list[Preregistrazione]:
    """Un invito per persona (``nome``, ``email``, ``azienda``) con giorno, referente, motivo e scadenza comuni.

    La sala (e l'evento Outlook) resta sul primo: è una visita sola."""
    from . import servizi

    persone = persone[:MAX_PERSONE]
    gruppo = nuovo_gruppo() if len(persone) > 1 else ""
    inviti = []
    with transaction.atomic():
        for n, p in enumerate(persone):
            pre = servizi.crea_preregistrazione(
                ospite_nome=p["nome"], ospite_email=p["email"], ospite_azienda=p.get("azienda", ""),
                **{**comuni, "sala": comuni.get("sala") if n == 0 else None},
            )
            if gruppo:
                pre.gruppo = gruppo
                pre.save(update_fields=["gruppo"])
            inviti.append(pre)
    return inviti


def persone_dal_post(dati) -> tuple[list[dict], str]:
    """Le persone del modulo (``nome``, ``email``, ``azienda`` ripetuti, la prima è quella in alto) e l'errore
    da mostrare, vuoto se vanno bene."""
    righe = zip(dati.getlist("nome"), dati.getlist("email"), dati.getlist("azienda") or [""] * MAX_PERSONE, strict=False)
    persone = [{"nome": n.strip()[:200], "email": e.strip().lower()[:255], "azienda": a.strip()[:200]} for n, e, a in righe]
    persone = [p for p in persone if p["nome"] or p["email"]][:MAX_PERSONE]
    if not persone or any(not p["nome"] or "@" not in p["email"] for p in persone):
        return persone, "Nome ed email di ogni ospite sono obbligatori."
    if len({p["email"] for p in persone}) < len(persone):
        return persone, "Ogni persona deve avere la sua email: riceve il suo codice."
    return persone, ""


def _validi():
    return Preregistrazione.objects.filter(usata_il__isnull=True, scade_il__gte=timezone.now())


def altri_del_gruppo(pre: Preregistrazione | None):
    """Gli inviti dello stesso gruppo non ancora usati e ancora validi."""
    if pre is None or not pre.gruppo:
        return Preregistrazione.objects.none()
    return _validi().filter(gruppo=pre.gruppo).exclude(pk=pre.pk).order_by("ospite_nome", "pk")


def invito_della_visita(visita: Visita) -> Preregistrazione | None:
    return Preregistrazione.objects.filter(visita=visita).exclude(gruppo="").first()


def invito_del_giorno(ospite) -> Preregistrazione | None:
    """Chi entra dal chiosco con il nome: l'invito multiplo di oggi con la sua email o il suo nome."""
    nome, cognome = ospite.nome.strip(), ospite.cognome.strip()
    chi = Q(ospite_nome__iexact=f"{nome} {cognome}") | Q(ospite_nome__iexact=f"{cognome} {nome}")
    if ospite.email:
        chi |= Q(ospite_email__iexact=ospite.email)
    return _validi().filter(chi, data_visita=timezone.localdate()).exclude(gruppo="").order_by("ora_inizio", "pk").first()


def aggancia(visita: Visita) -> None:
    """Gancio di ``registra_ingresso`` per chi entra senza codice: usa il suo invito multiplo di oggi."""
    pre = invito_del_giorno(visita.ospite)
    if pre is None:
        return
    with transaction.atomic():
        pre = Preregistrazione.objects.select_for_update().get(pk=pre.pk)
        if pre.usata_il:
            return
        pre.usata_il, pre.visita = timezone.now(), visita
        pre.save(update_fields=["usata_il", "visita"])


# ─── Ingresso ─────────────────────────────────────────────────────────────────────────────────


def da_proporre(visita: Visita) -> list[dict]:
    """Per lo schermo «Sei insieme a…?»: solo id, nome e azienda degli altri del gruppo non ancora entrati."""
    return [{"id": p.pk, "nome": p.ospite_nome, "azienda": p.ospite_azienda}
            for p in altri_del_gruppo(invito_della_visita(visita))]


def chiave(visita: Visita) -> str:
    return signing.dumps({"v": visita.pk}, salt=CHIAVE_SALE)


def visita_da_chiave(valore: str) -> Visita | None:
    try:
        pk = int(signing.loads(valore or "", salt=CHIAVE_SALE, max_age=CHIAVE_SECONDI)["v"])
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        return None
    return Visita.objects.select_related("ospite").filter(pk=pk, stato=Visita.DENTRO).first()


def entra_insieme(visita: Visita, ids, *, ip: str = "") -> list[dict]:
    """Registra l'ingresso degli inviti scelti (solo dello stesso gruppo e ancora validi), con un cartellino
    a testa; cartellini finiti = entra senza e passa dalla reception. Ritorna l'esito per lo schermo."""
    from . import servizi

    capo = invito_della_visita(visita)
    scelti = {int(i) for i in ids if str(i).isdigit()}
    # Se l'avviso del primo è già partito, gli altri mandano il loro: il referente deve saperlo comunque.
    avviso_unico = Visita.objects.filter(pk=visita.pk, mail_stato__in=(Visita.MAIL_DA_INVIARE, Visita.MAIL_IN_CORSO)).exists()
    esiti = []
    for pre in altri_del_gruppo(capo).filter(pk__in=scelti):
        with transaction.atomic():
            pre = Preregistrazione.objects.select_for_update().filter(pk=pre.pk, usata_il__isnull=True).first()
            if pre is None:
                continue
            nome, _, cognome = pre.ospite_nome.strip().partition(" ")
            try:
                ospite = servizi.ospite_da_dati(nome=nome, cognome=cognome, email=pre.ospite_email,
                                                azienda=pre.ospite_azienda, ip=ip)
            except servizi.EmailDiAltri:
                ospite = servizi.ospite_da_dati(nome=nome, cognome=cognome, azienda=pre.ospite_azienda, ip=ip)
            comuni = {"referente_nome": pre.referente_nome, "referente_email": pre.referente_email, "motivo": pre.motivo,
                      "tipo": Visita.PREREG, "creata_da": CREATA_DA, "invia_mail": not avviso_unico}
            senza = False
            try:
                nuova = servizi.registra_ingresso(ospite, **comuni)
            except servizi.CartelliniFiniti:
                nuova, senza = servizi.registra_ingresso(ospite, cartellino="", **comuni), True
            except servizi.GiaDentro:
                esiti.append({"nome": pre.ospite_nome, "gia_dentro": True})
                continue
            pre.usata_il, pre.visita = timezone.now(), nuova
            pre.save(update_fields=["usata_il", "visita"])
            servizi._evento(nuova.pk, "INFORMATIVA_PER_CONTO", ip=ip, confermata_da=visita.ospite.nome_completo,
                            visita=visita.pk)
        if pre.ticket_id or pre.ordine_lavoro_id:
            from .interventi import collega_da_invito

            collega_da_invito(pre, nuova)
        esiti.append({"nome": pre.ospite_nome, "cartellino": "" if senza else nuova.cartellino, "senza_cartellino": senza})
    return esiti


def compagni_entrati(visita: Visita) -> list[Visita]:
    """Per l'avviso al referente: chi è entrato con questa visita confermato dal chiosco."""
    capo = invito_della_visita(visita)
    if capo is None:
        return []
    return list(Visita.objects.select_related("ospite").filter(
        pk__in=Preregistrazione.objects.filter(gruppo=capo.gruppo).exclude(pk=capo.pk).values("visita_id"),
        creata_da=CREATA_DA, mail_stato=Visita.MAIL_INVIATA, ingresso__gte=visita.ingresso,
    ).order_by("ingresso", "pk"))


def avviso_da_rimandare(visita: Visita) -> bool:
    """L'avviso del primo aspetta (al massimo ``ATTESA_AVVISO_SECONDI``) che il chiosco confermi gli altri."""
    if not visita.ingresso or (timezone.now() - visita.ingresso).total_seconds() > ATTESA_AVVISO_SECONDI:
        return False
    return altri_del_gruppo(invito_della_visita(visita)).exists()


def segna_insieme(inviti) -> list:
    """Per gli elenchi del pannello: ``p.insieme`` = nomi degli altri del suo invito multiplo,
    ``p.arrivati`` / ``p.totale`` = quanti del gruppo sono già entrati su quanti sono («Arrivati 2 di 4»)."""
    inviti = list(inviti)
    gruppi = {p.gruppo for p in inviti if p.gruppo}
    nomi: dict[str, list[tuple[int, str, bool]]] = {}
    for pk, gruppo, nome, usata in (Preregistrazione.objects.filter(gruppo__in=gruppi)
                                    .values_list("pk", "gruppo", "ospite_nome", "usata_il")):
        nomi.setdefault(gruppo, []).append((pk, nome, usata is not None))
    for p in inviti:
        tutti = nomi.get(p.gruppo, []) if p.gruppo else []
        p.insieme = sorted(n for pk, n, _ in tutti if pk != p.pk)
        p.arrivati, p.totale = sum(1 for *_, entrato in tutti if entrato), len(tutti)
    return inviti


def segna_dentro_insieme(visite) -> list:
    """Per «Dentro adesso»: ``v.insieme`` = le altre visite aperte del suo invito multiplo."""
    visite = list(visite)
    per_visita = dict(Preregistrazione.objects.filter(visita__in=[v.pk for v in visite]).exclude(gruppo="")
                      .values_list("visita_id", "gruppo"))
    for v in visite:
        g = per_visita.get(v.pk)
        v.insieme = [a for a in visite if a.pk != v.pk and g and per_visita.get(a.pk) == g]
    return visite


# ─── Uscita ───────────────────────────────────────────────────────────────────────────────────


def dentro_con(visita: Visita):
    """Le visite ancora aperte degli altri del gruppo."""
    pre = invito_della_visita(visita)
    if pre is None:
        return Visita.objects.none()
    return Visita.objects.select_related("ospite").filter(
        pk__in=Preregistrazione.objects.filter(gruppo=pre.gruppo).exclude(pk=pre.pk).values("visita_id"),
        stato=Visita.DENTRO,
    ).order_by("ingresso", "pk")


def esci_insieme(visita: Visita, ids, *, autore: str = "", ip: str = "") -> list[Visita]:
    """Uscita degli altri scelti (solo dello stesso gruppo e ancora dentro), alla stessa ora."""
    from . import servizi

    scelti = {int(i) for i in ids if str(i).isdigit()}
    usciti = []
    for altra in dentro_con(visita).filter(pk__in=scelti):
        try:
            usciti.append(servizi.registra_uscita(altra.pk, quando=visita.uscita or timezone.now(), autore=autore,
                                                  ip=ip, origine=CREATA_DA))
        except servizi.OperazioneNonValida:
            continue
    return usciti
