from django.db import migrations, models


def segna_gia_mandati(apps, schema_editor):
    """I sigilli già coperti da una ricevuta (giorno fino all'ultima ricevuta, creati prima dell'invio) sono mandati."""
    Impostazioni = apps.get_model("registro_log", "Impostazioni")
    SigilloGiorno = apps.get_model("registro_log", "SigilloGiorno")
    imp = Impostazioni.objects.order_by("pk").first()
    if imp is None or not imp.ricevuta_fino_al or not imp.ricevuta_inviata_il:
        return
    SigilloGiorno.objects.filter(giorno__lte=imp.ricevuta_fino_al, creato_il__lte=imp.ricevuta_inviata_il).update(
        ricevuta_il=imp.ricevuta_inviata_il)


class Migration(migrations.Migration):

    dependencies = [
        ("registro_log", "0011_report_file_invii"),
    ]

    operations = [
        migrations.AddField(
            model_name="sigillogiorno",
            name="ricevuta_il",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(segna_gia_mandati, migrations.RunPython.noop),
    ]
