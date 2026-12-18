"""«Rispondi dalla mail»: la pagina aperta dal link personale della mail dei messaggi.

Stesso link a token delle altre mail (``/gestione-anomalie/mail-action/<token>/``), monouso. Mostra
solo le conversazioni citate in quella mail, con gli accessi che la persona ha adesso, e mai le note interne.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.http import HttpRequest
from django.shortcuts import redirect, render
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

AZIONE = "rispondi_messaggi"
# Voci mostrate per conversazione; la pagina dice quante ne ha lasciate fuori.
MAX_VOCI = 30


def richiesta_di(legacy_id):
    """Una richiesta con l'utente del destinatario: serve alle regole di accesso, che partono da lì."""
    from .conversazione_avvisi import _utente_django

    utente = _utente_django(legacy_id) if legacy_id else None
    if utente is None:
        return None
    richiesta = RequestFactory().get("/gestione-anomalie")
    richiesta.user = utente
    return richiesta


def crea_link(*, legacy_id, email: str, nome: str, op_id: str, righe: list):
    """Token del link «Leggi e rispondi», o None se la persona non vede l'OP nel portale."""
    from .conversazione_avvisi import vede_op
    from .mail_action_models import AnomaliaMailActionToken
    from .qualita_mail import TOKEN_ORE

    messaggi = [r for r in righe if r.messaggio_id]
    if not messaggi or not vede_op(legacy_id, op_id):
        return None
    return AnomaliaMailActionToken.objects.create(
        recipient_legacy_user_id=int(legacy_id), recipient_email=email, recipient_display=(nome or email)[:200],
        op_id=op_id[:100], op_nominativo=op_id[:255], anomalie_snapshot=[], action=AZIONE,
        anomalie_ids=list(dict.fromkeys(r.anomalia_id for r in messaggi if r.anomalia_id)),
        payload={"generale": any(not r.anomalia_id for r in messaggi),
                 "messaggi": sorted({r.messaggio_id for r in messaggi})},
        expires_at=timezone.now() + timedelta(hours=TOKEN_ORE),
    )


def voci_pagina(anomalia_id, op_id: str, richiesta, *, senza_domande=()) -> tuple[list[dict], int]:
    """``(ultime voci, quante lasciate fuori)`` di una conversazione, senza note interne."""
    from . import conversazione as cv

    ids = [int(anomalia_id)] if anomalia_id else []
    utente = richiesta.user
    voci = [cv._voce_messaggio(m, utente) for m in cv._messaggi(ids, op_id, False)
            if m.anomalia_id == (int(anomalia_id) if anomalia_id else None)]
    if ids:
        voci += cv._voci_richieste(ids, utente) + cv._voci_compiti(ids, richiesta) + cv._voci_eventi(ids)[0]
    voci = [v for v in voci if not (v["tipo"] == "domanda" and v["aperta"] and v["testo"] in senza_domande)]
    voci.sort(key=lambda v: (v["quando"], v["chiave"]))
    fuori = max(0, len(voci) - MAX_VOCI)
    voci = voci[fuori:]
    for v in voci:
        v["ora"] = datetime.fromisoformat(v["quando"]) if v["quando"] else None
        v["iniziali"] = "".join(p[0] for p in str(v["chi"]).split()[:2] if p[0].isalnum()).upper()
    return voci, fuori


def _conversazioni(token_obj, richiesta) -> list[dict]:
    """Le conversazioni della mail che la persona può ancora vedere."""
    from .codice import codice_anomalia
    from .conversazione import _op_key
    from .conversazione_models import AnomaliaMessaggio
    from .qualita_views import _riga
    from .views import _can_attach_anomalia

    op_id = token_obj.op_id
    payload = token_obj.payload or {}
    della_mail = list(AnomaliaMessaggio.objects.filter(pk__in=payload.get("messaggi") or [], interno=False))
    chi = [(int(i), _riga(int(i))) for i in token_obj.anomalie_ids or [] if str(i).isdigit()]
    # Eliminata, o passata a un altro OP con «Taglia»: non è più di questa mail.
    threads = [(aid, row) for aid, row in chi
               if row is not None and _op_key(row.get("ex_op_nominativo")) == _op_key(op_id)]
    if payload.get("generale"):
        threads.append((None, None))
    out = []
    for aid, row in threads:
        voci, fuori = voci_pagina(aid, op_id, richiesta)
        suoi = [m for m in della_mail if m.anomalia_id == aid]
        out.append({
            "k": str(aid or "op"), "id": aid, "row": row, "codice": codice_anomalia(aid) if aid else "Generale OP",
            "seriale": str((row or {}).get("seriale") or ""), "descrizione": str((row or {}).get("descrizione") or ""),
            "voci": voci, "fuori": fuori, "puo_allegare": bool(aid and _can_attach_anomalia(richiesta, aid, op_id)),
            "fino": max([m.pk for m in suoi], default=0),
            # Chi ha scritto i messaggi della mail: la risposta li avvisa, se non si toglie la spunta.
            "autori": _autori(suoi, richiesta.user),
        })
    return out


def _autori(messaggi, utente) -> list[dict]:
    from core.legacy_utils import get_legacy_user

    out = []
    for m in messaggi:
        if m.autore is None or m.autore_id == utente.pk:
            continue
        legacy = get_legacy_user(m.autore)
        if legacy is not None and all(x["id"] != int(legacy.pk) for x in out):
            out.append({"id": int(legacy.pk), "nome": m.autore_display})
    return out


def _salva(request, token_obj, richiesta, c: dict, testo: str, files) -> list[str]:
    """Salva la risposta di una conversazione e avvisa; ritorna i file non salvati."""
    from core.audit import log_action

    from . import conversazione as cv
    from .conversazione_avvisi import avvisa
    from .conversazione_models import AnomaliaMessaggio
    from .views import _attachment_dir_for_local, salva_file_allegati

    allegati, errori = [], []
    if files and c["puo_allegare"]:
        ids, nomi, errori = salva_file_allegati(c["id"], _attachment_dir_for_local(c["id"], create=True), files)
        allegati = [{"file_id": i, "name": n} for i, n in zip(ids, nomi)]
    if not testo and not allegati:
        return errori
    menzioni = []
    if request.POST.get(f"avvisa_{c['k']}") == "1" and c["autori"]:
        menzioni = c["autori"]
        testo = " ".join(f"@{a['nome']}" for a in menzioni) + (f" {testo}" if testo else "")
    ruoli = cv.ruoli_risposta(richiesta, c["row"]) if c["row"] is not None else []
    m = AnomaliaMessaggio.objects.create(
        anomalia_id=c["id"], op_id=token_obj.op_id, op_key=cv._op_key(token_obj.op_id), testo=testo, allegati=allegati,
        menzioni=menzioni, autore=richiesta.user, autore_display=token_obj.recipient_display,
        autore_ruolo=ruoli[0] if ruoli else "",
    )
    c["salvata"] = True
    if c["fino"]:
        cv.segna_letto(richiesta.user, c["id"], token_obj.op_id, c["fino"])
    try:
        # Solo i riferimenti: il testo resta nel messaggio.
        log_action(request, "anomalia_messaggio_mail", "anomalie", {
            "messaggio": m.pk, "local_id": c["id"], "op_id": token_obj.op_id, "file": len(allegati),
            "token": token_obj.rif, "recipient": token_obj.recipient_display})
    except Exception:
        logger.exception("rispondi dalla mail: registro attività non scritto")
    avvisa(richiesta, m, c["row"])
    return errori


def pagina(request: HttpRequest, token_obj):
    from .conversazione import MAX_TESTO
    from .conversazione_avvisi import vede_op
    from .mail_action_views import _claim_token, _release_token, _render_error
    from .views import _load_anomalie_lists

    richiesta = richiesta_di(token_obj.recipient_legacy_user_id)
    # L'accesso si ricontrolla adesso: fra la mail e il clic può essere cambiato.
    if richiesta is None or not vede_op(token_obj.recipient_legacy_user_id, token_obj.op_id):
        return _render_error(request, "Non vedi più questo OP: il link non è utilizzabile.", "forbidden")
    conversazioni = _conversazioni(token_obj, richiesta)
    errore = ""
    if request.method == "POST":
        scritte = []
        for c in conversazioni:
            c["testo"] = (request.POST.get(f"testo_{c['k']}") or "").replace("\x00", "").strip()
            files = request.FILES.getlist(f"files_{c['k']}")
            if len(c["testo"]) > MAX_TESTO:
                errore = f"Il messaggio supera {MAX_TESTO} caratteri."
            if c["testo"] or (files and c["puo_allegare"]):
                scritte.append((c, files))
        if not scritte:
            errore = errore or "Scrivi almeno una risposta."
        if not errore:
            if not _claim_token(token_obj, request):
                return _render_error(request, "Questa risposta è già stata registrata.", "already_used")
            non_salvati = []
            try:
                for c, files in scritte:
                    non_salvati += _salva(request, token_obj, richiesta, c, c["testo"], files)
            except Exception:
                # Se una risposta è già salvata il link resta usato: rifarlo la scriverebbe due volte.
                if not any(c.get("salvata") for c, _f in scritte):
                    _release_token(token_obj)
                raise
            if any(c.get("salvata") for c, _f in scritte):
                fatto = redirect(reverse("anomalie_mail_action_done", kwargs={"token": token_obj.token}))
                if non_salvati:
                    return render(request, "anomalie/pages/mail_action_done.html", {
                        "token": token_obj, "action_logs": [], "already_done": False,
                        "avviso": "Questi file non sono stati salvati: " + "; ".join(non_salvati)})
                return fatto
            _release_token(token_obj)
            errore = "File non salvati: " + "; ".join(non_salvati)
    return render(request, "anomalie/pages/mail_action_messaggi.html", {
        "token": token_obj, "op_id": token_obj.op_id, "conversazioni": conversazioni, "errore": errore,
        "rapidi": _load_anomalie_lists().get("messaggi_rapidi") or [], "max_testo": MAX_TESTO,
    }, status=400 if errore else 200)
