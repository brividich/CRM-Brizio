"""CN-SGI: codici con prefisso maiuscolo («Mod.016» → «MOD.016») e titoli senza revisione,
sigle e stato della copia («_firmato», «- Approvato», «_Approved»).

Le revisioni scritte in altro modo («R04_Firmato», «Issue 0», «ed_5») le corregge già la 0018,
che usa lo stesso parser.
"""

import sys

from django.db import migrations


def _stampa(riga: str) -> None:
    """Stampa senza far fallire il migrate quando l'output è catturato in cp1252 (es. «→»)."""
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    sys.stdout.write(riga.encode(enc, "replace").decode(enc) + "\n")


def uniforma(apps, schema_editor):
    from procedure_refresh.management.commands.import_sgi_da_share import uniforma_nomi_documenti

    for riga in uniforma_nomi_documenti(apps.get_model("procedure_refresh", "ProcedureDocument")):
        _stampa(f"  [procedure_refresh 0019] {riga}")


class Migration(migrations.Migration):
    dependencies = [("procedure_refresh", "0018_ripara_rev_dopo_underscore")]

    operations = [migrations.RunPython(uniforma, migrations.RunPython.noop)]
