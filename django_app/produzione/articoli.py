"""Anagrafica dei P/N (``ArticoloPN``): sincronizzazione dalle fonti e riepilogo precalcolato per il catalogo.

Fonti, senza mai sovrascrivere quello che è stato scritto a mano:
- OP (tabella ``ordini_produzione``): crea l'articolo, conta OP e OP aperti;
- KICK-OFF (``tasks.Project``): crea l'articolo, completa descrizione, cliente e revisione se vuoti;
- Registro FAI (``tasks.FaiArticolo``): completa il cliente se vuoto;
- cartelle P/N della share Collaudo: crea l'articolo, scrive la cartella;
- report CMM letti: numeri del riepilogo (report, ultimi 12 mesi, fuori negli ultimi 30 giorni, andamento) e,
  per i P/N con report recenti, Cpk peggiore e quote non capaci (``analisi_pn``, in cache).
"""
from __future__ import annotations

import logging
import time
from datetime import date, timedelta

from django.db.models import Count, Max, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone

from core import ordini_produzione as op_db
from core.sql_testi_fissi import aggiorna_righe
from tasks.identity import normalize_part_number

from . import report_cmm_indice as cmm
from . import spc
from .models import ArticoloPN, QuotaCapacita, ReportCMM

logger = logging.getLogger(__name__)

STATI_OP_CHIUSI = {"chiuso", "chiusa", "annullato", "annullata", "completato", "terminato", "evaso"}
CAMPI_RIEPILOGO = ["n_op", "op_aperti", "n_report", "n_report_12m", "fuori_30g", "ultimo_report", "andamento", "riepilogo_il"]


def _crea_mancanti(pn_origine: dict[str, str]) -> int:
    """Crea gli articoli dei P/N che non ci sono ancora. Niente ``ignore_conflicts``: SQL Server (mssql-django)
    non lo supporta. Se un giro in parallelo ne ha appena creato qualcuno, si ripiega su uno alla volta."""
    from django.db import IntegrityError, transaction

    esistenti = set(ArticoloPN.objects.values_list("pn", flat=True))
    da_creare: dict[str, str] = {}
    for pn, o in pn_origine.items():
        chiave = (pn or "")[:100]
        if chiave and chiave not in esistenti:
            da_creare.setdefault(chiave, o)
    if not da_creare:
        return 0
    try:
        with transaction.atomic():
            ArticoloPN.objects.bulk_create([ArticoloPN(pn=pn, origine=o) for pn, o in da_creare.items()], batch_size=500)
        return len(da_creare)
    except IntegrityError:
        creati = 0
        for pn, o in da_creare.items():
            _, nuovo = ArticoloPN.objects.get_or_create(pn=pn, defaults={"origine": o})
            creati += nuovo
        return creati


def _mesi_12(oggi: date) -> list[tuple[int, int]]:
    a, m = oggi.year, oggi.month
    out = []
    for _ in range(12):
        out.append((a, m))
        m -= 1
        if m == 0:
            a, m = a - 1, 12
    return out[::-1]


def sincronizza(cartelle: list[tuple[str, str, float]] | None = None, con_cpk_secondi: float = 0) -> dict:
    """Crea gli articoli mancanti dalle fonti e ricalcola il riepilogo di tutti. ``cartelle`` = l'elenco della
    share già fatto dal giro (altrimenti si legge, se la share è impostata). ``con_cpk_secondi`` > 0 ricalcola
    anche Cpk e quote non capaci dei P/N con report negli ultimi 12 mesi, finché c'è tempo."""
    oggi = date.today()
    origine: dict[str, str] = {}
    ops = op_db.elenco() if op_db.disponibile() else []
    for o in ops:
        pn = normalize_part_number(o.get("pn") or "")
        if pn:
            origine.setdefault(pn, "op")
    try:
        from tasks.models import Project

        progetti = list(Project.objects.exclude(part_number="").order_by("-id")
                        .values("part_number", "client_name", "descrizione_pezzo", "revisione"))
    except Exception:  # pragma: no cover - KICK-OFF non disponibile
        progetti = []
    for p in progetti:
        pn = normalize_part_number(p["part_number"])
        if pn:
            origine.setdefault(pn, "kickoff")
    try:
        from tasks.models import FaiArticolo

        clienti_fai = {normalize_part_number(pn): c for pn, c in FaiArticolo.objects.exclude(client_name="")
                       .order_by("-updated_at").values_list("part_number", "client_name")}
    except Exception:  # pragma: no cover - Registro FAI non disponibile
        clienti_fai = {}
    if cartelle is None and cmm.attivo():
        try:
            cartelle = cmm.cartelle_pn()
        except OSError:
            cartelle = []
    cartelle = cartelle or []
    for pn, _percorso, _m in cartelle:
        origine.setdefault(pn, "collaudo")
    creati = _crea_mancanti(origine)

    articoli = {a.pn: a for a in ArticoloPN.objects.all()}
    # Completa dai KICK-OFF (il più recente vince) e dalla share solo i campi vuoti.
    da_salvare_anagrafica = []
    visti_kick = set()
    for p in progetti:
        pn = normalize_part_number(p["part_number"])
        a = articoli.get(pn)
        if a is None or pn in visti_kick:
            continue
        visti_kick.add(pn)
        cambiato = False
        for campo, valore in (("descrizione", p["descrizione_pezzo"]), ("cliente", p["client_name"]), ("revisione", p["revisione"])):
            if valore and not getattr(a, campo):
                setattr(a, campo, valore[: ArticoloPN._meta.get_field(campo).max_length])
                cambiato = True
        if cambiato:
            da_salvare_anagrafica.append(a)
    for pn, cliente in clienti_fai.items():
        a = articoli.get(pn)
        if a is not None and not a.cliente and cliente:
            a.cliente = cliente[:180]
            if a not in da_salvare_anagrafica:
                da_salvare_anagrafica.append(a)
    for pn, percorso, _m in cartelle:
        a = articoli.get(pn)
        if a is not None and a.cartella_collaudo != percorso[:500]:
            a.cartella_collaudo = percorso[:500]
            if a not in da_salvare_anagrafica:
                da_salvare_anagrafica.append(a)
    ArticoloPN.objects.bulk_update(da_salvare_anagrafica, ["descrizione", "cliente", "revisione", "cartella_collaudo"], batch_size=500)

    # OP
    n_op: dict[str, int] = {}
    aperti: dict[str, int] = {}
    for o in ops:
        pn = normalize_part_number(o.get("pn") or "")
        if not pn:
            continue
        n_op[pn] = n_op.get(pn, 0) + 1
        if (o.get("stato") or "").strip().lower() not in STATI_OP_CHIUSI:
            aperti[pn] = aperti.get(pn, 0) + 1

    # Report CMM
    validi = ReportCMM.objects.filter(righe__gt=0, escluso=False)
    tot = {r["pn"]: r for r in validi.values("pn").annotate(
        n=Count("id"), ultimo=Max("data"),
        n12=Count("id", filter=Q(data__gte=oggi - timedelta(days=365))),
        f30=Count("id", filter=Q(data__gte=oggi - timedelta(days=30), fuori__gt=0)))}
    mesi = _mesi_12(oggi)
    per_mese: dict[str, dict] = {}
    for r in (validi.filter(data__gte=date(*mesi[0], 1)).annotate(mese=TruncMonth("data"))
              .values("pn", "mese").annotate(n=Count("id"))):
        if r["mese"]:
            per_mese.setdefault(r["pn"], {})[(r["mese"].year, r["mese"].month)] = r["n"]
    adesso = timezone.now()
    for pn, a in articoli.items():
        t = tot.get(pn, {})
        a.n_op, a.op_aperti = n_op.get(pn, 0), aperti.get(pn, 0)
        a.n_report, a.n_report_12m, a.fuori_30g = t.get("n", 0), t.get("n12", 0), t.get("f30", 0)
        a.ultimo_report = t.get("ultimo")
        pm = per_mese.get(pn, {})
        a.andamento = ",".join(str(pm.get(m, 0)) for m in mesi) if pm else ""
        a.riepilogo_il = adesso
    ArticoloPN.objects.bulk_update(list(articoli.values()), CAMPI_RIEPILOGO, batch_size=500)

    cpk = aggiorna_cpk(con_cpk_secondi) if con_cpk_secondi else 0
    return {"creati": creati, "articoli": len(articoli), "cpk": cpk}


def da_analizzare(pn: list[str] | None = None) -> list[ArticoloPN]:
    """Gli articoli la cui analisi è da rifare: mai fatta o più vecchia dell'ultimo report letto (o escluso) del P/N. Con ``pn``
    solo quelli; senza, tutti i P/N con report, dai mai analizzati e poi dai più vecchi."""
    letti = {}
    for pn_, l, e in ReportCMM.objects.filter(righe__gt=0).values("pn").annotate(l=Max("letto_il"), e=Max("escluso_il")).values_list("pn", "l", "e"):
        letti[pn_] = max(x for x in (l, e) if x) if (l or e) else None
    finestra = cmm.finestra()
    qs = ArticoloPN.objects.filter(pn__in=pn) if pn else ArticoloPN.objects.all()
    out = [a for a in qs if a.pn in letti and (a.analisi_il is None or a.da_rifare or (letti[a.pn] and letti[a.pn] > a.analisi_il)
                                                or (a.analisi_finestra and a.analisi_finestra != finestra))]
    # prima i mai analizzati, poi i P/N attivi (dal report più recente), poi gli altri dai più vecchi
    out.sort(key=lambda a: (a.analisi_il is not None, not cmm.pn_attivo(a.ultimo_report), -(a.ultimo_report or date.min).toordinal(),
                            a.analisi_il or timezone.now()))
    return out


def analizza(a: ArticoloPN) -> None:
    """Cpk peggiore, quote sotto obiettivo, in deriva e fuori nell'ultimo report dei programmi in uso del P/N, con le
    stesse regole di ``analisi_pn`` (Quote CMM, scheda P/N e catalogo leggono questi numeri), e l'analisi completa di
    ogni quota salvata compressa in ``QuotaCapacita`` (le pagine la leggono senza ricalcolare)."""
    inizio = timezone.now()
    finestra = cmm.finestra()
    righe = cmm.analisi_pn(a.pn, finestra, in_cache=False)
    # i numeri del P/N contano solo i programmi in uso (``attiva``): un programma vecchio non tiene il P/N «da guardare»
    in_uso = [r for r in righe if r.get("attiva", True)]
    valori = [r["indice"] for r in in_uso if r["indice"] is not None]      # il peggiore fra Cpk e Ppk
    a.cpk_peggiore = min(valori) if valori else None
    a.quote_non_capaci = sum(1 for r in in_uso if r.get("verdetto") in spc.SOTTO_OBIETTIVO)
    a.quote_deriva = sum(1 for r in in_uso if r["deriva"])
    a.quote_fuori_ultimo = sum(1 for r in in_uso if r["fuori_ultimo"])
    rischi = [r["rischio"] for r in in_uso if r.get("rischio") is not None]
    a.rischio_max = max(rischi) if rischi else None
    a.salute = salute(in_uso) if in_uso else None
    # una riga per quota (Quote CMM, pagina della quota, confronto della stessa caratteristica fra P/N)
    from django.db import transaction

    # aggiornate in posto: l'id della quota resta lo stesso da un giro all'altro (pagina della quota, link)
    campi = ["nome", "caratteristica", "nominale", "lsl", "usl", "n", "cpk", "ppk", "indice", "cpk_basso", "verdetto", "metodo",
             "rischio", "deriva", "fuori_ultimo", "famiglia", "dati", "dati_z", "ordine", "n_fuori", "ultima_data", "attiva", "media", "sigma_breve", "cpk_alto", "deriva_verso",
             "base_report", "base_centro", "base_sigma", "base_n", "base_lsl", "base_usl", "base_manuale", "aggiornato_il"]
    esistenti = {(q.prog, q.quota_id): q for q in QuotaCapacita.objects.filter(pn=a.pn)}
    nuove, cambiate, viste = [], [], set()
    for r in righe:
        chiave = ((r["prog"] or "")[:200], r["quota"]["id"][:260])
        if chiave in viste:
            continue
        viste.add(chiave)
        valori = dict(
            nome=(r["quota"]["nome"] or "")[:200], caratteristica=caratteristica(r["quota"]["nome"]),
            nominale=r["quota"]["nominale"], lsl=r.get("lsl"), usl=r.get("usl"), n=r["n"], cpk=r.get("cpk"), ppk=r.get("ppk"),
            indice=r.get("indice"), cpk_basso=r.get("cpk_basso"), verdetto=r.get("verdetto") or "", metodo=r.get("metodo") or "",
            rischio=r.get("rischio"), deriva=bool(r["deriva"]), fuori_ultimo=r["fuori_ultimo"], famiglia=r.get("famiglia"),
            dati="", dati_z=cmm.comprimi(r), ordine=r["quota"].get("ordine") or 0, n_fuori=r.get("n_fuori") or 0,
            ultima_data=r.get("ultima_data") or None, attiva=r.get("attiva", True), media=r.get("media"),
            sigma_breve=r.get("sigma_breve"), cpk_alto=r.get("cpk_alto"), deriva_verso=(r.get("deriva") or {}).get("verso") or "",
            **_campi_base(r.get("base") or {}))
        q = esistenti.get(chiave)
        if q is None:
            nuove.append(QuotaCapacita(pn=a.pn, prog=chiave[0], quota_id=chiave[1], **valori))
        else:
            for k, v in valori.items():
                setattr(q, k, v)
            q.aggiornato_il = inizio
            cambiate.append(q)
    sparite = [q.pk for k, q in esistenti.items() if k not in viste]
    with transaction.atomic():      # mai un istante senza le quote del P/N
        for i in range(0, len(sparite), 500):
            QuotaCapacita.objects.filter(pk__in=sparite[i:i + 500]).delete()
        QuotaCapacita.objects.bulk_create(nuove, batch_size=100)
        # una UPDATE per riga e non ``bulk_update``: 34 campi × 25 righe erano 850 ``WHEN`` per query, ognuna nuova per
        # SQL Server (1,8 s di compilazione l'una, dentro questa transazione: produzione, 14/12/2026)
        aggiorna_righe(cambiate, campi)
        a.analisi_il = inizio
        a.analisi_finestra = finestra
        a.save(update_fields=["cpk_peggiore", "quote_non_capaci", "quote_deriva", "quote_fuori_ultimo", "rischio_max",
                              "salute", "analisi_il", "analisi_finestra"])
        # «da rifare» solo se nessuno l'ha chiesto di nuovo mentre si calcolava (quote unite, limiti)
        ArticoloPN.objects.filter(pk=a.pk, da_rifare=True, modificato_il__lte=inizio).update(da_rifare=False)


def _campi_base(b: dict) -> dict:
    """I campi della base dei limiti di controllo da salvare (``report_cmm_indice._base_quota``): completa, si fissa;
    scelta a mano e ancora incompleta, si tiene il report di partenza; altrimenti nessuna base."""
    if b.get("completa"):
        return {"base_report": b.get("report"), "base_centro": b.get("centro"), "base_sigma": b.get("sigma"),
                "base_n": b.get("n") or 0, "base_lsl": b.get("lsl"), "base_usl": b.get("usl"), "base_manuale": bool(b.get("manuale"))}
    if b.get("manuale"):
        return {"base_report": b.get("report"), "base_centro": None, "base_sigma": None, "base_n": b.get("n") or 0,
                "base_lsl": b.get("lsl"), "base_usl": b.get("usl"), "base_manuale": True}
    return {"base_report": None, "base_centro": None, "base_sigma": None, "base_n": 0, "base_lsl": None, "base_usl": None,
            "base_manuale": False}


def richiedi_analisi(pn: str) -> None:
    """L'analisi del P/N va rifatta (quote unite o separate, base dei limiti cambiata): le pagine mostrano quella
    salvata con «In aggiornamento» e il P/N si rifà subito in background."""
    ArticoloPN.objects.filter(pn=pn).update(da_rifare=True, modificato_il=timezone.now())
    from .tasks import accoda_analisi

    accoda_analisi(pn, subito=True)


def caratteristica(nome: str) -> str:
    """Il nome della quota senza la numerazione del programma («021,00 Ø40 H7» → «Ø40 H7»), maiuscolo e con gli
    spazi normali: la stessa caratteristica su P/N diversi."""
    import re

    s = re.sub(r"^\s*\d+[.,]\d+\s*", "", str(nome or ""))
    return re.sub(r"\s+", " ", s).strip().upper()[:120] or str(nome or "")[:120].upper()


def salute(righe: list[dict]) -> int:
    """Salute CMM del P/N da 0 a 100, solo dalle misure: si parte da 100 e si toglie per il rischio più alto che il
    prossimo pezzo esca (fino a 40), le quote fuori nell'ultimo report (10 l'una, fino a 20), le quote non capaci
    (5 l'una, fino a 25) o al limite (2 l'una, fino a 10) e quelle in deriva (5 l'una, fino a 15)."""
    rischio = max((r.get("rischio") or 0) for r in righe)
    punti = 100
    punti -= min(40, round(rischio * 80))
    punti -= min(20, 10 * sum(1 for r in righe if r["fuori_ultimo"]))
    punti -= min(25, 5 * sum(1 for r in righe if r.get("verdetto") == "non capace"))
    punti -= min(10, 2 * sum(1 for r in righe if r.get("verdetto") == "al limite"))
    punti -= min(15, 5 * sum(1 for r in righe if r["deriva"]))
    return max(0, int(punti))


def aggiorna_cpk(secondi: float, pn: list[str] | None = None) -> int:
    """Rifà l'analisi (``analizza``) dei P/N da aggiornare (``da_analizzare``), finché c'è tempo."""
    scadenza = time.monotonic() + secondi
    fatti = 0
    for a in da_analizzare(pn):
        if time.monotonic() > scadenza:
            break
        try:
            if analizza_con_blocco(a):
                fatti += 1
        except Exception:  # pragma: no cover - un P/N difettoso non ferma gli altri
            logger.exception("analisi quote %s", a.pn)
    return fatti


def analizza_con_blocco(a: ArticoloPN) -> bool:
    """``analizza`` con un blocco per P/N: il giro e l'analisi in background non lavorano insieme sullo stesso P/N."""
    from django.core.cache import cache

    chiave = f"prod_analizza:{a.pn}"
    if not cache.add(chiave, 1, 900):
        return False
    try:
        analizza(a)
        return True
    finally:
        cache.delete(chiave)


def da_guardare(a: ArticoloPN, anomalie: int = 0, fai_codice: str = "") -> bool:
    """Un P/N «da guardare»: quote non capaci, report con quote fuori nell'ultimo mese, anomalie aperte,
    FAI da ripetere o da verificare."""
    return (cmm.pn_da_guardare(a.quote_non_capaci, a.quote_deriva, a.quote_fuori_ultimo, a.fuori_30g, cmm.pn_attivo(a.ultimo_report))
            or da_guardare_altro(anomalie, fai_codice))


def da_guardare_altro(anomalie: int = 0, fai_codice: str = "") -> bool:
    """«Da guardare» per motivi che non sono le misure: anomalie aperte, FAI da ripetere o da verificare."""
    return bool(anomalie or fai_codice in ("da_ripetere", "da_verificare"))
