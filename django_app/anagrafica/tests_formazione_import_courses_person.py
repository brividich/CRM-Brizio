"""Test per l'import courses-person.xlsx (services.formazione_import.import_courses_person).

Copre in particolare l'accoppiamento per titolo: nel gestionale il "Codice
corso" e' per-edizione (cambia di anno in anno anche per un corso ricorrente),
quindi un titolo gia' a catalogo con un codice diverso deve accoppiarsi al
TrainingCourse esistente invece di duplicarlo.
"""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import TestCase

from anagrafica.models_formazione import TrainingCourse, TrainingPlan
from anagrafica.services import formazione_import as svc

LEGACY_ID_ROSSI = 501


def _fake_indexes():
    return ({"ROSSI MARIO": LEGACY_ID_ROSSI}, {})


def _row(codice_corso, corso, piano="NOVICROM", inizio=date(2026, 3, 1), fine=date(2026, 3, 1)):
    return {
        "Iscritto": "ROSSI MARIO",
        "Codice fiscale": "RSSMRA80A01H501Z",
        "Piano formativo": piano,
        "Codice corso": codice_corso,
        "Corso": corso,
        "Modalità di erogazione": "AULA",
        "Luogo del corso": "Sede centrale",
        "Sede": "",
        "Durata (ore)": 4,
        "Frequenza": 4,
        "Ore partecipate (%)": 100,
        "Inizio corso": inizio,
        "Fine corso": fine,
        "Ha partecipato al corso ?": "Si",
        "Ha superato il corso ?": "Si",
    }


class ImportCoursesPersonAccoppiamentoTitoloTests(TestCase):
    def setUp(self):
        self.piano = TrainingPlan.objects.create(
            nome="NOVICROM", codice="P-NOVICROM", categoria="CONSIGLIATA",
            stato="ATTIVO", is_active=True,
        )
        self.corso_esistente = TrainingCourse.objects.create(
            piano=self.piano, codice="888", titolo="Corso Ricorrente",
            durata_ore_teorica=4, stato="ATTIVO", is_active=True,
        )

    def _run(self, rows, commit: bool) -> dict:
        with patch.object(svc, "_read_rows", return_value=rows), \
             patch.object(svc, "_build_lookup_indexes", side_effect=_fake_indexes):
            return svc.import_courses_person("finto.xlsx", commit=commit)

    def test_codice_nuovo_stesso_titolo_si_accoppia_non_duplica(self):
        rows = [_row("999", "Corso Ricorrente")]

        report = self._run(rows, commit=True)

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["corsi_created"], 0)
        self.assertEqual(report["corsi_accoppiati_per_titolo"], 1)
        self.assertEqual(TrainingCourse.objects.count(), 1)  # nessun corso nuovo

        sessione = self.corso_esistente.sessioni.get(data_inizio=date(2026, 3, 1))
        self.assertEqual(sessione.corso_id, self.corso_esistente.pk)

    def test_titolo_ripetuto_nella_stessa_run_si_accoppia_al_primo(self):
        rows = [
            _row("777", "Corso Mai Visto"),
            _row("776", "Corso Mai Visto", inizio=date(2026, 4, 1), fine=date(2026, 4, 1)),
        ]

        report = self._run(rows, commit=True)

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["corsi_created"], 1)
        self.assertEqual(report["corsi_accoppiati_per_titolo"], 1)
        self.assertEqual(
            TrainingCourse.objects.filter(titolo="Corso Mai Visto").count(), 1
        )

    def test_titolo_diverso_crea_corso_nuovo(self):
        rows = [_row("999", "Corso Del Tutto Diverso")]

        report = self._run(rows, commit=True)

        self.assertEqual(report["corsi_created"], 1)
        self.assertEqual(report["corsi_accoppiati_per_titolo"], 0)
        self.assertEqual(TrainingCourse.objects.count(), 2)

    def test_dry_run_non_scrive_nulla_ma_conta_accoppiamento(self):
        rows = [_row("999", "Corso Ricorrente")]

        report = self._run(rows, commit=False)

        self.assertEqual(report["corsi_accoppiati_per_titolo"], 1)
        self.assertEqual(report["corsi_created"], 0)
        self.assertEqual(TrainingCourse.objects.count(), 1)  # invariato, era gia' 1 dal setUp


def _riga_lezione():
    return {
        "Iscritto": "ROSSI MARIO", "Codice fiscale": "", "Codice corso": "26054",
        "Corso": "Corso Del Gestionale", "Inizio corso": date(2026, 3, 1),
        "Data": date(2026, 3, 1), "Nome lezione": "Prima lezione",
        "Ha partecipato alla lezione?": "Si", "Ore frequentate": 4,
        "Ora di inizio": "09:00", "Ora di fine": "13:00",
    }


class ImportCodiceOccupatoDaAltroCorsoTests(TestCase):
    """Gestionale e HUB numerano in modo indipendente: lo stesso codice può
    indicare due corsi diversi. Il solo codice non basta ad agganciare la riga."""

    def setUp(self):
        self.piano = TrainingPlan.objects.create(
            nome="NOVICROM", codice="P-NOVICROM", categoria="CONSIGLIATA",
            stato="ATTIVO", is_active=True,
        )
        self.corso_hub = TrainingCourse.objects.create(
            piano=self.piano, codice="26054", titolo="Corso Nato Nel Portale",
            durata_ore_teorica=2, stato="ATTIVO", is_active=True,
        )

    def _corso(self, codice, titolo):
        return TrainingCourse.objects.create(
            piano=self.piano, codice=codice, titolo=titolo,
            durata_ore_teorica=1, stato="ATTIVO", is_active=True,
        )

    def _run(self, rows, commit=True, mappa=None) -> dict:
        with patch.object(svc, "_read_rows", return_value=rows), \
             patch.object(svc, "_build_lookup_indexes", side_effect=_fake_indexes):
            return svc.import_courses_person("finto.xlsx", commit=commit, mappa_codici=mappa)

    def _run_lezioni(self, rows, commit=True, mappa=None) -> dict:
        with patch.object(svc, "_read_rows", return_value=rows), \
             patch.object(svc, "_build_lookup_indexes", side_effect=_fake_indexes):
            return svc.import_lezioni_presenze("finto.xlsx", commit=commit, mappa_codici=mappa)

    def test_titolo_a_catalogo_con_altro_codice_vince_sul_codice_occupato(self):
        altro = self._corso("P-ALTRO-1", "Corso Del Gestionale")

        report = self._run([_row("26054", "Corso Del Gestionale")])

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["corsi_accoppiati_per_titolo"], 1)
        self.assertEqual(altro.sessioni.count(), 1)
        self.assertEqual(self.corso_hub.sessioni.count(), 0)  # il corso con lo stesso codice non è toccato

    def test_codice_occupato_e_titolo_sconosciuto_blocca_le_righe(self):
        for commit in (False, True):
            report = self._run([_row("26054", "Corso Del Gestionale")], commit=commit)

            self.assertEqual(report["righe_collisione_codice"], 1)
            self.assertEqual(len(report["errors"]), 1)
            self.assertIn("26054", report["errors"][0])
            self.assertEqual(report["iscrizioni_created"], 0)
        self.assertEqual(TrainingCourse.objects.count(), 1)
        self.assertEqual(self.corso_hub.sessioni.count(), 0)

    def test_mappa_sposta_il_corso_su_un_codice_libero(self):
        report = self._run([_row("26054", "Corso Del Gestionale")], mappa={"26054": "26079"})

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["corsi_created"], 1)
        nuovo = TrainingCourse.objects.get(codice="26079")
        self.assertEqual(nuovo.titolo, "Corso Del Gestionale")
        self.assertEqual(nuovo.sessioni.count(), 1)
        self.assertEqual(self.corso_hub.sessioni.count(), 0)

    def test_mappa_sullo_stesso_codice_conferma_che_e_lo_stesso_corso(self):
        report = self._run([_row("26054", "Titolo Vecchio Del Gestionale")], mappa={"26054": "26054"})

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["corsi_da_mappa"], 1)
        self.assertEqual(self.corso_hub.sessioni.count(), 1)

    def test_titolo_ritoccato_ma_edizione_gia_presente_resta_lo_stesso_corso(self):
        from anagrafica.models_formazione import TrainingSession

        TrainingSession.objects.create(
            corso=self.corso_hub, codice_sessione="26054-20260301", stato="COMPLETATA",
            modalita="IN_SEDE", data_inizio=date(2026, 3, 1), data_fine=date(2026, 3, 1),
        )

        report = self._run([_row("26054", "Titolo Vecchio Del Gestionale")])

        self.assertEqual(report["errors"], [])
        self.assertEqual(self.corso_hub.sessioni.count(), 1)
        self.assertEqual(report["iscrizioni_created"], 1)

    def test_secondo_giro_non_riscrive_le_iscrizioni_identiche(self):
        rows = [_row("999", "Corso Nuovo")]
        self._run(rows)

        for commit in (False, True):
            report = self._run(rows, commit=commit)
            self.assertEqual(report["iscrizioni_created"], 0)
            self.assertEqual(report["iscrizioni_updated"], 0)
            self.assertEqual(report["iscrizioni_invariate"], 1)
            self.assertEqual(report["record_created"], 0)

    def test_riga_senza_data_di_inizio_non_e_contata_come_iscrizione(self):
        for commit in (False, True):
            report = self._run([_row("999", "Corso Nuovo", inizio=None, fine=None)], commit=commit)

            self.assertEqual(report["righe_senza_data"], 1)
            self.assertEqual(report["iscrizioni_created"], 0)

    def test_titolo_nuovo_con_piu_codici_nasce_col_codice_piu_basso(self):
        rows = [
            _row("778", "Affiancamento"),
            _row("777", "Affiancamento", inizio=date(2026, 4, 1), fine=date(2026, 4, 1)),
        ]

        self._run(rows)

        corso = TrainingCourse.objects.get(titolo="Affiancamento")
        self.assertEqual(corso.codice, "777")
        self.assertEqual(corso.sessioni.count(), 2)

    def test_contatore_dell_anno_sale_oltre_l_ultimo_codice_del_gestionale(self):
        from anagrafica.models_formazione import TrainingCourseCodeCounter
        from anagrafica.services import formazione_numerazione as num

        anno = num.anno_corrente()
        yy = f"{anno % 100:02d}"
        TrainingCourseCodeCounter.objects.create(anno=anno, ultimo=54)
        # Il codice più alto è accorpato per titolo: resta libero ma va comunque saltato.
        self._corso("415", "Corso Ricorrente")
        rows = [_row(f"{yy}078", "Corso Ricorrente"), _row("23001", "Corso Vecchio")]

        dry = self._run(rows, commit=False)
        self.assertIn("54 → 78", dry["contatore_codici"])
        self.assertEqual(TrainingCourseCodeCounter.objects.get(anno=anno).ultimo, 54)

        self._run(rows)
        self.assertEqual(TrainingCourseCodeCounter.objects.get(anno=anno).ultimo, 78)
        self.assertEqual(num.anteprima_codice_corso(anno), f"{yy}079")

    def test_lezioni_seguono_la_stessa_risoluzione_del_corso(self):
        from anagrafica.models_formazione import TrainingLesson, TrainingLessonAttendance

        altro = self._corso("P-ALTRO-1", "Corso Del Gestionale")
        self._run([_row("26054", "Corso Del Gestionale")])

        dry = self._run_lezioni([_riga_lezione(), _riga_lezione()], commit=False)
        self.assertEqual(dry["lezioni_created"], 1)  # contata una volta, non a ogni riga
        self.assertEqual(TrainingLesson.objects.count(), 0)

        report = self._run_lezioni([_riga_lezione()])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["presenze_created"], 1)
        lezione = TrainingLesson.objects.get()
        self.assertEqual(lezione.sessione.corso_id, altro.pk)
        self.assertEqual(TrainingLessonAttendance.objects.count(), 1)

        bis = self._run_lezioni([_riga_lezione()])
        self.assertEqual(bis["lezioni_created"], 0)
        self.assertEqual(bis["presenze_invariate"], 1)

    def test_edizione_con_fine_prima_dell_inizio_nasce_di_un_giorno(self):
        report = self._run([_row("999", "Corso Nuovo", inizio=date(2018, 11, 12), fine=date(2018, 2, 28))])

        self.assertEqual(report["righe_in_errore"], 0)
        corso = TrainingCourse.objects.get(codice="999")
        sessione = corso.sessioni.get()
        self.assertEqual(sessione.data_fine, date(2018, 11, 12))
        self.assertTrue(any("prima dell'inizio" in w for w in report["warnings"]))

    def test_errore_su_una_riga_non_rompe_le_altre_e_annulla_tutto(self):
        from anagrafica.models_formazione import TrainingEnrollment, TrainingSession

        rows = [
            _row("901", "Corso Uno"),
            _row("902", "Corso Due", inizio=date(2026, 4, 1), fine=date(2026, 4, 1)),
            _row("903", "Corso Tre", inizio=date(2026, 5, 1), fine=date(2026, 5, 1)),
        ]
        originale = svc._lookup_legacy_id
        chiamate = {"n": 0}

        def _lookup_che_rompe(*args, **kwargs):
            chiamate["n"] += 1
            if chiamate["n"] == 2:
                # Errore vero del database, come l'edizione rifiutata dal vincolo.
                TrainingSession.objects.create(
                    corso=self.corso_hub, codice_sessione="ROTTA", modalita="IN_SEDE",
                    data_inizio=date(2026, 2, 2), data_fine=date(2026, 1, 1),
                )
            return originale(*args, **kwargs)

        with patch.object(svc, "_lookup_legacy_id", side_effect=_lookup_che_rompe):
            report = self._run(rows)

        self.assertEqual(report["righe_in_errore"], 1)
        self.assertIn("IntegrityError", report["errors"][1])
        self.assertTrue(report["annullato"])
        self.assertIn("IMPORT ANNULLATO", report["errors"][0])
        # La terza riga è stata elaborata (niente errori a catena)...
        self.assertEqual(report["iscrizioni_created"], 2)
        # ...ma con una riga in errore non resta scritto nulla.
        self.assertFalse(TrainingCourse.objects.filter(codice__in=["901", "903"]).exists())
        self.assertEqual(TrainingEnrollment.objects.count(), 0)

    def test_completamento_gia_registrato_con_altra_data_resta_quello_dell_hub(self):
        from anagrafica.models_formazione import TrainingEmployeeRecord, TrainingEnrollment

        # Primo giro: completamento al 7 agosto.
        self._run([_row("999", "Corso Nuovo", inizio=date(2026, 6, 3), fine=date(2026, 8, 7))])
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 1)
        # Nel gestionale la fine è poi slittata al 4 settembre.
        rows = [_row("999", "Corso Nuovo", inizio=date(2026, 6, 3), fine=date(2026, 9, 4))]

        dry = self._run(rows, commit=False)
        self.assertEqual(dry["record_created"], 0)
        self.assertEqual(dry["completamenti_altra_data"], 1)

        report = self._run(rows)

        self.assertEqual(report["righe_in_errore"], 0)
        self.assertNotIn("annullato", report)
        self.assertEqual(report["completamenti_altra_data"], 1)
        self.assertEqual(report["iscrizioni_invariate"], 1)
        rec = TrainingEmployeeRecord.objects.get()
        self.assertEqual(rec.data_completamento, date(2026, 8, 7))
        self.assertEqual(TrainingEnrollment.objects.get().data_completamento, date(2026, 8, 7))
        self.assertTrue(any("tenuta la data dell'HUB" in w for w in report["warnings"]))

    def test_completamenti_doppi_storici_non_fanno_fallire_la_riga(self):
        from anagrafica.models_formazione import TrainingEmployeeRecord

        corso = self._corso("998", "Corso Storico")
        for _ in range(2):
            TrainingEmployeeRecord.objects.create(
                corso=corso, legacy_anagrafica_id=LEGACY_ID_ROSSI,
                data_completamento=date(2026, 3, 1), idoneo=True,
            )

        report = self._run([_row("998", "Corso Storico")])

        self.assertEqual(report["righe_in_errore"], 0)
        self.assertEqual(report["record_created"], 0)
        self.assertEqual(TrainingEmployeeRecord.objects.filter(corso=corso).count(), 2)

    def test_lezioni_su_codice_occupato_da_altro_corso_si_fermano(self):
        report = self._run_lezioni([_riga_lezione(), _riga_lezione()])

        self.assertEqual(report["righe_collisione_codice"], 2)
        self.assertEqual(len(report["errors"]), 1)


class ImportFotografiaAllaDataDiEstrazioneTests(TestCase):
    """Il file del gestionale fotografa lo stato alla «Data di estrazione»: «No» su
    un'edizione non ancora iniziata vuol dire «non ancora», non «assente»."""

    def setUp(self):
        from django.utils import timezone

        self.oggi = timezone.localdate()
        self.piano = TrainingPlan.objects.create(
            nome="NOVICROM", codice="P-NOVICROM", categoria="CONSIGLIATA",
            stato="ATTIVO", is_active=True,
        )

    def _riga(self, inizio, fine, estrazione, partecipato="No", superato="No", codice="900"):
        r = _row(codice, "Seminario Di Prova", inizio=inizio, fine=fine)
        r["Data di estrazione"] = estrazione
        r["Ha partecipato al corso ?"] = partecipato
        r["Ha superato il corso ?"] = superato
        return r

    def _run(self, rows, commit=True) -> dict:
        with patch.object(svc, "_read_rows", return_value=rows), \
             patch.object(svc, "_build_lookup_indexes", side_effect=_fake_indexes):
            return svc.import_courses_person("finto.xlsx", commit=commit)

    def _run_lezioni(self, rows, commit=True) -> dict:
        with patch.object(svc, "_read_rows", return_value=rows), \
             patch.object(svc, "_build_lookup_indexes", side_effect=_fake_indexes):
            return svc.import_lezioni_presenze("finto.xlsx", commit=commit)

    def _iscrizione(self):
        from anagrafica.models_formazione import TrainingEnrollment

        return TrainingEnrollment.objects.get(legacy_anagrafica_id=LEGACY_ID_ROSSI)

    def test_edizione_futura_all_estrazione_resta_iscritto_e_pianificata(self):
        from datetime import timedelta

        inizio = self.oggi + timedelta(days=10)
        report = self._run([self._riga(inizio, inizio, self.oggi - timedelta(days=5))])

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["iscrizioni_dopo_estrazione"], 1)
        isc = self._iscrizione()
        self.assertEqual(isc.stato, "ISCRITTO")
        self.assertEqual(isc.sessione.stato, "PIANIFICATA")

    def test_rilancio_corregge_assente_e_riapre_l_edizione(self):
        from datetime import timedelta

        inizio = self.oggi - timedelta(days=5)
        # Primo giro con il vecchio significato: estrazione dopo il corso, «No» = assente.
        self._run([self._riga(inizio, inizio, self.oggi)])
        self.assertEqual(self._iscrizione().stato, "ASSENTE")
        self.assertEqual(self._iscrizione().sessione.stato, "COMPLETATA")

        # Il file vero era estratto prima del corso.
        report = self._run([self._riga(inizio, inizio, inizio - timedelta(days=14))])

        self.assertEqual(report["edizioni_riaperte"], 1)
        self.assertEqual(report["iscrizioni_updated"], 1)
        isc = self._iscrizione()
        self.assertEqual(isc.stato, "ISCRITTO")
        self.assertEqual(isc.sessione.stato, "IN_CORSO")  # data passata: da chiudere nell'HUB

    def test_superato_senza_data_di_fine_si_completa_all_inizio(self):
        from anagrafica.models_formazione import TrainingEmployeeRecord

        report = self._run([self._riga(date(2021, 6, 3), None, date(2026, 11, 12), "Si", "Si")])

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["completamenti_senza_fine"], 1)
        rec = TrainingEmployeeRecord.objects.get(legacy_anagrafica_id=LEGACY_ID_ROSSI)
        self.assertEqual(rec.data_completamento, date(2021, 6, 3))
        self.assertEqual(self._iscrizione().stato, "COMPLETATO")

    def test_edizione_annuale_superata_si_completa_alla_data_di_estrazione(self):
        from datetime import timedelta

        from anagrafica.models_formazione import TrainingEmployeeRecord

        inizio = self.oggi - timedelta(days=200)
        fine = self.oggi + timedelta(days=30)
        estrazione = self.oggi - timedelta(days=20)
        report = self._run([self._riga(inizio, fine, estrazione, "Si", "Si")])

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["completamenti_alla_data_estrazione"], 1)
        self.assertTrue(any("già superata all'estrazione" in w for w in report["warnings"]))
        rec = TrainingEmployeeRecord.objects.get(legacy_anagrafica_id=LEGACY_ID_ROSSI)
        self.assertEqual(rec.data_completamento, estrazione)

    def _con_completamento_futuro(self, protocollo=""):
        from datetime import timedelta

        from anagrafica.models_formazione import TrainingEmployeeRecord

        inizio = self.oggi - timedelta(days=200)
        fine = self.oggi + timedelta(days=30)
        self._run([self._riga(inizio, fine, self.oggi, "Si", "No")])  # crea edizione e iscrizione
        isc = self._iscrizione()
        # Un completamento futuro non si salva più: lo si simula come dato di un import vecchio.
        rec = TrainingEmployeeRecord.objects.create(
            corso=isc.sessione.corso, sessione=isc.sessione, enrollment=isc,
            legacy_anagrafica_id=LEGACY_ID_ROSSI, data_completamento=self.oggi,
            numero_protocollo=protocollo,
        )
        TrainingEmployeeRecord.objects.filter(pk=rec.pk).update(data_completamento=fine)
        rec.refresh_from_db()
        return inizio, fine, rec

    def test_completamento_futuro_di_un_import_precedente_si_corregge(self):
        from datetime import timedelta

        inizio, fine, rec = self._con_completamento_futuro()
        estrazione = self.oggi - timedelta(days=20)

        report = self._run([self._riga(inizio, fine, estrazione, "Si", "Si")])

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["completamenti_futuri_corretti"], 1)
        rec.refresh_from_db()
        self.assertEqual(rec.data_completamento, estrazione)
        self.assertEqual(self._iscrizione().data_completamento, estrazione)

    def test_completamento_futuro_con_attestato_emesso_non_si_tocca(self):
        from datetime import timedelta

        inizio, fine, rec = self._con_completamento_futuro(protocollo="ATT-2026-0001")

        report = self._run([self._riga(inizio, fine, self.oggi - timedelta(days=20), "Si", "Si")])

        self.assertEqual(report["completamenti_futuri_corretti"], 0)
        rec.refresh_from_db()
        self.assertEqual(rec.data_completamento, fine)

    def test_lezione_dopo_l_estrazione_toglie_l_assenza_d_import_e_non_quella_a_mano(self):
        from datetime import timedelta

        from anagrafica.models_formazione import TrainingLessonAttendance

        inizio = self.oggi - timedelta(days=5)
        self._run([self._riga(inizio, inizio, self.oggi)])
        riga_lez = {
            "Iscritto": "ROSSI MARIO", "Codice fiscale": "", "Codice corso": "900",
            "Corso": "Seminario Di Prova", "Inizio corso": inizio, "Data": inizio,
            "Nome lezione": "Unica", "Ha partecipato alla lezione?": "No",
            "Ore frequentate": 0, "Ora di inizio": "09:00", "Ora di fine": "13:00",
            "Data di estrazione": self.oggi,
        }
        self._run_lezioni([riga_lez])  # vecchio significato: assenza
        self.assertEqual(TrainingLessonAttendance.objects.get().stato_presenza, "ASSENTE_INGIUST")

        riga_lez["Data di estrazione"] = inizio - timedelta(days=14)
        report = self._run_lezioni([riga_lez])

        self.assertEqual(report["assenze_rimosse_dopo_estrazione"], 1)
        self.assertFalse(TrainingLessonAttendance.objects.exists())

        # Un'assenza registrata a mano resta.
        from django.contrib.auth import get_user_model

        from anagrafica.models_formazione import TrainingLesson

        utente = get_user_model().objects.create(username="segreteria")
        TrainingLessonAttendance.objects.create(
            lezione=TrainingLesson.objects.get(), legacy_anagrafica_id=LEGACY_ID_ROSSI,
            stato_presenza="ASSENTE_INGIUST", registrato_da=utente,
        )
        report = self._run_lezioni([riga_lez])
        self.assertEqual(report["assenze_rimosse_dopo_estrazione"], 0)
        self.assertTrue(TrainingLessonAttendance.objects.exists())

    def test_presenza_invariata_senza_iscrizione_viene_collegata(self):
        from datetime import timedelta

        from anagrafica.models_formazione import TrainingLessonAttendance

        inizio = self.oggi - timedelta(days=5)
        self._run([self._riga(inizio, inizio, self.oggi, "Si", "Si")])
        riga_lez = {
            "Iscritto": "ROSSI MARIO", "Codice fiscale": "", "Codice corso": "900",
            "Corso": "Seminario Di Prova", "Inizio corso": inizio, "Data": inizio,
            "Nome lezione": "Unica", "Ha partecipato alla lezione?": "Si",
            "Ore frequentate": 4, "Ora di inizio": "09:00", "Ora di fine": "13:00",
            "Data di estrazione": self.oggi,
        }
        self._run_lezioni([riga_lez])
        TrainingLessonAttendance.objects.update(enrollment=None)  # presenza nata prima dell'iscrizione

        report = self._run_lezioni([riga_lez])

        self.assertEqual(report["presenze_invariate"], 1)
        self.assertEqual(report["presenze_collegate_iscrizione"], 1)
        self.assertEqual(TrainingLessonAttendance.objects.get().enrollment, self._iscrizione())
