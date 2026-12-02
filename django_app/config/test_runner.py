from __future__ import annotations

import os
import shutil
import sqlite3
import time
from pathlib import Path

from django.conf import settings
from django.test.runner import DiscoverRunner

# Cartella dei file temporanei dei test (django_app/.tmp_tests): alcuni test vi
# creano media_root usa-e-getta che, se il test si interrompe, restano su disco.
TMP_TESTS_DIR = Path(__file__).resolve().parents[1] / ".tmp_tests"
TMP_TESTS_ORPHAN_GLOBS = ("tasks_test_media_*",)

# DB di test di partenza: SQLite con il solo schema già migrato (+ seed delle
# data-migration, nessun dato). Con --keepdb ogni esecuzione ne copia una sua
# versione (suite_<pid>.sqlite3) e applica solo le migrazioni mancanti, invece
# di rifare da zero le ~1100 migrazioni (30-40 minuti). PN_TEST_DB_BASE="" lo spegne.
TEST_DB_BASE_DEFAULT = "C:/Dev/pn-mockup-db/db_base.sqlite3"
SUITE_DB_ORPHAN_HOURS = 12


def cleanup_tmp_tests(root: Path = TMP_TESTS_DIR) -> None:
    """Rimuove le cartelle temporanee orfane lasciate dai test in `.tmp_tests`."""
    if not root.is_dir():
        return
    for pattern in TMP_TESTS_ORPHAN_GLOBS:
        for path in root.glob(pattern):
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
    # DB suite_<pid> lasciati da esecuzioni interrotte o vecchie (anche -journal/-wal).
    limite = time.time() - SUITE_DB_ORPHAN_HOURS * 3600
    for path in root.glob("suite_*.sqlite3*"):
        try:
            if path.is_file() and path.stat().st_mtime < limite:
                path.unlink()
        except OSError:
            pass


def test_db_base() -> Path | None:
    valore = os.environ.get("PN_TEST_DB_BASE", TEST_DB_BASE_DEFAULT).strip()
    if not valore:
        return None
    path = Path(valore)
    return path if path.is_file() else None


def base_compatibile(base: Path) -> bool:
    """La base non deve avere migrazioni applicate che in questo ramo non esistono."""
    from django.db.migrations.loader import MigrationLoader

    try:
        conn = sqlite3.connect(f"file:{base.as_posix()}?mode=ro", uri=True)
        try:
            applicate = set(conn.execute("SELECT app, name FROM django_migrations"))
        finally:
            conn.close()  # su Windows un file aperto non si può sostituire
    except sqlite3.Error:
        return False
    su_disco = set(MigrationLoader(None, ignore_no_migrations=True).disk_migrations)
    return applicate <= su_disco


class NovicromDiscoverRunner(DiscoverRunner):
    """Use the release-suite labels when test discovery is invoked bare."""

    def build_suite(self, test_labels=None, **kwargs):
        if not test_labels:
            test_labels = list(getattr(settings, "DEFAULT_TEST_LABELS", ()))
        return super().build_suite(test_labels, **kwargs)

    def setup_databases(self, **kwargs):
        self._db_copiato = None
        destinazione = Path(settings.DATABASES["default"].get("TEST", {}).get("NAME") or "")
        base = test_db_base() if self.keepdb else None
        if (
            base
            and destinazione.name.startswith("suite_")
            and not destinazione.exists()
            and settings.DATABASES["default"]["ENGINE"].endswith("sqlite3")
        ):
            if base_compatibile(base):
                shutil.copyfile(base, destinazione)
                self._db_copiato = destinazione
                if self.verbosity >= 1:
                    print(f"DB di test copiato da {base}: si applicano solo le migrazioni mancanti.")
            elif self.verbosity >= 1:
                print(f"DB di test base {base} ha migrazioni assenti in questo ramo: si migra da zero.")
        risultato = super().setup_databases(**kwargs)
        if self._db_copiato and os.environ.get("PN_TEST_DB_SALVA_BASE") == "1":
            # Da un worktree su origin/main appena aggiornato: la base riparte dal delta di oggi.
            temporaneo = base.with_suffix(".tmp")
            temporaneo.unlink(missing_ok=True)
            sorgente, copia = sqlite3.connect(self._db_copiato), sqlite3.connect(temporaneo)
            try:
                sorgente.backup(copia)
            finally:
                sorgente.close()
                copia.close()
            os.replace(temporaneo, base)
            print(f"DB di test base aggiornato: {base}")
        return risultato

    def teardown_databases(self, old_config, **kwargs):
        super().teardown_databases(old_config, **kwargs)
        db = getattr(self, "_db_copiato", None)
        if db is not None:
            from django.db import connections

            connections.close_all()
            for path in db.parent.glob(db.name + "*"):
                try:
                    path.unlink()
                except OSError:
                    pass

    def teardown_test_environment(self, **kwargs):
        super().teardown_test_environment(**kwargs)
        cleanup_tmp_tests()
