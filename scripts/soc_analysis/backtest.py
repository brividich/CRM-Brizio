"""Backtest (Fase 3): rigioca gli alert degli ultimi N giorni con le politiche proposte, in memoria.

    python scripts/soc_analysis/backtest.py <soc_dati.json> <cartella_uscita> [--giorni 30] [--al AAAA-MM-GG]

Non c'è uno storico delle condizioni (stato EPDR, versioni, servizi) giorno per giorno: la simulazione lavora sugli
alert realmente nati e sul loro esito, e per ogni politica dice quali alert originali sarebbero stati
  - coperti da un alert simulato (stessa regola e stesso oggetto, eventualmente consolidati), con il ritardo;
  - spostati nel report periodico (nessun alert puntuale);
  - eliminati (rientrati prima della fine del periodo di tolleranza).
Un alert «vero» (azione reale documentata, ticket lavorato o incidente) non coperto da un alert simulato è un
alert vero perso. Scrive backtest_regole.csv e risultati_backtest.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import timedelta

sys.path.insert(0, os.path.dirname(__file__))
from comune import (  # noqa: E402
    SEV_RANGO, STATI_ATTIVI, auto_risolto, chiave_regola, dt, e_server, esito_alert, host_norm, leggi, roma, scrivi_csv,
)

ALTE = {"high", "critical"}
TOLLERANZA_VERSIONE_ORE = float(os.environ.get("SOC_TOLLERANZA_VERSIONE_ORE") or 72)


class Sim:
    """Esito simulato di una regola: alert emessi e destino di ogni alert originale."""

    def __init__(self):
        self.emessi = []  # (quando, gravità)
        self.destino = {}  # id originale -> ("coperto", ritardo_h) | ("report", None) | ("eliminato", None)

    def emetti(self, quando, gravita, coperti, ritardi=None):
        self.emessi.append((quando, gravita))
        for a in coperti:
            self.destino[a["id"]] = ("coperto", (ritardi or {}).get(a["id"], 0.0))


# --- Mattoni delle politiche -----------------------------------------------------------------------

def consolida(L, chiave, finestra_h, sim, gravita=None):
    """Un alert per chiave; gli alert della stessa chiave entro ``finestra_h`` dall'ultimo confluiscono (escalation)."""
    gruppi = defaultdict(list)
    for a in sorted(L, key=lambda a: a["creato"]):
        gruppi[chiave(a)].append(a)
    for v in gruppi.values():
        episodio = [v[0]]
        for a in v[1:]:
            c = dt(a["creato"])
            testa = episodio[0]
            # Confluisce solo in un alert ancora aperto: se chi gestisce l'aveva già chiuso, nasce un alert nuovo.
            testa_aperta = testa["stato"] in STATI_ATTIVI or not testa["chiuso"] or dt(testa["chiuso"]) > c
            if testa_aperta and c - dt(episodio[-1]["creato"]) <= timedelta(hours=finestra_h):
                episodio.append(a)
            else:
                _chiudi(episodio, sim, gravita)
                episodio = [a]
        _chiudi(episodio, sim, gravita)


def _chiudi(episodio, sim, gravita):
    sev = gravita or max((a["severita"] for a in episodio), key=lambda s: SEV_RANGO.get(s, 0))
    sim.emetti(dt(episodio[0]["creato"]), sev, episodio)


def tolleranza(L, ore, sim, fine, gravita=None):
    """Grace period: l'alert nasce solo se la condizione dura più di ``ore``; chi rientra prima non diventa alert."""
    for a in L:
        c = dt(a["creato"])
        rientro = auto_risolto(a)
        if rientro and dt(rientro["quando"]) - c <= timedelta(hours=ore):
            sim.destino[a["id"]] = ("eliminato", None)
            continue
        quando = c + timedelta(hours=ore)
        if quando > fine:
            # Condizione ancora in corso a fine periodo: l'alert nascerebbe dopo, se resta. Non lo conto né tolto né emesso.
            sim.destino[a["id"]] = ("in_attesa", None)
            continue
        sim.emetti(quando, gravita or a["severita"], [a], {a["id"]: (quando - c).total_seconds() / 3600})


def ondata(L, soglia, sim, gravita=None):
    """Ondata: ≥ ``soglia`` alert della stessa regola nella stessa ora (stessa lettura) → un alert riepilogativo."""
    per_ora = defaultdict(list)
    for a in L:
        per_ora[roma(dt(a["creato"])).strftime("%Y%m%d%H")].append(a)
    resto = []
    for v in per_ora.values():
        if len(v) >= soglia:
            sim.emetti(min(dt(a["creato"]) for a in v), gravita or v[0]["severita"], v)
        else:
            resto.extend(v)
    return resto


def report(L, sim):
    for a in L:
        sim.destino[a["id"]] = ("report", None)


# --- Politiche proposte per regola ------------------------------------------------------------------

def p_audit(L, sim, fine, ctx):
    # Server/DC: alert alto, uno per server e giorno. PC: un alert medio per PC e giorno (ondata del 16/11 = 10 PC).
    srv = [a for a in L if e_server(host_norm(a))]
    pc = [a for a in L if not e_server(host_norm(a))]
    consolida(srv, lambda a: host_norm(a), 24, sim)
    consolida(pc, lambda a: host_norm(a), 24, sim, gravita="medium")


def p_servizio(L, sim, fine, ctx):
    # Alert solo sui server e solo per un servizio mai visto nel parco nei 30 giorni precedenti; il resto nel report.
    visti = set()
    for a in sorted(L, key=lambda a: a["creato"]):
        nome = (a["campi"].get("servizio") or "").lower()
        if e_server(host_norm(a)) and nome not in visti:
            sim.emetti(dt(a["creato"]), "medium", [a])
        else:
            sim.destino[a["id"]] = ("report", None)
        visti.add(nome)


def p_usb_bloccate(L, sim, fine, ctx):
    report(L, sim)  # «devices blocked»: la policy ha funzionato; tendenza nel report e controllo usb_vietata


def p_cve_sla(L, sim, fine, ctx):
    consolida(L, lambda a: host_norm(a), 24 * 7, sim)  # un alert per PC con l'elenco delle CVE scadute


def p_cve_unica(L, sim, fine, ctx):
    consolida(L, lambda a: (a["campi"].get("cve") or a["asset"]), 24 * 30, sim)  # una CVE = un alert


def p_vuln_mail(L, sim, fine, ctx):
    # Report Defender via mail: se la stessa CVE ha già (o ha entro 24 h) l'alert dall'inventario, confluisce lì.
    impatto = defaultdict(list)
    for a in ctx.get("cve_impact_confirmed", []):
        impatto[a["campi"].get("cve")].append(dt(a["creato"]))
    resto = []
    for a in L:
        c = dt(a["creato"])
        cand = [t for t in impatto.get(a["campi"].get("cve"), []) if c - timedelta(days=30) <= t <= c + timedelta(hours=24)]
        if cand:
            sim.destino[a["id"]] = ("coperto", max(0.0, (min(cand) - c).total_seconds() / 3600))
        else:
            resto.append(a)
    consolida(resto, lambda a: (a["campi"].get("cve") or a["asset"]), 24 * 30, sim)


def p_backup(L, sim, fine, ctx):
    consolida(L, lambda a: a["asset"], 24 * 7, sim)  # ricorrenze dello stesso job nello stesso alert


def p_wg_critical(L, sim, fine, ctx):
    consolida(L, lambda a: a["asset"], 24 * 7, sim, gravita="medium")


def p_wg_report(L, sim, fine, ctx):
    report(L, sim)


def p_epdr(L, sim, fine, ctx):
    sotto = defaultdict(list)
    for a in L:
        t = (a["campi"].get("dettaglio") or "").lower()
        if "motore" in t:
            sotto["version_outdated"].append(a)
        elif "non si collega" in t:
            sotto["agent_silent"].append(a)
        else:
            sotto["protection_off"].append(a)
    # Versione indietro: ondata ≥10 PC nella stessa lettura = rilascio in distribuzione → un riepilogo informativo;
    # alert per PC solo se ancora indietro dopo G ore. G NON è derivabile oggi (nessun rientro misurato di questa
    # condizione): 72 h è il valore di partenza, da tarare in modalità ombra (vedi 01_report_analisi.md §5.11).
    resto = ondata(sotto["version_outdated"], 10, Sim(), gravita="info")
    onda = [a for a in sotto["version_outdated"] if a not in resto]
    if onda:
        sim.emessi.append((min(dt(a["creato"]) for a in onda), "info"))
    tolleranza(sotto["version_outdated"], TOLLERANZA_VERSIONE_ORE, sim, fine, gravita="medium")
    for a in sotto["protection_off"]:
        sim.emetti(dt(a["creato"]), "high", [a])  # protezione disattivata/in errore/senza licenza: subito, alta
    for a in sotto["agent_silent"]:
        sim.emetti(dt(a["creato"]), "medium", [a])  # già 7 giorni di silenzio a monte: media


def p_ondata_poi_singoli(L, sim, fine, ctx):
    resto = ondata(L, 10, sim)
    for a in resto:
        sim.emetti(dt(a["creato"]), a["severita"], [a])


def p_identita_transitori(L, sim, fine, ctx):
    tolleranza(L, 40, sim, fine)  # rientri osservati 14-38 h (sincronizzazione notturna): tolleranza 40 h


def p_eccezione_dopo_rischio(L, sim, fine, ctx):
    # Dopo il primo «rischio accettato / non rilevante» sulla stessa impronta stabile (oggetto + attività/app)
    # le ripetizioni vanno nel report finché l'eccezione non scade (180 giorni): soppressione appresa su impronta stabile.
    accettate = {}
    for a in sorted(L, key=lambda a: a["creato"]):
        k = (a["asset"], a["campi"].get("app") or a["campi"].get("attivita"))
        if k in accettate and dt(a["creato"]) > accettate[k]:
            sim.destino[a["id"]] = ("report", None)
            continue
        sim.emetti(dt(a["creato"]), a["severita"], [a])
        e = esito_alert(a)
        if e["esito"] in ("accepted_risk", "not_relevant") and a["chiuso"]:
            accettate.setdefault(k, dt(a["chiuso"]))


def p_invariata(L, sim, fine, ctx):
    for a in L:
        sim.emetti(dt(a["creato"]), a["severita"], [a])


POLITICHE = {
    "registro_log:audit_modificato": ("TARA (server alta, PC media, 1 alert per macchina/giorno)", p_audit),
    "registro_log:servizio_installato": ("CONVERTI IN REPORT (alert solo server + servizio mai visto)", p_servizio),
    "watchguard_alert_candidate:watchguard_epdr_threat_detected": ("CONVERTI IN REPORT", p_usb_bloccate),
    "cve_sla_scaduta": ("FONDI per PC (1 alert per PC, CVE in elenco)", p_cve_sla),
    "vulnerability_finding": ("FONDI per CVE con cve_impact_confirmed", p_vuln_mail),
    "cve_impact_confirmed": ("MANTIENI (1 alert per CVE)", p_cve_unica),
    "backup_job": ("MANTIENI + ricorrenza per job", p_backup),
    "watchguard_alert_candidate:watchguard_epdr_critical_risk": ("DECLASSA a media + 1 alert per PC/7 gg", p_wg_critical),
    "watchguard_alert_candidate:watchguard_vpn_many_short_reconnects": ("CONVERTI IN REPORT", p_wg_report),
    "watchguard_alert_candidate:watchguard_epdr_unprotected_endpoints": ("FONDI con pc_ciclo_vita:senza_epdr (API)", p_wg_report),
    "watchguard_alert_candidate:watchguard_epdr_unmanaged_computers": ("FONDI con pc_ciclo_vita:senza_epdr (API)", p_wg_report),
    "pc_ciclo_vita:epdr_ko": ("SPLITTA + ondata + tolleranza G (72 h di partenza)", p_epdr),
    "pc_ciclo_vita:sistema_fuori": ("TARA (ondata → 1 riepilogo)", p_ondata_poi_singoli),
    "pc_ciclo_vita:senza_chiave": ("TARA (ondata → 1 riepilogo)", p_ondata_poi_singoli),
    "identita_controllo:vpn_senza": ("TARA (tolleranza 40 h)", p_identita_transitori),
    "identita_controllo:fornitori": ("TARA (tolleranza 40 h)", p_identita_transitori),
    "entra_accesso:protocollo": ("TARA (eccezione su impronta stabile dopo rischio accettato)", p_eccezione_dopo_rischio),
    "entra_audit:ApplicationManagement": ("TARA (eccezione su impronta stabile)", p_eccezione_dopo_rischio),
    "entra_audit:UserManagement": ("TARA (eccezione su impronta stabile)", p_eccezione_dopo_rischio),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dati")
    ap.add_argument("uscita")
    ap.add_argument("--giorni", type=int, default=30)
    ap.add_argument("--al", default="")
    ap.add_argument("--suffisso", default="", help="es. _intero per salvare un secondo giro senza sovrascrivere")
    args = ap.parse_args()
    d = leggi(args.dati)
    fine = dt(args.al + "T00:00:00+01:00") if args.al else dt(d["estratto_il"])
    inizio = fine - timedelta(days=args.giorni)
    alerts = [a for a in d["alert"] if inizio <= dt(a["creato"]) < fine]
    gruppi = defaultdict(list)
    for a in alerts:
        gruppi[chiave_regola(a)].append(a)
    giorni = args.giorni
    ctx = gruppi
    righe = []
    persi_dettaglio = []
    for k, L in sorted(gruppi.items(), key=lambda x: -len(x[1])):
        nome, f = POLITICHE.get(k, ("MANTIENI (invariata)", p_invariata))
        sim = Sim()
        f(L, sim, fine, ctx)
        for a in L:
            sim.destino.setdefault(a["id"], ("coperto", 0.0))  # per costruzione: nessun alert dimenticato in silenzio
        veri = [a for a in L if esito_alert(a)["reale"]]
        # Non ancora valutati da nessuno (aperti senza decisione): potrebbero essere veri. Quanti escono dal flusso?
        non_valutati = [a for a in L if esito_alert(a)["chi"] == "aperto"]
        nv_tolti = [a for a in non_valutati if sim.destino[a["id"]][0] in ("report", "eliminato")]
        persi = [a for a in veri if sim.destino[a["id"]][0] != "coperto"]
        ritardi = [sim.destino[a["id"]][1] for a in veri if sim.destino[a["id"]][0] == "coperto"]
        persi_dettaglio += [{"regola": k, "alert_id": a["id"], "oggetto": a["asset"]} for a in persi]
        destini = Counter(v[0] for v in sim.destino.values())
        prima_alte = sum(1 for a in L if a["severita"] in ALTE)
        dopo_alte = sum(1 for _, s in sim.emessi if s in ALTE)
        righe.append({
            "regola": k, "politica": nome, "alert_prima": len(L), "alert_dopo": len(sim.emessi),
            "variazione_pct": (len(sim.emessi) - len(L)) / len(L), "alte_critiche_prima": prima_alte, "alte_critiche_dopo": dopo_alte,
            "alert_giorno_prima": len(L) / giorni, "alert_giorno_dopo": len(sim.emessi) / giorni,
            "originali_coperti": destini.get("coperto", 0), "originali_nel_report": destini.get("report", 0),
            "originali_eliminati_rientrati": destini.get("eliminato", 0), "originali_in_attesa": destini.get("in_attesa", 0),
            "non_valutati": len(non_valutati), "non_valutati_tolti_dal_flusso": len(nv_tolti),
            "alert_veri": len(veri), "alert_veri_persi": len(persi),
            "ritardo_max_veri_h": max(ritardi) if ritardi else 0.0,
            "decisioni_umane_prima": sum(1 for a in L if esito_alert(a)["chi"] in ("operatore", "ai", "aperto")),
        })
    tot = {
        "periodo": {"dal": roma(inizio).isoformat(), "al": roma(fine).isoformat(), "giorni": giorni},
        "alert_prima": sum(r["alert_prima"] for r in righe), "alert_dopo": sum(r["alert_dopo"] for r in righe),
        "alte_critiche_prima": sum(r["alte_critiche_prima"] for r in righe), "alte_critiche_dopo": sum(r["alte_critiche_dopo"] for r in righe),
        "alert_veri": sum(r["alert_veri"] for r in righe), "alert_veri_persi": sum(r["alert_veri_persi"] for r in righe),
        "originali_nel_report": sum(r["originali_nel_report"] for r in righe),
        "originali_eliminati_rientrati": sum(r["originali_eliminati_rientrati"] for r in righe),
        "originali_in_attesa": sum(r["originali_in_attesa"] for r in righe),
        "non_valutati": sum(r["non_valutati"] for r in righe),
        "non_valutati_tolti_dal_flusso": sum(r["non_valutati_tolti_dal_flusso"] for r in righe),
        "persi": persi_dettaglio,
    }
    tot["alert_giorno_prima"] = tot["alert_prima"] / giorni
    tot["alert_giorno_dopo"] = tot["alert_dopo"] / giorni
    os.makedirs(args.uscita, exist_ok=True)
    scrivi_csv(os.path.join(args.uscita, f"backtest_regole{args.suffisso}.csv"), righe, list(righe[0]))
    with open(os.path.join(args.uscita, f"risultati_backtest{args.suffisso}.json"), "w", encoding="utf-8") as f:
        json.dump({"totale": tot, "regole": righe}, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps({k: v for k, v in tot.items() if k != "persi"}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
