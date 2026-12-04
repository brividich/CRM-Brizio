"""Calendario: riquadro «In attesa» in sola lettura per chi vede tutta l'azienda (dati sintetici)."""
from datetime import datetime, timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.utils import timezone

from core.legacy_utils import legacy_table_columns
from .views import eventi


class CalendarioAttesaTests(TestCase):
    def setUp(self):
        with connection.cursor() as c:
            c.execute("CREATE TABLE IF NOT EXISTS capi_reparto (id INTEGER PRIMARY KEY, utente_id INTEGER, nome TEXT, title TEXT, indirizzo_email TEXT)")
            c.execute("""CREATE TABLE IF NOT EXISTS assenze (
                id INTEGER PRIMARY KEY, utente_id INTEGER, capo_reparto_id INTEGER,
                email_esterna TEXT, copia_nome TEXT, tipo_assenza TEXT,
                data_inizio DATETIME, data_fine DATETIME, consenso TEXT,
                moderation_status INTEGER, motivazione_richiesta TEXT, created_datetime DATETIME)""")
            c.execute("INSERT INTO capi_reparto (id,utente_id,nome,title,indirizzo_email) VALUES (5, 50, 'Capo sintetico', 'Capo sintetico', '')")
        legacy_table_columns.cache_clear()
        self.addCleanup(legacy_table_columns.cache_clear)
        self.addCleanup(patch.stopall)
        patch("assenze.views._helpers._attach_corsi_conflicts").start()
        patch("assenze.views._helpers._mark_sharepoint_managed").start()
        self.oggi = timezone.localtime().replace(hour=8, minute=0, second=0, microsecond=0, tzinfo=None)

    def insert(self, id, nome, *, giorni_al_via, status=2, capo=5, inserita_giorni_fa=2):
        inizio = self.oggi + timedelta(days=giorni_al_via)
        with connection.cursor() as c:
            c.execute(
                "INSERT INTO assenze (id,utente_id,capo_reparto_id,email_esterna,copia_nome,tipo_assenza,data_inizio,data_fine,"
                "consenso,moderation_status,motivazione_richiesta,created_datetime) VALUES (%s,NULL,%s,'',%s,'Ferie',%s,%s,'',%s,'',%s)",
                [id, capo, nome, inizio, inizio + timedelta(hours=9), status, self.oggi - timedelta(days=inserita_giorni_fa)],
            )

    def test_solo_chi_vede_tutta_l_azienda(self):
        self.insert(1, "Dipendente A", giorni_al_via=5)
        self.assertIsNone(eventi._richieste_in_attesa({"view_scope": "reparto"}))
        self.assertIsNone(eventi._richieste_in_attesa({"view_scope": "own"}))
        self.assertIsNotNone(eventi._richieste_in_attesa({"view_scope": "all"}))

    def test_solo_in_attesa_dalla_piu_vicina_con_capo_e_attesa(self):
        self.insert(1, "Lontana", giorni_al_via=20)
        self.insert(2, "Vicina", giorni_al_via=2, inserita_giorni_fa=6)
        self.insert(3, "Iniziata", giorni_al_via=-1, capo=None)
        self.insert(4, "Approvata", giorni_al_via=1, status=0)
        dati = eventi._richieste_in_attesa({"view_scope": "all"})
        self.assertEqual(dati["n"], 3)
        self.assertEqual([r["dipendente"] for r in dati["righe"]], ["INIZIATA", "VICINA", "LONTANA"])
        iniziata, vicina, lontana = dati["righe"]
        self.assertEqual((iniziata["urgenza"], iniziata["capo"]), ("iniziata", ""))
        self.assertEqual((vicina["urgenza"], vicina["capo"], vicina["giorni_attesa"]), ("vicina", "Capo sintetico", 6))
        self.assertEqual((lontana["urgenza"], lontana["giorni_al_via"]), ("", 20))

    def test_conteggio_uguale_ad_area_hr(self):
        from .views.richieste import count_all_pending

        for i in range(4):
            self.insert(10 + i, f"Dipendente {i}", giorni_al_via=i + 1)
        self.assertEqual(eventi._richieste_in_attesa({"view_scope": "all"})["n"], count_all_pending())

    def test_come_data_testo_e_datetime(self):
        self.assertEqual(eventi._come_data("2026-12-03 08:00:00"), datetime(2026, 12, 3).date())
        self.assertEqual(eventi._come_data(datetime(2026, 12, 3, 8)), datetime(2026, 12, 3).date())
        self.assertIsNone(eventi._come_data(""))
        self.assertIsNone(eventi._come_data("non una data"))

    def test_periodo_breve(self):
        self.insert(1, "Piu giorni", giorni_al_via=3)
        with connection.cursor() as c:
            c.execute("UPDATE assenze SET data_fine = %s WHERE id = 1", [self.oggi + timedelta(days=5, hours=9)])
        self.insert(2, "Stesso giorno", giorni_al_via=4)
        righe = {r["dipendente"]: r for r in eventi._richieste_in_attesa({"view_scope": "all"})["righe"]}
        inizio = (self.oggi + timedelta(days=3)).date()
        fine = (self.oggi + timedelta(days=5)).date()
        self.assertEqual(righe["PIU GIORNI"]["periodo_breve"], f"{inizio:%d/%m} → {fine:%d/%m}")
        giorno = (self.oggi + timedelta(days=4)).date()
        self.assertEqual(righe["STESSO GIORNO"]["periodo_breve"], f"{giorno:%d/%m} 08:00–17:00")
