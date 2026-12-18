"""Più programmi dello stesso P/N insieme: protocollo del report, Analisi quote, PDF di capacità."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from django.test import SimpleTestCase
from django.urls import reverse

from . import report_cmm_pagine as pagine
from .tests_quote_migliorie import QuoteBase

UGUALE = ("10,00 Dia", 10.0, 10.0, 0.1, -0.1)


class EtichetteTests(SimpleTestCase):
    def test_senza_il_pn_e_mai_doppie(self):
        self.assertEqual(pagine.etichette_programmi("ABC1", ["110_ABC1_EB_ZP", "CQF_ABC1_EB"]),
                         {"110_ABC1_EB_ZP": "110_EB_ZP", "CQF_ABC1_EB": "CQF_EB"})
        self.assertEqual(pagine.etichette_programmi("ABC1", ["110_ABC1", "110"]), {"110_ABC1": "110_ABC1", "110": "110"})


class ProtocolloUnitoTests(QuoteBase):
    def setUp(self):
        super().setUp()
        self.a = self.report("SN1", [UGUALE, ("20,00 Dia", 20.0, 20.0, 0.1, -0.1)])
        self.report("SN1", [("30,00 Dia", 35.0, 30.0, 0.1, -0.1)], prog="PRG_B", giorni=1)                  # rimisurato dopo
        self.b = self.report("SN-1", [("10,00 Dia", 10.05, 10.0, 0.1, -0.1), ("30,00 Dia", 30.2, 30.0, 0.1, -0.1)], prog="PRG_B", giorni=2)
        self.c = self.report("SN1", [("40,00 Dia", 40.0, 40.0, 0.1, -0.1)], prog="PRG_C", op="OP/2026/200", giorni=3)
        self.report("SN1", [UGUALE], prog="PRG_D", giorni=4, escluso=True)
        self.report("SN2", [UGUALE], prog="PRG_E")
        self.url = reverse("produzione:report_cmm", args=[self.a.pk])

    def test_da_solo_resta_com_era(self):
        p = self.client.get(self.url)
        self.assertEqual([(u["prog"], u["r"].pk, u["altro_op"]) for u in p.context["unibili"]],
                         [("PRG_B", self.b.pk, False), ("PRG_C", self.c.pk, True)])     # ultimo valido, stesso pezzo, niente esclusi
        self.assertContains(p, "Unisci altri programmi")
        self.assertNotContains(p, 'data-col="programma"')
        self.assertEqual(len(p.context["righe"]), 2)
        self.assertEqual(p.context["esito"], ("ok", "OK"))

    def test_uniti_righe_conteggi_ed_esito(self):
        p = self.client.get(self.url, {"u": ["PRG_B", "NON_ESISTE"]})
        self.assertEqual([x["r"].pk for x in p.context["parti"]], [self.a.pk, self.b.pk])
        self.assertEqual(len(p.context["righe"]), 4)
        self.assertEqual((p.context["conta"]["tutte"], p.context["conta"]["fuori"]), (4, 1))
        self.assertEqual(p.context["esito"], ("nok", "NOK"))
        chiavi = [r["k"] for r in p.context["righe"]]
        self.assertEqual(len(set(chiavi)), 4)
        self.assertEqual({v["i"] for v in p.context["pannello"]}, set(chiavi))
        self.assertEqual(p.context["ripetute"], 1)                                       # 10,00: due righe, nessuna media
        self.assertEqual(sorted(r["m"].misurato for r in p.context["righe"] if r.get("anche")), [10.0, 10.05])
        self.assertContains(p, 'data-col="programma"', count=1)
        solo = self.client.get(self.url, {"u": "PRG_B", "f": "fuori"})
        self.assertEqual([r["m"].report_id for r in solo.context["righe"]], [self.b.pk])
        self.assertContains(solo, "?f=limite&amp;u=PRG_B")                                # i filtri tengono l'unione

    def test_ogni_quota_porta_al_suo_report(self):
        p = self.client.get(self.url, {"u": "PRG_B"})
        voce = next(v for v in p.context["pannello"] if v["i"] == f"{self.b.pk}-1")
        self.assertIn("prog=PRG_B", voce["andamento"])
        self.assertIn(f"r={self.b.pk}", voce["andamento"])


class AnalisiUnitaTests(QuoteBase):
    def setUp(self):
        super().setUp()
        for i in range(6):
            self.report(f"SN{i}", [UGUALE], giorni=i)
            self.report(f"SN{i}", [UGUALE, ("30,00 Dia", 30.0, 30.0, 0.1, -0.1)], prog="PRG_B", giorni=i)

    def test_pagina_tiene_solo_i_programmi_del_pn(self):
        p = self.client.get(reverse("produzione:pn_quote"), {"pn": "PN-ALFA-1", "prog": "PRG_A", "pu": ["PRG_B", "PRG_A", "X"], "uq": "1"})
        self.assertEqual((p.context["stato"]["pu"], p.context["stato"]["uq"]), (["PRG_B"], "1"))
        self.assertContains(p, 'data-pop="pu"')

    def test_api_dice_il_programma_del_report(self):
        d = self.client.get(reverse("produzione:api_quote"), {"pn": "PN-ALFA-1", "prog": "PRG_B"}).json()
        self.assertEqual({r[9] for r in d["report"]}, {"PRG_B"})

    def test_pdf_una_sezione_per_programma(self):
        from unittest.mock import patch

        url = reverse("produzione:quote_pdf")
        base = {"pn": "PN-ALFA-1", "prog": "PRG_A", "pu": "PRG_B"}
        r = self.client.get(url, base)
        self.assertTrue(r.content.startswith(b"%PDF"))
        with patch("produzione.pdf_capacita.genera", return_value=b"%PDF") as g:
            self.client.get(url, {**base, "fin": "4"})
            blocchi = g.call_args.args[1]
            self.assertEqual([(d["prog"], len(x), x[0]["s"]["n"]) for d, x in blocchi], [("PRG_A", 1, 4), ("PRG_B", 2, 4)])
            self.client.get(url, {**base, "quote": "30,00DIA|30.0000 @ PRG_B"})
            self.assertEqual([(d["prog"], [x["q"]["nome"] for x in righe]) for d, righe in g.call_args.args[1]], [("PRG_B", ["30,00 Dia"])])


class AllineamentoTests(SimpleTestCase):
    def calcola(self, parti, lsl=-0.1, usl=0.1):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node non installato")
        js = (Path(__file__).parent / "static/produzione/js/spc.js").read_text(encoding="utf-8")
        r = subprocess.run([node, "-e", f"{js}\nconsole.log(JSON.stringify(SPC.allineamento({json.dumps(parti)},{lsl},{usl})))"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_pezzi_in_comune_contano_le_differenze_sullo_stesso_pezzo(self):
        a = [[f"S{i}", i * 0.01] for i in range(6)]
        vicino = self.calcola([a, [[s, x + 0.01] for s, x in a]])
        self.assertTrue(vicino["allineati"])
        self.assertEqual(vicino["comuni"], 6)
        self.assertAlmostEqual(vicino["scarto"], 0.05)
        self.assertEqual(self.calcola([a, [[s, x - 0.05] for s, x in a]])["motivo"], "scarto")

    def test_pezzi_diversi_e_pochi_pezzi(self):
        a = [[f"A{i}", 0.0] for i in range(6)]
        b = [[f"B{i}", 0.03] for i in range(6)]
        r = self.calcola([a, b])
        self.assertEqual((r["allineati"], r["comuni"]), (False, 0))
        self.assertEqual(self.calcola([a, b[:4]])["motivo"], "pochi")
