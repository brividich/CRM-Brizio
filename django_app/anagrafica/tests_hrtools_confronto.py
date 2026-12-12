"""Fase 3 HR TOOLS (n.57-58): confronto, prova a secco, applica dei soli casi certi, ripristina. Dati sintetici."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from anagrafica.models_formazione import (
    HrtoolsConfronto,
    HrtoolsConfrontoRiga as R,
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingPlan,
    TrainingSession,
    TrainingSnapshot,
)
from anagrafica.services import formazione_import as fimp
from anagrafica.services import hrtools_confronto as hc

LID = 501
CF = "RSSMRA80A01H501Z"
ESTRAZIONE = date(2026, 11, 12)


def _indici():
    return ({"ROSSI MARIO": LID, "BIANCHI ANNA": 777}, {CF: LID, "BNCNNA85B41H501X": 502})


def _riga(n, inizio, fine, *, cf=CF, nome="ROSSI MARIO", superato="Si"):
    return {
        "ID": n, "Iscritto": nome, "Codice fiscale": cf, "Piano formativo": "NOVICROM",
        "Codice corso": "888", "Corso": "Corso Ricorrente", "Modalità di erogazione": "AULA",
        "Luogo del corso": "Sede", "Sede": "", "Durata (ore)": 4, "Frequenza": 4, "Ore partecipate (%)": 100,
        "Inizio corso": inizio, "Fine corso": fine, "Ha partecipato al corso ?": "Si",
        "Ha superato il corso ?": superato, "Data di estrazione": ESTRAZIONE,
    }


class HrtoolsConfrontoTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("hc", "hc@example.invalid", "x")
        piano = TrainingPlan.objects.create(nome="NOVICROM", codice="P-NOVICROM", categoria="CONSIGLIATA",
                                            stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="888", titolo="Corso Ricorrente",
                                                   durata_ore_teorica=4, stato="ATTIVO", is_active=True, validita_mesi=60)
        # Edizione già a posto (marzo) e edizione di ottobre con fine dopo l'estrazione.
        for ini, d in ((date(2026, 3, 2), date(2026, 3, 2)), (date(2026, 10, 1), date(2026, 10, 1))):
            s = TrainingSession.objects.create(corso=self.corso, codice_sessione=f"S-{ini:%m}", data_inizio=ini,
                                               data_fine=ini)
            e = TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=LID, stato="COMPLETATO")
            rec = TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=LID, data_completamento=d,
                                                        sessione=s, enrollment=e, idoneo=True)
        self.rec_ottobre = rec
        self.righe = [
            _riga(1, date(2026, 3, 2), date(2026, 3, 2)),                     # ok
            _riga(2, date(2026, 5, 4), date(2026, 5, 4)),                     # edizione mancante: in automatico
            _riga(3, date(2026, 10, 1), date(2026, 12, 20)),                  # fine dopo l'estrazione: in automatico
            _riga(4, date(2026, 6, 1), date(2026, 6, 1), cf="ZZZZZZ00Z00Z000Z", nome="NESSUNO"),  # persona non trovata
            _riga(5, date(2026, 7, 1), date(2026, 7, 1), superato="No"),     # edizione mancante, non superato: a mano
            _riga(6, date(2026, 8, 3), date(2026, 8, 3), cf="BNCNNA85B41H501X", nome="BIANCHI ANNA"),  # nome≠CF
        ]

    def _analizza(self):
        with patch.object(fimp, "_read_rows", return_value=self.righe), \
             patch.object(fimp, "_build_lookup_indexes", side_effect=_indici):
            return hc.analizza("finto.xlsx", user=self.user, nome_file="courses-person.xlsx")

    def test_confronto_gruppi_e_prova_a_secco_senza_scritture(self):
        n_sess = TrainingSession.objects.count()
        conf = self._analizza()
        self.assertEqual(conf.data_estrazione, ESTRAZIONE)
        self.assertEqual(conf.conteggi["esiti"]["ok"], 1)
        self.assertTrue(conf.conteggi["presenti"])
        self.assertTrue(all("|" in x for x in conf.conteggi["presenti"]))
        g = dict(conf.righe.values_list("id_export", "gruppo"))
        self.assertEqual(g, {"2": R.AUTO_EDIZIONE, "3": R.AUTO_FINE, "4": R.DA_SISTEMARE, "5": R.DA_SISTEMARE,
                             "6": R.DA_SISTEMARE})
        self.assertEqual(conf.righe.get(id_export="6").esito, "nome e codice fiscale di due persone diverse")
        p = hc.prova(conf)
        self.assertEqual((p["edizioni"], p["iscrizioni"], p["date"], p["da_sistemare"]), (1, 1, 1, 3))
        self.assertEqual(TrainingSession.objects.count(), n_sess)

    def _edizione(self, codice, inizio, fine, *, stato="COMPLETATA", iscrizione="COMPLETATO", completato=None):
        s = TrainingSession.objects.create(corso=self.corso, codice_sessione=codice, data_inizio=inizio,
                                           data_fine=fine, stato=stato)
        e = TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=LID, stato=iscrizione)
        if completato:
            TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=LID, sessione=s,
                                                  enrollment=e, data_completamento=completato, idoneo=True)
        return s

    def test_correzioni_di_integrita_dati_non_sono_differenze(self):
        # Edizione doppia annullata da «Corsi doppi», con l'iscrizione ritirata, accanto a quella di marzo.
        self._edizione("888-20260302", date(2026, 3, 2), date(2026, 3, 2), stato="ANNULLATA", iscrizione="RITIRATO")
        # Due edizioni lo stesso giorno nel corso accorpato: quella di HR TOOLS ha il codice 888.
        self._edizione("888-20260907", date(2026, 9, 7), date(2026, 9, 7), completato=date(2026, 9, 7))
        self._edizione("777-20260907", date(2026, 9, 7), date(2026, 9, 7))
        # Edizione lunga: il completamento è all'ultima presenza, non alla fine del corso.
        self._edizione("888-20260202", date(2026, 2, 2), date(2026, 2, 27), completato=date(2026, 2, 20))
        # Stessa edizione ma data fuori dal corso: resta da guardare.
        self._edizione("888-20260406", date(2026, 4, 6), date(2026, 4, 10), completato=date(2026, 4, 20))
        self.righe = [
            _riga(1, date(2026, 3, 2), date(2026, 3, 2)),
            _riga(7, date(2026, 9, 7), date(2026, 9, 7)),
            _riga(8, date(2026, 2, 2), date(2026, 2, 27)),
            _riga(9, date(2026, 4, 6), date(2026, 4, 10)),
        ]
        conf = self._analizza()
        self.assertEqual(conf.conteggi["esiti"], {"ok": 3, "completamento con altra data": 1})
        self.assertEqual(list(conf.righe.values_list("id_export", "gruppo")), [("9", R.DA_SISTEMARE)])

    def test_due_iscrizioni_valide_restano_da_sistemare(self):
        self._edizione("S-03-BIS", date(2026, 3, 2), date(2026, 3, 2))  # nessuna delle due col codice di HR TOOLS
        self.righe = [_riga(1, date(2026, 3, 2), date(2026, 3, 2))]
        conf = self._analizza()
        self.assertEqual(conf.conteggi["esiti"], {"iscrizione doppia": 1})

    def test_applica_con_foto_e_ripristina(self):
        conf = self._analizza()
        with patch.object(fimp, "_build_lookup_indexes", side_effect=_indici):
            esito = hc.applica(conf, self.user)
        self.assertEqual((esito["edizioni"], esito["iscrizioni"], esito["completamenti"], esito["date"]), (1, 1, 1, 1))
        nuova = TrainingSession.objects.get(corso=self.corso, data_inizio=date(2026, 5, 4))
        self.assertTrue(TrainingEmployeeRecord.objects.filter(sessione=nuova, legacy_anagrafica_id=LID,
                                                              data_completamento=date(2026, 5, 4)).exists())
        self.rec_ottobre.refresh_from_db()
        self.assertEqual(self.rec_ottobre.data_completamento, ESTRAZIONE)
        self.assertEqual(TrainingSnapshot.objects.filter(tipo=hc.TIPO_FOTO, giro=conf.giro).count(), 2)
        with self.assertRaises(ValueError):
            hc.applica(conf, self.user)  # una volta sola

        hc.ripristina(conf, self.user)
        self.rec_ottobre.refresh_from_db()
        self.assertEqual(self.rec_ottobre.data_completamento, date(2026, 10, 1))
        nuova.refresh_from_db()
        self.assertEqual(nuova.stato, "ANNULLATA")  # annullata, non cancellata
        self.assertFalse(TrainingEmployeeRecord.objects.filter(sessione=nuova).exists())
        self.assertTrue(TrainingEmployeeRecord.tutti.filter(sessione=nuova, annullato_il__isnull=False).exists())
        self.assertEqual(TrainingEnrollment.objects.get(sessione=nuova).stato, "RITIRATO")
        conf.refresh_from_db()
        self.assertIsNone(conf.applicato_il)

    def test_pagina_carica_e_cerca(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_hrtools_confronto")
        self.assertEqual(self.client.get(url).status_code, 200)
        with patch.object(fimp, "_read_rows", return_value=self.righe), \
             patch.object(fimp, "_build_lookup_indexes", side_effect=_indici):
            r = self.client.post(url, {"azione": "carica", "file": SimpleUploadedFile("courses-person.xlsx", b"x")})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(HrtoolsConfronto.objects.count(), 1)
        r = self.client.get(url, {"gruppo": R.DA_SISTEMARE, "q": "NESSUNO"})
        self.assertContains(r, "persona non trovata (codice fiscale)")
        self.assertNotContains(r, "nome e codice fiscale di due persone diverse</td>")
        self.assertContains(r, "Applica (foto prima)")
