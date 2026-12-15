"""«Edizioni copia» (15/12/2026): le edizioni doppie rimaste da import e accorpamenti.

Una copia è un'edizione viva (non annullata) dello stesso corso e con lo stesso codice del
registro (:func:`registro_corsi._codice_edizione`) di un'edizione con completamenti, che
non ha completamenti suoi e le assomiglia: il codice è quello dell'edizione vera più «-1», «-2»…
oppure inizia lo stesso giorno. Un'edizione che non assomiglia a nessuna con completamenti è
un'edizione a sé (per esempio la ripetizione dell'anno dopo) e non compare.

È **certa**, e «Annulla» la tocca, solo se: nel gruppo c'è una sola edizione con completamenti;
la copia non ha nessun completamento, nemmeno annullato; non è approvata; nessuno ha superato
la verifica; non ha una lezione online aperta; chi è iscritto alla copia è anche nell'edizione vera. Le altre restano «da guardare»
con il motivo.

Annullare = edizione «Annullata» e i suoi iscritti «Ritirato» con la nota; prima la foto delle
edizioni e delle iscrizioni toccate, ripristinabile.
"""
from __future__ import annotations

import logging
from collections import defaultdict

from django.db import transaction

logger = logging.getLogger(__name__)

TIPO_FOTO = "EDIZIONI_COPIA"
NOTA_RITIRO = "Ritirato: edizione copia annullata."


def trova() -> dict:
    """Prova a secco: ``{"gruppi": [...], "certe": n, "da_guardare": n}``. Non scrive niente."""
    from ..models_formazione import TrainingEmployeeRecord, TrainingEnrollment, TrainingLesson, TrainingSession
    from .registro_corsi import _codice_edizione

    vive = list(TrainingSession.objects.exclude(stato="ANNULLATA").select_related("corso").order_by("data_inizio", "pk"))
    per_gruppo = defaultdict(list)
    for s in vive:
        per_gruppo[(s.corso_id, _codice_edizione(s.codice_sessione))].append(s)
    per_gruppo = {k: v for k, v in per_gruppo.items() if len(v) > 1}
    sids = [s.pk for v in per_gruppo.values() for s in v]
    validi, tutti = defaultdict(int), defaultdict(int)
    persone_rec = defaultdict(set)
    for sid, lid, annullato in TrainingEmployeeRecord._base_manager.filter(sessione_id__in=sids).values_list(
            "sessione_id", "legacy_anagrafica_id", "annullato_il"):
        tutti[sid] += 1
        if annullato is None:
            validi[sid] += 1
            persone_rec[sid].add(lid)
    iscritti, superati = defaultdict(set), defaultdict(int)
    for sid, lid, ver in TrainingEnrollment.objects.filter(sessione_id__in=sids).values_list(
            "sessione_id", "legacy_anagrafica_id", "verifica_superata"):
        iscritti[sid].add(lid)
        if ver:
            superati[sid] += 1
    lezioni = defaultdict(int)
    for sid in TrainingLesson.objects.filter(sessione_id__in=sids).values_list("sessione_id", flat=True):
        lezioni[sid] += 1

    def info(s):
        return {"s": s, "iscritti": len(iscritti[s.pk]), "completamenti": validi[s.pk], "lezioni": lezioni[s.pk]}

    gruppi, certe, da_guardare = [], 0, 0
    for (_cid, codice), edizioni in per_gruppo.items():
        vere = [s for s in edizioni if validi[s.pk]]
        copie = []
        for s in edizioni:
            if validi[s.pk]:
                continue
            simili = [v for v in vere if s.codice_sessione.startswith(v.codice_sessione + "-") or s.data_inizio == v.data_inizio]
            if not simili:
                continue
            motivo = ""
            if len(vere) != 1:
                motivo = f"{len(vere)} edizioni con completamenti: quale sia quella vera non è certo."
            elif tutti[s.pk]:
                motivo = "Ha completamenti annullati."
            elif s.is_approvata:
                motivo = "È approvata."
            elif _online_attiva(s):
                motivo = "Ha una lezione online o un test d'aula ancora aperti."
            elif superati[s.pk]:
                motivo = "Qualcuno ha superato la verifica in questa edizione."
            elif iscritti[s.pk] - iscritti[vere[0].pk] - persone_rec[vere[0].pk]:
                n = len(iscritti[s.pk] - iscritti[vere[0].pk] - persone_rec[vere[0].pk])
                motivo = f"{n} iscritt{'o' if n == 1 else 'i'} non {'è' if n == 1 else 'sono'} nell'edizione vera."
            copie.append({**info(s), "certa": not motivo, "motivo": motivo})
            if motivo:
                da_guardare += 1
            else:
                certe += 1
        if copie:
            gruppi.append({"codice": codice, "corso": edizioni[0].corso, "vere": [info(v) for v in vere], "copie": copie})
    gruppi.sort(key=lambda g: (not any(c["certa"] for c in g["copie"]), g["corso"].titolo.lower(), g["codice"]))
    return {"gruppi": gruppi, "certe": certe, "da_guardare": da_guardare}


def annulla_certe(user) -> dict:
    """Annulla le copie certe, ricontrollate adesso. Foto prima. ``{"edizioni", "ritirati", "giro"}``."""
    from ..models_formazione import TrainingEnrollment, TrainingSession
    from . import formazione_foto

    ids = [c["s"].pk for g in trova()["gruppi"] for c in g["copie"] if c["certa"]]
    if not ids:
        raise ValueError("Nessuna copia certa da annullare.")
    giro = formazione_foto.nuovo_giro()
    with transaction.atomic():
        sessioni = list(TrainingSession.objects.select_for_update().filter(pk__in=ids).exclude(stato="ANNULLATA"))
        iscrizioni = list(TrainingEnrollment.objects.select_for_update().filter(sessione__in=sessioni))
        persone = {e.legacy_anagrafica_id for e in iscrizioni}
        formazione_foto.crea_foto(TIPO_FOTO, sessioni + iscrizioni, user=user, giro=giro, persone=persone,
                                  etichetta=f"Edizioni copia: {len(sessioni)} edizioni e {len(iscrizioni)} iscrizioni prima dell'annullamento")
        ritirati = 0
        for e in iscrizioni:
            if e.stato != "RITIRATO":
                e.stato = "RITIRATO"
                e.note = ((e.note + "\n") if e.note else "") + NOTA_RITIRO
                e.save(update_fields=["stato", "note", "updated_at"])
                ritirati += 1
        for s in sessioni:
            s.stato = "ANNULLATA"
            s.save(update_fields=["stato", "updated_at"])
    _ricalcola(persone)
    return {"edizioni": len(sessioni), "ritirati": ritirati, "giro": giro}


def ripristina(giro: str, user) -> dict:
    """Riporta edizioni e iscrizioni di un annullamento com'erano."""
    from ..models_formazione import TrainingSnapshot
    from . import formazione_foto

    ids = list(TrainingSnapshot.objects.filter(tipo=TIPO_FOTO, giro=giro, ripristinato_il__isnull=True)
               .values_list("pk", flat=True))
    if not ids:
        raise ValueError("Niente da ripristinare: questo annullamento è già stato ripristinato.")
    return formazione_foto.ripristina(ids, user)


def _online_attiva(s) -> bool:
    from .sessione_online import config

    cfg = config(s)
    return cfg is not None and bool(cfg.test_in_aula or cfg.pubblicata_il)


def _ricalcola(persone) -> None:
    from .training_deadline_service import refresh_deadlines

    for lid in sorted(p for p in persone if p):
        try:
            refresh_deadlines(legacy_id=lid)
        except Exception:  # noqa: BLE001
            logger.exception("Ricalcolo scadenze dopo l'annullamento delle copie fallito per %s", lid)
