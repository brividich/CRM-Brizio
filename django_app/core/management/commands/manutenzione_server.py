"""Pulizia dei file dell'ambiente: log, release vecchie (le congelate per il ripristino restano).

Senza ``--applica`` mostra solo cosa farebbe. Regole in :mod:`core.manutenzione_server`.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Pulisce log e release vecchie dell'ambiente (prova se manca --applica)."

    def add_arguments(self, parser):
        parser.add_argument("--applica", action="store_true", help="Cancella davvero (senza: solo il piano).")
        parser.add_argument("--solo", choices=("release", "log"), help="Solo release (e copie) o solo log.")
        parser.add_argument("--origine", default="comando")

    def handle(self, *args, **opts):
        from core import manutenzione_server as ms

        release = opts["solo"] in (None, "release")
        log = opts["solo"] in (None, "log")
        p = ms.piano(release=release, log=log)
        self.stdout.write(f"Ambiente: {p.ambiente or '—'}")
        for a in p.avvisi:
            self.stdout.write(self.style.WARNING(f"  ! {a}"))
        for commit, motivo in p.congelate.items():
            self.stdout.write(f"  Congelata {commit[:7]}: {motivo}")
        for t, etichetta in (("release", "Release"), ("backup_current", "Copie di current"),
                             ("hotfix", "Backup hotfix"), ("log", "Log per avvio"), ("log_ruotato", "Log ruotati")):
            voci = p.per_tipo(t)
            if voci:
                peso = sum(v.byte for v in voci)
                self.stdout.write(f"  {etichetta} da cancellare: {len(voci)}" + (f" ({peso // (1024 * 1024)} MB)" if peso else ""))
        for v in p.ruotare:
            self.stdout.write(f"  Da ruotare: {v.percorso} ({v.motivo})")
        if not opts["applica"]:
            self.stdout.write("Prova: nessun file toccato. Aggiungi --applica per pulire.")
            return
        esito = ms.esegui(applica=True, release=release, log=log, origine=opts["origine"])
        self.stdout.write(self.style.SUCCESS(
            f"Fatto: cancellati {esito['cancellate']}, liberati {esito['liberati_byte'] // (1024 * 1024)} MB, "
            f"ruotati {len(esito['ruotati'])}."))
        for e in esito["errori"]:
            self.stdout.write(self.style.ERROR(f"  - non rimosso: {e}"))
