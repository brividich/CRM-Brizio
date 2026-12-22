"""«Chi fa cosa» dopo una segnalazione: attesa della risposta, risposta con esito,
compiti affidati, richieste di informazioni nei due sensi, solleciti.
Dati sintetici; tabella legacy ``anomalie`` in SQLite."""
from __future__ import annotations

import datetime
import json
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from anomalie import decisione_qualita as dq
from anomalie import flusso
from anomalie import flusso_views as fv
from anomalie import qualita_views as qv
from anomalie import segnalato_service as segn
from anomalie import views as av
from anomalie.mail_action_models import AnomaliaActionLog
from anomalie.quality_models import AnomaliaCompito, AnomaliaEsito, AnomaliaRichiestaInfo, AnomaliaSchedaQualita
from anomalie.tests_rdc_attesa import OP, _COLS, _TabellaAnomalieMixin, _fetch_sqlite

_RIGA = {"chiudere": 0, "aprire_rdc": 0, "segnalare_cliente": 1, "note_capocommessa": "", "avanzamento": "In attesa"}
PERSONA = {"id": 41, "nome": "ROSSI MARIO"}


class RegolaAttesaTests(SimpleTestCase):
    def test_segnalato_aspetta_la_risposta_anche_con_il_numero_rdc(self):
        self.assertFalse(av.chiusura_automatica(True, "RDC-1", True, True, "In attesa", attesa_risposta=True))
        self.assertFalse(av.chiusura_automatica(False, "", True, True, "Accetto lo stato", attesa_risposta=True))

    def test_risposta_registrata_tornano_le_regole_di_sempre(self):
        self.assertTrue(av.chiusura_automatica(True, "RDC-1", True, True, "In attesa", risposta_registrata=True))
        self.assertFalse(av.chiusura_automatica(True, "", True, True, "In attesa", risposta_registrata=True))
        self.assertTrue(av.chiusura_automatica(False, "", True, True, "Accetto lo stato", risposta_registrata=True))
        self.assertFalse(av.chiusura_automatica(False, "", True, True, "Azione di recupero", risposta_registrata=True))

    def test_in_attesa_risposta(self):
        richiesti, segnalati = {"cliente": True, "terzista": False}, {"cliente": True, "terzista": False}
        self.assertTrue(flusso.in_attesa_risposta(richiesti, segnalati, {}))
        self.assertFalse(flusso.in_attesa_risposta(richiesti, segnalati, {"risposta_cliente": True}))
        self.assertFalse(flusso.in_attesa_risposta(richiesti, segnalati, {}, appena_risposto=["cliente"]))
        self.assertFalse(flusso.in_attesa_risposta(richiesti, {"cliente": False}, {}))

    def test_data_da_testo(self):
        self.assertEqual(flusso.data_da_testo("2026-12-20"), datetime.date(2026, 12, 20))
        self.assertIsNone(flusso.data_da_testo("20/12/2026"))
        self.assertIsNone(flusso.data_da_testo(""))


class InCaricoTests(SimpleTestCase):
    def test_segnalato_senza_risposta_a_chi_ha_segnalato(self):
        info = {**dq._info_vuota(), "segnalato_cliente": True, "segnalato_cliente_ruolo": "cc"}
        riga = {**_RIGA, "avanzamento": "Azione di recupero"}
        with patch("anomalie.regole_carico.carica", return_value={"regole": {}, "nomi": {}}):
            self.assertEqual(dq.ruoli_in_carico(riga, info), {"cc"})
            # Risposta registrata: torna la regola di sempre (già decisa → qualità).
            self.assertEqual(dq.ruoli_in_carico(riga, {**info, "risposta_cliente": True}), {"qualita"})

    def test_compito_aperto_alla_persona(self):
        info = {**dq._info_vuota(), "compiti_aperti": [41]}
        self.assertEqual(dq.ruoli_in_carico(_RIGA, info), {"p:41"})
        self.assertTrue(dq.in_carico_a_me({"legacy_id": 41}, _RIGA, info))
        self.assertFalse(dq.in_carico_a_me({"qualita": True}, _RIGA, info))

    def test_compito_fatto_torna_a_chi_lo_ha_affidato(self):
        info = {**dq._info_vuota(), "compiti_da_verificare": [7]}
        self.assertEqual(dq.ruoli_in_carico(_RIGA, info), {"p:7"})

    def test_risposta_da_vedere_torna_a_chi_ha_chiesto(self):
        info = {**dq._info_vuota(), "risposta_da_vedere": ["cc"]}
        self.assertEqual(dq.ruoli_in_carico({**_RIGA, "avanzamento": "Azione di recupero"}, info), {"cc"})

    def test_richiesta_alla_qualita(self):
        info = {**dq._info_vuota(), "richiesta_aperta": ["qualita"]}
        self.assertEqual(dq.ruoli_in_carico({**_RIGA, "segnalare_cliente": 0}, info), {"qualita"})


class _Api(_TabellaAnomalieMixin, TestCase):
    qualita = True

    def setUp(self):
        super().setUp()
        self.scheda = AnomaliaSchedaQualita.objects.create(anomalia_id=self.aid, op_titolo=OP, part_number="PN-DEMO-7")
        self.mail = []
        self._p2 = [
            patch("anomalie.qualita_views.legacy_table_columns", return_value=_COLS),
            patch("anomalie.qualita_views.puo_decisione_qualita", side_effect=lambda r: self.qualita),
            patch("anomalie.flusso_views.puo_decisione_qualita", side_effect=lambda r: self.qualita),
            patch("anomalie.incaricati.persona", side_effect=lambda uid: PERSONA if str(uid) == "41" else None),
            patch("anomalie.flusso_views._me", return_value=7),
            patch("anomalie.flusso.avvisa_compito", side_effect=lambda c, **k: self.mail.append(("compito", c.pk)) or {}),
            patch("anomalie.flusso.avvisa_compito_fatto", side_effect=lambda c, **k: self.mail.append(("fatto", c.pk))),
            patch("anomalie.qualita_mail.invia_richiesta_info",
                  side_effect=lambda **k: self.mail.append(("richiesta", k.get("sollecito", False))) or {"inviate": 1}),
            patch("anomalie.qualita_mail.invia_risposta_info"),
        ]
        for p in self._p2:
            p.start()

    def tearDown(self):
        for p in self._p2:
            p.stop()
        super().tearDown()

    def _post(self, view, **dati):
        request = RequestFactory().post("/x", data=json.dumps({"local_id": self.aid, **dati}),
                                        content_type="application/json")
        request.user = self.user
        return view(request)

    def _riga(self):
        return _fetch_sqlite("SELECT * FROM anomalie WHERE id = %s", [self.aid])[0]

    def _segnalato(self, **extra):
        self._salva(segnalare=True, avanzamento="In attesa", note="Da segnalare", **extra)
        r = self._post(qv.api_qualita_salva, segnalato_cliente=True, avanzamento_qualita="",
                       risposta_cliente_entro="2026-12-30")
        self.assertEqual(r.status_code, 200, r.content)


class RispostaApiTests(_Api):
    def test_segnalato_resta_aperta_in_attesa_con_la_data(self):
        self._segnalato()
        riga = self._riga()
        self.assertEqual((riga["chiudere"], riga["avanzamento"]), (0, segn.AVANZAMENTO_RISPOSTA_CLIENTE))
        self.scheda.refresh_from_db()
        self.assertEqual(self.scheda.risposta_cliente_entro, datetime.date(2026, 12, 30))

    def test_numero_rdc_non_chiude_finche_si_aspetta(self):
        self._segnalato(aprire_rdc=True)
        r = self._post(qv.api_qualita_salva, numero_rdc="RDC-2026-9", avanzamento_qualita="")
        self.assertFalse(json.loads(r.content)["chiusa"])
        self.assertEqual(self._riga()["chiudere"], 0)
        # La chiusura forzata sul momento resta possibile.
        r = self._post(qv.api_qualita_salva, numero_rdc="RDC-2026-9", avanzamento_qualita="", chiudi=True)
        self.assertTrue(json.loads(r.content)["chiusa"])

    def test_risposta_senza_segnalato_rifiutata(self):
        self._salva(segnalare=True, avanzamento="In attesa", note="x")
        r = self._post(fv.api_risposta_registra, chi="cliente", testo="Ok", esito="accetta", chiudi=True)
        self.assertEqual(r.status_code, 400)

    def test_serve_scegliere_chiusura_o_compito(self):
        self._segnalato()
        for extra in ({}, {"chiudi": True, "compito": {"cosa": "x", "persona_id": 41}}):
            r = self._post(fv.api_risposta_registra, chi="cliente", testo="Ok", esito="accetta", **extra)
            self.assertEqual(r.status_code, 400, r.content)
        self.assertFalse(AnomaliaEsito.objects.exists())

    def test_risposta_che_chiude(self):
        self._segnalato()
        r = self._post(fv.api_risposta_registra, chi="cliente", testo="Accettano il pezzo", esito="accetta", chiudi=True)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._riga()["chiudere"], 1)
        self.assertNotEqual(self._riga()["avanzamento"], segn.AVANZAMENTO_RISPOSTA_CLIENTE)
        esito = AnomaliaEsito.objects.get()
        self.assertEqual(esito.tipo, AnomaliaEsito.Tipo.RISPOSTA_CLIENTE)
        self.assertIn("Accetta", esito.testo)
        self.scheda.refresh_from_db()
        self.assertIsNone(self.scheda.risposta_cliente_entro)
        self.assertTrue(AnomaliaActionLog.objects.filter(anomalia_id=self.aid, action="risposta_cliente").exists())

    def test_risposta_con_compito_poi_fatto_poi_chiusa(self):
        self._segnalato()
        r = self._post(fv.api_risposta_registra, chi="cliente", testo="Vogliono la rilavorazione", esito="rilavora",
                       compito={"cosa": "Ripassare il foro B", "persona_id": 41, "scadenza": "2026-12-22"})
        self.assertEqual(r.status_code, 200, r.content)
        dati = json.loads(r.content)
        self.assertFalse(dati["chiusa"])
        self.assertEqual(dati["compiti"][0]["a"], "ROSSI MARIO")
        compito = AnomaliaCompito.objects.get()
        self.assertEqual((compito.esito, compito.creato_da_legacy_id, compito.scadenza),
                         ("rilavora", 7, datetime.date(2026, 12, 22)))
        self.assertEqual(self.mail[-1], ("compito", compito.pk))
        riga = self._riga()
        self.assertEqual((riga["chiudere"], riga["avanzamento"]), (0, "In attesa"))
        info = dq.info_per_anomalie([self.aid])[self.aid]
        self.assertEqual((info["compiti_aperti"], info["risposta_cliente"]), ([41], True))
        self.assertEqual(dq.ruoli_in_carico({**riga, "segnalare_cliente": 1}, info), {"p:41"})
        # Con il compito aperto un salvataggio del capocommessa non chiude.
        self._salva(segnalare=True, avanzamento="Accetto lo stato", note="x")
        self.assertEqual(self._riga()["chiudere"], 0)

        with patch("anomalie.flusso_views._me", return_value=41):
            self.assertEqual(self._post(fv.api_compito_fatto, id=compito.pk, nota="").status_code, 400)
            r = self._post(fv.api_compito_fatto, id=compito.pk, nota="Foro ripassato e ricontrollato")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.mail[-1], ("fatto", compito.pk))
        info = dq.info_per_anomalie([self.aid])[self.aid]
        self.assertEqual((info["compiti_aperti"], info["compiti_da_verificare"]), ([], [7]))
        self.assertEqual(self._post(fv.api_compito_fatto, id=compito.pk, nota="di nuovo").status_code, 400)

        # Chi l'ha affidato ne affida un altro: il primo conta come verificato.
        r = self._post(fv.api_compito_nuovo, compito={"cosa": "Spedire al cliente", "persona_id": 41})
        self.assertEqual(r.status_code, 200, r.content)
        compito.refresh_from_db()
        self.assertIsNotNone(compito.verificato_il)
        # Chiusa l'anomalia, i compiti aperti si chiudono.
        self._post(qv.api_qualita_salva, avanzamento_qualita="", chiudi=True)
        self.assertFalse(AnomaliaCompito.objects.filter(fatto_il__isnull=True).exists())

    def test_compito_senza_persona_o_testo_non_registra_la_risposta(self):
        self._segnalato()
        for c in ({"cosa": "", "persona_id": 41}, {"cosa": "x", "persona_id": 99}, {"cosa": "x", "persona_id": 41, "scadenza": "boh"}):
            r = self._post(fv.api_risposta_registra, chi="cliente", testo="Risposta", esito="altro", compito=c)
            self.assertEqual(r.status_code, 400, r.content)
        self.assertFalse(AnomaliaEsito.objects.exists())
        self.assertFalse(AnomaliaCompito.objects.exists())

    def test_permessi(self):
        self._segnalato()
        self.qualita = False
        with patch("anomalie.views._can_edit_anomalie_for_op", return_value=False):
            r = self._post(fv.api_risposta_registra, chi="cliente", testo="x", esito="accetta", chiudi=True)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(self._post(fv.api_compito_nuovo, compito={"cosa": "x", "persona_id": 41}).status_code, 403)
            c = flusso.crea_compito(anomalia_id=self.aid, origine="cliente", esito="altro", cosa="x", persona=PERSONA,
                                    scadenza=None, chi="Qualcuno", chi_legacy_id=7)
            # Non è la persona del compito e non gestisce l'OP.
            self.assertEqual(self._post(fv.api_compito_fatto, id=c.pk, nota="fatto").status_code, 403)


class RichiesteDueSensiTests(_Api):
    def test_il_capocommessa_chiede_alla_qualita(self):
        self.qualita = False
        r = self._post(qv.api_qualita_richiedi_info, destinatari=["qualita", "cc"], messaggio="Si può accettare in deroga?",
                       scadenza="2099-01-10")
        self.assertEqual(r.status_code, 200, r.content)
        richiesta = AnomaliaRichiestaInfo.objects.get()
        self.assertEqual((richiesta.mittente_ruolo, richiesta.destinatari, richiesta.scadenza),
                         ("cc", ["qualita"], datetime.date(2099, 1, 10)))
        self.scheda.refresh_from_db()
        self.assertEqual(self.scheda.avanzamento_qualita, "")  # lo stato della qualità non cambia
        info = dq.info_per_anomalie([self.aid])[self.aid]
        self.assertEqual(dq.ruoli_in_carico(self._riga(), info), {"qualita"})

        # Risponde la qualità: torna al capocommessa finché non la vede.
        self.qualita = True
        with patch("anomalie.views._can_edit_anomalie_for_op", return_value=False):
            r = self._post(qv.api_qualita_rispondi_info, testo="Sì, con concessione")
        self.assertEqual(r.status_code, 200, r.content)
        info = dq.info_per_anomalie([self.aid])[self.aid]
        self.assertEqual((info["richiesta_aperta"], info["risposta_da_vedere"]), ([], ["cc"]))
        self.assertTrue(json.loads(r.content)["richieste"][0]["da_vedere"])
        self.qualita = False
        r = self._post(qv.api_qualita_risposta_vista)
        self.assertEqual(json.loads(r.content)["viste"], 1)
        self.assertEqual(dq.info_per_anomalie([self.aid])[self.aid]["risposta_da_vedere"], [])

    def test_scadenza_passata_rifiutata(self):
        r = self._post(qv.api_qualita_richiedi_info, destinatari=["cc"], messaggio="?", scadenza="2020-01-01")
        self.assertEqual(r.status_code, 400)

    def test_nessun_ruolo_nessuna_richiesta(self):
        self.qualita = False
        with patch("anomalie.views._can_edit_anomalie_for_op", return_value=False):
            r = self._post(qv.api_qualita_richiedi_info, destinatari=["qualita"], messaggio="?")
        self.assertEqual(r.status_code, 403)

    def test_richieste_mai_sollecitate_compiti_si(self):
        ieri = timezone.localdate() - datetime.timedelta(days=1)
        scaduta = AnomaliaRichiestaInfo.objects.create(anomalia_id=self.aid, destinatari=["cc"], messaggio="Misura?",
                                                       scadenza=ieri)
        AnomaliaRichiestaInfo.objects.filter(pk=scaduta.pk).update(
            created_at=timezone.now() - datetime.timedelta(days=10))
        compito = flusso.crea_compito(anomalia_id=self.aid, origine="cliente", esito="rilavora", cosa="Ripassare",
                                      persona=PERSONA, scadenza=ieri, chi="Qualità", chi_legacy_id=7)
        esito = flusso.solleciti()
        self.assertEqual((esito["richieste"], esito["compiti"]), (0, 1))
        self.assertEqual([m for m in self.mail if m[0] == "richiesta"], [])
        self.assertIn(("compito", compito.pk), self.mail)
        scaduta.refresh_from_db()
        self.assertEqual(scaduta.solleciti, 0)


class MailRichiesteInCodaTests(_Api):
    """Una mail per persona e OP con tutte le domande, dopo l'attesa."""

    def setUp(self):
        super().setUp()
        from types import SimpleNamespace

        from django.db import connection

        with connection.cursor() as cur:
            cur.execute("INSERT INTO anomalie (ex_op_nominativo, seriale, descrizione, chiudere, avanzamento, "
                        "created_datetime) VALUES (%s, 'LCN00010', 'Ammaccatura', 0, 'In attesa', "
                        "'2026-11-12 08:00:00')", [OP])
            self.aid2 = cur.lastrowid
        self.inviate = []
        self.esito_send = True
        mario = SimpleNamespace(pk=41, nome="ROSSI MARIO")
        self._p3 = [
            patch("anomalie.qualita_mail._destinatari_legacy", return_value=[("cc", mario)]),
            patch("anomalie.automazioni_service.contatto_operatore",
                  return_value=("mario.rossi@example.test", "ROSSI MARIO")),
            patch("anomalie.automazioni_service.op_portal_link", return_value="https://hub.example.test/op"),
            patch("anomalie.automazioni_service._send",
                  side_effect=lambda **k: self.inviate.append(k) or self.esito_send),
        ]
        for p in self._p3:
            p.start()

    def tearDown(self):
        for p in self._p3:
            p.stop()
        super().tearDown()

    def _domanda(self, aid, testo, minuti_fa=15):
        r = AnomaliaRichiestaInfo.objects.create(anomalia_id=aid, destinatari=["cc"], messaggio=testo,
                                                 richiesta_da_display="BIANCHI ANNA")
        AnomaliaRichiestaInfo.objects.filter(pk=r.pk).update(
            created_at=timezone.now() - datetime.timedelta(minutes=minuti_fa))
        return r

    def test_due_domande_stesso_op_una_mail(self):
        from anomalie.qualita_mail import invia_richieste_in_attesa

        self._domanda(self.aid, "Quota del foro B?")
        self._domanda(self.aid2, "Dove sono i pezzi?")
        esito = invia_richieste_in_attesa()
        self.assertEqual((esito["inviate"], esito["richieste"]), (1, 2))
        self.assertEqual(len(self.inviate), 1)
        mail = self.inviate[0]
        self.assertEqual((mail["kind"], mail["to"]), ("richiesta_info", ["mario.rossi@example.test"]))
        self.assertIn("2 domande per te", mail["subject"])
        self.assertIn("Quota del foro B?", mail["html"])
        self.assertIn("Dove sono i pezzi?", mail["html"])
        self.assertFalse(AnomaliaRichiestaInfo.objects.filter(mail_il__isnull=True).exists())
        self.assertEqual(invia_richieste_in_attesa()["inviate"], 0)  # già mandata

    def test_domanda_appena_fatta_si_aspetta(self):
        from anomalie.qualita_mail import invia_richieste_in_attesa

        self._domanda(self.aid, "Quota del foro B?")
        self._domanda(self.aid2, "Dove sono i pezzi?", minuti_fa=1)
        self.assertEqual(invia_richieste_in_attesa()["inviate"], 0)
        self.assertEqual(self.inviate, [])

    def test_una_domanda_sola_resta_la_mail_di_sempre(self):
        from anomalie.qualita_mail import invia_richieste_in_attesa

        self._domanda(self.aid, "Quota del foro B?")
        invia_richieste_in_attesa()
        self.assertIn("BIANCHI ANNA chiede: Quota del foro B?", self.inviate[0]["subject"])

    def test_risposta_gia_data_non_parte(self):
        from anomalie.qualita_mail import invia_richieste_in_attesa

        r = self._domanda(self.aid, "Quota del foro B?")
        AnomaliaRichiestaInfo.objects.filter(pk=r.pk).update(risposta_il=timezone.now(), risposta="12,02")
        self.assertEqual(invia_richieste_in_attesa()["saltate"], 1)
        self.assertEqual(self.inviate, [])

    def test_posta_ferma_si_ritenta(self):
        from anomalie.qualita_mail import invia_richieste_in_attesa

        r = self._domanda(self.aid, "Quota del foro B?")
        self.esito_send = False
        self.assertEqual(invia_richieste_in_attesa()["fallite"], 1)
        r.refresh_from_db()
        self.assertEqual((r.mail_il, r.mail_tentativi), (None, 1))
        self.esito_send = True
        self.assertEqual(invia_richieste_in_attesa()["inviate"], 1)


class MailRichiestaTests(_Api):
    def test_contesto_con_misure(self):
        AnomaliaSchedaQualita.objects.filter(pk=self.scheda.pk).update(dettaglio_controllo={
            "tipo": "misura", "misure": [{"nome": "Foro B", "nom": "12,00", "ril": "12,08", "dove": "lato A"}]})
        ctx = flusso.contesto(self.aid, {"seriale": "LCN00009", "descrizione": "Graffio"})
        righe = dict((k, v) for k, v in flusso.righe_contesto(ctx))
        self.assertEqual(righe["P/N"], "PN-DEMO-7")
        self.assertIn("rilevato 12,08", righe["Misura"])


class AllegatiDelCompitoTests(TestCase):
    """Chi ha un compito sull'anomalia allega la prova del lavoro, anche senza modificare l'OP."""

    def _puo(self, legacy_id):
        request = RequestFactory().post("/x")
        with patch("anomalie.views._can_edit_anomalie_for_op", return_value=False), \
                patch("anomalie.views._is_creatore_anomalia", return_value=False), \
                patch("anomalie.views._request_legacy_user_id", return_value=legacy_id):
            return av._can_attach_anomalia(request, 501, OP)

    def test_solo_chi_ha_il_compito(self):
        AnomaliaCompito.objects.create(anomalia_id=501, origine="cliente", esito="rilavora",
                                       cosa="Ripassare il foro", assegnato_legacy_id=41, assegnato_nome="ROSSI MARIO")
        self.assertTrue(self._puo(41))
        self.assertFalse(self._puo(42))
        self.assertFalse(self._puo(None))
