"""Topbar: griglia Moduli, Preferiti (stesso salvataggio della home), Suggestion Corner come icona."""
from __future__ import annotations

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from core.context_processors import NavItem, _group_nav_items
from core.models import UserOnboarding, UserUiPreference
from core.topbar_extra import arricchisci_topbar, href_scorciatoia, id_preferito

User = get_user_model()


def voce(label, codice, href, cat="", group="", order=10, active=False):
    return NavItem(
        label=label, legacy_url="", href=href, active=active, coming=False, modulo="", codice=codice, group=group,
        order_hint=order, category_key=cat, category_label=cat.capitalize() if cat else "", category_order=order,
    )


class IdPreferitoTests(SimpleTestCase):
    def test_modulo_del_catalogo_usa_l_id_della_home(self):
        self.assertEqual(id_preferito(voce("Anagrafica", "anagrafica", reverse("anagrafica:index"))), "anagrafica")

    def test_altra_voce_usa_il_codice(self):
        self.assertEqual(id_preferito(voce("Carichi", "carichi-macchina", "/carichi/")), "nav:carichi-macchina")


class ArricchisciTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("topbar_u", "topbar@example.invalid", "x")

    def _risultato(self, voci):
        request = RequestFactory().get("/")
        request.user = self.user
        result = {"topbar_groups": _group_nav_items(voci)}
        arricchisci_topbar(request, result)
        return result

    def test_griglia_con_aree_e_voci_dirette(self):
        res = self._risultato([
            voce("KICK-OFF", "tasks", "/tasks/", cat="produzione", group="Commesse"),
            voce("Scadenzario", "scadenzario", "/scadenze/", order=78),
        ])
        griglia = res["topbar_griglia"]
        self.assertEqual([a["label"] for a in griglia["aree"] if a["label"] != "Sapere"], ["Produzione"])
        self.assertEqual([v["label"] for v in griglia["dirette"]], ["Scadenzario"])

    def test_preferiti_nell_ordine_salvato_e_solo_tra_le_voci_visibili(self):
        UserUiPreference.objects.create(
            user=self.user, home_prefs={"preferiti": ["nav:scadenzario", "nav:non-visibile", "nav:tasks"]},
        )
        res = self._risultato([
            voce("Pianificazione", "tasks", "/fuori-catalogo/", cat="produzione"),
            voce("Scadenzario", "scadenzario", "/scadenze/", order=78),
        ])
        self.assertEqual([v["label"] for v in res["topbar_griglia"]["preferiti"]], ["Scadenzario", "Pianificazione"])

    def test_preferito_salvato_dalla_home_con_l_id_del_catalogo_resta_acceso(self):
        UserUiPreference.objects.create(user=self.user, home_prefs={"preferiti": ["asset", "nav:assets"]})
        res = self._risultato([voce("Asset", "assets", reverse("assets:asset_dashboard"), cat="produzione")])
        self.assertEqual([v["label"] for v in res["topbar_griglia"]["preferiti"]], ["Asset"])

    def test_area_sapere_sempre_presente_con_i_cataloghi_visibili(self):
        from core.models import Catalogo, CatalogoRoleAccess

        Catalogo.objects.create(titolo="Primo giorno", slug="primo-giorno")
        riservato = Catalogo.objects.create(titolo="Solo capi", slug="solo-capi")
        CatalogoRoleAccess.objects.create(catalogo=riservato, legacy_role_id=999)
        with patch("core.middleware.acl_allows_path", return_value=True):
            res = self._risultato([voce("KICK-OFF", "tasks", "/tasks/", cat="produzione")])
            sapere = [a for a in res["topbar_griglia"]["aree"] if a["label"] == "Sapere"][0]
        etichette = [v["label"] for v in sapere["voci"]]
        self.assertEqual(etichette[:2], ["Home Sapere", "Tutti i cataloghi"])
        self.assertIn("Primo giorno", etichette)
        self.assertNotIn("Solo capi", etichette)
        self.assertEqual(etichette[-1], "Documenti e collegamenti")
        self.assertTrue(sapere["voci"][0]["href"].endswith("#sapere"))

    def test_area_sapere_assente_se_nessuna_pagina_e_apribile(self):
        with patch("core.middleware.acl_allows_path", return_value=False),                 patch("procedure_refresh.libreria.puo_aprire_libreria", return_value=False):
            res = self._risultato([voce("KICK-OFF", "tasks", "/tasks/", cat="produzione")])
            aree = [a["label"] for a in res["topbar_griglia"]["aree"]]
        self.assertNotIn("Sapere", aree)

    def test_preferito_su_una_pagina_sapere(self):
        UserUiPreference.objects.create(user=self.user, home_prefs={"preferiti": ["sapere:cataloghi"]})
        with patch("core.middleware.acl_allows_path", return_value=True):
            res = self._risultato([voce("KICK-OFF", "tasks", "/tasks/", cat="produzione")])
            self.assertEqual([v["label"] for v in res["topbar_griglia"]["preferiti"]], ["Tutti i cataloghi"])

    def test_suggestion_corner_diventa_icona(self):
        res = self._risultato([voce("Suggestion Corner", "suggestion-corner", "/sc/", order=80)])
        self.assertEqual(res["topbar_icona_suggerimenti"].href, "/sc/")
        self.assertTrue(res["topbar_groups"][0]["in_icona"])

    def test_colonna_dentro_la_voce_con_scorciatoie(self):
        item = voce("Area", "area-x", "/area/", cat="persone")
        item.scorciatoie = (
            {"label": "Cruscotto", "route_name": "dashboard_home"},
            {"label": "Rotta", "route_name": "non_esiste:mai"},
        )
        altra = voce("Altro", "altro", "/altro/", cat="persone")
        with patch("core.middleware.acl_allows_path", return_value=True), patch(
            "anagrafica.subnav_gates.section_gate_allows", return_value=True
        ):
            res = self._risultato([item, altra])
            grp = res["topbar_groups"][0]
            self.assertEqual(grp["cols_totali"], grp["cols"] + 1)
            self.assertEqual(list(grp["dentro"]), [
                {"codice": "area-x", "titolo": "Dentro Area", "aperto": True,
                 "voci": [{"label": "Cruscotto", "href": reverse("dashboard_home")}]},
            ])

    def test_piu_voci_con_scorciatoie_una_sola_colonna_aperta_quella_attiva(self):
        prima = voce("Prima", "prima", "/prima/", cat="persone")
        seconda = voce("Seconda", "seconda", "/seconda/", cat="persone")
        seconda.active = True
        for v in (prima, seconda):
            v.scorciatoie = ({"label": "Cruscotto", "route_name": "dashboard_home"},)
        with patch("core.middleware.acl_allows_path", return_value=True), patch(
            "anagrafica.subnav_gates.section_gate_allows", return_value=True
        ):
            grp = self._risultato([prima, seconda])["topbar_groups"][0]
            self.assertEqual(grp["cols_totali"], grp["cols"] + 1)
            self.assertEqual([(c["codice"], c["aperto"]) for c in grp["dentro"]],
                             [("prima", False), ("seconda", True)])

    def test_scorciatoia_che_la_persona_non_puo_aprire_non_compare(self):
        item = voce("Area", "area-x", "/area/", cat="persone")
        item.scorciatoie = ({"label": "Cruscotto", "route_name": "dashboard_home"},)
        with patch("core.middleware.acl_allows_path", return_value=False):
            res = self._risultato([item])
            self.assertEqual(list(res["topbar_groups"][0]["dentro"]), [])

    def test_senza_scorciatoie_nessuna_colonna(self):
        res = self._risultato([voce("DPI", "dpi", "/dpi/", cat="sicurezza")])
        self.assertNotIn("dentro", res["topbar_groups"][0])


class HrefScorciatoiaTests(SimpleTestCase):
    def test_rotta_percorso_e_rifiuti(self):
        self.assertEqual(href_scorciatoia({"route_name": "dashboard_home"}), reverse("dashboard_home"))
        self.assertEqual(href_scorciatoia({"url_path": "/anagrafica/"}), "/anagrafica/")
        self.assertEqual(href_scorciatoia({"url_path": "//evil.invalid/"}), "")
        self.assertEqual(href_scorciatoia({"url_path": "https://x.invalid/"}), "")
        self.assertEqual(href_scorciatoia("x"), "")


class StellaSalvataggioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("topbar_star", "star@example.invalid", "x")
        UserOnboarding.objects.update_or_create(user=cls.user, defaults={"completed": True})

    def test_voce_fuori_catalogo_si_salva_e_la_home_la_ignora(self):
        from dashboard.views_home_portale import _preferiti

        self.client.force_login(self.user)
        r = self.client.post(reverse("home_portale:index"), {"azione": "preferito", "modulo": "nav:carichi-macchina", "on": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        salvati = UserUiPreference.objects.get(user=self.user).home_prefs["preferiti"]
        self.assertEqual(salvati, ["nav:carichi-macchina"])
        self.assertEqual(_preferiti([], salvati), [])
