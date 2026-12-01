"""Mail del mattino «Formazione del giorno» per l'amministrazione.

Parte nei giorni lavorativi (calendario di Assenze) dal flusso pianificato ``formazione_giorno``:
periodo = dall'ultimo giorno lavorativo a ieri, righe come la pagina, Excel in allegato, link
alla pagina. Divisa per esito (superati, non superati, iniziati) più «da richiamare» (test non
superato nei 7 giorni precedenti e non ancora ripassato). Destinatari: solo l'elenco del flusso (Automazioni › Task pianificati), nessun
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


def _tabella(righe, intestazioni, celle_fn, tono_fn=None) -> str:
    th = "".join(f"<th style='padding:6px 8px'>{h}</th>" for h in intestazioni)
    corpo = []
    for r in righe:
        celle = celle_fn(r)
        ultima = celle.pop()
        colore = _TONO.get(tono_fn(r), "#475569") if tono_fn else "#475569"
        corpo.append("<tr style='border-top:1px solid #e2e8f0'>"
                     + "".join(f"<td style='padding:6px 8px'>{escape(str(c))}</td>" for c in celle)
                     + f"<td style='padding:6px 8px;color:{colore};font-weight:600'>{escape(str(ultima))}</td></tr>")
    return ("<table style='width:100%;border-collapse:collapse;font-size:13px'>"
            f"<thead><tr style='background:#f1f5f9;text-align:left'>{th}</tr></thead><tbody>"
            + "".join(corpo) + "</tbody></table>")


def _esito(r) -> str:
    return r.esito_label + (f" {r.punteggio_label}" if r.punteggio_label else "")


def oggetto_mail(num: dict, periodo: str) -> str:
    if not num["righe"]:
        return f"[FORMAZIONE] Nessuna formazione - {periodo}"
    def n(k, uno, molti):
        return f"{num[k]} {uno if num[k] == 1 else molti}"
    pezzi = [n("superati", "superato", "superati")]
    if num["non_superati"]:
        pezzi.append(n("non_superati", "non superato", "non superati"))
    if num["iniziati"]:
        pezzi.append(n("iniziati", "iniziato", "iniziati"))
    return f"[FORMAZIONE] {', '.join(pezzi)} - {periodo}"


def componi(dal, al, righe: list, richiami: list | None = None) -> tuple[str, str, str]:
    richiami = richiami or []
    num = fg.riepilogo(righe)
    periodo = fg.etichetta_periodo(dal, al)
    oggetto = oggetto_mail(num, periodo)
    link = _link(dal, al)
    piu_giorni = dal != al
    testo = [f"NOVICROM HUB - Formazione del giorno ({periodo})", "=" * 60, ""]
    html = []
    if not righe:
        testo.append("Nessuna partecipazione a corsi nel periodo.")
        html.append("<p style='margin:0 0 12px;color:#475569'>Nessuna partecipazione a corsi nel periodo.</p>")
    else:
        sintesi = (f"{num['superati']} superati o completati, {num['non_superati']} non superati, "
                   f"{num['iniziati']} {'iniziato e non finito' if num['iniziati'] == 1 else 'iniziati e non finiti'} "
                   f"({num['persone']} {'persona' if num['persone'] == 1 else 'persone'}, "
                   f"{num['corsi']} {'corso' if num['corsi'] == 1 else 'corsi'})"
                   + (f"; {num['da_abbinare']} dal link pubblico da abbinare" if num["da_abbinare"] else "") + ".")
        testo += [sintesi]
        html.append(f"<p style='margin:0 0 12px;color:#182232;font-size:15px'>{escape(sintesi)}</p>")
        for gr in fg.per_gruppo(righe):
            titolo = f"{gr['titolo']} ({len(gr['righe'])})"
            testo += ["", titolo, "-" * len(titolo)]
            colore = {"superati": "#15803d", "non_superati": "#b91c1c"}.get(gr["chiave"], "#475569")
            html.append(f"<h3 style='margin:16px 0 6px;font-size:15px;color:{colore}'>{escape(titolo)}</h3>")
            if gr["chiave"] == "iniziati":
                # compatti: chi ha solo aperto il corso non serve in tabella
                voci = [f"{r.nome} ({r.corso_titolo or '-'}" + (f", {r.giorno:%d-%m}" if piu_giorni else "") + ")"
                        for r in gr["righe"]]
                testo.append("  " + "; ".join(voci))
                html.append(f"<p style='margin:0;color:#475569;font-size:13px'>{escape('; '.join(voci))}</p>")
                continue
            for r in gr["righe"]:
                testo.append("  " + (f"{r.giorno:%d-%m} " if piu_giorni else "")
                             + f"{r.nome} ({r.reparto or '-'}) - {r.corso_titolo} - {_esito(r)} - {r.canale_label}"
                             + (f" ({r.nota})" if r.nota else ""))
            intest = (["Giorno"] if piu_giorni else []) + ["Persona", "Reparto", "Corso", "Come", "Esito"]
            html.append(_tabella(
                gr["righe"], intest,
                lambda r: ([f"{r.giorno:%d-%m}"] if piu_giorni else [])
                + [r.nome + (" (da abbinare)" if r.abbina_url else ""), r.reparto or "—", r.corso_titolo or "—",
                   r.canale_label, _esito(r)],
                lambda r: r.tono))
    if richiami:
        titolo = (f"Da richiamare ({len(richiami)}): test non superato nei {fg.GIORNI_RICHIAMO} giorni "
                  "precedenti e non ancora ripassato")
        testo += ["", titolo, "-" * len(titolo)]
        html.append(f"<h3 style='margin:18px 0 6px;font-size:15px;color:#b45309'>{escape(titolo)}</h3>")
        for r in richiami:
            testo.append(f"  {r.nome} ({r.reparto or '-'}) - {r.corso_titolo} - ultimo {r.giorno:%d-%m}, "
                         f"{r.tentativi} {'tentativo' if r.tentativi == 1 else 'tentativi'}" + (f", migliore {r.punteggio_label}" if r.punteggio_label else ""))
        html.append(_tabella(
            richiami, ["Persona", "Reparto", "Corso", "Ultimo tentativo", "Tentativi"],
            lambda r: [r.nome, r.reparto or "—", r.corso_titolo or "—", f"{r.giorno:%d-%m-%Y}",
                       f"{r.tentativi}" + (f" (migliore {r.punteggio_label})" if r.punteggio_label else "")],
            lambda r: "warning"))
    nota = ("Una riga per persona, corso e giorno, da qualunque strada (portale, link pubblico, lezione online); "
            "l'aula solo per i corsi con «Presenze in aula nel riepilogo per l'amministrazione».")
    testo += ["", nota, f"Pagina: {link}"]
    html.append(f"<p style='margin:14px 0 6px;color:#64748b;font-size:12px'>{escape(nota)}"
                + (" In allegato il dettaglio in Excel." if righe else "") + "</p>")
    html.append(f"<p style='margin:0'><a href='{escape(link)}'>Apri «Formazione del giorno» nel portale</a></p>")
    return oggetto, "\n".join(testo), "".join(html)


def _excel(dal, al, righe) -> bytes:
    from core.excel_export import build_xlsx_bytes

    return build_xlsx_bytes(
        columns=fg.COLONNE_EXCEL, rows=[fg.riga_excel(r) for r in righe],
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
    try:
        richiami = fg.da_richiamare(oggi)
    except Exception:  # noqa: BLE001
        logger.exception("formazione_giorno: elenco da richiamare non calcolato")
        richiami = []
    oggetto, testo, frammento = componi(dal, al, righe, richiami)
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
