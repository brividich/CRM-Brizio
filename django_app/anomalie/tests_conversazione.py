"""Conversazione delle anomalie: messaggi, note interne, non letti, accessi. Dati sintetici."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import RequestFactory, TestCase

from anomalie import conversazione as cv
from anomalie.conversazione_models import AnomaliaLettura, AnomaliaMessaggio
from anomalie.mail_action_models import AnomaliaActionLog
from anomalie.quality_models import AnomaliaRichiestaInfo
from anomalie.tests_rdc_attesa import _COLS, OP, _TabellaAnomalieMixin, _fetch_sqlite

User = get_user_model()


def _anomalie_op(op_id):
    return _fetch_sqlite("SELECT id, seriale, descrizione, chiudere FROM anomalie "
                         "WHERE LOWER(ex_op_nominativo) = %s ORDER BY id", [str(op_id).strip().lower()])


class ConversazioneTests(_TabellaAnomalieMixin, TestCase):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cur:
            cur.execute("INSERT INTO anomalie (ex_op_nominativo, seriale, descrizione, chiudere, avanzamento) "
                        "VALUES (%s, 'LCN00010', 'Bava', 0, 'In attesa')", [OP])
            self.aid2 = cur.lastrowid
            cur.execute("INSERT INTO anomalie (ex_op_nominativo, seriale, descrizione, chiudere, avanzamento) "
                        "VALUES ('OP/2026/0999', 'LCN00011', 'Altro OP', 0, 'In attesa')")
            self.aid_altro = cur.lastrowid
        self.mario = User.objects.create_user(username="cc.chat", password="pass12345", first_name="Capo", last_name="Uno")
        self.qualita = User.objects.create_user(username="qa.chat", password="pass12345", first_name="Qualita", last_name="Uno")
        self.visibile = patch("anomalie.views._can_view_anomalie_for_op", return_value=True)
        self._p2 = [
            patch("anomalie.incaricati.anomalie_op", side_effect=_anomalie_op),
            patch("anomalie.qualita_views.legacy_table_columns", return_value=_COLS),
            patch("anomalie.conversazione.puo_decisione_qualita", side_effect=lambda r: r.user == self.qualita),
            patch("anomalie.conversazione.ruoli_risposta",
                  side_effect=lambda r, row: ["qualita"] if r.user == self.qualita else ["cc"]),
            self.visibile,
        ]
        for p in self._p2:
            p.start()

    def tearDown(self):
        for p in self._p2:
            p.stop()
        super().tearDown()

    def _get(self, user, op=OP):
        request = RequestFactory().get("/api/anomalie/conversazione", data={"op_id": op})
        request.user = user
        r = cv.api_conversazione(request)
        return r.status_code, json.loads(r.content)

    def _scrivi(self, user, **dati):
        request = RequestFactory().post("/api/anomalie/conversazione/messaggio", data=dati)
        request.user = user
        r = cv.api_messaggio(request)
        return r.status_code, json.loads(r.content)

    def _letto(self, user, letti, op=OP):
        request = RequestFactory().post("/x", data=json.dumps({"op_id": op, "letti": letti}),
                                        content_type="application/json")
        request.user = user
        r = cv.api_letto(request)
        return r.status_code, json.loads(r.content).get("segnati")

    def test_messaggio_su_anomalia_e_generale(self):
        self.assertEqual(self._scrivi(self.mario, anomalia_id=self.aid, testo="Pezzo fermo")[0], 200)
        self.assertEqual(self._scrivi(self.mario, op_id=OP, testo="Consegna venerdì")[0], 200)
        stato, d = self._get(self.qualita, OP.lower())
        self.assertEqual(stato, 200)
        self.assertEqual([t["anomalia_id"] for t in d["threads"]], [None, self.aid, self.aid2])
        msg = [(v["anomalia_id"], v["testo"], v["ruolo"], v["nuovo"]) for v in d["voci"] if v["tipo"] == "msg"]
        self.assertEqual(msg, [(self.aid, "Pezzo fermo", "capocommessa", True), (None, "Consegna venerdì", "", True)])
        self.assertEqual(d["non_letti"], 2)
        # I propri messaggi non sono mai «non letti».
        self.assertEqual(self._get(self.mario)[1]["non_letti"], 0)

    def test_altro_op_non_si_mescola(self):
        self._scrivi(self.mario, anomalia_id=self.aid_altro, testo="Altro")
        self._scrivi(self.mario, op_id="OP/2026/0999", testo="Generale altro")
        self.assertEqual([v for v in self._get(self.qualita)[1]["voci"] if v["tipo"] == "msg"], [])

    def test_note_interne_solo_alla_qualita(self):
        self.assertEqual(self._scrivi(self.mario, anomalia_id=self.aid, testo="x", interno="1")[0], 403)
        self.assertEqual(self._scrivi(self.qualita, anomalia_id=self.aid, testo="Valutare NC", interno="1")[0], 200)
        altra = User.objects.create_user(username="qa2.chat", password="pass12345")
        with patch("anomalie.conversazione.puo_decisione_qualita", side_effect=lambda r: r.user == altra):
            self.assertEqual(self._get(altra)[1]["non_letti"], 1)
            _, d = self._get(self.mario)
        self.assertNotIn("Valutare NC", json.dumps(d))
        self.assertEqual((d["non_letti"], d["note_interne"]), (0, False))
        # Né nel registro attività, che vede chi vede l'OP.
        self.assertFalse(AnomaliaActionLog.objects.filter(note__contains="Valutare NC").exists())

    def test_letto_per_thread_e_mai_all_indietro(self):
        for testo in ("uno", "due"):
            self._scrivi(self.mario, anomalia_id=self.aid, testo=testo)
        self._scrivi(self.mario, anomalia_id=self.aid2, testo="tre")
        primo, secondo, terzo = AnomaliaMessaggio.objects.order_by("id").values_list("pk", flat=True)
        self.assertEqual(self._letto(self.qualita, {self.aid: secondo}), (200, 1))
        self.assertEqual(self._letto(self.qualita, {self.aid: primo}), (200, 1))
        self.assertEqual(AnomaliaLettura.objects.get(utente=self.qualita).ultimo_id, secondo)
        _, d = self._get(self.qualita)
        self.assertEqual({t["anomalia_id"]: t["non_letti"] for t in d["threads"]}, {None: 0, self.aid: 0, self.aid2: 1})
        # Il messaggio di un altro thread, o un'anomalia di un altro OP, non valgono.
        self.assertEqual(self._letto(self.qualita, {self.aid: terzo, self.aid_altro: terzo, "op": terzo}), (200, 0))
        # Più thread in una richiesta sola.
        self._scrivi(self.mario, op_id=OP, testo="generale")
        ultimo = AnomaliaMessaggio.objects.order_by("id").last().pk
        self.assertEqual(self._letto(self.qualita, {self.aid2: terzo, "op": ultimo}), (200, 2))
        self.assertEqual(self._get(self.qualita)[1]["non_letti"], 0)
        self.assertEqual(self._letto(self.qualita, {"abc": 1})[0], 400)

    def test_chi_non_vede_l_op(self):
        self._scrivi(self.mario, anomalia_id=self.aid, testo="Riservato")
        pk = AnomaliaMessaggio.objects.get().pk
        with patch("anomalie.views._can_view_anomalie_for_op", side_effect=lambda r, op: op != OP):
            self.assertEqual(self._get(self.qualita)[0], 403)
            # L'OP dichiarato dalla pagina non conta: vale quello dell'anomalia.
            self.assertEqual(self._scrivi(self.qualita, anomalia_id=self.aid, op_id="OP/2026/0999", testo="x")[0], 403)
            self.assertEqual(self._letto(self.qualita, {self.aid: pk})[0], 403)
        self.assertEqual(AnomaliaMessaggio.objects.count(), 1)

    def test_input_non_validi(self):
        self.assertEqual(self._scrivi(self.mario, anomalia_id=self.aid, testo="  ")[0], 400)
        self.assertEqual(self._scrivi(self.mario, anomalia_id=self.aid, testo="x" * 4001)[0], 400)
        self.assertEqual(self._scrivi(self.mario, anomalia_id="abc", testo="x")[0], 400)
        self.assertEqual(self._scrivi(self.mario, anomalia_id=99999, testo="x")[0], 404)
        self.assertEqual(self._scrivi(self.mario, op_id="OP/INESISTENTE", testo="x")[0], 404)

    def test_allegato_nella_cartella_dell_anomalia(self):
        def foto():
            return SimpleUploadedFile("foro.png", b"\x89PNG dati", content_type="image/png")

        with tempfile.TemporaryDirectory() as tmp, \
                patch("anomalie.views._attachment_dir_for_local", return_value=Path(tmp)), \
                patch("anomalie.views._mark_attachment_pending"), \
                patch("anomalie.views._can_attach_anomalia", return_value=True) as puo:
            stato, d = self._scrivi(self.mario, anomalia_id=self.aid, testo="", files=foto())
            self.assertEqual(stato, 200, d)
            self.assertEqual(d["voce"]["file"][0]["name"], "foro.png")
            self.assertTrue((Path(tmp) / d["voce"]["file"][0]["file_id"]).exists())
            # Dove il file sarebbe visibile a tutti, o non c'è la cartella, si rifiuta.
            self.assertEqual(self._scrivi(self.qualita, anomalia_id=self.aid, testo="x", interno="1", files=foto())[0], 400)
            self.assertEqual(self._scrivi(self.mario, op_id=OP, testo="x", files=foto())[0], 400)
            puo.return_value = False
            self.assertEqual(self._scrivi(self.mario, anomalia_id=self.aid, testo="x", files=foto())[0], 403)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)
        self.assertEqual(AnomaliaMessaggio.objects.count(), 1)

    def test_richieste_eventi_e_passi_nel_flusso(self):
        AnomaliaActionLog.objects.create(anomalia_id=self.aid, op_id=OP, action="crea", user_display="Demo")
        AnomaliaActionLog.objects.create(anomalia_id=self.aid, op_id=OP, action="passo", user_display="Demo",
                                         note="Telefonato al cliente")
        AnomaliaActionLog.objects.create(anomalia_id=self.aid, op_id=OP, action="visualizza", user_display="Demo")
        for dest in ("cc", "controllore"):
            AnomaliaRichiestaInfo.objects.create(anomalia_id=self.aid, destinatari=[dest], messaggio="Spina?",
                                                 richiesta_da=self.qualita, richiesta_da_display="Qualita Uno")
        voci = self._get(self.mario)[1]["voci"]
        self.assertEqual(sorted(v["tipo"] for v in voci), ["domanda", "evento", "passo"])
        domanda = next(v for v in voci if v["tipo"] == "domanda")
        self.assertEqual((domanda["a"], domanda["aperta"]), (["cc", "controllore"], True))
        self.assertEqual(next(v for v in voci if v["tipo"] == "evento")["sez"], "ctrl")

    def test_troncamento_dichiarato(self):
        AnomaliaActionLog.objects.bulk_create(
            [AnomaliaActionLog(anomalia_id=self.aid, op_id=OP, action="aggiorna") for _ in range(6)])
        with patch.object(cv, "MAX_EVENTI", 5):
            _, d = self._get(self.mario)
        self.assertTrue(d["troncato"])
        self.assertEqual(len(d["voci"]), 5)
        self.assertFalse(self._get(self.mario)[1]["troncato"])

    def test_elimina_anomalia(self):
        self._scrivi(self.mario, anomalia_id=self.aid, testo="mio")
        self._scrivi(self.mario, anomalia_id=self.aid2, testo="resta")
        self.assertFalse(cv.messaggi_di_altri(self.aid, self.mario.pk))
        self.assertTrue(cv.messaggi_di_altri(self.aid, self.qualita.pk))
        cv.togli_anomalia(self.aid)
        self.assertEqual(list(AnomaliaMessaggio.objects.values_list("testo", flat=True)), ["resta"])


class AccessoApiTests(TestCase):
    def test_senza_login_json_401(self):
        r = self.client.get("/api/anomalie/conversazione?op_id=OP/1")
        self.assertIn(r.status_code, (401, 403))
        self.assertEqual(r["Content-Type"].split(";")[0], "application/json")


class AccessoConversazioneTests(TestCase):
    def test_stesso_permesso_della_pagina_gestione_anomalie(self):
        """Chi apre Gestione anomalie usa anche la conversazione: nessun permesso a parte."""
        from django.urls import reverse

        from core.middleware import resolve_acl_gate_target_path

        for nome in ("api_anomalie_conversazione", "api_anomalie_conversazione_messaggio", "api_anomalie_conversazione_letto",
                     "api_anomalie_conversazione_destinatari", "api_anomalie_correggi_chiusa"):
            self.assertEqual(resolve_acl_gate_target_path(reverse(nome)), "/gestione-anomalie")

    def test_anomalia_in_carico_a_una_persona_apre_l_op(self):
        """Come nell'elenco: chi ha in carico un'anomalia dell'OP lo apre, gli altri no."""
        from types import SimpleNamespace

        from anomalie import views

        with patch("anomalie.views._has_table", return_value=True), \
                patch("anomalie.views._fetch_all_dict", return_value=[{"id": 1, "chiudere": 0}]), \
                patch("anomalie.decisione_qualita.info_per_anomalie", return_value={}), \
                patch("anomalie.decisione_qualita.ruoli_in_carico", return_value={"p:7"}), \
                patch("anomalie.views._request_legacy_user_id", side_effect=lambda r: r.me):
            self.assertTrue(views._persona_in_carico_su_op(SimpleNamespace(me=7), OP))
            self.assertFalse(views._persona_in_carico_su_op(SimpleNamespace(me=70), OP))
            self.assertFalse(views._persona_in_carico_su_op(SimpleNamespace(me=None), OP))
