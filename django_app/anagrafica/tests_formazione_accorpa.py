"""Accorpamento dei corsi doppi (services.formazione_accorpa) e import che scrive nel corso raggruppato."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import TestCase

from anagrafica.models_formazione import (
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingPlan,
    TrainingSession,
)
from anagrafica.services import formazione_import as imp
from anagrafica.services.formazione_accorpa import accorpa_corsi_doppi, conta_corsi_doppi

D = date(2023, 5, 26)


class AccorpaCorsiDoppiTests(TestCase):
    def setUp(self):
        self.piano = TrainingPlan.objects.create(nome="NOVICROM", codice="P-NOVICROM", categoria="CONSIGLIATA",
                                                 stato="ATTIVO", is_active=True)
        # G: corso raggruppato, con l'edizione del codice 900 portata dalla migrazione.
        self.g = TrainingCourse.objects.create(piano=self.piano, codice="100", titolo="Corso Raggruppato",
                                               durata_ore_teorica=4, stato="ATTIVO", is_active=True)
        self.gs = TrainingSession.objects.create(corso=self.g, codice_sessione="900-20230526", stato="COMPLETATA",
                                                 data_inizio=D, data_fine=D)
        # H: lo stesso corso ricreato col codice del gestionale, con un'edizione della stessa data.
        self.h = TrainingCourse.objects.create(piano=self.piano, codice="900", titolo="Corso Gestionale",
                                               durata_ore_teorica=4, stato="ATTIVO", is_active=True)
        self.hs = TrainingSession.objects.create(corso=self.h, codice_sessione="900-20230526-1", stato="COMPLETATA",
                                                 data_inizio=D, data_fine=D)

    def _iscritto(self, sessione, lid, data=D, **rec):
        e = TrainingEnrollment.objects.create(sessione=sessione, legacy_anagrafica_id=lid, stato="COMPLETATO",
                                              data_completamento=data)
        return TrainingEmployeeRecord.objects.create(corso=sessione.corso, sessione=sessione, enrollment=e,
                                                     legacy_anagrafica_id=lid, data_completamento=data,
                                                     ore_frequentate=4, idoneo=True, **rec)

    def test_prova_non_scrive_niente(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=False)

        self.assertEqual(r["coppie"], 1)
        self.assertEqual(r["record_annullati"], 1)
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 2)

    def test_accorpa_annulla_il_doppione_e_archivia_il_corso(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        solo_h = self._iscritto(self.hs, 2)  # solo nel corso del gestionale: si sposta, non si annulla

        self.assertEqual(conta_corsi_doppi(), 1)
        r = accorpa_corsi_doppi(commit=True)

        self.assertEqual(r["record_annullati"], 1)
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ARCHIVIATO")
        self.assertFalse(TrainingSession.objects.filter(corso=self.h).exists())
        validi = TrainingEmployeeRecord.objects.filter(corso=self.g)
        self.assertEqual(sorted(validi.values_list("legacy_anagrafica_id", flat=True)), [1, 2])
        solo_h.refresh_from_db()
        self.assertEqual(solo_h.corso_id, self.g.pk)
        annullato = TrainingEmployeeRecord.tutti.get(annullato_il__isnull=False)
        self.assertIn("accorpato al corso 100", annullato.annullato_motivo)
        self.assertEqual(conta_corsi_doppi(), 0)

    def test_edizione_rimasta_senza_completamenti_propri_si_annulla(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=True)

        self.assertEqual(r["sessioni_annullate"], 1)
        self.assertEqual(TrainingSession.objects.filter(corso=self.g).exclude(stato="ANNULLATA").count(), 1)

    def test_doppione_con_attestato_non_si_annulla(self):
        self._iscritto(self.gs, 1, numero_protocollo="ATT-2026-0009")
        self._iscritto(self.hs, 1, numero_protocollo="ATT-2026-0010")

        r = accorpa_corsi_doppi(commit=True)

        self.assertEqual(r["record_annullati"], 0)
        self.assertTrue(r["da_controllare"])
        self.assertEqual(TrainingEmployeeRecord.objects.filter(corso=self.g).count(), 2)

    def test_date_diverse_restano_e_si_segnalano(self):
        gs_2029 = TrainingSession.objects.create(corso=self.g, codice_sessione="900-20290526", stato="COMPLETATA",
                                                 data_inizio=date(2029, 5, 26), data_fine=date(2029, 5, 26))
        self.gs.delete()
        self._iscritto(gs_2029, 1, data=date(2029, 5, 26))
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=True)

        self.assertEqual(r["record_annullati"], 0)
        self.assertTrue(any("date diverse" in x["cosa"] for x in r["da_controllare"]))

    def test_import_dopo_l_accorpamento_scrive_nel_corso_raggruppato(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        accorpa_corsi_doppi(commit=True)

        riga = {
            "Iscritto": "ROSSI MARIO", "Codice fiscale": "", "Piano formativo": "NOVICROM",
            "Codice corso": "900", "Corso": "Corso Gestionale", "Modalità di erogazione": "AULA",
            "Luogo del corso": "", "Sede": "", "Durata (ore)": 4, "Frequenza": 4, "Ore partecipate (%)": 100,
            "Inizio corso": D, "Fine corso": D, "Ha partecipato al corso ?": "Si", "Ha superato il corso ?": "Si",
        }
        with patch.object(imp, "_read_rows", return_value=[riga]), \
             patch.object(imp, "_build_lookup_indexes", return_value=({"ROSSI MARIO": 1}, {})):
            report = imp.import_courses_person("finto.xlsx", commit=True)

        self.assertEqual(report["corsi_accorpati"], 1)
        self.assertEqual(report["corsi_created"], 0)
        self.assertFalse(TrainingSession.objects.filter(corso=self.h).exists())
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=1).count(), 1)


class AccorpaEsitoInPaginaTests(AccorpaCorsiDoppiTests):
    """La prova mostra l'esito come tabella nel riquadro, non come messaggio a comparsa."""

    def setUp(self):
        from django.core.cache import cache

        super().setUp()
        cache.clear()

    def test_prova_mostra_tabella_con_casi_da_sistemare(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        user = get_user_model().objects.create_superuser("acc_esito", "a@e.t", "pwd12345")
        self.client.force_login(user)
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1, data=date(2023, 6, 1))
        url = reverse("anagrafica:formazione_integrita")

        r = self.client.post(url, {"azione": "accorpa_prova"}, follow=True)

        self.assertContains(r, "Esito della prova")
        self.assertContains(r, "Da sistemare a mano")
        self.assertContains(r, "01/06/2023")
        self.assertNotContains(r, "Da controllare a mano (")
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")
        # Resta visibile ricaricando la pagina, finché non si chiude o si rifà la prova.
        self.assertContains(self.client.get(url), "Esito della prova")
        self.client.post(url, {"azione": "accorpa_chiudi"})
        self.assertNotContains(self.client.get(url), "Esito della prova")


class FotoERipristinoTests(AccorpaCorsiDoppiTests):
    """Prima di accorpare si salva una foto; «Ripristina com'era» riporta tutto indietro."""

    def test_ripristina_riporta_tutto_com_era(self):
        from anagrafica.models_formazione import TrainingSnapshot
        from anagrafica.services.formazione_accorpa import ripristina_snapshot

        self._iscritto(self.gs, 1)
        doppio = self._iscritto(self.hs, 1)
        accorpa_corsi_doppi(commit=True)
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 1)
        foto = TrainingSnapshot.objects.get()
        self.assertGreater(foto.n_righe, 0)

        ripristina_snapshot(foto)

        self.h.refresh_from_db()
        self.hs.refresh_from_db()
        doppio = TrainingEmployeeRecord.tutti.get(pk=doppio.pk)
        self.assertEqual(self.h.stato, "ATTIVO")
        self.assertEqual(self.hs.corso_id, self.h.pk)
        self.assertEqual(self.hs.stato, "COMPLETATA")
        self.assertIsNone(doppio.annullato_il)
        self.assertEqual(doppio.corso_id, self.h.pk)
        self.assertIsNotNone(doppio.enrollment_id)
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 2)
        foto.refresh_from_db()
        self.assertIsNotNone(foto.ripristinato_il)
        with self.assertRaises(ValueError):
            ripristina_snapshot(foto)

    def test_la_prova_non_salva_foto(self):
        from anagrafica.models_formazione import TrainingSnapshot

        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        accorpa_corsi_doppi(commit=False)
        self.assertFalse(TrainingSnapshot.objects.exists())

    def test_pulsante_ripristina_dalla_pagina(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from anagrafica.models_formazione import TrainingSnapshot

        user = get_user_model().objects.create_superuser("acc_foto", "a@f.t", "pwd12345")
        self.client.force_login(user)
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        url = reverse("anagrafica:formazione_integrita")
        r = self.client.post(url, {"azione": "accorpa"}, follow=True)
        self.assertContains(r, "Ripristina com")
        foto = TrainingSnapshot.objects.get()

        r = self.client.post(url, {"azione": "ripristina_foto", "foto_id": foto.pk}, follow=True)

        self.assertContains(r, "Ripristinata il")
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")


class PrimaDopoTests(AccorpaCorsiDoppiTests):
    """Prima di accorpare si vede corso per corso cosa succede: edizioni e completamenti annullati."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.core.cache import cache

        super().setUp()
        cache.clear()
        self.user = get_user_model().objects.create_superuser("acc_pd", "p@d.t", "pwd12345")
        self.client.force_login(self.user)

    def test_esito_porta_edizioni_e_annullati_per_corso(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=False)

        d = r["dettaglio"][0]
        self.assertEqual((d["da"], d["titolo_da"], d["a"]), ("900", "Corso Gestionale", "100"))
        codici = {e["codice"]: e for e in d["edizioni"]}
        self.assertEqual(set(codici), {"900-20230526", "900-20230526-1"})
        self.assertEqual(codici["900-20230526-1"]["era"], "900")
        self.assertEqual(codici["900-20230526"]["era"], "100")
        self.assertEqual(sum(e["annullata"] for e in d["edizioni"]), 1)
        self.assertEqual(len(r["annullati_righe"]), 1)
        a = r["annullati_righe"][0]
        self.assertEqual((a["corso"], a["era"], a["data"]), ("100", "900", "26/05/2023"))
        self.assertNotEqual(a["edizione"], a["resta_edizione"])
        import json
        json.dumps(r)  # va in cache: deve restare serializzabile

    def test_pagina_mostra_prima_dopo_ed_excel(self):
        from io import BytesIO

        from django.urls import reverse
        from openpyxl import load_workbook

        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        url = reverse("anagrafica:formazione_integrita")
        with patch("anagrafica.exports_hr._nomi_legacy", return_value={1: "Rossi Mario"}):
            r = self.client.post(url, {"azione": "accorpa_prova"}, follow=True)
            self.assertContains(r, "Corso per corso: prima → dopo")
            self.assertContains(r, "900-20230526-1")
            self.assertContains(r, "Rossi Mario")
            self.assertContains(r, "Scarica Excel prima → dopo")
            x = self.client.get(url + "?scarica=accorpa")
        self.assertEqual(x.status_code, 200)
        wb = load_workbook(BytesIO(x.content))
        self.assertEqual(wb.sheetnames, ["Riepilogo", "Corsi", "Edizioni", "Completamenti annullati",
                                         "Da sistemare a mano"])
        self.assertEqual(wb["Corsi"]["A2"].value, "900")
        self.assertEqual(wb["Completamenti annullati"]["C2"].value, "Rossi Mario")
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")

    def test_excel_senza_prova_rimanda_alla_pagina(self):
        from django.urls import reverse

        r = self.client.get(reverse("anagrafica:formazione_integrita") + "?scarica=accorpa")
        self.assertEqual(r.status_code, 302)
