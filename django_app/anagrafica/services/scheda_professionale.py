"""Scheda professionale del dipendente: l'elenco unico delle sue sessioni formative.

Una riga per ogni fatto formativo della persona, da tre fonti:

- le righe delle sessioni formative (RAM/RAC): pregressa, apprendimento, corso;
- le edizioni dei corsi a cui è iscritta senza una sessione formativa (obbligatori, sicurezza, rinnovi);
- i completamenti a libretto senza edizione (storico importato, e-learning, link aperto).

Un'edizione già collegata a una riga di sessione compare una volta sola, nella riga.
Sola lettura: nessun dato nasce qui.
"""
from __future__ import annotations

from django.urls import reverse
from django.utils import timezone

from ..models import TrainingEmployeeRecord, TrainingEnrollment
from ..models_sessioni import SessioneRiga as Riga

TIPI = {"C": "Corso", "A": "Apprendimento", "P": "Pregressa"}
STATI = {"in_corso": "In corso", "ritardo": "In ritardo", "fatta": "Conclusa", "negativa": "Non superata"}
TONI = {"in_corso": "warning", "ritardo": "danger", "fatta": "ok", "negativa": "danger"}


def _periodo(dal, al) -> str:
    if dal and al and dal != al:
        return f"{dal:%d/%m/%Y} – {al:%d/%m/%Y}"
    return f"{(dal or al):%d/%m/%Y}" if (dal or al) else "—"


def _da_righe(legacy_id: int) -> tuple[list[dict], set[int]]:
    out, edizioni = [], set()
    righe = (Riga.objects.filter(legacy_anagrafica_id=legacy_id).exclude(stato=Riga.STATO_GIA_PRESENTE)
             .select_related("sessione__richiesta", "corso", "edizione"))
    for r in righe:
        s = r.sessione
        if r.edizione_id:
            edizioni.add(r.edizione_id)
        if r.modalita == "A":
            dal, al, evidenza = r.dal, r.al or r.fine_prevista, f"Tutor {r.tutor_nome or 'da indicare'}" + (f" · {r.ore} ore" if r.ore else "")
        elif r.modalita == "C":
            dal = r.edizione.data_inizio if r.edizione_id else r.data_corso
            al = r.edizione.data_fine if r.edizione_id else (r.data_corso or r.fine_prevista)
            evidenza = (f"{r.corso.codice} · {r.corso.titolo}" if r.corso_id else r.docente_ente) or "Corso da indicare"
        elif r.modalita == "P":
            dal = al = r.data_verifica
            evidenza = r.descrizione or "Verifica da descrivere"
        else:
            dal = al = None
            evidenza = "Modalità da scegliere"
        if r.fatta:
            stato = "fatta"
        elif s.stato == "negativa":
            stato = "negativa"
        else:
            stato = "ritardo" if r.in_ritardo else "in_corso"
        data = al or dal or timezone.localtime(s.aperta_il).date()
        out.append({"data": data, "periodo": _periodo(dal, al), "tipo": r.modalita, "tipo_nome": TIPI.get(r.modalita, "Da assegnare"),
                    "cosa": r.competenza_nome, "evidenza": evidenza, "origine": s.codice,
                    "origine_sotto": s.richiesta.codice, "url": reverse("anagrafica:sessione", args=[s.pk]),
                    "livello": r.livello_raggiunto, "stato": stato, "scadenza": None,
                    "fine_prevista": r.fine_prevista if not r.fatta else None})
    return out, edizioni


def _da_iscrizioni(legacy_id: int, gia: set[int]) -> tuple[list[dict], set[int]]:
    out, viste = [], set()
    iscrizioni = (TrainingEnrollment.objects.filter(legacy_anagrafica_id=legacy_id).exclude(sessione__stato="ANNULLATA")
                  .exclude(stato="RITIRATO").exclude(sessione_id__in=gia).select_related("sessione__corso"))
    oggi = timezone.localdate()
    for i in iscrizioni:
        e = i.sessione
        viste.add(e.pk)
        record = getattr(i, "record_completamento", None)
        if i.stato == "COMPLETATO" and i.idoneo is not False:
            stato = "fatta"
        elif i.stato in ("NON_IDONEO", "ASSENTE") or i.idoneo is False:
            stato = "negativa"
        else:
            stato = "ritardo" if e.data_fine and e.data_fine < oggi else "in_corso"
        out.append({"data": e.data_fine or e.data_inizio, "periodo": _periodo(e.data_inizio, e.data_fine), "tipo": "C",
                    "tipo_nome": "Corso", "cosa": e.corso.titolo, "evidenza": (e.erogatore_display or "") or e.get_modalita_display(),
                    "origine": e.codice_sessione, "origine_sotto": f"Corso {e.corso.codice}",
                    "url": reverse("anagrafica:formazione_sessione_detail", args=[e.pk]),
                    "livello": "", "stato": stato, "scadenza": record.data_scadenza if record else None,
                    "fine_prevista": e.data_fine if stato in ("in_corso", "ritardo") else None})
    return out, viste


def _da_libretto(legacy_id: int, gia: set[int]) -> list[dict]:
    out = []
    record = (TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=legacy_id, enrollment__isnull=True)
              .exclude(sessione_id__in=gia).select_related("corso"))
    for r in record:
        out.append({"data": r.data_completamento, "periodo": _periodo(r.data_completamento, None), "tipo": "C",
                    "tipo_nome": "Corso", "cosa": r.course_title_snapshot or r.corso.titolo,
                    "evidenza": f"{r.ore_frequentate.normalize():f} ore" if r.ore_frequentate else "Completamento a libretto",
                    "origine": "Libretto", "origine_sotto": f"Corso {r.course_code_snapshot or r.corso.codice}",
                    "url": "", "livello": "", "stato": "fatta" if r.idoneo else "negativa",
                    "scadenza": r.data_scadenza, "fine_prevista": None})
    return out


def sessioni_formative(legacy_id: int) -> list[dict]:
    """Tutti i fatti formativi della persona, i più recenti prima."""
    righe, edizioni = _da_righe(legacy_id)
    iscrizioni, viste = _da_iscrizioni(legacy_id, edizioni)
    tutte = righe + iscrizioni + _da_libretto(legacy_id, edizioni | viste)
    oggi = timezone.localdate()
    for x in tutte:
        x["stato_nome"], x["tono"] = STATI[x["stato"]], TONI[x["stato"]]
        x["anno"] = x["data"].year if x["data"] else None
        x["scaduta"] = bool(x["scadenza"]) and x["scadenza"] < oggi
    tutte.sort(key=lambda x: (x["data"] is not None, x["data"]), reverse=True)
    return tutte


FILTRI = {
    "corso": ("Corsi", lambda x: x["tipo"] == "C"),
    "apprendimento": ("Apprendimento", lambda x: x["tipo"] == "A"),
    "pregressa": ("Pregresse", lambda x: x["tipo"] == "P"),
    "in_corso": ("In corso", lambda x: x["stato"] in ("in_corso", "ritardo")),
    "ritardo": ("In ritardo", lambda x: x["stato"] == "ritardo"),
}
