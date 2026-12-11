"""Scheda professionale: permesso delle rotte copiato dalle sessioni formative e voce di menu.

Le pagine si aprono a chi apre le sessioni formative; quali persone si vedono lo decide il server
(``services/scheda_professionale.visibili``). Voce «Schede professionali» dopo «Sessioni formative»
in Organizzazione, gruppo «Richieste». Idempotente.
"""
from django.db import migrations

NOTA = "[SCHEDA_PROF_0304] copiato da anagrafica:sessioni"
ROTTE = (
    "anagrafica:schede_professionali", "anagrafica:scheda_professionale",
    "anagrafica:scheda_professionale_pannello", "anagrafica:scheda_professionale_pannello2",
)
URL = "anagrafica:schede_professionali"
ETICHETTA = "Schede professionali"


def binding(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = None
    for candidata in ("anagrafica:sessioni", "anagrafica:mio_team", "anagrafica:mia_scheda"):
        modello = Binding.objects.filter(route_name=candidata, is_active=True).order_by("-priority", "pk").first()
        if modello is not None:
            break
    if modello is None:
        return
    for rotta in ROTTE:
        if Binding.objects.filter(route_name=rotta).exists():
            continue
        Binding.objects.create(
            route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
            permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
            is_active=True, note=NOTA,
        )


def voce_menu(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if Link.objects.filter(url_value=URL).exists():
        return
    accanto = (Link.objects.filter(url_value="anagrafica:sessioni").exclude(active_view_names="")
               .order_by("-is_active", "id").first()
               or Link.objects.filter(url_value="anagrafica:richieste").order_by("-is_active", "id").first())
    if accanto is None:
        return
    Link.objects.create(
        url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
        categoria=accanto.categoria, ordine=accanto.ordine + 1,
        active_view_names="anagrafica:schede_professionali,anagrafica:scheda_professionale",
        is_active=True, is_sistema=False,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=ROTTE, note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0303_sessioni_corso_acl"),
    ]

    operations = [
        migrations.RunPython(binding, indietro),
        migrations.RunPython(voce_menu, migrations.RunPython.noop),
    ]
