"""Fonte di ricerca della Rilevazione incidenti (dati sintetici)."""
from __future__ import annotations

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from . import ricerca_fonti as rf
from .models import RilevazioneIncidente

User = get_user_model()


class RicercaFontiRilevazioneTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ril-ricerca", password="x")
        self.request = RequestFactory().get("/api/search/")
        self.request.user = self.user
        adesso = timezone.now()
        self.visibile = RilevazioneIncidente.objects.create(
            nominativo="Persona Riservata", tipologia_scheda="Near Miss", reparto="Officina sintetica",
            data_segnalazione=adesso, descrizione_avvenimento="Dettaglio riservato dell'evento",
            segnalato_da_legacy_id=501,
        )
        self.negata = RilevazioneIncidente.objects.create(
            nominativo="Altra Persona", tipologia_scheda="Near Miss", reparto="Officina sintetica",
            data_segnalazione=adesso, segnalato_da_legacy_id=502,
        )
        self.archiviata = RilevazioneIncidente.objects.create(
            nominativo="Terza Persona", tipologia_scheda="Near Miss", reparto="Officina sintetica",
            data_segnalazione=adesso, archiviata_il=adesso,
        )
        self.fonte = rf.FONTI[0]

    def _ambiente(self, *, ruoli: bool, locale: bool = True):
        visibile = lambda req, mod, az, campi=None: (campi or {}).get("SegnalatoDaLegacyId") != 502  # noqa: E731
        return [
            patch.object(rf, "_path_ok", return_value=True),
            patch("rilevazione_incidenti.views._use_local", return_value=locale),
            patch("rilevazione_incidenti.views._get_impostazioni", return_value=object()),
            patch("rilevazione_incidenti.views.sistema_ruoli_attivo", return_value=ruoli),
            patch("rilevazione_incidenti.views.utenti_visibili", return_value=None),
            patch.multiple("core.permessi", sistema_ruoli_attivo=lambda: ruoli, puo_fare=visibile),
        ]

    def _cerca(self, q, **kw):
        patches = self._ambiente(**kw)
        for p in patches:
            p.start()
        try:
            return self.fonte.cerca(self.request, q)
        finally:
            for p in reversed(patches):
                p.stop()

    def test_cerca_parole_in_ordine_diverso_senza_dati_personali(self):
        righe = self._cerca("sintetica near", ruoli=False)
        url = [r["url"] for r in righe]
        self.assertIn(reverse("rilevazione_incidenti:dettaglio", kwargs={"sp_id": str(self.visibile.pk)}), url)
        self.assertNotIn(reverse("rilevazione_incidenti:dettaglio", kwargs={"sp_id": str(self.archiviata.pk)}), url)
        testo = " ".join(r["label"] + r["sub"] for r in righe)
        for riservato in ("Persona", "Riservat", "evento"):
            self.assertNotIn(riservato, testo)
        self.assertIn("Officina sintetica", testo)

    def test_riga_negata_dai_ruoli(self):
        url = [r["url"] for r in self._cerca("officina", ruoli=True)]
        self.assertIn(reverse("rilevazione_incidenti:dettaglio", kwargs={"sp_id": str(self.visibile.pk)}), url)
        self.assertNotIn(reverse("rilevazione_incidenti:dettaglio", kwargs={"sp_id": str(self.negata.pk)}), url)

    def test_con_sharepoint_nessun_risultato(self):
        self.assertEqual(self._cerca("officina", ruoli=False, locale=False), [])

    def test_gate_negato_e_niente_brani(self):
        with patch.object(rf, "_path_ok", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.request))
        self.assertEqual(list(self.fonte.brani()), [])
        self.assertEqual(self.fonte.chiavi_consentite(self.request), set())
