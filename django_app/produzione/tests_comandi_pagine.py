"""Comandi nello stesso posto in tutte le pagine: pagine collegate, menu, «Segnala anomalia», quote scelte."""
import re

from django.urls import reverse

from .tests_quote_migliorie import QuoteBase


class ComandiPagineTests(QuoteBase):
    def setUp(self):
        super().setUp()
        self.r = self.report("SN1", [("D10", 10.5, 10.0, 0.1, -0.1), ("D20", 20.0, 20.0, 0.1, -0.1)])
        self.report("SN1", [("D30", 30.0, 30.0, 0.1, -0.1)], prog="PRG_B")

    def viste(self, url, dati=None):
        r = self.client.get(url, dati or {})
        self.assertEqual(r.status_code, 200)
        barra = re.search(r'<nav class="prod-viste".*?</nav>', r.content.decode(), re.S)[0]
        aperta = re.findall(r'data-vista="(\w+)" class="is-on"', barra)
        return r, re.findall(r'data-vista="(\w+)"', barra), aperta, barra

    def test_stesse_pagine_collegate(self):
        for url, dati, quali, su in (
            (reverse("produzione:report_cmm", args=[self.r.pk]), {}, ["pn", "op", "pezzo", "report", "analisi"], "report"),
            (reverse("produzione:pezzo"), {"pn": "PN-ALFA-1", "sn": "SN1"}, ["pn", "op", "pezzo", "report", "analisi"], "pezzo"),
            (reverse("produzione:pn", args=["PN-ALFA-1"]), {}, ["pn", "analisi"], "pn"),
        ):
            with self.subTest(url=url):
                r, voci, aperta, _ = self.viste(url, dati)
                self.assertEqual((voci, aperta), (quali, [su]))
                self.assertContains(r, "produzione/js/comandi.js")
                self.assertNotContains(r, "Apri segnalazione")

    def test_pagina_del_pn(self):
        r = self.client.get(reverse("produzione:pn_quote"), {"pn": "PN-ALFA-1"})
        self.assertContains(r, "produzione/js/comandi.js")
        for voce in ('data-vista="op"', 'data-vista="pezzo"', 'data-vista="report"', 'data-porta="report"', "sez=op"):
            self.assertContains(r, voce)
        stato = r.context["stato"]                              # senza ?prog= il P/N si apre con tutti i programmi
        self.assertEqual({stato["prog"], *stato["pu"]}, {"PRG_A", "PRG_B"})
        uno = self.client.get(reverse("produzione:pn_quote"), {"pn": "PN-ALFA-1", "prog": "PRG_B"}).context["stato"]
        self.assertEqual((uno["prog"], uno["pu"], uno["mod"]), ("PRG_B", [], "PRG_B"))

    def test_report_comandi_e_analisi_sul_pezzo(self):
        r, _, _, barra = self.viste(reverse("produzione:report_cmm", args=[self.r.pk]))
        self.assertIn(f"prog=PRG_A&amp;r={self.r.pk}", barra)
        testo = r.content.decode()
        menu = testo[testo.index('class="prod-menu-corpo"'):testo.index("</details>")]
        self.assertIn("Escludi dall", menu)
        self.assertNotIn("PDF originale", menu)             # resta in vista, fuori dal menu
        self.assertContains(r, "PDF originale")
        self.assertContains(r, "Segnala anomalia")
        self.assertContains(r, 'data-analisi-prog="PRG_A" data-analisi-quota="D10|10.0000"')

    def test_analisi_unita_tiene_i_programmi(self):
        _, _, _, barra = self.viste(reverse("produzione:report_cmm", args=[self.r.pk]), {"u": "PRG_B"})
        self.assertIn("pu=PRG_B", barra)

    def test_op_segnala_e_anomalie(self):
        op = re.search(r'href="([^"]*/op/\d+/)" data-vista="op"', self.viste(reverse("produzione:report_cmm", args=[self.r.pk]))[3])[1]
        r, voci, aperta, _ = self.viste(op)
        self.assertEqual((voci, aperta), (["pn", "op", "analisi"], ["op"]))
        self.assertContains(r, f"{reverse('apertura_segnalazione')}?op_id=")
