"""Pagina presenze senza ricaricare: tutti presenti, selezione multipla, «Annulla», audit delle firmate."""
from __future__ import annotations

from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from .models_formazione import TrainingEnrollment, TrainingEnrollmentLesson, TrainingLesson
from .models_formazione import TrainingLessonAttendance as Presenza
from .tests_formazione_aula import A, B, _Base

C = 5103
CAMPI = ("legacy_anagrafica_id", "stato_presenza", "ore_effettive", "firma_ingresso", "firma_uscita", "ora_ingresso",
         "ora_uscita", "signature_status", "signature_method", "note", "registrato_da_id", "updated_at")


class PresenzeVelociTests(_Base):
    def setUp(self):
        super().setUp()
        self.ec = TrainingEnrollment.objects.create(sessione=self.s, legacy_anagrafica_id=C)

    def _post(self, nome, dati=None, **extra):
        extra.setdefault("HTTP_ACCEPT", "application/json")
        return self.client.post(reverse(f"anagrafica:formazione_{nome}", args=[self.s.pk, self.lz.pk]), dati or {}, **extra)

    def _firmata(self, lid, **campi):
        return Presenza.objects.create(lezione=self.lz, legacy_anagrafica_id=lid, **{
            "stato_presenza": "PRESENTE", "firma_ingresso": True, "ora_ingresso": time(8, 55),
            "signature_status": "FIRMATO", "signature_method": "DIGITALE", "note": "Firma\ndal telefono", **campi})

    def _foto(self):
        return (list(Presenza.objects.order_by("legacy_anagrafica_id").values_list(*CAMPI)),
                list(TrainingEnrollment.objects.order_by("pk").values_list("pk", "ore_frequentate", "percentuale_presenza")))

    def _audit(self, azione="presenza_modificata"):
        return [a.dettaglio for a in AuditLog.objects.filter(modulo="anagrafica.formazione", azione=azione).order_by("pk")]

    def test_tutti_presenti_non_tocca_chi_c_e_e_si_annulla(self):
        self._firmata(A, stato_presenza="PARZIALE", ore_effettive=Decimal("1"))
        TrainingEnrollment.objects.filter(pk=self.ec.pk).update(stato="RITIRATO")
        prima = self._foto()
        j = self._post("presenze_tutti").json()
        self.assertEqual((j["fatti"], len(j["righe"])), ([B], 3))
        riga = next(r for r in j["righe"] if r["id"] == B)
        self.assertEqual((riga["stato"], riga["ore_tot"], riga["pct"]), ("PRESENTE", 2.0, 100.0))
        self.assertEqual(Presenza.objects.get(legacy_anagrafica_id=A).stato_presenza, "PARZIALE")
        self.assertFalse(Presenza.objects.filter(legacy_anagrafica_id=C).exists())
        j = self._post("presenza_rapida", {"annulla": j["annulla"]}).json()
        self.assertEqual((j["fatti"], j["saltati"], j["righe"][0]["stato"]), ([B], {}, ""))
        self.assertEqual(self._foto(), prima)  # nessuna registrazione, percentuale di nuovo vuota
        self.assertEqual(self._audit("presenze_annullate")[0]["persone"], [B])

    def test_blocco_stesso_stato_e_stessi_orari(self):
        j = self._post("presenza_rapida", {"persone": [A, B], "stato": "PARZIALE", "ingresso": "09:30", "uscita": "11:00"}).json()
        self.assertEqual(j["fatti"], [A, B])
        self.assertEqual({(r["ore"], r["pct"]) for r in j["righe"]}, {(1.5, 75.0)})
        self.assertEqual(self._audit(), [])  # prime registrazioni: fuori dal registro
        self._post("presenza_rapida", {"persone": [A, B, C], "stato": "ASSENTE_GIUST"})
        self.assertEqual([(d["legacy_anagrafica_id"], d["stato_precedente"], d["stato_nuovo"]) for d in self._audit()],
                         [(A, "PARZIALE", "ASSENTE_GIUST"), (B, "PARZIALE", "ASSENTE_GIUST")])

    def test_stessi_numeri_dell_invio_classico(self):
        for lid, accept in ((A, "application/json"), (B, "text/html")):
            self._post("presenza_rapida", {"persone": lid, "legacy_anagrafica_id": lid, "stato": "PARZIALE",
                                           "ingresso": "10:00", "uscita": "11:00"}, HTTP_ACCEPT=accept)
        self.ea.refresh_from_db()
        self.eb.refresh_from_db()
        self.assertEqual((self.ea.ore_frequentate, self.ea.percentuale_presenza),
                         (self.eb.ore_frequentate, self.eb.percentuale_presenza))
        self.assertEqual(self.ea.percentuale_presenza, 50)

    def test_firmate_in_blocco_chiedono_conferma_e_restano_in_audit(self):
        self._firmata(A)
        self._firmata(B, signature_status="NESSUNA")  # firma spuntata a mano dal dettaglio: vale come firmata
        prima = self._foto()
        dati = {"persone": [A, B, C], "stato": "ASSENTE_INGIUST"}
        for conferma in ({}, {"firmate": 1}):
            r = self._post("presenza_rapida", {**dati, **conferma})
            self.assertEqual((r.status_code, r.json()["firmate"]), (409, 2))
        self.assertEqual((self._foto(), self._audit()), (prima, []))
        j = self._post("presenza_rapida", {**dati, "firmate": 2}).json()
        self.assertEqual(j["fatti"], [A, B, C])
        self.assertEqual([d["legacy_anagrafica_id"] for d in self._audit()], [A, B])
        self.assertTrue(Presenza.objects.get(legacy_anagrafica_id=A).firma_ingresso)
        # Annulla: tutto com'era, nota e autore compresi, e il ritorno è tracciato anche lui.
        self._post("presenza_rapida", {"annulla": j["annulla"]})
        self.assertEqual(self._foto(), prima)
        self.assertEqual([(d["legacy_anagrafica_id"], d["stato_nuovo"]) for d in self._audit() if d.get("annullamento")],
                         [(A, "PRESENTE"), (B, "PRESENTE")])

    def test_una_firmata_dalla_riga_senza_conferma_ma_in_audit(self):
        self._firmata(A)
        for accept in ("application/json", "text/html"):
            Presenza.objects.update(stato_presenza="PRESENTE", ore_effettive=None)
            self._post("presenza_rapida", {"persone": A, "legacy_anagrafica_id": A, "stato": "ASSENTE_INGIUST"}, HTTP_ACCEPT=accept)
        self.assertEqual([d["firma_precedente"] for d in self._audit()], ["FIRMATO", "FIRMATO"])

    def test_orari_a_mano_non_cambiano_l_ora_della_firma(self):
        self._firmata(A)
        j = self._post("presenza_rapida", {"persone": A, "stato": "PARZIALE", "ingresso": "09:30", "uscita": "10:30"}).json()
        p = Presenza.objects.get(legacy_anagrafica_id=A)
        self.assertEqual((p.ora_ingresso, p.ora_uscita, p.ore_effettive), (time(8, 55), time(10, 30), Decimal("1.00")))
        self.assertEqual((j["righe"][0]["ore"], self._audit()[0]["ore_nuove"]), (1.0, "1.00"))

    def test_stesso_stato_non_riscrive(self):
        p = self._firmata(A)
        self._post("presenza_rapida", {"persone": [A, B], "stato": "PRESENTE"})
        self.assertEqual(Presenza.objects.get(pk=p.pk).updated_at, p.updated_at)
        self.assertEqual(self._audit(), [])

    def test_annulla_non_tocca_chi_e_cambiato_ne_vale_per_altri(self):
        gettone = self._post("presenze_tutti").json()["annulla"]
        self._post("presenza_rapida", {"persone": B, "stato": "ASSENTE_INGIUST"})
        j = self._post("presenza_rapida", {"annulla": gettone}).json()
        self.assertEqual((j["fatti"], list(j["saltati"])), ([A, C], [str(B)]))
        self.assertEqual(Presenza.objects.get().legacy_anagrafica_id, B)
        self.assertEqual(self._post("presenza_rapida", {"annulla": "falso"}).status_code, 400)
        altra = TrainingLesson.objects.create(sessione=self.s, numero=2, data=self.lz.data, ora_inizio=time(14),
                                              ora_fine=time(16), argomento="Altra")
        r = self.client.post(reverse("anagrafica:formazione_presenza_rapida", args=[self.s.pk, altra.pk]),
                             {"annulla": gettone}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 400)

    def test_annulla_ricalcola_se_le_altre_giornate_sono_cambiate(self):
        altra = TrainingLesson.objects.create(sessione=self.s, numero=2, data=self.lz.data, ora_inizio=time(14),
                                              ora_fine=time(16), argomento="Altra")
        gettone = self._post("presenza_rapida", {"persone": A, "stato": "PRESENTE"}).json()["annulla"]
        self.client.post(reverse("anagrafica:formazione_presenza_rapida", args=[self.s.pk, altra.pk]),
                         {"persone": A, "stato": "PRESENTE"}, HTTP_ACCEPT="application/json")
        self._post("presenza_rapida", {"annulla": gettone})
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.ore_frequentate, self.ea.percentuale_presenza), (2, 50))

    def test_turni_ritirati_e_non_iscritti(self):
        altra = TrainingLesson.objects.create(sessione=self.s, numero=2, data=self.lz.data, ora_inizio=time(14),
                                              ora_fine=time(16), argomento="Altra")
        TrainingEnrollmentLesson.objects.create(enrollment=self.eb, lezione=altra)
        TrainingEnrollment.objects.filter(pk=self.ec.pk).update(stato="RITIRATO")
        j = self._post("presenza_rapida", {"persone": [A, B, C, 999], "stato": "PRESENTE"}).json()
        self.assertEqual((j["fatti"], set(j["saltati"])), ([A], {str(B), str(C), "999"}))
        self.assertEqual(Presenza.objects.count(), 1)

    def test_dettaglio_json_errori_e_annulla(self):
        dati = {"legacy_anagrafica_id": A, "stato_presenza": "PRESENTE", "ore_effettive": "9"}
        self.assertIn("superano la durata", self._post("presenza_set", dati).json()["errore"])
        self.assertFalse(Presenza.objects.exists())  # un modulo sbagliato non lascia una presenza
        self._firmata(A)
        prima = self._foto()
        j = self._post("presenza_set", {**dati, "ore_effettive": "1.5", "firma_ingresso": "on", "note": "x"}).json()
        self.assertEqual((j["righe"][0]["ore"], j["righe"][0]["pct"], j["righe"][0]["note"]), (1.5, 75.0, "x"))
        self.assertEqual(len(self._audit()), 1)
        self._post("presenza_rapida", {"annulla": j["annulla"]})
        self.assertEqual(self._foto(), prima)

    def test_rifiuti_in_json(self):
        dati = {"persone": A, "stato": "PRESENTE", "legacy_anagrafica_id": A, "stato_presenza": "PRESENTE"}
        rotte = ("presenze_tutti", "presenza_rapida", "presenza_set")
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.assertEqual([self._post(r, dati).status_code for r in rotte], [403] * 3)
        self.lz.data = timezone.localdate() + timedelta(days=1)
        self.lz.save()
        self.assertEqual([self._post(r, dati).status_code for r in rotte], [400] * 3)
        self.lz.data = timezone.localdate()
        self.lz.save()
        self.assertEqual(self._post("presenza_rapida", {"stato": "PRESENTE"}).status_code, 400)
        self.assertEqual(self._post("presenza_rapida", {"persone": A, "stato": "BOH"}).status_code, 400)
        self.assertEqual(self._post("presenza_rapida", {"persone": A, "stato": "PARZIALE", "ingresso": "12:00",
                                                        "uscita": "13:00"}).status_code, 400)
        gettone = self._post("presenze_tutti").json()["annulla"]
        self.s.stato = "COMPLETATA"
        self.s.save(update_fields=["stato"])
        self.assertEqual([self._post(r, dati).status_code for r in rotte], [409] * 3)
        self.assertEqual(self._post("presenza_rapida", {"annulla": gettone}).status_code, 409)
        self.assertEqual(Presenza.objects.count(), 3)

    def test_pagina_edizione_chiusa_solo_lettura(self):
        url = reverse("anagrafica:formazione_lezione_presenze", args=[self.s.pk, self.lz.pk])
        r = self.client.get(url)
        self.assertTrue(r.context["presenze_dati"]["modifica"])
        self.assertEqual([x["nome"] for x in r.context["righe"]], ["#5103", "BIANCHI LAURA", "ROSSI MARIO"])
        self.s.stato = "COMPLETATA"
        self.s.save(update_fields=["stato"])
        r = self.client.get(url)
        self.assertFalse(r.context["presenze_dati"]["modifica"])
        self.assertNotContains(r, 'id="pz-tutti"')
