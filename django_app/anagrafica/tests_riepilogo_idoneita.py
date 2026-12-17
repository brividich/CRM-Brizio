"""Scheda dipendente › Riepilogo «Idoneità e scadenze» (16/12/2026).

Un giudizio solo e un elenco «Da fare» senza doppioni al posto di stato operativo,
idoneità e quattro riquadri che ripetevano le stesse voci. Dati sintetici.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.test import SimpleTestCase
from django.urls import reverse

from anagrafica.services import conformita as cf
from anagrafica.tests_mansioni_rischio_b import OGGI, _Base


def _stato(**domini):
    vuoto = {"esito": cf.ESITO_NA, "dettagli": [], "voci": []}
    stato = {"complessivo": cf.ESITO_NA, "idoneita": cf._idoneita_vuota()}
    for chiave, *_resto in cf.DOMINI:
        stato[chiave] = domini.get(chiave, vuoto)
    if "idoneita" in domini:
        stato["idoneita"] = domini["idoneita"]
    stato["complessivo"] = cf._peggiore(d["esito"] for k, d in stato.items()
                                        if k in dict((c, 1) for c, *_r in cf.DOMINI) and d["esito"] != cf.ESITO_NA)
    return stato


class ElencoDaFareTests(SimpleTestCase):
    def test_stessa_voce_da_dominio_e_idoneita_compare_una_volta_con_le_origini(self):
        stato = _stato(
            formazione={"esito": cf.ESITO_WARN, "dettagli": ["ASPP: mancante"],
                        "voci": [cf._voce("formazione", "ASPP", cf.MANCANTE, origini=["Corso obbligatorio per tutti"])]},
            idoneita={"esito": cf.ESITO_WARN, "mancanti": ["Corso: ASPP"], "scaduti": [],
                      "voci": [cf._voce("formazione", "aspp", cf.MANCANTE, origini=["Mansione «Operaio T»"])]},
        )
        voci = cf.elenco_da_fare(stato)
        self.assertEqual(len(voci), 1)
        self.assertEqual(voci[0]["origini"], ["Corso obbligatorio per tutti", "Mansione «Operaio T»"])

    def test_vale_lo_stato_peggiore_e_lordine_e_scaduti_mancanti_in_scadenza(self):
        ieri, presto = date(2026, 1, 1), date(2027, 1, 10)
        stato = _stato(
            formazione={"esito": cf.ESITO_KO, "dettagli": [], "voci": [
                cf._voce("formazione", "BLSD", cf.IN_SCADENZA, presto),
                cf._voce("formazione", "Antincendio", cf.MANCANTE),
            ]},
            dpi={"esito": cf.ESITO_KO, "dettagli": [], "voci": [cf._voce("dpi", "Guanti", cf.SCADUTO, ieri)]},
            idoneita={"esito": cf.ESITO_KO, "mancanti": [], "scaduti": [], "voci": [
                cf._voce("formazione", "BLSD", cf.SCADUTO, ieri)]},
        )
        voci = cf.elenco_da_fare(stato)
        self.assertEqual([(v["nome"], v["stato"]) for v in voci],
                         [("BLSD", cf.SCADUTO), ("Guanti", cf.SCADUTO), ("Antincendio", cf.MANCANTE)])
        self.assertEqual(voci[0]["data"], ieri)


class RiepilogoTests(SimpleTestCase):
    def test_solo_corsi_mai_fatti_dice_da_completare_non_in_scadenza(self):
        stato = _stato(formazione={"esito": cf.ESITO_WARN, "dettagli": [], "voci": [
            cf._voce("formazione", "ASPP", cf.MANCANTE), cf._voce("formazione", "231", cf.MANCANTE),
            cf._voce("formazione", "BLSD", cf.IN_SCADENZA, date(2027, 3, 8))]})
        r = cf.riepilogo(stato)
        self.assertEqual((r["esito"], r["etichetta"]), (cf.ESITO_WARN, "Da completare"))
        self.assertEqual(r["sintesi"], "2 mai fatti · 1 in scadenza")

    def test_solo_in_scadenza(self):
        stato = _stato(qualifiche={"esito": cf.ESITO_WARN, "dettagli": [], "voci": [
            cf._voce("qualifiche", "PLE", cf.IN_SCADENZA, date(2027, 1, 5))]})
        r = cf.riepilogo(stato)
        self.assertEqual(r["etichetta"], "In scadenza")
        self.assertEqual({d["chiave"]: d["esito"] for d in r["domini"]}["qualifiche"], cf.ESITO_WARN)

    def test_visita_mai_fatta_dallidoneita_colora_il_bollino_visite(self):
        # Il dominio visite non conta le visite mai registrate (N/D): l'idoneità sì.
        stato = _stato(idoneita={"esito": cf.ESITO_WARN, "mancanti": ["Visita: Annuale"], "scaduti": [],
                                 "voci": [cf._voce("visite", "Annuale", cf.MANCANTE)]})
        r = cf.riepilogo(stato)
        visite = {d["chiave"]: d for d in r["domini"]}["visite"]
        self.assertEqual((visite["esito"], visite["n"]), (cf.ESITO_WARN, 1))

    def test_scaduto_vince(self):
        stato = _stato(dpi={"esito": cf.ESITO_KO, "dettagli": [], "voci": [
            cf._voce("dpi", "Guanti", cf.SCADUTO, date(2026, 1, 1))]})
        self.assertEqual(cf.riepilogo(stato)["etichetta"], "Non conforme — verificare")

    def test_senza_requisiti(self):
        r = cf.riepilogo(_stato())
        self.assertEqual((r["esito"], r["etichetta"], r["voci"]), (cf.ESITO_NA, "Nessun requisito applicabile", []))


class PartiDellaSchedaTests(_Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_sintesi_ha_giudizio_e_bollini_ma_non_il_profilo(self):
        r = self.client.get(reverse("anagrafica:dipendente_conformita_panel", args=[self.lid]) + "?parte=sintesi")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="conformita-panel"')
        self.assertNotContains(r, "Profilo di rischio")
        self.assertNotContains(r, "Idoneo con riserve")

    def test_profilo_ha_il_profilo_e_le_form_puntano_alla_sua_parte(self):
        r = self.client.get(reverse("anagrafica:dipendente_conformita_panel", args=[self.lid]) + "?parte=profilo")
        self.assertContains(r, 'id="conformita-profilo"')
        self.assertContains(r, "Profilo di rischio")
        self.assertContains(r, 'hx-target="#conformita-profilo"')
        self.assertContains(r, 'name="parte" value="profilo"')
        self.assertNotContains(r, '<span class="cf-head-label">')

    def test_stato_senza_problemi_non_mostra_il_riquadro_verde(self):
        url = reverse("anagrafica:dipendente_sicurezza_panel", args=[self.lid])
        r = self.client.get(url + "?parte=stato")
        self.assertNotContains(r, "Può operare nella mansione")
        self.assertNotContains(r, "Mansioni di rischio")
        # Senza parte resta il pannello intero (compatibilità).
        self.assertContains(self.client.get(url), "Può operare nella mansione")

    def test_stato_mostra_il_giudizio_di_non_idoneita(self):
        from anagrafica.models import VisitaMedica
        VisitaMedica.objects.create(legacy_anagrafica_id=self.lid, tipo=self.audiometria,
                                    data_svolgimento=OGGI - timedelta(days=1), esito="NON_IDONEO_TEMP")
        r = self.client.get(reverse("anagrafica:dipendente_sicurezza_panel", args=[self.lid]) + "?parte=stato")
        self.assertContains(r, "Non idoneo a operare")

    def test_mansioni_senza_eventi_nasconde_le_sezioni_vuote(self):
        r = self.client.get(reverse("anagrafica:dipendente_sicurezza_panel", args=[self.lid]) + "?parte=mansioni")
        self.assertContains(r, "Mansioni di rischio")
        self.assertNotContains(r, "Nessun evento registrato.")
        self.assertNotContains(r, "Può operare nella mansione")

    def test_scheda_ha_un_riquadro_solo(self):
        r = self.client.get(reverse("anagrafica:dipendente_detail", args=[self.lid]))
        self.assertContains(r, "Idoneità e scadenze")
        self.assertNotContains(r, "Mansioni di rischio e stato operativo")
        self.assertContains(r, 'id="mansione-rischio"')
