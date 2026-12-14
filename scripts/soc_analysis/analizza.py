"""Metriche per regola del SOC (Fase 1). Legge il file di ``estrai_dati.py``, scrive CSV e un riepilogo JSON aggregato.

    python scripts/soc_analysis/analizza.py <soc_dati.json> <cartella_uscita> [--dal AAAA-MM-GG] [--al AAAA-MM-GG]

Uscite (nessun dato personale: macchine per nome, persone come pseudonimo o ID anagrafica):
  metriche_regole.csv, alert_per_asset.csv, correlazioni_regole.csv, risultati_analisi.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))
from comune import (  # noqa: E402
    SEV_IT, SLA_CLASSE, SORGENTI_ALIAS, STATI_ATTIVI, chiave_regola, chiusure_massive, dt, e_server, esito_alert,
    host_norm, leggi, percentile, roma, scrivi_csv,
)

GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]


def filtra(alerts, dal, al):
    out = []
    for a in alerts:
        c = dt(a["creato"])
        if dal and c < dal:
            continue
        if al and c >= al:
            continue
        out.append(a)
    return out


def metriche_regola(chiave, L, fine, massive, sla_ore, wg):
    n = len(L)
    creati = sorted(dt(a["creato"]) for a in L)
    giorni_periodo = max(1.0, (fine - creati[0]).total_seconds() / 86400)
    per_giorno = Counter(roma(c).date() for c in creati)
    asset = Counter((a["asset"] or "—") for a in L)
    top = asset.most_common()
    n10 = max(1, round(len(top) * 0.10))
    quota_top10 = sum(c for _, c in top[:n10]) / n
    ore = Counter(roma(c).hour for c in creati)
    gg = Counter(roma(c).weekday() for c in creati)
    fuori_orario = sum(1 for c in creati if roma(c).weekday() >= 5 or not 8 <= roma(c).hour < 18) / n
    es = {a["id"]: esito_alert(a) for a in L}
    chi = Counter(e["chi"] for e in es.values())
    classi = Counter(e["classe"] for e in es.values() if e["classe"])
    reali = sum(1 for e in es.values() if e["reale"])
    autoris = sum(1 for e in es.values() if e["autorisolto"])
    t_rientro = [(dt(a["chiuso"]) - dt(a["creato"])).total_seconds() / 3600 for a in L if es[a["id"]]["chi"] == "auto_rientro" and a["chiuso"]]
    mtta = [(es[a["id"]]["prima_umana"] - dt(a["creato"])).total_seconds() / 3600 for a in L if es[a["id"]]["prima_umana"]]
    mttr = [(dt(a["chiuso"]) - dt(a["creato"])).total_seconds() / 3600 for a in L if a["chiuso"] and a["stato"] not in STATI_ATTIVI]
    # Fuori SLA: nessuna presa in carico entro l'obiettivo della classe, esclusi gli alert chiusi dal sistema prima dell'obiettivo.
    fuori_sla = 0
    soggetti_sla = 0
    for a in L:
        obiettivo = timedelta(hours=sla_ore[SLA_CLASSE.get(a["severita"], "low")])
        c = dt(a["creato"])
        e = es[a["id"]]
        if e["chi"].startswith("auto") and a["chiuso"] and dt(a["chiuso"]) - c <= obiettivo:
            continue
        soggetti_sla += 1
        risposta = e["prima_umana"]
        if (risposta and risposta - c > obiettivo) or (not risposta and fine - c > obiettivo):
            fuori_sla += 1
    # Episodi per asset (flapping) e doppioni contemporanei.
    per_asset = defaultdict(list)
    for a in L:
        per_asset[a["asset"] or "—"].append(a)
    flapping = {k: len(v) for k, v in per_asset.items() if len(v) > 3 and k != "—"}
    doppioni = 0
    for v in per_asset.values():
        v = sorted(v, key=lambda a: a["creato"])
        for i, a in enumerate(v):
            fine_a = dt(a["chiuso"]) if a["chiuso"] and a["stato"] not in STATI_ATTIVI else fine
            if any(dt(b["creato"]) < fine_a for b in v[i + 1:]) and a["asset"]:
                doppioni += 1
    # PC sicuramente spenti/non visti quando è nato l'alert: ultima connessione WatchGuard (che può solo avanzare)
    # anteriore di oltre 24 h alla nascita dell'alert.
    spenti = None
    if chiave.startswith("pc_ciclo_vita"):
        spenti = 0
        for a in L:
            w = wg.get(host_norm(a))
            if w and w.get("ultima_connessione") and dt(w["ultima_connessione"]) < dt(a["creato"]) - timedelta(hours=24):
                spenti += 1
    gravita = Counter(a["severita"] for a in L)
    umane = sum(1 for e in es.values() if e["chi"] in ("operatore", "ai") or e["prima_umana"])
    da_decidere = sum(1 for a in L if es[a["id"]]["chi"] in ("operatore", "ai", "aperto"))
    sorgente = SORGENTI_ALIAS.get(L[0]["sorgente_id"], L[0]["sorgente"])
    return {
        "regola": chiave, "sorgente": sorgente, "regola_testo": L[0]["regola_testo"],
        "gravita_prevalente": SEV_IT.get(gravita.most_common(1)[0][0], gravita.most_common(1)[0][0]),
        "gravita": "; ".join(f"{SEV_IT.get(k, k)} {v}" for k, v in gravita.most_common()),
        "alert_totali": n, "primo_alert": roma(creati[0]).strftime("%Y-%m-%d"), "ultimo_alert": roma(creati[-1]).strftime("%Y-%m-%d"),
        "giorni_osservati": round(giorni_periodo, 1), "alert_giorno_media": n / giorni_periodo,
        "alert_giorno_picco": max(per_giorno.values()), "giorno_picco": str(max(per_giorno, key=per_giorno.get)),
        "giorni_con_alert": len(per_giorno), "asset_distinti": len([k for k in asset if k != "—"]),
        "quota_top10pct_asset": quota_top10, "ora_picco": max(ore, key=ore.get), "giorno_settimana_picco": GIORNI[max(gg, key=gg.get)],
        "quota_lunedi": gg.get(0, 0) / n, "quota_fuori_orario": fuori_orario,
        "pct_chiusi_operatore": chi.get("operatore", 0) / n, "pct_chiusi_ai": chi.get("ai", 0) / n,
        "pct_chiusi_auto": (chi.get("auto_rientro", 0) + chi.get("auto_doppione", 0) + chi.get("auto_rumore", 0)) / n,
        "pct_auto_rientro": chi.get("auto_rientro", 0) / n, "pct_auto_doppione": chi.get("auto_doppione", 0) / n,
        "pct_aperti": chi.get("aperto", 0) / n, "pct_incidente": sum(1 for a in L if a["incidenti"]) / n,
        "pct_falso_positivo": sum(1 for e in es.values() if e["falso_positivo"]) / n,
        "pct_chiusi_in_blocco": sum(1 for a in L if a["id"] in massive) / n,
        "alert_azione_reale": reali, "pct_azione_reale": reali / n,
        "pct_autorisolti": autoris / n, "rientri_misurati": len(t_rientro),
        "rientro_p50_h": percentile(t_rientro, .5), "rientro_p75_h": percentile(t_rientro, .75),
        "rientro_p90_h": percentile(t_rientro, .9), "rientro_p95_h": percentile(t_rientro, .95),
        "mtta_mediana_h": percentile(mtta, .5), "mttr_mediana_h": percentile(mttr, .5),
        "pct_fuori_sla_presa_in_carico": (fuori_sla / soggetti_sla) if soggetti_sla else 0.0,
        "asset_oltre_3_episodi": len(flapping), "max_episodi_stesso_asset": max((len(v) for k, v in per_asset.items() if k != "—"), default=0),
        "alert_doppioni_contemporanei": doppioni, "alert_su_pc_non_visti_24h": "" if spenti is None else spenti,
        "decisioni_umane": umane, "alert_da_decidere_a_mano": da_decidere,
        "rapporto_segnale_rumore": reali / n, "costo_operativo_alert": da_decidere,
        "note_classi": "; ".join(f"{k} {v}" for k, v in classi.most_common()),
        "_ore": dict(sorted(ore.items())), "_giorni": {GIORNI[k]: v for k, v in sorted(gg.items())},
        "_top_asset": top[:10], "_per_giorno": {str(k): v for k, v in sorted(per_giorno.items())},
    }


def correlazioni(alerts, finestra_h=1.0):
    """Coppie di regole diverse che scattano sullo stesso PC/server entro ``finestra_h`` ore."""
    per_host = defaultdict(list)
    for a in alerts:
        h = host_norm(a)
        if h:
            per_host[h].append((dt(a["creato"]), chiave_regola(a), a["id"]))
    coppie = Counter()
    host_coppia = defaultdict(set)
    a_con_b = defaultdict(set)
    totali = Counter(chiave_regola(a) for a in alerts)
    for h, v in per_host.items():
        v.sort()
        for i, (t1, r1, id1) in enumerate(v):
            for t2, r2, id2 in v[i + 1:]:
                if t2 - t1 > timedelta(hours=finestra_h):
                    break
                if r1 == r2:
                    continue
                k = tuple(sorted((r1, r2)))
                coppie[k] += 1
                host_coppia[k].add(h)
                a_con_b[(r1, r2)].add(id1)
                a_con_b[(r2, r1)].add(id2)
    righe = []
    for (r1, r2), n in coppie.most_common():
        righe.append({"regola_a": r1, "regola_b": r2, "coppie_entro_1h": n, "host_distinti": len(host_coppia[(r1, r2)]),
                      "quota_alert_a_con_b": len(a_con_b[(r1, r2)]) / totali[r1], "quota_alert_b_con_a": len(a_con_b[(r2, r1)]) / totali[r2]})
    return righe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dati")
    ap.add_argument("uscita")
    ap.add_argument("--dal", default="")
    ap.add_argument("--al", default="")
    args = ap.parse_args()
    d = leggi(args.dati)
    fine = dt(args.al + "T00:00:00+01:00") if args.al else dt(d["estratto_il"])
    dal = dt(args.dal + "T00:00:00+01:00") if args.dal else None
    alerts = filtra(d["alert"], dal, fine)
    massive = chiusure_massive(alerts)
    imp = d.get("impostazioni", {})
    sla_ore = {c: int((imp.get(f"iso.triage.ore_{c}") or {}).get("valore") or v) for c, v in
               (("critical", 1), ("high", 4), ("medium", 24), ("low", 72))}
    wg = {}
    for w in d["watchguard"]:
        wg[w["host"].split(".")[0].lower()] = w
    gruppi = defaultdict(list)
    for a in alerts:
        gruppi[chiave_regola(a)].append(a)
    righe = [metriche_regola(k, L, fine, massive, sla_ore, wg) for k, L in gruppi.items()]
    righe.sort(key=lambda r: -r["costo_operativo_alert"])
    os.makedirs(args.uscita, exist_ok=True)
    campi = [k for k in righe[0] if not k.startswith("_")]
    scrivi_csv(os.path.join(args.uscita, "metriche_regole.csv"), righe, campi)

    per_asset = []
    for r in righe:
        L = gruppi[r["regola"]]
        cont = Counter((a["asset_tipo"], a["asset"] or "—") for a in L)
        for (tipo, nome), n in cont.most_common(10):
            sub = [a for a in L if (a["asset"] or "—") == nome]
            per_asset.append({"regola": r["regola"], "tipo_oggetto": tipo, "oggetto": nome, "alert": n,
                              "quota_della_regola": n / len(L), "aperti": sum(1 for a in sub if a["stato"] in STATI_ATTIVI),
                              "server_euristica": "si" if tipo in ("pc", "host") and e_server(host_norm(sub[0])) else "",
                              "primo": roma(min(dt(a["creato"]) for a in sub)).strftime("%Y-%m-%d %H:%M"),
                              "ultimo": roma(max(dt(a["creato"]) for a in sub)).strftime("%Y-%m-%d %H:%M")})
    scrivi_csv(os.path.join(args.uscita, "alert_per_asset.csv"), per_asset, list(per_asset[0]))
    corr = correlazioni(alerts)
    scrivi_csv(os.path.join(args.uscita, "correlazioni_regole.csv"), corr,
               ["regola_a", "regola_b", "coppie_entro_1h", "host_distinti", "quota_alert_a_con_b", "quota_alert_b_con_a"])

    # Regole accese senza alert (copertura): interruttori in prod + regole configurate con contatore a zero.
    scattate = set(gruppi)
    mappa = {"ciclo_vita.alert.": "pc_ciclo_vita:", "registro.alert.": "registro_log:"}
    alias = {"registro_log:ad_cessati": "registro_log:ad_cessato", "registro_log:interruzioni": "registro_log:interruzione"}
    mai = []
    for k, v in imp.items():
        for pre, base in mappa.items():
            if k.startswith(pre) and v["valore"] is True and k not in ("registro.alert.attivo",):
                regola = alias.get(base + k[len(pre):], base + k[len(pre):])
                if regola not in scattate:
                    mai.append({"regola": regola, "interruttore": k, "etichetta": v["etichetta"], "default": v["default"]})
    for rc in d.get("regole_config", []):
        if rc["enabled"] and not rc["trigger_count"]:
            mai.append({"regola": f"config:{rc['code']}", "interruttore": "SecurityAlertRuleConfig", "etichetta": rc["name"], "default": ""})
    accesi_non_default = [{"chiave": k, "valore": v["valore"], "default": v["default"], "etichetta": v["etichetta"]}
                          for k, v in imp.items() if v["valore"] != v["default"] and (k.startswith(("ciclo_vita.", "registro.", "rumore.", "identita.")))]
    riepilogo = {
        "generato_il": datetime.now(timezone.utc).isoformat(), "dati_estratti_il": d["estratto_il"],
        "periodo": {"dal": roma(min(dt(a["creato"]) for a in alerts)).isoformat(), "al": roma(fine).isoformat()},
        "alert_totali": len(alerts), "incidenti_registrati": d["incidenti_totali"],
        "stati": Counter(a["stato"] for a in alerts), "gravita": Counter(a["severita"] for a in alerts),
        "chiusi_in_blocco": len(massive), "sla_ore": sla_ore,
        "regole": righe, "mai_scattate": mai, "impostazioni_diverse_dal_default": accesi_non_default,
        "soppressioni": d["soppressioni"], "eventi_per_tipo": d.get("eventi_per_tipo", []),
        "regole_config": d.get("regole_config", []),
        "watchguard_oggi": {"pc_gestiti": len(d["watchguard"]),
                            "stati": Counter(f"protezione={w['protezione']}|motore_aggiornato={w['motore_aggiornato']}" for w in d["watchguard"]),
                            "letture_ore_utc": Counter(l["inizio"][11:13] for l in d["letture"] if l["codice"] == "watchguard")},
        "correlazioni_top": corr[:25],
    }
    with open(os.path.join(args.uscita, "risultati_analisi.json"), "w", encoding="utf-8") as f:
        json.dump(riepilogo, f, ensure_ascii=False, indent=1, default=str)
    print(f"{len(alerts)} alert, {len(righe)} regole -> {args.uscita}")


if __name__ == "__main__":
    main()
