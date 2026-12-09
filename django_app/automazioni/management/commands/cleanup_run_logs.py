"""Retention dei RunLog automazioni: elimina i log piu' vecchi della finestra
di conservazione (GDPR - limitazione conservazione).

La finestra (giorni) si legge da SiteConfig via ``runlog_retention.get_retention_days``
(default 90), oppure si forza con ``--days``. Dry-run di default: serve ``--apply``
per cancellare davvero. Cancellazione a batch per non saturare il log SQL Server.

Esempi:
    python manage.py cleanup_run_logs                # dry-run, finestra da config
    python manage.py cleanup_run_logs --apply        # esegue, finestra da config
    python manage.py cleanup_run_logs --days 30 --apply
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Cancella i RunLog automazioni oltre la finestra di retention (GDPR)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            default=False,
            help="Esegue la cancellazione effettiva. Senza questo flag e' dry-run.",
        )
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Override dei giorni di retention (altrimenti da SiteConfig/default).",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=2000,
            help="Righe eliminate per batch (default 2000).",
        )

    def handle(self, *args, **options):
        from automazioni.models import AutomationRunLog
        from automazioni.runlog_retention import get_retention_days

        apply: bool = bool(options.get("apply"))
        days_opt = options.get("days")
        batch_size = max(100, int(options.get("batch_size") or 2000))

        days = int(days_opt) if days_opt is not None else get_retention_days()
        cutoff = timezone.now() - timedelta(days=days)
        mode = "[apply]" if apply else "[dry-run]"

        self._cleanup_queue(days=days, apply=apply)
        self._cleanup_mail_inviate(cutoff=cutoff, days=days, apply=apply)
        if days_opt is None:
            self._cleanup_flussi(apply=apply, batch_size=batch_size)

        base_qs = AutomationRunLog.objects.filter(started_at__lt=cutoff)
        total = base_qs.count()

        self.stdout.write(
            f"{mode} Retention RunLog: {days} giorni -> cutoff {cutoff.isoformat()} "
            f"| candidati alla cancellazione: {total}"
        )

        if total == 0 or not apply:
            if total and not apply:
                self.stdout.write("Esegui con --apply per cancellare.")
            return

        # Cancellazione a batch (gli AutomationActionLog figli cadono via CASCADE).
        deleted_total = 0
        while True:
            ids = list(
                AutomationRunLog.objects.filter(started_at__lt=cutoff)
                .values_list("id", flat=True)[:batch_size]
            )
            if not ids:
                break
            deleted, _ = AutomationRunLog.objects.filter(id__in=ids).delete()
            deleted_total += len(ids)
            self.stdout.write(f"  ... eliminati {deleted_total}/{total}")

        logger.info("cleanup_run_logs: eliminati %s RunLog oltre %s giorni", deleted_total, days)
        self.stdout.write(self.style.SUCCESS(f"Completato: {deleted_total} RunLog eliminati."))

    def _cleanup_flussi(self, *, apply: bool, batch_size: int) -> None:
        """Giri riusciti o saltati dei lavori pianificati oltre la loro finestra breve (default 30 giorni)."""
        from automazioni.models import AutomationRunLog
        from automazioni.runlog_retention import STATI_FLUSSI_BREVI, get_flussi_retention_days

        giorni = get_flussi_retention_days()
        limite = timezone.now() - timedelta(days=giorni)
        qs = AutomationRunLog.objects.filter(source_code="managed_flows", status__in=STATI_FLUSSI_BREVI,
                                             started_at__lt=limite)
        try:
            totale = qs.count()
            eliminati = 0
            while apply:
                ids = list(qs.values_list("id", flat=True)[:batch_size])
                if not ids:
                    break
                AutomationRunLog.objects.filter(id__in=ids).delete()
                eliminati += len(ids)
        except Exception:
            logger.exception("cleanup_run_logs: pulizia giri dei lavori pianificati non riuscita")
            return
        verbo = f"eliminati {eliminati}" if apply else f"candidati {totale}"
        self.stdout.write(f"Lavori pianificati: giri riusciti oltre {giorni} giorni {verbo}")

    def _cleanup_mail_inviate(self, *, cutoff, days: int, apply: bool) -> None:
        """Stessa retention per il registro «Mail inviate» (destinatari = dati personali)."""
        from automazioni.models import EmailInviata

        try:
            qs = EmailInviata.objects.filter(inviata_il__lt=cutoff)
            count = qs.count()
            if apply and count:
                qs.delete()
        except Exception:
            logger.exception("cleanup_run_logs: pulizia registro mail inviate non riuscita")
            return
        verb = "eliminate" if apply else "candidate"
        self.stdout.write(f"Mail inviate: righe oltre {days} giorni {verb}: {count}")

    def _cleanup_queue(self, *, days: int, apply: bool) -> None:
        """Stessa retention per gli eventi «done» di automation_event_queue (audit S2)."""
        from django.db import connection

        from automazioni.services import purge_processed_queue_events

        if connection.vendor != "microsoft":
            return
        try:
            count = purge_processed_queue_events(days, apply=apply)
        except Exception:
            logger.exception("cleanup_run_logs: pulizia automation_event_queue non riuscita")
            return
        verb = "eliminati" if apply else "candidati"
        self.stdout.write(f"Coda automazioni: eventi done oltre {days} giorni {verb}: {count}")
