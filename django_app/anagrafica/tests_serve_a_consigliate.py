"""Regole «Serve a» consigliate: anteprima senza cambiare niente e applicazione col pulsante (n.53). Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    DipendenteAnagraficaAziendale,
    DipendenteQualifica,
    DipendenteRuoloOperativo,
    Mansione,
    RuoloOperativo,
    RuoloQualifica,
    TipoQualifica,
)
from .services import serve_a_consigliate as sac
from .tests import _ensure_anagrafica_table, _ensure_utenti_table


class ServeAConsigliateTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        _ensure_utenti_table()
        with connection.cursor() as cur:
            cur.execute("DELETE FROM anagrafica_dipendenti")
            cur.execute("INSERT INTO anagrafica_dipendenti (id, nome, cognome, reparto, attivo) VALUES "
                        "(801, 'Uno', 'Sintetico', 'Prova', 1), (802, 'Due', 'Sintetico', 'Prova', 1), "
                        "(803, 'Tre', 'Sintetico', 'Prova', 1)")
        self.client.force_login(get_user_model().objects.create_superuser("sac", "sac@example.invalid", "x"))
        oggi = timezone.localdate()
        for lid in (801, 802, 803):
            DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=lid)
        self.operatore = RuoloOperativo.objects.create(nome="Operatore sintetico")
        self.squadra = RuoloOperativo.objects.create(nome="Squadra antincendio")
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=801, ruolo=self.operatore)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=802, ruolo=self.squadra)
        self.mansione = Mansione.objects.create(nome="Carrellista sintetico")
        self.asr = TipoQualifica.objects.create(nome="Formazione lavoratori (ASR)", categoria="SICUREZZA", durata_mesi=60)
        self.anti = TipoQualifica.objects.create(nome="Squadra antincendio liv. 2", categoria="SICUREZZA", durata_mesi=60)
        self.rls = TipoQualifica.objects.create(nome="RLS", categoria="SICUREZZA", durata_mesi=12)
        self.carr = TipoQualifica.objects.create(nome="Carrelli industriali", categoria="SICUREZZA", durata_mesi=60)
        self.altro = TipoQualifica.objects.create(nome="Patentino qualsiasi", categoria="ALTRO", durata_mesi=60)
        scaduta = oggi - timedelta(days=3)
        for lid, tipo in ((801, self.asr), (802, self.anti), (803, self.rls), (803, self.carr), (803, self.altro)):
            DipendenteQualifica.objects.create(legacy_anagrafica_id=lid, tipo=tipo,
                                               data_conseguimento=date(2019, 1, 1), data_scadenza=scaduta)

    def test_anteprima_non_cambia_niente_e_conta_le_persone(self):
        lista = {p.tipo.pk: p for p in sac.anteprima()}
        self.assertNotIn(self.altro.pk, lista)  # nome non riconosciuto: nessuna proposta
        asr = lista[self.asr.pk]
        self.assertEqual({r.pk for r in asr.ruoli}, {self.operatore.pk, self.squadra.pk})
        self.assertEqual((asr.richieste_prima, asr.richieste_dopo, asr.nuove_da_sistemare, asr.senza_ruolo), (0, 2, 2, 1))
        anti = lista[self.anti.pk]
        self.assertEqual([r.pk for r in anti.ruoli], [self.squadra.pk])
        self.assertEqual(anti.richieste_dopo, 1)
        self.assertFalse(lista[self.rls.pk].applicabile)
        self.assertIn("ruolo", lista[self.rls.pk].da_completare)
        self.assertEqual(lista[self.carr.pk].mansioni, [self.mansione])
        self.assertFalse(RuoloQualifica.objects.exists())
        self.assertFalse(self.carr.mansioni_rischio.exists())

    def test_pagina_anteprima_e_pulsante(self):
        r = self.client.get(reverse("anagrafica:qualifiche_quadro"))
        self.assertContains(r, "Applica le regole consigliate…")
        url = reverse("anagrafica:qualifiche_regole_consigliate")
        r = self.client.get(url)
        self.assertContains(r, "Da completare a mano")
        self.assertContains(r, "Squadra antincendio")
        self.assertFalse(RuoloQualifica.objects.exists())
        self.client.post(url)
        self.assertEqual(set(RuoloQualifica.objects.filter(obbligatoria=True).values_list("ruolo_id", "qualifica_id")),
                         {(self.operatore.pk, self.asr.pk), (self.squadra.pk, self.asr.pk), (self.squadra.pk, self.anti.pk)})
        self.assertEqual(list(self.carr.mansioni_rischio.all()), [self.mansione])
        # Idempotente; restano senza regola solo RLS (manca il ruolo) e il tipo non riconosciuto.
        self.client.post(url)
        self.assertEqual(RuoloQualifica.objects.count(), 3)
        from .services.qualifiche_quadro import tipi_senza_regola
        self.assertEqual({t.pk for t in tipi_senza_regola()}, {self.rls.pk, self.altro.pk})
