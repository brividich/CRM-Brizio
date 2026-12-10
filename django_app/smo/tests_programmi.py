"""Più programmi per una SMO (n.50, variante A): dati sintetici."""
import re

from django.urls import reverse

from . import programmi
from . import services as sv
from .models import SchedaModifica as SMO, SmoProgramma
from .tests import SmoBase, _dati

S = SMO.Stato


def _pagine(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf))


class ProgrammiTest(SmoBase):
    def _con_altri(self, *nomi, **extra) -> SMO:
        smo = self._smo(**extra)
        programmi.salva_altri(smo, [{"programma": n, "revisione_prima": "R0", "programma_origine": ""} for n in nomi])
        return SMO.objects.get(pk=smo.pk)

    def test_primo_programma_resta_nella_riga_zero(self):
        smo = self._smo()
        self.assertEqual([(p.ordine, p.programma, p.revisione_prima) for p in smo.programmi.all()],
                         [(0, "MZ3-003-R0-1", "R0")])
        smo.programma = "MZ3-003-R0-2"
        smo.save()
        self.assertEqual(list(smo.programmi.values_list("programma", flat=True)), ["MZ3-003-R0-2"])
        smo.mod_programma, smo.programma, smo.revisione_prima = False, "", ""
        smo.mod_ciclo, smo.ciclo_fasi = True, "fase 20"
        smo.save()
        self.assertFalse(smo.programmi.exists())

    def test_migrazione_copia_i_programmi_esistenti(self):
        import importlib

        from django.apps import apps

        smo = self._smo(revisione_dopo="R1", programma_origine="MZ3-001")
        senza = self._smo(mod_programma=False, programma="", revisione_prima="", mod_ciclo=True, ciclo_fasi="f10")
        SmoProgramma.objects.all().delete()
        mig = importlib.import_module("smo.migrations.0012_smo_programmi")
        mig.copia_programmi(apps, None)
        p = SmoProgramma.objects.get(smo=smo)
        self.assertEqual((p.ordine, p.programma, p.revisione_prima, p.revisione_dopo, p.programma_origine),
                         (0, "MZ3-003-R0-1", "R0", "R1", "MZ3-001"))
        self.assertFalse(SmoProgramma.objects.filter(smo=senza).exists())

    def test_form_salva_e_modifica_gli_altri_programmi(self):
        self.client.force_login(self.redattore)
        base = {"pn": "PN-PROVA-1", "origine": "MIGLIORIA", "priorita": "NORMALE", "mod_programma": "on",
                "programma": "PRG-A", "revisione_prima": "R0", "motivazione": "m", "descrizione": "d", "azione": "bozza"}
        r = self.client.post(reverse("smo:nuova"), {**base, "altri_programma": ["PRG-B", "", "PRG-C"],
                                                   "altri_revisione_prima": ["R2", "", "R5"],
                                                   "altri_programma_origine": ["", "", ""]})
        smo = SMO.objects.get()
        self.assertRedirects(r, reverse("smo:dettaglio", args=[smo.pk]), fetch_redirect_response=False)
        self.assertEqual([(p.programma, p.revisione_prima) for p in smo.elenco_programmi],
                         [("PRG-A", "R0"), ("PRG-B", "R2"), ("PRG-C", "R5")])
        pagina = self.client.get(reverse("smo:modifica", args=[smo.pk]))
        self.assertContains(pagina, 'value="PRG-C"')
        self.client.post(reverse("smo:modifica", args=[smo.pk]), {**base, "altri_programma": ["PRG-C"],
                                                                  "altri_revisione_prima": ["R6"],
                                                                  "altri_programma_origine": [""]})
        smo = SMO.objects.get()
        self.assertEqual([p.testo for p in smo.elenco_programmi], ["PRG-A R0", "PRG-C R6"])
        self.assertIn("Altri programmi:", smo.eventi.filter(tipo="MODIFICATA").get().testo)

    def test_form_rifiuta_doppioni_e_righe_senza_programma(self):
        self.client.force_login(self.redattore)
        base = {"pn": "PN-PROVA-1", "origine": "MIGLIORIA", "priorita": "NORMALE", "mod_programma": "on",
                "programma": "PRG-A", "motivazione": "m", "descrizione": "d", "azione": "bozza"}
        for altri, rev in ((["prg-a"], [""]), ([""], ["R1"])):
            r = self.client.post(reverse("smo:nuova"), {**base, "altri_programma": altri, "altri_revisione_prima": rev})
            self.assertEqual(r.status_code, 200)
        self.assertFalse(SMO.objects.exists())

    def test_esecuzione_una_revisione_per_programma_una_firma(self):
        smo = self._con_altri("PRG-B", "PRG-C")
        sv.emetti_smo(smo, self.redattore)
        b, c = programmi.altri(smo)
        with self.assertRaises(sv.ErroreFlusso):
            sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1", revisioni={b.pk: "R3"})
        self.client.force_login(self.cam)
        pagina = self.client.get(reverse("smo:dettaglio", args=[smo.pk]))
        self.assertContains(pagina, f'name="revisione_dopo_{c.pk}"')
        self.client.post(reverse("smo:azione", args=[smo.pk]), {
            "tipo": "esegui", "esito": "fatto", "revisione_dopo": "R1", f"revisione_dopo_{b.pk}": "R3",
            f"revisione_dopo_{c.pk}": "R1", **self._firma(self.cam, "FIRMA")})
        smo = SMO.objects.get(pk=smo.pk)
        self.assertEqual(smo.stato, S.DA_VERIFICARE)
        self.assertEqual([(p.programma, p.revisione_dopo) for p in smo.elenco_programmi],
                         [("MZ3-003-R0-1", "R1"), ("PRG-B", "R3"), ("PRG-C", "R1")])
        self.assertEqual(list(smo.firme.values_list("casella", flat=True)), ["ESECUTORE"])

    def test_pdf_elenco_fino_a_tre_poi_pagina_due(self):
        from . import pdf

        self.assertEqual(_pagine(pdf.render(self._con_altri("PRG-B", "PRG-C"))), 1)
        self.assertEqual(_pagine(pdf.render(self._con_altri("PRG-B", "PRG-C", "PRG-D"))), 2)
        tanti = self._con_altri(*[f"PRG-{i:02d}" for i in range(60)])
        self.assertEqual(_pagine(pdf.render(tanti)), 3)    # 61 righe: la pagina 2 non basta, continua alla 3

    def test_ricerca_e_suggerimenti_trovano_ogni_programma(self):
        from . import suggerimenti

        smo = self._con_altri("ZK9-ALTRO-77")
        self.client.force_login(self.redattore)
        elenco = self.client.get(reverse("smo:elenco"), {"q": "ZK9-ALTRO"})
        self.assertContains(elenco, smo.numero)
        self.assertContains(elenco, "+ altri 1")
        self.assertEqual(SMO.objects.filter(programmi.q_programma("zk9-altro")).count(), 1)
        self.assertIn("ZK9-ALTRO-77", [v["valore"] for v in suggerimenti.suggerisci("programma", "", "PN-PROVA-1")])
        dati = self.client.get(reverse("api_global_search"), {"q": "ZK9-ALTRO"}).json()
        self.assertTrue(any(x["tipo"] == "smo" and smo.numero in x["label"] and "ZK9-ALTRO-77" in x["sub"]
                            for x in dati["results"]))

    def test_scheda_pn_riceve_tutti_i_programmi(self):
        from .collegamenti import per_pn

        self._con_altri("ZK9-SECONDO")
        self._smo()
        with self.assertNumQueries(2):      # SMO + programmi (prefetch), non una query per riga
            elenco = per_pn("PN-PROVA-1")
            nomi = [[p.programma for p in s.elenco_programmi] for s in elenco]
        self.assertEqual(nomi, [["MZ3-003-R0-1"], ["MZ3-003-R0-1", "ZK9-SECONDO"]])


class CodaRetryTest(SmoBase):
    def test_retry_di_django_q_sopra_i_lavori_lunghi_delle_smo(self):
        """Il retry vale per tutti i lavori: sotto il timeout della lettura AI la stessa scheda ripartiva due volte."""
        from django.conf import settings

        from security.services import letture

        from . import tasks

        retry = settings.Q_CLUSTER["retry"]
        self.assertGreaterEqual(retry, 1000)
        self.assertGreater(retry, settings.Q_CLUSTER["timeout"])
        self.assertGreater(retry, tasks.TIMEOUT)
        self.assertGreater(retry, letture.TIMEOUT_CODA)
