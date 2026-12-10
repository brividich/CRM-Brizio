"""Voce di menu «Dalle fonti» (proposte di Intune, WatchGuard, AD e SNMP per gli asset).

La pagina ``/assets/edit/dalle-fonti/`` ricade nel binding ACL v2 di ``/assets/edit/`` («Modifica asset»):
nessun binding nuovo. La voce nasce solo se manca, dopo «Da sistemare».
"""
from django.db import migrations

BUTTON_CODE = "dalle_fonti"


def forwards(apps, schema_editor):
    Button = apps.get_model("assets", "AssetSidebarButton")
    db = schema_editor.connection.alias
    if Button.objects.using(db).filter(code=BUTTON_CODE).exists():
        return
    sibling = (Button.objects.using(db).filter(code="da_sistemare").first()
               or Button.objects.using(db).filter(code="inventario").first())
    Button.objects.using(db).create(
        code=BUTTON_CODE,
        section=sibling.section if sibling else "MAIN",
        parent=sibling.parent if sibling else None,
        label="Dalle fonti",
        target_url="django:assets:dalle_fonti",
        active_match="/assets/edit/dalle-fonti/",
        is_subitem=bool(sibling and sibling.parent_id),
        sort_order=(sibling.sort_order + 1) if sibling else 46,
        is_visible=True,
    )


def backwards(apps, schema_editor):
    db = schema_editor.connection.alias
    apps.get_model("assets", "AssetSidebarButton").objects.using(db).filter(code=BUTTON_CODE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("assets", "0187_proposte_fonti"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
