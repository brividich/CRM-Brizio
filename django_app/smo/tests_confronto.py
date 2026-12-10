"""Prova a confronto lettura SMO (n.45-47): solo chiamate finte e dati sintetici, nessuna scansione."""
import io
import os
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import override_settings
from django.utils import timezone

from . import confronto_lettura as cl
from .models import SmoCartacea
from .tests import SmoBase


def _proposta(**extra):
    p = {"articolo": "PN-PROVA-1", "esp": "B", "denominazione": "", "redattore": "", "motivazione": "QUOTA IN DERIVA",
         "attrezzatura_spuntata": False, "attrezzatura_utensili": "", "programma_spuntato": True,
         "programma": "MZ3-003-R0-1", "ciclo_spuntato": False, "ciclo_fasi": "", "descrizione": "CORREGGERE OFFSET T12",
         "note": "", "metodo_controllo": "CMM SUI PRIMI 3 PEZZI", "data_redattore": "", "data_esecutore": "",
         "timbro_esecutore": "", "data_cqu": "", "timbro_cqu": ""}
    p.update(extra)
    return p


@override_settings(SMO_CONFRONTO_AI_ATTIVO=True, ANTHROPIC_API_KEY="chiave-finta", SMO_AI_MODELLO_VISIONE="finto-vl",
                   OLLAMA_BASE_URL="http://127.0.0.1:9", SMO_ARCHIVIO_CARTACEO_ROOT="C:/archivio-finto")
class ConfrontoLetturaTest(SmoBase):
    def setUp(self):
        super().setUp()
        self.cartacee = []
        for i in range(3):
            smo = self._smo()
            self.cartacee.append(SmoCartacea.objects.create(
                percorso=f"PN-PROVA-1/SMO/MZ3-003-R0-1_{i}.pdf", pn="PN-PROVA-1", nome_file=f"MZ3-003-R0-1_{i}.pdf",
                scheda=smo, trascritta_il=timezone.now()))
        SmoCartacea.objects.create(percorso="PN-X/SMO/da-fare.pdf", pn="PN-X", nome_file="da-fare.pdf")  # non trascritta
        self.out = tempfile.mkdtemp(prefix="smo-confronto-")

    def _chiama(self, *args):
        buf = io.StringIO()
        call_command("confronto_lettura_smo", *args, stdout=buf)
        return buf.getvalue()

    def _finte(self):
        claude = mock.MagicMock()
        return [mock.patch("smo.confronto_lettura.archivio.percorso_file", return_value=Path("C:/archivio-finto/x.pdf")),
                mock.patch("smo.confronto_lettura._immagini_claude", return_value=[("image/jpeg", "AAAA")]),
                mock.patch("smo.confronto_lettura._client", return_value=claude),
                mock.patch("smo.confronto_lettura.chiedi_interno",
                           return_value=_proposta(programma="MZ3-003-R0-7", descrizione="")),
                mock.patch("smo.confronto_lettura.chiedi_claude", return_value=(_proposta(), 6000, 900))]

    def test_prova_a_secco_senza_chiamate_e_senza_aprire_file(self):
        with mock.patch("smo.confronto_lettura._client") as client, \
                mock.patch("smo.confronto_lettura.chiedi_interno") as interno, \
                mock.patch("smo.confronto_lettura._immagini_claude") as img, \
                mock.patch("smo.confronto_lettura.archivio.percorso_file") as file, \
                override_settings(SMO_CONFRONTO_AI_ATTIVO=False, ANTHROPIC_API_KEY=""):
            testo = self._chiama("--prova-a-secco")
        for m in (client, interno, img, file):
            m.assert_not_called()
        self.assertIn("Schede da confrontare: 3", testo)
        self.assertIn("Costo stimato Claude", testo)
        self.assertIn("spento", testo)
        self.assertIn("Prova a secco", testo)

    def test_spenta_di_default_non_parte(self):
        with override_settings(SMO_CONFRONTO_AI_ATTIVO=False), \
                mock.patch("smo.confronto_lettura.chiedi_claude") as claude:
            with self.assertRaisesMessage(CommandError, "SMO_CONFRONTO_AI_ATTIVO"):
                self._chiama("--si")
        claude.assert_not_called()

    def test_senza_chiave_non_parte(self):
        with override_settings(ANTHROPIC_API_KEY=""):
            with self.assertRaisesMessage(CommandError, "ANTHROPIC_API_KEY"):
                self._chiama("--si")

    def test_limite_rigido_di_venti_schede(self):
        with self.assertRaises(CommandError):
            self._chiama("--schede", "21", "--prova-a-secco")
        with self.assertRaises(CommandError):
            self._chiama("--ids", ",".join(str(i) for i in range(1, 22)), "--prova-a-secco")

    def test_senza_conferma_non_chiama_niente(self):
        finte = self._finte()
        for f in finte:
            f.start()
        self.addCleanup(mock.patch.stopall)
        with mock.patch("builtins.input", return_value="no"):
            testo = self._chiama()
        self.assertIn("Annullato", testo)
        self.assertFalse(cl.chiedi_claude.called)

    def test_confronto_campo_per_campo_in_excel(self):
        from openpyxl import load_workbook

        for f in self._finte():
            f.start()
        self.addCleanup(mock.patch.stopall)
        out = os.path.join(self.out, "prova.xlsx")
        testo = self._chiama("--si", "--out", out)
        self.assertEqual(cl.chiedi_claude.call_count, 3)
        self.assertEqual(cl.chiedi_interno.call_count, 3)
        wb = load_workbook(out)
        self.assertEqual(wb.sheetnames, ["Riepilogo", "Per campo", "Campi", "Errori"])
        riepilogo = {r[0]: r for r in wb["Riepilogo"].iter_rows(min_row=4, max_row=5, values_only=True)}
        n = len(cl.CAMPI) * 3
        claude = next(v for k, v in riepilogo.items() if k.startswith("Claude"))
        interno = next(v for k, v in riepilogo.items() if k.startswith("Interno"))
        self.assertEqual((claude[1], claude[2], claude[3]), (n, n, 100.0))
        # Interno: programma diverso e descrizione mancante in ognuna delle 3 schede.
        self.assertEqual((interno[1], interno[2]), (n, n - 6))
        self.assertEqual(wb["Campi"].max_row, n + 1)
        self.assertIn("Risultato in", testo)
        self.assertIn("Token Claude 18000 in / 2700 out", testo)

    def test_una_scheda_non_riuscita_non_ferma_la_prova(self):
        for f in self._finte():
            f.start()
        self.addCleanup(mock.patch.stopall)
        cl.chiedi_claude.side_effect = [RuntimeError("errore finto"), (_proposta(), 1, 1), (_proposta(), 1, 1)]
        esito = cl.esegui(cl.schede(3))
        self.assertEqual([(e["modello"], e["errore"]) for e in esito.errori], [("claude", "RuntimeError: errore finto")])
        r = {x["modello"]: x for x in esito.riepilogo()}
        self.assertEqual(r["claude"]["campi"], len(cl.CAMPI) * 2)

    def test_csv(self):
        for f in self._finte():
            f.start()
        self.addCleanup(mock.patch.stopall)
        out = os.path.join(self.out, "prova.csv")
        self._chiama("--si", "--solo", "claude", "--out", out)
        with open(out, encoding="utf-8-sig") as fh:
            righe = fh.read().splitlines()
        self.assertTrue(righe[0].startswith("Scheda;SMO;P/N;File;Campo;Trascrizione umana;claude: letto"))
        self.assertEqual(len(righe), len(cl.CAMPI) * 3 + 1)
        cl.chiedi_interno.assert_not_called()

    def test_regole_di_confronto(self):
        self.assertEqual(cl.confronta("t", "Ø22 ± 0,05", "⌀22 +/- 0,05."), (True, 1.0))
        self.assertEqual(cl.confronta("t", "", ""), (True, 1.0))
        self.assertEqual(cl.confronta("t", "", "QUALCOSA")[0], False)
        self.assertEqual(cl.confronta("b", False, None), (True, 1.0))
        self.assertTrue(cl.confronta("l", "CORREGGERE OFFSET UTENSILE T12 SUL PEZZO", "CORREGGERE OFFSET UTENSILE T12 SUL PEZZ")[0])
        self.assertFalse(cl.confronta("t", "MZ3-003-R0-1", "MZ3-003-R0-7")[0])

    def test_costo_stimato(self):
        self.assertAlmostEqual(cl.costo_stimato(20), 20 * (6600 * 2 + 1500 * 10) / 1e6)
        self.assertLess(cl.costo_stimato(20), 1.0)

    def test_chiamata_a_claude_formato_messaggio(self):
        from types import SimpleNamespace

        client = mock.MagicMock()
        client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text", text='```json\n{"programma": "MZ3-003-R0-1"}\n```')],
            usage=SimpleNamespace(input_tokens=5000, output_tokens=800))
        grezza, t_in, t_out = cl.chiedi_claude(client, [("image/jpeg", "AAAA")])
        self.assertEqual((grezza, t_in, t_out), ({"programma": "MZ3-003-R0-1"}, 5000, 800))
        kw = client.messages.create.call_args.kwargs
        self.assertEqual(kw["model"], "claude-sonnet-5-5")
        self.assertNotIn("temperature", kw)          # Sonnet 5.5 rifiuta temperature diverse dal default
        blocchi = kw["messages"][0]["content"]
        self.assertEqual(blocchi[0], {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AAAA"}})
        self.assertEqual(blocchi[1]["type"], "text")
