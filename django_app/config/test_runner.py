from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
import subprocess
import sys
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
# di rifare da zero le ~1250 migrazioni (30-40 minuti). PN_TEST_DB_BASE="" lo spegne,
# PN_TEST_DB_BASE=<file> impone una base precisa.
#
# Basi aggiornate da sole (16/12/2026): la base del 02/12 non era più stata aggiornata
# e ogni giro rifaceva 105 migrazioni, alcune con dati (minuti di attesa a ogni test).
# Ora, se un giro applica almeno BASE_AUTO_SOGLIA migrazioni e sono TUTTE già in
# origin/main, il DB appena migrato diventa la nuova db_base.sqlite3; la precedente
# passa allo storico db_base_<data>.sqlite3 (si tengono le ultime BASE_DA_TENERE): un ramo più vecchio di main
# non può usare una base più nuova, e prende la più recente compatibile invece di
# migrare da zero. PN_TEST_DB_AUTO_BASE=0 spegne il salvataggio automatico.
TEST_DB_BASE_DIR = Path("C:/Dev/pn-mockup-db")
TEST_DB_BASE_DEFAULT = str(TEST_DB_BASE_DIR / "db_base.sqlite3")
BASE_AUTO_SOGLIA = 10
BASE_DA_TENERE = 4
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


def basi_candidate() -> list[Path]:
    """Basi da provare, dalla più recente. Con PN_TEST_DB_BASE impostato vale solo quella."""
    valore = os.environ.get("PN_TEST_DB_BASE")
    if valore is not None:
        valore = valore.strip()
        if not valore:
            return []
        path = Path(valore)
        return [path] if path.is_file() else []
    if not TEST_DB_BASE_DIR.is_dir():
        return []
    basi = [p for p in TEST_DB_BASE_DIR.glob("db_base*.sqlite3") if p.is_file()]
    return sorted(basi, key=lambda p: p.stat().st_mtime, reverse=True)


def test_db_base() -> Path | None:
    basi = basi_candidate()
    return basi[0] if basi else None


def _applicate(db: Path) -> set | None:
    try:
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            return set(conn.execute("SELECT app, name FROM django_migrations"))
        finally:
            conn.close()  # su Windows un file aperto non si può sostituire
    except sqlite3.Error:
        return None


def _su_disco() -> set:
    """(app, nome) delle migrazioni del ramo, dai file: costruire il MigrationLoader costava ~6 s."""
    from django.apps import apps

    out = set()
    for cfg in apps.get_app_configs():
        cartella = Path(cfg.path) / "migrations"
        if not (cartella / "__init__.py").is_file():
            continue
        for f in cartella.glob("*.py"):
            if f.stem != "__init__" and not f.stem.startswith(("_", "~")):
                out.add((cfg.label, f.stem))
    return out


def base_compatibile(base: Path) -> bool:
    """La base non deve avere migrazioni applicate che in questo ramo non esistono."""
    applicate = _applicate(base)
    return applicate is not None and applicate <= _su_disco()


def scegli_base() -> tuple[Path | None, int]:
    """(base compatibile con meno migrazioni da applicare, quante ne mancano)."""
    su_disco = _su_disco()
    migliore, delta_min = None, None
    for base in basi_candidate():
        applicate = _applicate(base)
        if applicate is None or not applicate <= su_disco:
            continue
        delta = len(su_disco - applicate)
        if delta_min is None or delta < delta_min:
            migliore, delta_min = base, delta
        if delta == 0:
            break
    return migliore, delta_min or 0


def _file_su_main() -> set[str] | None:
    """Percorsi (relativi alla radice del repo) dei file presenti in origin/main; None se git non risponde."""
    radice = Path(__file__).resolve().parents[2]
    try:
        esito = subprocess.run(["git", "ls-tree", "-r", "--name-only", "origin/main", "--", "django_app"],
                               cwd=radice, capture_output=True, text=True, timeout=30,
                               stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if esito.returncode != 0:
        return None
    return set(esito.stdout.splitlines())


def migrazioni_tutte_su_main(migrazioni) -> bool:
    """True se ogni migrazione (app, nome) ha il suo file anche in origin/main."""
    from django.db.migrations.loader import MigrationLoader

    su_main = _file_su_main()
    if su_main is None:
        return False
    radice = Path(__file__).resolve().parents[2]
    disco = MigrationLoader(None, ignore_no_migrations=True).disk_migrations
    for chiave in migrazioni:
        mig = disco.get(chiave)
        modulo = sys.modules.get(type(mig).__module__) if mig is not None else None
        file = getattr(modulo, "__file__", None)
        if not file:
            return False
        try:
            relativo = Path(file).resolve().relative_to(radice).as_posix()
        except ValueError:
            return False
        if relativo not in su_main:
            return False
    return True


def salva_base(db: Path) -> Path:
    """Il DB migrato diventa la base: `db_base.sqlite3` resta sempre la più recente (le
    anteprime la usano per nome), la precedente passa allo storico `db_base_<data>.sqlite3`.
    Se il file è in copia da un altro giro (Windows non lo lascia sostituire), la nuova base
    va nello storico e la sceglie comunque `scegli_base`. Si tengono BASE_DA_TENERE basi."""
    TEST_DB_BASE_DIR.mkdir(parents=True, exist_ok=True)
    principale = TEST_DB_BASE_DIR / "db_base.sqlite3"
    temporaneo = TEST_DB_BASE_DIR / "db_base.tmp"
    temporaneo.unlink(missing_ok=True)
    sorgente, copia = sqlite3.connect(db), sqlite3.connect(temporaneo)
    try:
        sorgente.backup(copia)
    finally:
        sorgente.close()
        copia.close()

    def _storico(path: Path) -> Path:
        return TEST_DB_BASE_DIR / f"db_base_{time.strftime('%Y%m%d_%H%M%S', time.localtime(path.stat().st_mtime))}.sqlite3"

    try:
        if principale.exists():
            os.replace(principale, _storico(principale))
        os.replace(temporaneo, principale)
        nuova = principale
    except OSError:
        nuova = TEST_DB_BASE_DIR / f"db_base_{time.strftime('%Y%m%d_%H%M%S')}.sqlite3"
        os.replace(temporaneo, nuova)
    storico = sorted((p for p in TEST_DB_BASE_DIR.glob("db_base_*.sqlite3") if p != nuova),
                     key=lambda p: p.stat().st_mtime, reverse=True)
    for path in storico[BASE_DA_TENERE - 1:]:
        try:
            path.unlink()
        except OSError:
            pass  # in copia da un altro giro: la toglie il prossimo salvataggio
    return nuova


@contextlib.contextmanager
def _senza_migrate(verbosity: int):
    """In create_test_db: «migrate» diventa solo l'emissione di post_migrate."""
    from django.apps import apps as apps_globali
    from django.core.management.sql import emit_post_migrate_signal
    from django.core import management

    originale = management.call_command

    def chiama(nome, *args, **kwargs):
        if nome == "migrate":
            emit_post_migrate_signal(max(0, verbosity - 1), False, kwargs.get("database", "default"),
                                     apps=apps_globali, plan=[])
            return None
        return originale(nome, *args, **kwargs)

    management.call_command = chiama  # create_test_db la importa al momento della chiamata
    try:
        yield
    finally:
        management.call_command = originale


class NovicromDiscoverRunner(DiscoverRunner):
    """Use the release-suite labels when test discovery is invoked bare."""

    def build_suite(self, test_labels=None, **kwargs):
        if not test_labels:
            test_labels = list(getattr(settings, "DEFAULT_TEST_LABELS", ()))
        return super().build_suite(test_labels, **kwargs)

    def setup_databases(self, **kwargs):
        self._db_copiato = None
        destinazione = Path(settings.DATABASES["default"].get("TEST", {}).get("NAME") or "")
        prima = None
        if (
            self.keepdb
            and destinazione.name.startswith("suite_")
            and not destinazione.exists()
            and settings.DATABASES["default"]["ENGINE"].endswith("sqlite3")
        ):
            base, delta = scegli_base()
            if base is not None:
                shutil.copyfile(base, destinazione)
                self._db_copiato = destinazione
                prima = _applicate(destinazione) or set()
                if self.verbosity >= 1:
                    print(f"DB di test copiato da {base}: {delta} migrazioni da applicare.")
            elif basi_candidate() and self.verbosity >= 1:
                print("Nessuna base di test compatibile con questo ramo (ha migrazioni che il ramo non ha): "
                      "si migra da zero. Unisci origin/main al ramo per ripartire da una base.")
        if self._db_copiato and not (_su_disco() - prima):
            # Base già in pari: `migrate` ricostruirebbe lo stato di tutte le migrazioni per
            # non applicarne nessuna (~11 s). Restano i segnali post_migrate (permessi, tipi
            # di contenuto, colonne legacy), che sono idempotenti.
            with _senza_migrate(self.verbosity):
                risultato = super().setup_databases(**kwargs)
        else:
            risultato = super().setup_databases(**kwargs)
        if self._db_copiato:
            nuove = (_applicate(self._db_copiato) or set()) - prima
            manuale = os.environ.get("PN_TEST_DB_SALVA_BASE") == "1"
            automatico = (os.environ.get("PN_TEST_DB_AUTO_BASE", "1") != "0"
                          and os.environ.get("PN_TEST_DB_BASE") is None
                          and len(nuove) >= BASE_AUTO_SOGLIA and migrazioni_tutte_su_main(nuove))
            if manuale or automatico:
                try:
                    salvata = salva_base(self._db_copiato)
                    print(f"DB di test base aggiornato: {salvata} (+{len(nuove)} migrazioni).")
                except (OSError, sqlite3.Error) as exc:
                    print(f"DB di test base non aggiornato: {exc}")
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
