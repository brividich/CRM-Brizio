import re

from django.db import migrations

_DIAMETRO = re.compile(r"[⌀∅φΦϕ]")
_PIU_MENO = re.compile(r"\+\s*/?\s*-(?=\s*\d)")


def _n(v):
    return _PIU_MENO.sub("±", _DIAMETRO.sub("Ø", v)) if isinstance(v, str) else v


def simboli_proposte(apps, schema_editor):
    """Le proposte già lette: diametro scritto φ/⌀ → Ø e «+/-» → ± (come ``smo.simboli.normalizza``)."""
    Cartacea = apps.get_model("smo", "SmoCartacea")
    # Prima l'elenco, poi i salvataggi: niente query aperta mentre si salva (SQL Server senza MARS).
    righe = list(Cartacea.objects.filter(proposta_il__isnull=False).values_list("pk", "proposta", "testo_ai"))
    for pk, prop, testo in righe:
        nuova = {k: _n(v) for k, v in (prop or {}).items()}
        if nuova != (prop or {}) or _n(testo) != testo:
            Cartacea.objects.filter(pk=pk).update(proposta=nuova, testo_ai=_n(testo))


class Migration(migrations.Migration):
    dependencies = [("smo", "0007_ai_ripresa_rev1")]
    operations = [migrations.RunPython(simboli_proposte, migrations.RunPython.noop)]
