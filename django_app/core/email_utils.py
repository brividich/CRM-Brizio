"""
Utilità centrali per l'invio email con layout grafico NOVICROM HUB.

Tutte le email del portale devono passare da send_hub_mail() o render_hub_email_html()
per garantire il layout grafico uniforme (core/email/base_email.html).
"""
from __future__ import annotations

import html as _html
import logging
import re as _re
from typing import Sequence

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

logger = logging.getLogger(__name__)


def render_hub_email_html(
    body_content_html: str,
    *,
    title: str = "",
    email_type: str = "Portale",
    badge: str = "",
    section_label: str = "",
    expires_html: str = "",
    cta_buttons: str = "",
    footer_note: str = "",
    preheader: str = "",
    footer_line: str = "",
) -> str:
    """Renderizza il layout grafico base attorno a un frammento HTML.

    ``footer_line``: riga sotto la scheda (vuota = «NOVICROM HUB · Portale interno · Email automatica»).
    """
    return render_to_string("core/email/base_email.html", {
        "email_type": email_type,
        "badge": badge,
        "section_label": section_label,
        "title": title,
        "body_content": mark_safe(body_content_html),
        "expires_html": mark_safe(expires_html),
        "cta_buttons": mark_safe(cta_buttons),
        "footer_note": footer_note,
        "preheader": preheader,
        "footer_line": footer_line,
    })


def text_to_html(text: str) -> str:
    """Converte plain text in un paragrafo HTML sicuro (escape + newline → <br>)."""
    return (
        f'<p style="color:#475569;font-size:15px;line-height:1.7;">'
        f'{_html.escape(text).replace(chr(10), "<br>")}'
        f'</p>'
    )


# ---------------------------------------------------------------------------
# Blocchi-contenuto riusabili per il corpo email (body_html_fragment)
#
# Tutti restituiscono frammenti HTML *email-safe*: solo tabelle + inline style,
# palette del frame NOVICROM HUB, contenuto utente sempre escapato. Da comporre
# e passare a ``send_hub_mail(..., body_html_fragment=...)``. Riproducono lo
# stile delle email di anomalie (card con barra laterale, pill di stato, tabella
# fatti, CTA) senza dipendere da <style>/CSS esterno (non supportato dai client).
# ---------------------------------------------------------------------------

# Toni pill: (background, foreground). Palette coerente col frame.
_BADGE_TONES = {
    "neutral": ("#f1f5f9", "#475569"),
    "info": ("#dbeafe", "#1e40af"),
    "success": ("#dcfce7", "#166534"),
    "warning": ("#fef3c7", "#92400e"),
    "danger": ("#fee2e2", "#991b1b"),
}


def email_badge(text: str, tone: str = "neutral") -> str:
    """Pill di stato inline. ``tone`` in neutral/info/success/warning/danger
    (sconosciuto → neutral). Il testo è escapato."""
    bg, fg = _BADGE_TONES.get(tone, _BADGE_TONES["neutral"])
    return (
        f'<span style="display:inline-block;background:{bg};color:{fg};'
        f'font-size:11px;font-weight:700;border-radius:999px;padding:3px 9px;'
        f'line-height:1.4;">{_html.escape(str(text))}</span>'
    )


def email_facts_table(rows: Sequence[tuple[str, str]]) -> str:
    """Tabella "etichetta → valore" email-safe dentro un box arrotondato.

    ``rows``: sequenza di ``(etichetta, valore)``. Etichette e valori sono
    escapati. Ritorna stringa vuota se non ci sono righe.
    """
    rows = list(rows or [])
    if not rows:
        return ""
    cells = "".join(
        '<tr>'
        '<td style="padding:6px 14px 6px 0;font-size:13px;color:#64748b;'
        'vertical-align:top;white-space:nowrap;">' + _html.escape(str(label)) + '</td>'
        '<td style="padding:6px 0;font-size:14px;color:#182232;font-weight:600;'
        'vertical-align:top;">' + _html.escape(str(value)) + '</td>'
        '</tr>'
        for label, value in rows
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="width:100%;border-collapse:collapse;background:#f8fafc;'
        'border:1px solid #e2e8f0;border-radius:10px;">'
        '<tr><td style="padding:10px 16px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="width:100%;border-collapse:collapse;">' + cells + '</table>'
        '</td></tr></table>'
    )


def email_cta(label: str, url: str, note: str = "") -> str:
    """Bottone CTA coerente col frame + eventuale nota. ``url`` è escapato come
    attributo; ``label`` e ``note`` sono escapati come testo."""
    safe_url = _html.escape(str(url), quote=True)
    note_html = ""
    if note:
        note_html = (
            '<p style="margin:14px 0 0;font-size:12px;color:#94a3b8;'
            'line-height:1.5;word-break:break-all;">' + _html.escape(str(note)) + '</p>'
        )
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" '
        'style="border-collapse:collapse;">'
        '<tr><td style="border-radius:10px;background:#12395f;">'
        f'<a href="{safe_url}" style="display:inline-block;padding:14px 32px;'
        'font-size:15px;font-weight:700;color:#ffffff;text-decoration:none;'
        'border-radius:10px;background:#12395f;mso-padding-alt:14px 32px;">'
        + _html.escape(str(label)) +
        '</a></td></tr></table>' + note_html
    )


def _safe_accent(color: str) -> str:
    """Sanifica il colore della barra laterale (non è contenuto utente, ma
    difendiamo il context CSS): solo hex/nome semplice, altrimenti default."""
    color = str(color or "")
    return color if _re.fullmatch(r"#?[0-9a-zA-Z]{3,20}", color) else "#1f5c91"


def email_item_cards(items: Sequence[dict]) -> str:
    """Elenco di card in stile anomalie (barra laterale colorata + contenuto).

    Ogni ``item`` è un dict con chiavi:
      - ``title`` (obbligatoria)
      - ``subtitle`` (opz.)
      - ``badge`` (opz.): stringa (pill neutra), tupla ``(text, tone)`` o dict
        ``{"text":.., "tone":..}``
      - ``note`` (opz.)
      - ``accent`` (opz.): colore barra laterale (default ``#1f5c91``)
      - ``url`` (opz.): link «Apri nel portale» sotto la card (solo http/https o percorso «/»)
    Titolo/sottotitolo/nota sono escapati. Ritorna "" se la lista è vuota.
    """
    items = list(items or [])
    if not items:
        return ""
    cards = []
    for it in items:
        parts = [
            '<div style="font-size:15px;color:#182232;font-weight:600;'
            'line-height:1.4;">' + _html.escape(str(it.get("title", ""))) + '</div>'
        ]
        subtitle = it.get("subtitle")
        if subtitle:
            parts.append(
                '<div style="margin-top:3px;font-size:13px;color:#64748b;">'
                + _html.escape(str(subtitle)) + '</div>'
            )
        badge = it.get("badge")
        if badge is not None and badge != "":
            if isinstance(badge, (tuple, list)) and len(badge) == 2:
                badge_html = email_badge(badge[0], badge[1])
            elif isinstance(badge, dict):
                badge_html = email_badge(badge.get("text", ""), badge.get("tone", "neutral"))
            else:
                badge_html = email_badge(str(badge), "neutral")
            parts.append('<div style="margin-top:8px;">' + badge_html + '</div>')
        note = it.get("note")
        if note:
            parts.append(
                '<div style="margin-top:8px;font-size:13px;color:#64748b;'
                'font-style:italic;">' + _html.escape(str(note)) + '</div>'
            )
        url = str(it.get("url") or "").strip()
        if url and (url.startswith(("https://", "http://")) or url.startswith("/")):
            parts.append(
                '<div style="margin-top:8px;font-size:13px;"><a href="' + _html.escape(url, quote=True)
                + '" style="color:#1f5c91;font-weight:600;text-decoration:none;">'
                + _html.escape(str(it.get("url_label") or "Apri nel portale")) + ' &rarr;</a></div>'
            )
        accent = _safe_accent(it.get("accent"))
        cards.append(
            '<tr><td style="padding:0 0 10px;">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'style="width:100%;border-collapse:collapse;background:#f8fafc;'
            'border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;">'
            '<tr>'
            f'<td style="width:6px;background:{accent};border-radius:10px 0 0 10px;">&nbsp;</td>'
            '<td style="padding:14px 16px;">' + "".join(parts) + '</td>'
            '</tr></table></td></tr>'
        )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="width:100%;border-collapse:collapse;">' + "".join(cards) + '</table>'
    )


class _MailConImmagini(EmailMultiAlternatives):
    """Mail con immagini dentro il corpo (``<img src="cid:...">``), non come allegati.

    Struttura: mixed[ related[ alternative[testo, html], immagini ], allegati ]. Le immagini ``data:``
    non servono: Outlook e Gmail le bloccano, quelle ``cid:`` invece le mostrano.
    """

    def __init__(self, *args, immagini=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.immagini = list(immagini)

    def _create_alternatives(self, msg):
        msg = super()._create_alternatives(msg)
        if not self.immagini:
            return msg
        from email.mime.image import MIMEImage

        from django.core.mail.message import SafeMIMEMultipart

        related = SafeMIMEMultipart(_subtype="related", encoding=self.encoding)
        related.attach(msg)
        for cid, contenuto, mimetype in self.immagini:
            immagine = MIMEImage(contenuto, _subtype=mimetype.split("/", 1)[-1])
            immagine.add_header("Content-ID", f"<{cid}>")
            immagine.add_header("Content-Disposition", "inline", filename=f"{cid}.{mimetype.split('/', 1)[-1]}")
            related.attach(immagine)
        return related


def send_hub_mail(
    subject: str,
    body_text: str,
    recipients: list[str] | Sequence[str],
    *,
    title: str = "",
    email_type: str = "Portale",
    badge: str = "",
    section_label: str = "",
    body_html_fragment: str = "",
    footer_note: str = "",
    preheader: str = "",
    from_email: str | None = None,
    connection=None,
    attachments: list | None = None,
    cc: list[str] | Sequence[str] | None = None,
    fail_silently: bool = False,
    footer_line: str = "",
    inline_images: list | None = None,
    avviso_scadenza: bool = False,
) -> int:
    """
    Invia una email con layout grafico NOVICROM HUB.

    body_html_fragment: frammento HTML del corpo (senza <html>/<body>).
                        Se omesso, body_text viene convertito automaticamente in HTML.
    attachments: lista opzionale di tuple ``(filename, content, mimetype)`` allegate
                 al messaggio (es. un invito calendario .ics).
    cc: lista opzionale di indirizzi in copia conoscenza.
    inline_images: tuple ``(cid, content, mimetype)`` mostrate nel corpo con ``<img src="cid:<cid>">``
                   dentro ``body_html_fragment`` (es. il QR di un invito), non come allegati.
    avviso_scadenza: promemoria o riepilogo di scadenze: toglie da A e CC chi ha un ruolo
                     del portale «senza avvisi di scadenza» (core.permessi.avvisi_scadenze).
    """
    if not from_email:
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "") or None

    if avviso_scadenza:
        recipients, cc, bloccata = _senza_ruoli_esclusi(subject, recipients, cc, email_type)
        if bloccata:
            return 0

    # Passaggio «Invia mail» del flusso gestito in esecuzione (Automazioni): destinatari
    # aggiunti/tolti, oggetto, testo, mail spenta. Fuori da un flusso non cambia niente.
    try:
        from automazioni.mail_config import personalizza_invio

        regole = personalizza_invio(subject, body_text, body_html_fragment, footer_note, recipients, cc)
    except Exception:
        logger.warning("Regole mail del flusso non applicate", exc_info=True)
        regole = None
    if regole:
        if regole["blocca"]:
            _registra_invio(subject, recipients, cc, email_type, errore=f"Non inviata: {regole['motivo']}.")
            return 0
        subject, body_text = regole["subject"], regole["body_text"]
        body_html_fragment, footer_note = regole["fragment"], regole["footer_note"]
        recipients, cc = regole["recipients"], regole["cc"]

    fragment = body_html_fragment or text_to_html(body_text)
    html_body = render_hub_email_html(
        fragment,
        title=title,
        email_type=email_type,
        badge=badge,
        section_label=section_label,
        footer_note=footer_note,
        footer_line=footer_line,
        preheader=preheader,
    )

    msg = _MailConImmagini(
        subject=subject,
        body=body_text,
        from_email=from_email,
        to=list(recipients),
        cc=list(cc) if cc else None,
        connection=connection,
        immagini=inline_images or (),
    )
    msg.attach_alternative(html_body, "text/html")
    for att in (attachments or []):
        try:
            filename, content, mimetype = att
            msg.attach(filename, content, mimetype)
        except Exception:
            pass
    try:
        inviate = msg.send(fail_silently=fail_silently)
    except Exception as exc:
        _registra_invio(subject, recipients, cc, email_type, errore=str(exc) or type(exc).__name__)
        raise
    _registra_invio(subject, recipients, cc, email_type, errore="" if inviate else "Nessuna mail consegnata al server di posta.")
    return inviate


def _senza_ruoli_esclusi(subject, recipients, cc, email_type: str):
    """Toglie i ruoli «senza avvisi di scadenza»; ``bloccata`` se non resta nessuno in A."""
    from core.permessi.avvisi_scadenze import togli_senza_avvisi

    a, tolti_a = togli_senza_avvisi(recipients)
    copia, tolti_cc = togli_senza_avvisi(cc)
    tolti = tolti_a + tolti_cc
    if tolti:
        logger.info("Avviso di scadenza «%s»: tolti %d destinatari con ruolo senza avvisi", subject, len(tolti))
    if tolti_a and not a:
        _registra_invio(subject, tolti_a, tolti_cc, email_type,
                        errore="Non inviata: i destinatari hanno un ruolo senza avvisi di scadenza.")
        return a, copia, True
    return a, copia, False


def _registra_invio(subject, recipients, cc, email_type: str, *, errore: str = "") -> None:
    """Automazioni → «Mail inviate»: ogni mail del portale, promemoria compresi. Non blocca mai l'invio."""
    try:
        from automazioni.mail_inviate import registra

        registra(origine="hub", destinatari=recipients, copia=cc, oggetto=subject, sorgente=email_type, errore=errore)
    except Exception:
        logger.warning("Mail non scritta nel registro", exc_info=True)


def invia_con_regole_flusso(msg, *, fail_silently: bool = False, avviso_scadenza: bool = False) -> int:
    """Invia un ``EmailMessage`` già costruito applicando il passaggio «Invia mail» del flusso gestito.

    Per le mail che non passano da :func:`send_hub_mail` (assenze, RENTRI, report scadenze, SOC):
    dentro un flusso valgono A/CC aggiunti, esclusi, oggetto, testo prima/nota e mail spenta;
    fuori da un flusso è un normale ``msg.send``. Ritorna 0 se una regola ferma la mail.
    ``avviso_scadenza`` come in :func:`send_hub_mail`.
    """
    import re
    from html import escape

    if avviso_scadenza:
        msg.to, msg.cc, bloccata = _senza_ruoli_esclusi(msg.subject, list(msg.to or []), list(msg.cc or []), "Scadenze")
        if bloccata:
            return 0

    try:
        from automazioni.mail_config import personalizza_invio

        regole = personalizza_invio(msg.subject, "", "", "", list(msg.to or []), list(msg.cc or []))
    except Exception:
        logger.warning("Regole mail del flusso non applicate", exc_info=True)
        regole = None
    if regole:
        if regole["blocca"]:
            _registra_invio(msg.subject, msg.to, msg.cc, "Flusso", errore=f"Non inviata: {regole['motivo']}.")
            return 0
        msg.subject, msg.to, msg.cc = regole["subject"], list(regole["recipients"]), list(regole["cc"])
        intro, footer = (regole["intro"], regole["footer"]) if regole["testo_applicato"] else ("", "")
        if intro or footer:
            msg.body = "\n\n".join(x for x in (intro, msg.body, footer) if x)
            p_intro = "".join(f"<p style='margin:0 0 12px'>{escape(r)}</p>" for r in intro.splitlines() if r.strip())
            p_footer = "".join(f"<p style='margin:12px 0 0;color:#64748b'>{escape(r)}</p>" for r in footer.splitlines() if r.strip())
            alternative = list(getattr(msg, "alternatives", []) or [])
            if alternative:
                msg.alternatives = []
                for contenuto, tipo in alternative:
                    if tipo == "text/html" and isinstance(contenuto, str):
                        m = re.search(r"<body[^>]*>", contenuto, flags=re.I)
                        contenuto = (contenuto[:m.end()] + p_intro + contenuto[m.end():]) if m else p_intro + contenuto
                        i = contenuto.lower().rfind("</body>")
                        contenuto = (contenuto[:i] + p_footer + contenuto[i:]) if i != -1 else contenuto + p_footer
                    msg.attach_alternative(contenuto, tipo)
    return msg.send(fail_silently=fail_silently)
