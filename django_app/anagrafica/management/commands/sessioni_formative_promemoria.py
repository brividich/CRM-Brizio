"""Promemoria giornaliero delle sessioni formative: righe oltre la fine prevista e sessioni ferme.

Solo notifica in pagina (campanella) a chi tocca; nessuna mail. ``--dry-run`` elenca senza inviare.
Regole e soglia in ``anagrafica.services.sessioni.promemoria``.
"""
from django.core.management.base import BaseCommand
from django.urls import reverse


class Command(BaseCommand):
    help = "Ricorda a chi tocca le sessioni formative in ritardo o ferme."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Elenca i promemoria senza inviarli.")

    def handle(self, *args, **opzioni):
        from anagrafica.services import sessioni
        from anagrafica.views_richieste import _notifica

        voci = sessioni.promemoria()
        for voce in voci:
            if opzioni["dry_run"]:
                self.stdout.write(f"[{voce['tipo']}] a {sorted(voce['a'])}: {voce['testo']}")
                continue
            _notifica(voce["a"], voce["testo"], reverse("anagrafica:sessione", args=[voce["sessione"].pk]))
        self.stdout.write(f"Promemoria sessioni formative: {len(voci)}" + (" (prova, niente inviato)" if opzioni["dry_run"] else ""))
