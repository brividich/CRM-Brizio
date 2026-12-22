"""Dati delle pagine «Report CMM» e «Confronto report»: una funzione per pagina, usata da vista, export e test.

Le quote si identificano con ``id_quota`` (nome + nominale) e, nel confronto, si allineano anche fra programmi
diversi con le unioni fatte in Analisi quote (``AliasQuotaCMM``)."""
from __future__ import annotations

import re
from datetime import date

from django.db.models import Q

from . import spc
from .models import AliasQuotaCMM, ReportCMM
from .report_cmm_indice import analisi_salvata, id_quota, report_primo_articolo, stato_analisi, unilaterale, usata

MAX_CONFRONTO = 6
MAX_STESSO_OP = 12     # pezzi dello stesso OP nella pagina del pezzo
MAX_ALTRI_SN = 20      # altri report dello stesso S/N nella pagina del report
MAX_CRONOLOGIA = 12    # eventi dell'OP nella scheda OP
SOGLIA_CAMBIO = 0.20  # «cambia»: differenza fra primo e ultimo oltre il 20% della tolleranza
AL_LIMITE = spc.TOLLERANZA_AL_LIMITE   # tolleranza usata oltre l'80%


def _ordine(r: ReportCMM):
    return (r.data or date.min, r.modificato, r.id)


def stessi_programma(report: ReportCMM):
    """Report validi dello stesso P/N e programma (base), dal più vecchio."""
    return (ReportCMM.objects.filter(pn=report.pn, programma_base=report.programma_base, righe__gt=0, escluso=False)
            .order_by("data", "modificato", "id"))


def vicini(report: ReportCMM) -> tuple[ReportCMM | None, ReportCMM | None]:
    """Il pezzo prima e il pezzo dopo nello stesso programma (per data, poi per lettura)."""
    qs = stessi_programma(report).exclude(pk=report.pk)
    d = report.data or date.min
    m = report.modificato
    prima = qs.filter(Q(data__lt=d) | Q(data=d, modificato__lt=m) | Q(data=d, modificato=m, id__lt=report.id)).order_by("-data", "-modificato", "-id").first()
    dopo = qs.filter(Q(data__gt=d) | Q(data=d, modificato__gt=m) | Q(data=d, modificato=m, id__gt=report.id)).order_by("data", "modificato", "id").first()
    return prima, dopo


def _posizione(u: float | None) -> float | None:
    """Tolleranza usata (−1 … +1 ai limiti) → posizione 0–100 nella barra, con la tolleranza fra 15 e 85."""
    if u is None:
        return None
    return max(1.0, min(99.0, 50 + u * 35))


def grafico(nominale: float, lsl: float, usl: float, x: float) -> dict | None:
    """Geometria del grafico di deviazione del protocollo, in unità 0–100 della larghezza.

    Bilaterali: limiti a 15 e 85, avviso all'``AL_LIMITE`` della metà tolleranza, barra dal centro della
    tolleranza alla misura, nominale tratteggiato (``nom_x``, assente se cade fuori dal grafico).
    Unilaterali (forma, posizione): lo zero (ideale) a 10, il limite a 80, barra da zero alla misura."""
    banda = usl - lsl
    if banda <= 0:
        return None
    if unilaterale(nominale, lsl, usl):
        a, b = 10.0, 80.0
        pos = lambda t: a + t / usl * (b - a)  # noqa: E731
        zona, avviso = (a, b), (a, pos(usl * AL_LIMITE))
        origine = a
    else:
        a, b = 15.0, 85.0
        pos = lambda t: a + (t - lsl) / banda * (b - a)  # noqa: E731
        c, mezza = (lsl + usl) / 2, banda / 2
        zona, avviso = (a, b), (pos(c - mezza * AL_LIMITE), pos(c + mezza * AL_LIMITE))
        origine = 50.0  # la barra parte dal centro della tolleranza, come «Usata»
    xm = max(2.0, min(98.0, pos(x)))
    return {
        "zona_x": round(zona[0], 2), "zona_w": round(zona[1] - zona[0], 2),
        "avviso_x": round(avviso[0], 2), "avviso_w": round(avviso[1] - avviso[0], 2),
        "lim2": round(zona[1], 2), "nom": round(origine, 2), "x": round(xm, 2),
        "nom_x": round(pos(nominale), 2) if 2 <= pos(nominale) <= 98 else None,
        "barra_x": round(min(origine, xm), 2), "barra_w": round(abs(xm - origine), 2),
        "fuori_scala": pos(x) < 2 or pos(x) > 98,
    }


def righe_report(report: ReportCMM, stato=False) -> dict:
    """Tutte le quote del report con tolleranza usata, grafico di deviazione, stato (``fuori``, ``verifica``,
    ``limite``, ``ok``), differenza dal pezzo prima, Cpk e serie degli ultimi 30 pezzi del programma.
    Prima le fuori, poi quelle da verificare, poi l'ordine del report (``gruppi`` le ridà nell'ordine del report)."""
    prima, dopo = vicini(report)
    prec = {}
    if prima:
        prec = {id_quota(m.chiave, m.nominale): m.misurato for m in prima.misure.all()}
    analisi = {a["quota"]["id"]: a for a in analisi_salvata(report.pn, prog=report.programma_base, stato=stato)}
    righe = []
    for m in report.misure.all():
        qid = id_quota(m.chiave, m.nominale)
        lsl, usl = m.nominale + m.tol_inf, m.nominale + m.tol_sup
        u = usata(m.misurato, m.nominale, lsl, usl)
        a = analisi.get(qid)
        limite = u is not None and abs(u) > AL_LIMITE and not m.fuori
        ecc = None
        if m.fuori:
            ecc = m.misurato - usl if m.misurato > usl else m.misurato - lsl
        righe.append({
            "m": m, "id": qid, "idt": etichetta_id(m.tipo), "segn": [], "u": u, "u_pct": round(abs(u) * 100) if u is not None else None,
            "pos": _posizione(u), "limite": limite,
            "stato": "fuori" if m.fuori else ("verifica" if m.da_verificare else ("limite" if limite else "ok")),
            "dev": m.misurato - m.nominale, "ecc": ecc, "lsl": lsl, "usl": usl,
            "g": grafico(m.nominale, lsl, usl, m.misurato),
            "delta": (m.misurato - prec[qid]) if qid in prec else None,
            "prima": prec.get(qid),
            "cpk": a["cpk"] if a else None, "cp": a.get("cp") if a else None, "deriva": bool(a and a["deriva"]),
            "ppk": a.get("ppk") if a else None, "indice": a.get("indice") if a else None,
            "cpk_basso": a.get("cpk_basso") if a else None, "cpk_alto": a.get("cpk_alto") if a else None, "verdetto": a.get("verdetto") if a else None,
            "rischio": a.get("rischio") if a else None, "controllo": a.get("controllo") if a else None,
            "media": a.get("media") if a else None, "sd": a.get("sd") if a else None,
            "n_fuori": a["n_fuori"] if a else None, "n": a["n"] if a else None,
            "serie": (a.get("serie") or []) if a else [], "pk": a.get("pk") if a else None,
        })
    righe.sort(key=lambda r: (not r["m"].fuori, not r["m"].da_verificare, r["m"].indice))
    conta = {
        "tutte": len(righe), "fuori": sum(r["m"].fuori for r in righe), "limite": sum(r["limite"] for r in righe),
        "verifica": sum(1 for r in righe if r["stato"] == "verifica"),
        "cambiate": sum(1 for r in righe if r["delta"] is not None and r["u"] is not None and _banda(r["m"])
                        and abs(r["delta"]) / _banda(r["m"]) > SOGLIA_CAMBIO),
    }
    return {"righe": righe, "prima": prima, "dopo": dopo, "conta": conta}


MAX_PROGRAMMI_UNITI = 12


def etichette_programmi(pn: str, programmi: list[str]) -> dict[str, str]:
    """Nome corto di ogni programma, senza il P/N che si ripete in tutti («110_ABC123_EB_ZP» -> «110_EB_ZP»). Se due
    nomi corti coincidono restano quelli interi. La stessa regola è in ``analisi_quote.js`` (``etichetteProg``)."""
    corti = {}
    for p in programmi:
        corto = re.sub(r"_{2,}", "_", p.replace(pn, "")).strip("_ ") if pn else p
        corti[p] = corto or p or "(senza nome)"
    if len(set(corti.values())) < len(corti):
        return {p: p or "(senza nome)" for p in programmi}
    return corti


def programmi_del_pezzo(report: ReportCMM, altri: list[ReportCMM], scelti: list[str]) -> list[dict]:
    """Gli altri programmi che hanno misurato lo stesso pezzo, ognuno col suo ultimo report valido (come l'esito nella
    pagina del pezzo): quelli che si possono unire al protocollo di ``report``. ``altri`` dal più vecchio."""
    ultimi: dict[str, ReportCMM] = {}
    for r in altri:
        if not r.escluso and r.programma_base != report.programma_base:
            ultimi.pop(r.programma_base, None)
            ultimi[r.programma_base] = r
    nomi = etichette_programmi(report.pn, [report.programma_base, *ultimi])
    return [{"prog": p, "nome": nomi[p], "r": r, "scelto": p in scelti, "altro_op": r.op != report.op}
            for p, r in list(ultimi.items())[-MAX_PROGRAMMI_UNITI:]]


def segna_ripetute(righe: list[dict]) -> int:
    """Protocollo unito: la stessa quota (nome e nominale) misurata in più programmi resta una riga per programma, ma
    ogni riga dice dove altro è misurata e quanto vale (``anche``). Ritorna quante quote sono ripetute."""
    per_quota: dict[str, list[dict]] = {}
    for r in righe:
        per_quota.setdefault(r["id"], []).append(r)
    n = 0
    for gruppo in per_quota.values():
        progs = {r["prog"] for r in gruppo}
        if len(progs) < 2:
            continue
        n += 1
        for r in gruppo:
            r["anche"] = [{"nome": a["prog_nome"], "x": a["m"].misurato} for a in gruppo if a["prog"] != r["prog"]]
    return n


_GRAVITA = {"fuori": 3, "verifica": 2, "limite": 1, "ok": 0}


def gruppi(righe: list[dict]) -> list[dict]:
    """Le righe raggruppate per sezione del report (come nel protocollo CMM), nell'ordine del report; per ogni
    gruppo lo stato peggiore e i contatori."""
    out: dict[str, dict] = {}
    for r in sorted(righe, key=lambda r: r["m"].indice):
        nome = (r["m"].sezione or "").strip() or "Senza gruppo"
        g = out.setdefault(nome, {"nome": nome, "righe": [], "stato": "ok", "fuori": 0})
        g["righe"].append(r)
        g["fuori"] += r["stato"] == "fuori"
        if _GRAVITA[r["stato"]] > _GRAVITA[g["stato"]]:
            g["stato"] = r["stato"]
    return list(out.values())


def pannello(righe: list[dict], report: ReportCMM) -> list[dict]:
    """I dati del pannello di dettaglio (a destra del protocollo), uno per riga, per ``json_script``."""
    out = []
    for r in righe:
        m = r["m"]
        out.append({
            "i": r.get("k", m.indice), "nome": m.nome, "gruppo": (m.sezione or "").strip(), "tipo": m.tipo, "idt": r["idt"], "segn": r["segn"], "stato": r["stato"], "nom": m.nominale, "sup": m.tol_sup,
            "inf": m.tol_inf, "x": m.misurato, "dev": r["dev"], "ecc": r["ecc"], "u": r["u_pct"], "prima": r["prima"],
            "cpk": r["cpk"], "cp": r["cp"], "deriva": r["deriva"], "media": r["media"], "sd": r["sd"],
            "ppk": r["ppk"], "indice": r["indice"], "cpk_basso": r["cpk_basso"], "cpk_alto": r["cpk_alto"], "verdetto": r["verdetto"],
            "rischio": r["rischio"], "controllo": r["controllo"],
            "n_fuori": r["n_fuori"], "n": r["n"], "lsl": r["lsl"], "usl": r["usl"], "chiave": m.chiave,
            "serie": r["serie"], "corrente": report.pk, "pk": r["pk"],
        })
    return out


_ID_PROFILO = {"surfaceprofile": ("⌓", "Profilo di superficie"), "profileofasurface": ("⌓", "Profilo di superficie"),
               "lineprofile": ("⌒", "Profilo di linea"), "profileofaline": ("⌒", "Profilo di linea")}


def simboli_id() -> dict:
    """Tipo del report (minuscolo, solo lettere) -> [simbolo, nome]: la stessa tabella di ``etichetta_id`` per le pagine
    che disegnano le quote nel browser (Analisi quote)."""
    from anomalie.dettaglio_controllo import CARATTERISTICHE
    from anomalie.report_cmm import TIPI_ZEISS

    out = {k: [CARATTERISTICHE[c][0], CARATTERISTICHE[c][1]] for k, c in TIPI_ZEISS.items() if c in CARATTERISTICHE}
    out.update({k: list(v) for k, v in _ID_PROFILO.items()})
    return out


def etichetta_id(tipo: str) -> dict | None:
    """La colonna «ID» del report (il tipo di caratteristica scritto sopra il simbolo) con simbolo e nome in italiano:
    «Profile of a surface» -> ⌓ Profilo di superficie. Tipo non riconosciuto: il testo del report così com'è."""
    from anomalie.dettaglio_controllo import CARATTERISTICHE
    from anomalie.report_cmm import TIPI_ZEISS

    testo = (tipo or "").strip()
    if not testo:
        return None
    chiave = re.sub(r"[^a-z]", "", testo.lower())
    if chiave in _ID_PROFILO:
        return {"simbolo": _ID_PROFILO[chiave][0], "nome": _ID_PROFILO[chiave][1], "codice": "profilo"}
    car = TIPI_ZEISS.get(chiave)
    if car:
        return {"simbolo": CARATTERISTICHE[car][0], "nome": CARATTERISTICHE[car][1], "codice": car}
    return {"simbolo": "", "nome": testo, "codice": ""}


def _banda(m) -> float:
    return (m.tol_sup - m.tol_inf) or 0.0


# --- Anomalie da aprire (solo report nuovi) ---------------------------------------------------------------

GIORNI_NUOVI = 30


def anomalia_aperta_per(report: ReportCMM) -> bool:
    """C'è già una segnalazione aperta per lo stesso S/N (e, se si sa, lo stesso OP)?"""
    from core import ordini_produzione as op_db

    if not report.seriale or not op_db.disponibile():
        return False
    for a in op_db.anomalie_del_seriale(report.seriale):
        if a["aperta"] and (not report.op or not a["op"] or a["op"].replace("-", "/").upper() == report.op.upper()):
            return True
    return False


def anomalie_da_aprire(quante: int = 15, pns: list[str] | None = None) -> list[dict]:
    """Report nuovi (data negli ultimi ``GIORNI_NUOVI`` giorni, mai i vecchi riletti) con quote fuori, non esclusi e
    senza una segnalazione aperta per lo stesso S/N: per ognuno il link per aprirla già compilata."""
    from datetime import timedelta

    from django.urls import reverse
    from django.utils import timezone
    from urllib.parse import urlencode

    from core import ordini_produzione as op_db

    da = timezone.localdate() - timedelta(days=GIORNI_NUOVI)
    qs = ReportCMM.objects.filter(righe__gt=0, fuori__gt=0, escluso=False, data__gte=da)
    if pns is not None:
        qs = qs.filter(pn__in=pns)
    out, op_cache = [], {}
    for r in qs.order_by("-data", "-modificato", "-id")[: quante * 3]:
        if anomalia_aperta_per(r):
            continue
        op = None
        if r.op and op_db.disponibile():
            op = op_cache.setdefault(r.op, op_db.per_titolo(r.op))
        url = (f"{reverse('apertura_segnalazione')}?{urlencode({'op_id': op['id'], 'report_cmm': r.pk})}" if op
               else reverse("produzione:report_cmm", args=[r.pk]))
        out.append({"report": r, "url": url, "con_op": bool(op),
                    "quote": list(r.misure.filter(fuori=True).values_list("nome", flat=True)[:3])})
        if len(out) >= quante:
            break
    return out


# --- Scheda P/N: Qualità CMM -----------------------------------------------------------------------------

def _stato_quota(a: dict) -> str:
    """Icona della quota nell'albero: fuori nell'ultimo report, da guardare (Cpk sotto 1,33 o deriva), capace,
    senza Cpk (pochi pezzi)."""
    if a["fuori_ultimo"]:
        return "fuori"
    if spc.da_guardare(False, a["deriva"], a.get("verdetto")):
        return "limite"
    return "ok" if a["indice"] is not None else "nd"


def chiave_quota(a: dict) -> str:
    return f"{a['prog']}::{a['quota']['id']}"


def lettura_quota(a: dict) -> str:
    """Una frase sulla quota scelta, solo dai numeri: dove lavora la media, la deriva, il Cpk."""
    if a.get("media") is None or a.get("lsl") is None:
        return ""
    banda = a["usl"] - a["lsl"]
    if banda <= 0:
        return ""
    unilat = unilaterale(a["quota"]["nominale"], a["lsl"] - a["quota"]["nominale"], a["usl"] - a["quota"]["nominale"])
    um = lambda v: f"{v * 1000:.1f}".replace(".", ",")  # noqa: E731
    if unilat:
        frase = f"La media usa il {round(a['media'] / a['usl'] * 100)}% della tolleranza ({um(a['media'])} su {um(a['usl'])} µm)."
    else:
        dal_sup, dal_inf = a["usl"] - a["media"], a["media"] - a["lsl"]
        if dal_sup < 0 or dal_inf < 0:
            vicino, oltre = ("superiore", -dal_sup) if dal_sup < 0 else ("inferiore", -dal_inf)
            frase = f"La media è fuori tolleranza: oltre il limite {vicino} di {um(oltre)} µm."
        elif abs(dal_sup - dal_inf) < banda * 0.1:
            frase = f"La media lavora al centro della tolleranza ({um(banda)} µm)."
        else:
            vicino, dist = ("superiore", dal_sup) if dal_sup < dal_inf else ("inferiore", dal_inf)
            frase = f"La media lavora verso il limite {vicino}: ne dista {um(dist)} µm su {um(banda)} µm di tolleranza."
    d = a.get("deriva_info")
    if d:
        verso = "superiore" if d.get("verso") == "sup" else "inferiore"
        frase += (f" È in deriva verso il limite {verso}" + (f": al ritmo attuale ci arriva in circa {d['pezzi']} pezzi."
                                                              if d.get("pezzi") else ", già raggiunto."))
    if a.get("indice") is not None:
        cpk = "—" if a.get("cpk") is None else f"{a['cpk']:.2f}".replace(".", ",")
        ppk = "—" if a.get("ppk") is None else f"{a['ppk']:.2f}".replace(".", ",")
        frase += f" Cpk {cpk}, Ppk {ppk}"
        if a.get("cpk") is not None and a.get("ppk") is not None and a["cpk"] > 0 and a["ppk"] < a["cpk"] * 0.8:
            frase += " (il processo si sposta più di quanto la macchina disperda)"
        v = a.get("verdetto")
        frase += {"capace": ": capace.", "al limite": ": al limite.", "non capace": ": non capace.",
                  "pochi dati": ": pochi pezzi per un verdetto."}.get(v, ".")
    if a.get("rischio") is not None and a["rischio"] >= 0.01:
        frase += f" Rischio che il prossimo pezzo esca: {round(a['rischio'] * 100)}%."
    if a["n_fuori"]:
        frase += f" {a['n_fuori']} pezz{'o' if a['n_fuori'] == 1 else 'i'} fuori su {a['n']}."
    return frase


PROCESSO = {"deriva": "in deriva", "spostato": "media spostata", "segnali": "segnali sulla carta",
            "pochi": "pochi pezzi", "stabile": "stabile"}


def dettaglio_quota(a: dict) -> tuple[dict, dict]:
    """Quello che serve al riquadro della quota (``_quota.html``, lo stesso nella scheda P/N e nella pagina della quota):
    la riga d'analisi con stato, segnali in parole, stato del processo e barre per OP; e i dati della carta."""
    a = dict(a)
    a.setdefault("stato", _stato_quota(a))
    a.setdefault("chiave", chiave_quota(a))
    a.setdefault("q_chiave", a["quota"]["id"].rsplit("|", 1)[0])
    grafico = {"nome": a["quota"]["nome"], "lsl": a["lsl"], "usl": a["usl"], "serie": a.get("serie") or [],
               "media": a.get("media"), "controllo": a.get("controllo"), "cambi": a.get("cambi") or [],
               "tol_cambio": a.get("tol_cambio"), "base": a.get("base"),
               "segnali": [{"regola": str(g["regola"]), "da": g["da"], "a": g["a"]} for g in a.get("segnali") or []]}
    gruppi: dict = {}
    for g in a.get("segnali") or []:
        tratto = f"{g['da'] + 1}" if g["da"] == g["a"] else f"{g['da'] + 1}–{g['a'] + 1}"
        gruppi.setdefault(g["regola"], []).append(tratto)
    a["segnali_testo"] = [
        {"titolo": spc.TESTI_REGOLE[r][0], "spiega": spc.TESTI_REGOLE[r][1], "pezzi": ", ".join(t[:4]) + ("…" if len(t) > 4 else "")}
        for r, t in ((int(k) if str(k).isdigit() else k, v) for k, v in gruppi.items())]
    stato = a.get("processo") or spc.stato_processo(a.get("deriva"), a.get("cambi"), a.get("segnali"), a.get("n") or 0)
    testo = PROCESSO.get(stato, stato)
    if stato == "spostato" and a.get("cambi") and a["cambi"][-1].get("sn"):
        testo = f"media spostata da {a['cambi'][-1]['sn']}"
    a["processo"], a["processo_testo"] = stato, testo
    confronto = a.get("op_confronto")
    if confronto and a.get("lsl") is not None:
        nom = a["quota"]["nominale"]
        ops = []
        for o in confronto["op"]:
            o = dict(o)
            if o.get("min") is not None:
                pos = [_posizione(usata(v, nom, a["lsl"], a["usl"])) for v in (o["min"], o["max"], o["media"])]
                if None not in pos:
                    da, al = min(pos[0], pos[1]), max(pos[0], pos[1])
                    o["barra"] = {"da": round(da), "w": max(1, round(al - da)), "m": round(pos[2])}
            ops.append(o)
        a["op_confronto"] = dict(confronto, op=ops)
    return a, grafico


def quota_pagina(q) -> dict | None:
    """La pagina della quota (``QuotaCapacita``, id stabile): la sua riga d'analisi con il riquadro e la carta."""
    a = next(iter(analisi_salvata(q.pn, pk=q.pk)), None)
    if a is None:          # P/N mai analizzato: dal calcolo (in cache)
        a = next((r for r in analisi_salvata(q.pn, prog=q.prog) if r["quota"]["id"][:260] == q.quota_id), None)
    if a is None:
        return None
    a, grafico = dettaglio_quota(dict(a, pk=q.pk))
    serie = a.get("serie") or []
    return {"a": a, "grafico": grafico, "lettura": lettura_quota(dict(a, deriva_info=None)), "ultimo_report": serie[-1][2] if serie else None}


GRAVITA = {"fuori": 0, "limite": 1, "ok": 2, "nd": 3}
MAX_TABELLA = 300


def riepilogo_quote(pn: str, prog: str | None = None, qs=None) -> list[dict]:
    """Le quote del P/N (o del programma ``prog``) dalle colonne di ``QuotaCapacita``, senza analisi da decomprimere:
    quanto serve ad albero, tabella e stato, nella stessa forma dell'analisi."""
    from .models import QuotaCapacita

    if qs is None:
        qs = QuotaCapacita.objects.filter(pn=pn)
        if prog is not None:
            qs = qs.filter(prog=prog)
    out = []
    for q in qs.values(
            "pk", "prog", "quota_id", "nome", "nominale", "ordine", "n", "n_fuori", "cpk", "ppk", "indice", "cpk_basso",
            "cpk_alto", "verdetto", "metodo", "rischio", "deriva", "deriva_verso", "fuori_ultimo", "media", "sigma_breve",
            "attiva", "lsl", "usl"):
        der = {"verso": q["deriva_verso"] or "sup"} if q["deriva"] else None
        out.append({
            "pk": q["pk"], "prog": q["prog"], "quota": {"id": q["quota_id"], "nome": q["nome"], "nominale": q["nominale"],
                                                        "ordine": q["ordine"]},
            "n": q["n"], "n_fuori": q["n_fuori"], "cpk": q["cpk"], "ppk": q["ppk"], "indice": q["indice"],
            "cpk_basso": q["cpk_basso"], "cpk_alto": q["cpk_alto"], "verdetto": q["verdetto"] or None, "metodo": q["metodo"],
            "rischio": q["rischio"], "deriva": der, "deriva_info": der, "fuori_ultimo": q["fuori_ultimo"],
            "media": q["media"], "sigma_breve": q["sigma_breve"], "attiva": q["attiva"], "lsl": q["lsl"], "usl": q["usl"],
        })
    return out


def _con_stato(a: dict) -> dict:
    return dict(a, stato=_stato_quota(a), chiave=chiave_quota(a), q_chiave=a["quota"]["id"].rsplit("|", 1)[0])


def _programmi(quote: list[dict]) -> list[dict]:
    """Programmi con le loro quote (dalla peggiore), i programmi in uso prima e dal più grave."""
    programmi: dict[str, dict] = {}
    for a in quote:
        p = programmi.setdefault(a["prog"], {"nome": a["prog"] or "—", "quote": [], "stato": "nd", "in_uso": False})
        p["quote"].append(a)
        p["in_uso"] = p["in_uso"] or a.get("attiva", True)
    for p in programmi.values():
        p["quote"].sort(key=lambda a: (GRAVITA[a["stato"]], a["indice"] if a["indice"] is not None else 99, a["quota"]["nome"]))
        p["stato"] = min((a["stato"] for a in p["quote"]), key=lambda s: GRAVITA[s], default="nd")
        p["fuori"] = sum(a["stato"] == "fuori" for a in p["quote"])
        p["limite"] = sum(a["stato"] == "limite" for a in p["quote"])
    return sorted(programmi.values(), key=lambda p: (not p["in_uso"], GRAVITA[p["stato"]], p["nome"]))


def _riassunto_programmi(pn: str) -> list[dict]:
    """Un nodo per programma contato dal database (quote, fuori, da guardare, con indice, in uso): l'albero senza
    leggere le quote. Stesso ordine di ``_programmi``."""
    from django.db.models import Count, Q

    from .models import QuotaCapacita

    sotto = Q(deriva=True) | Q(verdetto__in=spc.SOTTO_OBIETTIVO)
    out = []
    for r in QuotaCapacita.objects.filter(pn=pn).values("prog").annotate(
            n=Count("id"), fuori=Count("id", filter=Q(fuori_ultimo=True)), limite=Count("id", filter=sotto & Q(fuori_ultimo=False)),
            con_indice=Count("id", filter=Q(indice__isnull=False)), in_uso=Count("id", filter=Q(attiva=True))):
        stato = "fuori" if r["fuori"] else ("limite" if r["limite"] else ("ok" if r["con_indice"] else "nd"))
        out.append({"nome": r["prog"] or "—", "prog": r["prog"], "n": r["n"], "fuori": r["fuori"], "limite": r["limite"],
                    "stato": stato, "in_uso": bool(r["in_uso"]), "quote": []})
    out.sort(key=lambda p: (not p["in_uso"], GRAVITA[p["stato"]], p["nome"]))
    return out


def qualita_pn(pn: str, scelta: str = "", stato=False, tabella: bool = False) -> dict:
    """La sezione «Qualità CMM» della scheda P/N: albero programmi → quote (dalla peggiore), la quota scelta
    (``prog::id``, altrimenti la peggiore dei programmi in uso) con la carta di controllo e, con ``tabella``, la
    tabella delle quote dei programmi in uso dal rischio più alto.

    Tutto dalle colonne di ``QuotaCapacita`` e dai conteggi del database: si leggono solo le quote del programma
    aperto e si decomprime solo la quota scelta. Gli altri programmi si caricano quando li apri."""
    from django.db.models import F

    from .models import QuotaCapacita

    st = stato_analisi(pn) if stato is False else stato
    elenco = _riassunto_programmi(pn) if st else []
    if not elenco:            # mai analizzato: dal calcolo (in cache), e intanto il P/N va in coda
        quote = [_con_stato(a) for a in analisi_salvata(pn, stato=st)]
        elenco = _programmi(quote)
        for p in elenco:
            p["n"] = len(p["quote"])
        tutte = [a for p in elenco for a in p["quote"]]
        scelta_a = next((a for a in tutte if a["chiave"] == scelta), None) or (tutte[0] if tutte else None)
        righe_tab = sorted(tutte, key=lambda a: (-(a["rischio"] or 0), a["indice"] if a["indice"] is not None else 99))
        n_tab = len(righe_tab)
    else:
        prog_scelto, _, qid = scelta.partition("::")
        scelta_a = None
        if qid:
            scelta_a = next(iter(riepilogo_quote(pn, qs=QuotaCapacita.objects.filter(pn=pn, prog=prog_scelto, quota_id=qid))), None)
        primo = next((p for p in elenco if p["in_uso"]), elenco[0])
        aperto = next((p for p in elenco if scelta_a and p["prog"] == scelta_a["prog"]), primo)
        aperto["quote"] = _programmi([_con_stato(a) for a in riepilogo_quote(pn, prog=aperto["prog"])])[0]["quote"]
        scelta_a = _con_stato(scelta_a) if scelta_a else (aperto["quote"][0] if aperto["quote"] else None)
        righe_tab, n_tab = [], 0
        if tabella:
            qs = QuotaCapacita.objects.filter(pn=pn, attiva=True)
            n_tab = qs.count()
            righe_tab = [_con_stato(a) for a in riepilogo_quote(pn, qs=qs.order_by(
                F("rischio").desc(nulls_last=True), F("indice").asc(nulls_last=True), "prog", "nome")[:MAX_TABELLA])]
    grafico = None
    if scelta_a:
        completa = next(iter(analisi_salvata(pn, pk=scelta_a["pk"], stato=st)), None) if scelta_a.get("pk") and st else None
        scelta_a, grafico = dettaglio_quota(_con_stato(completa) if completa else scelta_a)
        for p in elenco:
            p["aperto"] = p["nome"] == (scelta_a["prog"] or "—")
    in_uso = [p for p in elenco if p["in_uso"]] or elenco
    return {"programmi": elenco, "scelta": scelta_a, "grafico": grafico, "tabella": righe_tab[:MAX_TABELLA],
            "tabella_tagliate": max(0, n_tab - MAX_TABELLA), "stato_analisi": st if st is not False else None,
            "lettura": lettura_quota(scelta_a) if scelta_a else "",
            "conta": {"quote": sum(p["n"] for p in in_uso), "fuori": sum(p["fuori"] for p in in_uso),
                      "da_guardare": sum(p["limite"] for p in in_uso),
                      "programmi_fermi": sum(1 for p in elenco if not p["in_uso"])}}


def quote_del_programma(pn: str, prog: str) -> list[dict]:
    """Le quote di un programma per l'albero (caricate quando lo si apre), dalla peggiore."""
    quote = [_con_stato(a) for a in riepilogo_quote(pn, prog=prog)]
    return _programmi(quote)[0]["quote"] if quote else []


# --- Confronto -------------------------------------------------------------------------------------------

def report_da_confrontare(ids) -> list[ReportCMM]:
    """I report scelti (al massimo ``MAX_CONFRONTO``, senza doppioni), dal più vecchio."""
    puliti = []
    for v in ids:
        try:
            n = int(v)
        except (TypeError, ValueError):
            continue
        if n not in puliti:
            puliti.append(n)
    scelti = list(ReportCMM.objects.filter(pk__in=puliti[:MAX_CONFRONTO]))
    return sorted(scelti, key=_ordine)


def proposte(report: ReportCMM) -> dict[str, list[int]]:
    """I confronti pronti partendo da un report: stesso S/N in tutte le fasi, primo articolo dell'OP contro
    gli ultimi pezzi dello stesso programma, pezzo prima / pezzo dopo."""
    out = {}
    if report.seriale:
        stesso = list(ReportCMM.objects.filter(pn=report.pn, seriale=report.seriale, righe__gt=0)
                      .order_by("data", "modificato", "id").values_list("id", flat=True)[:MAX_CONFRONTO])
        if len(stesso) > 1:
            out["fasi"] = stesso
    primo = report_primo_articolo(report.op) if report.op else None
    if primo:
        ultimi = list(stessi_programma(primo).exclude(pk=primo.pk).order_by("-data", "-modificato", "-id")
                      .values_list("id", flat=True)[:3])
        if ultimi:
            out["primo"] = [primo.pk] + ultimi[::-1]
    prima, dopo = vicini(report)
    vic = [r.pk for r in (prima, report, dopo) if r]
    if len(vic) > 1:
        out["vicini"] = vic
    return out


def _mappa_alias(pn: str) -> dict[tuple[str, str], tuple[str, str]]:
    return {(a.prog_origine, a.quota_origine): (a.prog_destinazione, a.quota_destinazione)
            for a in AliasQuotaCMM.objects.filter(pn=pn)}


def _livello(fuori: bool, u: float | None) -> str:
    """Colore della cella nella matrice del pezzo: fuori, al limite (oltre l'``AL_LIMITE``), oltre metà, sotto metà."""
    if fuori:
        return "fuori"
    if u is None:
        return "nd"
    a = abs(u)
    return "limite" if a > AL_LIMITE else ("medio" if a > 0.5 else "basso")


def confronta(reports: list[ReportCMM], solo_cambiate: bool = False) -> dict:
    """Le quote dei report affiancate. Una riga per quota (nome + nominale); le quote unite in Analisi quote
    finiscono nella stessa riga anche fra programmi diversi. Per ogni riga: i valori, se sono fuori, la
    differenza fra l'ultimo e il primo report che la misurano e la stessa in percentuale della tolleranza."""
    alias = {}
    for pn in {r.pn for r in reports}:
        alias.update({(pn,) + k: v for k, v in _mappa_alias(pn).items()})
    righe: dict[tuple, dict] = {}
    for col, r in enumerate(reports):
        for m in r.misure.all():
            qid = id_quota(m.chiave, m.nominale)
            dest = alias.get((r.pn, r.programma_base, qid))
            chiave = dest[1] if dest else qid
            riga = righe.get(chiave)
            if riga is None:
                riga = righe[chiave] = {"id": chiave, "nome": m.nome, "nominale": m.nominale, "lsl": m.nominale + m.tol_inf,
                                        "usl": m.nominale + m.tol_sup, "ordine": (col, m.indice), "valori": [None] * len(reports),
                                        "sezione": (m.sezione or "").strip(), "idt": etichetta_id(m.tipo)}
            if riga["valori"][col] is None:
                u = usata(m.misurato, m.nominale, m.nominale + m.tol_inf, m.nominale + m.tol_sup)
                riga["valori"][col] = {"x": m.misurato, "fuori": m.fuori, "i": m.indice, "dev": m.misurato - m.nominale,
                                       "pos": _posizione(u), "u_pct": round(abs(u) * 100) if u is not None else None,
                                       "livello": _livello(m.fuori, u)}
    out = []
    for riga in righe.values():
        presenti = [v for v in riga["valori"] if v]
        banda = riga["usl"] - riga["lsl"]
        delta = presenti[-1]["x"] - presenti[0]["x"] if len(presenti) > 1 else None
        riga["delta"] = delta
        riga["delta_pct"] = round(delta / banda * 100) if delta is not None and banda > 0 else None
        riga["cambia"] = riga["delta_pct"] is not None and abs(riga["delta_pct"]) > SOGLIA_CAMBIO * 100
        riga["fuori"] = any(v["fuori"] for v in presenti)
        out.append(riga)
    out.sort(key=lambda r: (not r["fuori"], not r["cambia"], r["ordine"]))
    totale = len(out)
    if solo_cambiate:
        out = [r for r in out if r["cambia"] or r["fuori"]]
    return {"righe": out, "totale": totale, "cambiate": sum(1 for r in righe.values() if r["cambia"])}


# --- Scheda OP: pezzi × fasi -----------------------------------------------------------------------------

MAX_REPORT_OP = 1500


def chiave_seriale(sn: str) -> str:
    """S/N confrontabile: solo lettere e cifre, maiuscolo (come «ultima misura per S/N»)."""
    return spc.chiave_seriale(sn)


def matrice_op(titolo: str, anomalie_sn: dict[str, int] | None = None) -> dict:
    """I pezzi (S/N) dell'OP per fase di controllo (programma CMM senza revisione), dai report CMM letti.

    Le fasi vanno nell'ordine in cui compaiono la prima volta. In ogni cella l'ultimo report valido di quel
    pezzo in quella fase: «fuori» (quote fuori), «limite» (una quota oltre l'80% della tolleranza), «ok»;
    ``n`` > 1 = rimisurato. I pezzi dal più recente."""
    from .models import MisuraCMM

    anomalie_sn = anomalie_sn or {}
    righe = list(ReportCMM.objects.filter(op=titolo, righe__gt=0)
                 .order_by("data", "modificato", "id").values("id", "seriale", "programma_base", "data", "fuori", "escluso")[:MAX_REPORT_OP])
    validi = [r for r in righe if not r["escluso"]]
    massimo: dict[int, float] = {}
    for m in MisuraCMM.objects.filter(report_id__in=[r["id"] for r in validi]).values_list(
            "report_id", "misurato", "nominale", "tol_sup", "tol_inf").iterator():
        u = usata(m[1], m[2], m[2] + m[4], m[2] + m[3])
        if u is not None and abs(u) > massimo.get(m[0], 0):
            massimo[m[0]] = abs(u)
    fasi: list[str] = []
    for r in validi:
        f = r["programma_base"] or "—"
        if f not in fasi:
            fasi.append(f)
    pezzi: dict[str, dict] = {}
    for r in validi:
        chiave = chiave_seriale(r["seriale"]) or f"#{r['id']}"
        p = pezzi.setdefault(chiave, {"sn": r["seriale"] or "senza S/N", "celle": {}, "ultimo": r["data"], "anomalie": anomalie_sn.get(chiave, 0)})
        f = r["programma_base"] or "—"
        prima = p["celle"].get(f)
        stato = "fuori" if r["fuori"] else ("limite" if massimo.get(r["id"], 0) > AL_LIMITE else "ok")
        p["celle"][f] = {"id": r["id"], "stato": stato, "fuori": r["fuori"], "data": r["data"], "n": (prima["n"] + 1) if prima else 1}
        if r["data"] and (not p["ultimo"] or r["data"] >= p["ultimo"]):
            p["ultimo"] = r["data"]
    elenco = sorted(pezzi.values(), key=lambda p: (p["ultimo"] or date.min, p["sn"]), reverse=True)
    for p in elenco:
        p["riga"] = [p["celle"].get(f) for f in fasi]
        p["con_fuori"] = any(c and c["stato"] == "fuori" for c in p["riga"])
        p["completo"] = bool(fasi) and p["riga"][-1] is not None and not p["con_fuori"]
    return {
        "fasi": fasi, "pezzi": elenco, "esclusi": len(righe) - len(validi), "troncato": len(righe) >= MAX_REPORT_OP,
        "conta": {"pezzi": len(elenco), "con_fuori": sum(p["con_fuori"] for p in elenco),
                  "completi": sum(p["completo"] for p in elenco), "anomalie": sum(1 for p in elenco if p["anomalie"])},
    }


def cronologia_op(titolo: str, documenti, quanti: int = MAX_CRONOLOGIA) -> list[dict]:
    """Cosa è successo sull'OP, dal più recente: report CMM (con le quote fuori) e documenti registrati."""
    eventi = []
    for r in ReportCMM.objects.filter(op=titolo, righe__gt=0).order_by("-data", "-modificato", "-id")[:quanti]:
        eventi.append({"quando": r.data, "tipo": "fuori" if r.fuori else "ok", "id": r.id,
                       "testo": f"{r.seriale or r.file} · {r.programma_base or '—'}",
                       "esito": f"{r.fuori} quot{'a' if r.fuori == 1 else 'e'} fuori" if r.fuori else "tutto in tolleranza"})
    for d in documenti:
        eventi.append({"quando": d.creato_il.date() if d.creato_il else d.data, "tipo": "documento", "id": None,
                       "testo": f"{d.tipo.etichetta}{' ' + d.titolo if d.titolo else ''}{' rev. ' + d.revisione if d.revisione else ''}",
                       "esito": "documento registrato"})
    eventi.sort(key=lambda e: e["quando"] or date.min, reverse=True)
    return eventi[:quanti]


# --- Pagina del pezzo (S/N) ------------------------------------------------------------------------------

MAX_FASI_PEZZO = 12


def report_del_pezzo(pn: str, sn: str) -> list[ReportCMM]:
    """Tutti i report CMM del pezzo (P/N + S/N, confronto su lettere e cifre), dal più vecchio, esclusi compresi."""
    chiave = chiave_seriale(sn)
    if not chiave:
        return []
    import re

    cifre = re.findall(r"\d+", chiave)
    filtro = cifre[-1][-4:] if cifre else chiave[-3:]      # le ultime cifre restano uguali anche con trattini e spazi
    candidati = ReportCMM.objects.filter(pn=pn, righe__gt=0, seriale__icontains=filtro).order_by("data", "modificato", "id")
    return [r for r in candidati if chiave_seriale(r.seriale) == chiave]


def pezzo(pn: str, sn: str, solo: str = "") -> dict | None:
    """La pagina del pezzo: i suoi report (una colonna per report, al massimo gli ultimi ``MAX_FASI_PEZZO``), le
    quote allineate come nel confronto, la storia con le anomalie, l'OP e se è il primo articolo del FAI."""
    from core import ordini_produzione as op_db

    reports = report_del_pezzo(pn, sn)
    if not reports:
        return None
    validi = [r for r in reports if not r.escluso]
    colonne = (validi or reports)[-MAX_FASI_PEZZO:]
    dati = confronta(colonne)
    righe = dati["righe"]
    if solo == "fuori":
        righe = [r for r in righe if r["fuori"]]
    elif solo == "cambiate":
        righe = [r for r in righe if r["cambia"]]
    else:
        solo = ""
    ultimo = colonne[-1]
    ops = list(dict.fromkeys(r.op for r in reports if r.op))
    primi = {r.op: report_primo_articolo(r.op) for r in reports if r.op}
    primo_articolo = any(p and p.pk == r.pk for r in reports for p in [primi.get(r.op)])
    anomalie = op_db.anomalie_del_seriale(ultimo.seriale) if op_db.disponibile() else []
    storia = []
    fasi_viste: dict[str, int] = {}
    for r in reports:
        fasi_viste[r.programma_base] = fasi_viste.get(r.programma_base, 0) + 1
        storia.append({"quando": r.data, "id": r.id, "tipo": "escluso" if r.escluso else ("fuori" if r.fuori else "ok"),
                       "testo": f"{r.programma_base or '—'}{' · rimisura' if fasi_viste[r.programma_base] > 1 else ''}",
                       "esito": ("escluso dall'analisi: " + r.escluso_motivo) if r.escluso else
                       (f"{r.fuori} quot{'a' if r.fuori == 1 else 'e'} fuori" if r.fuori else "tutto in tolleranza"),
                       "op": r.op})
    storia.reverse()
    # esito del pezzo: l'ultimo report valido di ogni fase (le rimisure sostituiscono le misure prima)
    ultimo_per_fase: dict[str, ReportCMM] = {}
    for r in validi or reports:
        ultimo_per_fase[r.programma_base] = r
    fasi_ko = [f for f, r in ultimo_per_fase.items() if r.fuori]
    stato = "fuori" if fasi_ko else "ok"
    viste: dict[str, int] = {}
    intestazioni = []
    for r in reports:
        viste[r.programma_base] = viste.get(r.programma_base, 0) + 1
        if r in colonne:
            intestazioni.append({"r": r, "rimisura": viste[r.programma_base] > 1,
                                 "stato": "escluso" if r.escluso else ("fuori" if r.fuori else "ok")})
    gruppi_righe: dict[str, dict] = {}
    for riga in sorted(righe, key=lambda x: x["ordine"]):
        g = gruppi_righe.setdefault(riga["sezione"] or "Senza gruppo", {"nome": riga["sezione"] or "Senza gruppo", "righe": []})
        g["righe"].append(riga)
    stesso_op = []
    if ultimo.op:
        visti_sn: dict[str, dict] = {}
        for r in (ReportCMM.objects.filter(pn=pn, op=ultimo.op, righe__gt=0, escluso=False)
                  .order_by("data", "modificato", "id").only("seriale", "fuori", "data", "modificato")[:MAX_REPORT_OP]):
            k = chiave_seriale(r.seriale)
            if k and k != chiave_seriale(ultimo.seriale):
                visti_sn[k] = {"sn": r.seriale, "fuori": r.fuori, "data": r.data}
        stesso_op = sorted(visti_sn.values(), key=lambda p: p["sn"])
    return {
        "pn": pn, "sn": ultimo.seriale or sn, "reports": reports, "colonne": colonne, "righe": righe, "totale": dati["totale"],
        "cambiate": dati["cambiate"], "n_fuori": sum(1 for r in dati["righe"] if r["fuori"]), "solo": solo, "ops": ops,
        "primo_articolo": primo_articolo, "anomalie": anomalie, "anomalie_aperte": sum(a["aperta"] for a in anomalie),
        "storia": storia, "stato": stato, "ultimo": ultimo, "esclusi": len(reports) - len(validi),
        "fasi": len(ultimo_per_fase), "fasi_ko": fasi_ko, "intestazioni_fasi": intestazioni,
        "gruppi": list(gruppi_righe.values()), "stesso_op": stesso_op[:MAX_STESSO_OP], "stesso_op_tot": len(stesso_op),
        "nascosti": max(0, len(validi or reports) - MAX_FASI_PEZZO),
    }
