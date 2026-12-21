"""Uscite previste e modifica di più persone insieme (dati sintetici)."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import (
    AbilitazioneMacchina, CompetenzaSkm, DipendenteAnagraficaAziendale as Aziendale, DipendenteAnagraficaCivile as Civile,
    DipendenteAssegnazione, Reparto, StoricoContratto, UscitaPrevista,
)
from anagrafica.services import uscite as U
from core.legacy_models import AnagraficaDipendente

from .tests import _ensure_anagrafica_table


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class UsciteBloccoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.oggi = timezone.localdate()
        self.anna, self.marco, self.sara = (
            AnagraficaDipendente.objects.create(nome=n, cognome=c, aliasusername=f"{n}.{c}".lower(), reparto="PRODUZIONE")
            for n, c in (("ANNA", "ESEMPIO"), ("MARCO", "INVENTATO"), ("SARA", "FINTIZI")))
        for p in (self.anna, self.marco, self.sara):
            Aziendale.objects.create(legacy_anagrafica_id=p.id)
        self.hr = get_user_model().objects.create_superuser("ub_hr", "ub@example.invalid", "x")
        self.client.force_login(self.hr)
        self.pagina, self.blocco = reverse("anagrafica:uscite_previste"), reverse("anagrafica:persone_in_blocco")

    def _nato(self, p, eta, giorni=0):
        nascita = U.fra_anni(self.oggi, -eta) + timedelta(days=giorni)
        return Civile.objects.create(legacy_anagrafica_id=p.id, data_nascita=nascita)

    def _sa(self, nome, *persone, livello="U"):
        c = CompetenzaSkm.objects.create(competenza_key=nome.lower(), display=nome)
        for p in persone:
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=p.id, competenza=c, livello=livello)

    # ── Uscite ──
    def test_29_febbraio(self):
        self.assertEqual(U.fra_anni(date(1960, 2, 29), 67), date(2027, 3, 1))
        self.assertEqual(U.fra_anni(date(1960, 2, 29), 68), date(2028, 2, 29))

    def test_chi_esce_e_cosa_resta_scoperto(self):
        self._nato(self.anna, 65); self._nato(self.marco, 30)
        self._sa("Tornio", self.anna); self._sa("Fresa", self.anna, self.marco); self._sa("Lima", self.anna, livello="I")
        c = U.calcola(anni=5)
        self.assertEqual([r["legacy_id"] for r in c["righe"]], [self.anna.id])
        r = c["righe"][0]
        self.assertEqual([d["nome"] for d in r["scoperte"]], ["Tornio"])
        self.assertEqual([d["nome"] for d in r["una_sola"]], ["Fresa"])
        self.assertEqual((r["fonte"], r["entro_anno"]), (U.STIMA, False))
        self.assertEqual([p["legacy_id"] for p in c["senza_nascita"]], [self.sara.id])
        self.assertEqual(U.calcola(anni=1)["righe"], [])
        # Se esce anche Marco, la fresa resta scoperta per entrambi.
        UscitaPrevista.objects.create(legacy_anagrafica_id=self.marco.id, data_prevista=self.oggi + timedelta(days=30))
        per_id = {r["legacy_id"]: r for r in U.calcola(anni=5)["righe"]}
        self.assertIn("Fresa", [d["nome"] for d in per_id[self.marco.id]["scoperte"]])

    def test_ordine_delle_fonti_ed_esclusi(self):
        self._nato(self.anna, 65)
        UscitaPrevista.objects.create(legacy_anagrafica_id=self.anna.id, data_prevista=self.oggi + timedelta(days=60))
        self.assertEqual(U.calcola()["righe"][0]["fonte"], U.INDICATA)
        Aziendale.objects.filter(legacy_anagrafica_id=self.anna.id).update(data_cessazione=self.oggi + timedelta(days=20))
        self.assertEqual(U.calcola()["righe"][0]["fonte"], U.CESSAZIONE)
        Aziendale.objects.filter(legacy_anagrafica_id=self.anna.id).update(escluso_dai_conteggi=True)
        self.assertEqual(U.calcola()["righe"], [])

    def test_pagina_salva_e_toglie(self):
        self._nato(self.anna, 66)
        self.assertContains(self.client.get(reverse("anagrafica:guida_persone_account")), 'id="uscite-previste"')
        r = self.client.get(self.pagina)
        self.assertContains(r, "stima per età"); self.assertContains(r, "Senza data di nascita")
        dati = {"legacy_id": self.anna.id, "data_prevista": self.oggi.isoformat(), "affianca": self.marco.id, "nota": "Prova"}
        self.assertContains(self.client.post(self.pagina + "?anni=3", dati, follow=True), "indicata da HR")
        u = UscitaPrevista.objects.get()
        self.assertEqual((u.affianca_legacy_id, u.nota, u.aggiornato_da), (self.marco.id, "Prova", self.hr))
        self.client.post(self.pagina, dati | {"affianca": self.anna.id})
        self.assertEqual(UscitaPrevista.objects.get().affianca_legacy_id, self.marco.id)
        self.client.post(self.pagina, {"legacy_id": self.anna.id})
        self.assertFalse(UscitaPrevista.objects.exists())

    def test_export(self):
        from types import SimpleNamespace

        from django.http import QueryDict

        from anagrafica.exports import EXPORT_SPECS

        self._nato(self.anna, 66); self._sa("Tornio", self.anna)
        req = SimpleNamespace(GET=QueryDict("anni=3"), user=self.hr)
        righe = EXPORT_SPECS["uscite_previste"].dataset(req, "filtered")
        self.assertEqual([(r["fonte"], r["scoperte"]) for r in righe], [("stima per età", "Tornio")])

    def test_solo_hr(self):
        self.client.force_login(get_user_model().objects.create_user("ub_base", password="x"))
        self.assertNotEqual(self.client.get(self.pagina).status_code, 200)
        c = self._contratto(self.anna)
        self.client.post(self.blocco, {"persone": [self.anna.id], "campo": "ccnl", "ccnl": "X", "azione": "applica"})
        c.refresh_from_db(); self.assertEqual(c.ccnl, "")

    # ── Modifica insieme ──
    def _contratto(self, p, **extra):
        return StoricoContratto.objects.create(legacy_anagrafica_id=p.id, data_inizio=self.oggi - timedelta(days=90),
                                               tipologia_contratto="INDETERMINATO", **extra)

    def _post(self, azione, campo, persone, **dati):
        return self.client.post(self.blocco, {"persone": [p.id for p in persone], "campo": campo, "azione": azione} | dati, follow=True)

    def test_elenco_ha_le_caselle(self):
        r = self.client.get(reverse("anagrafica:dipendenti_list") + "?vf=0")
        self.assertContains(r, 'form="blocco-elenco"', count=3)
        self.assertContains(r, 'aria-label="Seleziona ESEMPIO ANNA"')

    def test_ccnl_anteprima_e_registrazione(self):
        a, m = self._contratto(self.anna), self._contratto(self.marco, ccnl="Sintetico")
        tutti = [self.anna, self.marco, self.sara]
        r = self._post("prova", "ccnl", tutti, ccnl="Sintetico")
        self.assertEqual({e.legacy_id: e.azione for e in r.context["esiti"]},
                         {self.anna.id: "cambia", self.marco.id: "salta", self.sara.id: "salta"})
        a.refresh_from_db(); self.assertEqual(a.ccnl, "")
        self._post("applica", "ccnl", tutti, ccnl="Sintetico")
        a.refresh_from_db(); self.assertEqual(a.ccnl, "Sintetico")
        self._post("applica", "ccnl", tutti, ccnl="")
        a.refresh_from_db(); self.assertEqual(a.ccnl, "Sintetico")

    def test_reparto_e_uno_spostamento(self):
        Reparto.objects.get_or_create(nome="QUALITA SINT")
        self._post("applica", "reparto", [self.anna, self.marco], reparto="QUALITA SINT", data=self.oggi.isoformat())
        self.anna.refresh_from_db(); self.sara.refresh_from_db()
        self.assertEqual((self.anna.reparto, self.sara.reparto), ("QUALITA SINT", "PRODUZIONE"))
        self.assertEqual(DipendenteAssegnazione.objects.filter(reparto="QUALITA SINT").count(), 2)
        self._post("applica", "reparto", [self.sara], reparto="QUALITA SINT", data=(self.oggi + timedelta(days=9)).isoformat())
        self.sara.refresh_from_db(); self.assertEqual(self.sara.reparto, "PRODUZIONE")

    def test_responsabile(self):
        capo = lambda p: Aziendale.objects.get(legacy_anagrafica_id=p.id).capo_eccezione_legacy_id  # noqa: E731
        self._post("applica", "responsabile", [self.anna], responsabile=self.sara.id)
        self.assertIsNone(capo(self.anna))  # manca il motivo
        self._post("applica", "responsabile", [self.anna, self.sara], responsabile=self.sara.id, motivo="Interim")
        self.assertEqual((capo(self.anna), capo(self.sara)), (self.sara.id, None))
        self._post("applica", "responsabile", [self.anna], responsabile="")
        self.assertIsNone(capo(self.anna))
