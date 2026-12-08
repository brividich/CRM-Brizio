"""Asset critici, aiuti «cosa fare»: frase per il Semaforo, battito della guardia di Windows, evento «Verifiche sul
posto» e binding delle due azioni nuove («Usa i suggerimenti» in blocco, «Cosa controllare») su
``contatori.gestione.manage``. Stessa regola della 0056: binding solo se manca, nulla con un binding a prefisso
su /contatori/.
"""
from django.db import migrations, models

GESTIONE = "contatori.gestione.manage"
ROUTE = {
    "sorveglianza_suggerimenti": GESTIONE,
    "sorveglianza_verifica": GESTIONE,
}
NOTA = "[CONTATORI_0059] binding asset critici aiuti"


def avanti(apps, schema_editor):
    Permesso = apps.get_model("core", "PermissionDefinition")
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if not Permesso.objects.filter(code=GESTIONE).exists():
        return
    if Binding.objects.filter(is_active=True, match_strategy="prefix", path_pattern__in=["/contatori/", "/contatori"]).exists():
        return
    for nome, code in ROUTE.items():
        route = f"contatori:{nome}"
        if not Binding.objects.filter(route_name=route).exists():
            Binding.objects.create(route_name=route, path_pattern="", match_strategy="exact", permission_id=code,
                                   source_app="contatori", priority=80, is_active=True, note=NOTA)


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(note=NOTA).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0058_acl_sorveglianza_v3"),
    ]

    operations = [
        migrations.AddField(
            model_name="impostazionisorveglianza",
            name="istruzioni_semaforo",
            field=models.CharField(
                blank=True, default="Se un riquadro diventa rosso l'IT è già stato avvisato. Se serve subito, chiama l'IT.",
                help_text="Frase in evidenza sul Semaforo: cosa deve fare chi lo guarda (reception, sicurezza).", max_length=300),
        ),
        migrations.AddField(
            model_name="impostazionisorveglianza",
            name="guardia_vista_il",
            field=models.DateTimeField(blank=True, help_text="Ultima volta che la guardia di Windows (sorveglianza_guardia) è passata.",
                                       null=True),
        ),
        migrations.AlterField(
            model_name="eventosorveglianza",
            name="tipo",
            field=models.CharField(choices=[
                ("GIU", "Non raggiungibile"), ("ATTENZIONE", "Attenzione"), ("SU", "Di nuovo raggiungibile"),
                ("PROVA", "Prova dell'allarme"), ("MANUTENZIONE", "Manutenzione"), ("GUARDIA", "Sorveglianza ferma o ripartita"),
                ("MODIFICA", "Modifica"), ("PRESA", "Presa in carico"), ("PROMEMORIA", "Avviso ripetuto"), ("TICKET", "Ticket"),
                ("RAPPORTO", "Rapporto mensile"), ("ESCALATION", "Secondo livello"), ("SOLLECITO", "Prova non confermata"),
                ("VERIFICA", "Verifiche sul posto")], db_index=True, max_length=14),
        ),
        migrations.RunPython(avanti, indietro),
    ]
