"""Promemoria di Conformità del Registro accessi: soglie, alert che si apre e si chiude da solo, mail una volta,
voce in «Le mie attività». Solo dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from security.models import SecurityAlert, SecurityNotificationChannel, Status
from security.services.configuration import set_setting

from . import promemoria
from .models import AmministratoreSistema


def _semaforo(**rossi):
    """Un semaforo finto: i codici passati sono rossi con la nota data, gli altri verdi."""
    codici = ("raccolta", "fonti", "integrita", "chiave", "copia", "ricevuta", "ads", "verifica")
    return {"controlli": [{"codice": c, "titolo": f"Titolo {c}", "ok": False if c in rossi else True,
                           "nota": rossi.get(c, "ok"), "prova": f"/soc/registro-log/{c}/"} for c in codici]}


class CalcolaTests(TestCase):
    def test_soglia_e_data_di_inizio(self):
        oggi = date(2026, 12, 3)
        esito = promemoria.calcola(oggi=oggi, semaforo=_semaforo(copia="15 sigilli", ads="nomina non allegata"))
        # La copia aspetta 1 giorno, gli amministratori 3: oggi nessuna voce, ma ricorda da quando sono rossi.
        self.assertEqual(esito["voci"], [])
        self.assertEqual(esito["rossi_dal"], {"copia": "2026-12-03", "ads": "2026-12-03"})
        dopo = promemoria.calcola(oggi=oggi + timedelta(days=1), semaforo=_semaforo(copia="15 sigilli", ads="x"),
                                  rossi_dal=esito["rossi_dal"])
        self.assertEqual([v["codice"] for v in dopo["voci"]], ["copia"])
        self.assertEqual(dopo["voci"][0]["dal"], "2026-12-03")

    def test_punti_con_alert_propri_esclusi_e_verde_azzera(self):
        esito = promemoria.calcola(oggi=date(2026, 12, 3), semaforo=_semaforo(raccolta="ferma", integrita="rotto"))
        self.assertEqual(esito, {"rossi_dal": {}, "voci": []})
        # Tornato verde: la data di inizio sparisce, il prossimo rosso riparte da capo.
        esito = promemoria.calcola(oggi=date(2026, 12, 9), semaforo=_semaforo(), rossi_dal={"copia": "2026-12-01"})
        self.assertEqual(esito["rossi_dal"], {})

    def test_revisione_della_nomina_in_scadenza(self):
        oggi = timezone.localdate()
        AmministratoreSistema.objects.create(nome="Admin Sintetico", account="adm.sint",
                                             prossima_revisione=oggi + timedelta(days=10))
        AmministratoreSistema.objects.create(nome="Admin Lontano", account="adm.lont",
                                             prossima_revisione=oggi + timedelta(days=90))
        voci = promemoria.calcola(oggi=oggi, semaforo=_semaforo())["voci"]
        self.assertEqual(len(voci), 1)
        self.assertIn("Admin Sintetico", voci[0]["nota"])


class SegnalaTests(TestCase):
    def setUp(self):
        self.canale = SecurityNotificationChannel.objects.create(name="Mail IT", channel_type="email",
                                                                 recipients="it@example.test")
        set_setting("registro.promemoria.canali", [self.canale.pk])

    def _esegui(self, semaforo, rossi_dal=None):
        with mock.patch("registro_log.stato.semaforo", return_value=semaforo):
            if rossi_dal is not None:
                stato = promemoria.leggi_stato()
                stato["rossi_dal"] = rossi_dal
                promemoria._salva_stato(stato)
            return promemoria.esegui(forza=True)

    @mock.patch.object(promemoria, "riepilogo_settimanale", return_value=None)  # di lunedì aggiunge una mail
    def test_alert_e_mail_una_volta_poi_chiusura_da_solo(self, _riepilogo):
        ieri = (timezone.localdate() - timedelta(days=2)).isoformat()
        esito = self._esegui(_semaforo(copia="15 sigilli di più di un giorno fa non ancora copiati."), {"copia": ieri})
        self.assertEqual((esito["aperti"], esito["mail"]), (1, 1))
        alert = SecurityAlert.objects.get(title__startswith="Registro accessi da sistemare")
        self.assertIn("Titolo copia", alert.title)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Da sistemare", mail.outbox[0].subject)
        # Un'ora dopo, stesso punto rosso: niente alert né mail in più.
        esito = self._esegui(_semaforo(copia="ancora 15"))
        self.assertEqual((esito["aperti"], esito["mail"]), (0, 0))
        self.assertEqual(len(mail.outbox), 1)
        # Tornato verde: l'alert si chiude da solo.
        esito = self._esegui(_semaforo())
        self.assertEqual(esito["chiusi"], 1)
        alert.refresh_from_db()
        self.assertEqual(alert.status, Status.RESOLVED)

    def test_spento_salva_ma_non_segnala(self):
        set_setting("registro.promemoria.attivo", False)
        esito = self._esegui(_semaforo(chiave="Manca la chiave"))
        self.assertEqual((esito["attivo"], esito["voci"]), (False, 1))
        self.assertFalse(SecurityAlert.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_al_massimo_una_volta_l_ora(self):
        with mock.patch("registro_log.stato.semaforo", return_value=_semaforo()):
            self.assertIsNotNone(promemoria.esegui())
            self.assertIsNone(promemoria.esegui())


class MieAttivitaTests(TestCase):
    def setUp(self):
        promemoria._salva_stato({"attivo": True, "rossi_dal": {"chiave": "2026-12-01"}, "voci": [
            {"codice": "chiave", "titolo": "Sigilli con chiave (HMAC)", "nota": "Manca la chiave sintetica.",
             "url": "/soc/registro-log/archivio/", "dal": "2026-12-01", "scadenza": "2026-12-01", "gravita": "high"}]})

    def test_voce_per_chi_configura_il_soc(self):
        user = get_user_model().objects.create(username="it_sint", is_staff=True, is_superuser=True)
        self.client.force_login(user)
        r = self.client.get(reverse("mie_attivita"))
        self.assertContains(r, "Registro accessi da mettere a norma")
        self.assertContains(r, "Manca la chiave sintetica.")

    def test_nessuna_voce_per_chi_non_configura(self):
        user = get_user_model().objects.create(username="op_sint")
        self.assertIsNone(promemoria.voci_mie_attivita(user))
