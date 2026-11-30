"""Manutenzione di indici e statistiche del database (SQL Server, Ola Hallengren ``IndexOptimize``).

  manage.py hub_db_maintenance                     # anteprima: che cosa verrebbe trattato, nessuna modifica
  manage.py hub_db_maintenance --apply             # esegue dbo.IndexOptimize e registra l'esito
  manage.py hub_db_maintenance --apply --max-minutes 30
  manage.py hub_db_maintenance --json

Senza le procedure di Ola Hallengren (``deployment/sql/ola``) resta solo l'anteprima: con ``--apply``
non viene modificato nulla e l'esecuzione è registrata come «Saltato». Soglie e parametri in
``core/db_maintenance.py``.
"""
from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from core import db_maintenance


class Command(BaseCommand):
    help = "Anteprima (default) o esecuzione con --apply della manutenzione di indici e statistiche."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true",
                            help="Esegue dbo.IndexOptimize (default: anteprima senza modifiche).")
        parser.add_argument("--max-minutes", type=int, default=db_maintenance.MAX_MINUTI,
                            help="Tempo massimo: oltre, non parte un altro comando (default %(default)s).")
        parser.add_argument("--json", action="store_true")

    def handle(self, *args, **opts):
        minuti = opts["max_minutes"]
        if not 1 <= minuti <= 600:
            raise CommandError("--max-minutes fuori intervallo (1–600).")
        if not db_maintenance.supportato():
            if opts["json"]:
                self.stdout.write(json.dumps({"saltata": "solo SQL Server"}))
            else:
                self.stdout.write("hub_db_maintenance: supportato solo su SQL Server. Nessuna azione.")
            return
        esito = db_maintenance.esegui(apply=opts["apply"], max_minutes=minuti, origine="comando")
        if opts["json"]:
            self.stdout.write(json.dumps(esito, default=str, indent=2, ensure_ascii=False))
            return
        if esito.get("dry_run"):
            self._anteprima(esito)
            return
        if esito.get("saltata"):
            self.stdout.write(self.style.WARNING(f"Non eseguita: {esito['saltata']}"))
            return
        riga = (f"Manutenzione {esito['stato']}: {esito['indici_riorganizzati']} indici riorganizzati, "
                f"{esito['indici_ricostruiti']} ricostruiti, {esito['statistiche']} statistiche aggiornate "
                f"in {esito['secondi']} s.")
        self.stdout.write(self.style.SUCCESS(riga) if esito["stato"] == "ok" else self.style.WARNING(riga))
        if esito.get("errore"):
            self.stdout.write(self.style.WARNING(esito["errore"]))

    def _anteprima(self, esito: dict) -> None:
        motore = esito["motore"]
        if motore["installata"]:
            self.stdout.write(f"Ola Hallengren installata (versione {motore['versione'] or 'non leggibile'}).")
        else:
            self.stdout.write(self.style.WARNING(esito["avviso"]))
            if motore["mancanti"]:
                self.stdout.write(f"Oggetti mancanti: {', '.join(motore['mancanti'])}.")
        self.stdout.write(
            f"Anteprima, nessuna modifica. Indici con almeno {db_maintenance.PAGINE_MIN} pagine: "
            f"{esito['da_riorganizzare']} da riorganizzare ({db_maintenance.FRAMM_RIORGANIZZA}-"
            f"{db_maintenance.FRAMM_RICOSTRUISCI}%), {esito['da_ricostruire']} da ricostruire "
            f"(da {db_maintenance.FRAMM_RICOSTRUISCI}%). Statistiche da aggiornare: {len(esito['statistiche'])} "
            f"su {esito['statistiche_modificate']} modificate.")
        for i in esito["indici"]:
            self.stdout.write(f"  {i['azione']:<13} {i['schema']}.{i['tabella']}.{i['indice']} "
                              f"({i['pagine']} pagine, {i['frammentazione']}%)")
        if motore["installata"]:
            self.stdout.write("Con --apply viene eseguito dbo.IndexOptimize con queste soglie.")
