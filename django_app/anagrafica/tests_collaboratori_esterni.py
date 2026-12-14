"""Dipendenti CN (con matricola) e collaboratori esterni (senza): elenco, pagina dedicata, conteggi, report.

Le persone arrivano dal DB legacy, che nei test non c'è: si sostituisce la sola
sorgente delle righe. Dati sintetici.
"""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from anagrafica.services import esterni

User = get_user_model()

DIPENDENTE = {
    "id": 501, "utente_id": 0, "nome": "Aldo", "cognome": "Prova", "reparto": "CNC", "mansione": "",
    "matricola": "000000T501", "aliasusername": "a.prova", "email_notifica": "", "attivo": True,
}
SOMMINISTRATO = {**DIPENDENTE, "id": 502, "nome": "Bruno", "cognome": "Agenzia", "matricola": "1234", "aliasusername": "b.agenzia"}
ESTERNO = {**DIPENDENTE, "id": 503, "nome": "Carla", "cognome": "Consulente", "matricola": "  ", "aliasusername": "c.consulente"}


@override_settings(ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=True)
class CriterioTests(SimpleTestCase):
    def test_senza_matricola_e_esterno(self):
        self.assertTrue(esterni.e_esterno(ESTERNO))
        self.assertTrue(esterni.e_esterno({"matricola": None}))
        self.assertFalse(esterni.e_esterno(DIPENDENTE))
        self.assertFalse(esterni.e_esterno(SOMMINISTRATO))
        self.assertFalse(esterni.e_esterno({"matricola": "0000DIR001"}))

    def test_divide_le_righe(self):
        righe = [DIPENDENTE, SOMMINISTRATO, ESTERNO]
        self.assertEqual([r["id"] for r in esterni.solo_dipendenti(righe)], [501, 502])
        self.assertEqual([r["id"] for r in esterni.solo_esterni(righe)], [503])

    def test_condizione_sql(self):
        self.assertEqual(esterni.sql_con_matricola(), "NULLIF(LTRIM(RTRIM(matricola)), '') IS NOT NULL")
        self.assertIn("d.matricola", esterni.sql_con_matricola("d"))

    @override_settings(ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=False)
    def test_spento_nessuno_e_esterno(self):
        self.assertFalse(esterni.e_esterno(ESTERNO))
        self.assertEqual(esterni.sql_con_matricola(), "1 = 1")


@override_settings(ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=True)
class EsterniIdsTests(TestCase):
    def test_legge_le_matricole_vuote_dal_db(self):
        from django.db import connection

        from core.legacy_anagrafica import ensure_anagrafica_schema

        ensure_anagrafica_schema()
        with connection.cursor() as cur:
            cur.execute("INSERT INTO anagrafica_dipendenti (nome, cognome, matricola, attivo) VALUES ('X', 'ESTERNO', '', 1)")
            cur.execute("INSERT INTO anagrafica_dipendenti (nome, cognome, matricola, attivo) VALUES ('Y', 'INTERNO', '000000T9', 1)")
            cur.execute("SELECT id, cognome FROM anagrafica_dipendenti WHERE cognome IN ('ESTERNO', 'INTERNO')")
            ids = {cognome: int(i) for i, cognome in cur.fetchall()}
        trovati = esterni.esterni_ids()
        self.assertIn(ids["ESTERNO"], trovati)
        self.assertNotIn(ids["INTERNO"], trovati)


@override_settings(ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=True)
class OrganicoTests(TestCase):
    def test_esterni_sempre_fuori_dall_organico(self):
        from anagrafica.services.conteggi_organico import esclusi_dai_conteggi_ids

        with mock.patch("anagrafica.services.esterni.esterni_ids", return_value={503}):
            self.assertEqual(esclusi_dai_conteggi_ids(), {503})


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=True)
class ElencoTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("est.admin", "est.admin@example.invalid", "x"))
        patches = (
            mock.patch("anagrafica.views.dipendenti.ensure_anagrafica_schema"),
            mock.patch("anagrafica.views.dipendenti.fetch_anagrafica_rows",
                       side_effect=lambda **kw: [dict(r) for r in (DIPENDENTE, SOMMINISTRATO, ESTERNO)]),
            mock.patch("anagrafica.views._helpers._cessati_legacy_ids", return_value=set()),
            mock.patch("anagrafica.services.esterni.esterni_ids", return_value={503}),
            mock.patch("anagrafica.views.dipendenti.count_anagrafica_statuses",
                       return_value={"active": 3, "inactive": 0}),
        )
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_elenco_dipendenti_senza_esterni(self):
        r = self.client.get(reverse("anagrafica:dipendenti_list"))
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn("a.prova", body)
        self.assertIn("b.agenzia", body)
        self.assertNotIn("c.consulente", body)
        self.assertEqual(r.context["n_totale"], 2)
        self.assertEqual(r.context["n_esterni"], 1)
        self.assertIn("Collaboratori esterni", body)

    def test_pagina_collaboratori_esterni(self):
        r = self.client.get(reverse("anagrafica:collaboratori_esterni_list"))
        self.assertEqual(r.status_code, 200)
        body = r.content.decode()
        self.assertIn("c.consulente", body)
        self.assertNotIn("a.prova", body)
        self.assertNotIn("b.agenzia", body)

    def test_ricerca_trova_anche_gli_esterni(self):
        from anagrafica.views import build_dipendenti_rows

        request = mock.Mock(GET={}, user=mock.Mock(is_authenticated=True))
        with mock.patch("anagrafica.views._helpers._ruoli_attivi", return_value=False):
            ids = {r["id"] for r in build_dipendenti_rows(request, apply_filters=False, includi_esterni=True)}
            self.assertEqual(ids, {501, 502, 503})
            ids = {r["id"] for r in build_dipendenti_rows(request, apply_filters=False)}
            self.assertEqual(ids, {501, 502})


@override_settings(ANAGRAFICA_ESTERNI_SENZA_MATRICOLA=True)
class ReportisticaTests(TestCase):
    def test_esterno_fuori_dal_perimetro_e_dall_organico(self):
        from anagrafica.reportistica.dati import carica_dipendenti

        with mock.patch("core.legacy_anagrafica.fetch_anagrafica_rows",
                        return_value=[dict(DIPENDENTE), dict(ESTERNO)]):
            persone = {d.id: d for d in carica_dipendenti()}
        self.assertTrue(persone[503].esterno)
        self.assertTrue(persone[503].escluso_conteggi)
        self.assertFalse(persone[501].esterno)
        self.assertFalse(persone[501].escluso_conteggi)
