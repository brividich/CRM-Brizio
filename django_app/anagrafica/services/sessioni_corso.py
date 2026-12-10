"""Corso non a catalogo, creato dalla riga di una sessione formativa (scelta del 10/12/2026).

Chi valuta la riga può creare corso ed edizione quando il corso non esiste in Formazione. Prima il
portale cerca i corsi simili già a catalogo (stesse regole di «Corsi doppi»): se ce ne sono, serve
la conferma che è un corso nuovo. Il corso nasce «da verificare»: la Qualità o HR lo confermano
oppure lo accorpano a un corso esistente. La persona viene iscritta all'edizione: attestato, esito
e libretto seguono il giro normale dell'edizione, e a corso completato l'edizione rientra nella riga.
"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from ..models import TrainingCourse, TrainingEnrollment, TrainingPlan
from ..models_sessioni import SessioneFormativa as S, SessioneRiga as Riga
from . import sessioni as svc

PIANO_CODICE = "DA-VERIFICARE"
PIANO_NOME = "Corsi da verificare (creati dalle sessioni formative)"
CLASSI_SIMILI = ("uguale", "simile")


def corsi_simili(titolo: str, limite: int = 8) -> list[dict]:
    """Corsi attivi a catalogo con un titolo uguale o simile, i più vicini prima."""
    from .formazione_accorpa import proposta

    titolo = (titolo or "").strip()
    if len(titolo) < 4:
        return []
    out = []
    for c in TrainingCourse.objects.filter(is_active=True).only("pk", "codice", "titolo"):
        _, classe, motivo = proposta(titolo, c.titolo)
        if classe in CLASSI_SIMILI:
            out.append({"corso": c, "classe": classe, "motivo": motivo})
    out.sort(key=lambda x: (x["classe"] != "uguale", x["corso"].titolo))
    return out[:limite]


def _piano() -> TrainingPlan:
    piano, _ = TrainingPlan.objects.get_or_create(codice=PIANO_CODICE, defaults={
        "nome": PIANO_NOME, "descrizione": "Corsi nati da una sessione formativa perché non erano a catalogo. "
                                           "Dopo la verifica vanno spostati nel piano giusto o accorpati."})
    return piano


@transaction.atomic
def crea_corso(a, riga: Riga, *, titolo: str, ore, ente: str = "", dal=None, al=None, conferma_nuovo: bool = False) -> Riga:
    """Crea corso «da verificare» ed edizione, iscrive la persona e collega tutto alla riga."""
    from .formazione_numerazione import alloca_codice_corso
    from .formazione_pianificazione import crea_sessione_unica

    riga = Riga.objects.select_for_update().select_related("sessione").get(pk=riga.pk)
    motivo = svc.motivo_non_valuta(a, riga)
    if motivo:
        raise svc.SessioneNonValida(motivo)
    if riga.modalita not in ("", Riga.MODO_CORSO):
        raise svc.SessioneNonValida("La riga ha già un'altra modalità: passa prima a «Corso» da «Modifica».")
    titolo = " ".join((titolo or "").split())[:300]
    if len(titolo) < 5:
        raise svc.SessioneNonValida("Scrivi il titolo del corso (almeno 5 caratteri).")
    ore = svc._ore(ore)
    if ore is None:
        raise svc.SessioneNonValida("Scrivi la durata del corso in ore.")
    dal, al = svc._data(dal), svc._data(al)
    if dal is None:
        raise svc.SessioneNonValida("Scrivi la data di inizio del corso.")
    al = al or dal
    if al < dal:
        raise svc.SessioneNonValida("Il corso finisce prima di cominciare.")
    simili = corsi_simili(titolo)
    if simili and not conferma_nuovo:
        elenco = "; ".join(f"{x['corso'].codice} · {x['corso'].titolo}" for x in simili[:5])
        raise svc.SessioneNonValida(f"A catalogo ci sono corsi simili: {elenco}. Scegline uno in «Corso a catalogo» "
                                    "oppure spunta «È un corso nuovo».")
    ente = (ente or "").strip()[:200]
    s = riga.sessione
    corso = TrainingCourse.objects.create(
        piano=_piano(), codice=alloca_codice_corso(dal.year), titolo=titolo, durata_ore_teorica=ore, stato="ATTIVO",
        da_verificare=True, created_by=a.user,
        note=f"Creato da {a.nome or 'portale'} dalla sessione formativa {s.codice} ({riga.competenza_nome}): da verificare.")
    edizione = crea_sessione_unica(corso, dal, al, modalita="ESTERNO", genera_giornate=False, user=a.user)
    if ente:
        edizione.docente_nome = ente
        edizione.save(update_fields=["docente_nome"])
    TrainingEnrollment.objects.get_or_create(sessione=edizione, legacy_anagrafica_id=riga.legacy_anagrafica_id)
    modo_prima = riga.modalita
    riga.modalita, riga.corso, riga.edizione = Riga.MODO_CORSO, corso, edizione
    riga.docente_ente, riga.fine_prevista = ente, al
    if riga.stato == Riga.STATO_DA_ASSEGNARE:
        riga.stato = Riga.STATO_IN_ACQUISIZIONE
    riga.save()
    if s.stato == S.STATO_APERTA:
        s.stato = S.STATO_IN_CORSO
        s.save(update_fields=["stato"])
    svc._evento(s, a, "Corso creato: da verificare", riga=riga, prima=modo_prima or "", dopo=f"{corso.codice} · {edizione.codice_sessione}",
                nota=f"{riga.competenza_nome}: «{titolo}», {ore} ore, dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
                     + (f", {ente}" if ente else "")
                     + (". Confermato come nuovo nonostante i corsi simili." if simili else "."))
    return riga


def da_verificare() -> list[dict]:
    """Corsi creati dalle sessioni e non ancora verificati, con la sessione da cui vengono."""
    corsi = list(TrainingCourse.objects.filter(da_verificare=True).order_by("created_at"))
    righe = {}
    for r in Riga.objects.filter(corso__in=corsi).select_related("sessione").order_by("pk"):
        righe.setdefault(r.corso_id, r)
    return [{"corso": c, "riga": righe.get(c.pk), "simili":
             [x for x in corsi_simili(c.titolo) if x["corso"].pk != c.pk][:3]} for c in corsi]


@transaction.atomic
def conferma(a, corso: TrainingCourse) -> TrainingCourse:
    if not a.gestione:
        raise svc.SessioneNonValida("Il corso lo verificano la Qualità o HR.")
    corso = TrainingCourse.objects.select_for_update().get(pk=corso.pk)
    if not corso.da_verificare:
        raise svc.SessioneNonValida("Il corso è già verificato.")
    corso.da_verificare, corso.verificato_da_nome, corso.verificato_il = False, (a.nome or "")[:160], timezone.now()
    corso.save(update_fields=["da_verificare", "verificato_da_nome", "verificato_il", "updated_at"])
    for r in Riga.objects.filter(corso=corso).select_related("sessione"):
        svc._evento(r.sessione, a, "Corso verificato", riga=r, dopo=corso.codice, nota=corso.titolo)
    return corso
