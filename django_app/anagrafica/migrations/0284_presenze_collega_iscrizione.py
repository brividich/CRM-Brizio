"""Collega alle iscrizioni le presenze rimaste senza.

L'import delle lezioni collegava l'iscrizione solo creando o modificando una
presenza: quelle scritte prima dell'iscrizione restavano scollegate e nella
scheda iscritti la persona risultava senza presenze. Si collega solo dove
l'iscrizione della stessa persona nella stessa sessione è una sola.
"""
from django.db import migrations


def collega(apps, schema_editor):
    Presenza = apps.get_model("anagrafica", "TrainingLessonAttendance")
    Iscrizione = apps.get_model("anagrafica", "TrainingEnrollment")
    collegate = 0
    for p in Presenza.objects.filter(enrollment__isnull=True).select_related("lezione").iterator():
        candidate = list(
            Iscrizione.objects.filter(
                sessione_id=p.lezione.sessione_id, legacy_anagrafica_id=p.legacy_anagrafica_id
            ).values_list("pk", flat=True)[:2]
        )
        if len(candidate) == 1:
            Presenza.objects.filter(pk=p.pk).update(enrollment_id=candidate[0])
            collegate += 1
    print(f"\n  [anagrafica 0284] Presenze collegate alla propria iscrizione: {collegate}")


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0283_attestati_cartella_fuori_menu")]
    operations = [migrations.RunPython(collega, migrations.RunPython.noop)]
