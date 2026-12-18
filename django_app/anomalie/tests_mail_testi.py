"""Testi delle mail delle anomalie: numero dell'OP, compiti senza risposta, solleciti in orario. Dati sintetici."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from anomalie import avvisi, flusso
from anomalie.codice import etichetta_op, senza_doppio_op
from anomalie.mail_action_service import send_and_log_email
from anomalie.mail_log_models import AnomalieEmailLog
from automazioni.event_notifications import ANOMALIE_MAIL_FLUSSI, codice_flusso_anomalie

OP = "OP/2026/2140"


class NumeroOpTests(SimpleTestCase):
    def test_op_una_volta_sola(self):
        self.assertEqual(senza_doppio_op("2 anomalie dell'OP OP/2026/2140"), "2 anomalie dell'OP/2026/2140")
        self.assertEqual(senza_doppio_op("OP OG/2026/7: fatto"), "OG/2026/7: fatto")
        self.assertEqual(etichetta_op(OP), OP)
        self.assertEqual(etichetta_op("2140"), "OP 2140")

    def test_il_resto_non_cambia(self):
        for testo in ("1 OP da controllare", "OP 2140", "/gestione-anomalie?op=OP/2026/2140", "STOP OP/2026/1", ""):
            self.assertEqual(senza_doppio_op(testo), testo)
        self.assertEqual(senza_doppio_op(None), "")

    def test_notifica(self):
        with patch("core.notifiche.invia_notifica") as invia:
            avvisi.invia_notifica(legacy_user_id=5, tipo="x", messaggio=f"OP {OP}: da fare", url_azione="/a")
        invia.assert_called_once_with(legacy_user_id=5, tipo="x", messaggio=f"{OP}: da fare", url_azione="/a")


class InvioTests(TestCase):
    def _invia(self, **k):
        return send_and_log_email(kind="altro", subject=f"OP {OP}", body_text=f"dell'OP {OP}", body_html=f"<p>OP {OP}</p>",
                                  to=["a@example.test"], **k)

    def test_uscita_unica_pulisce_oggetto_e_corpi(self):
        _ok, riga = self._invia()
        self.assertEqual(mail.outbox[0].subject, OP)
        self.assertEqual((riga.subject, riga.body_text, riga.body_html), (OP, f"dell'{OP}", f"<p>{OP}</p>"))

    def test_reinvia_rispedisce_il_messaggio_com_era(self):
        _ok, riga = self._invia()
        mail.outbox.clear()
        self._invia(resend_of=riga)
        self.assertEqual(mail.outbox[0].subject, f"OP {OP}")


class CompitoTests(TestCase):
    def _mail(self, sollecito=False, **k):
        c = SimpleNamespace(**{**dict(pk=1, anomalia_id=751, cosa="Rimisurare", assegnato_legacy_id=5, assegnato_nome="Demo",
                                      creato_da_display="Capo Esempio", creato_da_legacy_id=6, scadenza=None, origine="", esito=""), **k})
        with patch("anomalie.automazioni_service.contatto_operatore", return_value=("p@example.test", "Demo")), \
                patch("anomalie.flusso._invia_notifica"):
            flusso.avvisa_compito(c, op_id=OP, row={"seriale": "S1", "descrizione": "Bava"}, sollecito=sollecito)
        m = mail.outbox[-1]
        return m.subject, m.body + m.alternatives[0][0]

    def test_senza_risposta_non_la_nomina(self):
        _ogg, corpo = self._mail()
        self.assertNotIn("risposta", corpo.lower().replace("non rispondere", ""))
        self.assertIn("Rimisurare", corpo)

    def test_con_risposta_dice_di_chi_e_l_esito(self):
        _ogg, corpo = self._mail(origine="cliente", esito="rilavora")
        self.assertIn("dopo la risposta del cliente", corpo)

    def test_sollecito_dice_che_e_in_ritardo(self):
        ogg, corpo = self._mail(sollecito=True, scadenza=timezone.localdate())
        self.assertIn("SOLLECITO", ogg)
        self.assertIn("è in ritardo", corpo)


class SollecitiInOrarioTests(TestCase):
    def _gira(self, quando):
        from anomalie.tasks import run_anomalie_escalation

        with patch("anomalie.flusso.solleciti", return_value={}) as s, \
                patch("django.utils.timezone.localtime", return_value=timezone.make_aware(quando)), \
                patch("anomalie.mail_action_service._fetch_op_da_controllare", side_effect=RuntimeError):
            run_anomalie_escalation()
        return s.called

    def test_solo_giorni_e_ore_di_lavoro(self):
        self.assertTrue(self._gira(datetime(2026, 12, 18, 8, 5)))  # venerdì mattina
        self.assertFalse(self._gira(datetime(2026, 12, 18, 0, 5)))
        self.assertFalse(self._gira(datetime(2026, 12, 18, 18, 5)))
        self.assertFalse(self._gira(datetime(2026, 12, 19, 10, 5)))  # sabato


class TipiDiMailTests(SimpleTestCase):
    def test_ogni_tipo_spedito_e_censito(self):
        """Un tipo non censito finisce in «altre mail» e non si può spegnere da solo."""
        import re
        from pathlib import Path

        cartella = Path(flusso.__file__).parent
        tipi = set()
        for f in cartella.glob("*.py"):
            if not f.name.startswith("test"):
                for riga in re.findall(r'kind="[a-z_]+"(?: if \w+ else "[a-z_]+")?', f.read_text(encoding="utf-8")):
                    tipi |= set(re.findall(r'"([a-z_]+)"', riga))
        tipi -= {"event", "schedule", "altro", "alert_admin"}
        self.assertIn("compito_sollecito", tipi)
        self.assertEqual(tipi - {k for k, *_ in ANOMALIE_MAIL_FLUSSI}, set())
        self.assertEqual(tipi - set(AnomalieEmailLog.Kind.values), set())
        self.assertEqual(codice_flusso_anomalie("compito_fatto"), "anomalie_mail_compito_fatto")
