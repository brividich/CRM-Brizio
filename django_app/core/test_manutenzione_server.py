"""Manutenzione server: release congelate, release vecchie, log (cartelle finte, nessun file reale)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core import manutenzione_server as ms

VECCHIO = time.time() - 90 * 86400


def _vecchio(p: Path, quando: float = VECCHIO):
    os.utime(p, (quando, quando))


def _release(env: Path, nome: str, commit: str) -> Path:
    d = env / "releases" / nome
    d.mkdir(parents=True)
    (d / "BUILD_INFO.json").write_text(json.dumps({"commit": commit}), encoding="utf-8")
    (d / "django_app").mkdir()
    (d / "django_app" / "x.py").write_text("x", encoding="utf-8")
    _vecchio(d)
    return d


class _Ambiente(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.env = Path(self._tmp.name) / "prod"
        (self.env / "releases").mkdir(parents=True)
        (self.env / "logs").mkdir()
        (self.env / "current").mkdir()
        (self.env / "current" / "BUILD_INFO.json").write_text(json.dumps({"commit": "attivo0"}), encoding="utf-8")
        for i in range(1, 9):  # 20261101_000000 ... 20261108_000000
            _release(self.env, f"2026110{i}_000000", f"commit{i}")
        _release(self.env, "20261109_000000", "attivo0")

    def tearDown(self):
        self._tmp.cleanup()


class PianoReleaseTests(_Ambiente):
    def test_tiene_attiva_tre_precedenti_e_congelate(self):
        (self.env / "releases" / "20261102_000000" / "CONGELATA").write_text("", encoding="utf-8")
        with mock.patch.object(ms, "release_congelate", return_value=({"commit1": "backup X"}, [])):
            p = ms.piano(self.env, log=False)
        tenute = {Path(v.percorso).name: v.motivo for v in p.tenere if v.tipo == "release"}
        self.assertEqual(tenute["20261109_000000"], "release attiva")
        self.assertIn("congelata", tenute["20261101_000000"])
        self.assertIn("a mano", tenute["20261102_000000"])
        self.assertEqual({n for n, m in tenute.items() if "precedenti" in m},
                         {"20261108_000000", "20261107_000000", "20261106_000000"})
        self.assertEqual({Path(v.percorso).name for v in p.per_tipo("release")},
                         {"20261103_000000", "20261104_000000", "20261105_000000"})

    def test_backup_non_leggibili_nessuna_release_cancellata(self):
        with mock.patch.object(ms, "release_congelate", return_value=(None, ["target non raggiungibile"])):
            p = ms.piano(self.env, log=False)
        self.assertEqual(p.per_tipo("release"), [])
        self.assertIn("target non raggiungibile", p.avvisi)

    def test_copie_di_current_ne_restano_tre(self):
        for g in range(1, 7):
            d = self.env / f"current_dir_backup_2026110{g}_120000"
            d.mkdir()
            _vecchio(d)
        with mock.patch.object(ms, "release_congelate", return_value=({}, [])):
            p = ms.piano(self.env, log=False)
        self.assertEqual(len(p.per_tipo("backup_current")), 3)
        self.assertNotIn("current_dir_backup_20261106_120000", {Path(v.percorso).name for v in p.per_tipo("backup_current")})

    def test_esegui_cancella_e_salva_esito(self):
        with mock.patch.object(ms, "release_congelate", return_value=({}, [])):
            esito = ms.esegui(applica=True, env=self.env, log=False)
        self.assertEqual(esito["cancellate"]["release"], 5)
        self.assertTrue((self.env / "releases" / "20261109_000000").exists())
        self.assertFalse((self.env / "releases" / "20261101_000000").exists())
        self.assertEqual(ms.ultimo_esito(self.env)["cancellate"]["release"], 5)


@unittest.skipUnless(sys.platform == "win32", "junction NTFS")
class CollegamentiCurrentTests(_Ambiente):
    """I current_dir_backup_* veri sono junction verso releases\\ (deploy dell'11/12/2026)."""

    def _junction(self, nome: str, release: str) -> Path:
        import _winapi

        link = self.env / f"current_dir_backup_{nome}"
        _winapi.CreateJunction(str(self.env / "releases" / release), str(link))
        return link

    def _rotta(self, nome: str) -> Path:
        d = _release(self.env, f"via_{nome}", "eliminata")
        link = self._junction(nome, d.name)
        d.rename(self.env / f"altrove_{nome}")
        return link

    def test_toglie_solo_il_collegamento_e_mai_la_release(self):
        link = [self._junction(f"2026110{g}_120000", f"2026110{g}_000000") for g in range(4, 9)]
        with mock.patch.object(ms, "release_congelate", return_value=({"commit4": "x", "commit5": "x"}, [])), \
                mock.patch.object(ms, "ORE_IN_USO", 0):
            esito = ms.esegui(applica=True, env=self.env, log=False)
        self.assertEqual(esito["errori"], [])
        self.assertEqual([os.path.lexists(p) for p in link], [False, False, True, True, True])
        for g in range(4, 9):
            self.assertTrue((self.env / "releases" / f"2026110{g}_000000" / "django_app" / "x.py").exists())

    def test_verso_release_eliminata_si_tolgono_tutti_anche_recenti(self):
        rotti = [self._rotta(f"2026110{g}_130000") for g in range(1, 6)]
        in_uscita = self._junction("20261101_120000", "20261101_000000")  # release cancellata nello stesso giro
        buono = self._junction("20261108_120000", "20261108_000000")
        with mock.patch.object(ms, "release_congelate", return_value=({}, [])):
            p = ms.piano(self.env, log=False)
            self.assertEqual(len(p.per_tipo("backup_current")), 6)
            esito = ms.esegui(applica=True, env=self.env, log=False)
        self.assertEqual(esito["errori"], [])
        self.assertFalse(any(os.path.lexists(x) for x in (*rotti, in_uscita)))
        self.assertTrue(buono.exists())
        self.assertTrue((self.env / "altrove_20261101_130000" / "django_app" / "x.py").exists())

    def test_release_collegamento_non_si_tocca(self):
        import _winapi

        fuori = Path(self._tmp.name) / "fuori"
        fuori.mkdir()
        link = self.env / "releases" / "20261001_000000"
        _winapi.CreateJunction(str(fuori), str(link))
        with mock.patch.object(ms, "release_congelate", return_value=({}, [])):
            ms.esegui(applica=True, env=self.env, log=False)
        self.assertTrue(link.exists())


class ComandoTests(_Ambiente):
    def test_errori_stampabili_con_la_codifica_di_windows(self):
        import io

        esito = {"cancellate": {}, "liberati_byte": 0, "ruotati": [], "errori": ["cartella in uso"]}
        out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        with mock.patch.object(ms, "cartella_ambiente", return_value=self.env), \
                mock.patch.object(ms, "release_congelate", return_value=({}, [])), \
                mock.patch.object(ms, "esegui", return_value=esito):
            call_command("manutenzione_server", "--solo", "release", "--applica", stdout=out)
        out.flush()
        self.assertIn("non rimosso: cartella in uso", out.buffer.getvalue().decode("cp1252"))


class PianoLogTests(_Ambiente):
    def test_per_avvio_oltre_30_giorni_tranne_ultimi_10(self):
        for i in range(15):
            f = self.env / "logs" / f"qcluster_{1000 + i}_20261001_1200{i:02d}.err.log"
            f.write_text("x", encoding="utf-8")
            _vecchio(f, VECCHIO + i)
        recente = self.env / "logs" / "qcluster_9999_20261201_120000.err.log"
        recente.write_text("x", encoding="utf-8")
        (self.env / "logs" / "recovery-kit.json").write_text("{}", encoding="utf-8")
        p = ms.piano(self.env, release=False)
        nomi = {Path(v.percorso).name for v in p.per_tipo("log")}
        self.assertEqual(len(nomi), 6)  # 16 file, restano i 10 più recenti
        self.assertNotIn(recente.name, nomi)
        self.assertNotIn("recovery-kit.json", nomi)

    def test_rotazione_e_copie_ruotate(self):
        grande = self.env / "logs" / "qcluster.log"
        grande.write_bytes(b"x" * 2048)
        for g in range(1, 17):
            f = self.env / "logs" / f"qcluster.log.2026-11-{g:02d}"
            f.write_text("x", encoding="utf-8")
            _vecchio(f, VECCHIO + g)
        with mock.patch.object(ms, "SOGLIA_RUOTA_MB", 0):
            p = ms.piano(self.env, release=False)
            self.assertEqual([Path(v.percorso).name for v in p.ruotare], ["qcluster.log"])
            self.assertEqual(len(p.per_tipo("log_ruotato")), 2)
            esito = ms.esegui(applica=True, env=self.env, release=False)
        self.assertEqual(grande.stat().st_size, 0)
        self.assertEqual(len(esito["ruotati"]), 1)
        self.assertEqual((self.env / "logs" / esito["ruotati"][0]).stat().st_size, 2048)


class CongelateTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.cfg = SimpleNamespace(env="prod", env_root=self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _set(self, set_id: str, commit: str):
        d = self.root / set_id
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({"app": {"commit": commit}, "status": "ok"}), encoding="utf-8")

    def test_superate_da_un_test_riuscito(self):
        from monitoring.models import RestoreDrill

        self._set("20261120_020000_host", "c_host_vecchio")
        self._set("20261125_020000_host", "c_host_usato")
        self._set("20261125_030000_full", "c_provato")
        self._set("20261201_030000_full", "c_nuovo")
        self._set("20261110_030000_full", "c_superato")
        RestoreDrill.objects.create(env="prod", status=RestoreDrill.Status.OK, full_set_id="20261125_030000_full",
                                    finished_at=timezone.now() - timedelta(days=2))
        with mock.patch("core.backup_engine.config.load_config", return_value=self.cfg):
            congelate, avvisi = ms.release_congelate()
        self.assertEqual(set(congelate), {"c_host_usato", "c_provato", "c_nuovo"})
        self.assertEqual(avvisi, [])

    def test_senza_test_riusciti_tutti_i_backup(self):
        self._set("20261110_030000_full", "c_a")
        self._set("20261201_030000_full", "c_b")
        with mock.patch("core.backup_engine.config.load_config", return_value=self.cfg):
            congelate, _ = ms.release_congelate()
        self.assertEqual(set(congelate), {"c_a", "c_b"})


class PaginaTests(_Ambiente):
    def test_pagina_e_pulsante(self):
        User = get_user_model()
        self.client.force_login(User.objects.create_superuser("ms-admin", "ms@example.invalid", "x"))
        with mock.patch.object(ms, "cartella_ambiente", return_value=self.env), \
                mock.patch.object(ms, "release_congelate", return_value=({"commit1": "backup prova"}, [])):
            r = self.client.get(reverse("monitoring_admin:manutenzione_server"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Release congelate per il ripristino")
        self.assertContains(r, "backup prova")
        with mock.patch("django_q.tasks.async_task") as accoda:
            r = self.client.post(reverse("monitoring_admin:manutenzione_server_pulisci"))
        self.assertEqual(r.status_code, 302)
        accoda.assert_called_once()
