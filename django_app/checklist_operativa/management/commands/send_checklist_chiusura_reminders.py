"""Promemoria ai responsabili con task non confermati prima di una chiusura.

Due canali, con due granularità diverse **di proposito**:

* **in-app**: una notifica per voce — nel campanello del portale ogni riga è
  un'azione da spuntare;
* **email**: **una sola** email per persona e per evento, con l'elenco delle sue
  voci mancanti. Il destinatario tipico di questo modulo (capo reparto,
  manutenzione) è proprio chi il portale non lo apre.

Le regole (on/off, giorni prima dell'inizio, anche ai vice) sono sull'evento,
nella scheda evento › Mail e avvisi; la logica vive in
``services.invia_promemoria_automatici``, che scrive anche il registro mail.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from checklist_operativa.services import invia_promemoria_automatici


class Command(BaseCommand):
    help = "Invia promemoria (in-app + email) ai responsabili di task non confermati per le chiusure in arrivo."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Mostra senza inviare nulla.")
        parser.add_argument(
            "--solo-notifiche", action="store_true",
            help="Salta le email e invia solo le notifiche in-app (comportamento storico).",
        )

    def handle(self, *args, **options):
        dry_run = bool(options.get("dry_run"))
        esito = invia_promemoria_automatici(
            dry_run=dry_run,
            solo_notifiche=bool(options.get("solo_notifiche")),
            log=self.stdout.write,
        )
        if dry_run:
            self.stdout.write(self.style.WARNING("[DRY-RUN] Nessuna notifica e nessuna email inviata."))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Notifiche inviate: {esito['notifiche']} · Email inviate: {esito['email']}"
            ))
