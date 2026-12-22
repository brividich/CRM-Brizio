"""Servizio per invio email di azione anomalie con token sicuro monouso.

Uso:
    from anomalie.mail_action_service import build_anomalie_action_email, send_anomalie_action_email

    token = send_anomalie_action_email(
        recipient_user=request.user,          # o None se non disponibile
        recipient_email="cc@esempio.it",
        recipient_display="Mario Rossi",
        recipient_legacy_user_id=42,
        op_id="OP-2026-001",
        op_nominativo="Lavorazione flangia",
        anomalie_rows=[{"id": 1, "descrizione": "...", ...}, ...],
        action="visualizza",
        source_automation="anomalia_segnalata",
    )
    # token è l'istanza AnomaliaMailActionToken creata e inviata
"""
from __future__ import annotations

from anomalie.avvisi import invia_notifica as _invia_notifica
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # Solo per le annotazioni di tipo (nessun import a runtime).
    from .mail_action_models import AnomaliaMailActionToken

import logging
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .codice import codice_anomalia, senza_doppio_op  # noqa: E402

# Durata minima del link delle mail: una settimana. Un flusso può allungarla, non accorciarla.
DURATA_LINK_ORE = 24 * 7

logger = logging.getLogger(__name__)

# Soglia oltre la quale la mail tronca l'elenco a MAX_ANOMALIE_IN_EMAIL
MAX_ANOMALIE_IN_EMAIL = 10

# Tentativi di invio della mail di conferma (debounce) prima del "dead-letter":
# oltre questa soglia si smette di ritentare e si avvisano i supervisori.
MAX_FLUSH_ATTEMPTS = 3


def send_and_log_email(
    *,
    kind: str,
    subject: str,
    body_text: str,
    body_html: str = "",
    from_email: str | None = None,
    to: list[str] | None = None,
    cc: list[str] | None = None,
    op_id: str = "",
    context: dict | None = None,
    created_by=None,
    fail_silently: bool = False,
    resend_of=None,
    headers: dict | None = None,
):
    """Invia una mail del modulo anomalie registrandola in ``AnomalieEmailLog``.

    Il corpo gia' renderizzato viene salvato nel log cosi' il reinvio dalla
    pagina di configurazione rispedisce esattamente lo stesso messaggio.
    Ritorna ``(inviata: bool, log_row | None)``: il log non deve mai far
    fallire un invio riuscito.
    """
    to_list = [str(x).strip() for x in (to or []) if str(x or "").strip()]
    cc_list = [str(x).strip() for x in (cc or []) if str(x or "").strip()]
    _from = from_email or getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@costruzioninovicrom.it")

    if resend_of is None:
        subject, body_text, body_html = (senza_doppio_op(t) for t in (subject, body_text, body_html))

    error_text = ""
    sent = False
    try:
        msg = EmailMultiAlternatives(
            subject=subject, body=body_text, from_email=_from, to=to_list, cc=cc_list or None,
            headers=dict(headers or {}) or None,
        )
        if body_html:
            msg.attach_alternative(body_html, "text/html")
        if resend_of is not None:
            # «Reinvia» dal log: rispedisce esattamente lo stesso messaggio.
            msg.send(fail_silently=False)
        else:
            # Flusso Automazioni del tipo di mail: spento o regole che la fermano = non parte.
            from .mail_flussi import FERMATA, invia

            inviate, registrata = invia(kind, msg)
            if inviate == FERMATA:
                logger.info("anomalie mail kind=%s op=%s fermata dal flusso Automazioni", kind, op_id)
                if not registrata:
                    _registra_mail_inviate(kind=kind, subject=subject, to_list=to_list, cc_list=cc_list,
                                           op_id=op_id, error_text="Non inviata: flusso spento in Automazioni.")
                # Gestita: chi chiama non deve ritentare né avvisare i supervisori.
                return True, None
        sent = True
    except Exception as exc:  # noqa: BLE001 - l'esito finisce nel log
        error_text = f"{type(exc).__name__}: {exc}"
        logger.exception("anomalie invio email FALLITO kind=%s op=%s", kind, op_id)
        if not fail_silently:
            _log_email_row(
                kind=kind, sent=False, subject=subject, from_email=_from, to_list=to_list,
                cc_list=cc_list, body_text=body_text, body_html=body_html, op_id=op_id,
                context=context, created_by=created_by, error_text=error_text, resend_of=resend_of,
            )
            raise

    row = _log_email_row(
        kind=kind, sent=sent, subject=subject, from_email=_from, to_list=to_list,
        cc_list=cc_list, body_text=body_text, body_html=body_html, op_id=op_id,
        context=context, created_by=created_by, error_text=error_text, resend_of=resend_of,
    )
    return sent, row


def _log_email_row(
    *, kind, sent, subject, from_email, to_list, cc_list, body_text, body_html,
    op_id, context, created_by, error_text, resend_of,
):
    """Scrive la riga di log. Non solleva mai: il log non blocca l'invio.

    Oltre al log del modulo (corpo completo, «Reinvia») scrive la riga nel
    registro trasversale Automazioni → «Mail inviate» (solo destinatari/oggetto/esito).
    """
    _registra_mail_inviate(
        kind=kind, subject=subject, to_list=to_list, cc_list=cc_list, op_id=op_id,
        error_text="" if sent else (error_text or "Invio non riuscito"),
    )
    try:
        from .mail_log_models import AnomalieEmailLog

        return AnomalieEmailLog.objects.create(
            kind=kind or AnomalieEmailLog.Kind.ALTRO,
            status=AnomalieEmailLog.Status.SENT if sent else AnomalieEmailLog.Status.FAILED,
            subject=(subject or "")[:500],
            from_email=(from_email or "")[:254],
            to_emails=to_list,
            cc_emails=cc_list,
            body_text=body_text or "",
            body_html=body_html or "",
            op_id=(op_id or "")[:255],
            context=context or {},
            error=error_text or "",
            created_by=created_by if getattr(created_by, "pk", None) else None,
            resend_of=resend_of,
        )
    except Exception:
        logger.warning("anomalie: registrazione log email fallita", exc_info=True)
        return None


def _registra_mail_inviate(*, kind, subject, to_list, cc_list, op_id, error_text=""):
    """Riga nel registro Automazioni → «Mail inviate». Non solleva mai."""
    try:
        from automazioni.mail_inviate import registra

        registra(
            origine=f"anomalie_{kind or 'altro'}",
            destinatari=to_list,
            copia=cc_list,
            oggetto=subject,
            sorgente="OP" if op_id else "",
            record_id=op_id or None,
            errore=error_text or "",
        )
    except Exception:
        logger.warning("anomalie: riga «Mail inviate» non scritta", exc_info=True)


def resend_logged_email(log_row, *, user=None):
    """Rispedisce una mail gia' registrata, creando una nuova riga di log."""
    return send_and_log_email(
        kind=log_row.kind,
        subject=log_row.subject,
        body_text=log_row.body_text,
        body_html=log_row.body_html,
        from_email=log_row.from_email or None,
        to=list(log_row.to_emails or []),
        cc=list(log_row.cc_emails or []),
        op_id=log_row.op_id,
        context={**(log_row.context or {}), "resend_of": log_row.pk},
        created_by=user,
        fail_silently=True,
        resend_of=log_row,
    )


def _alert_admins_send_failure(*, context: str, op_id: str = "", detail: str = "") -> None:
    """Rete di sicurezza: segnala un fallimento di invio email anomalie.

    Logga a livello ERROR (intercettabile dal monitoring) e, se è configurata la
    lista supervisori escalation, invia loro un avviso. Non solleva mai: è un
    meccanismo di allerta e non deve a sua volta far fallire il job chiamante.
    """
    logger.error("ANOMALIE ALERT [%s] op=%s — %s", context, op_id or "(n/d)", detail)
    try:
        from .escalation_config import LISTA_SUPERVISORI_KEY

        recipients = _resolve_lista_config(LISTA_SUPERVISORI_KEY)
        if not recipients:
            return
        _from = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@costruzioninovicrom.it")
        subject = f"[Novicrom Hub] AVVISO: invio email anomalie non riuscito — {context}"
        body = (
            "Il sistema non è riuscito a inviare una comunicazione automatica del modulo Anomalie.\n\n"
            f"Contesto: {context}\n"
            f"OP: {op_id or '(non disponibile)'}\n"
            f"Dettaglio: {detail}\n\n"
            "Verificare la configurazione SMTP e i destinatari. "
            "Questo è un avviso automatico di sistema; non rispondere a questa email."
        )
        inviate = EmailMultiAlternatives(subject=subject, body=body, from_email=_from, to=recipients).send(
            fail_silently=True
        )
        _registra_mail_inviate(
            kind="alert_admin", subject=subject, to_list=recipients, cc_list=[], op_id=op_id,
            error_text="" if inviate else "Invio non riuscito (SMTP)",
        )
    except Exception:
        logger.warning("_alert_admins_send_failure: invio avviso supervisori fallito", exc_info=True)


def build_anomalie_action_email(
    *,
    recipient_email: str,
    recipient_display: str,
    op_id: str,
    op_nominativo: str,
    anomalie_rows: list[dict],
    action: str,
    token_str: str,
    expires_at,
    site_url: str | None = None,
) -> tuple[str, str, str]:
    """Costruisce (subject, body_text, body_html) per l'email di notifica anomalie.

    Non invia: restituisce le tre stringhe per poter testare il rendering separatamente.
    """
    if site_url is None:
        site_url = getattr(settings, "SITE_URL", "").rstrip("/")

    anomalie_rows = [dict(row) for row in anomalie_rows]
    gruppi: list[dict] = []
    try:
        from .controllo_service import gruppi_per_blocco
        from .quality_models import AnomaliaDescrizione

        ids = [int(row["id"]) for row in anomalie_rows if row.get("id") is not None]
        details_by_id: dict[int, list[dict]] = {}
        # Righe con piu' descrizioni nella stessa anomalia (prima versione del form).
        for detail in AnomaliaDescrizione.objects.filter(
            segnalazione__anomalia_id__in=ids,
        ).select_related("segnalazione").prefetch_related("allegati").order_by("segnalazione__anomalia_id", "ordine", "id"):
            details_by_id.setdefault(detail.segnalazione.anomalia_id, []).append({
                "seriali": detail.seriali if isinstance(detail.seriali, list) else [],
                "testo": detail.testo,
                "allegati": [{"id": attachment.pk, "nome": attachment.nome} for attachment in detail.allegati.all()],
            })
        for row in anomalie_rows:
            try:
                details = details_by_id.get(int(row.get("id")), [])
            except (TypeError, ValueError):
                details = []
            row["descrizioni"] = details if len(details) > 1 else []
        gruppi = gruppi_per_blocco(anomalie_rows[:MAX_ANOMALIE_IN_EMAIL])
    except Exception:
        # Durante una migrazione o per email legacy, resta disponibile il riepilogo storico.
        logger.info("Raggruppamento per blocco non disponibile nel riepilogo mail anomalie", exc_info=True)
        gruppi = [
            {"titolo": row.get("seriale") or "", "sottotitolo": "", "righe": [row]}
            for row in anomalie_rows[:MAX_ANOMALIE_IN_EMAIL]
        ]

    action_url = site_url + reverse("anomalie_mail_action", kwargs={"token": token_str})
    from .automazioni_service import op_portal_link
    from .silenzia_op import link_silenzia
    portal_url = op_portal_link(op_id, base=site_url)
    silenzia_url = link_silenzia(op_id, base=site_url)

    n_tot = len(anomalie_rows)
    troncato = n_tot > MAX_ANOMALIE_IN_EMAIL
    anomalie_visibili = anomalie_rows[:MAX_ANOMALIE_IN_EMAIL]

    action_labels = {
        "prendi_in_carico": "Prendi in carico",
        "approva": "Approva",
        "respingi": "Respingi",
        "richiedi_modifica": "Richiedi modifica",
        "chiudi": "Chiudi",
        "visualizza": "Visualizza",
        "aggiorna_avanzamento": "Decisione",
    }
    action_label = action_labels.get(action, action.replace("_", " ").title())

    decisione = action == "aggiorna_avanzamento"
    cosa = (codice_anomalia(anomalie_visibili[0].get("id")) or "1 anomalia") if n_tot == 1 else f"{n_tot} anomalie"
    titolo = f"{cosa} da decidere" if decisione else f"{cosa} — {action_label}"
    op_pn = _fetch_pn_for_ops([op_id]).get(str(op_id).strip().lower(), "")
    subject = senza_doppio_op(f"[Novicrom Hub] {f'P/N {op_pn} · ' if op_pn else ''}OP {op_id} — {titolo}")

    body_text = _build_plain_text(
        recipient_display=recipient_display,
        op_id=op_id,
        op_nominativo=op_nominativo,
        gruppi=gruppi,
        n_tot=n_tot,
        troncato=troncato,
        action_label=action_label,
        action_url=action_url,
        expires_at=expires_at,
        portal_url=portal_url,
        silenzia_url=silenzia_url,
        op_pn=op_pn,
        decisione=decisione,
    )

    body_html = render_to_string(
        "anomalie/email/anomalie_action_email.html",
        {
            "titolo": titolo,
            "decisione": decisione,
            "riga_pn": f"P/N {op_pn}" if op_pn else "",
            "recipient_display": recipient_display,
            "op_id": op_id,
            "op_nominativo": op_nominativo,
            "anomalie_visibili": anomalie_visibili,
            "gruppi": gruppi,
            "n_tot": n_tot,
            "troncato": troncato,
            "max_in_email": MAX_ANOMALIE_IN_EMAIL,
            "action": action,
            "action_label": action_label,
            "action_url": action_url,
            "portal_url": portal_url,
            "silenzia_url": silenzia_url,
            "expires_at": expires_at,
            "site_url": site_url,
        },
    )

    return subject, body_text, body_html


def send_anomalie_action_email(
    *,
    recipient_user=None,
    recipient_email: str,
    recipient_display: str,
    recipient_legacy_user_id: int | None = None,
    op_id: str,
    op_nominativo: str,
    anomalie_rows: list[dict],
    action: str,
    expires_hours: int = DURATA_LINK_ORE,
    source_automation: str = "",
    created_by=None,
    site_url: str | None = None,
    from_email: str | None = None,
    cc: list[str] | None = None,
) -> "AnomaliaMailActionToken":
    """Crea il token, costruisce l'email e la invia.

    Ritorna l'istanza AnomaliaMailActionToken creata.
    """
    from .mail_action_models import AnomaliaMailActionToken

    expires_hours = max(int(expires_hours or 0), DURATA_LINK_ORE)
    expires_at = timezone.now() + timedelta(hours=expires_hours)

    token_obj = AnomaliaMailActionToken.objects.create(
        recipient_user=recipient_user,
        recipient_legacy_user_id=recipient_legacy_user_id,
        recipient_email=recipient_email,
        recipient_display=recipient_display,
        op_id=op_id,
        op_nominativo=op_nominativo,
        anomalie_ids=[r["id"] for r in anomalie_rows if r.get("id") is not None],
        anomalie_snapshot=anomalie_rows,
        action=action,
        expires_at=expires_at,
        source_automation=source_automation,
        created_by=created_by,
    )

    subject, body_text, body_html = build_anomalie_action_email(
        recipient_email=recipient_email,
        recipient_display=recipient_display,
        op_id=op_id,
        op_nominativo=op_nominativo,
        anomalie_rows=anomalie_rows,
        action=action,
        token_str=token_obj.token,
        expires_at=expires_at,
        site_url=site_url,
    )

    send_and_log_email(
        kind="mail_action",
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        from_email=from_email,
        to=[recipient_email],
        cc=cc or None,
        op_id=op_id,
        context={
            "action": action,
            "op_nominativo": op_nominativo,
            "recipient_display": recipient_display,
            "anomalie_count": len(anomalie_rows or []),
            "source_automation": source_automation,
        },
        created_by=created_by,
    )
    # A mail partita, il link nuovo sostituisce quelli non usati della stessa persona
    # sullo stesso OP: se l'invio fallisce il link precedente resta buono.
    try:
        token_obj.revoca_superati()
    except Exception:
        logger.warning("mail_action: revoca dei link superati fallita op=%s", op_id, exc_info=True)
    logger.info(
        "anomalie mail_action email inviata token=%s op=%s action=%s a=%s",
        token_obj.rif,
        op_id,
        action,
        recipient_email,
    )

    return token_obj


def _build_plain_text(
    *,
    recipient_display: str,
    op_id: str,
    op_nominativo: str,
    gruppi: list[dict],
    n_tot: int,
    troncato: bool,
    action_label: str,
    action_url: str,
    expires_at: Any,
    portal_url: str = "",
    silenzia_url: str = "",
    op_pn: str = "",
    decisione: bool = True,
) -> str:
    plurale = n_tot != 1
    lines = [
        f"Buongiorno {recipient_display},",
        "",
        ("Ci sono " + str(n_tot) + " anomalie " if plurale else "C'è un'anomalia ") +
        f"sull'OP {op_id}{(' — ' + op_nominativo) if op_nominativo and op_nominativo != op_id else ''} "
        f"{f'(P/N {op_pn}) ' if op_pn else ''}che {'aspettano' if plurale else 'aspetta'} "
        f"la tua {'decisione' if decisione else 'attenzione'}.",
        "",
    ]
    for gruppo in gruppi:
        titolo = gruppo.get("titolo") or "(S/N non indicato)"
        lines.append(f"S/N {titolo}" + (f" — {gruppo['sottotitolo']}" if gruppo.get("sottotitolo") else ""))
        if gruppo.get("dove_pezzi"):
            lines.append(f"  Dove sono i pezzi: {gruppo['dove_pezzi']}")
        for a in gruppo.get("righe") or []:
            stato = a.get("avanzamento") or ""
            testo = a.get("testo") or a.get("descrizione") or "(nessuna descrizione)"
            lines.append(f"  • {codice_anomalia(a.get('id')) or '?'}" + (f" [{stato}]" if stato else "") + f": {str(testo)[:500]}")
            for riga in a.get("dettaglio_righe") or []:
                lines.append(f"    {riga}")
            if a.get("stato_superficie"):
                lines.append(f"    Stato superficie: {a['stato_superficie']}")
            for index, detail in enumerate(a.get("descrizioni") or [], start=1):
                seriali = ", ".join(detail.get("seriali") or [])
                lines.append(
                    f"    Descrizione {index}" + (f" · S/N {seriali}" if seriali else "")
                    + f": {str(detail.get('testo') or '')[:500]}"
                )
                for allegato in detail.get("allegati") or []:
                    lines.append(f"      Allegato: {allegato.get('nome') if isinstance(allegato, dict) else allegato}")
        lines.append("")
    if troncato:
        lines += ["… e altre anomalie (apri il link per vedere tutto)", ""]
    lines += [
        "Apri questa pagina per decidere (non serve il login):" if decisione else f"{action_label}:",
        action_url,
        "",
    ]
    if expires_at:
        try:
            from django.utils import timezone as _tz
            local_exp = _tz.localtime(expires_at)
            lines.append(f"Link valido fino a: {local_exp.strftime('%d/%m/%Y %H:%M')}")
        except Exception:
            logger.exception("_build_plain_text: errore ignorato")
    if portal_url:
        lines += ["", "Oppure apri l'OP direttamente in Gestione anomalie (accesso automatico dai PC aziendali):",
                  portal_url]
    if silenzia_url:
        lines += ["", f"Non vuoi più aggiornamenti su questo OP? {silenzia_url}"]
    lines += [
        "",
        "—",
        "NOVICROM HUB · Portale interno · Email automatica",
        "Non rispondere a questa email.",
    ]
    return "\n".join(lines)


# ── Mail di conferma post-aggiornamento ──────────────────────────────────────

def _resolve_segnalante_email(op_id: str, anomalie_ids: list) -> tuple[str, str]:
    """Email di notifica + display dell'operatore che ha creato la/e anomalia/e
    (created_by_user_id).

    Usa la prima anomalia con un autore risolvibile. Ritorna ("", "") se non trovato.
    L'indirizzo è ``anagrafica_dipendenti.email_notifica``: ``utenti.email`` è il
    login legacy e ``utenti`` non ha la colonna ``cognome`` (la vecchia query
    falliva sempre e il segnalante non riceveva mai il riepilogo).
    """
    if not anomalie_ids:
        return "", ""
    try:
        from django.db import connections
        from core.legacy_utils import legacy_table_columns
        cols = legacy_table_columns("anomalie") or set()
        if "created_by_user_id" not in cols:
            return "", ""
        with connections["default"].cursor() as cur:
            placeholders = ",".join(["%s"] * len(anomalie_ids))
            cur.execute(
                f"SELECT TOP 1 created_by_user_id FROM anomalie "
                f"WHERE id IN ({placeholders}) AND created_by_user_id IS NOT NULL",
                list(anomalie_ids),
            )
            row = cur.fetchone()
        if not row or row[0] is None:
            return "", ""
        from .automazioni_service import contatto_operatore
        email, display = contatto_operatore(row[0])
        if email:
            return email, (display or email)
    except Exception:
        logger.warning("_resolve_segnalante_email: errore op=%s", op_id, exc_info=True)
    return "", ""


def _resolve_lista_config(key: str) -> list[str]:
    """Lista email da una chiave della config liste anomalie."""
    try:
        from anomalie.views import _load_anomalie_lists
        cfg = _load_anomalie_lists() or {}
        raw = cfg.get(key) or []
        if isinstance(raw, str):
            raw = [x.strip() for x in raw.replace(";", ",").split(",")]
        return [e.strip() for e in raw if e and "@" in str(e)]
    except Exception:
        return []


def _resolve_lista_fissa_conferma() -> list[str]:
    """Lista email fisse di conferma (chiave 'conferma_aggiornamenti')."""
    return _resolve_lista_config("conferma_aggiornamenti")


def _resolve_lista_rdc_segnalazione() -> list[str]:
    """Lista email dedicata alle anomalie da aprire RDC / segnalare a cliente
    (chiave 'rdc_segnalazione'). Riceve la mail solo quando l'aggiornamento
    contiene almeno un'anomalia con flag aprire_rdc o segnalare."""
    return _resolve_lista_config("rdc_segnalazione")


def _stato_attuale(updates_summary: list[dict]) -> list[dict]:
    """Chiusa e stato di avanzamento letti adesso dalla tabella, non dalla «fotografia»
    presa al salvataggio: una chiusura arrivata dopo (es. «Registra e chiudi» in
    «Tempi ed esiti», decisione qualità) compare nel riepilogo. Mai bloccante."""
    righe = [dict(u) for u in updates_summary or [] if isinstance(u, dict)]
    ids = sorted({int(u["id"]) for u in righe if str(u.get("id") or "").isdigit()})
    if not ids:
        return righe
    try:
        from .views import _fetch_all_dict

        live = {}
        for i in range(0, len(ids), 500):
            blocco = ids[i:i + 500]
            for r in _fetch_all_dict(f"SELECT id, chiudere, avanzamento FROM anomalie WHERE id IN "
                                     f"({','.join(['%s'] * len(blocco))})", blocco):
                live[int(r["id"])] = r
    except Exception:
        logger.warning("riepilogo: stato attuale delle anomalie non letto", exc_info=True)
        return righe
    for u in righe:
        r = live.get(int(u["id"])) if str(u.get("id") or "").isdigit() else None
        if r is None:
            continue
        u["chiudere"] = bool(r.get("chiudere"))
        if str(r.get("avanzamento") or "").strip():
            u["avanzamento"] = str(r["avanzamento"]).strip()
    return righe


def righe_extra_decisione(u: dict) -> list[str]:
    """Righe della mail di riepilogo per terzista, CAR segnalati e «Segnalato».

    «Segnalato» non manda mail da solo: compare nel primo riepilogo successivo.
    """
    def _fatto(s):
        if not isinstance(s, dict) or not s.get("il"):
            return ""
        return f" — segnalato il {s['il']}" + (f" da {s['da']}" if s.get("da") else "")

    out = []
    if u.get("azione_effettuata"):
        out.append("Azione effettuata: " + str(u["azione_effettuata"])[:300])
    if u.get("segnalare") and u.get("segnalato_cliente"):
        out.append("Segnalare al cliente" + _fatto(u.get("segnalato_cliente")))
    if u.get("segnala_terzista"):
        out.append("Segnalare al terzista" + _fatto(u.get("segnalato_terzista")))
    car = [str(c).strip() for c in (u.get("car_segnalati") or []) if str(c).strip()]
    if car:
        out.append("Segnalata ai CAR: " + ", ".join(car))
    if u.get("avanzamento_qualita") or u.get("note_qualita"):
        riga = "Decisione qualità: " + (u.get("avanzamento_qualita") or "nessuno stato")
        if u.get("note_qualita"):
            riga += f" — {str(u['note_qualita'])[:300]}"
        if u.get("qualita_da"):
            riga += f" ({u['qualita_da']})"
        out.append(riga)
    return out


def email_autore_unico(updates: list[dict]) -> list[str]:
    """``[email]`` di chi ha fatto tutte le modifiche del riepilogo: non riceve il riepilogo
    delle proprie modifiche. Con più autori nessuno esce (ognuno vede quelle degli altri)."""
    autori = {u.get("modified_by_legacy_id") for u in updates or []}
    if len(autori) != 1 or None in autori:
        return []
    try:
        from .automazioni_service import contatto_operatore

        email = contatto_operatore(next(iter(autori)))[0]
    except Exception:
        logger.warning("riepilogo: autore non risolto", exc_info=True)
        return []
    return [email] if email else []


def intestazioni_conversazione_op(op_id: str, oggetto: str, quando=None) -> dict:
    """Intestazioni che fanno finire tutti i riepiloghi di un OP nella stessa conversazione.

    ``Thread-Index`` (Outlook/Exchange): i primi 22 byte (1 riservato, 5 di data, 16 di GUID)
    sono gli stessi per l'OP, ricavati dal suo numero; si aggiungono 5 byte per ogni
    invio. ``References``/``In-Reply-To`` puntano a un messaggio radice fisso per l'OP
    (gli altri programmi di posta), ``Thread-Topic`` è l'oggetto fisso.
    """
    import base64
    import hashlib
    import struct

    chiave = str(op_id or "").strip().lower()
    seme = hashlib.md5(f"novicrom-hub|riepilogo|{chiave}".encode()).digest()
    testa = b"\x01" + seme[:5] + seme
    quando = quando or timezone.now()
    coda = struct.pack(">Q", int(quando.timestamp() * 1000) & 0x7FFFFFFFFF)[-5:]
    radice = f"<riepilogo.{seme.hex()}@novicrom-hub>"
    return {
        "Thread-Topic": oggetto.removeprefix("[Novicrom Hub] ")[:250],
        "Thread-Index": base64.b64encode(testa + coda).decode("ascii"),
        "References": radice,
        "In-Reply-To": radice,
    }


def send_anomalie_update_confirmation(
    *,
    op_id: str,
    op_nominativo: str,
    anomalie_rows: list[dict],
    updates_summary: list[dict],
    source_label: str = "",
    extra_emails: list[str] | None = None,
    from_email: str | None = None,
    include_op_recipients: bool = True,
    exclude_emails: list[str] | None = None,
    nuove: bool = False,
) -> bool:
    """Invia la mail di RIEPILOGO delle modifiche registrate (no token, no azione).

    Destinatari: operatore segnalante + CC/CAR dell'OP + lista fissa configurabile
    (+ extra_emails), meno ``exclude_emails`` (gli operatori che ricevono già la
    mail dedicata con le decisioni). `updates_summary` è una lista di dict per anomalia:
    {id, seriale, avanzamento, note, aprire_rdc, segnalare, chiudere}.

    ``nuove``: anomalie appena segnalate (fine controllo), non modifiche.

    Ritorna True se inviata, False se nessun destinatario o errore.
    """
    from .fasi import destinatari_op

    anomalie_ids = [r.get("id") for r in anomalie_rows if r.get("id") is not None]
    updates_summary = _stato_attuale(updates_summary)
    updates_summary = [{**u, "extra_decisione": righe_extra_decisione(u)} for u in updates_summary]

    # Anomalie con risalto, divise per tipo di azione richiesta.
    # Vanno in cima alla mail e attivano l'invio alla lista dedicata.
    # Un'anomalia "aprire_rdc" prevale: se ha anche "segnalare" resta tra le RDC.
    aprire_rdc_rows = [u for u in updates_summary if u.get("aprire_rdc")]
    segnalare_rows = [
        u for u in updates_summary if u.get("segnalare") and not u.get("aprire_rdc")
    ]
    altre_rows = [
        u for u in updates_summary if not (u.get("aprire_rdc") or u.get("segnalare"))
    ]
    has_rdc = bool(aprire_rdc_rows) or bool(segnalare_rows)

    destinatari: list[str] = []

    # 1) Operatore segnalante
    seg_email, _ = _resolve_segnalante_email(op_id, anomalie_ids)
    if seg_email:
        destinatari.append(seg_email)

    # 2) CC e CAR dell'OP (esclusi quando hanno già ricevuto la mail con il link)
    for rec in (destinatari_op(op_id, anomalie_ids) if include_op_recipients else []):
        if rec.get("email"):
            destinatari.append(rec["email"])

    # 3) Lista fissa configurabile + extra
    destinatari.extend(_resolve_lista_fissa_conferma())

    # 4) Lista dedicata RDC/segnalazione: solo se ci sono anomalie con quei flag
    lista_rdc = _resolve_lista_rdc_segnalazione() if has_rdc else []
    destinatari.extend(lista_rdc)

    if extra_emails:
        destinatari.extend(extra_emails)

    # Chi ha silenziato l'OP esce, tranne la lista RDC: per lei è un compito.
    from .silenzia_op import link_silenzia, togli_silenziati
    destinatari = togli_silenziati(op_id, destinatari, tieni=lista_rdc)

    # Dedup case-insensitive preservando l'ordine
    seen = {str(e or "").strip().lower() for e in (exclude_emails or []) if str(e or "").strip()}
    to_list = []
    for e in destinatari:
        k = e.strip().lower()
        if k and k not in seen:
            seen.add(k)
            to_list.append(e.strip())

    if not to_list:
        logger.info("send_anomalie_update_confirmation: nessun destinatario op=%s", op_id)
        return False

    # P/N dell'OP (per intestazione + dettaglio anomalie)
    op_pn = _fetch_pn_for_ops([op_id]).get(str(op_id).strip().lower(), "")

    n = len(updates_summary)
    n_chiuse = sum(1 for u in updates_summary if u.get("chiudere"))
    n_aprire = len(aprire_rdc_rows)
    n_segnalare = len(segnalare_rows)
    # Oggetto uguale per tutti i riepiloghi dello stesso OP: con le intestazioni di
    # ``intestazioni_conversazione_op`` Outlook li raccoglie in una conversazione sola.
    # Cosa c'è da fare (RDC, cliente, chiuse) sta in cima al testo.
    pn_subj = f"P/N {op_pn} · " if op_pn else ""
    subject = f"[Novicrom Hub] {pn_subj}OP {op_id} — Riepilogo anomalie"
    in_breve = []
    if n_aprire:
        in_breve.append(f"{n_aprire} da APRIRE RDC")
    if n_segnalare:
        in_breve.append(f"{n_segnalare} da SEGNALARE A CLIENTE")
    in_breve.append(f"{n} anomali{'a inviata' if n == 1 else 'e inviate'} al capocommessa" if nuove
                    else f"{n} modific{'a' if n == 1 else 'he'}")
    if n_chiuse:
        in_breve.append(f"{n_chiuse} chius{'a' if n_chiuse == 1 else 'e'}")

    def _fmt_row(u, prefix="  • "):
        flags = []
        if u.get("aprire_rdc"):
            flags.append("Aprire RDC")
        if u.get("segnalare"):
            flags.append("Segnalare a cliente")
        if u.get("chiudere"):
            flags.append("Chiusa")
        flag_str = (" [" + ", ".join(flags) + "]") if flags else ""
        av = u.get("avanzamento") or "(invariato)"
        sn = u.get("seriale") or ""
        out = [prefix + (codice_anomalia(u.get('id')) or "?") + (f" S/N {sn}" if sn else "") + f" → {av}{flag_str}"]
        out += _detail_lines(u)
        return out

    def _detail_lines(u):
        out = []
        if u.get("note"):
            out.append(f"      NOTE: {str(u['note'])[:300]}")
        if u.get("numero_rdc"):
            out.append(f"      N° RDC: {u['numero_rdc']}")
        if u.get("pezzi_recuperato"):
            out.append("      Pezzo recuperato: sì")
        if u.get("dove_pezzi"):
            out.append(f"      Dove sono i pezzi: {u['dove_pezzi']}")
        out += [f"      {r}" for r in u.get("extra_decisione") or []]
        if u.get("descrizione"):
            out.append(f"      Descrizione: {str(u['descrizione'])[:300]}")
        return out

    # Corpo testo
    lines = [
        " · ".join(in_breve).upper() if has_rdc else " · ".join(in_breve),
        "",
        f"{'Il capocommessa ha ricevuto la mail per decidere sulle nuove anomalie' if nuove else 'Sono state registrate modifiche sulle anomalie'}"
        f" dell'OP {op_id}{(' · P/N ' + op_pn) if op_pn else ''}"
        f"{(' — ' + op_nominativo) if op_nominativo and op_nominativo != op_id else ''}.",
        *([f"Chiuse: {n_chiuse} di {n}."] if n_chiuse else []),
        "",
    ]
    if aprire_rdc_rows:
        lines += ["⚠ DA APRIRE RDC:"]
        for u in aprire_rdc_rows:
            lines += _fmt_row(u, "  ► ")
        lines.append("")
    if segnalare_rows:
        lines += ["⚠ DA SEGNALARE A CLIENTE:"]
        for u in segnalare_rows:
            lines += _fmt_row(u, "  ► ")
        lines.append("")
    if altre_rows:
        lines += ["ANOMALIE SEGNALATE:" if nuove else "ALTRE MODIFICHE:" if has_rdc else "MODIFICHE:"]
        for u in altre_rows:
            lines += _fmt_row(u)
        lines.append("")
    from .automazioni_service import op_portal_link
    portal_url = op_portal_link(op_id)
    if portal_url:
        lines += [f"Apri l'OP nel portale (accesso automatico dai PC aziendali): {portal_url}", ""]
    if source_label:
        lines += [f"Origine: {source_label}", ""]
    silenzia_url = link_silenzia(op_id)
    if silenzia_url:
        lines += [f"Non vuoi più aggiornamenti su questo OP? {silenzia_url}", ""]
    lines += [
        "—",
        "NOVICROM HUB · Portale interno · Email automatica",
        "Non rispondere a questa email.",
    ]
    body_text = "\n".join(lines)

    body_html = render_to_string(
        "anomalie/email/anomalie_update_confirmation.html",
        {
            "op_id": op_id,
            "op_pn": op_pn,
            "riga_pn": f"P/N {op_pn}" if op_pn else "",
            "nuove": nuove,
            "op_nominativo": op_nominativo,
            "updates_summary": updates_summary,
            "aprire_rdc_rows": aprire_rdc_rows,
            "segnalare_rows": segnalare_rows,
            "altre_rows": altre_rows,
            "has_rdc": has_rdc,
            "source_label": source_label,
            "portal_url": portal_url,
            "silenzia_url": silenzia_url,
            "n": n,
            "n_chiuse": n_chiuse,
            "n_aprire": n_aprire,
            "n_segnalare": n_segnalare,
        },
    )

    # Errore SMTP reale (a differenza del caso "nessun destinatario" che ritorna
    # False sopra): si rilancia perché il chiamante possa ritentare / fare dead-letter.
    send_and_log_email(
        kind="conferma_aggiornamenti",
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        from_email=from_email,
        to=to_list,
        op_id=op_id,
        headers=intestazioni_conversazione_op(op_id, subject),
        context={
            "op_nominativo": op_nominativo,
            "op_pn": op_pn,
            "updates": n,
            "chiuse": n_chiuse,
            "aprire_rdc": n_aprire,
            "segnalare_cliente": n_segnalare,
            "source_label": source_label,
        },
    )
    logger.info("anomalie update confirmation inviata op=%s a=%s n=%s", op_id, to_list, n)
    return True


def register_pending_update(
    *,
    op_id: str,
    op_nominativo: str,
    update_row: dict,
    modified_by: str = "",
) -> None:
    """Registra/aggiorna un OP nella coda di debounce per la mail di conferma web.

    Accumula gli update nello snapshot e azzera il flag notified: il task periodico
    invierà la mail quando l'OP è fermo da più della soglia.
    """
    from .mail_action_models import AnomaliaPendingNotification
    from django.utils import timezone as _tz

    op_str = str(op_id or "").strip()
    if not op_str:
        return
    try:
        AnomaliaPendingNotification.objects.get_or_create(
            op_id=op_str,
            defaults={
                "op_nominativo": op_nominativo or "",
                "last_modified_at": _tz.now(),
                "last_modified_by": modified_by or "",
                "updates_snapshot": [],
            },
        )
        # Riga bloccata fino al salvataggio: un invio in corso non puo' sovrascrivere
        # la decisione appena arrivata, ne' questa riproporre le decisioni gia' inviate.
        with transaction.atomic():
            obj = AnomaliaPendingNotification.objects.select_for_update().get(op_id=op_str)
            obj.updates_snapshot = _unisci_snapshot(obj.updates_snapshot, [update_row])
            obj.op_nominativo = op_nominativo or obj.op_nominativo
            obj.last_modified_at = _tz.now()
            obj.last_modified_by = modified_by or obj.last_modified_by
            obj.notified = False
            obj.save(update_fields=[
                "updates_snapshot", "op_nominativo", "last_modified_at", "last_modified_by", "notified",
            ])
    except Exception:
        logger.warning("register_pending_update: errore op=%s", op_str, exc_info=True)


def _unisci_snapshot(base, nuovi) -> list[dict]:
    """Aggiunge ``nuovi`` a ``base``: la stessa anomalia resta una riga sola, aggiornata con i campi
    nuovi (capocommessa e qualita' salvano parti diverse della decisione)."""
    snapshot = [u for u in (base if isinstance(base, list) else []) if isinstance(u, dict)]
    for riga in nuovi or []:
        if not isinstance(riga, dict):
            continue
        prima = next((u for u in snapshot if str(u.get("id")) == str(riga.get("id"))), None)
        snapshot = [u for u in snapshot if str(u.get("id")) != str(riga.get("id"))]
        snapshot.append({**prima, **riga} if prima else riga)
    return snapshot


def _prendi_in_carico(pk: int):
    """Prende in carico sotto blocco una notifica ancora da inviare: copia e svuota lo snapshot e
    segna «notificato». Ritorna ``(notifica, snapshot)`` oppure None se un altro invio l'ha gia' presa.

    Cosi' «Invia ora» e il controllo automatico non mandano due volte lo stesso riepilogo (audit A1),
    le decisioni inviate non tornano nel riepilogo successivo (A2) e una decisione registrata
    durante l'invio resta in coda per il giro dopo (A3).
    """
    from .mail_action_models import AnomaliaPendingNotification

    with transaction.atomic():
        p = AnomaliaPendingNotification.objects.select_for_update().filter(pk=pk, notified=False).first()
        if p is None:
            return None
        grezzo = p.updates_snapshot if isinstance(p.updates_snapshot, list) else []
        snapshot = [u for u in grezzo if isinstance(u, dict)]
        p.updates_snapshot = []
        p.notified = True
        p.save(update_fields=["updates_snapshot", "notified"])
    return p, snapshot


def _rimetti_in_coda(pk: int, snapshot: list[dict], errore: str) -> tuple[int, bool]:
    """Invio fallito: le decisioni tornano in coda davanti a quelle arrivate nel frattempo.

    Ritorna ``(tentativi, abbandonata)``: oltre ``MAX_FLUSH_ATTEMPTS`` la notifica resta
    «notificata» (dead-letter) ma con le decisioni conservate, che ripartono alla modifica successiva.
    """
    from .mail_action_models import AnomaliaPendingNotification

    with transaction.atomic():
        p = AnomaliaPendingNotification.objects.select_for_update().get(pk=pk)
        p.updates_snapshot = _unisci_snapshot(snapshot, p.updates_snapshot)
        p.attempts = int(p.attempts or 0) + 1
        p.last_error = str(errore)[:2000]
        abbandonata = p.attempts >= MAX_FLUSH_ATTEMPTS
        p.notified = abbandonata
        p.save(update_fields=["updates_snapshot", "attempts", "last_error", "notified"])
    return p.attempts, abbandonata


def decisioni_in_coda(op_id: str) -> dict | None:
    """Decisioni salvate dal portale su un OP e non ancora inviate nel riepilogo:
    ``{"n", "partenza"}`` (istante previsto dell'invio) oppure None."""
    from datetime import timedelta

    from .escalation_config import riepilogo_decisioni_minuti
    from .mail_action_models import AnomaliaPendingNotification

    p = AnomaliaPendingNotification.objects.filter(op_id__iexact=str(op_id or "").strip(), notified=False).first()
    snapshot = p.updates_snapshot if p and isinstance(p.updates_snapshot, list) else []
    if not snapshot:
        return None
    return {"n": len(snapshot), "partenza": p.last_modified_at + timedelta(minutes=riepilogo_decisioni_minuti())}


def flush_pending_update_notifications(*, threshold_minutes: int = 5, op_id: str | None = None) -> dict:
    """Invia la mail di conferma per gli OP fermi da più di `threshold_minutes`.

    Affidabilità (no fallimenti silenziosi):
    - successo → `notified=True`, errore azzerato;
    - "nessun destinatario" (caso benigno) → `notified=True` senza ritentare;
    - errore SMTP → si ritenta nei run successivi fino a `MAX_FLUSH_ATTEMPTS`;
      raggiunta la soglia si fa "dead-letter" (stop) e si avvisano i supervisori.

    Chiamato dal task periodico. Ritorna {"sent", "failed", "given_up", "checked"}.
    """
    from .mail_action_models import AnomaliaPendingNotification
    from django.utils import timezone as _tz
    from datetime import timedelta

    if op_id:
        # «Invia ora» da Gestione anomalie: solo quell'OP, senza aspettare la pausa.
        pending = list(AnomaliaPendingNotification.objects.filter(
            notified=False, op_id__iexact=str(op_id).strip()).values_list("pk", flat=True))
    else:
        cutoff = _tz.now() - timedelta(minutes=threshold_minutes)
        pending = list(AnomaliaPendingNotification.objects.filter(
            notified=False, last_modified_at__lte=cutoff).values_list("pk", flat=True))
    from . import automazioni_service as automazioni_decisioni

    sent = 0
    failed = 0
    given_up = 0
    decisioni_inviate = 0
    flushed_ops: list[str] = []
    for pk in pending:
        presa = _prendi_in_carico(pk)
        if presa is None:
            continue  # gia' presa da un altro invio
        p, snapshot = presa
        if not snapshot:
            continue
        # Decisioni del capocommessa: gli operatori segnalanti le ricevono in una
        # mail dedicata (inviata solo a riepilogo chiuso, così un ritentativo SMTP
        # non la duplica) e per questo escono dal riepilogo.
        try:
            piano_operatori = automazioni_decisioni.prepara_decisioni_operatore(
                p.op_id, snapshot, deciso_da_legacy_id=None,
            )
        except Exception:
            logger.warning("flush: decisioni all'operatore non preparate op=%s", p.op_id, exc_info=True)
            piano_operatori = []
        try:
            ok = send_anomalie_update_confirmation(
                op_id=p.op_id,
                op_nominativo=p.op_nominativo or "",
                anomalie_rows=[{"id": u.get("id"), "seriale": u.get("seriale")} for u in snapshot],
                updates_summary=snapshot,
                source_label=("Modifiche da portale (inviate subito)" if op_id
                              else f"Modifiche da portale (debounce {threshold_minutes} min)"),
                exclude_emails=[g["email"] for g in piano_operatori if g.get("email")]
                + email_autore_unico(snapshot),
            )
        except Exception as exc:
            # Errore SMTP: le decisioni tornano in coda e si ritenta al prossimo giro fino alla soglia.
            failed += 1
            tentativi, abbandonata = _rimetti_in_coda(p.pk, snapshot, str(exc))
            if abbandonata:
                given_up += 1
                _alert_admins_send_failure(
                    context="conferma aggiornamenti (debounce)",
                    op_id=p.op_id,
                    detail=f"Invio non riuscito dopo {tentativi} tentativi. Ultimo errore: {str(exc)[:2000]}",
                )
            continue
        # Invio andato (True) o nessun destinatario (False, caso benigno): gia' segnata in presa in carico.
        AnomaliaPendingNotification.objects.filter(pk=p.pk).update(last_error="", attempts=0)
        if ok:
            sent += 1
        flushed_ops.append(p.op_id)
        try:
            decisioni_inviate += automazioni_decisioni.invia_decisioni_operatore(
                p.op_id, piano_operatori, deciso_da=p.last_modified_by or "",
            )
        except Exception:
            logger.warning("flush: decisioni all'operatore non inviate op=%s", p.op_id, exc_info=True)
    result = {"sent": sent, "failed": failed, "given_up": given_up, "checked": len(pending),
              "decisioni_operatore": decisioni_inviate}
    # Controlli OP a blocchi: mail al capocommessa con il link di decisione.
    if not op_id:
        try:
            from .controllo_service import flush_controlli
            result.update(flush_controlli())
        except Exception:
            logger.warning("flush_pending_update_notifications: invio mail controlli fallito", exc_info=True)
    if flushed_ops:
        # Automazione «OP completato»: se con queste modifiche l'OP ha chiuso l'ultima
        # anomalia aperta, CC/CAR ricevono subito la mail (idempotente, vedi marcatori).
        try:
            from .escalation_config import get_escalation_config
            if get_escalation_config().get("op_completato_attivo"):
                from .automazioni_service import notify_op_completati
                result["op_completati"] = notify_op_completati(flushed_ops)
        except Exception:
            logger.warning("flush_pending_update_notifications: controllo OP completato fallito", exc_info=True)
    return result


# ── Promemoria & escalation "OP da controllare" ──────────────────────────────

def _fetch_op_da_controllare(soglia_ore: int, *, strict: bool = False) -> list[dict]:
    """Raggruppa per OP le anomalie aperte ferme in stato 'In attesa'.

    Un'anomalia entra nel set se: non chiusa (`COALESCE(chiudere,0)=0`) e avanzamento
    uguale allo STATO_DA_GESTIRE. Per ogni OP calcola da quante ore è ferma la più
    vecchia (su `created_datetime`, fallback `modified_datetime`). `over_threshold`
    indica se la più vecchia supera `soglia_ore`.

    Ritorna lista di dict per OP: {op_id, pn, n_anomalie, seriali, ore_max, over_threshold}.
    """
    from .escalation_config import STATO_DA_GESTIRE
    try:
        from core.legacy_utils import legacy_table_columns
        from django.db import connections, connection as _conn
    except Exception:
        return []

    cols = legacy_table_columns("anomalie") or set()
    if not cols:
        return []
    age_col = "created_datetime" if "created_datetime" in cols else (
        "modified_datetime" if "modified_datetime" in cols else None
    )
    if age_col is None:
        return []

    is_sqlite = _conn.vendor == "sqlite"
    op_expr = "ex_op_nominativo" if is_sqlite else "CAST(ex_op_nominativo AS NVARCHAR(MAX))"
    sql = (
        f"SELECT {op_expr} AS op_id, id, seriale, {age_col} AS age_ts "
        f"FROM anomalie "
        f"WHERE COALESCE(chiudere, 0) = 0 AND LOWER(COALESCE(avanzamento, '')) = LOWER(%s)"
    )
    try:
        with connections["default"].cursor() as cur:
            cur.execute(sql, [STATO_DA_GESTIRE])
            rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
    except Exception:
        logger.exception("_fetch_op_da_controllare: query fallita")
        if strict:
            # Il task deve distinguere "nessun OP" da "DB non leggibile": nel secondo
            # caso non si chiudono i promemoria esistenti.
            raise
        return []

    from django.utils import timezone as _tz
    now = _tz.now()

    def _ore(ts) -> float:
        if ts is None:
            return 0.0
        try:
            import datetime as _dt
            if isinstance(ts, str):
                ts = _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if _tz.is_naive(ts):
                # I DATETIME2 legacy (SYSUTCDATETIME) arrivano naive ma sono UTC.
                # NB: django.utils.timezone.utc non esiste piu' da Django 5.0.
                ts = _tz.make_aware(ts, _dt.timezone.utc)
            return max(0.0, (now - ts).total_seconds() / 3600.0)
        except Exception:
            return 0.0

    grouped: dict[str, dict] = {}
    for r in rows:
        op = str(r.get("op_id") or "").strip()
        if not op:
            continue
        g = grouped.setdefault(op, {"op_id": op, "ids": [], "seriali": [], "ore_max": 0.0})
        g["ids"].append(r.get("id"))
        sn = str(r.get("seriale") or "").strip()
        if sn:
            g["seriali"].append(sn)
        g["ore_max"] = max(g["ore_max"], _ore(r.get("age_ts")))

    if not grouped:
        return []

    pn_map = _fetch_pn_for_ops(list(grouped.keys()))
    out = []
    for op, g in grouped.items():
        out.append({
            "op_id": op,
            "pn": pn_map.get(op.lower(), ""),
            "n_anomalie": len(g["ids"]),
            "seriali": g["seriali"],
            "ore_max": round(g["ore_max"], 1),
            "over_threshold": g["ore_max"] >= soglia_ore,
        })
    out.sort(key=lambda x: x["ore_max"], reverse=True)
    return out


def _fetch_pn_for_ops(op_titles: list[str]) -> dict[str, str]:
    """Mappa op_title (lower) -> P/N da ordini_produzione, se la colonna esiste."""
    if not op_titles:
        return {}
    try:
        from core.legacy_utils import legacy_table_columns
        from django.db import connections, connection as _conn
        cols = legacy_table_columns("ordini_produzione") or set()
        pn_col = "pn" if "pn" in cols else ("part_number" if "part_number" in cols else None)
        if pn_col is None:
            return {}
        is_sqlite = _conn.vendor == "sqlite"
        title_expr = "title" if is_sqlite else "CAST(title AS NVARCHAR(MAX))"
        placeholders = ",".join(["%s"] * len(op_titles))
        sql = f"SELECT {title_expr} AS t, {pn_col} AS pn FROM ordini_produzione WHERE LOWER({title_expr}) IN ({placeholders})"
        with connections["default"].cursor() as cur:
            cur.execute(sql, [t.lower() for t in op_titles])
            return {
                str(r[0] or "").strip().lower(): str(r[1] or "").strip()
                for r in cur.fetchall()
            }
    except Exception:
        return {}


def find_legacy_user_by_name(name: str):
    """Utente legacy (tabella utenti) dal nominativo, solo se il match è UNIVOCO.

    `utenti.nome` contiene il nome completo. Si accetta l'uguaglianza esatta
    (case-insensitive) in ordine "Nome Cognome" o "Cognome Nome"; con un solo
    token (es. il solo cognome del capocommessa) si accetta il nome che finisce
    con quel cognome. Più candidati = None: meglio nessuna notifica che una
    notifica alla persona sbagliata (il vecchio `nome__icontains` prendeva il
    primo "Rossi" qualunque).
    """
    from core.legacy_models import UtenteLegacy
    from core.naming import chiave_persona

    tokens = str(name or "").split()
    if not tokens:
        return None
    full = " ".join(tokens)
    if len(tokens) >= 2:
        # Stesse parole in qualunque ordine, anche con cognomi composti
        # («DE LUCA MARIO» = «Mario De Luca»): candidati che contengono la parola
        # più lunga, poi confronto per chiave di persona (spazi, maiuscole e accenti).
        chiave = chiave_persona(full)
        perno = max(tokens, key=len)
        candidati = UtenteLegacy.objects.filter(nome__icontains=perno).only("id", "nome")[:200]
        matches = [u for u in candidati if chiave_persona(u.nome) == chiave][:2]
        return matches[0] if len(matches) == 1 else None
    qs = UtenteLegacy.objects.filter(nome__iexact=full) | UtenteLegacy.objects.filter(nome__iendswith=f" {full}")
    matches = list(qs.distinct()[:2])
    return matches[0] if len(matches) == 1 else None


def _resolve_op_cc_car_legacy_ids(op_id: str) -> list[tuple[int, str]]:
    """Risolve (legacy_user_id, display) di CC e CAR dell'OP per i reminder dashboard.

    Riusa il pattern di anomalie.views._notify_anomalia_event: dai nominativi CC/CAR
    (via fasi.destinatari_op: anche i CAR delle fasi) cerca l'utente legacy per alias email o per nome.
    """
    from .fasi import destinatari_op
    out: list[tuple[int, str]] = []
    try:
        from core.legacy_models import UtenteLegacy
    except Exception:
        return out
    seen: set[int] = set()
    for rec in destinatari_op(op_id):
        display = str(rec.get("display") or "").strip()
        email = str(rec.get("email") or "").strip()
        user = None
        try:
            if email:
                alias = email.split("@")[0].strip()
                user = UtenteLegacy.objects.filter(email__istartswith=f"{alias}@").first()
            if user is None and display:
                user = find_legacy_user_by_name(display)
        except Exception:
            user = None
        if user and user.id not in seen:
            seen.add(user.id)
            out.append((user.id, display or email or str(user.id)))
    return out


def create_dashboard_reminders(op_rows: list[dict], *, soglia_ore: int) -> int:
    """Crea promemoria in-app (core.Notifica) per CC/CAR degli OP da controllare.

    Idempotente: per ogni (utente, OP) non duplica se esiste già una notifica non letta
    dello stesso tipo che punta allo stesso OP. Aggiorna il messaggio a "in ritardo" quando
    l'OP supera la soglia. `op_rows` è l'elenco COMPLETO degli OP da controllare: i
    promemoria non letti di OP non più in elenco (anomalie prese in carico o chiuse)
    vengono segnati come letti. Ritorna il numero di notifiche create.
    """
    from core.models import Notifica
    from .automazioni_service import op_url

    created = 0
    keep_urls: set[str] = set()
    for op in op_rows:
        op_id = op.get("op_id") or ""
        if not op_id:
            continue
        over = bool(op.get("over_threshold"))
        n = op.get("n_anomalie") or 0
        ritardo = f" — in ritardo da {int(op.get('ore_max') or 0)}h" if over else ""
        messaggio = (
            f"OP {op_id}: {n} anomali{'a' if n == 1 else 'e'} da gestire (stato 'In attesa'){ritardo}."
        )[:500]
        messaggio = senza_doppio_op(messaggio)
        url = op_url(op_id)
        keep_urls.add(url)
        for legacy_uid, _display in _resolve_op_cc_car_legacy_ids(op_id):
            try:
                # Idempotenza: una sola notifica non letta per (utente, OP)
                exists = Notifica.objects.filter(
                    legacy_user_id=legacy_uid,
                    tipo="anomalia_da_gestire",
                    url_azione=url,
                    letta=False,
                ).first()
                if exists:
                    # Aggiorna il testo se è cambiato lo stato di ritardo
                    if exists.messaggio != messaggio:
                        exists.messaggio = messaggio
                        exists.save(update_fields=["messaggio"])
                    continue
                _invia_notifica(
                    legacy_user_id=legacy_uid,
                    tipo="anomalia_da_gestire",
                    messaggio=messaggio,
                    url_azione=url,
                )
                created += 1
            except Exception:
                logger.warning("create_dashboard_reminders: notifica fallita op=%s uid=%s", op_id, legacy_uid, exc_info=True)
    try:
        closed = (
            Notifica.objects.filter(tipo="anomalia_da_gestire", letta=False)
            .exclude(url_azione__in=keep_urls)
            .update(letta=True)
        )
        if closed:
            logger.info("create_dashboard_reminders: %s promemoria chiusi (OP gestiti)", closed)
    except Exception:
        logger.warning("create_dashboard_reminders: chiusura promemoria superati fallita", exc_info=True)
    return created


def _destinatari_resoconto(op_id: str, recs: list[dict]) -> list[str]:
    """CC/CAR dell'OP per il resoconto, senza chi l'ha silenziato; chi deve decidere
    resta: il resoconto è il sollecito per la decisione che manca."""
    from .controllo_service import _destinatari
    from .silenzia_op import email_silenziate, togli_silenziati

    emails = [r["email"] for r in recs if r.get("email")]
    if not email_silenziate(op_id):
        return emails
    primary, _ = _destinatari(op_id)
    return togli_silenziati(op_id, emails, tieni=[primary["email"]] if primary else [])


def send_escalation_resoconto(
    op_rows: list[dict],
    *,
    soglia_ore: int,
    from_email: str | None = None,
    rdc_rows: list[dict] | None = None,
    rdc_giorni: int | None = None,
) -> bool:
    """Invia UNA mail aggregata con il resoconto degli OP/PN oltre soglia.

    Destinatari: CC/CAR di tutti gli OP coinvolti + lista fissa supervisori
    (config liste anomalie chiave `escalation_supervisori`). `rdc_rows` (automazione
    «RDC richiesto senza numero») aggiunge una sezione dedicata. Ritorna True se inviata.
    """
    from .escalation_config import LISTA_SUPERVISORI_KEY
    from .automazioni_service import op_portal_link
    from .fasi import destinatari_op

    def _quante(op) -> str:
        n = op.get("n_anomalie") or 0
        return f"{n} anomali{'a' if n == 1 else 'e'}"

    over_rows = [op for op in op_rows if op.get("over_threshold")]
    rdc_rows = list(rdc_rows or [])
    if not over_rows and not rdc_rows:
        return False

    # Arricchisci ogni OP con i nomi CC/CAR per la tabella
    enriched = []
    destinatari: list[str] = []
    for op in over_rows:
        recs = destinatari_op(op.get("op_id") or "")
        cc_car = ", ".join(
            f"{r.get('display') or r.get('email')}" for r in recs if (r.get("display") or r.get("email"))
        )
        destinatari.extend(_destinatari_resoconto(op.get("op_id") or "", recs))
        enriched.append({**op, "cc_car": cc_car, "url": op_portal_link(op.get("op_id") or "")})

    rdc_enriched = []
    for op in rdc_rows:
        recs = destinatari_op(op.get("op_id") or "")
        destinatari.extend(_destinatari_resoconto(op.get("op_id") or "", recs))
        rdc_enriched.append({
            **op,
            "url": op_portal_link(op.get("op_id") or ""),
            "cc_car": ", ".join(f"{r.get('display') or r.get('email')}" for r in recs if (r.get("display") or r.get("email"))),
        })

    destinatari.extend(_resolve_lista_config(LISTA_SUPERVISORI_KEY))

    seen = set()
    to_list = []
    for e in destinatari:
        k = str(e).strip().lower()
        if k and "@" in k and k not in seen:
            seen.add(k)
            to_list.append(str(e).strip())
    if not to_list:
        logger.info("send_escalation_resoconto: nessun destinatario")
        return False

    n_op = len(enriched)
    tot_anomalie = sum(op.get("n_anomalie") or 0 for op in enriched)
    n_rdc = sum(op.get("n_anomalie") or 0 for op in rdc_enriched)
    if n_op:
        subject = (
            f"[Novicrom Hub] {n_op} OP da controllare — {tot_anomalie} anomali"
            f"{'a' if tot_anomalie == 1 else 'e'} in attesa oltre {soglia_ore}h"
        )
        if n_rdc:
            subject += f" · {n_rdc} RDC senza numero"
    else:
        subject = f"[Novicrom Hub] {n_rdc} RDC da aprire senza numero"

    lines = []
    if enriched:
        lines += [
            f"Resoconto OP da controllare (anomalie in stato 'In attesa' da oltre {soglia_ore} ore).",
            "",
        ]
    for op in enriched:
        sn = ", ".join(op.get("seriali") or [])
        pn = f" · P/N {op['pn']}" if op.get("pn") else ""
        lines.append(
            f"  • OP {op['op_id']}{pn} — {_quante(op)} · ferma da {int(op.get('ore_max') or 0)}h"
            + (f" · S/N {sn}" if sn else "")
            + (f" · {op['cc_car']}" if op.get("cc_car") else "")
            + (f"\n    {op['url']}" if op.get("url") else "")
        )
    if rdc_enriched:
        lines += ["", f"RDC richiesto ma numero RDC ancora vuoto (da oltre {rdc_giorni or '-'} giorni):", ""]
        for op in rdc_enriched:
            pn = f" · P/N {op['pn']}" if op.get("pn") else ""
            lines.append(
                f"  • OP {op['op_id']}{pn} — {_quante(op)} · da {op.get('giorni_max', 0)} giorni"
                + (f" · {op['cc_car']}" if op.get("cc_car") else "")
                + (f"\n    {op['url']}" if op.get("url") else "")
            )
    lines += [
        "",
        "—",
        "NOVICROM HUB · Portale interno · Email automatica",
        "Non rispondere a questa email.",
    ]
    body_text = "\n".join(lines)

    body_html = render_to_string(
        "anomalie/email/anomalie_escalation_resoconto.html",
        {
            "op_rows": enriched,
            "n_op": n_op,
            "tot_anomalie": tot_anomalie,
            "soglia_ore": soglia_ore,
            "rdc_rows": rdc_enriched,
            "n_rdc": n_rdc,
            "rdc_giorni": rdc_giorni,
        },
    )

    sent, row = send_and_log_email(
        kind="escalation_resoconto",
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        from_email=from_email,
        to=to_list,
        context={"n_op": n_op, "tot_anomalie": tot_anomalie, "soglia_ore": soglia_ore},
        fail_silently=True,
    )
    if sent:
        logger.info("anomalie escalation resoconto inviato a=%s n_op=%s", to_list, n_op)
        return True
    _alert_admins_send_failure(
        context="resoconto escalation OP da controllare",
        detail=(
            f"Invio del resoconto a {len(to_list)} destinatari non riuscito: "
            f"{getattr(row, 'error', '') or 'errore SMTP'}"
        ),
    )
    return False


# ── Timeline / log azioni portale ───────────────────────────────────────────

def log_anomalia_portal_action(
    *,
    anomalia_id: int | None,
    op_id: str,
    action: str,
    user=None,
    legacy_user_id: int | None = None,
    user_display: str = "",
    previous_status: str = "",
    new_status: str = "",
    note: str = "",
    ip_address: str | None = None,
    user_agent: str = "",
    payload: dict | None = None,
) -> None:
    """Registra un'azione su anomalia eseguita dal portale (source=PORTAL).

    ``payload["modifiche"]``: ``[[campo, prima, dopo], ...]`` per il registro attività.

    Fire-and-forget: ogni errore viene assorbito e loggato, non deve mai far
    fallire il salvataggio dell'anomalia. Speculare a _write_action_log del
    flusso mail-action, così la timeline (AnomaliaActionLog) copre entrambi i
    canali. Senza anomalia_id il log e' inutile (non agganciabile all'OP) e si
    salta.
    """
    if not anomalia_id:
        return
    try:
        from anomalie.mail_action_models import AnomaliaActionLog

        AnomaliaActionLog.objects.create(
            anomalia_id=int(anomalia_id),
            op_id=str(op_id or "")[:100],
            user=user if (user is not None and getattr(user, "is_authenticated", False)) else None,
            legacy_user_id=legacy_user_id,
            user_display=str(user_display or "")[:200],
            action=str(action or "")[:32],
            previous_status=str(previous_status or "")[:100],
            new_status=str(new_status or "")[:100],
            note=str(note or ""),
            source=AnomaliaActionLog.Source.PORTAL,
            ip_address=ip_address,
            user_agent=str(user_agent or "")[:500],
            payload=payload or {},
        )
    except Exception:
        logger.warning("log_anomalia_portal_action: scrittura log fallita op=%s id=%s", op_id, anomalia_id, exc_info=True)
