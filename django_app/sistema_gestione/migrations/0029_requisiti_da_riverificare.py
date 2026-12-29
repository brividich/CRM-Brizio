import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def assegna_chiavi(apps, schema_editor):
    """Ogni domanda la sua; la stessa domanda in revisioni diverse della checklist ha la stessa chiave."""
    Domanda = apps.get_model("sistema_gestione", "ChecklistDomanda")
    chiavi = {}
    domande = Domanda.objects.select_related("sezione__modello").order_by("sezione__modello__codice", "sezione__modello__revisione", "pk")
    viste = {}
    for d in domande:
        s = d.sezione
        uguale = (s.modello.codice, s.codice, d.punti, d.testo)
        # Doppioni nella stessa revisione: il secondo resta distinto.
        n = viste[(s.modello_id, uguale)] = viste.get((s.modello_id, uguale), 0) + 1
        d.chiave = chiavi.setdefault((uguale, n), uuid.uuid4())
        d.save(update_fields=["chiave"])


class Migration(migrations.Migration):

    dependencies = [
        ("gestione_specifiche", "0018_attivita_ofi"),
        ("sistema_gestione", "0028_checklist_argomenti"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="checklistdomanda",
            name="chiave",
            field=models.UUIDField(null=True, editable=False),
        ),
        migrations.RunPython(assegna_chiavi, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="checklistdomanda",
            name="chiave",
            field=models.UUIDField(db_index=True, default=uuid.uuid4, editable=False),
        ),
        migrations.CreateModel(
            name="RequisitoDaRiverificare",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("checklist", models.CharField(max_length=40, verbose_name="Checklist")),
                ("chiave", models.UUIDField(db_index=True, verbose_name="Domanda")),
                ("collegato_il", models.DateTimeField(default=django.utils.timezone.now)),
                ("verificato_il", models.DateTimeField(blank=True, null=True)),
                ("collegato_da", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("esito", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="requisiti_verificati", to="sistema_gestione.auditesito")),
                ("riga", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="requisiti_checklist", to="gestione_specifiche.rigamod133", verbose_name="Riga MOD.133")),
            ],
            options={
                "verbose_name": "Requisito da riverificare",
                "verbose_name_plural": "Requisiti da riverificare",
                "ordering": ["collegato_il", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="requisitodariverificare",
            constraint=models.UniqueConstraint(fields=("riga", "chiave"), name="sg_requisito_riga_domanda_unici"),
        ),
    ]
