"""«Attestati da cartella»: permessi delle rotte nuove e voce di menu (Competenze › Formazione).

Le rotte prendono il permesso della Dashboard formazione (vedere); leggere, correggere e caricare
richiedono comunque il permesso di modifica della formazione, controllato dalla vista.
La voce entra nel gruppo «Formazione» subito dopo «Copertura / gap». Idempotente.
"""
from django.db import migrations

NOTA = "[ATTESTATI_CARTELLA_0278] copiato dalla Dashboard formazione"
SORELLA = "anagrafica:formazione_dashboard"
ROTTE = (
    "anagrafica:formazione_attestati_cartella",
    "anagrafica:formazione_attestati_cartella_lotto",
    "anagrafica:formazione_attestati_cartella_stato",
    "anagrafica:formazione_attestati_cartella_file",
)
URL = "anagrafica:formazione_attestati_cartella"
VISTE = ",".join(ROTTE[:3])
ETICHETTA = "Attestati da cartella"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is not None:
        for rotta in ROTTE:
            if not Binding.objects.filter(route_name=rotta).exists():
                Binding.objects.create(route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
                                       permission_id=modello.permission_id, source_app="anagrafica",
                                       priority=modello.priority, is_active=True, note=NOTA)

    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if Link.objects.filter(url_value=URL).exists():
        return
    accanto = (Link.objects.filter(url_value="anagrafica:formazione_copertura").order_by("-is_active", "id").first()
               or Link.objects.filter(url_value="anagrafica:formazione_sessioni_list").order_by("-is_active", "id").first())
    if accanto is None:
        return  # database senza menu (nuova installazione vuota)
    Link.objects.create(
        url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
        categoria=accanto.categoria, ordine=(accanto.ordine or 0) + 1, active_view_names=VISTE,
        is_active=True, is_sistema=False,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=ROTTE, note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_permissiondefinition_rolepermissiongrant_and_more"),
        ("anagrafica", "0277_attestati_cartella"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
