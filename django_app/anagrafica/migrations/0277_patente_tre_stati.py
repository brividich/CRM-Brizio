"""Patente auto a tre stati: Sì / No / non indicato.

Prima il campo era sì/no con «No» predefinito: un «No» non distingueva chi
non ha la patente da chi non l'ha mai dichiarata (import senza colonna
patente). I «No» esistenti diventano «non indicato»; i «Sì» restano.
"""
from django.db import migrations, models


def no_diventa_non_indicato(apps, schema_editor):
    Civile = apps.get_model("anagrafica", "DipendenteAnagraficaCivile")
    Civile.objects.filter(patente_auto=False).update(patente_auto=None)


def non_indicato_torna_no(apps, schema_editor):
    Civile = apps.get_model("anagrafica", "DipendenteAnagraficaCivile")
    Civile.objects.filter(patente_auto__isnull=True).update(patente_auto=False)


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0276_menu_qualifiche_certificati")]

    operations = [
        migrations.AlterField(
            model_name="dipendenteanagraficacivile",
            name="patente_auto",
            field=models.BooleanField(
                blank=True, default=None, null=True, verbose_name="Patente auto",
                help_text="Sì / No / vuoto = non indicato (conta tra i dati incompleti).",
            ),
        ),
        migrations.RunPython(no_diventa_non_indicato, non_indicato_torna_no),
    ]
