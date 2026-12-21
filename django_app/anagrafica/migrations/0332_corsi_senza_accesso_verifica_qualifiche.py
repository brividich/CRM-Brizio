"""Permesso e menu di «Corsi per chi non entra» e «Qualifiche da verificare».

Copiano permesso e posto nel menu dalle pagine sorelle. Chi può davvero vedere e
cambiare lo decide la view (editor formazione; HR o amministratori). Idempotente.
"""
from django.db import migrations

E_LEARNING = ("anagrafica:elearning_cruscotto", "anagrafica:formazione_elearning_hub")
QUALIFICHE = ("anagrafica:qualifiche_scadenzario", "anagrafica:qualifiche_dashboard")
ROTTE = {
    "anagrafica:elearning_senza_accesso": E_LEARNING,
    "anagrafica:elearning_senza_accesso_link": E_LEARNING,
    "anagrafica:elearning_senza_accesso_foglio": E_LEARNING,
    "anagrafica:qualifiche_verifica": QUALIFICHE,
}
VOCI = (
    ("anagrafica:elearning_senza_accesso", "Corsi per chi non entra", ("anagrafica:formazione_elearning_hub",)),
    ("anagrafica:qualifiche_verifica", "Qualifiche da verificare", QUALIFICHE),
)
NOTA = "[ANAG_0332] copiato"


def binding(apps, schema_editor):
    Binding = apps.get_model("core", "RoutePermissionBinding")
    for rotta, sorelle in ROTTE.items():
        if Binding.objects.filter(route_name=rotta).exists():
            continue
        for sorella in sorelle:
            modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
            if modello is not None:
                Binding.objects.create(
                    route_name=rotta, path_pattern="", match_strategy=modello.match_strategy,
                    permission_id=modello.permission_id, source_app="anagrafica", priority=modello.priority,
                    is_active=True, note=NOTA)
                break


def voci_menu(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    for url, etichetta, sorelle in VOCI:
        if Link.objects.filter(url_value=url).exists():
            continue
        for sorella in sorelle:
            accanto = Link.objects.filter(url_value=sorella).order_by("-is_active", "id").first()
            if accanto is not None:
                Link.objects.create(
                    url_value=url, url_type="named", etichetta=etichetta, icona="", gruppo=accanto.gruppo,
                    categoria=accanto.categoria, ordine=accanto.ordine + 1, active_view_names=url,
                    is_active=True, is_sistema=False)
                break


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=list(ROTTE), note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(
        url_value__in=[v[0] for v in VOCI], is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0331_uscite_previste"), ("core", "0090_dispositivi_accesso")]

    operations = [migrations.RunPython(binding, indietro), migrations.RunPython(voci_menu, migrations.RunPython.noop)]
