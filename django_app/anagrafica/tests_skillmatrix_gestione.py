"""Skill Matrix: matrice per reparto con CAR, scheda della cella, azioni ed export
(Excel, PDF «Report HUB», PDF «MOD.187»). Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from assets.models import Asset
from core.legacy_models import AnagraficaDipendente

from .models import (AbilitazioneMacchina, AbilitazioneMacchinaStorico, CompetenzaSkm, ProfiloMansioniPersona,
                     Reparto)
from .services import skillmatrix_vista as vista
from .tests import _ensure_anagrafica_table
from .tests_mansionario import regole_di_prima

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False, LEGACY_AUTH_ENABLED=False)
class SkillMatrixGestioneTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        regole_di_prima()
        self.admin = User.objects.create_superuser("skg", "skg@example.invalid", "x")
        self.client.force_login(self.admin)
        self.url = reverse("anagrafica:skill_matrix_macchina")
        self.car = AnagraficaDipendente.objects.create(cognome="CAPO", nome="ANNA", aliasusername="skg.capo")
        self.op = AnagraficaDipendente.objects.create(cognome="OPERAIO", nome="BRUNO", aliasusername="skg.op")
        self.rep = Reparto.objects.create(nome="CN5G", caporeparto_legacy_id=self.car.pk)
        self.macchine = []
        for nome in ("DM10 - DMC 85", "DM3 - DMC 85"):
            a = Asset.objects.create(asset_tag=f"SKG-{nome[:4]}", name=nome, asset_type="CNC", reparto="CN5G")
            self.macchine.append(CompetenzaSkm.objects.create(competenza_key=f"skg_{nome[:4]}", display=nome,
                                                              tipo="macchina", asset=a))
        self.proc = CompetenzaSkm.objects.create(competenza_key="skg_presetting", display="Presetting",
                                                 tipo="processo", reparto=self.rep)
        m10, m3 = self.macchine
        self.ab = AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.op.pk, asset=m3.asset, competenza=m3,
                                                      livello="L", prossima_revisione=date.today() - timedelta(days=3))
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.car.pk, asset=m10.asset, competenza=m10, livello="O")
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.car.pk, competenza=self.proc, livello="U")

    def test_matrice_per_reparto_car_per_primo_e_ordine_naturale(self):
        d = vista.costruisci()
        self.assertEqual([c["nome"] for c in d["colonne"]], ["DM3 - DMC 85", "DM10 - DMC 85", "Presetting"])
        self.assertEqual(d["gruppi_colonne"][0]["car"], "Capo Anna")
        self.assertEqual([r["nome_mod"] for r in d["righe"]], ["CAPO ANNA", "OPERAIO BRUNO"])
        self.assertEqual(d["righe"][0]["ruolo"], "CAR CN5G")
        self.assertEqual(d["colonne"][0]["conta"]["L"], 1)
        self.assertEqual(d["n_rivalutare"], 1)
        self.assertEqual([r["lid"] for r in vista.costruisci(solo="rivalutare")["righe"]], [self.op.pk])
        self.assertNotIn("Presetting", [c["nome"] for c in vista.costruisci(solo_macchine=True)["colonne"]])

    def test_pagina_e_scheda(self):
        r = self.client.get(self.url)
        self.assertContains(r, "CAR")
        self.assertContains(r, "PDF · MOD.187")
        m3 = self.macchine[1]
        r = self.client.get(reverse("anagrafica:skm_scheda"), {"lid": self.op.pk, "comp": m3.pk})
        self.assertContains(r, "Cambia livello")
        self.assertContains(r, "scaduta")

    def _azione(self, **dati):
        dati.setdefault("lid", self.op.pk)
        dati.setdefault("comp", self.macchine[1].pk)
        return self.client.post(reverse("anagrafica:skm_azione"), dati)

    def test_cambia_livello_vuole_il_motivo_e_lo_storicizza(self):
        self._azione(azione="livello", livello="U")
        self.ab.refresh_from_db()
        self.assertEqual(self.ab.livello, "L")
        r = self._azione(azione="livello", livello="U", motivo="prova pratica superata")
        self.assertIn("apri=", r["Location"])
        self.ab.refresh_from_db()
        self.assertEqual(self.ab.livello, "U")
        self.assertIn("prova pratica superata",
                      AbilitazioneMacchinaStorico.objects.filter(legacy_anagrafica_id=self.op.pk).latest("id").note)

    def test_abilita_dalla_matrice_non_scrive_passa_dalla_richiesta(self):
        m10 = self.macchine[0]
        self._azione(azione="abilita", comp=m10.pk, livello="U", motivo="scorciatoia")
        self.assertFalse(AbilitazioneMacchina.objects.filter(legacy_anagrafica_id=self.op.pk, asset=m10.asset).exists())
        r = self.client.get(reverse("anagrafica:skm_scheda"), {"lid": self.op.pk, "comp": m10.pk})
        self.assertContains(r, "Chiedi l'abilitazione")
        self.assertContains(r, f"tipo=aggiunta&amp;persona={self.op.pk}&amp;mansione={m10.pk}")
        self.assertNotContains(r, 'value="abilita"')

    def test_sospendi_togli_orario_revisione(self):
        m10 = self.macchine[0]
        nuova = AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.op.pk, asset=m10.asset, competenza=m10,
                                                    livello="I")
        self._azione(azione="sospendi")
        self.ab.refresh_from_db()
        self.assertEqual(self.ab.stato, "sospesa")
        self._azione(azione="togli", motivo="cambio reparto")
        self.ab.refresh_from_db()
        self.assertFalse(self.ab.in_lista)
        self._azione(azione="orario", orario="T2")
        self.assertEqual(ProfiloMansioniPersona.objects.get(legacy_anagrafica_id=self.op.pk).orario, "T2")
        self.client.post(reverse("anagrafica:skm_azione"), {"azione": "revisione_blocco", "persone": f"{self.op.pk}",
                                                            "data": "2027-05-31"})
        nuova.refresh_from_db()
        self.assertEqual(nuova.prossima_revisione, date(2027, 5, 31))

    def test_senza_permesso_di_gestione_niente_modifiche(self):
        semplice = User.objects.create_user("skg_u", "u@example.invalid", "x")
        self.client.force_login(semplice)
        self._azione(azione="livello", livello="O", motivo="x")
        self.ab.refresh_from_db()
        self.assertEqual(self.ab.livello, "L")

    def test_export_excel_e_pdf(self):
        r = self.client.get(self.url, {"format": "xlsx"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        for formato in ("pdf_hub", "pdf_mod"):
            r = self.client.get(self.url, {"format": formato})
            self.assertEqual(r["Content-Type"], "application/pdf")
            self.assertTrue(r.content.startswith(b"%PDF"))
        r = self.client.get(self.url, {"format": "csv", "persone": str(self.op.pk)})
        testo = r.content.decode("utf-8-sig")
        self.assertIn("Operaio Bruno", testo)
        self.assertNotIn("Capo Anna", testo)

    def test_pdf_con_molte_colonne_e_righe_resta_su_un_foglio_a3(self):
        import fitz
        rep = Reparto.objects.create(nome="ALTRO")
        for i in range(140):
            c = CompetenzaSkm.objects.create(competenza_key=f"skg_p{i}", display=f"Processo {i}", tipo="processo", reparto=rep)
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.op.pk, competenza=c, livello="U")
        for formato in ("pdf_mod", "pdf_hub"):
            doc = fitz.open(stream=self.client.get(self.url, {"format": formato}).content, filetype="pdf")
            self.assertEqual(doc.page_count, 1, formato)
            self.assertEqual((round(doc[0].rect.width), round(doc[0].rect.height)), (1191, 842), formato)

    # ── La Skill Matrix di una sola macchina (?colonna= / ?macchina=) ─────────
    def test_una_sola_macchina_dalla_colonna_e_dall_asset(self):
        m10, m3 = self.macchine
        # Le intestazioni della matrice intera aprono la colonna.
        r = self.client.get(self.url)
        self.assertContains(r, f'href="?colonna={m3.pk}&amp;data=')
        self.assertIsNone(r.context["colonna_sel"])
        for parametri in ({"colonna": m3.pk}, {"macchina": m3.asset_id}):
            r = self.client.get(self.url, parametri)
            self.assertEqual(r.status_code, 200)
            self.assertEqual([c["nome"] for c in r.context["macchine"]], ["DM3 - DMC 85"])
            self.assertEqual([x["lid"] for x in r.context["righe"]], [self.op.pk])
            info = r.context["colonna_sel"]
            self.assertEqual((info["in_lista"], info["operativi"]), (1, 0))
            self.assertContains(r, "Solo DM3 - DMC 85")
            self.assertContains(r, "mostra tutta la matrice")
            self.assertContains(r, "Prossima rivalutazione")
            self.assertContains(r, "In addestramento")
            self.assertContains(r, "da rivalutare")
            self.assertNotContains(r, f'data-lid="{self.car.pk}"')
            # La cella apre la stessa scheda della matrice intera.
            self.assertContains(r, f'data-k="{self.op.pk}-{m3.pk}"')

    def test_caselle_vuote_leggere_e_menu_senza_ricerche_ripetute(self):
        from unittest import mock

        from .subnav_gates import _pagina

        r = self.client.get(self.url)
        self.assertContains(r, '<td class="v"></td>')
        self.assertNotContains(r, 'class="sm-c vu"')
        self.assertContains(r, f'data-cid="{self.proc.pk}"')   # la scheda si apre da riga + intestazione
        _pagina.cache_clear()
        self.client.get(self.url)
        prima = _pagina.cache_info().misses
        with mock.patch("anagrafica.subnav_gates.resolve", side_effect=AssertionError("ricerca ripetuta")):
            self.client.get(self.url)
        self.assertEqual(_pagina.cache_info().misses, prima)

    def test_una_sola_colonna_vale_anche_per_un_processo_e_per_l_export(self):
        r = self.client.get(self.url, {"colonna": self.proc.pk})
        self.assertEqual([x["lid"] for x in r.context["righe"]], [self.car.pk])
        self.assertContains(r, "Solo Presetting")
        r = self.client.get(self.url, {"colonna": self.proc.pk, "format": "csv"})
        testo = r.content.decode("utf-8-sig")
        self.assertIn("Presetting", testo)
        self.assertNotIn("DM3", testo)

    def test_macchina_senza_nessuno_in_lista_e_macchina_non_abbinata(self):
        vuota = Asset.objects.create(asset_tag="SKG-VUO", name="DM20 - vuota", asset_type="CNC", reparto="CN5G")
        col = CompetenzaSkm.objects.create(competenza_key="skg_vuota", display="DM20 - vuota", tipo="macchina", asset=vuota)
        r = self.client.get(self.url, {"macchina": vuota.pk})
        self.assertEqual(r.context["colonna_sel"]["id"], col.pk)
        self.assertContains(r, "Nessuno è in lista su DM20 - vuota")
        fuori = Asset.objects.create(asset_tag="SKG-FUO", name="Carrello non abbinato", asset_type="CNC")
        r = self.client.get(self.url, {"macchina": fuori.pk})
        self.assertIsNone(r.context["colonna_sel"])
        self.assertContains(r, "non è una colonna della Skill Matrix")
        # Parametri sporchi: la pagina resta quella intera.
        self.assertEqual(self.client.get(self.url, {"colonna": "abc", "macchina": "99999999"}).status_code, 200)

    def test_scheda_macchina_conta_come_la_matrice(self):
        """Riquadro «Operatori abilitati» dell'asset = colonna della matrice: conta anche chi è in
        lista solo sulla mansione della macchina (senza ``asset``) e salta i cessati."""
        from .services import struttura_macchina

        m10, m3 = self.macchine
        nuovo = AnagraficaDipendente.objects.create(cognome="NUOVO", nome="CARLO", aliasusername="skg.nuovo")
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=nuovo.pk, competenza=m3, livello="U")
        AbilitazioneMacchina.objects.filter(legacy_anagrafica_id=nuovo.pk).update(asset=None)
        dati = struttura_macchina.operatori(m3.asset, con_nomi=True, apri_matrice=True)
        self.assertEqual({p["legacy_id"] for p in dati["persone"]}, {self.op.pk, nuovo.pk})
        self.assertEqual((dati["n_operativi"], dati["n_addestramento"]), (1, 1))
        self.assertIn(f"?macchina={m3.asset_id}", dati["url_matrice"])
        colonna = vista.costruisci(colonne_ids={m3.pk})["colonne"][0]
        self.assertEqual((colonna["totale"], colonna["operativi"]), (2, dati["n_operativi"]))
        self.assertEqual(struttura_macchina.operatori(m3.asset, con_nomi=True)["url_matrice"], "")
        r = self.client.get(reverse("assets:asset_view", args=[m3.asset_id]))
        self.assertContains(r, "Apri la Skill Matrix della macchina")
