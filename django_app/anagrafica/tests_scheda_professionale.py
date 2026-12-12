"""Scheda professionale del dipendente: elenco, scheda della persona, scheda laterale, export."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from .models import AbilitazioneMacchina
from .services import scheda_professionale as sp
from .services import sessioni as svc
from .tests_sessioni import _Scenario


class _Base(_Scenario):
    def setUp(self):
        super().setUp()
        oggi = timezone.localdate()
        self.sessione = self._aperta()
        svc.valuta(self.capo, self._riga(self.sessione, self.v_disegno), modalita="P", livello="L",
                   descrizione="Disegni letti in prova pratica", data_verifica=oggi)
        svc.valuta(self.capo, self._riga(self.sessione, self.v_misure), modalita="A", tutor_nome="Tutor di prova",
                   dal=oggi - timedelta(days=20), al=oggi + timedelta(days=160))
        self.ab_torno = AbilitazioneMacchina.objects.get(legacy_anagrafica_id=self.rossi, competenza=self.torno)

    def come(self, attore):
        self.client.force_login(attore.user)
        return mock.patch("anagrafica.services.richieste.attore", return_value=attore)

    def pannello(self, quale, uno, due=None, **params):
        nome, args = ("scheda_professionale_pannello2", [quale, uno, due]) if due else ("scheda_professionale_pannello", [quale, uno])
        return self.client.get(reverse(f"anagrafica:{nome}", args=args), params, HTTP_X_REQUESTED_WITH="fetch")


class VisibilitaTests(_Base):
    def test_chi_vede_chi(self):
        self.assertIn(self.rossi, sp.visibili(self.hr))
        self.assertIn(self.verdi, sp.visibili(self.hr))
        self.assertEqual(sp.visibili(self.capo), {self.rossi, self.bianchi})
        self.assertEqual(sp.visibili(self.persona), {self.rossi})
        self.assertEqual(sp.visibili(self.estraneo), {self.gialli})

    def test_scheda_e_pannelli_chiusi_a_chi_non_vede_la_persona(self):
        with self.come(self.estraneo):
            self.assertEqual(self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi])).status_code, 404)
            for tipo in ("persona", "competenze", "sessioni"):
                self.assertEqual(self.pannello(tipo, self.rossi).status_code, 404, tipo)
            self.assertEqual(self.pannello("mansione", self.rossi, self.ab_torno.pk).status_code, 404)
            r = self.client.get(reverse("anagrafica:schede_professionali"))
            self.assertEqual([x["id"] for x in r.context["righe"]], [self.gialli])

    def test_il_responsabile_vede_il_team_nell_elenco(self):
        with self.come(self.capo):
            r = self.client.get(reverse("anagrafica:schede_professionali"))
        self.assertEqual({x["id"] for x in r.context["righe"]}, {self.rossi, self.bianchi})
        self.assertNotContains(r, "{#")
        rossi = next(x for x in r.context["righe"] if x["id"] == self.rossi)
        self.assertIn("Tornio T9", [m["nome"] for m in rossi["mansioni"]])
        self.assertContains(r, reverse("anagrafica:scheda_professionale_pannello2", args=["mansione", self.rossi, self.ab_torno.pk]))


class SchedaTests(_Base):
    def test_sei_righe_con_i_conteggi(self):
        with self.come(self.capo):
            r = self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "{#")
        self.assertEqual((r.context["n_sessioni"], r.context["n_in_corso"], r.context["n_ritardo"]), (2, 1, 0))
        self.assertEqual(r.context["n_competenze"], 4)
        for etichetta in ("Ruolo", "Reparto", "Responsabile", "Mansioni", "Competenze", "Sessioni formative"):
            self.assertContains(r, f'<th scope="row">{etichetta}</th>', html=True)
        for sezione in ("mansionario", "competenze", "qualifiche", "sessioni", "richieste"):
            self.assertContains(r, f'id="{sezione}"')
        self.assertContains(r, "Nuova richiesta")

    def test_tabelle_della_cartella(self):
        with self.come(self.capo):
            c = self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi])).context
        codice = self.sessione.codice
        (s,) = c["c_sessioni"]
        self.assertEqual((s["codice"], s["aperta"], s["ram"]), (codice, True, self.sessione.richiesta.codice))
        self.assertEqual(s["modi"], "P+A")
        torno = next(m for m in c["c_mansioni"] if m["id"] == self.ab_torno.pk)
        self.assertEqual((torno["sessione"]["codice"], torno["in_formazione"], torno["stato_mansione"]), (codice, True, "Attiva"))
        nomi = [x["nome"] for x in c["c_competenze"] if not x["formazione"]]
        self.assertEqual(len(nomi), len(set(nomi)), "una competenza, una riga")
        disegno = next(x for x in c["c_competenze"] if x["voce_id"] == self.v_disegno.pk and not x["formazione"])
        self.assertEqual((disegno["modo"], disegno["sessione"]["codice"]), ("P", codice))
        misure = [x for x in c["c_competenze"] if x["voce_id"] == self.v_misure.pk and x["formazione"]]
        self.assertEqual(len(misure), 1)
        self.assertIsNone(misure[0]["valutata_il"])
        (r,) = c["c_richieste"]
        self.assertEqual((r["codice"], r["sessione"]["codice"], r["respinta"]), (self.sessione.richiesta.codice, codice, False))

    def test_mansione_revocata_resta_in_scheda(self):
        from .models_richieste import RichiestaCompetenze as R
        from .services import richieste as rq

        r = self._ram(tipo=R.TIPO_RIMOZIONE, mansione_id=self.fresa.pk, livello="", motivazione="Cambio di reparto")
        rq.decidi(self.rdd, r, approva=True)
        with self.come(self.capo):
            risposta = self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi]))
        (rev,) = risposta.context["c_revocate"]
        self.assertEqual((rev["nome"], rev["codice"], rev["da"]), (self.fresa.nome, r.codice, self.rdd.nome))
        self.assertNotIn(self.fresa.pk, [m["mansione_id"] for m in risposta.context["c_mansioni"]])
        self.assertNotIn(self.fresa.pk, [m["mansione_id"] for m in risposta.context["c_attivabili"]])
        self.assertContains(risposta, "Revocata")
        # Riassegnata: non è più revocata.
        rq.decidi(self.rdd, self._ram(mansione_id=self.fresa.pk), approva=True)
        self.assertEqual(sp.mansioni_revocate(self.rossi, sp.mansioni_persona(self.rossi)), [])

    def test_qualifica_richiesta_dalla_competenza(self):
        from .models import DipendenteQualifica, TipoQualifica

        tipo = TipoQualifica.objects.create(nome="Qualifica richiesta di prova", durata_mesi=12)
        self.v_misure.qualifica = tipo
        self.v_misure.save(update_fields=["qualifica"])
        with self.come(self.capo):
            r = self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi]))
        (q,) = [x for x in r.context["c_qualifiche"] if x["nome"] == tipo.nome]
        self.assertEqual((q["stato"], q["mancante"], q["serve_per"]), ("Mancante", True, ["Misure"]))
        misure = next(x for x in r.context["c_competenze"] if x["voce_id"] == self.v_misure.pk)
        self.assertIn("qualifica", misure["manca"])
        self.assertContains(r, "Manca il requisito")
        DipendenteQualifica.objects.create(legacy_anagrafica_id=self.rossi, tipo=tipo,
                                           data_scadenza=timezone.localdate() + timedelta(days=200))
        (q,) = [x for x in sp.cartella_qualifiche(self.rossi, sp.mansioni_persona(self.rossi)) if x["nome"] == tipo.nome]
        self.assertEqual((q["stato"], q["serve_per"]), ("Attiva", ["Misure"]))

    def test_la_scheda_non_supera_il_tetto_di_letture(self):
        """Guardia di velocità: le letture della scheda non crescono con sessioni e richieste."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with self.come(self.hr):
            url = reverse("anagrafica:scheda_professionale", args=[self.rossi])
            self.client.get(url)
            with CaptureQueriesContext(connection) as prima:
                self.client.get(url)
            svc.aggiungi_lezione(self.hr, self.sessione, data=timezone.localdate(), ore="2", argomento="Prova")
            self._ram(tipo="competenza", mansione_id=None, competenza_id=self.disegno.pk, livello="U", motivazione="Polivalenza")
            with CaptureQueriesContext(connection) as dopo:
                self.client.get(url)
        self.assertLessEqual(len(dopo), len(prima) + 3, "una richiesta in più non deve moltiplicare le letture")
        self.assertLess(len(prima), 70)

    def test_qualifiche_con_stato_e_scadute_prima(self):
        from .models import DipendenteQualifica, TipoQualifica

        oggi = timezone.localdate()
        tipo_a = TipoQualifica.objects.create(nome="Qualifica di prova A", durata_mesi=24)
        tipo_b = TipoQualifica.objects.create(nome="Qualifica di prova B", durata_mesi=12)
        DipendenteQualifica.objects.create(legacy_anagrafica_id=self.rossi, tipo=tipo_a,
                                           data_conseguimento=oggi - timedelta(days=30), data_scadenza=oggi + timedelta(days=700))
        DipendenteQualifica.objects.create(legacy_anagrafica_id=self.rossi, tipo=tipo_b,
                                           data_conseguimento=oggi - timedelta(days=400), data_scadenza=oggi - timedelta(days=35))
        with self.come(self.capo):
            r = self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi]))
        self.assertEqual([(q["nome"], q["stato"]) for q in r.context["c_qualifiche"]],
                         [("Qualifica di prova B", "Scaduta"), ("Qualifica di prova A", "Attiva")])
        self.assertEqual(r.context["n_qualifiche_scadute"], 1)
        self.assertContains(r, "MOD.053 PDF")

    def test_le_richieste_che_non_puo_vedere_non_entrano(self):
        from .services import scheda_professionale as sp
        with mock.patch("anagrafica.services.richieste.puo_vedere", return_value=False):
            self.assertEqual(sp.cartella_richieste(self.rossi, self.capo), [])

    def test_la_persona_apre_la_sua_e_non_chiede(self):
        with self.come(self.persona):
            r = self.client.get(reverse("anagrafica:scheda_professionale", args=[self.rossi]))
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, "Nuova richiesta")
            self.assertNotContains(r, "Tutte le schede")
            self.assertEqual(self.client.get(reverse("anagrafica:scheda_professionale", args=[self.bianchi])).status_code, 404)

    def test_filtri_dell_elenco(self):
        with self.come(self.hr):
            url = reverse("anagrafica:schede_professionali")
            tutte = self.client.get(url).context["totale"]
            r = self.client.get(url, {"q": "tornio"})
            self.assertEqual([x["id"] for x in r.context["righe"]], [self.rossi])
            self.assertEqual(r.context["totale"], tutte)
            r = self.client.get(url, {"reparto": self.in1.pk})
            self.assertTrue(all(x["reparto"]["id"] == self.in1.pk for x in r.context["righe"]))


class PannelliTests(_Base):
    def test_mansione_competenza_e_richiesta_precompilata(self):
        with self.come(self.capo):
            r = self.pannello("mansione", self.rossi, self.ab_torno.pk)
            self.assertContains(r, 'data-sp-titolo="Tornio T9"')
            self.assertContains(r, reverse("anagrafica:scheda_professionale_pannello2", args=["competenza", self.rossi, self.v_disegno.pk]))
            self.assertContains(r, f"tipo=aggiunta&amp;persona={self.rossi}&amp;mansione={self.torno.pk}")
            r = self.pannello("competenza", self.rossi, self.v_disegno.pk)
            self.assertContains(r, self.sessione.codice)
            self.assertEqual([x["cosa"] for x in r.context["sessioni"]], ["Lettura disegno"])
            self.assertEqual(len(r.context["storico"]), 1)
            self.assertContains(r, f"tipo=competenza&amp;persona={self.rossi}&amp;competenza={self.disegno.pk}")
            self.assertEqual(self.pannello("mansione", self.rossi, 999999).status_code, 404)
            self.assertEqual(self.pannello("altro", self.rossi).status_code, 404)

    def test_pannello_aperto_come_pagina_rimanda_alla_pagina_completa(self):
        scheda = reverse("anagrafica:scheda_professionale", args=[self.rossi])
        with self.come(self.hr):
            r = self.client.get(reverse("anagrafica:scheda_professionale_pannello", args=["persona", self.rossi]))
            self.assertRedirects(r, scheda, fetch_redirect_response=False)
            url = reverse("anagrafica:scheda_professionale_pannello2", args=["mansione", self.rossi, self.ab_torno.pk])
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r["Location"].startswith(scheda + "?apri="))
            r = self.client.get(reverse("anagrafica:scheda_professionale_pannello", args=["reparto", self.in1.pk]))
            self.assertTrue(r["Location"].startswith(reverse("anagrafica:schede_professionali") + "?apri="))

    def test_la_persona_non_ha_i_pulsanti_di_richiesta(self):
        with self.come(self.persona):
            r = self.pannello("mansione", self.rossi, self.ab_torno.pk)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Chiedi un livello più alto")

    def test_sessioni_con_filtro_e_competenze(self):
        with self.come(self.capo):
            r = self.pannello("sessioni", self.rossi)
            self.assertEqual(len(r.context["sessioni"]), 2)
            r = self.pannello("sessioni", self.rossi, tipo="apprendimento")
            self.assertEqual([x["cosa"] for x in r.context["sessioni"]], ["Misure"])
            self.assertContains(r, "tipo=apprendimento")
            r = self.pannello("competenze", self.rossi)
            self.assertContains(r, "Lettura disegno")
            self.assertNotContains(r, "{#")

    def test_ruolo_reparto_e_team_solo_con_persone_visibili(self):
        with self.come(self.capo):
            r = self.pannello("reparto", self.in1.pk)
            self.assertEqual(r.status_code, 200)
            self.assertTrue({x["id"] for x in r.context["persone"]} <= {self.rossi, self.bianchi})
            r = self.pannello("ruolo", self.op.pk)
            self.assertTrue({x["id"] for x in r.context["persone"]} <= {self.rossi, self.bianchi})
        with self.come(self.estraneo):
            self.assertEqual(self.pannello("reparto", self.in1.pk).status_code, 404)


class ExportTests(_Base):
    def _righe(self, chiave, **params):
        from .exports import EXPORT_SPECS

        richiesta = mock.Mock(GET=params)
        return EXPORT_SPECS[chiave].dataset(richiesta, "filtered")

    def test_elenco_solo_le_persone_visibili(self):
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            righe = self._righe("schede_professionali")
            self.assertEqual(len(righe), 2)
            self.assertEqual(len(self._righe("schede_professionali", q="tornio")), 1)
            self.assertIn("Tornio T9 (I)", next(r for r in righe if "Tornio" in r["mansioni"])["mansioni"])

    def test_sessioni_della_persona_e_rifiuto(self):
        from django.http import Http404

        with mock.patch("anagrafica.services.richieste.attore", return_value=self.capo):
            righe = self._righe("scheda_professionale_sessioni", persona=str(self.rossi))
            self.assertEqual({r["tipo"] for r in righe}, {"Pregressa", "Apprendimento"})
            self.assertEqual(len(self._righe("scheda_professionale_sessioni", persona=str(self.rossi), tipo="pregressa")), 1)
        with mock.patch("anagrafica.services.richieste.attore", return_value=self.estraneo):
            with self.assertRaises(Http404):
                self._righe("scheda_professionale_sessioni", persona=str(self.rossi))
            with self.assertRaises(Http404):
                self._righe("scheda_professionale_sessioni")

    def test_file_scaricabili(self):
        with self.come(self.hr):
            for chiave, extra in (("schede_professionali", {}), ("scheda_professionale_sessioni", {"persona": self.rossi})):
                for formato, tipo in (("pdf", "application/pdf"), ("xlsx", "spreadsheet")):
                    r = self.client.get(reverse("anagrafica:export", args=[chiave]), {"format": formato, "scope": "filtered", **extra})
                    self.assertEqual(r.status_code, 200, (chiave, formato))
                    self.assertIn(tipo, r["Content-Type"])
