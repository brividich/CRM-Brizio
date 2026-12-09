"""Mail «Nuovo carico RENTRI» ai referenti: solo tipo C, destinatari da Impostazioni RENTRI. Dati sintetici."""
import datetime

from django.core import mail
from django.test import TestCase, override_settings

from rentri.models import RegistroRifiuti, RentriImpostazioni

from . import services
from .models import AutomationRule

REGOLA = "rentri-carico-email-referenti"


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="noreply@example.com",
    SITE_URL="https://hub.example.com",
    LEGACY_AUTH_ENABLED=False,
)
class RentriMailCaricoTests(TestCase):
    def setUp(self):
        cfg = RentriImpostazioni.get_singleton()
        cfg.responsabile_email = "resp@example.com"
        cfg.responsabili = [
            {"nome": "Ref Uno", "email": "ref1@example.com"},
            {"nome": "Doppio", "email": "RESP@example.com"},
        ]
        cfg.save()
        self.rule = AutomationRule.objects.get(code=REGOLA)

    def _payload(self, tipo):
        mov = RegistroRifiuti.objects.create(
            tipo=tipo, codice="15 01 06", data=datetime.date(2026, 12, 1), quantita=12, unita="kg",
            id_registrazione="2026/999", inserito_da="Operatore Prova",
        )
        return {"id": mov.pk, "tipo": tipo, "codice": "15 01 06", "quantita": 12,
                "id_registrazione": "2026/999", "data": "2026-12-01", "inserito_da": "Operatore Prova"}

    def test_regola_creata_attiva(self):
        self.assertEqual((self.rule.source_code, self.rule.operation_type), ("rentri", "insert"))
        self.assertTrue(self.rule.is_active)
        self.assertFalse(self.rule.is_draft)

    def test_carico_manda_mail_ai_referenti(self):
        services.run_rule(self.rule, self._payload("C"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].to), ["ref1@example.com", "resp@example.com"])
        self.assertIn("2026/999", mail.outbox[0].subject)
        self.assertIn("12 kg", mail.outbox[0].body)
        self.assertIn("/rentri/", mail.outbox[0].body)

    def test_scarico_nessuna_mail(self):
        services.run_rule(self.rule, self._payload("O"))
        self.assertEqual(len(mail.outbox), 0)
