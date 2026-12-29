"""Rimette «Rifiutato» alle richieste rifiutate e tornate «Approvato» da SharePoint.

Criteri e motivazione in ``assenze/rifiuti_sovrascritti.py``. Non reversibile:
lo stato precedente era sbagliato e resta scritto nello storico della richiesta.
"""
from django.db import migrations


def ripristina(apps, schema_editor):
    from assenze.rifiuti_sovrascritti import ripristina_rifiuti

    ids = ripristina_rifiuti(utente="sistema (migrazione assenze 0017)")
    print(f"\n  assenze 0017: {len(ids)} rifiuti ripristinati {ids}")


class Migration(migrations.Migration):
    dependencies = [("assenze", "0016_elimina_permessi_giornalieri_doppi")]

    operations = [migrations.RunPython(ripristina, migrations.RunPython.noop)]
