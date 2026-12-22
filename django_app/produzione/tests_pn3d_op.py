"""3D del P/N (programmi sullo stesso modello) e registro degli OP ricavati dai report CMM. Solo dati finti."""
from __future__ import annotations

import os
import shutil
from datetime import date, timedelta
from unittest import mock

from django.db import connection
from django.urls import reverse
from django.utils import timezone

from . import calypso_3d as c3
from . import ordini_report
from .models import CartellaReportCMM, Modello3D, OrdineReport, ReportCMM
from .tests_modello3d import VisteTests as _Viste
from .tests_modello3d import programma
from .tests_quote_migliorie import QuoteBase

PN = "PN-ALFA"


class Modello3DDelPnTests(_Viste):
    """«A» e «B» hanno lo stesso modello CAD, «C» un altro, «S» è senza CAD (schema)."""

    def setUp(self):
        super().setUp()
        self.cartella.stop()
        d = {n: programma(os.path.join(self.dir, f"{n}_REV0")) for n in "ABCS"}
        with open(os.path.join(d["C"], "model.fct"), "r+b") as f:       # un vertice spostato: altro modello
            f.seek(-10, os.SEEK_END)
            f.write(b"\x01")
        os.remove(os.path.join(d["S"], "model.fct"))
        self.cartella = mock.patch.object(c3, "cartella_programma", side_effect=lambda pn, prog: d.get(prog))
        self.cartella.start()
        cart = CartellaReportCMM.objects.create(pn=PN, percorso="C:/finto/3d")
        for giorni, prog, fuori in ((30, "A", 0), (2, "B", 1), (9, "C", 0), (0, "S", 0), (1, "X", 0)):
            ReportCMM.objects.create(cartella=cart, pn=PN, percorso=f"C:/finto/3d/{prog}.pdf", file=f"{prog}.pdf", programma=f"{prog}_REV0", programma_base=prog,
                                     seriale=f"SN-{prog}", data=timezone.localdate() - timedelta(days=giorni), righe=3, fuori=fuori)

    def pn3d(self, prog="*", **altro):
        return self.client.get(reverse("produzione:api_modello3d"), {"pn": PN, "prog": prog, **altro})

    def test_programmi_sullo_stesso_modello(self):
        j = self.pn3d().json()
        self.assertTrue(j["ok"])
        self.assertEqual([sorted(m["progs"]) for m in j["modelli"]], [["A", "B"], ["C"], ["S"]])      # CAD prima, poi gli schemi
        self.assertEqual((j["modelli"][0]["ultimo"]["seriale"], j["modelli"][0]["ultimo"]["fuori"]), ("SN-B", 1))
        self.assertFalse(j["modelli"][0]["ultimo"]["del_pn"])            # l'ultimo del P/N è di «S», senza CAD
        self.assertTrue(j["modelli"][2]["ultimo"]["del_pn"])
        chiavi = {c["chiave"] for c in j["caratteristiche"]}
        self.assertIn("A\x01015,00 DIA", chiavi)
        self.assertIn("B\x01015,00 DIA", chiavi)
        fori = {c["elemento"] for c in j["caratteristiche"] if c["chiave"].endswith("015,00 DIA")}
        self.assertEqual(len(fori), 1)                                   # stesso foro = un segno solo
        mesh = self.client.get(reverse("produzione:api_modello3d_mesh"), {"pn": PN, "prog": j["mesh_prog"]})
        self.assertEqual(mesh.status_code, 200)

    def test_modello_di_un_programma_e_impronta_salvata(self):
        self.assertEqual(self.pn3d("*C").json()["programma"], "C")
        self.assertTrue(self.pn3d("*S").json()["schema"])
        self.assertEqual(self.pn3d("*NON-C-E").json()["scelto"], self.pn3d().json()["scelto"])
        imp = dict(Modello3D.objects.values_list("programma", "impronta"))
        self.assertEqual(imp["A"], imp["B"])
        self.assertNotEqual(imp["A"], imp["C"])
        self.assertEqual(imp["S"], "")
        Modello3D.objects.update(impronta="")                            # preparati prima di questa versione
        self.assertEqual(sorted(self.pn3d().json()["modelli"][0]["progs"]), ["A", "B"])
        with mock.patch.object(c3, "_impronta_modello", side_effect=AssertionError("già salvata")):
            self.assertTrue(self.pn3d().json()["ok"])

    def test_modelli_grandi_in_background(self):
        with mock.patch.object(c3, "piccolo", return_value=False), mock.patch("django_q.tasks.async_task") as coda:
            j = self.pn3d().json()
            self.assertTrue(j["in_corso"])
            self.assertEqual(coda.call_count, 4)
            self.pn3d()
            self.assertEqual(coda.call_count, 4)                         # già in coda
            c3.prepara(PN, "A")
            j = self.pn3d().json()
        self.assertTrue(j["ok"])
        self.assertEqual(sorted(j["in_preparazione"]), ["B", "C", "S"])

    def test_senza_programmi_e_senza_login(self):
        self.assertTrue(self.client.get(reverse("produzione:api_modello3d"), {"pn": "PN-NIENTE", "prog": "*"}).json()["vuoto"])
        self.client.logout()
        self.assertIn(self.pn3d().status_code, (401, 403))


# le prove della base restano in tests_modello3d: qui solo quelle di questo file
for _n in [n for n in dir(_Viste) if n.startswith("test_") and n not in Modello3DDelPnTests.__dict__]:
    setattr(Modello3DDelPnTests, _n, None)
del _Viste


class OpDaReportTests(QuoteBase):
    def setUp(self):
        super().setUp()
        ok, no = [("D10", 10.0, 10.0, 0.02, -0.02)], [("D10", 10.5, 10.0, 0.02, -0.02)]
        self.report("SN1", ok, op="OP/2026/100")                         # c'è anche nel portale
        self.report("SN2", ok, op="OP/2019/55", giorni=1)
        self.report("SN3", no, op="OP/2019/55", giorni=2)
        self.report("SN4", ok, op="OG/2020/7", giorni=5)
        self.report("SN5", ok, op="appunti vari", giorni=6)              # titolo non riconosciuto
        altro = self.report("SN6", ok, op="OP/2019/55", giorni=3)
        ReportCMM.objects.filter(pk=altro.pk).update(pn="PN-BETA-2")
        with connection.cursor() as cur:
            cur.execute("SELECT id, title FROM ordini_produzione ORDER BY id")
            self.prima = cur.fetchall()
        self.esito = ordini_report.aggiorna()

    def test_registro_e_niente_in_gestione_anomalie(self):
        self.assertEqual((self.esito["op"], self.esito["nuovi"], self.esito["non_riconosciuti"]), (3, 3, 1))
        o = OrdineReport.objects.get(op="OP/2019/55")
        self.assertEqual((o.pn, o.altri_pn, o.n_report, o.con_fuori), ("PN-ALFA-1", "PN-BETA-2", 3, 1))
        self.assertEqual((o.primo, o.ultimo), (date(2026, 3, 2), date(2026, 3, 4)))
        with connection.cursor() as cur:
            cur.execute("SELECT id, title FROM ordini_produzione ORDER BY id")
            self.assertEqual(cur.fetchall(), self.prima)
        from core import ordini_produzione as op_db

        self.assertEqual(op_db.cerca("2019/55"), [])                     # le tendine di anomalie e FAI non lo vedono

    def test_giro_successivo(self):
        self.assertEqual({k: ordini_report.aggiorna()[k] for k in ("nuovi", "cambiati", "tolti")}, {"nuovi": 0, "cambiati": 0, "tolti": 0})
        ReportCMM.objects.filter(op="OG/2020/7").delete()
        self.report("SN7", [("D10", 10.0, 10.0, 0.02, -0.02)], op="OP/2019/55", giorni=9)
        e = ordini_report.aggiorna()
        self.assertEqual((e["cambiati"], e["tolti"]), (1, 1))
        self.assertEqual(OrdineReport.objects.get(op="OP/2019/55").n_report, 4)
        ReportCMM.objects.all().delete()
        ordini_report.aggiorna()
        self.assertEqual(OrdineReport.objects.count(), 2)                # senza report non si svuota

    def test_elenco(self):
        url = reverse("produzione:elenco")
        p = self.client.get(url)
        self.assertEqual([o["op"] for o in p.context["pagina"]], ["OP/2026/101", "OP/2026/100", "OP/2025/900", "OG/2020/7", "OP/2019/55"])
        self.assertEqual({o["chiave"]: o["n"] for o in p.context["origini"]}, {"": 5, "portale": 3, "report": 2})
        self.assertContains(p, "da report CMM")
        self.assertEqual([o["op"] for o in self.client.get(url, {"da": "report"}).context["pagina"]], ["OG/2020/7", "OP/2019/55"])
        self.assertEqual([o["op"] for o in self.client.get(url, {"q": "2019"}).context["pagina"]], ["OP/2019/55"])
        self.assertEqual(len(self.client.get(url, {"stato": "Aperto"}).context["pagina"]), 2)     # lo stato è solo del portale
        self.assertEqual(self.client.get(url, {"q": "2026/100"}).context["pagina"][0]["n_report"], 1)

    def test_pagine_a_cavallo(self):
        from django.core.paginator import Paginator

        tutti = ordini_report.ElencoOP([{"op": "P1"}, {"op": "P2"}, {"op": "P3"}], ordini_report.solo_da_report(), ordini_report.come_op)
        pag = Paginator(tutti, 2)
        self.assertEqual((pag.count, pag.num_pages), (5, 3))
        self.assertEqual([[o["op"] for o in pag.page(n)] for n in (1, 2, 3)], [["P1", "P2"], ["P3", "OG/2020/7"], ["OP/2019/55"]])

    def test_scheda_solo_storico(self):
        url = reverse("produzione:op_titolo")
        r = self.client.get(url, {"op": "OP/2019/55"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "da report CMM")
        self.assertContains(r, "PN-BETA-2")
        self.assertNotContains(r, "Segnala anomalia")
        self.assertNotContains(r, "sez=documenti")
        self.assertNotIn("quote", [t["chiave"] for t in r.context["sezioni"]])
        self.assertEqual(len(self.client.get(url, {"op": "OP/2019/55", "sez": "report"}).context["report_cmm"]), 3)
        self.assertRedirects(self.client.get(url, {"op": "OP/2026/100"}), reverse("produzione:scheda", args=[self.pk]), fetch_redirect_response=False)
        self.assertEqual(self.client.get(url, {"op": "OP/1999/1"}).status_code, 404)

    def test_collegamenti_e_ricerca(self):
        rep = ReportCMM.objects.get(seriale="SN2")
        r = self.client.get(reverse("produzione:report_cmm", args=[rep.pk]))
        self.assertContains(r, "op/scheda/?op=OP%2F2019%2F55")
        self.assertFalse(r.context["segnala"])                          # non è in Gestione anomalie: niente segnalazione
        r = self.client.get(reverse("produzione:pn", args=["PN-ALFA-1"]), {"sez": "op"})
        self.assertEqual([o["op"] for o in r.context["op_report"]], ["OG/2020/7", "OP/2019/55"])
        r = self.client.get(reverse("produzione:pn", args=["PN-BETA-2"]), {"sez": "op"})
        self.assertEqual([o["op"] for o in r.context["op_report"]], ["OP/2019/55"])      # anche dal P/N con meno report
        r = self.client.get(reverse("produzione:pn_elenco"), {"q": "2019/55"})
        self.assertEqual([(x["a"].pn, x["n_op"]) for x in r.context["pagina"]], [("PN-ALFA-1", 4)])
        from .ricerca_fonti import FonteArticoli

        trovati = FonteArticoli().cerca(None, "2019/55")
        self.assertEqual([t["label"] for t in trovati], ["OP/2019/55"])
