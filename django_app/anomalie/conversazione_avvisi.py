"""Avvisi dei messaggi della conversazione: chi è citato con @nome e chi ha l'anomalia in carico
(da chiusa non è in carico a nessuno: capocommessa, chi l'ha segnalata e chi l'ha chiusa).

La mail è quella unica per persona e OP delle anomalie affidate (``incaricati.invia_affidate_in_attesa``):
qui si mettono in coda le righe e si scrive il testo. Le note interne non avvisano nessuno.
"""
from __future__ import annotations

import json
import logging

from .avvisi import invia_notifica as _invia_notifica

logger = logging.getLogger(__name__)

MAX_MENZIONI = 20


def menzioni_nel_testo(grezzo, testo: str) -> list[dict]:
    """Le persone indicate dalla pagina il cui «@Nome Cognome» è davvero nel testo."""
    from .incaricati import persona, puo_essere_citato

    try:
        ids = json.loads(grezzo or "[]")
    except (TypeError, ValueError):
        return []
    out = []
    for uid in (ids if isinstance(ids, list) else [])[:MAX_MENZIONI]:
        p = persona(uid)
        if p and p.get("nome") and f"@{p['nome']}".lower() in testo.lower() and all(x["id"] != p["id"] for x in out) \
                and puo_essere_citato(p["id"]):
            out.append({"id": int(p["id"]), "nome": p["nome"]})
    return out


def _utente_django(legacy_id):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.filter(profile__legacy_user_id=int(legacy_id), is_active=True).first()


def vede_op(legacy_id, op_id: str) -> bool:
    """La persona (non chi sta scrivendo) può aprire l'OP: stessa regola delle pagine."""
    from django.test import RequestFactory

    from .views import _can_view_anomalie_for_op

    try:
        utente = _utente_django(legacy_id)
        if utente is None:
            return False
        richiesta = RequestFactory().get("/gestione-anomalie")
        richiesta.user = utente
        return bool(_can_view_anomalie_for_op(richiesta, op_id))
    except Exception:
        logger.warning("messaggi: accesso all'OP non verificato persona=%s", legacy_id, exc_info=True)
        return False


def _in_carico(anomalia_id: int, op_id: str, row: dict) -> list[int]:
    """``utenti.id`` di chi ha l'anomalia in carico adesso."""
    from . import decisione_qualita as dq
    from .incaricati import nome_di_serie
    from .mail_action_service import find_legacy_user_by_name
    from .qualita_mail import _destinatari_legacy

    info = dq.info_per_anomalie([anomalia_id]).get(anomalia_id)
    ruoli = dq.ruoli_in_carico(row, info)
    out = [int(r[2:]) for r in ruoli if str(r).startswith("p:") and str(r)[2:].isdigit()]
    out += [int(u.pk) for _r, u in _destinatari_legacy(anomalia_id, op_id, sorted(ruoli))]
    nomi = list((info or {}).get("car_assegnati") or []) if dq.RUOLO_CAR in ruoli else []
    incaricati = (info or {}).get("incaricati") or {}
    if "car_op" in ruoli and "car_op" in incaricati:
        out.append(int(incaricati["car_op"]["id"]))
    elif "car_op" in ruoli:
        nomi.append(nome_di_serie("car_op", row, info))
    for nome in nomi:
        u = find_legacy_user_by_name(nome)
        if u is not None:
            out.append(int(u.pk))
    return list(dict.fromkeys(out))


def _chi_ha_chiuso(anomalia_id: int) -> int | None:
    from django.db.models import Q

    from .mail_action_models import AnomaliaActionLog

    return (AnomaliaActionLog.objects.filter(anomalia_id=anomalia_id, legacy_user_id__isnull=False)
            .filter(Q(action="chiudi") | Q(new_status="Chiusa")).exclude(action="corretta")
            .order_by("-created_at", "-id").values_list("legacy_user_id", flat=True).first())


def _interessati(anomalia_id, op_id: str, *, chiusa: bool) -> list[tuple[str, int]]:
    """``[(ruolo, utenti.id)]`` senza doppioni: capocommessa, chi l'ha segnalata e, se è chiusa, chi l'ha chiusa."""
    from .qualita_mail import _destinatari_legacy

    ruoli = ["cc", "controllore"] if anomalia_id else ["cc"]
    out = [(r, int(u.pk)) for r, u in _destinatari_legacy(int(anomalia_id or 0), op_id, ruoli)]
    if anomalia_id and chiusa:
        uid = _chi_ha_chiuso(int(anomalia_id))
        # Può aver cambiato ruolo da quando l'ha chiusa: il testo va solo a chi vede ancora l'OP.
        if uid is not None and all(uid != x for _r, x in out) and vede_op(uid, op_id):
            out.append(("chiusura", int(uid)))
    unici: dict[int, str] = {}
    for r, uid in out:
        unici.setdefault(uid, r)
    return [(r, uid) for uid, r in unici.items()]


def _senza_citazione(anomalia_id, op_id: str, row: dict | None) -> list[int]:
    """``utenti.id`` di chi riceve la mail di un messaggio anche se non è citato."""
    if not anomalia_id or row is None:
        return []
    if row.get("chiudere"):
        return [uid for _r, uid in _interessati(anomalia_id, op_id, chiusa=True)]
    return _in_carico(int(anomalia_id), op_id, row)


ETICHETTE_INTERESSATI = {"cc": "capocommessa", "controllore": "l'ha segnalata", "chiusura": "l'ha chiusa"}


def destinatari(request, anomalia_id, op_id: str, row: dict | None) -> dict:
    """Per chi sta per scrivere: ``mail`` = nomi di chi riceve comunque la mail, ``suggeriti`` = persone
    da citare con un clic. Chi scrive non compare."""
    from .automazioni_service import contatto_operatore
    from .incaricati import persona, puo_essere_citato
    from .views import _request_legacy_user_id

    me = _request_legacy_user_id(request)
    me = int(me) if me is not None else None
    mail = []
    for uid in _senza_citazione(anomalia_id, op_id, row):
        if uid != me and contatto_operatore(uid)[0]:
            mail.append((persona(uid) or {}).get("nome") or contatto_operatore(uid)[1])
    suggeriti = []
    for ruolo, uid in _interessati(anomalia_id, op_id, chiusa=bool((row or {}).get("chiudere"))):
        p = persona(uid) if uid != me else None
        if p and p.get("nome") and puo_essere_citato(uid):
            suggeriti.append({"id": uid, "nome": p["nome"], "ruolo": ETICHETTE_INTERESSATI[ruolo]})
    return {"mail": [n for n in dict.fromkeys(mail) if n], "suggeriti": suggeriti}


def avvisa(request, m, row: dict | None) -> dict:
    """Notifica subito a chi è citato, riga nella mail unica a citati e a chi ha l'anomalia in carico
    (da chiusa: ``_interessati``). ``nessuno`` = il messaggio non avvisa proprio nessuno.
    Ritorna ``{"citati": [...], "non_vedono": [...]}`` e, se serve, ``solo_mail`` (notifiche
    spente per tutti dall'amministratore) e ``senza_avviso`` (né notifica né indirizzo mail). Mai bloccante."""
    from core.notifiche_meta import notifica_categoria
    from core.notifiche_prefs import is_category_enabled_globally

    from .automazioni_service import contatto_operatore, op_url
    from .codice import codice_anomalia
    from .quality_models import AnomaliaAffidataInAttesa
    from .views import _request_legacy_user_id

    esito = {"citati": [], "non_vedono": []}
    if m.interno:
        return esito
    try:
        me = _request_legacy_user_id(request)
        dove = codice_anomalia(m.anomalia_id) if m.anomalia_id else "conversazione generale"
        citati = []
        for p in m.menzioni or []:
            if me is not None and p["id"] == int(me):
                continue
            # Chi non vede l'OP non riceve il testo: lo si dice a chi scrive.
            if not vede_op(p["id"], m.op_id):
                esito["non_vedono"].append(p["nome"])
                continue
            citati.append(p["id"])
            esito["citati"].append(p["nome"])
            # Citato per nome: la notifica arriva anche a chi le ha spente nelle sue preferenze. La ferma solo
            # l'interruttore dell'amministratore, e chi scrive lo deve sapere.
            if not is_category_enabled_globally(notifica_categoria("anomalia_da_gestire")):
                esito.setdefault("solo_mail" if contatto_operatore(p["id"])[0] else "senza_avviso", []).append(p["nome"])
            try:
                _invia_notifica(legacy_user_id=p["id"], tipo="anomalia_da_gestire", url_azione=op_url(m.op_id), ignora_preferenza=True,
                                messaggio=f"OP {m.op_id}, {dove}: {m.autore_display} ti ha citato — {m.testo}"[:500])
            except Exception:
                logger.warning("messaggi: notifica non creata messaggio=%s", m.pk, exc_info=True)
        persone = list(citati)
        chiusa = bool((row or {}).get("chiudere"))
        persone += [u for u in _senza_citazione(m.anomalia_id, m.op_id, row) if u not in persone]
        in_coda = 0
        for uid in persone:
            if (me is not None and uid == int(me)) or not contatto_operatore(uid)[0]:
                continue
            AnomaliaAffidataInAttesa.objects.create(
                legacy_user_id=uid, op_key=m.op_key, op_id=m.op_id, anomalia_id=m.anomalia_id, messaggio_id=m.pk,
                da=m.autore_display, ruolo="citato" if uid in citati else "chiusa" if chiusa else "",
                verifica_incarico=False)
            in_coda += 1
        # Chi è citato ma non raggiungibile è già in «senza_avviso» o «non_vedono».
        if not in_coda and not citati and not esito["non_vedono"]:
            esito["nessuno"] = True
    except Exception:
        logger.warning("messaggi: avvisi non preparati messaggio=%s", m.pk, exc_info=True)
    return esito


def ancora_da_leggere(riga) -> bool:
    """Il messaggio c'è ancora e la persona non l'ha già letto nel portale."""
    from .conversazione import _thread
    from .conversazione_models import AnomaliaLettura, AnomaliaMessaggio

    if not AnomaliaMessaggio.objects.filter(pk=riga.messaggio_id, interno=False).exists():
        return False
    return not AnomaliaLettura.objects.filter(
        utente__profile__legacy_user_id=riga.legacy_user_id, thread=_thread(riga.anomalia_id, riga.op_id),
        ultimo_id__gte=riga.messaggio_id).exists()


def mail_messaggi(*, email: str, nome: str, op_id: str, righe: list) -> bool:
    """Mail unica con i messaggi non letti e, se ci sono, le anomalie affidate negli stessi minuti."""
    from .automazioni_service import _render_mail, _send, op_portal_link
    from .codice import codice_anomalia
    from .conversazione_models import AnomaliaMessaggio

    testi = {m.pk: m for m in AnomaliaMessaggio.objects.filter(
        pk__in=[r.messaggio_id for r in righe if r.messaggio_id], interno=False)}
    tabella, affidate, messaggi, citato = [], 0, 0, False
    for r in righe:
        codice = codice_anomalia(r.anomalia_id) if r.anomalia_id else "Generale OP"
        if r.messaggio_id:
            m = testi.get(r.messaggio_id)
            if m is None:
                continue
            messaggi += 1
            citato = citato or r.ruolo == "citato"
            file = ", ".join(str(f.get("name") or "") for f in (m.allegati or []) if isinstance(f, dict))
            testo = m.testo[:600] + (f" [allegati: {file}]" if file else "")
            if (m.cita or {}).get("testo"):
                testo = f"«{m.cita['testo']}» — {testo}"
            tabella.append([codice, r.da or "—", testo.strip()])
        else:
            affidate += 1
            cosa = " · ".join(x for x in (f"S/N {r.seriale}" if r.seriale else "", (r.descrizione or "")[:160], r.nota) if x)
            tabella.append([codice, r.da or "—", f"Anomalia affidata a te: {cosa or '—'}"])
    if not tabella:
        return True
    portale = op_portal_link(op_id)
    token, link = _link_risposta(email=email, nome=nome, op_id=op_id, righe=righe)
    cosa_msg = "un messaggio" if messaggi == 1 else f"{messaggi} messaggi"
    cosa = cosa_msg + (f" e {'un’anomalia affidata' if affidate == 1 else f'{affidate} anomalie affidate'} a te" if affidate else "")
    codici = list(dict.fromkeys(x[0] for x in tabella))
    subject = f"[Novicrom Hub] OP {op_id}{' · ' + codici[0] if len(codici) == 1 else ''} — {cosa}"
    # Anomalia chiusa: non è in carico a nessuno, la mail dice perché arriva e come riprenderla.
    da_chiusa = any(r.ruolo == "chiusa" for r in righe) and all(r.ruolo == "chiusa" for r in righe if r.messaggio_id)
    perche = ("ti hanno citato" if citato else "l'anomalia è chiusa e tu l'hai seguita" if da_chiusa and not affidate
              else "hai l'anomalia in carico")
    riprendi = "Se c'è ancora da lavorarci, aprila in Gestione anomalie e premi «Riapri anomalia»." if da_chiusa else ""
    lines = [f"{cosa[:1].upper() + cosa[1:]} sull'OP {op_id} ({perche}).", ""]
    lines += [f"  • {c} · {da}: {t}" for c, da, t in tabella]
    lines.append("")
    if riprendi:
        lines += [riprendi, ""]
    if link:
        lines.append(f"Rispondi qui (senza accesso): {link}")
    if portale:
        lines.append(f"{'Oppure in' if link else 'Leggi e rispondi in'} Gestione anomalie: {portale}")
    html = _render_mail(
        badge="Conversazione", eyebrow=f"OP {op_id}", title=f"{cosa[:1].upper() + cosa[1:]}",
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}{perche}: ecco cosa non hai ancora letto.{' ' + riprendi if riprendi else ''}",
        columns=["Anomalia", "Da", "Messaggio"], rows=tabella,
        cta_url=link or portale, cta_label="Rispondi" if link else "Leggi e rispondi",
        cta2_url=portale if link else "", cta2_label="Apri in Gestione anomalie",
    )
    ok = bool(_send(kind="anomalia_incaricato" if affidate else "messaggi", subject=subject, lines=lines, html=html,
                      to=[email], op_id=op_id, context={"messaggi": sorted(testi), "affidate": affidate}))
    if not ok and token is not None:
        token.delete()  # si ritenta con un link nuovo
    return ok


def _link_risposta(*, email: str, nome: str, op_id: str, righe: list):
    """``(token, indirizzo)`` per rispondere dalla mail; ``(None, "")`` se non si può. Mai bloccante."""
    from core.accounts.portal_links import portal_link

    from .conversazione_mail import crea_link

    try:
        token = crea_link(legacy_id=righe[0].legacy_user_id, email=email, nome=nome, op_id=op_id, righe=righe)
        if token is not None:
            return token, portal_link(f"/gestione-anomalie/mail-action/{token.token}/")
    except Exception:
        logger.warning("messaggi: link di risposta non creato", exc_info=True)
    return None, ""
