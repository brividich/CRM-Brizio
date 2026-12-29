"""Scrittura nel database dei moduli SGI letti dal PDF (MOD.035B, MOD.165).

Un solo punto per i comandi di gestione e per l'avvio guidato del modulo: la lettura dei PDF
resta nei parser (``mod035b_import``, ``mod165_import``, ``mod165_rischi_import``).
"""
from __future__ import annotations

from datetime import datetime

from django.db import transaction

from ..models import (
    ChecklistDomanda,
    ChecklistModello,
    ChecklistSezione,
    ControlloIso27002,
    RischioMinaccia,
    ScenarioRischioOT,
    SoaVoce,
)
from .checklist_norme import identita_domande
from .rischio import residuo
from .soa import nuova_revisione


@transaction.atomic
def scrivi_checklist_en9100(sezioni, revisione: int, *, origine: str) -> ChecklistModello:
    """Crea la revisione del Folder B e la mette in uso al posto della precedente."""
    codice = ChecklistModello.CODICE_EN9100_FOLDER_B
    precedente = ChecklistModello.objects.filter(codice=codice).order_by("-attivo", "-revisione").first()
    chiavi = iter(identita_domande(precedente, [(s.codice, d.punti, d.testo) for s in sezioni for d in s.domande]))
    ChecklistModello.objects.filter(codice=codice, attivo=True).update(attivo=False)
    modello = ChecklistModello.objects.create(
        codice=codice,
        norma="UNI EN 9100:2018",
        revisione=revisione,
        titolo="Folder B - Audit di sistema EN 9100:2018",
        origine=origine[:255],
        attivo=True,
    )
    for ordine_sezione, src in enumerate(sezioni, start=1):
        sezione = ChecklistSezione.objects.create(
            modello=modello, codice=src.codice, titolo=src.titolo,
            criteri=src.criteri, ordine=ordine_sezione * 10,
        )
        ChecklistDomanda.objects.bulk_create([
            ChecklistDomanda(sezione=sezione, punti=domanda.punti, testo=domanda.testo, ordine=ordine * 10,
                             chiave=next(chiavi))
            for ordine, domanda in enumerate(src.domande, start=1)
        ])
    return modello


@transaction.atomic
def scrivi_soa(righe, *, numero: int | None, origine: str, utente=None):
    """Crea la revisione della SoA in bozza con i controlli letti; ritorna (revisione, controlli scritti)."""
    revisione = nuova_revisione(utente=utente, numero=numero, motivo="Import dal MOD.165", origine=origine[:255])
    voci = {v.controllo.codice: v for v in revisione.voci.select_related("controllo")}
    aggiornate = 0
    for r in righe:
        voce = voci.get(r.codice)
        if voce is None:
            continue
        voce.livello = r.livello if r.livello is not None else 0
        voce.vulnerabilita = (
            r.vulnerabilita if r.vulnerabilita is not None
            else SoaVoce.VULNERABILITA_DA_LIVELLO.get(voce.livello, 0)
        )
        voce.riferimenti = r.riferimenti
        voce.giustificazione = r.giustificazione
        for campo, valore in r.obblighi.items():
            setattr(voce, campo, valore)
        voce.save()
        aggiornate += 1
    return revisione, aggiornate


def confronta_residui(analisi, revisione) -> tuple[list[str], int, int]:
    """(controlli non in catalogo, residui uguali, residui diversi) fra il PDF e il ricalcolo dalla SoA."""
    voci = dict(revisione.voci.values_list("controllo__codice", "vulnerabilita"))
    catalogo = set(ControlloIso27002.objects.values_list("codice", flat=True))
    sconosciuti = sorted({c for m in analisi.minacce for c in m.controlli if c not in catalogo})
    coerenti = diverse = 0
    for m in analisi.minacce:
        vuln = [voci[c] for c in m.controlli if c in voci]
        calcolato = residuo(m.rischio_inerente, max(vuln) if vuln else None)
        if m.residuo is None or calcolato is None:
            continue
        if calcolato == m.residuo:
            coerenti += 1
        else:
            diverse += 1
    return sconosciuti, coerenti, diverse


def _data_it(testo):
    try:
        return datetime.strptime(testo, "%d/%m/%Y").date() if testo else None
    except ValueError:
        return None


@transaction.atomic
def scrivi_rischi(analisi, revisione, *, origine: str) -> None:
    """Sostituisce minacce e scenari OT della revisione con quelli letti dal MOD.165."""
    controlli = {c.codice: c for c in ControlloIso27002.objects.all()}
    revisione.minacce.all().delete()
    revisione.scenari_ot.all().delete()
    if analisi.soglia:
        revisione.soglia_rischio = analisi.soglia
        revisione.origine = (revisione.origine or origine)[:255]
        revisione.save(update_fields=["soglia_rischio", "origine", "updated_at"])
    for ordine, m in enumerate(analisi.minacce, start=1):
        riga = RischioMinaccia.objects.create(
            revisione=revisione, ordine=ordine * 10, gruppo=m.gruppo[:100], agente=m.agente[:150],
            minaccia=(m.minaccia or m.agente or "Minaccia")[:255], rischio_inerente=m.rischio_inerente,
            residuo_registrato=m.residuo,
        )
        riga.controlli.set([controlli[c] for c in m.controlli if c in controlli])
    for s in analisi.scenari_ot:
        scenario = ScenarioRischioOT.objects.create(
            revisione=revisione, codice=s.codice[:20], scenario=s.scenario, minacce=s.minacce,
            misure=s.misure, rischio_inerente=s.rischio_inerente,
            vulnerabilita_attesa=s.vulnerabilita_attesa if s.vulnerabilita_attesa in range(5) else None,
            azioni=s.azioni, opzione=s.opzione[:120], responsabile=s.responsabile[:150],
            scadenza=_data_it(s.scadenza), stato=s.stato[:80], riferimenti=s.riferimenti,
        )
        scenario.controlli.set([controlli[c] for c in s.controlli.split() if c in controlli])
    for codice, valore in analisi.vulnerabilita_attese.items():
        revisione.voci.filter(controllo__codice=codice, vulnerabilita_attesa__isnull=True).update(
            vulnerabilita_attesa=valore)
