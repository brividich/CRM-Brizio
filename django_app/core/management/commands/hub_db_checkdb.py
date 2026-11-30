"""Controllo di integrità (DBCC CHECKDB) sul database vivo (BUILD_SPEC Backup v2, blocco B3).

  manage.py hub_db_checkdb                      # controllo logico completo su HUB + BACKUP_EXTRA_DATABASES
  manage.py hub_db_checkdb --physical           # solo struttura fisica (PHYSICAL_ONLY): più leggero
  manage.py hub_db_checkdb --database NOME      # un solo database fra quelli previsti
  manage.py hub_db_checkdb --physical --first-sunday-only   # per il task settimanale: lavora solo
                                                            # la prima domenica del mese

Il controllo ordinario è quello della prova di ripristino, che gira sulla copia e non pesa sul
database vivo. Questo comando serve per un task mensile facoltativo (prima domenica alle 01:00,
fuori dal FULL delle 02:00 e dalla prova delle 04:00): registra un ``DbIntegrityCheck`` per
database (``source=live``) e un ``BackupRun`` di tipo «Controllo integrità», e aggiorna
``LastGoodCheckDbTime`` di SQL Server.
Exit code: 0 = OK (o giorno saltato), 2 = CHECKDB con errori.
"""
from __future__ import annotations

import json
import sys

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.backup_engine import integrity
from core.backup_engine.config import load_config


class Command(BaseCommand):
    help = "DBCC CHECKDB sul database vivo, con esito in DbIntegrityCheck e BackupRun (tipo «Controllo integrità»)."

    def add_arguments(self, parser):
        parser.add_argument("--physical", action="store_true", help="Solo PHYSICAL_ONLY (default: logico completo).")
        parser.add_argument("--database", default=None, help="Un solo database (default: HUB + BACKUP_EXTRA_DATABASES).")
        parser.add_argument("--env", default=None)
        parser.add_argument("--first-sunday-only", action="store_true",
                            help="Esce senza fare nulla se oggi non è la prima domenica del mese (task settimanale).")
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--no-exit-code", action="store_true")

    def handle(self, *args, **opts):
        try:
            cfg = load_config(opts["env"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if opts["first_sunday_only"]:
            today = timezone.localdate()
            if today.weekday() != 6 or today.day > 7:
                self.stdout.write("Oggi non è la prima domenica del mese: controllo non eseguito.")
                return
        mode = integrity.PHYSICAL if opts["physical"] else integrity.LOGICAL
        try:
            res = integrity.run_live_checkdb(cfg, mode=mode, databases=[opts["database"]] if opts["database"] else None)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if opts["json"]:
            self.stdout.write(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        else:
            style = self.style.SUCCESS if res["status"] == "ok" else self.style.ERROR
            self.stdout.write(style(f"Controllo di integrità ({res['mode_label']}): {res['status'].upper()}"))
            for e in res["databases"]:
                line = f"  {e['database']}: {e['status'].upper()} · {e['duration_s']} s"
                if e.get("last_good_checkdb"):
                    line += f" · LastGoodCheckDbTime {e['last_good_checkdb']}"
                self.stdout.write(line)
                if e["error"]:
                    self.stdout.write(self.style.ERROR(f"    errore: {e['error']}"))
        if res["status"] != "ok" and not opts["no_exit_code"]:
            sys.exit(2)
