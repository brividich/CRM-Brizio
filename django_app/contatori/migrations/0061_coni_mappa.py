"""Mappa degli asset critici: cono di visuale per telecamera (direzione, apertura, portata) e binding ACL v2 del
salvataggio del cono, sulla gestione dei contatori. Stessa regola della 0054: binding solo se manca, nulla con un binding a
prefisso su /contatori/."""
from django.db import migrations, models

GESTIONE = "contatori.gestione.manage"
ROUTE = ("sorveglianza_cono",)
NOTA = "[CONTATORI_0061] coni della mappa asset critici"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Permesso.objects.filter(code=GESTIONE).exists():
        return
    if Binding.objects.filter(is_active=True, match_strategy="prefix", path_pattern__in=["/contatori/", "/contatori"]).exists():
        return
    for nome in ROUTE:
        route = f"contatori:{nome}"
        if Binding.objects.filter(route_name=route).exists():
            continue
        Binding.objects.create(route_name=route, path_pattern="", match_strategy="exact", permission_id=GESTIONE,
                               source_app="contatori", priority=80, is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0060_fotogramma_visto"),
    ]

    operations = [
        migrations.AddField(model_name="sorveglianzaasset", name="cono_direzione",
                            field=models.PositiveSmallIntegerField(blank=True, null=True)),
        migrations.AddField(model_name="sorveglianzaasset", name="cono_apertura",
                            field=models.PositiveSmallIntegerField(default=70)),
        migrations.AddField(model_name="sorveglianzaasset", name="cono_portata",
                            field=models.PositiveSmallIntegerField(default=15)),
        migrations.RunPython(avanti, indietro),
    ]
