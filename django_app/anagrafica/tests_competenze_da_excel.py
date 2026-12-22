"""«Carica le competenze»: lettura dei fogli, prova, scelte, «No» solo con la spunta, livelli. Dati sintetici."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente

from .models import AbilitazioneMacchina, CompetenzaCatalogo, CompetenzaSkm, Reparto, RuoloOperativo, SkillMatrixConfig, VoceMacchinaCatalogo
from .services import competenze_da_excel as svc
from .services import mansionario_competenze as comp
from .services import struttura_v8
from .services.competenze_catalogo import scrivi_livello
from .tests import _ensure_anagrafica_table
from .tests_struttura import _xlsx

User = get_user_model()
T = ["RUOLO", "REPARTO", "MANSIONE", "ABIL. (MEGA)", "Disegno T", "FOD T", "Montaggio 9100", "N. competenze «Sì»"]


def _foglio(*righe):
    return [["MATRICE COMPETENZE"], ["Sì = richiesta"], [], T, ["TIPO", "", "", "", "TRASV", "TEC", "TEC", ""], *righe,
            ["", "", "N. mansioni che richiedono la competenza", "", "1", "1", "0", ""]]


def _file(*righe, **fogli):
    return _xlsx({"INDICE": [["x"]], "MX_T": _foglio(*righe), "MX_VUOTO": [T, ["R", "REP T", "Pulizia T", "", "", "", "", ""]], **fogli})


UNA = ["R", "REP T", "Assemblaggio T", "Y", "Sì", "Sì", "No", "2"]


@override_settings(LEGACY_AUTH_ENABLED=False)
class CompetenzeDaExcelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("comp_admin", "comp@example.invalid", "x")
        self.client.force_login(self.admin)
        self.rep = Reparto.objects.create(nome="REP T")
        self.m = CompetenzaSkm.objects.create(competenza_key="ASS-T", display="Assemblaggio T", tipo="processo", reparto=self.rep)
        self.pul = CompetenzaSkm.objects.create(competenza_key="PUL-T", display="Pulizia T", tipo="processo", reparto=self.rep)
        self.url = reverse("anagrafica:competenze_da_excel")

    def _nomi(self, m=None, attiva=True):
        return set(VoceMacchinaCatalogo.objects.filter(mansione=m or self.m, attiva=attiva).values_list("nome", flat=True))

    def test_legge_solo_le_righe_compilate(self):
        f = svc.leggi(_file(UNA, ["R", "REP T", "Pulizia T", "", "Sì", "?", "", "1"]))
        self.assertEqual([r.si for r in f.righe], [["Disegno T", "FOD T"], ["Disegno T"]])
        self.assertEqual(f.righe[1].dubbie, ["FOD T", "Montaggio 9100"])
        self.assertEqual((f.fogli, f.vuoti), (["MX_T"], ["MX_VUOTO"]))

    def test_file_sbagliati(self):
        for contenuto, testo in ((b"no", "non si apre"), (_xlsx({"A": [["x"]]}), "MX_"),
                                 (_file(UNA, [*UNA[:4], "No", "Sì", "No", "1"]), "due volte")):
            with self.assertRaisesMessage(ValueError, testo):
                svc.leggi(contenuto)

    def test_prova_non_scrive_poi_carica_e_il_secondo_giro_non_cambia(self):
        r = svc.carica(_file(UNA))
        self.assertEqual((r.applicato, r.n_aggiunte, sorted(r.nuove)), (False, 2, ["Disegno T", "FOD T"]))
        self.assertFalse(VoceMacchinaCatalogo.objects.exists() or CompetenzaCatalogo.objects.exists())
        self.assertTrue(svc.carica(_file(UNA), applica=True).applicato)
        self.assertEqual(self._nomi(), {"Disegno T", "FOD T"})
        self.assertEqual(self._nomi(self.pul), set())
        self.assertFalse(VoceMacchinaCatalogo.objects.filter(catalogo__isnull=True).exists())
        r = svc.carica(_file(UNA), applica=True)
        self.assertEqual((r.mansioni, r.uguali, r.nuove), ([], 1, []))
        self.assertEqual(VoceMacchinaCatalogo.objects.count(), 2)

    def test_il_no_toglie_solo_con_la_spunta_e_il_si_riattiva(self):
        v = comp.salva_competenza(self.m, nome="Montaggio 9100")
        r = svc.carica(_file(UNA), applica=True)
        self.assertEqual(r.di_troppo[0]["competenze"], ["Montaggio 9100"])
        self.assertIn("Montaggio 9100", self._nomi())
        svc.carica(_file(UNA), applica=True, togli=True)
        self.assertEqual(self._nomi(attiva=False), {"Montaggio 9100"})
        svc.carica(_file([*UNA[:6], "Sì", "3"]), applica=True)
        v.refresh_from_db()
        self.assertTrue(v.attiva)

    def test_nomi_simili_da_scegliere(self):
        vecchia = comp.salva_competenza(self.pul, nome="Disegno TT").catalogo
        comp.salva_competenza(self.pul, nome="Montaggio 9001")
        riga = ["R", "REP T", "Assemblaggio T.", "", "Sì", "No", "Sì", "2"]
        r = svc.carica(_file(riga), applica=True)
        self.assertFalse(r.applicato)
        self.assertEqual([x["simile"] for x in r.dubbi_mansioni], [self.m])
        r = svc.carica(_file(riga), scelte_mansioni={r.dubbi_mansioni[0]["chiave"]: self.m.pk})
        self.assertEqual([x["nome"] for x in r.dubbi_competenze], ["Disegno T"])   # 9100 e 9001 non si propongono
        r = svc.carica(_file(riga), applica=True, scelte_mansioni={r.dubbi_mansioni[0]["chiave"]: self.m.pk},
                       scelte_competenze={r.dubbi_competenze[0]["chiave"]: vecchia.pk})
        self.assertTrue(r.applicato)
        self.assertEqual(self._nomi(), {"Disegno TT", "Montaggio 9100"})

    def test_responsabilita_del_suo_reparto_e_mansioni_assenti(self):
        altro = Reparto.objects.create(nome="REP ALTRO")
        ruolo = RuoloOperativo.objects.create(nome="CAR T")
        for rep in (self.rep, altro):
            rep.ruolo_responsabile = ruolo
            rep.save()
            struttura_v8.assicura_responsabilita(rep)
        r = svc.carica(_file(["CAR", "REP T", "Responsabilità del reparto", "", "Sì", "No", "No", "1"],
                             ["R", "REP T", "Zincatura elettrolitica", "", "Sì", "No", "No", "1"]), applica=True)
        self.assertEqual(self._nomi(CompetenzaSkm.objects.get(responsabilita_reparto=self.rep)), {"Disegno T"})
        self.assertEqual(self._nomi(CompetenzaSkm.objects.get(responsabilita_reparto=altro)), set())
        self.assertIn("Zincatura", r.da_decidere[0].oggetto)

    def test_la_prova_dice_a_chi_cambia_il_livello(self):
        cfg = SkillMatrixConfig.get_instance()
        cfg.regola_multivoce = SkillMatrixConfig.REGOLA_MIN
        cfg.save()
        p = AnagraficaDipendente.objects.create(nome="UNO", cognome="SINTETICO", aliasusername="comp.uno", reparto="REP T")
        voce = comp.salva_competenza(self.m, nome="Disegno T")
        ab = AbilitazioneMacchina.objects.create(legacy_anagrafica_id=p.pk, competenza=self.m, livello="U")
        scrivi_livello(p.pk, voce.catalogo_id, "U", voce=voce)
        self.assertEqual(svc.carica(_file(UNA)).livelli, [(p.pk, "Assemblaggio T", "U", "I")])
        ab.refresh_from_db()
        self.assertEqual(ab.livello, "U")
        svc.carica(_file(UNA), applica=True)
        ab.refresh_from_db()
        self.assertEqual(ab.livello, "I")

    def test_pagina(self):
        self.assertContains(self.client.get(reverse("anagrafica:mansionario_catalogo")), self.url)
        r = self.client.post(self.url, {"file": SimpleUploadedFile("c.xlsx", _file(UNA))})
        self.assertContains(r, "Fogli ancora da compilare")
        self.assertNotContains(r, "{#")
        r = self.client.post(self.url, {"sha": r.context["sha"], "azione": "applica"})
        self.assertContains(r, "Che cosa è cambiato")
        self.assertEqual(self._nomi(), {"Disegno T", "FOD T"})
        self.client.force_login(User.objects.create_user("comp_base", "b@example.invalid", "x"))
        self.assertEqual(self.client.get(self.url).status_code, 302)
