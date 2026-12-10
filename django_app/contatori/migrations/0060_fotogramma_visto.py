"""Avvisi anche su Telegram (``telegram_attivo``, spento) e fotogramma delle telecamere a richiesta: tipo di evento «Fotogramma guardato» (registro di chi guarda) e binding
ACL v2 della pagina e della procedura «Aggiungi uno switch alla rete», sulla gestione dei contatori. Stessa regola della 0054: binding solo se manca, nulla con
un binding a prefisso su /contatori/."""
from django.db import migrations, models

GESTIONE = "contatori.gestione.manage"
ROUTE = ("sorveglianza_fotogramma", "switch_rete_procedura")
NOTA = "[CONTATORI_0060] fotogramma asset critici"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Permesso.objects.filter(code=GESTIONE).exists():
        return
    if Binding.objects.filter(is_active=True, match_strategy="prefix", path_pattern__in=["/contatori/", "/contatori"]).exists():
        return
    for nome in ROUTE:
        route = f"contatori:{nome}"
        if Binding.objects.filter(route_name=route).exists():
            continue
        Binding.objects.create(route_name=route, path_pattern="", match_strategy="exact", permission_id=GESTIONE,
                               source_app="contatori", priority=80, is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0059_sorveglianza_aiuti"),
    ]

    operations = [
        migrations.AddField(
            model_name="impostazionisorveglianza",
            name="telegram_attivo",
            field=models.BooleanField(default=False, help_text="Avvisi anche su Telegram (token e chat dal .env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID). Solo codici e stati, mai IP o nomi."),
        ),
        migrations.AlterField(
            model_name="eventosorveglianza",
            name="tipo",
            field=models.CharField(choices=[("GIU", "Non raggiungibile"), ("ATTENZIONE", "Attenzione"), ("SU", "Di nuovo raggiungibile"), ("PROVA", "Prova dell'allarme"), ("MANUTENZIONE", "Manutenzione"), ("GUARDIA", "Sorveglianza ferma o ripartita"), ("MODIFICA", "Modifica"), ("PRESA", "Presa in carico"), ("PROMEMORIA", "Avviso ripetuto"), ("TICKET", "Ticket"), ("RAPPORTO", "Rapporto mensile"), ("ESCALATION", "Secondo livello"), ("SOLLECITO", "Prova non confermata"), ("VERIFICA", "Verifiche sul posto"), ("FOTOGRAMMA", "Fotogramma guardato")], db_index=True, max_length=14),
        ),
        migrations.RunPython(avanti, indietro),
    ]
