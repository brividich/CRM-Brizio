"""Riapertura: chi riaccende cosa, deleghe, avvisi al rientro, rimandi e promemoria recuperati. Dati sintetici."""
from __future__ import annotations

import datetime as dt
import importlib
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.models import Notifica, Profile

from . import riapertura as servizio
from .models import ChecklistTaskTemplate, ChiusuraEvento, ChiusuraInvio, ChiusuraProposta, ChiusuraVoce, Riaccensione
from .services import (
    ChecklistStatoError, conferma_voce, crea_evento_con_voci, destinatari_completamento,
    dipendente_di, giorni_dopo_inizio, invia_promemoria_automatici,
    legacy_id_di, recupera_promemoria, rimanda_voce, segna_eccezione,
)
from .tests_scadenze import _alle, _persona

User = get_user_model()
INIZIO, FINE, RIENTRO = dt.date(2026, 12, 23), dt.date(2027, 1, 6), dt.date(2027, 1, 7)
ASSENZE = "checklist_operativa.riapertura.assenze_il"


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, DEFAULT_FROM_EMAIL="noreply@example.com",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class Base(TestCase):
    def setUp(self):
        self.user, self.mario = _persona("ri-mario", "Mario", "Rossi", "mario@example.com")
        self.user2, self.anna = _persona("ri-anna", "Anna", "Bianchi", "anna@example.com")
        self.admin = User.objects.create_superuser(username="ri-admin", password="x", email="admin@example.com")
        UtenteLegacy.objects.create(id=self.admin.id, nome="ri-admin", email="admin@example.com", password="x")
        Profile.objects.update_or_create(user=self.admin, defaults={"legacy_user_id": self.admin.id})
        ChecklistTaskTemplate.objects.update(attivo=False)
        self.t = ChecklistTaskTemplate.objects.create(
            ordine=1, descrizione="Spegnere caldaia", responsabile=self.mario, da_riaccendere=True,
            riaccensione_testo="Riaccendere caldaia", riaccensione_anticipo_min=120)
        ChecklistTaskTemplate.objects.create(ordine=2, descrizione="Avvisare vigilanza", responsabile=self.mario)
        self.evento, _ = crea_evento_con_voci(
            ChiusuraEvento(nome="Chiusura demo", data_inizio=INIZIO, data_fine=FINE), user=self.admin)
        self.voce = self.evento.voci.get(template=self.t)
        self.r = self.voce.riaccensione
        self.client.force_login(self.user)
        p = mock.patch(ASSENZE, return_value={})
        self.assenze = p.start()
        self.addCleanup(p.stop)

    def _conferma(self, **dati):
        return self.client.post(reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma", **dati})

    def _azione(self, azione, utente=None, **dati):
        self.client.force_login(utente or self.user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("checklist_operativa:riaccensione", args=[self.r.pk]), {"azione": azione, **dati})

    def _ricarica(self):
        self.r = Riaccensione.objects.get(pk=self.r.pk)
        return self.r


class NascitaTests(Base):
    def test_solo_le_mansioni_da_riaccendere_e_orario_con_anticipo(self):
        self.assertEqual(Riaccensione.objects.filter(voce__evento=self.evento).count(), 1)
        self.assertEqual(self.evento.riapertura_il, RIENTRO)
        self.assertEqual(self._ricarica().limite, _alle(RIENTRO, 5, 30))
        self.assertEqual(self.r.responsabile, self.mario)

    def test_rientro_salta_festivi_e_fine_settimana(self):
        self.assertEqual(servizio.giorno_riapertura(dt.date(2026, 12, 24)), dt.date(2026, 12, 28))
        self.assertIsNone(servizio.giorno_riapertura(None))

    def test_stato_segue_la_voce(self):
        self.assertEqual(self._ricarica().stato, "da_verificare")
        conferma_voce(self.voce.pk, self.mario)
        self.assertEqual(self._ricarica().stato, "da_fare")
        ChiusuraVoce.objects.filter(pk=self.voce.pk).update(esito="non_serve")
        self.assertEqual(self._ricarica().stato, "accesa")

    def test_migrazione_spunta_le_mansioni_storiche_senza_toccare_le_altre(self):
        m = importlib.import_module("checklist_operativa.migrations.0011_mansioni_da_riaccendere")
        storica = ChecklistTaskTemplate.objects.get(ordine=7, descrizione__startswith="Spegnere caldaia")
        self.assertTrue(storica.da_riaccendere)
        ChecklistTaskTemplate.objects.filter(pk=storica.pk).update(
            descrizione="Altra mansione", da_riaccendere=False, riaccensione_testo="")
        m.forwards(apps, None)
        storica.refresh_from_db()
        self.assertFalse(storica.da_riaccendere)
        self.assertFalse(ChecklistTaskTemplate.objects.get(ordine=2, descrizione="Avvisare Vigilanza.").da_riaccendere)


class ConfermaTests(Base):
    def test_senza_scelta_non_si_conferma(self):
        self._conferma()
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)

    def test_me_ne_occupo_io_con_orario_diverso(self):
        self._conferma(riaccende="io", entro="2027-01-07T06:15", nota_riaccensione="Controllare la pressione")
        r = self._ricarica()
        self.assertTrue(r.voce.confermato)
        self.assertEqual((r.responsabile, r.limite, r.nota), (self.mario, _alle(RIENTRO, 6, 15), "Controllare la pressione"))

    def test_orario_non_toccato_non_diventa_fisso(self):
        self._conferma(riaccende="io", entro="2027-01-07T05:30")
        self.assertIsNone(self._ricarica().entro_il)

    def test_delega_resta_al_titolare_finche_non_accetta(self):
        with self.captureOnCommitCallbacks(execute=True):
            self._conferma(riaccende="delega", delegato=self.anna.pk)
        r = self._ricarica()
        self.assertEqual((r.responsabile, r.delega_a), (self.mario, self.anna))
        self.assertIn(["anna@example.com"], [m.to for m in mail.outbox])
        self._azione("accetta", self.user2)
        r = self._ricarica()
        self.assertEqual((r.responsabile, r.delega_a, r.delegata_da), (self.anna, None, self.mario))
        self.assertTrue(Notifica.objects.filter(legacy_user_id=self.user.id, messaggio__contains="ha accettato").exists())

    def test_delegato_assente_o_mancante_non_conferma_nulla(self):
        self.assenze.return_value = {self.anna.pk: "assente"}
        self._conferma(riaccende="delega", delegato=self.anna.pk)
        self._conferma(riaccende="delega")
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)
        self.assertIsNone(self._ricarica().delega_a)

    def test_voce_normale_si_conferma_come_prima(self):
        altra = self.evento.voci.exclude(pk=self.voce.pk).get()
        self.client.post(reverse("checklist_operativa:conferma", args=[altra.pk]), {"azione": "conferma"})
        altra.refresh_from_db()
        self.assertTrue(altra.confermato)


class AzioniTests(Base):
    def test_rifiuto_torna_a_chi_ha_delegato(self):
        servizio.delega(self.r.pk, self.mario, self.anna)
        self._azione("rifiuta", self.user2)
        r = self._ricarica()
        self.assertEqual((r.responsabile, r.delega_a), (self.mario, None))
        self.assertIn("Delega non accettata", " ".join(m.subject for m in mail.outbox))

    def test_solo_il_delegato_accetta_e_solo_il_titolare_delega(self):
        servizio.delega(self.r.pk, self.mario, self.anna)
        self.assertEqual(self._azione("accetta", self.user).status_code, 403)
        self.assertEqual(self._azione("delega", self.user2, delegato=self.mario.pk).status_code, 403)

    def test_prendi_solo_se_scoperta(self):
        self._azione("prendi", self.user2)
        self.assertEqual(self._ricarica().responsabile, self.mario)
        self.assenze.return_value = {self.mario.pk: "assente"}
        self._azione("prendi", self.user2)
        self.assertEqual(self._ricarica().responsabile, self.anna)

    def test_riacceso_da_un_collega_e_annulla(self):
        conferma_voce(self.voce.pk, self.mario)
        self._azione("riacceso", self.user2)
        r = self._ricarica()
        self.assertEqual((r.fatta, r.fatta_da), (True, self.anna))
        self.assertTrue(Notifica.objects.filter(legacy_user_id=self.user.id, messaggio__contains="l'ha già fatta").exists())
        self.assertEqual(self._azione("annulla", self.user).status_code, 403)
        self._azione("annulla", self.user2)
        self.assertFalse(self._ricarica().fatta)

    def test_funziona_a_chiusura_archiviata(self):
        for v in self.evento.voci.all():
            conferma_voce(v.pk, self.mario)
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.is_chiusa)
        self.assertEqual(servizio.evento_riapertura(), self.evento)
        self._azione("riacceso")
        self.assertTrue(self._ricarica().fatta)

    def test_json_per_le_mie_attivita(self):
        r = self.client.post(reverse("checklist_operativa:riaccensione", args=[self.r.pk]), {"action": "done"},
                             HTTP_ACCEPT="application/json")
        self.assertEqual(r.json()["ok"], True)

    def test_spostare_il_rientro_sposta_gli_orari_e_solo_chi_gestisce(self):
        Riaccensione.objects.filter(pk=self.r.pk).update(entro_il=_alle(RIENTRO, 6, 0), promemoria_il=timezone.now())
        url = reverse("checklist_operativa:evento_riapertura", args=[self.evento.pk])
        dati = {"riapertura_il": "2027-01-08", "riapertura_ora": "08:30"}
        self.assertEqual(self.client.post(url, dati).status_code, 403)
        self.client.force_login(self.admin)
        self.client.post(url, dati)
        r = self._ricarica()
        self.assertEqual(r.limite, _alle(dt.date(2027, 1, 8), 7, 0))
        self.assertIsNone(r.promemoria_il)
        self.client.post(url, {"riapertura_il": "2027-01-05", "riapertura_ora": "08:30"})
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.riapertura_il, dt.date(2027, 1, 8))


class PagineTests(Base):
    def test_riapertura_nei_vari_stati(self):
        url = reverse("checklist_operativa:riapertura")
        self.assertContains(self.client.get(url), "spegnimento mai confermato")
        self.assenze.return_value = {self.mario.pk: "assente"}
        pagina = self.client.get(url)
        self.assertContains(pagina, "Scoperte: serve qualcuno")
        self.assertContains(pagina, "quel giorno risulta assente")
        segna_eccezione(self.voce.pk, self.mario, "Resta accesa", "non_serve")
        self.assertContains(self.client.get(url), "Rimaste accese")

    def test_gestione_scheda_e_configurazione(self):
        self.assertContains(self.client.get(reverse("checklist_operativa:gestione")), "data-co-rientro")
        self.client.force_login(self.admin)
        self.assenze.return_value = {self.mario.pk: "assente"}
        scheda = self.client.get(reverse("checklist_operativa:evento_detail", args=[self.evento.pk]))
        self.assertContains(scheda, "risultano assenti e le loro voci non hanno un vice")
        self.assertContains(self.client.get(reverse("checklist_operativa:configurazione")), "Riaccendere caldaia")

    def test_senza_riaccensioni(self):
        ChiusuraEvento.objects.all().delete()
        self.assertContains(self.client.get(reverse("checklist_operativa:riapertura")), "Niente da riaccendere")

    def test_mie_attivita_non_conferma_alla_cieca_una_voce_da_riaccendere(self):
        from .services import voci_per_mie_attivita

        request = mock.Mock(user=self.user, legacy_user=None)
        righe = {r["title"]: r for r in voci_per_mie_attivita(request)}
        self.assertNotIn("done_url", righe["Spegnere caldaia"])
        self.assertIn("done_url", righe["Avvisare vigilanza"])
        conferma_voce(self.voce.pk, self.mario)
        self.assertIn("Riaccendere caldaia", {r["title"] for r in voci_per_mie_attivita(request)})


class AvvisiTests(Base):
    def _giro(self, giorno, ore, minuti=0):
        return servizio.controlla_riaperture(_alle(giorno, ore, minuti))

    def test_preavviso_promemoria_sollecito_allarme(self):
        conferma_voce(self.voce.pk, self.mario)
        self.assertEqual(self._giro(INIZIO, 6, 50)["preavvisi"], 0)
        self.assertEqual(self._giro(INIZIO, 7, 0)["preavvisi"], 1)
        self.assertEqual(self._giro(INIZIO, 7, 10)["preavvisi"], 0)
        self.assertEqual(self._giro(RIENTRO, 4, 20)["promemoria"], 0)
        self.assertEqual(self._giro(RIENTRO, 4, 30)["promemoria"], 1)  # un'ora prima delle 5:30, non alle 7
        self.assertEqual(self._giro(RIENTRO, 5, 45)["solleciti"], 1)
        self.assertEqual(self._giro(RIENTRO, 5, 50), {"preavvisi": 0, "promemoria": 0, "solleciti": 0, "allarmi": 0})
        self.assertEqual(self._giro(RIENTRO, 6, 0)["allarmi"], 1)
        self.assertEqual(self._giro(RIENTRO, 6, 10)["allarmi"], 0)
        self.assertEqual(self._giro(RIENTRO, 6, 30)["allarmi"], 1)
        allarme = [m for m in mail.outbox if m.subject.startswith("[ALLARME]")][0]
        self.assertEqual(set(allarme.to), {"mario@example.com", "admin@example.com"})
        self.assertIn("riaccensione non confermata", allarme.alternatives[0][0])
        self.assertTrue(ChiusuraInvio.objects.filter(tipo=ChiusuraInvio.TIPO_RIAPERTURA_ALLARME).exists())
        self.assertEqual(len(servizio.allarmi_riapertura_per(self.user.id)), 1)
        self.assertEqual(servizio.allarmi_riapertura_per(self.user2.id), [])
        Profile.objects.get_or_create(user=self.user, defaults={"legacy_user_id": self.user.id})
        self.assertContains(self.client.get(reverse("checklist_operativa:gestione")), "ALLARME checklist riapertura")

    def test_rimasta_accesa_o_gia_riaccesa_niente_avvisi(self):
        segna_eccezione(self.voce.pk, self.mario, "Resta accesa", "non_serve")
        self.assertEqual(sum(self._giro(RIENTRO, 6, 0).values()), 0)

    def test_riapertura_vecchia_non_avvisa(self):
        self.assertEqual(sum(self._giro(RIENTRO + dt.timedelta(days=8), 6, 0).values()), 0)


class ChiusuraAffidabileTests(Base):
    def test_rimanda_vuole_giorno_futuro_e_motivo(self):
        domani = timezone.localdate() + dt.timedelta(days=1)
        for giorno, motivo in ((None, "x"), (domani, " "), (timezone.localdate() - dt.timedelta(days=1), "x")):
            with self.assertRaises(ChecklistStatoError):
                rimanda_voce(self.voce.pk, self.mario, giorno, None, motivo)
        with self.captureOnCommitCallbacks(execute=True):
            self._conferma(azione="rimanda", da_fare_il=domani.isoformat(), entro_le="09:00", note="Si lavora sabato")
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)
        self.assertEqual((self.voce.da_fare_il, self.voce.entro_le), (domani, dt.time(9, 0)))
        self.assertIn("Si lavora sabato", self.voce.note)
        self.assertTrue(Notifica.objects.filter(legacy_user_id=self.admin.id, messaggio__contains="ha rimandato").exists())

    def test_solleciti_dopo_l_inizio(self):
        self.assertEqual(giorni_dopo_inizio(self.evento)[:3], [dt.date(2026, 12, 24), RIENTRO, dt.date(2027, 1, 14)])
        self.assertEqual(invia_promemoria_automatici(oggi=dt.date(2026, 12, 24))["eventi"], 1)
        self.assertEqual(invia_promemoria_automatici(oggi=dt.date(2026, 12, 25))["eventi"], 0)
        self.evento.solleciti_dopo_inizio = False
        self.evento.save()
        self.assertEqual(invia_promemoria_automatici(oggi=RIENTRO)["eventi"], 0)

    def test_chiusura_nata_tardi_riceve_il_promemoria(self):
        ChiusuraEvento.objects.filter(pk=self.evento.pk).update(creato_il=_alle(INIZIO, 12, 20))
        self.assertEqual(recupera_promemoria(_alle(INIZIO, 15, 0))["eventi"], 0)
        self.assertEqual(recupera_promemoria(_alle(INIZIO, 15, 20))["eventi"], 1)
        ChiusuraInvio.objects.update(inviata_il=_alle(INIZIO, 15, 20))
        self.assertEqual(recupera_promemoria(_alle(INIZIO, 15, 30))["eventi"], 0)

    def test_proposta_avvisa_chi_gestisce(self):
        self.client.post(reverse("checklist_operativa:proponi"), {"descrizione": "Spegnere insegna", "evento_id": self.evento.pk})
        self.assertEqual(ChiusuraProposta.objects.count(), 1)
        self.assertTrue(Notifica.objects.filter(legacy_user_id=self.admin.id, messaggio__contains="Spegnere insegna").exists())
        self.assertEqual([m.to for m in mail.outbox], [["admin@example.com"]])


class AssenzeTests(TestCase):
    def test_mai_il_tipo_di_assenza(self):
        oggi, domani = {"data_inizio": RIENTRO, "data_fine": RIENTRO}, RIENTRO + dt.timedelta(days=1)
        righe = {1: [{"tipo": "Malattia", "parziale": False, **oggi}], 2: [{"tipo": "Permesso", "parziale": True, **oggi}],
                 3: [{"tipo": "Ferie", "parziale": False, "data_inizio": domani, "data_fine": domani}]}
        with mock.patch("assenze.availability.disponibilita_per_anagrafica", return_value=righe):
            self.assertEqual(servizio.assenze_il(RIENTRO, [1, 2, 3, None]), {1: "assente", 2: "in_parte"})
        self.assertEqual(servizio.assenze_il(None, [1]), {})


class CreatoreConIdDiversoTests(Base):
    """Id Django e id legacy non coincidono: avvisi e mail vanno a chi ha creato la chiusura, non al suo omonimo di id."""

    def setUp(self):
        super().setUp()
        # Chi ha l'id legacy uguale all'id Django di chi ha creato la chiusura: non deve ricevere nulla.
        UtenteLegacy.objects.filter(id=self.admin.id).delete()
        UtenteLegacy.objects.create(id=self.admin.id, nome="estraneo", email="estraneo@example.com", password="x")
        AnagraficaDipendente.objects.create(nome="Paolo", cognome="Gialli", utente_id=self.admin.id, email_notifica="estraneo@example.com")
        self.legacy_id = self.admin.id + 5000
        UtenteLegacy.objects.create(id=self.legacy_id, nome="gestore", email="gestore@example.com", password="x")
        AnagraficaDipendente.objects.create(nome="Gina", cognome="Blu", utente_id=self.legacy_id, email_notifica="gestore@example.com")
        Profile.objects.update_or_create(user=self.admin, defaults={"legacy_user_id": self.legacy_id})

    def _notifiche(self, legacy_id):
        return Notifica.objects.filter(legacy_user_id=legacy_id, tipo="checklist").count()

    def test_avvisi_e_mail_alla_persona_giusta(self):
        with self.captureOnCommitCallbacks(execute=True):
            segna_eccezione(self.voce.pk, self.mario, "Resta accesa", "non_serve")
        self.assertEqual(self._notifiche(self.legacy_id), 1)
        with self.captureOnCommitCallbacks(execute=True):
            conferma_voce(self.evento.voci.exclude(pk=self.voce.pk).get().pk, self.mario)
        self.assertEqual((self._notifiche(self.legacy_id), self._notifiche(self.admin.id)), (2, 0))
        destinatari = {indirizzo for m in mail.outbox for indirizzo in m.to}
        self.assertIn("gestore@example.com", destinatari)
        self.assertNotIn("estraneo@example.com", destinatari)

    def test_senza_utente_del_portale_nessuna_notifica_ad_altri(self):
        Profile.objects.filter(user=self.admin).delete()
        self.admin = User.objects.get(pk=self.admin.pk)
        self.assertIsNone(legacy_id_di(self.admin))
        with self.captureOnCommitCallbacks(execute=True):
            segna_eccezione(self.voce.pk, self.mario, "Resta accesa", "non_serve")
        self.assertEqual(self._notifiche(self.admin.id), 0)
        self.assertEqual(destinatari_completamento(ChiusuraEvento.objects.get(pk=self.evento.pk))[0], "admin@example.com")

    def test_chi_non_ha_scheda_non_agisce_a_nome_di_un_altro(self):
        AnagraficaDipendente.objects.filter(utente_id=self.legacy_id).delete()
        request = mock.Mock(user=User.objects.get(pk=self.admin.pk), legacy_user=None)
        self.assertIsNone(dipendente_di(request))
        Profile.objects.filter(user=self.admin).delete()
        request = mock.Mock(user=User.objects.get(pk=self.admin.pk), legacy_user=None)
        with override_settings(LEGACY_AUTH_ENABLED=True):
            self.assertIsNone(dipendente_di(request))
