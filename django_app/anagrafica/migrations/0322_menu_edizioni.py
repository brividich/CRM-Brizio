"""Formazione: la voce di menu «Sessioni» (elenco delle edizioni dei corsi) diventa «Edizioni».

Snellimento formazione del 16/12/2026: una sola parola per l'erogazione di un corso. Le
«Sessioni formative» delle competenze (``anagrafica:sessioni``) restano come sono. Si cambia
solo l'etichetta ancora di serie: una rinominata a mano resta com'è. Idempotente.
"""
from django.db import migrations

PAGINA = "anagrafica:formazione_sessioni_list"


def avanti(apps, schema_editor):
    Voce = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    Voce.objects.filter(url_value=PAGINA, etichetta="Sessioni").update(etichetta="Edizioni")


def indietro(apps, schema_editor):
    Voce = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    Voce.objects.filter(url_value=PAGINA, etichetta="Edizioni").update(etichetta="Sessioni")


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0321_regola_superamento_per_tipo")]
    operations = [migrations.RunPython(avanti, indietro)]
