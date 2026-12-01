"""Mail del mattino «Formazione del giorno» per l'amministrazione.

Parte nei giorni lavorativi (calendario di Assenze) dal flusso pianificato ``formazione_giorno``:
periodo = dall'ultimo giorno lavorativo a ieri, righe come la pagina, Excel in allegato, link
alla pagina. Destinatari: solo l'elenco del flusso (Automazioni › Task pianificati), nessun
ripiego sugli amministratori. Parte anche con zero partecipazioni («nessuna formazione»), così
chi la riceve sa che il controllo è stato fatto.
"""
from __future__ import annotations

import logging
from html import escape

from django.urls import reverse
from django.utils import timezone

from . import formazione_giorno as fg

logger = logging.getLogger(__name__)

TASK_NAME = "formazione_giorno"
CHIAVE_DESTINATARI = "formazione_giorno_emails"
_TONO = {"success": "#15803d", "danger": "#b91c1c", "warning": "#b45309", "neutral": "#475569"}


def destinatari() -> list[str]:
    from core.models import SiteConfig
    from core.reminder_recipients import split_emails

    return split_emails(SiteConfig.get(CHIAVE_DESTINATARI, ""))


def oggi_lavorativo(oggi) -> bool:
    try:
        from assenze.hr import calendario

        return calendario(oggi, oggi).lavorativo(oggi)
    except Exception:  # noqa: BLE001
        return oggi.weekday() < 5


def _link(dal, al) -> str:
    from core.accounts.portal_links import portal_link

    return portal_link(reverse("anagrafica:formazione_giorno") + f"?dal={dal:%Y-%m-%d}&al={al:%Y-%m-%d}")


def componi(dal, al, righe: list) -> tuple[str, str, str]:
    num = fg.riepilogo(righe)
    periodo = fg.etichetta_periodo(dal, al)
    oggetto = (f"[FORMAZIONE] {num['persone']} persone in formazione - {periodo}" if righe
               else f"[FORMAZIONE] Nessuna formazione - {periodo}")
    link = _link(dal, al)
    testo = [f"NOVICROM HUB - Formazione del giorno ({periodo})", "=" * 60, ""]
    html = []
    if not righe:
        testo.append("Nessuna partecipazione a corsi nel periodo.")
        html.append("<p style='margin:0 0 12px;color:#475569'>Nessuna partecipazione a corsi nel periodo.</p>")
    else:
        sintesi = (f"{num['persone']} persone, {num['corsi']} corsi, {num['completati']} completati o test superati"
                   + (f", {num['non_superati']} test non superati" if num["non_superati"] else "")
                   + (f", {num['da_abbinare']} dal link aperto da abbinare" if num["da_abbinare"] else "") + ".")
        testo += [sintesi, ""]
        html.append(f"<p style='margin:0 0 12px;color:#182232;font-size:15px'>{escape(sintesi)}</p>")
        giorno = None
        for r in righe:
            if r.giorno != giorno:
                if giorno is not None:
                    html.append("</tbody></table>")
                giorno = r.giorno
                titolo = f"{r.giorno:%d-%m-%Y}"
                testo += ["", titolo, "-" * len(titolo)]
                html.append(
                    f"<h3 style='margin:16px 0 6px;font-size:15px;color:#182232'>{escape(titolo)}</h3>"
                    "<table style='width:100%;border-collapse:collapse;font-size:13px'>"
                    "<thead><tr style='background:#f1f5f9;text-align:left'>"
                    + "".join(f"<th style='padding:6px 8px'>{h}</th>"
                              for h in ("Persona", "Reparto", "Corso", "Come", "Orario", "Esito")) +
                    "</tr></thead><tbody>")
            testo.append(f"  {r.nome} ({r.reparto or '-'}) - {r.corso_titolo} - {r.canale_label}"
                         + (f" {r.orario}" if r.orario else "") + f" - {r.esito_label}"
                         + (f" ({r.nota})" if r.nota else ""))
            celle = [r.nome, r.reparto or "—", r.corso_titolo or "—", r.canale_label, r.orario or "—"]
            html.append("<tr style='border-top:1px solid #e2e8f0'>"
                        + "".join(f"<td style='padding:6px 8px'>{escape(c)}</td>" for c in celle)
                        + f"<td style='padding:6px 8px;color:{_TONO.get(r.tono, '#475569')};font-weight:600'>"
                        + escape(r.esito_label) + "</td></tr>")
        html.append("</tbody></table>")
    nota = ("Corsi online, link aperto e lezioni online ci sono sempre; l'aula solo per i corsi con "
            "«Presenze in aula nel riepilogo per l'amministrazione».")
    testo += ["", nota, f"Pagina: {link}"]
    html.append(f"<p style='margin:14px 0 6px;color:#64748b;font-size:12px'>{escape(nota)}"
                + (" In allegato il dettaglio in Excel." if righe else "") + "</p>")
    html.append(f"<p style='margin:0'><a href='{escape(link)}'>Apri «Formazione del giorno» nel portale</a></p>")
    return oggetto, "\n".join(testo), "".join(html)


def _excel(dal, al, righe) -> bytes:
    from core.excel_export import build_xlsx_bytes

    return build_xlsx_bytes(
        columns=["Giorno", "Persona", "Reparto", "Corso", "Come", "Orario", "Minuti", "Esito", "Note"],
        rows=[[f"{r.giorno:%d-%m-%Y}", r.nome, r.reparto, f"{r.corso_codice} {r.corso_titolo}".strip(),
               r.canale_label, r.orario, r.minuti if r.minuti is not None else "", r.esito_label, r.nota]
              for r in righe],
        sheet_title="Formazione del giorno", title="Formazione del giorno",
        subtitle=fg.etichetta_periodo(dal, al),
    )


def invia(oggi=None, *, dry_run: bool = False, forza: bool = False, override: list[str] | None = None) -> dict:
    """Compone e invia la mail. ``forza`` la manda anche in un giorno non lavorativo."""
    oggi = oggi or timezone.localdate()
    if not forza and not oggi_lavorativo(oggi):
        return {"inviata": False, "motivo": "giorno non lavorativo"}
    dal, al = fg.periodo_predefinito(oggi)
    righe = fg.partecipazioni(dal, al)
    oggetto, testo, frammento = componi(dal, al, righe)
    elenco = list(override or destinatari())
    esito = {"inviata": False, "dal": dal, "al": al, "righe": len(righe), "destinatari": elenco,
             "oggetto": oggetto, "testo": testo}
    if dry_run:
        return {**esito, "motivo": "prova"}
    if not elenco:
        logger.info("formazione_giorno: mail non inviata, nessun destinatario configurato")
        return {**esito, "motivo": "nessun destinatario"}
    from automazioni.mail_config import apply_mail_overrides
    from core.email_utils import send_hub_mail

    oggetto, testo, frammento, nota = apply_mail_overrides(TASK_NAME, subject=oggetto, body_text=testo,
                                                           fragment=frammento)
    allegati = []
    if righe:
        allegati.append((f"formazione_{dal:%Y%m%d}_{al:%Y%m%d}.xlsx", _excel(dal, al, righe),
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    send_hub_mail(oggetto, testo, elenco, email_type="Anagrafica HR", section_label="Formazione del giorno",
                  body_html_fragment=frammento, footer_note=nota, attachments=allegati, fail_silently=False)
    logger.info("formazione_giorno: mail inviata a %d destinatari (%d righe)", len(elenco), len(righe))
    return {**esito, "inviata": True}
