"""Guida dinamica dello Scadenzario: stessi permessi e conteggi delle viste, niente titoli né persone."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from scadenzario import guida_dinamica as g
from scadenzario import visibilita as vis
from scadenzario.models import CategoriaScadenza, RegolaVisibilita, ScadenzaGenerica


def _ident(legacy):
    return vis.Identita(legacy_user_id=legacy, ruoli_portale=frozenset(), ruoli_aziendali=frozenset(),
                        amministratore=False)


class GuidaDinamicaScadenzarioTests(TestCase):
    def setUp(self):
        oggi = timezone.localdate()
        self.user = get_user_model().objects.create_user("sz.guida", "sz.guida@example.com", "pwd12345")
        self.mia = CategoriaScadenza.objects.create(nome="Prova guida dinamica A")
        self.altra = CategoriaScadenza.objects.create(nome="Prova guida dinamica B")
        self.s_mia = ScadenzaGenerica.objects.create(
            categoria=self.mia, titolo="Titolo riservato A", validita_mesi=12, data_scadenza=oggi - timedelta(days=2),
        )
        self.s_altra = ScadenzaGenerica.objects.create(
            categoria=self.altra, titolo="Titolo riservato B", data_scadenza=oggi - timedelta(days=2),
        )
        RegolaVisibilita.objects.create(chiave=f"generiche|cat-{self.mia.pk}", persona_legacy_id=10,
                                        livello=RegolaVisibilita.LIVELLO_GESTISCE)

    def _request(self):
        request = RequestFactory().get("/")
        request.user = self.user
        return request

    def test_gestore_di_una_categoria_vede_solo_la_sua(self):
        with patch("scadenzario.visibilita.identita_di", return_value=_ident(10)):
            pagina = g.PaginaElenco()
            request = self._request()
            self.assertTrue(pagina.puo_vedere(request, {}))
            stato = " ".join(pagina.stato(request, {}))
            passi = pagina.passi(request, {})
            self.assertFalse(g.PaginaAttivita().puo_vedere(self._request(), {"pk": self.s_altra.pk}))
            self.assertTrue(g.PaginaAttivita().puo_vedere(self._request(), {"pk": self.s_mia.pk}))
        self.assertIn("Attività attive che vedi: 1 (scadute: 1", stato)
        self.assertNotIn("Titolo riservato", stato)
        self.assertEqual(passi[0].pulsante, "✓ Rinnovato oggi")

    def test_senza_regole_non_legge_niente(self):
        with patch("scadenzario.visibilita.identita_di", return_value=_ident(11)):
            self.assertFalse(g.PaginaElenco().puo_vedere(self._request(), {}))
            self.assertFalse(g.PaginaAttivita().puo_vedere(self._request(), {"pk": self.s_mia.pk}))
            self.assertFalse(g.PaginaGestione().puo_vedere(self._request(), {}))
            self.assertFalse(g._gestisce_categorie(self._request()))

    def test_scheda_in_sola_lettura_senza_passi(self):
        RegolaVisibilita.objects.create(chiave=f"generiche|cat-{self.altra.pk}", persona_legacy_id=12,
                                        livello=RegolaVisibilita.LIVELLO_VEDE)
        with patch("scadenzario.visibilita.identita_di", return_value=_ident(12)):
            pagina = g.PaginaAttivita()
            kwargs = {"pk": self.s_altra.pk}
            self.assertTrue(pagina.puo_vedere(self._request(), kwargs))
            self.assertEqual(pagina.passi(self._request(), kwargs), [])
            stato = " ".join(pagina.stato(self._request(), kwargs))
        self.assertIn("sola lettura", stato)
        self.assertNotIn("Titolo riservato", stato)

    def test_soglie_lette_dal_codice(self):
        from scadenzario import avvisi as av

        self.assertEqual(g._soglia_vicina(), 30)
        valori = {s.termine: s.valore for s in g._spiegazioni_avvisi()}
        self.assertIn(str(av.impostazioni()["preavviso"]), valori["Preavviso"])
        self.assertIn("{:02d}:{:02d}".format(*av.ORA_AVVISI), valori["Prossimo invio"])
