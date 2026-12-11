"""Elimina da STATIC_ROOT le copie con hash che il manifest attuale non usa più.

Il deploy lancia ``collectstatic`` senza ``--clear``: così la release ancora
attiva continua a trovare i propri file (``theme.<hash vecchio>.css``) finché
non si attiva la nuova. Dopo l'attivazione riuscita questo comando toglie le
copie vecchie: cancella solo i file ``nome.<12 esadecimali>.ext`` il cui file
originale (``nome.ext``) è nel manifest ma con un hash diverso. Tutto il resto
(file non gestiti dal manifest, file senza hash) resta dov'è.

Su Windows il manifest scrive con ``\\`` i percorsi dei file che non sono CSS
o JS (immagini, font): il confronto va fatto dopo averli portati a ``/``,
altrimenti le copie in uso sembrano orfane.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

MANIFEST_NAME = "staticfiles.json"
HASHED_RE = re.compile(r"^(?P<base>.+)\.(?P<hash>[0-9a-f]{12})(?P<ext>\.[^.]+)$")


def _posix(percorso: str) -> str:
    return str(percorso).replace("\\", "/")


def trova_orfani(static_root: Path) -> list[Path]:
    manifest_path = static_root / MANIFEST_NAME
    if not manifest_path.is_file():
        raise CommandError(f"Manifest non trovato: {manifest_path}")
    try:
        paths = json.loads(manifest_path.read_text(encoding="utf-8")).get("paths") or {}
    except (OSError, ValueError) as exc:
        raise CommandError(f"Manifest illeggibile: {manifest_path} ({exc})") from exc
    if not paths:
        raise CommandError(f"Manifest vuoto: {manifest_path}")

    originali = {_posix(k) for k in paths.keys()}
    in_uso = originali | {_posix(v) for v in paths.values()}
    orfani: list[Path] = []
    for file in static_root.rglob("*"):
        if not file.is_file():
            continue
        rel = file.relative_to(static_root).as_posix()
        if rel in in_uso:
            continue
        m = HASHED_RE.match(file.name)
        if not m:
            continue
        originale = (file.parent / f"{m['base']}{m['ext']}").relative_to(static_root).as_posix()
        if originale in originali:
            orfani.append(file)
    return sorted(orfani)


class Command(BaseCommand):
    help = (
        "Dopo l'attivazione di una release: elimina da STATIC_ROOT le copie con hash "
        "dei file statici che il manifest attuale non usa più."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Elenca senza cancellare.")

    def handle(self, *args, **options):
        static_root = Path(settings.STATIC_ROOT)
        orfani = trova_orfani(static_root)
        dry = options["dry_run"]
        cancellati = 0
        for file in orfani:
            rel = file.relative_to(static_root).as_posix()
            if dry:
                self.stdout.write(f"  da eliminare: {rel}")
                continue
            try:
                file.unlink()
                cancellati += 1
            except OSError as exc:
                self.stderr.write(f"  non eliminato {rel}: {exc}")
        if dry:
            self.stdout.write(f"Statici orfani trovati: {len(orfani)} (nessuno eliminato, --dry-run).")
        else:
            self.stdout.write(self.style.SUCCESS(f"Statici orfani eliminati: {cancellati} di {len(orfani)}."))
