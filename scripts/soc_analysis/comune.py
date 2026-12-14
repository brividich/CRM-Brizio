"""Funzioni comuni dell'analisi SOC: lettura dei dati estratti, identità delle regole, classificazione delle note.

Solo libreria standard. Nessun accesso al database: si lavora sul file prodotto da ``estrai_dati.py``.
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
STATI_ATTIVI = {"new", "open", "acknowledged", "in_progress", "snoozed", "muted"}
AZIONI_MOTORE = {"alert_created", "alert_reused"}
SEV_RANGO = {"info": 0, "low": 1, "medium": 2, "warning": 3, "high": 4, "critical": 5}
SEV_IT = {"info": "Info", "low": "Bassa", "medium": "Media", "warning": "Attenzione", "high": "Alta", "critical": "Critica"}
# Obiettivi di presa in carico (ore) letti in prod da iso.triage.ore_* (critica 1, alta 4, media 24, bassa 72).
SLA_CLASSE = {"critical": "critical", "high": "high", "warning": "medium", "medium": "medium", "low": "low", "info": "low"}

# Nomi leggibili delle sorgenti: una casella porta il nome di una persona, nei report non compare.
SORGENTI_ALIAS = {2: "Casella report fornitori (mail)", 1: "Casella «avviso» (mail)"}


def leggi(percorso):
    with open(percorso, encoding="utf-8") as f:
        return json.load(f)


def dt(s):
    return datetime.fromisoformat(s) if s else None


def roma(d):
    return d.astimezone(ROMA) if d else None


def chiave_regola(a) -> str:
    return f"{a['event_type']}:{a['sotto']}" if a["sotto"] else a["event_type"]


def host_norm(a) -> str:
    """Nome macchina confrontabile tra regole (minuscolo, senza dominio); vuoto se l'oggetto non è una macchina."""
    if a["asset_tipo"] not in ("pc", "host"):
        return ""
    v = (a["asset"] or "").strip().lower()
    v = v.split(".")[0]
    v = re.sub(r"^#\d+\s+", "", v)  # «#123 NOME» delle regole sugli asset del registro
    return v


def e_server(host: str) -> bool:
    """Euristica sul nome (il ruolo della fonte del Registro accessi non è leggibile da qui): NOVI*/SRV/SQL/AD/DC."""
    h = (host or "").lower()
    return h.startswith("novi") or any(x in h for x in ("srv", "sql", "dc0", "utlic")) and not h.startswith("pc")


def azioni_umane(a):
    return [x for x in a["log"] if not x["sistema"] and x["azione"] not in AZIONI_MOTORE and not x["azione"].startswith("auto")]


def auto_risolto(a):
    return next((x for x in a["log"] if x["azione"] == "auto_resolved"), None)


def chiusura_sistema(a):
    """Chiusura fatta dal motore senza persone: rientro, doppione, rumore noto."""
    return next((x for x in a["log"] if x["sistema"] and x["azione"] in ("auto_resolved", "closed_as_duplicate", "closed_as_noise")), None)


# --- Classificazione delle note di chiusura -------------------------------------------------------
# Ordine = priorità. Le espressioni sono volutamente semplici e riportate nel report.
CLASSI_NOTA = [
    ("chiusura_ai", r"chiuso dall'ai|stesso gruppo dell'alert"),
    ("rumore_usb", r"pen ?usb|penusb|dispositivi bloccati|pen usb di reparto"),
    ("autorisolto", r"nessuna nuova occorrenza|non si è più ripetut|non si è più verificat|risolto da solo|rientrat"),
    ("pc_spento", r"\bspento\b"),
    ("rischio_con_rimedio", r"rimedi|remediation|rimedet"),
    ("azione", r"aggiornat|update eseguit|patch|riavvi|sostituz|reinstall|disinstall|rimoss|ripristin|resettat|fatto al turno|in attesa di sostituzione|problema su"),
    ("atteso_normale", r"normale|update automatic|a seguito di update|configurazione per soc|non era entrato in funzione|costrett|tutto ok|nessun allarme|^ok$|chiuso dalla ui|^update$"),
]
CLASSI_AZIONE_REALE = {"azione", "rischio_con_rimedio"}


def classe_nota(testo: str, event_type: str = "") -> str:
    t = (testo or "").strip().lower()
    if not t:
        return "nota_vuota"
    for nome, rx in CLASSI_NOTA:
        if re.search(rx, t):
            if nome == "rumore_usb" and not event_type.startswith("watchguard"):
                return "nota_incoerente"  # testo sulle chiavette USB incollato su un alert che non parla di USB
            return nome
    return "altro"


def esito_alert(a) -> dict:
    """Esito sintetico di un alert: chi l'ha chiuso, come, se c'è stata un'azione reale."""
    umane = azioni_umane(a)
    chiusure = [x for x in umane if x["azione"] in ("close", "false_positive", "mute")]
    ultima = chiusure[-1] if chiusure else None
    nota = (ultima or {}).get("motivo") or (a["nota"] if ultima else "")
    classe = classe_nota(nota, a["event_type"]) if ultima else ""
    if classe == "chiusura_ai":
        sotto = classe_nota(re.sub(r".*?(chiuso dall'ai \(appreso da \d+ conferme di fila\):)", "", nota.lower()), a["event_type"])
        classe_ai = sotto if sotto != "chiusura_ai" else "altro"
    else:
        classe_ai = ""
    sistema = chiusura_sistema(a)
    ticket_lavorato = any(t["note"] or t["attivita_fatte_a_mano"] or t["ticket_hub"] for t in a["ticket"])
    reale = bool(a["incidenti"]) or classe in CLASSI_AZIONE_REALE or ticket_lavorato
    if a["stato"] in STATI_ATTIVI:
        chi = "aperto"
    elif ultima and (not sistema or dt(ultima["quando"]) >= dt(sistema["quando"])):
        chi = "ai" if classe == "chiusura_ai" else "operatore"
    elif sistema:
        chi = {"auto_resolved": "auto_rientro", "closed_as_duplicate": "auto_doppione", "closed_as_noise": "auto_rumore"}[sistema["azione"]]
    else:
        chi = "altro"
    autoris = chi == "auto_rientro" or classe == "autorisolto" or classe_ai == "autorisolto"
    return {"chi": chi, "classe": classe, "classe_ai": classe_ai, "reale": reale, "autorisolto": autoris,
            "esito": (ultima or {}).get("esito") or (ultima or {}).get("azione", ""), "falso_positivo": a["stato"] == "false_positive",
            "prima_umana": dt(umane[0]["quando"]) if umane else None, "ticket_lavorato": ticket_lavorato}


def chiusure_massive(alerts, minuti=10, minimo=10) -> set:
    """Id degli alert chiusi in blocco: stessa nota normalizzata, ≥``minimo`` chiusure entro ``minuti``."""
    gruppi = defaultdict(list)
    for a in alerts:
        for x in azioni_umane(a):
            if x["azione"] in ("close", "false_positive", "mute"):
                gruppi[re.sub(r"\d+", "#", (x["motivo"] or "").strip().lower())[:80]].append((dt(x["quando"]), a["id"]))
    out = set()
    for righe in gruppi.values():
        righe.sort()
        i = 0
        for j in range(len(righe)):
            while righe[j][0] - righe[i][0] > timedelta(minutes=minuti):
                i += 1
            if j - i + 1 >= minimo:
                out.update(r[1] for r in righe[i:j + 1])
    return out


def percentile(valori, q):
    v = sorted(valori)
    if not v:
        return None
    k = (len(v) - 1) * q
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def scrivi_csv(percorso, righe, campi):
    with open(percorso, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campi, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for r in righe:
            w.writerow({k: (f"{v:.2f}".replace(".", ",") if isinstance(v, float) else v) for k, v in r.items()})
