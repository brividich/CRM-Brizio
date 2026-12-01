"""Mail «Formazione del giorno» all'amministrazione (la stessa del flusso pianificato).

Di solito parte da sola alle 8:00 dei giorni lavorativi; questo comando serve per una prova
(``--dry-run`` stampa il testo senza inviare) o per un invio manuale (``--forza``).
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from anagrafica.services.formazione_giorno_mail import invia


class Command(BaseCommand):
    help = "Invia la mail «Formazione del giorno» (dall'ultimo giorno lavorativo a ieri)."

    def add_arguments(self, parser):
        parser.add_argument("--recipients", nargs="*", help="Destinatari (sovrascrivono quelli del flusso).")
        parser.add_argument("--dry-run", action="store_true", help="Stampa senza inviare.")
        parser.add_argument("--forza", action="store_true", help="Invia anche in un giorno non lavorativo.")

    def handle(self, *args, **options):
        esito = invia(dry_run=options["dry_run"], forza=options["forza"], override=options.get("recipients") or None)
        if options["dry_run"]:
            self.stdout.write(f"Destinatari: {esito.get('destinatari')}")
            self.stdout.write(esito.get("oggetto", ""))
            self.stdout.write(esito.get("testo", ""))
            return
        if esito.get("inviata"):
            self.stdout.write(self.style.SUCCESS(f"Mail inviata: {esito['righe']} partecipazioni."))
        else:
            self.stdout.write(f"Mail non inviata: {esito.get('motivo')}.")
