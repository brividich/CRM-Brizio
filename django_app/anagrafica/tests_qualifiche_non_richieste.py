"""Qualifiche scadute di un ruolo lasciato: storico, non allarme (02/12/2026).

Regola unica ``requisiti.qualifica_da_seguire``: una qualifica scaduta o in scadenza
conta solo se oggi la persona la deve avere (ruolo in essere, mansionario, processi,
mansione di rischio). Dati sintetici.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    DipendenteQualifica,
    DipendenteRuoloOperativo,
    RuoloOperativo,
    RuoloQualifica,
    TipoQualifica,
)
from .services import requisiti
from .services.libretto_sanitario import STATO_KO, STATO_NON_RICHIESTA, _righe_qualifiche
from .tests import _ensure_anagrafica_table, _ensure_utenti_table


def richiedi(legacy_id: int, tipo, *, data_fine=None):
    """La persona ricopre un ruolo che richiede ``tipo`` (helper anche per gli altri test)."""
    ruolo, _ = RuoloOperativo.objects.get_or_create(nome=f"Ruolo per {tipo.nome}"[:100])
    RuoloQualifica.objects.get_or_create(ruolo=ruolo, qualifica=tipo, defaults={"obbligatoria": True})
    return DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=legacy_id, ruolo=ruolo, data_fine=data_fine)


class QualificheNonRichiesteTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        _ensure_utenti_table()
        with connection.cursor() as cur:
            cur.execute("DELETE FROM anagrafica_dipendenti")
            cur.execute("INSERT INTO anagrafica_dipendenti (id, nome, cognome, reparto, attivo) "
                        "VALUES (901, 'Uno', 'Sintetico', 'Prova', 1), (902, 'Due', 'Sintetico', 'Prova', 1)")
        User = get_user_model()
        self.client.force_login(User.objects.create_superuser("qnr", "qnr@example.invalid", "x"))
        self.oggi = timezone.localdate()
        self.tipo = TipoQualifica.objects.create(nome="Preposto sintetico", categoria="SICUREZZA", durata_mesi=60)
        for lid in (901, 902):
            DipendenteQualifica.objects.create(legacy_anagrafica_id=lid, tipo=self.tipo,
                                               data_conseguimento=date(2019, 1, 1),
                                               data_scadenza=self.oggi - timedelta(days=5))

    def test_regola_ruolo_in_essere_o_lasciato(self):
        richiedi(901, self.tipo)
        richiedi(902, self.tipo, data_fine=self.oggi - timedelta(days=30))
        serve = requisiti.qualifica_da_seguire(self.oggi)
        self.assertTrue(serve(901, self.tipo.pk))
        self.assertFalse(serve(902, self.tipo.pk))

    def test_scadenzario_conta_solo_chi_ricopre_il_ruolo(self):
        richiedi(901, self.tipo)
        r = self.client.get(reverse("anagrafica:qualifiche_scadenzario"), {"stato": "scaduta"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([v["legacy_id"] for v in r.context["voci"]], [901])
        self.assertEqual(r.context["counts"]["scaduta"], 1)
        self.assertEqual(r.context["counts"]["non_richiesta"], 1)
        r = self.client.get(reverse("anagrafica:qualifiche_scadenzario"), {"stato": "non_richiesta"})
        self.assertEqual([(v["legacy_id"], v["stato"]) for v in r.context["voci"]], [(902, "non_richiesta")])
        self.assertContains(r, "Non richiesta oggi")

    def test_cruscotto_qualifiche_e_dettaglio_tipo(self):
        richiedi(901, self.tipo)
        r = self.client.get(reverse("anagrafica:qualifiche_dashboard"))
        self.assertEqual(r.context["n_scadute"], 1)
        self.assertEqual(r.context["n_non_richieste"], 1)
        self.assertContains(r, "1 scaduta")
        self.assertContains(r, "1 non richiesta oggi")
        r = self.client.get(reverse("anagrafica:tipo_qualifica_detail", args=[self.tipo.pk]))
        self.assertEqual(r.context["n_scaduti"], 1)
        self.assertEqual({h["q"].legacy_anagrafica_id: h["stato"] for h in r.context["holders"]},
                         {901: "scaduta", 902: "non_richiesta"})

    def test_cruscotto_hr(self):
        from .services.cruscotto_hr import calcola

        self.assertEqual(calcola(include_visite=False, include_formazione=False).n_qualifiche_scadute, 0)
        richiedi(902, self.tipo)
        self.assertEqual(calcola(include_visite=False, include_formazione=False).n_qualifiche_scadute, 1)

    def test_libretto_riga_grigia_se_non_richiesta(self):
        q = DipendenteQualifica.objects.select_related("tipo").get(legacy_anagrafica_id=901)
        self.assertEqual(_righe_qualifiche([q], self.oggi, {})[0].stato, STATO_NON_RICHIESTA)
        self.assertEqual(_righe_qualifiche([q], self.oggi, {self.tipo.pk: ["Ruolo"]})[0].stato, STATO_KO)

    def test_scheda_persona_badge_non_richiesta(self):
        r = self.client.get(reverse("anagrafica:dipendente_detail", args=[902]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "non richiesta oggi")
