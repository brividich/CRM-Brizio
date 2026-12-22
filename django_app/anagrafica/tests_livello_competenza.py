"""Livelli 0-3 sulla competenza, uno per persona (briefing 21/12/2026). Solo dati sintetici."""
from importlib import import_module

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente

from .models import (
    AbilitazioneMacchina, AbilitazioneMacchinaVoce, CompetenzaCatalogo, CompetenzaSkm,
    LivelloCompetenza, SkillMatrixConfig, TipoQualifica, ValutazioneCompetenzaStorico, VoceMacchinaCatalogo,
)
from .models_skillmatrix import numero_competenza
from .services import competenze_catalogo as cat_svc
from .services import mansionario_competenze as comp
from .services import mansionario_regole
from .tests_mansionario import _ensure_anagrafica_table

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class LivelloCompetenzaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("lc_admin", "lc@example.invalid", "x")
        self.client.force_login(self.admin)
        self.tornio, self.fresa = [CompetenzaSkm.objects.create(competenza_key=f"LC-{n}", display=f"LC {n}",
                                                                tipo=CompetenzaSkm.TIPO_PROCESSO) for n in ("T", "F")]
        self.disegno = comp.salva_competenza(self.tornio, nome="Disegno LC")
        self.setup = comp.salva_competenza(self.tornio, nome="Set-up LC")
        self.disegno_f = comp.salva_competenza(self.fresa, nome="disegno lc")
        self.p = AnagraficaDipendente.objects.create(nome="ADA", cognome="ESEMPIO", aliasusername="lc.ada.t")
        self.ab_t, self.ab_f = [AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p.pk, competenza=m, livello="I")
                                for m in (self.tornio, self.fresa)]

    def _regole(self, regola, soglia):
        c = SkillMatrixConfig.get_instance()
        c.regola_multivoce, c.soglia_operativa = regola, soglia
        c.save()

    def test_configurazione_nuova_parte_dalla_regola_nuova(self):
        c = SkillMatrixConfig()
        self.assertEqual((c.regola_multivoce, c.soglia_operativa), ("MIN", "L"))

    def test_tabella_del_briefing(self):
        for livelli, atteso in ((("I", "O"), "I"), (("L", "U"), "L"), (("L", "O"), "L"), (("U", "O"), "U"),
                                (("U", "U"), "U"), (("O", "O"), "O"), (("", "O"), "I")):
            with self.subTest(livelli=livelli):
                voci = list(zip((self.disegno, self.setup), livelli, strict=True))
                self.assertEqual(comp.livello_calcolato(voci, "MIN"), atteso)
        self.assertEqual([numero_competenza(x) for x in ("I", "L", "U", "O", "")], ["0", "1", "2", "3", ""])

    def test_un_livello_solo_vale_su_tutte_le_mansioni(self):
        self._regole("MIN", "L")
        comp.registra_livelli(self.ab_t, {self.disegno.pk: "U", self.setup.pk: "O"}, user=self.admin)
        self.ab_t.refresh_from_db()
        self.ab_f.refresh_from_db()
        self.assertEqual((self.ab_t.livello, self.ab_f.livello), ("U", "U"))
        self.assertEqual(LivelloCompetenza.objects.filter(legacy_anagrafica_id=self.p.pk).count(), 2)
        comp.registra_livelli(self.ab_f, {self.disegno_f.pk: "L"}, user=self.admin)
        self.ab_t.refresh_from_db()
        self.assertEqual(self.ab_t.livello, "L")
        self.assertEqual(comp.valuta(self.ab_t).esito, comp.ABILITATO)  # L è operativo

    def test_senza_requisito_formale_resta_a_zero(self):
        self._regole("MIN", "L")
        patentino = TipoQualifica.objects.create(nome="Patentino LC")
        comp.salva_competenza(self.fresa, voce=self.disegno_f, nome="Disegno LC", qualifica_id=patentino.pk)
        comp.registra_livelli(self.ab_f, {self.disegno_f.pk: "O"}, user=self.admin)
        self.ab_f.refresh_from_db()
        val = comp.valuta(self.ab_f)
        self.assertEqual((self.ab_f.livello, val.esito, val.voci[0]["livello"]), ("I", comp.NON_ABILITATO, "I"))
        self.assertEqual(cat_svc.livelli_persona(self.p.pk)[self.disegno_f.catalogo_id], "O")  # quello registrato resta

    def test_unisci_tiene_un_livello_per_persona(self):
        altra = comp.salva_competenza(self.fresa, nome="Lettura disegno LC")
        for v, lv in ((self.setup, "L"), (altra, "O")):
            cat_svc.scrivi_livello(self.p.pk, v.catalogo_id, lv)
        cat_svc.unisci(altra.catalogo, self.setup.catalogo)
        self.assertEqual(cat_svc.livelli_persona(self.p.pk), {self.setup.catalogo_id: "L"})

    def test_pagina_regole_propone_la_nuova_e_applica_solo_dopo(self):
        self._regole("MEDIA_TETTO", "U")
        comp.registra_livelli(self.ab_t, {self.disegno.pk: "L", self.setup.pk: "O"}, user=self.admin)
        self.ab_t.refresh_from_db()
        self.assertEqual(self.ab_t.livello, "U")  # con la media di prima
        url = reverse("anagrafica:mansionario_regole")
        resp = self.client.get(url)
        self.assertContains(resp, "Regola nuova da applicare")
        dati = {"soglia": "L", "regola": "MIN", "uomo_solo": "1"}
        resp = self.client.post(url, {**dati, "azione": "prova"})
        self.assertEqual([(c["livello_prima"], c["livello_dopo"]) for c in resp.context["impatto"].cambi
                          if c["livello_prima"] != c["livello_dopo"]], [("U", "L")])
        self.assertEqual(SkillMatrixConfig.get_instance().regola_multivoce, "MEDIA_TETTO")
        self.client.post(url, {**dati, "azione": "applica"})
        self.ab_t.refresh_from_db()
        self.assertEqual((SkillMatrixConfig.get_instance().regola_multivoce, self.ab_t.livello), ("MIN", "L"))
        self.assertNotContains(self.client.get(url), "Regola nuova da applicare")
        self.assertEqual(mansionario_regole.simula("L", "MIN", 1).n_cambi, 0)

    def test_schermate_senza_minimo_ne_bloccante(self):
        self._regole("MIN", "L")
        for nome, args in (("mansionario_mansione", [self.tornio.pk]), ("mansionario_struttura_nuova", []),
                           ("mansionario_valuta", [self.tornio.pk, self.ab_t.pk]),
                           ("mansionario_competenza", [self.disegno.catalogo_id]),
                           ("mansionario_persona", [self.p.pk])):
            with self.subTest(nome):
                resp = self.client.get(reverse(f"anagrafica:{nome}", args=args))
                self.assertEqual(resp.status_code, 200)
                self.assertNotContains(resp, "loccante")
                self.assertNotContains(resp, "Livello minimo")

    def test_salvare_la_competenza_non_tocca_minimo_e_bloccante_di_prima(self):
        VoceMacchinaCatalogo.objects.filter(pk=self.setup.pk).update(livello_minimo="O", bloccante=True)
        self.setup.refresh_from_db()
        comp.salva_competenza(self.tornio, voce=self.setup, nome="Set-up LC")
        self.setup.refresh_from_db()
        self.assertEqual((self.setup.livello_minimo, self.setup.bloccante), ("O", True))

    def test_migrazione_copia_i_livelli(self):
        cat = self.disegno.catalogo_id
        AbilitazioneMacchinaVoce.objects.create(abilitazione=self.ab_t, voce=self.disegno, livello="O")
        AbilitazioneMacchinaVoce.objects.create(abilitazione=self.ab_f, voce=self.disegno_f, livello="L")
        AbilitazioneMacchinaVoce.objects.create(abilitazione=self.ab_t, voce=self.setup, livello="U")
        sola = CompetenzaCatalogo.objects.create(nome="Sola LC", chiave="sola lc")
        for catalogo_id, voce, mansione, lv in ((cat, self.disegno, self.tornio, "O"), (cat, self.disegno_f, self.fresa, "L"),
                                                (sola.pk, None, None, "U")):
            ValutazioneCompetenzaStorico.objects.create(legacy_anagrafica_id=self.p.pk, catalogo_id=catalogo_id, voce=voce,
                                                        mansione=mansione, competenza_nome="x", livello=lv)
        import_module("anagrafica.migrations.0334_livello_competenza").copia(apps, None)
        # Disegno: ultima valutazione (L), non la più alta. Set-up: senza storico vale com'è.
        self.assertEqual(cat_svc.livelli_persona(self.p.pk), {cat: "L", self.setup.catalogo_id: "U", sola.pk: "U"})
