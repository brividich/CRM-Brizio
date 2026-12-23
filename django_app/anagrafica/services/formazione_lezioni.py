"""Più lezioni insieme dal calendario dell'edizione (23/12/2026).

``dati_calendario``: cosa serve alla finestra «Aggiungi lezioni» (giorni già occupati, festivi,
orario dell'ultima lezione, docenti); ``prepara`` (anche per un'edizione non ancora salvata): righe della finestra → lezioni non salvate,
errori (bloccano) e avvisi (non bloccano), riga per riga; ``salva``: tutte o nessuna.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta

from django.db import transaction

from ..models_formazione import TrainingLesson, TrainingSession

MAX_RIGHE = 100
CAMPI = ("data", "ora_inizio", "ora_fine", "pausa_minuti", "argomento", "note")


def _festivita(inizio: date, fine: date) -> dict[date, str]:
    from core.calendario_it import chiusure_tra, festivita_aziendali

    giorni = dict(chiusure_tra(inizio, fine))
    for anno in range(inizio.year, fine.year + 1):
        giorni.update(festivita_aziendali(anno))
    return {g: nome for g, nome in giorni.items() if inizio <= g <= fine}


def dati_nuovo_corso(oggi: date) -> dict:
    """Come ``dati_calendario`` quando corso ed edizione non esistono ancora: titolo, docente e
    durata li legge la pagina dal modulo."""
    from ..models_formazione import TrainingProvider

    return {
        "inizio": "", "fine": "", "corso": "", "docente": "", "ore_teoriche": 0, "gruppi": False,
        "tipo": {"ora_inizio": "08:00", "ora_fine": "17:00", "pausa_minuti": 60},
        "lezioni": [], "argomenti": [], "docenti": [],
        "festivi": {g.isoformat(): nome for g, nome in
                    _festivita(oggi - timedelta(days=366), oggi + timedelta(days=1096)).items()},
        "enti": [[f"e{pk}", nome] for pk, nome in
                 TrainingProvider.objects.filter(is_active=True).order_by("nome").values_list("pk", "nome")],
    }


def leggi_righe(testo: str) -> list[dict]:
    """Righe della finestra dal JSON inviato. ``ValueError`` con il motivo se non si possono usare."""
    try:
        righe = json.loads(testo or "[]")
    except ValueError:
        righe = None
    if not isinstance(righe, list) or not all(isinstance(r, dict) for r in righe):
        raise ValueError("Elenco delle lezioni non leggibile: ricarica la pagina.")
    if not righe:
        raise ValueError("Scegli almeno un giorno.")
    if len(righe) > MAX_RIGHE:
        raise ValueError(f"Al massimo {MAX_RIGHE} lezioni per volta.")
    return righe


def dati_calendario(sessione, lezioni, lezione_form) -> dict:
    ultima = lezioni[-1] if lezioni else None
    da, a = sessione.data_inizio - timedelta(days=366), sessione.data_fine + timedelta(days=731)
    return {
        "inizio": sessione.data_inizio.isoformat(),
        "fine": sessione.data_fine.isoformat(),
        "corso": sessione.corso.titolo,
        "docente": sessione.docente_nome or (str(sessione.docente or sessione.docente_ente or "")),
        "ore_teoriche": float(sessione.corso.durata_ore_teorica or 0),
        "gruppi": any(lz.gruppo for lz in lezioni),
        "tipo": {
            "ora_inizio": f"{ultima.ora_inizio:%H:%M}" if ultima else "08:00",
            "ora_fine": f"{ultima.ora_fine:%H:%M}" if ultima else "17:00",
            "pausa_minuti": ultima.pausa_minuti if ultima else 60,
        },
        "lezioni": [{"n": lz.numero, "data": lz.data.isoformat(), "da": f"{lz.ora_inizio:%H:%M}",
                     "a": f"{lz.ora_fine:%H:%M}", "ore": lz.durata_ore, "argomento": lz.argomento} for lz in lezioni],
        "festivi": {g.isoformat(): nome for g, nome in _festivita(da, a).items()},
        "argomenti": list(sessione.programma.values_list("argomento", flat=True)) if sessione.pk else [],
        "docenti": [[f"d{d.pk}", d.nome] for d in lezione_form.fields["docente"].queryset],
        "enti": [[f"e{e.pk}", e.nome] for e in lezione_form.fields["docente_ente"].queryset],
    }


def _dati_form(sessione, riga: dict) -> dict:
    dati = {c: str(riga[c]).strip() if riga.get(c) is not None else "" for c in CAMPI}
    dati["pausa_minuti"] = dati["pausa_minuti"] or 0
    dati["argomento"] = dati["argomento"] or sessione.corso.titolo[:500]
    scelto = str(riga.get("docente") or "")
    if scelto[:1] == "d":
        dati["docente"] = scelto[1:]
    elif scelto[:1] == "e":
        dati["docente_ente"] = scelto[1:]
    elif sessione.docente_id:  # vuoto = come l'edizione
        dati["docente"] = sessione.docente_id
        dati["docente_nome"] = sessione.docente_nome
    else:
        dati["docente_ente"] = sessione.docente_ente_id or ""
        dati["docente_nome"] = sessione.docente_nome
    return dati


def prepara(sessione, righe: list[dict]) -> tuple[list[TrainingLesson], dict[int, str], dict[int, list[str]]]:
    """(lezioni non salvate, ``{riga: errore}``, ``{riga: [avvisi]}``)."""
    from ..forms import TrainingLessonForm
    from .formazione_preparazione import conflitti_lezioni

    errori: dict[int, str] = {}
    avvisi: dict[int, list[str]] = defaultdict(list)
    nuove: dict[int, TrainingLesson] = {}
    for i, riga in enumerate(righe):
        form = TrainingLessonForm(_dati_form(sessione, riga), initial={"docente": sessione.docente_id})
        if not form.is_valid():
            errori[i] = " ".join(dict.fromkeys(e for lista in form.errors.values() for e in lista))
            continue
        lz = TrainingLesson(sessione=sessione, **form.cleaned_data)
        lz.pk = -(i + 1)  # solo per i controlli: prima di salvare torna None
        nuove[i] = lz

    per_giorno: dict[date, list[tuple[TrainingLesson, str]]] = defaultdict(list)
    esistenti = sessione.lezioni.filter(data__in={lz.data for lz in nuove.values()}) if sessione.pk else ()
    for lz in esistenti:
        per_giorno[lz.data].append((lz, f"alla lezione {lz.numero}"))
    festivi = {}
    if nuove:
        giorni = [lz.data for lz in nuove.values()]
        # Un anno scritto male non deve far scorrere secoli di calendario.
        for g in {date(d.year, 1, 1) for d in giorni}:
            festivi.update(_festivita(g, date(g.year, 12, 31)))
    for i, lz in nuove.items():
        if lz.data in festivi:
            avvisi[i].append(festivi[lz.data])
        for altra, chi in per_giorno[lz.data]:
            if (altra.ora_inizio, altra.ora_fine, altra.gruppo) == (lz.ora_inizio, lz.ora_fine, None):
                errori[i] = f"Uguale {chi}: stesso giorno e stesso orario."
            elif altra.ora_inizio < lz.ora_fine and lz.ora_inizio < altra.ora_fine:
                avvisi[i].append(f"Si sovrappone {chi} ({altra.ora_inizio:%H:%M}–{altra.ora_fine:%H:%M})")
        per_giorno[lz.data].append((lz, "a un'altra di questo elenco"))
    for pk, testi in conflitti_lezioni(sessione, list(nuove.values())).items():
        avvisi[-pk - 1] += testi
    return list(nuove.values()), errori, dict(avvisi)


def salva(sessione, righe: list[dict], user=None) -> tuple[list[TrainingLesson], dict[int, str]]:
    """Crea tutte le lezioni, o nessuna se una riga ha un errore. Le date fuori dal periodo lo allargano."""
    from .formazione_numerazione import prossimo_numero_lezione

    with transaction.atomic():
        # Stesso punto di serializzazione di ``genera_lezioni``: numeri e doppioni si contano qui.
        sessione = TrainingSession.objects.select_for_update().get(pk=sessione.pk)
        nuove, errori, _avvisi = prepara(sessione, righe)
        if errori or not nuove:
            return [], errori
        nuove.sort(key=lambda lz: (lz.data, lz.ora_inizio))
        numero = prossimo_numero_lezione(sessione)
        for n, lz in enumerate(nuove):
            lz.pk, lz.numero, lz.updated_by = None, numero + n, user
            lz.save(force_insert=True)
        periodo = {"data_inizio": min(sessione.data_inizio, nuove[0].data),
                   "data_fine": max(sessione.data_fine, nuove[-1].data)}
        cambia = [c for c, v in periodo.items() if v != getattr(sessione, c)]
        if cambia:
            for c in cambia:
                setattr(sessione, c, periodo[c])
            sessione.save(update_fields=cambia)
    return nuove, {}
