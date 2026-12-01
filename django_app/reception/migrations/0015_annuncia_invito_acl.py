from django.db import migrations

ROTTA = "reception:annuncia_invito"
NOTA = "[RECEPTION_0015] annulla o sposta una visita da «Le tue visite»"


def binding(apps, schema_editor):
    """Stesso permesso della pagina personale; che l'invito sia tuo lo controlla la view."""
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Binding.objects.filter(route_name=ROTTA).exists():
        Binding.objects.create(route_name=ROTTA, path_pattern="", match_strategy="exact",
                               permission_id="reception.annuncia.view", source_app="reception", priority=80,
                               is_active=True, note=NOTA)


def togli(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("reception", "0014_preregistrazione_gruppo"),
    ]

    operations = [
        migrations.RunPython(binding, togli),
    ]
