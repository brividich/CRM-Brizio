"""Template PDF unico per i report runtime del portale.

Questo modulo centralizza il *layout grafico* dei PDF generati lato server con
``reportlab`` (Platypus): palette, intestazione con logo/monogramma, piè di
pagina con paginazione, stili tipografici e helper per tabelle.

Le scelte grafiche (logo, nome portale, colori) provengono dal branding del
portale (:func:`core.branding.get_portal_branding`), modificabile dall'area
impostazioni senza toccare il codice. La struttura (font, margini, spaziature)
è invece definita qui, in un unico posto, così che tutti i report del portale
condividano la stessa veste.

Regole comuni dei report (09/12/2026), valide per chiunque passi da
:func:`make_document`:

* **A4 verticale di default**; orizzontale solo se le colonne non ci stanno
  (``landscape="auto"`` + ``colonne=N`` oppure :func:`serve_orizzontale`);
* **intestazione della tabella ripetuta a ogni pagina** (anche per le tabelle
  costruite a mano con ``Table(...)``, se la prima riga ha uno sfondo suo);
* **righe mai spezzate a metà**, tabelle corte tenute intere, titolo di sezione
  mai lasciato solo in fondo alla pagina (:func:`prepara_storia`).

Esempio d'uso minimale::

    from io import BytesIO
    from core.pdf import PdfTheme, build_styles, make_document, header_footer_callback

    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    buf = BytesIO()
    doc = make_document(buf, title="Mio report")
    story = [styles["title"] and Paragraph("Contenuto", styles["body"])]
    draw = header_footer_callback(theme, title="MIO REPORT", subtitle="sottotitolo")
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    pdf_bytes = buf.getvalue()
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from django.conf import settings
from django.utils import timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape as _landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import CondPageBreak, HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.branding import _mix_hex_color, _normalize_bool, _normalize_hex_color, get_portal_branding
from core.models import SiteConfig


logger = logging.getLogger(__name__)


# Estensioni raster gestite nativamente da reportlab per l'header.
# SVG/webp non sono supportate: in quei casi si ricade sul monogramma.
_RASTER_LOGO_EXTENSIONS = {".png", ".jpg", ".jpeg"}

# Grigi standard condivisi (prima ripetuti inline in ogni generatore).
_TEXT = "#1e293b"
_MUTED = "#64748b"
_LABEL = "#94a3b8"
_BORDER = "#e2e8f0"
_ROW_ALT = "#f8fafc"

PDF_TEMPLATE_DEFAULTS: dict[str, str] = {
    "pdf_template_logo_url": "",
    "pdf_template_primary_color": "",
    "pdf_template_accent_color": "",
    "pdf_template_footer_text": "",
    "pdf_template_show_generated_at": "1",
    "pdf_template_show_page_number": "1",
}


# ---------------------------------------------------------------------------
# Risoluzione logo
# ---------------------------------------------------------------------------

def _resolve_logo_path(brand_logo_full: str) -> str | None:
    """Ricava il path su disco di un logo ``/media/...`` per reportlab.

    Ritorna il path assoluto solo se il file esiste ed è in un formato raster
    gestito da reportlab (``.png/.jpg/.jpeg``). Per SVG/webp, URL esterni,
    valori vuoti o file mancanti ritorna ``None`` (l'header userà il
    monogramma testuale).
    """
    cleaned = str(brand_logo_full or "").split("?")[0].strip()
    if not cleaned or not cleaned.startswith("/media/"):
        return None
    if os.path.splitext(cleaned)[1].lower() not in _RASTER_LOGO_EXTENSIONS:
        return None
    relative = cleaned[len("/media/"):]
    try:
        path = os.path.join(str(settings.MEDIA_ROOT), *relative.split("/"))
    except Exception:
        return None
    return path if os.path.isfile(path) else None


# ---------------------------------------------------------------------------
# Palette / tema
# ---------------------------------------------------------------------------

def _applica_profilo(pdf_values: dict[str, str], profilo) -> dict[str, str]:
    """Sovrappone i campi non vuoti di un ``ReportProfiloLayout`` al template globale."""
    valori = dict(pdf_values)
    for chiave, attributo in (
        ("pdf_template_logo_url", "logo_url"),
        ("pdf_template_primary_color", "colore_primario"),
        ("pdf_template_accent_color", "colore_accento"),
        ("pdf_template_footer_text", "piede_pagina"),
    ):
        valore = str(getattr(profilo, attributo, "") or "").strip()
        if valore:
            valori[chiave] = valore
    valori["pdf_template_show_generated_at"] = "1" if profilo.mostra_data_generazione else "0"
    valori["pdf_template_show_page_number"] = "1" if profilo.mostra_numero_pagina else "0"
    return valori


@dataclass(frozen=True)
class PdfTheme:
    """Palette e metadati grafici condivisi dai PDF del portale."""

    primary: str
    primary_mid: str
    accent: str
    accent_light: str
    text: str
    muted: str
    label: str
    border: str
    row_alt: str
    portal_name: str
    footer_text: str
    monogram: str
    logo_path: str | None
    show_generated_at: bool
    show_page_number: bool
    watermark: str = ""
    profile_name: str = ""

    @classmethod
    def from_branding(cls, *, voce: str | None = None) -> "PdfTheme":
        """Costruisce il tema dal branding portale e dal profilo di layout.

        Il profilo (Amministrazione → Centro report → Layout) si ricava dalla
        route della richiesta in corso; ``voce`` lo forza per chiave di catalogo
        (es. nei task pianificati, che non hanno una richiesta).
        """
        b = get_portal_branding()
        pdf_values = SiteConfig.get_many(PDF_TEMPLATE_DEFAULTS)
        profilo = None
        try:
            from core.report_centro.layout import profilo_corrente

            profilo = profilo_corrente(voce)
        except Exception:
            logger.warning("Profilo layout report non risolto: uso il template globale.", exc_info=True)
        if profilo is not None:
            pdf_values = _applica_profilo(pdf_values, profilo)
        portal_name = (b.portal_name or "").strip() or getattr(
            settings, "INSTANCE_NAME", "NOVICROM HUB"
        )
        primary = _normalize_hex_color(
            pdf_values.get("pdf_template_primary_color", ""),
            b.brand_primary_color,
        )
        accent = _normalize_hex_color(
            pdf_values.get("pdf_template_accent_color", ""),
            b.brand_accent_color,
        )
        logo_url = str(pdf_values.get("pdf_template_logo_url") or "").strip() or b.brand_logo_full
        footer_text = str(pdf_values.get("pdf_template_footer_text") or "").strip() or portal_name
        return cls(
            primary=primary,
            primary_mid=_mix_hex_color(primary, "#ffffff", 0.14),
            accent=accent,
            accent_light=_mix_hex_color(accent, "#ffffff", 0.9),
            text=_TEXT,
            muted=_MUTED,
            label=_LABEL,
            border=_BORDER,
            row_alt=_ROW_ALT,
            portal_name=portal_name,
            footer_text=footer_text,
            monogram=b.monogram,
            logo_path=_resolve_logo_path(logo_url),
            show_generated_at=_normalize_bool(
                pdf_values.get("pdf_template_show_generated_at", "1"),
                True,
            ),
            show_page_number=_normalize_bool(
                pdf_values.get("pdf_template_show_page_number", "1"),
                True,
            ),
            watermark=(getattr(profilo, "filigrana", "") or "").strip(),
            profile_name=getattr(profilo, "nome", "") or "",
        )

    # Scorciatoie a ``colors.HexColor`` per i punti che lavorano con reportlab.
    def c_primary(self):
        return colors.HexColor(self.primary)

    def c_primary_mid(self):
        return colors.HexColor(self.primary_mid)

    def c_accent(self):
        return colors.HexColor(self.accent)

    def c_text(self):
        return colors.HexColor(self.text)

    def c_muted(self):
        return colors.HexColor(self.muted)

    def c_label(self):
        return colors.HexColor(self.label)

    def c_border(self):
        return colors.HexColor(self.border)

    def c_row_alt(self):
        return colors.HexColor(self.row_alt)


# ---------------------------------------------------------------------------
# Stili tipografici
# ---------------------------------------------------------------------------

def build_styles(theme: PdfTheme) -> dict[str, ParagraphStyle]:
    """Stylesheet condiviso dai report del portale.

    Sostituisce gli stili oggi duplicati inline nei singoli generatori.
    """
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "nhTitle", parent=base["Title"],
            fontSize=16, leading=20, spaceAfter=4 * mm,
            textColor=theme.c_text(),
        ),
        "subtitle": ParagraphStyle(
            "nhSubtitle", parent=base["Heading3"],
            fontSize=11, textColor=theme.c_muted(), spaceAfter=4 * mm,
        ),
        "section": ParagraphStyle(
            "nhSection", parent=base["Normal"],
            fontSize=10, fontName="Helvetica-Bold",
            textColor=theme.c_primary(), spaceBefore=4 * mm, spaceAfter=2 * mm,
        ),
        "label": ParagraphStyle(
            "nhLabel", parent=base["Normal"],
            fontSize=8, fontName="Helvetica-Bold",
            textColor=theme.c_label(), spaceAfter=1,
        ),
        "value": ParagraphStyle(
            "nhValue", parent=base["Normal"],
            fontSize=10, textColor=theme.c_text(), spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "nhBody", parent=base["BodyText"],
            fontSize=9, leading=13, textColor=theme.c_text(),
        ),
        "cell": ParagraphStyle(
            "nhCell", parent=base["Normal"],
            fontSize=8, leading=11, textColor=theme.c_text(), wordWrap="CJK",
        ),
        "cell_right": ParagraphStyle(
            "nhCellRight", parent=base["Normal"],
            fontSize=8, leading=11, textColor=theme.c_text(),
            wordWrap="CJK", alignment=2,
        ),
        "table_header": ParagraphStyle(
            "nhTableHeader", parent=base["Normal"],
            fontSize=8, leading=10, fontName="Helvetica-Bold",
            textColor=colors.white, alignment=1,
        ),
    }


# ---------------------------------------------------------------------------
# Documento
# ---------------------------------------------------------------------------

# Spazio riservato nel margine superiore/inferiore per header e footer
# disegnati su canvas dal callback.
HEADER_HEIGHT = 26 * mm
FOOTER_HEIGHT = 14 * mm


# Fino a questo numero di colonne una tabella sta in A4 verticale; oltre serve l'orizzontale.
PDF_COLONNE_VERTICALE_MAX = 7
# Una tabella fino a questo numero di righe non si divide tra due pagine.
PDF_RIGHE_TABELLA_INTERA = 12


def serve_orizzontale(colonne=0, righe=None, *, font_size: float = 7.5, larghezza_utile: float | None = None) -> bool:
    """Dice se una tabella ha bisogno dell'A4 orizzontale.

    La regola del portale è **A4 verticale quando possibile**. ``colonne`` è il
    numero di colonne oppure l'elenco delle intestazioni; con ``righe`` (le righe
    di dati, anche solo un campione) la scelta guarda il contenuto: colonne
    corte (date, numeri, sigle) ne fanno stare di più in verticale, colonne di
    testo lungo di meno. Senza righe vale la soglia
    :data:`PDF_COLONNE_VERTICALE_MAX`.
    """
    intestazioni = list(colonne) if isinstance(colonne, (list, tuple)) else None
    numero = len(intestazioni) if intestazioni is not None else int(colonne or 0)
    if numero <= 0:
        return False
    if not righe or intestazioni is None:
        return numero > PDF_COLONNE_VERTICALE_MAX
    utile = larghezza_utile if larghezza_utile is not None else A4[0] - 36 * mm
    comode, _minime = _misure_colonne(intestazioni, righe, font_size=font_size)
    # In verticale si accetta che le celle vadano a capo, ma non che ogni colonna
    # si riduca a una striscia: la larghezza comoda totale può superare la pagina
    # al massimo del 25%.
    return sum(comode) > utile * 1.25


def larghezze_colonne(intestazioni, righe, larghezza_utile: float, *, font_size: float = 7.5) -> list[float]:
    """Larghezze proporzionali al contenuto invece che tutte uguali.

    Ogni colonna riceve spazio in base al testo che contiene (misurato su un
    campione di righe), con un minimo che fa stare l'intestazione e le parole
    corte su una riga. La somma è sempre ``larghezza_utile``.
    """
    intestazioni = list(intestazioni)
    if not intestazioni:
        return []
    comode, minime = _misure_colonne(intestazioni, righe or [], font_size=font_size)
    totale = sum(comode) or 1.0
    larghezze = [larghezza_utile * c / totale for c in comode]
    # Nessuna colonna sotto il suo minimo: lo spazio si toglie alle più larghe.
    for _ in range(4):
        mancante = sum(max(0.0, m - w) for w, m in zip(larghezze, minime))
        if mancante <= 0.01:
            break
        ricche = sum(w - m for w, m in zip(larghezze, minime) if w > m) or 1.0
        larghezze = [m if w < m else w - mancante * (w - m) / ricche for w, m in zip(larghezze, minime)]
    scala = larghezza_utile / (sum(larghezze) or 1.0)
    return [w * scala for w in larghezze]


def _misure_colonne(intestazioni, righe, *, font_size: float, campione: int = 200) -> tuple[list[float], list[float]]:
    """Per ogni colonna: larghezza comoda (testo tipico su una riga) e minima (parola più lunga)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    margine = 10  # padding sinistro + destro della cella
    tetto_comoda = 62 * mm
    tetto_parola = 30 * mm
    righe = list(righe)[:campione]
    comode, minime = [], []
    for indice, intestazione in enumerate(intestazioni):
        testa = "" if intestazione is None else str(intestazione)
        parole_testa = [stringWidth(p, "Helvetica-Bold", font_size) for p in testa.split()] or [0.0]
        larghezze_riga, parola_max = [], max(parole_testa)
        for riga in righe:
            valore = riga[indice] if indice < len(riga) else ""
            testo = "" if valore is None else str(valore).strip()
            if not testo:
                larghezze_riga.append(0.0)
                continue
            linee = testo.splitlines() or [testo]
            larghezze_riga.append(max(stringWidth(linea, "Helvetica", font_size) for linea in linee))
            for parola in testo.split():
                parola_max = max(parola_max, min(tetto_parola, stringWidth(parola, "Helvetica", font_size)))
        larghezze_riga.sort()
        tipica = larghezze_riga[int(len(larghezze_riga) * 0.8)] if larghezze_riga else 0.0
        minima = max(min(tetto_parola, parola_max), 9 * mm) + margine
        comode.append(max(minima, min(tetto_comoda, tipica + margine)))
        minime.append(minima)
    return comode, minime


def _prima_riga_intestazione(tabella) -> bool:
    """Vero se la prima riga ha uno sfondo tutto suo: è un'intestazione di colonne."""
    colonne = getattr(tabella, "_ncols", 0)
    for comando in getattr(tabella, "_bkgrndcmds", ()):
        try:
            nome, (c0, r0), (c1, r1) = comando[0], comando[1], comando[2]
        except Exception:
            continue
        if nome == "BACKGROUND" and r0 == 0 and r1 == 0 and c0 == 0 and c1 in (-1, colonne - 1):
            return True
    return False


def _e_titolo(elemento) -> bool:
    """Titolo di sezione: creato da :func:`section_heading` oppure un paragrafo in grassetto."""
    if getattr(elemento, "_hub_titolo", False):
        return True
    if not isinstance(elemento, Paragraph):
        return False
    stile = getattr(elemento, "style", None)
    if stile is None or getattr(stile, "name", "") == "nhTableHeader":
        return False
    return str(getattr(stile, "fontName", "")).endswith("Bold")


def prepara_storia(storia: list) -> list:
    """Applica le regole comuni di impaginazione a un elenco di elementi Platypus.

    * tabella con la prima riga colorata e senza ``repeatRows``: l'intestazione
      viene ripetuta a ogni pagina;
    * le righe non si spezzano mai a metà (``splitInRow`` resta spento);
    * tabella corta (fino a :data:`PDF_RIGHE_TABELLA_INTERA` righe): resta intera,
      insieme al suo titolo;
    * tabella lunga: non comincia in fondo alla pagina con meno di tre righe, e
      il titolo che la precede la segue nella pagina nuova;
    * titolo di sezione seguito da altro: mai da solo in fondo alla pagina.

    Ritorna un elenco nuovo; quello ricevuto non viene toccato. Guarda solo il
    primo livello: quello che il chiamante ha già chiuso in un ``KeepTogether``
    resta com'è.
    """
    uscita: list = []
    for elemento in list(storia):
        if not isinstance(elemento, Table):
            uscita.append(elemento)
            continue
        righe = getattr(elemento, "_nrows", 0)
        if not getattr(elemento, "repeatRows", 0) and righe > 2 and _prima_riga_intestazione(elemento):
            elemento.repeatRows = 1
        # Il blocco «titolo + linea + spazio» che precede la tabella la segue.
        inizio = len(uscita)
        while inizio > 0 and isinstance(uscita[inizio - 1], (Spacer, HRFlowable)):
            inizio -= 1
        if inizio > 0 and _e_titolo(uscita[inizio - 1]):
            inizio -= 1
        else:
            inizio = len(uscita)
        testa = uscita[inizio:]
        del uscita[inizio:]
        if uscita and isinstance(uscita[-1], CondPageBreak):
            uscita.pop()  # quello messo dal chiamante: lo sostituisce la regola comune
        if righe <= PDF_RIGHE_TABELLA_INTERA:
            uscita.append(KeepTogether(testa + [elemento]))
        else:
            uscita.append(CondPageBreak((34 if testa else 24) * mm))
            uscita.extend(testa)
            uscita.append(elemento)
    # Titoli non seguiti da una tabella: non restano soli in fondo alla pagina.
    finale: list = []
    for elemento in uscita:
        if getattr(elemento, "_hub_titolo", False) and not (finale and isinstance(finale[-1], CondPageBreak)):
            finale.append(CondPageBreak(22 * mm))
        finale.append(elemento)
    return finale


class HubDocTemplate(SimpleDocTemplate):
    """``SimpleDocTemplate`` che applica :func:`prepara_storia` prima di impaginare."""

    def build(self, flowables, *args, **kwargs):
        try:
            preparata = prepara_storia(flowables)
        except Exception:  # la regola grafica non deve mai impedire di produrre il PDF
            logger.warning("Impaginazione comune dei PDF non applicata", exc_info=True)
            preparata = list(flowables)
        return super().build(preparata, *args, **kwargs)


def make_document(
    buffer,
    *,
    title: str,
    landscape: bool | str = False,
    colonne=None,
    righe=None,
    left_margin: float = 18 * mm,
    right_margin: float = 18 * mm,
    top_margin: float | None = None,
    bottom_margin: float | None = None,
) -> SimpleDocTemplate:
    """Factory di ``SimpleDocTemplate`` con margini coerenti.

    **A4 verticale di default.** ``landscape=True`` forza l'orizzontale (da usare
    solo per i moduli a formato fisso); ``landscape="auto"`` lo sceglie da solo:
    orizzontale solo se le ``colonne`` (numero o intestazioni, con le ``righe``
    se si vuole guardare il contenuto) non stanno in verticale, vedi
    :func:`serve_orizzontale`.

    I margini ``top``/``bottom`` predefiniti riservano spazio all'header e al
    footer disegnati da :func:`header_footer_callback`. Possono essere
    sovrascritti dai chiamanti che disegnano decorazioni aggiuntive (es. la
    legenda RENTRI).

    Il documento ritornato applica da solo le regole comuni sulle tabelle
    (:func:`prepara_storia`).
    """
    if landscape == "auto":
        landscape = serve_orizzontale(colonne, righe, larghezza_utile=A4[0] - left_margin - right_margin)
    pagesize = _landscape(A4) if landscape else A4
    return HubDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=left_margin,
        rightMargin=right_margin,
        topMargin=HEADER_HEIGHT if top_margin is None else top_margin,
        bottomMargin=FOOTER_HEIGHT if bottom_margin is None else bottom_margin,
        title=title,
        author=getattr(settings, "INSTANCE_NAME", "NOVICROM HUB"),
    )


def draw_watermark(canv, *, theme: PdfTheme, page_width: float, page_height: float) -> None:
    """Filigrana del profilo di layout: testo grigio chiaro in diagonale.

    È disegnata con l'intestazione, prima del contenuto della pagina, così
    resta sotto testo e tabelle.
    """
    text = (theme.watermark or "").strip()
    if not text:
        return
    canv.saveState()
    try:
        canv.setFillColor(colors.HexColor("#cbd5e1"))
        if hasattr(canv, "setFillAlpha"):
            canv.setFillAlpha(0.35)
        import math

        from reportlab.pdfbase.pdfmetrics import stringWidth

        text = text.upper()
        angle = 35
        unit = stringWidth(text, "Helvetica-Bold", 1) or 1
        # Il testo ruotato deve stare nell'85% della pagina in entrambe le direzioni.
        size = min(
            96.0,
            0.85 * page_width / (unit * math.cos(math.radians(angle))),
            0.85 * page_height / (unit * math.sin(math.radians(angle))),
        )
        size = max(14.0, size)
        canv.setFont("Helvetica-Bold", size)
        canv.translate(page_width / 2, page_height / 2)
        canv.rotate(angle)
        canv.drawCentredString(0, -size / 3, text)
    finally:
        canv.restoreState()


def draw_canvas_header(
    canv,
    *,
    theme: PdfTheme,
    page_width: float,
    page_height: float,
    left_margin: float,
    right_margin: float,
    title: str,
    subtitle: str = "",
    right_title: str | None = None,
    right_subtitle: str = "",
) -> float:
    """Draw the shared report header on a raw reportlab canvas.

    Returns the suggested Y coordinate where page content can start.
    """
    right = page_width - right_margin
    if theme.watermark:
        draw_watermark(canv, theme=theme, page_width=page_width, page_height=page_height)
    box = 12 * mm
    box_top = page_height - 12 * mm
    box_y = box_top - box
    drawn_logo = False
    if theme.logo_path:
        try:
            canv.drawImage(
                theme.logo_path,
                left_margin,
                box_y,
                width=box,
                height=box,
                preserveAspectRatio=True,
                mask="auto",
                anchor="sw",
            )
            drawn_logo = True
        except Exception:
            logger.warning("Logo PDF non disegnabile: %s", theme.logo_path, exc_info=True)
    if not drawn_logo:
        canv.setFillColor(theme.c_primary())
        canv.roundRect(left_margin, box_y, box, box, 2 * mm, fill=1, stroke=0)
        canv.setFillColor(colors.white)
        canv.setFont("Helvetica-Bold", 11)
        canv.drawCentredString(left_margin + box / 2, box_y + box / 2 - 4, theme.monogram)

    text_x = left_margin + box + 5 * mm
    canv.setFillColor(theme.c_text())
    canv.setFont("Helvetica-Bold", 14)
    canv.drawString(text_x, box_top - 5 * mm, title)
    if subtitle:
        canv.setFillColor(theme.c_muted())
        canv.setFont("Helvetica", 9)
        canv.drawString(text_x, box_top - 9.5 * mm, subtitle)

    canv.setFillColor(theme.c_muted())
    canv.setFont("Helvetica-Bold", 9)
    canv.drawRightString(right, box_top - 5 * mm, right_title or theme.portal_name)
    if right_subtitle and theme.show_generated_at:
        canv.setFont("Helvetica", 8)
        canv.drawRightString(right, box_top - 9.5 * mm, right_subtitle)

    line_y = box_y - 2.5 * mm
    canv.setStrokeColor(theme.c_primary())
    canv.setLineWidth(1.2)
    canv.line(left_margin, line_y, right, line_y)
    return line_y - 6 * mm


def draw_canvas_footer(
    canv,
    *,
    theme: PdfTheme,
    page_width: float,
    left_margin: float,
    right_margin: float,
    baseline_y: float,
    page_number: int | None = None,
    right_text: str = "",
) -> None:
    """Draw the shared report footer on a raw reportlab canvas."""
    right = page_width - right_margin
    canv.setStrokeColor(theme.c_border())
    canv.setLineWidth(0.4)
    canv.line(left_margin, baseline_y + 3 * mm, right, baseline_y + 3 * mm)
    canv.setFillColor(theme.c_muted())
    canv.setFont("Helvetica", 7.5)
    canv.drawString(left_margin, baseline_y, theme.footer_text)
    footer_right = f"Pagina {page_number}" if page_number is not None and theme.show_page_number else right_text
    if footer_right:
        canv.drawRightString(right, baseline_y, footer_right)


def header_footer_callback(theme: PdfTheme, *, title: str, subtitle: str = ""):
    """Ritorna un callback ``onPage`` che disegna header e footer standard.

    Header: logo (se raster disponibile) o monogramma in box ``theme.primary``,
    titolo + sottotitolo a fianco, nome portale e data/ora a destra.
    Footer: linea + nome portale a sinistra, ``Pagina N`` a destra.
    """
    now_str = timezone.localtime().strftime("%d-%m-%Y %H:%M")

    def _draw(canv, doc):
        canv.saveState()
        page_w, page_h = doc.pagesize
        draw_canvas_header(
            canv,
            theme=theme,
            page_width=page_w,
            page_height=page_h,
            left_margin=doc.leftMargin,
            right_margin=doc.rightMargin,
            title=title,
            subtitle=subtitle,
            right_subtitle=now_str,
        )
        draw_canvas_footer(
            canv,
            theme=theme,
            page_width=page_w,
            left_margin=doc.leftMargin,
            right_margin=doc.rightMargin,
            baseline_y=FOOTER_HEIGHT - 4 * mm,
            page_number=doc.page,
        )

        canv.restoreState()

    return _draw


# ---------------------------------------------------------------------------
# Helper contenuto
# ---------------------------------------------------------------------------

def section_heading(text: str, theme: PdfTheme, styles: dict | None = None) -> list:
    """Titolo di sezione + linea divisoria (pattern ripetuto nei report)."""
    styles = styles or build_styles(theme)
    titolo = Paragraph(text, styles["section"])
    titolo._hub_titolo = True  # prepara_storia: non lasciarlo solo in fondo alla pagina
    return [
        titolo,
        HRFlowable(width="100%", thickness=1, color=theme.c_border(), spaceAfter=6),
    ]


def data_table(
    rows: list,
    theme: PdfTheme,
    *,
    col_widths=None,
    header: bool = True,
    repeat_rows: int = 0,
    extra_style: list | None = None,
) -> Table:
    """Tabella dati con stile standard (header colorato + zebra + griglia).

    ``rows`` è una lista di righe già pronte (stringhe o ``Paragraph``). Se
    ``header`` è ``True`` la prima riga è trattata come intestazione su sfondo
    ``theme.primary``. ``extra_style`` permette override locali (es. colori di
    dominio RENTRI per le singole celle).
    """
    # Intestazione ripetuta a ogni pagina; splitInRow=0: una riga non si spezza mai a metà.
    table = Table(rows, colWidths=col_widths, repeatRows=repeat_rows or (1 if header else 0), splitInRow=0)
    style = [
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, theme.c_border()),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style += [
            ("BACKGROUND", (0, 0), (-1, 0), theme.c_primary()),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, theme.c_row_alt()]),
        ]
    else:
        style.append(("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, theme.c_row_alt()]))
    if extra_style:
        style += extra_style
    table.setStyle(TableStyle(style))
    return table
