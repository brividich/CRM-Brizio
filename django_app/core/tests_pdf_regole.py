"""Regole comuni dei PDF (core.pdf): A4 verticale quando possibile, intestazione
ripetuta a ogni pagina, righe e tabelle che non si spezzano male."""
import io

import fitz  # PyMuPDF
from django.test import TestCase
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from core.pdf import (
    PDF_COLONNE_VERTICALE_MAX,
    PdfTheme,
    build_styles,
    data_table,
    larghezze_colonne,
    make_document,
    prepara_storia,
    section_heading,
    serve_orizzontale,
)
from core.table_pdf import render_table_pdf


def _pagine(pdf_bytes):
    return list(fitz.open(stream=pdf_bytes, filetype="pdf"))


def _verticale(pagina) -> bool:
    return pagina.rect.height > pagina.rect.width


class OrientamentoTests(TestCase):
    def test_poche_colonne_restano_in_verticale(self):
        pdf = render_table_pdf(title="Verbale di consegna", headers=["Voce", "Valore"],
                               rows=[["Dispositivo", "PC-DEMO-01"], ["Consegnato a", "Mario Demo"]])
        self.assertTrue(_verticale(_pagine(pdf)[0]))

    def test_molte_colonne_larghe_vanno_in_orizzontale(self):
        intestazioni = [f"Colonna numero {i}" for i in range(12)]
        righe = [["testo abbastanza lungo da riempire la cella"] * 12 for _ in range(5)]
        pdf = render_table_pdf(title="Elenco largo", headers=intestazioni, rows=righe)
        self.assertFalse(_verticale(_pagine(pdf)[0]))

    def test_colonne_corte_stanno_in_verticale_anche_se_sono_tante(self):
        intestazioni = ["N.", "Data", "Tag", "Sì/No", "Q.tà", "Rep.", "Cod.", "Anno", "Esito"]
        righe = [[str(i), "01/12/2026", "A-01", "sì", "3", "OFF", "X1", "2026", "ok"] for i in range(20)]
        self.assertGreater(len(intestazioni), PDF_COLONNE_VERTICALE_MAX)
        self.assertFalse(serve_orizzontale(intestazioni, righe))

    def test_senza_righe_vale_la_soglia_delle_colonne(self):
        self.assertFalse(serve_orizzontale(PDF_COLONNE_VERTICALE_MAX))
        self.assertTrue(serve_orizzontale(PDF_COLONNE_VERTICALE_MAX + 1))
        self.assertFalse(serve_orizzontale(0))

    def test_formato_forzato_dal_chiamante(self):
        pdf = render_table_pdf(title="Forzato", headers=["A", "B"], rows=[["1", "2"]], landscape=True)
        self.assertFalse(_verticale(_pagine(pdf)[0]))

    def test_make_document_verticale_di_default_e_auto(self):
        self.assertGreater(make_document(io.BytesIO(), title="x").pagesize[1], make_document(io.BytesIO(), title="x").pagesize[0])
        largo = make_document(io.BytesIO(), title="x", landscape="auto", colonne=PDF_COLONNE_VERTICALE_MAX + 3)
        self.assertGreater(largo.pagesize[0], largo.pagesize[1])
        stretto = make_document(io.BytesIO(), title="x", landscape="auto", colonne=4)
        self.assertGreater(stretto.pagesize[1], stretto.pagesize[0])

    def test_larghezze_in_proporzione_al_contenuto(self):
        larghezze = larghezze_colonne(["N.", "Descrizione"], [["1", "una descrizione molto più lunga del numero"]], 400)
        self.assertAlmostEqual(sum(larghezze), 400, places=3)
        self.assertGreater(larghezze[1], larghezze[0] * 2)


class ImpaginazioneTabelleTests(TestCase):
    def setUp(self):
        self.theme = PdfTheme.from_branding()
        self.styles = build_styles(self.theme)

    def _build(self, storia):
        buf = io.BytesIO()
        make_document(buf, title="Prova").build(storia)
        return _pagine(buf.getvalue())

    def test_intestazione_ripetuta_a_ogni_pagina(self):
        righe = [["Codice", "Descrizione"]] + [[f"R{i:03d}", "riga di prova"] for i in range(140)]
        pagine = self._build([data_table(righe, self.theme)])
        self.assertGreater(len(pagine), 1)
        for pagina in pagine:
            self.assertIn("Codice", pagina.get_text())

    def test_tabella_fatta_a_mano_riceve_l_intestazione_ripetuta(self):
        righe = [["Codice", "Descrizione"]] + [[f"R{i:03d}", "riga di prova"] for i in range(140)]
        tabella = Table(righe)  # senza repeatRows: come nei generatori scritti a mano
        tabella.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#002b5c"))]))
        pagine = self._build([tabella])
        self.assertGreater(len(pagine), 1)
        for pagina in pagine:
            self.assertIn("Codice", pagina.get_text())

    def test_tabella_senza_intestazione_colorata_non_cambia(self):
        tabella = Table([["Voce", "Valore"]] + [[f"v{i}", "x"] for i in range(5)])
        prepara_storia([tabella])
        self.assertEqual(tabella.repeatRows, 0)

    def test_riga_alta_non_si_spezza_tra_due_pagine(self):
        lungo = "Testo lungo della cella. " * 40
        righe = [["Codice", "Nota"]] + [
            [f"R{i:02d}", Paragraph(f"INIZIO{i:02d} {lungo} FINE{i:02d}", self.styles["cell"])] for i in range(14)
        ]
        pagine = self._build([data_table(righe, self.theme, col_widths=[30 * mm, 140 * mm])])
        self.assertGreater(len(pagine), 1)
        for i in range(14):
            con_inizio = [n for n, p in enumerate(pagine) if f"INIZIO{i:02d}" in p.get_text()]
            con_fine = [n for n, p in enumerate(pagine) if f"FINE{i:02d}" in p.get_text()]
            self.assertEqual(con_inizio, con_fine, f"la riga {i} è divisa tra due pagine")

    def test_tabella_corta_resta_intera_con_il_suo_titolo(self):
        storia = [Spacer(1, 215 * mm)]  # resta poco spazio in fondo alla prima pagina
        storia += section_heading("Sezione di prova", self.theme, self.styles)
        storia.append(data_table([["Codice", "Nota"]] + [[f"K{i}", "riga"] for i in range(8)], self.theme))
        pagine = self._build(storia)
        self.assertEqual(len(pagine), 2)
        self.assertNotIn("Sezione di prova", pagine[0].get_text())
        testo = pagine[1].get_text()
        self.assertIn("Sezione di prova", testo)
        for i in range(8):
            self.assertIn(f"K{i}", testo)

    def test_titolo_non_resta_solo_in_fondo_alla_pagina(self):
        storia = [Spacer(1, 225 * mm)]
        storia += section_heading("Titolo in fondo", self.theme, self.styles)
        storia.append(data_table([["Codice", "Nota"]] + [[f"L{i:03d}", "riga"] for i in range(60)], self.theme))
        pagine = self._build(storia)
        self.assertNotIn("Titolo in fondo", pagine[0].get_text())
        self.assertIn("Titolo in fondo", pagine[1].get_text())
        self.assertIn("L000", pagine[1].get_text())

    def test_la_storia_del_chiamante_non_viene_modificata(self):
        tabella = data_table([["A", "B"]] + [["1", "2"]] * 3, self.theme)
        storia = section_heading("T", self.theme, self.styles) + [tabella]
        copia = list(storia)
        prepara_storia(storia)
        self.assertEqual(storia, copia)
