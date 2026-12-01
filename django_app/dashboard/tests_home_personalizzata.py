"""Home personalizzata: preferiti, stanza di apertura, riquadri nascosti, tour."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import UserUiPreference
from dashboard import views_home_portale as hp


class PulisciPrefsTests(TestCase):
    def test_valori_non_validi_scartati(self):
        p = hp._pulisci_home_prefs({
            "preferiti": ["ticket", "ticket", "", None, "x" * 80],
            "stanza": "cantina",
            "nascosti": ["news", "boh"],
            "tour_visto": 1,
        })
        self.assertEqual(p["preferiti"], ["ticket", "x" * 40])
        self.assertEqual(p["stanza"], "")
        self.assertEqual(p["nascosti"], ["news"])
        self.assertTrue(p["tour_visto"])

    def test_non_dizionario(self):
        self.assertEqual(hp._pulisci_home_prefs(None)["preferiti"], [])

    def test_preferiti_solo_moduli_accessibili_nell_ordine_scelto(self):
        groups = [{"modules": [
            {"id": "ticket", "accessible": True, "url": "/tickets/"},
            {"id": "anomalie", "accessible": True, "url": "/anomalie/"},
            {"id": "segreto", "accessible": False, "url": "/x/"},
        ]}]
        ids = [m["id"] for m in hp._preferiti(groups, ["anomalie", "segreto", "sparito", "ticket"])]
        self.assertEqual(ids, ["anomalie", "ticket"])


class HomePrefsViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username="adm", email="a@a.it", password="x")
        self.client.force_login(self.user)
        self.url = reverse("home_portale:index")

    def _prefs(self):
        return UserUiPreference.objects.get(user=self.user).home_prefs

    def test_preferito_aggiunto_e_tolto(self):
        r = self.client.post(self.url, {"azione": "preferito", "modulo": "ticket", "on": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["prefs"]["preferiti"], ["ticket"])
        self.client.post(self.url, {"azione": "preferito", "modulo": "ticket", "on": "0"})
        self.assertEqual(self._prefs()["preferiti"], [])

    def test_limite_preferiti(self):
        UserUiPreference.objects.create(
            user=self.user, home_prefs={"preferiti": [f"m{i}" for i in range(hp.PREFERITI_MAX)]}
        )
        r = self.client.post(self.url, {"azione": "preferito", "modulo": "nuovo", "on": "1"})
        self.assertEqual(r.status_code, 400)

    def test_personalizza_stanza_e_riquadri(self):
        r = self.client.post(self.url, {"azione": "personalizza", "stanza": "moduli", "mostra": ["azioni"]})
        self.assertEqual(r.status_code, 200)
        p = self._prefs()
        self.assertEqual(p["stanza"], "moduli")
        # Il superuser gestisce le consegne DPI e vede «Formazione del giorno»: anche questi
        # riquadri gli sono proposti, e qui non sono spuntati.
        self.assertEqual(p["nascosti"], ["brief", "news", "banco_dpi", "formazione_giorno"])
        resp = self.client.get(self.url)
        self.assertContains(resp, 'data-hs-stanza="moduli"')
        self.assertNotContains(resp, "News aziendali</h3>")

    def test_tour_visto(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, 'data-hs-tour="nuovo"')
        self.client.post(self.url, {"azione": "tour_visto"})
        self.assertContains(self.client.get(self.url), 'data-hs-tour="visto"')

    def test_azione_sconosciuta(self):
        self.assertEqual(self.client.post(self.url, {"azione": "boh"}).status_code, 400)

    def test_home_mostra_stelle_e_pannello(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, "data-hs-star=")
        self.assertContains(resp, "Personalizza la home")
        self.assertContains(resp, "I miei preferiti")


class NewsHomeTests(TestCase):
    """Le news della home leggono stato/pubblicato_il e rispettano il pubblico."""

    def setUp(self):
        from django.utils import timezone

        from notizie.models import STATO_BOZZA, STATO_PUBBLICATA, Notizia, NotiziaAudience

        self.user = get_user_model().objects.create_superuser(username="adm", email="a@a.it", password="x")
        self.client.force_login(self.user)
        ora = timezone.now()
        Notizia.objects.create(titolo="Mensa chiusa venerdì", corpo="x", stato=STATO_PUBBLICATA, pubblicato_il=ora)
        Notizia.objects.create(titolo="Bozza riservata", corpo="x", stato=STATO_BOZZA)
        ristretta = Notizia.objects.create(titolo="Solo per un ruolo", corpo="x", stato=STATO_PUBBLICATA, pubblicato_il=ora)
        NotiziaAudience.objects.create(notizia=ristretta, legacy_role_id=999)

    def test_news_pubblicate_visibili(self):
        resp = self.client.get(reverse("home_portale:index"))
        self.assertContains(resp, "Mensa chiusa venerdì")
        self.assertNotContains(resp, "Bozza riservata")
        self.assertNotContains(resp, "Solo per un ruolo")


class AzioniRapideDinamicheTests(TestCase):
    """Azioni rapide: solo quelle che la persona può davvero aprire."""

    def _labels(self, **kw):
        from types import SimpleNamespace
        from unittest.mock import patch

        concessi = kw.pop("concessi", set())
        with (
            patch("dashboard.views_home_portale._sistema_ruoli_attivo", return_value=kw.pop("da_ruoli", True)),
            patch("core.permessi.motore.puo_fare", side_effect=lambda _s, chiave, azione: (chiave, azione) in concessi),
            patch("dashboard.views_home_portale.moduli_visibili", return_value=kw.pop("visibili", set())),
        ):
            return [a["label"] for a in hp._header_actions(SimpleNamespace(), **kw)]

    def test_senza_permessi_solo_pagine_personali(self):
        self.assertEqual(self._labels(), ["Le mie attività", "Scadenzario"])

    def test_ruoli_aggiungono_le_azioni_concesse(self):
        labels = self._labels(concessi={("anomalie", "creare"), ("ticket_manutenzione", "creare"), ("assenze", "vedere")})
        self.assertEqual(labels, ["Le mie attività", "Scadenzario", "Segnala anomalia", "Nuovo ticket"])

    def test_legacy_usa_le_tessere_visibili(self):
        labels = self._labels(da_ruoli=False, visibili={"assenze", "dpi"})
        self.assertEqual(labels, ["Le mie attività", "Scadenzario", "Richiedi permesso", "Richiedi DPI"])

    def test_admin_massimo_e_prima_primaria(self):
        azioni = []
        from types import SimpleNamespace
        from unittest.mock import patch

        with patch("dashboard.views_home_portale._sistema_ruoli_attivo", return_value=True):
            azioni = hp._header_actions(SimpleNamespace(), is_admin=True)
        self.assertEqual(len(azioni), hp.HOME_AZIONI_MAX)
        self.assertEqual([a["variant"] for a in azioni].count("primary"), 1)
        self.assertEqual(azioni[0]["variant"], "primary")
