from django.db import migrations, models


class Migration(migrations.Migration):
    """Qualifica sospesa (temporanea) o revocata (definitiva) (14/12/2026)."""

    dependencies = [
        ("anagrafica", "0312_qualifica_non_rinnovare"),
    ]

    operations = [
        migrations.AddField("dipendentequalifica", "sospesa_dal", models.DateField(blank=True, null=True)),
        migrations.AddField("dipendentequalifica", "sospesa_fino_al", models.DateField(blank=True, null=True)),
        migrations.AddField("dipendentequalifica", "sospensione_motivo",
                            models.CharField(blank=True, default="", max_length=255)),
        migrations.AddField("dipendentequalifica", "sospensione_da",
                            models.CharField(blank=True, default="", max_length=200)),
        migrations.AddField("dipendentequalifica", "revocata_il", models.DateField(blank=True, null=True)),
        migrations.AddField("dipendentequalifica", "revoca_motivo",
                            models.CharField(blank=True, default="", max_length=255)),
        migrations.AddField("dipendentequalifica", "revoca_da",
                            models.CharField(blank=True, default="", max_length=200)),
    ]
