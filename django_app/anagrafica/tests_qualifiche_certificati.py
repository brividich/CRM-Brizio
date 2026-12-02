"""Qualifiche e certificati (30/11/2026): pannello «Rinnova» dalle pagine di lavoro,
scadenzario unico con MOD.128 e MOD.187, link corretto nello scadenzario generale."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import AnagraficaDipendente

from .models import AbilitazioneMacchina, CompetenzaSkm, DipendenteQualifica, TipoQualifica
from .tests import _ensure_anagrafica_table

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False, LEGACY_AUTH_ENABLED=False)
class QualificheCertificatiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.client.force_login(User.objects.create_superuser("qcert", "qcert@example.invalid", "x"))
        self.oggi = timezone.localdate()
        self.tipo = TipoQualifica.objects.create(nome="Antincendio QCERT", categoria="SICUREZZA", durata_mesi=36)
        self.p = AnagraficaDipendente.objects.create(cognome="DELTA", nome="QUATTRO", aliasusername="qcert.delta")
        DipendenteQualifica.objects.create(legacy_anagrafica_id=self.p.pk, tipo=self.tipo,
                                           data_conseguimento=self.oggi - timedelta(days=1200),
                                           data_scadenza=self.oggi - timedelta(days=10))
        from .tests_qualifiche_non_richieste import richiedi
        richiedi(self.p.pk, self.tipo)

    def test_pannello_rinnova_e_salvataggio_che_torna_alla_pagina(self):
        url = reverse("anagrafica:qualifica_rinnova_pannello")
        back = reverse("anagrafica:qualifiche_scadenzario") + "?stato=scaduta"
        r = self.client.get(url, {"lid": self.p.pk, "tipo": self.tipo.pk, "back": back})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Rinnova")
        self.assertContains(r, 'name="documento"')
        self.assertContains(r, 'data-durata="36"')
        r = self.client.post(reverse("anagrafica:dipendente_qualifica_add", args=[self.p.pk]), {
            "tipo_id": self.tipo.pk, "data_conseguimento": self.oggi.isoformat(), "back": back,
            "documento": SimpleUploadedFile("attestato_delta.pdf", b"%PDF-1.4 prova", content_type="application/pdf"),
        })
        self.assertRedirects(r, back, fetch_redirect_response=False)
        nuova = DipendenteQualifica.objects.filter(legacy_anagrafica_id=self.p.pk, tipo=self.tipo).order_by("-pk").first()
        self.assertTrue(nuova.data_scadenza > self.oggi)
        self.assertTrue(nuova.documento)

    def test_pannello_negato_senza_permesso(self):
        self.client.force_login(User.objects.create_user("qcert_u", "u@example.invalid", "x"))
        r = self.client.get(reverse("anagrafica:qualifica_rinnova_pannello"), {"lid": self.p.pk, "tipo": self.tipo.pk})
        self.assertNotEqual(r.status_code, 200)

    def test_scadenzario_unico_con_le_rivalutazioni_della_skill_matrix(self):
        comp = CompetenzaSkm.objects.create(competenza_key="qcert_proc", display="Sbavatura QCERT", tipo="processo")
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p.pk, competenza=comp, livello="U",
                                            prossima_revisione=self.oggi - timedelta(days=3))
        url = reverse("anagrafica:qualifiche_scadenzario")
        r = self.client.get(url)
        fonti = {v["fonte"] for v in r.context["voci"]}
        self.assertEqual(fonti, {"qualifiche", "mod187"})
        self.assertContains(r, "Rivalutazione MOD.187")
        self.assertContains(r, f"?apri={self.p.pk}-{comp.pk}")
        self.assertContains(r, f'data-rinnova-lid="{self.p.pk}"')
        r = self.client.get(url, {"fonte": "mod187"})
        self.assertEqual({v["fonte"] for v in r.context["voci"]}, {"mod187"})
        r = self.client.get(url, {"tipo": self.tipo.pk})
        self.assertEqual({v["fonte"] for v in r.context["voci"]}, {"qualifiche"})
        csv = self.client.get(url, {"format": "csv"}).content.decode("utf-8-sig")
        self.assertIn("Rivalutazione MOD.187", csv)

    def test_attestati_della_sessione_abbinati_dal_nome_del_file(self):
        from .models import QualificaSessione
        from .views import _helpers

        altro = AnagraficaDipendente.objects.create(cognome="EPSILON", nome="CINQUE", aliasusername="qcert.eps")
        sess = QualificaSessione.objects.create(tipo=self.tipo, data_conseguimento=self.oggi)
        for lid in (self.p.pk, altro.pk):
            _helpers._upsert_dipendente_qualifica(lid, self.tipo, self.oggi, sess.scadenza_effettiva, sessione=sess)
        url = reverse("anagrafica:qualifica_sessione_attestati", args=[sess.pk])
        r = self.client.post(url, {"tutti": [
            SimpleUploadedFile("Attestato_Delta.pdf", b"%PDF-1.4 a", content_type="application/pdf"),
            SimpleUploadedFile("scansione_001.pdf", b"%PDF-1.4 b", content_type="application/pdf"),
        ]})
        self.assertRedirects(r, reverse("anagrafica:qualifica_sessione_detail", args=[sess.pk]), fetch_redirect_response=False)
        delta = DipendenteQualifica.objects.get(legacy_anagrafica_id=self.p.pk, tipo=self.tipo, sessione=sess)
        eps = DipendenteQualifica.objects.get(legacy_anagrafica_id=altro.pk, tipo=self.tipo, sessione=sess)
        self.assertTrue(delta.documento)
        self.assertFalse(eps.documento)
        r = self.client.get(reverse("anagrafica:qualifica_sessione_detail", args=[sess.pk]))
        self.assertContains(r, "1 senza attestato")
        self.assertContains(r, f'name="doc_{eps.pk}"')

    def test_menu_competenze_con_nomi_chiari_e_matrice_a_casa_in_competenze(self):
        from .models import SubnavLinkAnagrafica as L

        voce = L.objects.filter(url_value="anagrafica:skm_scadenzario").first()
        if voce is None:
            self.skipTest("menu non presente nel database di prova")
        self.assertEqual((voce.gruppo, voce.etichetta), ("Abilitazioni macchina", "Verifiche semestrali"))
        self.assertEqual(L.objects.get(url_value="anagrafica:mpq_cruscotto").gruppo, "Processi MOD.128")
        self.assertFalse(L.objects.filter(url_value="anagrafica:skm_match_validazione", is_active=True).exists())
        url = reverse("anagrafica:matrice_competenze")
        r = self.client.get(url)
        self.assertContains(r, ">Qualifiche e certificati<")
        r = self.client.get(url, {"da": "sicurezza"})
        self.assertContains(r, ">Conformità<")
        self.assertContains(self.client.get(reverse("anagrafica:skm_impostazioni")), reverse("anagrafica:skm_match_validazione"))
