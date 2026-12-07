"""Sorveglianza asset critici, secondo giro: controllo SNMP in più (NVR), presa in carico, avvisi ripetuti,
ticket della caduta, tipi proposti, nuovi asset in automatico, rapporto mensile.

``nuovi_dal`` parte da adesso: gli asset già in inventario restano proposte da scegliere a mano.
"""
from django.db import migrations, models
import django.db.models.deletion
from django.utils import timezone


def nuovi_da_adesso(apps, schema_editor):
    apps.get_model("contatori", "ImpostazioniSorveglianza").objects.filter(nuovi_dal__isnull=True).update(nuovi_dal=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ("contatori", "0054_acl_sorveglianza"),
        ("tickets", "0017_sla_promemoria"),
    ]

    operations = [
        migrations.AddField("sorveglianzaasset", "oid_extra", models.CharField(blank=True, default="", max_length=200,
                            help_text="OID da leggere sull'apparato (es. stato registrazione NVR).")),
        migrations.AddField("sorveglianzaasset", "oid_extra_atteso", models.CharField(blank=True, default="", max_length=80,
                            help_text="Valore che indica «funziona».")),
        migrations.AddField("sorveglianzaasset", "oid_extra_etichetta", models.CharField(blank=True, default="", max_length=60,
                            help_text="Nome del controllo (es. Registrazione).")),
        migrations.AddField("sorveglianzaasset", "preso_in_carico_da", models.CharField(blank=True, default="", max_length=150)),
        migrations.AddField("sorveglianzaasset", "preso_in_carico_il", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("sorveglianzaasset", "ultimo_promemoria", models.DateTimeField(blank=True, null=True,
                            help_text="Ultimo avviso ripetuto per una caduta ancora in corso.")),
        migrations.AddField("sorveglianzaasset", "ticket", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                            related_name="+", to="tickets.ticket", help_text="Ticket IT della caduta in corso.")),
        migrations.AlterField("eventosorveglianza", "tipo", models.CharField(db_index=True, max_length=14, choices=[
            ("GIU", "Non raggiungibile"), ("ATTENZIONE", "Attenzione"), ("SU", "Di nuovo raggiungibile"),
            ("PROVA", "Prova dell'allarme"), ("MANUTENZIONE", "Manutenzione"), ("GUARDIA", "Sorveglianza ferma o ripartita"),
            ("MODIFICA", "Modifica"), ("PRESA", "Presa in carico"), ("PROMEMORIA", "Avviso ripetuto"), ("TICKET", "Ticket"),
            ("RAPPORTO", "Rapporto mensile")])),
        migrations.AddField("impostazionisorveglianza", "ripeti_ore", models.PositiveSmallIntegerField(default=4,
                            help_text="Ripeti l'avviso di una caduta non presa in carico ogni N ore. 0 = mai.")),
        migrations.AddField("impostazionisorveglianza", "ticket_automatico", models.BooleanField(default=False,
                            help_text="Apri da solo un ticket IT quando un asset non è raggiungibile.")),
        migrations.AddField("impostazionisorveglianza", "tipi_proposti", models.CharField(default="CCTV", max_length=200,
                            help_text="Tipi di asset proposti, separati da virgola (codici Asset.asset_type).")),
        migrations.AddField("impostazionisorveglianza", "aggiungi_nuovi", models.BooleanField(default=True,
                            help_text="Metti sotto sorveglianza da soli i nuovi asset dei tipi proposti, con un IP.")),
        migrations.AddField("impostazionisorveglianza", "nuovi_dal", models.DateTimeField(blank=True, null=True,
                            help_text="Solo gli asset creati da questo momento entrano da soli.")),
        migrations.AddField("impostazionisorveglianza", "rapporto_mensile", models.BooleanField(default=True,
                            help_text="Il primo del mese manda ai destinatari il rapporto PDF del mese prima.")),
        migrations.AddField("impostazionisorveglianza", "rapporto_inviato", models.CharField(blank=True, default="", max_length=7,
                            help_text="Ultimo mese (AAAA-MM) del rapporto inviato.")),
        migrations.RunPython(nuovi_da_adesso, migrations.RunPython.noop),
    ]
