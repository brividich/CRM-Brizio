"""Refresh procedure separato da CN-SGI nella topbar.

- Voce nuova «Refresh procedure» (Le mie letture) accanto a «CN-SGI», nella stessa categoria.
- La voce di gestione «Campagne presa visione» (Persone) porta ai refresh, non più alle
  Impostazioni di CN-SGI; l'etichetta cambia solo se è ancora quella di serie.

Regole NavigationItem: get_or_create per le voci nuove, update solo dei campi di codice
(route_name) e dell'etichetta se non personalizzata.
"""
from django.db import migrations

CODICE = "qualita-refresh-procedure"
GESTIONE = "persone-campagne-presa-visione"


def avanti(apps, schema_editor):
    NavigationItem = apps.get_model("core", "NavigationItem")
    cn = NavigationItem.objects.filter(section="topbar", code="procedure_refresh").first()
    NavigationItem.objects.get_or_create(
        code=CODICE,
        defaults={
            "section": "topbar",
            "label": "Refresh procedure",
            "route_name": "procedure_refresh:my_assignments",
            "icon": "file-check",
            "order": cn.order if cn else 60,
            "group": cn.group if cn else "",
            "category": cn.category if cn else None,
            "description": "Le procedure da rileggere e i refresh organizzati",
            "is_visible": True,
            "is_enabled": True,
        },
    )
    NavigationItem.objects.filter(code=GESTIONE).update(route_name="procedure_refresh:campaign_list")
    NavigationItem.objects.filter(code=GESTIONE, label="Campagne presa visione").update(label="Refresh procedure")


def indietro(apps, schema_editor):
    NavigationItem = apps.get_model("core", "NavigationItem")
    NavigationItem.objects.filter(code=CODICE).delete()
    NavigationItem.objects.filter(code=GESTIONE).update(route_name="procedure_refresh:admin_dashboard")
    NavigationItem.objects.filter(code=GESTIONE, label="Refresh procedure").update(label="Campagne presa visione")


class Migration(migrations.Migration):
    dependencies = [
        ("procedure_refresh", "0016_sgiscaffale_icona_sgiscaffale_logo"),
        ("core", "0118_indici_copertura"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
