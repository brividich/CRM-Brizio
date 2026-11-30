"""Motore di backup verificabile (BUILD_SPEC R1). Lanciato da Task Scheduler, non da qcluster.

  manage.py hub_backup --type full        # DB (HUB + BACKUP_EXTRA_DATABASES) WITH CHECKSUM + VERIFYONLY
  manage.py hub_backup --type log         # log delle transazioni (solo recovery FULL, nella finestra;
                                          # con recovery SIMPLE: un solo esito «saltato» al giorno)
  manage.py hub_backup --type files       # media + radici private, incrementale
  manage.py hub_backup --type host        # fotografia della macchina + zip della release
  manage.py hub_backup --type retention [--apply]   # GFS (dry-run senza --apply)
  manage.py hub_backup --type all         # full + files + host
  manage.py hub_backup --type offsite [--verify-remote] [--force]
                                          # terza copia fuori sede immutabile: carica i FULL verificati
                                          # settimanali/mensili, l'ultimo FILES e l'ultimo HOST
                                          # (--force: carica anche un set fermato dall'allarme dimensione)
  opzioni: --env prod --target \\\\nas\\hub-backup --dry-run --force (log fuori finestra)

Exit code per Task Scheduler: 0 = OK, 1 = con avvisi, 2 = fallito.
"""
from __future__ import annotations

import sys

from django.core.management.base import BaseCommand, CommandError

from core.backup_engine import engine
from core.backup_engine.config import load_config


class Command(BaseCommand):
    help = "Esegue un backup verificabile (full/log/files/host/retention/offsite/all) con manifest e stato."

    def add_arguments(self, parser):
        parser.add_argument("--type", required=True, choices=["full", "log", "files", "host", "retention", "offsite", "all"])
        parser.add_argument("--env", default=None, help="Ambiente nei percorsi (prod/test); default dai settings.")
        parser.add_argument("--target", default=None, help="Sovrascrive BACKUP_TARGET.")
        parser.add_argument("--dry-run", action="store_true", help="Mostra cosa farebbe, senza scrivere.")
        parser.add_argument("--apply", action="store_true", help="Solo retention: elimina davvero.")
        parser.add_argument("--force", action="store_true",
                            help="Log: anche fuori dalla finestra oraria. Offsite: carica anche i set fermati "
                                 "dall'allarme dimensione.")
        parser.add_argument("--verify-remote", action="store_true",
                            help="Solo offsite: dopo il caricamento controlla i set sul provider (presenza, "
                                 "SHA-256 e download a campione).")
        parser.add_argument("--no-exit-code", action="store_true", help="Non terminare con exit code (uso da altri comandi).")

    def handle(self, *args, **opts):
        try:
            cfg = load_config(opts["env"], opts["target"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        for w in cfg.warnings:
            self.stdout.write(self.style.WARNING(f"! {w}"))
        if not opts["dry_run"]:
            n = engine.reconcile_pending(cfg)
            if n:
                self.stdout.write(f"Riconciliati {n} esiti rimasti in status.json.")
        kinds = ["full", "files", "host"] if opts["type"] == "all" else [opts["type"]]
        worst = 0
        for kind in kinds:
            self.stdout.write(self.style.MIGRATE_HEADING(f"== {kind} · ambiente {cfg.env} · {cfg.env_root}"))
            if kind == "full":
                res = engine.run_full(cfg, dry_run=opts["dry_run"])
            elif kind == "log":
                res = engine.run_log(cfg, dry_run=opts["dry_run"], force=opts["force"])
            elif kind == "files":
                res = engine.run_files(cfg, dry_run=opts["dry_run"])
            elif kind == "host":
                res = engine.run_host(cfg, dry_run=opts["dry_run"])
            elif kind == "offsite":
                if not cfg.offsite.backend:
                    raise CommandError("Copia fuori sede non configurata: impostare BACKUP_OFFSITE_BACKEND e "
                                       "BACKUP_OFFSITE_URL nel .env.")
                res = engine.run_offsite(cfg, dry_run=opts["dry_run"], force=opts["force"],
                                         verify_remote=opts["verify_remote"])
                self._report_offsite(res)
            else:
                res = engine.run_retention(cfg, dry_run=not opts["apply"] or opts["dry_run"],
                                           log=lambda m: self.stdout.write(f"  {m}"))
            self._report(res)
            worst = max(worst, res.exit_code)
        if worst and not opts["no_exit_code"]:
            sys.exit(worst)

    def _report_offsite(self, res) -> None:
        info = (res.manifest or {}).get("offsite") or {}
        for sid in info.get("uploaded", []):
            self.stdout.write(f"  caricato: {sid}")
        for sid in info.get("present", []):
            self.stdout.write(f"  già presente: {sid}")
        for sid, why in (info.get("blocked") or {}).items():
            self.stdout.write(self.style.WARNING(f"  fermato: {sid} ({why})"))
        if info.get("verify"):
            v = info["verify"]
            self.stdout.write(f"  verifica remota: {v['sets']} set, {v['objects']} oggetti, {v['sampled']} scaricati a "
                              f"campione, {len(v['errors'])} errori")

    def _report(self, res) -> None:
        style = {"ok": self.style.SUCCESS, "warning": self.style.WARNING,
                 "skipped": self.style.NOTICE}.get(res.status, self.style.ERROR)
        line = f"  esito: {res.status.upper()}"
        if res.set_id:
            line += f" · set {res.set_id}"
        if res.bytes:
            line += f" · {res.bytes / 1048576:.1f} MB"
        if res.verify_status:
            line += f" · verifica {res.verify_status}"
        self.stdout.write(style(line))
        if res.error:
            self.stdout.write(self.style.ERROR(f"  errore: {res.error}"))
        for w in res.warnings:
            if res.status == "skipped":
                self.stdout.write(f"  nota: {w}")
            else:
                self.stdout.write(self.style.WARNING(f"  avviso: {w}"))
