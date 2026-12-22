"""Difetti corretti il 22/12/2026: foglio firme, presenza parziale, giornata tolta, idoneità, libretto."""
from __future__ import annotations

from datetime import time, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog
from .forms import TrainingLessonAttendanceForm
from .models_formazione import TrainingEmployeeRecord, TrainingLesson
from .models_formazione import TrainingLessonAttendance as Presenza
from .services.formazione_iscrizioni import dati_attuali, salva_iscrizione
from .services.formazione_preparazione import togli_giornate
from .services.formazione_presenze import applica_firme_lezione
from .tests_formazione_aula import A, B, _Base


class DifettiTests(_Base):
    def _p(self, lid=A, **campi):
        return Presenza.objects.create(lezione=self.lz, legacy_anagrafica_id=lid, **campi)

    def _compila(self, **dati):
        return self.client.post(reverse("anagrafica:formazione_registro_autocompila", args=[self.s.pk, self.lz.pk]), dati)

    def _audit(self):
        return [a.dettaglio for a in AuditLog.objects.filter(azione="presenza_modificata").order_by("pk")]

    def test_firma_dal_telefono_resta_e_si_aggiunge_l_uscita(self):
        quando = timezone.now() - timedelta(hours=2)
        p = self._p(stato_presenza="PARZIALE", ore_effettive=Decimal("1.5"), firma_ingresso=True, ora_ingresso=time(9, 30),
                    signature_status="FIRMATO", signature_method="DIGITALE", signed_at=quando)
        self._compila(**{f"ingresso_{A}": "1", f"uscita_{A}": "1"})
        p.refresh_from_db()
        self.assertEqual((p.stato_presenza, p.ore_effettive, p.firma_uscita, p.signature_method, p.signed_at),
                         ("PARZIALE", Decimal("1.50"), True, "DIGITALE", quando))
        self.assertEqual([(d["legacy_anagrafica_id"], d["firme_aggiunte"]) for d in self._audit()], [(A, ["uscita"])])
        self._compila(**{f"ingresso_{A}": "1", f"uscita_{A}": "1"})
        self.assertEqual(len(self._audit()), 1)  # niente di nuovo, niente da scrivere

    def test_presente_a_mano_con_una_sola_firma_resta_presente(self):
        p = self._p(stato_presenza="PRESENTE")
        applica_firme_lezione(self.lz, {A: (True, False)})
        p.refresh_from_db()
        self.assertEqual((p.stato_presenza, p.firma_ingresso, p.signature_method), ("PRESENTE", True, "UPLOAD"))

    def test_assente_segnalato_e_cambiato_solo_su_richiesta(self):
        p = self._p(stato_presenza="ASSENTE_GIUST", ore_effettive=Decimal("0"))
        firme = {f"ingresso_{A}": "1", f"uscita_{A}": "1"}
        r = self.client.get(self._compila(**firme).url)
        self.assertContains(r, "risultano assenti")
        p.refresh_from_db()
        self.assertEqual((p.stato_presenza, p.firma_ingresso), ("ASSENTE_GIUST", False))
        self._compila(sostituisci="1", **firme)
        p.refresh_from_db()
        self.ea.refresh_from_db()
        self.assertEqual((p.stato_presenza, p.ore_effettive, self.ea.percentuale_presenza), ("PRESENTE", None, 100))
        self.assertEqual((self._audit()[0]["stato_precedente"], self._audit()[0]["stato_nuovo"]), ("ASSENTE_GIUST", "PRESENTE"))

    def test_seconda_firma_completa_il_parziale_nato_dal_foglio(self):
        applica_firme_lezione(self.lz, {A: (True, False)})
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.ore_frequentate, self.ea.percentuale_presenza), (1, 50))
        applica_firme_lezione(self.lz, {A: (False, True)})
        self.ea.refresh_from_db()
        self.assertEqual((Presenza.objects.get().stato_presenza, self.ea.ore_frequentate), ("PRESENTE", 2))

    def test_autocompila_senza_firme_gia_spuntate(self):
        self._p(stato_presenza="PRESENTE", firma_ingresso=True)
        r = self.client.get(reverse("anagrafica:formazione_lezione_presenze", args=[self.s.pk, self.lz.pk]))
        self.assertContains(r, f'name="ingresso_{A}" value="1"> <span class="muted">già registrata</span>')
        self.assertNotContains(r, 'value="1" checked')

    def test_parziale_a_zero_ore_vale_zero_e_il_modulo_chiede_le_ore(self):
        from .views._helpers import _presenze_calcolate
        p = self._p(stato_presenza="PARZIALE", ore_effettive=Decimal("0"))
        self.assertEqual(_presenze_calcolate(self.s, [self.ea])[self.ea.pk], (0.0, 0.0))
        for ore, valido in (("", False), ("0", False), ("1", True)):
            form = TrainingLessonAttendanceForm({"stato_presenza": "PARZIALE", "ore_effettive": ore}, instance=p)
            self.assertEqual(form.is_valid(), valido, ore)

    def test_togliere_una_giornata_ricalcola_solo_chi_ha_presenze(self):
        seconda = TrainingLesson.objects.create(sessione=self.s, numero=2, data=self.lz.data, ora_inizio=time(14),
                                                ora_fine=time(16), argomento="Giornata 2")
        applica_firme_lezione(self.lz, {A: (True, True)})
        self.ea.refresh_from_db()
        self.assertEqual(self.ea.percentuale_presenza, 50)
        type(self.eb).objects.filter(pk=self.eb.pk).update(ore_frequentate=7, percentuale_presenza=90)
        togli_giornate(self.s, [seconda.pk])
        self.ea.refresh_from_db()
        self.eb.refresh_from_db()
        self.assertEqual((self.ea.percentuale_presenza, self.eb.ore_frequentate, self.eb.percentuale_presenza), (100, 7, 90))
        togli_giornate(self.s, [self.lz.pk])
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.ore_frequentate, self.ea.percentuale_presenza), (0, None))

    def test_idoneo_non_inviato_resta_non_indicato(self):
        dati = dati_attuali(self.ea)
        del dati["idoneo"], dati["verifica_superata"]
        self.assertTrue(salva_iscrizione(self.ea, {**dati, "note": "x"}, self.admin).ok)
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.idoneo, self.ea.verifica_superata, self.ea.note), (None, None, "x"))

    def _a_libretto(self, **campi):
        ieri = timezone.localdate() - timedelta(days=1)
        self.ea.stato = "RITIRATO"
        self.ea.save()
        return TrainingEmployeeRecord.objects.create(corso=self.corso, sessione=self.s, enrollment=self.ea,
                                                     legacy_anagrafica_id=A, data_completamento=ieri, **campi)

    def test_completare_chi_e_gia_a_libretto(self):
        rec = self._a_libretto()
        esito = salva_iscrizione(self.ea, {**dati_attuali(self.ea), "stato": "COMPLETATO", "idoneo": "1"}, self.admin, forza=True)
        self.assertTrue(esito.ok, esito)
        self.ea.refresh_from_db()
        self.assertEqual((self.ea.stato, self.ea.data_completamento), ("COMPLETATO", rec.data_completamento))
        self.assertEqual(TrainingEmployeeRecord.objects.count(), 1)

    def test_libretto_non_idoneo_va_prima_annullato(self):
        self._a_libretto(idoneo=False)
        esito = salva_iscrizione(self.ea, {**dati_attuali(self.ea), "stato": "COMPLETATO", "idoneo": "1"}, self.admin, forza=True)
        self.assertIn("non idoneo", esito.errori[0])
