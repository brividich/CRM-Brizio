"""«Non avvisarmi più per questi?»: la soppressione chiesta quando si chiude un alert (scelta del 21/12/2026).

La soppressione appresa (``learned_suppression``) aspetta tre disattivazioni identiche: in produzione era scattata una
volta sola. Qui la decide la persona mentre chiude, sapendo quanto pesa:

- **ambiti** (``ambiti``): solo questo caso, lo stesso problema su quel PC o quell'account, lo stesso problema ovunque;
- **stima**: per ogni ambito quanti alert avrebbe evitato negli ultimi ``GIORNI_STIMA`` giorni;
- **durata**: sempre a termine, poi si torna ad avvisare (il promemoria di scadenza è quello delle soppressioni);
- **limiti** (``learned_suppression.guardrail_reason``): mai alert critici, minacce, CVE già sfruttate e categorie del
  Registro accessi non silenziabili, né quando nasce la regola né quando arriva l'evento. Un evento più grave di quello
  chiuso avvisa lo stesso.

``proposte``: gli alert che le persone chiudono sempre come «non è un problema» diventano regole già pronte da
confermare. Se più di uno su dieci è stato chiuso come problema vero («Corretto»), non si propone niente.
"""
from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone

from security.models import SEVERITY_RANK, SecurityAlert, SecurityAlertActionLog, SecurityAlertSuppressionRule, Severity
from security.services import learned_suppression as appresa
from security.services.dedup import make_hash

SCOPE = SecurityAlertSuppressionRule.CLOSING_SCOPE
SCARTATA = "proposta_scartata"
GIORNI_STIMA = 30
DURATE = ((30, "30 giorni"), (90, "3 mesi"), (180, "6 mesi"), (365, "1 anno"))
DURATA_PREDEFINITA = 90
GIORNI_PROPOSTE = 60
GIORNI_SCARTO = 180
MIN_VOLTE = 3
MIN_ALERT_DUE_VOLTE = 8  # con tanti alert bastano due decisioni
MASSIMO_GRUPPO = 20  # regole create con una sola azione massiva
CACHE_PROPOSTE = "soc.silenzia.proposte"
ESITI_NON_PROBLEMA = ("not_relevant", "accepted_risk", "false_positive")
# Tipi con una chiusura propria: l'alert del programma non torna per le stesse CVE sugli stessi PC.
TIPI_ESCLUSI = ("cve_programma", "cve_impact_confirmed", "cve_sla_scaduta", "vulnerability_finding")
_NOMI = {"pc": "PC", "host": "PC", "computer": "PC", "hostname": "PC", "account": "account", "upn": "account", "user": "utente",
         "username": "utente", "source_ip": "IP", "ip": "IP", "job_name": "job", "device_name": "dispositivo", "nas_name": "NAS",
         "target": "destinatario", "asset": "asset", "etichetta": "dispositivo"}


def _soggetti(campi: dict) -> list[str]:
    return [k for k in campi if k in appresa.SUBJECT_FIELDS]


def _ambiti_di(campi: dict) -> list[tuple[str, dict, str]]:
    """[(codice, campi che devono coincidere, etichetta)] dal più stretto al più largo."""
    soggetti = _soggetti(campi)
    tipo = {k: v for k, v in campi.items() if k not in soggetti}
    out = [("uguale", campi, "Solo questo: " + ", ".join(f"{_NOMI.get(k, '')} {campi[k]}".strip() for k in soggetti))]
    if tipo and len(soggetti) > 1:
        for k in soggetti:
            out.append((f"solo:{k}", {**tipo, k: campi[k]}, f"Lo stesso problema per {_NOMI.get(k, k)} {campi[k]}, chiunque o ovunque sia"))
    if tipo:
        out.append(("ovunque", tipo, "Lo stesso problema su tutti i PC e gli account"))
    return out


def _coincide(campi: dict, payload: dict) -> bool:
    return all(appresa._norm(_testo(payload.get(k))) == appresa._norm(v) for k, v in campi.items())


def _testo(valore) -> str:
    if isinstance(valore, list):
        return ", ".join(sorted(str(v).strip() for v in valore if isinstance(v, (str, int)) and str(v).strip()))
    return str(valore if valore is not None else "").strip()[:255]


def blocco(alert) -> str:
    """Perché questo alert non si può silenziare ('' = si può)."""
    if not alert.event_id or alert.event is None:
        return "l'alert non ha un evento da riconoscere"
    if alert.event.event_type in TIPI_ESCLUSI:
        return "le vulnerabilità non si silenziano: si aggiorna il programma o si accetta il rischio dalla scheda della CVE"
    motivo = appresa.guardrail_reason(alert.event, severity=appresa.effective_severity(alert.event, alert))
    if motivo:
        return f"non si può silenziare: {motivo}"
    if appresa.alert_fingerprint(alert) is None:
        return "i dati dell'alert non dicono a quale PC, account o job si riferisce"
    return ""


def _stime(alert, scelte) -> dict:
    da = timezone.now() - timedelta(days=GIORNI_STIMA)
    limite = SEVERITY_RANK.get(appresa.effective_severity(alert.event, alert), 0)
    conti = dict.fromkeys((c for c, _k, _l in scelte), 0)
    righe = SecurityAlert.objects.filter(source_id=alert.source_id, event__event_type=alert.event.event_type, created_at__gte=da)
    for payload, gravita in righe.values_list("event__payload", "severity").iterator(chunk_size=500):
        if SEVERITY_RANK.get(gravita, 0) > limite:
            continue
        for codice, campi, _l in scelte:
            if _coincide(campi, payload or {}):
                conti[codice] += 1
    return conti


def ambiti(alert) -> list[dict]:
    """Le scelte da mostrare, con gli alert che ciascuna avrebbe evitato negli ultimi 30 giorni."""
    if blocco(alert):
        return []
    scelte = _ambiti_di(appresa.alert_fingerprint(alert).fields)
    conti = _stime(alert, scelte)
    return [{"codice": c, "etichetta": testo, "evitati": conti[c]} for c, _k, testo in scelte]


def _attiva_uguale(source_id, event_type, impronta, condizioni):
    vive = SecurityAlertSuppressionRule.objects.filter(source_id=source_id, event_type=event_type, is_active=True).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
    if impronta:
        return vive.filter(fingerprint=impronta).first()
    return next((r for r in vive.filter(scope_type=SCOPE, fingerprint="") if r.conditions_json == condizioni), None)


def crea(alert, *, ambito, giorni, motivo, user):
    """Crea (o prolunga) la regola. ``ValueError`` con il testo per l'utente se non si può."""
    motivo_blocco = blocco(alert)
    if motivo_blocco:
        raise ValueError(motivo_blocco[0].upper() + motivo_blocco[1:] + ".")
    if giorni not in dict(DURATE):
        raise ValueError("Scegli per quanto tempo non avvisare.")
    fp = appresa.alert_fingerprint(alert)
    scelta = next((s for s in _ambiti_di(fp.fields) if s[0] == ambito), None)
    if scelta is None:
        raise ValueError("Scegli per cosa non avvisare più.")
    _codice, campi, etichetta = scelta
    esatto = ambito == "uguale"
    condizioni = {} if esatto else dict(campi)
    scadenza = timezone.now() + timedelta(days=giorni)
    gravita = appresa.effective_severity(alert.event, alert)
    esistente = _attiva_uguale(alert.source_id, fp.event_type, fp.hash if esatto else "", condizioni)
    if esistente:
        cambi = ["updated_at"]
        if esistente.expires_at and esistente.expires_at < scadenza:
            appresa._audit(esistente, user, "update", "expires_at", esistente.expires_at.isoformat(), scadenza.isoformat())
            esistente.expires_at, esistente.promemoria_il = scadenza, None
            cambi += ["expires_at", "promemoria_il"]
        if SEVERITY_RANK.get(gravita, 0) > SEVERITY_RANK.get(esistente.max_severity, 0) and esistente.max_severity:
            esistente.max_severity = gravita
            cambi.append("max_severity")
        esistente.save(update_fields=cambi)
        return esistente
    from security.templatetags.security_i18n import metric_label

    regola = SecurityAlertSuppressionRule.objects.create(
        name=f"{metric_label(fp.event_type)}: {', '.join(str(v) for v in campi.values())}"[:160], source_id=alert.source_id,
        event_type=fp.event_type, match_payload=campi, conditions_json=condizioni, scope_type=SCOPE,
        owner=(getattr(user, "username", "") or "")[:120], created_by=user if getattr(user, "pk", None) else None,
        fingerprint=fp.hash if esatto else "", max_severity=gravita, expires_at=scadenza,
        reason=f"Scelto chiudendo l'alert #{alert.pk} «{alert.title[:120]}». {etichetta}. Motivo: {(motivo or 'non indicato').strip()[:500]}")
    appresa._audit(regola, user, "create", "reason", "", regola.reason)
    cache.delete(CACHE_PROPOSTE)
    return regola


def vale_ancora(regola, evento) -> bool:
    """Limiti di sicurezza a ogni evento, per le regole nate da qui (chiamata da ``SecurityAlertSuppressionRule.matches``)."""
    gravita = appresa.effective_severity(evento)
    if regola.max_severity and SEVERITY_RANK.get(gravita, 0) > SEVERITY_RANK.get(regola.max_severity, 0):
        return False
    return _coincide(regola.conditions_json or {}, evento.payload or {}) and not appresa.guardrail_reason(evento, severity=gravita)


def crea_per_molti(alerts, *, ambito, giorni, motivo, user) -> tuple[int, list[str]]:
    """Dopo una chiusura di gruppo: una regola per ogni caso diverso. Ritorna (regole, motivi di quelle non create)."""
    ambito = ambito if ambito in ("uguale", "ovunque") else "uguale"
    visti, regole, rifiuti = set(), set(), []
    for alert in alerts:
        fp = appresa.alert_fingerprint(alert)
        campi = next((c for cod, c, _l in _ambiti_di(fp.fields) if cod == ambito), None) if fp else None
        chiave = make_hash(alert.source_id, fp.event_type, *(f"{k}={appresa._norm(v)}" for k, v in sorted(campi.items()))) if campi else alert.pk
        if chiave in visti:
            continue
        visti.add(chiave)
        if len(regole) >= MASSIMO_GRUPPO:
            rifiuti.append(f"al massimo {MASSIMO_GRUPPO} regole per volta")
            break
        try:
            regole.add(crea(alert, ambito=ambito, giorni=giorni, motivo=motivo, user=user).pk)
        except ValueError as exc:
            rifiuti.append(str(exc).rstrip("."))
    return len(regole), sorted(set(rifiuti))


# --- Regole proposte -----------------------------------------------------------------------------

def _chiave(source_id, event_type, codice, campi) -> str:
    return make_hash("silenzia", source_id, event_type, codice.split(":")[0], *(f"{k}={appresa._norm(v)}" for k, v in sorted(campi.items())))


# Mai proposti: un backup fallito e le modifiche o gli accessi degli amministratori vanno visti ogni volta. A mano si può.
MAI_PROPOSTI = ("backup_job", "entra_audit", "entra_accesso")


def _calcola_proposte() -> list[dict]:
    da = timezone.now() - timedelta(days=GIORNI_PROPOSTE)
    finti = type("E", (), {})
    gruppi: dict[str, dict] = {}
    logs = (SecurityAlertActionLog.objects.filter(action__in=("close", "false_positive"), created_at__gte=da, alert__event__isnull=False)
            .exclude(alert__event__event_type__in=(*TIPI_ESCLUSI, *MAI_PROPOSTI)).order_by("created_at")
            .values_list("alert_id", "actor", "action", "details", "created_at", "alert__source_id", "alert__event__event_type", "alert__event__payload"))
    for pk, actor, azione, dettagli, quando, source_id, tipo, payload in logs.iterator(chunk_size=500):
        if appresa.is_system_actor(actor):
            continue
        evento = finti()
        evento.payload, evento.event_type, evento.source_id = payload or {}, tipo, source_id
        fp = appresa.event_fingerprint(evento)
        if fp is None:
            continue
        esito = "false_positive" if azione == "false_positive" else (dettagli or {}).get("outcome") or "resolved"
        soggetto = tuple(appresa._norm(fp.fields[k]) for k in _soggetti(fp.fields))
        for codice, campi, etichetta in _ambiti_di(fp.fields):
            g = gruppi.setdefault(_chiave(source_id, tipo, codice, campi), {
                "codice": codice, "campi": campi, "etichetta": etichetta, "event_type": tipo, "source_id": source_id,
                "alert": set(), "volte": set(), "soggetti": set(), "contrari": 0, "esiti": {}, "ultimo": pk})
            g["alert"].add(pk)
            g["volte"].add((actor, quando.replace(second=0, microsecond=0)))  # un'azione di gruppo vale una volta
            g["soggetti"].add(soggetto)
            g["esiti"][esito] = g["esiti"].get(esito, 0) + 1
            g["contrari"] += esito not in ESITI_NON_PROBLEMA
            g["ultimo"] = pk
    buoni = {k: g for k, g in gruppi.items() if g["contrari"] * 10 <= len(g["alert"])
             and (len(g["volte"]) >= MIN_VOLTE or (len(g["volte"]) == 2 and len(g["alert"]) >= MIN_ALERT_DUE_VOLTE))
             and (g["codice"] == "uguale" or len(g["soggetti"]) >= MIN_VOLTE)}
    scartate = set(SecurityAlertSuppressionRule.objects.filter(
        scope_type=SCARTATA, created_at__gte=timezone.now() - timedelta(days=GIORNI_SCARTO)).values_list("fingerprint", flat=True))
    ultimi = {a.pk: a for a in SecurityAlert.objects.filter(pk__in=[g["ultimo"] for g in buoni.values()]).select_related("event", "source")}
    regole = list(SecurityAlertSuppressionRule.objects.filter(is_active=True))
    larghezza = {"ovunque": 0, "uguale": 2}
    out, coperti = [], set()
    for chiave, g in sorted(buoni.items(), key=lambda kv: (larghezza.get(kv[1]["codice"], 1), -len(kv[1]["alert"]))):
        alert = ultimi.get(g["ultimo"])
        if chiave in scartate or alert is None or g["alert"] <= coperti or blocco(alert) or any(r.matches(alert.event) for r in regole):
            continue
        evitati = _stime(alert, [(g["codice"], g["campi"], "")])[g["codice"]]
        if not evitati:
            continue  # non arriva più: una regola non servirebbe
        coperti |= g["alert"]
        out.append({"chiave": chiave, "alert_id": alert.pk, "titolo": alert.title, "ambito": g["codice"], "etichetta": g["etichetta"],
                    "event_type": g["event_type"], "fonte": alert.source.name, "chiusi": len(g["alert"]), "volte": len(g["volte"]), "corretti": g["contrari"],
                    "esiti": sorted(g["esiti"].items(), key=lambda e: -e[1]), "evitati": evitati})
    return sorted(out, key=lambda p: -p["evitati"])


def proposte() -> list[dict]:
    """Regole pronte da confermare, dalle chiusure degli ultimi 60 giorni (in cache per un'ora)."""
    dati = cache.get(CACHE_PROPOSTE)
    if dati is None:
        dati = _calcola_proposte()
        cache.set(CACHE_PROPOSTE, dati, 3600)
    return dati


def decidi_proposta(chiave: str, *, accetta: bool, giorni: int, user):
    """Conferma (nasce la regola) o scarta (non si ripropone per sei mesi). Ritorna la regola o None."""
    p = next((p for p in _calcola_proposte() if p["chiave"] == chiave), None)
    if p is None:
        raise ValueError("La proposta non vale più: gli alert o le regole sono cambiati.")
    alert = SecurityAlert.objects.select_related("event", "source").get(pk=p["alert_id"])
    if accetta:
        regola = crea(alert, ambito=p["ambito"], giorni=giorni, user=user,
                      motivo=f"proposta dalle chiusure: {p['chiusi']} alert chiusi in {p['volte']} volte, {p['corretti']} come problema corretto")
    else:
        adesso = timezone.now()
        regola = SecurityAlertSuppressionRule.objects.create(
            name=f"Continua ad avvisare: {p['titolo']}"[:160], source_id=alert.source_id, event_type=p["event_type"], scope_type=SCARTATA,
            is_active=False, fingerprint=chiave, severity="", max_severity=Severity.INFO, revoked_at=adesso,
            created_by=user if getattr(user, "pk", None) else None, owner=(getattr(user, "username", "") or "")[:120],
            reason="Proposta di silenzio scartata.", revoked_reason="Proposta scartata: questi alert devono continuare ad arrivare.")
        appresa._audit(regola, user, "create", "reason", "", regola.revoked_reason)
    cache.delete(CACHE_PROPOSTE)
    return regola
