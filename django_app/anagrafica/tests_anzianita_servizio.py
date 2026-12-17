"""Anzianità di servizio: prima assunzione, traguardi e pagina."""
from __future__ import annotations

from datetime import date

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from anagrafica.models import DipendenteAnagraficaAziendale, StoricoContratto
from anagrafica.services import anzianita as A
from anagrafica.tests import _ensure_anagrafica_table
from core.legacy_models import AnagraficaDipendente


def _c(d, tip="INDETERMINATO", qual="OPERAIO"):
    return {"data_inizio": d, "tipologia_contratto": tip, "qualifica_nome": qual}


class CalcoloTests(SimpleTestCase):
    def test_somministrazione_e_tirocinio_esclusi(self):
        a = A.calcola([
            _c(date(2010, 3, 1), "SOMMINISTRAZIONE"),
            _c(date(2009, 1, 1), "", "TIROCINANTE PROVINCIA"),
            _c(date(2011, 2, 1), "DETERMINATO", "IMPIEGATO TECNICO"),
            _c(date(2012, 2, 1), "INDETERMINATO", "IMPIEGATO TECNICO"),
        ], date(2010, 3, 1), 1)
        self.assertEqual(a.data_inizio, date(2011, 2, 1))
        self.assertEqual(a.fonte, "storico")
        self.assertEqual(a.categoria, A.CAT_IMPIEGATO)
        self.assertEqual([m for m, _ in a.esclusi], ["tirocinio", "somministrazione"])
        self.assertEqual(a.traguardi(), {"tutti_15": 2026, "tutti_20": 2031, "tutti_25": 2036})

    def test_scheda_vale_se_storico_incompleto(self):
        a = A.calcola([_c(date(2005, 1, 1))], date(2001, 6, 1), 1)
        self.assertEqual((a.data_inizio, a.fonte), (date(2001, 6, 1), "scheda"))
        self.assertEqual(a.traguardi(), {"tutti_15": 2016, "tutti_20": 2021, "tutti_25": 2026})  # premi anche agli operai

    def test_refuso_e_apprendista(self):
        self.assertEqual(A.categoria_da_qualifica("IMPIEAGATO AMMINISTRATIVO"), A.CAT_IMPIEGATO)
        self.assertEqual(A.categoria_da_qualifica("APPRENDISTA OPERAIO"), A.CAT_OPERAIO)
        self.assertEqual(A.etichetta_qualifica("IMPIEAGATO AMMINISTRATIVO"), "Impiegato amministrativo")

    def test_anni_al(self):
        a = A.calcola([_c(date(2011, 7, 1))], None, 1)
        self.assertEqual(a.anni_al(date(2026, 6, 30)), 14)
        self.assertEqual(a.anni_al(date(2026, 12, 31)), 15)


class PaginaTests(TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_anagrafica_table()
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("admin_anz", "anz@example.invalid", "x")
        cls.imp = AnagraficaDipendente.objects.create(nome="Luca", cognome="Verdi", reparto="Ufficio")
        cls.op = AnagraficaDipendente.objects.create(nome="Anna", cognome="Neri", reparto="Produzione")
        cls.som = AnagraficaDipendente.objects.create(nome="Ugo", cognome="Gialli", reparto="Produzione")
        for d, dpa, tip in ((cls.imp, date(2011, 2, 1), "INDETERMINATO"), (cls.op, date(2001, 5, 1), "INDETERMINATO"),
                            (cls.som, date(2024, 1, 1), "SOMMINISTRAZIONE")):
            DipendenteAnagraficaAziendale.objects.create(
                legacy_anagrafica_id=d.id, data_prima_assunzione=dpa, tipologia_contratto=tip)
        StoricoContratto.objects.create(legacy_anagrafica_id=cls.imp.id, data_inizio=date(2011, 2, 1),
                                        tipologia_contratto="INDETERMINATO", qualifica_nome="IMPIEGATO TECNICO")
        StoricoContratto.objects.create(legacy_anagrafica_id=cls.op.id, data_inizio=date(2001, 5, 1),
                                        tipologia_contratto="INDETERMINATO", qualifica_nome="OPERAIO")

    def test_pagina_anno_2026(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("anagrafica:anzianita_servizio"), {"anno": 2026, "solo_anno": "1"})
        self.assertEqual(r.status_code, 200)
        nomi = [x["cognome"] for x in r.context["righe"]]
        self.assertEqual(nomi, ["NERI", "VERDI"])  # somministrato escluso, ordine per assunzione
        self.assertContains(r, "Anzianità di servizio")
        kpi = {k["label"]: k["valore"] for k in r.context["kpi"]}
        self.assertEqual(kpi["Premi 2026"], "€ 150")
        self.assertEqual(kpi["25° anno nel 2026"], 1)
        neri = next(x for x in r.context["righe"] if x["cognome"] == "NERI")
        # Operaio assunto nel 2001: anche il 15° e il 20° (premi per tutti).
        self.assertEqual([(c["anno"], c["stato"]) for c in neri["celle"]],
                         [(2016, "passato"), (2021, "passato"), (2026, "anno")])

    def test_export(self):
        from anagrafica.exports import EXPORT_SPECS
        from django.test import RequestFactory

        req = RequestFactory().get("/", {"anno": "2026"})
        req.user = self.admin
        rows = EXPORT_SPECS["anzianita_servizio"].dataset(req, "filtered")
        verdi = next(x for x in rows if x["dipendente"] == "VERDI LUCA")
        self.assertEqual((verdi["prima_assunzione"], verdi["tutti_15"]), ("01/02/2011", 2026))

    def test_filtri_anniversario_e_sesso(self):
        from anagrafica.models import DipendenteAnagraficaCivile

        DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=self.op.id, genere="F")
        self.client.force_login(self.admin)
        url = reverse("anagrafica:anzianita_servizio")
        r = self.client.get(url, {"anno": 2026, "anniversario": 15})
        self.assertEqual([x["cognome"] for x in r.context["righe"]], ["VERDI"])
        r = self.client.get(url, {"anno": 2026, "sesso": "F"})
        self.assertEqual([x["cognome"] for x in r.context["righe"]], ["NERI"])
        self.assertContains(r, "NERI ANNA")

    def test_kpi_tutti_cliccabili_e_coerenti(self):
        """Ogni tessera porta all'elenco filtrato che ha lo stesso numero."""
        from urllib.parse import parse_qs, urlsplit

        self.client.force_login(self.admin)
        url = reverse("anagrafica:anzianita_servizio")
        r = self.client.get(url, {"anno": 2026, "cessati": "1"})
        attesi = {"In forza": ["NERI", "VERDI"], "Traguardi nel 2026": ["NERI", "VERDI"],
                  "15° anno nel 2026": ["VERDI"], "20° anno nel 2026": [], "25° anno nel 2026": ["NERI"],
                  "Premi 2026": ["VERDI"]}
        for k in r.context["kpi"]:
            self.assertTrue(k["url"], k["label"])
            q = parse_qs(urlsplit(k["url"]).query)
            self.assertNotIn("cessati", q)
            r2 = self.client.get(url, {kk: v[0] for kk, v in q.items()})
            nomi = [x["cognome"] for x in r2.context["righe"]]
            self.assertEqual(nomi, attesi[k["label"]], k["label"])
            if isinstance(k["valore"], int):
                self.assertEqual(k["valore"], len(nomi), k["label"])

    def test_report_pdf(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("anagrafica:anzianita_report_pdf"), {"anno": 2026})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))

    def test_senza_permesso_hr(self):
        u = get_user_model().objects.create_user("semplice_anz", "s@example.invalid", "x")
        self.client.force_login(u)
        r = self.client.get(reverse("anagrafica:anzianita_servizio"))
        self.assertNotEqual(r.status_code, 200)
        r = self.client.get(reverse("anagrafica:anzianita_report_pdf"))
        self.assertNotEqual(r.status_code, 200)
