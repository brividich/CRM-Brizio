"""Menu: il gruppo «Abilitazioni macchina» diventa «Skill Matrix» (22/12/2026).

La matrice raccoglie tutte le mansioni di un reparto, non solo le macchine. Cambia solo l'etichetta del
gruppo: voci, ordine e nomi scelti a mano restano."""
from django.db import migrations

PRIMA, DOPO = "Abilitazioni macchina", "Skill Matrix"


def _rinomina(apps, da, a):
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(gruppo=da).update(gruppo=a)


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0336_catalogo_struttura_acl")]

    operations = [migrations.RunPython(lambda apps, se: _rinomina(apps, PRIMA, DOPO),
                                       lambda apps, se: _rinomina(apps, DOPO, PRIMA))]
