from __future__ import annotations

from datetime import date, timedelta
from io import StringIO

from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import Reparto
from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.models import Notifica, Profile, UserOnboarding

from .forms import ChecklistTaskTemplateForm
from .models import ChecklistTaskTemplate, ChiusuraEvento, ChiusuraProposta, ChiusuraVoce
from .services import (
    ChecklistStatoError,
    chiudi_evento,
    crea_evento_con_voci,
    decidi_proposta,
    genera_voci_da_template,
)

User = get_user_model()


def _crea_utente(username: str) -> User:
    """Crea uno User non-superuser con onboarding gia' completato (altrimenti il
    middleware di primo accesso redireziona qualunque richiesta prima della view)."""
    user = User.objects.create_user(username=username, password="pass12345")
    UserOnboarding.objects.create(user=user, completed=True)
    return user


def _crea_utente_con_dipendente(username: str, nome: str, cognome: str) -> tuple[User, AnagraficaDipendente]:
    """Crea uno User + AnagraficaDipendente collegati, come richiede la FK legacy utenti.id."""
    user = _crea_utente(username)
    UtenteLegacy.objects.create(id=user.id, nome=username, email=f"{username}@example.local", password="x")
    dipendente = AnagraficaDipendente.objects.create(nome=nome, cognome=cognome, utente_id=user.id)
    return user, dipendente


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class GenerazioneChecklistTests(TestCase):
    def test_creazione_evento_genera_voci_da_template_attivi(self):
        admin = User.objects.create_superuser(username="co-admin", password="pass12345")
        ChecklistTaskTemplate.objects.create(ordine=1, descrizione="Spegnere compressore", attivo=True)
        ChecklistTaskTemplate.objects.create(ordine=2, descrizione="Chiudere acqua", attivo=True)
        ChecklistTaskTemplate.objects.create(ordine=3, descrizione="Mansione disattivata", attivo=False)

        self.client.force_login(admin)
        response = self.client.post(
            reverse("checklist_operativa:evento_nuovo"),
            {"nome": "Ferie estive 2026", "data_inizio": "2026-08-10", "data_fine": "2026-08-24", "note": ""},
        )

        self.assertEqual(response.status_code, 302)
        evento = ChiusuraEvento.objects.get(nome="Ferie estive 2026")
        # Non assumo isolamento totale del template: la migration di seed
        # popola gia' mansioni attive in ogni ambiente (anche nei test).
        self.assertTrue(evento.voci.filter(descrizione="Spegnere compressore").exists())
        self.assertTrue(evento.voci.filter(descrizione="Chiudere acqua").exists())
        self.assertFalse(evento.voci.filter(descrizione="Mansione disattivata").exists())


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ConfermaTaskTests(TestCase):
    def setUp(self):
        self.responsabile_user, self.dipendente = _crea_utente_con_dipendente("co-resp", "Mario", "Rossi")
        self.altro_user = _crea_utente("co-altro")

        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date(2026, 12, 24))
        self.voce = ChiusuraVoce.objects.create(
            evento=self.evento, ordine=1, descrizione="Spegnere caldaia", responsabile=self.dipendente,
        )

    def test_responsabile_puo_confermare_il_proprio_task(self):
        self.client.force_login(self.responsabile_user)
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma", "note": "ok"},
        )
        self.assertEqual(response.status_code, 302)
        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato)
        self.assertEqual(self.voce.confermato_da, self.dipendente)

    def test_altro_utente_non_puo_confermare_task_non_suo(self):
        self.client.force_login(self.altro_user)
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.assertEqual(response.status_code, 403)
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ConfigurazioneAclTests(TestCase):
    def test_utente_senza_permesso_riceve_403(self):
        user = _crea_utente("co-noperm")
        self.client.force_login(user)
        response = self.client.get(reverse("checklist_operativa:configurazione"))
        self.assertEqual(response.status_code, 403)

    def test_superuser_accede_alla_configurazione(self):
        admin = User.objects.create_superuser(username="co-admin2", password="pass12345")
        self.client.force_login(admin)
        response = self.client.get(reverse("checklist_operativa:configurazione"))
        self.assertEqual(response.status_code, 200)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class PropostaApprovazioneTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-admin3", password="pass12345")
        self.proponente = _crea_utente("co-prop")
        self.evento = ChiusuraEvento.objects.create(nome="Ferie 2027", data_inizio=date(2027, 8, 1))
        self.proposta = ChiusuraProposta.objects.create(
            evento=self.evento, descrizione="Spegnere insegna esterna", proposto_da=self.proponente,
        )
        self.template_count_iniziale = ChecklistTaskTemplate.objects.count()

    def test_approvazione_crea_voce_e_facoltativamente_template(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("checklist_operativa:proposta_decidi", args=[self.proposta.pk]),
            {"decisione": "approva", "aggiungi_al_template": "on", "note_admin": "ok, buona idea"},
        )
        self.assertEqual(response.status_code, 302)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_APPROVATA)
        self.assertIsNotNone(self.proposta.voce_generata)
        self.assertIsNotNone(self.proposta.template_generato)
        self.assertEqual(self.evento.voci.count(), 1)
        self.assertEqual(ChecklistTaskTemplate.objects.count(), self.template_count_iniziale + 1)

    def test_rifiuto_non_crea_voce(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("checklist_operativa:proposta_decidi", args=[self.proposta.pk]),
            {"decisione": "rifiuta", "note_admin": "non necessario"},
        )
        self.assertEqual(response.status_code, 302)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_RIFIUTATA)
        self.assertEqual(self.evento.voci.count(), 0)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ReminderCommandTests(TestCase):
    def test_notifica_solo_alle_soglie_di_preavviso(self):
        user, dipendente = _crea_utente_con_dipendente("co-remind", "Anna", "Verdi")
        oggi = date.today()

        evento_a_3_giorni = ChiusuraEvento.objects.create(
            nome="Chiusura a 3gg", data_inizio=oggi + timedelta(days=3),
        )
        ChiusuraVoce.objects.create(
            evento=evento_a_3_giorni, descrizione="Task non confermato", responsabile=dipendente,
        )

        evento_a_5_giorni = ChiusuraEvento.objects.create(
            nome="Chiusura a 5gg", data_inizio=oggi + timedelta(days=5),
        )
        ChiusuraVoce.objects.create(
            evento=evento_a_5_giorni, descrizione="Task fuori soglia", responsabile=dipendente,
        )

        out = StringIO()
        call_command("send_checklist_chiusura_reminders", stdout=out)

        self.assertEqual(Notifica.objects.filter(legacy_user_id=user.id).count(), 1)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ReminderEmailTests(TestCase):
    """Il canale email: una sola mail per responsabile, non una per voce."""

    def setUp(self):
        self.user, self.dipendente = _crea_utente_con_dipendente("co-mail", "Rita", "Gialli")
        self.dipendente.email_notifica = "rita.gialli@example.local"
        self.dipendente.save(update_fields=["email_notifica"])
        self.evento = ChiusuraEvento.objects.create(
            nome="Chiusura con mail", data_inizio=timezone.localdate() + timedelta(days=3),
        )
        for i in range(3):
            ChiusuraVoce.objects.create(
                evento=self.evento, ordine=i, descrizione=f"Task {i}", responsabile=self.dipendente,
            )

    def test_una_sola_email_con_tutte_le_voci(self):
        call_command("send_checklist_chiusura_reminders", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 1, "Una mail per riga sarebbe il modo piu' rapido per farsi ignorare.")
        messaggio = mail.outbox[0]
        self.assertEqual(messaggio.to, ["rita.gialli@example.local"])
        for i in range(3):
            self.assertIn(f"Task {i}", messaggio.body)
        # Le notifiche in-app restano invece una per voce.
        self.assertEqual(Notifica.objects.filter(legacy_user_id=self.user.id).count(), 3)

    def test_senza_email_notifica_resta_solo_la_notifica(self):
        """In anagrafica_dipendenti `email` e' il login legacy: si usa `email_notifica`."""
        self.dipendente.email_notifica = ""
        self.dipendente.save(update_fields=["email_notifica"])

        call_command("send_checklist_chiusura_reminders", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notifica.objects.filter(legacy_user_id=self.user.id).count(), 3)

    def test_solo_notifiche_salta_le_email(self):
        call_command("send_checklist_chiusura_reminders", "--solo-notifiche", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notifica.objects.filter(legacy_user_id=self.user.id).count(), 3)

    def test_dry_run_non_invia_nulla(self):
        call_command("send_checklist_chiusura_reminders", "--dry-run", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(Notifica.objects.filter(legacy_user_id=self.user.id).count(), 0)


# ---------------------------------------------------------------------------
# Regole di stato: un evento chiuso e' un registro storico, non si tocca piu'
# ---------------------------------------------------------------------------

@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class DateEventoTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-date", password="pass12345")
        self.client.force_login(self.admin)

    def test_data_fine_precedente_a_inizio_rifiutata_dal_form(self):
        response = self.client.post(
            reverse("checklist_operativa:evento_nuovo"),
            {"nome": "Date al contrario", "data_inizio": "2026-08-20", "data_fine": "2026-08-10", "note": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ChiusuraEvento.objects.filter(nome="Date al contrario").exists())
        self.assertContains(response, "non può precedere", status_code=200)

    def test_data_fine_vuota_resta_ammessa(self):
        response = self.client.post(
            reverse("checklist_operativa:evento_nuovo"),
            {"nome": "Solo inizio", "data_inizio": "2026-08-20", "data_fine": "", "note": ""},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ChiusuraEvento.objects.filter(nome="Solo inizio").exists())


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class EventoChiusoTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-chiuso", password="pass12345")
        self.user, self.dipendente = _crea_utente_con_dipendente("co-chi-resp", "Luca", "Bianchi")
        self.evento = ChiusuraEvento.objects.create(
            nome="Chiusura archiviata", data_inizio=timezone.localdate(),
        )
        self.voce = ChiusuraVoce.objects.create(
            evento=self.evento, ordine=1, descrizione="Spegnere quadro", responsabile=self.dipendente,
        )

    def _chiudi(self):
        self.evento.stato = ChiusuraEvento.STATO_CHIUSA
        self.evento.save(update_fields=["stato"])

    def test_voce_di_evento_chiuso_non_confermabile(self):
        self._chiudi()
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.assertEqual(response.status_code, 302)
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)

    def test_conferma_non_annullabile_dopo_la_chiusura(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato)

        self._chiudi()
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "annulla"},
        )
        self.assertEqual(response.status_code, 302)
        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato, "La conferma storicizzata non deve poter essere annullata.")

    def test_evento_chiuso_non_riceve_nuove_voci(self):
        self._chiudi()
        self.client.force_login(self.admin)
        url = reverse("checklist_operativa:voce_nuova", args=[self.evento.pk])

        self.assertEqual(self.client.get(url).status_code, 302)
        response = self.client.post(url, {"descrizione": "Voce tardiva", "ordine": 5, "note": ""})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.evento.voci.filter(descrizione="Voce tardiva").exists())

    def test_evento_gia_chiuso_non_si_richiude(self):
        self.assertTrue(chiudi_evento(self.evento.pk))
        self.assertFalse(chiudi_evento(self.evento.pk))
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.stato, ChiusuraEvento.STATO_CHIUSA)

    def test_riapertura_riporta_l_evento_modificabile(self):
        """Contropartita della chiusura: un evento archiviato per sbaglio si recupera."""
        self.client.force_login(self.admin)
        self.client.post(reverse("checklist_operativa:evento_chiudi", args=[self.evento.pk]))

        response = self.client.post(reverse("checklist_operativa:evento_riapri", args=[self.evento.pk]))
        self.assertEqual(response.status_code, 302)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.stato, ChiusuraEvento.STATO_APERTA)

        # E torna davvero utilizzabile: il responsabile riesce a confermare.
        self.client.force_login(self.user)
        self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato)

    def test_riapertura_non_azzera_le_conferme(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.client.force_login(self.admin)
        self.client.post(reverse("checklist_operativa:evento_chiudi", args=[self.evento.pk]))
        self.client.post(reverse("checklist_operativa:evento_riapri", args=[self.evento.pk]))

        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato, "Si riapre il registro, non lo si azzera.")

    def test_riapertura_di_evento_gia_aperto_non_scrive(self):
        from .services import riapri_evento

        self.assertFalse(riapri_evento(self.evento.pk))

    def test_riapertura_tracciata_nell_audit(self):
        from core.audit import storico_oggetto

        self.client.force_login(self.admin)
        self.client.post(reverse("checklist_operativa:evento_chiudi", args=[self.evento.pk]))
        self.client.post(reverse("checklist_operativa:evento_riapri", args=[self.evento.pk]))

        azioni = [v.azione for v in storico_oggetto(self.evento)]
        self.assertIn("riapri_evento_chiusura", azioni)

    def test_chiusura_dalla_view_e_idempotente(self):
        self.client.force_login(self.admin)
        url = reverse("checklist_operativa:evento_chiudi", args=[self.evento.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.stato, ChiusuraEvento.STATO_CHIUSA)


# ---------------------------------------------------------------------------
# Proposte: la decisione si prende una volta sola
# ---------------------------------------------------------------------------

@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class PropostaIdempotenzaTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-idem", password="pass12345")
        self.proponente = _crea_utente("co-idem-prop")
        self.evento = ChiusuraEvento.objects.create(
            nome="Ferie idempotenti", data_inizio=timezone.localdate(),
        )
        self.proposta = ChiusuraProposta.objects.create(
            evento=self.evento, descrizione="Chiudere valvola gas", proposto_da=self.proponente,
        )
        self.template_iniziali = ChecklistTaskTemplate.objects.count()

    def _payload(self):
        return {"decisione": "approva", "aggiungi_al_template": "on", "note_admin": "ok"}

    def test_doppia_approvazione_non_duplica_voce_ne_template(self):
        self.client.force_login(self.admin)
        url = reverse("checklist_operativa:proposta_decidi", args=[self.proposta.pk])

        prima = self.client.post(url, self._payload())
        seconda = self.client.post(url, self._payload())

        self.assertEqual(prima.status_code, 302)
        self.assertEqual(seconda.status_code, 302, "La seconda decisione non deve produrre un 500.")
        self.assertEqual(self.evento.voci.count(), 1)
        self.assertEqual(ChecklistTaskTemplate.objects.count(), self.template_iniziali + 1)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_APPROVATA)

    def test_rifiuto_dopo_approvazione_non_cambia_lo_stato(self):
        self.client.force_login(self.admin)
        url = reverse("checklist_operativa:proposta_decidi", args=[self.proposta.pk])
        self.client.post(url, self._payload())
        self.client.post(url, {"decisione": "rifiuta", "note_admin": "ripensamento"})

        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_APPROVATA)
        self.assertEqual(self.evento.voci.count(), 1)

    def test_approvazione_concorrente_simulata_la_seconda_e_un_errore_di_stato(self):
        """Due richieste che leggono la stessa proposta «in attesa».

        Il lock di riga le mette in fila: la seconda rilegge lo stato dentro la
        transazione e trova la proposta già gestita — errore di dominio, non un
        secondo template.
        """
        decidi_proposta(self.proposta.pk, approva=True, aggiungi_al_template=True, user=self.admin)
        with self.assertRaises(ChecklistStatoError):
            decidi_proposta(self.proposta.pk, approva=True, aggiungi_al_template=True, user=self.admin)

        self.assertEqual(self.evento.voci.count(), 1)
        self.assertEqual(ChecklistTaskTemplate.objects.count(), self.template_iniziali + 1)

    def test_errore_durante_approvazione_annulla_tutto(self):
        with mock.patch.object(ChiusuraVoce.objects, "create", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                decidi_proposta(
                    self.proposta.pk, approva=True, aggiungi_al_template=True, user=self.admin,
                )

        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_IN_ATTESA)
        self.assertIsNone(self.proposta.template_generato_id)
        self.assertEqual(ChecklistTaskTemplate.objects.count(), self.template_iniziali)
        self.assertEqual(self.evento.voci.count(), 0)

    def test_proposta_su_evento_chiuso_non_genera_voce(self):
        chiudi_evento(self.evento.pk)
        with self.assertRaises(ChecklistStatoError):
            decidi_proposta(self.proposta.pk, approva=True, user=self.admin)

        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_IN_ATTESA)
        self.assertEqual(self.evento.voci.count(), 0)

    def test_rifiuto_resta_possibile_anche_su_evento_chiuso(self):
        chiudi_evento(self.evento.pk)
        decidi_proposta(self.proposta.pk, approva=False, note_admin="non serve", user=self.admin)
        self.proposta.refresh_from_db()
        self.assertEqual(self.proposta.stato, ChiusuraProposta.STATO_RIFIUTATA)


# ---------------------------------------------------------------------------
# Generazione voci: idempotente e protetta dal vincolo di database
# ---------------------------------------------------------------------------

@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class GenerazioneIdempotenteTests(TestCase):
    def setUp(self):
        self.evento = ChiusuraEvento.objects.create(
            nome="Generazione", data_inizio=timezone.localdate(),
        )
        self.template = ChecklistTaskTemplate.objects.create(
            ordine=1, descrizione="Chiudere aria compressa", attivo=True,
        )

    def test_rigenerazione_non_duplica_le_voci(self):
        prima = genera_voci_da_template(self.evento)
        seconda = genera_voci_da_template(self.evento)

        self.assertGreater(prima, 0)
        self.assertEqual(seconda, 0)
        self.assertEqual(self.evento.voci.filter(template=self.template).count(), 1)

    def test_vincolo_db_rifiuta_lo_stesso_template_due_volte(self):
        genera_voci_da_template(self.evento)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ChiusuraVoce.objects.create(
                    evento=self.evento, template=self.template, descrizione="Doppione",
                )

    def test_voci_manuali_senza_template_restano_ripetibili(self):
        ChiusuraVoce.objects.create(evento=self.evento, descrizione="Manuale 1")
        ChiusuraVoce.objects.create(evento=self.evento, descrizione="Manuale 2")
        self.assertEqual(self.evento.voci.filter(template__isnull=True).count(), 2)

    def test_generazione_rifiutata_su_evento_chiuso(self):
        chiudi_evento(self.evento.pk)
        with self.assertRaises(ChecklistStatoError):
            genera_voci_da_template(self.evento)


# ---------------------------------------------------------------------------
# Prestazioni: la lista di riepilogo non cresce col numero di eventi
# ---------------------------------------------------------------------------

@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class RiepilogoQueryCountTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-perf", password="pass12345")
        self.client.force_login(self.admin)

    def _crea_eventi(self, quanti: int, prefisso: str):
        oggi = timezone.localdate()
        for i in range(quanti):
            evento = ChiusuraEvento.objects.create(
                nome=f"{prefisso}-{i}", data_inizio=oggi + timedelta(days=i),
            )
            for j in range(3):
                ChiusuraVoce.objects.create(
                    evento=evento, ordine=j, descrizione=f"Task {j}", confermato=bool(j % 2),
                )

    def _query_riepilogo(self) -> int:
        with CaptureQueriesContext(connection) as ctx:
            response = self.client.get(reverse("checklist_operativa:riepilogo"))
            self.assertEqual(response.status_code, 200)
        return len(ctx)

    def test_query_costanti_al_crescere_degli_eventi(self):
        self._crea_eventi(2, "A")
        self._query_riepilogo()  # giro a vuoto: scalda sessione e cache ACL
        con_due = self._query_riepilogo()
        self._crea_eventi(6, "B")
        con_otto = self._query_riepilogo()

        self.assertEqual(
            con_due, con_otto,
            "Il riepilogo deve annotare i conteggi: nessuna query per evento.",
        )
        # Cintura: la pagina resta comunque su una manciata di query (sessione,
        # utente, ACL, elenco eventi).
        self.assertLess(con_otto, 15)

    def test_percentuale_coerente_con_l_annotazione(self):
        self._crea_eventi(1, "C")
        from .services import eventi_con_progresso

        evento = eventi_con_progresso().get(nome="C-0")
        self.assertEqual(evento.voci_totali, 3)
        self.assertEqual(evento.voci_confermate, 1)
        self.assertEqual(evento.percentuale_completamento, 33)

        # Senza annotazione le proprieta' restano valide per gli altri chiamanti.
        semplice = ChiusuraEvento.objects.get(nome="C-0")
        self.assertEqual(semplice.voci_totali, 3)
        self.assertEqual(semplice.voci_confermate, 1)
        self.assertEqual(semplice.percentuale_completamento, 33)


# ---------------------------------------------------------------------------
# Export PDF del riepilogo: il modulo ha sostituito un Excel che si archiviava
# ---------------------------------------------------------------------------

@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class RiepilogoPdfTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-pdf", password="pass12345")
        _, self.dipendente = _crea_utente_con_dipendente("co-pdf-resp", "Ada", "Neri")
        self.evento = ChiusuraEvento.objects.create(
            nome="Ferie da archiviare", data_inizio=timezone.localdate(),
            data_fine=timezone.localdate() + timedelta(days=10),
        )
        ChiusuraVoce.objects.create(
            evento=self.evento, ordine=1, descrizione="Chiudere il gas",
            responsabile=self.dipendente, confermato=True,
            confermato_da=self.dipendente, confermato_il=timezone.now(), note="fatto alle 18",
        )
        ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Spegnere le luci")

    def test_pdf_scaricabile_da_chi_configura(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("checklist_operativa:riepilogo_detail_pdf", args=[self.evento.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn("Ferie", response["Content-Disposition"])

    def test_pdf_negato_senza_permesso(self):
        self.client.force_login(_crea_utente("co-pdf-nope"))
        response = self.client.get(
            reverse("checklist_operativa:riepilogo_detail_pdf", args=[self.evento.pk])
        )
        self.assertEqual(response.status_code, 403)

    def test_nome_file_normalizzato(self):
        self.evento.nome = 'Ferie "estive"/2026'
        self.evento.save(update_fields=["nome"])
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("checklist_operativa:riepilogo_detail_pdf", args=[self.evento.pk])
        )
        disposition = response["Content-Disposition"]
        for pericoloso in ('"/', "\\"):
            self.assertNotIn(pericoloso, disposition.split("filename=", 1)[1].strip('"'))


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ViceResponsabileTests(TestCase):
    """Il vice copre il responsabile assente: vede la voce e puo' confermarla."""

    def setUp(self):
        self.resp_user, self.responsabile = _crea_utente_con_dipendente("co-titolare", "Mario", "Rossi")
        self.vice_user, self.vice = _crea_utente_con_dipendente("co-vice", "Anna", "Bianchi")
        self.vice2_user, self.vice2 = _crea_utente_con_dipendente("co-vice2", "Luca", "Verdi")
        self.estraneo_user = _crea_utente("co-estraneo")

        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date(2026, 12, 24))
        self.voce = ChiusuraVoce.objects.create(
            evento=self.evento, ordine=1, descrizione="Spegnere caldaia", responsabile=self.responsabile,
        )
        self.voce.vice_responsabili.set([self.vice, self.vice2])

    def test_il_vice_puo_confermare_al_posto_del_responsabile(self):
        self.client.force_login(self.vice_user)
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]),
            {"azione": "conferma", "note": "titolare in ferie"},
        )
        self.assertEqual(response.status_code, 302)
        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato)
        # Chi ha agito davvero resta tracciato: il vice, non il titolare.
        self.assertEqual(self.voce.confermato_da, self.vice)

    def test_piu_di_un_vice_sulla_stessa_voce(self):
        self.client.force_login(self.vice2_user)
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.assertEqual(response.status_code, 302)
        self.voce.refresh_from_db()
        self.assertEqual(self.voce.confermato_da, self.vice2)

    def test_estraneo_resta_fuori(self):
        self.client.force_login(self.estraneo_user)
        response = self.client.post(
            reverse("checklist_operativa:conferma", args=[self.voce.pk]), {"azione": "conferma"},
        )
        self.assertEqual(response.status_code, 403)
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)

    def test_il_vice_vede_la_voce_in_gestione(self):
        self.client.force_login(self.vice_user)
        response = self.client.get(reverse("checklist_operativa:gestione"), {"evento": self.evento.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Spegnere caldaia")
        self.assertContains(response, "Come vice")

    def test_il_responsabile_non_vede_la_propria_voce_come_vice(self):
        self.client.force_login(self.resp_user)
        response = self.client.get(reverse("checklist_operativa:gestione"), {"evento": self.evento.pk})
        self.assertContains(response, "Spegnere caldaia")
        self.assertNotContains(response, "Come vice")

    def test_la_voce_non_e_duplicata_dal_join_sui_vice(self):
        altra = ChiusuraVoce.objects.create(
            evento=self.evento, ordine=2, descrizione="Chiudere acqua", responsabile=self.vice,
        )
        altra.vice_responsabili.set([self.vice2])
        self.client.force_login(self.vice_user)
        response = self.client.get(reverse("checklist_operativa:gestione"), {"evento": self.evento.pk})
        corpo = response.content.decode()
        # Conta le righe (titolo), non l'attributo data-voce del pulsante «Non serve».
        self.assertEqual(corpo.count('class="ma-title">Spegnere caldaia'), 1)
        self.assertEqual(corpo.count('class="ma-title">Chiudere acqua'), 1)

    def test_generazione_copia_i_vice_dal_template(self):
        template = ChecklistTaskTemplate.objects.create(
            ordine=7, descrizione="Chiudere valvole gas", responsabile=self.responsabile, attivo=True,
        )
        template.vice_responsabili.set([self.vice, self.vice2])

        evento, _creati = crea_evento_con_voci(
            ChiusuraEvento(nome="Ferie estive 2027", data_inizio=date(2027, 8, 9))
        )

        voce = evento.voci.get(template=template)
        self.assertEqual(
            set(voce.vice_responsabili.values_list("pk", flat=True)), {self.vice.pk, self.vice2.pk},
        )

    def test_il_responsabile_non_puo_essere_vice_di_se_stesso(self):
        form = ChecklistTaskTemplateForm(data={
            "descrizione": "Spegnere compressore",
            "responsabile": self.responsabile.pk,
            "vice_responsabili": [self.responsabile.pk],
            "ordine": 1,
            "attivo": "on",
            "note": "",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("vice_responsabili", form.errors)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class RepartoDaCatalogoTests(TestCase):
    """Il reparto della mansione arriva dal catalogo anagrafica, non da testo libero."""

    def setUp(self):
        self.reparto = Reparto.objects.create(nome="Sala Metrologica")
        self.dismesso = Reparto.objects.create(nome="Reparto dismesso", is_active=False)

    def test_solo_i_reparti_attivi_sono_proposti(self):
        form = ChecklistTaskTemplateForm()
        proposti = set(form.fields["reparto"].queryset.values_list("pk", flat=True))
        self.assertIn(self.reparto.pk, proposti)
        self.assertNotIn(self.dismesso.pk, proposti)

    def test_un_reparto_disattivato_gia_assegnato_resta_selezionabile(self):
        template = ChecklistTaskTemplate.objects.create(descrizione="Test", reparto=self.dismesso)
        form = ChecklistTaskTemplateForm(instance=template)
        self.assertIn(self.dismesso.pk, form.fields["reparto"].queryset.values_list("pk", flat=True))

    def test_salvataggio_aggancia_il_record_e_non_una_stringa(self):
        form = ChecklistTaskTemplateForm(data={
            "descrizione": "Spegnere banco prova",
            "reparto": self.reparto.pk,
            "ordine": 3,
            "attivo": "on",
            "note": "",
        })
        self.assertTrue(form.is_valid(), form.errors)
        template = form.save()
        self.assertEqual(template.reparto, self.reparto)

    def test_reparto_inesistente_rifiutato(self):
        form = ChecklistTaskTemplateForm(data={
            "descrizione": "X", "reparto": 999999, "ordine": 1, "note": "",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("reparto", form.errors)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ConfigurazionePopupTests(TestCase):
    """Il form della configurazione si apre in popup senza cambiare pagina."""

    def setUp(self):
        self.admin = User.objects.create_superuser(username="co-admin-popup", password="pass12345")
        self.client.force_login(self.admin)

    def test_richiesta_htmx_restituisce_solo_il_frammento(self):
        response = self.client.get(
            reverse("checklist_operativa:task_nuovo"), headers={"hx-request": "true"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<form")
        # Il frammento non porta con se' il guscio della pagina.
        self.assertNotContains(response, "<body")

    def test_richiesta_normale_restituisce_la_pagina_intera(self):
        response = self.client.get(reverse("checklist_operativa:task_nuovo"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<body")

    def test_salvataggio_da_popup_chiede_il_refresh_invece_di_redirigere(self):
        response = self.client.post(
            reverse("checklist_operativa:task_nuovo"),
            {"descrizione": "Spegnere quadro", "ordine": 4, "attivo": "on", "note": ""},
            headers={"hx-request": "true"},
        )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.headers.get("HX-Refresh"), "true")
        self.assertTrue(ChecklistTaskTemplate.objects.filter(descrizione="Spegnere quadro").exists())

    def test_form_non_valido_torna_nel_popup_con_gli_errori(self):
        response = self.client.post(
            reverse("checklist_operativa:task_nuovo"),
            {"descrizione": "", "ordine": 4, "note": ""},
            headers={"hx-request": "true"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "<body")
        self.assertContains(response, "co-form-error")


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class MieAttivitaConfermoTests(TestCase):
    """Il pulsante «Confermo» di «Le mie attività»: JSON, stessa regola titolare/vice."""

    def setUp(self):
        self.user, self.responsabile = _crea_utente_con_dipendente("co-ma-tit", "Mario", "Rossi")
        self.estraneo = _crea_utente("co-ma-est")
        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date.today() + timedelta(days=3))
        self.voce = ChiusuraVoce.objects.create(
            evento=self.evento, ordine=1, descrizione="Spegnere compressori", responsabile=self.responsabile,
        )
        # Una seconda voce aperta: confermare l'ultima archivierebbe la chiusura (ChiusuraAutomaticaTests).
        ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Chiudere acqua", responsabile=self.responsabile)
        self.url = reverse("checklist_operativa:conferma", args=[self.voce.pk])

    def test_done_e_reopen_in_json(self):
        self.client.force_login(self.user)
        r = self.client.post(self.url, {"action": "done"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.voce.refresh_from_db()
        self.assertTrue(self.voce.confermato)
        r = self.client.post(self.url, {"action": "reopen"}, HTTP_ACCEPT="application/json")
        self.assertTrue(r.json()["ok"])
        self.voce.refresh_from_db()
        self.assertFalse(self.voce.confermato)

    def test_estraneo_riceve_403_json(self):
        self.client.force_login(self.estraneo)
        r = self.client.post(self.url, {"action": "done"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(r.json()["ok"])

    def test_evento_chiuso_risponde_409(self):
        chiudi_evento(self.evento.pk)
        self.client.force_login(self.user)
        r = self.client.post(self.url, {"action": "done"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 409)

    def test_conferma_htmx_ridisegna_la_pagina_con_l_esito(self):
        self.client.force_login(self.user)
        r = self.client.post(self.url, {"azione": "conferma"}, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="co-main"')
        self.assertContains(r, "Voce confermata.")
        self.assertContains(r, "Annulla conferma")

    def test_sezione_propria_in_le_mie_attivita(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("mie_attivita"))
        self.assertContains(r, "Chiusura aziendale")
        self.assertContains(r, f'data-ma-done="{self.url}"')


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class SchedaEventoGestoreTests(TestCase):
    """Scheda evento: voci per responsabile, sollecito, conferma per conto."""

    def setUp(self):
        self.admin = User.objects.create_superuser("co-admin", "a@example.local", "pass12345")
        UserOnboarding.objects.create(user=self.admin, completed=True)
        _, self.mario = _crea_utente_con_dipendente("co-sg-m", "Mario", "Rossi")
        self.mario.email_notifica = "mario@example.local"
        self.mario.save()
        _, self.anna = _crea_utente_con_dipendente("co-sg-a", "Anna", "Bianchi")
        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date.today() + timedelta(days=5))
        self.v1 = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        self.v2 = ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Acqua", responsabile=self.mario)
        self.v3 = ChiusuraVoce.objects.create(
            evento=self.evento, ordine=3, descrizione="Allarme", responsabile=self.anna, confermato=True,
        )
        self.client.force_login(self.admin)

    def test_gruppi_per_responsabile_con_chi_e_indietro_in_testa(self):
        r = self.client.get(reverse("checklist_operativa:evento_detail", args=[self.evento.pk]))
        self.assertEqual(r.status_code, 200)
        gruppi = r.context["gruppi"]
        self.assertEqual(gruppi[0]["responsabile"], self.mario)
        self.assertEqual(gruppi[0]["mancanti"], 2)
        self.assertEqual(r.context["persone_mancanti"], 1)

    def test_filtro_da_fare_e_ricerca(self):
        url = reverse("checklist_operativa:evento_detail", args=[self.evento.pk])
        r = self.client.get(url, {"stato": "da_fare"})
        self.assertEqual(r.context["n_filtrate"], 2)
        r = self.client.get(url, {"q": "bianchi"})
        self.assertEqual(r.context["n_filtrate"], 1)

    def test_sollecito_a_una_persona_manda_una_sola_email(self):
        r = self.client.post(
            reverse("checklist_operativa:evento_sollecita", args=[self.evento.pk]), {"responsabile": self.mario.pk},
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Caldaia", mail.outbox[0].body)
        self.assertIn("Acqua", mail.outbox[0].body)
        self.assertEqual(Notifica.objects.count(), 2)

    def test_sollecito_negato_a_chi_non_gestisce(self):
        utente = _crea_utente("co-sg-x")
        self.client.force_login(utente)
        r = self.client.post(reverse("checklist_operativa:evento_sollecita", args=[self.evento.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_conferma_per_conto_lascia_traccia(self):
        r = self.client.post(reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.v1.pk]))
        self.assertEqual(r.status_code, 302)
        self.v1.refresh_from_db()
        self.assertTrue(self.v1.confermato)
        self.assertIn("per conto di", self.v1.note)
        self.assertIn("ROSSI", self.v1.note.upper())

    def test_conferma_per_conto_rifiutata_su_evento_chiuso(self):
        chiudi_evento(self.evento.pk)
        self.client.post(reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.v1.pk]))
        self.v1.refresh_from_db()
        self.assertFalse(self.v1.confermato)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, SITE_URL="https://hub.example.local")
class InvitoChecklistTests(TestCase):
    """Mail con il link alla propria checklist: una per persona, titolari e vice."""

    def setUp(self):
        self.admin = User.objects.create_superuser("co-inv-admin", "a@example.local", "pass12345")
        UserOnboarding.objects.create(user=self.admin, completed=True)
        _, self.mario = _crea_utente_con_dipendente("co-inv-m", "Mario", "Rossi")
        _, self.anna = _crea_utente_con_dipendente("co-inv-a", "Anna", "Bianchi")
        _, self.luca = _crea_utente_con_dipendente("co-inv-l", "Luca", "Verdi")
        for d, indirizzo in ((self.mario, "mario@example.local"), (self.anna, "anna@example.local")):
            d.email_notifica = indirizzo
            d.save()
        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date.today() + timedelta(days=5))
        v1 = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        v1.vice_responsabili.add(self.anna)
        ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Acqua", responsabile=self.mario)
        ChiusuraVoce.objects.create(evento=self.evento, ordine=3, descrizione="Fatta", responsabile=self.luca, confermato=True)
        ChiusuraVoce.objects.create(evento=self.evento, ordine=4, descrizione="Luci", responsabile=self.luca)
        self.client.force_login(self.admin)

    def _invita(self):
        return self.client.post(reverse("checklist_operativa:evento_invita", args=[self.evento.pk]))

    def test_una_mail_a_testa_con_le_proprie_voci_e_il_link(self):
        r = self._invita()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 2)  # Luca non ha indirizzo: solo campanella
        per_dest = {m.to[0]: m for m in mail.outbox}
        corpo_mario = per_dest["mario@example.local"].body
        self.assertIn("Caldaia", corpo_mario)
        self.assertIn("Acqua", corpo_mario)
        self.assertIn(f"/checklist-operativa/?evento={self.evento.pk}", corpo_mario)
        corpo_anna = per_dest["anna@example.local"].body
        self.assertIn("Come vice", corpo_anna)
        self.assertIn("Caldaia", corpo_anna)
        self.assertNotIn("Acqua", corpo_anna)
        self.assertEqual(Notifica.objects.count(), 3)

    def test_voci_confermate_non_entrano(self):
        self._invita()
        self.assertFalse(any("Fatta" in m.body for m in mail.outbox))

    def test_negato_a_chi_non_gestisce(self):
        self.client.force_login(_crea_utente("co-inv-x"))
        self.assertEqual(self._invita().status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_evento_chiuso_non_invia(self):
        chiudi_evento(self.evento.pk)
        self._invita()
        self.assertEqual(len(mail.outbox), 0)

    def test_creazione_con_casella_manda_gli_inviti(self):
        ChecklistTaskTemplate.objects.create(ordine=1, descrizione="Compressore", responsabile=self.mario, attivo=True)
        r = self.client.post(reverse("checklist_operativa:evento_nuovo"), {
            "nome": "Pasqua 2027", "data_inizio": (date.today() + timedelta(days=30)).isoformat(),
            "invia_invito": "on",
        })
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Compressore", mail.outbox[0].body)

    def test_creazione_senza_casella_non_manda(self):
        ChecklistTaskTemplate.objects.create(ordine=1, descrizione="Compressore", responsabile=self.mario, attivo=True)
        self.client.post(reverse("checklist_operativa:evento_nuovo"), {
            "nome": "Pasqua 2027", "data_inizio": (date.today() + timedelta(days=30)).isoformat(),
        })
        self.assertEqual(len(mail.outbox), 0)

    def test_pulsante_in_scheda_evento(self):
        r = self.client.get(reverse("checklist_operativa:evento_detail", args=[self.evento.pk]))
        self.assertEqual(r.context["n_da_invitare"], 3)
        self.assertContains(r, "Manda il link a tutti (3)")


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False, SITE_URL="https://hub.example.local")
class ChiusuraAutomaticaTests(TestCase):
    """Ultima voce confermata: archivio automatico + mail con il PDF ai destinatari scelti."""

    def setUp(self):
        self.admin = User.objects.create_superuser("co-auto-admin", "creatore@example.local", "pass12345")
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.u_mario, self.mario = _crea_utente_con_dipendente("co-auto-m", "Mario", "Rossi")
        _, self.anna = _crea_utente_con_dipendente("co-auto-a", "Anna", "Bianchi")
        for d, indirizzo in ((self.mario, "mario@example.local"), (self.anna, "anna@example.local")):
            d.email_notifica = indirizzo
            d.save()
        self.evento = ChiusuraEvento.objects.create(
            nome="Natale 2026", data_inizio=date.today() + timedelta(days=5), creato_da=self.admin,
        )
        self.v1 = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        self.v2 = ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Acqua", responsabile=self.mario)
        self.v2.vice_responsabili.add(self.anna)

    def _conferma(self, voce):
        self.client.force_login(self.u_mario)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse("checklist_operativa:conferma", args=[voce.pk]),
                {"action": "done"}, HTTP_ACCEPT="application/json",
            )

    def test_non_ultima_voce_non_chiude(self):
        self._conferma(self.v1)
        self.evento.refresh_from_db()
        self.assertFalse(self.evento.is_chiusa)
        self.assertEqual(len(mail.outbox), 0)

    def test_ultima_voce_archivia_e_manda_il_pdf(self):
        self._conferma(self.v1)
        r = self._conferma(self.v2)
        self.assertIn("ultima voce", r.json()["message"])
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.is_chiusa)
        self.assertIsNotNone(self.evento.completata_il)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(set(m.to), {"creatore@example.local", "mario@example.local", "anna@example.local"})
        self.assertEqual(m.attachments[0][2], "application/pdf")
        self.assertTrue(m.attachments[0][1].startswith(b"%PDF"))

    def test_solo_creatore(self):
        self.evento.avvisa_coinvolti = False
        self.evento.save()
        self._conferma(self.v1)
        self._conferma(self.v2)
        self.assertEqual(mail.outbox[0].to, ["creatore@example.local"])

    def test_nessun_destinatario_nessuna_mail_ma_archivia(self):
        self.evento.avvisa_creatore = False
        self.evento.avvisa_coinvolti = False
        self.evento.save()
        self._conferma(self.v1)
        self._conferma(self.v2)
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.is_chiusa)
        self.assertEqual(len(mail.outbox), 0)

    def test_per_conto_sull_ultima_voce_chiude(self):
        self.v1.conferma(self.mario)
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.v2.pk]))
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.is_chiusa)
        self.assertEqual(len(mail.outbox), 1)

    def test_riapri_azzera_completamento(self):
        self._conferma(self.v1)
        self._conferma(self.v2)
        from .services import riapri_evento
        riapri_evento(self.evento.pk)
        self.evento.refresh_from_db()
        self.assertIsNone(self.evento.completata_il)

    def test_salva_destinatari_dalla_scheda(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("checklist_operativa:evento_avvisi", args=[self.evento.pk]),
                         {"avvisa_creatore": "on", "promemoria_attivi": "on", "promemoria_giorni": "7,3,1,0"})
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.avvisa_creatore)
        self.assertFalse(self.evento.avvisa_coinvolti)

    def test_salva_destinatari_negato_a_chi_non_gestisce(self):
        self.client.force_login(self.u_mario)
        r = self.client.post(reverse("checklist_operativa:evento_avvisi", args=[self.evento.pk]))
        self.assertEqual(r.status_code, 403)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AltreVociVisibiliTests(TestCase):
    """Le voci dei colleghi si vedono a tutti, in sola lettura."""

    def setUp(self):
        self.u_mario, self.mario = _crea_utente_con_dipendente("co-av-m", "Mario", "Rossi")
        _, self.anna = _crea_utente_con_dipendente("co-av-a", "Anna", "Bianchi")
        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date.today() + timedelta(days=5))
        self.mia = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        self.altra = ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Allarme", responsabile=self.anna)

    def test_le_altre_voci_si_vedono_senza_pulsante(self):
        self.client.force_login(self.u_mario)
        r = self.client.get(reverse("checklist_operativa:gestione"))
        self.assertEqual([v.pk for v in r.context["altre_voci"]], [self.altra.pk])
        self.assertContains(r, "Le altre voci della chiusura")
        self.assertNotContains(r, reverse("checklist_operativa:conferma", args=[self.altra.pk]))
        self.assertNotContains(r, "Conferma per conto")

    def test_chi_non_ha_voci_vede_comunque_l_elenco(self):
        self.client.force_login(_crea_utente("co-av-x"))
        r = self.client.get(reverse("checklist_operativa:gestione"))
        self.assertEqual(len(r.context["altre_voci"]), 2)

    def test_non_si_conferma_una_voce_altrui(self):
        self.client.force_login(self.u_mario)
        r = self.client.post(reverse("checklist_operativa:conferma", args=[self.altra.pk]), HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 403)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class AltreVociGestoreTests(TestCase):
    """Chi gestisce agisce sulle voci dei colleghi anche dalla pagina compiti."""

    def setUp(self):
        self.admin = User.objects.create_superuser("co-avg-admin", "a@example.local", "pass12345")
        UserOnboarding.objects.create(user=self.admin, completed=True)
        _, self.anna = _crea_utente_con_dipendente("co-avg-a", "Anna", "Bianchi")
        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=date.today() + timedelta(days=5))
        self.v1 = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Allarme", responsabile=self.anna)
        ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Luci", responsabile=self.anna)
        self.client.force_login(self.admin)

    def test_pulsanti_per_chi_gestisce(self):
        r = self.client.get(reverse("checklist_operativa:gestione"))
        self.assertContains(r, reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.v1.pk]))
        self.assertContains(r, "Conferma per conto")

    def test_per_conto_dalla_pagina_compiti_torna_li(self):
        r = self.client.post(
            reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.v1.pk]), {"torna": "compiti"},
        )
        self.assertRedirects(
            r, reverse("checklist_operativa:gestione") + f"?evento={self.evento.pk}", fetch_redirect_response=False,
        )
        self.v1.refresh_from_db()
        self.assertTrue(self.v1.confermato)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class EccezioniVoceTests(TestCase):
    """«L'ho fatta io» sulle voci dei colleghi e «Non serve questa volta»."""

    def setUp(self):
        self.admin = User.objects.create_superuser("co-ecc-admin", "a@example.local", "pass12345")
        UtenteLegacy.objects.create(id=self.admin.id, nome="co-ecc-admin", email="a@example.local", password="x")
        Profile.objects.update_or_create(user=self.admin, defaults={"legacy_user_id": self.admin.id})
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.u_mario, self.mario = _crea_utente_con_dipendente("co-ecc-m", "Mario", "Rossi")
        self.u_anna, self.anna = _crea_utente_con_dipendente("co-ecc-a", "Anna", "Bianchi")
        self.evento = ChiusuraEvento.objects.create(
            nome="Natale 2026", data_inizio=date.today() + timedelta(days=5), creato_da=self.admin,
        )
        self.mia = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        self.altra = ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Allarme", responsabile=self.anna)
        ChiusuraVoce.objects.create(evento=self.evento, ordine=3, descrizione="Luci", responsabile=self.anna)

    def _al_posto(self, voce, **dati):
        self.client.force_login(self.u_mario)
        return self.client.post(reverse("checklist_operativa:al_posto", args=[voce.pk]), dati)

    def test_pulsante_l_ho_fatta_io_sulle_altre_voci(self):
        self.client.force_login(self.u_mario)
        r = self.client.get(reverse("checklist_operativa:gestione"))
        self.assertContains(r, reverse("checklist_operativa:al_posto", args=[self.altra.pk]))
        self.assertContains(r, ">L'ho fatta io</button>")

    def test_l_ho_fatta_io_registra_chi_e_avvisa_il_responsabile(self):
        r = self._al_posto(self.altra, note="Inserito alle 18")
        self.assertEqual(r.status_code, 302)
        self.altra.refresh_from_db()
        self.assertTrue(self.altra.confermato)
        self.assertEqual(self.altra.esito, ChiusuraVoce.ESITO_AL_POSTO)
        self.assertEqual(self.altra.confermato_da_id, self.mario.pk)
        self.assertEqual(self.altra.note, "Inserito alle 18")
        self.assertIn(f"Fatta da {self.mario} al posto di {self.anna}", self.altra.descrizione_esito)
        self.assertEqual(Notifica.objects.filter(legacy_user_id=self.u_anna.id).count(), 1)

    def test_l_ho_fatta_io_senza_nota_rifiutata(self):
        self._al_posto(self.altra, note="  ")
        self.altra.refresh_from_db()
        self.assertFalse(self.altra.confermato)

    def test_l_ho_fatta_io_su_voce_gia_chiusa_non_sovrascrive(self):
        self.altra.conferma(self.anna, note="mia")
        self._al_posto(self.altra, note="anche io")
        self.altra.refresh_from_db()
        self.assertEqual(self.altra.confermato_da_id, self.anna.pk)
        self.assertEqual(self.altra.esito, ChiusuraVoce.ESITO_FATTA)

    def test_annulla_solo_chi_l_ha_segnata(self):
        self._al_posto(self.altra, note="fatto")
        self.client.force_login(self.u_anna)
        self.client.post(reverse("checklist_operativa:al_posto", args=[self.altra.pk]), {"azione": "annulla"})
        self.altra.refresh_from_db()
        self.assertTrue(self.altra.confermato)
        self._al_posto(self.altra, azione="annulla")
        self.altra.refresh_from_db()
        self.assertFalse(self.altra.confermato)
        self.assertEqual(self.altra.esito, ChiusuraVoce.ESITO_FATTA)

    def test_l_ho_fatta_io_rifiutata_su_chiusura_archiviata(self):
        chiudi_evento(self.evento.pk)
        self._al_posto(self.altra, note="fatto")
        self.altra.refresh_from_db()
        self.assertFalse(self.altra.confermato)

    def test_non_serve_dal_responsabile_con_motivo(self):
        self.client.force_login(self.u_mario)
        self.client.post(reverse("checklist_operativa:conferma", args=[self.mia.pk]),
                         {"azione": "non_serve", "note": "Caldaia spenta da novembre"})
        self.mia.refresh_from_db()
        self.assertTrue(self.mia.non_serve)
        self.assertEqual(self.mia.note, "Caldaia spenta da novembre")
        self.assertEqual(Notifica.objects.filter(legacy_user_id=self.admin.id).count(), 1)

    def test_non_serve_senza_motivo_rifiutato(self):
        self.client.force_login(self.u_mario)
        r = self.client.post(reverse("checklist_operativa:conferma", args=[self.mia.pk]),
                             {"azione": "non_serve", "note": ""}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 409)
        self.mia.refresh_from_db()
        self.assertFalse(self.mia.confermato)

    def test_non_serve_negato_su_voce_altrui(self):
        self.client.force_login(self.u_mario)
        r = self.client.post(reverse("checklist_operativa:conferma", args=[self.altra.pk]),
                             {"azione": "non_serve", "note": "x"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 403)

    def test_non_serve_da_chi_gestisce_e_rimetti_da_fare(self):
        self.client.force_login(self.admin)
        url = reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.altra.pk])
        self.client.post(url, {"azione": "non_serve", "note": "Allarme in manutenzione"})
        self.altra.refresh_from_db()
        self.assertTrue(self.altra.non_serve)
        self.client.post(url, {"azione": "annulla"})
        self.altra.refresh_from_db()
        self.assertFalse(self.altra.confermato)
        self.assertEqual(self.altra.esito, ChiusuraVoce.ESITO_FATTA)

    def test_voci_non_necessarie_chiudono_la_checklist_e_nel_pdf(self):
        from .services import conferma_voce, riepilogo_pdf

        with self.captureOnCommitCallbacks(execute=True):
            conferma_voce(self.mia.pk, self.mario)
            self._al_posto(self.altra, note="fatto io")
            self.client.force_login(self.admin)
            self.client.post(
                reverse("checklist_operativa:voce_per_conto", args=[self.evento.pk, self.evento.voci.get(ordine=3).pk]),
                {"azione": "non_serve", "note": "Luci a LED col timer"},
            )
        self.evento.refresh_from_db()
        self.assertTrue(self.evento.is_chiusa)
        _, pdf = riepilogo_pdf(self.evento)
        self.assertTrue(pdf.startswith(b"%PDF"))


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class MailEAvvisiTests(TestCase):
    """Popup «Mail e avvisi»: promemoria per evento, destinatari in più, registro delle mail."""

    def setUp(self):
        self.admin = User.objects.create_superuser("co-mail-admin", "creatore@example.local", "pass12345")
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.u_mario, self.mario = _crea_utente_con_dipendente("co-mail-m", "Mario", "Rossi")
        self.mario.email_notifica = "mario@example.local"
        self.mario.save()
        _, self.anna = _crea_utente_con_dipendente("co-mail-a", "Anna", "Bianchi")  # senza indirizzo
        _, self.elena = _crea_utente_con_dipendente("co-mail-e", "Elena", "Conti")
        self.elena.email_notifica = "elena@example.local"
        self.elena.save()
        self.evento = ChiusuraEvento.objects.create(
            nome="Natale 2026", data_inizio=timezone.localdate() + timedelta(days=2), creato_da=self.admin,
        )
        self.v1 = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        self.v1.vice_responsabili.add(self.anna)

    def _salva(self, **dati):
        self.client.force_login(self.admin)
        base = {"promemoria_attivi": "on", "promemoria_giorni": "7,3,1,0", "avvisa_creatore": "on"}
        base.update(dati)
        return self.client.post(reverse("checklist_operativa:evento_avvisi", args=[self.evento.pk]), base)

    def test_salva_soglie_altri_e_indirizzi(self):
        r = self._salva(promemoria_giorni="1; 5 ,2", avvisa_altri=[self.elena.pk],
                        avvisa_indirizzi="tecnico@example.local, tecnico@example.local")
        self.assertEqual(r.status_code, 302)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.promemoria_giorni, "5,2,1")
        self.assertEqual(self.evento.indirizzi_extra, ["tecnico@example.local"])
        from .services import destinatari_completamento
        self.assertEqual(
            destinatari_completamento(self.evento),
            ["creatore@example.local", "elena@example.local", "tecnico@example.local"],
        )

    def test_dati_sbagliati_riaprono_il_popup_senza_salvare(self):
        r = self._salva(promemoria_giorni="tre", avvisa_indirizzi="non-una-mail")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Scrivi solo numeri")
        self.assertContains(r, "Indirizzi non validi: non-una-mail")
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.promemoria_giorni, "7,3,1,0")

    def test_promemoria_rispetta_le_soglie_dell_evento(self):
        from .services import invia_promemoria_automatici
        self.evento.promemoria_giorni = "5"
        self.evento.save()
        self.assertEqual(invia_promemoria_automatici()["email"], 0)
        self.evento.promemoria_giorni = "2"
        self.evento.save()
        self.assertEqual(invia_promemoria_automatici()["email"], 1)
        self.assertEqual(mail.outbox[0].to, ["mario@example.local"])

    def test_promemoria_spenti_non_partono(self):
        from .services import invia_promemoria_automatici
        self.evento.promemoria_attivi = False
        self.evento.promemoria_giorni = "2"
        self.evento.save()
        self.assertEqual(invia_promemoria_automatici(), {"notifiche": 0, "email": 0, "eventi": 0})

    def test_promemoria_ai_vice_e_registro_senza_indirizzo(self):
        from .models import ChiusuraInvio
        from .services import invia_promemoria_automatici
        self.evento.promemoria_giorni = "2"
        self.evento.promemoria_ai_vice = True
        self.evento.save()
        invia_promemoria_automatici()
        righe = {(i.destinatario, i.esito) for i in self.evento.invii.filter(tipo=ChiusuraInvio.TIPO_PROMEMORIA)}
        self.assertEqual(righe, {(str(self.mario), "inviata"), (str(self.anna), "senza_indirizzo")})

    def test_promemoria_non_si_ripete_nello_stesso_giorno(self):
        from .services import invia_promemoria_automatici
        self.evento.promemoria_giorni = "2"
        self.evento.save()
        invia_promemoria_automatici()
        invia_promemoria_automatici()
        self.assertEqual(len(mail.outbox), 1)

    def test_invito_scrive_il_registro_con_chi_ha_mandato(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("checklist_operativa:evento_invita", args=[self.evento.pk]))
        invii = list(self.evento.invii.order_by("destinatario"))
        self.assertEqual([(i.destinatario, i.esito) for i in invii],
                         [(str(self.anna), "senza_indirizzo"), (str(self.mario), "inviata")])
        self.assertTrue(all(i.inviata_da_id == self.admin.pk for i in invii))

    def test_scheda_evento_mostra_chi_e_senza_indirizzo(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("checklist_operativa:evento_detail", args=[self.evento.pk]))
        self.assertContains(r, "Senza indirizzo email")
        self.assertContains(r, str(self.anna))

    def test_nuova_chiusura_eredita_le_regole_mail(self):
        self.evento.promemoria_giorni = "10,1"
        self.evento.avvisa_indirizzi = "tecnico@example.local"
        self.evento.save()
        self.evento.avvisa_altri.add(self.elena)
        self.client.force_login(self.admin)
        self.client.post(reverse("checklist_operativa:evento_nuovo"),
                         {"nome": "Ferie 2027", "data_inizio": "2027-08-09", "note": ""})
        nuovo = ChiusuraEvento.objects.get(nome="Ferie 2027")
        self.assertEqual(nuovo.promemoria_giorni, "10,1")
        self.assertEqual(nuovo.indirizzi_extra, ["tecnico@example.local"])
        self.assertEqual(list(nuovo.avvisa_altri.all()), [self.elena])

    def test_mail_e_avvisi_negato_a_chi_non_gestisce(self):
        self.client.force_login(self.u_mario)
        r = self.client.post(reverse("checklist_operativa:evento_avvisi", args=[self.evento.pk]),
                             {"promemoria_giorni": "1"})
        self.assertEqual(r.status_code, 403)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class InDirettaTests(TestCase):
    """«In diretta»: chi ha la pagina segue l'avanzamento anche senza voci, in sola lettura."""

    def setUp(self):
        self.u_mario, self.mario = _crea_utente_con_dipendente("co-live-m", "Mario", "Rossi")
        self.u_ospite, _ = _crea_utente_con_dipendente("co-live-o", "Ospite", "Senza")
        for u in (self.u_mario, self.u_ospite):
            UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
        self.evento = ChiusuraEvento.objects.create(nome="Natale 2026", data_inizio=timezone.localdate() + timedelta(days=4))
        self.v1 = ChiusuraVoce.objects.create(evento=self.evento, ordine=1, descrizione="Caldaia", responsabile=self.mario)
        self.v2 = ChiusuraVoce.objects.create(evento=self.evento, ordine=2, descrizione="Acqua", responsabile=self.mario)
        self.v2.conferma(self.mario)

    def test_chi_non_ha_voci_vede_l_avanzamento(self):
        self.client.force_login(self.u_ospite)
        r = self.client.get(reverse("checklist_operativa:diretta"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "chiuse <b>1 su 2</b>")
        self.assertContains(r, "Caldaia")
        self.assertContains(r, 'hx-trigger="every 15s"')
        self.assertNotContains(r, "Conferma per conto")
        self.assertNotContains(r, "Gestisci la chiusura")

    def test_parziale_si_aggiorna(self):
        self.client.force_login(self.u_ospite)
        self.v1.conferma(self.mario)
        r = self.client.get(reverse("checklist_operativa:diretta_parziale", args=[self.evento.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "chiuse <b>2 su 2</b>")
        self.assertContains(r, "Ultime conferme")

    def test_da_fare_in_cima_nella_persona(self):
        from .services import stato_diretta
        gruppi = stato_diretta(self.evento)["gruppi"]
        self.assertEqual([v.descrizione for v in gruppi[0]["voci"]], ["Caldaia", "Acqua"])

    def test_anonimo_va_al_login(self):
        r = self.client.get(reverse("checklist_operativa:diretta"))
        self.assertEqual(r.status_code, 302)

    def test_pagina_compiti_rimanda_alla_diretta(self):
        self.client.force_login(self.u_ospite)
        r = self.client.get(reverse("checklist_operativa:gestione"))
        self.assertContains(r, reverse("checklist_operativa:diretta"))
