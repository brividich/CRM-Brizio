import re

from django.db import migrations, models

_REV1 = re.compile(r"rev\.?\s*1\b", re.IGNORECASE)


def rileggi_rev1(apps, schema_editor):
    """Le schede Rev. 1 lette prima che il prompt la descrivesse tornano da leggere; la lettura già avviata riprende."""
    Cartacea = apps.get_model("smo", "SmoCartacea")
    Impostazioni = apps.get_model("smo", "SmoImpostazioni")
    # Prima l'elenco, poi gli aggiornamenti: niente query aperta mentre si salva (SQL Server senza MARS).
    righe = list(Cartacea.objects.filter(scheda__isnull=True, proposta_il__isnull=False).values_list("pk", "proposta"))
    da_rifare = [pk for pk, p in righe if _REV1.search(str((p or {}).get("revisione_modulo") or ""))]
    for i in range(0, len(da_rifare), 500):
        Cartacea.objects.filter(pk__in=da_rifare[i:i + 500]).update(
            proposta={}, proposta_modello="", proposta_il=None, proposta_errore="", testo_ai="")
    if righe:
        Impostazioni.objects.update(ai_continua=True)


class Migration(migrations.Migration):
    dependencies = [("smo", "0006_testo_ai_rilettura")]

    operations = [
        migrations.AddField(
            model_name="smoimpostazioni", name="ai_continua",
            field=models.BooleanField(default=False, editable=False),
        ),
        migrations.RunPython(rileggi_rev1, migrations.RunPython.noop),
    ]
