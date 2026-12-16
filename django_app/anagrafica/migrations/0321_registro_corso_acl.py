"""Binding ACL v2 del registro persone del corso (cronologia della persona e «Fai ripetere").

Copiati dalle rotte sorelle (stesso schema della 0148: create-only, idempotente; nessun binding
se la sorella è coperta da un prefisso): la cronologia si legge come la scheda del corso,
«Fai ripetere» si fa con lo stesso permesso della registrazione di un completamento.
"""
from django.db import migrations

ROTTE = {
    "anagrafica:registro_corso_persona": "anagrafica:formazione_corso_detail",
    "anagrafica:registro_corso_ripeti": "anagrafica:formazione_corso_completamento_diretto",
}
NOTA = "[REGISTRO_CORSO_0321] copiato da {}"


def avanti(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    for rotta, sorella in ROTTE.items():
        if Binding.objects.filter(route_name=rotta).exists():
            continue
        modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
        if modello is None:
            continue
        Binding.objects.create(
            route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
            permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
            is_active=True, note=NOTA.format(sorella),
        )


def indietro(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    for rotta, sorella in ROTTE.items():
        Binding.objects.filter(route_name=rotta, note=NOTA.format(sorella)).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0320_anzianita_servizio_acl_menu"),
        ("core", "0090_dispositivi_accesso"),
    ]

    operations = [
        migrations.RunPython(avanti, indietro),
    ]
