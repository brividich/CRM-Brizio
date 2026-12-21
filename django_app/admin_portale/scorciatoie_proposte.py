"""Scorciatoie proposte per le voci della barra in alto (17/12/2026).

«Menu del portale» › «Proponi scorciatoie» le copia sulle voci che non ne hanno:
le voci già compilate non si toccano. La chiave è la pagina a cui porta la voce
(nome della rotta), così vale qualunque sia il codice della voce in quel database.
Etichette prese dal menu interno di ogni modulo; ognuno vede comunque solo le
scorciatoie che può aprire (``core.topbar_extra._scorciatoie_visibili``).
"""
from __future__ import annotations

from django.urls import NoReverseMatch, reverse

PROPOSTE: dict[str, list[tuple[str, str]]] = {
    # Persone
    "assenze_impostazioni": [
        ("Area HR", "assenze_hr"),
        ("Saldi ferie e permessi", "assenze_hr_saldi"),
        ("Calendario aziendale", "assenze_hr_calendario"),
        ("Contatori", "assenze_hr_contatori"),
        ("Copertura reparti", "assenze_hr_copertura"),
    ],
    "assenze_gestione": [
        ("Nuova richiesta", "assenze_richiesta"),
        ("Calendario", "assenze_calendario"),
        ("Assenze del reparto", "assenze_car_dashboard"),
        ("Certifica presenza", "assenze_certifica_presenza"),
    ],
    "procedure_refresh:campaign_list": [
        ("Le mie letture", "procedure_refresh:my_assignments"),
        ("Avanzamento", "procedure_refresh:report_user"),
        ("Impostazioni", "procedure_refresh:refresh_impostazioni"),
    ],
    "procedure_refresh:libreria": [
        ("Ricerca", "procedure_refresh:libreria_cerca"),
        ("Modifiche", "procedure_refresh:modifiche"),
        ("Documenti", "procedure_refresh:document_list"),
        ("Segnalazioni", "procedure_refresh:change_request_list"),
        ("Da rivedere", "procedure_refresh:libreria_da_rivedere"),
    ],
    "presenti:home": [
        ("Appello di evacuazione", "presenti:appello"),
        ("Andamento per reparto", "presenti:andamento"),
        ("Uscite non timbrate", "presenti:uscite"),
    ],
    "reception:annuncia": [
        ("Oggi", "reception:cruscotto"),
        ("Inviti", "reception:preregistrazioni"),
        ("Richieste", "reception:richieste"),
        ("Storico", "reception:storico"),
    ],
    # Sicurezza e ambiente
    "diario_preposto:lista": [
        ("Nuova segnalazione", "diario_preposto:nuovo"),
        ("Ispezioni periodiche", "diario_preposto:ispezioni"),
    ],
    "rilevazione_incidenti:lista": [
        ("Nuova rilevazione", "rilevazione_incidenti:nuovo"),
        ("Statistiche", "rilevazione_incidenti:statistiche"),
        ("Heatmap", "rilevazione_incidenti:heatmap"),
    ],
    "dpi:dashboard": [
        ("Il mio storico", "dpi:storico"),
        ("Gestione richieste", "dpi:gestione_list"),
        ("Banco consegne", "dpi:banco"),
        ("Magazzino", "dpi:magazzino"),
        ("Report", "dpi:report_persone"),
    ],
    "schede_sicurezza:prodotto_list": [
        ("SDS da leggere", "schede_sicurezza:sds_da_leggere"),
        ("Nuovo prodotto", "schede_sicurezza:prodotto_nuovo"),
        ("Report compliance", "schede_sicurezza:report_compliance"),
    ],
    "rentri_menu": [
        ("C - Carico", "rentri_carico"),
        ("M - Scarico effettivo", "rentri_scarico_effettivo"),
        ("Elenco registrazioni", "rentri_elenco"),
        ("Scadenzario", "rentri_scadenzario"),
        ("Giacenze", "rentri_giacenze"),
    ],
    # Qualità
    "anomalie_menu": [
        ("Apertura segnalazione", "apertura_segnalazione"),
        ("Gestione anomalie", "gestione_anomalie_page"),
        ("Non conformità", "anomalie_nc_lista"),
        ("Statistiche", "anomalie_statistiche_page"),
    ],
    "gestione_specifiche:lista": [
        ("Nuova specifica", "gestione_specifiche:nuova"),
        ("Ricerca", "gestione_specifiche:ricerca"),
        ("KPI", "gestione_specifiche:kpi"),
    ],
    "registro_ofi:home": [
        ("Registro MOD.174", "registro_ofi:lista"),
        ("Le mie voci", "registro_ofi:mie"),
        ("Nuovo inserimento", "registro_ofi:nuovo"),
    ],
    "sistema_gestione:index": [
        ("Audit interni", "sistema_gestione:audit_index"),
        ("Certificazioni", "sistema_gestione:esterni_elenco"),
        ("Riesame", "sistema_gestione:riesame_elenco"),
        ("Calendario", "sistema_gestione:audit_calendario"),
        ("I miei rilievi", "sistema_gestione:audit_miei_rilievi"),
    ],
    "produzione:elenco": [
        ("P/N", "produzione:pn_elenco"),
        ("Quote CMM", "produzione:quote_cruscotto"),
    ],
    "glossario_tecnico:index": [
        ("Nuovo termine", "glossario_tecnico:termine_nuovo"),
        ("Da rivedere", "glossario_tecnico:revisione"),
    ],
    "report_conformita:index": [
        ("Riesame", "report_conformita:riesame"),
    ],
    # IT
    "security:dashboard": [
        ("Tutto ciò che è aperto", "security:my_work"),
        ("Segnalazioni", "security:segnalazioni"),
        ("Alert", "security:alerts_list"),
        ("Ticket", "security:tickets_list"),
        ("Dispositivi", "security:pc_copertura"),
        ("Analisi del periodo", "security:analisi_periodo"),
    ],
    "contatori:dashboard": [
        ("Stampanti MFC", "contatori:macchine"),
        ("Letture", "contatori:letture_registro"),
        ("Consumabili", "contatori:consumabili"),
        ("Riconciliazione", "contatori:riconciliazione"),
        ("Fatture", "contatori:fatture"),
    ],
    "tickets:dashboard": [
        ("Ticket", "tickets:elenco"),
        ("Nuovo ticket", "tickets:nuovo"),
        ("Gestione ticket", "tickets:gestione_list"),
    ],
    # Produzione
    "assets:asset_dashboard": [
        ("Inventario completo", "assets:asset_list"),
        ("Da fare", "assets:maintenance_da_fare"),
        ("Interventi", "assets:wo_list"),
        ("Scadenzario", "assets:maintenance_scadenze"),
        ("Officina", "assets:work_machine_dashboard"),
        ("Segnala guasto", "assets:asset_quick_report"),
    ],
    "attrezzature:list": [
        ("Nuova", "attrezzature:create"),
        ("Task operativi", "attrezzature:task_list"),
    ],
    "tasks:list": [
        ("Le mie attività", "tasks:mie_azioni"),
        ("Le mie commesse", "tasks:cruscotto_commesse"),
        ("Kickoff", "tasks:project_list"),
        ("Programmi e FAI", "tasks:programmi_registro"),
    ],
    "gestione_carichi_macchina:excel": [
        ("Gantt", "gestione_carichi_macchina:gantt"),
        ("Registro", "gestione_carichi_macchina:registro"),
    ],
    "checklist_operativa:gestione": [
        ("Storico", "checklist_operativa:riepilogo"),
        ("Configurazione", "checklist_operativa:configurazione"),
    ],
    "notizie_lista": [
        ("Dashboard notizie", "notizie_dashboard"),
        ("Report letture", "notizie_report"),
    ],
}


def proposta_per(view_name: str) -> list[dict]:
    """Scorciatoie proposte per la pagina ``view_name``: solo rotte che esistono."""
    voci = []
    for label, route in PROPOSTE.get(view_name or "", ()):
        try:
            reverse(route)
        except NoReverseMatch:
            continue
        voci.append({"label": label, "route_name": route})
    return voci
