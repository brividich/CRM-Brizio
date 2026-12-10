"""Rumore del monitoraggio (scelte del 10/12/2026): segnalazioni ferme chiuse da sole, controlli a una riga al giorno.

Dati sintetici."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from core import gdpr_retention
from monitoring.models import Issue, IssueOccurrence
from monitoring.services import (
    open_or_update_issue_from_health_check,
    open_or_update_issue_from_web_error,
    resolve_health_check_issue,
)


def _lenta(percorso: str, quando):
    return open_or_update_issue_from_web_error(
        category=Issue.Category.PERFORMANCE, severity=Issue.Severity.MEDIUM, source=Issue.Source.WEB,
        # le segnalazioni si raggruppano per rotta: ogni pagina di prova ha la sua
        status_code=200, method="GET", current_url=percorso, route_name="prova:" + percorso.strip("/").replace("/", "_"),
        module_name="prova",
        message="Richiesta lenta: 4000 ms.", exception_class="SlowRequest", occurred_at=quando,
    )


class SegnalazioniFermeTests(TestCase):
    def setUp(self):
        self.adesso = timezone.now()
        self.ferma = _lenta("/prova/ferma/", self.adesso - timedelta(days=20))
        self.recente = _lenta("/prova/recente/", self.adesso - timedelta(days=3))

    def _esegui(self, apply=True):
        return gdpr_retention.esegui(apply=apply, solo="monitoring_segnalazioni_ferme")[0]

    def test_prova_a_secco_conta_e_non_tocca(self):
        esito = self._esegui(apply=False)
        self.assertEqual((esito["righe"], esito["giorni"], esito["errore"]), (1, 14, ""))
        self.ferma.refresh_from_db()
        self.assertEqual(self.ferma.status, Issue.Status.NEW)

    def test_chiude_solo_quelle_ferme_oltre_il_termine(self):
        self.assertEqual(self._esegui()["righe"], 1)
        self.ferma.refresh_from_db()
        self.recente.refresh_from_db()
        self.assertEqual(self.ferma.status, Issue.Status.RESOLVED)
        self.assertEqual(self.ferma.resolution_summary, "Chiusa da sola: non si ripete da 14 giorni.")
        self.assertEqual(self.recente.status, Issue.Status.NEW)
        # chiusa, non cancellata: la riga e le sue occorrenze restano nello storico
        self.assertTrue(IssueOccurrence.objects.filter(issue=self.ferma).exists())

    def test_non_tocca_quelle_seguite_da_qualcuno_ne_le_altre_categorie(self):
        vecchio = self.adesso - timedelta(days=40)
        utente = get_user_model().objects.create(username="prova.triage")
        in_triage = _lenta("/prova/triage/", vecchio)
        Issue.objects.filter(pk=in_triage.pk).update(status=Issue.Status.TRIAGE)
        assegnata = _lenta("/prova/assegnata/", vecchio)
        Issue.objects.filter(pk=assegnata.pk).update(assigned_to=utente)
        errore = open_or_update_issue_from_web_error(
            category=Issue.Category.SYSTEM, severity=Issue.Severity.HIGH, status_code=500, method="GET",
            current_url="/prova/errore/", route_name="prova:errore", message="Errore", exception_class="RuntimeError",
            occurred_at=vecchio,
        )
        controllo = open_or_update_issue_from_health_check(check_name="prova_controllo", title="Prova", occurred_at=vecchio,
                                                           notify=False)
        self._esegui()
        for issue in (in_triage, assegnata, errore, controllo):
            issue.refresh_from_db()
            self.assertIn(issue.status, (Issue.Status.NEW, Issue.Status.TRIAGE), issue.current_url)

    def test_accesso_negato_fermo_si_chiude(self):
        negato = open_or_update_issue_from_web_error(
            category=Issue.Category.ACL, severity=Issue.Severity.MEDIUM, status_code=403, method="GET",
            current_url="/prova/negata/", route_name="prova:negata", message="Risposta 403 rilevata su route autenticata.",
            exception_class="HTTP403Response", occurred_at=self.adesso - timedelta(days=30),
        )
        self._esegui()
        negato.refresh_from_db()
        self.assertEqual(negato.status, Issue.Status.RESOLVED)

    def test_se_il_problema_torna_si_apre_una_segnalazione_nuova(self):
        self._esegui()
        tornata = _lenta("/prova/ferma/", self.adesso)
        self.assertNotEqual(tornata.pk, self.ferma.pk)
        self.assertEqual(tornata.status, Issue.Status.NEW)
        self.assertTrue(tornata.is_regression)


class ControlliUnaRigaAlGiornoTests(TestCase):
    def _giro(self, quando, messaggio="Kit mai esportato", gravita=Issue.Severity.MEDIUM):
        return open_or_update_issue_from_health_check(
            check_name="backup_prova", title="Backup · prova: WARN", message=messaggio, severity=gravita,
            occurred_at=quando, notify=False,
        )

    def _mezzogiorno(self, giorni_fa=0):
        oggi = timezone.localtime().replace(hour=12, minute=0, second=0, microsecond=0)
        return oggi - timedelta(days=giorni_fa)

    def test_stesso_stato_nello_stesso_giorno_una_sola_riga(self):
        base = self._mezzogiorno()
        issue = self._giro(base)
        for mezzore in range(1, 6):
            self._giro(base + timedelta(minutes=30 * mezzore))
        issue.refresh_from_db()
        self.assertEqual(IssueOccurrence.objects.filter(issue=issue).count(), 1)
        self.assertEqual(issue.occurrences_count, 1)
        # «visto l'ultima volta» segue comunque l'ultimo giro: l'avviso è ancora aperto adesso
        self.assertEqual(issue.last_seen_at, base + timedelta(minutes=150))

    def test_il_giorno_dopo_una_riga_nuova(self):
        issue = self._giro(self._mezzogiorno(1))
        self._giro(self._mezzogiorno(0))
        issue.refresh_from_db()
        self.assertEqual(IssueOccurrence.objects.filter(issue=issue).count(), 2)
        self.assertEqual(issue.occurrences_count, 2)

    def test_messaggio_o_gravita_diversi_scritti_subito(self):
        base = self._mezzogiorno()
        issue = self._giro(base)
        self._giro(base + timedelta(minutes=30), messaggio="Kit più vecchio del file di configurazione")
        self._giro(base + timedelta(minutes=60), messaggio="Kit più vecchio del file di configurazione",
                   gravita=Issue.Severity.HIGH)
        self._giro(base + timedelta(minutes=90), messaggio="Kit più vecchio del file di configurazione",
                   gravita=Issue.Severity.HIGH)
        issue.refresh_from_db()
        self.assertEqual(IssueOccurrence.objects.filter(issue=issue).count(), 3)
        self.assertEqual(issue.severity, Issue.Severity.HIGH)

    def test_dopo_il_rientro_il_nuovo_avviso_riparte(self):
        base = self._mezzogiorno()
        prima = self._giro(base)
        self.assertEqual(resolve_health_check_issue(check_name="backup_prova"), 1)
        dopo = self._giro(base + timedelta(minutes=30))
        self.assertNotEqual(prima.pk, dopo.pk)
        self.assertEqual(IssueOccurrence.objects.filter(issue=dopo).count(), 1)
