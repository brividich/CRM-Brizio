"""Conversazione delle anomalie di un OP: messaggi, richieste di informazioni ed eventi in ordine di tempo.

- ``GET  /api/anomalie/conversazione?op_id=``: thread delle anomalie dell'OP più quello
  generale, e tutte le voci in un solo flusso (la pagina le filtra per thread);
- ``POST /api/anomalie/conversazione/messaggio``: nuovo messaggio (o nota interna);
- ``GET  /api/anomalie/conversazione/destinatari``: chi riceverà il messaggio e chi suggerire;
- ``POST /api/anomalie/conversazione/letto``: segna letti i thread fino all'ultimo messaggio visto.

Legge e scrive chi vede l'OP. Le note interne le legge e le scrive solo la qualità.
JSON 401/403, mai redirect.
"""
from __future__ import annotations

import logging

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .codice import codice_anomalia
from .qualita_views import _chi, _err, _json, _riga, puo_decisione_qualita, ruoli_risposta

logger = logging.getLogger(__name__)

MAX_TESTO = 4000
# Oltre questo numero di eventi si tengono i più recenti e la pagina lo dice.
MAX_EVENTI = 600
NOMI_RUOLO = {"qualita": "qualità", "cc": "capocommessa", "controllore": "controllore"}
# Eventi del registro mostrati come riga grigia: azione → (testo, sezione del dettaglio).
EVENTI = {
    "crea": ("Segnalata", "ctrl"),
    "aggiorna": ("Modificata", "cc"),
    "aggiorna_avanzamento": ("Decisione dalla mail", "cc"),
    "approva": ("Approvata dalla mail", "cc"),
    "respingi": ("Respinta dalla mail", "cc"),
    "richiedi_modifica": ("Modifica chiesta dalla mail", "cc"),
    "prendi_in_carico": ("Presa in carico", "cc"),
    "chiudi": ("Chiusa", "cc"),
    "riapri": ("Riaperta", "cc"),
    "corretta": ("Corretta (resta chiusa)", "cc"),
    "segnalato": ("Segnalazione registrata", "cc"),
    "qualita": ("Decisione qualità", "qualita"),
    "risposta_cliente": ("Risposta del cliente", "esiti"),
    "risposta_terzista": ("Risposta del terzista", "esiti"),
    "azione": ("Azione effettuata", "esiti"),
    "incaricato": ("Incaricato cambiato", ""),
    "passa_a": ("Incarico passato", ""),
    "capo_op": ("Capocommessa dell'OP cambiato", ""),
    "spostata": ("Spostata", "ctrl"),
    "allegato": ("Allegato aggiunto", "ctrl"),
    "allegato_tolto": ("Allegato tolto", "ctrl"),
    "allegato_ripristinato": ("Allegato ripristinato", "ctrl"),
    "misura_cmm": ("Misura dal report CMM", "ctrl"),
}


def _op_key(op_id) -> str:
    from .incaricati import op_key

    return op_key(op_id)


def _thread(anomalia_id, op_id) -> str:
    return f"a:{int(anomalia_id)}" if anomalia_id else f"o:{_op_key(op_id)}"


def vede_note_interne(request) -> bool:
    return bool(puo_decisione_qualita(request))


def _iso(dt) -> str:
    return timezone.localtime(dt).isoformat() if dt else ""


def _anomalie(op_id: str) -> list[dict]:
    from .incaricati import anomalie_op

    return [r for r in anomalie_op(op_id) if r.get("id") is not None]


def _messaggi(ids: list[int], op_id: str, interne: bool) -> list:
    from .conversazione_models import AnomaliaMessaggio

    qs = AnomaliaMessaggio.objects.all()
    if not interne:
        qs = qs.filter(interno=False)
    out = list(qs.filter(anomalia_id__isnull=True, op_key=_op_key(op_id)))
    for i in range(0, len(ids), 500):
        out += list(qs.filter(anomalia_id__in=ids[i:i + 500]))
    return out


def _voce_messaggio(m, user) -> dict:
    return {
        "tipo": "msg", "chiave": f"m{m.pk}", "id": m.pk, "anomalia_id": m.anomalia_id, "quando": _iso(m.created_at),
        "chi": m.autore_display or "—", "ruolo": NOMI_RUOLO.get(m.autore_ruolo, ""),
        "mio": bool(m.autore_id and m.autore_id == user.pk), "interno": m.interno, "testo": m.testo,
        "file": [f for f in (m.allegati or []) if isinstance(f, dict) and f.get("file_id")],
        "menzioni": [x.get("nome") for x in (m.menzioni or []) if isinstance(x, dict) and x.get("nome")],
        "cita": m.cita or None,
    }


def _voci_compiti(ids: list[int], request) -> list[dict]:
    """Compiti: la voce di quando è stato affidato e, quando è fatto, quella con cosa è stato fatto."""
    from .quality_models import AnomaliaCompito
    from .views import _request_legacy_user_id

    me = _request_legacy_user_id(request)
    oggi = timezone.localdate()
    out = []
    for i in range(0, len(ids), 500):
        for c in AnomaliaCompito.objects.filter(anomalia_id__in=ids[i:i + 500]):
            out.append({
                "tipo": "compito", "chiave": f"c{c.pk}", "id_compito": c.pk, "anomalia_id": c.anomalia_id,
                "quando": _iso(c.created_at), "chi": c.creato_da_display or "—", "a": c.assegnato_nome or "—",
                "mio": False, "per_me": bool(me is not None and int(me) == c.assegnato_legacy_id), "testo": c.cosa,
                "scadenza": c.scadenza.strftime("%d/%m") if c.scadenza else "", "aperto": c.aperto,
                "in_ritardo": bool(c.aperto and c.scadenza and c.scadenza < oggi), "messaggio_id": c.messaggio_id,
            })
            if not c.aperto:
                out.append({"tipo": "compito_fatto", "chiave": f"f{c.pk}", "anomalia_id": c.anomalia_id, "mio": False,
                            "quando": _iso(c.fatto_il), "chi": c.fatto_da_display or c.assegnato_nome or "—",
                            "testo": c.fatto_nota, "torna_a": c.creato_da_display})
    return out


def _voci_richieste(ids: list[int], user) -> list[dict]:
    """Richieste di informazioni: la domanda e, quando arriva, la risposta. Le righe gemelle
    (stessa domanda a più ruoli) diventano una voce sola."""
    from .quality_models import AnomaliaRichiestaInfo

    viste: dict[tuple, dict] = {}
    oggi = timezone.localdate()
    out = []
    righe = []
    for i in range(0, len(ids), 500):
        righe += list(AnomaliaRichiestaInfo.objects.filter(anomalia_id__in=ids[i:i + 500]))
    for r in righe:
        minuto = timezone.localtime(r.created_at).strftime("%Y%m%d%H%M")
        k = (r.anomalia_id, r.messaggio, r.richiesta_da_display, minuto, r.risposta_il is None, r.risposta)
        if k in viste:
            v = viste[k]
            v["a"] = list(dict.fromkeys(v["a"] + list(r.destinatari or [])))
            continue
        mittente = r.mittente_ruolo or "qualita"
        v = {
            "tipo": "domanda", "chiave": f"d{r.pk}", "anomalia_id": r.anomalia_id, "quando": _iso(r.created_at),
            "chi": r.richiesta_da_display or "—", "ruolo": NOMI_RUOLO.get(mittente, ""), "da": mittente,
            "mio": bool(r.richiesta_da_id and r.richiesta_da_id == user.pk), "a": list(r.destinatari or []),
            "testo": r.messaggio, "aperta": r.aperta, "scadenza": r.scadenza.strftime("%d/%m") if r.scadenza else "",
            "in_ritardo": bool(r.aperta and r.scadenza and r.scadenza < oggi),
        }
        viste[k] = v
        out.append(v)
        if not r.aperta:
            out.append({
                "tipo": "risposta", "chiave": f"r{r.pk}", "anomalia_id": r.anomalia_id, "quando": _iso(r.risposta_il),
                "chi": r.risposta_da_display or "—", "ruolo": NOMI_RUOLO.get(r.risposta_ruolo, ""), "mio": False,
                "testo": r.risposta, "domanda": f"{r.richiesta_da_display or '—'}: {r.messaggio}"[:200],
            })
    return out


def _voci_eventi(ids: list[int]) -> tuple[list[dict], bool]:
    """Righe grigie dal registro attività, e se ne sono state lasciate fuori."""
    from .mail_action_models import AnomaliaActionLog

    azioni = list(EVENTI) + ["passo"]
    logs = []
    for i in range(0, len(ids), 500):
        logs += list(AnomaliaActionLog.objects.filter(anomalia_id__in=ids[i:i + 500], action__in=azioni)
                     .only("id", "anomalia_id", "action", "user_display", "note", "new_status", "created_at")
                     .order_by("-created_at", "-id")[:MAX_EVENTI + 1])
    logs.sort(key=lambda x: (x.created_at, x.pk), reverse=True)
    troncato = len(logs) > MAX_EVENTI
    out = []
    for x in logs[:MAX_EVENTI]:
        if x.action == "passo":
            out.append({"tipo": "passo", "chiave": f"e{x.pk}", "anomalia_id": x.anomalia_id,
                        "quando": _iso(x.created_at), "chi": x.user_display or "—", "ruolo": "", "mio": False,
                        "testo": x.note})
            continue
        testo, sez = EVENTI[x.action]
        out.append({"tipo": "evento", "chiave": f"e{x.pk}", "anomalia_id": x.anomalia_id, "quando": _iso(x.created_at),
                    "azione": x.action, "testo": testo, "sez": sez, "chi": x.user_display or "",
                    # Appena segnalata è sempre «In attesa»: scriverlo sotto ogni anomalia non dice niente.
                    "nota": (x.note or ("" if x.action == "crea" else x.new_status) or "")[:240]})
    return out, troncato


def _letture(user, threads: list[str]) -> dict[str, int]:
    from .conversazione_models import AnomaliaLettura

    out: dict[str, int] = {}
    for i in range(0, len(threads), 500):
        out.update(AnomaliaLettura.objects.filter(utente=user, thread__in=threads[i:i + 500])
                   .values_list("thread", "ultimo_id"))
    return out


def conversazione(request, op_id: str) -> dict:
    user = request.user
    interne = vede_note_interne(request)
    anomalie = _anomalie(op_id)
    ids = [int(r["id"]) for r in anomalie]
    messaggi = _messaggi(ids, op_id, interne)
    eventi, troncato = _voci_eventi(ids)
    voci = [_voce_messaggio(m, user) for m in messaggi] + _voci_richieste(ids, user) + _voci_compiti(ids, request) + eventi
    voci.sort(key=lambda v: (v["quando"], v["chiave"]))

    chiavi = {None: _thread(None, op_id), **{i: _thread(i, op_id) for i in ids}}
    letti = _letture(user, list(chiavi.values()))
    non_letti: dict = {}
    for m in messaggi:
        if m.autore_id != user.pk and m.pk > letti.get(chiavi.get(m.anomalia_id), 0):
            non_letti[m.anomalia_id] = non_letti.get(m.anomalia_id, 0) + 1
    for v in voci:
        if v["tipo"] == "msg":
            v["nuovo"] = not v["mio"] and v["id"] > letti.get(chiavi.get(v["anomalia_id"]), 0)
    threads = [{"anomalia_id": None, "codice": "", "seriale": "", "descrizione": "", "chiusa": False,
                "non_letti": non_letti.get(None, 0)}]
    threads += [{"anomalia_id": int(r["id"]), "codice": codice_anomalia(r["id"]), "seriale": str(r.get("seriale") or ""),
                 "descrizione": str(r.get("descrizione") or "")[:200], "chiusa": bool(r.get("chiudere")),
                 "non_letti": non_letti.get(int(r["id"]), 0)} for r in anomalie]
    return {"op_id": op_id, "threads": threads, "voci": voci, "non_letti": sum(non_letti.values()),
            "note_interne": interne, "puo_passo": _puo_passo(request, op_id), "troncato": troncato, "max_eventi": MAX_EVENTI}


def _puo_passo(request, op_id: str) -> bool:
    from .registro_views import _puo_scrivere

    return bool(_puo_scrivere(request, op_id))


def _op_visibile(request, op_id: str) -> bool:
    from .views import _can_view_anomalie_for_op

    return bool(op_id) and _can_view_anomalie_for_op(request, op_id)


def _dove(request, data):
    """``(anomalia_id | None, op_id, riga, errore)`` del thread indicato, con il controllo di accesso.
    L'OP di un'anomalia si legge dalla sua riga, mai da quello che manda la pagina."""
    grezzo = str(data.get("anomalia_id") or "").strip()
    if grezzo:
        if not grezzo.isdigit():
            return None, "", None, _err("Anomalia non valida")
        row = _riga(int(grezzo))
        if row is None:
            return None, "", None, _err("Anomalia non trovata", 404)
        op_id, aid = str(row.get("ex_op_nominativo") or "").strip(), int(grezzo)
    else:
        row, aid, op_id = None, None, str(data.get("op_id") or "").strip()[:200]
        if not op_id:
            return None, "", None, _err("OP non indicato")
    if not _op_visibile(request, op_id):
        return None, "", None, _err("Non vedi questo OP", 403)
    if aid is None and not _anomalie(op_id):
        return None, "", None, _err("Questo OP non ha anomalie", 404)
    return aid, op_id, row, None


@login_required
@require_GET
def api_conversazione(request):
    op_id = str(request.GET.get("op_id") or "").strip()[:200]
    if not op_id:
        return _err("OP non indicato")
    if not _op_visibile(request, op_id):
        return _err("Non vedi questo OP", 403)
    return JsonResponse({"success": True, **conversazione(request, op_id)})


SEZIONI_CITA = {"ctrl": "Segnalazione", "cc": "Capocommessa", "qualita": "Decisione qualità"}


def _cita(request, aid, row) -> tuple[dict, str]:
    """``(punto citato, errore)`` da «Parlane». La pagina manda solo quale sezione o quale riga: testo e
    indirizzo della quota si rileggono qui dalla scheda."""
    grezzo = str(request.POST.get("cita") or "")
    if not grezzo:
        return {}, ""
    if aid is None:
        return {}, "Si cita solo nella conversazione di un'anomalia"
    tipo, _, valore = grezzo.partition(":")
    if tipo == "sezione" and valore in SEZIONI_CITA:
        return {"tipo": "sezione", "sez": valore, "testo": SEZIONI_CITA[valore]}, ""
    if tipo != "quota" or not valore.isdigit():
        return {}, "Punto citato non valido"
    from .dettaglio_controllo import frase_misura
    from .quality_models import AnomaliaSchedaQualita

    dettaglio = (AnomaliaSchedaQualita.objects.filter(anomalia_id=aid).values_list("dettaglio_controllo", flat=True)
                 .first()) or {}
    misure = (dettaglio.get("misure") or []) if dettaglio.get("tipo") == "misura" else []
    n = int(valore)
    if n >= len(misure):
        return {}, "Quota non trovata: aggiorna la pagina"
    url = ""
    try:
        from produzione.segnalazioni import per_gestione

        riga = {"local_id": aid, "op_id": str(row.get("ex_op_nominativo") or "").strip(), "sn": row.get("seriale")}
        per_gestione([riga], {aid: dettaglio})
        url = (riga.get("quote_cmm") or [""] * len(misure))[n]
    except Exception:
        logger.warning("conversazione: quota non collegata ai report CMM id=%s", aid, exc_info=True)
    return {"tipo": "quota", "sez": "ctrl", "testo": frase_misura(misure[n])[:300], "url": url}, ""


@login_required
@require_POST
def api_messaggio(request):
    from . import conversazione_avvisi as avvisi
    from .conversazione_models import AnomaliaMessaggio

    aid, op_id, row, errore = _dove(request, request.POST)
    if errore is not None:
        return errore
    testo = str(request.POST.get("testo") or "").replace("\x00", "").strip()
    files = request.FILES.getlist("files")
    interno = str(request.POST.get("interno") or "") == "1"
    if len(testo) > MAX_TESTO:
        return _err(f"Il messaggio supera {MAX_TESTO} caratteri")
    if not testo and not files:
        return _err("Scrivi il messaggio")
    cita, errore_cita = _cita(request, aid, row)
    if errore_cita:
        return _err(errore_cita)
    if interno and not vede_note_interne(request):
        return _err("Le note interne le scrive solo la qualità", 403)
    allegati, errori = [], []
    if files:
        # La cartella allegati è quella dell'anomalia, che vede chiunque veda l'OP.
        if interno:
            return _err("Le note interne sono di solo testo: gli allegati dell'anomalia li vedono tutti")
        if aid is None:
            return _err("Gli allegati si mettono nella conversazione di un'anomalia")
        from .views import _attachment_dir_for_local, _can_attach_anomalia, salva_file_allegati

        if not _can_attach_anomalia(request, aid, op_id):
            return _err("Non puoi allegare file a questa anomalia", 403)
        ids, nomi, errori = salva_file_allegati(aid, _attachment_dir_for_local(aid, create=True), files)
        allegati = [{"file_id": i, "name": n} for i, n in zip(ids, nomi)]
        if not allegati and not testo:
            return _err("; ".join(errori) or "File non salvati")
    ruoli = ruoli_risposta(request, row) if row is not None else (["qualita"] if vede_note_interne(request) else [])
    m = AnomaliaMessaggio.objects.create(
        anomalia_id=aid, op_id=op_id, op_key=_op_key(op_id), testo=testo, interno=interno, allegati=allegati,
        menzioni=avvisi.menzioni_nel_testo(request.POST.get("menzioni"), testo), cita=cita,
        autore=request.user, autore_display=_chi(request), autore_ruolo=ruoli[0] if ruoli else "",
    )
    try:
        from core.audit import log_action

        # Solo i riferimenti: il testo resta nel messaggio.
        log_action(request, "anomalia_messaggio", "anomalie",
                   {"messaggio": m.pk, "local_id": aid, "op_id": op_id, "interno": interno, "file": len(allegati)})
    except Exception:
        logger.exception("conversazione: registro attività non scritto")
    return JsonResponse({"success": True, "voce": _voce_messaggio(m, request.user), "errors": errori,
                         "avvisi": avvisi.avvisa(request, m, row)})


@login_required
@require_GET
def api_destinatari(request):
    """Chi riceverà il messaggio e chi conviene citare, prima di inviarlo (``anomalia_id`` oppure ``op_id``)."""
    from .conversazione_avvisi import destinatari

    aid, op_id, row, errore = _dove(request, request.GET)
    if errore is not None:
        return errore
    return JsonResponse({"success": True, **destinatari(request, aid, op_id, row)})


def segna_letto(utente, anomalia_id, op_id: str, fino: int) -> None:
    from .conversazione_models import AnomaliaLettura

    riga, nuova = AnomaliaLettura.objects.get_or_create(
        utente=utente, thread=_thread(anomalia_id, op_id), defaults={"ultimo_id": fino})
    # Mai all'indietro: una scheda rimasta aperta non rimette «non letti» i messaggi.
    if not nuova and riga.ultimo_id < fino:
        AnomaliaLettura.objects.filter(pk=riga.pk, ultimo_id__lt=fino).update(ultimo_id=fino, updated_at=timezone.now())


@login_required
@require_POST
def api_letto(request):
    """``{"op_id", "letti": {"<anomalia_id>" | "op": <id dell'ultimo messaggio visto>}}``."""
    from .conversazione_models import AnomaliaMessaggio

    data = _json(request)
    op_id = str(data.get("op_id") or "").strip()[:200]
    letti = data.get("letti")
    if not op_id or not isinstance(letti, dict):
        return _err("Dati non validi")
    if not _op_visibile(request, op_id):
        return _err("Non vedi questo OP", 403)
    try:
        chiesti = {(None if k == "op" else int(k)): int(v) for k, v in letti.items()}
    except (TypeError, ValueError):
        return _err("Messaggio non valido")
    ids = {int(r["id"]) for r in _anomalie(op_id)}
    chiesti = {a: fino for a, fino in chiesti.items() if a is None or a in ids}
    # Vale solo un messaggio di quel thread.
    veri = {m.pk: m for m in AnomaliaMessaggio.objects.filter(pk__in=list(chiesti.values())[:2000])}
    segnati = 0
    with transaction.atomic():
        for aid, fino in chiesti.items():
            m = veri.get(fino)
            if m is None or m.anomalia_id != aid or (aid is None and m.op_key != _op_key(op_id)):
                continue
            segna_letto(request.user, aid, op_id, fino)
            segnati += 1
    return JsonResponse({"success": True, "segnati": segnati})


def non_letti_per_op(request) -> dict[str, int]:
    """``{op_key: messaggi di altri non ancora letti da chi guarda}`` per l'elenco degli OP."""
    from django.db.models import CharField, Count, F, IntegerField, OuterRef, Q, Subquery, Value
    from django.db.models.functions import Cast, Coalesce, Concat

    from .conversazione_models import AnomaliaLettura, AnomaliaMessaggio
    from .views import _fetch_all_dict

    def letto(thread):
        return Coalesce(Subquery(AnomaliaLettura.objects.filter(utente=request.user, thread=thread)
                                 .values("ultimo_id")[:1], output_field=IntegerField()), Value(0))

    qs = AnomaliaMessaggio.objects.exclude(autore=request.user).order_by()
    if not vede_note_interne(request):
        qs = qs.filter(interno=False)
    out: dict[str, int] = {}
    generali = (qs.filter(anomalia_id__isnull=True).annotate(letto=letto(Concat(Value("o:"), OuterRef("op_key"))))
                .filter(pk__gt=F("letto")).values("op_key").annotate(n=Count("pk")))
    for r in generali:
        out[r["op_key"]] = r["n"]
    per_anomalia = {r["anomalia_id"]: r["n"] for r in (
        qs.filter(~Q(anomalia_id=None))
        .annotate(letto=letto(Concat(Value("a:"), Cast(OuterRef("anomalia_id"), CharField(max_length=20)))))
        .filter(pk__gt=F("letto")).values("anomalia_id").annotate(n=Count("pk")))}
    # L'OP è quello di adesso: con «Taglia» un'anomalia può averlo cambiato.
    ids = sorted(per_anomalia)
    for i in range(0, len(ids), 500):
        blocco = ids[i:i + 500]
        for r in _fetch_all_dict("SELECT id, ex_op_nominativo FROM anomalie WHERE id IN "
                                 f"({','.join(['%s'] * len(blocco))})", blocco):
            k = _op_key(r.get("ex_op_nominativo"))
            out[k] = out.get(k, 0) + per_anomalia[int(r["id"])]
    return out


def messaggi_di_altri(anomalia_id: int, user_id) -> bool:
    from .conversazione_models import AnomaliaMessaggio

    return AnomaliaMessaggio.objects.filter(anomalia_id=int(anomalia_id)).exclude(autore_id=user_id).exists()


def togli_anomalia(anomalia_id: int) -> None:
    """Anomalia eliminata: via il suo thread e le letture."""
    from .conversazione_models import AnomaliaLettura, AnomaliaMessaggio

    AnomaliaMessaggio.objects.filter(anomalia_id=int(anomalia_id)).delete()
    AnomaliaLettura.objects.filter(thread=f"a:{int(anomalia_id)}").delete()
