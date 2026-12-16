"""Mail unica «anomalie affidate a te»: coda per persona e OP con attesa di 10 minuti."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from anomalie import incaricati as inc
from anomalie.quality_models import AnomaliaAffidataInAttesa, AnomaliaIncaricato

OP_A = "OP/2026/9001"
OP_B = "OP/2026/9002"


class MailAffidateTests(TestCase):
    def setUp(self):
        self.inviate = []
        self._p = [
            patch("anomalie.incaricati._invia_notifica"),
            patch("anomalie.automazioni_service.contatto_operatore",
                  side_effect=lambda uid: (f"p{uid}@example.invalid", f"PERSONA {uid}")),
            patch("anomalie.automazioni_service.op_portal_link", return_value="https://hub.example.invalid/x"),
            patch("anomalie.automazioni_service._send", side_effect=lambda **kw: self.inviate.append(kw) or True),
        ]
        for p in self._p:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._p])

    def _affida(self, anomalia_id, op=OP_A, persona=7, ruolo="cc"):
        AnomaliaIncaricato.objects.update_or_create(anomalia_id=anomalia_id, ruolo=ruolo,
                                                    defaults={"legacy_user_id": persona, "nome": "X"})
        return inc.avvisa(anomalia_id=anomalia_id, op_id=op, ruolo=ruolo, persona_id=persona,
                          chi="CAPO TEST", seriale=f"SN{anomalia_id}", descrizione="Graffio")

    def test_affidata_va_in_coda_senza_mail_subito(self):
        esito = self._affida(751)
        self.assertTrue(esito["mail_in_coda"])
        self.assertEqual(esito["minuti"], 10)
        self.assertEqual(self.inviate, [])
        self.assertEqual(AnomaliaAffidataInAttesa.objects.filter(inviato_il__isnull=True).count(), 1)

    def test_quattro_affidate_una_mail_dopo_dieci_minuti_di_quiete(self):
        for a in (751, 756, 758, 759):
            self._affida(a)
        ora = timezone.now()
        self.assertEqual(inc.invia_affidate_in_attesa(now=ora + timedelta(minutes=9))["inviate"], 0)
        out = inc.invia_affidate_in_attesa(now=ora + timedelta(minutes=11))
        self.assertEqual((out["inviate"], out["anomalie"]), (1, 4))
        self.assertEqual(len(self.inviate), 1)
        mail = self.inviate[0]
        self.assertEqual(mail["subject"], f"[Novicrom Hub] OP {OP_A} — 4 anomalie affidate a te")
        self.assertIn("AN-00759", "\n".join(mail["lines"]))
        self.assertEqual(inc.invia_affidate_in_attesa(now=ora + timedelta(minutes=30))["inviate"], 0)

    def test_nuova_affidata_fa_ripartire_l_attesa(self):
        self._affida(751)
        AnomaliaAffidataInAttesa.objects.update(creato_il=timezone.now() - timedelta(minutes=8))
        self._affida(756)
        self.assertEqual(inc.invia_affidate_in_attesa(now=timezone.now() + timedelta(minutes=3))["inviate"], 0)

    def test_una_sola_affidata_tiene_l_oggetto_di_prima(self):
        self._affida(751)
        inc.invia_affidate_in_attesa(now=timezone.now() + timedelta(minutes=11))
        self.assertEqual(self.inviate[0]["subject"], f"[Novicrom Hub] OP {OP_A} — AN-00751 affidata a te")

    def test_op_diversi_una_mail_per_op(self):
        self._affida(751, op=OP_A)
        self._affida(800, op=OP_B)
        out = inc.invia_affidate_in_attesa(now=timezone.now() + timedelta(minutes=11))
        self.assertEqual(out["inviate"], 2)
        self.assertEqual(sorted(m["op_id"] for m in self.inviate), [OP_A, OP_B])

    def test_riaffidata_ad_altri_prima_dell_invio_non_parte(self):
        self._affida(751, persona=7)
        self._affida(756, persona=7)
        self._affida(756, persona=8)
        out = inc.invia_affidate_in_attesa(now=timezone.now() + timedelta(minutes=11))
        self.assertEqual(out["saltate"], 1)
        per = {m["to"][0]: m for m in self.inviate}
        self.assertIn("AN-00751", per["p7@example.invalid"]["subject"])
        self.assertIn("AN-00756", per["p8@example.invalid"]["subject"])

    def test_passa_a_non_richiede_incarico_registrato(self):
        inc.avvisa(anomalia_id=900, op_id=OP_A, ruolo="controllore", persona_id=7, chi="CAPO TEST",
                   verifica_incarico=False)
        self.assertEqual(inc.invia_affidate_in_attesa(now=timezone.now() + timedelta(minutes=11))["inviate"], 1)

    def test_invio_fallito_ritenta_poi_abbandona(self):
        self._affida(751)
        dopo = timezone.now() + timedelta(minutes=11)
        with patch("anomalie.automazioni_service._send", return_value=False):
            for _ in range(inc.MAX_TENTATIVI_MAIL - 1):
                self.assertEqual(inc.invia_affidate_in_attesa(now=dopo)["fallite"], 1)
            self.assertEqual(inc.invia_affidate_in_attesa(now=dopo)["abbandonate"], 1)
        self.assertFalse(AnomaliaAffidataInAttesa.objects.filter(inviato_il__isnull=True).exists())
