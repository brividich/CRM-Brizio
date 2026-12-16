"""Toglie i permessi giornalieri creati dall'automazione «Split assenza giornaliera».

Criteri e motivazione in ``assenze/doppioni.py``. Ogni riga tolta lascia lo
storico «eliminata» con la richiesta che la conteneva; niente mail (trigger di
automazione spenti per la sessione). Non reversibile: le righe erano doppioni.
"""
from django.db import migrations


def elimina(apps, schema_editor):
    from assenze.doppioni import elimina_permessi_generati

    n = elimina_permessi_generati(utente="sistema (migrazione assenze 0016)")
    print(f"\n  assenze 0016: {n} permessi giornalieri doppi eliminati")


class Migration(migrations.Migration):
    dependencies = [("assenze", "0015_capo_aggiunto_capo_fisso")]

    operations = [migrations.RunPython(elimina, migrations.RunPython.noop)]
