from django.db import transaction
from django.utils import timezone

from security.models import SecurityAlertActionLog, Status


ACTIVE_ALERT_STATUSES = [
    Status.NEW,
    Status.OPEN,
    Status.ACKNOWLEDGED,
    Status.IN_PROGRESS,
    Status.SNOOZED,
    Status.MUTED,
]

# «Da decidere»: gli aperti meno i rimandati e i silenziati, che hanno già una decisione
# a tempo. Sono gli alert delle Proposte AI; le Segnalazioni contano tutti gli attivi.
DA_DECIDERE_ALERT_STATUSES = [
    Status.NEW,
    Status.OPEN,
    Status.ACKNOWLEDGED,
    Status.IN_PROGRESS,
]

CLOSED_ALERT_STATUSES = [
    Status.CLOSED,
    Status.FALSE_POSITIVE,
    Status.RESOLVED,
    Status.SUPPRESSED,
]


class TransizioneNonAmmessa(ValueError):
    """Passaggio di stato non ammesso dallo stato attuale dell'alert (letto sotto blocco)."""


# Da quali stati si puo' fare ogni azione a mano (audit C1). Un alert chiuso esce solo con
# «Riapri»; due operatori che agiscono insieme: il secondo trova lo stato gia' cambiato.
STATI_AMMESSI = {
    "acknowledge": {Status.NEW, Status.OPEN, Status.SNOOZED, Status.MUTED},
    "close": set(ACTIVE_ALERT_STATUSES),
    "false_positive": set(ACTIVE_ALERT_STATUSES),
    "mute": set(ACTIVE_ALERT_STATUSES) - {Status.MUTED},
    "snooze": set(ACTIVE_ALERT_STATUSES),
    "reopen": set(CLOSED_ALERT_STATUSES) | {Status.SNOOZED, Status.MUTED},
}

ETICHETTE_STATO = {
    Status.NEW: "nuovo", Status.OPEN: "aperto", Status.ACKNOWLEDGED: "preso in carico",
    Status.IN_PROGRESS: "in lavorazione", Status.SNOOZED: "rimandato", Status.MUTED: "silenziato",
    Status.CLOSED: "chiuso", Status.FALSE_POSITIVE: "falso positivo", Status.RESOLVED: "risolto",
    Status.SUPPRESSED: "soppresso",
}


def acknowledge_alert(alert, actor="system", reason=""):
    now = timezone.now()
    return _transition_alert(
        alert,
        new_status=Status.ACKNOWLEDGED,
        action="acknowledge",
        actor=actor,
        reason=reason,
        acknowledged_at=now,
        closed_at=None,
        snoozed_until=None,
    )


# Esiti di chiusura: «resolved» = il problema è rientrato (non è una disattivazione);
# gli altri dicono «non è un problema» e alimentano la soppressione appresa.
CLOSE_OUTCOMES = {
    "resolved": "Risolto",
    "not_relevant": "Non rilevante",
    "accepted_risk": "Rischio accettato",
}


# Motivo di chiusura scelto da un elenco: codice → (etichetta, esito, aiuto). L'esito tecnico lo ricava il portale.
MOTIVI_CHIUSURA = {
    "corretto": ("Corretto", "resolved", "Hai fatto qualcosa: patch, riavvio, reinstallazione, configurazione."),
    "rientrato": ("Si è sistemato da solo", "resolved", "Il problema non c'è più senza interventi."),
    "atteso": ("Normale, è voluto", "not_relevant", "Policy, manutenzione o attività prevista."),
    "rischio": ("Rischio accettato", "accepted_risk", "Lo sappiamo e lo teniamo così: scrivi perché."),
    "falso": ("Falso allarme", "false_positive", "Il rilevamento ha sbagliato."),
    "doppione": ("Doppione", "not_relevant", "Lo stesso problema è già in un altro alert."),
    "spento": ("PC spento o fuori rete", "not_relevant", "Il dispositivo non era raggiungibile."),
}


def valida_motivo(motivo: str, azione: str = "", nota: str = "") -> str:
    """Errore da mostrare (o "") per una chiusura con motivo."""
    if motivo not in MOTIVI_CHIUSURA:
        return "Scegli perché lo chiudi."
    if motivo == "corretto" and len(azione.strip()) < 3:
        return "Scrivi cosa hai fatto (es. «patch installata», «riavvio»)."
    if motivo == "rischio" and len(nota.strip()) < 10:
        return "Per accettare il rischio scrivi perché (almeno 10 caratteri)."
    return ""


def testo_motivo(motivo: str, azione: str = "", nota: str = "") -> str:
    testo = MOTIVI_CHIUSURA[motivo][0] + (f": {azione.strip()}" if azione.strip() else "")
    return testo + (f". {nota.strip()}" if nota.strip() else "")


def leggi_perche(perche: str, testo: str):
    """Moduli che chiudono più alert («Chiudi tutti», backup, simili): select ``perche`` + un campo di testo.

    Ritorna (esito, testo da salvare, errore). Il testo vale «cosa hai fatto» per Corretto e «perché» per il resto.
    """
    perche, testo = (perche or "").strip(), (testo or "").strip()[:500]
    errore = valida_motivo(perche, testo, testo)
    if errore:
        return "", "", errore
    if perche == "corretto":
        return MOTIVI_CHIUSURA[perche][1], testo_motivo(perche, azione=testo), ""
    return MOTIVI_CHIUSURA[perche][1], testo_motivo(perche, nota=testo), ""


def chiudi_con_motivo(alert, motivo, actor="system", azione="", nota="", batch="", user=None):
    """Chiude con un motivo dell'elenco; l'esito (risolto, non rilevante, rischio, falso positivo) viene dal motivo."""
    esito = MOTIVI_CHIUSURA[motivo][1]
    reason = testo_motivo(motivo, azione, nota)
    if esito == "false_positive":
        return mark_false_positive(alert, actor=actor, reason=reason, batch=batch, user=user, motivo=motivo)
    return close_alert(alert, actor=actor, reason=reason, outcome=esito, batch=batch, user=user, motivo=motivo, azione=azione)


def close_alert(alert, actor="system", reason="", outcome="resolved", batch="", user=None, motivo="", azione=""):
    outcome = outcome if outcome in CLOSE_OUTCOMES else "resolved"
    extra = {"outcome": outcome}
    if motivo:
        extra["motivo"] = motivo
        if azione.strip():
            extra["azione"] = azione.strip()
    alert = _transition_alert(
        alert,
        new_status=Status.CLOSED,
        action="close",
        actor=actor,
        reason=reason,
        extra_details=extra,
        closed_at=timezone.now(),
        snoozed_until=None,
        motivo_chiusura=motivo,
    )
    if outcome != "resolved":
        _record_dismissal(alert, outcome, actor, reason, batch, user)
    _chiudi_ticket(alert, actor, reason)
    return alert


def _chiudi_ticket(alert, actor, reason):
    from security.services.auto_resolution import chiudi_ticket_di

    alert.ticket_chiusi = chiudi_ticket_di(alert, actor, reason)  # per il messaggio a video


def mark_false_positive(alert, actor="system", reason="", batch="", user=None, motivo="falso"):
    alert = _transition_alert(
        alert,
        new_status=Status.FALSE_POSITIVE,
        action="false_positive",
        actor=actor,
        reason=reason,
        extra_details={"motivo": motivo},
        closed_at=timezone.now(),
        snoozed_until=None,
        motivo_chiusura=motivo,
    )
    _record_dismissal(alert, "false_positive", actor, reason, batch, user)
    _chiudi_ticket(alert, actor, reason)
    return alert


def mute_alert(alert, actor="system", reason="", batch="", user=None):
    """Silenzia: l'alert resta in elenco ma non chiede attenzione. Conta come disattivazione."""
    alert = _transition_alert(
        alert,
        new_status=Status.MUTED,
        action="mute",
        actor=actor,
        reason=reason,
        closed_at=None,
        snoozed_until=None,
    )
    _record_dismissal(alert, "mute", actor, reason, batch, user)
    return alert


def _record_dismissal(alert, kind, actor, reason, batch, user=None):
    from security.services.learned_suppression import record_dismissal

    return record_dismissal(alert, kind=kind, actor=actor, reason=reason, batch=batch, user=user)


def snooze_alert(alert, until, actor="system", reason=""):
    return _transition_alert(
        alert,
        new_status=Status.SNOOZED,
        action="snooze",
        actor=actor,
        reason=reason,
        snoozed_until=until,
        closed_at=None,
    )


def reopen_alert(alert, actor="system", reason="", user=None):
    alert = _transition_alert(
        alert,
        new_status=Status.OPEN,
        action="reopen",
        actor=actor,
        reason=reason,
        closed_at=None,
        snoozed_until=None,
    )
    # Chi riapre a mano dice «questo è un problema»: la soppressione appresa si spegne.
    from security.services.learned_suppression import on_manual_reopen

    on_manual_reopen(alert, actor=actor, reason=reason, user=user)
    return alert


def _transition_alert(alert, new_status, action, actor, reason="", extra_details=None, **field_updates):
    with transaction.atomic():
        return _transition_alert_bloccato(alert, new_status, action, actor, reason, extra_details, **field_updates)


def _transition_alert_bloccato(alert, new_status, action, actor, reason="", extra_details=None, **field_updates):
    # Riga riletta sotto blocco: il controllo e il registro usano lo stato vero, non quello
    # che l'operatore aveva in pagina (audit C1).
    attuale = type(alert).objects.select_for_update().get(pk=alert.pk)
    ammessi = STATI_AMMESSI.get(action)
    if ammessi is not None and attuale.status not in ammessi:
        alert.status = attuale.status
        raise TransizioneNonAmmessa(
            f"L'alert è già {ETICHETTE_STATO.get(attuale.status, attuale.status)}: azione non applicata."
            + (" Per lavorarlo di nuovo usa «Riapri»." if attuale.status in CLOSED_ALERT_STATUSES else "")
        )
    old_status = attuale.status
    alert.status = new_status
    alert.status_reason = reason or ""
    alert.motivo_chiusura = ""  # resta solo sulle chiusure con motivo; una riapertura lo toglie
    for field_name, value in field_updates.items():
        setattr(alert, field_name, value)
    alert.save(
        update_fields=[
            "status",
            "status_reason",
            "motivo_chiusura",
            "acknowledged_at",
            "closed_at",
            "snoozed_until",
            "updated_at",
        ]
    )
    details = {
        "old_status": old_status,
        "new_status": new_status,
        "reason": reason,
        "actor": actor,
        **(extra_details or {}),
    }
    if alert.snoozed_until:
        details["snoozed_until"] = alert.snoozed_until.isoformat()
    SecurityAlertActionLog.objects.create(
        alert=alert,
        action=action,
        actor=actor,
        details=details,
    )
    # Audit sigillato del portale: anche le decisioni a mano sugli alert restano dimostrabili.
    from security.services import traccia

    traccia.registra(traccia.ALERT_STATO, {"alert_id": alert.pk, "titolo": alert.title, "azione": action, **details},
                     oggetto=alert, attore=actor)
    # Ogni decisione insegna alle proposte di chiusura dell'AI (conferma, correzione, riapertura).
    try:
        from security.services.ai_proposte import registra_decisione

        registra_decisione(alert, action, actor, details)
    except Exception:  # noqa: BLE001 - l'apprendimento non deve mai annullare l'azione sull'alert
        import logging

        logging.getLogger(__name__).exception("Proposte AI non aggiornate per l'alert %s", alert.pk)
    return alert
