"""Formazione: la voce di menu «Sessioni» (elenco delle edizioni dei corsi) diventa «Edizioni».

Snellimento formazione del 16/12/2026: una sola parola per l'erogazione di un corso. Le
«Sessioni formative» delle competenze (``anagrafica:sessioni``) restano come sono. Si cambia
solo l'etichetta ancora di serie: una rinominata a mano resta com'è. Idempotente.

In più la rotta nuova «presenze per eccezione» (chiusura dell'edizione) prende il permesso
della rotta sorella ``formazione_presenza_set``, come le altre rotte d'aula (0255).
"""
from django.db import migrations

PAGINA = "anagrafica:formazione_sessioni_list"
NOTA = "[EDIZ_0322] copiato dalla rotta sorella"
SORELLA, ROTTA = "anagrafica:formazione_presenza_set", "anagrafica:formazione_presenze_eccezione"


def avanti(apps, schema_editor):
    Voce = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    Voce.objects.filter(url_value=PAGINA, etichetta="Sessioni").update(etichetta="Edizioni")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    modello = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    if modello is not None and not Binding.objects.filter(route_name=ROTTA).exists():
        Binding.objects.create(route_name=ROTTA, path_pattern="", match_strategy=modello.match_strategy,
                               permission_id=modello.permission_id, source_app="anagrafica",
                               priority=modello.priority, is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    Voce = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    Voce.objects.filter(url_value=PAGINA, etichetta="Edizioni").update(etichetta="Sessioni")
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name=ROTTA, note=NOTA).delete()


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0322_regola_superamento_per_tipo"), ("core", "0034_permissiondefinition_rolepermissiongrant_and_more")]
    operations = [migrations.RunPython(avanti, indietro)]
