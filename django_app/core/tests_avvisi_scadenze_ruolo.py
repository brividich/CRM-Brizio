"""Ruolo del portale «Nessun avviso di scadenza» (core.permessi.avvisi_scadenze). Dati sintetici."""
from __future__ import annotations

from django.core import mail
from django.test import TestCase, override_settings

from core.email_utils import send_hub_mail
from core.models import AccessGroup, Notifica
from core.notifiche import invia_notifica
from core.permessi.avvisi_scadenze import legacy_senza_avvisi, togli_senza_avvisi, utente_senza_avvisi
from core.tests_permessi import PersoneMixin, ensure_anagrafica_table


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RuoloSenzaAvvisiScadenzeTests(PersoneMixin, TestCase):
    def setUp(self):
        ensure_anagrafica_table()
        self.direzione = AccessGroup.objects.create(code="test-direzione-sa", label="Direzione (test)",
                                                    vede_tutto=True, senza_avvisi_scadenze=True)
        self.altro = AccessGroup.objects.create(code="test-qualita-sa", label="Qualità (test)")
        self.user_dir, self.leg_dir = self.persona("Direttore Sintetico", ruoli=["test-direzione-sa"])
        self.user_q, self.leg_q = self.persona("Qualità Sintetica", ruoli=["test-qualita-sa"])

    def test_ruolo_riconosciuto(self):
        self.assertTrue(legacy_senza_avvisi(self.leg_dir.id))
        self.assertTrue(utente_senza_avvisi(self.ricarica(self.user_dir)))
        self.assertFalse(legacy_senza_avvisi(self.leg_q.id))
        self.assertFalse(utente_senza_avvisi(self.ricarica(self.user_q)))

    def test_togli_destinatari(self):
        tenuti, tolti = togli_senza_avvisi([self.leg_dir.email, self.leg_q.email, "esterno@example.test"])
        self.assertEqual(tenuti, [self.leg_q.email, "esterno@example.test"])
        self.assertEqual(tolti, [self.leg_dir.email])

    def test_mail_scadenza_senza_direzione(self):
        send_hub_mail("[SCADENZA] prova", "testo", [self.leg_dir.email, self.leg_q.email],
                      cc=[self.leg_dir.email], avviso_scadenza=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.leg_q.email])
        self.assertEqual(mail.outbox[0].cc, [])

    def test_mail_scadenza_solo_direzione_non_parte(self):
        self.assertEqual(send_hub_mail("[SCADENZA] prova", "testo", [self.leg_dir.email], avviso_scadenza=True), 0)
        self.assertEqual(mail.outbox, [])

    def test_altre_mail_invariate(self):
        send_hub_mail("Approvazione", "testo", [self.leg_dir.email])
        self.assertEqual(mail.outbox[0].to, [self.leg_dir.email])

    def test_ruolo_spento_non_toglie(self):
        AccessGroup.objects.filter(pk=self.direzione.pk).update(senza_avvisi_scadenze=False)
        send_hub_mail("[SCADENZA] prova", "testo", [self.leg_dir.email], avviso_scadenza=True)
        self.assertEqual(mail.outbox[0].to, [self.leg_dir.email])

    def test_notifiche_in_app(self):
        invia_notifica(self.leg_dir.id, "visita_scadenza", "Visita in scadenza")
        invia_notifica(self.leg_dir.id, "generico", "Altro avviso")
        invia_notifica(self.leg_q.id, "visita_scadenza", "Visita in scadenza")
        self.assertEqual(list(Notifica.objects.filter(legacy_user_id=self.leg_dir.id).values_list("tipo", flat=True)),
                         ["generico"])
        self.assertTrue(Notifica.objects.filter(legacy_user_id=self.leg_q.id, tipo="visita_scadenza").exists())
