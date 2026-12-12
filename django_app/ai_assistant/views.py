from __future__ import annotations

import functools
import json
import logging
import threading
import time
from .tools import RuntimeContext
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.acl_v2 import request_has_permission_code
from core.legacy_utils import get_legacy_user, is_legacy_admin
from core import guida_dinamica
from core.audit import log_action

from .acl_bootstrap import PERM_KNOWLEDGE_MANAGE

from .models import AiChatFeedback, AiKnowledgeEntry
from .services import (
    _HOWTO_INTENT_RE,
    OllamaChatError,
    chat_with_ollama,
    clear_knowledge_cache,
    correggi_risposta_stream,
    difetti_risposta_stream,
    iter_ollama_stream,
    link_fonti,
    open_ollama_stream,
    prewarm_async,
    query_embedding_scope,
    sgi_rag_access,
)
from . import conversazioni
from .guide_portale import guide_consentite
from .risorse_rag import consentite as risorse_consentite
from .permessi_utente import moduli_senza_dati
from .tools import build_runtime_context

logger = logging.getLogger(__name__)


def _con_embedding_condiviso(view):
    """Routing dei tool e retrieval RAG riusano l'embedding della stessa domanda."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        with query_embedding_scope():
            return view(request, *args, **kwargs)

    return wrapper


def _json_payload(request) -> dict:
    try:
        payload = json.loads((request.body or b"{}").decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _check_rate_limit(request) -> tuple[bool, int]:
    """Throttle per-utente a finestra fissa basato sulla cache.

    Ritorna ``(allowed, retry_after_seconds)``. Fail-open: se la cache non e'
    disponibile non blocca mai la richiesta. ``OLLAMA_CHAT_RATE_LIMIT=0``
    disabilita il throttle.
    """
    limit = int(getattr(settings, "OLLAMA_CHAT_RATE_LIMIT", 20) or 0)
    window = int(getattr(settings, "OLLAMA_CHAT_RATE_WINDOW_SECONDS", 60) or 60)
    if limit <= 0 or window <= 0:
        return True, 0
    user_id = getattr(getattr(request, "user", None), "id", None) or "anon"
    now = int(time.time())
    key = f"ai_chat_rate:{user_id}:{now // window}"
    try:
        if cache.add(key, 1, timeout=window):
            count = 1
        else:
            try:
                count = cache.incr(key)
            except ValueError:
                cache.set(key, 1, timeout=window)
                count = 1
    except Exception:
        # Cache non raggiungibile: non penalizzare l'utente.
        return True, 0
    if count > limit:
        retry_after = window - (now % window)
        return False, max(1, retry_after)
    return True, 0


def _rate_limited_response(retry_after: int) -> JsonResponse:
    response = JsonResponse(
        {
            "ok": False,
            "error": "Troppe richieste all'assistente AI. Attendi qualche secondo e riprova.",
        },
        status=429,
    )
    response["Retry-After"] = str(int(retry_after))
    return response


def _can_manage_knowledge(request) -> bool:
    user = request.user
    if not getattr(user, "is_authenticated", False):
        return False
    if bool(getattr(user, "is_superuser", False)) or bool(getattr(user, "is_staff", False)):
        return True
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    request.legacy_user = legacy_user
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    # ACL v2 canonico: concedibile per ruolo da /admin-portale/acl-canonico/.
    return request_has_permission_code(request, PERM_KNOWLEDGE_MANAGE)


def _runtime_audit_summary(runtime_audit: dict | None) -> dict:
    audit = runtime_audit or {}
    tools = audit.get("tools") if isinstance(audit.get("tools"), list) else []
    routing = audit.get("routing") if isinstance(audit.get("routing"), dict) else {}
    base = {
        "runtime_context_chars": audit.get("context_chars") if isinstance(audit.get("context_chars"), int) else 0,
        "runtime_context_lines": audit.get("context_lines") if isinstance(audit.get("context_lines"), int) else 0,
        "runtime_context_truncated": bool(audit.get("truncated")),
        "runtime_routing_enabled": bool(routing.get("enabled")),
        "runtime_routing_active": routing.get("active") if isinstance(routing.get("active"), list) else [],
        "runtime_routing_scores": routing.get("scores") if isinstance(routing.get("scores"), dict) else {},
    }
    if tools:
        return {
            **base,
            "runtime_tools": [
                str(item.get("tool") or "")
                for item in tools
                if isinstance(item, dict) and str(item.get("tool") or "").strip()
            ],
            "runtime_tools_allowed": [
                item.get("allowed")
                for item in tools
                if isinstance(item, dict) and "allowed" in item
            ],
            "runtime_tools_detail": [
                {
                    "tool": str(item.get("tool") or ""),
                    "allowed": item.get("allowed"),
                    "reason": str(item.get("reason") or ""),
                    "scope": item.get("scope"),
                    "row_count": item.get("row_count"),
                    "filters": item.get("filters"),
                }
                for item in tools
                if isinstance(item, dict) and str(item.get("tool") or "").strip()
            ],
        }
    return {
        **base,
        "runtime_tools": [str(audit.get("tool") or "")] if str(audit.get("tool") or "").strip() else [],
        "runtime_tools_allowed": [audit.get("allowed")] if "allowed" in audit else [],
        "runtime_tools_detail": [
            {
                "tool": str(audit.get("tool") or ""),
                "allowed": audit.get("allowed"),
                "reason": str(audit.get("reason") or ""),
                "scope": audit.get("scope"),
                "row_count": audit.get("row_count"),
                "filters": audit.get("filters"),
            }
        ]
        if str(audit.get("tool") or "").strip()
        else [],
    }


def _clean_chat_preferences(raw: object) -> dict[str, object]:
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, object] = {}
    style = str(raw.get("style") or "").replace("\x00", "").strip().lower()
    if style in {"operativo", "sintetico", "dettagliato"}:
        cleaned["style"] = style
    cleaned["show_limits"] = bool(raw.get("show_limits"))
    return cleaned


_SUGGESTED_RULES: list[tuple[tuple[str, ...], list[str]]] = [
    (
        ("ferie residue", "ratei", "rol resid", "permessi resid", "ex fest"),
        [
            "Quali sono i primi 5 dipendenti per ferie residue?",
            "Quante ore ferie residue ha un dipendente?",
            "Mostra i ROL residui piu' alti.",
        ],
    ),
    (
        ("assente", "assenz", "ferie", "permesso", "malattia"),
        [
            "Chi è assente questa settimana?",
            "Quanti giorni di ferie ho ancora?",
            "Mostrami le assenze di domani.",
        ],
    ),
    (
        ("ticket", "supporto", "richiesta", "problema", "guasto"),
        [
            "Quali ticket urgenti sono aperti?",
            "Mostrami i miei ticket in attesa.",
            "Quanti ticket ho aperto questo mese?",
        ],
    ),
    (
        ("task", "progetto", "scadenza", "ritardo", "kick-off", "kickoff"),
        [
            "Quali task sono in ritardo?",
            "Mostrami le scadenze della prossima settimana.",
            "Quali progetti sono attivi?",
        ],
    ),
    (
        ("asset", "attrezzatura", "manutenzione", "scadenza", "macchina"),
        [
            "Quali asset hanno manutenzione in scadenza?",
            "Mostrami gli asset assegnati a me.",
            "Ci sono attrezzature fuori servizio?",
        ],
    ),
    (
        ("dpi", "dispositivo", "protezione", "elmetto", "guanti", "scarpe"),
        [
            "Ho DPI in scadenza?",
            "Quando è prevista la prossima consegna DPI?",
            "Quali DPI devo ancora ricevere?",
        ],
    ),
    (
        ("anomalia", "segnalazione", "incidente", "sicurezza", "rischio"),
        [
            "Ci sono anomalie aperte nel mio reparto?",
            "Mostrami le segnalazioni urgenti.",
            "Quali anomalie sono state risolte di recente?",
        ],
    ),
    (
        ("procedura", "formazione", "quiz", "corso", "lettura"),
        [
            "Ho procedure da leggere?",
            "Quali quiz di formazione devo completare?",
            "Mostrami le campagne formative attive.",
        ],
    ),
    (
        ("modulo", "funzione", "accesso", "portale", "sezione"),
        [
            "Cosa posso fare oggi?",
            "Quali moduli posso usare?",
            "Dove trovo le notizie aziendali?",
        ],
    ),
]

_FALLBACK_SUGGESTIONS = [
    "Cosa devo fare oggi?",
    "Chi è assente questa settimana?",
    "Quali ticket urgenti sono aperti?",
]


def _build_suggested_questions(user_message: str, assistant_reply: str) -> list[str]:
    combined = (user_message + " " + assistant_reply).lower()
    for keywords, questions in _SUGGESTED_RULES:
        if any(kw in combined for kw in keywords):
            return questions[:3]
    return _FALLBACK_SUGGESTIONS


def _contesto_guida(request, payload: dict, message: str, runtime_context):
    """Aggiunge al contesto live la pagina da cui si chiede e le azioni del portale per la domanda.

    - ``page`` nel payload: lo stato della pagina (guida dinamica), riletto dal server coi permessi
      di chi chiede; un percorso non consentito non aggiunge niente.
    - domanda «come faccio a…»: pagina e pulsante esatti dal registro dei comandi.

    Ritorna (contesto, extra) con ``extra``: ``actions`` per la chat, ``page_hint`` per cercare i
    capitoli di guida della pagina, ``rotta`` per l'audit.
    """
    extra = {"actions": [], "page_hint": "", "rotta": ""}
    testi: list[str] = []
    fonti: list[str] = []
    try:
        pagina = guida_dinamica.componi(request, payload.get("page")) if payload.get("page") else {}
        if pagina.get("esito") == "ok":
            extra["rotta"] = pagina["rotta"]
            extra["page_hint"] = f"{pagina.get('modulo') or ''} {pagina.get('titolo') or ''}".strip()
            testo = guida_dinamica.testo_per_ai(pagina)
            if testo:
                testi.append(
                    testo + "\nISTRUZIONE: l'utente sta guardando questa pagina. Se chiede cosa fare, rispondi con "
                    "passi numerati nell'ordine dato, col nome esatto del pulsante; non aggiungere passi o pulsanti."
                )
                fonti.append(f"tool:pagina:{pagina['rotta']}")
            for passo in pagina.get("passi") or []:
                if passo.get("azione") == "url" and passo.get("pulsante"):
                    extra["actions"].append({
                        "pulsante": passo["pulsante"], "dove": extra["page_hint"], "url": passo["bersaglio"],
                        "consentito": True, "chi": "",
                    })
        if _HOWTO_INTENT_RE.search(message or ""):
            comandi = guida_dinamica.comandi_per(request, message)
            if comandi:
                testi.append(guida_dinamica.testo_comandi_per_ai(comandi))
                fonti.append("tool:portale:azioni")
                noti = {a["url"] for a in extra["actions"]}
                extra["actions"].extend(
                    {k: c[k] for k in ("pulsante", "dove", "url", "consentito", "chi")}
                    for c in comandi if not c["url"] or c["url"] not in noti
                )
    except Exception:  # la chat non si ferma per la guida dinamica
        logger.warning("ai_assistant: contesto di pagina/azioni non calcolato", exc_info=True)
        return runtime_context, extra
    if not testi:
        return runtime_context, extra
    testo = "\n\n".join(t for t in (runtime_context.text, *testi) if t)
    sorgenti = tuple(runtime_context.sources) + tuple(f for f in fonti if f not in runtime_context.sources)
    audit = getattr(runtime_context, "audit", None)
    return RuntimeContext(text=testo, sources=sorgenti, audit=audit if isinstance(audit, dict) else None), extra


def _conversation_state(request, payload: dict) -> tuple[object, object, bool]:
    """(conversazione dell'utente o None, history da passare al modello, rigenera).

    Per una conversazione salvata lo storico arriva dal DB e non dal browser; con
    «Rigenera» si tolgono l'ultima risposta e l'ultima domanda (che è il prompt).
    """
    history = payload.get("history")
    rigenera = bool(payload.get("regenerate"))
    if not conversazioni.abilitato():
        return None, history, rigenera
    conversazione = conversazioni.conversazione_di(request, payload.get("conversation_id"))
    if conversazione is None:
        return None, history, rigenera
    storico = conversazioni.storico_per_modello(conversazione)
    if rigenera:
        if storico and storico[-1]["role"] == "assistant":
            storico.pop()
        if storico and storico[-1]["role"] == "user":
            storico.pop()
    return conversazione, storico, rigenera


def _save_turn(request, conversazione, *, message, answer, sources, model, rigenera) -> int | None:
    """Salva il turno nello storico; un errore di salvataggio non rompe mai la chat."""
    try:
        saved = conversazioni.registra_turno(
            request,
            conversation_id=getattr(conversazione, "pk", None),
            domanda=message,
            risposta=answer,
            fonti=sources,
            modello=model,
            rigenera=rigenera and conversazione is not None,
        )
    except Exception:  # noqa: BLE001
        logger.exception("ai_assistant: salvataggio conversazione fallito")
        return None
    return saved.pk if saved is not None else None


@login_required
def chat_page(request):
    base_url = str(getattr(settings, "OLLAMA_BASE_URL", "") or "").strip()
    base_url_host = urlsplit(base_url).netloc if base_url else ""
    context = {
        "page_title": "Assistente AI",
        "ollama_enabled": bool(getattr(settings, "OLLAMA_CHAT_ENABLED", True)),
        "ollama_base_url": base_url,
        "ollama_base_url_host": base_url_host,
        "ollama_provider": str(getattr(settings, "OLLAMA_API_PROVIDER", "ollama") or "ollama").strip().lower(),
        "ollama_model": str(getattr(settings, "OLLAMA_CHAT_MODEL", "") or "").strip(),
        "ollama_timeout": int(getattr(settings, "OLLAMA_REQUEST_TIMEOUT_SECONDS", 60) or 60),
        "max_prompt_chars": int(getattr(settings, "OLLAMA_CHAT_MAX_PROMPT_CHARS", 4000) or 4000),
        "can_manage_knowledge": _can_manage_knowledge(request),
        "chat_history_enabled": conversazioni.abilitato(),
        "chat_history_days": conversazioni.giorni_conservazione(),
    }
    # Mentre l'utente scrive la domanda: indice RAG, vettori del routing e modello
    # chat vengono preparati in background, cosi' la prima risposta non li aspetta.
    prewarm_async()
    return render(request, "ai_assistant/chat.html", context)


@require_POST
@login_required
@_con_embedding_condiviso
def api_chat(request):
    if not bool(getattr(settings, "OLLAMA_CHAT_ENABLED", True)):
        return JsonResponse(
            {"ok": False, "error": "Assistente AI disabilitato in configurazione."},
            status=503,
        )

    allowed, retry_after = _check_rate_limit(request)
    if not allowed:
        return _rate_limited_response(retry_after)

    payload = _json_payload(request)
    message = str(payload.get("message") or "").strip()
    preferences = _clean_chat_preferences(payload.get("preferences"))
    if not message:
        return JsonResponse({"ok": False, "error": "Scrivi un messaggio prima di inviare."}, status=400)
    conversazione, history, rigenera = _conversation_state(request, payload)

    started = time.monotonic()
    runtime_context = build_runtime_context(request, message, history=history)
    runtime_context, guida_extra = _contesto_guida(request, payload, message, runtime_context)
    allow_specifiche, allow_procedure = sgi_rag_access(request)
    try:
        result = chat_with_ollama(
            message,
            history=history,
            chat=True,
            runtime_context=runtime_context.text,
            user_preferences=preferences,
            allow_specifiche=allow_specifiche,
            allow_procedure=allow_procedure,
            allowed_guides=guide_consentite(request),
            allowed_risorse=risorse_consentite(request),
            runtime_sources=runtime_context.sources,
            **({"page_hint": guida_extra["page_hint"]} if guida_extra["page_hint"] else {}),
        )
    except OllamaChatError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        runtime_audit = _runtime_audit_summary(runtime_context.audit)
        log_action(
            request,
            "ai_chat_error",
            "ai_assistant",
            {
                "model": str(getattr(settings, "OLLAMA_CHAT_MODEL", "") or "").strip(),
                "provider": str(getattr(settings, "OLLAMA_API_PROVIDER", "ollama") or "ollama").strip().lower(),
                "base_url_host": urlsplit(str(getattr(settings, "OLLAMA_BASE_URL", "") or "")).netloc,
                "prompt_chars": len(message),
                "elapsed_ms": elapsed_ms,
                "error_type": exc.__class__.__name__,
                **runtime_audit,
            },
        )
        return JsonResponse({"ok": False, "error": str(exc)}, status=502)

    elapsed_ms = int((time.monotonic() - started) * 1000)
    runtime_audit = _runtime_audit_summary(runtime_context.audit)
    log_action(
        request,
        "ai_chat",
        "ai_assistant",
            {
                "model": result.model,
                "prompt_chars": len(message),
                "response_chars": len(result.content),
                "rag_sources_count": len(result.sources),
                "runtime_sources_count": len(runtime_context.sources),
                "rag_context_chars": result.rag_context_chars,
                "verifica_difetti": int(result.verifica.get("difetti") or 0),
                "verifica_riscritta": bool(result.verifica.get("riscritta")),
                "verifica_residui": int(result.verifica.get("residui") or 0),
                "ai_preferences": sorted(preferences.keys()),
                "elapsed_ms": elapsed_ms,
                "moduli_senza_dati": moduli_senza_dati(message, runtime_context.sources),
                "pagina_rotta": guida_extra["rotta"],
                "azioni_proposte": len(guida_extra["actions"]),
                **runtime_audit,
            },
        )
    sources = list(result.sources)
    for source in runtime_context.sources:
        if source not in sources:
            sources.append(source)

    suggested_questions = _build_suggested_questions(message, result.content)
    conversation_id = _save_turn(
        request, conversazione, message=message, answer=result.content,
        sources=sources, model=result.model, rigenera=rigenera,
    )

    return JsonResponse(
        {
            "ok": True,
            "message": result.content,
            "model": result.model,
            "elapsed_ms": elapsed_ms,
            "sources": sources,
            "source_links": link_fonti(sources),
            "actions": guida_extra["actions"],
            "suggested_questions": suggested_questions,
            "conversation_id": conversation_id,
        }
    )


def _ndjson(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


@require_POST
@login_required
@_con_embedding_condiviso
def api_chat_stream(request):
    """Variante streaming di ``api_chat``: emette NDJSON con eventi incrementali.

    Eventi (uno per riga):
      {"type": "delta", "text": "..."}              token incrementale
      {"type": "revisione"}                         controllo sulle fonti: la risposta viene riscritta
      {"type": "replace", "text": "..."}            testo che sostituisce quello trasmesso
      {"type": "done",  "model", "elapsed_ms", ...} chiusura con metadati
      {"type": "error", "error": "..."}             errore prima di ogni token

    Il setup (ACL/contesto live, validazione, apertura connessione) avviene in
    modo sincrono: errori di setup tornano come JSON con status HTTP corretto,
    cosi' il frontend puo' ripiegare sull'endpoint non-streaming.
    """
    if not bool(getattr(settings, "OLLAMA_CHAT_ENABLED", True)):
        return JsonResponse(
            {"ok": False, "error": "Assistente AI disabilitato in configurazione."},
            status=503,
        )

    allowed, retry_after = _check_rate_limit(request)
    if not allowed:
        return _rate_limited_response(retry_after)

    payload = _json_payload(request)
    message = str(payload.get("message") or "").strip()
    preferences = _clean_chat_preferences(payload.get("preferences"))
    if not message:
        return JsonResponse({"ok": False, "error": "Scrivi un messaggio prima di inviare."}, status=400)
    conversazione, history, rigenera = _conversation_state(request, payload)

    started = time.monotonic()
    runtime_context = build_runtime_context(request, message, history=history)
    runtime_context, guida_extra = _contesto_guida(request, payload, message, runtime_context)
    runtime_audit = _runtime_audit_summary(runtime_context.audit)
    model = str(getattr(settings, "OLLAMA_CHAT_MODEL", "") or "").strip()
    allow_specifiche, allow_procedure = sgi_rag_access(request)

    try:
        stream, meta = open_ollama_stream(
            message,
            history=history,
            runtime_context=runtime_context.text,
            user_preferences=preferences,
            allow_specifiche=allow_specifiche,
            allow_procedure=allow_procedure,
            allowed_guides=guide_consentite(request),
            allowed_risorse=risorse_consentite(request),
            runtime_sources=runtime_context.sources,
            **({"page_hint": guida_extra["page_hint"]} if guida_extra["page_hint"] else {}),
        )
    except OllamaChatError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        log_action(
            request,
            "ai_chat_error",
            "ai_assistant",
            {
                "model": model,
                "provider": str(getattr(settings, "OLLAMA_API_PROVIDER", "ollama") or "ollama").strip().lower(),
                "base_url_host": urlsplit(str(getattr(settings, "OLLAMA_BASE_URL", "") or "")).netloc,
                "prompt_chars": len(message),
                "elapsed_ms": elapsed_ms,
                "error_type": exc.__class__.__name__,
                "streamed": True,
                **runtime_audit,
            },
        )
        return JsonResponse({"ok": False, "error": str(exc)}, status=502)

    sources = list(meta.get("sources") or ())
    for source in runtime_context.sources:
        if source not in sources:
            sources.append(source)

    def event_stream():
        chunks: list[str] = []
        stream_error = ""
        error_type = ""
        try:
            for piece in iter_ollama_stream(stream, meta.get("provider", "ollama")):
                chunks.append(piece)
                yield _ndjson({"type": "delta", "text": piece})
        except OllamaChatError as exc:
            # Messaggio funzionale pensato per l'utente/admin (no internals).
            stream_error = str(exc) or "Errore durante lo streaming della risposta."
            error_type = "OllamaChatError"
        except Exception as exc:  # noqa: BLE001 — non esporre dettagli interni al client
            stream_error = "Errore durante lo streaming della risposta."
            error_type = exc.__class__.__name__

        full_text = "".join(chunks).strip()
        # Controllo sulle fonti: se la risposta nomina pulsanti, numeri o codici non scritti nel
        # contesto il modello la riscrive e il testo corretto sostituisce quello trasmesso.
        verifica = {}
        if not stream_error and difetti_risposta_stream(full_text, meta):
            yield _ndjson({"type": "revisione"})
            try:
                corretta, verifica = correggi_risposta_stream(full_text, meta)
            except Exception:  # noqa: BLE001 — il controllo non deve far perdere la risposta
                corretta = full_text
            if corretta != full_text:
                full_text = corretta
                yield _ndjson({"type": "replace", "text": full_text})
        elapsed_ms = int((time.monotonic() - started) * 1000)

        if stream_error and not full_text:
            log_action(
                request,
                "ai_chat_error",
                "ai_assistant",
                {
                    "model": meta.get("model") or model,
                    "prompt_chars": len(message),
                    "elapsed_ms": elapsed_ms,
                    "error_type": error_type or "StreamError",
                    "streamed": True,
                    **runtime_audit,
                },
            )
            yield _ndjson({"type": "error", "error": stream_error})
            return

        log_action(
            request,
            "ai_chat",
            "ai_assistant",
            {
                "model": meta.get("model") or model,
                "prompt_chars": len(message),
                "response_chars": len(full_text),
                "rag_sources_count": len(meta.get("sources") or ()),
                "runtime_sources_count": len(runtime_context.sources),
                "rag_context_chars": meta.get("rag_context_chars") or 0,
                "verifica_difetti": int(verifica.get("difetti") or 0),
                "verifica_riscritta": bool(verifica.get("riscritta")),
                "verifica_residui": int(verifica.get("residui") or 0),
                "ai_preferences": sorted(preferences.keys()),
                "elapsed_ms": elapsed_ms,
                "streamed": True,
                "stream_partial_error": bool(stream_error),
                "moduli_senza_dati": moduli_senza_dati(message, runtime_context.sources),
                "pagina_rotta": guida_extra["rotta"],
                "azioni_proposte": len(guida_extra["actions"]),
                **runtime_audit,
            },
        )

        done_event = {
            "type": "done",
            "model": meta.get("model") or model,
            "elapsed_ms": elapsed_ms,
            "sources": sources,
            "source_links": link_fonti(sources),
            "actions": guida_extra["actions"],
            "suggested_questions": _build_suggested_questions(message, full_text),
            "conversation_id": _save_turn(
                request, conversazione, message=message, answer=full_text,
                sources=sources, model=meta.get("model") or model, rigenera=rigenera,
            ),
        }
        if stream_error:
            done_event["partial_error"] = stream_error
        yield _ndjson(done_event)

    response = StreamingHttpResponse(event_stream(), content_type="application/x-ndjson; charset=utf-8")
    response["Cache-Control"] = "no-cache, no-transform"
    response["X-Accel-Buffering"] = "no"
    return response


_DAILY_BRIEF_QUERY = (
    "cosa devo fare oggi? riepilogo personale delle mie attivita', scadenze e "
    "cose da gestire di oggi nei moduli a cui ho accesso"
)
_DAILY_BRIEF_PROMPT = (
    "Prepara il mio brief operativo personale di oggi basandoti ESCLUSIVAMENTE sul "
    "contesto live. Elenca in massimo 6 punti, dal piu' importante, le cose che devo "
    "gestire o sapere oggi (scadenze imminenti, attivita' o task in ritardo, ticket "
    "urgenti, procedure o notizie da leggere/confermare, DPI o ferie rilevanti). "
    "Una riga per punto, tono diretto e operativo, in italiano. Non inventare voci "
    "non presenti nel contesto. Se non c'e' nulla di rilevante, dillo in una riga."
)


@require_GET
def api_cerca_documenti(request):
    """Ricerca veloce in guide, procedure, schede e risorse Sapere per la barra «Cerca o vai a…».

    Niente LLM: solo il recupero dell'assistente (``cerca_documenti``) con gli
    stessi permessi della chat (guide consentite, specifiche/procedure solo a chi
    le apre nel modulo)."""
    from .services import cerca_documenti

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return JsonResponse({"ok": False, "reason": "unauthenticated"}, status=401)
    q = str(request.GET.get("q") or "").strip()[:200]
    if len(q) < 3:
        return JsonResponse({"ok": True, "stato": "pronto", "results": []})
    inizio = time.monotonic()
    allow_specifiche, allow_procedure, guide, risorse = _permessi_documenti(request)
    ms_permessi = int((time.monotonic() - inizio) * 1000)
    from core.sql_testi_fissi import testi_a_lunghezza_fissa

    with testi_a_lunghezza_fissa():  # parte a ogni pausa mentre si scrive: una lettera in più non ricompila
        stato, risultati = cerca_documenti(
            q,
            allow_specifiche=allow_specifiche,
            allow_procedure=allow_procedure,
            allowed_guides=guide,
            allowed_risorse=risorse,
        )
    ms = int((time.monotonic() - inizio) * 1000)
    if ms >= int(getattr(settings, "GLOBAL_SEARCH_SLOW_LOG_MS", 1500) or 10**9):
        logger.warning("cerca documenti lenta: %d ms (permessi %d ms), stato %s", ms, ms_permessi, stato)
    return JsonResponse({"ok": True, "stato": stato, "results": risultati, "ms": ms})


_PERMESSI_DOCUMENTI: dict = {}


def _permessi_documenti(request) -> tuple[bool, bool, frozenset, frozenset]:
    """``(specifiche, procedure, guide, risorse)`` che la persona può vedere nella ricerca dei documenti.

    La barra «Cerca o vai a…» la chiama a ogni tasto e ogni calcolo passa decine di decisioni ACL (una
    per guida): il risultato resta in memoria per ``AI_PERMESSI_DOCUMENTI_CACHE_SECONDS`` per la stessa
    persona e la stessa versione dei permessi (un permesso cambiato la invalida subito).
    """
    durata = int(getattr(settings, "AI_PERMESSI_DOCUMENTI_CACHE_SECONDS", 120) or 0)
    chiave = None
    if durata > 0 and getattr(request.user, "pk", None):
        from core.permessi.cache import versione_permessi

        chiave = (request.user.pk, versione_permessi())
        pronta = _PERMESSI_DOCUMENTI.get(chiave)
        if pronta is not None and pronta[1] > time.monotonic():
            return pronta[0]
    allow_specifiche, allow_procedure = sgi_rag_access(request)
    valore = (allow_specifiche, allow_procedure, guide_consentite(request), risorse_consentite(request))
    if chiave:
        if len(_PERMESSI_DOCUMENTI) > 2000:
            _PERMESSI_DOCUMENTI.clear()
        _PERMESSI_DOCUMENTI[chiave] = (valore, time.monotonic() + durata)
    return valore


def _seconds_until_end_of_day() -> int:
    now = timezone.localtime()
    end = now.replace(hour=23, minute=59, second=59, microsecond=0)
    return max(60, int((end - now).total_seconds()))


@login_required
def api_daily_brief(request):
    """Brief operativo personale del giorno, generato dall'AI sui dati live ACL-filtrati.

    On-demand con cache per-utente/per-giorno (si genera alla prima apertura,
    poi servito dalla cache). ``?refresh=1`` forza la rigenerazione (con throttle).
    Fail-safe: se il modello non risponde, mostra comunque gli item grezzi.
    """
    if not bool(getattr(settings, "OLLAMA_DAILY_BRIEF_ENABLED", True)) or not bool(
        getattr(settings, "OLLAMA_CHAT_ENABLED", True)
    ):
        return JsonResponse({"ok": False, "error": "Brief AI non disponibile."}, status=503)

    user_id = getattr(request.user, "id", None) or "anon"
    cache_key = daily_brief_cache_key(user_id)
    force = request.GET.get("refresh") == "1"

    if not force:
        try:
            cached = cache.get(cache_key)
        except Exception:
            cached = None
        if isinstance(cached, dict) and cached.get("message"):
            return JsonResponse({"ok": True, "cached": True, **cached})
    else:
        allowed, retry_after = _check_rate_limit(request)
        if not allowed:
            return _rate_limited_response(retry_after)

    if bool(getattr(settings, "OLLAMA_DAILY_BRIEF_ASYNC", True)) and getattr(request.user, "pk", None):
        # Il modello impiega 20-25 s (misura del 10/12: media 22,8 s): la richiesta non lo aspetta più,
        # tenendo fermo un thread del server. Il brief si prepara in background e il riquadro lo richiede.
        if force:
            cache.delete(cache_key)
        avviato = _avvia_brief_in_background(request.user)
        if avviato:
            log_action(request, "ai_daily_brief", "ai_assistant", {"forced": force, "in_background": True})
        return JsonResponse(
            {"ok": True, "pending": True, "message": "", "retry_ms": _BRIEF_RIPROVA_MS}, status=202
        )

    data, info = genera_daily_brief(request)
    try:
        cache.set(cache_key, data, timeout=_durata_brief(data, info))
    except Exception:
        pass

    log_action(
        request,
        "ai_daily_brief",
        "ai_assistant",
        {**info, "forced": force},
    )
    return JsonResponse({"ok": True, "cached": False, **data})


_BRIEF_RIPROVA_MS = 4000


def _chiave_brief_in_corso(user_id) -> str:
    return f"ai_daily_brief:in_corso:{user_id}:{timezone.localdate().isoformat()}"


def _durata_brief(data: dict, info: dict) -> int:
    """Fino a fine giornata; se il modello non ha risposto (testo di riserva) solo 10 minuti, così il
    brief vero arriva appena l'AI torna invece di restare il messaggio d'errore per tutto il giorno."""
    if info.get("had_context") and not data.get("model"):
        return 600
    return _seconds_until_end_of_day()


def _avvia_brief_in_background(user) -> bool:
    """Prepara il brief della persona in un thread (uno alla volta per persona). False se già in corso."""
    chiave_in_corso = _chiave_brief_in_corso(user.pk)
    durata = int(getattr(settings, "OLLAMA_DAILY_BRIEF_TIMEOUT_SECONDS", 45) or 45) + 60
    try:
        if not cache.add(chiave_in_corso, 1, timeout=durata):
            return False
    except Exception:
        return False
    threading.Thread(target=prepara_brief, args=(user.pk,), name="ai-daily-brief", daemon=True).start()
    return True


def prepara_brief(user_id) -> None:
    """Genera il brief di oggi per ``user_id`` (stessi dati e permessi della persona) e lo mette in cache."""
    from django.contrib.auth import get_user_model
    from django.db import connection

    from core.acl_resolver import memo_permessi

    from .daily_brief_notturno import _richiesta_per

    try:
        user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
        if user is None:
            return
        with memo_permessi():
            data, info = genera_daily_brief(_richiesta_per(user))
        cache.set(daily_brief_cache_key(user_id), data, timeout=_durata_brief(data, info))
        logger.info("ai_assistant: brief preparato in background in %s ms", info.get("elapsed_ms"))
    except Exception:
        logger.exception("ai_assistant: brief in background non preparato")
    finally:
        try:
            cache.delete(_chiave_brief_in_corso(user_id))
        except Exception:
            pass
        connection.close()


def daily_brief_cache_key(user_id, giorno: str | None = None) -> str:
    """Chiave di cache del brief: la usano la pagina e la generazione notturna."""
    return f"ai_daily_brief:{user_id}:{giorno or timezone.localdate().isoformat()}"


def genera_daily_brief(request) -> tuple[dict, dict]:
    """``(dati per la pagina, riepilogo per l'audit)`` del brief della persona di ``request``.

    Usata dalla view e da ``daily_brief_notturno`` (stessi dati ACL-filtrati della persona).
    """
    started = time.monotonic()
    runtime_context = build_runtime_context(request, _DAILY_BRIEF_QUERY)
    has_context = bool(runtime_context.text.strip())

    model = ""
    if not has_context:
        message = "Per oggi non risultano attivita' o scadenze rilevanti da gestire nei tuoi moduli."
    else:
        try:
            result = chat_with_ollama(
                _DAILY_BRIEF_PROMPT,
                runtime_context=runtime_context.text,
                user_preferences={"style": "sintetico", "show_limits": True},
                # Timeout dedicato piu' corto: il brief non e' critico e non deve
                # tenere occupato un worker per l'intero OLLAMA_REQUEST_TIMEOUT_SECONDS.
                timeout=int(getattr(settings, "OLLAMA_DAILY_BRIEF_TIMEOUT_SECONDS", 45) or 45),
            )
            message = result.content
            model = result.model
        except OllamaChatError:
            # Fail-safe: niente AI ma mostriamo comunque le fonti/segnali grezzi.
            message = (
                "Servizio AI non disponibile al momento. Apri «Mie attivita'» nel "
                "portale per il riepilogo completo delle cose da gestire."
            )

    elapsed_ms = int((time.monotonic() - started) * 1000)
    data = {
        "message": message,
        "model": model,
        "generated_at": timezone.localtime().strftime("%H:%M"),
        "sources": list(runtime_context.sources),
    }
    info = {
        "model": model,
        "response_chars": len(message),
        "elapsed_ms": elapsed_ms,
        "had_context": has_context,
        **_runtime_audit_summary(runtime_context.audit),
    }
    return data, info


@require_POST
@login_required
def api_genera_report(request):
    """Genera un report PDF su un argomento, ancorato al contesto live ACL-gated.

    Read-only: i dati vengono dai tool live (ACL dell'utente) e dal RAG; l'AI scrive
    solo la prosa, cita le fonti e non inventa. PDF marcato come bozza (umano firma).
    Audit solo-metadati. Fail-safe: AI giu' -> 502, niente PDF.
    """
    if not bool(getattr(settings, "OLLAMA_CHAT_ENABLED", True)):
        return JsonResponse({"ok": False, "error": "Assistente AI disabilitato in configurazione."}, status=503)

    allowed, retry_after = _check_rate_limit(request)
    if not allowed:
        return _rate_limited_response(retry_after)

    payload = _json_payload(request)
    topic = str(payload.get("topic") or "").replace("\x00", "").strip()
    if not topic:
        return JsonResponse({"ok": False, "error": "Indica l'argomento del report."}, status=400)

    started = time.monotonic()
    from .ai_report import genera_report, render_report_pdf

    report = genera_report(request, topic)
    if not report["ai_disponibile"] and not report["markdown"]:
        return JsonResponse(
            {"ok": False, "error": "Servizio AI non disponibile per generare il report. Riprova piu' tardi."},
            status=502,
        )

    autore = (request.user.get_full_name() or request.user.get_username() or "").strip()
    try:
        pdf_bytes = render_report_pdf(report, autore=autore)
    except Exception:  # noqa: BLE001 — reportlab assente/errore di rendering
        return JsonResponse({"ok": False, "error": "Generazione del PDF non disponibile."}, status=503)

    elapsed_ms = int((time.monotonic() - started) * 1000)
    log_action(
        request,
        "ai_report",
        "ai_assistant",
        {
            "model": report.get("model"),
            "topic_chars": len(topic),
            "report_chars": len(report.get("markdown") or ""),
            "sources_count": len(report.get("fonti") or []),
            "had_context": report.get("has_context"),
            "format": "pdf",
            "elapsed_ms": elapsed_ms,
            **_runtime_audit_summary(report.get("runtime_audit")),
        },
    )

    filename = f"report-ai-{timezone.localdate().strftime('%Y%m%d')}.pdf"
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Content-Length"] = str(len(pdf_bytes))
    return response


@require_POST
@login_required
def api_save_knowledge(request):
    if not _can_manage_knowledge(request):
        return JsonResponse(
            {"ok": False, "error": "Permessi insufficienti per salvare conoscenza AI."},
            status=403,
        )

    payload = _json_payload(request)
    question = str(payload.get("question") or "").replace("\x00", "").strip()
    answer = str(payload.get("answer") or "").replace("\x00", "").strip()
    source_label = str(payload.get("source_label") or "FAQ Portale").replace("\x00", "").strip()[:120]
    if not question or not answer:
        return JsonResponse({"ok": False, "error": "Domanda e risposta sono obbligatorie."}, status=400)
    if len(question) > 500:
        question = question[:500].rstrip()
    if len(answer) > 6000:
        answer = answer[:6000].rstrip()

    # SEC (audit B8): una risposta della chat puo' contenere dati HR o personali e
    # la FAQ e' letta dal RAG di TUTTI gli utenti: nasce disattivata e si attiva
    # dopo la revisione in «FAQ & Knowledge AI».
    entry = AiKnowledgeEntry.objects.create(
        question=question,
        answer=answer,
        source_label=source_label or "FAQ Portale",
        is_active=False,
        created_by=request.user,
        updated_by=request.user,
    )
    clear_knowledge_cache()
    log_action(
        request,
        "ai_knowledge_save",
        "ai_assistant",
        {
            "entry_id": entry.id,
            "question_chars": len(question),
            "answer_chars": len(answer),
            "source_label": entry.source_label,
        },
    )
    return JsonResponse({
        "ok": True,
        "entry_id": entry.id,
        "message": "Salvata come bozza: attivala da «FAQ & Knowledge AI» dopo averla rivista.",
    })


@require_POST
@login_required
def api_feedback(request):
    """Salva il feedback thumbs up/down su una risposta AI.

    Payload JSON: {"prompt": "...", "response": "...", "rating": "up"|"down", "correction": "..."}
    Se rating == "down" e correction non vuoto, crea anche una AiKnowledgeEntry bozza (is_active=False).
    """
    payload = _json_payload(request)
    prompt = str(payload.get("prompt") or "").replace("\x00", "").strip()
    response_text = str(payload.get("response") or "").replace("\x00", "").strip()
    rating = str(payload.get("rating") or "").strip().lower()
    correction = str(payload.get("correction") or "").replace("\x00", "").strip()

    if not prompt or not response_text:
        return JsonResponse({"ok": False, "error": "Prompt e risposta sono obbligatori."}, status=400)
    if rating not in {"up", "down"}:
        return JsonResponse({"ok": False, "error": "Rating non valido. Usa 'up' o 'down'."}, status=400)

    # Tronca ai limiti definiti nel modello
    prompt = prompt[:500]
    response_text = response_text[:2000]
    correction = correction[:6000]

    knowledge_entry = None
    if rating == "down" and correction:
        knowledge_entry = AiKnowledgeEntry.objects.create(
            question=prompt,
            answer=correction,
            source_label="Feedback chat",
            is_active=False,  # bozza — richiede approvazione admin
            created_by=request.user,
            updated_by=request.user,
        )

    feedback = AiChatFeedback.objects.create(
        user=request.user if request.user.is_authenticated else None,
        prompt=prompt,
        response=response_text,
        rating=rating,
        correction=correction,
        source_label="Feedback chat",
        is_reviewed=False,
        knowledge_entry=knowledge_entry,
    )

    log_action(
        request,
        "ai_feedback",
        "ai_assistant",
        {
            "feedback_id": feedback.id,
            "rating": rating,
            "has_correction": bool(correction),
            "knowledge_entry_id": knowledge_entry.id if knowledge_entry else None,
        },
    )

    return JsonResponse(
        {
            "ok": True,
            "message": "Grazie per il feedback.",
            "feedback_id": feedback.id,
        }
    )


def _json_non_autenticato() -> JsonResponse:
    return JsonResponse({"ok": False, "error": "Accesso richiesto."}, status=401)


@require_POST
def api_guida_pagina(request):
    """«Cosa faccio qui?»: stato e prossime azioni della pagina, riletti dal server coi permessi di chi chiede.

    Il browser manda solo il percorso. Niente modello: la risposta è pronta subito e resta disponibile
    anche con l'AI spenta. Audit con i soli metadati (rotta, numero di passi).
    """
    if not getattr(request.user, "is_authenticated", False):
        return _json_non_autenticato()
    dati = guida_dinamica.componi(request, _json_payload(request).get("path"))
    if dati["esito"] == "negato":
        return JsonResponse({"ok": False, "error": "Non hai accesso a questa pagina."}, status=403)
    if dati["esito"] != "ok":
        return JsonResponse({"ok": False, "error": "Pagina non riconosciuta."}, status=404)
    log_action(
        request, "ai_guida_pagina", "ai_assistant",
        {"rotta": dati["rotta"], "registro": dati["registro"], "passi": len(dati["passi"]),
         "guida_statica": bool(dati["guida"])},
    )
    return JsonResponse({"ok": True, **dati})


@require_POST
def api_guida_pagina_esito(request):
    """«Ti è servito?» sul riquadro della guida di pagina: si registra solo rotta ed esito."""
    if not getattr(request.user, "is_authenticated", False):
        return _json_non_autenticato()
    payload = _json_payload(request)
    path = guida_dinamica.percorso_pulito(payload.get("path"))
    rotta, _kwargs = guida_dinamica.risolvi(path) if path else ("", {})
    if not rotta or not guida_dinamica.percorso_consentito(request, path):
        return JsonResponse({"ok": False, "error": "Pagina non riconosciuta."}, status=404)
    log_action(request, "ai_guida_esito", "ai_assistant", {"rotta": rotta, "utile": bool(payload.get("utile"))})
    return JsonResponse({"ok": True})


@login_required
def guida(request):
    from .guida import sezioni

    return render(request, "ai_assistant/guida.html", {"page_title": "Assistente AI — guida", "sezioni": sezioni()})


# ── Storico conversazioni (solo il proprietario) ─────────────────────────────


def _history_disabled_response() -> JsonResponse:
    return JsonResponse({"ok": False, "error": "Lo storico delle conversazioni non è attivo."}, status=404)


@login_required
def api_conversazioni(request):
    if not conversazioni.abilitato():
        return _history_disabled_response()
    return JsonResponse({
        "ok": True,
        "conversazioni": conversazioni.elenco(request),
        "giorni_conservazione": conversazioni.giorni_conservazione(),
    })


@login_required
def api_conversazione(request, conversation_id: int):
    if not conversazioni.abilitato():
        return _history_disabled_response()
    conversazione = conversazioni.conversazione_di(request, conversation_id)
    if conversazione is None:
        return JsonResponse({"ok": False, "error": "Conversazione non trovata."}, status=404)
    return JsonResponse({"ok": True, **conversazioni.dettaglio(conversazione)})


@require_POST
@login_required
def api_conversazione_elimina(request, conversation_id: int):
    if not conversazioni.abilitato():
        return _history_disabled_response()
    if not conversazioni.elimina(request, conversation_id):
        return JsonResponse({"ok": False, "error": "Conversazione non trovata."}, status=404)
    log_action(request, "ai_conversazione_eliminata", "ai_assistant", {"conversazioni": 1})
    return JsonResponse({"ok": True})


@require_POST
@login_required
def api_conversazioni_elimina_tutte(request):
    if not conversazioni.abilitato():
        return _history_disabled_response()
    numero = conversazioni.elimina_tutte(request)
    log_action(request, "ai_conversazione_eliminata", "ai_assistant", {"conversazioni": numero, "tutte": True})
    return JsonResponse({"ok": True, "eliminate": numero})
