"""Giro dei report CMM: lettura leggera dei report noti di una cartella e indice di copertura (Backup v2, B7)."""
from __future__ import annotations

import os
import time
from datetime import timedelta

from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from anomalie.tests_report_cmm import _pdf_report_sintetico

from . import report_cmm_indice as cmm
from .models import ReportCMM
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
