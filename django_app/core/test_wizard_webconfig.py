"""Setup Wizard: web.config si completa con le cartelle riservate, senza toccare il resto.

Il file si legge senza importarlo (tkinter).
"""
from __future__ import annotations

import ast
import re
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from django.test import SimpleTestCase

DEPLOYMENT = Path(__file__).resolve().parents[2] / "deployment"
WIZARD = DEPLOYMENT / "setup_wizard.py"
MODELLO = DEPLOYMENT / "config" / "web.config.httpplatform.template"
BLOCCO = (
    '  <location path="{}"><system.webServer><security><requestFiltering><denyUrlSequences><add sequence="." />'
    "</denyUrlSequences></requestFiltering></security></system.webServer></location>\r\n"
)
SERVER = (
    '<?xml version="1.0" encoding="UTF-8"?>\r\n<configuration>\r\n  <system.webServer>\r\n'
    '    <httpPlatform processesPerApplication="6" processPath="C:\\demo\\hub-web.exe" />\r\n  </system.webServer>\r\n'
    '  <location path="media"><system.webServer /></location>\r\n  <!-- scritto a mano: è così -->\r\n'
    + BLOCCO.format("media/Tickets")
    + "</configuration>"
)


def _funzioni():
    sorgente = WIZARD.read_text(encoding="utf-8")
    nomi = {"completa_webconfig", "aggiorna_webconfig", "aggiungi_avviso_webconfig"}
    spazio = {"Path": Path, "datetime": datetime, "re": re, "_AVVISO_REGOLA": "AvvisoAggiornamento",
              "_AVVISO_CARTELLA": "static/core/aggiornamento"}
    for nodo in ast.parse(sorgente).body:
        if isinstance(nodo, ast.FunctionDef) and nodo.name in nomi:
            exec(ast.get_source_segment(sorgente, nodo), spazio)
    return spazio["completa_webconfig"], spazio["aggiorna_webconfig"]


class WizardWebConfigTests(SimpleTestCase):
    def setUp(self):
        self.completa, self.aggiorna = _funzioni()
        self.modello = MODELLO.read_text(encoding="utf-8")
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.ep = Path(cartella.name)
        config = self.ep / "current" / "deployment" / "config"
        config.mkdir(parents=True)
        (config / MODELLO.name).write_text(self.modello, encoding="utf-8")
        self.file = self.ep / "web.config"
        self.righe = []

    def _aggiorna(self):
        return self.aggiorna(self.ep, self.ep / "current", lambda testo, livello=None: self.righe.append((livello, testo)))

    def test_aggiunge_solo_i_blocchi_mancanti(self):
        nuovo, aggiunte, aperte = self.completa(SERVER, self.modello)
        self.assertIn("media/assets_layouts", aggiunte)
        self.assertNotIn("media/tickets", [a.lower() for a in aggiunte])
        self.assertEqual(aperte, [])
        for cartella in aggiunte:
            nuovo = nuovo.replace(BLOCCO.format(cartella), "", 1)
        self.assertEqual(nuovo, SERVER)

    def test_nessuna_cartella_doppia_e_secondo_giro_senza_modifiche(self):
        nuovo, _, _ = self.completa(SERVER, self.modello)
        percorsi = [x.get("path").lower() for x in ET.fromstring(nuovo).iter("location")]
        self.assertEqual(len(percorsi), len(set(percorsi)))
        self.assertEqual(self.completa(nuovo, self.modello), (nuovo, [], []))

    def test_cartella_presente_senza_blocco_si_segnala_e_non_si_ripete(self):
        testo = SERVER.replace("</configuration>", '  <location path="media/assets_layouts" />\r\n</configuration>')
        nuovo, aggiunte, aperte = self.completa(testo, self.modello)
        self.assertEqual(aperte, ["media/assets_layouts"])
        self.assertEqual(nuovo.count('path="media/assets_layouts"'), 1)
        self.assertNotIn("media/assets_layouts", aggiunte)

    def test_file_salvato_con_copia_e_bom(self):
        originale = b"\xef\xbb\xbf" + SERVER.encode("utf-8")
        self.file.write_bytes(originale)
        self.assertTrue(self._aggiorna())
        copie = list(self.ep.glob("web.config.bak_*"))
        self.assertEqual([c.read_bytes() for c in copie], [originale])
        self.assertTrue(self.file.read_bytes().startswith(b"\xef\xbb\xbf<?xml"))
        self.assertIn(b"media/planimetrie_lettura", self.file.read_bytes())
        self.assertTrue(self._aggiorna())
        self.assertEqual(len(list(self.ep.glob("web.config.bak_*"))), 1)

    def test_file_rotto_o_assente_non_si_tocca(self):
        self.assertFalse(self._aggiorna())
        self.assertFalse(self.file.exists())
        self.file.write_bytes(b"<configuration><system.webServer>")
        self.assertFalse(self._aggiorna())
        self.assertEqual(self.file.read_bytes(), b"<configuration><system.webServer>")
        self.assertEqual(self.righe[-1][0], "err")

    def test_attivazione_lo_aggiorna_prima_del_riavvio(self):
        sorgente = WIZARD.read_text(encoding="utf-8")
        corpo = sorgente[sorgente.index("def _run_promote("):sorgente.index("def _run_hotfix_create(")]
        self.assertLess(corpo.index("_create_junction(cur, rel_dir)"), corpo.index("aggiorna_webconfig(ep, rel_dir"))
        self.assertLess(corpo.index("aggiorna_webconfig(ep, rel_dir"), corpo.index("Restart-WebAppPool"))
