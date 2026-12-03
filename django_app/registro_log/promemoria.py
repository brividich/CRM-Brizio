"""Promemoria di Conformità del Registro accessi: ciò che resta indietro diventa una cosa da fare.

Gli alert del registro nascono dagli eventi (qualcosa succede). I punti di «Il registro è a norma?» che invece restano
rossi in silenzio (seconda copia ferma, ricevuta non partita, nomine mancanti, verifica annuale) qui diventano:

- un **alert nel SOC** per punto, che si chiude da solo quando il punto torna verde;
- una **mail** ai canali scelti in Impostazioni › Avvisi e automatismi, una volta per episodio;
- una voce in **«Le mie attività»** di chi configura il SOC.

Un punto diventa promemoria quando è rosso da almeno ``SOGLIE[codice]`` giorni (0 = subito). Il calcolo gira al massimo
una volta l'ora dentro il ciclo del registro (:func:`registro_log.ciclo.esegui`); l'esito resta in ``SiteConfig`` così
«Le mie attività» lo legge senza ricalcolare.

In più: una voce per fonte la cui lettura di file, stampe o USB non porta righe da oltre ``file_ads.ORE_SILENZIO``
ore (pagina File degli amministratori › «La lettura di file, stampe e USB funziona?»).

Fuori di proposito: «Raccolta attiva» e «Archivio integro» hanno già i loro alert (interruttore «Raccolta interrotta o
archivio non integro»); «Sigilli con chiave» e «Verifica annuale» partono subito.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

CHIAVE_STATO = "registro_log.promemoria.stato"
CHIAVE_ORA = "registro_log.promemoria.ultimo_giro"
EVENT_KIND = "registro_promemoria"
MINUTI_TRA_I_GIRI = 60
GIORNI_REVISIONE = 30  # preavviso sulla revisione della nomina di un amministratore

# codice del controllo di stato.semaforo → giorni di rosso prima del promemoria
SOGLIE = {
    "fonti": 1,
    "chiave": 0,
    "copia": 1,
    "ricevuta": 0,
    "ads": 3,
    "verifica": 0,
}
# Gravità dell'alert per punto: nessuno è un attacco, sono adempimenti.
GRAVITA = {"chiave": "high", "copia": "medium", "fonti": "medium", "ricevuta": "medium", "ads": "medium",
           "verifica": "medium", "ads_revisione": "low", "riservati": "medium"}


def _oggi() -> date:
    return timezone.localdate()


def leggi_stato() -> dict:
    """L'ultimo esito salvato: ``{"aggiornato": iso, "rossi_dal": {codice: iso}, "voci": [...]}``."""
    from core.models import SiteConfig

    try:
        dati = json.loads(SiteConfig.get(CHIAVE_STATO, "") or "{}")
    except (TypeError, ValueError):
        dati = {}
    dati.setdefault("rossi_dal", {})
    dati.setdefault("voci", [])
    return dati


def _salva_stato(dati: dict) -> None:
    from core.models import SiteConfig

    SiteConfig.set(CHIAVE_STATO, json.dumps(dati, ensure_ascii=False),
                   "Promemoria di Conformità del Registro accessi (calcolati dal ciclo del registro)")


def calcola(oggi: date | None = None, semaforo: dict | None = None, rossi_dal: dict | None = None) -> dict:
    """Le voci da ricordare adesso, a partire dal semaforo di Conformità e da quando ogni punto è rosso.

    Ritorna ``{"rossi_dal": {...}, "voci": [{"codice", "titolo", "nota", "url", "dal", "scadenza", "gravita"}]}``.
    """
    from . import stato
    from .models import AmministratoreSistema

    oggi = oggi or _oggi()
    semaforo = semaforo if semaforo is not None else stato.semaforo()
    precedenti = dict(rossi_dal or {})
    rossi, voci = {}, []
    for c in semaforo["controlli"]:
        codice = c["codice"]
        if codice not in SOGLIE or c["ok"] is not False:
            continue
        dal = date.fromisoformat(precedenti.get(codice) or oggi.isoformat())
        rossi[codice] = dal.isoformat()
        scadenza = dal + timedelta(days=SOGLIE[codice])
        if oggi >= scadenza:
            voci.append({"codice": codice, "titolo": c["titolo"], "nota": c["nota"], "url": c["prova"],
                         "dal": dal.isoformat(), "scadenza": scadenza.isoformat(), "gravita": GRAVITA[codice]})
    # Lettura di file, stampe e USB ferma (soglia di silenzio in file_ads.ORE_SILENZIO): una voce per fonte.
    try:
        from . import file_ads

        ferme = file_ads.da_sistemare()
    except Exception:  # noqa: BLE001 - un promemoria in meno, mai il giro intero
        logger.exception("Promemoria: salute della lettura di file, stampe e USB non calcolata")
        ferme = []
    for r in ferme:
        codice = f"riservati_{r['fonte'].pk}"
        dal = date.fromisoformat(precedenti.get(codice) or oggi.isoformat())
        rossi[codice] = dal.isoformat()
        voci.append({"codice": codice, "titolo": f"Lettura di {', '.join(r['accesi']).lower()} ferma: {r['nome']}",
                     "nota": r["frase"], "url": stato._url("registro_log_file_ads", "salute"),
                     "dal": dal.isoformat(), "scadenza": dal.isoformat(), "gravita": GRAVITA["riservati"]})
    limite = oggi + timedelta(days=GIORNI_REVISIONE)
    for a in AmministratoreSistema.objects.filter(prossima_revisione__isnull=False, prossima_revisione__gte=oggi,
                                                  prossima_revisione__lte=limite).order_by("prossima_revisione"):
        if not a.attivo:
            continue
        voci.append({"codice": f"ads_revisione_{a.pk}", "titolo": "Revisione della nomina in scadenza",
                     "nota": f"{a.nome}: revisione entro il {a.prossima_revisione:%d/%m/%Y}.",
                     "url": stato._url("registro_log_ads") + f"?modifica={a.pk}#scheda",
                     "dal": oggi.isoformat(), "scadenza": a.prossima_revisione.isoformat(), "gravita": GRAVITA["ads_revisione"]})
    return {"rossi_dal": rossi, "voci": voci}


# ── SOC: alert che si aprono e si chiudono da soli ───────────────────────────


def _dedup(source, voce: dict) -> str:
    from security.services.dedup import make_hash

    from .ciclo import EVENT_TYPE

    # Un episodio = punto + giorno in cui è diventato rosso: se torna verde e poi rosso, è un alert nuovo.
    return make_hash(source.pk, EVENT_TYPE, "promemoria", voce["codice"], voce["dal"])


def _testo_mail(voce: dict) -> tuple[str, str]:
    from security.services.notifications import _link

    oggetto = f"[Registro accessi] Da sistemare: {voce['titolo']}"
    corpo = "\n".join([
        f"Punto     : {voce['titolo']}",
        f"Stato     : {voce['nota']}",
        f"Rosso dal : {date.fromisoformat(voce['dal']):%d/%m/%Y}",
        "",
        "Il controllo «Il registro è a norma?» del Registro accessi lo segna da sistemare.",
        "L'alert del SOC si chiude da solo quando il punto torna a posto.",
        _link(voce["url"]),
    ])
    return oggetto, corpo


def segnala(voci: list[dict]) -> dict:
    """Apre gli alert mancanti, manda la mail una volta per episodio, chiude gli alert dei punti tornati verdi."""
    from security.models import SecurityAlert, SecurityEventRecord, SecurityNotificationChannel
    from security.services import soc_settings
    from security.services.auto_resolution import resolve_alert
    from security.services.notifications import deliver_once
    from security.services.rule_engine import ACTIVE_ALERT_STATUSES, _active_alert

    from .ciclo import EVENT_TYPE, _soc_source

    source = _soc_source()
    ids_canali = soc_settings.value("registro.promemoria.canali") or []
    canali = list(SecurityNotificationChannel.objects.filter(pk__in=ids_canali, enabled=True)) if ids_canali else []
    attivi, aperti, mail = set(), 0, 0
    ora = timezone.now()
    for voce in voci:
        dedup = _dedup(source, voce)
        attivi.add(dedup)
        if not _active_alert(source, dedup) and not SecurityEventRecord.objects.filter(
                source=source, event_type=EVENT_TYPE, dedup_hash=dedup, decision_trace={}).exists():
            SecurityEventRecord.objects.create(
                source=source, event_type=EVENT_TYPE, severity=voce["gravita"], occurred_at=ora, fingerprint=dedup,
                dedup_hash=dedup, payload={"motivo": "promemoria", "controllo": voce["codice"],
                                           "titolo": f"Registro accessi da sistemare: {voce['titolo']} ({voce['nota']})"[:300],
                                           "url": voce["url"]},
            )
            aperti += 1
        oggetto, corpo = _testo_mail(voce)
        for canale in canali:
            log = deliver_once(canale, event_kind=EVENT_KIND, severity=voce["gravita"], dedup_hash=dedup,
                               subject=oggetto, body=corpo)
            mail += bool(log and log.outcome == "sent")
    if aperti:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    chiusi = 0
    for alert in SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES,
                                              event__event_type=EVENT_TYPE).select_related("event"):
        # Solo i promemoria (nel payload, letto qui: niente filtri JSON in SQL Server).
        if (alert.event.payload or {}).get("motivo") == "promemoria" and alert.dedup_hash not in attivi:
            resolve_alert(alert, "Punto di Conformità del Registro accessi tornato a posto", rule_code="registro_promemoria")
            chiusi += 1
    return {"aperti": aperti, "mail": mail, "chiusi": chiusi}


def esegui(forza: bool = False) -> dict | None:
    """Al massimo una volta l'ora: ricalcola, salva l'esito per «Le mie attività», apre e chiude gli alert."""
    from core.models import SiteConfig
    from security.services import soc_settings

    ora = timezone.now()
    ultimo = SiteConfig.get(CHIAVE_ORA, "")
    if not forza and ultimo:
        try:
            if ora - datetime.fromisoformat(ultimo) < timedelta(minutes=MINUTI_TRA_I_GIRI):
                return None
        except ValueError:
            pass
    SiteConfig.set(CHIAVE_ORA, ora.isoformat(), "Ultimo calcolo dei promemoria del Registro accessi")
    precedente = leggi_stato()
    esito = calcola(rossi_dal=precedente.get("rossi_dal"))
    attivo = bool(soc_settings.value("registro.promemoria.attivo"))
    _salva_stato({"aggiornato": ora.isoformat(), "attivo": attivo, **esito})
    if not attivo:
        return {"attivo": False, "voci": len(esito["voci"])}
    return {"attivo": True, "voci": len(esito["voci"]), **segnala(esito["voci"])}


def voci_mie_attivita(user) -> list[dict] | None:
    """Le voci per «Le mie attività»: solo a chi configura il SOC (``None`` = sezione nascosta)."""
    from .permessi import puo_configurare

    if not (user and getattr(user, "is_authenticated", False) and puo_configurare(user)):
        return None
    dati = leggi_stato()
    if not dati.get("attivo", True):
        return None
    out = []
    for v in dati["voci"]:
        out.append({"code": "REG", "title": v["titolo"], "meta": v["nota"],
                    "status": "Da sistemare", "due": date.fromisoformat(v["scadenza"]), "url": v["url"]})
    return out
