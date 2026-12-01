"""Corregge i documenti CN-SGI importati con «_Rev.N» nel nome file non letto.

Prima del fix il parser non riconosceva «Rev» dopo un underscore («MT CN 21_Rev.0 SMS…»):
revisione vuota e «Rev.0» nel titolo, oppure (nomi liberi) «Rev.N» dentro il codice, con
le revisioni dello stesso documento finite in documenti separati. Tocca solo i documenti
figli dell'import (vedi ``ripara_revisioni_nel_nome``).
"""

import sys

from django.db import migrations


def _stampa(riga: str) -> None:
    """Stampa senza far fallire il migrate quando l'output è catturato in cp1252 (es. «→»)."""
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(riga.encode(enc, "replace").decode(enc) + "\n")


def ripara(apps, schema_editor):
    from procedure_refresh.management.commands.import_sgi_da_share import ripara_revisioni_nel_nome

    fatti = ripara_revisioni_nel_nome(
        apps.get_model("procedure_refresh", "ProcedureDocument"),
        apps.get_model("procedure_refresh", "ProcedureRevision"),
        apps.get_model("procedure_refresh", "ProcedureAssignment"),
    )
    for riga in fatti:
        _stampa(f"  [procedure_refresh 0018] {riga}")


class Migration(migrations.Migration):
    dependencies = [("procedure_refresh", "0017_refresh_voce_menu")]

    operations = [migrations.RunPython(ripara, migrations.RunPython.noop)]
