"""Quote dei report CMM e segnalazioni di Gestione anomalie: chi ha già segnalato che cosa.

Regola unica, usata dal report, dalla scheda dell'OP, dalla pagina della quota e dai pannelli di Gestione anomalie.
Una misura dell'anomalia (``AnomaliaSchedaQualita.dettaglio_controllo.misure``) vale per una quota del report se:

* porta il legame scritto all'apertura (``cmm`` = ``{"r": id del report, "q": id della quota}``): legame **certo**;
* oppure, per le anomalie nate prima del legame, il campo «dove» cita la caratteristica («car. <nome>») e
  l'anomalia è sullo stesso S/N (o su tutti i pezzi dell'OP): legame **dal nome**, mostrato come tale.
"""
from __future__ import annotations

import re

from core import ordini_produzione as op_db
from core.legacy_utils import legacy_table_columns

from . import spc
from .models import MisuraCMM, ReportCMM
from .report_cmm_indice import chiave_quota, id_quota, usata

MAX_QUOTE_OP = 3000         # righe del quadro dell'OP (tutte le quote di tutti i pezzi)
_CAR = re.compile(r"^\s*car\.\s*(.+?)(?:\s+·\s+.*)?$", re.IGNORECASE)


def _sn(testo: str) -> str:
    return spc.chiave_seriale(testo)


def _anomalie_legacy(ids: list[int]) -> dict[int, dict]:
    """S/N e stato (aperta / chiusa) delle anomalie, dalla tabella legacy."""
    colonne = legacy_table_columns("anomalie")
    if not ids or not colonne:
        return {}
    campi = ["id"] + [c for c in ("seriale", "chiudere", "descrizione") if c in colonne]
    segnaposto = ", ".join(["%s"] * len(ids))
    righe = op_db._righe(f"SELECT {', '.join(campi)} FROM anomalie WHERE id IN ({segnaposto})", list(ids))
    out = {}
    for r in righe:
        seriali = {_sn(p) for p in re.split(r"[,;/\s]+", r.get("seriale") or "") if _sn(p)}
        out[int(r["id"])] = {
            "seriali": seriali, "descrizione": r.get("descrizione") or "",
            "aperta": str(r.get("chiudere") or "").strip().lower() in ("", "0", "false", "none"),
        }
    return out


def segnalazioni_op(titolo: str) -> list[dict]:
    """Le misure segnalate sulle anomalie dell'OP: una voce per misura, con il legame alla quota."""
    from anomalie.quality_models import AnomaliaSchedaQualita

    if not titolo:
        return []
    schede = [s for s in AnomaliaSchedaQualita.objects.filter(op_titolo__iexact=titolo).only("anomalia_id", "dettaglio_controllo")
              if (s.dettaglio_controllo or {}).get("misure")]
    legacy = _anomalie_legacy([s.anomalia_id for s in schede])
    out = []
    for s in schede:
        info = legacy.get(s.anomalia_id, {"seriali": set(), "aperta": True, "descrizione": ""})
        for m in s.dettaglio_controllo["misure"]:
            legame = m.get("cmm") if isinstance(m.get("cmm"), dict) else {}
            nome = ""
            trovato = _CAR.match(m.get("dove") or "")
            if trovato:
                nome = chiave_quota(trovato.group(1))
            if not legame and not nome:
                continue
            out.append({
                "anomalia": s.anomalia_id, "aperta": info["aperta"], "seriali": info["seriali"],
                "report": legame.get("r"), "quota": legame.get("q") or "", "nome": nome, "certo": bool(legame.get("q")),
            })
    return out


def _vale(voce: dict, report_id: int, sn: str, qid: str, chiave: str) -> bool:
    if voce["certo"]:
        return voce["quota"] == qid and (voce["report"] == report_id or not voce["seriali"] or sn in voce["seriali"])
    return voce["nome"] == chiave and (not voce["seriali"] or sn in voce["seriali"])


def segnalate_del_report(report: ReportCMM, misure=None) -> dict[int, list[dict]]:
    """Per il report: indice della misura -> anomalie che la segnalano (id, aperta, certo)."""
    voci = segnalazioni_op(report.op)
    if not voci:
        return {}
    sn = _sn(report.seriale)
    out: dict[int, list[dict]] = {}
    for m in (misure if misure is not None else report.misure.all()):
        qid = id_quota(m.chiave, m.nominale)
        for v in voci:
            if _vale(v, report.pk, sn, qid, m.chiave):
                lista = out.setdefault(m.indice, [])
                if not any(x["id"] == v["anomalia"] for x in lista):
                    lista.append({"id": v["anomalia"], "aperta": v["aperta"], "certo": v["certo"]})
    return out


def quadro_op(titolo: str, sn: str = "", anomalia: int | None = None, tutte: bool = True) -> dict:
    """Le quote dell'OP, pezzo per pezzo, con la segnalazione che le copre: **tutte**, non solo le fuori (chi decide
    che cosa segnalare è il capocommessa). ``tutte=False`` = solo fuori e da verificare (per i contatori).

    Di ogni pezzo e fase conta l'ultimo report valido. ``sn`` restringe a un pezzo; ``anomalia`` marca le quote
    già dentro quell'anomalia (``mia``). In ogni pezzo le quote stanno sotto la loro descrizione (il titolo scritto
    nel report, ``gruppo``): prima i gruppi con quote fuori e, in ogni gruppo, prima le fuori."""
    from .report_cmm_pagine import AL_LIMITE, etichetta_id, grafico

    vuoto = {"pezzi": [], "conta": {"tutte": 0, "fuori": 0, "segnalate": 0, "da_segnalare": 0, "pezzi": 0}, "troncato": False}
    if not titolo:
        return vuoto
    ultimi: dict[tuple[str, str], ReportCMM] = {}
    for r in ReportCMM.objects.filter(op=titolo, righe__gt=0, escluso=False).order_by("data", "modificato", "id"):
        chiave = _sn(r.seriale) or f"#{r.pk}"
        if sn and chiave != _sn(sn):
            continue
        ultimi[(chiave, r.programma_base)] = r
    report = {r.pk: r for r in ultimi.values() if tutte or r.fuori or r.da_verificare}
    if not report:
        return vuoto
    voci = segnalazioni_op(titolo)
    pezzi: dict[str, dict] = {}
    righe = 0
    misure = MisuraCMM.objects.filter(report_id__in=list(report))
    if not tutte:
        misure = misure.filter(fuori=True) | misure.filter(da_verificare=True)
    for m in misure.order_by("report_id", "indice")[:MAX_QUOTE_OP + 1]:
        righe += 1
        if righe > MAX_QUOTE_OP:
            break
        r = report[m.report_id]
        chiave_sn = _sn(r.seriale)
        qid = id_quota(m.chiave, m.nominale)
        lsl, usl = m.nominale + m.tol_inf, m.nominale + m.tol_sup
        chi = []
        for v in voci:
            if _vale(v, r.pk, chiave_sn, qid, m.chiave) and not any(x["id"] == v["anomalia"] for x in chi):
                chi.append({"id": v["anomalia"], "aperta": v["aperta"], "certo": v["certo"]})
        u = usata(m.misurato, m.nominale, lsl, usl)
        critica = m.fuori or m.da_verificare
        limite = u is not None and abs(u) > AL_LIMITE and not m.fuori
        p = pezzi.setdefault(chiave_sn or f"#{r.pk}", {"sn": r.seriale or "senza S/N", "righe": [], "da_segnalare": 0, "fuori": 0})
        p["righe"].append({
            "m": m, "report": r, "qid": qid, "idt": etichetta_id(m.tipo), "lsl": lsl, "usl": usl, "g": grafico(m.nominale, lsl, usl, m.misurato),
            "ecc": (m.misurato - usl if m.misurato > usl else m.misurato - lsl) if m.fuori else None,
            "u_pct": round(abs(u) * 100) if u is not None else None,
            "stato": "fuori" if m.fuori else ("verifica" if m.da_verificare else ("limite" if limite else "ok")),
            "critica": critica, "segnalazioni": chi, "da_segnalare": bool(critica and not chi),
            "gruppo": (m.sezione or "").strip(), "mia": bool(anomalia and any(x["id"] == anomalia for x in chi)),
        })
        p["da_segnalare"] += bool(critica and not chi)
        p["fuori"] += bool(critica)
    for p in pezzi.values():
        _per_descrizione(p["righe"])
    elenco = sorted(pezzi.values(), key=lambda p: (-p["da_segnalare"], -p["fuori"], p["sn"]))
    tutte_le = [x for p in elenco for x in p["righe"]]
    return {
        "pezzi": elenco, "troncato": righe > MAX_QUOTE_OP,
        "conta": {"tutte": len(tutte_le), "fuori": sum(1 for x in tutte_le if x["critica"]),
                  "segnalate": sum(1 for x in tutte_le if x["segnalazioni"]),
                  "da_segnalare": sum(1 for x in tutte_le if x["da_segnalare"]), "pezzi": len(elenco)},
    }


def _per_descrizione(righe: list[dict]) -> None:
    """Ordina le quote di un pezzo per descrizione; la prima riga di ogni gruppo porta ``titolo`` (nome e quante quote).
    Se il pezzo non ha nessuna descrizione non ci sono titoli."""
    gruppi: dict[tuple, list[dict]] = {}
    for x in sorted(righe, key=lambda x: (x["report"].pk, x["m"].indice)):
        gruppi.setdefault((x["report"].pk, x["gruppo"]), []).append(x)
    righe[:] = [x for g in sorted(gruppi.values(), key=lambda g: not any(x["critica"] for x in g))
                for x in sorted(g, key=lambda x: not x["critica"])]
    if any(nome for _r, nome in gruppi):
        for (_r, nome), g in gruppi.items():
            prima = next(x for x in g if x["critica"]) if any(x["critica"] for x in g) else g[0]
            prima["titolo"] = {"nome": nome or "Senza descrizione", "n": len(g), "fuori": sum(1 for x in g if x["critica"])}


def conta_op(titolo: str) -> dict:
    """Solo i numeri del quadro (testata della scheda OP, pulsanti di Gestione anomalie)."""
    return quadro_op(titolo, tutte=False)["conta"]


def trova_misura(op: str, sn: str = "", report_id: int | None = None, qid: str = "", nome: str = ""):
    """La misura CMM di una quota segnalata: dal legame (report + quota) o, per le anomalie vecchie, dall'ultimo
    report valido del pezzo sull'OP che ha quella caratteristica. ``None`` se non c'è."""
    chiave = qid.rsplit("|", 1)[0] if qid else chiave_quota(nome)
    if not chiave:
        return None
    if report_id:
        report = ReportCMM.objects.filter(pk=report_id, op__iexact=op).first() if op else ReportCMM.objects.filter(pk=report_id).first()
        candidati = [report] if report else []
    else:
        candidati = [r for r in ReportCMM.objects.filter(op__iexact=op, righe__gt=0, escluso=False).order_by("-data", "-modificato", "-id")[:200]
                     if not sn or _sn(r.seriale) == _sn(sn)]
    for r in candidati:
        for m in r.misure.filter(chiave=chiave):
            if not qid or id_quota(m.chiave, m.nominale) == qid:
                return m
    return None


def per_gestione(righe: list[dict], dettagli: dict[int, dict]) -> None:
    """Gestione anomalie: a ogni anomalia con misure aggiunge ``quote_cmm`` (per ogni riga del controllore l'indirizzo
    del prospetto della quota, ``""`` se la quota non è nei report CMM) e ``quadro_cmm`` (indirizzi delle quote fuori
    del pezzo e dell'OP con quante restano da segnalare). Niente se l'OP non ha report CMM letti."""
    from urllib.parse import urlencode

    from django.urls import reverse

    quadri: dict[str, dict] = {}
    base_quota, base_quadro = reverse("produzione:api_quota_pannello"), reverse("produzione:op_quote")
    for r in righe:
        op, sn = str(r.get("op_id") or ""), str(r.get("sn") or "")
        try:
            aid = int(r.get("local_id"))
        except (TypeError, ValueError):
            continue
        if not op:
            continue
        if op not in quadri:
            quadri[op] = quadro_op(op, tutte=False) if ReportCMM.objects.filter(op__iexact=op, righe__gt=0).exists() else None
        quadro = quadri[op]
        if quadro is None:
            continue
        primo_sn = next((p for p in re.split(r"[,;/\s]+", sn) if p), "")
        misure = (dettagli.get(aid) or {}).get("misure") or []
        indirizzi = []
        for m in misure:
            legame = m.get("cmm") if isinstance(m.get("cmm"), dict) else {}
            trovato = _CAR.match(m.get("dove") or "")
            parametri = {"op": op, "sn": primo_sn}
            if legame.get("q"):
                parametri.update(q=legame["q"], r=legame.get("r") or "")
            elif trovato:
                parametri["nome"] = trovato.group(1)
            else:
                indirizzi.append("")
                continue
            indirizzi.append(f"{base_quota}?{urlencode(parametri)}")
        if any(indirizzi):
            r["quote_cmm"] = indirizzi
        del_pezzo = [x for p in quadro["pezzi"] if _sn(p["sn"]) == _sn(primo_sn) for x in p["righe"]]
        r["quadro_cmm"] = {
            "pezzo": f"{base_quadro}?{urlencode({'op': op, 'sn': primo_sn, 'anomalia': aid})}",
            "op": f"{base_quadro}?{urlencode({'op': op, 'anomalia': aid})}",
            "pezzo_da_segnalare": sum(1 for x in del_pezzo if not x["segnalazioni"]),
            "op_da_segnalare": quadro["conta"]["da_segnalare"],
        }


def misura_per_scheda(m: MisuraCMM) -> dict:
    """La misura CMM nei campi della scheda dell'anomalia (``dettaglio_controllo.misure``), con il legame alla quota."""
    from anomalie.report_cmm import proposta_misura

    p = proposta_misura({
        "tipo": m.tipo, "nome": m.nome, "sezione": m.sezione, "nominale": m.nominale, "tol_sup": m.tol_sup,
        "tol_inf": m.tol_inf, "misurato": m.misurato, "scostamento": m.misurato - m.nominale, "tol_con_segno": True,
        "senza_tolleranza": m.senza_tolleranza,
    })
    return {**{k: p[k] for k in ("car", "nome", "modo", "nom", "a", "b", "ril", "dove")},
            "cmm": {"r": m.report_id, "q": id_quota(m.chiave, m.nominale)}}
