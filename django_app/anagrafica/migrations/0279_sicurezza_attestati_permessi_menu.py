"""«Attestati sicurezza»: permessi delle rotte nuove e voce di menu (Salute e sicurezza › Conformità).

Le rotte prendono il permesso del cruscotto sicurezza (stessa regola di vista della formazione).
La voce entra nel gruppo di «Conformità mansione», subito dopo. Idempotente.
"""
from django.db import migrations

NOTA = "[SICUREZZA_ATTESTATI_0279] copiato dal cruscotto sicurezza"
SORELLA = "anagrafica:sicurezza_hub"
ROTTE = (
    "anagrafica:sicurezza_attestati",
    "anagrafica:sicurezza_attestati_zip",
    "anagrafica:formazione_attestato_file",
)
URL = "anagrafica:sicurezza_attestati"
ETICHETTA = "Attestati sicurezza"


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
    accanto = (Link.objects.filter(url_value="anagrafica:conformita_report").order_by("-is_active", "id").first()
               or Link.objects.filter(url_value="anagrafica:sicurezza_hub").order_by("-is_active", "id").first())
    if accanto is None:
        return  # database senza menu (nuova installazione vuota)
    Link.objects.create(
        url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
        categoria=accanto.categoria, ordine=(accanto.ordine or 0) + 1,
        active_view_names="anagrafica:sicurezza_attestati", is_active=True, is_sistema=False,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=ROTTE, note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_permissiondefinition_rolepermissiongrant_and_more"),
        ("anagrafica", "0278_attestati_cartella_permessi_menu"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
