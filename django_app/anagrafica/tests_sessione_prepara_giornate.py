"""Passo «Giornate» di «Prepara l'edizione» senza ricaricare la pagina: risposte JSON con le
zone ridisegnate, conferme decise dal server, prenotazioni Outlook. Dati sintetici.
"""
from __future__ import annotations

from datetime import date, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import AuditLog, UserOnboarding
from tasks.models import MeetingRoom

from .models_formazione import (TrainingCourse, TrainingLesson, TrainingLessonAttendance, TrainingPlan,
                                TrainingSession, TrainingSessionArgomento)
from .tests import _ensure_anagrafica_table

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class PreparaGiornateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.client.force_login(User.objects.create_superuser("gg_admin", "gg@example.invalid", "x"))
        piano = TrainingPlan.objects.create(codice="P-GG", nome="Piano sintetico")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="C-GG", titolo="Corso giornate",
                                                   durata_ore_teorica=8, is_active=True)
        self.lun = date.today() + timedelta(days=(7 - date.today().weekday()))
        self.sala = MeetingRoom.objects.create(nome="Aula Prova", capienza=5, email="aula@example.invalid")
        self.sess = self._sessione("C-GG-26E1", self.lun)

    def _sessione(self, codice, inizio, **kw):
        return TrainingSession.objects.create(corso=self.corso, codice_sessione=codice, modalita="IN_SEDE",
                                              data_inizio=inizio, data_fine=inizio + timedelta(days=4), **kw)

    def _lezione(self, n, sess=None, **kw):
        sess = sess or self.sess
        return TrainingLesson.objects.create(sessione=sess, numero=n, data=sess.data_inizio + timedelta(days=n - 1),
                                             ora_inizio=time(8), ora_fine=time(12), argomento=f"Argomento {n}", **kw)

    def _prenotata(self, n):
        return self._lezione(n, outlook_event_id=f"ev{n}", outlook_organizer_email="chi@example.invalid")

    def _post(self, url, dati=None):
        return self.client.post(url, dati or {}, HTTP_ACCEPT="application/json")

    def _azione(self, azione, dati=None):
        return self._post(reverse("anagrafica:formazione_sessione_prepara_azione", args=[self.sess.pk, azione]), dati)

    def _edit(self, lz, **kw):
        dati = {"data": lz.data.isoformat(), "ora_inizio": "08:00", "ora_fine": "12:00", "pausa_minuti": "0", **kw}
        return self._post(reverse("anagrafica:formazione_lezione_edit", args=[self.sess.pk, lz.pk]), dati)

    def test_genera_e_aggiungi_ridisegnano_le_zone(self):
        r = self._post(reverse("anagrafica:formazione_lezioni_genera", args=[self.sess.pk]), {
            "ora_inizio": "08:00", "ora_fine": "12:00", "pausa_minuti": "0", "giorni_settimana": ["0"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["livello"], "success")
        for zona in ("passi", "sala", "copia", "tabella", "programma", "riepilogo", "piede"):
            self.assertIn(f'data-zona="{zona}"', r.json()["html"])
        self.assertIn("4 ore pianificate su 8 del corso", r.json()["html"])
        self.assertIn("Avanti", r.json()["html"])
        r = self._post(reverse("anagrafica:formazione_lezione_add", args=[self.sess.pk]), {
            "data": (self.lun + timedelta(days=1)).isoformat(), "ora_inizio": "08:00", "ora_fine": "12:00",
            "pausa_minuti": "0", "argomento": "Corso giornate"})
        self.assertIn("8 ore pianificate su 8 del corso", r.json()["html"])
        # Il messaggio è nella risposta: non resta in coda per la pagina successiva.
        self.assertNotContains(self.client.get(
            reverse("anagrafica:formazione_sessione_prepara", args=[self.sess.pk]) + "?passo=giornate"), "Giornata 2 aggiunta")

    def test_dati_non_validi_400(self):
        r = self._post(reverse("anagrafica:formazione_lezione_add", args=[self.sess.pk]), {
            "data": (self.lun + timedelta(days=60)).isoformat(), "ora_inizio": "08:00", "ora_fine": "12:00",
            "pausa_minuti": "0", "argomento": "X"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("compresa tra", r.json()["errore"])
        self.assertFalse(self.sess.lezioni.exists())

    def test_togli_piu_giornate_con_conferma_e_audit(self):
        a, b, c = (self._lezione(n) for n in (1, 2, 3))
        TrainingLessonAttendance.objects.create(lezione=b, legacy_anagrafica_id=7, stato_presenza="PRESENTE")
        r = self._azione("togli-giornate", {"lezioni": [a.pk, b.pk]})
        self.assertEqual(r.status_code, 409)
        self.assertIn("Togliere 2 giornate? 1 presenza registrata si perde.", r.json()["conferma"])
        self.assertEqual(self.sess.lezioni.count(), 3)
        r = self._azione("togli-giornate", {"lezioni": [a.pk, b.pk], "conferma": "1"})
        self.assertEqual(r.json()["testo"], "2 giornate tolte.")
        self.assertEqual(list(self.sess.lezioni.all()), [c])
        voci = AuditLog.objects.filter(azione="lezione_eliminata")
        self.assertEqual(sorted(v.dettaglio["presenze_eliminate"] for v in voci), [0, 1])
        # Già tolte da un'altra finestra: non è un errore.
        self.assertEqual(self._azione("togli-giornate", {"lezioni": [a.pk], "conferma": "1"}).status_code, 200)

    def test_togli_non_tocca_altre_edizioni(self):
        altra = self._lezione(1, sess=self._sessione("C-GG-26E2", self.lun))
        self._azione("togli-giornate", {"lezioni": [altra.pk], "conferma": "1"})
        self.assertTrue(TrainingLesson.objects.filter(pk=altra.pk).exists())

    def test_invio_classico_non_toglie_in_silenzio_le_prenotate(self):
        lz, libera = self._prenotata(1), self._lezione(2)
        url = reverse("anagrafica:formazione_sessione_prepara_azione", args=[self.sess.pk, "togli-giornate"])
        self.assertEqual(self.client.post(url, {"sola": lz.pk}).status_code, 302)
        self.assertTrue(TrainingLesson.objects.filter(pk=lz.pk).exists())
        self.client.post(url, {"sola": libera.pk, "lezioni": [lz.pk]})
        self.assertEqual(list(self.sess.lezioni.all()), [lz])

    def test_togli_prenotata_cancella_outlook_e_dice_se_resta(self):
        a, b = self._prenotata(1), self._prenotata(2)
        with patch("core.outlook_calendar.graph_ready", return_value=True), \
                patch("core.outlook_calendar.delete_event") as cancella:
            r = self._azione("togli-giornate", {"sola": a.pk})
            self.assertIn("Outlook viene cancellata", r.json()["conferma"])
            cancella.assert_not_called()
            r = self._azione("togli-giornate", {"sola": a.pk, "conferma": "1"})
            cancella.assert_called_once_with(target_email="chi@example.invalid", event_id="ev1")
            self.assertEqual(r.json()["livello"], "success")
            cancella.side_effect = RuntimeError("rete")
            r = self._azione("togli-giornate", {"sola": b.pk, "conferma": "1"})
        self.assertEqual(r.json()["livello"], "warning")
        self.assertIn("cancella a mano", r.json()["testo"])

    def test_cambio_sala_chiede_conferma_solo_se_prenotata(self):
        lz = self._lezione(1)
        r = self._azione("sala", {"sala": self.sala.pk})
        self.assertEqual(r.status_code, 200)
        self.assertIn("Prenota la sala", r.json()["html"])
        TrainingLesson.objects.filter(pk=lz.pk).update(outlook_event_id="ev", outlook_organizer_email="chi@example.invalid")
        self.assertIn("Cambiare sala?", self._azione("sala", {"sala": ""}).json()["conferma"])
        self.sess.refresh_from_db()
        self.assertEqual(self.sess.sala, self.sala)
        with patch("core.outlook_calendar.graph_ready", return_value=True), \
                patch("core.outlook_calendar.delete_event") as cancella:
            self.assertEqual(self._azione("sala", {"sala": "", "conferma": "1"}).status_code, 200)
        cancella.assert_called_once()
        self.sess.refresh_from_db()
        lz.refresh_from_db()
        self.assertIsNone(self.sess.sala)
        self.assertEqual(lz.outlook_event_id, "")

    def test_modifica_in_riga_tiene_argomento_e_docente(self):
        lz = self._lezione(1, docente_nome="Docente Prova", note="Nota")
        r = self._edit(lz, ora_fine="17:00", pausa_minuti="60")
        self.assertIn("8 ore pianificate su 8 del corso", r.json()["html"])
        lz.refresh_from_db()
        self.assertEqual((lz.ora_fine, lz.pausa_minuti, lz.argomento, lz.docente_nome, lz.note),
                         (time(17), 60, "Argomento 1", "Docente Prova", "Nota"))
        self.assertEqual(self._edit(lz, ora_fine="07:00").status_code, 400)

    def test_modifica_prenotata_libera_la_sala_solo_se_si_sposta(self):
        lz = self._prenotata(1)
        with patch("core.outlook_calendar.graph_ready", return_value=True), \
                patch("core.outlook_calendar.delete_event") as cancella:
            self.assertEqual(self._edit(lz, pausa_minuti="15").status_code, 200)
            cancella.assert_not_called()
            self.assertIn("conferma", self._edit(lz, ora_inizio="09:00").json())
            lz.refresh_from_db()
            self.assertEqual((lz.ora_inizio, lz.outlook_event_id), (time(8), "ev1"))
            self.assertEqual(self._edit(lz, ora_inizio="09:00", conferma="1").status_code, 200)
            cancella.assert_called_once()
        lz.refresh_from_db()
        self.assertEqual((lz.ora_inizio, lz.outlook_event_id), (time(9), ""))

    def test_modifica_rifiutata_con_presenze(self):
        lz = self._lezione(1)
        TrainingLessonAttendance.objects.create(lezione=lz, legacy_anagrafica_id=7, stato_presenza="PRESENTE")
        r = self._edit(lz, ora_inizio="09:00")
        self.assertEqual(r.status_code, 400)
        self.assertIn("presenze registrate", r.json()["errore"])

    def test_copia_e_programma(self):
        prec = self._sessione("C-GG-26E0", self.lun - timedelta(days=14))
        self._lezione(1, sess=prec)
        r = self._azione("copia", {"sorgente": prec.pk})
        self.assertIn("1 giornata copiata", r.json()["testo"])
        voce = TrainingSessionArgomento.objects.create(sessione=self.sess, ordine=1, argomento="Parte A")
        g1, g2 = self.sess.lezioni.get(), self._lezione(2)
        g2.argomenti_svolti.add(voce)
        # La pagina aveva davanti solo la prima giornata: la seconda resta com'è.
        r = self._azione("programma", {"giornate": [g1.pk], f"p_{g1.pk}_{voce.pk}": "on"})
        self.assertIn("tutto assegnato", r.json()["html"])
        self.assertEqual((g1.argomenti_svolti.count(), g2.argomenti_svolti.count()), (1, 1))

    def test_errori_in_json(self):
        lz = self._lezione(1)
        self.assertEqual(self._azione("togli-giornate").status_code, 400)
        TrainingLesson.objects.filter(pk=lz.pk).delete()
        self.assertEqual(self._edit(lz).status_code, 404)
        self.sess.stato = "COMPLETATA"
        self.sess.save()
        r = self._azione("sala", {"sala": self.sala.pk})
        self.assertEqual(r.status_code, 409)
        self.assertIn("completata", r.json()["errore"])
        semplice = User.objects.create_user("gg_user", "ggu@example.invalid", "x")
        UserOnboarding.objects.create(user=semplice, completed=True)
        self.client.force_login(semplice)
        self.assertEqual(self._azione("sala").status_code, 403)
        self.client.logout()
        self.assertEqual(self._azione("sala").status_code, 401)
