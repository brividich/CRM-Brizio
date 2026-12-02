from django.db import migrations, models


def segna_letti(apps, schema_editor):
    # Gli attestati già letti avevano il testo aperto; gli «Altro» no.
    Riga = apps.get_model("anagrafica", "AttestatiCartellaRiga")
    Riga.objects.filter(tipo_documento="ATTESTATO").exclude(sha256="").update(testo_letto=True)


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0285_formazione_snapshot"),
    ]

    operations = [
        migrations.AddField(
            model_name="attestaticartellariga",
            name="testo_letto",
            field=models.BooleanField(default=False, help_text="Il file è stato aperto per leggerne il testo (anche se non leggibile)."),
        ),
        migrations.AddField(
            model_name="attestaticartellariga",
            name="tipo_dal_testo",
            field=models.BooleanField(default=False, help_text="Era «Altro» dal percorso: è diventato attestato per quello che c'è scritto."),
        ),
        migrations.RunPython(segna_letti, migrations.RunPython.noop),
    ]
