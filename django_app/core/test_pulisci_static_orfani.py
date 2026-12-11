import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings


class PulisciStaticOrfaniTests(SimpleTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        files = {
            "staticfiles.json": json.dumps({"paths": {
                "core/css/theme.css": "core/css/theme.111111111111.css",
                "core/js/app.js": "core/js/app.222222222222.js",
                # Su Windows il manifest scrive cosi' immagini e font.
                "core/img/logo.png": "core\\img\\logo.333333333333.png",
            }, "version": "1.1"}),
            "core/img/logo.png": "nuovo",
            "core/img/logo.333333333333.png": "nuovo",
            "core/img/logo.dddddddddddd.png": "vecchio",  # orfano
            "core/css/theme.css": "nuovo",
            "core/css/theme.111111111111.css": "nuovo",
            "core/css/theme.aaaaaaaaaaaa.css": "vecchio",  # orfano
            "core/js/app.js": "nuovo",
            "core/js/app.222222222222.js": "nuovo",
            "core/js/app.bbbbbbbbbbbb.js": "vecchio",  # orfano
            "vendor/lib.cccccccccccc.js": "non gestito dal manifest",
            "core/css/extra.css": "senza hash",
        }
        for rel, txt in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(txt, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, *args):
        out = StringIO()
        with override_settings(STATIC_ROOT=str(self.root)):
            call_command("pulisci_static_orfani", *args, stdout=out)
        return out.getvalue()

    def test_elimina_solo_le_copie_con_hash_vecchio(self):
        out = self._run()
        self.assertIn("eliminati: 3 di 3", out)
        self.assertFalse((self.root / "core/img/logo.dddddddddddd.png").exists())
        self.assertFalse((self.root / "core/css/theme.aaaaaaaaaaaa.css").exists())
        self.assertFalse((self.root / "core/js/app.bbbbbbbbbbbb.js").exists())
        for rel in ("core/css/theme.css", "core/css/theme.111111111111.css",
                    "core/js/app.222222222222.js", "vendor/lib.cccccccccccc.js",
                    "core/css/extra.css", "staticfiles.json",
                    "core/img/logo.333333333333.png", "core/img/logo.png"):
            self.assertTrue((self.root / rel).exists(), rel)

    def test_dry_run_non_cancella(self):
        out = self._run("--dry-run")
        self.assertIn("core/css/theme.aaaaaaaaaaaa.css", out)
        self.assertTrue((self.root / "core/css/theme.aaaaaaaaaaaa.css").exists())

    def test_senza_manifest_si_ferma(self):
        (self.root / "staticfiles.json").unlink()
        with self.assertRaises(CommandError):
            self._run()
        self.assertTrue((self.root / "core/css/theme.aaaaaaaaaaaa.css").exists())
