"""Più lezioni insieme dal calendario dell'edizione (23/12/2026).

``dati_calendario``: cosa serve alla finestra «Aggiungi / Modifica lezioni» (giorni già occupati, festivi,
orario dell'ultima lezione, docenti); ``prepara`` (anche per un'edizione non ancora salvata): righe della finestra → lezioni non salvate,
errori (bloccano) e avvisi (non bloccano), riga per riga; ``salva``: tutte o nessuna.
Una riga con ``id`` modifica una lezione che c'è già: valgono i soli campi inviati.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta

from django.db import transaction
from django.db.models import Count

from ..models_formazione import TrainingLesson, TrainingSession

MAX_RIGHE = 100
MODALITA_AULA = ("IN_SEDE", "MISTO")  # le altre non occupano una sala aziendale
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
        "lezioni": [], "programma": [], "docenti": [], "sale": _sale(), "sala": "", "in_aula": True, "prenota": False,
        "iscritti": 0,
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


def _sale() -> list[list]:
    from tasks.services.sale import sale_attive
    return [[s.pk, s.nome, s.capienza or 0] for s in sale_attive()]


def dati_calendario(sessione, lezioni, lezione_form) -> dict:
    """``lezioni`` con ``n_presenze`` annotato: con presenze registrate la giornata non si modifica."""
    ultima = lezioni[-1] if lezioni else None
    da, a = sessione.data_inizio - timedelta(days=366), sessione.data_fine + timedelta(days=731)
    voci = defaultdict(list)
    for lid, aid in TrainingLesson.argomenti_svolti.through.objects.filter(
            traininglesson__sessione=sessione).values_list("traininglesson_id", "trainingsessionargomento_id"):
        voci[lid].append(aid)
    in_aula = sessione.modalita in MODALITA_AULA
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
        "lezioni": [{"id": lz.pk, "n": lz.numero, "data": lz.data.isoformat(), "da": f"{lz.ora_inizio:%H:%M}",
                     "a": f"{lz.ora_fine:%H:%M}", "pausa": lz.pausa_minuti or 0, "ore": lz.durata_ore,
                     "argomento": lz.argomento, "note": lz.note, "gruppo": lz.gruppo, "prog": voci[lz.pk],
                     "docente": lz.docente_nome or str(lz.docente or lz.docente_ente or ""),
                     "ferma": bool(lz.n_presenze)} for lz in lezioni],
        "festivi": {g.isoformat(): nome for g, nome in _festivita(da, a).items()},
        "programma": [[v.pk, v.argomento, float(v.ore_previste or 0)] for v in sessione.programma.all()],
        "docenti": [[f"d{d.pk}", d.nome] for d in lezione_form.fields["docente"].queryset],
        "enti": [[f"e{e.pk}", e.nome] for e in lezione_form.fields["docente_ente"].queryset],
        "in_aula": in_aula, "sala": sessione.sala_id or "", "sale": _sale() if in_aula else [],
        "prenota": any(lz.outlook_event_id for lz in lezioni),
        "iscritti": sessione.iscrizioni.exclude(stato="RITIRATO").count(),
    }


def _argomento(sessione, riga: dict, programma: dict[int, str]) -> str:
    """Senza testo: gli argomenti del programma scelti, altrimenti il titolo del corso."""
    testo = str(riga.get("argomento") or "").strip()
    scelti = "; ".join(programma[a] for a in _scelti(riga, programma))
    return testo or scelti[:500] or sessione.corso.titolo[:500]


def _scelti(riga: dict, programma: dict[int, str]) -> list[int]:
    voci = riga.get("prog")
    return [a for a in programma if a in voci] if isinstance(voci, list) else []


def _dati_form(sessione, riga: dict, programma: dict[int, str]) -> dict:
    dati = {c: str(riga[c]).strip() if riga.get(c) is not None else "" for c in CAMPI}
    dati["pausa_minuti"] = dati["pausa_minuti"] or 0
    dati["argomento"] = _argomento(sessione, riga, programma)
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


def _form_modifica(sessione, lz: TrainingLesson, riga: dict, programma: dict[int, str]):
    """Form con i soli campi inviati: gli altri restano come sono. Docente: ``d<id>``, ``e<id>``, ``n`` = nessuno."""
    from ..forms import TrainingLessonForm

    dati = {"data": lz.data.isoformat(), "ora_inizio": f"{lz.ora_inizio:%H:%M:%S}", "ora_fine": f"{lz.ora_fine:%H:%M:%S}",
            "pausa_minuti": lz.pausa_minuti or 0, "argomento": lz.argomento, "note": lz.note}
    for c in CAMPI:
        if c in riga:
            dati[c] = str(riga[c]).strip() if riga[c] is not None else ""
    dati["pausa_minuti"] = dati["pausa_minuti"] or 0
    if not dati["argomento"]:
        dati["argomento"] = _argomento(sessione, riga, programma)
    scelto = str(riga.get("docente") or "")
    if scelto[:1] in ("d", "e"):
        dati["docente" if scelto[0] == "d" else "docente_ente"] = scelto[1:]
    form = TrainingLessonForm(dati, instance=lz)
    if not scelto:
        for c in ("docente", "docente_ente", "docente_nome"):
            del form.fields[c]
    return form


def foto(lz: TrainingLesson) -> dict:
    return {"data": lz.data.isoformat(), "orario": f"{lz.ora_inizio:%H:%M}–{lz.ora_fine:%H:%M}", "pausa": lz.pausa_minuti or 0,
            "argomento": lz.argomento, "docente": lz.docente_nome}


def prepara(sessione, righe: list[dict]) -> tuple[list[TrainingLesson], dict[int, str], dict[int, list[str]]]:
    """(lezioni non salvate, ``{riga: errore}``, ``{riga: [avvisi]}``). Una riga con ``id`` modifica quella
    lezione: ``prima`` è com'era e ``spostata`` dice se cambiano giorno o orario. ``voci``: argomenti del
    programma (None = non toccarli). La sala la controlla la pagina (``formazione_occupazione``)."""
    from ..forms import TrainingLessonForm
    from .formazione_preparazione import conflitti_lezioni

    errori: dict[int, str] = {}
    avvisi: dict[int, list[str]] = defaultdict(list)
    nuove: dict[int, TrainingLesson] = {}
    da_modificare = {str(r["id"]) for r in righe if r.get("id")}
    esistenti = {str(lz.pk): lz for lz in sessione.lezioni.annotate(n_presenze=Count("presenze")).filter(
        pk__in=[int(i) for i in da_modificare if i.isascii() and i.isdigit() and int(i) < 2**63])} if sessione.pk and da_modificare else {}
    programma = dict(sessione.programma.values_list("pk", "argomento")) if sessione.pk else {}
    for i, riga in enumerate(righe):
        if riga.get("id"):
            lz = esistenti.pop(str(riga["id"]), None)
            if lz is None:
                errori[i] = "La lezione non c'è più: ricarica la pagina."
                continue
            if lz.n_presenze:
                errori[i] = f"La lezione {lz.numero} ha già presenze registrate: non si modifica."
                continue
            prima, quando = foto(lz), (lz.data, lz.ora_inizio, lz.ora_fine)
            form = _form_modifica(sessione, lz, riga, programma)
        else:
            lz = None
            form = TrainingLessonForm(_dati_form(sessione, riga, programma), initial={"docente": sessione.docente_id})
        if not form.is_valid():
            errori[i] = " ".join(dict.fromkeys(e for lista in form.errors.values() for e in lista))
            continue
        if lz is None:
            lz = TrainingLesson(sessione=sessione, **form.cleaned_data)
            lz.pk = -(i + 1)  # solo per i controlli: prima di salvare torna None
            lz.prima, lz.spostata = None, True
        else:
            lz.prima, lz.spostata = prima, quando != (lz.data, lz.ora_inizio, lz.ora_fine)
        lz.voci = _scelti(riga, programma) if "prog" in riga else None
        nuove[i] = lz

    per_giorno: dict[date, list[tuple[TrainingLesson, str]]] = defaultdict(list)
    altre = (sessione.lezioni.filter(data__in={lz.data for lz in nuove.values()})
             .exclude(pk__in=[lz.pk for lz in nuove.values() if lz.prima])) if sessione.pk else ()
    for lz in altre:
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
            if (altra.ora_inizio, altra.ora_fine, altra.gruppo) == (lz.ora_inizio, lz.ora_fine, lz.gruppo) and (
                    lz.spostata or getattr(altra, "spostata", False)):
                errori[i] = f"Uguale {chi}: stesso giorno e stesso orario."
            elif altra.gruppo and lz.gruppo and altra.gruppo != lz.gruppo:
                continue  # gruppi diversi possono fare lezione insieme
            elif altra.ora_inizio < lz.ora_fine and lz.ora_inizio < altra.ora_fine:
                avvisi[i].append(f"Si sovrappone {chi} ({altra.ora_inizio:%H:%M}–{altra.ora_fine:%H:%M})")
        per_giorno[lz.data].append((lz, "a un'altra di questo elenco"))
    riga_di = {lz.pk: i for i, lz in nuove.items()}
    for pk, testi in conflitti_lezioni(sessione, list(nuove.values()), con_sala=False).items():
        avvisi[riga_di[pk]] += testi
    return list(nuove.values()), errori, dict(avvisi)


def salva(sessione, righe: list[dict], user=None) -> tuple[list[TrainingLesson], dict[int, str]]:
    """Crea e modifica tutte le lezioni, o nessuna se una riga ha un errore. Le date fuori dal periodo
    lo allargano. Le prenotazioni Outlook delle lezioni spostate le cancella chi chiama, dopo."""
    from .formazione_numerazione import prossimo_numero_lezione

    with transaction.atomic():
        # Stesso punto di serializzazione di ``genera_lezioni``: numeri e doppioni si contano qui.
        sessione = TrainingSession.objects.select_for_update().get(pk=sessione.pk)
        toccate, errori, _avvisi = prepara(sessione, righe)
        if errori or not toccate:
            return [], errori
        toccate.sort(key=lambda lz: (lz.data, lz.ora_inizio))
        numero = prossimo_numero_lezione(sessione)
        for lz in toccate:
            lz.updated_by = user
            if lz.prima:
                lz.save()
            else:
                lz.pk, lz.numero, numero = None, numero, numero + 1
                lz.save(force_insert=True)
            if lz.voci is not None:
                lz.argomenti_svolti.set(lz.voci)
        periodo = {"data_inizio": min(sessione.data_inizio, toccate[0].data),
                   "data_fine": max(sessione.data_fine, toccate[-1].data)}
        cambia = [c for c, v in periodo.items() if v != getattr(sessione, c)]
        if cambia:
            for c in cambia:
                setattr(sessione, c, periodo[c])
            sessione.save(update_fields=cambia)
    return toccate, {}
