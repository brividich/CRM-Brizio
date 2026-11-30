"""Domande della verifica proposte dall'assistente AI, dal testo della revisione in vigore.

Sono solo una proposta: compaiono nel modulo delle domande, chi gestisce le controlla, le corregge e
le salva. Il contesto è il testo già estratto dal PDF (prima i paragrafi cambiati rispetto alla
revisione precedente, che sono quelli da verificare); niente file aperti, niente dati di persone.
"""
from __future__ import annotations

import json
import logging
import re

from django.conf import settings

logger = logging.getLogger(__name__)
MAX_CONTESTO = 9000
N_DOMANDE = 3


class ProposteNonDisponibili(Exception):
    """L'assistente non risponde, il testo manca o la risposta non è utilizzabile: il messaggio va all'utente."""


def contesto(revision) -> str:
    from . import esperienza as esp

    try:
        testo = (revision.testo_estratto.testo or "").strip() if revision.testo_estratto else ""
    except Exception:
        testo = ""
    if not testo:
        raise ProposteNonDisponibili("Il testo di questa revisione non è leggibile dal portale: scrivi le domande a mano.")
    doc = revision.document
    parti = [f"DOCUMENTO: {doc.code} Rev.{revision.revision_code} — {doc.title}"]
    try:
        prec = esp.revisione_precedente(doc, revision)
        cambi = esp.differenze(prec.testo_estratto.testo, testo) if prec is not None else []
    except Exception:
        cambi = []
    cambiati = [c for c in cambi if c.tipo != "tolto"]
    if cambiati:
        parti.append("PARAGRAFI CAMBIATI RISPETTO ALLA REVISIONE PRECEDENTE (le domande devono riguardare soprattutto questi):")
        per_num = {p.numero or p.titolo: p.testo for p in esp.paragrafi(testo)}
        for c in cambiati:
            parti.append(per_num.get(c.numero or c.titolo, f"§{c.numero} {c.titolo}")[:1500])
    parti.append("TESTO COMPLETO:")
    parti.append(testo)
    return "\n\n".join(parti)[:MAX_CONTESTO]


def proponi(revision, n: int = N_DOMANDE) -> list[dict]:
    """[{text, options[4], correct_index}] proposte dall'AI; solleva ProposteNonDisponibili con un motivo leggibile."""
    from ai_assistant.services import OllamaChatError, chat_with_ollama

    ctx = contesto(revision)
    istruzione = (
        f"Scrivi {n} domande a risposta multipla per verificare che chi ha letto il documento ne abbia capito "
        "le regole operative (chi fa cosa, entro quando, dove, cosa è cambiato). Ogni domanda ha 3 o 4 risposte, "
        "una sola giusta, le sbagliate plausibili. Usa SOLO il testo del documento. Italiano semplice, frasi brevi. "
        'Rispondi SOLO con JSON: [{"domanda": "...", "risposte": ["...", "..."], "giusta": 0}] dove «giusta» è '
        "l'indice (da 0) della risposta corretta."
    )
    try:
        risultato = chat_with_ollama(
            istruzione,
            runtime_context=ctx,
            runtime_sources=("tool:procedure_refresh:quiz",),
            user_preferences={"style": "sintetico", "show_limits": False},
            timeout=int(getattr(settings, "OLLAMA_REPORT_TIMEOUT_SECONDS", 120) or 120),
        )
    except OllamaChatError as exc:
        raise ProposteNonDisponibili(f"L'assistente AI non è raggiungibile: {exc}") from exc
    domande = leggi_risposta(getattr(risultato, "content", "") or "")
    if not domande:
        logger.info("quiz_ai: risposta non utilizzabile per rev %s", revision.pk)
        raise ProposteNonDisponibili("L'assistente non ha proposto domande utilizzabili: riprova o scrivile a mano.")
    return domande[:n]


def leggi_risposta(testo: str) -> list[dict]:
    """Il JSON delle domande dentro la risposta del modello, validato; [] se non si legge."""
    m = re.search(r"\[.*\]", testo or "", re.S)
    if not m:
        return []
    try:
        grezzo = json.loads(m.group(0))
    except ValueError:
        return []
    out = []
    for d in grezzo if isinstance(grezzo, list) else []:
        if not isinstance(d, dict):
            continue
        domanda = str(d.get("domanda") or d.get("text") or "").strip()
        risposte = [str(r).strip() for r in (d.get("risposte") or d.get("options") or []) if str(r).strip()][:4]
        try:
            giusta = int(d.get("giusta", d.get("correct_index", -1)))
        except (TypeError, ValueError):
            giusta = -1
        if domanda and len(risposte) >= 2 and 0 <= giusta < len(risposte):
            out.append({"text": domanda[:400], "options": [r[:200] for r in risposte], "correct_index": giusta})
    return out
