"""Digest e promemoria fermi nei giorni di chiusura, con recupero al rientro."""
from __future__ import annotations

from datetime import date, datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assenze.models import ChiusuraAziendale
from automazioni import chiusure, managed_flows
from core import calendario_it
from core.notifiche import giorno_di_promemoria

# Chiusura da giovedì 24/12/2026 a mercoledì 6/1/2027; si rientra giovedì 7/1.
DAL, AL, RIENTRO = date(2026, 12, 24), date(2027, 1, 6), date(2027, 1, 7)


class _Base(TestCase):
    def setUp(self):
        calendario_it.svuota_cache()
        self.addCleanup(calendario_it.svuota_cache)
        ChiusuraAziendale.objects.create(data_inizio=DAL, data_fine=AL, descrizione="Chiusura natalizia")

    def oggi(self, giorno: date, ora: int = 9):
        adesso = timezone.make_aware(datetime(giorno.year, giorno.month, giorno.day, ora))
        p = mock.patch("django.utils.timezone.now", return_value=adesso)
        p.start()
        self.addCleanup(p.stop)

    def nel_lavoro(self, codice: str):
        token = managed_flows._invocation.set({"code": codice})
        self.addCleanup(managed_flows._invocation.reset, token)


class FermoTests(_Base):
    def test_fermo_in_chiusura_e_festivita_non_negli_altri_giorni(self):
        self.assertEqual(chiusure.fermo_oggi("system_digest", date(2026, 12, 30)), "Chiusura natalizia")
        self.assertEqual(chiusure.fermo_oggi("system_digest", date(2027, 6, 2)), "Festa della Repubblica")
        self.assertEqual(chiusure.fermo_oggi("system_digest", RIENTRO), "")
        self.assertEqual(chiusure.fermo_oggi("system_digest", date(2027, 1, 9)), "")  # sabato qualunque

    def test_fine_settimana_fra_due_giorni_chiusi(self):
        # Chiusure scritte solo sui feriali: 31/12 e 4-5/1, con l'1 e il 6 festivi.
        ChiusuraAziendale.objects.all().delete()
        for dal, al in ((date(2026, 12, 31), date(2026, 12, 31)), (date(2027, 1, 4), date(2027, 1, 5))):
            ChiusuraAziendale.objects.create(data_inizio=dal, data_fine=al, descrizione="Chiusura")
        calendario_it.svuota_cache()
        for g in (2, 3):
            self.assertEqual(chiusure.fermo_oggi("system_digest", date(2027, 1, g)), "Chiusura")
        # Domenica 27/12: prima è festa, ma il lunedì si lavora.
        self.assertEqual(chiusure.fermo_oggi("system_digest", date(2026, 12, 27)), "")
        self.assertEqual(len(chiusure.calcola_saltati("system_digest", RIENTRO)), 7)  # dal 31/12 al 6/1

    def test_eccezioni_altri_lavori_e_interruttore(self):
        giorno = date(2026, 12, 30)
        for codice in (*chiusure.ECCEZIONI_DI_SERIE, "automation_queue", "security_cycle"):
            self.assertEqual(chiusure.fermo_oggi(codice, giorno), "", codice)
        chiusure.salva(attivo=False, eccezioni=[])
        self.assertEqual(chiusure.fermo_oggi("system_digest", giorno), "")

    def test_se_il_calendario_non_si_legge_l_avviso_parte(self):
        with mock.patch.object(chiusure, "giorni_chiusi", side_effect=RuntimeError("db")), self.assertLogs(
                "automazioni.chiusure", "ERROR"):
            self.assertEqual(chiusure.fermo_oggi("system_digest", date(2026, 12, 30)), "")

    def test_il_flusso_salta_il_giro_ma_non_esegui_ora_ne_le_escalation(self):
        self.oggi(date(2026, 12, 30))
        self.assertEqual(managed_flows.run_managed_flow("system_digest")["reason"], "chiusura")
        with mock.patch.object(managed_flows.ManagedFlow.objects, "select_for_update",
                               side_effect=RuntimeError("raggiunto")):
            for codice, ignora in (("system_digest", True), ("anomalie_escalation", False)):
                with self.assertRaisesMessage(RuntimeError, "raggiunto"):
                    managed_flows.run_managed_flow(codice, ignora_sospensione=ignora)

    def test_presa_visione_aggiorna_ma_non_sollecita(self):
        from procedure_refresh.tasks import run_assignment_lifecycle

        self.oggi(date(2026, 12, 30))
        with mock.patch("procedure_refresh.modifiche.solleciti") as solleciti:
            self.assertTrue(run_assignment_lifecycle()["chiusura"])
        solleciti.assert_not_called()


class RecuperoTests(_Base):
    def test_promemoria_a_giorno_esatto_recuperato_al_rientro(self):
        self.oggi(RIENTRO)
        # Mancano 5 giorni: i «7 giorni» cadevano il 5/1, dentro la chiusura.
        self.assertFalse(giorno_di_promemoria(5))  # fuori da un lavoro non cambia niente
        self.nel_lavoro("visite_expiry_reminders")
        self.assertTrue(giorno_di_promemoria(5))
        # 100 giorni: nessuna soglia nella chiusura.
        self.assertFalse(giorno_di_promemoria(100))

    def test_il_giorno_dopo_non_si_ripete(self):
        self.oggi(date(2027, 1, 8))
        self.nel_lavoro("visite_expiry_reminders")
        self.assertEqual(chiusure.giorni_saltati(), ())
        self.assertFalse(giorno_di_promemoria(4))

    def test_chi_non_si_ferma_non_recupera(self):
        self.oggi(RIENTRO)
        self.nel_lavoro("formazione_session_reminders")
        self.assertEqual(chiusure.giorni_saltati(), ())

    def test_lavoro_lun_ven_recupera_il_venerdi_festivo_il_lunedi(self):
        # Venerdì 1/1/2027 festivo: senza la chiusura, il lunedì 4 lo recupera anche dopo il fine settimana.
        ChiusuraAziendale.objects.all().delete()
        calendario_it.svuota_cache()
        lunedi = date(2027, 1, 4)
        self.assertEqual(chiusure.calcola_saltati("caporeparto_morning_digest", lunedi), (date(2027, 1, 1),))
        # Il giornaliero 7/7 ha già girato sabato e domenica.
        self.assertEqual(chiusure.calcola_saltati("system_digest", lunedi), ())

    def test_mail_hr_del_lunedi_parte_al_rientro(self):
        from anagrafica.services.promemoria_scadenze import mail_hr_oggi

        self.oggi(RIENTRO)
        self.assertFalse(mail_hr_oggi([], 60, RIENTRO))
        self.nel_lavoro("visite_expiry_reminders")
        self.assertTrue(mail_hr_oggi([], 60, RIENTRO))

    def test_settimanali_e_mensili_ripartono_una_volta(self):
        codici = chiusure.da_recuperare(RIENTRO)
        for codice in ("scadenzario_riepilogo_mensile", "visite_mediche_digest", "formazione_audit_digest",
                       "idoneita_digest"):
            self.assertIn(codice, codici)
        self.assertNotIn("system_digest", codici)  # oggi gira già da solo
        self.assertEqual(chiusure.da_recuperare(date(2027, 1, 8)), [])
        self.assertEqual(chiusure.da_recuperare(date(2026, 12, 30)), [])

    def test_recupero_accoda_solo_i_flussi_installati(self):
        managed_flows.install_flows()
        self.oggi(RIENTRO)
        with mock.patch("django_q.tasks.async_task") as accoda:
            esito = chiusure.recupera_dopo_chiusura()
        self.assertEqual([c.args[1] for c in accoda.call_args_list], esito["recuperati"])
        self.assertIn("idoneita_digest", esito["recuperati"])


class PaginaTests(_Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser("chi_admin", "chi@x.local", "x"))
        self.url = reverse("admin_portale:automazioni_pianificati")

    def test_pagina_mostra_stato_e_salva(self):
        with mock.patch.object(chiusure, "giorni_chiusi", return_value={timezone.localdate(): "Chiusura di prova"}):
            r = self.client.get(self.url)
        self.assertContains(r, "Fermo oggi: Chiusura di prova")
        self.assertContains(r, "anche nei giorni di chiusura")
        r = self.client.post(reverse("admin_portale:automazioni_pianificati_action"),
                             {"action": "chiusure", "attivo": "1", "eccezioni": ["system_digest", "inventato"]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(chiusure.impostazioni(), {"attivo": True, "eccezioni": {"system_digest"}})
        self.client.post(reverse("admin_portale:automazioni_pianificati_action"), {"action": "chiusure"})
        self.assertEqual(chiusure.impostazioni(), {"attivo": False, "eccezioni": set()})
