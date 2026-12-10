"""Elenco unico dei titoli di studio (n.60, 10/12/2026): abbinamento solo esatto, dubbi a parte, foto. Dati sintetici."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .forms import AnagraficaCivileForm
from .models import DipendenteAnagraficaCivile as Civile
from .models import TitoliStudioFoto, TitoloStudio
from .services import titoli_studio_catalogo as cat


def _vecchie(*righe):
    """Schede scritte prima dell'elenco (bulk_create: niente ``save``, quindi niente collegamento)."""
    Civile.objects.bulk_create([Civile(legacy_anagrafica_id=lid, titolo_studio=liv, titolo_studio_dettaglio=det)
                                for lid, liv, det in righe])
    return {c.legacy_anagrafica_id: c for c in Civile.objects.filter(legacy_anagrafica_id__in=[r[0] for r in righe])}


class TitoliStudioElencoTests(TestCase):
    def setUp(self):
        self.liceo = TitoloStudio.objects.get(livello=Civile.TITOLO_SECONDO_GRADO, indirizzo="Liceo scientifico")
        self.media = TitoloStudio.objects.get(livello=Civile.TITOLO_PRIMO_GRADO, indirizzo="")
        self.civ = _vecchie(
            (9601, Civile.TITOLO_SECONDO_GRADO, "LICEO SCIENTIFICO"),     # certo (maiuscole a parte)
            (9602, Civile.TITOLO_PRIMO_GRADO, ""),                        # certo: licenza media
            (9603, "", "Liceo scientifico"),                              # dubbio: manca il livello
            (9604, Civile.TITOLO_SECONDO_GRADO, "Perito sommelier"),      # dubbio: non in elenco
            (9605, "", ""),                                               # senza titolo
        )

    def test_voci_iniziali_senza_doppioni(self):
        self.assertTrue(TitoloStudio.objects.filter(livello=Civile.TITOLO_LAUREA_TRIENNALE,
                                                    indirizzo="Ingegneria meccanica").exists())
        self.assertFalse(TitoloStudio.objects.filter(livello=Civile.TITOLO_LAUREA_CICLO_UNICO,
                                                     indirizzo="Ingegneria meccanica").exists())

    def test_prova_a_secco(self):
        a = cat.analizza(Civile.objects.filter(legacy_anagrafica_id__gte=9601, legacy_anagrafica_id__lte=9605))
        self.assertEqual({r.civile.legacy_anagrafica_id: r.voce for r in a.certi}, {9601: self.liceo, 9602: self.media})
        dubbi = {r.civile.legacy_anagrafica_id: r for r in a.dubbi}
        self.assertEqual(set(dubbi), {9603, 9604})
        self.assertEqual(dubbi[9603].proposta, self.liceo)
        self.assertIn("Manca il livello", dubbi[9603].motivo)
        self.assertIsNone(dubbi[9604].proposta)
        self.assertEqual(a.senza_titolo, 1)
        self.assertFalse(Civile.objects.filter(legacy_anagrafica_id__gte=9601, titolo_studio_voce__isnull=False).exists())

    def test_collega_i_certi_e_ripristina(self):
        n, foto = cat.esegui_certi("prova")
        self.assertGreaterEqual(n, 2)
        c = Civile.objects.get(legacy_anagrafica_id=9601)
        self.assertEqual((c.titolo_studio_voce, c.titolo_studio_dettaglio), (self.liceo, "Liceo scientifico"))
        self.assertIsNone(Civile.objects.get(legacy_anagrafica_id=9603).titolo_studio_voce)
        cat.ripristina(foto)
        c.refresh_from_db()
        self.assertEqual((c.titolo_studio_voce, c.titolo_studio_dettaglio), (None, "LICEO SCIENTIFICO"))
        self.assertIsNotNone(TitoliStudioFoto.objects.get(pk=foto.pk).ripristinata_il)

    def test_salvataggio_collega_solo_se_uguale(self):
        nuovo = Civile.objects.create(legacy_anagrafica_id=9610, titolo_studio=Civile.TITOLO_SECONDO_GRADO,
                                      titolo_studio_dettaglio="liceo scientifico")
        self.assertEqual(nuovo.titolo_studio_voce, self.liceo)
        altro = Civile.objects.create(legacy_anagrafica_id=9611, titolo_studio=Civile.TITOLO_SECONDO_GRADO,
                                      titolo_studio_dettaglio="Scientifico")
        self.assertIsNone(altro.titolo_studio_voce)

    def test_form_sceglie_dall_elenco(self):
        c = self.civ[9604]
        form = AnagraficaCivileForm(instance=c)
        self.assertNotIn("titolo_studio_dettaglio", form.fields)
        self.assertIn("oggi scritto", form.fields["titolo_studio_voce"].label)
        form = AnagraficaCivileForm({"titolo_studio_voce": self.liceo.pk, "nazione_residenza": "Italia"}, instance=c)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        c.refresh_from_db()
        self.assertEqual((c.titolo_studio, c.titolo_studio_dettaglio), (Civile.TITOLO_SECONDO_GRADO, "Liceo scientifico"))
        form = AnagraficaCivileForm({"titolo_studio_voce": "", "nazione_residenza": "Italia"}, instance=c)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        c.refresh_from_db()
        self.assertEqual((c.titolo_studio_voce, c.titolo_studio, c.titolo_studio_dettaglio), (None, "", ""))

    def test_pagina_scelte_a_mano_e_unisci(self):
        self.client.force_login(get_user_model().objects.create_superuser("tse", "tse@example.invalid", "x"))
        url = reverse("anagrafica:titoli_studio")
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Da sistemare a mano")
        self.assertEqual(self.client.get(url, {"format": "xlsx"}).status_code, 200)
        c = self.civ[9603]
        self.client.post(url, {"azione": "assegna", f"voce_{c.pk}": self.liceo.pk})
        c.refresh_from_db()
        self.assertEqual(c.titolo_studio_voce, self.liceo)
        self.client.post(url, {"azione": "nuova", "livello": Civile.TITOLO_SECONDO_GRADO, "indirizzo": "liceo scientifico"})
        self.assertEqual(TitoloStudio.objects.filter(livello=Civile.TITOLO_SECONDO_GRADO,
                                                     indirizzo__iexact="liceo scientifico").count(), 1)
        doppia = TitoloStudio.objects.create(livello=Civile.TITOLO_SECONDO_GRADO, indirizzo="Scientifico")
        Civile.objects.filter(pk=c.pk).update(titolo_studio_voce=doppia)
        self.client.post(url, {"azione": "unisci", "voce": doppia.pk, "resta": self.liceo.pk})
        c.refresh_from_db()
        doppia.refresh_from_db()
        self.liceo.refresh_from_db()
        self.assertEqual(c.titolo_studio_voce, self.liceo)
        self.assertFalse(doppia.attivo)
        self.assertIn("Scientifico", self.liceo.sinonimi)
