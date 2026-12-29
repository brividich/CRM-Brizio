"""MOD.128 — rapporto PDF della verifica di qualifica di una macchina (contenuti del MOD.161)."""
from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape


def _d(valore) -> str:
    return valore.strftime("%d/%m/%Y") if valore else "—"


def pdf_verifica(ver) -> tuple[bytes, str]:
    """``(contenuto, nome file)``: macchina, strumento, misure con scostamento, esito e firme."""
    from reportlab.platypus import Paragraph, Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    qm = ver.qualifica
    asset, processo = qm.asset, qm.processo
    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    buf = io.BytesIO()
    titolo = "Verifica di qualifica macchina"
    doc = make_document(buf, title=titolo)
    larghezza = doc.pagesize[0] - doc.leftMargin - doc.rightMargin

    def tabella(righe, pesi, header=True):
        celle = [[Paragraph(escape(str(v)), styles["table_header" if header and n == 0 else "cell"]) for v in riga]
                 for n, riga in enumerate(righe)]
        return data_table(celle, theme, col_widths=[larghezza * p for p in pesi], header=header,
                          repeat_rows=1 if header else 0)

    elementi = section_heading("Macchina e verifica", theme, styles)
    elementi.append(tabella([
        ["Processo", processo.nome], ["Macchina", f"{asset.asset_tag} — {asset.name}"],
        ["Matricola", asset.serial_number or "—"], ["Tipo di verifica", ver.get_tipo_display()],
        ["Data", _d(ver.data)], ["Eseguita da", ver.eseguita_da or "—"],
        ["Strumento", ver.strumento or "—"], ["Certificato di taratura", ver.strumento_certificato or "—"],
        ["Taratura valida fino al", _d(ver.strumento_scadenza)],
        ["Esito", ver.get_esito_display()],
    ], [0.3, 0.7], header=False))
    elementi.append(Spacer(1, 10))
    elementi += section_heading("Misure", theme, styles)
    misure = list(ver.misure.all())
    if misure:
        elementi.append(tabella(
            [["Voce", "Criterio", "Nominale", "Misurato", "Scostamento", "Esito"]]
            + [[m.nome, m.criterio, m.nominale_txt, m.misurato_txt, m.scostamento_txt,
                "Conforme" if m.conforme else "Non conforme"] for m in misure],
            [0.27, 0.19, 0.14, 0.14, 0.13, 0.13]))
    else:
        elementi.append(Paragraph("Misure riportate nel rapporto firmato allegato alla verifica.", styles["body"]))
    if ver.note:
        elementi.append(Spacer(1, 8))
        elementi.append(Paragraph("Note: " + escape(ver.note).replace("\n", "<br/>"), styles["body"]))
    elementi.append(Spacer(1, 26))
    elementi.append(Paragraph("Eseguito da (firma): __________________________"
                              "&nbsp;&nbsp;&nbsp;&nbsp;Qualità (firma): __________________________", styles["body"]))
    draw = header_footer_callback(theme, title=titolo.upper(),
                                  subtitle=f"{asset.asset_tag} · {processo.nome} · {_d(ver.data)}")
    doc.build(elementi, onFirstPage=draw, onLaterPages=draw)
    tag = re.sub(r"[^A-Za-z0-9_-]+", "-", asset.asset_tag or str(asset.pk)).strip("-")
    return buf.getvalue(), f"verifica-{tag}-{ver.data:%Y%m%d}.pdf"
