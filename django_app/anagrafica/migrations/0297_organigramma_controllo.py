"""«Controllo organigramma» (n.56, 10/12/2026): permesso della rotta e voce di menu.

Permesso copiato da «Capo di ogni persona» (o, se manca, dall'organigramma); voce di menu
accanto a «Organigramma». Idempotente. La pagina è solo lettura, per gli amministratori.
"""
from django.db import migrations

NOTA = "[ORGANIGRAMMA_CONTROLLO_0297] copiato dalla rotta sorella"
SORELLE = ("anagrafica:coerenza_capi", "anagrafica:organigramma")
URL = "anagrafica:organigramma_controllo"
ETICHETTA = "Controllo organigramma"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Binding.objects.filter(route_name=URL).exists():
        for sorella in SORELLE:
            modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
            if modello is not None:
                Binding.objects.create(route_name=URL, path_pattern="", match_strategy=modello.match_strategy,
                                       permission_id=modello.permission_id, source_app="anagrafica",
                                       priority=modello.priority, is_active=True, note=NOTA)
                break

    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if not Link.objects.filter(url_value=URL).exists():
        accanto = Link.objects.filter(url_value="anagrafica:organigramma").order_by("-is_active", "id").first()
        if accanto is not None:
            Link.objects.create(
                url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
                categoria=accanto.categoria, ordine=(accanto.ordine or 0) + 1, active_view_names=URL,
                is_active=True, is_sistema=False,
            )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=URL, note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_permissiondefinition_rolepermissiongrant_and_more"),
        ("anagrafica", "0296_organigramma_foto"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
