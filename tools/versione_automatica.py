# -*- coding: utf-8 -*-
"""Versione automatica a ogni pacchetto (decisione del 30/11/2026).

Chiamato da deployment/scripts/package-release.ps1 subito prima di esportare
`release/prod`. Guarda i commit entrati in `release/prod` dall'ultima modifica del
file VERSION:
  - nessun commit                 -> nessun cambio (si reimpacchetta la stessa versione);
  - almeno un commit «feat...» o una migrazione nuova -> versione minore (1.N.k -> 1.N+1.0);
  - altrimenti (fix, docs, ...)                        -> patch          (1.N.k -> 1.N.k+1).

Poi, in un worktree temporaneo:
  1. applica tools/bump_version.py sulla punta di `release/prod` (tutte le voci di
     `[Unreleased]` di release finiscono sotto `## X.Y.Z - oggi`) e committa;
  2. riporta lo stesso commit in `main` con un merge; nel CHANGELOG di main passano
     sotto la versione solo le voci che sono davvero in release, quelle non ancora
     rilasciate restano in `[Unreleased]`;
  3. pusha `release/prod` e `main` (solo fast-forward: se qualcuno ha pushato nel
     frattempo si ferma senza toccare nulla) e aggiorna i ref locali.

Il bump è l'unico commit che va da release a main: non è una funzione, è l'etichetta
del pacchetto (la regola feature -> main -> release/prod resta per tutto il resto).

Uso:
    python tools/versione_automatica.py --dry-run      # dice solo che versione uscirebbe
    python tools/versione_automatica.py                # applica e pusha
    python tools/versione_automatica.py --no-push      # applica solo in locale (prove)
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
TITOLO_BUMP = "chore(release): versione "


class Errore(Exception):
    pass


def git(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    p = subprocess.run(["git", "-C", str(cwd or RADICE), *args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise Errore(f"git {' '.join(args)} fallito:\n{p.stderr.strip() or p.stdout.strip()}")
    return p.stdout.strip()


def versione_successiva(attuale: str, soggetti: list[str], migrazioni_nuove: int = 0) -> tuple[str | None, str]:
    """(nuova versione o None, motivazione) dai commit dall'ultimo bump.

    Minore se c'è almeno un commit «feat» o una migrazione nuova (regola di
    docs/ai/06: app, permessi o migrazioni nuove), altrimenti patch.
    """
    utili = [s for s in soggetti if not s.startswith(TITOLO_BUMP)]
    if not utili:
        return None, "nessun commit dall'ultima versione"
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", attuale)
    if not m:
        raise Errore(f"VERSION non è nel formato X.Y.Z: {attuale!r}")
    mag, mi, pa = map(int, m.groups())
    n_feat = sum(1 for s in utili if re.match(r"^feat\b", s))
    n_fix = sum(1 for s in utili if re.match(r"^fix\b", s))
    dettaglio = f"{len(utili)} commit, {n_feat} feat, {n_fix} fix, {migrazioni_nuove} migrazioni nuove"
    if n_feat or migrazioni_nuove:
        return f"{mag}.{mi + 1}.0", f"minore: {dettaglio}"
    return f"{mag}.{mi}.{pa + 1}", f"patch: {dettaglio}"


# ── CHANGELOG ───────────────────────────────────────────────────────────────

def _sezione_unreleased(testo: str) -> tuple[int, int]:
    """(inizio contenuto, fine contenuto) di [Unreleased]: dopo l'intestazione, fino al prossimo `## `."""
    m = re.search(r"^## \[Unreleased\][ \t]*\n", testo, re.M)
    if not m:
        raise Errore("sezione ## [Unreleased] non trovata nel CHANGELOG")
    n = re.search(r"^## ", testo[m.end():], re.M)
    fine = m.end() + n.start() if n else len(testo)
    return m.end(), fine


def _blocchi(contenuto: str) -> list[str]:
    """Voci `### ...` (ognuna con le sue righe), senza righe vuote ai bordi."""
    parti = re.split(r"(?m)^(?=### )", contenuto)
    return [p.strip("\n") for p in parti if p.strip()]


def changelog_main(main_prima: str, release_prima: str, release_dopo: str, versione: str) -> str:
    """CHANGELOG di main dopo il bump: sotto la versione le voci rilasciate, il resto in [Unreleased]."""
    rilasciate = set(_blocchi(release_prima[slice(*_sezione_unreleased(release_prima))]))
    a, b = _sezione_unreleased(main_prima)
    restano = [blk for blk in _blocchi(main_prima[a:b]) if blk not in rilasciate]
    m = re.search(rf"^## {re.escape(versione)} - .*?(?=^## )", release_dopo, re.M | re.S)
    if not m:
        raise Errore(f"sezione ## {versione} non trovata nel CHANGELOG di release dopo il bump")
    nuova = m.group(0).rstrip("\n") + "\n\n"
    testa = "\n" + ("\n\n".join(restano) + "\n\n" if restano else "")
    return main_prima[:a] + testa + nuova + main_prima[b:]


# ── flusso ──────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Versione automatica di release/prod prima del pacchetto.")
    ap.add_argument("--release", default="release/prod")
    ap.add_argument("--main", default="main")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--dry-run", action="store_true", help="calcola e stampa la versione senza toccare nulla")
    ap.add_argument("--no-push", action="store_true", help="niente push né aggiornamento dei ref (prove)")
    a = ap.parse_args(argv)

    rel_r, main_r = f"{a.remote}/{a.release}", f"{a.remote}/{a.main}"
    git("fetch", "--quiet", a.remote, a.release, a.main)
    punta_rel, punta_main = git("rev-parse", rel_r), git("rev-parse", main_r)

    ultimo_bump = git("log", "-1", "--format=%H", rel_r, "--", "VERSION")
    attuale = git("show", f"{rel_r}:VERSION").lstrip("﻿").strip()
    soggetti = git("log", "--no-merges", "--format=%s", f"{ultimo_bump}..{rel_r}").splitlines()
    aggiunti = git("diff", "--name-only", "--diff-filter=A", ultimo_bump, rel_r).splitlines()
    migrazioni = sum(1 for p in aggiunti if re.search(r"/migrations/\d{4}_[^/]*\.py$", p))
    nuova, perche = versione_successiva(attuale, soggetti, migrazioni)
    if not nuova:
        print(f"[versione] {attuale}: {perche}, nessun cambio.")
        return 0
    print(f"[versione] {attuale} -> {nuova} ({perche})")
    if a.dry_run:
        return 0

    oggi = dt.date.today().isoformat()
    wt = Path(tempfile.gettempdir()) / f"pn-versione-{nuova}-{dt.datetime.now():%H%M%S}"
    git("worktree", "add", "--detach", "--quiet", str(wt), punta_rel)
    try:
        release_prima = (wt / "CHANGELOG.md").read_text(encoding="utf-8")
        # 1. bump sulla punta di release
        r = subprocess.run([sys.executable, str(wt / "tools" / "bump_version.py"), nuova, "--data", oggi],
                           cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout.rstrip())
        if r.returncode != 0:
            raise Errore(f"bump_version.py fallito:\n{r.stderr.strip()}")
        release_dopo = (wt / "CHANGELOG.md").read_text(encoding="utf-8")
        git("add", "-u", cwd=wt)
        msg = (f"{TITOLO_BUMP}{nuova}\n\nVersione automatica del pacchetto ({perche}), "
               f"tools/versione_automatica.py.\n")
        git("commit", "--quiet", "-m", msg, cwd=wt)
        bump = git("rev-parse", "HEAD", cwd=wt)

        # 2. stesso commit in main, CHANGELOG ricalcolato
        git("checkout", "--quiet", "--detach", punta_main, cwd=wt)
        main_prima = (wt / "CHANGELOG.md").read_text(encoding="utf-8")
        git("merge", "--no-ff", "--no-commit", bump, cwd=wt, check=False)
        (wt / "CHANGELOG.md").write_text(changelog_main(main_prima, release_prima, release_dopo, nuova),
                                         encoding="utf-8", newline="\n")
        git("add", "CHANGELOG.md", cwd=wt)
        rimasti = git("diff", "--name-only", "--diff-filter=U", cwd=wt)
        if rimasti:
            raise Errore(f"conflitti nel riportare il bump in main (oltre al CHANGELOG): {rimasti}")
        git("commit", "--quiet", "-m",
            f"merge: {a.release} (versione {nuova}) into {a.main}\n\nBump automatico del pacchetto.\n", cwd=wt)
        fusione = git("rev-parse", "HEAD", cwd=wt)

        if a.no_push:
            print(f"[versione] --no-push: bump {bump[:9]} e merge in main {fusione[:9]} solo nel worktree {wt}")
            return 0
        # 3. push solo fast-forward, release prima di main
        git("push", "--quiet", a.remote, f"{bump}:refs/heads/{a.release}")
        git("push", "--quiet", a.remote, f"{fusione}:refs/heads/{a.main}")
        git("fetch", "--quiet", a.remote, a.release, a.main)
        for ramo, sha in ((a.release, bump), (a.main, fusione)):
            git("update-ref", f"refs/heads/{ramo}", sha)
        print(f"[versione] {nuova}: {a.release} {bump[:9]}, {a.main} {fusione[:9]} (pushati, ref locali aggiornati)")
        return 0
    except Errore as e:
        print(f"[versione] ERRORE: {e}", file=sys.stderr)
        print("[versione] Nessun push eseguito oltre a quanto indicato sopra; ripeti dopo aver risolto.", file=sys.stderr)
        return 1
    finally:
        if not a.no_push:
            git("worktree", "remove", "--force", str(wt), check=False)
            if wt.exists():
                shutil.rmtree(wt, ignore_errors=True)
            git("worktree", "prune", check=False)


if __name__ == "__main__":
    sys.exit(main())
