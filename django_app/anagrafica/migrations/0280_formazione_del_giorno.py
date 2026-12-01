"""«Formazione del giorno» per l'amministrazione.

- ``TrainingCourse.riepilogo_amministrazione``: le presenze in aula del corso entrano nel riepilogo
  (i canali online ci sono sempre).
- Permesso dedicato ``anagrafica.formazione_giorno.view``: si può dare all'amministrazione senza
  aprirle tutta la formazione. Nessuno perde l'accesso: i grant (ruolo, utente, gruppo) del
  permesso della Dashboard formazione sono copiati sul nuovo, con lo stesso ``enabled``.
- Binding delle rotte nuove e voce di menu nel gruppo «Formazione». Idempotente e reversibile.
"""
from django.db import migrations, models

CODE = "anagrafica.formazione_giorno.view"
LABEL = "Formazione - Formazione del giorno (riepilogo per l'amministrazione)"
NOTA = "[FORMAZIONE_GIORNO_0280]"
SORELLA = "anagrafica:formazione_dashboard"
ROTTE = ("anagrafica:formazione_giorno",)
URL = "anagrafica:formazione_giorno"
ETICHETTA = "Formazione del giorno"


def _modello(apps, nome):
    try:
        return apps.get_model("core", nome)
    except LookupError:
        return None


def avanti(apps, schema_editor):
    Permission = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    Permission.objects.get_or_create(code=CODE, defaults={
        "label": LABEL, "module": "anagrafica", "is_active": True,
        "description": "Chi ha partecipato a un corso dall'ultimo giorno lavorativo a ieri: pagina, export, "
                       "riquadro della dashboard. " + NOTA,
    })
    sorella = Binding.objects.filter(route_name=SORELLA, is_active=True).order_by("-priority", "pk").first()
    for rotta in ROTTE:
        if not Binding.objects.filter(route_name=rotta).exists():
            Binding.objects.create(route_name=rotta, path_pattern="",
                                   match_strategy=getattr(sorella, "match_strategy", "exact"),
                                   permission_id=CODE, source_app="anagrafica",
                                   priority=getattr(sorella, "priority", 100), is_active=True, note=NOTA)
    if sorella is not None:
        for nome, campo in (("RolePermissionGrant", "legacy_role_id"), ("UserPermissionGrant", "legacy_user_id"),
                            ("GroupPermissionGrant", "group_id")):
            Grant = _modello(apps, nome)
            if Grant is None:
                continue
            for g in Grant.objects.filter(permission_id=sorella.permission_id):
                Grant.objects.get_or_create(**{campo: getattr(g, campo)}, permission_id=CODE,
                                            defaults={"enabled": g.enabled, "note": NOTA})

    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if Link.objects.filter(url_value=URL).exists():
        return
    accanto = (Link.objects.filter(url_value="anagrafica:formazione_dashboard").order_by("-is_active", "id").first()
               or Link.objects.filter(url_value="anagrafica:formazione_sessioni_list").order_by("-is_active", "id").first())
    if accanto is None:
        return  # database senza menu (nuova installazione vuota)
    Link.objects.create(
        url_value=URL, url_type="named", etichetta=ETICHETTA, icona="", gruppo=accanto.gruppo,
        categoria=accanto.categoria, ordine=(accanto.ordine or 0) + 1, active_view_names=",".join(ROTTE),
        is_active=True, is_sistema=False,
    )


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=ROTTE, note=NOTA).delete()
    for nome in ("RolePermissionGrant", "UserPermissionGrant", "GroupPermissionGrant"):
        Grant = _modello(apps, nome)
        if Grant is not None:
            Grant.objects.filter(permission_id=CODE).delete()
    apps.get_model("core", "PermissionDefinition").objects.filter(code=CODE).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=URL, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0072_access_groups"),
        ("anagrafica", "0279_sicurezza_attestati_permessi_menu"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingcourse",
            name="riepilogo_amministrazione",
            field=models.BooleanField(
                default=False,
                help_text="Le presenze in aula di questo corso entrano nel riepilogo «Formazione del giorno» "
                          "per l'amministrazione. Corsi online, link aperto e lezioni online ci sono sempre."),
        ),
        migrations.RunPython(avanti, indietro),
    ]
