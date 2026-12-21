"""Importa l'analisi del rischio del MOD.165 in una revisione della SoA.

Esempio: manage.py importa_rischi_mod165 "<percorso PDF MOD.165>" --numero 4 [--apply] [--sostituisci]

Legge «Threat Risk», «Threats vs Controls», «Threat Monitoring» e «OT Treatment Plan»; senza --apply
mostra solo il riepilogo e il confronto fra il residuo del PDF e quello ricalcolato dalla SoA.
"""
from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from sistema_gestione.models import SoaRevisione
from sistema_gestione.services.importazione import confronta_residui, scrivi_rischi
from sistema_gestione.services.mod165_import import Mod165FormatoNonRiconosciuto
from sistema_gestione.services.mod165_rischi_import import leggi_analisi_rischio


class Command(BaseCommand):
    help = "Importa l'analisi del rischio (minacce, matrice controlli, scenari OT) dal PDF del MOD.165."

    def add_arguments(self, parser):
        parser.add_argument("pdf")
        parser.add_argument("--numero", type=int, required=True, help="Revisione della SoA (MOD.165) di destinazione.")
        parser.add_argument("--apply", action="store_true", help="Scrive nel database (senza: solo verifica).")
        parser.add_argument("--sostituisci", action="store_true",
                            help="Sostituisce un'analisi già presente (solo revisione in bozza).")

    def handle(self, *args, **options):
        revisione = SoaRevisione.objects.filter(numero=options["numero"]).first()
        if revisione is None:
            raise CommandError(f"La revisione {options['numero']} della SoA non esiste: importa prima la Control Matrix "
                               "con importa_soa_mod165.")
        try:
            analisi = leggi_analisi_rischio(options["pdf"])
        except (OSError, RuntimeError) as exc:
            raise CommandError(f"File non leggibile: {options['pdf']}") from exc
        except Mod165FormatoNonRiconosciuto as exc:
            raise CommandError(str(exc)) from exc

        sconosciuti, coerenti, diverse = confronta_residui(analisi, revisione)
        self.stdout.write(
            f"Minacce: {len(analisi.minacce)} (con controlli: {sum(1 for m in analisi.minacce if m.controlli)}); "
            f"soglia: {analisi.soglia}; scenari OT: {len(analisi.scenari_ot)}; "
            f"vulnerabilità attese: {len(analisi.vulnerabilita_attese)}"
        )
        self.stdout.write(f"Residuo del PDF ricalcolato dalla SoA Rev.{revisione.numero}: {coerenti} uguali, {diverse} diversi.")
        if sconosciuti:
            self.stdout.write(self.style.WARNING(f"Controlli non nel catalogo: {', '.join(sconosciuti)}"))
        if diverse:
            self.stdout.write(self.style.WARNING(
                "Le differenze indicano che la SoA della revisione non è quella del PDF: verifica il numero di revisione."))
        if not options["apply"]:
            self.stdout.write(self.style.NOTICE("DRY-RUN: nessuna scrittura. Rilancia con --apply."))
            return
        if revisione.minacce.exists() or revisione.scenari_ot.exists():
            if not options["sostituisci"]:
                raise CommandError("La revisione ha già un'analisi del rischio: usa --sostituisci (solo in bozza).")
            if revisione.stato != SoaRevisione.STATO_BOZZA:
                raise CommandError("Si sostituisce l'analisi solo di una revisione in bozza.")
        scrivi_rischi(analisi, revisione, origine=f"Import PDF: {Path(options['pdf']).name}")
        self.stdout.write(self.style.SUCCESS(
            f"Analisi del rischio importata nella SoA Rev.{revisione.numero}: {len(analisi.minacce)} minacce, "
            f"{len(analisi.scenari_ot)} scenari OT."
        ))
