"""Anzianità di servizio: permesso della rotta copiato da «Ferie e permessi» e voce di menu.

La pagina (Amministrazione › Anzianità di servizio) si apre a chi apre «Ferie e
permessi» (nella view vale comunque il permesso HR). Voce subito dopo «Ferie e
permessi», nello stesso pilastro e gruppo. Idempotente.
"""
from django.db import migrations

NOTA = "[ANZIANITA_0319] copiato da anagrafica:ratei_list"
ROTTA = "anagrafica:anzianita_servizio"
ETICHETTA = "Anzianità di servizio"
SORELLE = ("anagrafica:ratei_list", "anagrafica:retribuzioni_globale")


def binding(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if Binding.objects.filter(route_name=ROTTA).exists():
        return
    for sorella in SORELLE:
        modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
        if modello is None:
            continue
        Binding.objects.create(
            route_name=ROTTA, path_pattern="", match_strategy=modello.match_strategy,
            permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
            is_active=True, note=NOTA,
        )
        return


def voce_menu(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if Link.objects.filter(url_value=ROTTA).exists():
        return
    accanto = None
    for sorella in SORELLE:
        accanto = Link.objects.filter(url_value=sorella).order_by("-is_active", "id").first()
        if accanto is not None:
            break
    if accanto is None:
        return
    Link.objects.create(
        url_value=ROTTA, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
        categoria=accanto.categoria, ordine=accanto.ordine + 1, active_view_names=ROTTA,
        is_active=True, is_sistema=False,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=ROTTA, note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=ROTTA, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0318_menu_riallineamento"),
        ("core", "0090_dispositivi_accesso"),
    ]

    operations = [
        migrations.RunPython(binding, indietro),
        migrations.RunPython(voce_menu, migrations.RunPython.noop),
    ]
