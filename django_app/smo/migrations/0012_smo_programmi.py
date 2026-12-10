"""Più programmi per una SMO (n.50): tabella ``SmoProgramma``; i programmi già scritti passano alla riga 0."""
import django.db.models.deletion
from django.db import migrations, models


def copia_programmi(apps, schema_editor):
    SMO = apps.get_model("smo", "SchedaModifica")
    SmoProgramma = apps.get_model("smo", "SmoProgramma")
    righe = []
    for s in (SMO.objects.exclude(programma="", programma_origine="", revisione_prima="", revisione_dopo="")
              .only("pk", "programma", "programma_origine", "revisione_prima", "revisione_dopo").iterator()):
        righe.append(SmoProgramma(smo_id=s.pk, ordine=0, programma=s.programma, programma_origine=s.programma_origine,
                                  revisione_prima=s.revisione_prima, revisione_dopo=s.revisione_dopo))
        if len(righe) >= 500:
            SmoProgramma.objects.bulk_create(righe)
            righe = []
    if righe:
        SmoProgramma.objects.bulk_create(righe)


class Migration(migrations.Migration):

    dependencies = [
        ("smo", "0011_smo_anomalie"),
    ]

    operations = [
        migrations.CreateModel(
            name="SmoProgramma",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ordine", models.PositiveSmallIntegerField(default=0)),
                ("programma", models.CharField(blank=True, default="", max_length=120, verbose_name="Programma")),
                ("programma_origine", models.CharField(blank=True, default="", max_length=120,
                                                       verbose_name="Programma di origine")),
                ("revisione_prima", models.CharField(blank=True, default="", max_length=20,
                                                     verbose_name="Revisione prima")),
                ("revisione_dopo", models.CharField(blank=True, default="", max_length=20,
                                                    verbose_name="Revisione dopo")),
                ("smo", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="programmi",
                                          to="smo.schedamodifica")),
            ],
            options={
                "verbose_name": "Programma della SMO",
                "verbose_name_plural": "Programmi della SMO",
                "ordering": ("smo", "ordine"),
                "indexes": [models.Index(fields=["programma"], name="smo_programma_nome_idx")],
                "constraints": [models.UniqueConstraint(fields=("smo", "ordine"), name="smo_programma_ordine_unico")],
            },
        ),
        migrations.RunPython(copia_programmi, migrations.RunPython.noop),
    ]
