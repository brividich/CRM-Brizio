"""Spunta «Da riaccendere» sulle mansioni storiche che spengono o chiudono qualcosa.

Solo dove la mansione è ancora quella del file di partenza (stesso ordine e stesso inizio di testo) e nessuno
ha già scelto. L'anticipo resta 0: lo decide chi gestisce, impianto per impianto.
"""
from django.db import migrations

# (ordine, inizio della descrizione, cosa fare al rientro)
RIENTRO = [
    (1, "Spegnere Area Sala Collaudo", "Riaccendere Sala Collaudo e Sala Metrologica"),
    (3, "Macchine da caff", "Riaprire l'acqua di macchine da caffè e fontanelle"),
    (6, "Compressore", "Riaccendere interruttore generale, compressore ed essiccatore"),
    (7, "Spegnere caldaia", "Riaccendere caldaia e climatizzatori mensa"),
    (8, "Verifica Generali Fraccaro", "Riaccendere generali Fraccaro e bruciatore mensa"),
    (11, "Spegnere impianto Mitsubishi", "Riaccendere impianti di climatizzazione CN5"),
    (14, "Assicurarsi che i muletti", "Ricollegare muletti e PLE alla rete"),
    (15, "Spegnere evaporatore", "Riaccendere evaporatore"),
    (16, "Spegnere riscaldamento bagno", "Riaccendere riscaldamento bagno donne Rep. Torni"),
    (17, "Disattivare riscaldamento", "Riattivare riscaldamento/condizionatori Ufficio Amministrazione/Tecnico/CQI"),
    (18, "Programmare Fraccaro", "Ripristinare la programmazione normale dei Fraccaro"),
    (19, "Disattivare apertura cancello", "Riattivare apertura cancello"),
    (20, "Spegnere clima bagno", "Riaccendere clima bagno Uff. Amm."),
    (21, "Spegnere ventilatore", "Riaccendere ventilatore ricircolo aria Uff. Amm."),
    (22, "Distacco Fan coil", "Riattaccare fan coil ufficio tecnico C1"),
]


def forwards(apps, schema_editor):
    Template = apps.get_model("checklist_operativa", "ChecklistTaskTemplate")
    for ordine, inizio, testo in RIENTRO:
        Template.objects.filter(
            ordine=ordine, descrizione__startswith=inizio, da_riaccendere=False, riaccensione_testo="",
        ).update(da_riaccendere=True, riaccensione_testo=testo)


class Migration(migrations.Migration):

    dependencies = [("checklist_operativa", "0010_riapertura")]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
