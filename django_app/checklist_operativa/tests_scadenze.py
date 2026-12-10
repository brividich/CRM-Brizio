"""«Da fare il:» delle voci: promemoria alle 7, sollecito 1 ora dopo, ALLARME 4 ore dopo (n.80-81). Dati sintetici."""
from __future__ import annotations

import datetime as dt
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.models import Notifica, Profile, UserOnboarding

from . import scadenze
from .models import ChecklistImpostazioni, ChiusuraEvento, ChiusuraInvio, ChiusuraVoce

User = get_user_model()
TZ = timezone.get_current_timezone()


def _alle(giorno: dt.date, ore: int, minuti: int = 0):
    return timezone.make_aware(dt.datetime.combine(giorno, dt.time(ore, minuti)), TZ)


def _persona(username, nome, cognome, email=""):
    user = User.objects.create_user(username=username, password="pass12345")
    UserOnboarding.objects.create(user=user, completed=True)
    UtenteLegacy.objects.create(id=user.id, nome=username, email=f"{username}@example.local", password="x")
    dip = AnagraficaDipendente.objects.create(nome=nome, cognome=cognome, utente_id=user.id, email_notifica=email)
    return user, dip


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, DEFAULT_FROM_EMAIL="noreply@example.com",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ScadenzeVociTests(TestCase):
    SABATO = dt.date(2026, 12, 19)

    def setUp(self):
        self.user, self.resp = _persona("sc-resp", "Mario", "Rossi", "mario.rossi@example.com")
        _, self.vice = _persona("sc-vice", "Luca", "Bianchi", "luca.bianchi@example.com")
        self.creatore = User.objects.create_user(username="sc-crea", password="x", email="crea@example.com")
        self.evento = ChiusuraEvento.objects.create(nome="Chiusura demo", data_inizio=dt.date(2026, 12, 20), creato_da=self.creatore)
        self.voce = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Aprire il cancello",
                                                responsabile=self.resp, da_fare_il=self.SABATO, entro_le=dt.time(8, 0))
        self.voce.vice_responsabili.add(self.vice)

    def _giro(self, ore, minuti=0):
        return scadenze.controlla(_alle(self.SABATO, ore, minuti))

    def test_valori_di_serie(self):
        cfg = ChecklistImpostazioni.carica()
        self.assertEqual(cfg.ora_promemoria, dt.time(7, 0))
        self.assertEqual(cfg.sollecito_dopo_min, 60)   # sollecito 1 ora dopo l'orario
        self.assertEqual(cfg.allarme_dopo_min, 240)    # ALLARME 4 ore dopo l'orario
        self.assertEqual(cfg.allarme_ripeti_min, 30)
        self.assertEqual(cfg.allarme_max, 8)

    def test_promemoria_alle_7_poi_sollecito_dopo_1_ora_poi_allarme_dopo_4_ore(self):
        self.assertEqual(self._giro(6, 50)["promemoria"], 0)
        self.assertEqual(self._giro(7, 0), {"promemoria": 1, "solleciti": 0, "allarmi": 0})
        self.assertEqual(self._giro(7, 10)["promemoria"], 0)  # una volta sola
        self.assertEqual(self._giro(8, 50)["solleciti"], 0)  # orario + 50 min: niente
        self.assertEqual(self._giro(9, 0), {"promemoria": 0, "solleciti": 1, "allarmi": 0})
        self.assertEqual(self._giro(11, 50)["allarmi"], 0)  # orario + 3 h 50: ancora niente allarme
        self.assertEqual(self._giro(12, 0), {"promemoria": 0, "solleciti": 0, "allarmi": 1})
        tipi = list(ChiusuraInvio.objects.filter(evento=self.evento).values_list("tipo", flat=True))
        self.assertIn(ChiusuraInvio.TIPO_VOCE_PROMEMORIA, tipi)
        self.assertIn(ChiusuraInvio.TIPO_VOCE_SOLLECITO, tipi)
        self.assertIn(ChiusuraInvio.TIPO_ALLARME, tipi)

    def test_allarme_a_responsabile_vice_e_creatore_con_fascia_rossa_e_notifica_rossa(self):
        self._giro(12, 0)
        allarme = [m for m in mail.outbox if m.subject.startswith("[ALLARME]")]
        self.assertEqual(len(allarme), 1)
        self.assertEqual(set(allarme[0].to), {"mario.rossi@example.com", "luca.bianchi@example.com", "crea@example.com"})
        html = allarme[0].alternatives[0][0]
        self.assertIn("ALLARME: voce della checklist non confermata", html)
        self.assertIn(scadenze.ROSSO, html)
        self.assertTrue(Notifica.objects.filter(legacy_user_id=self.user.id, tipo="checklist_allarme").exists())

    def test_allarme_si_ripete_ogni_30_minuti_fino_al_massimo(self):
        cfg = ChecklistImpostazioni.carica()
        cfg.allarme_max = 2
        cfg.save()
        self.assertEqual(self._giro(12, 0)["allarmi"], 1)
        self.assertEqual(self._giro(12, 20)["allarmi"], 0)
        self.assertEqual(self._giro(12, 30)["allarmi"], 1)
        self.assertEqual(self._giro(13, 30)["allarmi"], 0)  # massimo raggiunto
        self.voce.refresh_from_db()
        self.assertEqual(self.voce.allarmi_n, 2)

    def test_voce_confermata_niente_sollecito_ne_allarme(self):
        self.voce.conferma(self.resp)
        self.assertEqual(self._giro(12, 0), {"promemoria": 0, "solleciti": 0, "allarmi": 0})

    def test_soglie_modificabili(self):
        cfg = ChecklistImpostazioni.carica()
        cfg.sollecito_dopo_min, cfg.allarme_dopo_min = 30, 90
        cfg.save()
        self.assertEqual(self._giro(8, 30)["solleciti"], 1)
        self.assertEqual(self._giro(9, 30)["allarmi"], 1)

    def test_senza_ora_vale_l_ora_delle_impostazioni(self):
        self.voce.entro_le = None
        self.voce.save()
        self.assertEqual(timezone.localtime(self.voce.scadenza()).time(), dt.time(12, 0))

    def test_teams_e_canale_agganciato_ricevono_l_allarme(self):
        ricevuti = []

        def aggancio(sender, voce, oggetto, testo, indirizzi, **kw):
            ricevuti.append((voce.pk, oggetto, sorted(indirizzi)))

        scadenze.allarme_voce.connect(aggancio, weak=False)
        try:
            with mock.patch.object(scadenze, "_teams", return_value=3) as teams:
                self._giro(12, 0)
        finally:
            scadenze.allarme_voce.disconnect(aggancio)
        self.assertEqual(teams.call_count, 1)
        self.assertEqual(len(ricevuti), 1)
        self.assertIn("crea@example.com", ricevuti[0][2])

    def test_telegram_solo_se_acceso_e_senza_nomi_di_persone(self):
        with mock.patch("core.telegram.invia", return_value=(True, "")) as invia:
            self._giro(12, 0)
            self.assertEqual(invia.call_count, 0)  # spento di serie
            cfg = ChecklistImpostazioni.carica()
            cfg.telegram_attivo = True
            cfg.save()
            self._giro(12, 30)
        self.assertEqual(invia.call_count, 1)
        testo = invia.call_args[0][0]
        self.assertIn("Aprire il cancello", testo)
        self.assertNotIn("Rossi", testo)
        self.assertNotIn("Bianchi", testo)

    def test_striscia_rossa_in_tutte_le_pagine_finche_non_e_confermata(self):
        ieri = timezone.localdate() - dt.timedelta(days=1)
        self.voce.da_fare_il = ieri
        self.voce.save()
        scadenze.controlla(_alle(ieri, 23, 59))
        Profile.objects.get_or_create(user=self.user, defaults={"legacy_user_id": self.user.id})
        self.client.force_login(self.user)
        r = self.client.get(reverse("checklist_operativa:gestione") + f"?evento={self.evento.pk}")
        self.assertEqual(r.status_code, 200, r.get("Location"))
        self.assertContains(r, "hub-allarme-striscia")
        self.assertContains(r, "co-row--allarme")
        self.voce.conferma(self.resp)
        r = self.client.get(reverse("checklist_operativa:gestione") + f"?evento={self.evento.pk}")
        self.assertNotContains(r, "hub-allarme-striscia")

    def test_annota_rosso_dopo_l_orario(self):
        [v] = scadenze.annota([self.voce], adesso=_alle(self.SABATO, 7, 0))
        self.assertEqual(v.stato_scadenza, "oggi")
        [v] = scadenze.annota([self.voce], adesso=_alle(self.SABATO, 8, 1))
        self.assertEqual(v.stato_scadenza, "ritardo")


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class DaFareIlPaginaTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="sc-admin", password="pass12345")
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.evento = ChiusuraEvento.objects.create(nome="Chiusura pagina", data_inizio=dt.date(2026, 12, 24))
        self.voce = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Chiudere il gas")
        self.client.force_login(self.admin)

    def test_salva_e_togli_data_e_azzera_gli_avvisi(self):
        self.voce.allarmi_n = 3
        self.voce.save()
        url = reverse("checklist_operativa:voce_da_fare", args=[self.evento.pk, self.voce.pk])
        r = self.client.post(url, {"da_fare_il": "2026-12-23", "entro_le": "17:30"})
        self.assertEqual(r.status_code, 302)
        self.voce.refresh_from_db()
        self.assertEqual((self.voce.da_fare_il, self.voce.entro_le, self.voce.allarmi_n),
                         (dt.date(2026, 12, 23), dt.time(17, 30), 0))
        self.client.post(url, {"azione": "togli"})
        self.voce.refresh_from_db()
        self.assertIsNone(self.voce.da_fare_il)

    def test_scheda_evento_voce_scaduta_in_rosso_e_vista_per_giorno(self):
        self.voce.da_fare_il = timezone.localdate() - dt.timedelta(days=1)
        self.voce.save()
        url = reverse("checklist_operativa:evento_detail", args=[self.evento.pk])
        r = self.client.get(url)
        self.assertContains(r, "co-row--ritardo")
        self.assertContains(r, "In ritardo")
        self.assertContains(r, "ALLARME 240 minuti dopo")
        r = self.client.get(url + "?vista=giorno")
        self.assertContains(r, "Da fare il ")
        self.assertContains(r, 'id="co-scad-dlg"')

    def test_impostazioni_salvano_e_validano(self):
        url = reverse("checklist_operativa:avvisi_scadenze")
        dati = {"scadenze_attive": "on", "ora_promemoria": "07:00", "ora_se_manca": "12:00", "sollecito_dopo_min": "60",
                "allarme_dopo_min": "30", "allarme_ripeti_min": "30", "allarme_max": "8", "allarme_indirizzi": ""}
        r = self.client.post(url, dati)
        self.assertContains(r, "L&#x27;allarme deve partire dopo il sollecito.")
        dati["allarme_dopo_min"] = "300"
        r = self.client.post(url, dati)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ChecklistImpostazioni.carica().allarme_dopo_min, 300)

    def test_pagina_impostazioni_vietata_a_chi_non_gestisce(self):
        normale = User.objects.create_user(username="sc-norm", password="x")
        UserOnboarding.objects.create(user=normale, completed=True)
        self.client.force_login(normale)
        r = self.client.get(reverse("checklist_operativa:avvisi_scadenze"))
        self.assertEqual(r.status_code, 403)
