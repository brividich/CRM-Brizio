"""Export PDF e XLSX dei report di conformita'.

Stesso :class:`ReportResult` della vista web: il file scaricato riporta gli
stessi numeri, piu' periodo, filtri, riferimenti normativi e data di
generazione (evidenza per l'auditor).
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from html import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, Spacer

from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

from .registry import TONE_DANGER, TONE_OK, TONE_WARN, Kpi, ReportDef, ReportParams, ReportResult

_TONE_BG = {
    TONE_DANGER: colors.HexColor("#fde8e8"),
    TONE_WARN: colors.HexColor("#fdf3d8"),
    TONE_OK: colors.HexColor("#e7f6ec"),
}
_TONE_FG = {
    TONE_DANGER: colors.HexColor("#b42318"),
    TONE_WARN: colors.HexColor("#8a5a00"),
    TONE_OK: colors.HexColor("#1f7a3f"),
}


@dataclass
class PdfSection:
    title: str
    clausole: str
    kpis: list[Kpi]
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    row_tones: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    detail_title: str = ""
    tabelle: list = field(default_factory=list)  # registry.Tabella, dopo la tabella principale


def _txt(value) -> str:
    return "" if value is None else str(value)


def _kpi_table(kpis: list[Kpi], theme: PdfTheme, styles, width: float):
    from reportlab.lib.styles import ParagraphStyle

    per_row = 4
    cells = []
    style = []
    kpi_style = ParagraphStyle("rc_kpi", parent=styles["cell"], leading=16)
    for index, kpi in enumerate(kpis):
        r, col = divmod(index, per_row)
        while len(cells) <= r:
            cells.append([""] * per_row)
        hint = f"<br/><font size=7 color='#64748b'>{escape(kpi.hint)}</font>" if kpi.hint else ""
        cells[r][col] = Paragraph(
            f"<font size=7 color='#64748b'>{escape(kpi.label.upper())}</font><br/>"
            f"<font size=13><b>{escape(_txt(kpi.value))}</b></font>{hint}",
            kpi_style,
        )
        if kpi.tone in _TONE_BG:
            style.append(("BACKGROUND", (col, r), (col, r), _TONE_BG[kpi.tone]))
    if not cells:
        return None
    return data_table(
        cells, theme, col_widths=[width / per_row] * per_row, header=False,
        extra_style=[("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white]), *style,
                     ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)],
    )


def _col_widths(columns: list[str], rows: list[list], width: float) -> list[float]:
    """Larghezze proporzionali al contenuto, con un minimo che non spezza la parola più lunga dell'intestazione."""
    lengths, minimi = [], []
    for i, col in enumerate(columns):
        longest = max([len(_txt(col))] + [len(_txt(r[i])) for r in rows[:200] if i < len(r)])
        lengths.append(min(max(longest, 4), 60))
        parola = max((len(p) for p in _txt(col).split()), default=4)
        minimi.append(max(28.0, parola * 5.4 + 12))
    total = sum(lengths) or 1
    widths = [width * n / total for n in lengths]
    # Porta le colonne sotto il minimo al minimo e ripartisce lo spazio restante sulle altre.
    for _ in range(3):
        fissi = [i for i, w in enumerate(widths) if w < minimi[i]]
        if not fissi:
            break
        for i in fissi:
            widths[i] = minimi[i]
        liberi = [i for i in range(len(widths)) if i not in fissi]
        spazio = width - sum(widths[i] for i in fissi)
        peso = sum(lengths[i] for i in liberi) or 1
        for i in liberi:
            widths[i] = max(minimi[i], spazio * lengths[i] / peso)
    scala = width / (sum(widths) or 1)
    return [w * scala for w in widths]


def _data_table(section, theme: PdfTheme, styles, width: float):
    """``section``: una PdfSection o una registry.Tabella (stessi campi columns/rows/row_tones)."""
    rows = [[Paragraph(escape(_txt(h)), styles["table_header"]) for h in section.columns]]
    extra = [("FONTSIZE", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for index, values in enumerate(section.rows, start=1):
        rows.append([Paragraph(escape(_txt(v)).replace("\n", "<br/>"), styles["cell"]) for v in values])
        tone = section.row_tones[index - 1] if index - 1 < len(section.row_tones) else ""
        if tone in (TONE_DANGER, TONE_WARN):
            extra.append(("BACKGROUND", (0, index), (-1, index), _TONE_BG[tone]))
    return data_table(rows, theme, col_widths=_col_widths(section.columns, section.rows, width),
                      repeat_rows=1, extra_style=extra)


def render_pdf(*, title: str, subtitle: str, sections: list[PdfSection], intro: list[str] | None = None) -> bytes:
    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    buf = io.BytesIO()
    doc = make_document(buf, title=title, landscape="auto")
    width = doc.pagesize[0] - doc.leftMargin - doc.rightMargin
    elements: list = []
    for line in intro or []:
        elements.append(Paragraph(escape(line), styles["body"]))
    if intro:
        elements.append(Spacer(1, 4 * mm))

    for section in sections:
        block = []
        if len(sections) > 1:
            block += section_heading(escape(section.title), theme, styles)
        if section.clausole:
            block.append(Paragraph(f"<b>Riferimenti:</b> {escape(section.clausole)}", styles["body"]))
            block.append(Spacer(1, 2 * mm))
        kpi_table = _kpi_table(section.kpis, theme, styles, width)
        if kpi_table is not None:
            block.append(kpi_table)
            block.append(Spacer(1, 4 * mm))
        elements.append(KeepTogether(block))
        if section.columns:
            if section.detail_title:
                elements.append(Paragraph(f"<b>{escape(section.detail_title)}</b>", styles["body"]))
                elements.append(Spacer(1, 1.5 * mm))
            if section.rows:
                elements.append(_data_table(section, theme, styles, width))
            else:
                elements.append(Paragraph("Nessuna riga da segnalare.", styles["body"]))
            elements.append(Spacer(1, 3 * mm))
        for tabella in section.tabelle:
            titolo = [Paragraph(f"<b>{escape(tabella.title)}</b>", styles["body"]), Spacer(1, 1.5 * mm)]
            if tabella.rows:
                elements.append(KeepTogether(titolo))
                elements.append(_data_table(tabella, theme, styles, width))
            else:
                elements.append(KeepTogether([*titolo, Paragraph(escape(tabella.empty), styles["body"])]))
            elements.append(Spacer(1, 3 * mm))
        for note in section.notes:
            elements.append(Paragraph(f"<font size=7 color='#64748b'>• {escape(note)}</font>", styles["body"]))
        elements.append(Spacer(1, 6 * mm))

    draw = header_footer_callback(theme, title=title.upper()[:90], subtitle=subtitle[:140])
    doc.build(elements, onFirstPage=draw, onLaterPages=draw)
    return buf.getvalue()


def section_for(report: ReportDef, result: ReportResult) -> PdfSection:
    return PdfSection(
        title=report.title,
        clausole=" · ".join(str(c) for c in report.clausole),
        kpis=result.kpis,
        columns=result.columns,
        rows=result.rows,
        row_tones=result.row_tones,
        notes=result.notes,
        detail_title=result.detail_title,
        tabelle=result.tabelle,
    )


def subtitle_for(report: ReportDef, params: ReportParams, filtri_label: str = "") -> str:
    parti = []
    if report.usa_periodo:
        parti.append(f"Periodo {params.periodo_label}")
    else:
        parti.append(f"Situazione al {params.today:%d/%m/%Y}")
    if filtri_label:
        parti.append(filtri_label)
    parti.append(" · ".join(report.norme))
    return " | ".join(parti)


def report_pdf(report: ReportDef, params: ReportParams, result: ReportResult, filtri_label: str = "") -> bytes:
    return render_pdf(
        title=report.title,
        subtitle=subtitle_for(report, params, filtri_label),
        sections=[section_for(report, result)],
    )


def _sheet_name(title: str, usati: list[str]) -> str:
    """Nome di foglio Excel valido (31 caratteri, senza i caratteri vietati) e non ripetuto."""
    vietati = set("\\/?*[]:")
    nome = "".join(ch for ch in title if ch not in vietati)[:31] or "Tabella"
    base, n = nome, 2
    while nome in usati:
        nome = f"{base[:28]} {n}"
        n += 1
    return nome


def report_xlsx(report: ReportDef, params: ReportParams, result: ReportResult, filtri_label: str = "") -> bytes:
    from openpyxl import load_workbook
    from openpyxl.styles import Font

    from core.excel_export import append_row, build_xlsx_bytes

    raw = build_xlsx_bytes(
        columns=result.columns or ["Nessun dato"],
        rows=result.rows,
        sheet_title=(result.detail_title or "Dati")[:31],
        title=report.title,
        subtitle=subtitle_for(report, params, filtri_label),
        filters_label=f"Generato il {timezone.localtime():%d/%m/%Y %H:%M}",
    )
    wb = load_workbook(io.BytesIO(raw))
    ws = wb.create_sheet("Indicatori", 0)
    ws.append([report.title])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([subtitle_for(report, params, filtri_label)])
    ws.append([])
    ws.append(["Riferimenti normativi"])
    ws["A4"].font = Font(bold=True)
    for clausola in report.clausole:
        append_row(ws, [clausola.norma, clausola.punto])
    ws.append([])
    ws.append(["Indicatore", "Valore", "Nota"])
    header = ws.max_row
    for cell in ws[header]:
        cell.font = Font(bold=True)
    for kpi in result.kpis:
        append_row(ws, [kpi.label, _txt(kpi.value), kpi.hint])
    if result.notes:
        ws.append([])
        ws.append(["Note"])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        for note in result.notes:
            append_row(ws, [note])
    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 30
    for tabella in result.tabelle:
        foglio = wb.create_sheet(_sheet_name(tabella.title, wb.sheetnames))
        foglio.append(list(tabella.columns))
        for cell in foglio[1]:
            cell.font = Font(bold=True)
        for values in tabella.rows:
            append_row(foglio, [v if isinstance(v, (int, float)) else _txt(v) for v in values])
        if not tabella.rows:
            append_row(foglio, [tabella.empty])
        for i, col in enumerate(tabella.columns, start=1):
            foglio.column_dimensions[foglio.cell(row=1, column=i).column_letter].width = max(14, min(60, len(col) + 10))
    wb.active = 0
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
