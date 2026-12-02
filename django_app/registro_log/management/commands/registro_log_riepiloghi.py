"""Riepiloghi mensili del Registro accessi, calcolati dall'archivio sigillato.

    python manage.py registro_log_riepiloghi                 # tutti i mesi chiusi ancora senza riepilogo
    python manage.py registro_log_riepiloghi --mese 2026-10  # rifà un mese (anche se c'è già)
    python manage.py registro_log_riepiloghi --forza         # rifà tutti i mesi chiusi

Di notte lo fa già il task ``registro_log_riepiloghi`` (due mesi per volta): il comando serve per
ricostruire subito i mesi passati dopo il rilascio.
"""
from __future__ import annotations

from datetime import datetime

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Calcola i riepiloghi mensili del Registro accessi leggendo l'archivio sigillato."

    def add_arguments(self, parser):
        parser.add_argument("--mese", help="AAAA-MM: rifà solo questo mese.")
        parser.add_argument("--forza", action="store_true", help="Rifà anche i mesi che hanno già il riepilogo.")

    def handle(self, *args, **options):
        from registro_log import riepiloghi

        if options["mese"]:
            try:
                d = datetime.strptime(options["mese"], "%Y-%m")
            except ValueError as exc:
                raise CommandError("Mese nel formato AAAA-MM, es. 2026-10.") from exc
            if not riepiloghi.mese_chiuso(d.year, d.month):
                raise CommandError("Il mese non è ancora chiuso (o ha giorni non sigillati).")
            r = riepiloghi.calcola_mese(d.year, d.month)
            self.stdout.write(f"{r}: {r.giorni_letti} giorni letti, {r.eventi} eventi.")
            return
        if options["forza"]:
            for anno, mese in riepiloghi.mesi_chiusi():
                r = riepiloghi.calcola_mese(anno, mese)
                self.stdout.write(f"{r}: {r.giorni_letti} giorni letti, {r.eventi} eventi.")
            return
        esito = riepiloghi.calcola_mancanti(massimo=None)
        self.stdout.write(f"Calcolati: {', '.join(esito['calcolati']) or 'nessuno'}.")
