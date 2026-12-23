"""Un alert per programma da aggiornare, non uno per CVE (21/12/2026) e senza un ticket gemello (23/12/2026).

Prima ogni CVE apriva il suo alert: 289 alert aperti per una trentina di programmi. Il gesto è uno solo («aggiorna
Chrome su 31 PC») e l'alert adesso è quello. I dati sono quelli del piano aggiornamenti (``piano_aggiornamenti``):

- **cosa entra**: le esposizioni a CVE critiche o già sfruttate (KEV), quelle oltre il termine di correzione, e le CVE
  critiche delle mail di Defender che l'inventario non lega a un programma (i PC li dice Defender);
- **quando si aggiorna**: a ogni giro (``sincronizza``) titolo, PC e CVE sono quelli di adesso; un evento nuovo nasce
  solo se si aggiunge un PC o una CVE;
- **quando si chiude**: da solo, quando ogni CVE seguita ha le prove di correzione PC per PC di ``cve_chiusura``
  (o il rischio accettato). Un PC non più visto non conta come corretto: l'alert resta e dice chi manca;
- **chiuso a mano**: non si riapre per le stesse CVE sugli stessi PC; «Corretto» lascia ``GIORNI_CONFERMA`` giorni
  perché l'inventario lo confermi, poi torna.

Lo stesso programma scritto in due modi dalle fonti («Openssl», «OpenSSL») è un alert solo (``piano_aggiornamenti.identita``).
Il ticket lo apre una persona, se serve assegnare il lavoro o raggruppare più alert.

Gli alert per CVE già aperti confluiscono in quello del programma (``unisci_vecchi``), con il rimando nella timeline.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from security.models import (
    DefenderVulnerabilita,
    SecurityAlert,
    SecurityAlertActionLog,
    SecurityCveRecord,
    SecurityEventRecord,
    SecurityRemediationTicket,
    SecuritySource,
    Severity,
    Status,
)
from security.services import soc_settings
from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
from security.services.dedup import make_hash
from security.services.piano_aggiornamenti import identita

logger = logging.getLogger(__name__)

EVENTO = "cve_programma"
CHIAVE = "programma"
TIPI_VECCHI = ("vulnerability_finding", "cve_impact_confirmed", "cve_sla_scaduta")
DECISIONE = "programma"  # decisione degli eventi per CVE: li segue l'alert del programma
DA_FARE_KEY = "soc.cve_programmi.da_fare"
ULTIMO_KEY = "soc.cve_programmi.ultimo"
OGNI_SECONDI = 6 * 3600
GIORNI_MAIL = 180
GIORNI_CONFERMA = 7
UNIBILI = (Status.NEW, Status.OPEN, Status.ACKNOWLEDGED, Status.IN_PROGRESS)
AZIONE_PC = "cve_programma_pc"


def attivo() -> bool:
    return bool(soc_settings.value("cve.programmi.attivo"))


def richiedi() -> None:
    """C'è un dato nuovo: il prossimo giro del SOC ricalcola gli alert."""
    cache.set(DA_FARE_KEY, 1, 2 * 86400)


def dati(alert) -> dict:
    """Il blocco del programma di un alert, o ``{}``."""
    traccia = alert.decision_trace if isinstance(alert.decision_trace, dict) else {}
    blocco = traccia.get(CHIAVE)
    return blocco if isinstance(blocco, dict) else {}


def _payload(alert) -> dict:
    return (alert.event.payload or {}) if alert.event_id and alert.event else {}


def aperti():
    return SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES, event__event_type=EVENTO).select_related("event")


def alert_per_cve(cve: str):
    """L'alert aperto del programma che segue questa CVE, o None."""
    cve = (cve or "").upper()
    return next((a for a in aperti() if cve and cve in (_payload(a).get("cve_elenco") or [])), None)


# --- Eventi per CVE ------------------------------------------------------------------------

def segue(event, *, mail=False) -> bool:
    """L'evento per CVE è seguito dall'alert del programma: niente alert suo. False = vale la regola per CVE."""
    if not attivo():
        return False
    if mail:
        from security.services import defender_vuln

        # Senza la lettura di Defender non si sa su quali PC è: resta l'alert della mail.
        if not soc_settings.value("defender.vulnerabilita.attivo") or not defender_vuln.dati_presenti():
            return False
    event.decision_trace = {"decision": DECISIONE, "reason": "La segue l'alert del programma da aggiornare",
                            "cve": (event.payload or {}).get("cve")}
    event.save(update_fields=["decision_trace"])
    transaction.on_commit(richiedi)
    return True


def cve_delle_mail() -> set[str]:
    """CVE critiche con PC esposti segnalate dalle mail di Defender e ancora viste da Defender su qualche PC."""
    da = timezone.now() - timedelta(days=GIORNI_MAIL)
    eventi = SecurityEventRecord.objects.filter(event_type="vulnerability_finding", occurred_at__gte=da, suppressed=False)
    elenco = sorted({str((p or {}).get("cve") or "").upper() for p, t in eventi.values_list("payload", "decision_trace")
                     if (t or {}).get("decision") in ("alert", DECISIONE)} - {""})
    viste = set()
    for i in range(0, len(elenco), 1000):
        viste |= set(DefenderVulnerabilita.objects.filter(cve_id__in=elenco[i:i + 1000]).values_list("cve_id", flat=True))
    return viste


# --- Titolo, gravità, blocco -----------------------------------------------------------------

def titolo(blocco: dict) -> str:
    n = len(blocco["kev"])
    kev = f", {n} già {'sfruttata' if n == 1 else 'sfruttate'}" if n else ""
    coda = f" su {len(blocco['pc'])} PC: {len(blocco['cve'])} CVE{kev}"
    return f"Aggiorna {blocco['nome']}"[:255 - len(coda)] + coda


def _blocco(riga: dict) -> dict:
    from security.services.cosa_fare import _programma

    pc = [p for p in riga["pc"] if p["grave"]]
    return {
        "chiave": riga["chiave"], "nome": riga["nome"] if riga["sistema"] else _programma(riga["nome"]), "cosa": riga["cosa"],
        "pc": sorted(p["nome"] for p in pc), "cve": sorted(riga["cve_gravi"]),
        "kev": sorted(riga["kev"]), "oltre": sorted(riga["oltre"]), "cvss": riga["cvss"], "critiche": riga["n_critiche"],
        "versioni": {p["nome"]: ", ".join(p["versioni"]) for p in pc},
        "pc_oltre": sorted(p["nome"] for p in pc if p["oltre"]), "fonti": riga["fonti"],
    }


def _gravita(blocco: dict) -> str:
    if blocco["kev"] or blocco["critiche"]:
        return Severity.CRITICAL
    return Severity.HIGH if (blocco["cvss"] or 0) >= 7 else Severity.MEDIUM


def _dedup(source, chiave) -> str:
    return make_hash(source.pk, EVENTO, chiave)


# --- Regola: dall'evento all'alert --------------------------------------------------------------

def valuta(event) -> None:
    """Chiamata dal motore regole sull'evento del programma: apre o aggiorna l'alert."""
    from security.services.rule_engine import _alert_da_evento

    payload = event.payload or {}
    blocco = payload["blocco"]
    traccia = {"decision": "alert", "event_id": event.pk, "nuovi_pc": payload.get("nuovi_pc"),
               "nuove_cve": len(payload.get("nuove_cve") or []),
               "rule": "Programma con vulnerabilità critiche, sfruttate o oltre il termine => un alert per programma"}
    alert = _alert_da_evento(event, titolo(blocco), event.severity, traccia, aggiorna_titolo=True)
    alert.decision_trace = {**(alert.decision_trace or {}), CHIAVE: blocco}
    alert.save(update_fields=["decision_trace", "updated_at"])


def _aggiorna_ticket(alert, blocco) -> None:
    """Il ticket non nasce più da solo (23/12/2026: era l'alert scritto due volte). Quello che una persona sta già
    seguendo resta e tiene i numeri di adesso."""
    from security.services.auto_resolution import _cases_of

    numeri = {"cve_ids": blocco["cve"], "max_cvss": blocco["cvss"] or 0, "max_exposed_devices": len(blocco["pc"])}
    caso = _cases_of(alert).filter(dedup_hash=alert.dedup_hash).order_by("created_at").first()
    if caso is None:
        return
    if caso.origin == SecurityRemediationTicket.ORIGIN_AUTO:
        numeri["title"] = alert.title
    if any(getattr(caso, k) != v for k, v in numeri.items()):
        for k, v in numeri.items():
            setattr(caso, k, v)
        caso.last_seen_at = timezone.now()
        caso.save(update_fields=[*numeri, "last_seen_at", "updated_at"])


def _toccato(caso) -> bool:
    """Una persona ci ha messo mano: aperto da lei, assegnato, in lavorazione, con attività, note o ticket della ditta."""
    return bool(caso.origin != SecurityRemediationTicket.ORIGIN_AUTO or caso.assignee_id or caso.ticket_hub_id
                or caso.status == Status.IN_PROGRESS or caso.tasks.exists() or caso.notes.exists())


def _chiudi_ticket(caso, motivo: str, **dettagli) -> None:
    vecchio = caso.status
    caso.status, caso.closed_at = Status.CLOSED, timezone.now()
    caso.resolution = caso.resolution or motivo
    caso.save(update_fields=["status", "closed_at", "resolution", "updated_at"])
    SecurityAlertActionLog.objects.create(ticket=caso, action="closed_as_duplicate", actor="system", details={
        "old_status": vecchio, "new_status": Status.CLOSED, "reason": caso.resolution, **dettagli})


def chiudi_ticket_doppi() -> int:
    """I ticket nati da soli con dentro solo l'alert del programma, e mai toccati, si chiudono. L'alert resta aperto."""
    from security.services.cases import ACTIVE_CASE_STATUSES, case_alerts

    miei = set(aperti().values_list("pk", flat=True))
    chiusi = 0
    if not miei:
        return 0
    for caso in SecurityRemediationTicket.objects.filter(status__in=ACTIVE_CASE_STATUSES, origin=SecurityRemediationTicket.ORIGIN_AUTO):
        dentro = [a for a in case_alerts(caso) if a.status in ACTIVE_ALERT_STATUSES]
        if len(dentro) == 1 and dentro[0].pk in miei and not _toccato(caso):
            _chiudi_ticket(caso, f"Era una copia dell'alert #{dentro[0].pk}, che resta aperto: si lavora su quello.", alert=dentro[0].pk)
            chiusi += 1
    return chiusi


# --- Giro ---------------------------------------------------------------------------------------

def _novita(blocco: dict, noto: dict) -> tuple[list, list]:
    visti = {_corto(p) for p in noto.get("pc_elenco") or []}  # «pc-01» e «PC-01» sono lo stesso PC
    return (sorted(p for p in blocco["pc"] if _corto(p) not in visti),
            sorted(set(blocco["cve"]) - set(noto.get("cve_elenco") or [])))


def _chiuso_da_persona(alert) -> bool:
    return not alert.action_logs.filter(action__in=("auto_resolved", "closed_as_duplicate"),
                                        created_at__gte=alert.closed_at - timedelta(minutes=1)).exists()


def _storia(source) -> dict:
    """{identità del programma: {dedup con cui è già stato segnalato}}: una decisione vale anche se la fonte cambia nome."""
    out = {}
    for dedup, payload in SecurityAlert.objects.filter(source=source, event__event_type=EVENTO).values_list("dedup_hash", "event__payload"):
        out.setdefault(identita((payload or {}).get("programma")), set()).add(dedup)
    return out


def _si_riapre(source, dedup: set, blocco) -> bool:
    """Senza alert aperto: ne serve uno, o una persona (o una soppressione) ha già deciso su queste CVE e questi PC?"""
    ultimi = [e for d in dedup if (e := SecurityEventRecord.objects.filter(source=source, event_type=EVENTO, dedup_hash=d)
                                   .order_by("-occurred_at", "-pk").first())]
    if not ultimi:
        return True
    ultimo = max(ultimi, key=lambda e: (e.occurred_at, e.pk))
    pc, cve = _novita(blocco, {k: [x for e in ultimi for x in (e.payload or {}).get(k) or []] for k in ("pc_elenco", "cve_elenco")})
    if pc or cve:
        return True
    if ultimo.suppressed:
        return False
    chiuso = (SecurityAlert.objects.filter(source=source, dedup_hash__in=dedup, closed_at__isnull=False)
              .exclude(status__in=ACTIVE_ALERT_STATUSES).order_by("-closed_at").first())
    if chiuso is None or not _chiuso_da_persona(chiuso):
        return True
    if chiuso.status == Status.RESOLVED or chiuso.motivo_chiusura in ("corretto", "rientrato"):
        return chiuso.closed_at < timezone.now() - timedelta(days=GIORNI_CONFERMA)
    return False


def _applica(source, riga: dict, attuale, storia: dict | None = None) -> str:
    from security.services.rule_engine import evaluate_event

    blocco, dedup = _blocco(riga), _dedup(source, riga["chiave"])
    noto = _payload(attuale) if attuale else {}
    pc, cve = _novita(blocco, noto)
    prima_d_ora = {_dedup(source, c) for c in riga["chiavi"]} | (set() if riga["sistema"] else (storia or {}).get(riga["identita"], set()))
    if attuale is None and not _si_riapre(source, prima_d_ora, blocco):
        return "decisi"
    if attuale is None or pc or cve:
        evento = SecurityEventRecord.objects.create(
            source=source, event_type=EVENTO, severity=_gravita(blocco), occurred_at=timezone.now(), fingerprint=dedup,
            dedup_hash=dedup, payload={
                "programma": blocco["nome"], "cosa": blocco["cosa"], "blocco": blocco, "nuovi_pc": pc, "nuove_cve": cve,
                "pc_elenco": sorted(set(noto.get("pc_elenco") or []) | set(pc)),
                "cve_elenco": sorted(set(noto.get("cve_elenco") or []) | set(blocco["cve"])), "alert_candidate": True})
        evaluate_event(evento)
        esito = "aggiornati" if attuale else "nuovi"
        attuale = SecurityAlert.objects.filter(source=source, dedup_hash=dedup, status__in=ACTIVE_ALERT_STATUSES).first()
        if attuale is None:
            return "soppressi"
    else:
        prima, esito = dati(attuale), "invariati"
        ancora = {_corto(p) for p in blocco["pc"]}
        usciti = sorted(p for p in prima.get("pc") or [] if _corto(p) not in ancora)
        if usciti:
            SecurityAlertActionLog.objects.create(alert=attuale, action=AZIONE_PC, actor="system", details={
                "pc": usciti, "testo": f"Non più esposti: {', '.join(usciti[:20])}{' …' if len(usciti) > 20 else ''}. "
                                       f"Restano {len(blocco['pc'])} PC."})
        if prima != blocco:
            attuale.title = titolo(blocco)
            attuale.decision_trace = {**(attuale.decision_trace or {}), CHIAVE: blocco}
            attuale.save(update_fields=["title", "decision_trace", "updated_at"])
            esito = "aggiornati"
    _aggiorna_ticket(attuale, blocco)
    return esito


def _corto(host) -> str:
    return str(host or "").split(".")[0].upper()


def _manca(alert, accettate: set, rilevanti: set) -> str:
    """Perché l'alert non si può ancora chiudere ('' = tutte le CVE seguite hanno le prove)."""
    from security.services import cve_chiusura

    elenco = _payload(alert).get("cve_elenco") or []
    record = {}
    for i in range(0, len(elenco), 1000):
        record.update({r.cve_id: r for r in SecurityCveRecord.objects.filter(cve_id__in=elenco[i:i + 1000])})
    miei = {_corto(p) for p in _payload(alert).get("pc_elenco") or []}
    for cve in elenco:
        for pc in cve_chiusura.analisi(alert, record[cve])["pc"] if cve in record else ():
            if _corto(pc["host"]) not in miei or (cve, pc["host"]) in accettate:
                continue
            if pc["stato"] == cve_chiusura.VULNERABILE and cve not in rilevanti:
                continue  # non più critica né oltre il termine: non tiene aperto l'alert
            if pc["stato"] not in (cve_chiusura.CONFERMATO, cve_chiusura.ESCLUSO):
                return f"{pc['host_display']}: {pc['stato_label'].lower()} ({cve})"
        for host, nome in DefenderVulnerabilita.objects.filter(cve_id=cve).values_list("host", "host_display"):
            if _corto(host) in miei and (cve, host) not in accettate:
                return f"{nome or host}: Defender vede ancora {cve}"
    return ""


def _chiudi_o_spiega(alert, accettate, rilevanti) -> bool:
    from security.services.auto_resolution import resolve_alert

    blocco = dati(alert)
    nome = blocco.get("nome") or "Programma"
    manca = _manca(alert, accettate, rilevanti)
    if not manca:
        resolve_alert(alert, f"{nome}: aggiornato su tutti i PC, con le prove per ogni CVE (o rischio accettato).", rule_code=EVENTO)
        return True
    nuovo = {**blocco, "pc": [], "manca": manca}
    if nuovo != blocco:
        alert.title = f"{nome}: aggiornato, manca la conferma"[:255]
        alert.decision_trace = {**(alert.decision_trace or {}), CHIAVE: nuovo}
        alert.save(update_fields=["title", "decision_trace", "updated_at"])
    return False


def unisci_vecchi() -> int:
    """Gli alert per CVE (o per PC oltre il termine) già aperti confluiscono nell'alert del programma.

    Restano com'erano i rimandati, i silenziati e quelli la cui CVE non è di nessun programma seguito.
    """
    from security.services.alert_doppioni import _chiudi_come_doppione

    per_cve = {}
    for a in aperti().order_by("created_at"):
        for cve in dati(a).get("cve") or []:
            per_cve.setdefault(cve, a)
    if not per_cve:
        return 0
    uniti = 0
    for alert in SecurityAlert.objects.filter(status__in=UNIBILI, event__event_type__in=TIPI_VECCHI).select_related("event"):
        verso = per_cve.get(str(_payload(alert).get("cve") or "").upper())
        if verso is None:
            continue
        with transaction.atomic():
            _chiudi_come_doppione(alert, f"Unito all'alert #{verso.pk} «{verso.title[:120]}»: un alert per programma, non uno per CVE.",
                                  verso=verso, event_ids=[alert.event_id])
            _porta_i_ticket(alert, verso)
        uniti += 1
    return uniti


def _porta_i_ticket(alert, verso) -> None:
    """I ticket del sistema mai toccati si chiudono con l'ultimo dei loro alert; gli altri seguono l'alert nuovo."""
    from security.services.auto_resolution import _cases_of
    from security.services.cases import case_alerts

    for caso in _cases_of(alert):
        if _toccato(caso):
            caso.linked_alerts.add(verso)
        elif not any(a.status in ACTIVE_ALERT_STATUSES for a in case_alerts(caso)):
            _chiudi_ticket(caso, f"Unito all'alert #{verso.pk}: si lavora su quello.", unito_a=verso.pk)


def _alert_della_riga(riga: dict, attuali: list):
    """L'alert aperto del programma. Se ce ne sono due (nomi diversi della stessa cosa) resta quello già preso in mano,
    o il più vecchio, e gli altri ci confluiscono."""
    from security.services.alert_doppioni import _chiudi_come_doppione

    def suo(a):
        b = _payload(a).get("blocco") or {}
        return b.get("chiave") in riga["chiavi"] or (not riga["sistema"] and identita(b.get("nome")) == riga["identita"])

    trovati = sorted((a for a in attuali if suo(a)), key=lambda a: (a.status == Status.NEW, a.pk))
    for a in trovati[1:]:
        _chiudi_come_doppione(a, f"Unito all'alert #{trovati[0].pk} «{trovati[0].title[:120]}»: è lo stesso programma, scritto in modo diverso.",
                              verso=trovati[0], event_ids=[a.event_id])
        _porta_i_ticket(a, trovati[0])
    return trovati


def sincronizza() -> dict:
    """Allinea gli alert dei programmi alla situazione di adesso. Un programma in errore non ferma gli altri."""
    if not attivo():
        return {}
    from security.services import cve_sla, piano_aggiornamenti
    from security.services.cve_impact import impact_source

    cache.delete(DA_FARE_KEY)  # prima del calcolo: un dato che arriva durante il giro ne chiede un altro
    voci = cve_sla.esposizioni_aperte()
    seguite = piano_aggiornamenti.cve_dei_programmi()
    righe = piano_aggiornamenti.calcola(cve_in_piu=cve_delle_mail() | seguite, voci=voci)["righe"]
    righe = {r["chiave"]: r for r in righe if r["cve_gravi"]}
    accettate = {(v["cve"], v["host"]) for v in voci if v["accettata"]}
    rilevanti = {c for r in righe.values() for c in r["cve_gravi"]}
    source = impact_source()
    out = dict.fromkeys(("nuovi", "aggiornati", "invariati", "decisi", "soppressi", "chiusi", "in_attesa", "uniti", "ticket_chiusi", "errori"), 0)
    with transaction.atomic():
        # Ricalcolo CVE e ciclo del SOC possono arrivare insieme: uno alla volta.
        SecuritySource.objects.select_for_update().get(pk=source.pk)
        attuali = list(aperti().filter(source=source).order_by("pk"))
        storia = _storia(source)
        seguiti = set()
        for riga in righe.values():
            try:
                with transaction.atomic():
                    suoi = _alert_della_riga(riga, attuali)
                    seguiti |= {a.pk for a in suoi}
                    if suoi:  # l'alert tiene la sua chiave, anche se oggi la fonte scrive il nome in un altro modo
                        riga = {**riga, "chiave": _payload(suoi[0])["blocco"]["chiave"]}
                    out[_applica(source, riga, suoi[0] if suoi else None, storia)] += 1
            except Exception:  # noqa: BLE001 - un programma difettoso non ferma gli altri
                logger.exception("Alert del programma %s non aggiornato", riga["nome"])
                out["errori"] += 1
        for alert in attuali:
            if alert.pk in seguiti:
                continue
            try:
                with transaction.atomic():
                    out["chiusi" if _chiudi_o_spiega(alert, accettate, rilevanti) else "in_attesa"] += 1
            except Exception:  # noqa: BLE001
                logger.exception("Alert del programma #%s non chiuso", alert.pk)
                out["errori"] += 1
    out["uniti"] = unisci_vecchi()
    out["ticket_chiusi"] = chiudi_ticket_doppi()
    cache.delete(piano_aggiornamenti.CHIAVE_CACHE)
    cache.set(ULTIMO_KEY, 1, OGNI_SECONDI)
    return out


def sincronizza_se_serve() -> dict:
    """Dal ciclo del SOC: solo se è arrivato qualcosa o sono passate sei ore dall'ultimo giro."""
    if not attivo() or (cache.get(ULTIMO_KEY) and not cache.get(DA_FARE_KEY)):
        return {}
    return sincronizza()


# --- Scheda dell'alert ---------------------------------------------------------------------------

def riepilogo(alert) -> dict | None:
    """Per la scheda: cosa fare, i PC ancora da aggiornare con la versione, le CVE (prima le sfruttate)."""
    b = dati(alert)
    if not b:
        return None
    kev, oltre, pc_oltre = set(b.get("kev") or []), set(b.get("oltre") or []), set(b.get("pc_oltre") or [])
    versioni = b.get("versioni") or {}
    cve = sorted(b.get("cve") or [], reverse=True)
    cve.sort(key=lambda c: (c not in kev, c not in oltre))
    elenco = _payload(alert).get("pc_elenco") or []
    return {"nome": b.get("nome"), "cosa": b.get("cosa"), "manca": b.get("manca") or "", "fonti": b.get("fonti") or [],
            "pc": [{"nome": p, "versione": versioni.get(p) or "", "oltre": p in pc_oltre} for p in b.get("pc") or []],
            "fatti": sorted(p for p in elenco if _corto(p) not in {_corto(x) for x in b.get("pc") or []}), "totale": len(elenco),
            "n_cve": len(cve), "n_kev": len(kev), "n_oltre": len(oltre),
            "cve": [{"id": c, "kev": c in kev, "oltre": c in oltre} for c in cve]}
