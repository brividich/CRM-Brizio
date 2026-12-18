"""Le descrizioni scritte nel report CMM (i titoli sopra le quote) nelle «Quote dell'OP» e nel dettaglio (18/12/2026)."""
from __future__ import annotations

from django.template.loader import render_to_string

from . import segnalazioni
from .models import MisuraCMM, ReportCMM
from .report_cmm_pagine import pannello, righe_report
from .tests_quote_migliorie import QuoteBase


class DescrizioniQuoteTests(QuoteBase):
    def setUp(self):
        super().setUp()
        self.r = self.report("SN1", [("10,00 Dia", 10.0, 10.0, 0.1, -0.1), ("20,00 Dia", 20.0, 20.0, 0.1, -0.1),
                                     ("30,00 Dia", 30.0, 30.0, 0.1, -0.1), ("40,00 Dia", 45.0, 40.0, 0.1, -0.1)])

    def _descrivi(self, *nomi):
        for k, nome in enumerate(nomi):
            MisuraCMM.objects.filter(report=self.r, indice=k).update(sezione=nome)

    def _righe(self, **k):
        return segnalazioni.quadro_op("OP/2026/100", **k)["pezzi"][0]["righe"]

    def test_quote_sotto_la_loro_descrizione(self):
        self._descrivi("", "PIANO -E-", "FORI LATO B", "FORI LATO B")
        righe = self._righe()
        self.assertEqual([x["m"].nome for x in righe], ["40,00 Dia", "30,00 Dia", "10,00 Dia", "20,00 Dia"])
        self.assertEqual([x.get("titolo") for x in righe], [
            {"nome": "FORI LATO B", "n": 2, "fuori": 1}, None,
            {"nome": "Senza descrizione", "n": 1, "fuori": 0}, {"nome": "PIANO -E-", "n": 1, "fuori": 0}])
        self.assertEqual([x["titolo"]["n"] for x in self._righe(tutte=False)], [1])

    def test_report_senza_descrizioni_resta_senza_titoli(self):
        self._descrivi("", "", "", "")
        self.assertFalse(any(x.get("titolo") for x in self._righe()))

    def test_pagina_e_dettaglio(self):
        self._descrivi("PIANO -E-", "PIANO -E-", "FORI <B>", "FORI <B>")
        html = render_to_string("produzione/_quadro_quote.html", {
            "quadro": segnalazioni.quadro_op("OP/2026/100"), "url_segnala": "/s", "url_gestione": "/g?op=OP"})
        self.assertEqual(html.count("data-quadro-descr>"), 2)
        self.assertIn("FORI &lt;B&gt;", html)
        self.assertIn('data-testo="10,00 dia piano -e-"', html)      # si cerca anche per descrizione
        self.assertIn("data-quadro-cerca", html)
        report = ReportCMM.objects.get(pk=self.r.pk)
        righe = righe_report(report)["righe"]
        for r in righe:
            r["segn"] = []
        self.assertEqual({q["nome"]: q["gruppo"] for q in pannello(righe, report)}["10,00 Dia"], "PIANO -E-")
