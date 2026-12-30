"""Avviso di aggiornamento: popup sulle pagine aperte, pagina di cortesia, regola di IIS.

Il wizard si legge senza importarlo (tkinter).
"""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from django.test import SimpleTestCase

RADICE = Path(__file__).resolve().parents[2]
WIZARD = RADICE / "deployment" / "setup_wizard.py"
MODELLO = RADICE / "deployment" / "config" / "web.config.httpplatform.template"
STATICI = RADICE / "django_app" / "core" / "static" / "core"
NOMI = {"_AVVISO_REGOLA", "_AVVISO_CARTELLA", "_NOVITA_ESCLUSE", "aggiungi_avviso_webconfig", "completa_webconfig",
        "aggiorna_webconfig", "novita_della_release", "attendi_portale", "AvvisoAggiornamento"}
SERVER = (
    '<?xml version="1.0" encoding="UTF-8"?>\r\n<configuration>\r\n  <system.webServer>\r\n'
    '    <!-- <rewrite><rules></rules></rewrite> esempio -->\r\n'
    '    <rewrite><rules><rule name="IpClientReale" stopProcessing="false"><match url=".*" />'
    '<action type="None" /></rule></rules></rewrite>\r\n  </system.webServer>\r\n'
    '  <location path="static"><system.webServer /></location>\r\n</configuration>'
)


def _wizard() -> dict:
    sorgente = WIZARD.read_text(encoding="utf-8")
    spazio = {"json": json, "os": os, "re": re, "shutil": shutil, "time": time, "datetime": datetime, "Path": Path}
    for n in ast.parse(sorgente).body:
        nome = getattr(n, "name", "") or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", ""))
        if nome in NOMI:
            exec(ast.get_source_segment(sorgente, n), spazio)
    return spazio


class _ConCartella(SimpleTestCase):
    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.ep = Path(cartella.name)
        self.w = _wizard()
        self.righe = []

    def scrivi(self, testo, livello=None):
        self.righe.append((livello, testo))


class RegolaWebConfigTests(_ConCartella):
    def setUp(self):
        super().setUp()
        self.modello = MODELLO.read_text(encoding="utf-8")

    def test_aggiunge_regola_e_cartella_senza_cache_una_volta_sola(self):
        aggiungi = self.w["aggiungi_avviso_webconfig"]
        nuovo, aggiunta, motivo = aggiungi(SERVER, self.modello, r"C:\Demo\prod")
        self.assertEqual((aggiunta, motivo), (True, ""))
        radice = ET.fromstring(nuovo)
        regole = radice.findall("./system.webServer/rewrite/rules/rule")
        self.assertEqual([r.get("name") for r in regole], ["IpClientReale", "AvvisoAggiornamento"])
        file = [a for a in regole[1].iter("add") if a.get("matchType") == "IsFile"]
        self.assertEqual(file[0].get("input"), r"C:\Demo\prod\static\core\aggiornamento\in_corso.html")
        self.assertNotIn("%%", nuovo)
        self.assertNotIn("\n", nuovo.replace("\r\n", ""))
        cache = [x for x in radice.iter("location") if x.get("path") == "static/core/aggiornamento"]
        self.assertEqual(cache[0].find(".//clientCache").get("cacheControlMode"), "DisableCache")
        self.assertEqual(aggiungi(nuovo, self.modello, r"C:\Demo\prod"), (nuovo, False, ""))

    def test_il_modello_ha_gia_tutto(self):
        self.assertEqual(self.w["aggiungi_avviso_webconfig"](self.modello, self.modello, "x")[1:], (False, ""))

    def test_senza_sezione_rewrite_non_si_tocca(self):
        senza = re.sub(r"    <rewrite>.*?</rewrite>\r\n", "", SERVER)
        nuovo, aggiunta, motivo = self.w["aggiungi_avviso_webconfig"](senza, self.modello, "x")
        self.assertEqual((nuovo, aggiunta), (senza, False))
        self.assertIn("rewrite", motivo)

    def test_aggiorna_webconfig_la_mette_con_una_copia(self):
        (self.ep / "web.config").write_bytes(SERVER.encode())
        config = self.ep / "current" / "deployment" / "config"
        config.mkdir(parents=True)
        shutil.copy(MODELLO, config)
        self.assertTrue(self.w["aggiorna_webconfig"](self.ep, self.ep / "current", self.scrivi))
        self.assertIn(b"AvvisoAggiornamento", (self.ep / "web.config").read_bytes())
        self.assertEqual([c.read_bytes() for c in self.ep.glob("web.config.bak_*")], [SERVER.encode()])


class NovitaTests(_ConCartella):
    def test_solo_titoli_nuovi_senza_data_e_senza_sicurezza(self):
        vecchio = "## [Unreleased]\n### Asset: già in uso (01/12/2026)\n"
        nuovo = ("### Release: versione 9.9.9\n### Anomalie: cerca per controllore (29/12/2026)\n"
                 "### Security Center: regole (29/12/2026)\n### Planimetrie: file apribili senza login (29/12/2026)\n"
                 "### Asset: già in uso (01/12/2026)\n#### Dettaglio\n")
        self.assertEqual(self.w["novita_della_release"](vecchio, nuovo), ["Anomalie: cerca per controllore"])

    def test_senza_changelog_attivo_nessun_elenco(self):
        self.assertEqual(self.w["novita_della_release"]("", "### Asset: x\n"), [])


class AvvisoTests(_ConCartella):
    def setUp(self):
        super().setUp()
        self.cartella = self.ep / "static" / "core" / "aggiornamento"
        shutil.copytree(STATICI / "aggiornamento", self.cartella)
        self.avviso = self.w["AvvisoAggiornamento"](self.ep, self.scrivi)

    def _stato(self):
        return json.loads((self.cartella / "stato.json").read_text(encoding="utf-8"))

    def _pagina(self):
        return (self.cartella / "in_corso.html").exists()

    def test_giro_completo(self):
        self.avviso.prepara("1.43.0", [f"Novità {n}" for n in range(8)])
        self.assertEqual((self._stato()["stato"], self._pagina()), ("preparazione", False))
        self.assertEqual((len(self._stato()["novita"]), self._stato()["altre"]), (6, 2))
        self.avviso.riavvio()
        self.assertEqual((self._stato()["stato"], self._stato()["versione"], self._pagina()), ("riavvio", "1.43.0", True))
        self.avviso.finito()
        self.assertEqual((self._stato()["stato"], self._pagina()), ("finito", False))
        self.avviso.chiudi()
        self.assertEqual(self._stato()["stato"], "finito")

    def test_errore_a_meta_ritira_tutto(self):
        self.avviso.prepara("1.43.0", [])
        self.avviso.riavvio()
        self.avviso.chiudi()
        self.assertEqual((self._stato()["stato"], self._pagina()), ("nessuno", False))

    def test_un_problema_non_ferma_il_deploy(self):
        shutil.rmtree(self.cartella)
        self.cartella.write_text("non è una cartella", encoding="utf-8")
        for passo in (lambda: self.avviso.prepara("1", []), self.avviso.riavvio, self.avviso.finito):
            passo()
        self.assertEqual({livello for livello, _ in self.righe}, {"warn"})


class AttendiPortaleTests(_ConCartella):
    def test_aspetta_finche_non_smette_di_dare_errore(self):
        chiamate = []

        class Finto(BaseHTTPRequestHandler):
            def do_GET(self):
                chiamate.append(self.headers["Host"])
                self.send_response(503 if len(chiamate) == 1 else 403)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Finto)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.assertTrue(self.w["attendi_portale"]("http", server.server_port, "hub.demo", secondi=20, insieme=2))
        self.assertEqual(set(chiamate), {"hub.demo"})
        self.assertGreaterEqual(len(chiamate), 3)

    def test_https_dice_il_nome_del_sito(self):
        import ssl
        from datetime import timedelta, timezone

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        chiave = ec.generate_private_key(ec.SECP256R1())
        nome = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "hub.demo")])
        ora = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chiave.public_key())
                .serial_number(1).not_valid_before(ora - timedelta(days=1)).not_valid_after(ora + timedelta(days=1))
                .sign(chiave, hashes.SHA256()))
        pem = self.ep / "demo.pem"
        pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + chiave.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

        class Finto(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(403)
                self.end_headers()

            def log_message(self, *args):
                pass

        class Server(HTTPServer):
            def handle_error(self, *args):
                pass

        contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contesto.load_cert_chain(pem)
        # Come IIS: senza il nome giusto la connessione si chiude.
        contesto.sni_callback = lambda s, n, c: None if n == "hub.demo" else ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
        server = Server(("127.0.0.1", 0), Finto)
        server.socket = contesto.wrap_socket(server.socket, server_side=True)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        attendi = self.w["attendi_portale"]
        self.assertTrue(attendi("https", server.server_port, "hub.demo", secondi=10, insieme=2))
        self.assertFalse(attendi("https", server.server_port, "", secondi=2, insieme=1))

    def test_portale_fermo(self):
        self.assertFalse(self.w["attendi_portale"]("http", 1, "", secondi=1, insieme=1))


class OrdineNelDeployTests(SimpleTestCase):
    def test_promozione_e_hotfix(self):
        s = WIZARD.read_text(encoding="utf-8")
        promo = s[s.index("def _run_promote("):s.index("def _run_hotfix_create(")]
        passi = ["_verify_collectstatic_output(", "avviso.prepara(", "_run_selective_migrate(", "avviso.riavvio()",
                 "_create_junction(cur, rel_dir)", "Restart-WebAppPool", "_attendi_sito_iis(", "avviso.finito()"]
        self.assertEqual(sorted(passi, key=promo.index), passi)
        hotfix = s[s.index("def _run_hotfix_apply("):s.index("def _hotfix_preflight(")]
        passi = ["avviso.riavvio()", "Restart-WebAppPool", "_attendi_sito_iis(", "avviso.finito()"]
        self.assertEqual(sorted(passi, key=hotfix.index), passi)
        dispatch = s[s.index("def _dispatch(self):"):s.index("def _run_create(self):")]
        self.assertIn("self._avviso.chiudi()", dispatch)


class StaticiTests(SimpleTestCase):
    def test_pagina_autonoma_e_stato_vuoto(self):
        pagina = (STATICI / "aggiornamento" / "pagina.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'(?:src|href)="', pagina), [])
        self.assertEqual(json.loads((STATICI / "aggiornamento" / "stato.json").read_text(encoding="utf-8")), {"stato": "nessuno"})

    def test_percorso_senza_hash_nella_base(self):
        base = (RADICE / "django_app/core/templates/core/base.html").read_text(encoding="utf-8")
        self.assertIn('data-base="{% get_static_prefix %}core/aggiornamento/"', base)
