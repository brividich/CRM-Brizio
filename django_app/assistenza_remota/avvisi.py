"""Avvisi ai tecnici quando l'invito è pronto: campanella del portale e Teams. Mai mail, mai segreti."""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .models import RichiestaAssistenza
from .permessi import tecnici_legacy_ids

logger = logging.getLogger(__name__)

TIMEOUT_SECONDI = 10
# Minuti di attesa prima di ogni nuovo tentativo: poi basta, l'invito vale un'ora.
ATTESE = (1, 3, 10, 20)


def link_richiesta(richiesta) -> str:
    return f"{reverse('assistenza_remota:lista')}?richiesta={richiesta.pk}"


def avvisa_pronta(pk: int) -> None:
    from core.notifiche import invia_notifica

    richiesta = RichiestaAssistenza.objects.filter(pk=pk, stato=RichiestaAssistenza.Stato.PRONTA).first()
    if richiesta is None:
        return
    tecnici = tecnici_legacy_ids()
    if not tecnici:
        logger.warning("Assistenza remota n. %s: nessun tecnico ha il permesso, nessuno avvisato", pk)
    for legacy_id in tecnici:
        invia_notifica(
            legacy_id, "assistenza_remota", f"Richiesta di assistenza da {richiesta.chi}, PC {richiesta.nome_pc}.",
            link_richiesta(richiesta), ignora_preferenza=True,
        )
    if _webhook():
        from django_q.tasks import async_task

        async_task("assistenza_remota.avvisi.invia_teams", pk, q_options={"timeout": 60})


def _webhook() -> str:
    url = str(getattr(settings, "ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL", "") or "").strip()
    return url if urlsplit(url).scheme == "https" else ""


def scheda_teams(richiesta) -> dict:
    """Adaptive Card per il flusso «When a Teams webhook request is received» dell'app Workflows."""
    fatti = [
        {"title": "Richiedente", "value": richiesta.chi},
        {"title": "PC", "value": f"{richiesta.nome_pc} (dichiarato dal PC)"},
        {"title": "Ora", "value": timezone.localtime(richiesta.pronta_il).strftime("%d/%m/%Y %H:%M")},
    ]
    scheda = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": "1.4",
        "body": [
            {"type": "TextBlock", "size": "Medium", "weight": "Bolder", "text": "Richiesta di assistenza", "wrap": True},
            {"type": "FactSet", "facts": fatti},
        ],
    }
    base = str(getattr(settings, "SITE_URL", "") or "").rstrip("/")
    if base:
        scheda["actions"] = [
            {"type": "Action.OpenUrl", "title": "Apri nell'HUB", "url": base + link_richiesta(richiesta)}]
    return {"type": "message", "attachments": [
        {"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": scheda}]}


class _SenzaRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _spedisci(url: str, corpo: dict) -> int:
    richiesta = urllib.request.Request(
        url, data=json.dumps(corpo).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    apri = urllib.request.build_opener(_SenzaRedirect())
    with apri.open(richiesta, timeout=TIMEOUT_SECONDI) as risposta:  # noqa: S310 - solo https, da .env
        return risposta.status


def invia_teams(pk: int, tentativo: int = 0) -> str:
    """Task django-q. Non solleva mai: l'eccezione finirebbe nel database con l'URL del webhook, che è un segreto."""
    richiesta = RichiestaAssistenza.objects.filter(pk=pk).first()
    url = _webhook()
    if richiesta is None or not url:
        return "non serve"
    if richiesta.teams_inviata_il or richiesta.stato != RichiestaAssistenza.Stato.PRONTA:
        return "non serve più"
    try:
        _spedisci(url, scheda_teams(richiesta))
    except Exception as exc:
        # Solo il tipo di errore (e lo stato HTTP): il testo può contenere l'indirizzo.
        stato = exc.code if isinstance(exc, urllib.error.HTTPError) else ""
        logger.warning("Assistenza remota n. %s: Teams non raggiunto (%s %s), tentativo %s",
                       pk, type(exc).__name__, stato, tentativo + 1)
        if tentativo >= len(ATTESE):
            return "non inviata"
        from django_q.models import Schedule
        from django_q.tasks import schedule

        schedule("assistenza_remota.avvisi.invia_teams", pk, tentativo + 1, schedule_type=Schedule.ONCE,
                 next_run=timezone.now() + timedelta(minutes=ATTESE[tentativo]))
        return "da ritentare"
    RichiestaAssistenza.objects.filter(pk=pk).update(teams_inviata_il=timezone.now())
    return "inviata"
