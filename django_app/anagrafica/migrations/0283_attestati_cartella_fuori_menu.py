"""«Attestati da cartella» esce dal menu di Competenze › Formazione: si apre da Impostazioni.

È uno strumento di caricamento in blocco, usato poche volte: la voce di menu creata dalla 0278
si spegne (non si cancella, così chi l'ha personalizzata la ritrova). I permessi delle rotte
restano quelli della 0278. Idempotente.
"""
from django.db import migrations

URL = "anagrafica:formazione_attestati_cartella"


def avanti(apps, schema_editor):
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL).update(is_active=False)


def indietro(apps, schema_editor):
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL).update(is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0282_titolo_studio_livelli_indirizzo"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
