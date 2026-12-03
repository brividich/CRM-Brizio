"""«Poi passa a» della decisione del capocommessa (anomalie/passa_a.py). Dati sintetici."""
from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from anomalie import decisione_qualita as dq
from anomalie import passa_a
from anomalie.quality_models import AnomaliaSchedaQualita

_RIGA = {"chiudere": 0, "aprire_rdc": 0, "segnalare_cliente": 0, "note_capocommessa": "",
         "avanzamento": "Azione di recupero", "ex_op_nominativo": "OP-TEST-1", "created_by_user_id": 11}


def _info(**kw):
    return {**dq._info_vuota(), **kw}


class SceltaTests(SimpleTestCase):
    def test_valida(self):
        self.assertTrue(passa_a.valida("ruolo:car_op"))
        self.assertTrue(passa_a.valida("persona:42"))
        self.assertFalse(passa_a.valida("ruolo:segnalatore"))
        self.assertFalse(passa_a.valida("persona:abc"))
        self.assertFalse(passa_a.valida("chiudi"))

    def test_vale_solo_con_lo_stesso_avanzamento(self):
        info = _info(passa_a="ruolo:car_op", passa_a_avanzamento="azione  di recupero")
        self.assertEqual(passa_a.scelta_attiva(_RIGA, info), "ruolo:car_op")
        self.assertEqual(passa_a.scelta_attiva({**_RIGA, "avanzamento": "Accetto lo stato"}, info), "")

    def test_in_carico_va_a_chi_ha_scelto_il_capocommessa(self):
        regole = {"regole": {}, "nomi": {}}
        with patch("anomalie.regole_carico.carica", return_value=regole):
            # Di serie «Azione di recupero» va alla qualità.
            self.assertEqual(dq.ruoli_in_carico(_RIGA, _info()), {"qualita"})
            info = _info(passa_a="ruolo:car_op", passa_a_avanzamento="Azione di recupero")
            self.assertEqual(dq.ruoli_in_carico(_RIGA, info), {"car_op"})
            self.assertTrue(dq.in_carico_a_me({"car_op": True}, _RIGA, info))
            self.assertFalse(dq.in_carico_a_me({"qualita": True}, _RIGA, info))
            info = _info(passa_a="persona:42", passa_a_avanzamento="Azione di recupero")
            self.assertEqual(dq.ruoli_in_carico(_RIGA, info), {"p:42"})
            self.assertTrue(dq.in_carico_a_me({"legacy_id": 42}, _RIGA, info))

    def test_richiesta_aperta_e_chiusa_vincono(self):
        info = _info(passa_a="ruolo:car_op", passa_a_avanzamento="Azione di recupero", richiesta_aperta=["cc"])
        self.assertEqual(dq.ruoli_in_carico(_RIGA, info), {"cc"})
        self.assertEqual(dq.ruoli_in_carico({**_RIGA, "chiudere": 1}, info), set())

    def test_persone_da_avvisare(self):
        self.assertEqual(passa_a.persone_da_avvisare("persona:42", _RIGA, None), [42])
        self.assertEqual(passa_a.persone_da_avvisare("ruolo:controllore", _RIGA, None), [11])
        self.assertEqual(passa_a.persone_da_avvisare("ruolo:qualita", _RIGA, None), [])
        info = _info(incaricati={"car_op": {"id": 7, "nome": "ROSSI MARIO"}})
        self.assertEqual(passa_a.persone_da_avvisare("ruolo:car_op", _RIGA, info), [7])


class SalvaTests(TestCase):
    def setUp(self):
        self.scheda = AnomaliaSchedaQualita.objects.create(anomalia_id=990001)

    def test_salva_e_non_riavvisa_la_stessa_scelta(self):
        dest = passa_a.salva(self.scheda, {"passa_a": "ruolo:car_op"}, avanzamento="Azione di recupero",
                             chiusa=False, chi="CAPO TEST")
        self.assertEqual(dest, "ruolo:car_op")
        self.scheda.refresh_from_db()
        self.assertEqual((self.scheda.passa_a, self.scheda.passa_a_avanzamento, self.scheda.passa_a_da),
                         ("ruolo:car_op", "Azione di recupero", "CAPO TEST"))
        self.assertIsNotNone(self.scheda.passa_a_il)
        # Risalvare la stessa decisione non manda un altro avviso.
        self.assertEqual(passa_a.salva(self.scheda, {"passa_a": "ruolo:car_op"}, avanzamento="Azione di recupero",
                                       chiusa=False, chi="CAPO TEST"), "")

    def test_senza_chiave_non_tocca_niente(self):
        self.scheda.passa_a = "ruolo:car_op"
        self.scheda.save()
        self.assertEqual(passa_a.salva(self.scheda, {}, avanzamento="X", chiusa=False, chi=""), "")
        self.scheda.refresh_from_db()
        self.assertEqual(self.scheda.passa_a, "ruolo:car_op")

    def test_vuoto_chiusa_o_non_valida_toglie_la_scelta(self):
        passa_a.salva(self.scheda, {"passa_a": "ruolo:car_op"}, avanzamento="Azione di recupero", chiusa=False, chi="")
        self.assertEqual(passa_a.salva(self.scheda, {"passa_a": "ruolo:car_op"}, avanzamento="Azione di recupero",
                                       chiusa=True, chi=""), "")
        self.scheda.refresh_from_db()
        self.assertEqual((self.scheda.passa_a, self.scheda.passa_a_avanzamento), ("", ""))
        passa_a.salva(self.scheda, {"passa_a": "ruolo:inventato"}, avanzamento="X", chiusa=False, chi="")
        self.scheda.refresh_from_db()
        self.assertEqual(self.scheda.passa_a, "")

    def test_persona_salva_il_nome(self):
        with patch("anomalie.incaricati.persona", return_value={"id": 42, "nome": "VERDI ANNA"}):
            dest = passa_a.salva(self.scheda, {"passa_a": "persona:42"}, avanzamento="Azione di recupero",
                                 chiusa=False, chi="")
        self.assertEqual(dest, "persona:42")
        self.scheda.refresh_from_db()
        self.assertEqual(self.scheda.passa_a_nome, "VERDI ANNA")
        with patch("anomalie.incaricati.persona", return_value=None):
            self.assertEqual(passa_a.salva(self.scheda, {"passa_a": "persona:43"}, avanzamento="Azione di recupero",
                                           chiusa=False, chi=""), "")

    def test_avvisa_chi_riceve_ma_non_chi_decide(self):
        riga = {**_RIGA, "id": 990001, "seriale": "SN-1", "descrizione": "Prova"}
        with patch("anomalie.qualita_views._riga", return_value=riga), \
                patch("anomalie.incaricati.avvisa", return_value={"mail": True, "email": "x@example.invalid"}) as av:
            esito = passa_a.avvisa(local_id=990001, dest="persona:42", chi="CAPO TEST", nota="n")
            self.assertEqual(esito["avvisati"], 1)
            self.assertEqual(av.call_args.kwargs["persona_id"], 42)
            av.reset_mock()
            esito = passa_a.avvisa(local_id=990001, dest="persona:42", chi="CAPO TEST", escludi=42)
            self.assertEqual(esito["avvisati"], 0)
            av.assert_not_called()
