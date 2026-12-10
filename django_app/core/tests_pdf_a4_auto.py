"""PDF in A4 verticale quando possibile (landscape="auto" deciso alla costruzione) + prova di stampa.

Dati sintetici. La «prova di stampa» genera i PDF dei report convertiti e controlla
formato della pagina, numero di pagine e che nessuna tabella esca dalla pagina.
"""
from __future__ import annotations

import re
from datetime import date
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import Paragraph

from core import pdf as core_pdf

VERTICALE = "verticale"
ORIZZONTALE = "orizzontale"


def _pagine(dati: bytes) -> list[str]:
    """Orientamento di ogni pagina, letto dai MediaBox del PDF."""
    uscita = []
    for box in re.findall(rb"/MediaBox\s*\[\s*([\d.\s-]+)\]", dati):
        _x0, _y0, x1, y1 = (float(v) for v in box.split())
        uscita.append(ORIZZONTALE if x1 > y1 else VERTICALE)
    return uscita


class _Registra:
    """Tiene i documenti costruiti per leggere ``hub_problemi`` dopo la stampa."""

    def __init__(self):
        self.documenti = []
        self._originale = core_pdf.HubDocTemplate.build

    def __enter__(self):
        registra = self

        def build(doc, *a, **k):
            registra.documenti.append(doc)
            return registra._originale(doc, *a, **k)

        self._patch = mock.patch.object(core_pdf.HubDocTemplate, "build", build)
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()

    def problemi(self):
        return [p for d in self.documenti for p in getattr(d, "hub_problemi", [])]


class AutoAllaCostruzioneTests(TestCase):
    def _costruisci(self, storia_da_doc):
        theme = core_pdf.PdfTheme.from_branding()
        buf = BytesIO()
        doc = core_pdf.make_document(buf, title="Prova", landscape="auto")
        storia = storia_da_doc(doc, theme, core_pdf.build_styles(theme))
        doc.build(storia)
        return doc, buf.getvalue()

    def test_tabella_stretta_resta_verticale_e_tiene_la_larghezza(self):
        def storia(doc, theme, st):
            righe = [["Data", "Asset", "Esito"]] + [["01/12/2026", f"Asset sintetico {i}", "ok"] for i in range(40)]
            return [core_pdf.data_table(righe, theme, col_widths=[doc.width / 3] * 3)]

        doc, dati = self._costruisci(storia)
        self.assertEqual(set(_pagine(dati)), {VERTICALE})
        self.assertEqual(doc.hub_problemi, [])

    def test_tabella_larga_passa_orizzontale_e_si_allarga(self):
        colonne = ["Codice", "Rilevato", "Incidente", "Categoria", "Gravità", "Stato", "NIS2", "Dati personali", "Notifiche", "Ritardo", "Note"]

        def storia(doc, theme, st):
            self.larghezza_iniziale = doc.width
            righe = [[Paragraph(c, st["table_header"]) for c in colonne]]
            righe += [[Paragraph(f"valore sintetico lungo {i}-{j} con qualche parola in più", st["cell"]) for j in range(len(colonne))]
                      for i in range(30)]
            self.tabella = core_pdf.data_table(righe, theme, col_widths=[doc.width / len(colonne)] * len(colonne))
            return [self.tabella]

        doc, dati = self._costruisci(storia)
        self.assertEqual(set(_pagine(dati)), {ORIZZONTALE})
        self.assertAlmostEqual(sum(self.tabella._colWidths), doc.width, delta=1)
        self.assertGreater(doc.width, self.larghezza_iniziale)

    def test_larghezze_fisse_da_orizzontale_si_stringono_in_verticale(self):
        def storia(doc, theme, st):
            righe = [["Inizio", "Fine", "Asset", "Evento"]] + [["01/12 08:00", "01/12 09:00", Paragraph("Pompa", st["cell"]),
                                                                 Paragraph("Caduta sintetica", st["cell"])] for _ in range(5)]
            self.tabella = core_pdf.data_table(righe, theme, col_widths=[70, 70, 250, 380])
            return [self.tabella]

        doc, dati = self._costruisci(storia)
        self.assertEqual(set(_pagine(dati)), {VERTICALE})
        self.assertLessEqual(sum(self.tabella._colWidths), doc.width + 1)
        self.assertEqual(doc.hub_problemi, [])

    def test_forzato_resta_forzato(self):
        buf = BytesIO()
        doc = core_pdf.make_document(buf, title="Modulo", landscape=True)
        self.assertFalse(doc.hub_auto)
        self.assertEqual(doc.pagesize, landscape(A4))


class ProvaDiStampaTests(TestCase):
    """I report convertiti da «A4 orizzontale forzato» a ``landscape="auto"``."""

    def test_report_conformita(self):
        from report_conformita.exports import PdfSection, render_pdf

        stretta = PdfSection(title="Formazione", clausole="7.2", kpis=[], columns=["Persona", "Corso", "Scadenza"],
                             rows=[[f"Persona sintetica {i}", "Corso sintetico", "31/12/2026"] for i in range(60)])
        with _Registra() as r:
            pagine = _pagine(render_pdf(title="Prova", subtitle="sintetico", sections=[stretta]))
        self.assertEqual(set(pagine), {VERTICALE})
        self.assertGreater(len(pagine), 1)
        self.assertEqual(r.problemi(), [])

        colonne = [f"Colonna {i}" for i in range(12)]
        larga = PdfSection(title="Molte colonne", clausole="", kpis=[], columns=colonne,
                           rows=[[f"testo sintetico abbastanza lungo {i}-{j}" for j in range(12)] for i in range(20)])
        with _Registra() as r:
            pagine = _pagine(render_pdf(title="Prova", subtitle="sintetico", sections=[larga]))
        self.assertEqual(set(pagine), {ORIZZONTALE})
        self.assertEqual(r.problemi(), [])

    def test_registro_soc_e_registro_accessi(self):
        from security.services.soc_pdf import _Doc

        d = _Doc("Registro accessi · Consulta", "sintetico", landscape="auto")
        d.table(["Quando", "Evento", "Esito", "Account", "Sistema", "IP", "Fonte", "Durata"],
                [["01/12/2026 08:00", "Accesso sintetico", "ok", "utente.prova", "SRV-PROVA", "192.0.2.10", "WEC", "5 min"]] * 80,
                widths=[1.6, 3.6, 1, 1.6, 1.4, 1.3, 1.6, 1.3])
        with _Registra() as r:
            pagine = _pagine(d.build())
        self.assertTrue(pagine)
        self.assertEqual(r.problemi(), [])

    def test_dossier_part145(self):
        from assets.services.part145_dossier import esporta_pdf

        sezione = SimpleNamespace(titolo="Attrezzature", nota="", vuoto="—", intestazioni=["Asset", "Nome", "Reparto", "Scadenza"],
                                  righe=[[f"AT-{i}", "Calibro sintetico", "Officina", "31/12/2026"] for i in range(30)])
        dati = {"riepilogo": [("Asset", 30), ("Scaduti", 0), ("In scadenza", 2)], "sezioni": [sezione],
                "con_personale": False, "oggi": date(2026, 12, 10), "titolo_export": "Dossier PART 145 (prova)", "nome_file": "prova"}
        with _Registra() as r:
            contenuto, _nome = esporta_pdf(dati)
        self.assertEqual(set(_pagine(contenuto)), {VERTICALE})
        self.assertEqual(r.problemi(), [])

    def test_report_manutenzioni_macchine_su_canvas(self):
        from reportlab.pdfgen import canvas

        from assets.views.machines import _draw_work_machine_maintenance_month_pdf

        righe = [{"asset": SimpleNamespace(asset_tag=f"M-{i}", name="Tornio sintetico con nome lungo", reparto="Officina"),
                  "occurrence": SimpleNamespace(due_date=date(2026, 12, 15), plan=SimpleNamespace(label="Ingrassaggio")),
                  "state": {"label": "Pianificata", "status": "ok"}} for i in range(40)]
        dataset = {"month_label": "Dicembre 2026", "period_label": "01/12-31/12", "rows": righe, "total_count": 40,
                   "overdue_count": 0, "warning_count": 0, "ok_count": 40}
        buf = BytesIO()
        pdf = canvas.Canvas(buf, pagesize=A4)
        from datetime import datetime

        _draw_work_machine_maintenance_month_pdf(pdf, theme=core_pdf.PdfTheme.from_branding(), dataset=dataset,
                                                 generated_at=datetime(2026, 12, 10, 8, 0))
        pdf.showPage()
        pdf.save()
        pagine = _pagine(buf.getvalue())
        self.assertEqual(set(pagine), {VERTICALE})
        self.assertGreater(len(pagine), 1)
