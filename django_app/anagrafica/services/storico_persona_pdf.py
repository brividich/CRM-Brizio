"""Storico di formazione e competenze di una persona in PDF («MOD.053 dinamico» della specifica).

Aggrega ciò che il portale sa già: mansioni e livelli di oggi, competenze con livello raggiunto,
sessioni formative con l'esito e la storia delle valutazioni. Sempre aggiornato, mai compilato a
mano. Il formato del MOD.053 cartaceo resta da far approvare alla Qualità: il titolo lo dice.
"""
from __future__ import annotations

from io import BytesIO

from django.utils import timezone

from ..models import ValutazioneCompetenzaStorico
from ..models_sessioni import SessioneFormativa
from ..models_skillmatrix import numero_competenza

DOC_TITOLO = "Storico di formazione e competenze"


def sessioni_persona(legacy_id: int) -> list:
    return list(SessioneFormativa.objects.filter(partecipanti__legacy_anagrafica_id=legacy_id).distinct()
                .select_related("richiesta__mansione", "richiesta__competenza").prefetch_related("righe")
                .order_by("-aperta_il"))


def build_pdf(legacy_id: int, persona: dict) -> bytes:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    buf = BytesIO()
    nome = next((c["valore"] for c in persona["campi"] if c["etichetta"] == "Persona"), "")
    doc = make_document(buf, title=f"{DOC_TITOLO} - {nome}")
    P = Paragraph
    story: list = [P(DOC_TITOLO, styles["title"]),
                   P(f"Costruzioni Novicrom srl - MOD.053 dinamico (bozza, formato da approvare) - "
                     f"aggiornato al {timezone.localdate():%d/%m/%Y}", styles["subtitle"]), Spacer(1, 4 * mm)]
    story.append(data_table([[P(c["etichetta"], styles["cell"]), P(str(c["valore"]), styles["cell"])] for c in persona["campi"]],
                            theme, col_widths=[120, None]))
    story.append(Spacer(1, 4 * mm))

    story += section_heading("Mansioni di oggi", theme, styles)
    if persona["mansioni"]:
        righe = [[P(h, styles["table_header"]) for h in ["Mansione", "Livello", "Stato"]]]
        righe += [[P(m["nome"], styles["cell"]), P((m["livello"] or {}).get("codice", "-"), styles["cell"]),
                   P(m["stato"], styles["cell"])] for m in persona["mansioni"]]
        story.append(data_table(righe, theme, col_widths=[None, 60, 140], repeat_rows=1))
    else:
        story.append(P("Nessuna mansione assegnata.", styles["body"]))
    story.append(Spacer(1, 3 * mm))

    from . import scheda_professionale as sp

    dati = sp.Dati(legacy_id)
    mansioni = sp.mansioni_persona(legacy_id)
    revocate = sp.mansioni_revocate(legacy_id, mansioni, dati=dati)
    if revocate:
        story += section_heading("Mansioni revocate", theme, styles)
        righe = [[P(h, styles["table_header"]) for h in ["Mansione", "Richiesta", "Revocata il", "Approvata da"]]]
        righe += [[P(m["nome"], styles["cell"]), P(m["codice"], styles["cell"]),
                   P(f"{m['revocata_il']:%d/%m/%Y}" if m["revocata_il"] else "-", styles["cell"]), P(m["da"] or "-", styles["cell"])]
                  for m in revocate]
        story.append(data_table(righe, theme, col_widths=[None, 100, 70, 140], repeat_rows=1))
        story.append(Spacer(1, 3 * mm))

    def data(d):
        return f"{d:%d/%m/%Y}" if d else "-"

    story += section_heading("Competenze", theme, styles)
    competenze = [c for c in sp.cartella_competenze(legacy_id, mansioni, dati) if c["acquisita"] or c["formazione"]]
    if competenze:
        righe = [[P(h, styles["table_header"]) for h in ["Competenza", "Livello", "Richiesto", "Modalità", "Ultima valutazione", "Sessione"]]]
        for c in competenze:
            livello = (c["livello"] or {}).get("codice", "-")
            righe.append([P(c["nome"], styles["cell"]), P(f"{livello} (da raggiungere)" if c["formazione"] else livello, styles["cell"]),
                          P((c["richiesto"] or {}).get("codice", "-"), styles["cell"]), P(c["modo_nome"] or "-", styles["cell"]),
                          P("In corso" if c["formazione"] else data(c["valutata_il"]), styles["cell"]),
                          P(c["sessione"]["codice"] if c["sessione"] else "-", styles["cell"])])
        story.append(data_table(righe, theme, col_widths=[None, 70, 50, 80, 70, 80], repeat_rows=1))
    else:
        story.append(P("Nessuna competenza acquisita o in formazione.", styles["body"]))
    story.append(Spacer(1, 3 * mm))

    story += section_heading("Qualifiche", theme, styles)
    qualifiche = sp.cartella_qualifiche(legacy_id, mansioni)
    if qualifiche:
        righe = [[P(h, styles["table_header"]) for h in ["Qualifica", "Durata (mesi)", "Rilascio", "Scadenza", "Stato"]]]
        righe += [[P(q["nome"], styles["cell"]), P(str(q["durata"] or "-"), styles["cell"]), P(data(q["rilascio"]), styles["cell"]),
                   P(data(q["scadenza"]) if q["scadenza"] else ("-" if q["mancante"] else "Senza scadenza"), styles["cell"]), P(q["stato"], styles["cell"])]
                  for q in qualifiche]
        story.append(data_table(righe, theme, col_widths=[None, 70, 70, 80, 80], repeat_rows=1))
    else:
        story.append(P("Nessuna qualifica registrata.", styles["body"]))
    story.append(Spacer(1, 3 * mm))

    story += section_heading("Sessioni formative", theme, styles)
    sessioni = sp.cartella_sessioni(legacy_id, dati)
    if sessioni:
        righe = [[P(h, styles["table_header"]) for h in ["Sessione", "Causale", "Mansione", "Competenze", "Modalità", "Stato", "Chiusa il"]]]
        for x in sessioni:
            righe.append([P(x["codice"], styles["cell"]), P(x["causale"], styles["cell"]), P(x["mansione"] or "-", styles["cell"]),
                          P("; ".join(x["competenze"]), styles["cell"]), P(x["modi"] or "-", styles["cell"]),
                          P(x["stato"], styles["cell"]), P(data(x["chiusa_il"]), styles["cell"])])
        story.append(data_table(righe, theme, col_widths=[68, 80, 80, None, 46, 66, 54], repeat_rows=1))
    else:
        story.append(P("Nessuna sessione formativa.", styles["body"]))
    story.append(Spacer(1, 3 * mm))

    story += section_heading("Storia delle valutazioni", theme, styles)
    storia = list(ValutazioneCompetenzaStorico.objects.filter(legacy_anagrafica_id=legacy_id).order_by("-valutato_il")[:200])
    if storia:
        righe = [[P(h, styles["table_header"]) for h in ["Data", "Competenza", "Prima", "Dopo", "Valutata da"]]]
        righe += [[P(f"{timezone.localtime(v.valutato_il):%d/%m/%Y}", styles["cell"]), P(v.competenza_nome or "-", styles["cell"]),
                   P(numero_competenza(v.livello_prima) or "-", styles["cell"]), P(numero_competenza(v.livello) or "tolto", styles["cell"]),
                   P(v.valutato_da or "-", styles["cell"])] for v in storia]
        story.append(data_table(righe, theme, col_widths=[60, None, 40, 40, 110], repeat_rows=1))
    else:
        story.append(P("Nessuna valutazione registrata.", styles["body"]))
    story.append(P("Livelli: I in formazione, L intermedio, U autonomo, O formatore/esperto.", styles["body"]))

    draw = header_footer_callback(theme, title=DOC_TITOLO, subtitle=nome)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    return buf.getvalue()
