"""Copertura formativa: vista «Iscritti ai corsi», persone di un reparto, report, azioni e andamento."""
from datetime import timedelta
from io import BytesIO
from unittest import mock

from django.contrib.messages import get_messages
from django.urls import reverse
from openpyxl import load_workbook

from .models_formazione import TrainingAssignment, TrainingEmployeeRecord, TrainingEnrollment, TrainingSession
from .models_solleciti import CoperturaMese
from .services import copertura_reparti as cr
from .services.training_eligibility import righe_gap_formativo
from .tests_copertura_reparti import _Base


class _Iscritti(_Base):
    """«Nomina» non è collegata a nessuno: ci sono solo gli iscritti (a fatto, b da fare)."""

    def setUp(self):
        super().setUp()
        self.nomina = self._corso("CR-3", "Nomina auditor")
        self.sess = TrainingSession.objects.create(corso=self.nomina, codice_sessione="CR-3-E1", modalita="IN_SEDE",
                                                   stato="COMPLETATA", data_inizio=self.oggi, data_fine=self.oggi)
        for pid, stato in ((self.a, "COMPLETATO"), (self.b, "ISCRITTO"), (self.c, "RITIRATO")):
            TrainingEnrollment.objects.create(sessione=self.sess, legacy_anagrafica_id=pid, stato=stato)
        TrainingEmployeeRecord.objects.create(corso=self.nomina, sessione=self.sess, legacy_anagrafica_id=self.a,
                                              data_completamento=self.oggi, idoneo=True)

    def _pagina(self, **dati):
        return self.client.get(reverse("anagrafica:formazione_copertura"), dati)

    def _report(self, tipo, **dati):
        r = self.client.get(reverse("anagrafica:formazione_copertura_report", args=[tipo]), dati)
        self.assertEqual(r.status_code, 200)
        return r


class VistaIscrittiTests(_Iscritti):
    def _voci(self):
        info = {}
        righe_gap_formativo(vista="iscritti", info=info)
        return info

    def test_conta_solo_chi_e_iscritto(self):
        voci = {(v.persona, v.corso.pk): v.stato for v in self._voci()["voci"]}
        self.assertEqual({p for p, c in voci if c == self.nomina.pk}, {self.a, self.b})  # ritirato fuori
        self.assertEqual(voci[(self.b, self.nomina.pk)], "MAI_FREQUENTATO")
        # Obbligati ma non iscritti: qui non contano. Chi l'ha già fatto sì.
        self.assertEqual({p for p, c in voci if c == self.obbligo.pk}, {self.a})

    def test_griglia_tiene_i_corsi_da_completare(self):
        info = self._voci()
        g = cr.griglia(info["voci"], info["persone"])
        tenuta = cr.solo_da_completare(g)
        self.assertEqual(tenuta["n_corsi"], 3)
        self.assertNotIn(self.obbligo.pk, {r["corso"].pk for r in tenuta["righe"]})
        self.assertEqual([r["corso"].pk for r in cr.solo_da_completare(g, str(self.obbligo.pk))["righe"]],
                         [self.obbligo.pk])

    def test_elenco_chi_manca_e_chi_e_in_regola(self):
        dati = {"vista": "iscritti", "corso": self.nomina.pk}
        self.assertEqual([r["legacy_id"] for r in self._pagina(**dati).context["page_obj"]], [self.b])
        r = self._pagina(**dati, mostra="fatto")
        self.assertEqual([x["legacy_id"] for x in r.context["page_obj"]], [self.a])
        self.assertEqual(r.context["n_gap"], 1)  # le tessere contano sempre chi manca
        self.assertContains(r, "PDF di questo corso")

    def test_corso_spento_resta_solo_a_chi_l_ha_fatto(self):
        self.nomina.is_active = False
        self.nomina.save()
        self.assertEqual({v.persona for v in self._voci()["voci"] if v.corso.pk == self.nomina.pk}, {self.a})


class RepartoTests(_Iscritti):
    def test_persone_in_riga_corsi_in_colonna(self):
        r = self._pagina(vista="iscritti", reparto="Officina", modo="persone")
        m = r.context["matrice"]
        self.assertEqual([x["id"] for x in m["righe"]][-1:] and {x["id"] for x in m["righe"]}, {self.a, self.b})
        self.assertEqual((m["n_corsi"], {c.pk for c in m["colonne"]}), (3, {self.nomina.pk, self.online.pk}))
        self.assertContains(r, "Tutti i reparti")


class ReportTests(_Iscritti):
    def test_pdf(self):
        for tipo, dati in (("direzione", {}), ("reparti", {}), ("reparti", {"reparto": "Officina"}),
                           ("corso", {"corso": self.nomina.pk}), ("direzione", {"corso": 999999})):
            with self.subTest(tipo=tipo, **dati):
                r = self._report(tipo, vista="iscritti", **dati)
                self.assertTrue(r.content.startswith(b"%PDF"))
                self.assertIn("attachment", r["Content-Disposition"])

    def test_corso_da_scegliere_e_tipo_sconosciuto(self):
        url = lambda t: reverse("anagrafica:formazione_copertura_report", args=[t])  # noqa: E731
        self.assertRedirects(self.client.get(url("corso")), reverse("anagrafica:formazione_copertura"),
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get(url("altro")).status_code, 404)

    def test_excel_con_quattro_fogli(self):
        wb = load_workbook(BytesIO(self._report("excel", vista="iscritti").content))
        self.assertEqual(wb.sheetnames, ["Riepilogo", "Corso per reparto", "Chi manca", "Chi è in regola"])
        self.assertIn("CR-1", {r[0].value for r in wb["Corso per reparto"].iter_rows(min_row=2)})
        self.assertEqual(sum(1 for r in wb["Chi manca"].iter_rows(min_row=2) if r[3].value == "CR-3"), 1)

    def test_rispetta_le_schede_visibili(self):
        with mock.patch("anagrafica.views._helpers._ambito_visibili", return_value={self.b}):
            wb = load_workbook(BytesIO(self._report("excel", vista="iscritti").content))
        self.assertEqual(wb["Chi è in regola"].max_row, 1)


class AzioneTests(_Iscritti):
    url = property(lambda self: reverse("anagrafica:formazione_copertura_azione"))

    def _voce(self, corso, pid):
        return f"{corso.pk}:{pid}"

    def test_assegna_salta_chi_e_in_regola(self):
        self.client.post(self.url, {"azione": "assegna", "voce": [
            self._voce(self.obbligo, self.a), self._voce(self.obbligo, self.b), self._voce(self.nomina, self.b)]})
        self.assertEqual(set(TrainingAssignment.objects.exclude(corso=self.online)
                             .values_list("corso_id", "legacy_anagrafica_id")),
                         {(self.obbligo.pk, self.b), (self.nomina.pk, self.b)})

    def test_edizione_un_corso_solo(self):
        r = self.client.post(self.url, {"azione": "edizione", "voce": [self._voce(self.obbligo, self.b),
                                                                      self._voce(self.obbligo, self.c)]})
        self.assertIn(reverse("anagrafica:formazione_sessione_create"), r.url)
        self.assertEqual(self.client.session["rinnovo_preselect"]["ids"], [self.b, self.c])
        r = self.client.post(self.url, {"azione": "edizione", "voce": [self._voce(self.obbligo, self.b),
                                                                      self._voce(self.nomina, self.b)]})
        self.assertIn("un solo corso", str(list(get_messages(r.wsgi_request))[-1]))

    def test_fuori_ambito_o_senza_permesso_non_assegna(self):
        dati = {"azione": "assegna", "voce": [self._voce(self.obbligo, self.b)], "back": "https://example.com/"}
        with mock.patch("anagrafica.views._helpers._ambito_visibili", return_value={self.a}):
            r = self.client.post(self.url, dati)
        self.assertEqual(r.url, reverse("anagrafica:formazione_copertura"))
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.client.post(self.url, dati)
        self.assertFalse(TrainingAssignment.objects.filter(corso=self.obbligo).exists())


class AndamentoTests(_Iscritti):
    def test_il_mese_si_riscrive_e_la_variazione_parte_dal_primo(self):
        cr.salva_mese(self.oggi)
        n = CoperturaMese.objects.count()
        cr.salva_mese(self.oggi)
        self.assertEqual(CoperturaMese.objects.count(), n)
        prima = self.oggi.replace(day=1) - timedelta(days=1)
        CoperturaMese.objects.create(mese=prima.replace(day=1), vista="obbligatori", totale=4, in_regola=0)
        a = cr.andamento("obbligatori")
        self.assertEqual((a["righe"][0]["nome"], a["righe"][0]["variazione"]), ("Azienda", 33))
        self.assertContains(self._pagina(), "Andamento per mese")
        with mock.patch("anagrafica.views._helpers._ambito_visibili", return_value={self.a}):
            self.assertNotContains(self._pagina(), "Andamento per mese")
