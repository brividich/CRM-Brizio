import re

from django.db import migrations, models

_REV3 = re.compile(r"rev\.?\s*3\b", re.IGNORECASE)


def segna_aperte(apps, schema_editor):
    """Come ``trascrizione.aperta_sulla_carta``: Rev. 3 senza firma del CQU."""
    Cartacea = apps.get_model("smo", "SmoCartacea")
    righe = list(Cartacea.objects.filter(proposta_il__isnull=False).values_list("pk", "proposta"))
    aperte = [pk for pk, p in righe
              if p and _REV3.search(str(p.get("revisione_modulo") or "")) and not p.get("firma_cqu")]
    for i in range(0, len(aperte), 500):
        Cartacea.objects.filter(pk__in=aperte[i:i + 500]).update(aperta_carta=True)


class Migration(migrations.Migration):
    dependencies = [("smo", "0008_proposte_simboli")]
    operations = [
        migrations.AddField(
            model_name="smocartacea", name="aperta_carta",
            field=models.BooleanField(
                default=False, verbose_name="Aperta sulla carta",
                help_text="Dalla proposta dell'AI: modulo Rev. 3 senza firma del CQU. In «Da trascrivere» vengono prima."),
        ),
        migrations.RunPython(segna_aperte, migrations.RunPython.noop),
    ]
