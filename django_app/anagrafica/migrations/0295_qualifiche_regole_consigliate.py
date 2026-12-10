"""«Regole «Serve a» consigliate» (n.53, 10/12/2026): permesso della rotta nuova.

Prende il permesso della rotta «Serve a» della qualifica o, se manca, del quadro qualifiche
(stessa regola della 0291). Nessun dato cambia: le regole le applica l'utente dalla pagina.
"""
from django.db import migrations

NOTA = "[QUALIFICHE_REGOLE_0295] copiato dalla rotta sorella"
SORELLE = ("anagrafica:tipo_qualifica_serve_a", "anagrafica:qualifiche_quadro")
URL = "anagrafica:qualifiche_regole_consigliate"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if Binding.objects.filter(route_name=URL).exists():
        return
    for sorella in SORELLE:
        modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
        if modello is not None:
            Binding.objects.create(route_name=URL, path_pattern="", match_strategy=modello.match_strategy,
                                   permission_id=modello.permission_id, source_app="anagrafica",
                                   priority=modello.priority, is_active=True, note=NOTA)
            return


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=URL, note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_permissiondefinition_rolepermissiongrant_and_more"),
        ("anagrafica", "0294_attestati_cartella_solo_nuovi"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
