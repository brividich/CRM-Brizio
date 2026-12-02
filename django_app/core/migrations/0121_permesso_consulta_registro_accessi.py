"""Permesso di pagina «SOC · consultare il registro accessi» (R10, minimo privilegio).

Lo accende solo l'azione propria «registro_accessi» del modulo SOC nella matrice dei ruoli
(``security/registro_permessi.py``, ``pagine_azioni``): «vedere» e «vede tutto» non lo toccano.
Nessun binding di rotta: il cancello e' nelle view del Registro accessi (``registro_log/permessi.py``),
dopo quello di lettura del SOC. Chi configura il SOC lo ha implicitamente. Nessuna concessione
automatica: dopo il deploy si assegna ai ruoli (poi «Sincronizza i permessi delle pagine»).
"""
from django.db import migrations

CODICE = "security.registro_accessi.view"


def avanti(apps, schema_editor):
    Permission = apps.get_model("core", "PermissionDefinition")
    Permission.objects.get_or_create(code=CODICE, defaults={
        "label": "SOC · consultare il registro accessi", "module": "security", "is_active": True,
        "description": "Pagine del Registro accessi (/soc/registro-log/): le apre l'azione «Consultare il registro "
                       "accessi» della matrice, o la configurazione del SOC.",
    })


def indietro(apps, schema_editor):
    apps.get_model("core", "PermissionDefinition").objects.filter(code=CODICE).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0120_sapere_gestione_revisione_aperture")]
    operations = [migrations.RunPython(avanti, indietro)]
