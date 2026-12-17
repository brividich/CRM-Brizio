"""Menu del SOC (PROGETTO.md §6): 7 voci, le pagine di ogni voce come seconda riga, i gruppi come terza.

La barra è solo navigazione: i permessi restano controllati dalle view. Gli indirizzi di prima restano
validi e accendono la voce in cui la loro pagina è finita.
"""
from django import template
from django.urls import reverse

from security.services.configuration import can_configure_soc, can_manage_security_config

register = template.Library()

# Pagine di configurazione (si aprono dalla Panoramica di Configurazione, per compito): accendono la scheda
# «Configurazione» e mostrano il percorso «Configurazione › …».
CONFIGURAZIONE = (
    "admin_config", "admin_config_general", "admin_config_backups", "admin_config_ticketing", "admin_config_suppressions",
    "admin_diagnostics", "admin_docs", "admin_addons", "admin_addon_detail", "admin_mailbox_sources_list",
    "admin_mailbox_source_detail", "admin_config_sources", "admin_config_parsers", "admin_config_alert_rules",
    "admin_config_notifications", "automation", "inventory", "inventory_map", "software_mapping", "admin_autoconfig",
    "admin_config_audit", "pipeline",
)

# (etichetta, rotta di ingresso, [(etichetta scheda, rotta, rotte che la accendono, solo per chi configura)])
MENU = [
    ("Situazione", "dashboard", [
        ("Panoramica", "dashboard", ("dashboard", "security_dashboard"), False),
        ("Cosa fare oggi", "cosa_fare_oggi", ("cosa_fare_oggi",), False),
    ]),
    # «Da gestire» comprende le pagine di alert, ticket e incidenti (dettagli e filtri avanzati) e il vecchio
    # «Tutto ciò che è aperto» (redirect a Da gestire con le aperte).
    ("Segnalazioni", "segnalazioni", [
        ("Da gestire", "segnalazioni", ("segnalazioni", "my_work", "alerts_list", "alert_detail", "tickets_list", "case_detail",
                                        "case_create", "incidents", "incident_create", "incident_detail", "incident_edit"), False),
        ("Proposte AI", "alert_proposte", ("alert_proposte",), False),
        ("ThreatSync", "threatsync", ("threatsync", "threatsync_detail"), False),
        ("Eventi grezzi", "events", ("events", "event_detail"), False),
    ]),
    ("Dispositivi", "pc_copertura", [
        ("Elenco", "pc_copertura", ("pc_copertura", "pc_detail", "assets"), False),
        ("Ciclo di vita", "pc_ciclo_vita", ("pc_ciclo_vita",), False),
        # Pagine accorpate: la voce si accende su tutte, le pagine del gruppo stanno in una terza riga (GRUPPI).
        ("Esposizione", "da_correggere", ("da_correggere", "watchguard_pc", "vulnerabilities", "cve_detail",
                                          "watchguard_patch_installate", "tempi_correzione", "watchguard_patch_tempi",
                                          "cve_correzioni", "accettazioni_rischio", "watchguard_task"), False),
        ("Backup", "backup", ("backup", "backup_device", "backup_log", "backup_ripristini"), False),
        ("Software", "software_soc", ("software_soc",), False),
        ("Rete e VPN", "rete_adesso", ("rete_adesso", "rete_avvisi", "rete_indirizzi", "rete_macchine", "rete_vlan", "rete_spostamenti",
                                              "vpn_history", "firebox_report"), False),
    ]),
    ("Persone e accessi", "persone_utenti", [
        ("Utenti", "persone_utenti", ("persone_utenti", "persona_utente"), False),
        # MOD.177 è un'opzione dei gruppi mail (scheda dentro la pagina), non una voce a sé.
        ("Gruppi mail", "persone_gruppi", ("persone_gruppi", "persona_gruppo", "persone_modifiche", "persone_mod177"),
         False),
        ("Account e titolari", "identita_account", ("identita_account",), False),
        ("Account AD", "registro_log_account", ("registro_log_account",), False),
        # La pagina VPN vive in Dispositivi › Rete e VPN: qui è una scorciatoia e non accende la voce.
        ("Accessi VPN", "vpn_history", (), False),
    ]),
    # PROGETTO §5: quattro schede. Conformità ha le sue pagine in terza riga (GRUPPI); Consulta comprende la
    # giornata di una persona o di un PC e le indagini (pulsante solo per chi configura).
    ("Registro accessi", "registro_log", [
        ("Panoramica", "registro_log", ("registro_log",), False),
        ("Consulta", "registro_log_eventi", ("registro_log_eventi", "registro_log_evento", "registro_log_silenzi",
                                             "registro_log_persona", "registro_log_indagini", "registro_log_indagine"), False),
        ("File degli amministratori", "registro_log_file_ads", ("registro_log_file_ads",), False),
        ("Report", "registro_log_report", ("registro_log_report",), False),
        ("Conformità", "registro_log_conformita", ("registro_log_conformita", "registro_log_ads", "registro_log_archivio",
                                                   "registro_log_verifica", "registro_log_conservazione"), False),
    ]),
    ("Conformità e report", "analisi_periodo", [
        # Report, KPI e Storico sono sezioni della stessa pagina; le pagine di prima (altri periodi, dettaglio KPI) restano.
        ("Analisi del periodo", "analisi_periodo", ("analisi_periodo", "report", "history", "kpis", "kpi_detail"), False),
        ("ISO 27001", "iso27001", ("iso27001",), False),
        ("Librerie del portale", "dipendenze_portale", ("dipendenze_portale",), False),
    ]),
    # Tutte le schede tranne la Guida seguono l'azione «impostazioni» della matrice.
    ("Impostazioni", None, [
        ("Salute dei dati", "salute_dati", ("salute_dati", "battito", "letture", "inbox"), False),
        ("Avvisi e automatismi", "soc_settings", ("soc_settings",), False),
        ("Soppressioni e silenzi", "suppressions", ("suppressions",), False),
        # Strumenti tecnici del Registro accessi (terza riga in GRUPPI).
        ("Raccolta del registro", "registro_log_fonti", ("registro_log_fonti", "registro_log_postazioni", "registro_log_infra",
                                                         "registro_log_attivita", "registro_log_manutenzione"), False),
        ("Configurazione", "admin_config", CONFIGURAZIONE, True),
        ("Guida", "help", ("help", "doc_detail"), False),
    ]),
]


# Terza riga: le pagine di una scheda accorpata (scheda → [(etichetta, rotta, rotte che la accendono)]).
GRUPPI = {
    "Conformità": [
        ("Requisiti", "registro_log_conformita", ("registro_log_conformita",)),
        ("Amministratori di sistema", "registro_log_ads", ("registro_log_ads",)),
        ("Archivio e sigilli", "registro_log_archivio", ("registro_log_archivio",)),
        ("Verifica annuale", "registro_log_verifica", ("registro_log_verifica",)),
        ("Conservazione e trattamento", "registro_log_conservazione", ("registro_log_conservazione",)),
    ],
    "Raccolta del registro": [
        ("Fonti", "registro_log_fonti", ("registro_log_fonti", "registro_log_postazioni")),
        ("Server e virtualizzazione", "registro_log_infra", ("registro_log_infra",)),
        ("Attività della raccolta", "registro_log_attivita", ("registro_log_attivita",)),
        ("Spazio e manutenzione", "registro_log_manutenzione", ("registro_log_manutenzione",)),
    ],
    # «Da correggere» unisce patch e CVE per PC; le liste per patch e per CVE ne sono il dettaglio.
    "Esposizione": [
        ("Da correggere", "da_correggere", ("da_correggere", "watchguard_pc", "vulnerabilities", "cve_detail")),
        ("Installate", "watchguard_patch_installate", ("watchguard_patch_installate",)),
        ("Tempi di correzione", "tempi_correzione", ("tempi_correzione", "watchguard_patch_tempi", "cve_correzioni")),
        ("Rischi accettati", "accettazioni_rischio", ("accettazioni_rischio",)),
        ("Console WatchGuard", "watchguard_task", ("watchguard_task",)),
    ],
    "Rete e VPN": [
        ("In rete adesso", "rete_adesso", ("rete_adesso",)),
        ("Avvisi", "rete_avvisi", ("rete_avvisi",)),
        ("Indirizzi IP", "rete_indirizzi", ("rete_indirizzi",)),
        ("Macchine e IoT", "rete_macchine", ("rete_macchine",)),
        ("VLAN", "rete_vlan", ("rete_vlan",)),
        ("Spostamenti", "rete_spostamenti", ("rete_spostamenti",)),
        ("Accessi VPN", "vpn_history", ("vpn_history",)),
        ("Report del Firebox", "firebox_report", ("firebox_report",)),
    ],
    "Salute dei dati": [
        ("Per fonte", "salute_dati", ("salute_dati",)),
        ("Battito del SOC", "battito", ("battito",)),
        ("Letture automatiche", "letture", ("letture",)),
        ("Carica report", "inbox", ("inbox",)),
    ],
}

ICONE = {"Situazione": "todo", "Segnalazioni": "bell", "Dispositivi": "monitor", "Persone e accessi": "user", "Registro accessi": "log",
         "Conformità e report": "chart", "Impostazioni": "gear"}
# Numeri sulle voci: dalla barra di stato (in cache 60 s), nessuna query in più. Solo se c'è qualcosa.
BADGE = {"Segnalazioni": ("urgenti",), "Dispositivi": ("backup",), "Impostazioni": ("sources",)}


def _badges(user):
    try:
        from security.services.live_status import live_status

        items = {i["key"]: i for i in live_status(user)["items"]}
    except Exception:  # noqa: BLE001 - un conteggio rotto non toglie il menu
        return {}
    out = {}
    for voce, chiavi in BADGE.items():
        presenti = [items[k] for k in chiavi if k in items and items[k]["value"]]
        if presenti:
            tone = "critical" if any(i["tone"] == "critical" for i in presenti) else "warning"
            out[voce] = {"value": sum(i["value"] for i in presenti), "tone": tone, "title": " · ".join(f"{i['value']} {i['label']}" for i in presenti)}
    return out


def _puo_registro(request) -> bool:
    """Voci del Registro accessi solo a chi le può aprire (calcolato una volta per richiesta)."""
    if request is None:
        return False
    if not hasattr(request, "_soc_puo_registro"):
        try:
            from registro_log.permessi import puo_consultare

            request._soc_puo_registro = bool(puo_consultare(request))
        except Exception:  # noqa: BLE001 - nel dubbio la voce non compare; la pagina decide comunque da sé
            request._soc_puo_registro = False
    return request._soc_puo_registro


@register.inclusion_tag("security/_menu.html", takes_context=True)
def soc_menu(context, url_name):
    request = context.get("request")
    user = getattr(request, "user", None)
    can_configure = bool(user and can_manage_security_config(user))
    # Voce «Impostazioni»: ogni scheda tranne la Guida segue l'azione «impostazioni» della matrice.
    can_impostazioni = bool(user and can_configure_soc(request))
    puo_registro = _puo_registro(request)
    badges = _badges(user)
    if not can_impostazioni:
        # Senza configurazione la voce contiene solo la Guida: il numero delle
        # sorgenti in ritardo porterebbe a una pagina che non si apre.
        badges.pop("Impostazioni", None)
    voci, sezione, gruppo = [], None, None
    for label, entry, pagine in MENU:
        tabs = []
        for tab_label, route, names, admin_only in pagine:
            if label == "Impostazioni" and route != "help":
                if not can_impostazioni:
                    continue
            elif admin_only and not can_configure:
                continue
            if route.startswith("registro_log") and not puo_registro:
                continue  # Registro accessi: serve l'azione «Consultare il registro accessi» (R10)
            tabs.append({"label": tab_label, "url": reverse(f"security:{route}"), "active": url_name in names})
            if url_name in names and tab_label in GRUPPI:
                gruppo = {"label": tab_label, "pagine": [{"label": gl, "url": reverse(f"security:{gr}"), "active": url_name in gn}
                                                         for gl, gr, gn in GRUPPI[tab_label]]}
        if entry and entry.startswith("registro_log") and not puo_registro:
            continue
        attiva = any(t["active"] for t in tabs)
        voce = {"label": label, "icon": ICONE.get(label, "shield"), "badge": badges.get(label),
                "url": reverse(f"security:{entry}") if entry else (tabs[0]["url"] if tabs else "#"), "active": attiva, "tabs": tabs}
        if attiva:
            sezione = voce
        voci.append(voce)
    from security.services.config_hub import NOMI

    briciola = None
    if can_impostazioni and url_name != "admin_config" and url_name in NOMI and url_name in CONFIGURAZIONE:
        briciola = {"url": reverse("security:admin_config"), "nome": NOMI[url_name]}
    return {"voci": voci, "sezione": sezione, "gruppo": gruppo, "url_name": url_name, "briciola": briciola}
