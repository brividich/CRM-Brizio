"""Finestra delle lezioni: modifica di più lezioni, programma, sala in Outlook, assenze e sala sul calendario."""
from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.urls import reverse

from core.models import AuditLog
from tasks.models import MeetingRoom

from .models_formazione import (
    TrainingCourse, TrainingEnrollment, TrainingInstructor, TrainingLesson, TrainingLessonAttendance, TrainingSession,
    TrainingSessionArgomento,
)
from .tests_formazione_aula import A, B, _Base

GRAPH = "core.outlook_calendar."


class _Finestra(_Base):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.sala = MeetingRoom.objects.create(nome="Aula prova", email="aula@example.invalid", capienza=10)
        self.a = self.lz
        self.b = TrainingLesson.objects.create(sessione=self.s, numero=2, data=self.lz.data + timedelta(days=7),
                                               ora_inizio=time(9), ora_fine=time(11), argomento="Giornata 2", note="Portare i DPI")
        self.url = reverse("anagrafica:formazione_lezioni_insieme", args=[self.s.pk])

    def _post(self, righe, **dati):
        return self.client.post(self.url, {"righe": json.dumps(righe), **dati}, HTTP_ACCEPT="application/json")

    def _mese(self, giorno, **dati):
        return self.client.get(reverse("anagrafica:formazione_lezioni_mese", args=[self.s.pk]),
                               {"mese": f"{giorno:%Y-%m}", **dati}, HTTP_ACCEPT="application/json")


class ModificaTests(_Finestra):
    def test_piu_lezioni_insieme_cambia_solo_i_campi_inviati(self):
        doc = TrainingInstructor.objects.create(nome="Docente nuovo", tipo="ESTERNO")
        giorno = self.b.data + timedelta(days=30)
        r = self._post([{"id": self.a.pk, "docente": f"d{doc.pk}"}, {"id": self.b.pk, "data": giorno.isoformat(), "ora_fine": "12:30"}])
        self.assertEqual((r.status_code, r.json()["testo"]), (200, "2 lezioni aggiornate."))
        self.a.refresh_from_db()
        self.b.refresh_from_db()
        self.s.refresh_from_db()
        self.assertEqual((self.a.docente, self.a.docente_nome, self.a.argomento), (doc, "Docente nuovo", "Giornata 1"))
        self.assertEqual((self.b.data, self.b.ora_fine, self.b.numero, self.b.note), (giorno, time(12, 30), 2, "Portare i DPI"))
        self.assertEqual(self.s.data_fine, giorno)
        voce = AuditLog.objects.get(azione="lezioni_modificate").dettaglio["lezioni"][1]
        self.assertNotEqual(voce["prima"]["data"], voce["dopo"]["data"])
        self._post([{"id": self.a.pk, "docente": "n"}])
        self.a.refresh_from_db()
        self.assertEqual((self.a.docente, self.a.docente_nome), (None, ""))

    def test_con_presenze_o_sparita_non_si_salva_niente(self):
        TrainingLessonAttendance.objects.create(lezione=self.a, legacy_anagrafica_id=A, stato_presenza="PRESENTE")
        altra = TrainingSession.objects.create(corso=self.s.corso, codice_sessione="S-AU-2", data_inizio=self.a.data, data_fine=self.a.data)
        fuori = TrainingLesson.objects.create(sessione=altra, numero=1, data=self.a.data, ora_inizio=time(9), ora_fine=time(10), argomento="X")
        r = self._post([{"id": self.a.pk, "argomento": "No"}, {"id": self.b.pk, "argomento": "No"}, {"id": fuori.pk, "argomento": "No"}])
        self.assertEqual(sorted(r.json()["errori"]), ["0", "2"])
        self.assertFalse(TrainingLesson.objects.filter(argomento="No").exists())
        self.assertEqual(self._post([{"id": self.b.pk}, {"id": self.b.pk}]).status_code, 400)
        self.assertEqual(self._post([{"id": "x"}]).status_code, 400)

    def test_scambio_di_giorno_e_doppione(self):
        r = self._post([{"id": self.a.pk, "data": self.b.data.isoformat()}, {"id": self.b.pk, "data": self.a.data.isoformat()}])
        self.assertEqual(r.status_code, 200, r.content)
        self.a.refresh_from_db()
        r = self._post([{"id": self.b.pk, "data": self.a.data.isoformat()}])
        self.assertIn("Uguale alla lezione 1", r.json()["errori"]["0"])

    def test_programma_collegato_e_argomento_dai_titoli(self):
        p1, p2 = (TrainingSessionArgomento.objects.create(sessione=self.s, ordine=n, argomento=t) for n, t in enumerate(("Norme", "Prova pratica")))
        giorno = (self.b.data + timedelta(days=1)).isoformat()
        r = self._post([{"data": giorno, "ora_inizio": "08:00", "ora_fine": "10:00", "prog": [p2.pk, p1.pk, 999999]}, {"id": self.a.pk, "prog": [p1.pk]}])
        self.assertEqual(r.status_code, 200, r.content)
        nuova = self.s.lezioni.get(data=giorno)
        self.assertEqual(nuova.argomento, "Norme; Prova pratica")
        self.assertEqual(set(nuova.argomenti_svolti.all()), {p1, p2})
        self.assertEqual((list(self.a.argomenti_svolti.all()), TrainingLesson.objects.get(pk=self.a.pk).argomento), ([p1], "Giornata 1"))
        self._post([{"id": self.a.pk, "note": "x"}])
        self.assertEqual(self.a.argomenti_svolti.count(), 1)
        self._post([{"id": self.a.pk, "prog": []}])
        self.assertEqual(self.a.argomenti_svolti.count(), 0)

    def test_pagine_aprono_la_stessa_finestra(self):
        TrainingLessonAttendance.objects.create(lezione=self.a, legacy_anagrafica_id=A, stato_presenza="PRESENTE")
        for url in (reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk]),
                    reverse("anagrafica:formazione_sessione_prepara", args=[self.s.pk]) + "?passo=giornate"):
            r = self.client.get(url)
            self.assertContains(r, f'data-lezioni-modifica="{self.b.pk}"')
            self.assertNotContains(r, f'data-lezioni-modifica="{self.a.pk}"')
            self.assertNotContains(r, "modal-edit-lezione")
            self.assertContains(r, "Aula prova")


class SalaTests(_Finestra):
    def _prenotata(self):
        TrainingSession.objects.filter(pk=self.s.pk).update(sala=self.sala)
        TrainingLesson.objects.filter(pk=self.b.pk).update(outlook_event_id="ev", outlook_organizer_email="chi@example.invalid")

    def test_scelta_e_prenotazione_da_oggi_in_poi(self):
        ieri = TrainingLesson.objects.create(sessione=self.s, numero=3, data=self.a.data - timedelta(days=1), ora_inizio=time(9), ora_fine=time(10), argomento="Passata")
        with patch(GRAPH + "graph_ready", return_value=True), patch(GRAPH + "create_event", return_value={"id": "nuovo"}) as crea:
            r = self._post([{"id": self.b.pk}], sala=self.sala.pk, prenota="1")
        self.assertEqual((r.status_code, r.json()["livello"]), (200, "success"), r.content)
        self.assertEqual(crea.call_count, 2)
        self.s.refresh_from_db()
        ieri.refresh_from_db()
        self.assertEqual((self.s.sala, self.s.sede, ieri.outlook_event_id), (self.sala, "Aula prova", ""))

    def test_senza_sala_inviata_resta_quella_che_c_e(self):
        self._prenotata()
        self.assertEqual(self._post([{"id": self.a.pk, "argomento": "Nuovo"}]).status_code, 200)
        self.s.refresh_from_db()
        self.assertEqual(self.s.sala, self.sala)
        self.assertEqual(self._post([{"id": self.a.pk}], sala="999999").status_code, 400)

    def test_spostare_una_prenotata_chiede_conferma_e_riprenota(self):
        self._prenotata()
        riga = [{"id": self.b.pk, "ora_inizio": "08:00"}]
        with patch(GRAPH + "graph_ready", return_value=True), patch(GRAPH + "delete_event") as cancella, \
                patch(GRAPH + "create_event", return_value={"id": "ev2"}):
            r = self._post(riga, sala=self.sala.pk, prenota="1")
            self.assertEqual(r.status_code, 409)
            self.assertIn("rifatta", r.json()["conferma"])
            cancella.assert_not_called()
            self.b.refresh_from_db()
            self.assertEqual(self.b.ora_inizio, time(9))
            self.assertEqual(self._post(riga, sala=self.sala.pk, prenota="1", conferma="1").status_code, 200)
            cancella.assert_called_once_with(target_email="chi@example.invalid", event_id="ev")
        self.b.refresh_from_db()
        self.assertEqual((self.b.ora_inizio, self.b.outlook_event_id), (time(8), "ev2"))

    def test_outlook_che_non_risponde_non_perde_le_lezioni(self):
        with patch(GRAPH + "graph_ready", return_value=True), patch(GRAPH + "create_event", side_effect=RuntimeError("rete")):
            r = self._post([{"id": self.b.pk, "argomento": "Salvato"}], sala=self.sala.pk, prenota="1")
        self.assertEqual((r.status_code, r.json()["livello"]), (200, "warning"))
        self.b.refresh_from_db()
        self.assertEqual(self.b.argomento, "Salvato")

    def test_nuovo_corso_con_sala(self):
        dati = {"piano": self.s.corso.piano_id, "titolo": "Corso con sala", "durata_ore_teorica": "2", "validita_mesi": "0",
                "quiz_punteggio_minimo": "70", "stato": "ATTIVO", "versione": "1.0", "is_active": "on", "sess-pianifica": "on",
                "sess-modalita": "IN_SEDE", "sess-sala": self.sala.pk, "sess-prenota": "on",
                "sess-lezioni": json.dumps([{"data": self.b.data.isoformat(), "ora_inizio": "14:00", "ora_fine": "16:00"}])}
        with patch(GRAPH + "graph_ready", return_value=True), patch(GRAPH + "create_event", return_value={"id": "ev"}) as crea:
            self.assertEqual(self.client.post(reverse("anagrafica:formazione_corso_create"), dati).status_code, 302)
        sess = TrainingCourse.objects.get(titolo="Corso con sala").sessioni.get()
        self.assertEqual((sess.sala, sess.lezioni.get().outlook_event_id), (self.sala, "ev"))
        crea.assert_called_once()


class MeseTests(_Finestra):
    def _altra(self, **sess):
        s = TrainingSession.objects.create(corso=self.s.corso, codice_sessione="S-AU-9", data_inizio=self.b.data, data_fine=self.b.data, **sess)
        TrainingLesson.objects.create(sessione=s, numero=1, data=self.b.data, ora_inizio=time(10), ora_fine=time(12), argomento="X")
        return s

    def test_assenti_e_a_un_altro_corso(self):
        TrainingEnrollment.objects.create(sessione=self._altra(), legacy_anagrafica_id=B)
        TrainingEnrollment.objects.filter(pk=self.eb.pk).update(stato="ISCRITTO")
        assenze = {A: [{"data_inizio": self.b.data - timedelta(days=60), "data_fine": self.b.data, "tipo": "Ferie", "nome": ""}]}
        with patch("assenze.availability.assenze_per_anagrafica", return_value=assenze):
            j = self._mese(self.b.data).json()
        self.assertEqual([(p["nome"], p["cosa"], p["da"]) for p in j["persone"][self.b.data.isoformat()]],
                         [("ROSSI MARIO", "Ferie", ""), ("BIANCHI LAURA", "corso S-AU-9", "10:00")])
        self.assertTrue(all(g.startswith(f"{self.b.data:%Y-%m}") for g in j["persone"]))
        TrainingEnrollment.objects.filter(sessione=self.s).update(stato="RITIRATO")
        self.assertEqual(self._mese(self.b.data).json()["persone"], {})

    def test_assenze_non_lette_lo_dice(self):
        with patch("assenze.availability.assenze_per_anagrafica", side_effect=RuntimeError("giù")):
            self.assertIn("Assenze non lette", self._mese(self.b.data).json()["msg"])

    def test_sala_portale_e_outlook_senza_doppioni_ne_le_proprie(self):
        TrainingSession.objects.filter(pk=self.s.pk).update(sala=self.sala)
        self._altra(sala=self.sala)
        g = self.b.data
        f = lambda a, b: {"start": datetime.combine(g, time(a)), "end": datetime.combine(g, time(b)), "status": "busy", "subject": "Riservato"}
        self.admin.email = "hr@example.com"
        with patch(GRAPH + "graph_ready", return_value=True), \
                patch(GRAPH + "get_schedule", return_value={"aula@example.invalid": [f(9, 11), f(10, 12), f(15, 16)]}) as legge:
            r = self._mese(g, sala=self.sala.pk)
            self._mese(g, sala=self.sala.pk)
        self.assertEqual([(s["da"], s["a"], s["cosa"]) for s in r.json()["sala"][g.isoformat()]],
                         [("10:00", "12:00", "formazione S-AU-9"), ("15:00", "16:00", "Outlook")])
        self.assertNotIn("Riservato", r.content.decode())
        self.assertEqual(legge.call_count, 1)

    def test_outlook_non_letto_resta_il_portale(self):
        self._altra(sala=self.sala)
        with patch(GRAPH + "graph_ready", return_value=True), patch(GRAPH + "get_schedule", side_effect=RuntimeError("giù")):
            j = self._mese(self.b.data, sala=self.sala.pk).json()
        self.assertIn("Outlook non letto", j["msg"])
        self.assertEqual(len(j["sala"][self.b.data.isoformat()]), 1)

    def test_accesso_e_dati_non_validi(self):
        url = reverse("anagrafica:formazione_lezioni_mese", args=[self.s.pk])
        for mese in ("", "2027-13", "x", "0001-01"):
            self.assertEqual(self.client.get(url, {"mese": mese}).status_code, 400, mese)
        self.assertEqual(self.client.get(reverse("anagrafica:formazione_lezioni_mese_nuovo_corso"), {"mese": "2027-01"}).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(url, {"mese": "2027-01"}, HTTP_ACCEPT="application/json").status_code, 401)
