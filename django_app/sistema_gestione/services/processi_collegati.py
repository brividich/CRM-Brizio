"""Eventi degli altri moduli attribuiti ai processi del catalogo SGI.

Un evento (non conformità di produzione, incidente, suggerimento, incidente informatico) va a
un processo in quest'ordine: correzione sulla singola voce (``AssegnazioneProcesso``), regola
sul suo reparto, area o tipo (``RegolaProcesso``). Senza corrispondenza resta «da collegare»:
nessuna attribuzione indovinata finisce nei conteggi. I dati si leggono soltanto, gli originali
non cambiano; qui non escono mai nomi di persone.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

from django.apps import apps
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from ..models import AssegnazioneProcesso, Processo, RegolaProcesso

GIORNI = 730  # stessa finestra dei rilievi nella priorità degli audit


@dataclass
class Evento:
    fonte: str
    pk: int
    data: date | None
    titolo: str
    dettaglio: str
    chiavi: tuple[str, ...]
    aperto: bool
    grave: bool
    url: str
    processo_id: int | None = None
    come: str = ""  # "voce", "regola" oppure "" (da collegare)
    proposta_id: int | None = None


def normalizza(testo) -> str:
    return re.sub(r"\s+", " ", str(testo or "")).strip().casefold()[:150]


def _chiavi(*testi) -> tuple[str, ...]:
    return tuple(dict.fromkeys(k for k in (normalizza(t) for t in testi) if k))


def _url(nome: str, *args) -> str:
    try:
        return reverse(nome, args=args)
    except NoReverseMatch:
        return ""


def _giorno(valore) -> date | None:
    if valore is None:
        return None
    if hasattr(valore, "hour"):
        return timezone.localtime(valore).date() if timezone.is_aware(valore) else valore.date()
    return valore


# --- Lettura delle fonti ------------------------------------------------------------

def _nc(dal: date) -> list[Evento]:
    modello = apps.get_model("anomalie", "AnomaliaNC")
    out = []
    for nc in modello.objects.filter(created_at__date__gte=dal).prefetch_related("schede__reparto").order_by("-pk"):
        schede = list(nc.schede.all())
        reparti = [s.reparto.nome for s in schede if s.reparto_id]
        origini = [s.get_origine_display() for s in schede if s.origine]
        out.append(Evento(
            "nc", nc.pk, _giorno(nc.created_at), nc.protocollo,
            " · ".join(p for p in (f"OP {nc.op_titolo}", nc.part_number, nc.get_stato_display()) if p),
            _chiavi(*reparti, *origini), not nc.is_chiusa, True, _url("anomalie_nc_dettaglio", nc.pk)))
    return out


def _incidenti(dal: date) -> list[Evento]:
    modello = apps.get_model("rilevazione_incidenti", "RilevazioneIncidente")
    return [Evento(
        "incidente", r.pk, _giorno(r.data_segnalazione), r.get_tipo_evento_display(), r.reparto,
        _chiavi(r.reparto), not r.chiusura_rspp, r.tipo_evento == "incidente",
        _url("rilevazione_incidenti:dettaglio", str(r.pk)))
        for r in modello.objects.filter(data_segnalazione__date__gte=dal).order_by("-data_segnalazione")]


def _suggerimenti(dal: date) -> list[Evento]:
    modello = apps.get_model("suggestion_corner", "SuggestionCorner")
    out = []
    for s in (modello.objects.filter(data_segnalazione__gte=dal)
              .select_related("reparto_destinazione", "area_destinazione").order_by("-data_segnalazione", "-pk")):
        area = s.area_destinazione.nome if s.area_destinazione_id else ""
        reparto = s.reparto_destinazione.nome if s.reparto_destinazione_id else ""
        out.append(Evento(
            "suggerimento", s.pk, s.data_segnalazione, f"SC#{s.pk}", (s.opportunity or "").strip()[:140],
            _chiavi(area, reparto, s.processo_libero), s.stato != "CHIUSA", False,
            _url("suggestion_corner:dettaglio", s.pk)))
    return out


def _soc(dal: date) -> list[Evento]:
    modello = apps.get_model("security", "SecurityIncident")
    return [Evento(
        "soc", i.pk, _giorno(i.detected_at), i.code or f"#{i.pk}", i.get_category_display(),
        _chiavi(i.get_category_display()), i.status not in {"resolved", "closed"}, bool(i.is_significant),
        _url("security:incident_detail", i.pk))
        for i in modello.objects.filter(detected_at__date__gte=dal).order_by("-detected_at")]


_LETTORI: dict[str, Callable[[date], list[Evento]]] = {
    "nc": _nc, "incidente": _incidenti, "suggerimento": _suggerimenti, "soc": _soc,
}
NOMI = dict(RegolaProcesso.FONTE_CHOICES)


# --- Attribuzione -------------------------------------------------------------------

def eventi(fonti=None, oggi: date | None = None) -> list[Evento]:
    """Eventi degli ultimi 24 mesi con il loro processo (o senza, se da collegare)."""
    dal = (oggi or timezone.localdate()) - timedelta(days=GIORNI)
    fonti = [f for f in (fonti or _LETTORI) if f in _LETTORI]
    regole = {(r.fonte, r.testo): r.processo_id for r in RegolaProcesso.objects.filter(fonte__in=fonti)}
    singole = {(a.fonte, a.oggetto_id): a.processo_id for a in AssegnazioneProcesso.objects.filter(fonte__in=fonti)}
    out = []
    for fonte in fonti:
        for e in _LETTORI[fonte](dal):
            if (fonte, e.pk) in singole:
                e.processo_id, e.come = singole[(fonte, e.pk)], "voce"
            else:
                # Reparti diversi che portano a processi diversi: caso dubbio, decide una persona.
                trovati = _processi_da_regole(fonte, e.chiavi, regole)
                if len(trovati) == 1:
                    e.processo_id, e.come = trovati.pop(), "regola"
            out.append(e)
    return out


def _processi_da_regole(fonte: str, chiavi, regole) -> set:
    return {regole[(fonte, k)] for k in chiavi if (fonte, k) in regole}


def conteggi_per_processo(elenco: list[Evento]) -> dict[int, dict]:
    """{processo: {fonte: {totale, aperti, gravi}}} dei soli eventi attribuiti."""
    out: dict[int, dict] = {}
    for e in elenco:
        if not e.processo_id:
            continue
        c = out.setdefault(e.processo_id, {}).setdefault(e.fonte, {"totale": 0, "aperti": 0, "gravi": 0})
        c["totale"] += 1
        c["aperti"] += int(e.aperto)
        c["gravi"] += int(e.grave)
    return out


# --- Proposte: da confermare, mai applicate da sole -----------------------------------

NON_PERTINENTE = "-"
# (parole intere o frasi, codice del processo). Reparti ambigui (logistica, imballaggio,
# controllo qualità) restano senza proposta.
_PAROLE: tuple[tuple[tuple[str, ...], str], ...] = (
    (("in itinere",), NON_PERTINENTE),
    (("fornitore", "fornitori", "terzisti", "terzista", "lavorazione esterna"), "PRC-APP"),
    (("ut", "uff. tecnico", "ufficio tecnico", "ingegneria"), "PRC-ING"),
    (("manutenzione",), "PRC-INF"),
    (("audit",), "PRC-AUD"),
    (("hr", "training", "impiego", "onboarding", "formazione"), "PRC-HR"),
    (("documentate", "rrecords", "records", "etichettatura", "classificazione"), "PRC-DOC"),
    (("adeguamento normativo", "requisiti legali", "miglioramento continuo", "tisax"), "PRC-GOV"),
    (("patch", "mail", "crittografia", "business continuity", "sicurezza fisica", "dispositivi",
      "sicurezza informazioni", "malware", "phishing", "accesso non autorizzato", "account compromesso", "dos",
      "vulnerabilità", "configurazione", "guasto hardware", "perdita di dati"), "PRC-INF"),
    (("cnc", "cn5", "torni", "frese", "aggiustaggio", "montaggio", "agg", "mont", "p.pressione", "condotti",
      "mascheratura", "marcatura", "produzione"), "PRC-PRD"),
)


def proposta_codice(testo: str) -> str:
    """Codice del processo suggerito dal testo, ``-`` se non pertinente, vuoto se nessuna o più di una."""
    testo = normalizza(testo)
    for parole, codice in _PAROLE:
        if any(re.search(rf"(?<!\w){re.escape(p)}(?!\w)", testo) for p in parole):
            return codice
    return ""


def _valore_proposto(testo: str, per_codice: dict[str, int]) -> str:
    codice = proposta_codice(testo)
    if codice == NON_PERTINENTE:
        return NON_PERTINENTE
    return str(per_codice.get(codice, "")) if codice else ""


def da_collegare(oggi: date | None = None) -> dict:
    """``{chiavi, singoli, tutti}``: reparti senza regola (con proposta) e voci da decidere una per una."""
    elenco = eventi(oggi=oggi)
    per_codice = dict(Processo.objects.filter(attivo=True).values_list("codice", "pk"))
    con_regola = set(RegolaProcesso.objects.values_list("fonte", "testo"))
    chiavi: dict[tuple[str, str], dict] = {}
    singoli = []
    for e in elenco:
        if e.come:
            continue
        nuove = [k for k in e.chiavi if (e.fonte, k) not in con_regola]
        if not nuove:  # nessun reparto scritto, oppure regole in contrasto fra loro
            singoli.append(e)
            continue
        for k in nuove:
            riga = chiavi.setdefault((e.fonte, k), {
                "fonte": e.fonte, "nome_fonte": NOMI[e.fonte], "testo": k, "n": 0,
                "proposta": _valore_proposto(k, per_codice)})
            riga["n"] += 1
    return {"chiavi": sorted(chiavi.values(), key=lambda r: (r["fonte"], -r["n"], r["testo"])),
            "singoli": singoli, "tutti": elenco}


def voci_ofi_da_collegare() -> list[dict]:
    """Voci del Registro OFI senza processo del catalogo, con la proposta ricavata dal testo."""
    from gestione_specifiche.models import RegistroOFI

    per_codice = dict(Processo.objects.filter(attivo=True).values_list("codice", "pk"))
    return [{"voce": v, "proposta": _valore_proposto(v.processo, per_codice).replace(NON_PERTINENTE, "")}
            for v in RegistroOFI.objects.filter(processo_sgi__isnull=True).order_by("numero")]
