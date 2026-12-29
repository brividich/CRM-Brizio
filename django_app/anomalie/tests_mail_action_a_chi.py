"""Pagina «Rispondi» del link mail: script valido e «A chi chiedi le informazioni?». Dati sintetici."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import timedelta
from unittest import skipUnless
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anomalie import mail_action_views as mv
from anomalie import views as av
from anomalie.mail_action_models import AnomaliaActionLog, AnomaliaMailActionToken
from anomalie.quality_models import AnomaliaSchedaQualita

OP = "OP/2026/0993"
INFO = "In attesa di ulteriori informazioni"


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class AChiChiedoTests(TestCase):
    def setUp(self):
        self.riga = {"id": 701, "descrizione": "Quota di prova", "avanzamento": "In attesa", "note_capocommessa": "",
                     "seriale": "LCN00001", "ex_op_nominativo": OP, "chiudere": 0, "aprire_rdc": 1, "created_by_user_id": 9}
        self.token = AnomaliaMailActionToken.objects.create(
            recipient_email="cc@example.local", recipient_display="Rossi Mario", recipient_legacy_user_id=5, op_id=OP,
            anomalie_ids=[701], anomalie_snapshot=[], action="aggiorna_avanzamento",
            expires_at=timezone.now() + timedelta(hours=48))
        self.referenti = []
        self.scheda = AnomaliaSchedaQualita.objects.create(anomalia_id=701, op_titolo=OP)

        def _scrivi(**kw):
            self.riga["avanzamento"] = kw["nuovo_avanzamento"] or self.riga["avanzamento"]
            return True

        for p in (patch.object(mv, "_load_anomalie_live_by_op", side_effect=lambda op: [dict(self.riga)]),
                  patch.object(mv, "_apply_action_to_anomalia", side_effect=_scrivi),
                  patch.object(av, "_capo_car_di_op", return_value=("ROSSI MARIO", "VERDI ANNA")),
                  patch.object(av, "_load_anomalie_lists", side_effect=lambda: {"referenti_rdc": self.referenti}),
                  patch("anomalie.qualita_views._riga", side_effect=lambda i: dict(self.riga)),
                  patch("anomalie.qualita_service.sync_da_anomalia"),
                  patch("anomalie.mail_action_service.send_anomalie_update_confirmation"),
                  patch("anomalie.automazioni_service.prepara_decisioni_operatore", return_value=[])):
            p.start()
            self.addCleanup(p.stop)
        avvisa = patch("anomalie.incaricati.avvisa", return_value={"email": True})
        self.avvisa = avvisa.start()
        self.addCleanup(avvisa.stop)
        self.url = reverse("anomalie_mail_action", kwargs={"token": self.token.token})

    def _invia(self, **campi):
        riga = {"avanzamento": INFO, "note": "Da ricontrollare", "aprire_rdc": True, **campi}
        r = self.client.post(self.url, {"aggiornamenti_json": json.dumps({"701": riga})})
        self.scheda.refresh_from_db()
        return r

    @skipUnless(shutil.which("node"), "serve Node per controllare lo script")
    def test_script_della_pagina_valido(self):
        html = self.client.get(self.url).content.decode()
        script = "\n;\n".join(re.findall(r"<script>(.*?)</script>", html, re.S))
        self.assertIn("function salvaIndividuale", script)
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "pagina.js")
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(script)
            esito = subprocess.run(["node", "--check", f], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(esito.returncode, 0, esito.stderr)

    def test_la_pagina_propone_solo_ruoli(self):
        r = self.client.get(self.url)
        self.assertContains(r, "A chi chiedi le informazioni?")
        self.assertContains(r, 'value="ruolo:controllore"')
        self.assertNotContains(r, "persona:")

    def test_senza_scelta_non_salva_e_il_link_resta_valido(self):
        for campi in ({}, {"passa_a": ""}, {"passa_a": "persona:42"}):
            self.assertContains(self._invia(**campi), "scegli a chi chiedi le informazioni", status_code=400)
        self.token.refresh_from_db()
        self.assertFalse(self.token.is_used)
        self.assertEqual(self.riga["avanzamento"], "In attesa")

    def test_con_la_scelta_passa_e_avvisa(self):
        self.assertEqual(self._invia(passa_a="ruolo:controllore").status_code, 302)
        self.assertEqual((self.scheda.passa_a, self.scheda.passa_a_avanzamento), ("ruolo:controllore", INFO))
        self.assertEqual(self.avvisa.call_args.kwargs["persona_id"], 9)
        self.assertTrue(AnomaliaActionLog.objects.filter(anomalia_id=701, action="passa_a").exists())

    def test_dalla_qualita_torna_al_capocommessa_senza_scelta(self):
        self.referenti = ["Bianchi Anna"]
        AnomaliaMailActionToken.objects.filter(pk=self.token.pk).update(recipient_display="Bianchi Anna")
        self.assertEqual(self._invia().status_code, 302)
        self.assertEqual(self.scheda.passa_a, "")

    def test_altri_avanzamenti_come_prima(self):
        self.assertEqual(self._invia(avanzamento="Azione di recupero").status_code, 302)
        self.assertEqual(self.scheda.passa_a, "")
