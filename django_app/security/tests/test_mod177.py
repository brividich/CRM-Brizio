"""MOD.177 «E-mail gruppi e liste distribuzione»: scelta, contenuto, PDF, pubblicazione solo se cambia. Dati sintetici."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core import sharepoint_upload as sp
from core.models import UserOnboarding
from security.models import GruppoM365, MembroGruppoM365, PubblicazioneMod177, UtenteM365
from security.services import mod177


class _Dati(TestCase):
    def setUp(self):
        self.anna = UtenteM365.objects.create(entra_id="u1", nome="Anna Sintetica", upn="anna@esempio.invalid", email="anna@esempio.invalid",
                                              tipo=UtenteM365.TIPO_PERSONA, licenze=["BP"], alias_mail=["a.sint@esempio.invalid"])
        self.bruno = UtenteM365.objects.create(entra_id="u2", nome="Bruno Sintetico", upn="bruno@esempio.invalid", email="bruno@esempio.invalid",
                                               tipo=UtenteM365.TIPO_PERSONA, licenze=["BP"])
        self.casella = UtenteM365.objects.create(entra_id="u3", nome="Ordini", upn="ordini@esempio.invalid", email="ordini@esempio.invalid",
                                                 tipo=UtenteM365.TIPO_DA_CLASSIFICARE, licenze=[], abilitato=False,
                                                 alias_mail=["acquisti.vecchio@esempio.invalid", "ordini@esempio.onmicrosoft.com"])
        self.lista = GruppoM365.objects.create(entra_id="g1", nome="Qualità", email="qualita@esempio.invalid",
                                               tipo=GruppoM365.TIPO_DISTRIBUZIONE, membri_n=2, alias_mail=["quality@esempio.invalid"])
        self.altro = GruppoM365.objects.create(entra_id="g2", nome="Team prova", email="team@esempio.invalid", tipo=GruppoM365.TIPO_M365)
        MembroGruppoM365.objects.create(gruppo=self.lista, membro_id="u1", nome="Anna S", utente=self.anna)
        MembroGruppoM365.objects.create(gruppo=self.lista, membro_id="x9", nome="Fornitore", email="f@esterno.invalid", esterno=True)
        self.user = get_user_model().objects.create(username="mod177_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)

    def _scegli(self):
        self.lista.nel_mod177, self.lista.mod177_alias = True, ["quality@esempio.invalid"]
        self.lista.save()
        self.casella.nel_mod177, self.casella.mod177_alias = True, ["acquisti.vecchio@esempio.invalid"]
        self.casella.save()
        self.casella.mod177_usata_da.set([self.bruno])

    def _destinazione(self):
        mod177.salva_impostazione(mod177.K_DRIVE, "b!drive")
        mod177.salva_impostazione(mod177.K_CARTELLA, "")
        mod177.salva_impostazione(mod177.K_CARTELLA_URL, "https://esempio.sharepoint.com/CN%20Documentazione")


class ContenutoTests(_Dati):
    def test_solo_scelti_con_membri_alias_e_chi_usa_la_casella(self):
        self._scegli()
        d = mod177.dati()
        self.assertEqual([v["indirizzo"] for v in d["voci"]], ["ordini@esempio.invalid", "qualita@esempio.invalid"])
        lista = d["voci"][1]
        self.assertEqual((lista["tipo"], lista["membri"]), ("lista", ["Anna Sintetica", "Fornitore (esterno)"]))
        self.assertEqual(d["voci"][0], {"indirizzo": "ordini@esempio.invalid", "nome": "Ordini", "tipo": "condivisa", "membri": ["Bruno Sintetico"]})
        self.assertEqual(d["alias"], [("acquisti.vecchio@esempio.invalid", "ordini@esempio.invalid"),
                                      ("quality@esempio.invalid", "qualita@esempio.invalid")])

    def test_pdf_a3_con_rev(self):
        import fitz

        self._scegli()
        pdf = mod177.genera_pdf(mod177.dati(), mod177.impostazioni())
        doc = fitz.open(stream=pdf, filetype="pdf")
        testo = doc[0].get_text()
        self.assertGreater(doc[0].rect.width, doc[0].rect.height)
        for atteso in ("MOD.177", "Rev. 1", "qualita@esempio.invalid", "Bruno Sintetico", "ALIAS", "quality@esempio.invalid", "Casella condivisa"):
            self.assertIn(atteso, testo)

    def test_pdf_con_molti_indirizzi_va_su_piu_pagine(self):
        for i in range(60):
            g = GruppoM365.objects.create(entra_id=f"gx{i}", nome=f"L{i}", email=f"lista{i:02d}@esempio.invalid", tipo=GruppoM365.TIPO_DISTRIBUZIONE, nel_mod177=True)
            for j in range(12):
                MembroGruppoM365.objects.create(gruppo=g, membro_id=f"m{i}-{j}", nome=f"Persona {j}")
        import fitz

        doc = fitz.open(stream=mod177.genera_pdf(mod177.dati(), mod177.impostazioni()), filetype="pdf")
        self.assertGreater(doc.page_count, 1)

    def test_impronta_cambia_con_i_membri_non_con_l_ora(self):
        self._scegli()
        imp = mod177.impostazioni()
        prima = mod177.impronta(mod177.dati(), imp)
        self.assertEqual(prima, mod177.impronta(mod177.dati(), imp))
        MembroGruppoM365.objects.create(gruppo=self.lista, membro_id="u2", nome="Bruno", utente=self.bruno)
        self.assertNotEqual(prima, mod177.impronta(mod177.dati(), imp))

    def test_nome_file_con_rev(self):
        self.assertEqual(mod177.nome_file(), "Email gruppi e liste distribuzione rev.1.pdf")
        mod177.salva_impostazione(mod177.K_NOME_FILE, "MOD.177 {rev}/x")
        self.assertEqual(mod177.nome_file(), "MOD.177 1-x.pdf")


class PubblicazioneTests(_Dati):
    def test_automatico_spento_o_senza_cartella_non_pubblica(self):
        self._scegli()
        self.assertIn("skipped", mod177.aggiorna_se_cambiato())
        mod177.salva_impostazione(mod177.K_ATTIVO, True)
        self.assertIn("skipped", mod177.aggiorna_se_cambiato())
        self.assertFalse(PubblicazioneMod177.objects.exists())

    def test_pubblica_solo_quando_cambia_e_sovrascrive(self):
        self._scegli()
        self._destinazione()
        mod177.salva_impostazione(mod177.K_ATTIVO, True)
        with mock.patch.object(sp, "carica", return_value="https://esempio.sharepoint.com/f.pdf") as carica:
            self.assertTrue(mod177.aggiorna_se_cambiato()["pubblicato"])
            self.assertTrue(mod177.aggiorna_se_cambiato()["invariato"])
            MembroGruppoM365.objects.create(gruppo=self.lista, membro_id="u2", nome="Bruno", utente=self.bruno)
            self.assertTrue(mod177.aggiorna_se_cambiato()["pubblicato"])
        self.assertEqual(carica.call_count, 2)
        args, kwargs = carica.call_args
        self.assertEqual(args[0], "Email gruppi e liste distribuzione rev.1.pdf")
        self.assertTrue(args[1].startswith(b"%PDF"))
        self.assertEqual((kwargs["drive_id"], kwargs["cartella"], kwargs["sovrascrivi"], kwargs["radice"]), ("b!drive", "", True, True))
        self.assertEqual(PubblicazioneMod177.objects.filter(esito=PubblicazioneMod177.PUBBLICATO).count(), 2)

    def test_errore_sharepoint_resta_nello_storico(self):
        self._scegli()
        self._destinazione()
        with mock.patch.object(sp, "carica", side_effect=sp.SharePointUploadError("SharePoint ha risposto 403")):
            esito = mod177.aggiorna_se_cambiato(manuale=True, utente="mod177_admin")
        self.assertIn("403", esito["errore"])
        self.assertEqual(PubblicazioneMod177.objects.get().esito, PubblicazioneMod177.ERRORE)

    def test_dopo_la_lettura_dei_gruppi_parte_il_controllo(self):
        from security.services import persone_m365

        with mock.patch("core.m365_graph.configurato", return_value=True), \
                mock.patch.object(persone_m365, "leggi_utenti", return_value=([], True)), \
                mock.patch.object(persone_m365, "salva_utenti", return_value={}), \
                mock.patch.object(persone_m365, "aggiorna_cessazioni"), \
                mock.patch.object(persone_m365, "leggi_mfa", return_value=[]), \
                mock.patch.object(persone_m365, "salva_mfa", return_value=0), \
                mock.patch.object(persone_m365, "leggi_e_salva_gruppi", return_value={}), \
                mock.patch.object(persone_m365, "leggi_e_salva_spazio", return_value={}), \
                mock.patch.object(persone_m365, "leggi_e_salva_inoltri", return_value={}), \
                mock.patch.object(persone_m365, "_nomi_licenze", return_value={}), \
                mock.patch.object(mod177, "aggiorna_se_cambiato", return_value={"errore": "cartella sparita"}) as agg:
            esito = persone_m365.run()
        agg.assert_called_once_with()
        self.assertTrue(any("MOD.177" in e for e in esito["errori"]))

    def test_alias_dei_gruppi_letti_da_graph(self):
        from security.services import persone_m365

        persone_m365.salva_gruppo({"id": "g9", "displayName": "Info", "mail": "info@esempio.invalid", "groupTypes": [], "mailEnabled": True,
                                   "securityEnabled": False, "proxyAddresses": ["SMTP:info@esempio.invalid", "smtp:informazioni@esempio.invalid", "X400:x"]},
                                  [], [])
        self.assertEqual(GruppoM365.objects.get(entra_id="g9").alias_mail, ["informazioni@esempio.invalid"])


class PaginaTests(_Dati):
    def test_pagina_e_salvataggio_scelte(self):
        resp = self.client.get(reverse("security:persone_mod177"))
        self.assertContains(resp, "qualita@esempio.invalid")
        self.assertContains(resp, "ordini@esempio.invalid")
        self.assertContains(resp, "acquisti.vecchio@esempio.invalid")
        self.assertNotContains(resp, "ordini@esempio.onmicrosoft.com")
        resp = self.client.post(reverse("security:persone_mod177"), {
            "azione": "scelte", "gruppo": [self.lista.pk], "casella_vista": [self.casella.pk], "casella": [self.casella.pk],
            f"usata_da_vista_{self.casella.pk}": "1", f"usata_da_{self.casella.pk}": [self.anna.pk, self.bruno.pk],
            "alias": [f"g{self.lista.pk}:quality@esempio.invalid", f"u{self.casella.pk}:inventato@esempio.invalid"],
        })
        self.assertEqual(resp.status_code, 302)
        self.lista.refresh_from_db()
        self.casella.refresh_from_db()
        self.assertEqual((self.lista.nel_mod177, self.lista.mod177_alias), (True, ["quality@esempio.invalid"]))
        self.assertEqual((self.casella.nel_mod177, self.casella.mod177_alias), (True, []))
        self.assertEqual(set(self.casella.mod177_usata_da.all()), {self.anna, self.bruno})
        self.client.post(reverse("security:persone_mod177"), {"azione": "scelte", "casella_vista": [self.casella.pk]})
        self.lista.refresh_from_db()
        self.casella.refresh_from_db()
        self.assertEqual((self.lista.nel_mod177, self.lista.mod177_alias, self.casella.nel_mod177), (False, [], False))

    def test_rev_cambiata_a_mano_aggiorna_la_data(self):
        self.client.post(reverse("security:persone_mod177"), {"azione": "impostazioni", "rev": "2", "nome_file": "", "azienda": "", "attivo": "1"})
        imp = mod177.impostazioni()
        self.assertEqual((imp["rev"], imp["attivo"], imp["nome_file_modello"]), (2, True, mod177.NOME_FILE_DEFAULT))
        self.assertTrue(imp["data_rev"])

    def test_anteprima_pdf(self):
        self._scegli()
        resp = self.client.get(reverse("security:persone_mod177_pdf"))
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))

    def test_senza_soc_niente(self):
        altro = get_user_model().objects.create(username="mod177_no_soc")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)
        for url in (reverse("security:persone_mod177"), reverse("security:persone_mod177_pdf")):
            self.assertNotEqual(self.client.get(url).status_code, 200, url)
        self.client.post(reverse("security:persone_mod177"), {"azione": "scelte", "gruppo": [self.altro.pk]})
        self.altro.refresh_from_db()
        self.assertFalse(self.altro.nel_mod177)


class DestinazioneTests(TestCase):
    def _risposta(self, item):
        r = mock.Mock(status_code=200)
        r.json.return_value = item
        return r

    def test_link_del_file_porta_alla_cartella_che_lo_contiene(self):
        item = {"name": "Email gruppi rev.0.pdf", "file": {}, "webUrl": "https://esempio.sharepoint.com/CN%20Documentazione/Email%20gruppi%20rev.0.pdf",
                "parentReference": {"driveId": "b!d", "path": "/drives/b!d/root:"}}
        with mock.patch.object(sp, "_token", return_value="t"), mock.patch("requests.get", return_value=self._risposta(item)):
            dest = sp.risolvi_destinazione("https://esempio.sharepoint.com/CN%20Documentazione/Forms/AllItems.aspx?id=%2FCN%20Documentazione%2FEmail%20gruppi%20rev%2E0%2Epdf&parent=%2FCN%20Documentazione")
        self.assertEqual((dest["drive_id"], dest["cartella"], dest["nome_file"]), ("b!d", "", "Email gruppi rev.0.pdf"))
        self.assertEqual(dest["web_url"], "https://esempio.sharepoint.com/CN%20Documentazione")

    def test_raccolta_intera_e_sottocartella(self):
        with mock.patch.object(sp, "_token", return_value="t"), \
                mock.patch("requests.get", return_value=self._risposta({"root": {}, "folder": {}, "webUrl": "https://x.sharepoint.com/D",
                                                                         "parentReference": {"driveId": "b!d"}})):
            self.assertEqual(sp.risolvi_destinazione("https://x.sharepoint.com/D")["cartella"], "")
        with mock.patch.object(sp, "_token", return_value="t"), \
                mock.patch("requests.get", return_value=self._risposta({"name": "IT", "folder": {}, "webUrl": "https://x.sharepoint.com/D/A/IT",
                                                                         "parentReference": {"driveId": "b!d", "path": "/drives/b!d/root:/A"}})):
            self.assertEqual(sp.risolvi_destinazione("https://x.sharepoint.com/D/A/IT")["cartella"], "A/IT")

    def test_carica_in_radice_sovrascrivendo(self):
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"webUrl": "https://x.sharepoint.com/D/f.pdf"}
        with mock.patch.object(sp, "_token", return_value="t"), mock.patch("requests.put", return_value=ok) as put:
            self.assertEqual(sp.carica("f.pdf", b"%PDF", drive_id="b!d", cartella="", sovrascrivi=True, radice=True), "https://x.sharepoint.com/D/f.pdf")
        url = put.call_args[0][0]
        self.assertIn("/root:/f.pdf:/content", url)
        self.assertIn("conflictBehavior=replace", url)
        with self.assertRaises(sp.SharePointUploadError):
            sp.carica("f.pdf", b"x", drive_id="b!d", cartella="")


class Mod177NelMenuGruppiTests(TestCase):
    def test_schede_e_voce_gruppi_accesa(self):
        u = get_user_model().objects.create_superuser("m177nav", "m177nav@example.invalid", "x")
        UserOnboarding.objects.create(user=u, completed=True)
        self.client.force_login(u)
        for nome in ("security:persone_gruppi", "security:persone_mod177"):
            r = self.client.get(reverse(nome))
            self.assertEqual(r.status_code, 200, nome)
            self.assertContains(r, "Elenco gruppi")
            self.assertContains(r, "MOD.177 su SharePoint")


class VociAManoTests(_Dati):
    """n.21: caselle con licenza che non sono di una persona e voci scritte a mano (es. «sgi@» che arriva a tutti)."""

    def test_casella_con_licenza_non_di_persona_e_tutte_le_caselle(self):
        sgi = UtenteM365.objects.create(entra_id="u9", nome="SGI", upn="sgi@esempio.invalid", email="sgi@esempio.invalid",
                                        tipo=UtenteM365.TIPO_PERSONA, licenze=["BP"])
        resp = self.client.get(reverse("security:persone_mod177"))
        self.assertNotContains(resp, 'value="%d" aria-label="sgi@esempio.invalid nel MOD.177"' % sgi.pk)
        self.assertContains(resp, "Mostra anche quelle delle persone")
        resp = self.client.get(reverse("security:persone_mod177") + "?caselle=tutte")
        self.assertContains(resp, "sgi@esempio.invalid")

    def test_voci_a_mano_nel_foglio(self):
        resp = self.client.post(reverse("security:persone_mod177"), {
            "azione": "scelte", "man_indirizzo": ["SGI@esempio.invalid", "info@esempio.invalid", "non-valido", ""],
            "man_tipo": ["lista", "alias", "lista", "lista"],
            "man_testo": ["TUTTI gli indirizzi aziendali", "qualita@esempio.invalid", "x", ""]})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual([v["indirizzo"] for v in mod177.voci_manuali()], ["sgi@esempio.invalid", "info@esempio.invalid"])
        d = mod177.dati()
        sgi = next(v for v in d["voci"] if v["indirizzo"] == "sgi@esempio.invalid")
        self.assertEqual((sgi["tipo"], sgi["membri"]), ("lista", ["TUTTI gli indirizzi aziendali"]))
        self.assertIn(("info@esempio.invalid", "qualita@esempio.invalid"), d["alias"])
        pdf = mod177.genera_pdf(d, mod177.impostazioni())
        self.assertTrue(pdf.startswith(b"%PDF"))
        resp = self.client.get(reverse("security:persone_mod177"))
        self.assertContains(resp, "TUTTI gli indirizzi aziendali")
