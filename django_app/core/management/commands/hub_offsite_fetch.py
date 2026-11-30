"""Scarica un set dalla copia fuori sede e lo rimette nella forma di un target di backup.

  manage.py hub_offsite_fetch --list                              # set completi sul provider
  manage.py hub_offsite_fetch --set 20261129_020000_full --to D:\\ripristino
  manage.py hub_offsite_fetch --latest --to D:\\ripristino [--with-files]

Ricrea ``<dir>/<env>/<set_id>`` verificando lo SHA-256 di ogni file (se la copia è cifrata la
decifra con ``BACKUP_OFFSITE_ENCRYPTION_KEY``, che sta nel Recovery Kit). Con un FULL scarica
anche l'ultimo FILES e l'ultimo HOST non successivi e lo zip della release; ``--with-files``
aggiunge tutti i file dello store (media e radici private). Poi si usano gli strumenti di
sempre sulla cartella scaricata:

  manage.py hub_restore_plan --target D:\\ripristino
  manage.py hub_restore_drill --target D:\\ripristino
  restore-host.ps1 -BackupTarget D:\\ripristino -RecoveryKit <kit>

Solo lettura sul provider. Exit code: 0 = scaricato, 2 = errore.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.backup_engine import offsite
from core.backup_engine.config import load_config
from core.backup_engine.transfer import TransferError


class Command(BaseCommand):
    help = "Scarica un set dalla copia fuori sede, verifica gli SHA-256 e ricrea <dir>/<env>/<set_id>."

    def add_arguments(self, parser):
        parser.add_argument("--env", default=None)
        parser.add_argument("--set", dest="set_id", default=None, help="Set da scaricare (es. 20261129_020000_full).")
        parser.add_argument("--latest", action="store_true", help="L'ultimo FULL completo sul provider.")
        parser.add_argument("--list", action="store_true", help="Elenca i set completi sul provider e termina.")
        parser.add_argument("--to", default=None, help="Cartella di destinazione (diventa un BACKUP_TARGET).")
        parser.add_argument("--with-files", action="store_true",
                            help="Scarica anche tutti i file dello store referenziati dal set FILES.")
        parser.add_argument("--no-companions", action="store_true",
                            help="Solo il set indicato, senza FILES/HOST/zip della release collegati.")
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--no-exit-code", action="store_true")

    def handle(self, *args, **opts):
        try:
            cfg = load_config(opts["env"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if not cfg.offsite.backend:
            raise CommandError("Copia fuori sede non configurata (BACKUP_OFFSITE_BACKEND vuoto).")
        try:
            backend = offsite.build_backend(cfg)
            if opts["list"]:
                return self._list(cfg, backend, opts["json"])
            if not opts["to"]:
                raise CommandError("Indicare la cartella di destinazione con --to.")
            set_id = opts["set_id"]
            if opts["latest"]:
                last = offsite.latest_remote(cfg, backend, "full")
                if last is None:
                    raise offsite.OffsiteError("Nessun FULL completo nella copia fuori sede.")
                set_id = last["set_id"]
            if not set_id:
                raise CommandError("Indicare --set <id> oppure --latest (elenco: --list).")
            dest = Path(opts["to"])
            if dest.resolve() == cfg.target.resolve():
                raise CommandError("--to coincide con BACKUP_TARGET: scegliere un'altra cartella.")
            out = offsite.fetch_set(cfg, backend, set_id, dest, companions=not opts["no_companions"],
                                    objects=opts["with_files"],
                                    log=lambda m: None if opts["json"] else self.stdout.write(f"  {m}"))
        except (offsite.OffsiteError, TransferError, OSError, ValueError) as exc:
            self.stdout.write(self.style.ERROR(f"Download dalla copia fuori sede non riuscito: {exc}"))
            if not opts["no_exit_code"]:
                sys.exit(2)
            return
        if opts["json"]:
            self.stdout.write(json.dumps(out, ensure_ascii=False, indent=2, default=str))
            return
        self.stdout.write(self.style.SUCCESS(
            f"Scaricati {len(out['sets'])} set ({out['bytes'] / 1048576:.1f} MB"
            + (f", {out['objects']} file dello store" if out["objects"] else "") + f") in {dest / cfg.env}"))
        self.stdout.write(f"Prossimo passo: manage.py hub_restore_plan --target \"{dest}\" oppure "
                          f"manage.py hub_restore_drill --target \"{dest}\"")

    def _list(self, cfg, backend, as_json: bool) -> None:
        sets = offsite.remote_sets(cfg, backend)
        if as_json:
            self.stdout.write(json.dumps(sets, ensure_ascii=False, indent=2, default=str))
            return
        if not sets:
            self.stdout.write("Nessun set completo nella copia fuori sede.")
        for s in sets:
            until = f"{timezone.localtime(s['retain_until']):%d/%m/%Y}" if s["retain_until"] else "senza blocco"
            self.stdout.write(f"  {s['set_id']:<28} bloccato fino al {until}")
