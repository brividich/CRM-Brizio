"""Impostazioni › «Fonti dei dati»: una pagina sola per tutto ciò che porta dati al SOC, divisa per sistema.

Unisce «Salute dei dati» e «Letture automatiche» (21/12/2026): stesse righe e stesso esito di ``salute_dati.righe()``,
con il dettaglio di ``letture.stato_pagina()`` (cosa ha letto, errore, cosa fare, storico, «Esegui ora») e gli
interruttori della lettura. Ogni sistema dice se è collegato e dove si collega. Righe e numeri dei chip sono gli stessi.
"""
from __future__ import annotations

from django.urls import NoReverseMatch, reverse

from . import letture, salute_dati, soc_settings
from .salute_dati import ATTENZIONE, BADGE, ESITI, KO, OK, ORDINE, SPENTA

LAVORI = "Lavori interni del portale"
# Letture che non leggono un sistema esterno: elaborano dati che il SOC ha già.
INTERNE = {"cpe_ai", "software_doppioni", "manutenzione", "ai_proposte", "sostituzioni_pc", "identita", "pacchetto_iso"}
POSTA, REGISTRO = "Report via mail", "Registro accessi"

# sistema → (a cosa serve, credenziali da controllare, dove si collega, àncora)
SISTEMI = {
    "WatchGuard": ("Protezione, patch, programmi e minacce dei PC; report del Firebox", "watchguard", "soc_settings", "#watchguard-api"),
    "Microsoft 365": ("Defender, Entra ID, Intune, utenti e licenze", "graph", "admin_mailbox_sources_list", "#credenziali-graph"),
    "Backup": ("Esito dei backup e spazio dei repository", "veeam", "soc_settings", "#veeam-api"),
    POSTA: ("I report che arrivano per posta e quelli caricati a mano", "", "admin_mailbox_sources_list", ""),
    "Rete": ("Switch, DHCP e DNS: chi è in rete e dove", "", "", ""),
    "Vulnerabilità": ("Elenchi pubblici delle CVE e delle librerie del portale", "", "", ""),
    REGISTRO: ("Accessi ai server, Active Directory, virtualizzazione", "", "registro_log_fonti", ""),
    LAVORI: ("Calcoli, pulizie e proposte sui dati già letti", "", "", ""),
}

# Cosa non si vede più se la fonte si ferma: si legge solo quando non è regolare.
SE_SI_FERMA = {
    "caselle": "i report di antivirus, firewall e backup che arrivano solo per mail",
    "defender_alert": "gli alert nuovi di Defender", "entra": "accessi sospetti e modifiche degli amministratori di Microsoft 365",
    "secure_score": "il punteggio di sicurezza Microsoft", "defender_software": "i programmi dei PC letti da Defender",
    "defender_vuln": "la conferma di Defender che una CVE è stata corretta", "intune": "conformità e cifratura dei PC",
    "m365_licenze": "scadenze e posti delle licenze Microsoft 365", "persone_m365": "nuovi account, gruppi e inoltri di posta all'esterno",
    "watchguard": "PC senza protezione, patch mancanti e programmi installati", "watchguard_eventi": "malware e attacchi rilevati sui PC",
    "threatsync": "gli incidenti di WatchGuard Cloud", "firebox_reports": "i PC che contattano botnet o siti con malware",
    "watchguard_task": "l'esito delle patch lanciate dalla console", "psirt_watchguard": "le falle del Firebox e dell'agente WatchGuard",
    "veeam": "i backup falliti o fermi", "cve": "le CVE nuove e quelle appena sfruttate", "dipendenze_portale": "le falle nelle librerie del portale",
    "tabella_mac": "chi è collegato alla rete e i cambi di porta", "rete_windows": "indirizzi IP e dispositivi non censiti",
    "entra_dispositivi": "PC cifrati senza chiave al sicuro e dispositivi da dismettere", "registro_ad": "ex dipendenti con l'account attivo e nuovi amministratori",
    "registro_infra": "guasti hardware dei server e configurazione degli host",
}


def _sistema(riga) -> str:
    if riga["tipo"] in ("Casella mail", "Carica report"):
        return POSTA
    if riga["tipo"] in ("Fonte del registro", "File, stampe e USB") or riga["codice"] in ("registro_ad", "registro_infra"):
        return REGISTRO
    if riga["tipo"] in ("Processo", "Lavoro pianificato") or riga["codice"] in INTERNE:
        return LAVORI
    return riga["gruppo"] if riga["gruppo"] in SISTEMI else LAVORI


def _esito(riga, esito, frase="") -> None:
    riga.update(esito=esito, esito_label=ESITI[esito], badge=BADGE[esito])
    if frase:
        riga["frase"] = frase


def interruttori(codice: str) -> list[dict]:
    """Cosa può leggere la fonte, un interruttore per voce (gli stessi di Avvisi e automatismi)."""
    return [{"chiave": k, "nome": k.replace(".", "__"), "etichetta": soc_settings.OPTIONS[k].label,
             "aiuto": getattr(soc_settings.OPTIONS[k], "help", ""), "acceso": bool(soc_settings.value(k))}
            for k in letture.PER_CODICE[codice].interruttori]


def salva_interruttori(codice: str, accesi, utente) -> int:
    """Accende e spegne cosa legge la fonte; ogni modifica va nel registro della configurazione."""
    accesi = set(accesi)
    return soc_settings.save({k: k.replace(".", "__") in accesi for k in letture.PER_CODICE[codice].interruttori}, utente)


def righe(*, con_registro: bool = False, stato: dict | None = None) -> list[dict]:
    schede = {s["lettura"].codice: s for g in (stato or letture.stato_pagina())["gruppi"] for s in g["schede"]}
    out = salute_dati.righe(con_registro=con_registro)
    for r in out:
        r["sistema"] = _sistema(r)
        s = r["scheda"] = schede.get(r["codice"])
        if s is None:
            continue
        if s["poco"] and r["esito"] == OK:
            _esito(r, ATTENZIONE, "Riuscita, ma con molti meno dati del solito.")
        r["interruttori"] = interruttori(r["codice"])
        r["se_si_ferma"] = SE_SI_FERMA.get(r["codice"], "") if r["esito"] != OK else ""
    out.sort(key=lambda r: ORDINE[r["esito"]])
    return out


def _collegamento(nome: str) -> dict:
    serve, requisito, rotta, ancora = SISTEMI[nome]
    manca = next((letture.manca(x) for x in letture.LETTURE if x.requisito == requisito), "") if requisito else ""
    try:
        url = reverse(f"security:{rotta}") + ancora if rotta else ""
    except NoReverseMatch:
        url = ""
    return {"nome": nome, "serve": serve, "manca": manca, "collegabile": bool(requisito), "url": url}


def pagina(*, con_registro: bool = False, filtro: str = "") -> dict:
    """Tutto quello che serve al template: sistemi con le loro righe, numeri, giri in corso e account del portale."""
    stato = letture.stato_pagina()
    tutte = righe(con_registro=con_registro, stato=stato)
    scelte = salute_dati.filtra(tutte, filtro)
    sistemi = []
    for nome in SISTEMI:
        del_sistema = [r for r in tutte if r["sistema"] == nome]
        mostrate = [r for r in scelte if r["sistema"] == nome]
        if not mostrate:
            continue
        attive = [r for r in del_sistema if r["esito"] != SPENTA]
        sistemi.append({**_collegamento(nome), "righe": mostrate, "regolari": sum(1 for r in attive if r["esito"] == OK), "attive": len(attive),
                        "spente": len(del_sistema) - len(attive), "da_sistemare": sum(1 for r in attive if r["esito"] == KO),
                        "peggiore": min((r["esito"] for r in attive), key=ORDINE.get, default=SPENTA)})
    return {"sistemi": sistemi, "righe": scelte, "conta": salute_dati.conteggi(tutte), "in_corso": stato["in_corso"],
            "recenti": stato["recenti"], "salute": stato["salute"], "POSTA": POSTA}
