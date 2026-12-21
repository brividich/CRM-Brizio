"""«Da fare a mano» nella Situazione del SOC: le cose che il portale non può sistemare da solo.

Chiave NVD mancante, letture che non riescono (con il «cosa fare» quando la causa è nota), letture che leggono molto
meno del solito, account usati dal portale con la password in scadenza, job di backup fermi, server senza backup.
Ogni voce porta dove si sistema e sparisce da sola quando il problema non c'è più: niente da spuntare.
Calcolo in cache 5 minuti (la Situazione si ricarica ogni 2).
"""
from __future__ import annotations

import logging

from django.core.cache import cache
from django.urls import reverse

logger = logging.getLogger(__name__)

CHIAVE_CACHE = "soc.azioni_sospese"
DURATA_CACHE = 300


def _voce(livello, titolo, cosa, url, etichetta="Vai") -> dict:
    return {"livello": livello, "titolo": titolo, "cosa": cosa, "url": url, "etichetta": etichetta}


def _nvd() -> list[dict]:
    from security.models import SecurityCveRecord
    from security.services.cve_feeds import nvd_api_key
    from security.services.letture import attiva, PER_CODICE

    if nvd_api_key() or ("cve" in PER_CODICE and not attiva(PER_CODICE["cve"])):
        return []
    mancano = SecurityCveRecord.objects.filter(nvd_fetched_at__isnull=True).count()
    if not mancano:
        return []
    return [_voce("warning", f"Chiave NVD mancante: {mancano} CVE senza dati", "Senza chiave il portale scarica circa 15 CVE "
                  "l'ora. Chiedi la chiave gratuita su nvd.nist.gov (Request an API Key) e incollala qui.",
                  reverse("security:software_mapping") + "#nvd", "Inserisci la chiave")]


def _letture() -> list[dict]:
    from security.models import SecurityLetturaLog
    from security.services import letture as L
    from security.services.letture_salute import consiglio, poco

    url = reverse("security:salute_dati")
    out = []
    for lettura in L.LETTURE:
        if not L.attiva(lettura) or L.manca(lettura):
            continue
        ultimo = (SecurityLetturaLog.objects.filter(codice=lettura.codice, finita_il__isnull=False)
                  .exclude(stato=SecurityLetturaLog.SPENTA).order_by("-finita_il", "-pk").first())
        if ultimo and ultimo.stato == SecurityLetturaLog.ERRORE:
            cosa = consiglio(lettura.codice, ultimo.messaggio, ultimo.riepilogo) or (ultimo.messaggio or "")[:200]
            out.append(_voce("high", f"Lettura «{lettura.nome}» non riuscita", cosa, f"{url}#lettura-{lettura.codice}"))
            continue
        bassi = poco(lettura.codice)
        if bassi:
            testo = "; ".join(f"{b['valore']} {b['etichetta']} invece dei soliti {b['solito']}" for b in bassi)
            out.append(_voce("warning", f"Lettura «{lettura.nome}» con molti meno dati del solito",
                             f"{testo}: controlla credenziali, filtri o server della fonte.", f"{url}#lettura-{lettura.codice}"))
    return out


def _account() -> list[dict]:
    from security.services.letture_salute import account_portale

    url = reverse("security:salute_dati") + "#account-portale"
    return [_voce("high" if a["stato"] != "in_scadenza" else "warning", f"Account {a['sam']}: {a['testo']}",
                  f"Serve per la {a['uso']}: cambia la password in AD (o togli la scadenza) e aggiornala nel portale.", url)
            for a in account_portale() if a["stato"] in ("in_scadenza", "scaduta", "disattivato")]


def _backup() -> list[dict]:
    from security.services.backup_server import copertura
    from security.services.proactive_alerts import job_fermi

    out = []
    for j in job_fermi():
        out.append(_voce("high", f"Job di backup «{j['name']}» fermo da {j['giorni_fermo']} giorni",
                         f"Di solito gira ogni {j['ritmo']}: controlla nella console di backup che il job sia attivo e il servizio avviato.",
                         reverse("security:backup") + "#job"))
    righe = [r for r in copertura()["righe"] if r["stato"] in ("senza", "fallito", "vecchio")]
    senza = [r["server"] for r in righe if r["stato"] == "senza"]
    if senza:
        out.append(_voce("high", f"{len(senza)} server senza backup", ", ".join(senza)[:200] + ": mettili in un job di "
                         "backup, abbinali al nome che hanno nel backup o segna perché non serve.", reverse("security:backup_server")))
    fermi = [r["server"] for r in righe if r["stato"] != "senza"]
    if fermi:
        out.append(_voce("high", f"{len(fermi)} server con il backup fallito o fermo", ", ".join(fermi)[:200] + ": controlla "
                         "nella console di backup che i job siano attivi e il servizio avviato.", reverse("security:backup_server")))
    return out


def elenco(aggiorna: bool = False) -> list[dict]:
    """Le voci, prima le più gravi. Una parte che non riesce non ferma le altre."""
    if not aggiorna:
        pronto = cache.get(CHIAVE_CACHE)
        if pronto is not None:
            return pronto
    voci: list[dict] = []
    for parte in (_letture, _account, _backup, _nvd):
        try:
            voci.extend(parte())
        except Exception:  # noqa: BLE001
            logger.exception("Azioni in sospeso: %s non calcolata", parte.__name__)
    voci.sort(key=lambda v: 0 if v["livello"] == "high" else 1)
    cache.set(CHIAVE_CACHE, voci, DURATA_CACHE)
    return voci
