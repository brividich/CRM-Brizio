"""Voce di menu «Mappa telecamere» accanto al «Semaforo asset critici» (categoria SOC IT - CN).

La pagina ``contatori:sorveglianza_mappa`` esisteva (0058, binding ``contatori.sorveglianza.semaforo``) ma era
raggiungibile solo da un pulsante che compariva con almeno un asset collocato sulle planimetrie. Stesso permesso
del Semaforo, così la vede chi vede il Semaforo. Solo se manca; il binding si ricrea se assente e se non c'è un
binding a prefisso su /contatori/ (stessa regola della 0058).
"""
from django.db import migrations

SEMAFORO = "contatori.sorveglianza.semaforo"
ROUTE = "contatori:sorveglianza_mappa"
NAV_CODE = "contatori-mappa-telecamere"
NOTA = "[CONTATORI_0062] mappa telecamere"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    if not Permesso.objects.filter(code=SEMAFORO).exists():
        return
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if (not Binding.objects.filter(route_name=ROUTE).exists()
            and not Binding.objects.filter(is_active=True, match_strategy="prefix",
                                           path_pattern__in=["/contatori/", "/contatori"]).exists()):
        Binding.objects.create(route_name=ROUTE, path_pattern="", match_strategy="exact", permission_id=SEMAFORO,
                               source_app="contatori", priority=80, is_active=True, note=NOTA)
    Nav = apps.get_model("core", "NavigationItem")
    if Nav.objects.filter(route_name=ROUTE).exists() or Nav.objects.filter(code=NAV_CODE).exists():
        return
    semaforo = Nav.objects.filter(route_name="contatori:sorveglianza_semaforo").first()
    categoria = (semaforo.category if semaforo and semaforo.category_id
                 else apps.get_model("core", "ModuleCategory").objects.filter(key="soc_it_cn").first())
    Nav.objects.create(
        code=NAV_CODE, label="Mappa telecamere", route_name=ROUTE, section="topbar", icon="map",
        order=(semaforo.order + 1) if semaforo else 66, required_permission_code=SEMAFORO, category=categoria,
        description="Telecamere e altri asset critici sulle planimetrie: stato, coni di visuale, collegamenti agli switch.",
        is_visible=True, is_enabled=True,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "NavigationItem").objects.filter(code=NAV_CODE).delete()
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0061_coni_mappa"),
        ("core", "0067_soc_it_cn_category"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
