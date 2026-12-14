"""Collaboratori esterni: permesso della rotta copiato da «Ex dipendenti» e voce di menu.

La pagina elenca le persone senza matricola (CEO, RSPP esterno, consulenti), tolte
dall'elenco «Dipendenti». Si apre a chi apre gli ex dipendenti (o, in mancanza,
l'elenco dipendenti). Voce «Collaboratori esterni» subito dopo «Ex dipendenti»,
nello stesso gruppo. Idempotente.
"""
from django.db import migrations

NOTA = "[ESTERNI_0313] copiato da anagrafica:ex_dipendenti_list"
ROTTA = "anagrafica:collaboratori_esterni_list"
ETICHETTA = "Collaboratori esterni"


def binding(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if Binding.objects.filter(route_name=ROTTA).exists():
        return
    modello = None
    for candidata in ("anagrafica:ex_dipendenti_list", "anagrafica:dipendenti_list"):
        modello = Binding.objects.filter(route_name=candidata, is_active=True).order_by("-priority", "pk").first()
        if modello is not None:
            break
    if modello is None:
        return
    Binding.objects.create(
        route_name=ROTTA, path_pattern="", match_strategy=modello.match_strategy,
        permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
        is_active=True, note=NOTA,
    )


def voce_menu(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if Link.objects.filter(url_value=ROTTA).exists():
        return
    accanto = (Link.objects.filter(url_value="anagrafica:ex_dipendenti_list").order_by("-is_active", "id").first()
               or Link.objects.filter(url_value="anagrafica:dipendenti_list").order_by("-is_active", "id").first())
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
        ("anagrafica", "0312_qualifica_non_rinnovare"),
    ]

    operations = [
        migrations.RunPython(binding, indietro),
        migrations.RunPython(voce_menu, migrations.RunPython.noop),
    ]
