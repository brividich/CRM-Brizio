r"""Guardia della sorveglianza degli asset critici, indipendente dal cluster delle attività.

Da pianificare nell'Utilità di pianificazione di Windows ogni 10 minuti::

    python django_app\manage.py sorveglianza_guardia

Se i giri della sorveglianza si sono fermati (qcluster spento o bloccato) manda l'email «Sorveglianza
asset critici FERMA» ai destinatari, al massimo una volta l'ora. ``--giro`` esegue anche un giro dei
controlli, per chi vuole far girare la sorveglianza dal pianificatore invece che dal cluster.
"""
from django.core.management.base import BaseCommand

from contatori import sorveglianza


class Command(BaseCommand):
    help = "Avvisa se la sorveglianza degli asset critici è ferma (con --giro esegue anche i controlli)."

    def add_arguments(self, parser):
        parser.add_argument("--giro", action="store_true", help="Esegue anche un giro dei controlli.")

    def handle(self, *args, **opts):
        if opts["giro"]:
            self.stdout.write(f"Giro: {sorveglianza.giro()}")
        esito = sorveglianza.guardia()
        sorveglianza.segna_guardia_windows()
        self.stdout.write(f"Guardia: {esito}")
