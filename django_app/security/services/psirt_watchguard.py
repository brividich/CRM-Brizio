"""Avvisi di sicurezza del PSIRT WatchGuard (feed RSS pubblico) confrontati con le versioni installate.

Ogni mattina (lettura ``psirt_watchguard``, interruttore ``psirt.watchguard.attivo`` spento di default):

1. legge il feed ``https://psirt.watchguard.com/feeds/rss.xml``;
2. per ogni avviso nuovo apre la pagina di dettaglio e ne legge gravità/CVSS e la tabella «Product
   status» (prodotto, piattaforma, versioni colpite e non colpite);
3. confronta le versioni colpite con quelle installate: Fireware dei Firebox monitorati in Contatori
   IT (firmware della partizione attiva) e agente WatchGuard dei PC (``WatchGuardDispositivo.agente``);
4. salva ogni avviso in ``contatori.AdvisoryWatchGuard`` (applicabile / non applicabile / da
   verificare) e, quando un avviso inizia a colpire una versione installata, manda un evento al SOC
   (gravità dal CVSS); quando non la colpisce più (aggiornamento fatto) l'evento di rientro chiude l'alert.

Feed e pagine sono **dati non fidati**: XML letto con ``defusedxml`` (se manca: niente DOCTYPE/ENTITY e
dimensione limitata), HTML letto con il parser della libreria standard, link accettati solo verso
psirt.watchguard.com, testi troncati. Quando la pagina non si legge in modo affidabile l'avviso resta
«da verificare»: niente viene inventato. Gli avvisi già valutati non si riscaricano; ogni giro però
ricontrolla quelli applicabili o da verificare contro le versioni installate del momento.
"""
from __future__ import annotations

import html
import logging
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlparse

from django.utils import timezone

logger = logging.getLogger(__name__)

FEED_URL = "https://psirt.watchguard.com/feeds/rss.xml"
HOST = "psirt.watchguard.com"
USER_AGENT = "NOVICROM-HUB-SOC/1.0 (psirt watchguard)"
TIMEOUT = 20
MAX_BYTES = 2_000_000
MAX_PAGINE_PER_GIRO = 60
RIVALUTA_GIORNI = 400
SOURCE_NAME = "WatchGuard PSIRT"
EVENTO = "psirt_watchguard"
_CODICE = re.compile(r"^/((?:CVE-\d{4}-\d{4,7})|(?:WGSA-\d{4}-\d{3,6}))/?$", re.IGNORECASE)
_CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)
_VINCOLO = re.compile(r"^\s*(>=|<=|>|<|=)?\s*([0-9][0-9A-Za-z._-]*)\s*$")


class PsirtError(Exception):
    pass


# --- rete --------------------------------------------------------------------------------------

def _scarica(url: str) -> bytes:
    """GET con limiti; solo https verso psirt.watchguard.com. I test lo sostituiscono (rete bloccata)."""
    parti = urlparse(url)
    if parti.scheme != "https" or parti.hostname != HOST:
        raise PsirtError("indirizzo fuori da psirt.watchguard.com")
    import requests

    try:
        with requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, stream=True,
                          allow_redirects=False) as r:
            if r.status_code != 200:
                raise PsirtError(f"psirt.watchguard.com ha risposto {r.status_code}")
            dati = b""
            for blocco in r.iter_content(65536):
                dati += blocco
                if len(dati) > MAX_BYTES:
                    raise PsirtError("risposta troppo grande")
            return dati
    except requests.RequestException as exc:
        raise PsirtError(f"psirt.watchguard.com non raggiungibile ({type(exc).__name__})") from exc


# --- feed RSS ----------------------------------------------------------------------------------

def _xml(dati: bytes):
    try:
        from defusedxml.ElementTree import fromstring  # type: ignore[import-not-found]
    except ImportError:
        from xml.etree.ElementTree import fromstring  # noqa: S405 - protetto dai controlli sotto

        if len(dati) > MAX_BYTES or b"<!DOCTYPE" in dati.upper() or b"<!ENTITY" in dati.upper():
            raise PsirtError("feed con DOCTYPE/ENTITY o troppo grande: rifiutato")
    try:
        return fromstring(dati)
    except Exception as exc:  # noqa: BLE001 - ParseError, DefusedXmlException…
        raise PsirtError(f"feed non leggibile ({type(exc).__name__})") from exc


def codice_da_link(link: str) -> str:
    parti = urlparse((link or "").strip())
    if parti.scheme != "https" or parti.hostname != HOST:
        return ""
    trovato = _CODICE.match(parti.path or "")
    return trovato.group(1).upper() if trovato else ""


def leggi_feed(dati: bytes) -> list[dict]:
    """``[{"codice", "titolo", "url", "pubblicata_il"}]`` dal feed, solo voci con link valido."""
    radice = _xml(dati)
    out = []
    for item in radice.iter("item"):
        link = (item.findtext("link") or item.findtext("guid") or "").strip()
        codice = codice_da_link(link)
        if not codice:
            continue
        titolo = " ".join((item.findtext("title") or "").split())
        try:
            pubblicata = parsedate_to_datetime((item.findtext("pubDate") or "").strip())
        except (TypeError, ValueError, IndexError):
            pubblicata = None
        out.append({"codice": codice, "titolo": titolo[:300] or codice, "url": f"https://{HOST}/{codice}",
                    "pubblicata_il": pubblicata})
    return out


# --- pagina di dettaglio -------------------------------------------------------------------------

class _Pagina(HTMLParser):
    """Estrae CVSS, gravità, CVE e la tabella ``pstatus`` (Product status) di un avviso."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cvss = ""
        self.gravita = ""
        self.cve = set()
        self.righe = []          # [{"prodotto", "piattaforma", "colpite", "non_colpite"}]
        self._prodotto = ""
        self._cella = None       # classe della cella aperta
        self._testo = []
        self._in_sevlabel = 0
        self._in_sevnum = False
        self._num = []
        self._riga = None
        self.tabella = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classi = (a.get("class") or "").split()
        if tag == "article" and a.get("data-cve-id"):
            self.cve.add(a["data-cve-id"].strip().upper())
        if tag == "table" and "pstatus" in classi:
            self.tabella = True
        if tag == "span" and "sevlabel" in classi:
            self._in_sevlabel = 1
            self._testo = []
        elif tag == "span" and self._in_sevlabel:
            self._in_sevlabel += 1
            if "sevnum" in classi:
                self._in_sevnum = True
                self._num = []
        if tag == "tr" and self.tabella and "ps-sub" in classi:
            self._riga = {"prodotto": self._prodotto, "piattaforma": "", "colpite": "", "non_colpite": ""}
        if tag == "td" and self.tabella:
            for nome in ("ps-prod", "ps-plat", "ps-aff", "ps-naff"):
                if nome in classi:
                    self._cella = nome
                    self._testo = []

    def handle_endtag(self, tag):
        if tag == "span" and self._in_sevlabel:
            if self._in_sevnum:
                self.cvss = "".join(self._num).strip()
                self._in_sevnum = False
            self._in_sevlabel -= 1
            if self._in_sevlabel == 0 and not self.gravita:
                self.gravita = (self._testo[0] if self._testo else "").strip()[:20]
        if tag == "td" and self._cella:
            testo = " ".join("".join(self._testo).split())[:300]
            if self._cella == "ps-prod":
                self._prodotto = testo
            elif self._riga is not None:
                campo = {"ps-plat": "piattaforma", "ps-aff": "colpite", "ps-naff": "non_colpite"}[self._cella]
                self._riga[campo] = testo
            self._cella = None
        if tag == "tr" and self._riga is not None:
            self.righe.append(self._riga)
            self._riga = None
        if tag == "table":
            self.tabella = False

    def handle_data(self, data):
        if self._in_sevnum:
            self._num.append(data)
        elif self._cella or self._in_sevlabel:
            self._testo.append(data)
        for cve in _CVE.findall(data or ""):
            self.cve.add(cve.upper())


def leggi_pagina(testo_html: str) -> dict:
    """Dati dell'avviso; ``affidabile`` False se manca la tabella delle versioni o non si capisce."""
    p = _Pagina()
    try:
        p.feed(testo_html[:MAX_BYTES])
        p.close()
    except Exception:  # noqa: BLE001 - HTML imprevisto: l'avviso resta da verificare
        return {"affidabile": False, "motivo": "pagina dell'avviso non leggibile", "prodotti": [], "cvss": None,
                "gravita": "", "cve": []}
    try:
        cvss = Decimal(p.cvss) if p.cvss else None
        if cvss is not None and not (Decimal(0) <= cvss <= Decimal(10)):
            cvss = None
    except InvalidOperation:
        cvss = None
    prodotti = [r for r in p.righe if r["prodotto"] and (r["colpite"] or r["non_colpite"])]
    affidabile = bool(prodotti) and all(intervalli(r["colpite"]) is not None for r in prodotti)
    return {"affidabile": affidabile, "motivo": "" if affidabile else "tabella delle versioni assente o non riconosciuta",
            "prodotti": prodotti, "cvss": cvss, "gravita": html.unescape(p.gravita), "cve": sorted(p.cve)[:20]}


def intervalli(testo: str):
    """«>= 2025.1, < 2026.5, >= 12.0, < 12.12.5» → [(">=", "2025.1", "<", "2026.5"), …]; None se illeggibile.

    Ogni ``>=``/``>`` apre un intervallo, ``<``/``<=`` lo chiude, ``=`` è una versione sola. Vuoto = nessuna.
    """
    testo = html.unescape(testo or "").strip()
    if not testo or testo in ("—", "-", "n/a"):
        return []
    out, aperto = [], None
    for pezzo in testo.split(","):
        if not pezzo.strip():
            continue
        trovato = _VINCOLO.match(pezzo)
        if not trovato:
            return None
        op, versione = trovato.group(1) or "=", trovato.group(2)
        if op in (">=", ">"):
            if aperto:
                out.append(aperto)
            aperto = (op, versione, "", "")
        elif op in ("<", "<="):
            out.append((aperto[0], aperto[1], op, versione) if aperto else ("", "", op, versione))
            aperto = None
        else:
            if aperto:
                out.append(aperto)
                aperto = None
            out.append(("=", versione, "", ""))
    if aperto:
        out.append(aperto)
    return out


def colpita(versione: str, regole) -> bool | None:
    """True/False se ``versione`` cade in uno degli intervalli; None se il confronto non è affidabile."""
    from security.services.versioning import compare

    incerto = False
    for op_basso, basso, op_alto, alto in regole:
        if op_basso == "=":
            c = compare(versione, basso)
            if c is None:
                incerto = True
            elif c == 0:
                return True
            continue
        dentro = True
        if basso and not (basso == "0" and op_basso == ">="):
            c = compare(versione, basso)
            if c is None:
                incerto = True
                continue
            dentro = c > 0 or (c == 0 and op_basso == ">=")
        if dentro and alto:
            c = compare(versione, alto)
            if c is None:
                incerto = True
                continue
            dentro = c < 0 or (c == 0 and op_alto == "<=")
        if dentro:
            return True
    return None if incerto else False


# --- versioni installate -----------------------------------------------------------------------

def _famiglia(prodotto: str) -> str:
    p = (prodotto or "").lower()
    if "fireware" in p:
        return "fireware"
    if "watchguard agent" in p:
        return "agente"
    if any(x in p for x in ("epdr", "endpoint security", "panda", "advanced edr", "epp")):
        return "endpoint"
    return ""


def installati() -> dict:
    """Versioni installate per famiglia: Fireware dei Firebox, agente WatchGuard dei PC (solo conteggi)."""
    from contatori.firebox import e_firebox
    from contatori.models import DispositivoSNMP
    from security.models import WatchGuardDispositivo

    firebox = [d for d in DispositivoSNMP.objects.filter(attivo=True).exclude(firmware="").select_related("profilo_snmp")
               if e_firebox(d)]
    agenti: dict[tuple[str, str], int] = {}
    for versione, sistema in WatchGuardDispositivo.objects.filter(presente=True, gestito=True).exclude(agente="") \
            .values_list("agente", "sistema"):
        chiave = (versione.strip(), _piattaforma_pc(sistema))
        agenti[chiave] = agenti.get(chiave, 0) + 1
    return {"firebox": firebox, "agenti": agenti,
            "endpoint": WatchGuardDispositivo.objects.filter(presente=True, gestito=True).exists()}


def _piattaforma_pc(sistema: str) -> str:
    s = (sistema or "").lower()
    if "windows" in s:
        return "windows"
    if "mac" in s or "os x" in s:
        return "macos"
    if "linux" in s:
        return "linux"
    return ""


def _piattaforma_vale(piattaforma: str, firebox=None, pc: str = "") -> bool:
    p = (piattaforma or "").strip().lower()
    if not p or p in ("default", "all", "any", "tutte"):
        return True
    if firebox is not None:
        modello = f"{firebox.modello} {firebox.sys_description}".lower()
        return any(t.strip() and t.strip() in modello for t in re.split(r"[/,]", p))
    if pc:
        return pc in p or (pc == "macos" and "mac" in p)
    return True


def valuta(prodotti: list, inst: dict) -> tuple[str, str, list]:
    """``(stato, motivo, colpiti)`` di un avviso già letto contro le versioni installate."""
    from contatori.models import AdvisoryWatchGuard as A

    colpiti, incerti, pertinente = [], [], False
    for riga in prodotti:
        famiglia = _famiglia(riga.get("prodotto"))
        regole = intervalli(riga.get("colpite"))
        if not famiglia:
            continue
        if regole is None:
            incerti.append(f"versioni di {riga.get('prodotto')} non leggibili")
            continue
        if famiglia == "fireware":
            for fb in inst["firebox"]:
                if not _piattaforma_vale(riga.get("piattaforma"), firebox=fb):
                    continue
                pertinente = True
                esito = colpita(fb.firmware, regole)
                if esito is None:
                    incerti.append(f"Fireware {fb.firmware} non confrontabile")
                elif esito:
                    colpiti.append({"tipo": "firebox", "id": fb.pk, "nome": fb.nome[:100], "versione": fb.firmware})
        elif famiglia == "agente":
            for (versione, pc), quanti in inst["agenti"].items():
                if not _piattaforma_vale(riga.get("piattaforma"), pc=pc):
                    continue
                pertinente = True
                esito = colpita(versione, regole)
                if esito is None:
                    incerti.append(f"agente {versione} non confrontabile")
                elif esito:
                    colpiti.append({"tipo": "agente", "versione": versione, "pc": quanti})
        elif famiglia == "endpoint" and inst["endpoint"]:
            pertinente = True
            incerti.append(f"{riga.get('prodotto')}: la versione della protezione dei PC non è letta dal portale")
    if colpiti:
        return A.Stato.APPLICABILE, "; ".join(sorted({_descrivi(c) for c in colpiti}))[:300], colpiti
    if incerti:
        return A.Stato.DA_VERIFICARE, "; ".join(dict.fromkeys(incerti))[:300], []
    return A.Stato.NON_APPLICABILE, ("nessuna versione installata è colpita" if pertinente
                                     else "prodotto non presente in azienda"), []


def _descrivi(c: dict) -> str:
    if c["tipo"] == "firebox":
        return f"Firebox {c['nome']} con Fireware {c['versione']}"
    return f"agente WatchGuard {c['versione']} su {c['pc']} PC"


def severita_da_cvss(cvss) -> str:
    if cvss is None:
        return "medium"
    if cvss >= 9:
        return "critical"
    if cvss >= 7:
        return "high"
    if cvss >= 4:
        return "medium"
    return "low"


# --- SOC -----------------------------------------------------------------------------------------

def source():
    from security.models import SecuritySource, SourceType

    src, _ = SecuritySource.objects.get_or_create(name=SOURCE_NAME, defaults={"source_type": SourceType.API,
                                                                             "vendor": "watchguard"})
    return src


def _evento(advisory, *, rientro=False):
    from security.models import SecurityEventRecord
    from security.services.dedup import make_hash

    fonte = source()
    ora = timezone.now()
    payload = {
        "titolo": f"Avviso WatchGuard {advisory.codice}: {advisory.titolo}"[:250],
        "advisory": advisory.codice,
        "url": advisory.url,
        "cvss": str(advisory.cvss) if advisory.cvss is not None else "",
        "cve": advisory.cve,
        "dettaglio": (advisory.motivo if not rientro else "Nessuna versione installata è più colpita")[:300],
        "colpiti": [c for c in advisory.colpiti if c.get("tipo") == "agente"]
                   + [{"tipo": "firebox", "id": c["id"], "versione": c["versione"]} for c in advisory.colpiti
                      if c.get("tipo") == "firebox"],
        "alert_candidate": not rientro,
        "rientro": rientro,
    }
    evento = SecurityEventRecord.objects.create(
        source=fonte, event_type=EVENTO, occurred_at=ora,
        severity="info" if rientro else severita_da_cvss(advisory.cvss),
        fingerprint=make_hash(fonte.pk, EVENTO, advisory.codice, "rientro" if rientro else "aperto", ora.isoformat()),
        dedup_hash=make_hash(fonte.pk, EVENTO, advisory.codice), payload=payload,
    )
    try:
        from security.services.rule_engine import evaluate_event

        evaluate_event(evento)
    except Exception:  # noqa: BLE001 - resta da valutare: lo riprende il giro periodico
        logger.exception("Evento PSIRT %s non valutato subito", advisory.codice)
    return evento


# --- giro ----------------------------------------------------------------------------------------

def run(feed: bytes | None = None, pagine: dict | None = None) -> dict:
    """Lettura ``psirt_watchguard``. ``feed``/``pagine`` (codice → html) solo per i test."""
    from contatori.models import AdvisoryWatchGuard as A

    dati = feed if feed is not None else _scarica(FEED_URL)
    voci = leggi_feed(dati)
    inst = installati()
    esito = {"nel_feed": len(voci), "nuovi": 0, "applicabili": 0, "da_verificare": 0, "eventi": 0, "errori": 0}
    noti = set(A.objects.filter(codice__in=[v["codice"] for v in voci]).values_list("codice", flat=True))
    lette = 0
    for voce in voci:
        if voce["codice"] in noti:
            continue
        if lette >= MAX_PAGINE_PER_GIRO:
            break
        lette += 1
        try:
            testo = (pagine or {}).get(voce["codice"]) if pagine is not None else \
                _scarica(voce["url"]).decode("utf-8", "replace")
            pagina = leggi_pagina(testo or "")
        except PsirtError as exc:
            esito["errori"] += 1
            pagina = {"affidabile": False, "motivo": str(exc)[:200], "prodotti": [], "cvss": None, "gravita": "", "cve": []}
        cve = ", ".join(pagina["cve"] or ([voce["codice"]] if voce["codice"].startswith("CVE-") else []))
        A.objects.create(codice=voce["codice"], titolo=voce["titolo"], url=voce["url"],
                         pubblicata_il=voce["pubblicata_il"], cvss=pagina["cvss"], gravita=pagina["gravita"],
                         cve=cve[:300], prodotti=pagina["prodotti"][:30],
                         stato=A.Stato.DA_VERIFICARE, motivo=pagina["motivo"][:300])
        esito["nuovi"] += 1
    # Rivaluta gli avvisi letti contro le versioni installate di adesso (aggiornamenti fatti, nuovi PC).
    limite = timezone.now() - timedelta(days=RIVALUTA_GIORNI)
    for a in A.objects.exclude(pubblicata_il__lt=limite):
        if a.prodotti:
            stato, motivo, colpiti = valuta(a.prodotti, inst)
        else:
            stato, motivo, colpiti = A.Stato.DA_VERIFICARE, a.motivo or "tabella delle versioni non letta", []
        era_applicabile = a.stato == A.Stato.APPLICABILE
        firma_prima = sorted((c.get("tipo"), str(c.get("id", "")), c.get("versione")) for c in a.colpiti or [])
        firma_ora = sorted((c.get("tipo"), str(c.get("id", "")), c.get("versione")) for c in colpiti)
        cambiato = (a.stato, a.motivo, firma_prima) != (stato, motivo, firma_ora)
        a.stato, a.motivo, a.colpiti, a.valutata_il = stato, motivo, colpiti, timezone.now()
        a.save(update_fields=["stato", "motivo", "colpiti", "valutata_il"])
        if stato == A.Stato.APPLICABILE and (not era_applicabile or (cambiato and firma_ora != firma_prima)):
            _evento(a)
            esito["eventi"] += 1
        elif era_applicabile and stato != A.Stato.APPLICABILE:
            _evento(a, rientro=True)
            esito["eventi"] += 1
        esito["applicabili"] += int(stato == A.Stato.APPLICABILE)
        esito["da_verificare"] += int(stato == A.Stato.DA_VERIFICARE)
    return esito


def applicabili(limite=20):
    """Avvisi che colpiscono una versione installata, per le pagine del SOC e della scheda Firebox."""
    from contatori.models import AdvisoryWatchGuard as A

    return list(A.objects.filter(stato=A.Stato.APPLICABILE).order_by("-cvss", "-pubblicata_il")[:limite])
