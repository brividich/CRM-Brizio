"""La stessa quota fra le revisioni di un programma CMM (REV0, REV1…).

``programma_base`` mette insieme le revisioni, ma fra una e l'altra i ballon possono cambiare nome e quantità. Col solo
nome la stessa caratteristica si divideva in due quote e, peggio, un numero riusato per un'altra caratteristica finiva
nello stesso Cpk (caso del 30/12/2026: «004,01» parallelismo in REV0, rotondità in REV1).

Regola, dalla revisione più recente alla più vecchia (l'id della quota è quello della revisione più recente):

1. stesso tipo, stesso nominale e **descrizione uguale** (il titolo scritto nel report), con una sola candidata per
   parte: è la stessa quota anche se il ballon ha cambiato nome;
2. altrimenti vale il nome, se tipo e lato non dicono il contrario (e la descrizione, dove i ballon sono stati rinumerati);
3. nome uguale ma caratteristica diversa: la quota vecchia resta da sola, con la revisione nel nome («004,01 (REV0)»).

Fori uguali con la stessa descrizione, descrizioni solo simili e quote in numero diverso non si abbinano da soli: serve
una conferma. Una quota unita a mano (``AliasQuotaCMM``) vince sulla regola 1. Non si scrive niente nel database."""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from datetime import date
from difflib import SequenceMatcher

SIMILE = 0.6          # sotto, in una revisione rinumerata, due descrizioni con lo stesso ballon sono caratteristiche diverse
RINUMERATI = 3        # ballon che hanno cambiato numero perché la revisione conti come rinumerata
_BALLON = re.compile(r"\d+(?:,\d+)?\|")            # solo il numero: «004,01», non «Rot AG»
# nomi diversi dello stesso tipo fra le versioni del software CMM
_TIPI_UGUALI = {"distance": "length", "profile": "profileofasurface", "surfaceprofile": "profileofasurface",
                "profileofaline": "lineprofile", "angularity": "angle"}
_REV = re.compile(r"_(REV[\w-]*?)(?=_|$)", re.I)
_LATO = re.compile(r"\bLATO(?: FORO)? ([A-Z0-9]{1,2})\b")
_DIAMETRO = re.compile(r"\bDIAMETRO ([A-Z])\b")


def descrizione(testo: str) -> str:
    """La descrizione confrontabile: maiuscola, senza accenti, segni e spazi doppi."""
    t = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9.+]+", " ", t).strip()


def _discordi(a: str, b: str) -> bool:
    """Le due descrizioni indicano lati o diametri diversi («lato D» e «lato F»)."""
    for regola in (_LATO, _DIAMETRO):
        x, y = regola.search(a), regola.search(b)
        if x and y and x.group(1) != y.group(1):
            return True
    return False


def somiglianza(a: str, b: str) -> float:
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    return max(SequenceMatcher(None, a, b).ratio(), 2 * len(ta & tb) / max(1, len(ta) + len(tb)))


def _stesso_titolo(a: str, b: str) -> bool:
    """Lo stesso titolo, anche se in uno dei due report è tagliato dai puntini («FORATURA SUPERIORE ...») o ha davanti il
    titolo del gruppo («QUOTE ALFA CILINDRI ANTERIORI» e «CILINDRI ANTERIORI»)."""
    if not a or not b:
        return False
    if a == b or (min(len(a), len(b)) > 8 and (a.endswith(" " + b) or b.endswith(" " + a))):
        return True
    return any("..." in x and len(x.split("...")[0].strip()) > 3 and y.startswith(x.split("...")[0].strip()) for x, y in ((a, b), (b, a)))


def tipo_canonico(tipo: str) -> str:
    """Il tipo di caratteristica, uguale fra le versioni del software CMM («distance» e «length»)."""
    t = (tipo or "").strip().lower()
    return _TIPI_UGUALI.get(t, t)


def compatibili(a: dict, b: dict, rinumerata: bool = False) -> bool:
    """Due quote con lo stesso nome e nominale possono essere la stessa caratteristica? Nel dubbio sì: un titolo
    riscritto o tagliato («Foratura superiore …») non basta a dividere lo storico. ``rinumerata``: in quella revisione i
    ballon hanno cambiato numero, quindi il numero da solo non prova niente e conta anche la descrizione."""
    if a["tipo"] and b["tipo"] and a["tipo"] != b["tipo"]:
        # il software CMM ha cambiato etichetta («diametro» -> «posizione») a una quota rimasta uguale in tutto il resto
        return bool(not rinumerata and a.get("tolleranza") and a.get("tolleranza") == b.get("tolleranza")
                    and (abs(a["nominale"]) > 1e-9 or _stesso_titolo(a["descrizione"], b["descrizione"])))
    if a["descrizione"] and b["descrizione"]:
        if _discordi(a["descrizione"], b["descrizione"]):
            return False
        # forma e posizione hanno tutte nominale 0: lì il nominale non distingue niente
        if rinumerata and abs(a["nominale"]) < 1e-9 and somiglianza(a["descrizione"], b["descrizione"]) < SIMILE:
            return False
    return True


def versione(programma: str) -> str:
    """«151_…_ZPN_REV0» -> «REV0» (il nome intero se la revisione non si riconosce)."""
    m = _REV.search(programma or "")
    return m.group(1).upper() if m else (programma or "senza revisione")[-30:]


def etichette(programmi) -> dict[str, str]:
    """Programma -> nome corto della revisione; se due coincidono («…_REV0» e «…_REV0_revisione») anche quello che segue."""
    corte = {p: versione(p) for p in programmi}
    doppie = [e for e in corte.values() if list(corte.values()).count(e) > 1]
    for p, e in corte.items():
        m = _REV.search(p)
        if e in doppie and m:
            corte[p] = p[m.start(1):].upper()[:40]
    return corte


def nome_separato(qid: str, nel_report: str) -> str:
    """La revisione da scrivere nel nome se la quota è stata separata («004,01(REV0)|0.0000» -> «REV0»), altrimenti vuoto."""
    chiave, inizio = qid.rpartition("|")[0], nel_report.rpartition("|")[0] + "("
    return chiave[len(inizio):-1] if chiave.startswith(inizio) and chiave.endswith(")") else ""


def _firma(q: dict) -> tuple:
    return q["tipo"], q["mmc"], round(q["nominale"], 3), q["descrizione"]


def abbina(versioni: list[tuple[str, dict[str, dict]]], a_mano: set[str] = frozenset()) -> dict[tuple[str, str], str]:
    """``versioni``: ``[(programma, {id nel report: quota})]`` dalla più recente. Torna solo ciò che cambia:
    ``{(programma, id nel report): id della quota}``. Mai due quote della stessa revisione sotto lo stesso id."""
    nomi = etichette([p for p, _q in versioni])
    note: dict[str, dict] = {}
    separate: dict[str, list[str]] = defaultdict(list)
    out: dict[tuple[str, str], str] = {}
    for programma, quote in versioni:
        per_firma_note, per_firma = defaultdict(list), defaultdict(list)
        for qid, q in note.items():
            per_firma_note[_firma(q)].append(qid)
        for qid, q in quote.items():
            per_firma[_firma(q)].append(qid)
        dest: dict[str, str] = {}
        for firma, ids in per_firma.items():
            candidate = per_firma_note.get(firma, [])
            if firma[3] and len(ids) == 1 and len(candidate) == 1 and ids[0] not in a_mano:
                omonima = quote.get(candidate[0]) if candidate[0] != ids[0] else None
                # la revisione ha già una quota con quel nome e la stessa caratteristica (titolo tagliato): il posto è suo
                if omonima and compatibili(omonima, note[candidate[0]]) and _stesso_titolo(omonima["descrizione"], firma[3]):
                    continue
                dest[ids[0]] = candidate[0]
        rinumerata = sum(1 for q, d in dest.items() if q != d and _BALLON.match(q) and _BALLON.match(d)) >= RINUMERATI
        prese = set(dest.values())
        nuove = {}
        for qid, q in quote.items():
            if qid in dest:
                continue
            if qid not in note:
                nuove[qid] = q
                continue
            sola = next((x for x in (qid, *separate[qid]) if x not in prese
                         and compatibili(q, note[x], rinumerata and bool(_BALLON.match(qid)))), None)
            if sola is None:
                chiave, _, nom = qid.rpartition("|")
                sola = f"{chiave}({nomi[programma]})|{nom}"
                separate[qid].append(sola)
                nuove[sola] = q
            prese.add(sola)
            dest[qid] = sola
        note.update(nuove)
        out.update({(programma, qid): d for qid, d in dest.items() if d != qid})
    return out


def mappa(pn: str, prog: str) -> dict[tuple[str, str], str]:
    """``{(programma con revisione in maiuscolo, id nel report): id della quota}`` del programma, solo per le quote che cambiano id.
    Vuota (una query leggera) se il programma ha una revisione sola."""
    from django.core.cache import cache
    from django.db.models import Count, Max

    from .models import AliasQuotaCMM, MisuraCMM, ReportCMM
    from .report_cmm_indice import id_quota

    righe = list(ReportCMM.objects.filter(pn=pn, programma_base=prog, righe__gt=0).order_by().values("programma")
                 .annotate(ultima=Max("data"), letto=Max("letto_il"), n=Count("id")))
    if len(righe) < 2:
        return {}
    a_mano = set(AliasQuotaCMM.objects.filter(pn=pn, prog_origine=prog).values_list("quota_origine", flat=True))
    firma = (max(r["letto"] for r in righe), sum(r["n"] for r in righe), len(righe), sorted(a_mano))
    chiave = f"prod_cmm_rev2:{pn}:{prog}"
    trovata = cache.get(chiave)
    if trovata and trovata[0] == firma:
        return trovata[1]
    quote: dict[str, dict] = defaultdict(dict)          # maiuscole: SQL Server non le distingue, Python sì
    # una riga per quota e revisione: dell'ultima volta che è stata misurata (descrizioni corrette a metà revisione)
    for m in (MisuraCMM.objects.filter(report__pn=pn, report__programma_base=prog, report__righe__gt=0).order_by()
              .values("report__programma", "chiave", "nominale", "tipo", "sezione", "nome")
              .annotate(u=Max("report__data"), ts=Max("tol_sup"), ti=Max("tol_inf"))):
        qid = id_quota(m["chiave"], m["nominale"])
        v = quote[m["report__programma"].upper()]
        if qid not in v or (m["u"] or date.min) >= v[qid]["ultima"]:
            v[qid] = {"tipo": tipo_canonico(m["tipo"]), "mmc": "(M)" in m["nome"], "nominale": m["nominale"],
                      "descrizione": descrizione(m["sezione"]), "tolleranza": (round(m["ts"], 4), round(m["ti"], 4)), "ultima": m["u"] or date.min}
    righe.sort(key=lambda r: (r["ultima"] or date.min, r["programma"]), reverse=True)
    out = abbina([(r["programma"].upper(), quote[r["programma"].upper()]) for r in righe], a_mano)
    cache.set(chiave, (firma, out), 3600)
    return out


def id_del_report(report):
    """Funzione misura -> id della quota in Analisi quote, per le misure di quel report."""
    from .report_cmm_indice import id_quota

    m_ = mappa(report.pn, report.programma_base)
    return lambda m: m_.get((report.programma.upper(), id_quota(m.chiave, m.nominale)), id_quota(m.chiave, m.nominale))


def filtro_misure(pn: str, prog: str, qid: str):
    """``Q`` sulle ``MisuraCMM`` del programma che appartengono alla quota ``qid``, in tutte le revisioni."""
    from django.db.models import Q

    from .report_cmm_indice import _split_quota

    def una(q):
        chiave, nom = _split_quota(q)
        return Q(chiave=chiave, nominale__gte=nom - 5e-5, nominale__lte=nom + 5e-5)

    m_ = mappa(pn, prog)
    altrove = [p for (p, q), _d in m_.items() if q == qid]
    filtro = una(qid)
    if altrove:
        filtro &= ~Q(report__programma__in=altrove)
    for (p, q), d in m_.items():
        if d == qid:
            filtro |= Q(report__programma=p) & una(q)
    return filtro
