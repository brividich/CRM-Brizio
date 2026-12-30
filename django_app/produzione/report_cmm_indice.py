"""Archivio dei report CMM della share: lettura dei PDF e andamento delle quote per P/N.

La share (``settings.PRODUZIONE_REPORT_CMM_ROOT``) è ordinata così::

    <radice>\\<P/N>\\<OP-aaaa-n>\\<fase>_<OP-aaaa-n>_<Z..>_<S/N>[_<programma>].pdf

Ogni PDF si legge con il lettore di Gestione anomalie (``anomalie.report_cmm.leggi_pdf``, senza OCR)
e le righe di misura finiscono in ``MisuraCMM``. Un file già letto si rilegge solo se cambiano
dimensione o data di modifica. Il portale non scrive mai nella share.

Le quote si confrontano dentro lo stesso P/N e lo stesso programma senza revisione
(«Part Program Name» del report senza ``_REVn``), per nome: ``chiave`` = nome senza spazi, maiuscolo.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from tasks.identity import normalize_part_number

from . import quote_revisioni, spc
from .models import AliasQuotaCMM, CartellaReportCMM, MisuraCMM, NotaQuotaCMM, ReportCMM

logger = logging.getLogger(__name__)

MAX_BYTES = 25 * 1024 * 1024
_OP_CARTELLA = re.compile(r"^(OP|OG)-(\d{4})-(\d+)$", re.I)
_OP_NEL_FILE = re.compile(r"(?:^|_)((?:OP|OG)-\d{4}-\d+)_", re.I)
_REV = re.compile(r"_REV[\w-]*?(?=_|$)", re.I)
_DATA = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")
# Mesi per esteso dei report vecchi (italiano, inglese, tedesco): chiave = prime tre lettere.
_MESI = {k: i for i, ks in enumerate((
    ("gen", "jan"), ("feb",), ("mar", "mär"), ("apr",), ("mag", "may", "mai"), ("giu", "jun"),
    ("lug", "jul"), ("ago", "aug"), ("set", "sep"), ("ott", "oct", "okt"), ("nov",), ("dic", "dec", "dez"),
), start=1) for k in ks}
_DATA_ESTESA = re.compile(r"\b(\d{1,2})\.?\s+([A-Za-zäÄ]{3,})\.?\s+(\d{4})\b")
_DATA_ESTESA_EN = re.compile(r"\b([A-Za-z]{3,})\.?\s+(\d{1,2}),?\s+(\d{4})\b")
_NON_STAMPABILI = re.compile(r"[^\w\s./-]", re.U)


# Versione del lettore dei PDF (anomalie.report_cmm.leggi_pdf). Va alzata quando il lettore impara un formato
# nuovo: i report rimasti senza quote con una versione più vecchia si rileggono anche se il file non è cambiato.
# 2 = formato vecchio dei report (CALYPSO con novaPDF, «Aktual», fino al 2024).
# 3 = anche i valori senza tolleranze (coordinate di una posizione «Pos P5.Y», «Pos P5.Z»).
LETTORE = 4
# I report già con quote letti prima di questa versione si rileggono anche loro: il lettore ne trova di nuove
# (3: senza tolleranza; 4: angoli, righe a sinistra, oltre le 800) o legge le descrizioni che prima perdeva (4).
RILEGGI_ANCHE_CON_QUOTE = 4


def va_riletto(righe: int, lettore: int) -> bool:
    """Report letto da un lettore più vecchio che il giro deve rileggere anche se il file non è cambiato."""
    return lettore < LETTORE and (not righe or lettore < RILEGGI_ANCHE_CON_QUOTE)


def radice() -> str:
    return str(getattr(settings, "PRODUZIONE_REPORT_CMM_ROOT", "") or "").strip()


def attivo() -> bool:
    return bool(radice())


def chiave_quota(nome: str) -> str:
    return re.sub(r"\s+", "", str(nome or "")).upper()[:200]


def titolo_op(cartella_o_file: str) -> str:
    """«OP-2026-0010» (cartella o nome file) -> «OP/2026/0010», come nella tabella degli OP."""
    nome = str(cartella_o_file or "")
    m = _OP_CARTELLA.match(nome)
    if not m:
        m2 = _OP_NEL_FILE.search(nome)
        m = _OP_CARTELLA.match(m2.group(1)) if m2 else None
    return f"{m.group(1).upper()}/{m.group(2)}/{m.group(3)}" if m else ""


def programma_base(programma: str) -> str:
    return _REV.sub("", str(programma or "")).strip("_ ")[:200]


def dati_dal_nome(file: str) -> dict:
    """``210_OP-2026-0007_ZPN_SN900_A.pdf`` -> fase 210, S/N SN900, programma «210_ZPN_A» (ripiego senza testata)."""
    base = re.sub(r"\.pdf$", "", file, flags=re.I)
    m = _OP_NEL_FILE.search(base)
    if not m:
        return {"fase": "", "seriale": "", "programma": ""}
    fase = base[:m.start(1)].strip("_").split("_")[-1] if m.start(1) else ""
    resto = base[m.end():].split("_")
    z = resto[0] if resto and resto[0].upper().startswith("Z") else ""
    dopo = resto[1:] if z else resto
    seriale = dopo[0] if dopo else ""
    suffisso = "_".join(dopo[1:])
    programma = "_".join(x for x in (fase, z, suffisso) if x)
    return {"fase": fase[:40], "seriale": seriale[:100], "programma": programma[:200]}


def pulisci_seriale(testo: str) -> str:
    return re.sub(r"\s+", " ", _NON_STAMPABILI.sub(" ", str(testo or ""))).strip(" _-")[:100]


def data_report(testo: str) -> date | None:
    """«13/09/2023» o, nei report vecchi, «13 settembre 2023» / «September 13, 2023»."""
    testo = str(testo or "")
    m = _DATA.search(testo)
    try:
        if m:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        m = _DATA_ESTESA.search(testo)
        if m:
            return date(int(m.group(3)), _MESI[m.group(2).lower()[:3]], int(m.group(1)))
        m = _DATA_ESTESA_EN.search(testo)
        if m:
            return date(int(m.group(3)), _MESI[m.group(1).lower()[:3]], int(m.group(2)))
    except (ValueError, KeyError):
        return None
    return None


# --- Cartelle dei P/N --------------------------------------------------------------------------------

def cartelle_pn() -> list[tuple[str, str, float]]:
    """``[(pn normalizzato, percorso, data di modifica)]`` delle cartelle sotto la radice."""
    out = []
    try:
        with os.scandir(radice()) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "_", "~")):
                    pn = normalize_part_number(e.name)
                    if pn:
                        try:
                            mtime = e.stat().st_mtime
                        except OSError:
                            mtime = 0
                        out.append((pn, e.path, mtime))
    except OSError as exc:
        logger.warning("report CMM: radice non leggibile %s: %s", radice(), exc)
        raise
    return out


def cartella_del_pn(pn: str) -> str:
    """Percorso della cartella del P/N: prima per nome esatto, poi cercando fra tutte."""
    pn_norm = normalize_part_number(pn)
    if not pn_norm or not attivo():
        return ""
    nota = CartellaReportCMM.objects.filter(pn=pn_norm).values_list("percorso", flat=True).first()
    if nota and os.path.isdir(nota):
        return nota
    diretta = os.path.join(radice(), pn_norm)
    if os.path.isdir(diretta):
        return diretta
    for p, percorso, _m in cartelle_pn():
        if p == pn_norm:
            return percorso
    return ""


# Nome dei report CMM: «<fase>_<OP-aaaa-n>_Z.._<S/N>[…].pdf». Gli altri PDF (M, LPT, PLOT, PDU, scansioni, file
# senza OP nel nome) non si aprono: sull'inventario del 25/11 erano 94.000 su 173.000 e quasi mai report.
_NOME_CMM = re.compile(r"(?:^|_)(?:OP|OG)-\d{4}-\d+_Z[A-Z]{0,3}_", re.I)
_NOME_NON_CMM = re.compile(r"_(LPT|M|PDU|PLOT|PDM|DIM|FAI|CCI)(_|\.pdf$)", re.I)
# I report stanno nella cartella dell'OP (99%) o al massimo due livelli sotto; più in basso ci sono i
# programmi della macchina (migliaia di file per P/N): non si scende.
PROFONDITA_MAX = 3


class TempoScaduto(Exception):
    """Il giro ha finito il tempo mentre scorreva le cartelle."""


def nome_da_report_cmm(nome: str) -> bool:
    return nome.lower().endswith(".pdf") and bool(_NOME_CMM.search(nome)) and not _NOME_NON_CMM.search(nome)


def _pdf_della_cartella(percorso: str, scadenza: float | None = None):
    """I PDF con nome da report CMM sotto la cartella del P/N (fino a ``PROFONDITA_MAX`` livelli), con
    dimensione e data. Il tempo si controlla a ogni cartella: oltre ``scadenza`` solleva ``TempoScaduto``."""
    pila = [(percorso, 0)]
    while pila:
        base, livello = pila.pop()
        if scadenza and time.monotonic() > scadenza:
            raise TempoScaduto
        with os.scandir(base) as it:
            voci = list(it)
        for e in voci:
            nome = e.name
            if nome.startswith((".", "~")):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    if livello < PROFONDITA_MAX:
                        pila.append((e.path, livello + 1))
                elif nome_da_report_cmm(nome):
                    st = e.stat()
                    yield e.path, nome, st.st_size, st.st_mtime, os.path.basename(base)
            except OSError:
                continue


# --- Lettura -----------------------------------------------------------------------------------------

def _leggi_report(cartella: CartellaReportCMM, percorso: str, file: str, dimensione: int, mtime: float,
                  cartella_op: str, esistente: ReportCMM | None) -> ReportCMM:
    from anomalie.report_cmm import ErroreReport, leggi_pdf

    dal_nome = dati_dal_nome(file)
    campi = {
        "cartella": cartella, "pn": cartella.pn, "file": file[:255], "dimensione": dimensione, "modificato": mtime,
        "op": titolo_op(cartella_op) or titolo_op(file), "fase": dal_nome["fase"], "programma": dal_nome["programma"],
        "programma_base": programma_base(dal_nome["programma"]), "seriale": dal_nome["seriale"],
        "data": datetime.fromtimestamp(mtime).date() if mtime else None,
        "pn_report": "", "righe": 0, "fuori": 0, "da_verificare": 0, "errore": "", "lettore": LETTORE,
    }
    righe = []
    if dimensione > MAX_BYTES:
        campi["errore"] = "File troppo grande (oltre 25 MB)."
    else:
        try:
            with open(percorso, "rb") as fh:
                esito = leggi_pdf(fh.read(), ocr=False)
            testa = esito.get("intestazione") or {}
            righe = esito.get("righe") or []
            if testa.get("programma"):
                campi["programma"] = testa["programma"][:200]
                campi["programma_base"] = programma_base(testa["programma"])
            if pulisci_seriale(testa.get("seriale")):
                campi["seriale"] = pulisci_seriale(testa.get("seriale"))
            campi["data"] = data_report(testa.get("data")) or campi["data"]
            campi["pn_report"] = str(testa.get("part_number") or "")[:100]
        except ErroreReport as exc:
            campi["errore"] = str(exc)[:300]
        except OSError as exc:
            campi["errore"] = f"File non leggibile: {exc}"[:300]
        except Exception as exc:  # un PDF rovinato non deve fermare il giro
            logger.exception("report CMM: errore su %s", percorso)
            campi["errore"] = f"Errore di lettura: {type(exc).__name__}"[:300]
    campi["righe"] = len(righe)
    campi["fuori"] = sum(1 for r in righe if r.get("fuori"))
    campi["da_verificare"] = sum(1 for r in righe if r.get("da_verificare"))
    with transaction.atomic():
        if esistente is None:
            report = ReportCMM.objects.create(percorso=percorso[:500], **campi)
        else:
            for k, v in campi.items():
                setattr(esistente, k, v)
            esistente.save()
            esistente.misure.all().delete()
            report = esistente
        MisuraCMM.objects.bulk_create([
            MisuraCMM(
                report=report, indice=r.get("indice") or n, pagina=r.get("pagina") or 0,
                sezione=str(r.get("sezione") or "")[:200], nome=str(r.get("caratteristica") or "")[:200] or "?",
                chiave=chiave_quota(r.get("caratteristica")) or "?", tipo=str(r.get("tipo_zeiss") or "")[:40],
                misurato=r["misurato"], nominale=r["nominale"], tol_sup=r["tol_sup"],
                tol_inf=r.get("tol_inf_limite", r["tol_inf"]), fuori=bool(r.get("fuori")),
                fuori_di=r.get("fuori_di") if r.get("fuori") else None, da_verificare=bool(r.get("da_verificare")),
            ) for n, r in enumerate(righe)
        ], batch_size=500)
    if esistente is None and report.pn and report.programma_base and not report.errore:
        transaction.on_commit(lambda: _prepara_3d(report.pn, report.programma_base))
    return report


def _prepara_3d(pn: str, prog: str) -> None:
    """Report nuovo: le posizioni del modello 3D si ricalcolano in background (il programma può essere cambiato)."""
    from django.core.cache import cache

    from . import calypso_3d

    try:
        cache.delete(f"produzione_calypso3d_cartella:{pn}:{prog}")
        calypso_3d.accoda(pn, prog, motivo="report nuovo")
    except Exception:  # il 3D non deve mai fermare la lettura dei report
        logger.exception("report CMM: 3D non accodato per %s %s", pn, prog)


# Colonne lette per confrontare i report noti di una cartella con i file sul disco (ordine usato in leggi_cartella).
_CAMPI_NOTI = ("id", "percorso", "dimensione", "modificato", "righe", "lettore")


def leggi_cartella(pn: str, percorso: str, scadenza: float | None = None) -> dict:
    """Legge (o rilegge) i PDF nuovi o cambiati della cartella di un P/N; toglie quelli spariti.

    ``scadenza`` (``time.monotonic()``): oltre, si ferma e la cartella resta da finire."""
    pn = normalize_part_number(pn)
    cartella, _ = CartellaReportCMM.objects.get_or_create(percorso=percorso[:500], defaults={"pn": pn})
    # Una sola scrittura per cartella, a fine lettura e solo dei campi cambiati (prima: due salvataggi a ogni
    # giro anche senza novità). «In lettura dal» si scrive solo quando c'è davvero un report da leggere.
    prima = {"pn": cartella.pn, "errore": cartella.errore, "in_lettura_dal": cartella.in_lettura_dal}
    cartella.pn = pn
    in_lettura = False
    # Solo le colonne del confronto col disco, senza ordinamento: le copre l'indice prod_rcmm_cart_cop e la
    # lettura (una per cartella a ogni giro) non torna alla tabella. Il report intero si carica solo se va riletto.
    noti = {
        riga[1]: riga
        for riga in ReportCMM.objects.filter(cartella=cartella).order_by().values_list(*_CAMPI_NOTI)
    }
    visti, stat = set(), {"letti": 0, "invariati": 0, "tolti": 0, "completa": True}
    try:
        for p, f, dim, mtime, base in _pdf_della_cartella(percorso, scadenza):
            visti.add(p[:500])
            noto = noti.get(p[:500])
            if noto and noto[2] == dim and abs(noto[3] - mtime) < 1 and not va_riletto(noto[4], noto[5]):
                stat["invariati"] += 1
                continue
            if scadenza and time.monotonic() > scadenza:
                stat["completa"] = False
                break
            if not in_lettura:
                in_lettura = True
                CartellaReportCMM.objects.filter(pk=cartella.pk).update(in_lettura_dal=timezone.now())
            vecchio = ReportCMM.objects.filter(pk=noto[0]).first() if noto else None
            _leggi_report(cartella, p, f, dim, mtime, base, vecchio)
            stat["letti"] += 1
        cartella.errore = ""
    except TempoScaduto:
        stat["completa"] = False
    except OSError as exc:
        stat["completa"] = False
        cartella.errore = f"Cartella non leggibile: {exc}"[:300]
    if stat["completa"]:
        spariti = [riga[0] for k, riga in noti.items() if k not in visti]
        if spariti:
            stat["tolti"] = ReportCMM.objects.filter(pk__in=spariti).delete()[1].get("produzione.ReportCMM", 0)
    cambi = {}
    if stat["completa"]:
        cambi["letta_il"] = timezone.now()      # serve all'ordine del giro: dalla cartella letta da più tempo
    if cartella.pn != prima["pn"]:
        cambi["pn"] = cartella.pn
    if cartella.errore != prima["errore"]:
        cambi["errore"] = cartella.errore
    if in_lettura or prima["in_lettura_dal"] is not None:
        cambi["in_lettura_dal"] = None
    if cambi:
        CartellaReportCMM.objects.filter(pk=cartella.pk).update(**cambi)
    if stat["letti"]:
        from .avvisi_cmm import invia_avvisi

        stat["avvisi"] = invia_avvisi(pn)
    return stat


def leggi_pn(pn: str) -> dict:
    """Lettura completa della cartella di un P/N (pulsante della scheda P/N)."""
    percorso = cartella_del_pn(pn)
    if not percorso:
        return {"errore": "Nessuna cartella per questo P/N nella share dei report."}
    return leggi_cartella(pn, percorso)


def giro(minuti: int | None = None) -> dict:
    """Giro pianificato: prima le cartelle mai lette, poi quelle cambiate, poi quelle con report da rileggere
    (lettore aggiornato), poi le più vecchie, finché c'è tempo."""
    if not attivo():
        return {"saltato": "cartella dei report non impostata"}
    minuti = minuti or int(getattr(settings, "PRODUZIONE_REPORT_CMM_MINUTI", 15) or 15)
    scadenza = time.monotonic() + minuti * 60
    lette = {c.percorso: c.letta_il for c in CartellaReportCMM.objects.all()}
    da_rileggere = set(ReportCMM.objects.filter(Q(righe=0, lettore__lt=LETTORE) | Q(lettore__lt=RILEGGI_ANCHE_CON_QUOTE),
                                                errore="").values_list("cartella__percorso", flat=True).distinct())
    cartelle = cartelle_pn()
    # Mai lette prima; poi quelle cambiate dopo l'ultima lettura; poi quelle con report da rileggere; poi
    # dalla lettura più vecchia.
    def ordine(c):
        letta = lette.get(c[1][:500])
        if letta is None:
            return (0, -c[2])
        if c[2] > letta.timestamp():
            return (1, letta.timestamp())
        return (2 if c[1][:500] in da_rileggere else 3, letta.timestamp())
    cartelle.sort(key=ordine)
    tot = {"cartelle": 0, "letti": 0, "invariati": 0, "tolti": 0, "da_finire": 0}
    for pn, percorso, _m in cartelle:
        if time.monotonic() > scadenza:
            tot["da_finire"] += 1
            continue
        s = leggi_cartella(pn, percorso, scadenza)
        tot["cartelle"] += 1
        for k in ("letti", "invariati", "tolti"):
            tot[k] += s[k]
        if not s["completa"]:
            tot["da_finire"] += 1
    # OP ricavati dai report: registro di Controllo dimensionale (mai nell'elenco di Gestione anomalie).
    # Subito dopo la lettura: le analisi qui sotto possono occupare tutto il resto del giro
    try:
        from . import ordini_report

        tot["op_report"] = ordini_report.aggiorna()
    except Exception:  # il registro non deve fermare la lettura dei report
        logger.exception("report CMM: registro degli OP")
    # Anagrafica dei P/N: articoli nuovi dalla share e dagli OP, riepilogo del catalogo; Cpk dei P/N letti ora.
    try:
        from . import articoli

        tot["articoli"] = articoli.sincronizza(cartelle)
        lette_ora = [pn for pn, _p, _m in cartelle[: tot["cartelle"]]]   # le cartelle lette in questo giro
        # le analisi si fermano un minuto dopo la scadenza (14 minuti): a 15 il cluster chiude il lavoro a metà e il
        # blocco del giro resterebbe per due ore
        fine = scadenza + 60
        tot["analizzati"] = articoli.aggiorna_cpk(fine - time.monotonic(), pn=lette_ora)
        # poi gli altri P/N con l'analisi vecchia o mai fatta (Quote CMM legge questi numeri)
        tot["analizzati"] += articoli.aggiorna_cpk(fine - time.monotonic())
        tot["compresse"] = comprimi_vecchie(max(0.0, min(60.0, fine - time.monotonic())))          # le analisi salvate nel vecchio formato, un po' per giro
    except Exception:  # pragma: no cover - il catalogo non deve fermare la lettura dei report
        logger.exception("report CMM: sincronizzazione degli articoli")
    # Scheda 3D di Analisi quote: preparata in background per i programmi con report recenti (10 per giro)
    try:
        from . import calypso_3d

        tot["modelli3d"] = calypso_3d.prepara_recenti(10)
        tot["modelli3d_tolti"] = calypso_3d.pulisci_file()
    except Exception:  # il 3D non deve fermare la lettura dei report
        logger.exception("report CMM: preparazione dei modelli 3D")
    return tot


# --- Letture per le pagine ---------------------------------------------------------------------------

def programmi_del_pn(pn: str) -> list[dict]:
    from django.db.models import Count, Max, Sum

    return list(
        ReportCMM.objects.filter(pn=pn, righe__gt=0).values("programma_base")
        .annotate(n=Count("id"), ultima=Max("data"), fuori=Sum("fuori")).order_by("-ultima", "programma_base")
    )


def id_quota(chiave: str, nominale: float) -> str:
    """Una quota = nome + nominale: un programma che riusa il nome con un altro nominale fa una quota diversa."""
    return f"{chiave}|{nominale:.4f}"


def percorso_sicuro(percorso: str) -> str:
    """Il percorso, se è un PDF che esiste sotto la cartella dei report; altrimenti ``""``."""
    if not attivo() or not percorso or not percorso.lower().endswith(".pdf"):
        return ""
    base = os.path.normcase(os.path.abspath(radice())).rstrip("\\/")
    vero = os.path.normcase(os.path.abspath(percorso))
    if not vero.startswith(base + os.sep) or not os.path.isfile(percorso):
        return ""
    return percorso


def riepilogo_pn(pn: str) -> dict:
    """Per la scheda del P/N: quanti report, quanti con quote fuori, gli ultimi e lo stato della lettura."""
    qs = ReportCMM.objects.filter(pn=pn, righe__gt=0, escluso=False)
    return {
        "n": qs.count(), "con_fuori": qs.filter(fuori__gt=0).count(), "ultimi": list(qs.order_by("-data", "-modificato", "-id")[:8]),
        "cartella": CartellaReportCMM.objects.filter(pn=pn).order_by("-letta_il").first(), "attivo": attivo(),
    }


def report_dell_op(titolo: str) -> list[ReportCMM]:
    return list(ReportCMM.objects.filter(op=titolo, righe__gt=0).order_by("-data", "-modificato", "-id")[:50]) if titolo else []


def conteggi_per_pn() -> dict[str, dict]:
    """``{pn: {"n": report, "con_fuori": report con quote fuori}}`` per l'elenco dei P/N (una query)."""
    from django.db.models import Count, Q

    return {
        r["pn"]: {"n": r["n"], "con_fuori": r["con_fuori"]}
        for r in ReportCMM.objects.filter(righe__gt=0, escluso=False).values("pn")
        .annotate(n=Count("id"), con_fuori=Count("id", filter=Q(fuori__gt=0)))
    }


# --- Analisi quote (pagina interattiva) ----------------------------------------------------------------

LIMITE_REPORT = 800
_CACHE_CALCOLO = "prod_cmm_calcolo"


def impostazioni_calcolo() -> dict:
    """Finestra degli indici e giorni per dire «attivo» un P/N (Impostazioni), in cache 5 minuti."""
    from django.core.cache import cache

    from .models import ImpostazioniQuoteCMM

    v = cache.get(_CACHE_CALCOLO)
    if v is None:
        imp = ImpostazioniQuoteCMM.attuali()
        v = {"finestra": imp.finestra, "giorni_attivo": imp.giorni_attivo}
        cache.set(_CACHE_CALCOLO, v, 300)
    return v


def finestra() -> int:
    """Su quanti pezzi (ultima misura per S/N) si calcolano gli indici di riferimento: Impostazioni, predefinito 50."""
    n = impostazioni_calcolo()["finestra"]
    return n if n in spc.FINESTRE else spc.FINESTRA


def giorni_attivo() -> int:
    """Un P/N è attivo se ha report negli ultimi N giorni (Impostazioni, predefinito 90)."""
    return impostazioni_calcolo().get("giorni_attivo") or 90


def imposta_calcolo(finestra_: int | None = None, giorni: int | None = None) -> bool:
    """Cambia finestra e/o giorni «attivo»; ``True`` se qualcosa è cambiato. Le analisi salvate restano visibili
    («In aggiornamento») e il giro le rifà (``da_rifare``)."""
    from django.core.cache import cache

    from .models import ArticoloPN, ImpostazioniQuoteCMM

    imp = ImpostazioniQuoteCMM.attuali()
    campi = []
    if finestra_ in spc.FINESTRE and imp.finestra != finestra_:
        imp.finestra = finestra_
        campi.append("finestra")
    scelte = {c for c, _ in ImpostazioniQuoteCMM._meta.get_field("giorni_attivo").choices}
    if giorni in scelte and imp.giorni_attivo != giorni:
        imp.giorni_attivo = giorni
        campi.append("giorni_attivo")
    if not campi:
        return False
    imp.save(update_fields=campi)
    cache.delete(_CACHE_CALCOLO)
    ArticoloPN.objects.exclude(analisi_il=None).update(da_rifare=True)
    return True


def imposta_finestra(n: int) -> bool:
    return imposta_calcolo(finestra_=n)


def pn_da_guardare(non_capaci, fuori_ultimo, fuori_recenti, attivo=True) -> bool:
    """L'unica regola di «P/N da guardare» dalle misure: un P/N attivo con quote sotto obiettivo o fuori
    nell'ultimo report (dei programmi in uso), o report recenti con quote fuori. Un P/N fermo non è mai da guardare."""
    return bool(attivo and (non_capaci or fuori_ultimo or fuori_recenti))


def pn_attivo(ultimo_report, oggi=None) -> bool:
    """Il P/N ha report negli ultimi ``giorni_attivo()`` giorni."""
    from datetime import timedelta

    if not ultimo_report:
        return False
    oggi = oggi or timezone.localdate()
    return ultimo_report >= oggi - timedelta(days=giorni_attivo())


# --- analisi salvata: JSON compresso -------------------------------------------------------------------------

def comprimi(r: dict) -> bytes:
    """L'analisi di una quota in JSON compresso (zlib): circa un quarto dello spazio del testo."""
    import zlib

    return zlib.compress(json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"), 6)


def decomprimi(dati_z, dati: str = "") -> dict | None:
    """L'analisi salvata di una quota (compressa o, per le righe vecchie, in chiaro)."""
    import zlib

    try:
        if dati_z:
            return json.loads(zlib.decompress(bytes(dati_z)).decode("utf-8"))
        if dati:
            return json.loads(dati)
    except (ValueError, zlib.error):
        logger.warning("analisi salvata non leggibile")
    return None


def comprimi_vecchie(secondi: float, blocco: int = 300) -> int:
    """Manutenzione: le righe col vecchio JSON in chiaro passano a ``dati_z`` (compresso) e il testo si svuota."""
    from .models import QuotaCapacita

    scadenza = time.monotonic() + secondi
    fatte = 0
    while time.monotonic() < scadenza:
        righe = list(QuotaCapacita.objects.exclude(dati="").only("pk", "dati")[:blocco])
        if not righe:
            break
        for q in righe:
            r = decomprimi(None, q.dati)
            q.dati_z = comprimi(r) if r is not None else None
            q.dati = ""
        QuotaCapacita.objects.bulk_update(righe, ["dati_z", "dati"], batch_size=100)
        fatte += len(righe)
    return fatte


def _round(v):
    return None if v is None else round(float(v), 6)


def _split_quota(qid: str) -> tuple[str, float]:
    chiave, _, nom = str(qid or "").rpartition("|")
    try:
        return chiave, float(nom)
    except ValueError:
        return qid, 0.0


def dati_programma(pn: str, prog: str, da: date | None = None, a: date | None = None,
                   limite: int = LIMITE_REPORT, con_esclusi: bool = True) -> dict:
    """Tutte le misure del programma, compatte, per la pagina «Analisi quote».

    ``report``: ``[id, S/N, OP, data ISO, file, n fuori, escluso 0/1, programma con revisione, motivo esclusione,
    programma]``
    dal più vecchio (al massimo ``limite``, i più recenti, più i report delle quote unite da altri programmi);
    ``quote``: ``{id, nome, sezione, tipo, nominale, unite}`` nell'ordine del report più recente, con ``prima`` = nomi che aveva
    nelle altre revisioni del programma (``quote_revisioni``);
    ``valori[i]``: per la quota i, ``[indice report, rilevato, tol+, tol-, fuori 0/1, fuori di, da verificare 0/1]``;
    ``note``: eventi scritti a mano; ``anomalie``: per indice report, le segnalazioni dello stesso OP e S/N.
    """
    qs = ReportCMM.objects.filter(pn=pn, programma_base=prog, righe__gt=0)
    if not con_esclusi:
        qs = qs.filter(escluso=False)
    if da:
        qs = qs.filter(data__gte=da)
    if a:
        qs = qs.filter(data__lte=a)
    totale = qs.count()
    campi = ("id", "seriale", "op", "data", "file", "fuori", "escluso", "programma", "escluso_motivo", "modificato", "programma_base")
    righe = list(qs.order_by("-data", "-modificato", "-id").values_list(*campi)[:limite])
    primo = min((r[3] for r in righe if r[3]), default=None)

    # Quote unite: l'origine (anche di un altro programma) entra nella quota di destinazione.
    alias = list(AliasQuotaCMM.objects.filter(pn=pn, prog_destinazione=prog))
    misure_alias = []
    for al in alias:
        m = MisuraCMM.objects.filter(quote_revisioni.filtro_misure(pn, al.prog_origine, al.quota_origine), report__pn=pn,
                                     report__programma_base=al.prog_origine, report__righe__gt=0)
        if not con_esclusi:
            m = m.filter(report__escluso=False)
        if primo:
            m = m.filter(report__data__gte=primo)
        if a:
            m = m.filter(report__data__lte=a)
        misure_alias.append((al, m))
    id_noti = {r[0] for r in righe}
    extra = set()
    for _al, m in misure_alias:
        extra.update(m.values_list("report_id", flat=True))
    extra -= id_noti
    if extra:
        righe += list(ReportCMM.objects.filter(pk__in=list(extra)[:2000]).values_list(*campi))
    righe.sort(key=lambda r: (r[3] or date.min, r[9], r[0]))   # giorno, ora del file, lettura
    indice = {r[0]: i for i, r in enumerate(righe)}

    quote: dict[str, dict] = {}
    valori: dict[str, list] = {}
    # la stessa quota fra le revisioni del programma, anche se il ballon ha cambiato nome (quote_revisioni)
    fra_revisioni = quote_revisioni.mappa(pn, prog)
    revisione = {r[0]: r[7].upper() for r in righe} if fra_revisioni else {}
    nomi_rev = quote_revisioni.etichette(set(revisione.values()))
    nomi_prima: dict[str, dict] = {}
    separate: dict[str, str] = {}

    def aggiungi(qid, rid, nome, sezione, tipo, ind, x, ts, ti, fuori, fdi, dv, nom):
        ri = indice.get(rid)
        if ri is None:
            return
        q = quote.get(qid)
        if q is None:
            q = quote[qid] = {"id": qid, "nominale": round(nom, 6), "unite": []}
            valori[qid] = []
        q.update(nome=nome, sezione=sezione, tipo=tipo, ordine=ind)
        valori[qid].append([ri, _round(x), _round(ts), _round(ti), 1 if fuori else 0, _round(fdi), 1 if dv else 0])

    if righe:
        origini_stesso_prog = {al.quota_origine: al.quota_destinazione for al in alias if al.prog_origine == prog}
        misure = MisuraCMM.objects.filter(report__pn=pn, report__programma_base=prog, report__righe__gt=0)
        if not con_esclusi:
            misure = misure.filter(report__escluso=False)
        if primo:
            misure = misure.filter(report__data__gte=primo)
        if a:
            misure = misure.filter(report__data__lte=a)
        colonne = ("report_id", "chiave", "nominale", "nome", "sezione", "tipo", "indice", "misurato", "tol_sup",
                   "tol_inf", "fuori", "fuori_di", "da_verificare")
        # ciclo principale senza chiamate per riga (100.000 misure: da ~0,9 a ~0,4 s): id della quota calcolato una
        # volta per chiave e nominale, nome/sezione/tipo/ordine presi dall'ultima riga come prima (q.update a ogni riga)
        ids: dict = {}
        ultimo: dict = {}
        tolleranze: dict = {}
        get_ri = indice.get

        def rnd(v):
            return None if v is None else round(v if type(v) is float else float(v), 6)

        for rid, chiave, nom, nome, sezione, tipo, ind, x, ts, ti, fuori, fdi, dv in misure.values_list(*colonne).order_by(
                "report__data", "report_id", "indice"):
            rev = revisione.get(rid)
            qid = ids.get((rev, chiave, nom))
            if qid is None:
                nel_report = id_quota(chiave, nom)
                qid = ids[(rev, chiave, nom)] = fra_revisioni.get((rev, nel_report), nel_report)
                if qid != nel_report:
                    solo = quote_revisioni.nome_separato(qid, nel_report)
                    if solo:                                    # stesso ballon, altra caratteristica
                        separate[qid] = solo
                    else:
                        nomi_prima.setdefault(qid, {})[rev] = nome
            if qid in origini_stesso_prog:
                continue          # arriva con l'alias, sotto la destinazione
            ri = get_ri(rid)
            if ri is None:
                continue
            lista = valori.get(qid)
            if lista is None:
                quote[qid] = {"id": qid, "nominale": round(nom, 6), "unite": []}
                lista = valori[qid] = []
            if qid not in ultimo or rev not in nomi_prima.get(qid, ()):      # nome e posto della revisione più recente
                ultimo[qid] = (nome, sezione, tipo, ind)
            t = tolleranze.get((ts, ti))           # le tolleranze si ripetono: arrotondate una volta
            if t is None:
                t = tolleranze[(ts, ti)] = (rnd(ts), rnd(ti))
            lista.append([ri, round(x, 6) if type(x) is float else rnd(x), t[0], t[1], 1 if fuori else 0,
                          None if fdi is None else rnd(fdi), 1 if dv else 0])
        for qid, (nome, sezione, tipo, ind) in ultimo.items():
            quote[qid].update(nome=nome, sezione=sezione, tipo=tipo, ordine=ind)
            if qid in separate:
                quote[qid]["nome"] = f"{nome} ({separate[qid]})"
            if qid in nomi_prima:
                quote[qid]["prima"] = [{"rev": nomi_rev[p], "nome": n} for p, n in nomi_prima[qid].items()]
        for al, m in misure_alias:
            dest_chiave, dest_nom = _split_quota(al.quota_destinazione)
            for rid, chiave, nom, nome, sezione, tipo, ind, x, ts, ti, fuori, fdi, dv in m.values_list(*colonne):
                q = quote.get(al.quota_destinazione)
                aggiungi(al.quota_destinazione, rid, q["nome"] if q else nome, q["sezione"] if q else sezione,
                         q["tipo"] if q else tipo, q["ordine"] if q else ind, x, ts, ti, fuori, fdi, dv, dest_nom)
            if al.quota_destinazione in quote:
                quote[al.quota_destinazione]["unite"].append(
                    {"prog": al.prog_origine, "quota": al.quota_origine, "nome": _split_quota(al.quota_origine)[0], "id": al.pk})
        for qid in valori:
            valori[qid].sort(key=lambda v: v[0])
    elenco = sorted(quote.values(), key=lambda q: (q["ordine"], q["nome"]))
    note = [
        {"id": n.pk, "ri": indice[n.report_id], "testo": n.testo, "quota": n.quota,
         "autore": (n.creato_da.get_full_name() or n.creato_da.username) if n.creato_da_id else "",
         "il": n.creato_il.date().isoformat() if n.creato_il else ""}
        for n in NotaQuotaCMM.objects.filter(pn=pn, programma_base=prog).select_related("creato_da")
        if n.report_id in indice
    ]
    try:
        from smo.cmm import eventi_per_grafico

        note += eventi_per_grafico(pn, prog, righe)
    except Exception:
        logger.warning("Analisi quote %s/%s: SMO non lette", pn, prog, exc_info=True)
    return {
        "pn": pn, "prog": prog, "totale": totale, "limite": limite, "tagliati": max(0, totale - min(totale, limite)),
        "report": [[r[0], r[1] or r[4], r[2], r[3].isoformat() if r[3] else "", r[4], r[5], 1 if r[6] else 0, r[7], r[8], r[10]]
                   for r in righe],
        "quote": elenco,
        "valori": [valori[q["id"]] for q in elenco],
        "note": note,
        "anomalie": anomalie_per_report(righe),
    }


def anomalie_per_report(righe) -> dict:
    """``{indice report: [{id, testo, aperta}]}``: segnalazioni di Gestione anomalie dello stesso OP e S/N."""
    from core.legacy_utils import legacy_table_columns

    colonne = legacy_table_columns("anomalie")
    if not righe or not {"ex_op_nominativo", "seriale"} <= set(colonne):
        return {}
    per_op: dict[str, list] = {}
    for i, r in enumerate(righe):
        if r[2] and r[1]:
            per_op.setdefault(r[2].lower(), []).append((i, r[1].upper()))
    if not per_op:
        return {}
    from django.db import connection

    descr = "descrizione" if "descrizione" in colonne else "seriale"
    chiusa = "COALESCE(chiudere, 0)" if "chiudere" in colonne else "0"
    out: dict[int, list] = {}
    ops = list(per_op)[:200]
    segnaposti = ",".join(["%s"] * len(ops))
    try:
        with connection.cursor() as cur:
            cur.execute(f"SELECT id, LOWER(ex_op_nominativo), seriale, {descr}, {chiusa} FROM anomalie "
                        f"WHERE LOWER(ex_op_nominativo) IN ({segnaposti})", ops)
            dati = cur.fetchall()
    except Exception:
        logger.exception("anomalie per i report CMM non lette")
        return {}
    for aid, op, seriale, testo, ch in dati:
        sn_anom = str(seriale or "").upper().strip()
        if len(sn_anom) < 2:
            continue
        for i, sn in per_op.get(op, []):
            if sn and (sn in sn_anom or sn_anom in sn):
                out.setdefault(i, []).append({"id": aid, "testo": str(testo or "")[:140], "aperta": not ch})
    return out


def segnali(xs: list[float]) -> list[dict]:
    """Regole di Nelson 1-8 ed EWMA: vedi ``spc.segnali``."""
    return spc.segnali(xs)


def unilaterale(nominale: float, lsl: float, usl: float) -> bool:
    """Forma, posizione, concentricità…: nominale 0 e limite inferiore 0, conta solo il superiore."""
    return spc.unilaterale(nominale, lsl, usl)


def usata(x: float, nominale: float, lsl: float, usl: float) -> float | None:
    """Tolleranza usata: 0 = ideale, ±1 = limite. Unilaterali: rilevato / limite superiore; le altre dal centro."""
    return spc.usata(x, nominale, lsl, usl)


def statistiche(punti: list[tuple[float, float, float]], nominale: float | None = None) -> dict:
    """``punti`` = ``[(rilevato, limite inferiore, limite superiore)]`` dal più vecchio, sui limiti dell'ultima misura.

    Le formule sono in ``spc.capacita``: Cp/Cpk con la σ di breve periodo, Pp/Ppk con la σ totale, metodo dei
    percentili per le quote di forma e posizione, intervallo del Cpk e verdetto; qui in più min, max, ultimo valore
    e tolleranza usata dall'ultima misura (``u``, vedi ``usata``)."""
    n = len(punti)
    if not n:
        return {"n": 0}
    xs = [p[0] for p in punti]
    x, lsl, usl = punti[-1]
    banda = usl - lsl
    out = spc.capacita(xs, lsl, usl, nominale)
    out.pop("weibull", None)
    out.update({"min": min(xs), "max": max(xs), "ultimo": x,
                "u": usata(x, nominale, lsl, usl) if nominale is not None
                else ((x - (usl + lsl) / 2) / (banda / 2) if banda > 0 else None)})
    return out


def ultima_per_seriale(report: list) -> list[int]:
    """Indici dei report da tenere con «ultima misura per S/N»: per ogni S/N il più recente (gli altri sono rimisure)."""
    return spc.ultima_per_seriale([r[1] for r in report])


def _confronto_op(vals, rep, lsl, usl, nom) -> dict | None:
    """Gli OP sono diversi fra loro? Kruskal-Wallis sui valori per OP e Cpk/Ppk di ognuno (almeno 5 pezzi)."""
    gruppi: dict[str, list] = {}
    for v in vals:
        gruppi.setdefault(rep[v[0]][2] or "—", []).append(v[1])
    test = spc.kruskal(gruppi)
    if not test:
        return None
    per_op = []
    for op, xs in gruppi.items():
        if len(xs) >= spc.MIN_CAPACITA:
            c = spc.capacita(xs, lsl, usl, nom)
            per_op.append({"op": op, "n": len(xs), "media": c["media"], "indice": c["indice"], "min": min(xs), "max": max(xs)})
    per_op.sort(key=lambda o: (o["indice"] if o["indice"] is not None else 99))
    return {"p": test["p"], "diversi": test["p"] < 0.05, "op": per_op}


def _tratto(vals, nom):
    """I valori del tratto finale con la tolleranza dell'ultima misura (``spc.tratto_tolleranza``)."""
    return vals[spc.tratto_tolleranza([(nom + v[3], nom + v[2]) for v in vals]):]


def _ripetibilita(tutti, rep, banda) -> dict | None:
    """Ripetibilità della CMM dalle rimisure dello stesso S/N entro 2 giorni, quando la prima misura non aveva quote
    fuori (altrimenti il pezzo è stato probabilmente rilavorato in mezzo)."""
    per_sn: dict[str, list] = {}
    for v in tutti:
        if v[1] is None:
            continue
        r = rep[v[0]]
        k = re.sub(r"[^A-Z0-9]", "", str(r[1] or "").upper())
        if k:
            per_sn.setdefault(k, []).append((r[3] or "", v[1], r[5]))
    diff = []
    for misure in per_sn.values():
        misure.sort()
        for (d1, x1, f1), (d2, x2, _f2) in zip(misure, misure[1:]):
            try:
                giorni = (date.fromisoformat(d2) - date.fromisoformat(d1)).days
            except ValueError:
                continue
            if giorni <= 2 and not f1:
                diff.append(x2 - x1)
    return spc.ripetibilita(diff, banda)


def analisi_pn(pn: str, ultimi: int | None = None, in_cache: bool = True) -> list[dict]:
    """Ogni quota di ogni programma del P/N sugli ultimi ``ultimi`` report validi (esclusi fuori, rimisure fuori):
    fuori nell'ultimo report, volte fuori, capacità (``spc.capacita``: Cpk, Ppk, ``indice`` = il peggiore dei due,
    intervallo e verdetto), rischio del prossimo pezzo, limiti di controllo, segnali, punti di
    cambio, famiglia di quote che si muovono insieme, confronto fra OP, ripetibilità della misura e la serie dei
    valori. In cache finché non arrivano report nuovi."""
    from django.core.cache import cache
    from django.db.models import Max

    ultimi = ultimi or finestra()
    firma = ReportCMM.objects.filter(pn=pn).aggregate(m=Max("letto_il"), e=Max("escluso_il"))
    basi = _basi_salvate(pn)
    firma_basi = max((b["base_il"] for b in basi.values() if b["base_il"]), default=None)
    chiave = (f"prod_cmm_analisi8:{pn}:{ultimi}:{giorni_attivo()}:{firma['m']}:{firma['e']}:{firma_basi}:"
              f"{AliasQuotaCMM.objects.filter(pn=pn).count()}")
    trovato = cache.get(chiave) if in_cache else None
    if trovato is not None:
        return trovato
    out = []
    for p in programmi_del_pn(pn):
        d = dati_programma(pn, p["programma_base"], limite=ultimi * 2, con_esclusi=False)
        if not d["report"]:
            continue
        rep = d["report"]
        larga = ultima_per_seriale(rep)           # tutti i pezzi caricati (il doppio della finestra): confronto fra OP
        tieni = set(larga[-ultimi:])
        larga = set(larga)
        ultimo = max(tieni)
        righe_prog = []
        serie_famiglie = {}
        for q, tutti in zip(d["quote"], d["valori"]):
            vals = [v for v in tutti if v[0] in tieni and v[1] is not None]
            if not vals:
                continue
            nom = q["nominale"]
            # indici solo sul tratto con la tolleranza di oggi: una revisione che la cambia non riscrive il passato
            finestra_vals = vals
            i0 = spc.tratto_tolleranza([(nom + v[3], nom + v[2]) for v in vals])
            vals = finestra_vals[i0:]
            tol_cambio = None
            if i0:
                tol_cambio = {"indice": i0, "report": rep[vals[0][0]][0], "sn": rep[vals[0][0]][1],
                              "lsl": nom + finestra_vals[i0 - 1][3], "usl": nom + finestra_vals[i0 - 1][2]}
            punti = [(v[1], nom + v[3], nom + v[2]) for v in vals]
            s_ = statistiche(punti, nom)
            xs = [v[1] for v in vals]
            lsl, usl = punti[-1][1], punti[-1][2]
            # base dei limiti di controllo: salvata (fissa) o dai primi 25 pezzi; altrimenti limiti provvisori
            ids = [rep[v[0]][0] for v in vals]
            rif, base = _base_quota(basi.get(((p["programma_base"] or "")[:200], q["id"][:260])), xs, ids, lsl, usl)
            if base.get("report"):
                k = next((i for i, v in enumerate(finestra_vals) if rep[v[0]][0] == base["report"]), None)
                base["indice"] = k
                base["sn"] = rep[finestra_vals[k][0]][1] if k is not None else ""
            lim = spc.limiti_controllo(xs, rif=rif)
            cambi = [{"indice": c["indice"] + i0, "prima": c["prima"], "dopo": c["dopo"], "report": rep[vals[c["indice"]][0]][0],
                      "sn": rep[vals[c["indice"]][0]][1]} for c in spc.punti_cambio(xs)]
            serie_famiglie[q["id"]] = {rep[v[0]][0]: v[1] for v in vals}
            righe_prog.append({
                "prog": p["programma_base"], "quota": q, "fuori_ultimo": bool(vals[-1][0] == ultimo and vals[-1][4]),
                "n_fuori": sum(v[4] for v in vals), "n": len(vals), "cpk": s_.get("cpk"), "u": s_.get("u"),
                "ppk": s_.get("ppk"), "indice": s_.get("indice"), "cpk_basso": s_.get("cpk_basso"),
                "cpk_alto": s_.get("cpk_alto"), "verdetto": s_.get("verdetto"), "metodo": s_.get("metodo"),
                "u_abs": abs(s_["u"]) if s_.get("u") is not None else None,
                "media": s_.get("media"), "sd": s_.get("sd"), "sigma_breve": s_.get("sigma_breve"), "cp": s_.get("cp"),
                "pp": s_.get("pp"), "lsl": lsl, "usl": usl,
                "rischio": spc.rischio_prossimo(xs, lsl, usl, nom),
                "controllo": lim, "base": base, "cambi": cambi, "tol_cambio": tol_cambio,
                "segnali": [dict(g, da=g["da"] + i0, a=g["a"] + i0) for g in spc.segnali(xs, rif=rif)],
                "op_confronto": _confronto_op(_tratto([v for v in tutti if v[0] in larga and v[1] is not None], nom), rep, lsl, usl, nom),
                "ripetibilita": _ripetibilita(tutti, rep, usl - lsl if not unilaterale(nom, lsl, usl) else usl),
                "ultima_data": rep[ultimo][3] or None,
                # per il grafico del protocollo: [rilevato, fuori 0/1, id report] dal più vecchio
                "serie": [[round(v[1], 6), int(v[4]), rep[v[0]][0]] for v in finestra_vals],
            })
        numero, legami = spc.famiglie(serie_famiglie)
        nomi = {r["quota"]["id"]: r["quota"]["nome"] for r in righe_prog}
        for r in righe_prog:
            qid = r["quota"]["id"]
            r["famiglia"] = numero.get(qid)
            r["processo"] = spc.stato_processo(r["cambi"], r["segnali"], r["n"])
            r["legami"] = [{"nome": nomi.get(o, o), "id": o, "r": round(rr, 2)} for o, rr in legami.get(qid, [])[:3]]
        out += righe_prog
    # programmi in uso: con report entro ``giorni_attivo`` dall'ultimo report del P/N (i programmi vecchi non allarmano)
    from datetime import timedelta

    date_prog = [date.fromisoformat(r["ultima_data"]) for r in out if r.get("ultima_data")]
    soglia = max(date_prog) - timedelta(days=giorni_attivo()) if date_prog else None
    for r in out:
        r["attiva"] = soglia is None or (bool(r.get("ultima_data")) and date.fromisoformat(r["ultima_data"]) >= soglia)
    if in_cache:
        # solo per un P/N mai analizzato, mentre la coda lo calcola: l'analisi vera si salva in QuotaCapacita.
        # La cache è sul database: tenerci le analisi di tutti i P/N per ore occupava più di 1 GB (27-29/11).
        cache.set(chiave, out, 15 * 60)
    return out


def _basi_salvate(pn: str) -> dict:
    """``{(programma, quota): base}`` delle basi dei limiti salvate per il P/N."""
    from .models import QuotaCapacita

    return {(b["prog"], b["quota_id"]): b for b in QuotaCapacita.objects.filter(pn=pn).values(
        "prog", "quota_id", "base_report", "base_centro", "base_sigma", "base_n", "base_lsl", "base_usl", "base_manuale",
        "base_il")}


def _stessa(a, b) -> bool:
    return a is not None and b is not None and abs(a - b) <= 1e-6


def _base_quota(salvata: dict | None, xs: list[float], ids: list[int], lsl: float, usl: float) -> tuple[dict | None, dict]:
    """La base dei limiti di controllo della quota: ``(rif per spc, base per la pagina)``.

    - Base salvata e completa (25 pezzi) con la stessa tolleranza: fissa, resta finché la tolleranza non cambia.
    - Base scelta a mano da un report: dai 25 pezzi da lì in poi; finché non ci sono, provvisoria su quelli che ci sono.
    - Altrimenti la base automatica dai primi 25 pezzi della finestra (con la tolleranza di oggi).
    - Meno di 25 pezzi: nessuna base, limiti «provvisori» su tutti i pezzi."""
    stessa_tol = bool(salvata) and _stessa(salvata["base_lsl"], lsl) and _stessa(salvata["base_usl"], usl)
    if salvata and salvata["base_sigma"] and salvata["base_n"] >= spc.BASE_N and stessa_tol:
        rif = {"centro": salvata["base_centro"], "sigma": salvata["base_sigma"], "n": salvata["base_n"]}
        return rif, dict(rif, report=salvata["base_report"], manuale=salvata["base_manuale"], completa=True, lsl=lsl, usl=usl)
    if salvata and salvata["base_manuale"] and salvata["base_report"] in ids:
        pezzi = xs[ids.index(salvata["base_report"]):]
        rif = spc.base_riferimento(pezzi)
        if rif:
            return rif, dict(rif, report=salvata["base_report"], manuale=True, completa=True, lsl=lsl, usl=usl)
        rif = None
        if len(pezzi) >= 2 and spc.sigma_breve(pezzi) > 0:
            rif = {"centro": spc.media(pezzi), "sigma": spc.sigma_breve(pezzi), "n": len(pezzi)}
        return rif, {"report": salvata["base_report"], "manuale": True, "completa": False, "n": len(pezzi), "lsl": lsl, "usl": usl}
    rif = spc.base_riferimento(xs)
    if rif:
        return rif, dict(rif, report=ids[0], manuale=False, completa=True, lsl=lsl, usl=usl)
    return None, {"report": None, "manuale": False, "completa": False, "n": len(xs)}


def stato_analisi(pn: str) -> dict | None:
    """L'analisi salvata del P/N è aggiornata? ``None`` = mai fatta; altrimenti ``{"il", "aggiornata", "finestra"}``:
    non aggiornata se ci sono report letti o esclusi dopo, se va rifatta (quote unite, limiti) o se la finestra è cambiata."""
    from django.db.models import Max

    from .models import ArticoloPN

    a = ArticoloPN.objects.filter(pn=pn).values("analisi_il", "da_rifare", "analisi_finestra").first()
    if not a or not a["analisi_il"]:
        return None
    firma = ReportCMM.objects.filter(pn=pn, righe__gt=0).aggregate(m=Max("letto_il"), e=Max("escluso_il"))
    ultimo = max((x for x in (firma["m"], firma["e"]) if x), default=None)
    vecchia = bool(a["da_rifare"] or (ultimo and ultimo > a["analisi_il"])
                   or (a["analisi_finestra"] and a["analisi_finestra"] != finestra()))
    return {"il": a["analisi_il"], "aggiornata": not vecchia, "finestra": a["analisi_finestra"] or finestra()}


def analisi_salvata(pn: str, prog: str | None = None, pk: int | None = None, stato=False) -> list[dict]:
    """L'analisi delle quote per le pagine, letta da ``QuotaCapacita`` (una riga per quota, ``pk`` = id stabile):
    solo il programma ``prog`` o la quota ``pk`` se indicati, così una pagina non decomprime tutto il P/N.

    Se l'analisi salvata non è aggiornata si mostra comunque (le pagine scrivono «In aggiornamento») e il P/N va in
    coda per essere rifatto subito in background. Solo un P/N mai analizzato si calcola qui (``analisi_pn``, in cache)."""
    from .models import QuotaCapacita

    st = stato_analisi(pn) if stato is False else stato
    if st:
        qs = QuotaCapacita.objects.filter(pn=pn)
        if prog is not None:
            qs = qs.filter(prog=(prog or "")[:200])
        if pk is not None:
            qs = qs.filter(pk=pk)
        righe = []
        for qpk, dz, dt in qs.values_list("pk", "dati_z", "dati"):
            r = decomprimi(dz, dt)
            if r is not None:
                r["pk"] = qpk
                righe.append(r)
        if righe:
            if not st["aggiornata"]:
                _accoda(pn)
            righe.sort(key=lambda r: (r["prog"], r["quota"].get("ordine", 0), r["quota"]["nome"]))
            return righe
    _accoda(pn)
    righe = analisi_pn(pn)
    if prog is not None:
        righe = [r for r in righe if (r["prog"] or "")[:200] == (prog or "")[:200]]
    return righe


def _accoda(pn: str) -> None:
    """Rifà l'analisi del P/N in background (una volta sola anche con più pagine aperte)."""
    try:
        from .tasks import accoda_analisi

        accoda_analisi(pn)
    except Exception:  # pragma: no cover - senza coda la rifà il giro
        logger.warning("analisi del P/N non accodata", exc_info=True)


def quote_da_guardare_conta(pn: str) -> int:
    """Quante quote da guardare (``spc.da_guardare``) ha il P/N nei programmi in uso, dalle colonne salvate."""
    from django.db.models import Q

    from .models import QuotaCapacita

    return QuotaCapacita.objects.filter(Q(fuori_ultimo=True) | Q(verdetto__in=spc.SOTTO_OBIETTIVO),
                                        pn=pn, attiva=True).count()


def quote_critiche(pn: str, ultimi: int | None = None, quante: int = 6) -> list[dict]:
    """Le quote da guardare del P/N (``spc.da_guardare``): fuori nell'ultimo report, poi dal rischio più alto."""
    righe = [r for r in (analisi_pn(pn, ultimi) if ultimi else analisi_salvata(pn)) if spc.da_guardare(r["fuori_ultimo"], r.get("verdetto"))]
    righe.sort(key=lambda r: (not r["fuori_ultimo"], -(r["rischio"] or 0), r["indice"] if r["indice"] is not None else 9))
    return righe[:quante]


def _cella_mappa(fuori: int, misurati: int, lunedi) -> dict:
    """Una cella della mappa P/N × settimana: report con quote fuori su report misurati, colore dalla quota fuori."""
    from datetime import timedelta

    if not misurati:
        livello = "vuoto"
    elif not fuori:
        livello = "zero"
    else:
        r = fuori / misurati
        livello = "basso" if r <= 0.12 else ("medio" if r <= 0.25 else "alto")
    return {"fuori": fuori, "n": misurati, "livello": livello, "da": lunedi, "a": lunedi + timedelta(days=6)}


def settimane_mappa(settimane: int = 12) -> list[dict]:
    """Le colonne della mappa: lunedì e numero ISO della settimana, dalla più vecchia."""
    from datetime import timedelta

    oggi = timezone.localdate()
    inizio = oggi - timedelta(days=oggi.weekday() + 7 * (settimane - 1))
    return [{"da": inizio + timedelta(days=7 * k), "n": (inizio + timedelta(days=7 * k)).isocalendar()[1]} for k in range(settimane)]


def _quote_da_guardare_qs():
    """Le quote da guardare (stessa regola di ``spc.da_guardare``) dei programmi in uso, di tutti i P/N.

    Sono decine di migliaia su una tabella con righe grosse (l'analisi compressa sta nella riga): chi le scorre
    legge prima solo le colonne dell'indice ``prod_qcap_guardare`` e poi, per chiave, le poche righe che servono.
    """
    from django.db.models import Q

    from .models import QuotaCapacita

    return QuotaCapacita.objects.filter(Q(fuori_ultimo=True) | Q(verdetto__in=spc.SOTTO_OBIETTIVO), attiva=True)


_LOTTO_QUOTE = 500     # righe lette per chiave a ogni query (sotto il limite di parametri di SQL Server)


def quote_da_guardare_per_pn(per_pn: int, campi: tuple[str, ...]) -> dict[str, list[dict]]:
    """Per ogni P/N le prime ``per_pn`` quote da guardare (prima quelle fuori nell'ultimo report, poi dall'indice
    più basso), con le sole colonne ``campi``.

    Per l'indice dell'assistente. Prima leggeva tutte le quote da guardare con 15 colonne (circa 60.000 righe e
    173.000 pagine a giro, in media 7 s e fino a 204 s: misura di produzione del 10/12/2026) per tenerne 25 a P/N.
    """
    from .models import QuotaCapacita

    scelte: dict[str, list[int]] = {}
    for pk, pn in _quote_da_guardare_qs().order_by("pn", "-fuori_ultimo", "indice", "pk").values_list("pk", "pn"):
        del_pn = scelte.setdefault(pn, [])
        if len(del_pn) < per_pn:
            del_pn.append(pk)
    ids = [pk for del_pn in scelte.values() for pk in del_pn]
    righe: dict[int, dict] = {}
    for i in range(0, len(ids), _LOTTO_QUOTE):
        for r in QuotaCapacita.objects.filter(pk__in=ids[i:i + _LOTTO_QUOTE]).values("pk", *campi):
            righe[r["pk"]] = r
    return {pn: [righe[pk] for pk in del_pn if pk in righe] for pn, del_pn in scelte.items()}


def quote_da_guardare_tutte(pns: list[str], quante: int = 15, totale: dict | None = None) -> list:
    """Le quote da guardare di questi P/N, dalla tabella precalcolata ``QuotaCapacita``: fuori nell'ultimo report,
    o sotto obiettivo (stessa regola di ``spc.da_guardare``), dal rischio più alto."""
    from .models import QuotaCapacita

    # niente «pn IN (centinaia di P/N)»: si scorrono chiave e P/N delle quote da guardare già ordinate (colonne
    # dell'indice, non le righe intere), si tengono quelle dei P/N scelti e si leggono per chiave solo le prime
    scelti, ids, in_tutto = set(pns), [], 0
    for pk, pn in _quote_da_guardare_qs().order_by("-fuori_ultimo", "-rischio", "indice", "pk").values_list("pk", "pn"):
        if pn in scelti:
            in_tutto += 1
            if len(ids) < quante:
                ids.append(pk)
    per_chiave = QuotaCapacita.objects.in_bulk(ids)
    out = [per_chiave[pk] for pk in ids if pk in per_chiave]
    if totale is not None:          # quante sono in tutto, per scriverlo in pagina
        totale["n"] = in_tutto
    return out


def cruscotto(giorni: int = 30, settimane: int = 12) -> list[dict]:
    """Una riga per P/N con report: fuori negli ultimi ``giorni``, per settimana report con fuori su report misurati
    (``celle``, la mappa), ultimo report (letture SQL veloci) e, dall'analisi precalcolata in ``ArticoloPN``, quote
    fuori nell'ultimo report e con Cpk sotto 1,33 (``analisi_pronta`` falso = non ancora calcolata).
    Ordinate dalla più grave."""
    from datetime import timedelta

    from django.db.models import Count, Max, Q

    oggi = timezone.localdate()
    dal = oggi - timedelta(days=giorni)
    inizio_sett = oggi - timedelta(days=oggi.weekday() + 7 * (settimane - 1))
    validi = ReportCMM.objects.filter(righe__gt=0, escluso=False)
    righe = {r["pn"]: r for r in validi.values("pn").annotate(
        n=Count("id"), fuori_rec=Count("id", filter=Q(fuori__gt=0, data__gte=dal)), ultima=Max("data"))}
    if not righe:
        return []
    sett: dict[str, list[int]] = {pn: [0] * settimane for pn in righe}
    misurati: dict[str, list[int]] = {pn: [0] * settimane for pn in righe}
    for pn, d, f in validi.filter(data__gte=inizio_sett, data__lte=oggi).values_list("pn", "data", "fuori"):
        k = (d - inizio_sett).days // 7
        if 0 <= k < settimane and pn in sett:
            misurati[pn][k] += 1
            if f:
                sett[pn][k] += 1

    # con ROW_NUMBER() per P/N: una riga per P/N (una sottoquery in .annotate() non raggruppa e dava una riga per
    # report), senza liste lunghe in IN (mssql-django le trasforma in una tabella temporanea)
    from django.db.models import F, Window
    from django.db.models.functions import RowNumber

    numerati = validi.annotate(rn=Window(RowNumber(), partition_by=[F("pn")], order_by=[F("data").desc(), F("modificato").desc(), F("id").desc()]))
    ultimi = {pn: (sn, d, rid) for pn, sn, d, rid in numerati.filter(rn=1).values_list("pn", "seriale", "data", "id")}
    from .models import ArticoloPN

    # tutto il catalogo (qualche centinaio di righe) e filtro in Python: niente IN con centinaia di P/N
    calcolati = {a["pn"]: a for a in ArticoloPN.objects.values(
        "pn", "quote_non_capaci", "quote_fuori_ultimo", "analisi_il", "rischio_max", "salute") if a["pn"] in righe}
    out = []
    for pn, r in righe.items():
        a = calcolati.get(pn) or {}
        pronto = a.get("analisi_il") is not None
        out.append({
            "pn": pn, "n": r["n"], "fuori_rec": r["fuori_rec"], "settimane": sett[pn], "max_sett": max(sett[pn]) or 1,
            "analisi_pronta": pronto, "analisi_il": a.get("analisi_il"),
            "celle": [_cella_mappa(f, n, inizio_sett + timedelta(days=7 * k)) for k, (f, n) in enumerate(zip(sett[pn], misurati[pn]))],
            # dall'analisi precalcolata (articoli.analizza, nel giro): la pagina non ricalcola
            "cpk_bassi": a.get("quote_non_capaci", 0) if pronto else 0,
            "fuori_ultimo": a.get("quote_fuori_ultimo", 0) if pronto else 0,
            "rischio": a.get("rischio_max") if pronto else None, "salute": a.get("salute") if pronto else None,
            "ultimo": ultimi.get(pn),
        })
    dal_attivo = oggi - timedelta(days=giorni_attivo())
    for r in out:
        ultima = righe[r["pn"]]["ultima"]
        r["ultima"] = ultima
        r["attivo"] = bool(ultima and ultima >= dal_attivo)
        r["da_guardare"] = pn_da_guardare(r["cpk_bassi"], r["fuori_ultimo"], r["fuori_rec"], r["attivo"])
        r["barre"] = [{"x": k * 9, "h": max(1, round(v / r["max_sett"] * 20)) if v else 1, "v": v}
                      for k, v in enumerate(r["settimane"])]
        for b in r["barre"]:
            b["y"] = 22 - b["h"]
    out.sort(key=lambda r: (not r["attivo"], r["salute"] if r["salute"] is not None else 101, -r["fuori_ultimo"], -r["fuori_rec"], r["pn"]))
    return out


def report_primo_articolo(op: str) -> ReportCMM | None:
    """Per il FAI: il primo report CMM valido dell'OP."""
    if not op:
        return None
    return (ReportCMM.objects.filter(op=op.replace("-", "/"), righe__gt=0, escluso=False)
            .order_by("data", "modificato", "id").first())


def capacita_dopo(report: ReportCMM, quante: int = 8) -> list[dict]:
    """Quote del report del primo articolo con il Cpk sui pezzi successivi dello stesso programma (peggiori prima)."""
    righe = []
    analisi = {(a["prog"], a["quota"]["id"]): a for a in analisi_salvata(report.pn, prog=report.programma_base)}
    id_di = quote_revisioni.id_del_report(report)
    for m in report.misure.all():
        a = analisi.get((report.programma_base, id_di(m)))
        righe.append({"misura": m, "cpk": a["indice"] if a else None,
                      "id": id_di(m)})
    righe.sort(key=lambda r: (not r["misura"].fuori, r["cpk"] if r["cpk"] is not None else 9))
    return righe[:quante]
