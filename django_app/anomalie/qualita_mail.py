"""Mail e notifiche delle richieste di informazioni e delle risposte.

Le richieste vanno nei due sensi: la qualità chiede a capocommessa e/o
controllore, il capocommessa e il controllore chiedono alla qualità (o fra
loro). La mail porta la domanda in evidenza, chi chiede, entro quando, e i dati
dell'anomalia (P/N, S/N, misure) per rispondere senza aprire il portale.
Capocommessa e controllore hanno anche un link monouso per rispondere senza
login (``/gestione-anomalie/mail-action/<token>/``, azione ``rispondi_info``);
la qualità risponde dal portale. La risposta torna a chi ha chiesto. Mai bloccanti.

La notifica nel portale è immediata; la mail parte una sola per persona e OP con
tutte le domande, dopo ``incaricati.MINUTI_ATTESA_MAIL`` minuti senza domande nuove
sull'OP. Dal 22/12/2026 non ci sono più solleciti automatici delle richieste.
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


def _destinatari_richiesta(richiesta, op_id: str) -> list[tuple[str, object]]:
    """Chi deve rispondere, meno chi ha chiesto (non scrive a se stesso)."""
    escludi = set()
    try:
        from core.legacy_utils import get_legacy_user

        io = get_legacy_user(richiesta.richiesta_da) if richiesta.richiesta_da else None
        if io is not None:
            escludi.add(io.pk)
    except Exception:
        logger.warning("richiesta info: mittente non risolto", exc_info=True)
    return [(r, u) for r, u in _destinatari_legacy(richiesta.anomalia_id, op_id, richiesta.destinatari or [])
            if u.pk not in escludi]


def invia_richiesta_info(*, richiesta, op_id: str, seriale: str, descrizione: str) -> dict:
    """Notifica nel portale subito a ogni destinatario. La mail resta in coda: parte una sola
    per persona e OP con tutte le domande, quando sull'OP non ne arrivano di nuove da
    ``MINUTI_ATTESA_MAIL`` minuti (``invia_richieste_in_attesa``)."""

    from .automazioni_service import contatto_operatore, op_url
    from .decisione_qualita import NOMI_RUOLO_RICHIESTA
    from .incaricati import MINUTI_ATTESA_MAIL

    esito = {"inviate": 0, "notificati": 0, "senza_email": [], "mail_in_coda": 0, "minuti": MINUTI_ATTESA_MAIL}
    chi = richiesta.richiesta_da_display or "La qualità"
    chi_ruolo = NOMI_RUOLO_RICHIESTA.get(richiesta.mittente_ruolo or "qualita", "qualità")
    codice = codice_anomalia(richiesta.anomalia_id)
    entro = richiesta.scadenza.strftime("%d/%m/%Y") if richiesta.scadenza else ""
    domanda = (richiesta.messaggio or "").strip()
    for _ruolo, utente in _destinatari_richiesta(richiesta, op_id):
        try:
            testo = (f"OP {op_id}, {codice} (S/N {seriale or '—'}): {chi} ({chi_ruolo}) ti chiede: «{domanda[:250]}»"
                     f"{' — entro il ' + entro if entro else ''}")
            _invia_notifica(legacy_user_id=utente.pk, tipo="anomalia_da_gestire", messaggio=testo[:500],
                            url_azione=op_url(op_id))
            esito["notificati"] += 1
        except Exception:
            logger.warning("richiesta info: notifica fallita uid=%s", utente.pk, exc_info=True)
        if contatto_operatore(utente.pk)[0]:
            esito["mail_in_coda"] += 1
        else:
            esito["senza_email"].append(getattr(utente, "nome", "") or str(utente.pk))
    return esito


def invia_richieste_in_attesa(*, minuti: int | None = None, now=None) -> dict:
    """Manda le mail delle domande in coda: una per persona e OP, quando l'ultima domanda
    sull'OP ha almeno ``minuti`` minuti. Le domande già risposte o su anomalie chiuse non
    partono. Se nessuna mail del gruppo parte (posta ferma) si ritenta, fino a
    ``MAX_TENTATIVI_MAIL``."""
    from datetime import timedelta as _td

    from . import flusso
    from .automazioni_service import contatto_operatore
    from .incaricati import MAX_TENTATIVI_MAIL, MINUTI_ATTESA_MAIL
    from .quality_models import AnomaliaRichiestaInfo

    now = now or timezone.now()
    minuti = MINUTI_ATTESA_MAIL if minuti is None else int(minuti)
    out = {"inviate": 0, "richieste": 0, "fallite": 0, "abbandonate": 0, "saltate": 0}
    coda = list(AnomaliaRichiestaInfo.objects.filter(mail_il__isnull=True).order_by("created_at", "id"))
    if not coda:
        return out
    righe = flusso._righe_aperte(r.anomalia_id for r in coda)
    superate = [r.pk for r in coda if r.risposta_il is not None or r.anomalia_id not in righe]
    if superate:
        AnomaliaRichiestaInfo.objects.filter(pk__in=superate).update(mail_il=now)
        out["saltate"] += len(superate)
    gruppi: dict[str, list] = {}
    for r in coda:
        if r.pk not in superate:
            gruppi.setdefault(str(righe[r.anomalia_id].get("ex_op_nominativo") or "").strip(), []).append(r)
    limite = now - _td(minutes=minuti)
    for op_id, richieste in gruppi.items():
        if max(r.created_at for r in richieste) > limite:
            continue  # domande ancora in arrivo sull'OP: si aspetta
        persone: dict[int, dict] = {}
        for r in richieste:
            try:
                for ruolo, utente in _destinatari_richiesta(r, op_id):
                    persone.setdefault(int(utente.pk), {"voci": []})["voci"].append((ruolo, r, righe[r.anomalia_id]))
            except Exception:
                logger.warning("richieste in coda: destinatari non letti richiesta=%s", r.pk, exc_info=True)
        provate = riuscite = 0
        for uid, p in persone.items():
            email, nome = contatto_operatore(uid)
            if not email:
                continue
            provate += 1
            try:
                if _mail_richieste(uid=uid, email=email, nome=nome, op_id=op_id, voci=p["voci"]):
                    riuscite += 1
                    out["inviate"] += 1
            except Exception:
                logger.warning("richieste in coda: mail non inviata persona=%s op=%s", uid, op_id, exc_info=True)
        ids = [r.pk for r in richieste]
        if riuscite or not provate:
            AnomaliaRichiestaInfo.objects.filter(pk__in=ids).update(mail_il=now)
            out["richieste"] += len(ids)
            out["fallite"] += provate - riuscite
            continue
        tentativi = max(r.mail_tentativi or 0 for r in richieste) + 1
        if tentativi >= MAX_TENTATIVI_MAIL:
            AnomaliaRichiestaInfo.objects.filter(pk__in=ids).update(mail_tentativi=tentativi, mail_il=now)
            out["abbandonate"] += 1
            logger.error("richieste in coda: abbandonate dopo %s tentativi op=%s", tentativi, op_id)
        else:
            AnomaliaRichiestaInfo.objects.filter(pk__in=ids).update(mail_tentativi=tentativi)
            out["fallite"] += 1
    return out


def _mail_richieste(*, uid: int, email: str, nome: str, op_id: str, voci: list) -> bool:
    """Una mail con tutte le domande dell'OP rivolte alla persona. Con una domanda sola resta
    la mail di sempre (la domanda nell'oggetto e nel titolo); con più domande, una tabella."""
    from . import flusso
    from .automazioni_service import _render_mail, _send, op_portal_link
    from .decisione_qualita import NOMI_RUOLO_RICHIESTA
    from .mail_action_models import AnomaliaMailActionToken

    ids = list(dict.fromkeys(int(r.anomalia_id) for _ruolo, r, _row in voci))
    link, token = "", None
    if any(ruolo in ("cc", "controllore") for ruolo, _r, _row in voci):
        try:
            from core.accounts.portal_links import portal_link

            token = AnomaliaMailActionToken.objects.create(
                recipient_legacy_user_id=uid, recipient_email=email, recipient_display=nome or email,
                op_id=op_id, op_nominativo=op_id,
                anomalie_ids=[int(r.anomalia_id) for ruolo, r, _row in voci if ruolo in ("cc", "controllore")],
                anomalie_snapshot=[], action=AZIONE_RISPONDI, expires_at=timezone.now() + timedelta(hours=TOKEN_ORE),
            )
            link = portal_link(f"/gestione-anomalie/mail-action/{token.token}/")
        except Exception:
            logger.warning("richiesta info: link di risposta non creato", exc_info=True)
    portale = op_portal_link(op_id)
    saluto = f"Buongiorno {nome}, " if nome else ""
    if len(voci) == 1:
        ruolo, richiesta, row = voci[0]
        chi = richiesta.richiesta_da_display or "La qualità"
        chi_ruolo = NOMI_RUOLO_RICHIESTA.get(richiesta.mittente_ruolo or "qualita", "qualità")
        ruolo_txt = NOMI_RUOLO_RICHIESTA.get(ruolo, ruolo)
        codice = codice_anomalia(richiesta.anomalia_id)
        entro = richiesta.scadenza.strftime("%d/%m/%Y") if richiesta.scadenza else ""
        domanda = (richiesta.messaggio or "").strip()
        ctx = flusso.contesto(richiesta.anomalia_id, {"seriale": str(row.get("seriale") or ""),
                                                      "descrizione": str(row.get("descrizione") or "")})
        subject = (f"[Novicrom Hub] OP {op_id} · {codice} — "
                   f"{chi} chiede: {domanda[:90]}{'…' if len(domanda) > 90 else ''}")
        lines = [f"{chi} ({chi_ruolo}) ti chiede un'informazione sull'anomalia {codice} (rispondi come {ruolo_txt}).", "",
                 "DOMANDA:", f"  {domanda}", "",
                 f"Risposta attesa: {'entro il ' + entro if entro else 'appena possibile'}", "",
                 f"Anomalia {codice} · OP {op_id}"]
        lines += [f"  {k}: {v}" for k, v in flusso.righe_contesto(ctx)]
        html_args = dict(
            badge="Richiesta di informazioni", eyebrow=f"OP {op_id} · {codice}",
            title=f"{chi} ti chiede: «{domanda[:160]}{'…' if len(domanda) > 160 else ''}»",
            intro=f"{saluto}{chi} ({chi_ruolo}) aspetta la tua risposta come {ruolo_txt}"
                  f"{', entro il ' + entro if entro else ''}. Finché non rispondi l'anomalia resta in carico a te."
                  f"{' Domanda completa: «' + domanda[:1500] + '»' if len(domanda) > 160 else ''}",
            kpis=[{"value": entro or "appena possibile", "label": "Risposta attesa"},
                  {"value": chi, "label": f"Chiede ({chi_ruolo})"}],
            columns=["", "Anomalia"], rows=flusso.righe_contesto(ctx),
        )
    else:
        tabella = []
        for ruolo, r, row in voci:
            entro = r.scadenza.strftime("%d/%m/%Y") if r.scadenza else "appena possibile"
            tabella.append([codice_anomalia(r.anomalia_id), str(row.get("seriale") or "—"),
                            (r.messaggio or "").strip()[:600], r.richiesta_da_display or "La qualità", entro])
        chi_tutti = list(dict.fromkeys(t[3] for t in tabella))
        chi = chi_tutti[0] if len(chi_tutti) == 1 else "La qualità e i colleghi"
        subject = (f"[Novicrom Hub] OP {op_id} — {len(voci)} domande per te"
                   f"{f' su {len(ids)} anomalie' if len(ids) != len(voci) else ''}")
        lines = [f"{chi} ti {'chiede' if len(chi_tutti) == 1 else 'chiedono'} {len(voci)} informazioni "
                 f"sull'OP {op_id}.", ""]
        lines += [f"  • {c} · S/N {sn} · {da} (risposta {'entro il ' + e if e[0].isdigit() else e}): {d}"
                  for c, sn, d, da, e in tabella]
        html_args = dict(
            badge="Richieste di informazioni", eyebrow=f"OP {op_id}",
            title=f"{len(voci)} domande per te sull'OP {op_id}",
            intro=f"{saluto}finché non rispondi le anomalie restano in carico a te. "
                  "Con il pulsante rispondi a tutte nella stessa pagina.",
            columns=["Anomalia", "S/N", "Domanda", "Chiede", "Risposta attesa"], rows=tabella,
        )
    lines.append("")
    if link:
        lines.append(f"Rispondi qui (senza accesso): {link}")
    if portale:
        lines.append(f"{'Oppure in' if link else 'Rispondi in'} Gestione anomalie: {portale}")
    html = _render_mail(**html_args, cta_url=link or portale, cta_label="Rispondi")
    ok = bool(_send(kind="richiesta_info", subject=subject, lines=lines, html=html, to=[email], op_id=op_id,
                    context={"anomalie_id": ids, "richieste": [r.pk for _x, r, _y in voci]}))
    if not ok and token is not None:
        token.delete()  # al prossimo tentativo un link nuovo
    return ok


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
