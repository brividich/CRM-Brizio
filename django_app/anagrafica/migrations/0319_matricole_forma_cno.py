"""Matricole dell'anagrafica nella forma unica «CNO…» (decisione del 15/12/2026).

``0000002051`` → ``CNO2051``, ``000000T123`` → ``CNOT123``, ``0000DIR001`` → ``CNODIR001``.
Il confronto (timbrature, link aperto, aula) passa da ``core.matricole.chiave_matricola``, che
tratta le vecchie forme come la nuova: CSV delle timbrature e Solari continuano ad abbinarsi.

Riallinea anche le registrazioni dal link aperto rimaste senza persona mentre la loro risposta
è già abbinata (abbinamento manuale fatto prima di questa correzione).
"""
from django.db import migrations


def _avanti(apps, schema_editor):
    from core.matricole import matricola_canonica

    conn = schema_editor.connection
    tabelle = conn.introspection.table_names()
    if "anagrafica_dipendenti" in tabelle:
        colonne = {c.name.lower() for c in conn.introspection.get_table_description(conn.cursor(), "anagrafica_dipendenti")}
        if "matricola" in colonne:
            with conn.cursor() as cur:
                cur.execute("SELECT id, matricola FROM anagrafica_dipendenti "
                            "WHERE matricola IS NOT NULL AND matricola <> ''")
                righe = cur.fetchall()
                for rid, vecchia in righe:
                    nuova = matricola_canonica(vecchia)
                    if nuova and nuova != vecchia:
                        cur.execute("UPDATE anagrafica_dipendenti SET matricola = %s WHERE id = %s AND matricola = %s",
                                    [nuova, rid, vecchia])

    P = apps.get_model("anagrafica", "TrainingElearningPartecipazioneAperta")
    R = apps.get_model("anagrafica", "TrainingElearningRispostaAperta")
    for p in P.objects.filter(legacy_anagrafica_id__isnull=True):
        ids = set(R.objects.filter(partecipazione_id=p.pk, legacy_anagrafica_id__isnull=False,
                                   stato__in=("AUTO", "MANUALE")).values_list("legacy_anagrafica_id", flat=True))
        if len(ids) == 1:
            P.objects.filter(pk=p.pk).update(legacy_anagrafica_id=ids.pop(), nota_abbinamento="")


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0318_menu_riallineamento")]

    # Indietro non si torna alla forma con gli zeri: il confronto accetta entrambe.
    operations = [migrations.RunPython(_avanti, migrations.RunPython.noop)]
