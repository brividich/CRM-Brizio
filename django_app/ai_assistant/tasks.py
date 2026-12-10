"""Task periodici django-q2 per il modulo ai_assistant.

Registrati in modo idempotente da ``automazioni.schedules`` /
``setup_q_schedules``. Non avviare task qui: usare il management command.
"""
from __future__ import annotations

import logging

from core.blocco_lavori import MARGINE_SECONDI, un_solo_alla_volta

logger = logging.getLogger(__name__)

# Timeout django-q del brief notturno (automazioni/schedules.py): il blocco dura di più.
TIMEOUT_BRIEF_NOTTURNO = 3600


def run_warmup_ollama(timeout: int | None = None) -> dict:
    """Pre-carica il modello chat Ollama per azzerare il cold start.

    Wrappa ``services.warmup_ollama()``. **Fail-safe**: non solleva mai, così il
    cluster django-q non va in errore se Ollama è giù. Va schedulato a intervalli
    inferiori al ``keep_alive`` del modello (default 30m): ogni run rinnova il
    timer keep_alive, quindi il modello resta caldo in memoria e la prima
    richiesta utente non paga il caricamento (causa principale dei timeout
    «Timeout dopo Ns»). Con provider Open WebUI è un no-op (esito ``skipped``).
    """
    from ai_assistant.services import warmup_ollama

    try:
        result = warmup_ollama(timeout=timeout)
        if not result.get("ok") and not result.get("skipped"):
            logger.warning("warmup_ollama non riuscito: %s", result.get("message"))
        return result
    except Exception:
        logger.exception("run_warmup_ollama: errore inatteso")
        return {"ok": False, "skipped": False, "loaded": False, "message": "errore inatteso"}


@un_solo_alla_volta("ai_daily_brief_notturno", TIMEOUT_BRIEF_NOTTURNO + MARGINE_SECONDI, "Brief notturno")
def run_daily_brief_notturno() -> dict:
    """Prepara all'alba il riepilogo AI del giorno per chi lo usa (``daily_brief_notturno``).

    **Fail-safe**: non solleva; con Ollama giù i brief restano da generare alla prima apertura.
    """
    from django.conf import settings

    from ai_assistant.daily_brief_notturno import pregenera

    if not bool(getattr(settings, "OLLAMA_DAILY_BRIEF_NOTTURNO", True)):
        return {"ok": True, "skipped": True, "message": "Brief notturno disattivato."}
    try:
        return {"ok": True, **pregenera()}
    except Exception:
        logger.exception("run_daily_brief_notturno: errore inatteso")
        return {"ok": False, "message": "errore inatteso"}


# Poco oltre il timeout dedicato dello schedule (900 s): un lock orfano scade da solo.
_INDEX_SGI_LOCK_SECONDS = 960


def run_ricostruisci_indice_rag(force: bool = False) -> dict:
    """Costruisce l'indice RAG nel cluster e lo salva su file per il portale.

    Schedulato a intervalli brevi e accodato dal portale quando i documenti cambiano:
    se il file è già allineato ai documenti esce subito. **Fail-safe**: non solleva.
    """
    from django.core.cache import cache

    from ai_assistant import indice_file
    from ai_assistant.services import build_and_save_knowledge_index

    if not indice_file.attivo():
        return {"ok": True, "skipped": True, "message": "Indice su file disattivato."}
    lock_key = "ai_assistant:indice_rag:lock"
    if not cache.add(lock_key, "1", _INDEX_SGI_LOCK_SECONDS):
        return {"ok": True, "skipped": True, "message": "Ricostruzione gia' in corso."}
    try:
        esito = build_and_save_knowledge_index(force=force)
        _pulisci_vecchi_vettori_in_cache(esito)
        return esito
    except Exception:
        logger.exception("run_ricostruisci_indice_rag: errore inatteso")
        return {"ok": False, "skipped": False, "message": "errore inatteso"}
    finally:
        cache.delete(lock_key)
        cache.delete(indice_file._RICHIESTA_CHIAVE)


def _pulisci_vecchi_vettori_in_cache(esito: dict) -> None:
    """Dopo che i vettori sono passati su file (``vettori_file``), una volta sola libera la cache su
    tabella dalle voci ``ai_embed:*`` del vecchio sistema (in produzione ~940 MB). Fail-safe."""
    try:
        from ai_assistant import vettori_file
        from ai_assistant.services import _effective_embed_model, embeddings_enabled

        if not vettori_file.attivo() or not embeddings_enabled():
            return
        modello = _effective_embed_model()
        if modello and vettori_file.percorso(modello).exists():
            tolte = vettori_file.pulisci_cache_vecchia()
            if tolte and isinstance(esito, dict):
                esito["vecchi_vettori_tolti_dalla_cache"] = tolte
    except Exception:
        logger.warning("Pulizia dei vecchi vettori in cache non eseguita", exc_info=True)


def run_index_sgi_documents() -> dict:
    """Indicizza/scalda il corpus documentale SGI nel RAG dell'assistente.

    Wrappa ``services.index_sgi_documents()``. **Fail-safe**: non solleva mai, così
    il cluster django-q non va in errore se Ollama/embeddings sono giù. La prima
    build è la più costosa (estrazione PDF + embedding); poi è in cache per
    ``file_hash``/content-hash. Schedulalo a bassa frequenza (es. notturna) per
    evitare che sia la prima chat della giornata a pagare la ricostruzione.
    """
    from django.core.cache import cache

    from ai_assistant.services import index_sgi_documents

    lock_key = "ai_assistant:index_sgi_documents:lock"
    if not cache.add(lock_key, "1", _INDEX_SGI_LOCK_SECONDS):
        return {"ok": True, "skipped": True, "message": "Indicizzazione SGI gia' in corso."}
    try:
        result = index_sgi_documents()
        if not result.get("ok") and not result.get("skipped"):
            logger.warning("index_sgi_documents non riuscito: %s", result.get("message"))
        return result
    except Exception:
        logger.exception("run_index_sgi_documents: errore inatteso")
        return {"ok": False, "skipped": False, "message": "errore inatteso"}
    finally:
        cache.delete(lock_key)


_RAG_QUALITY_STATE_KEY = "monitoring:rag-quality:fingerprint"


def run_rag_quality_alert() -> dict:
    """Valuta la QUALITÀ del RAG SGI (``ai_eval --rag-sgi``) e allerta gli admin se
    l'indice è vuoto (``sgi_chunks=0``) o la recall scende sotto soglia.

    Complementare a ``monitoring.run_ai_readiness_alert`` (che verifica la *liveness*
    di Ollama/TEI): qui si misura se il RAG *risponde bene*. Riusa l'intera logica di
    ``ai_eval`` via ``call_command`` (nessuna duplicazione) e l'invio email del
    monitoring (rate-limited, solo al cambio stato). **Fail-safe**: non solleva mai.
    Schedulalo dopo il warm dell'indice (es. notte), a bassa frequenza (l'eval
    ricostruisce l'indice). Soglia: ``OLLAMA_RAG_SGI_MIN_RECALL`` (default 0.7).
    """
    import io
    import json

    from django.conf import settings
    from django.core.cache import cache
    from django.core.management import call_command

    result: dict = {"degraded": False, "emailed": False}
    summary: dict = {}
    try:
        buffer = io.StringIO()
        call_command("ai_eval", "--rag-sgi", "--json", stdout=buffer)
        summary = (json.loads(buffer.getvalue() or "{}") or {}).get("summary", {}) or {}
    except Exception as exc:
        result["error"] = f"{exc.__class__.__name__}: {exc}"
        logger.exception("run_rag_quality_alert: ai_eval fallito")

    sgi_chunks = int(summary.get("sgi_chunks") or 0)
    cases = int(summary.get("cases") or 0)
    recall_hits = summary.get("recall_hits")
    recall_pct = (recall_hits / cases) if (isinstance(recall_hits, (int, float)) and cases) else None
    min_recall = float(getattr(settings, "OLLAMA_RAG_SGI_MIN_RECALL", 0.7) or 0.0)
    result.update({"sgi_chunks": sgi_chunks, "recall_hits": recall_hits,
                   "cases": cases, "recall_pct": recall_pct})

    problems: list[str] = []
    if "error" in result:
        problems.append(f"ai_eval --rag-sgi non eseguibile: {result['error']}")
    elif sgi_chunks == 0:
        problems.append("Indice SGI vuoto (sgi_chunks=0): nessun documento citabile dall'AI.")
    elif recall_pct is not None and recall_pct < min_recall:
        problems.append(
            f"Recall RAG-SGI {recall_pct:.0%} sotto soglia {min_recall:.0%} "
            f"({recall_hits}/{cases} golden)."
        )

    result["degraded"] = bool(problems)
    if not problems:
        try:
            from monitoring.models import Issue
            from monitoring.services import resolve_health_check_issue

            resolve_health_check_issue(
                check_name="ai_rag_quality", category=Issue.Category.DATA,
                summary="RAG SGI tornato sopra soglia.",
            )
        except Exception:
            logger.exception("run_rag_quality_alert: resolve Issue fallito")
        cache.delete(_RAG_QUALITY_STATE_KEY)
        return result

    # Centrale di comando: apri/aggiorna la Issue del monitoring per la qualità RAG.
    try:
        from monitoring.models import Issue
        from monitoring.services import open_or_update_issue_from_health_check

        severity = (Issue.Severity.HIGH if (sgi_chunks == 0 or "error" in result)
                    else Issue.Severity.MEDIUM)
        open_or_update_issue_from_health_check(
            check_name="ai_rag_quality",
            title="AI · qualità RAG SGI degradata — " + problems[0],
            message=" ; ".join(problems),
            severity=severity, category=Issue.Category.DATA, module_name="ai_assistant",
            extra_json={"sgi_chunks": sgi_chunks, "recall_hits": recall_hits, "cases": cases},
            notify=False,  # il push email lo fa emit_monitoring_alert
        )
    except Exception:
        logger.exception("run_rag_quality_alert: open Issue fallito")

    try:
        from monitoring.health import emit_monitoring_alert

        env_label = getattr(settings, "MONITORING_ENVIRONMENT", "") or ""
        subject = "[RAG WARN] Qualità RAG SGI degradata" + (f" — {env_label}" if env_label else "")
        body = "\n".join(
            ["Problemi rilevati dalla valutazione RAG-SGI:", ""]
            + [f"- {p}" for p in problems]
            + ["", f"sgi_chunks={sgi_chunks}, recall={recall_hits}/{cases}.",
               "Alert generato da run_rag_quality_alert (rate-limited, solo al cambio stato)."]
        )
        result["emailed"] = emit_monitoring_alert(
            subject=subject, body=body, fingerprint=";".join(problems),
            state_key=_RAG_QUALITY_STATE_KEY,
        )
    except Exception:
        logger.exception("run_rag_quality_alert: invio alert fallito")
    return result


def run_pulisci_conversazioni() -> dict:
    """Cancella le conversazioni AI senza messaggi da più di AI_CHAT_HISTORY_RETENTION_DAYS.

    Fail-safe: non solleva mai. Gira anche con lo storico spento, così le conversazioni
    salvate prima dello spegnimento scadono comunque.
    """
    from ai_assistant.conversazioni import giorni_conservazione, pulisci_scadute

    try:
        giorni = giorni_conservazione()
        eliminate = pulisci_scadute(giorni=giorni)
        return {"ok": True, "eliminate": eliminate, "giorni": giorni}
    except Exception:
        logger.exception("run_pulisci_conversazioni: errore inatteso")
        return {"ok": False, "eliminate": 0, "message": "errore inatteso"}
