"""MOD.040 Registro Corsi di un percorso formativo: stesse voci del modulo, ore dal rendiconto del tutor."""
from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from ..models_skillmatrix import numero_competenza, ore_testo
from .mod040_pdf import DOC_CODICE, DOC_REVISIONE, DOC_TITOLO, RIGA_VUOTA


def build_pdf(sessione) -> bytes:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    from . import percorsi, struttura_vista

    p = sessione.percorso
    r = sessione.richiesta
    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    cella, testa = styles["cell"], styles["table_header"]

    def T(testo, stile=cella):
        return Paragraph(escape(str(testo)), stile)

    oggetto = p.corso.titolo if p.corso_id else r.oggetto
    buf = BytesIO()
    doc = make_document(buf, title=f"{DOC_CODICE} {DOC_TITOLO} - {sessione.codice}")
    spazio = Spacer(1, 1.5 * mm)
    story: list = [T(DOC_TITOLO, styles["title"]),
                   T(f"Costruzioni Novicrom srl - {DOC_CODICE} - {DOC_REVISIONE}", styles["subtitle"]), spazio]
    meta = [
        ("Corso n°", f"{p.corso.codice} - percorso {sessione.codice}" if p.corso_id else f"Percorso {sessione.codice}"),
        ("Oggetto", oggetto),
        ("Mansione" if r.mansione_id else "Competenze" if len(r.competenze) > 1 else "Competenza",
         r.oggetto if r.mansione_id else ", ".join(c.nome for c in r.competenze)),
        ("Argomento", p.attivita or "Vedi le attività per periodo"),
        ("Tutor / docente", p.tutor_nome),
        ("Periodo", f"dal {p.dal:%d/%m/%Y} al {(p.fine_effettiva or p.al):%d/%m/%Y}" + ("" if p.rendicontato else " (previsto)")),
    ]
    story += [data_table([[T(k), T(v)] for k, v in meta], theme, col_widths=[110, None], header=False), spazio]

    story += section_heading("Periodo e ore", theme, styles)
    ore = percorsi.righe_ore(p) if p.rendicontato else []
    if ore:
        rows = [[T(h, testa) for h in ("Periodo", "Ore", "Attività", "Data / firma / timbro tutor")]]
        rows += [[T(x["periodo"]), T(ore_testo(x["ore"]), styles["cell_right"]), T(x["attivita"] or "-"), T("")] for x in ore]
        rows.append([T("Totale"), T(ore_testo(p.ore_totali), styles["cell_right"]), T(""), T("")])
        story.append(data_table(rows, theme, col_widths=[110, 38, None, 120], repeat_rows=1))
        story.append(T(f"Rendicontate da {p.rendicontato_da_nome} il {p.rendicontato_il:%d/%m/%Y}.", styles["body"]))
    else:
        story.append(T("Ore non ancora rendicontate.", styles["body"]))
    story.append(spazio)

    partecipanti = list(sessione.partecipanti.all())
    nomi = struttura_vista._nomi([x.legacy_anagrafica_id for x in partecipanti])
    esito = {"positiva": "Idoneo", "negativa": "Non idoneo"}.get(sessione.stato, "In corso")
    story += section_heading("Partecipanti", theme, styles)
    rows = [[T(h, testa) for h in ("Partecipante", "Ore", "Esito", "Firma / timbro partecipante")]]
    for x in partecipanti:
        firma = f"{x.get_firma_modo_display()}, {x.firma_il:%d/%m/%Y}" if x.firmato and x.firma_il else ""
        rows.append([T(nomi.get(x.legacy_anagrafica_id) or f"#{x.legacy_anagrafica_id}"),
                     T(ore_testo(p.ore_totali) if p.rendicontato else "-", styles["cell_right"]), T(esito), T(firma)])
    story += [data_table(rows, theme, col_widths=[None, 38, 110, 150], repeat_rows=1), spazio]

    righe = list(sessione.righe.all())
    story += section_heading("Esito formazione", theme, styles)
    if righe:
        rows = [[T(h, testa) for h in ("Competenza", "Richiesto", "Raggiunto", "Valutata da")]]
        for g in righe:
            chi = f"{g.valutato_da_nome}, {g.valutato_il:%d/%m/%Y}" if g.valutato_il else ("Già presente" if g.fatta else "")
            nome = g.competenza_nome + (f" - {nomi.get(g.legacy_anagrafica_id, '')}" if len(partecipanti) > 1 else "")
            rows.append([T(nome), T(numero_competenza(g.livello_richiesto)), T(numero_competenza(g.livello_raggiunto) or "-"), T(chi)])
        story.append(data_table(rows, theme, col_widths=[None, 60, 60, 170], repeat_rows=1))
    else:
        story.append(T(f"{esito}. Livello da raggiungere: {r.livello or '-'}.", styles["body"]))
    if sessione.motivo_negativo:
        story.append(T(f"Motivo: {sessione.motivo_negativo}", styles["body"]))
    story.append(spazio)

    story += section_heading("Verifica assenza NC nei successivi 6 mesi", theme, styles)
    if p.verifica_nc_esito:
        story.append(T(f"{p.get_verifica_nc_esito_display()} - registrata il {p.verifica_nc_il:%d/%m/%Y} da "
                       f"{p.verifica_nc_da_nome}", styles["body"]))
        if p.verifica_nc_note:
            story.append(T(f"Esito: {p.verifica_nc_note}", styles["body"]))
    else:
        dovuta = p.verifica_nc_dovuta_dal
        story.append(T("SI  [ ]    NO  [ ]    Non applicabile  [ ]"
                       + (f"    (dovuta dal {dovuta:%d/%m/%Y})" if dovuta else ""), styles["body"]))
        story.append(T(f"Esito: {RIGA_VUOTA}   Firma MSM/MSO {RIGA_VUOTA}   Data ________", styles["body"]))
    story.append(spazio)

    story += section_heading("Approvazione finale", theme, styles)
    if p.approvato_il:
        story.append(T(f"Approvato da {p.approvato_da_nome} (MSM/MSO) il {p.approvato_il:%d/%m/%Y} con verifica formale "
                       "nel portale.", styles["body"]))
    else:
        story.append(T(f"MSM/MSO Firma {RIGA_VUOTA}   Data ________", styles["body"]))

    draw = header_footer_callback(theme, title=f"{DOC_CODICE} {DOC_TITOLO}", subtitle=oggetto)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    return buf.getvalue()
