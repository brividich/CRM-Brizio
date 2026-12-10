"""Regole grafiche comuni (docs/ai/04_FRONTEND_DIRECTION.md): CSS e JS caricati da ogni pagina del portale."""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

APP = Path(settings.BASE_DIR) if (Path(settings.BASE_DIR) / "core").is_dir() else Path(__file__).resolve().parent.parent


def _leggi(relativo: str) -> str:
    return (APP / relativo).read_text(encoding="utf-8")


class RegoleGraficheComuniTests(SimpleTestCase):
    def test_base_carica_css_e_js_delle_regole(self):
        base = _leggi("core/templates/core/base.html")
        self.assertIn("core/css/hub-regole.css", base)
        self.assertIn("core/js/hub-regole.js", base)

    def test_css_contiene_i_cinque_componenti(self):
        css = _leggi("core/static/core/css/hub-regole.css")
        for classe in (".hub-testata", ".hub-kpi-riga", ".hub-tabella-densa", "dialog.hub-finestra", ".hub-nota", ".hub-azioni-sotto"):
            self.assertIn(classe, css)
        # Finestre mai più grandi dello schermo.
        self.assertIn("max-width: calc(100vw - 24px)", css)
        self.assertIn("max-height: calc(100dvh - 32px)", css)
        # Stampa dal browser: intestazione ripetuta e righe intere.
        self.assertIn("thead { display: table-header-group; }", css)

    def test_riga_filtri_da_la_larghezza_alla_tendina_tom_select(self):
        # 10/12/2026: le tendine diventano Tom Select (select nascosto a 1 px); senza larghezza sul wrapper
        # «Tutti i reparti» restava schiacciato sotto la freccia.
        css = _leggi("core/static/core/css/hub-regole.css")
        self.assertIn(".hub-filtri {", css)
        self.assertIn(".hub-filtri .ts-wrapper { min-width: 12rem;", css)

    def test_nessuna_pagina_usa_classi_kpi_inesistenti(self):
        # hub-kpi__n / hub-kpi__l sono le classi vere: con altri nomi il riquadro esce senza stile.
        trovate = []
        for f in APP.glob("*/templates/**/*.html"):
            testo = f.read_text(encoding="utf-8", errors="ignore")
            if "hub-kpi__valore" in testo or "hub-kpi__etichetta" in testo:
                trovate.append(str(f.relative_to(APP)))
        self.assertEqual(trovate, [])

    def test_js_espone_api_e_tiene_dentro_i_dropdown(self):
        js = _leggi("core/static/core/js/hub-regole.js")
        self.assertIn("window.HubRegole", js)
        self.assertIn("tieniDentro", js)
        self.assertIn('"toggle"', js)

    def test_soc_applica_le_regole_a_tutte_le_pagine(self):
        base_soc = _leggi("security/templates/security/_base_soc.html")
        self.assertIn("security/soc-regole.css", base_soc)
        # Caricato dopo gli stili del SOC, così le altezze compatte vincono.
        self.assertGreater(base_soc.index("soc-regole.css"), base_soc.index("soc-cyber.css"))
