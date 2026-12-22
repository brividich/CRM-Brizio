"""Sezione «Non conformità» tolta: permesso disattivato e voci di menu rimosse. Le tabelle NC restano."""
from django.db import migrations

PERMESSO = "anomalie.nc.gestione"
ROTTE = {"anomalie_nc_lista", "anomalie_nc_dettaglio"}
PERCORSO = "/gestione-anomalie/nc"


def _nc(voce) -> bool:
    return isinstance(voce, dict) and (voce.get("route_name") in ROTTE
                                       or str(voce.get("url_path") or "").startswith(PERCORSO))


def togli(apps, schema_editor):
    apps.get_model("core", "PermissionDefinition").objects.filter(code=PERMESSO).update(is_active=False)
    voci = apps.get_model("core", "NavigationItem").objects
    voci.filter(route_name__in=ROTTE).update(is_enabled=False)
    voci.filter(url_path__startswith=PERCORSO).update(is_enabled=False)
    for item in voci.exclude(scorciatoie=[]):
        restano = [s for s in (item.scorciatoie or []) if not _nc(s)]
        if len(restano) != len(item.scorciatoie or []):
            item.scorciatoie = restano
            item.save(update_fields=["scorciatoie"])


def riattiva(apps, schema_editor):
    apps.get_model("core", "PermissionDefinition").objects.filter(code=PERMESSO).update(is_active=True)


class Migration(migrations.Migration):
    dependencies = [("anomalie", "0044_richieste_info_mail_per_op"), ("core", "0122_accessgroup_senza_avvisi_scadenze")]
    operations = [migrations.RunPython(togli, riattiva)]
