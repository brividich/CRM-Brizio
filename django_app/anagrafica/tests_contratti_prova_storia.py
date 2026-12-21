"""Contratti da sistemare, periodo di prova dal contratto e storia in azienda (dati sintetici)."""
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import (
    DipendenteAnagraficaAziendale as Aziendale, DipendenteCambiamentoOrganizzativo as Cambiamento,
    ImportazioneRetributiva, StoricoContratto, VoceRetributiva,
)
from anagrafica.services import contratti_da_sistemare as cds
from core.legacy_models import AnagraficaDipendente

from .tests import _ensure_anagrafica_table


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ContrattiProvaStoriaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.oggi = timezone.localdate()
        self.p = AnagraficaDipendente.objects.create(nome="ANNA", cognome="ESEMPIO", aliasusername="a.esempio.cps")
        self.az = Aziendale.objects.create(legacy_anagrafica_id=self.p.id, data_prima_assunzione=self.oggi - timedelta(days=400))
        self.client.force_login(get_user_model().objects.create_superuser("cps_hr", "cps@example.invalid", "x"))
        self.scheda = reverse("anagrafica:dipendente_detail", args=[self.p.id])

    def _contratto(self, da=-30, a=None, tipo="DETERMINATO", livello="D2", ccnl="CCNL sintetico"):
        return StoricoContratto.objects.create(
            legacy_anagrafica_id=self.p.id, data_inizio=self.oggi + timedelta(days=da),
            data_fine=None if a is None else self.oggi + timedelta(days=a),
            tipologia_contratto=tipo, codice_livello=livello, ccnl=ccnl)

    def _aggiungi(self, **extra):
        dati = {"data_inizio": self.oggi.isoformat(), "tipologia_contratto": "DETERMINATO", "codice_livello": "D2"}
        return self.client.post(reverse("anagrafica:dipendente_contratto_add", args=[self.p.id]), dati | extra, follow=True)

    def test_cosa_manca(self):
        m = lambda: cds.mancanti_per_id([self.p.id]).get(self.p.id)  # noqa: E731
        self.assertEqual(m(), [cds.NESSUNO])
        c = self._contratto()
        self.assertEqual(m(), [cds.SENZA_FINE])
        c.data_fine = self.oggi + timedelta(days=90); c.save()
        self.assertIsNone(m())
        c.ccnl = c.codice_livello = ""; c.save()
        self.assertEqual(m(), [cds.SENZA_LIVELLO, cds.SENZA_CCNL])
        c.data_fine = self.oggi - timedelta(days=1); c.save()
        self.assertEqual(m(), [cds.NESSUNO])
        Aziendale.objects.update(escluso_dai_conteggi=True)
        self.assertIsNone(m())

    def test_elenco_tessera_e_filtro_solo_hr(self):
        self._contratto()
        url = reverse("anagrafica:dipendenti_list") + "?vf=0&dati=contratti"
        resp = self.client.get(url)
        self.assertEqual(resp.context["n_contratti_da_sistemare"], resp.context["page_obj"].paginator.count)
        self.assertContains(resp, "Manca: data di fine")
        with patch("anagrafica.views._helpers._check_hr_permission", return_value=False):
            resp = self.client.get(url)
        self.assertIsNone(resp.context["n_contratti_da_sistemare"])
        self.assertNotContains(resp, "Contratti da sistemare")

    def test_avviso_senza_fine_ma_il_contratto_si_salva(self):
        self.assertContains(self._aggiungi(), "Contratto a termine senza data di fine")
        self.assertEqual(StoricoContratto.objects.count(), 1)

    def test_prova_dal_contratto(self):
        fine = self.oggi + timedelta(days=60)
        self._aggiungi(data_fine=(self.oggi + timedelta(days=30)).isoformat(), prova_data_fine=fine.isoformat())
        self.assertFalse(StoricoContratto.objects.exists())
        self._aggiungi(data_fine=(self.oggi + timedelta(days=200)).isoformat(), prova_data_fine=fine.isoformat())
        self.az.refresh_from_db()
        self.assertEqual((self.az.prova_data_inizio, self.az.prova_data_fine), (self.oggi, fine))
        self.client.post(reverse("anagrafica:scadenzario_contratto_rinnova", args=[self.p.id]), {
            "data_inizio": (self.oggi + timedelta(days=201)).isoformat(), "tipologia_contratto": "INDETERMINATO"})
        self.az.refresh_from_db()
        self.assertEqual(self.az.prova_data_fine, fine)

    def test_ccnl_ereditato_e_modificabile(self):
        vecchio = self._contratto(a=-1)
        aperto = self._contratto(da=-1, tipo="INDETERMINATO")
        self._aggiungi(tipologia_contratto="INDETERMINATO")
        self.assertEqual(StoricoContratto.objects.latest("pk").ccnl, "CCNL sintetico")
        url = reverse("anagrafica:dipendente_contratto_edit", args=[self.p.id, aperto.pk])
        self.client.post(url, {"data_inizio": aperto.data_inizio.isoformat(), "tipologia_contratto": "INDETERMINATO"})
        aperto.refresh_from_db(); self.assertEqual(aperto.ccnl, "CCNL sintetico")
        self.client.post(url, {"data_inizio": aperto.data_inizio.isoformat(), "ccnl": "Altro CCNL"})
        aperto.refresh_from_db(); self.assertEqual(aperto.ccnl, "Altro CCNL")
        vecchio.refresh_from_db(); self.assertEqual(vecchio.ccnl, "CCNL sintetico")

    def test_storia_in_ordine_e_dati_hr_protetti(self):
        self._contratto(da=-400, a=-101, livello="D1")
        self._contratto(da=-100, tipo="INDETERMINATO")
        Cambiamento.objects.create(legacy_anagrafica_id=self.p.id, tipo=Cambiamento.TIPO_AREA,
                                   valore_precedente="MAGAZZINO", valore_nuovo="QUALITA", data_effetto=self.oggi - timedelta(days=50))
        imp = ImportazioneRetributiva.objects.create(data_competenza=self.oggi)
        VoceRetributiva.objects.create(importazione=imp, tax_code="X", legacy_anagrafica_id=self.p.id, data_competenza=self.oggi,
                                       pay_item="Minimo sintetico", pay_item_key="minimo sintetico", categoria="fisso",
                                       importo=Decimal("1650"), importo_precedente=Decimal("1500"), is_changed=True)
        resp = self.client.get(self.scheda)
        self.assertEqual([(e.gruppo, e.titolo) for e in resp.context["storia_eventi"]], [
            ("retribuzione", "Voci fisse della retribuzione"), ("organizzazione", "Reparto"),
            ("contratto", "Nuovo tipo di contratto"), ("contratto", "Primo contratto registrato"), ("rapporto", "Assunzione")])
        self.assertContains(resp, "Minimo sintetico")
        with patch("anagrafica.views._helpers._check_hr_permission", return_value=False):
            resp = self.client.get(self.scheda)
        self.assertEqual({e.gruppo for e in resp.context["storia_eventi"]}, {"organizzazione", "rapporto"})
        self.assertNotContains(resp, "Minimo sintetico")
