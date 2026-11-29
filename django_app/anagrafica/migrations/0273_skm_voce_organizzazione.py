"""Voce «Skill Matrix» anche in Organizzazione → Struttura, subito dopo il Mansionario.

La voce in Competenze → Abilitazioni resta com'è. Quella nuova non accende pagine: altrimenti sulla
matrice si illuminerebbero due pilastri insieme (stessa scelta di 0239). Idempotente.
"""
from django.db import migrations

URL = "anagrafica:skill_matrix_macchina"
VICINA = "anagrafica:mansionario"
ETICHETTA = "Skill Matrix"


def avanti(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    accanto = Link.objects.filter(url_value=VICINA).order_by("-is_active", "id").first()
    if accanto is None:
        return  # database senza menu
    if Link.objects.filter(url_value=URL, categoria=accanto.categoria).exists():
        return
    Link.objects.create(
        url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
        categoria=accanto.categoria, ordine=accanto.ordine + 1, active_view_names="",
        is_active=True, is_sistema=False,
    )


def indietro(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    accanto = Link.objects.filter(url_value=VICINA).order_by("-is_active", "id").first()
    if accanto is not None:
        Link.objects.filter(url_value=URL, categoria=accanto.categoria, is_sistema=False).delete()


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0272_skm_emissioni")]
    operations = [migrations.RunPython(avanti, indietro)]
