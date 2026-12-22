"""Tema scuro: il CSS generato deve restare allineato al generatore e agganciato a base.html."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

REPO = Path(__file__).resolve().parents[2]
CSS = REPO / "django_app" / "core" / "static" / "core" / "css" / "dark-safety.css"
GEN = REPO / "tools" / "gen_dark_safety.py"
BASE = REPO / "django_app" / "core" / "templates" / "core" / "base.html"


class DarkSafetyCssTests(SimpleTestCase):
    def _load_generator(self):
        spec = importlib.util.spec_from_file_location("gen_dark_safety", GEN)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_css_allineato_al_generatore(self):
        mod = self._load_generator()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "dark-safety.css"
            mod.main(str(out))
            self.assertEqual(
                out.read_text(encoding="utf-8"),
                CSS.read_text(encoding="utf-8"),
                "dark-safety.css non coincide con tools/gen_dark_safety.py: rigenerarlo",
            )

    def test_tutte_le_pagine_hanno_il_tema_scuro_allineato(self):
        """Pagine e CSS nuovi o modificati: colori fissi senza il gemello scuro fanno fallire il test."""
        esito = subprocess.run(
            [sys.executable, str(REPO / "tools" / "gen_dark_block.py"), "--tutti", "--check"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(esito.returncode, 0, esito.stdout + esito.stderr)

    def _genera(self, testo):
        sys.path.insert(0, str(REPO / "tools"))
        try:
            import gen_dark_block as gen
        finally:
            sys.path.pop(0)
        percorso = str(REPO / "django_app" / "core" / "templates" / "core" / "pages" / "zz_prova.html").replace("\\", "/")
        tk = gen.prepara({percorso: testo})
        nuovo, _blocco = gen.genera(percorso, testo, tk)
        self.assertEqual(gen.genera(percorso, nuovo, tk)[0], nuovo, "rigenerare due volte deve dare lo stesso file")
        self.assertEqual(gen.problemi_a_mano(nuovo, tk.corpo), [])
        return nuovo

    def test_generatore_corregge_da_solo_le_regole_a_mano(self):
        css = self._genera(
            "{% block body_class %}zz-corpo{% endblock %}<style>\n"
            "body.theme-dark .zz-corpo .b{color:#fff}\n"
            "@media (prefers-color-scheme: dark) and (max-width:600px){.c{color:#eee}}\n"
            "@media (prefers-color-scheme: dark){.d,.zz-corpo .e{color:#eee}}\n</style>"
        )
        self.assertIn("body.theme-dark.zz-corpo .b{color:#fff}", css)
        self.assertNotIn("prefers-color-scheme", css)
        self.assertIn("@media (max-width:600px){\nbody.theme-dark .c{color:#eee}\n}", css)
        self.assertIn("body.theme-dark .d,body.theme-dark.zz-corpo .e{color:#eee}", css)

    def test_generatore_corregge_il_testo_illeggibile_solo_in_scuro(self):
        css = self._genera(
            "<style>\n.a{background:#fff;color:#123456}\nbody.theme-dark .a{color:#101010}\n"
            ".b{background:#ff6b00;color:#fff}\n</style>"
        )
        self.assertTrue(css.rstrip().endswith("body.theme-dark .a{color:var(--text)}\n</style>"), css)

    def test_base_html_carica_il_css(self):
        self.assertIn("core/css/dark-safety.css", BASE.read_text(encoding="utf-8"))

    def test_regole_solo_sotto_tema_scuro(self):
        for line in CSS.read_text(encoding="utf-8").splitlines():
            if line.startswith(("/*", " ")) or not line.strip():
                continue
            self.assertTrue(line.startswith("body.theme-dark"), line[:80])
