"""«Qualifiche e abilitazioni» (n.53, 10/12/2026): permesso della rotta e voce di menu.

- La rotta nuova prende il permesso della rotta sorella «Abilitazioni per reparto»
  (stessa regola della 0275); senza sorella resta al default del portale.
- La voce entra nel gruppo «Qualifiche e certificati» accanto a «Per reparto». Idempotente.
"""
from django.db import migrations

NOTA = "[QUALIFICHE_QUADRO_0291] copiato dalla rotta sorella"
SORELLA = "anagrafica:abilitazioni_persone"
URL = "anagrafica:qualifiche_quadro"
ETICHETTA = "Qualifiche e abilitazioni"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is not None and not Binding.objects.filter(route_name=URL).exists():
        Binding.objects.create(route_name=URL, path_pattern="", match_strategy=modello.match_strategy,
                               permission_id=modello.permission_id, source_app="anagrafica",
                               priority=modello.priority, is_active=True, note=NOTA)

    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if not Link.objects.filter(url_value=URL).exists():
        accanto = Link.objects.filter(url_value=SORELLA).order_by("-is_active", "id").first()
        if accanto is not None:
            Link.objects.create(
                url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
                categoria=accanto.categoria, ordine=accanto.ordine or 0, active_view_names=URL,
                is_active=True, is_sistema=False,
            )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=URL, note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_permissiondefinition_rolepermissiongrant_and_more"),
        ("anagrafica", "0290_formazione_prima_assunzione_ok"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
