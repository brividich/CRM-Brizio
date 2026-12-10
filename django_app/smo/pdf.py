"""PDF della SMO con l'impaginazione del MOD.003 cartaceo (Rev. 3), compilato dai dati del portale.

Stesse sezioni e stesso ordine del modulo: intestazione, articolo, tipologia modifica con le caselle, descrizione,
firma redattore, firma esecutore, metodo di controllo, firma CQU. In più il numero SMO e, sotto ogni firma, la nota
«firmato nel portale» con data e ora.
"""
from __future__ import annotations

import os
from functools import lru_cache
from io import BytesIO

from django.utils import timezone
from reportlab.lib.colors import HexColor, black
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph
from reportlab.pdfgen import canvas

from .models import SchedaModifica as SMO

GRIGIO = HexColor("#555555")
_ST = ParagraphStyle("smo", fontName="Helvetica", fontSize=9.5, leading=12)
# Helvetica (WinAnsi) ha Ø ± ° ma non i simboli di tolleranza geometrica (⊥ ∥ ⌖ ◎ …): quelli si stampano con un font
# che li contiene. Segoe UI Symbol c'è su ogni Windows (server del portale); DejaVu per Linux.
_FONT_SIMBOLI_CANDIDATI = (
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguisym.ttf"),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


@lru_cache(maxsize=1)
def font_simboli() -> str:
    """Nome del font registrato per i simboli, '' se non ce n'è nessuno (i simboli restano in Helvetica)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for path in _FONT_SIMBOLI_CANDIDATI:
        if os.path.isfile(path):
            try:
                pdfmetrics.registerFont(TTFont("SMOSimboli", path))
                return "SMOSimboli"
            except Exception:
                continue
    return ""


def _fuori_helvetica(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


def _con_simboli(testo: str) -> str:
    """Testo già escapato per Paragraph: i caratteri che Helvetica non ha vanno nel font dei simboli."""
    font = font_simboli()
    if not font:
        return testo
    return "".join(f'<font name="{font}">{ch}</font>' if _fuori_helvetica(ch) else ch for ch in testo)


def _scrivi(c, x, y, testo: str, font: str, size: float):
    """``drawString`` che stampa anche i simboli fuori da Helvetica (denominazione, articolo)."""
    simboli = font_simboli()
    for ch in testo:
        f = simboli if simboli and _fuori_helvetica(ch) else font
        c.setFont(f, size)
        c.drawString(x, y, ch)
        x += c.stringWidth(ch, f, size)
    c.setFont(font, size)


def _dt(v) -> str:
    return timezone.localtime(v).strftime("%d/%m/%Y %H:%M") if v else ""


def _testo(c, x, y, w, testo, max_h):
    """Paragrafo a capo automatico dentro ``w``; ritorna l'altezza usata (al massimo ``max_h``)."""
    testo = testo or ""

    def par(t):
        t = t.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br/>")
        return Paragraph(_con_simboli(t) or "—", _ST)

    p = par(testo)
    _w, h = p.wrap(w, max_h)
    if h > max_h:
        p = par(testo[: int(len(testo) * max_h / h) - 3] + "…")
        _w, h = p.wrap(w, max_h)
    p.drawOn(c, x, y - h)
    return h


def _casella(c, x, y, spuntata: bool):
    c.rect(x, y - 1.2 * mm, 3.2 * mm, 3.2 * mm)
    if spuntata:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(x + 0.55 * mm, y - 0.6 * mm, "X")


def _riga(c, x, y, etichetta, valore, w, spunta=None, max_h=14 * mm):
    """Voce del modulo: casella + etichetta in grassetto + valore. Ritorna la y sotto la voce."""
    if spunta is not None:
        _casella(c, x, y, spunta)
        xe = x + 5 * mm
    else:
        xe = x
    c.setFont("Helvetica-Bold", 10)
    c.drawString(xe, y, etichetta)
    xv = xe + c.stringWidth(etichetta, "Helvetica-Bold", 10) + 3 * mm
    h = _testo(c, xv, y + 3.2 * mm, x + w - xv, valore, max_h)
    return y - max(h, 5 * mm) - 3 * mm


def _immagine(c, campo, x, y, max_w, max_h) -> float:
    """Disegna l'immagine di firma/timbro in alto a sinistra (x, y); ritorna la larghezza usata (0 se manca)."""
    if not campo:
        return 0
    try:
        from reportlab.lib.utils import ImageReader

        with campo.open("rb") as fh:
            img = ImageReader(BytesIO(fh.read()))
        iw, ih = img.getSize()
        scala = min(max_w / iw, max_h / ih)
        c.drawImage(img, x, y - ih * scala, iw * scala, ih * scala, mask="auto")
        return iw * scala
    except Exception:
        return 0


def _box_firma(c, x, y, w, etichetta, firma, quando, nome=""):
    """Casella firma come sul modulo; con la firma del portale: immagini del Registro timbri, nome, ruolo e codice."""
    h = 15 * mm
    c.rect(x, y - h, w, h)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x + 3 * mm, y - 6 * mm, "Data")
    c.setFont("Helvetica", 10)
    c.drawString(x + 14 * mm, y - 6 * mm, timezone.localtime(quando).strftime("%d/%m/%Y") if quando else "")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x + 44 * mm, y - 6 * mm, f"Firma / Timbro {etichetta}")
    nome = (firma.nome_firmatario if firma else nome) or ""
    c.setFont("Helvetica", 9)
    c.drawString(x + 44 * mm, y - 10.5 * mm, nome[:40])
    if firma or quando:
        c.setFont("Helvetica-Oblique", 7)
        c.setFillColor(GRIGIO)
        dettagli = [f"firmato nel portale il {_dt(firma.firmata_il if firma else quando)}"]
        if firma and firma.ruolo_etichetta:
            dettagli.append(firma.ruolo_etichetta)
        if firma and firma.codice_timbro:
            dettagli.append(f"timbro {firma.codice_timbro}")
        c.drawString(x + 44 * mm, y - 13.5 * mm, " · ".join(dettagli)[:95])
        c.setFillColor(black)
    if firma:
        dx = x + w - 2 * mm
        for campo in (firma.immagine_firma, firma.immagine_timbro):
            if campo:
                usata = _immagine(c, campo, dx - 30 * mm, y - 1.5 * mm, 30 * mm, 12 * mm)
                dx -= (usata + 2 * mm) if usata else 0
    return y - h - 4 * mm

def render(smo: SMO) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"{smo.numero} - Scheda Modifica Lavorazioni")
    W, H = A4
    L, R = 18 * mm, W - 18 * mm
    w = R - L
    y = H - 20 * mm

    # Intestazione: titolo + riquadro redattore (come il modulo) + numero SMO
    c.setFont("Helvetica-Bold", 15)
    c.drawString(L, y, "SCHEDA MODIFICA LAVORAZIONI - SMO")
    c.rect(L + 112 * mm, y - 9 * mm, w - 112 * mm, 15 * mm)
    c.setFont("Helvetica", 10)
    c.drawString(L + 114 * mm, y + 1 * mm, f"N° {smo.numero}")
    c.drawString(L + 114 * mm, y - 6 * mm, f"Redattore  {smo.nome_redattore}")
    y -= 17 * mm

    c.rect(L, y - 11 * mm, w, 11 * mm)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(L + 3 * mm, y - 7 * mm, "Articolo")
    c.setFont("Helvetica", 10)
    c.drawString(L + 21 * mm, y - 7 * mm, smo.pn[:30])
    c.setFont("Helvetica-Bold", 10)
    c.drawString(L + 80 * mm, y - 7 * mm, "Denominazione")
    c.setFont("Helvetica", 10)
    _scrivi(c, L + 108 * mm, y - 7 * mm, (smo.denominazione or "")[:28], "Helvetica", 10)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(R - 26 * mm, y - 7 * mm, "ESP")
    c.setFont("Helvetica", 10)
    c.drawString(R - 17 * mm, y - 7 * mm, (smo.esponente or "")[:6])
    y -= 17 * mm

    c.rect(L + 30 * mm, y - 10 * mm, w - 60 * mm, 10 * mm)
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(L + w / 2, y - 6.3 * mm, "TIPOLOGIA MODIFICA")
    y -= 17 * mm

    origine = smo.get_origine_display()
    if smo.nc_id:
        origine += f" · NC {smo.nc.protocollo}"
    y = _riga(c, L, y, "Motivazione Modifica", f"{smo.motivazione}\n(origine: {origine})", w, spunta=True, max_h=20 * mm)
    attr = ", ".join(p for p in [smo.attrezzatura.codice if smo.attrezzatura_id else "", smo.utensili] if p)
    y = _riga(c, L, y, "Attrezzatura / Utensili", attr, w, spunta=smo.mod_attrezzatura, max_h=9 * mm)
    from .programmi import MAX_NEL_MODULO

    progs = smo.elenco_programmi
    allegato = len(progs) > MAX_NEL_MODULO
    if len(progs) > 1 and not allegato:
        prog = "\n".join(_testo_programma(p.programma, p.revisione_prima, p.revisione_dopo, p.programma_origine)
                         for p in progs)
    elif allegato:
        prog = f"{len(progs)} programmi: vedi allegato (pagina 2)"
    else:
        prog = _testo_programma(smo.programma, smo.revisione_prima, smo.revisione_dopo, smo.programma_origine)
    if smo.macchina:
        prog += f"  · macchina {smo.macchina}"
    y = _riga(c, L, y, "Programma", prog, w, spunta=smo.mod_programma,
              max_h=(5 * min(len(progs), MAX_NEL_MODULO) + 4) * mm if len(progs) > 1 and not allegato else 9 * mm)
    y = _riga(c, L, y, "Ciclo – n° Fasi", smo.ciclo_fasi, w, spunta=smo.mod_ciclo, max_h=9 * mm)
    nomi = ", ".join(a.nome for a in smo.allegati.all())
    y = _riga(c, L, y, "Allegati", nomi, w, spunta=bool(nomi), max_h=9 * mm)
    y = _riga(c, L, y, "Note", smo.note, w, spunta=bool(smo.note), max_h=9 * mm)
    descr = smo.descrizione
    if smo.esito_esecuzione:
        descr += f"\nEseguito: {smo.esito_esecuzione}"
    y = _riga(c, L, y, "Descrizione Modifica", descr, w, spunta=True, max_h=26 * mm)

    from .firme import ultime

    firme = ultime(smo)
    y = _box_firma(c, L, y, w, "Redattore", firme.get("REDATTORE"), smo.emessa_il, smo.nome_redattore if smo.emessa_il else "")
    y = _box_firma(c, L, y, w, "Esecutore", firme.get("ESECUTORE"), smo.eseguita_il,
                   smo.nome_eseguita_da if smo.eseguita_il else "")
    y -= 2 * mm
    metodo = smo.metodo_controllo
    if smo.note_verifica and smo.esito_verifica:
        metodo += f"\nEsito CQU ({smo.get_esito_verifica_display().lower()}): {smo.note_verifica}"
    y = _riga(c, L, y, "Metodo Controllo", metodo, w, spunta=bool(smo.metodo_controllo), max_h=22 * mm)
    _box_firma(c, L, y, w, "CQU", firme.get("CQU"), smo.verificata_il if smo.stato == SMO.Stato.CHIUSA else None,
               smo.nome_verificata_da if smo.stato == SMO.Stato.CHIUSA else "")

    c.setFont("Helvetica", 7.5)
    c.drawString(L, 12 * mm, "Costruzioni Novicrom srl MOD. 003 – SMO – Rev. 3 · compilato dal portale NOVICROM HUB")
    stato = smo.get_stato_display().upper()
    c.drawRightString(R, 12 * mm, f"Stato: {stato} · stampato il {timezone.localtime().strftime('%d/%m/%Y %H:%M')}")
    if smo.stato == SMO.Stato.ANNULLATA:
        c.saveState()
        c.setFont("Helvetica-Bold", 60)
        c.setFillColor(HexColor("#cc0000"))
        c.translate(W / 2, H / 2)
        c.rotate(35)
        c.setFillAlpha(0.18)
        c.drawCentredString(0, 0, "ANNULLATA")
        c.restoreState()
    c.showPage()
    if allegato:
        _allegato_programmi(c, smo, progs)
    c.save()
    return buf.getvalue()


def _testo_programma(nome, rev_prima, rev_dopo, origine) -> str:
    t = nome or ""
    if rev_prima or rev_dopo:
        t += f"  (rev. {rev_prima or '?'} → {rev_dopo or '?'})"
    if origine:
        t += f"  · da programma {origine}"
    return t


def _allegato_programmi(c, smo: SMO, progs) -> None:
    """Pagina 2 (e seguenti) del MOD.003 quando i programmi non stanno nella riga «Programma»: un programma per
    riga con le revisioni; intestazione ripetuta a ogni pagina, nessuna riga spezzata."""
    W, H = A4
    L, R = 18 * mm, W - 18 * mm
    colonne = [(L, "N°"), (L + 10 * mm, "Programma"), (L + 92 * mm, "Rev. prima"), (L + 114 * mm, "Rev. dopo"),
               (L + 136 * mm, "Nasce da")]
    pagina, i = 2, 0
    while i < len(progs):
        y = H - 20 * mm
        c.setFont("Helvetica-Bold", 13)
        c.drawString(L, y, f"{smo.numero} · Programmi della modifica (allegato al MOD.003)")
        c.setFont("Helvetica", 9)
        c.drawString(L, y - 6 * mm, f"Articolo {smo.pn} · {len(progs)} programmi · pagina {pagina}")
        y -= 16 * mm
        c.setFont("Helvetica-Bold", 9)
        for x, t in colonne:
            c.drawString(x, y, t)
        c.line(L, y - 2 * mm, R, y - 2 * mm)
        y -= 7 * mm
        c.setFont("Helvetica", 9)
        while i < len(progs) and y > 22 * mm:
            p = progs[i]
            valori = [str(i + 1), p.programma, p.revisione_prima or "—", p.revisione_dopo or "—", p.programma_origine or ""]
            for (x, _), v, lung in zip(colonne, valori, (4, 44, 10, 10, 28)):
                _scrivi(c, x, y, v[:lung], "Helvetica", 9)
            c.setStrokeColor(HexColor("#dddddd"))
            c.line(L, y - 2 * mm, R, y - 2 * mm)
            c.setStrokeColor(black)
            y -= 6.5 * mm
            i += 1
        c.setFont("Helvetica", 7.5)
        c.drawString(L, 12 * mm, "Costruzioni Novicrom srl MOD. 003 – SMO – Rev. 3 · allegato: programmi della modifica")
        c.showPage()
        pagina += 1
