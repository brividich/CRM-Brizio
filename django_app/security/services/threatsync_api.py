"""Incidenti ThreatSync (XDR di WatchGuard Cloud) letti dall'API «ThreatSync Management» 1.2.0: sola lettura.

Stesse credenziali dell'API Endpoint Security (``watchguard_api``: token OAuth + API Key), base
``/rest/threatsync/management/v1/{accountId}``. Nessuna scrittura: niente cambio di stato (PATCH) né azioni
(POST); lo stato si cambia dalla console di WatchGuard Cloud e il SOC lo rilegge.

* ``GET /incidents`` con ``sortBy=timestamp``, ``sortOrder=asc``, ``limit`` ≤ 500 (``LIMITE``), ``duration``
  (``threatsync.giorni`` giorni) e ``includeActions=true``; pagine successive con ``startAfter`` = valore di
  ``timestamp`` dell'ultimo incidente letto (la specifica vuole il valore del campo di ``sortBy``).
* Gli incidenti ancora aperti nel SOC e fuori dalla finestra si rileggono uno per uno (``/incidents/{id}``).
* Con ``threatsync.ai_sintesi`` anche ``/incidents/{id}/ai-summary`` (la specifica dice «available to Write API
  users»: con un Access ID di sola lettura risponde 403 e il giro lo scrive senza fermarsi).
* Ogni incidente nuovo o cambiato (stato, gravità, ultimo aggiornamento) → evento ``threatsync_incidente`` con
  dedup sull'id → ``rule_engine._evaluate_threatsync_incidente``: un alert per incidente, aggiornato, chiuso
  quando l'incidente è ``closed`` su WatchGuard.

Incertezze (nessuna credenziale ThreatSync in sviluppo, campi non verificati su dati reali): la risposta
dell'elenco è ``{items, count}`` ma si accetta anche una lista; ``entities`` è un oggetto con chiave l'id
dell'entità e dentro ``type``, ``threatDetails``… Il nome del PC è in ``threatDetails.device`` e l'IP in
``threatDetails.address`` (visto in prod il 21/12/2026); a volte il nome manca e si ricava dall'id dell'entità, che è
l'id del dispositivo in Endpoint Security senza trattini. Per le entità ``firebox`` ``device`` è il nome del nodo. Le azioni con ``includeActions``
non hanno uno schema chiaro (``incidentWithActions``): si tengono le liste ``actions`` se presenti, e
``actionPerformed`` delle entità.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from django.utils import timezone

from security.models import SecurityEventRecord, Severity, ThreatSyncIncidente, WatchGuardDispositivo
from security.services import soc_settings
from security.services import watchguard_api as wg

logger = logging.getLogger(__name__)

EVENTO = "threatsync_incidente"
CODICE_LETTURA = "threatsync"
SOURCE_NAME = "WatchGuard ThreatSync (API)"
LIMITE = 500
MAX_PAGINE = 20
RILETTURE_MAX = 30   # incidenti aperti fuori finestra riletti uno per uno a ogni giro
SINTESI_MAX = 10     # sintesi AI chieste per giro
COPRE_ORE = 2
CONSOLE_URL = "https://cloud.watchguard.com/"
GRAVITA = {"low": Severity.LOW, "medium": Severity.MEDIUM, "high": Severity.HIGH, "critical": Severity.CRITICAL}
STATI = {"new": "Nuovo", "read": "Letto", "closed": "Chiuso"}
ENTITA_NOME = ("device", "hostName", "hostname", "host_name", "deviceName", "device_name", "computerName", "name", "displayName")
ENTITA_IP = ("ip", "ipAddress", "ip_address", "address", "localIp")


def attivo() -> bool:
    return bool(soc_settings.value("threatsync.api.attivo"))


def api_copre(now=None) -> bool:
    """La lettura ThreatSync è accesa e un giro è riuscito nelle ultime ``COPRE_ORE`` ore: la mail non fa doppioni."""
    if not attivo():
        return False
    from security.models import SecurityLetturaLog

    now = now or timezone.now()
    return SecurityLetturaLog.objects.filter(
        codice=CODICE_LETTURA, stato__in=(SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE),
        avviata_il__gte=now - timedelta(hours=COPRE_ORE)).exists()


def source():
    from security.models import SecuritySource, SourceType

    src, _ = SecuritySource.objects.get_or_create(name=SOURCE_NAME, defaults={"source_type": SourceType.API, "vendor": "watchguard"})
    return src


def _get(percorso, params=None, client=None):
    return wg.get(percorso, params, client=client, base=wg.BASE_THREATSYNC)


def _elementi(dati) -> list[dict]:
    righe = dati.get("items") if isinstance(dati, dict) else dati
    return [r for r in righe or [] if isinstance(r, dict)]


def leggi_incidenti(giorni: int, client=None) -> list[dict]:
    """Tutti gli incidenti degli ultimi ``giorni`` giorni, a pagine con ``startAfter``."""
    params = {"limit": LIMITE, "sortBy": "timestamp", "sortOrder": "asc", "duration": f"{giorni}D",
              "includeActions": "true"}
    out: dict = {}
    dopo = None
    for _ in range(MAX_PAGINE):
        righe = _elementi(_get("/incidents", {**params, **({"startAfter": dopo} if dopo else {})}, client))
        for r in righe:
            if r.get("id"):
                out[str(r["id"])] = r
        ultimo = str(righe[-1].get("timestamp") or "") if righe else ""
        if len(righe) < LIMITE or not ultimo or ultimo == dopo:
            return list(out.values())
        dopo = ultimo
    raise wg.WatchGuardError(f"Lettura troncata degli incidenti ThreatSync: oltre {MAX_PAGINE} pagine da {LIMITE}; "
                             "nessun incidente segnato come chiuso.")


def _entita(inc: dict) -> list[dict]:
    ent = inc.get("entities")
    if isinstance(ent, dict):
        return [{"id": k, **v} for k, v in ent.items() if isinstance(v, dict)]
    if isinstance(ent, list):
        return [e for e in ent if isinstance(e, dict)]
    return []


def _primo_valore(entita: list[dict], chiavi) -> str:
    """Primo valore fra le chiavi, cercate in ``threatDetails`` e poi sull'entità."""
    for e in entita:
        dettagli = e.get("threatDetails") if isinstance(e.get("threatDetails"), dict) else {}
        for fonte in (dettagli, e):
            for k in chiavi:
                v = fonte.get(k)
                if isinstance(v, str) and v.strip():
                    return v.strip()
    return ""


def _nome_da_id(entita: list[dict]) -> str:
    """Nome del PC dall'id dell'entità (id del dispositivo in Endpoint Security, qui senza trattini)."""
    for e in entita:
        try:
            device_id = str(uuid.UUID(str(e.get("id") or "")))
        except ValueError:
            continue
        nome = (WatchGuardDispositivo.objects.filter(device_id__iexact=device_id).order_by("-presente")
                .values_list("host_display", flat=True).first())
        if nome:
            return nome
    return ""


def _dove(entita: list[dict]) -> tuple[str, str, str]:
    """(nome mostrato, host del PC, IP): prima i PC; se c'è solo il Firebox, «Firebox <nodo>» senza host."""
    pc = [e for e in entita if e.get("type") != "firebox"]
    nome = _primo_valore(pc, ENTITA_NOME) or _nome_da_id(pc)
    if nome or pc:
        return nome, wg._host(nome) if nome else "", _primo_valore(pc, ENTITA_IP)
    nodo = _primo_valore(entita, ENTITA_NOME)
    return (f"Firebox {nodo}" if nodo else ""), "", ""


def normalizza(inc: dict) -> dict:
    """Campi salvati di un incidente. ``updatedBy`` diventa solo «sistema» o «operatore» (niente nomi di persona)."""
    entita = _entita(inc)
    host_display, host, ip = _dove(entita)
    aggiornato_da = str(inc.get("updatedBy") or "").strip()
    azioni = [a for a in (inc.get("actions") or []) if isinstance(a, dict)] if isinstance(inc.get("actions"), list) else []
    eseguite = [{"entita": e.get("id"), **e["actionPerformed"]} for e in entita if isinstance(e.get("actionPerformed"), dict)]
    return {
        "categoria": str(inc.get("category") or "")[:120], "tipo": str(inc.get("type") or "")[:200],
        "creato_il": wg._quando(inc.get("timestamp")), "punteggio": wg._intero(inc.get("threatScore")),
        "gravita": str(inc.get("severity") or "").strip().lower()[:20], "descrizione": str(inc.get("description") or "")[:4000],
        "rimediato": inc.get("remediated") if isinstance(inc.get("remediated"), bool) else None,
        "stato": str(inc.get("status") or "").strip().lower()[:20], "aggiornato_il": wg._quando(inc.get("lastUpdateTime")),
        "aggiornato_da": ("" if not aggiornato_da else "sistema" if aggiornato_da.lower() == "system" else "operatore"),
        "host_display": host_display[:255], "host": host,
        "ip": ip[:64],
        "entita": [{k: e.get(k) for k in ("id", "type", "threatDetails", "recommendedActions", "actionPerformed") if e.get(k)}
                   for e in entita][:20],
        "azioni": [{k: a.get(k) for k in ("id", "command", "type", "responder", "creationTime", "lastUpdateTime", "status",
                                          "entityType", "irreversible") if a.get(k) not in (None, "")} for a in azioni][:50]
                  + eseguite[:20],
    }


def _cambiato(prima: ThreatSyncIncidente | None, campi: dict) -> bool:
    if prima is None:
        return True
    return ((prima.stato, prima.gravita, prima.aggiornato_il, prima.host_display)
            != (campi["stato"], campi["gravita"], campi["aggiornato_il"], campi["host_display"]))


def salva(righe: list[dict], now=None) -> dict:
    """Incidenti → ``ThreatSyncIncidente`` + un evento per incidente nuovo o cambiato."""
    from security.services.dedup import make_hash

    now = now or timezone.now()
    src = source()
    asset_di = wg._Asset()
    nuovi = cambiati = 0
    for inc in righe:
        incident_id = str(inc.get("id") or "")[:120]
        if not incident_id:
            continue
        campi = normalizza(inc)
        prima = ThreatSyncIncidente.objects.filter(incident_id=incident_id).first()
        cambio = _cambiato(prima, campi)
        obj, creato = ThreatSyncIncidente.objects.update_or_create(incident_id=incident_id, defaults={
            **campi, "hub_asset": asset_di(campi["host"]) if campi["host"] else None, "letto_il": now})
        nuovi += creato
        if not cambio:
            continue
        cambiati += 0 if creato else 1
        dedup = make_hash(src.pk, EVENTO, incident_id)
        SecurityEventRecord.objects.create(
            source=src, event_type=EVENTO, severity=GRAVITA.get(obj.gravita, Severity.MEDIUM),
            occurred_at=obj.aggiornato_il or obj.creato_il or now, fingerprint=dedup, dedup_hash=dedup,
            payload={"incident_id": incident_id, "incidente_pk": obj.pk, "categoria": obj.categoria, "tipo": obj.tipo,
                     "gravita_threatsync": obj.gravita, "stato_threatsync": obj.stato, "punteggio": obj.punteggio,
                     "computer": obj.host_display, "ip": obj.ip, "rimediato": obj.rimediato,
                     "descrizione": obj.descrizione[:300], "alert_candidate": True})
    return {"letti": len(righe), "nuovi": nuovi, "cambiati": cambiati}


def rileggi_aperti(visti: set, client=None) -> dict:
    """Incidenti aperti nel SOC che non sono nella finestra letta: dettaglio uno per uno (al più ``RILETTURE_MAX``)."""
    aperti = list(ThreatSyncIncidente.objects.exclude(stato="closed").exclude(incident_id__in=list(visti)[:2000])
                  .order_by("letto_il").values_list("incident_id", flat=True)[:RILETTURE_MAX])
    righe, errori = [], []
    for incident_id in aperti:
        try:
            dati = _get(f"/incidents/{incident_id}", {"includeActions": "true"}, client)
        except wg.WatchGuardError as exc:
            if exc.status == 429:
                raise
            errori.append(f"{incident_id}: {str(exc)[:120]}")
            continue
        if isinstance(dati, dict) and dati.get("id"):
            righe.append(dati)
    out = salva(righe) if righe else {"letti": 0}
    return {**out, "errori": errori[:5]} if errori else out


def sintesi_ai(client=None) -> dict:
    """Sintesi AI di ThreatSync per gli incidenti aperti senza sintesi pronta (al più ``SINTESI_MAX``)."""
    if not soc_settings.value("threatsync.ai_sintesi"):
        return {"attivo": False}
    lette = 0
    for inc in ThreatSyncIncidente.objects.exclude(stato="closed").filter(ai_letta_il__isnull=True)[:SINTESI_MAX]:
        try:
            dati = _get(f"/incidents/{inc.incident_id}/ai-summary", None, client)
        except wg.WatchGuardError as exc:
            if exc.status == 403:
                return {"letti": lette, "errore": "La sintesi AI di ThreatSync risponde 403: serve un Access ID di lettura-scrittura."}
            if exc.status == 429:
                raise
            continue
        if not isinstance(dati, dict):
            continue
        stato = str(dati.get("state") or "")
        out = dati.get("output") if isinstance(dati.get("output"), dict) else {}
        inc.ai_sintesi = {"stato": stato, "motivo": str(dati.get("reason") or "")[:300],
                          "titolo": str(out.get("name") or "")[:255], "descrizione": str(out.get("description") or "")[:4000],
                          "azioni": str(out.get("actionsSummary") or "")[:2000],
                          "consigli": [{"azione": str((a.get("commandPayload") or {}).get("command") or ""),
                                        "perche": str(a.get("rationale") or "")[:500], "priorita": a.get("priority")}
                                       for a in (out.get("recommendedActions") or []) if isinstance(a, dict)][:10],
                          "generata_il": str(dati.get("generatedAt") or "")}
        # «pending»: si richiede al giro dopo; gli altri stati sono definitivi per questo incidente.
        if stato != "pending" and stato != "pending_facts":
            inc.ai_letta_il = timezone.now()
        inc.save(update_fields=["ai_sintesi", "ai_letta_il"])
        lette += 1
    return {"letti": lette}


def run(now=None, forza: bool = False) -> dict:
    """Giro pianificato (ogni 15 minuti). Mai un'eccezione verso la coda."""
    if not attivo() and not forza:  # forza: manage.py soc_api_sync --solo …, anche a interruttore spento
        return {"attivo": False}
    if not wg.configurato():
        return {"ok": False, "motivo": "credenziali API WatchGuard non configurate"}
    now = now or timezone.now()
    giorni = int(soc_settings.value("threatsync.giorni") or 30)
    try:
        client = wg.Client()
    except wg.WatchGuardError as exc:
        return {"ok": False, "motivo": str(exc)[:300]}
    out: dict = {"ok": True}
    try:
        righe = leggi_incidenti(giorni, client)
        out["incidenti"] = salva(righe, now)
        try:
            out["riletti"] = rileggi_aperti({str(r.get("id")) for r in righe}, client)
        except wg.WatchGuardError as exc:
            out["riletti"] = {"errore": str(exc)[:300]}
        try:
            out["sintesi_ai"] = sintesi_ai(client)
        except wg.WatchGuardError as exc:
            out["sintesi_ai"] = {"errore": str(exc)[:300]}
    except wg.WatchGuardError as exc:
        logger.warning("ThreatSync: %s", exc)
        return {"ok": False, "motivo": str(exc)[:300]}
    finally:
        client.close()
    if (out["incidenti"].get("nuovi") or out["incidenti"].get("cambiati")
            or (out.get("riletti") or {}).get("cambiati")):
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    from security.services import wg_minacce

    out["riordino"] = wg_minacce.riordina()
    return out


def prova() -> dict:
    """Prova di connessione: un incidente al massimo, niente salvato."""
    dati = _get("/incidents", {"limit": 1, "duration": "30D"})
    return {"incidenti": len(_elementi(dati)), "totale": dati.get("count") if isinstance(dati, dict) else None}
