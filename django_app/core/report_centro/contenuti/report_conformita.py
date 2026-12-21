from core.report_centro.catalogo import LAYOUT_CORE_PDF, voce

MODULO = "report_conformita"
ETICHETTA = "Report conformità ISO"

VOCI = [
    voce("report", "Report di conformità",
         "Report per norma e area con evidenze e correzioni, in PDF ed Excel.",
         ("html", "pdf", "xlsx"), route="report_conformita:report", pagina="report_conformita:index",
         layout=LAYOUT_CORE_PDF, norma="ISO 9001 / EN 9100 / ISO 45001 / ISO 27001 / PdR 125"),
    # Pianificazioni consigliate: «Ultimi 7 giorni» ogni lunedì alle 08:00, «Mese precedente»
    # il giorno 1 alle 08:00; destinatari scelti nella scheda «Pianificati» (riceve solo chi
    # ha il permesso del report, cioè gli amministratori del portale).
    voce("backup_integrita", "Backup e integrità",
         "Copie del portale, prove di ripristino con RTO, integrità e manutenzione del database, anomalie del periodo.",
         ("pdf", "xlsx"), route="report_conformita:backup_integrita", pagina="monitoring_admin:backup_status",
         layout=LAYOUT_CORE_PDF, norma="ISO 27001 A.8.13 / A.8.14 / A.5.30",
         pianificabile=(
             ("settimana", "Ultimi 7 giorni (PDF, invio settimanale)", "report_conformita:backup_integrita",
              {"periodo": "settimana", "formato": "pdf"}),
             ("mese", "Mese precedente (PDF, invio mensile)", "report_conformita:backup_integrita",
              {"periodo": "mese", "formato": "pdf"}),
         )),
]
