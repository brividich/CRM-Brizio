"""Indicatori MT CN 13 rilevati da soli ogni mese dai dati del portale.

Il calcolo non sta qui: ogni indicatore è un numero già mostrato in un report di Report
conformità, letto con le stesse regole e correzioni. Così indicatore, report e verbale di
riesame non possono dire cose diverse. Il target lo decide l'azienda: senza target
l'indicatore si rileva ma non ha giudizio.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from ..models import IndicatoreSGI, MisuraIndicatore, Processo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Voce:
    codice: str
    nome: str
    report: str
    etichetta: str
    unita: str
    verso: str
    processo: str


CATALOGO: tuple[Voce, ...] = (
    Voce("HR-FORM", "Copertura della formazione obbligatoria", "competenze", "Copertura formazione obbligatoria", "%", "MIN", "PRC-HR"),
    Voce("HR-SCAD", "Formazione scaduta", "competenze", "Formazione scaduta", "", "MAX", "PRC-HR"),
    Voce("HR-QUAL", "Qualifiche scadute", "competenze", "Qualifiche scadute", "", "MAX", "PRC-HR"),
    Voce("INF-MAN", "Rispetto del piano di manutenzione", "manutenzione", "Rispetto del piano", "%", "MIN", "PRC-INF"),
    Voce("INF-VER", "Verifiche periodiche scadute o senza data", "verifiche-periodiche", "Scadute / senza data", "", "MAX", "PRC-INF"),
    Voce("INF-BCK", "Backup riusciti", "sicurezza-it", "Backup riusciti", "%", "MIN", "PRC-INF"),
    Voce("INF-VUL", "Vulnerabilità critiche aperte", "sicurezza-it", "Vulnerabilità critiche aperte", "", "MAX", "PRC-INF"),
    Voce("DOC-VIS", "Prese visione in ritardo", "presa-visione", "In ritardo", "", "MAX", "PRC-DOC"),
    Voce("AUD-PRG", "Rispetto del programma di audit", "audit-interni", "Rispetto programma", "%", "MIN", "PRC-AUD"),
    Voce("AUD-RIT", "Voci OFI / NC oltre la data di chiusura", "registro-nc-ofi", "Oltre la data di chiusura", "", "MAX", "PRC-AUD"),
    Voce("AUD-GIO", "Giorni medi di chiusura OFI / NC", "registro-nc-ofi", "Giorni medi di chiusura", "gg", "MAX", "PRC-AUD"),
    Voce("APP-VAL", "Fornitori mai valutati", "albo-fornitori", "Mai valutati", "", "MAX", "PRC-APP"),
    Voce("SIC-INF", "Infortuni nel mese", "eventi-sicurezza", "Infortuni", "", "MAX", "PRC-GOV"),
    Voce("SIC-APE", "Eventi di sicurezza non chiusi dall'RSPP", "eventi-sicurezza", "Non chiusi dall'RSPP", "", "MAX", "PRC-GOV"),
)
PER_CODICE = {v.codice: v for v in CATALOGO}


def assicura_catalogo() -> int:
    """Crea gli indicatori mancanti, senza target; quelli già presenti restano come l'azienda li ha impostati."""
    presenti = set(IndicatoreSGI.objects.values_list("codice", flat=True))
    processi = dict(Processo.objects.filter(attivo=True).values_list("codice", "pk"))
    nuovi = [IndicatoreSGI(codice=v.codice, nome=v.nome, unita=v.unita, verso=v.verso,
                           processo_id=processi.get(v.processo))
             for v in CATALOGO if v.codice not in presenti]
    IndicatoreSGI.objects.bulk_create(nuovi)
    return len(nuovi)


def numero(valore) -> Decimal | None:
    """Il numero di una tessera di report («87%», «1.234», «12,5»); None se non è un dato («n/d»)."""
    if isinstance(valore, bool) or valore is None:
        return None
    if isinstance(valore, (int, float, Decimal)):
        return Decimal(str(valore))
    testo = str(valore).replace("%", "").strip()
    if not re.fullmatch(r"-?\d[\d.]*(,\d+)?", testo):
        return None
    if "," in testo or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", testo):
        testo = testo.replace(".", "").replace(",", ".")
    try:
        return Decimal(testo)
    except InvalidOperation:
        return None


def mese_precedente(oggi: date | None = None) -> tuple[date, date]:
    fine = (oggi or timezone.localdate()).replace(day=1) - timedelta(days=1)
    return fine.replace(day=1), fine


def rileva(oggi: date | None = None) -> dict:
    """Misura l'ultimo mese concluso. Rilanciarla aggiorna i valori e lascia i commenti."""
    from report_conformita.corrections import corrected_result
    from report_conformita.registry import ReportParams, get_report

    oggi = oggi or timezone.localdate()
    assicura_catalogo()
    dal, al = mese_precedente(oggi)
    attivi = [i for i in IndicatoreSGI.objects.filter(attivo=True) if i.codice in PER_CODICE]
    risultati: dict[str, dict | None] = {}
    esito = {"rilevati": 0, "senza_dato": 0}
    for indicatore in attivi:
        voce = PER_CODICE[indicatore.codice]
        if voce.report not in risultati:
            definizione = get_report(voce.report)
            try:
                with transaction.atomic():
                    risultato = corrected_result(definizione, ReportParams(date_from=dal, date_to=al, today=oggi))
                risultati[voce.report] = {k.label: k.value for k in risultato.kpis}
            except Exception:
                logger.exception("indicatori SGI: report %s non calcolabile", voce.report)
                risultati[voce.report] = None
        tessere = risultati[voce.report]
        valore = numero(tessere.get(voce.etichetta)) if tessere else None
        MisuraIndicatore.objects.update_or_create(
            indicatore=indicatore, periodo_da=dal,
            defaults={"periodo_a": al, "valore": valore, "target": indicatore.target, "verso": indicatore.verso,
                      "rilevata_il": timezone.now()})
        esito["rilevati" if valore is not None else "senza_dato"] += 1
    return esito


def quadro(mesi: int = 12) -> list[dict]:
    """Indicatori attivi con l'ultima misura, la precedente e l'andamento."""
    out = []
    for i in IndicatoreSGI.objects.filter(attivo=True).select_related("processo").prefetch_related("misure"):
        misure = list(i.misure.all())[:mesi]
        ultima = misure[0] if misure else None
        out.append({"indicatore": i, "ultima": ultima, "precedente": misure[1] if len(misure) > 1 else None,
                    "storico": list(reversed(misure)),
                    "da_commentare": bool(ultima and ultima.raggiunto is False and not ultima.commento.strip())})
    return out


def testo_valore(valore, unita: str = "") -> str:
    if valore is None:
        return "n/d"
    testo = f"{valore.normalize():f}".replace(".", ",")
    return f"{testo}{'%' if unita == '%' else f' {unita}' if unita else ''}"


def per_riesame(dal: date, al: date) -> dict | None:
    """Blocco per il verbale: l'ultima misura di ogni indicatore dentro il periodo del riesame."""
    ultime: dict[int, MisuraIndicatore] = {}
    for m in (MisuraIndicatore.objects.filter(indicatore__attivo=True, periodo_a__gte=dal, periodo_a__lte=al)
              .select_related("indicatore").order_by("indicatore__codice", "periodo_a")):
        ultime[m.indicatore_id] = m
    if not ultime:
        return None
    toni = {True: "ok", False: "danger", None: ""}
    return {"slug": "", "titolo": "Indicatori di processo (MT CN 13)", "errore": False, "kpi": [
        {"label": f"{m.indicatore.nome} ({m.periodo_a:%m/%Y})"
                  + (f", target {testo_valore(m.target, m.indicatore.unita)}" if m.target is not None else ""),
         "value": testo_valore(m.valore, m.indicatore.unita), "tone": toni[m.raggiunto]} for m in ultime.values()]}
