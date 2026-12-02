"""Un solo ingresso «Configurazione» nel menu SOC, con le sezioni come schede.

Prima Config, Impostazioni, Autoconfig e Caselle mail erano quattro voci di menu separate per
la stessa cosa. Ora il menu ha una voce e ogni pagina di configurazione mostra la stessa barra
di schede. La barra è solo navigazione: i permessi restano controllati dalle view.
"""
from django import template
from django.urls import reverse

from security.services.configuration import can_configure_soc, can_manage_security_config

register = template.Library()

# (rotta, etichetta, prefissi/rotte che accendono la scheda, solo per chi configura)
CONFIG_TABS = [
    ("admin_config", "Panoramica", ("admin_config", "admin_config_general", "admin_config_backups", "admin_config_ticketing",
                                    "admin_config_suppressions", "admin_diagnostics", "admin_docs", "admin_addons", "admin_addon_detail"), True),
    ("soc_settings", "Avvisi e automatismi", ("soc_settings",), False),
    ("admin_mailbox_sources_list", "Caselle mail", ("admin_mailbox_sources_list", "admin_mailbox_source_detail"), True),
    ("admin_config_sources", "Sorgenti e parser", ("admin_config_sources", "admin_config_parsers"), True),
    ("admin_config_alert_rules", "Regole alert", ("admin_config_alert_rules",), True),
    ("admin_config_notifications", "Notifiche", ("admin_config_notifications",), True),
    ("automation", "Automatismi di rientro", ("automation",), True),
    ("inventory", "Inventario software", ("inventory", "inventory_map", "software_mapping"), True),
    ("admin_autoconfig", "Autoconfigurazione", ("admin_autoconfig",), True),
    ("admin_config_audit", "Audit", ("admin_config_audit",), True),
]
CONFIG_ROUTES = {name for _route, _label, names, _admin in CONFIG_TABS for name in names}


def is_config_page(url_name):
    return (url_name or "") in CONFIG_ROUTES


@register.simple_tag
def soc_is_config_page(url_name):
    return is_config_page(url_name)


@register.simple_tag(takes_context=True)
def soc_config_home_url(context):
    """La voce di menu porta alla panoramica; chi non configura vede solo le impostazioni (in lettura)."""
    request = context.get("request")
    user = getattr(request, "user", None)
    return reverse("security:admin_config" if user and can_configure_soc(request) else "security:soc_settings")


@register.inclusion_tag("security/admin_config/_tabs.html", takes_context=True)
def soc_config_tabs(context, url_name):
    request = context.get("request")
    user = getattr(request, "user", None)
    # Sono tutte pagine di impostazioni: le apre l'azione «impostazioni» della matrice.
    can_configure = bool(user and can_configure_soc(request))
    tabs = [
        {"url": reverse(f"security:{route}"), "label": label, "active": url_name in names}
        for route, label, names, _admin_only in CONFIG_TABS
        if can_configure
    ]
    return {"tabs": tabs, "show": is_config_page(url_name) and len(tabs) > 1}


# --- Menu del SOC: 7 voci, le pagine di ogni voce come seconda riga -------------------------
# (etichetta, rotta di ingresso, [(etichetta scheda, rotta, rotte che la accendono, solo per chi configura)])
MENU = [
    ("Da fare", "dashboard", [
        ("Panoramica", "dashboard", ("dashboard", "security_dashboard"), False),
        ("Tutto ciò che è aperto", "my_work", ("my_work",), False),
    ]),
    ("Segnalazioni", "segnalazioni", [
        ("Tutte", "segnalazioni", ("segnalazioni",), False),
        ("Alert", "alerts_list", ("alerts_list", "alert_detail"), False),
        ("Proposte AI", "alert_proposte", ("alert_proposte",), False),
        ("Ticket", "tickets_list", ("tickets_list", "case_detail", "case_create"), False),
        ("Incidenti", "incidents", ("incidents", "incident_create", "incident_detail", "incident_edit"), False),
        ("Eventi", "events", ("events", "event_detail"), False),
    ]),
    ("Dispositivi", "pc_copertura", [
        ("Elenco", "pc_copertura", ("pc_copertura", "pc_detail", "assets"), False),
        ("Backup", "backup", ("backup", "backup_device", "backup_log", "backup_ripristini"), False),
        # Pagine accorpate: la voce si accende su tutte, le pagine del gruppo stanno in una terza riga (GRUPPI).
        ("Patch", "watchguard_pc", ("watchguard_pc", "watchguard_patch_installate", "watchguard_task", "watchguard_patch_tempi"), False),
        ("Software", "software_soc", ("software_soc",), False),
        ("Rete (IP)", "rete_indirizzi", ("rete_indirizzi",), False),
        ("Vulnerabilità", "vulnerabilities", ("vulnerabilities", "cve_detail", "cve_correzioni", "accettazioni_rischio",
                                              "dipendenze_portale"), False),
        ("Accessi VPN", "vpn_history", ("vpn_history",), False),
    ]),
    ("Persone", "persone_utenti", [
        ("Utenti", "persone_utenti", ("persone_utenti", "persona_utente"), False),
        ("Gruppi mail", "persone_gruppi", ("persone_gruppi", "persona_gruppo"), False),
        ("Modifiche ai gruppi", "persone_modifiche", ("persone_modifiche",), False),
        ("Account AD", "registro_log_account", ("registro_log_account",), False),
    ]),
    # PROGETTO §5: quattro schede. Conformità ha le sue pagine in terza riga (GRUPPI); Consulta comprende la
    # giornata di una persona o di un PC e le indagini (pulsante solo per chi configura).
    ("Registro accessi", "registro_log", [
        ("Panoramica", "registro_log", ("registro_log",), False),
        ("Consulta", "registro_log_eventi", ("registro_log_eventi", "registro_log_evento", "registro_log_silenzi",
                                             "registro_log_persona", "registro_log_indagini", "registro_log_indagine"), False),
        ("Report", "registro_log_report", ("registro_log_report",), False),
        ("Conformità", "registro_log_conformita", ("registro_log_conformita", "registro_log_ads", "registro_log_archivio",
                                                   "registro_log_verifica", "registro_log_conservazione"), False),
    ]),
    ("Report", "report", [
        ("Report", "report", ("report",), False),
        ("Storico", "history", ("history",), False),
        ("KPI", "kpis", ("kpis", "kpi_detail"), False),
        ("Conformità ISO 27001", "iso27001", ("iso27001",), False),
    ]),
    # Cinque schede: le altre pagine di configurazione si aprono dalla Panoramica (per compito) e
    # mostrano il percorso «Configurazione › …» (prima erano 15 schede su due righe).
    ("Impostazioni", None, [
        ("Panoramica", "admin_config", tuple(sorted((CONFIG_ROUTES - {"soc_settings"}) | {"pipeline"})), True),
        ("Battito del SOC", "battito", ("battito",), False),
        ("Avvisi e automatismi", "soc_settings", ("soc_settings",), False),
        ("Letture automatiche", "letture", ("letture",), False),
        ("Carica report", "inbox", ("inbox",), False),
        ("Soppressioni", "suppressions", ("suppressions",), False),
        # Strumenti tecnici del Registro accessi (terza riga in GRUPPI).
        ("Raccolta del registro", "registro_log_fonti", ("registro_log_fonti", "registro_log_postazioni", "registro_log_infra",
                                                         "registro_log_attivita", "registro_log_manutenzione"), False),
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
    "Patch": [
        ("Da installare e protezione", "watchguard_pc", ("watchguard_pc",)),
        ("Installate", "watchguard_patch_installate", ("watchguard_patch_installate",)),
        ("Installazioni da console", "watchguard_task", ("watchguard_task",)),
        ("Tempi", "watchguard_patch_tempi", ("watchguard_patch_tempi",)),
    ],
    "Vulnerabilità": [
        ("CVE sui PC", "vulnerabilities", ("vulnerabilities", "cve_detail")),
        ("Correzioni", "cve_correzioni", ("cve_correzioni",)),
        ("Rischi accettati", "accettazioni_rischio", ("accettazioni_rischio",)),
        ("Librerie del portale", "dipendenze_portale", ("dipendenze_portale",)),
    ],
}

ICONE = {"Da fare": "todo", "Segnalazioni": "bell", "Dispositivi": "monitor", "Persone": "user", "Registro accessi": "log", "Report": "chart",
         "Impostazioni": "gear"}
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
    if can_impostazioni and url_name != "admin_config" and url_name in NOMI and url_name not in ("soc_settings", "letture", "suppressions"):
        briciola = {"url": reverse("security:admin_config"), "nome": NOMI[url_name]}
    return {"voci": voci, "sezione": sezione, "gruppo": gruppo, "url_name": url_name, "briciola": briciola}
