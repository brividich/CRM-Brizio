"""La qualifica non torna indietro (15/12/2026).

Il 02/12/2026 gli attestati storici caricati dalla cartella hanno riportato 63 qualifiche a date
più vecchie (42 risultavano scadute); l'import ASR aveva collegato la qualifica PLE a un corso
«Complete compilation…» e la PES a un corso «… europei …». Qui: registrazioni in blocco che non
riportano indietro, modifica a mano ancora libera, abbinamento degli alias a inizio parola.
"""
from __future__ import annotations

from datetime import date

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.legacy_models import AnagraficaDipendente

from .management.commands.import_asr import _alias_in
from .models import DipendenteQualifica, TipoQualifica
from .tests import _ensure_anagrafica_table
from .views._helpers import _upsert_dipendente_qualifica

User = get_user_model()


class AliasAInizioParolaTests(SimpleTestCase):
    def test_alias_dentro_una_parola_non_vale(self):
        self.assertFalse(_alias_in("Refresh Course for Correct and Complete compilation of the Phases",
                                   ["piattaform", "elevabil", "ple"]))
        self.assertFalse(_alias_in("Il Reporting di sostenibilità secondo i nuovi standard europei ESRS",
                                   ["operatori elettric", "pes/pav", "pes pav", "pes ", "pei"]))

    def test_alias_a_inizio_parola_vale_anche_come_prefisso(self):
        self.assertTrue(_alias_in("PIATTAFORME DI LAVORO ELEVABILI PLE", ["ple"]))
        self.assertTrue(_alias_in("Corso aggiornamento carrellista", ["carrell"]))
        self.assertTrue(_alias_in("Formazione PES/PAV", ["pes/pav"]))
        self.assertTrue(_alias_in("Addestramento PEI", ["pei"]))


@override_settings(SECURE_SSL_REDIRECT=False, LEGACY_AUTH_ENABLED=False)
class QualificaNonIndietroTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.user = User.objects.create_superuser("qni", "qni@example.invalid", "x")
        self.client.force_login(self.user)
        self.tipo = TipoQualifica.objects.create(nome="Primo soccorso QNI", categoria="SICUREZZA", durata_mesi=36)
        self.p = AnagraficaDipendente.objects.create(cognome="ECO", nome="CINQUE", aliasusername="qni.eco")
        self.q = DipendenteQualifica.objects.create(legacy_anagrafica_id=self.p.pk, tipo=self.tipo,
                                                    data_conseguimento=date(2025, 1, 9),
                                                    data_scadenza=date(2028, 1, 9))

    def test_registrazione_in_blocco_non_riporta_indietro(self):
        qual, creata = _upsert_dipendente_qualifica(self.p.pk, self.tipo, date(2022, 10, 17), None,
                                                    non_indietro=True)
        self.assertFalse(creata)
        self.assertTrue(qual.gia_piu_recente)
        self.q.refresh_from_db()
        self.assertEqual(self.q.data_conseguimento, date(2025, 1, 9))
        self.assertEqual(self.q.data_scadenza, date(2028, 1, 9))

    def test_rinnovo_piu_recente_aggiorna(self):
        _upsert_dipendente_qualifica(self.p.pk, self.tipo, date(2026, 3, 1), None, non_indietro=True)
        self.q.refresh_from_db()
        self.assertEqual(self.q.data_conseguimento, date(2026, 3, 1))
        self.assertEqual(self.q.data_scadenza, date(2029, 3, 1))

    def test_modifica_a_mano_resta_libera(self):
        _upsert_dipendente_qualifica(self.p.pk, self.tipo, date(2024, 7, 11), None)
        self.q.refresh_from_db()
        self.assertEqual(self.q.data_conseguimento, date(2024, 7, 11))

    def test_sessione_vecchia_non_fa_scadere_chi_ha_gia_rinnovato(self):
        r = self.client.post(reverse("anagrafica:qualifica_sessione_create"), {
            "step": "2", "tipo_id": self.tipo.pk, "data_conseguimento": "2022-10-17",
            "dipendenti_selezionati": [self.p.pk],
        })
        self.assertEqual(r.status_code, 302)
        self.q.refresh_from_db()
        self.assertEqual(self.q.data_conseguimento, date(2025, 1, 9))
        self.assertEqual(DipendenteQualifica.objects.filter(legacy_anagrafica_id=self.p.pk, tipo=self.tipo).count(), 1)
