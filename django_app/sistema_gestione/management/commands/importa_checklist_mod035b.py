"""Importa il Folder B EN 9100 dal MOD.035B; dry-run per impostazione predefinita."""
from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from sistema_gestione.models import ChecklistModello
from sistema_gestione.services.importazione import scrivi_checklist_en9100
from sistema_gestione.services.mod035b_import import Mod035BFormatoNonRiconosciuto, leggi_folder_b


class Command(BaseCommand):
    help = "Importa dal PDF MOD.035B il modello versionato della checklist EN 9100 Folder B."

    def add_arguments(self, parser):
        parser.add_argument("pdf", help="Percorso del PDF MOD.035B")
        parser.add_argument("--revisione", type=int, default=0, help="Revisione del modello (default: 0)")
        parser.add_argument("--apply", action="store_true", help="Scrive nel database (default: dry-run)")

    def handle(self, *args, **options):
        try:
            sezioni = leggi_folder_b(options["pdf"])
        except (FileNotFoundError, RuntimeError) as exc:
            raise CommandError(f"File non leggibile: {options['pdf']}") from exc
        except Mod035BFormatoNonRiconosciuto as exc:
            raise CommandError(str(exc)) from exc
        totale = sum(len(s.domande) for s in sezioni)
        self.stdout.write(f"Sezioni lette: {len(sezioni)}; domande: {totale}")
        for sezione in sezioni:
            self.stdout.write(f"  {sezione.codice} {sezione.titolo}: {len(sezione.domande)} domande")
        if not options["apply"]:
            self.stdout.write(self.style.NOTICE("DRY-RUN: nessuna scrittura. Rilancia con --apply."))
            return
        revisione = options["revisione"]
        if ChecklistModello.objects.filter(
            codice=ChecklistModello.CODICE_EN9100_FOLDER_B, revisione=revisione,
        ).exists():
            raise CommandError(f"Esiste già il modello EN 9100 Folder B Rev.{revisione}.")
        scrivi_checklist_en9100(sezioni, revisione, origine=f"Import PDF: {Path(options['pdf']).name}")
        self.stdout.write(self.style.SUCCESS(
            f"Creato modello EN 9100 Folder B Rev.{revisione}: {len(sezioni)} sezioni, {totale} domande."
        ))
