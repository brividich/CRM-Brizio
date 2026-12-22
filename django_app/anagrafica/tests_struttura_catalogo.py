"""Catalogo delle mansioni della Qualità: prova, scelte, reparti unici, capo e livelli conservati. Dati sintetici."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente

from .models import (AbilitazioneMacchina, AreaAziendale, CentroDiCosto, CompetenzaSkm, DipendenteAnagraficaAziendale,
                     Reparto)
from .services import reparto_unico, skillmatrix_vista
from .services import struttura_catalogo as cat
from .tests import _ensure_anagrafica_table
from .tests_struttura import _xlsx

User = get_user_model()
TESTATA = ["PROCESSO", "OWNER PROCESSO", "RUOLO", "REPARTO", "CENTRO DI COSTO", "MANSIONE", "RESPONSABILE",
           "Commenti", "Abilitazione"]


def _riga(ruolo, reparto, centro, mansione, resp="", ab=""):
    return ["PRODUZIONE", "OPM", ruolo, reparto, centro, mansione, resp, "", ab]


RIGHE = [
    _riga("Operatore T", "GRANDI S", "CC S", "DM90 - Fresa T"),
    _riga("CAR", "GRANDI S", "CC S", "Responsabilità del reparto", "Y"),
    _riga("Operatore T", "GRANDI L", "CC L", "DM91 - Fresa T"),
    _riga("CAR", "GRANDI L", "CC L", "Responsabilità del reparto", "Y"),
    _riga("Operatore T", "UFFICIO HSE", "N/A", "Pulizia locali", ab="Y"),
    _riga("ESM", "UFFICIO HSE", "N/A", "Responsabilità del reparto", "Y"),
]


def _file(righe=RIGHE, testata=TESTATA):
    return _xlsx({"MEGA MANSIONI": [testata, *righe]})


@override_settings(LEGACY_AUTH_ENABLED=False)
class CatalogoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("cat_admin", "cat@example.invalid", "x")
        self.client.force_login(self.admin)
        self.officina = Reparto.objects.create(nome="OFFICINA T")
        self.ut = Reparto.objects.create(nome="UT T")
        self.grandi = AreaAziendale.objects.create(nome="GRANDI", reparto=self.officina)
        self.hse = AreaAziendale.objects.create(nome="HSE", reparto=self.ut)
        self.vuota = AreaAziendale.objects.create(nome="VUOTA T", reparto=self.ut)
        self.capo, self.uno, self.due, self.misto = (
            AnagraficaDipendente.objects.create(nome=n, cognome="SINTETICO", aliasusername=f"cat.{n.lower()}", reparto="OFFICINA T")
            for n in ("CAPO", "UNO", "DUE", "MISTO"))
        for p in (self.capo, self.uno, self.due, self.misto):
            DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=p.pk, area="OFFICINA T", area_aziendale=self.grandi)
        Reparto.objects.filter(pk=self.officina.pk).update(caporeparto_legacy_id=self.capo.pk)
        self.m90 = self._mansione("DM90", "DM90")
        self.m91 = self._mansione("DM91", "DM91")
        self.pulizie = CompetenzaSkm.objects.create(competenza_key="PUL", display="Pulizia locale", tipo="processo", area=self.hse)
        for p, m, lv in ((self.uno, self.m90, "U"), (self.due, self.m91, "O"), (self.misto, self.m90, "L"), (self.misto, self.m91, "L")):
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=p.pk, competenza=m, livello=lv)

    def _mansione(self, chiave, nome):
        return CompetenzaSkm.objects.create(competenza_key=chiave, display=nome, tipo="processo", area=self.grandi)

    def _scelte(self):
        return {"scelte_reparti": {cat.norma("GRANDI S"): self.grandi.pk, cat.norma("UFFICIO HSE"): self.hse.pk},
                "scelte_mansioni": {cat.norma("Pulizia locali"): self.pulizie.pk}}

    def test_la_prova_propone_e_non_scrive(self):
        r = cat.carica(_file(), applica=True, user=self.admin)
        self.assertFalse(r.applicato)
        self.assertEqual(sorted(r.sospese), ["Mansione Pulizia locali", "Reparto GRANDI L", "Reparto UFFICIO HSE"]
                         if any(x["nome"] == "GRANDI L" and not x["certo"] for x in r.reparti)
                         else ["Mansione Pulizia locali", "Reparto GRANDI S", "Reparto UFFICIO HSE"])
        self.assertEqual({x["nome"]: x["area"] for x in r.reparti}["UFFICIO HSE"], self.hse)
        self.assertFalse(Reparto.objects.filter(nome__startswith="GRANDI").exists())
        self.assertFalse(CentroDiCosto.objects.exists())
        self.assertEqual(AreaAziendale.objects.get(pk=self.grandi.pk).nome, "GRANDI")

    def _carica(self):
        proposte = {x["chiave"] for x in cat.carica(_file()).reparti if not x["certo"]}
        scelte = self._scelte()
        if cat.norma("GRANDI L") in proposte:   # la proposta è una sola fra S e L: l'altro nasce nuovo
            scelte["scelte_reparti"] = {cat.norma("GRANDI L"): self.grandi.pk, cat.norma("UFFICIO HSE"): self.hse.pk}
        with self.captureOnCommitCallbacks(execute=True):
            r = cat.carica(_file(), applica=True, user=self.admin, **scelte)
        self.assertTrue(r.applicato, r.sospese)
        return r

    def test_ogni_area_diventa_un_reparto_col_suo_capo(self):
        self._carica()
        self.assertTrue(reparto_unico.attiva())
        for nome, centro in (("GRANDI S", "CC S"), ("GRANDI L", "CC L"), ("UFFICIO HSE", None)):
            area = AreaAziendale.objects.get(nome=nome)
            self.assertEqual(area.reparto.nome, nome)
            self.assertEqual(area.centro_di_costo.nome if area.centro_di_costo_id else None, centro)
        for nome in ("GRANDI S", "GRANDI L"):
            rep = Reparto.objects.get(nome=nome)
            self.assertEqual((rep.caporeparto_legacy_id, rep.ruolo_responsabile.sigla), (self.capo.pk, "CAR"))
            resp = CompetenzaSkm.objects.get(responsabilita_reparto=rep)
            self.assertTrue(AbilitazioneMacchina.objects.filter(competenza=resp, legacy_anagrafica_id=self.capo.pk, in_lista=True).exists())
        self.assertFalse(AreaAziendale.objects.get(pk=self.vuota.pk).is_active)
        self.officina.refresh_from_db()
        self.assertFalse(self.officina.is_active)

    def test_persone_livelli_e_mansioni(self):
        r = self._carica()
        reparto = dict(DipendenteAnagraficaAziendale.objects.values_list("legacy_anagrafica_id", "area_aziendale__reparto__nome"))
        self.assertEqual((reparto[self.uno.pk], reparto[self.due.pk]), ("GRANDI S", "GRANDI L"))
        self.assertIn(reparto[self.misto.pk], {"GRANDI S", "GRANDI L"})
        self.assertIn(f"#{self.misto.pk}", [x.oggetto for x in r.da_decidere])
        self.assertEqual(AnagraficaDipendente.objects.get(pk=self.due.pk).reparto, "GRANDI L")
        self.m90.refresh_from_db()
        self.assertEqual((self.m90.nome, self.m90.area.nome), ("DM90 - Fresa T", "GRANDI S"))
        self.assertEqual(AbilitazioneMacchina.objects.get(competenza=self.m90, legacy_anagrafica_id=self.uno.pk).livello, "U")
        self.pulizie.refresh_from_db()
        self.assertEqual((self.pulizie.nome, self.pulizie.abilitazione_con_scadenza), ("Pulizia locali", True))
        self.assertEqual(self.pulizie.processo_sgi.codice, "PRC-PRD")

    def test_secondo_giro_non_cambia_niente(self):
        self._carica()
        r = cat.carica(_file(), applica=True, user=self.admin)
        self.assertTrue(r.applicato)
        self.assertEqual([(x.fase, x.azione, x.oggetto) for x in r.righe if x.azione != "segnala"], [])

    def test_errori_del_file(self):
        with self.assertRaisesMessage(ValueError, "due centri di costo"):
            cat.leggi(_file([*RIGHE, _riga("X", "GRANDI S", "CC ALTRO", "Altra")]))
        with self.assertRaisesMessage(ValueError, "Mancano le colonne"):
            cat.leggi(_file(testata=["A", "B"]))
        with self.assertRaisesMessage(ValueError, "più reparti"):
            cat.leggi(_file([*RIGHE, _riga("X", "GRANDI L", "CC L", "Pulizia locali")]))
        with self.assertRaisesMessage(ValueError, "non si apre"):
            cat.leggi(b"non e' un excel")

    def test_pagina_prova_e_carica(self):
        url = reverse("anagrafica:catalogo_struttura")
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"file": SimpleUploadedFile("c.xlsx", _file())})
        self.assertContains(r, "Quale reparto di oggi diventa")
        self.assertContains(r, "Mansioni con un nome simile")
        self.assertNotContains(r, "{#")
        dati = {"sha": r.context["sha"], "azione": "applica"}
        self.assertContains(self.client.post(url, dati), "non è stato caricato niente")
        dati |= {"rep_chiave": [x["chiave"] for x in r.context["dubbi"]], "rep_valore": [x["area"].pk for x in r.context["dubbi"]],
                 "man_chiave": [x["chiave"] for x in r.context["r"].simili], "man_valore": [0]}
        r = self.client.post(url, dati)
        self.assertContains(r, "Che cosa è cambiato")
        self.assertTrue(CompetenzaSkm.objects.filter(display="Pulizia locali").exists())
        pagina = self.client.get(reverse("anagrafica:aree_list"))
        self.assertTrue(pagina.context["reparto_unico"])
        self.assertNotContains(pagina, "+ Nuova area")

    def test_solo_amministrazione(self):
        self.client.force_login(User.objects.create_user("cat_base", "b@example.invalid", "x"))
        self.assertEqual(self.client.get(reverse("anagrafica:catalogo_struttura")).status_code, 302)

    def test_con_un_livello_solo_reparto_e_gemella_vanno_insieme(self):
        self._carica()
        centro = CentroDiCosto.objects.create(nome="CC NUOVO")
        self.client.post(reverse("anagrafica:area_create"), {"nome": "NUOVO T", "centro_di_costo": centro.pk})
        rep = Reparto.objects.get(nome="NUOVO T")
        self.assertEqual(reparto_unico.gemella(rep).centro_di_costo, centro)
        self.client.post(reverse("anagrafica:area_edit", args=[rep.pk]), {"nome": "NUOVO BIS", "is_active": "1"})
        self.assertEqual(AreaAziendale.objects.get(reparto=rep).nome, "NUOVO BIS")
        self.assertTrue(reparto_unico.attiva())
        self.client.post(reverse("anagrafica:area_delete", args=[rep.pk]))
        self.assertFalse(AreaAziendale.objects.filter(nome="NUOVO BIS").exists())
        piena = Reparto.objects.get(nome="GRANDI S")
        self.client.post(reverse("anagrafica:area_delete", args=[piena.pk]))
        self.assertTrue(Reparto.objects.filter(pk=piena.pk).exists())

    def test_skill_matrix_per_mansioni_del_reparto(self):
        self._carica()
        CompetenzaSkm.objects.create(competenza_key="N", display="Senza nessuno", tipo="processo",
                                     area=AreaAziendale.objects.get(nome="GRANDI S"))
        tutta = skillmatrix_vista.costruisci()
        self.assertIn("GRANDI S", tutta["reparti"])
        self.assertNotIn("Senza nessuno", [c["nome"] for c in tutta["colonne"]])
        self.assertEqual(tutta["n_senza_persone"], 2)   # «Senza nessuno» e «Pulizia locali»
        self.assertIn("Senza nessuno", [c["nome"] for c in skillmatrix_vista.costruisci(reparto="GRANDI S")["colonne"]])
