"""Menu laterale: via le funzioni mai usate e i doppioni.

1. Ricambi, Componenti, Contratti assistenza e Gruppi asset si nascondono: le tabelle sono vuote.
   Le pagine restano (Configurazione › Imposta) e la voce si riaccende da Impostazioni › Sidebar.
2. Dove «Reimposta» aveva ricreato il menu vecchio (codice ``manutenzione_hub``: Scadenze tre
   volte, senza Calendario e Verifiche periodiche) Manutenzione e Configurazione tornano uguali
   alla barra di sezione. Le voci aggiunte a mano e quelle delle categorie non si toccano.
"""
from django.db import migrations

INUTILIZZATE = (
    "django:assets:spare_part_list",
    "django:assets:asset_component_list",
    "django:assets:assistance_contract_list",
    "django:assets:asset_group_list",
)
# (codice, codice nel menu vecchio, etichetta, pagina)
MANUTENZIONE = (
    ("maintenance_quadro", "", "Panoramica", "maintenance_responsabile"),
    ("maintenance_da_fare", "", "Da fare", "maintenance_da_fare"),
    ("calendario_main", "", "Calendario", "calendario_asset"),
    ("maintenance_scadenzario", "", "Scadenzario", "maintenance_scadenze"),
    ("maintenance_amministrative", "asset_deadlines", "Scadenze amministrative", "asset_administrative_deadline_list"),
    ("maintenance_verifiche", "", "Verifiche periodiche", "periodic_check_list"),
    ("maintenance_officina", "work_machines_dashboard", "Officina", "work_machine_dashboard"),
    ("maintenance_storico", "", "Storico", "maintenance_history"),
    ("maintenance_segnala", "", "Segnala guasto", "asset_quick_report"),
)
CONFIGURAZIONE = (
    ("maintenance_imposta", "", "Imposta", "maintenance_setup"),
    ("maintenance_piani", "", "Piani", "maintenance_plan_list"),
    ("maintenance_copertura", "", "Copertura", "maintenance_coverage"),
    ("maintenance_fornitori", "", "Fornitori", "maintenance_suppliers"),
    ("mtconnect_collegamenti", "", "Macchine collegate", "mtconnect_collegamenti"),
)
DOPPIE = (
    "maintenance_schedule", "compliance_reports", "maintenance_interventi", "maintenance_impostazioni",
    "maintenance_templates", "periodic_verifications", "lifecycle_tracking",
)


def avanti(apps, schema_editor):
    Button = apps.get_model("assets", "AssetSidebarButton")
    Button.objects.filter(target_url__in=INUTILIZZATE).update(is_visible=False)

    def trova(code, vecchio):
        voce = Button.objects.filter(code=code).first()
        if voce is None and vecchio:
            voce = Button.objects.filter(code=vecchio).first()
        return voce or Button(code=code)

    def scrivi(code, vecchio, label, route, ordine, *, parent=None, section="OPERATIONS"):
        voce = trova(code, vecchio)
        voce.code, voce.label, voce.target_url = code, label, f"django:assets:{route}"
        voce.section, voce.parent, voce.is_subitem = section, parent, parent is not None
        voce.active_match, voce.sort_order, voce.is_visible = "", ordine, True
        voce.save()
        return voce

    if not Button.objects.filter(code="manutenzione_hub").exists():
        return
    rami = (
        ("maintenance_hub", "manutenzione_hub", "Manutenzione", "maintenance_responsabile", 10, MANUTENZIONE),
        ("maintenance_configurazione", "manutenzione_config", "Configurazione", "maintenance_setup", 20, CONFIGURAZIONE),
    )
    for code, vecchio, label, route, ordine, figli in rami:
        ramo = scrivi(code, vecchio, label, route, ordine)
        for n, (c, v, etichetta, pagina) in enumerate(figli, start=1):
            scrivi(c, v, etichetta, pagina, n * 10, parent=ramo)
    scrivi("mappa_officina", "plant_layout_map", "Mappa officina", "plant_layout_map", 30)
    scrivi("licenze", "software_licenses", "Licenze software", "software_license_list", 10, section="IT")
    Button.objects.filter(code__in=DOPPIE).update(is_visible=False)
    # Era il genitore di Dashboard e Mappa: resta l'elenco delle macchine, con un nome che lo dice.
    Button.objects.filter(code="work_machines", label="Officina").update(label="Elenco macchine")


def indietro(apps, schema_editor):
    apps.get_model("assets", "AssetSidebarButton").objects.filter(target_url__in=INUTILIZZATE).update(is_visible=True)


class Migration(migrations.Migration):
    dependencies = [("assets", "0195_planimetria_unica")]
    operations = [migrations.RunPython(avanti, indietro)]
