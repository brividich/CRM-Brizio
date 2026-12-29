"""Controlli della pagina di inserimento contro righe doppie e misure sulla riga sbagliata.

Le funzioni pure stanno in ``apertura_segnalazione.jsx`` fra due segnaposto: qui si eseguono con Node."""
import json
import shutil
import subprocess
from pathlib import Path

from django.test import SimpleTestCase

JS = Path(__file__).resolve().parent / "static/anomalie/js"
PROVA = r"""
const numero = (v) => { const t = String(v == null ? '' : v).trim().replace(',', '.'); return t && Number.isFinite(Number(t)) ? Number(t) : null; };
const frasiDett = (d) => ((d && d.misure) || []).map(m => m.ril);
%s
const T = ['LCN00013', 'LCN00014'];
const mis = (dove, o = {}) => ({ car: 'lunghezza', nom: '3', ril: '3.6', dove, ...o });
const rep = (dove, sel, o) => ({ key: dove, testo: '', files: [], tutti: false, sel, dett: { tipo: 'misura', misure: [mis(dove, o)] } });
const man = (testo, o = {}) => ({ key: testo, testo, files: [], tutti: true, sel: [], dett: { tipo: '', misure: [] }, ...o });
const r17 = rep('car. 017,00 · SEZIONE A-A', ['LCN00013']);
const doppie = (...a) => righeDoppie(a, T).map(d => d.i);
console.log(JSON.stringify({
  ballone: doppie(man('BALLONE 17 QUOTA SPESSORE 3-3.5 MAGGIORATA FINO A 0,25'), r17),
  altro_ballone: doppie(man('BALLONE 42 QUOTA SPESSORE 3-3,5'), r17),
  altro_seriale: doppie(man('BALLONE 17', { tutti: false, sel: ['LCN00014'] }), r17),
  corrosione: doppie(man('PRINCIPI DI CORROSIONE SU ALCUNE PARTI'), r17),
  diametro: doppie(man('Ø31,4 MINORATO'), rep('car. Dia_1 · MOZZO', ['LCN00013'], { car: 'diametro', nom: '31.4' })),
  altra_grandezza: doppie(man('QUOTA 2±0,05 MAGGIORATA'), rep('car. Raggio_6', ['LCN00013'], { car: 'raggio', nom: '2' })),
  geometria: doppie(man('◎Ø 39 H7'), rep('car. Conc1', ['LCN00014'], { car: 'concentricita', nom: '' })),
  report_con_nota: doppie({ ...r17, testo: 'BALLONE 17 nota' }, r17),
  balloni: [balloniNelTesto('BALLONI 57 E 61 RIFERITA'), balloniNelTesto('BALLONI 25, 47, 77 QUOTA 2'), balloniNelTesto('BALLONE 8,02 RISULTA 5,44'), balloniNelTesto('Ball. 031,01 OT')].map(l => l.map(b => [b.n, b.sub])),
  senza_valore: serialiSenzaValore(man('ØB MAGGIORATO FINO A 0,035'), T),
  valore_parziale: serialiSenzaValore(man('ØB MAGGIORATO FINO A 0,035\nLCN00013: 0,035\nLCN00014: '), T),
  valori: serialiSenzaValore(man('ØB MAGGIORATO\nLCN00013: 0,035\nLCN00014: 0,02'), T),
  visivo: serialiSenzaValore(man('Graffi sul piano F, 3 zone'), T),
  piena: [anomaliaPiena(r17), anomaliaPiena(man(''))],
  seriali: [serialeEquivalente('SN5025', ['LCN05024', 'LCN05025']), serialeEquivalente('RJA13', T), serialeEquivalente('SN13', ['LCN13', 'AW13'])],
}));
"""


class ControlliInserimentoTests(SimpleTestCase):
    def test_funzioni_pure(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js non disponibile")
        sorgente = (JS / "src/apertura_segnalazione.jsx").read_text(encoding="utf-8")
        puro = sorgente.split("controlli inserimento: inizio", 1)[1].split("*/", 1)[1].split(
            "/* == controlli inserimento: fine", 1)[0]
        esito = subprocess.run([node, "-"], input=PROVA.replace("%s", puro, 1), capture_output=True,
                               text=True, encoding="utf-8", timeout=60)
        self.assertEqual(esito.returncode, 0, esito.stderr)
        self.assertEqual(json.loads(esito.stdout), {
            "ballone": [0], "altro_ballone": [], "altro_seriale": [], "corrosione": [],
            "diametro": [0], "altra_grandezza": [], "geometria": [0], "report_con_nota": [],
            "balloni": [[[57, 0], [61, 0]], [[25, 0], [47, 0], [77, 0]], [[8, 2]], [[31, 1]]],
            "senza_valore": ["LCN00013", "LCN00014"], "valore_parziale": ["LCN00014"], "valori": [], "visivo": [],
            "piena": [True, False], "seriali": ["LCN05025", "", ""],
        })

    def test_bundle_allineato(self):
        """«+ Nuova anomalia» non riusa più la misura del report, nel sorgente e nel bundle servito."""
        for nome in ("src/apertura_segnalazione.jsx", "apertura_segnalazione.bundle.js"):
            testo = (JS / nome).read_text(encoding="utf-8")
            self.assertIn("if (last && !anomaliaPiena(last)) return", testo, nome)
            self.assertIn("righeDoppie(", testo, nome)
