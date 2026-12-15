"""Stato operativo con la formazione e diario preposto collegato al lavoratore (14/12/2026)."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from anagrafica.models_formazione import TrainingCourse, TrainingDeadline, TrainingPlan
from anagrafica.services import stato_operativo as so


class StatoOperativoFormazioneTests(TestCase):
    def setUp(self):
        piano = TrainingPlan.objects.create(codice="PSO", nome="Piano stato operativo")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="SO1", titolo="Carrelli SO",
                                                   durata_ore_teorica=12, validita_mesi=60)
        oggi = timezone.localdate()
        TrainingDeadline.objects.create(corso=self.corso, legacy_anagrafica_id=981, is_required=True,
                                        stato_scadenza="SCADUTO", data_ultimo_completamento=oggi - timedelta(days=2000),
                                        data_scadenza=oggi - timedelta(days=10))
        TrainingDeadline.objects.create(corso=self.corso, legacy_anagrafica_id=982, is_required=True,
                                        stato_scadenza="VALIDO", data_ultimo_completamento=oggi,
                                        data_scadenza=oggi + timedelta(days=900))

    def test_corso_scaduto_da_avviso_solo_con_formazione(self):
        self.assertNotIn(981, so.calcola([981, 982]))  # mail e contatori: solo la visita
        stati = so.calcola([981, 982], con_formazione=True)
        self.assertEqual(stati[981].codice, so.AVVISO)
        self.assertFalse(stati[981].bloccante)
        self.assertNotIn(982, stati)
        # Non è un dato sanitario: il motivo si vede anche senza permesso visite.
        self.assertIn("Carrelli SO", stati[981].motivi_visibili(False)[0])
        self.assertEqual(stati[981].etichetta_visibile(False), "Formazione obbligatoria da completare")

    def test_stato_persona_con_formazione(self):
        s = so.stato_persona([981], con_formazione=True)
        self.assertEqual(s.codice, so.AVVISO)
        self.assertEqual(so.stato_persona([981]).codice, so.OK)


class DiarioLavoratoreTests(TestCase):
    def test_form_salva_lavoratore_e_link_formazione(self):
        from diario_preposto.forms import SegnalazioneForm
        from diario_preposto.views import _richiesta_formazione_url

        righe = [{"id": 983, "nome": "Luca", "cognome": "Verdi", "attivo": True}]
        with patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=righe):
            form = SegnalazioneForm({
                "data_segnalazione": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
                "titolo": "DPI non indossati", "descrizione": "Senza occhiali al tornio", "lavoratore": "983",
            })
            self.assertTrue(form.is_valid(), form.errors)
            s = form.save(commit=False)
        s.creato_da = get_user_model().objects.create_superuser("dl_admin", "dl@example.invalid", "x")
        s.save()
        self.assertEqual((s.lavoratore_legacy_id, s.lavoratore_nome), (983, "VERDI LUCA"))
        request = RequestFactory().get("/")
        request.user = s.creato_da
        with patch("diario_preposto.views._can_write", return_value=True):
            url = _richiesta_formazione_url(request, s)
        self.assertIn("persona=983", url)
        self.assertIn("/competenze/richieste/nuova/", url)
