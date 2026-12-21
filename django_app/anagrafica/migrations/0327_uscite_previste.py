"""Uscite previste: tabella, permesso delle rotte nuove e voce di menu.

«Uscite previste» copia il permesso di «Anzianità di servizio» e le sta accanto nel
menu; «Modifica insieme» copia quello dell'elenco dipendenti da cui si apre. Che cosa
si può vedere e cambiare lo decide la view (HR, amministratori). Idempotente.
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

ROTTE = {
    "anagrafica:uscite_previste": ("anagrafica:anzianita_servizio", "anagrafica:ratei_list", "anagrafica:retribuzioni_globale"),
    "anagrafica:persone_in_blocco": ("anagrafica:dipendenti_list",),
}
VOCE = "anagrafica:uscite_previste"
NOTA = "[USCITE_0327] copiato"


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


def voce_menu(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    if Link.objects.filter(url_value=VOCE).exists():
        return
    for sorella in ROTTE[VOCE]:
        accanto = Link.objects.filter(url_value=sorella).order_by("-is_active", "id").first()
        if accanto is not None:
            Link.objects.create(
                url_value=VOCE, url_type="named", etichetta="Uscite previste", icona="", gruppo=accanto.gruppo,
                categoria=accanto.categoria, ordine=accanto.ordine + 1, active_view_names=VOCE,
                is_active=True, is_sistema=False)
            return


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(route_name__in=list(ROTTE), note=NOTA).delete()
    apps.get_model("anagrafica", "SubnavLinkAnagrafica").objects.filter(url_value=VOCE, is_sistema=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0326_anzianita_regole_correzioni"),
        ("core", "0090_dispositivi_accesso"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UscitaPrevista",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("legacy_anagrafica_id", models.IntegerField(db_index=True, unique=True)),
                ("data_prevista", models.DateField(blank=True, help_text="Vuota = vale la stima per età.", null=True)),
                ("affianca_legacy_id", models.IntegerField(blank=True, help_text="Chi prende le consegne.", null=True)),
                ("nota", models.CharField(blank=True, default="", max_length=300)),
                ("aggiornato_il", models.DateTimeField(auto_now=True)),
                ("aggiornato_da", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "Uscita prevista", "verbose_name_plural": "Uscite previste"},
        ),
        migrations.RunPython(binding, indietro),
        migrations.RunPython(voce_menu, migrations.RunPython.noop),
    ]
