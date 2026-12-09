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
        vicina = date(2023, 6, 15)  # 20 giorni dopo: la stessa partecipazione scritta due volte?
        gs_2 = TrainingSession.objects.create(corso=self.g, codice_sessione="900-20230615", stato="COMPLETATA",
                                              data_inizio=vicina, data_fine=vicina)
        self.gs.delete()
        self._iscritto(gs_2, 1, data=vicina)
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=True)

        self.assertEqual(r["record_annullati"], 0)
        self.assertTrue(any("date a meno di" in x["cosa"] for x in r["da_controllare"]))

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

class SeparaEDecisioniTests(AccorpaCorsiDoppiTests):
    """«Tieni separato» riporta le copie nel corso del gestionale; si esegue solo il deciso."""

    def test_separa_riporta_le_copie_e_annulla_i_doppi(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        solo_g = self._iscritto(self.gs, 2)

        r = accorpa_corsi_doppi(commit=True, scelte={self.h.pk: "SEPARA"})

        self.assertEqual((r["coppie"], r["corsi_separati"], r["corsi_archiviati"]), (1, 1, 0))
        self.h.refresh_from_db()
        self.gs.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")
        self.assertEqual(self.gs.corso_id, self.h.pk)
        solo_g.refresh_from_db()
        self.assertEqual(solo_g.corso_id, self.h.pk)
        self.assertEqual(TrainingEmployeeRecord.objects.filter(corso=self.h, legacy_anagrafica_id=1).count(), 1)
        annullato = TrainingEmployeeRecord.tutti.get(annullato_il__isnull=False)
        self.assertIn("tornano nel corso 900", annullato.annullato_motivo)
        self.assertFalse(TrainingSession.objects.filter(corso=self.g, codice_sessione__startswith="900-").exists())
        self.assertEqual(conta_corsi_doppi(), 0)

    def test_si_esegue_solo_la_coppia_decisa(self):
        h2 = TrainingCourse.objects.create(piano=self.piano, codice="901", titolo="Altro",
                                           durata_ore_teorica=4, stato="ATTIVO", is_active=True)
        TrainingSession.objects.create(corso=self.g, codice_sessione="901-20230526", stato="COMPLETATA",
                                       data_inizio=D, data_fine=D)
        TrainingSession.objects.create(corso=h2, codice_sessione="901-20230526-1", stato="COMPLETATA",
                                       data_inizio=D, data_fine=D)
        self.assertEqual(conta_corsi_doppi(), 2)

        accorpa_corsi_doppi(commit=True, scelte={self.h.pk: "ACCORPA"})

        self.h.refresh_from_db()
        h2.refresh_from_db()
        self.assertEqual((self.h.stato, h2.stato), ("ARCHIVIATO", "ATTIVO"))
        self.assertEqual(conta_corsi_doppi(), 1)

    def test_righe_attestati_da_cartella_passano_al_corso_e_tornano_col_ripristino(self):
        from anagrafica.models import AttestatiCartellaLotto, AttestatiCartellaRegola, AttestatiCartellaRiga
        from anagrafica.models_formazione import TrainingAccorpaDecisione, TrainingSnapshot
        from anagrafica.services.formazione_accorpa import ripristina_snapshot

        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        lotto = AttestatiCartellaLotto.objects.create(cartella="\\\\srv\\corsi", stato="DA_VERIFICARE")
        riga = AttestatiCartellaRiga.objects.create(
            lotto=lotto, percorso="Corso/Rossi.pdf", sha256="a" * 64, tipo_documento="ATTESTATO",
            legacy_anagrafica_id=1, corso=self.h, data_completamento=D, esito="CREA")
        regola = AttestatiCartellaRegola.objects.create(testo="Corso", corso=self.h)
        TrainingAccorpaDecisione.objects.create(corso_doppio=self.h, corso_raggruppato=self.g, scelta="ACCORPA")

        r = accorpa_corsi_doppi(commit=True, scelte={self.h.pk: "ACCORPA"})

        riga.refresh_from_db()
        regola.refresh_from_db()
        self.assertEqual((riga.corso_id, regola.corso_id), (self.g.pk, self.g.pk))
        self.assertEqual(r["attestati_spostati"], 1)
        self.assertEqual(riga.esito, "COLLEGA")  # il completamento c'è già nel corso raggruppato
        self.assertIsNotNone(TrainingAccorpaDecisione.objects.get().eseguita_il)

        ripristina_snapshot(TrainingSnapshot.objects.get())

        riga.refresh_from_db()
        self.assertEqual(riga.corso_id, self.h.pk)
        self.assertIsNone(TrainingAccorpaDecisione.objects.get().eseguita_il)


class PropostaTests(TestCase):
    def test_proposte_dai_titoli(self):
        from anagrafica.services.formazione_accorpa import proposta

        self.assertEqual(proposta("CALYPSO BASE", "Calypso base")[:2], ("ACCORPA", "uguale"))
        self.assertEqual(proposta("Formazione Reparto Imballaggio", "Imballaggio")[:2], ("ACCORPA", "simile"))
        self.assertEqual(proposta("OPERATIVITA' PROVA PRESSIONE", "Lavaggio Condotti")[0], "SEPARA")
        self.assertEqual(proposta("ISO 27001:2022 Risk Management", "ISO 27005:2022 Risk Management")[0], "")
        self.assertEqual(proposta("Formazione Sicurezza Accordo Stato Regioni ASR", "Corso Aggiornamento ASR")[0], "SEPARA")
        self.assertEqual(proposta("STRUMENTI DI CONTROLLO E GRIGLIE", "Taratura Strumenti", 18)[0], "ACCORPA")

    def test_proposte_affinate(self):
        from anagrafica.services.formazione_accorpa import parole_famiglia, proposta

        # Stesso corso con nomi diversi: il recurrent PART 145 è HF + FOD + PdQ.
        self.assertEqual(proposta("Corso Recurrent (HF. FOD. PdQ)", "Recurrent Training PART 145")[0], "ACCORPA")
        # Stesso corso di un altro anno: diventa un'edizione del raggruppato.
        sc, cl, mot = proposta("Sessioni formative per NC anno 2026", "Sessioni formative per NC Anno 2025")
        self.assertEqual((sc, cl), ("ACCORPA", "simile"))
        self.assertIn("altro anno", mot)
        self.assertEqual(proposta("Parità di Genere UNI PdR 125:2022", "Formazione UNI PdR 125")[0], "ACCORPA")
        # Famiglia del raggruppato: «griglie» e «controllo» ricorrono nei fratelli.
        fratelli = ["STRUMENTI DI CONTROLLO", "STRUMENTI DI CONTROLLO E GRIGLIE", "Griglie. Strumenti di Controllo",
                    "USO STRUMENTI DI CONTROLLO E GRIGLIE", "APPLICAZIONE GRIGLIE DI CONTROLLO", "STRUMENTI DI MISURA"]
        fam = parole_famiglia(fratelli)
        self.assertTrue({"strumenti", "controllo", "griglie"} <= fam)
        self.assertEqual(proposta("APPLICAZIONE GRIGLIE DI CONTROLLO", "Taratura Strumenti", 18, fam)[0], "ACCORPA")
        # Senza parole in comune né famiglia resta «diverso».
        self.assertEqual(proposta("Prova Pressione", "Lavaggio Condotti", 8, fam)[0], "SEPARA")


class PaginaCorsiDoppiTests(AccorpaCorsiDoppiTests):
    """Pagina «Corsi doppi»: elenco, scheda laterale prima → dopo, decisione, esecuzione, ripristino."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.core.cache import cache

        super().setUp()
        cache.clear()
        self.user = get_user_model().objects.create_superuser("acc_cd", "c@d.t", "pwd12345")
        self.client.force_login(self.user)

    def _doppio(self):
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)

    def _url(self, *a):
        from django.urls import reverse

        return reverse("anagrafica:formazione_corsi_doppi" + ("_scheda" if a else ""), args=a)

    def test_elenco_e_scheda_con_le_due_scelte(self):
        self._doppio()
        r = self.client.get(self._url())
        self.assertContains(r, "Corsi doppi")
        self.assertContains(r, "Corso Gestionale")
        self.assertContains(r, "Da decidere")
        with patch("anagrafica.exports_hr._nomi_legacy", return_value={1: "Rossi Mario"}):
            s = self.client.get(self._url(self.h.pk), HTTP_X_REQUESTED_WITH="fetch")
        self.assertContains(s, "Se accorpi")
        self.assertContains(s, "Se tieni separato")
        self.assertContains(s, "900-20230526-1")
        self.assertContains(s, "Rossi Mario")
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")  # la scheda non modifica niente
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 2)

    def test_scheda_effetti_sugli_iscritti_persona_per_persona(self):
        """n.65-66: per ogni persona i completamenti oggi → dopo e cosa cambia, dalla prova vera."""
        self._doppio()
        self._iscritto(self.hs, 2)  # solo nel corso del gestionale: si sposta, non perde niente
        r = accorpa_corsi_doppi(commit=False, scelte={self.h.pk: "ACCORPA"})
        persone = {p["legacy_id"]: p for p in r["dettaglio"][0]["persone"]}
        self.assertEqual(set(persone), {1, 2})
        self.assertEqual(persone[1]["annullati"], 1)
        self.assertIn("annullato", [x["esito"] for x in persone[1]["righe"]])
        self.assertIn("da 2 a 1 completamento validi", persone[1]["effetto"][0])
        self.assertEqual([x["esito"] for x in persone[2]["righe"]], ["spostato"])
        self.assertIn("nessun completamento perso", persone[2]["effetto"][0])
        self.assertIn("passa in 100 · ed. 900-20230526 · 26/05/2023", persone[2]["righe"][0]["dopo"])
        with patch("anagrafica.exports_hr._nomi_legacy", return_value={1: "Rossi Mario", 2: "Bianchi Anna"}):
            s = self.client.get(self._url(self.h.pk), HTTP_X_REQUESTED_WITH="fetch")
        self.assertContains(s, "Effetti sugli iscritti, persona per persona")
        self.assertContains(s, "Bianchi Anna")
        self.assertContains(s, "annullato: è un doppione")
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 3)  # la scheda non scrive niente

    def test_decidi_prova_esegui_ripristina(self):
        self._doppio()
        from anagrafica.models_formazione import TrainingAccorpaDecisione, TrainingSnapshot

        r = self.client.post(self._url(), {"azione": "esegui"}, follow=True)
        self.assertContains(r, "Nessuna decisione confermata")
        self.client.post(self._url(), {"azione": "decidi", "corso": self.h.pk, "scelta": "SEPARA", "nota": "corso diverso"})
        d = TrainingAccorpaDecisione.objects.get()
        self.assertEqual((d.scelta, d.corso_raggruppato_id, d.nota), ("SEPARA", self.g.pk, "corso diverso"))

        r = self.client.post(self._url(), {"azione": "prova"}, follow=True)
        self.assertContains(r, "Esito della prova")
        self.h.refresh_from_db()
        self.assertEqual(TrainingSession.objects.filter(corso=self.h).count(), 1)
        x = self.client.get(self._url() + "?scarica=esito")
        self.assertEqual(x.status_code, 200)

        r = self.client.post(self._url(), {"azione": "esegui"}, follow=True)
        self.assertContains(r, "Decisioni eseguite")
        self.assertEqual(TrainingSession.objects.filter(corso=self.h).count(), 2)
        foto = TrainingSnapshot.objects.get()
        r = self.client.post(self._url(), {"azione": "foto_ripristina", "foto": foto.pk}, follow=True)
        self.assertContains(r, "Ripristinata il")
        self.assertEqual(TrainingSession.objects.filter(corso=self.h).count(), 1)

    def test_conferma_uguali_e_torna_da_decidere(self):
        self._doppio()
        from anagrafica.models_formazione import TrainingAccorpaDecisione

        self.g.titolo = "Corso Gestionale"
        self.g.save(update_fields=["titolo"])
        self.client.post(self._url(), {"azione": "conferma_uguali"})
        self.assertEqual(TrainingAccorpaDecisione.objects.get().scelta, "ACCORPA")
        self.client.post(self._url(), {"azione": "decidi", "corso": self.h.pk, "scelta": ""})
        self.assertFalse(TrainingAccorpaDecisione.objects.exists())

    def test_integrita_rimanda_alla_pagina(self):
        self._doppio()
        from django.urls import reverse

        r = self.client.get(reverse("anagrafica:formazione_integrita"))
        self.assertContains(r, "Apri «Corsi doppi»")


class FotoPerCoppiaTests(AccorpaCorsiDoppiTests):
    """Una foto per coppia: si ripristina una sola coppia, o un giro; le foto dopo che toccano
    le stesse righe si ripristinano insieme."""

    def _seconda_coppia(self, codice="901", g=None):
        g = g or self.g
        h2 = TrainingCourse.objects.create(piano=self.piano, codice=codice, titolo="Altro " + codice,
                                           durata_ore_teorica=4, stato="ATTIVO", is_active=True)
        gs2 = TrainingSession.objects.create(corso=g, codice_sessione=f"{codice}-20230601", stato="COMPLETATA",
                                             data_inizio=date(2023, 6, 1), data_fine=date(2023, 6, 1))
        hs2 = TrainingSession.objects.create(corso=h2, codice_sessione=f"{codice}-20230601-1", stato="COMPLETATA",
                                             data_inizio=date(2023, 6, 1), data_fine=date(2023, 6, 1))
        self._iscritto(gs2, 5, data=date(2023, 6, 1))
        self._iscritto(hs2, 5, data=date(2023, 6, 1))
        return h2

    def test_un_giro_due_foto_si_ripristina_una_coppia_sola(self):
        from anagrafica.models_formazione import TrainingSnapshot
        from anagrafica.services import formazione_foto as ff

        g2 = TrainingCourse.objects.create(piano=self.piano, codice="200", titolo="Altro raggruppato",
                                           durata_ore_teorica=4, stato="ATTIVO", is_active=True)
        h2 = self._seconda_coppia(g=g2)
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        r = accorpa_corsi_doppi(commit=True, scelte={self.h.pk: "ACCORPA", h2.pk: "SEPARA"})
        foto = list(TrainingSnapshot.objects.order_by("pk"))
        self.assertEqual(len(foto), 2)
        self.assertEqual({f.giro for f in foto}, {r["giro"]})
        f_h = next(f for f in foto if f.corso_doppio_id == self.h.pk)

        self.assertEqual([x.pk for x in ff.chiusura([f_h.pk])], [f_h.pk])  # righe diverse: nessuna in più
        ff.ripristina([f_h.pk])

        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ATTIVO")
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=1).count(), 2)
        self.assertFalse(TrainingSession.objects.filter(corso=g2, codice_sessione__startswith="901-").exists())

    def test_foto_dopo_sulle_stesse_righe_si_ripristina_insieme(self):
        from django.urls import reverse

        from anagrafica.models_formazione import TrainingSnapshot

        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        h2 = self._seconda_coppia()  # stesso corso raggruppato
        accorpa_corsi_doppi(commit=True, scelte={self.h.pk: "ACCORPA"})
        accorpa_corsi_doppi(commit=True, scelte={h2.pk: "ACCORPA"})
        prima, dopo = TrainingSnapshot.objects.order_by("pk")
        self.assertNotEqual(prima.giro, dopo.giro)

        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_superuser("foto_u", "f@u.t", "x"))
        url = reverse("anagrafica:formazione_corsi_doppi")
        r = self.client.post(url, {"azione": "foto_ripristina", "foto": prima.pk})
        self.assertIn(f"ripristino={dopo.pk},{prima.pk}", r["Location"])
        pagina = self.client.get(r["Location"].split("#")[0])
        self.assertContains(pagina, "vanno ripristinate 2 foto")
        self.h.refresh_from_db()
        self.assertEqual(self.h.stato, "ARCHIVIATO")  # niente ancora

        self.client.post(url, {"azione": "foto_conferma", "foto": [dopo.pk, prima.pk]})

        self.h.refresh_from_db()
        h2.refresh_from_db()
        self.assertEqual((self.h.stato, h2.stato), ("ATTIVO", "ATTIVO"))
        self.assertEqual(TrainingSnapshot.objects.filter(ripristinato_il__isnull=True).count(), 0)


class PortaDietroTests(AccorpaCorsiDoppiTests):
    """«Accorpa» porta nel raggruppato le edizioni con lezioni e presenze, unisce le edizioni dello
    stesso giorno e sposta i contenuti del corso; le date lontane sono rinnovi veri."""

    def test_edizioni_dello_stesso_giorno_si_uniscono_con_lezioni_e_presenze(self):
        from datetime import time

        from anagrafica.models_formazione import TrainingLesson, TrainingLessonAttendance

        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)
        solo_h = self._iscritto(self.hs, 2)  # solo nell'edizione del gestionale
        l_g = TrainingLesson.objects.create(sessione=self.gs, numero=1, data=D, ora_inizio=time(8), ora_fine=time(12),
                                            argomento="Mattina")
        TrainingLessonAttendance.objects.create(lezione=l_g, legacy_anagrafica_id=1)
        l_h1 = TrainingLesson.objects.create(sessione=self.hs, numero=1, data=D, ora_inizio=time(8), ora_fine=time(12),
                                             argomento="Mattina")
        TrainingLessonAttendance.objects.create(lezione=l_h1, legacy_anagrafica_id=1)
        TrainingLessonAttendance.objects.create(lezione=l_h1, legacy_anagrafica_id=2)
        l_h2 = TrainingLesson.objects.create(sessione=self.hs, numero=2, data=date(2023, 5, 27), ora_inizio=time(8),
                                             ora_fine=time(12), argomento="Secondo giorno")

        r = accorpa_corsi_doppi(commit=True)

        # tenuta = quella con più presenze (l'edizione del gestionale, 2 contro 1)
        self.hs.refresh_from_db()
        self.gs.refresh_from_db()
        tenuta, altra = (self.hs, self.gs) if self.hs.stato != "ANNULLATA" else (self.gs, self.hs)
        self.assertEqual(altra.stato, "ANNULLATA")
        self.assertEqual(tenuta.corso_id, self.g.pk)
        self.assertEqual(TrainingLesson.objects.filter(sessione=tenuta).count(), 2)
        self.assertEqual(set(TrainingLessonAttendance.objects.filter(lezione__sessione=tenuta)
                             .values_list("legacy_anagrafica_id", flat=True)), {1, 2})
        solo_h.refresh_from_db()
        self.assertEqual(solo_h.sessione_id, tenuta.pk)
        self.assertEqual(TrainingEmployeeRecord.objects.filter(corso=self.g).count(), 2)
        dett = r["dettaglio"][0]["edizioni"]
        self.assertTrue(any("Unita a" in e["esito"] for e in dett))
        self.assertTrue(all("lezioni" in e for e in dett))
        del l_h2

    def test_contenuti_del_corso_passano_al_raggruppato(self):
        from anagrafica.models_formazione import TrainingCourseArgomento

        TrainingCourseArgomento.objects.create(corso=self.h, ordine=1, argomento="Uso in sicurezza")
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=True)

        self.assertEqual(TrainingCourseArgomento.objects.get().corso_id, self.g.pk)
        self.assertEqual(r["dettaglio"][0]["contenuti"][0]["spostati"], 1)

    def test_date_lontane_sono_rinnovi_veri(self):
        s2 = TrainingSession.objects.create(corso=self.g, codice_sessione="900-20250526", stato="COMPLETATA",
                                            data_inizio=date(2025, 5, 26), data_fine=date(2025, 5, 26))
        self._iscritto(self.gs, 1)
        self._iscritto(s2, 1, data=date(2025, 5, 26))
        self._iscritto(self.hs, 1)

        r = accorpa_corsi_doppi(commit=False)

        self.assertEqual(r["da_controllare"], [])
        self.assertEqual(r["ripetizioni_vere"], 1)

    def test_foto_e_ripristino_riportano_lezioni_e_contenuti(self):
        from datetime import time

        from anagrafica.models_formazione import TrainingCourseArgomento, TrainingLesson, TrainingSnapshot
        from anagrafica.services.formazione_foto import ripristina

        TrainingCourseArgomento.objects.create(corso=self.h, ordine=1, argomento="Programma")
        self._iscritto(self.gs, 1)
        self._iscritto(self.hs, 2)
        TrainingLesson.objects.create(sessione=self.hs, numero=1, data=D, ora_inizio=time(8), ora_fine=time(12),
                                      argomento="Solo H")
        accorpa_corsi_doppi(commit=True)
        ripristina([TrainingSnapshot.objects.get().pk])

        self.assertEqual(TrainingCourseArgomento.objects.get().corso_id, self.h.pk)
        self.hs.refresh_from_db()
        self.assertEqual((self.hs.corso_id, self.hs.stato), (self.h.pk, "COMPLETATA"))
        self.assertEqual(TrainingLesson.objects.get(argomento="Solo H").sessione_id, self.hs.pk)
