"""Giro dei report CMM: lettura leggera dei report noti di una cartella e indice di copertura (Backup v2, B7)."""
from __future__ import annotations

import os
import time
from datetime import timedelta

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from anomalie.tests_report_cmm import _pdf_report_sintetico

from . import report_cmm_indice as cmm
from .models import QuotaCapacita, ReportCMM
from .tests_report_cmm import ArchivioBase


class IndiceCoperturaTests(SimpleTestCase):
    def test_indice_di_copertura_al_posto_di_quello_automatico(self):
        indici = {i.name: i for i in ReportCMM._meta.indexes}
        cop = indici["prod_rcmm_cart_cop"]
        self.assertEqual(cop.fields, ["cartella"])
        # Le colonne lette da leggi_cartella stanno tutte nell'indice (la chiave primaria c'è sempre).
        self.assertEqual({"id", "cartella", *cop.include} - {"cartella"}, set(cmm._CAMPI_NOTI))
        # Niente doppione: la chiave esterna non ha più il suo indice automatico.
        self.assertFalse(ReportCMM._meta.get_field("cartella").db_index)
        for nome in indici:
            self.assertLessEqual(len(nome), 30)


class IndiceRicercaReportTests(SimpleTestCase):
    def test_indice_per_data_copre_la_ricerca_globale(self):
        """Filtro e ordine della ricerca «Cerca o vai a…» sui report stanno tutti nell'indice per data."""
        indice = {i.name: i for i in ReportCMM._meta.indexes}["prod_rcmm_data"]
        self.assertEqual(indice.fields, ["data"])
        self.assertLessEqual({"righe", "seriale", "pn", "op", "file"}, set(indice.include))


class QuoteDaGuardareTests(TestCase):
    """Le quote da guardare di tutti i P/N: scelta dalle colonne dell'indice, righe complete lette per chiave."""

    CAMPI = ("pn", "prog", "nome", "indice", "verdetto", "fuori_ultimo")

    def _quota(self, pn, k, **campi):
        valori = {"prog": "PRG_SINT", "nome": f"Quota {k}", "caratteristica": "10", "nominale": 10.0, "indice": 1.0 + k / 100,
                  "verdetto": "capace", **campi}
        return QuotaCapacita.objects.create(pn=pn, quota_id=f"Q{k}|10.0000", **valori)

    def setUp(self):
        for k in range(6):
            self._quota("PN-SINT-A", k, verdetto="non capace", rischio=0.1 * k)
        self.fuori = self._quota("PN-SINT-A", 50, fuori_ultimo=True, indice=1.9, rischio=0.01)
        self._quota("PN-SINT-A", 60)                                       # capace: non è da guardare
        self._quota("PN-SINT-A", 70, verdetto="non capace", attiva=False)  # programma non più in uso
        self._quota("PN-SINT-B", 0, verdetto="al limite", indice=None)
        self._quota("PN-SINT-B", 2, deriva=True)                           # la sola deriva non conta più
        self._quota("PN-SINT-B", 1, verdetto="non capace", rischio=0.9)

    def test_indice_con_le_colonne_della_scelta(self):
        indice = {i.name: i for i in QuotaCapacita._meta.indexes}["prod_qcap_guardare"]
        self.assertEqual(indice.fields, ["attiva", "pn", "-fuori_ultimo", "indice"])
        # Filtro, ordine e P/N delle due letture stanno nell'indice (la chiave primaria c'è sempre).
        usate = {"attiva", "pn", "fuori_ultimo", "indice", "verdetto", "deriva", "rischio"}
        self.assertEqual({f.lstrip("-") for f in indice.fields} | set(indice.include), usate)
        self.assertLessEqual(len(indice.name), 30)

    def test_per_pn_le_prime_e_solo_quelle_lette_per_intero(self):
        with CaptureQueriesContext(connection) as letture:
            out = cmm.quote_da_guardare_per_pn(3, self.CAMPI)
        self.assertEqual(set(out), {"PN-SINT-A", "PN-SINT-B"})
        # Prima la quota fuori nell'ultimo report, poi dall'indice più basso; non più di 3 a P/N.
        self.assertEqual([r["nome"] for r in out["PN-SINT-A"]], ["Quota 50", "Quota 0", "Quota 1"])
        self.assertEqual(len(out["PN-SINT-B"]), 2)
        self.assertEqual(out["PN-SINT-A"][0]["pk"], self.fuori.pk)
        sql = [q["sql"] for q in letture.captured_queries]
        self.assertEqual(len(sql), 2, sql)
        # La prima lettura (tutte le quote da guardare) porta solo chiave e P/N; la seconda è per chiave.
        self.assertNotIn("nome", sql[0])
        self.assertNotIn("dati", sql[0])
        self.assertIn(" IN (", sql[1])

    def test_per_pn_uguale_alla_lettura_intera_di_prima(self):
        from django.db.models import Q

        from . import spc

        attese: dict = {}
        for r in (QuotaCapacita.objects.filter(attiva=True)
                  .filter(Q(verdetto__in=spc.SOTTO_OBIETTIVO) | Q(fuori_ultimo=True))
                  .values("pk", *self.CAMPI).order_by("pn", "-fuori_ultimo", "indice", "pk")):
            if len(attese.setdefault(r["pn"], [])) < 25:
                attese[r["pn"]].append(r)
        self.assertEqual(cmm.quote_da_guardare_per_pn(25, self.CAMPI), attese)

    def test_cruscotto_prime_dal_rischio_e_totale_senza_righe_intere(self):
        totale: dict = {}
        with CaptureQueriesContext(connection) as letture:
            out = cmm.quote_da_guardare_tutte(["PN-SINT-A"], quante=3, totale=totale)
        self.assertEqual([q.nome for q in out], ["Quota 50", "Quota 5", "Quota 4"])
        self.assertEqual(totale["n"], 7)
        self.assertEqual(len(letture.captured_queries), 2)
        self.assertNotIn("dati_z", letture.captured_queries[0]["sql"])


class LetturaLeggeraTests(ArchivioBase):
    def _cartella(self):
        return os.path.join(self.radice, "PN-ALFA-1")

    def test_cartella_invariata_legge_solo_le_colonne_del_confronto(self):
        self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        self.scrivi("210_OP-2026-100_ZPN_SN002_A.pdf", _pdf_report_sintetico("SN002"))
        self.assertEqual(cmm.leggi_cartella("PN-ALFA-1", self._cartella())["letti"], 2)
        with CaptureQueriesContext(connection) as prima:
            stat = cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        self.assertEqual((stat["letti"], stat["invariati"], stat["tolti"]), (0, 2, 0))
        letture = [q["sql"] for q in prima.captured_queries
                   if q["sql"].lstrip().upper().startswith("SELECT") and '"produzione_reportcmm"' in q["sql"]]
        self.assertEqual(len(letture), 1, letture)
        sql = letture[0]
        for colonna in ("letto_il", "programma", "seriale", "errore", "escluso", '"file"'):
            self.assertNotIn(colonna, sql)
        self.assertNotIn("ORDER BY", sql.upper())
        # Con più report nella cartella il numero di query non cambia.
        self.scrivi("210_OP-2026-100_ZPN_SN003_A.pdf", _pdf_report_sintetico("SN003"))
        cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        with CaptureQueriesContext(connection) as dopo:
            stat = cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        self.assertEqual(stat["invariati"], 3)
        self.assertEqual(len(dopo.captured_queries), len(prima.captured_queries))

    def test_report_cambiato_si_rilegge_per_intero_e_aggiorna_letto_il(self):
        a = self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        self.scrivi("210_OP-2026-100_ZPN_SN002_A.pdf", _pdf_report_sintetico("SN002"))
        cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        vecchia = timezone.now() - timedelta(days=3)
        ReportCMM.objects.update(letto_il=vecchia, avvisato=True)
        r1 = ReportCMM.objects.get(seriale="SN001")
        # Il file cambia sul disco: stesso percorso, altra data di modifica.
        futuro = time.time() + 3600
        os.utime(a, (futuro, futuro))
        stat = cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        self.assertEqual((stat["letti"], stat["invariati"]), (1, 1))
        riletto = ReportCMM.objects.get(seriale="SN001")
        self.assertEqual(riletto.pk, r1.pk)                      # stessa riga, non una nuova
        self.assertGreater(riletto.letto_il, vecchia + timedelta(days=2))   # auto_now applicato
        self.assertAlmostEqual(riletto.modificato, futuro, delta=2)
        self.assertEqual(riletto.righe, 4)
        self.assertTrue(riletto.avvisato)                        # le colonne non rilette restano com'erano
        self.assertEqual(riletto.misure.count(), 4)
        invariato = ReportCMM.objects.get(seriale="SN002")
        self.assertLess(invariato.letto_il, vecchia + timedelta(days=1))

    def test_report_sparito_dal_disco_viene_tolto(self):
        a = self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        self.scrivi("210_OP-2026-100_ZPN_SN002_A.pdf", _pdf_report_sintetico("SN002"))
        cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        os.remove(a)
        stat = cmm.leggi_cartella("PN-ALFA-1", self._cartella())
        self.assertEqual((stat["tolti"], stat["invariati"]), (1, 1))
        self.assertEqual(list(ReportCMM.objects.values_list("seriale", flat=True)), ["SN002"])
