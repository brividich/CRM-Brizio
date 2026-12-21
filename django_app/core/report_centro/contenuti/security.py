from core.report_centro.catalogo import LAYOUT_CORE_PDF, voce

MODULO = "security"
ETICHETTA = "SOC sicurezza informatica"

VOCI = [
    voce("report", "Report periodico SOC",
         "Report di periodo su eventi, vulnerabilità e casi.",
         ("html", "pdf"), route="security:report_pdf", pagina="security:analisi_periodo", layout=LAYOUT_CORE_PDF),
    voce("incidenti", "Registro incidenti",
         "Registro degli incidenti di sicurezza e scheda del singolo incidente.",
         "pdf", route=("security:incidents_register_pdf", "security:incident_pdf"), pagina="security:incidents",
         layout=LAYOUT_CORE_PDF, norma="NIS2 / GDPR art. 33",
         pianificabile=(("registro", "Registro completo", "security:incidents_register_pdf", {}),)),
    voce("rete", "Rete e VPN: in rete adesso, macchine, VLAN, spostamenti, indirizzi IP, accessi VPN",
         "Chi è collegato agli switch, cosa è cambiato oggi, macchine e IoT, VLAN e fuori posto, registro degli "
         "spostamenti (2 anni), indirizzi IP e accessi VPN: numeri, grafici e tabelle generati adesso (PDF A4 con "
         "intestazione ripetuta e righe mai spezzate, Excel su più fogli).",
         ("html", "pdf", "xlsx"), route=("security:rete_adesso", "security:rete_macchine", "security:rete_vlan",
                                         "security:rete_spostamenti", "security:rete_indirizzi", "security:vpn_history"),
         pagina="security:rete_adesso", dati_personali=True, layout=LAYOUT_CORE_PDF,
         pianificabile=(
             ("adesso_pdf", "In rete adesso (PDF)", "security:rete_adesso", {"export": "pdf"}),
             ("adesso_xlsx", "In rete adesso (Excel)", "security:rete_adesso", {"export": "xlsx"}),
             ("macchine_xlsx", "Macchine e IoT (Excel)", "security:rete_macchine", {"export": "xlsx"}),
             ("macchine_guardare", "Macchine da guardare (PDF)", "security:rete_macchine", {"export": "pdf", "f": "da_guardare"}),
             ("vlan_pdf", "VLAN e fuori posto (PDF)", "security:rete_vlan", {"export": "pdf"}),
             ("spostamenti_xlsx", "Spostamenti degli ultimi 30 giorni (Excel)", "security:rete_spostamenti", {"export": "xlsx"}),
             ("vpn_pdf", "Accessi VPN (PDF)", "security:vpn_history", {"export": "pdf"}),
         )),
]
