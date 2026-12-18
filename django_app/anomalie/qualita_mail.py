"""Mail e notifiche delle richieste di informazioni e delle risposte.

Le richieste vanno nei due sensi: la qualità chiede a capocommessa e/o
controllore, il capocommessa e il controllore chiedono alla qualità (o fra
loro). La mail porta la domanda in evidenza, chi chiede, entro quando, e i dati
dell'anomalia (P/N, S/N, misure) per rispondere senza aprire il portale.
Capocommessa e controllore hanno anche un link monouso per rispondere senza
login (``/gestione-anomalie/mail-action/<token>/``, azione ``rispondi_info``);
la qualità risponde dal portale. La risposta torna a chi ha chiesto. Mai bloccanti.
"""
from __future__ import annotations

from anomalie.avvisi import invia_notifica as _invia_notifica
import logging
from datetime import timedelta

from django.utils import timezone

from .codice import codice_anomalia  # noqa: E402

logger = logging.getLogger(__name__)

AZIONE_RISPONDI = "rispondi_info"
TOKEN_ORE = 24 * 14


def _destinatari_legacy(anomalia_id: int, op_id: str, destinatari: list[str]) -> list[tuple[str, object]]:
    """``[(ruolo, utente_legacy)]`` di capocommessa dell'OP e controllore (autore)."""
    from .automazioni_service import _fetch
    from .mail_action_service import find_legacy_user_by_name
    from .views import _row_capocommessa

    from .incaricati import per_anomalie

    out = []
    incaricati = per_anomalie([anomalia_id]).get(int(anomalia_id)) or {}
    for ruolo in ("cc", "controllore", "qualita"):
        if ruolo in destinatari and ruolo in incaricati:
            # Ruolo affidato a una persona: la richiesta va a lei, non a chi lo ha di serie.
            try:
                from core.legacy_models import UtenteLegacy

                utente = UtenteLegacy.objects.filter(pk=incaricati[ruolo]["id"]).first()
                if utente is not None and all(u.pk != utente.pk for _r, u in out):
                    out.append((ruolo, utente))
            except Exception:
                logger.warning("richiesta info: incaricato %s non trovato id=%s", ruolo, anomalia_id, exc_info=True)
            destinatari = [d for d in destinatari if d != ruolo]
    if "cc" in destinatari:
        try:
            rows = _fetch("SELECT capocomessa FROM ordini_produzione WHERE title = %s", [op_id])
            capo = str(_row_capocommessa(rows[0]) or "").strip() if rows else ""
            utente = find_legacy_user_by_name(capo) if capo else None
            if utente is not None:
                out.append(("cc", utente))
        except Exception:
            logger.warning("richiesta info: capocommessa non trovato op=%s", op_id, exc_info=True)
    if "qualita" in destinatari:
        # Referenti qualità di Configurazione (gli stessi che decidono la qualità).
        try:
            from .views import _load_anomalie_lists

            for nome in (_load_anomalie_lists().get("referenti_rdc") or []):
                utente = find_legacy_user_by_name(str(nome or "").strip()) if nome else None
                if utente is not None and all(u.pk != utente.pk for _r, u in out):
                    out.append(("qualita", utente))
        except Exception:
            logger.warning("richiesta info: referenti qualità non trovati id=%s", anomalia_id, exc_info=True)
    if "controllore" in destinatari:
        try:
            from core.legacy_models import UtenteLegacy

            rows = _fetch("SELECT created_by_user_id FROM anomalie WHERE id = %s", [anomalia_id])
            uid = rows[0].get("created_by_user_id") if rows else None
            utente = UtenteLegacy.objects.filter(pk=int(uid)).first() if uid else None
            if utente is not None and all(u.pk != utente.pk for _r, u in out):
                out.append(("controllore", utente))
        except Exception:
            logger.warning("richiesta info: controllore non trovato id=%s", anomalia_id, exc_info=True)
    return out


def invia_richiesta_info(*, richiesta, op_id: str, seriale: str, descrizione: str, sollecito: bool = False) -> dict:
    """Notifica nel portale e mail a ogni destinatario (``sollecito``: la risposta è in ritardo)."""

    from . import flusso
    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link, op_url
    from .decisione_qualita import NOMI_RUOLO_RICHIESTA
    from .mail_action_models import AnomaliaMailActionToken

    esito = {"inviate": 0, "notificati": 0, "senza_email": []}
    mittente = richiesta.mittente_ruolo or "qualita"
    chi = richiesta.richiesta_da_display or "La qualità"
    chi_ruolo = NOMI_RUOLO_RICHIESTA.get(mittente, "qualità")
    codice = codice_anomalia(richiesta.anomalia_id)
    entro = richiesta.scadenza.strftime("%d/%m/%Y") if richiesta.scadenza else ""
    ctx = flusso.contesto(richiesta.anomalia_id, {"seriale": seriale, "descrizione": descrizione})
    domanda = (richiesta.messaggio or "").strip()
    escludi = set()
    try:
        from core.legacy_utils import get_legacy_user

        io = get_legacy_user(richiesta.richiesta_da) if richiesta.richiesta_da else None
        if io is not None:
            escludi.add(io.pk)  # chi chiede non scrive a se stesso
    except Exception:
        logger.warning("richiesta info: mittente non risolto", exc_info=True)
    for ruolo, utente in _destinatari_legacy(richiesta.anomalia_id, op_id, richiesta.destinatari or []):
        if utente.pk in escludi:
            continue
        try:
            testo = (f"OP {op_id}, {codice}: sollecito, {chi} aspetta la tua risposta"
                     f"{' dal ' + entro if entro else ''} — «{domanda[:200]}»" if sollecito else
                     f"OP {op_id}, {codice} (S/N {seriale or '—'}): {chi} ({chi_ruolo}) ti chiede: «{domanda[:250]}»"
                     f"{' — entro il ' + entro if entro else ''}")
            _invia_notifica(legacy_user_id=utente.pk, tipo="anomalia_da_gestire", messaggio=testo[:500],
                            url_azione=op_url(op_id))
            esito["notificati"] += 1
        except Exception:
            logger.warning("richiesta info: notifica fallita uid=%s", utente.pk, exc_info=True)
        email, nome = contatto_operatore(utente.pk)
        if not email:
            esito["senza_email"].append(getattr(utente, "nome", "") or str(utente.pk))
            continue
        link = ""
        if ruolo in ("cc", "controllore"):
            try:
                from core.accounts.portal_links import portal_link

                token = AnomaliaMailActionToken.objects.create(
                    recipient_legacy_user_id=utente.pk, recipient_email=email, recipient_display=nome or email,
                    op_id=op_id, op_nominativo=op_id, anomalie_ids=[richiesta.anomalia_id], anomalie_snapshot=[],
                    action=AZIONE_RISPONDI, expires_at=timezone.now() + timedelta(hours=TOKEN_ORE),
                )
                link = portal_link(f"/gestione-anomalie/mail-action/{token.token}/")
            except Exception:
                logger.warning("richiesta info: link di risposta non creato", exc_info=True)
        portale = op_portal_link(op_id)
        ruolo_txt = NOMI_RUOLO_RICHIESTA.get(ruolo, ruolo)
        # Oggetto: la domanda stessa, così si capisce dall'elenco della posta.
        subject = (f"[Novicrom Hub] {'SOLLECITO · ' if sollecito else ''}OP {op_id} · {codice} — "
                   f"{chi} chiede: {domanda[:90]}{'…' if len(domanda) > 90 else ''}")
        lines = [f"{chi} ({chi_ruolo}) ti chiede un'informazione sull'anomalia {codice} (rispondi come {ruolo_txt}).", "",
                 "DOMANDA:", f"  {domanda}", "",
                 f"Risposta attesa: {'entro il ' + entro if entro else 'appena possibile'}"
                 f"{' — IN RITARDO' if sollecito else ''}", "",
                 f"Anomalia {codice} · OP {op_id}"]
        lines += [f"  {k}: {v}" for k, v in flusso.righe_contesto(ctx)]
        lines.append("")
        if link:
            lines.append(f"Rispondi qui (senza accesso): {link}")
        if portale:
            lines.append(f"{'Oppure in' if link else 'Rispondi in'} Gestione anomalie: {portale}")
        html = _render_mail(
            badge="Sollecito: risposta in ritardo" if sollecito else "Richiesta di informazioni",
            eyebrow=f"OP {op_id} · {codice}",
            title=f"{chi} ti chiede: «{domanda[:160]}{'…' if len(domanda) > 160 else ''}»",
            intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}{chi} ({chi_ruolo}) aspetta la tua risposta come "
                  f"{ruolo_txt}{', entro il ' + entro if entro else ''}"
                  f"{'. La risposta è in ritardo' if sollecito else ''}. Finché non rispondi l'anomalia resta "
                  f"in carico a te.{' Domanda completa: «' + domanda[:1500] + '»' if len(domanda) > 160 else ''}",
            kpis=[{"value": entro or "appena possibile", "label": "Risposta attesa"},
                  {"value": chi, "label": f"Chiede ({chi_ruolo})"}],
            columns=["", "Anomalia"], rows=flusso.righe_contesto(ctx),
            cta_url=link or portale, cta_label="Rispondi",
        )
        if _send(kind="richiesta_info_sollecito" if sollecito else "richiesta_info", subject=subject, lines=lines,
                 html=html, to=[email], op_id=op_id,
                 context={"anomalia_id": richiesta.anomalia_id, "richiesta": richiesta.pk, "ruolo": ruolo}):
            esito["inviate"] += 1
    return esito


def invia_risposta_info(*, richiesta, op_id: str, seriale: str) -> None:
    """Avvisa chi ha chiesto le informazioni che è arrivata la risposta."""

    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link, op_url

    utente_dj = richiesta.richiesta_da
    if utente_dj is None:
        return
    try:
        from core.legacy_utils import get_legacy_user

        legacy = get_legacy_user(utente_dj)
    except Exception:
        legacy = None
    if legacy is None:
        return
    chi = richiesta.risposta_da_display or "Il capocommessa"
    codice = codice_anomalia(richiesta.anomalia_id)
    try:
        _invia_notifica(
            legacy_user_id=legacy.pk, tipo="anomalia_da_gestire",
            messaggio=(f"OP {op_id}, {codice} (S/N {seriale or '—'}): {chi} ha risposto — "
                       f"«{(richiesta.risposta or '')[:250]}». Tocca a te decidere.")[:500],
            url_azione=op_url(op_id),
        )
    except Exception:
        logger.warning("risposta info: notifica fallita", exc_info=True)
    email, nome = contatto_operatore(legacy.pk)
    if not email:
        return
    from . import flusso

    portale = op_portal_link(op_id)
    try:
        riga = flusso._righe_aperte([richiesta.anomalia_id]).get(int(richiesta.anomalia_id)) or {}
    except Exception:
        logger.warning("risposta info: anomalia non letta id=%s", richiesta.anomalia_id, exc_info=True)
        riga = {}
    ctx = flusso.contesto(richiesta.anomalia_id, {"seriale": seriale, "descrizione": riga.get("descrizione") or ""})
    risposta = (richiesta.risposta or "").strip()
    lines = [f"{chi} ha risposto alla tua richiesta di informazioni sull'anomalia {codice}.", "",
             "Avevi chiesto:", f"  {richiesta.messaggio}", "", "RISPOSTA:", f"  {risposta}", "",
             "Ora l'anomalia è di nuovo in carico a te: apri e decidi il passo successivo.", ""]
    if portale:
        lines.append(f"Gestione anomalie: {portale}")
    html = _render_mail(
        badge="Risposta ricevuta: tocca a te", eyebrow=f"OP {op_id} · {codice}",
        title=f"{chi} ha risposto: «{risposta[:160]}{'…' if len(risposta) > 160 else ''}»",
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}l'anomalia è di nuovo in carico a te: "
              "apri e decidi il passo successivo.",
        columns=["", "Dettaglio"],
        rows=[["Avevi chiesto", richiesta.messaggio[:600]], ["Risposta", risposta[:1500]],
              *[r for r in flusso.righe_contesto(ctx) if r[0] in ("P/N", "S/N") or (r[0] == "Anomalia" and r[1] != "—")]],
        cta_url=portale, cta_label="Apri e decidi",
    )
    _send(kind="risposta_info",
          subject=f"[Novicrom Hub] OP {op_id} · {codice} — {chi} ha risposto: {risposta[:90]}",
          lines=lines, html=html, to=[email], op_id=op_id,
          context={"anomalia_id": richiesta.anomalia_id, "richiesta": richiesta.pk})
