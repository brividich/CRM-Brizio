"""Rilievi degli audit nel MOD.174: responsabile, osservazioni, scadenza della CAR, solleciti."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from gestione_specifiche import registro_ofi as reg
from gestione_specifiche.models import RegistroOFI, RegistroOFIEvento

from . import procedure_views as views
from .models import Audit, AuditEsito, AuditEsterno, AzioneCorrettivaAudit
from .procedure_forms import CarForm
from .services import audit as service
from .services.audit_automation import aggiungi_mesi, problemi_esito
from .tests_audit import AuditBase, _request


class RilieviNelRegistroTests(AuditBase):
    def _esito(self, **kwargs):
        dati = dict(audit=self.make_audit(stato=Audit.STATO_IN_CORSO), testo_aggiuntivo="Verifica", punti_aggiuntivi="7.2",
                    esito="OSS", evidenze="Evidenza sintetica", strutturato=True, documento="PR-QA", revisione_documento="1",
                    campione="3 lotti", data_verifica=timezone.localdate(), responsabile_azione=self.direzione)
        dati.update(kwargs)
        return AuditEsito.objects.create(**dati)

    def test_osservazione_crea_la_voce_con_il_responsabile(self):
        esito = service.salva_esito(self._esito(), utente=self.user)
        esito.refresh_from_db()
        self.assertEqual(esito.ofi.responsabile, self.direzione)
        self.assertEqual(esito.ofi.tipo, RegistroOFI.TIPO_OFI)
        self.assertIsNone(esito.ofi.data_richiesta)
        self.assertTrue(esito.ofi.opportunita.startswith("[Osservazione]"))

    def test_osservazione_senza_responsabile_resta_da_completare(self):
        esito = service.salva_esito(self._esito(responsabile_azione=None), utente=self.user)
        self.assertTrue(any("responsabile" in p for p in problemi_esito(esito)))
        self.assertFalse(RegistroOFI.objects.exists())


class ScadenzaCarTests(AuditBase):
    def setUp(self):
        super().setUp()
        self.oggi = timezone.localdate()

    def _voce(self, entro, *, ente=False):
        extra = {}
        if ente:
            audit = AuditEsterno.objects.create(tipo="CLIENTE", ente="Cliente X", data_inizio=self.oggi)
            extra = {"content_type": ContentType.objects.get_for_model(AuditEsterno), "object_id": audit.pk}
        return RegistroOFI.objects.create(numero=reg.prossimo_numero(), data_apertura=self.oggi, tipo="NC",
                                          data_richiesta=entro, **extra)

    def _nuova(self, voce):
        return AzioneCorrettivaAudit(registro=voce, data_richiesta=self.oggi)

    @patch("sistema_gestione.procedure_views._has_perm", return_value=True)
    def test_la_data_dell_ente_resta_dopo_il_salvataggio(self, _perm):
        entro = self.oggi + timedelta(days=20)
        voce = self._voce(entro, ente=True)
        self.assertEqual(CarForm(instance=self._nuova(voce)).initial["scadenza_concordata"], entro)
        views.car(_request(self.direzione, data={
            "azione": "salva", "versione": "0", "data_richiesta": self.oggi.isoformat(),
            "scadenza_concordata": entro.isoformat(), "responsabile": self.user.pk}), voce.pk)
        car = AzioneCorrettivaAudit.objects.get(registro=voce)
        voce.refresh_from_db()
        self.assertEqual((voce.data_richiesta, car.scadenza_chiusura, car.scadenza_analisi), (entro, entro, entro))
        self.assertTrue(CarForm(instance=car).fields["scadenza_concordata"].disabled)

    def test_oltre_tre_mesi_solo_per_cliente_o_ente(self):
        entro = aggiungi_mesi(self.oggi, 5)
        dati = {"versione": 0, "data_richiesta": self.oggi, "scadenza_concordata": entro, "responsabile": self.user.pk}
        interna = CarForm(dati, instance=self._nuova(self._voce(entro)))
        self.assertIn("scadenza_concordata", interna.errors)
        self.assertIsNone(interna.initial.get("scadenza_concordata"))
        self.assertNotIn("scadenza_concordata", CarForm(dati, instance=self._nuova(self._voce(entro, ente=True))).errors)


class SollecitiRegistroTests(AuditBase):
    def setUp(self):
        super().setUp()
        self.oggi = timezone.localdate()
        self.user.email = "resp@example.com"
        self.user.save()

    def _voce(self, giorni, **extra):
        dati = {"responsabile": self.user, **extra}
        return RegistroOFI.objects.create(numero=reg.prossimo_numero(), data_apertura=self.oggi,
                                          data_richiesta=self.oggi + timedelta(days=giorni), **dati)

    def test_avviso_prima_poi_uno_a_settimana(self):
        from gestione_specifiche.tasks import run_registro_ofi_solleciti

        voce = self._voce(5)
        with patch("core.email_utils.send_hub_mail") as invia:
            run_registro_ofi_solleciti()
            run_registro_ofi_solleciti()
        self.assertEqual(invia.call_count, 1)

        def quando(giorno):
            return [v.pk for v in reg.voci_da_sollecitare(giorno, giorni=7)]

        self.assertEqual(quando(voce.data_richiesta), [])
        scaduta = voce.data_richiesta + timedelta(days=1)
        self.assertEqual(quando(scaduta), [voce.pk])
        evento = reg.registra_evento(voce, "SOLLECITO")
        RegistroOFIEvento.objects.filter(pk=evento.pk).update(quando=timezone.now() + timedelta(days=6))
        self.assertEqual(quando(scaduta + timedelta(days=3)), [])
        self.assertEqual(quando(scaduta + timedelta(days=7)), [voce.pk])

    def test_senza_destinatari_resta_da_sollecitare(self):
        voce = self._voce(-1, responsabile=None)
        self.assertEqual(reg.invia_reminder_ofi()["inviati"], 0)
        voce.refresh_from_db()
        self.assertFalse(voce.reminder_inviato)
        self.assertFalse(voce.eventi.exists())

    def test_scaduta_con_car_aperta_la_sollecita_la_car(self):
        voce = self._voce(-1)
        AzioneCorrettivaAudit.objects.create(registro=voce, data_richiesta=self.oggi, responsabile=self.user)
        self.assertEqual(reg.voci_da_sollecitare(giorni=7), [])
