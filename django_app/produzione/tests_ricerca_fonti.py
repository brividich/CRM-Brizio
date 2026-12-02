"""Fonte di ricerca/assistente degli Articoli (P/N) di Produzione. Solo dati sintetici."""
from __future__ import annotations

from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from produzione import ricerca_fonti as rf
from produzione.models import (
    ArticoloPN,
    CartellaReportCMM,
    DocumentoOP,
    QuotaCapacita,
    ReportCMM,
    TipoDocumento,
)
from produzione.services import url_pn

User = get_user_model()

PN = "PN-SINT-777"


class FonteArticoliTests(TestCase):
    def setUp(self):
        req = RequestFactory().get("/api/search/")
        req.user = User.objects.create_user("rf_prod", password="x")
        req.legacy_user = None
        self.req = req
        self.fonte = rf.FonteArticoli()
        self.articolo = ArticoloPN.objects.create(
            pn=PN, descrizione="Staffa supporto motore", cliente="Cliente Sintetico Aero", materiale="AL7075",
            n_op=3, op_aperti=1, n_report=12, cpk_peggiore=0.87, quote_non_capaci=1)
        ArticoloPN.objects.create(pn="PN-SINT-778", descrizione="Boccola", cliente="Altro Cliente")
        cartella = CartellaReportCMM.objects.create(pn=PN, percorso="C:/finto/PN-SINT-777")
        ReportCMM.objects.create(cartella=cartella, pn=PN, op="OP/2026/901", percorso="C:/finto/a.pdf", file="a.pdf",
                                 programma="PRG_SINT_REV0", programma_base="PRG_SINT", seriale="SN1",
                                 data=date(2026, 3, 1), righe=10, fuori=1)
        QuotaCapacita.objects.create(pn=PN, prog="PRG_SINT", quota_id="FORO|10.0000", nome="Foro A",
                                     caratteristica="Ø10 H7", nominale=10.0, lsl=9.99, usl=10.02, n=25,
                                     indice=0.87, verdetto="non capace", fuori_ultimo=True)
        QuotaCapacita.objects.create(pn=PN, prog="PRG_SINT", quota_id="OK|5.0000", nome="Quota buona",
                                     caratteristica="5", nominale=5.0, indice=2.1, verdetto="capace")
        tipo, _ = TipoDocumento.objects.get_or_create(etichetta="Tipo sintetico test")
        DocumentoOP.objects.create(op="OP/2026/901", tipo=tipo, titolo="Ciclo sintetico", revisione="B")

    def test_trova_con_parole_in_ordine_diverso_e_link_giusto(self):
        righe = self.fonte.cerca(self.req, "motore staffa aero")
        self.assertEqual(len(righe), 1)
        self.assertEqual(righe[0]["label"], PN)
        self.assertEqual(righe[0]["url"], url_pn(PN))

    def test_trova_per_pn_in_minuscolo(self):
        self.assertEqual(len(self.fonte.cerca(self.req, "pn-sint-777")), 1)

    def test_gate_falso_nasconde(self):
        with mock.patch.object(rf, "_puo_aprire", return_value=True):
            self.assertTrue(self.fonte.puo_vedere(self.req))
        with mock.patch.object(rf, "_puo_aprire", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.req))
            self.assertEqual(self.fonte.chiavi_consentite(self.req), set())

    def test_brano_completo(self):
        ops = [{"id": "1", "op": "OP/2026/901", "pn": PN.lower(), "stato": "Aperto", "capocommessa": "X", "car": "Y"}]
        with mock.patch("core.ordini_produzione.elenco", return_value=ops):
            brani = {b.chiave: b for b in self.fonte.brani()}
        b = brani[f"articolo:{self.articolo.pk}"]
        self.assertEqual(b.url, url_pn(PN))
        testo = "\n".join(b.righe)
        for atteso in (PN, "Staffa supporto motore", "Cliente Sintetico Aero", "AL7075", "OP totali: 3",
                       "Report CMM totali: 12", "0,87", "PRG_SINT", "1 report", "1 con quote fuori",
                       "Foro A", "non capace", "fuori nell'ultimo report", "OP/2026/901", "Aperto",
                       "Ciclo sintetico", "rev. B"):
            self.assertIn(atteso, testo)
        self.assertNotIn("Quota buona", testo)        # solo le quote da guardare
        self.assertNotIn("capocommessa", testo.lower())
