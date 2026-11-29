"""Voce di menu «Da sistemare» (cura dell'anagrafica asset).

La pagina ``/assets/edit/da-sistemare/`` ricade nel binding ACL v2 di ``/assets/edit/``
(«Modifica asset»): nessun binding nuovo. La voce nasce solo se manca, dopo «Componenti»
(o, se non c'è, dopo «Inventario»).
"""
from django.db import migrations

BUTTON_CODE = "da_sistemare"


def forwards(apps, schema_editor):
    Button = apps.get_model("assets", "AssetSidebarButton")
    db = schema_editor.connection.alias
    if Button.objects.using(db).filter(code=BUTTON_CODE).exists():
        return
    sibling = (Button.objects.using(db).filter(code="componenti").first()
               or Button.objects.using(db).filter(code="inventario").first())
    Button.objects.using(db).create(
        code=BUTTON_CODE,
        section=sibling.section if sibling else "MAIN",
        parent=sibling.parent if sibling else None,
        label="Da sistemare",
        target_url="django:assets:da_sistemare",
        active_match="/assets/edit/da-sistemare/",
        is_subitem=bool(sibling and sibling.parent_id),
        sort_order=(sibling.sort_order + 1) if sibling else 45,
        is_visible=True,
    )


def backwards(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("assets", "AssetSidebarButton").objects.using(db).filter(code=BUTTON_CODE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("assets", "0176_asset_acronimo"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
