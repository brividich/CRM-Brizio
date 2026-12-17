"""Report PDF «Anzianità di servizio» nella veste dei report CN HUB (``core.pdf``).

Stessi dati e filtri della pagina (``views.anzianita.anzianita_righe``):
1. riquadri di sintesi dell'anno scelto;
2. premi dell'anno, un blocco per traguardo con il totale;
3. traguardi dei prossimi anni (conteggi ed euro) per la pianificazione;
4. elenco completo con i traguardi dell'anno evidenziati;
5. come si calcola la prima assunzione.
"""
from __future__ import annotations

from io import BytesIO

from django.utils import timezone

from . import anzianita as A

ANNI_PROSPETTO = 6


def _euro(n: int) -> str:
    return "€ " + f"{n:,}".replace(",", ".")


def build_pdf(righe: list[dict], filtri: dict, filtri_label: str = "") -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    theme = PdfTheme.from_branding()
    st = build_styles(theme)
    P = Paragraph
    anno = filtri["anno"]
    oggi = timezone.localdate()
    accent_bg = colors.HexColor(theme.accent_light)
    in_forza = [r for r in righe if not r["cessato"]]

    small = ParagraphStyle("azSmall", parent=st["cell"], fontSize=7.5, leading=10, textColor=theme.c_muted())
    kpi_num = ParagraphStyle("azKpiNum", parent=st["cell"], fontName="Helvetica-Bold", fontSize=17, leading=20,
                             textColor=theme.c_primary())
    kpi_lbl = ParagraphStyle("azKpiLbl", parent=st["cell"], fontName="Helvetica-Bold", fontSize=7, leading=9,
                             textColor=theme.c_muted())
    kpi_sub = ParagraphStyle("azKpiSub", parent=st["cell"], fontSize=6.8, leading=8.5, textColor=theme.c_label())
    cell_c = ParagraphStyle("azCellC", parent=st["cell"], alignment=1)
    cell_cb = ParagraphStyle("azCellCB", parent=cell_c, fontName="Helvetica-Bold", textColor=theme.c_primary())
    cell_cm = ParagraphStyle("azCellCM", parent=cell_c, textColor=theme.c_label())

    buf = BytesIO()
    doc = make_document(buf, title=f"Anzianità di servizio {anno}")
    larghezza = doc.width

    # ── Intestazione e sintesi ─────────────────────────────────────────────
    story: list = [
        P(f"Situazione al {oggi:%d/%m/%Y}" + (f" · {filtri_label}" if filtri_label else ""), st["subtitle"]),
    ]

    nell_anno = [(r, c) for r in in_forza for c in r["nell_anno"]]
    premi = sum(c["traguardo"].premio or 0 for _, c in nell_anno)
    kpi = [(str(len(in_forza)), "IN FORZA", "nell'elenco"),
           (str(len({r["legacy_id"] for r, _ in nell_anno})), f"TRAGUARDI {anno}", "persone con un premio")]
    for t in A.TRAGUARDI:
        n = sum(1 for _, c in nell_anno if c["traguardo"].chiave == t.chiave)
        kpi.append((str(n), f"{t.titolo} ANNO", _euro(t.premio) + " · impiegati" if t.premio else f"{t.nota} · tutti"))
    kpi.append((_euro(premi), f"PREMI {anno}", "15° e 20° anno"))
    celle = [[P(v, kpi_num), P(l, kpi_lbl), P(s, kpi_sub)] for v, l, s in kpi]
    w = larghezza / len(celle)
    box = Table([[Table([[c[0]], [c[1]], [c[2]]], colWidths=[w - 8]) for c in celle]], colWidths=[w] * len(celle))
    box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, theme.c_border()),
        ("INNERGRID", (0, 0), (-1, -1), 0.6, theme.c_border()),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
        ("LINEABOVE", (0, 0), (-1, 0), 2.2, theme.c_primary()),
        ("LINEABOVE", (-1, 0), (-1, 0), 2.2, theme.c_accent()),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story += [box, Spacer(1, 5 * mm)]

    # ── Premi dell'anno ────────────────────────────────────────────────────
    story += section_heading(f"Premi del {anno}", theme, st)
    if not nell_anno:
        story.append(P(f"Nessun traguardo nel {anno} con i filtri scelti.", st["body"]))
    for t in A.TRAGUARDI:
        chi = sorted((r for r, c in nell_anno if c["traguardo"].chiave == t.chiave), key=lambda r: r["nome_completo"])
        if not chi:
            continue
        titolo = f"{t.titolo} anno di servizio · " + (f"{_euro(t.premio)} a testa (impiegati)" if t.premio
                                                     else f"{t.nota} (tutti)")
        rows = [[P(h, st["table_header"]) for h in ("Dipendente", "Qualifica", "Prima assunzione", "Premio")]]
        rows += [[P(r["nome_completo"], st["cell"]), P(r["anz"].qualifica or "—", st["cell"]),
                  P(f"{r['anz'].data_inizio:%d/%m/%Y}", cell_c),
                  P(_euro(t.premio) if t.premio else t.nota, cell_c)] for r in chi]
        tot = f"{len(chi)} {'persona' if len(chi) == 1 else 'persone'}" + (
            f" · totale {_euro(t.premio * len(chi))}" if t.premio else "")
        rows.append([P(f"<b>{tot}</b>", st["cell"]), "", "", ""])
        tab = data_table(rows, theme, col_widths=[None, 130, 80, 70], repeat_rows=1, extra_style=[
            ("SPAN", (0, -1), (-1, -1)), ("BACKGROUND", (0, -1), (-1, -1), accent_bg)])
        story.append(KeepTogether([P(titolo, ParagraphStyle("azT", parent=st["body"], fontName="Helvetica-Bold",
                                                            spaceAfter=3)), tab, Spacer(1, 4 * mm)]))

    # ── Prossimi anni ─────────────────────────────────────────────────────
    story += section_heading("Prossimi anni", theme, st)
    anni = list(range(anno, anno + ANNI_PROSPETTO))
    rows = [[P("Traguardo", st["table_header"])] + [P(str(y), st["table_header"]) for y in anni]]
    tot_euro = [0] * len(anni)
    for t in A.TRAGUARDI:
        riga = [P(f"{t.titolo} anno · " + (_euro(t.premio) if t.premio else t.nota), st["cell"])]
        for i, y in enumerate(anni):
            n = sum(1 for r in in_forza if r["anz"].traguardi().get(t.chiave) == y)
            tot_euro[i] += n * (t.premio or 0)
            riga.append(P(str(n) if n else "—", cell_cb if n else cell_cm))
        rows.append(riga)
    rows.append([P("<b>Premi in euro</b>", st["cell"])] + [P(_euro(v) if v else "—", cell_cb if v else cell_cm)
                                                          for v in tot_euro])
    story += [data_table(rows, theme, col_widths=[130] + [None] * len(anni), extra_style=[
        ("BACKGROUND", (0, -1), (-1, -1), accent_bg)]),
        P("Persone oggi in forza; gli anni successivi non tengono conto di nuove assunzioni o cessazioni.", small),
        Spacer(1, 5 * mm)]

    # ── Elenco completo ───────────────────────────────────────────────────
    story += section_heading("Elenco completo", theme, st)
    head = ["Dipendente", "Qualifica", "Prima assunzione", f"Anni al {anno}"] + [f"{t.titolo}" for t in A.TRAGUARDI]
    rows = [[P(h, st["table_header"]) for h in head]]
    extra = []
    for i, r in enumerate(righe, start=1):
        nome = r["nome_completo"] + (f" <font color='#94a3b8'>(cessato {r['cessato']:%d/%m/%Y})</font>"
                                     if r["cessato"] else "")
        riga = [P(nome, st["cell"]), P(r["anz"].qualifica or "—", st["cell"]),
                P(f"{r['anz'].data_inizio:%d/%m/%Y}" if r["anz"].data_inizio else "—", cell_c),
                P("—" if r["anni_servizio"] is None else str(r["anni_servizio"]), cell_c)]
        for j, c in enumerate(r["celle"]):
            if not c["anno"]:
                riga.append(P("n.p." if c["stato"] == "non_previsto" else "—", cell_cm))
                continue
            stile = cell_cb if c["stato"] == "anno" else (cell_cm if c["stato"] == "passato" else cell_c)
            riga.append(P(str(c["anno"]), stile))
            if c["stato"] == "anno":
                extra.append(("BACKGROUND", (4 + j, i), (4 + j, i), accent_bg))
        rows.append(riga)
    if len(rows) > 1:
        story.append(data_table(rows, theme, col_widths=[None, 112, 62, 42, 38, 38, 38], repeat_rows=1,
                                extra_style=extra))
        story.append(P(f"Evidenziati i traguardi del {anno}; in grigio quelli già raggiunti; n.p. = premio non previsto (solo impiegati).", small))
    else:
        story.append(P("Nessun dipendente con i filtri scelti.", st["body"]))

    # ── Criteri ───────────────────────────────────────────────────────────
    story += [Spacer(1, 5 * mm)] + section_heading("Come si calcola", theme, st)
    story.append(P(
        "La prima assunzione è l'inizio del primo contratto dello storico contrattuale che non sia tirocinio, "
        "stage, collaborazione o somministrazione; determinato e apprendistato contano. La data di prima "
        "assunzione della scheda vale solo se più vecchia dello storico. Premi: 15° anno (€ 150) e 20° anno "
        "(€ 200) per gli impiegati, 25° anno a Natale per tutti. Esclusi i collaboratori esterni e chi oggi è in "
        "somministrazione. Gli anni di servizio sono contati al 31/12 dell'anno scelto.", small))

    draw = header_footer_callback(theme, title="ANZIANITÀ DI SERVIZIO", subtitle=f"Premi di anzianità {anno}")
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    return buf.getvalue()
