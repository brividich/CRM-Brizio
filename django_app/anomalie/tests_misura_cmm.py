"""Legame fra le misure dell'anomalia e le quote dei report CMM: «quota segnalata» e «+ Aggiungi».
Tabella legacy in SQLite, dati sintetici."""
from __future__ import annotations

import datetime
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from anomalie import views as av
from anomalie.dettaglio_controllo import normalizza
from anomalie.mail_action_models import AnomaliaActionLog
from anomalie.quality_models import AnomaliaSchedaQualita
from core.legacy_utils import legacy_table_columns
from produzione import segnalazioni
from produzione.models import CartellaReportCMM, MisuraCMM, ReportCMM
from produzione.report_cmm_indice import chiave_quota, id_quota
from produzione.report_cmm_pagine import etichetta_id

User = get_user_model()
OP = "OP/2026/0771"


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class _Base(TestCase):
    edit_op = True

    def setUp(self):
        with connection.cursor() as cur:
            cur.execute("CREATE TABLE anomalie (id INTEGER PRIMARY KEY AUTOINCREMENT, ex_op_nominativo TEXT, seriale TEXT, "
                        "descrizione TEXT, chiudere INTEGER, avanzamento TEXT)")
        legacy_table_columns.cache_clear()
        self.addCleanup(legacy_table_columns.cache_clear)
        cartella = CartellaReportCMM.objects.create(pn="PN-DEMO-1", percorso="X:/demo/PN-DEMO-1")
        self.report = ReportCMM.objects.create(
            cartella=cartella, pn="PN-DEMO-1", op=OP, percorso="X:/demo/PN-DEMO-1/r1.pdf", file="r1.pdf", seriale="LCN00001",
            programma="CQF_DEMO", programma_base="CQF_DEMO", data=datetime.date(2026, 12, 1), righe=3, fuori=2)
        self.m_foro = self.misura(0, "118,00 Pos_Foro B", "position", 0.0, 0.1, 0.0, 0.1184, fuori=True)
        self.m_prof = self.misura(1, "210,00 Prof_Superficie C", "profileofasurface", 0.0, 0.2, 0.0, 0.2310, fuori=True)
        self.m_diam = self.misura(2, "074,00 Diametro A", "diameter", 62.0, 0.019, 0.0, 62.0055)
        self.a1 = self.crea("LCN00001", "Foro fuori posizione")
        self.user = User.objects.create_superuser(username="cmm-agg", password="pass12345", email="cmm@example.local")
        self.client.force_login(self.user)
        self._patches = [
            patch.object(av, "_can_edit_anomalie_for_op", side_effect=lambda req, op: self.edit_op),
            patch("anomalie.qualita_service.sync_da_anomalia",
                  side_effect=lambda lid: AnomaliaSchedaQualita.objects.filter(anomalia_id=lid).first()),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        with connection.cursor() as cur:
            cur.execute("DROP TABLE anomalie")

    def misura(self, indice, nome, tipo, nominale, sup, inf, misurato, fuori=False):
        return MisuraCMM.objects.create(
            report=self.report, indice=indice, pagina=1, nome=nome, chiave=chiave_quota(nome), tipo=tipo, nominale=nominale,
            tol_sup=sup, tol_inf=inf, misurato=misurato, fuori=fuori, fuori_di=(misurato - nominale - sup) if fuori else None)

    def crea(self, sn, testo, *, op=OP, chiusa=0, dettaglio=None):
        with connection.cursor() as cur:
            cur.execute("INSERT INTO anomalie (ex_op_nominativo, seriale, descrizione, chiudere, avanzamento) VALUES (%s, %s, %s, %s, 'In attesa')",
                        [op, sn, testo, chiusa])
            cur.execute("SELECT MAX(id) FROM anomalie")
            local_id = int(cur.fetchone()[0])
        AnomaliaSchedaQualita.objects.create(anomalia_id=local_id, op_titolo=op, dettaglio_controllo=dettaglio or {})
        return local_id

    def aggiungi(self, misura, local_id=None):
        return self.client.post(reverse("api_anomalie_misura_cmm_aggiungi"), content_type="application/json",
                                data=json.dumps({"local_id": local_id or self.a1, "report": self.report.pk, "indice": misura.indice}))

    def scheda(self, local_id=None):
        return AnomaliaSchedaQualita.objects.get(anomalia_id=local_id or self.a1)


class AggiungiTests(_Base):
    def test_aggiunge_la_misura_con_il_legame(self):
        r = self.aggiungi(self.m_foro)
        self.assertEqual(r.status_code, 200, r.content)
        d = self.scheda().dettaglio_controllo
        self.assertEqual(d["tipo"], "misura")
        self.assertEqual(len(d["misure"]), 1)
        self.assertEqual(d["misure"][0]["cmm"], {"r": self.report.pk, "q": id_quota(self.m_foro.chiave, 0.0)})
        self.assertEqual(d["misure"][0]["ril"].replace(",", "."), "0.1184")
        self.assertTrue(AnomaliaActionLog.objects.filter(anomalia_id=self.a1, action="misura_cmm").exists())

    def test_non_due_volte_la_stessa_quota(self):
        self.assertEqual(self.aggiungi(self.m_foro).status_code, 200)
        r = self.aggiungi(self.m_foro)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(self.scheda().dettaglio_controllo["misure"]), 1)

    def test_senza_permesso_403_json(self):
        self.edit_op = False
        r = self.aggiungi(self.m_foro)
        self.assertEqual(r.status_code, 403)
        self.assertIn("error", r.json())
        self.assertFalse(self.scheda().dettaglio_controllo)

    def test_report_di_un_altro_op(self):
        altra = self.crea("LCN00009", "Altro OP", op="OP/2026/0999")
        r = self.aggiungi(self.m_foro, altra)
        self.assertEqual(r.status_code, 400)
        self.assertFalse(self.scheda(altra).dettaglio_controllo)

    def test_anomalia_chiusa(self):
        chiusa = self.crea("LCN00001", "Chiusa", chiusa=1)
        self.assertEqual(self.aggiungi(self.m_foro, chiusa).status_code, 400)

    def test_anomalia_di_un_difetto_non_si_tocca(self):
        difetto = self.crea("LCN00001", "Graffio", dettaglio={"tipo": "difetto", "difetto": {"dove": "bordo"}})
        self.assertEqual(self.aggiungi(self.m_foro, difetto).status_code, 400)
        self.assertEqual(self.scheda(difetto).dettaglio_controllo["tipo"], "difetto")

    def test_solo_post(self):
        self.assertEqual(self.client.get(reverse("api_anomalie_misura_cmm_aggiungi")).status_code, 405)


class QuoteSegnalateTests(_Base):
    def test_normalizza_tiene_il_legame(self):
        d = normalizza({"tipo": "misura", "misure": [{"car": "posizione", "modo": "max", "a": "0,1", "ril": "0,1184",
                                                       "cmm": {"r": "12", "q": "POSFOROB|0.0000"}}]})
        self.assertEqual(d["misure"][0]["cmm"], {"r": 12, "q": "POSFOROB|0.0000"})
        senza = normalizza({"tipo": "misura", "misure": [{"car": "posizione", "modo": "max", "a": "0,1", "ril": "0,2", "cmm": "x"}]})
        self.assertNotIn("cmm", senza["misure"][0])

    def test_quadro_tutte_le_quote_e_segnalate(self):
        self.aggiungi(self.m_foro)
        q = segnalazioni.quadro_op(OP, anomalia=self.a1)
        self.assertEqual(q["conta"], {"tutte": 3, "fuori": 2, "segnalate": 1, "da_segnalare": 1, "pezzi": 1})
        righe = {x["m"].indice: x for x in q["pezzi"][0]["righe"]}
        self.assertTrue(righe[0]["mia"])
        self.assertTrue(righe[0]["segnalazioni"][0]["certo"])
        self.assertTrue(righe[1]["da_segnalare"])
        self.assertFalse(righe[2]["da_segnalare"])           # in tolleranza: non è «da segnalare», ma è in elenco
        self.assertEqual([x["m"].indice for x in q["pezzi"][0]["righe"]][:2], [0, 1])   # prima le fuori

    def test_solo_fuori_per_i_contatori(self):
        self.assertEqual(segnalazioni.quadro_op(OP, tutte=False)["conta"]["tutte"], 2)

    def test_anomalia_vecchia_collegata_dal_nome(self):
        self.crea("LCN00001", "Profilo", dettaglio=normalizza({"tipo": "misura", "misure": [
            {"car": "altro", "nome": "Profilo", "modo": "max", "a": "0,2", "ril": "0,231", "dove": "car. 210,00 Prof_Superficie C · Sez. A"}]}))
        segn = segnalazioni.segnalate_del_report(self.report)
        self.assertEqual(len(segn[1]), 1)
        self.assertFalse(segn[1][0]["certo"])
        self.assertNotIn(0, segn)

    def test_dal_nome_non_vale_su_un_altro_pezzo(self):
        self.crea("LCN00044", "Profilo altro pezzo", dettaglio=normalizza({"tipo": "misura", "misure": [
            {"car": "altro", "nome": "Profilo", "modo": "max", "a": "0,2", "ril": "0,231", "dove": "car. 210,00 Prof_Superficie C"}]}))
        self.assertEqual(segnalazioni.segnalate_del_report(self.report), {})

    def test_id_profilo_di_superficie(self):
        e = etichetta_id("Profile of a surface")
        self.assertEqual((e["simbolo"], e["nome"]), ("⌓", "Profilo di superficie"))
        self.assertIsNone(etichetta_id(""))
