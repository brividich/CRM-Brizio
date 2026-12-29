"""Nuovo audit a partire da uno precedente ed esiti dell'audit precedente.

Gli esiti non si copiano mai: si riportano le checklist (nella revisione attiva) e le domande
aggiuntive, e nella verifica si consulta com'era andata l'ultima volta e se il requisito è cambiato.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Q

from ..models import Audit, AuditEsito
from .checklist_norme import argomenti_attivi, modelli_per_audit

NORME = ("en9100", "iso45001", "iso14001", "iso27001", "pdr125")
ANNI_PRECEDENTI = 3
# Cosa, se cambia, rende il requisito diverso dall'audit precedente.
_CONFRONTO = ("specifica", "requisito", "domanda", "evidenza_richiesta", "criterio")


def dati_iniziali(precedente: Audit) -> dict:
    """Valori proposti nel piano: ambito, norme e team; mai date, criteri storici o esiti."""
    return {
        **{c: getattr(precedente, c) for c in (*NORME, "tipo", "modulo", "part145", "lead_auditor", "esclusioni", "sede",
                                               "durata_stimata", "checklist_norme", "metodo_intervista",
                                               "metodo_esame_documenti", "metodo_osservazione_diretta",
                                               "metodo_verifica_evidenze")},
        "auditor": list(precedente.auditor.values_list("pk", flat=True)),
        "processi_catalogo": list(precedente.processi_catalogo.values_list("pk", flat=True)),
        "checklist_argomenti": [m.pk for m in _argomenti(precedente)[0]],
        "ripresa_da": precedente.pk,
    }


def _argomenti(precedente: Audit) -> tuple[list, list[str]]:
    """Revisioni attive delle checklist per argomento usate; e i titoli di quelle senza."""
    attive = {m.codice: m for m in argomenti_attivi()}
    usate = list(precedente.checklist_argomenti.all())
    return [attive[m.codice] for m in usate if m.codice in attive], [m.titolo for m in usate if m.codice not in attive]


def riprendi(audit: Audit) -> list[str]:
    """Riporta checklist per argomento e domande aggiuntive di ``ripresa_da``. Ritorna i titoli non ripresi."""
    precedente = audit.ripresa_da
    scelti, non_attive = _argomenti(precedente)
    # Una sola revisione per checklist: quella già scelta nel piano vale.
    codici = set(audit.checklist_argomenti.values_list("codice", flat=True))
    audit.checklist_argomenti.add(*[m for m in scelti if m.codice not in codici])
    sezioni = {(m.codice, s.codice): s for m in modelli_per_audit(audit) for s in m.sezioni.all()}
    processi = set(audit.processi_catalogo.values_list("pk", flat=True))
    # Cambiando l'audit di partenza le domande riprese e mai compilate dell'altro se ne vanno.
    gia = set()
    for e in audit.esiti.filter(domanda__isnull=True, modello_processo__isnull=True).prefetch_related("allegati"):
        origine = e.domanda_snapshot.get("ripresa_di")
        if not origine:
            continue
        if e.domanda_snapshot.get("ripresa_audit") == precedente.pk:
            gia.add(origine)
        elif not (e.versione or e.esito or e.evidenze or e.allegati.all()):
            e.delete()
    nuove = []
    for e in precedente.esiti.filter(domanda__isnull=True, modello_processo__isnull=True).select_related("sezione__modello"):
        if e.pk in gia or e.domanda_snapshot.get("followup_di"):
            continue
        sezione = sezioni.get((e.sezione.modello.codice, e.sezione.codice)) if e.sezione_id else None
        processo_id = e.processo_id if e.processo_id in processi else None
        nuove.append(AuditEsito(
            audit=audit, sezione=sezione, processo_id=processo_id, strutturato=True,
            punti_aggiuntivi=e.punti[:100], testo_aggiuntivo=e.testo,
            domanda_snapshot={"domanda": e.testo, "punti": e.punti, "criterio": e.domanda_snapshot.get("criterio", ""),
                              "processo": e.domanda_snapshot.get("processo", "") if processo_id else "",
                              "revisione": e.domanda_snapshot.get("revisione", "-"),
                              "ripresa_di": e.pk, "ripresa_audit": precedente.pk}))
    AuditEsito.objects.bulk_create(nuove)
    return non_attive


def _norm(valore) -> str:
    return " ".join(str(valore or "").split()).casefold()


def _origine(esito: AuditEsito):
    """Da quale lista viene la domanda e in quale punto: la revisione non conta."""
    if esito.domanda_id:
        sezione = esito.domanda.sezione
        return f"norma:{sezione.modello.codice}", (sezione.codice, _norm(esito.punti))
    if esito.modello_processo_id:
        return f"processo:{esito.modello_processo.processo_id}", esito.modello_processo_id
    return None, None


def _cambiato(esito: AuditEsito, prima: AuditEsito) -> bool:
    ora, allora = esito.domanda_snapshot, prima.domanda_snapshot
    # Un campo che l'audit di allora non registrava non è un requisito cambiato.
    return any(c in allora and _norm(ora.get(c)) != _norm(allora[c]) for c in _CONFRONTO) or _norm(esito.testo) != _norm(prima.testo)


def precedenti(audit: Audit) -> dict[int, dict]:
    """Per ogni verifica: ``esito`` dell'ultimo audit con la stessa lista e ``cambio`` (""/modificata/nuova).

    Si guarda l'ultimo audit chiuso prima di questo, oppure quello da cui è stato ripreso."""
    correnti = list(audit.esiti.select_related("domanda__sezione__modello", "modello_processo"))
    liste: dict[str, list] = {}
    risultato: dict[int, dict] = {}
    riprese = {}
    for e in correnti:
        lista, punto = _origine(e)
        if lista:
            liste.setdefault(lista, []).append((e, punto))
        elif e.domanda_snapshot.get("ripresa_di"):
            riprese[e.domanda_snapshot["ripresa_di"]] = e
    codici = [c.split(":", 1)[1] for c in liste if c.startswith("norma:")]
    processi = [int(c.split(":", 1)[1]) for c in liste if c.startswith("processo:")]
    if not (codici or processi or riprese):
        return {}
    ammessi = Q(audit__stato=Audit.STATO_CHIUSO, audit__data_inizio__lt=audit.data_inizio,
                audit__data_inizio__gte=audit.data_inizio - timedelta(days=ANNI_PRECEDENTI * 365))
    if audit.ripresa_da_id:
        ammessi |= Q(audit_id=audit.ripresa_da_id)
    passati = AuditEsito.objects.filter(ammessi).exclude(audit=audit).filter(
        Q(domanda__sezione__modello__codice__in=codici) | Q(modello_processo__processo_id__in=processi)
        | Q(audit_id=audit.ripresa_da_id, domanda__isnull=True, modello_processo__isnull=True),
    ).select_related("audit", "ofi", "domanda__sezione__modello", "modello_processo").order_by("-audit__data_inizio", "-audit_id")
    ultimo: dict[str, int] = {}
    per_punto: dict[tuple, list] = {}
    for p in passati:
        lista, punto = _origine(p)
        if lista is None:
            if p.pk in riprese:
                risultato[riprese[p.pk].pk] = {"esito": p, "cambio": ""}
            continue
        if ultimo.setdefault(lista, p.audit_id) == p.audit_id:
            per_punto.setdefault((lista, punto), []).append(p)
    for lista, voci in liste.items():
        if lista not in ultimo:
            continue
        per_ora: dict = {}
        for e, punto in voci:
            per_ora.setdefault(punto, []).append(e)
        for punto, ora in per_ora.items():
            prima = list(per_punto.get((lista, punto), []))
            sospese = []
            for e in ora:  # prima le domande con lo stesso testo
                uguale = next((p for p in prima if _norm(p.testo) == _norm(e.testo)), None)
                if uguale is None:
                    sospese.append(e)
                    continue
                prima.remove(uguale)
                risultato[e.pk] = {"esito": uguale, "cambio": "modificata" if _cambiato(e, uguale) else ""}
            for e in sospese:
                # Testo diverso: è la stessa domanda riscritta solo se sul punto ne resta una sola per parte.
                if len(sospese) == 1 and len(prima) == 1:
                    risultato[e.pk] = {"esito": prima[0], "cambio": "modificata"}
                else:
                    risultato[e.pk] = {"esito": None, "cambio": "nuova"}
    return risultato
