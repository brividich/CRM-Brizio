"""«Da fare il:» delle voci di una chiusura: promemoria, sollecito e ALLARME (n.80-81).

Nato dal cancello rimasto chiuso il sabato mattina: una voce con giorno e ora che nessuno conferma non può
restare una riga grigia in una lista. Il task ``run_checklist_scadenze_voci`` gira ogni 10 minuti:

1. **Promemoria** il giorno stesso dall'ora delle impostazioni (di serie 7:00) al responsabile, e ai vice se
   l'evento manda i promemoria anche a loro.
2. **Sollecito** ``sollecito_dopo_min`` dopo l'orario (di serie 60 minuti) a responsabile e vice.
3. **ALLARME** ``allarme_dopo_min`` dopo l'orario (di serie 240 minuti = 4 ore) a responsabile, vice, chi ha
   creato la chiusura e le persone/indirizzi delle impostazioni: mail «[ALLARME]» con fascia rossa, notifica nel
   portale (rossa, compare come popup), messaggio sul flusso Teams se impostato, avviso rosso in cima a tutte
   le pagine per chi deve agire finché la voce non è confermata. Si ripete ogni ``allarme_ripeti_min`` minuti
   (di serie 30) fino a ``allarme_max`` volte.

Stessi canali dell'allarme degli Asset critici (fascia colorata in cima alla mail, notifica, Teams, Telegram con
``core.telegram`` se acceso nelle impostazioni). Altri canali si agganciano al segnale ``allarme_voce``.
Ogni invio resta nel registro «Mail inviate» della chiusura.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.dispatch import Signal
from django.utils import timezone

from .models import ChecklistImpostazioni, ChiusuraEvento, ChiusuraInvio, ChiusuraVoce

logger = logging.getLogger(__name__)

#: Inviato a ogni allarme: ``voce``, ``oggetto``, ``testo``, ``indirizzi`` (email dei destinatari).
#: Punto d'aggancio per altri canali di soli avvisi.
allarme_voce = Signal()

TIPO_NOTIFICA_ALLARME = "checklist_allarme"
ROSSO, ROSSO_SFONDO = "#b91c1c", "#fef2f2"


def _path(evento) -> str:
    return f"/checklist-operativa/?evento={evento.pk}"


def _quando(voce, cfg) -> str:
    limite = timezone.localtime(voce.scadenza(cfg))
    giorni = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
    return f"entro le {limite:%H:%M} di {giorni[limite.weekday()]} {limite:%d/%m}"


def _indirizzo(dip) -> str:
    return (getattr(dip, "email_notifica", "") or "").strip()


def _persone(voce, *, vice: bool) -> list:
    persone = [voce.responsabile] if voce.responsabile_id else []
    if vice:
        persone += [v for v in voce.vice_responsabili.all() if v.pk != voce.responsabile_id]
    return persone


def destinatari_allarme(voce, cfg, persone=None) -> tuple[list, list[str]]:
    """``(persone dell'anagrafica, indirizzi liberi)`` che ricevono l'allarme della voce.

    ``persone``: chi deve agire, se non sono responsabile e vice della voce (riaccensioni).
    """
    persone = _persone(voce, vice=True) if persone is None else list(persone)
    visti = {p.pk for p in persone}
    for p in cfg.allarme_altri.all():
        if p.pk not in visti:
            persone.append(p)
            visti.add(p.pk)
    indirizzi: list[str] = []
    evento = voce.evento
    if cfg.allarme_al_creatore and evento.creato_da_id and (evento.creato_da.email or "").strip():
        indirizzi.append(evento.creato_da.email.strip())
    for pezzo in (cfg.allarme_indirizzi or "").replace(";", ",").replace("\n", ",").split(","):
        if "@" in pezzo.strip():
            indirizzi.append(pezzo.strip())
    return persone, indirizzi


def _notifica(persone, tipo: str, testo: str, evento, *, path: str = "") -> int:
    from core.notifiche import invia_notifica

    n = 0
    for p in persone:
        if getattr(p, "utente_id", None):
            invia_notifica(p.utente_id, tipo, testo[:500], path or _path(evento))
            n += 1
    return n


def _mail(evento, tipo: str, oggetto: str, testo: str, persone, indirizzi_extra=(), *, allarme: bool = False,
          path: str = "", fascia: str = "ALLARME: voce della checklist non confermata",
          pulsante: str = "Apri la checklist e conferma", n_voci: int = 1) -> int:
    from core.accounts.portal_links import portal_link
    from core.email_utils import email_cta, send_hub_mail, text_to_html

    from .services import _registra_invio

    destinatari: list[tuple[str, str]] = []
    for p in persone:
        indirizzo = _indirizzo(p)
        if not indirizzo:
            _registra_invio(evento, tipo, p, "", ChiusuraInvio.ESITO_SENZA_INDIRIZZO, n_voci)
            continue
        destinatari.append((str(p), indirizzo))
    destinatari += [(i, i) for i in indirizzi_extra if i.lower() not in {d[1].lower() for d in destinatari}]
    if not destinatari:
        return 0
    fragment = ""
    if allarme:
        fragment += (f'<div style="margin:0 0 14px;padding:12px 14px;border-left:6px solid {ROSSO};background:{ROSSO_SFONDO};'
                     f'border-radius:6px;font-weight:800;font-size:16px;color:{ROSSO};">{fascia}</div>')
    fragment += text_to_html(testo)
    link = portal_link(path or _path(evento))
    if link:
        fragment += email_cta(pulsante, link)
    esito = ChiusuraInvio.ESITO_INVIATA
    try:
        send_hub_mail(oggetto, testo, [d[1] for d in destinatari], title=oggetto, email_type="Checklist Operativa",
                      section_label="ALLARME chiusura aziendale" if allarme else "Checklist chiusura aziendale",
                      body_html_fragment=fragment, fail_silently=False)
    except Exception:  # noqa: BLE001 - la notifica nel portale è già partita
        logger.exception("Checklist: mail «%s» non partita", oggetto)
        esito = ChiusuraInvio.ESITO_ERRORE
    for nome, indirizzo in destinatari:
        _registra_invio(evento, tipo, nome, indirizzo, esito, n_voci)
    return len(destinatari) if esito == ChiusuraInvio.ESITO_INVIATA else 0


def _teams(cfg, oggetto: str, testo: str, indirizzi: list[str], evento, *, path: str = "") -> int:
    """Messaggio sul flusso Teams di Automazioni, come l'allarme degli Asset critici (uno per destinatario)."""
    ep = cfg.teams_endpoint if cfg.teams_endpoint_id else None
    if ep is None or not ep.is_active or not ep.endpoint_url:
        return 0
    from core.accounts.portal_links import portal_link

    from automazioni.services import _http_response_error, _perform_http_request

    path = path or _path(evento)
    pagina = portal_link(path) or path
    inviati = 0
    for email in indirizzi:
        try:
            risposta = _perform_http_request(method="POST", url=ep.endpoint_url, headers={"Content-Type": "application/json"},
                                             body={"recipient_email": email, "subject": oggetto[:200], "message": testo[:3000],
                                                   "approve_url": pagina, "reject_url": pagina, "approval_id": "", "token": "",
                                                   "expires_at": "", "facts": []}, timeout_seconds=10)
            if _http_response_error(risposta, ep.endpoint_url, label="Teams allarme checklist"):
                raise ValueError(f"HTTP {getattr(risposta, 'status_code', '?')}")
            inviati += 1
        except Exception:  # noqa: BLE001 - Teams è un canale in più
            logger.warning("Checklist: messaggio Teams dell'allarme non inviato", exc_info=True)
    return inviati


def testo_telegram(voce, cfg, ritardo_min: int) -> str:
    """Messaggio breve per Telegram: la voce, la chiusura e l'orario. Mai nomi di persone (il testo esce dall'azienda)."""
    ore, minuti = divmod(ritardo_min, 60)
    return (f"ALLARME checklist chiusura «{voce.evento.nome}»\n"
            f"Voce {voce.ordine}: {voce.descrizione[:200]}\n"
            f"Andava fatta {_quando(voce, cfg)}: non confermata da {ore} h {minuti:02d} min.\n"
            "Conferma nel portale: Checklist chiusura.")


def _telegram(voce, cfg, ritardo_min: int) -> bool:
    if not cfg.telegram_attivo:
        return False
    try:
        from core.telegram import invia
    except ImportError:  # pragma: no cover - canale non presente in questa versione
        return False
    return invia(testo_telegram(voce, cfg, ritardo_min))[0]


def _promemoria(voce, cfg) -> None:
    evento = voce.evento
    persone = _persone(voce, vice=evento.promemoria_ai_vice)
    testo = (f"Oggi c'è da fare: «{voce.descrizione}» ({_quando(voce, cfg)}).\n"
             f"Chiusura «{evento.nome}». Confermala dal portale appena fatta: "
             f"se non è confermata dopo {cfg.sollecito_dopo_min} minuti parte un sollecito, dopo {cfg.allarme_dopo_min} minuti l'ALLARME.")
    _notifica(persone, "checklist", testo, evento)
    _mail(evento, ChiusuraInvio.TIPO_VOCE_PROMEMORIA, f"Oggi: {voce.descrizione[:80]} ({_quando(voce, cfg)})", testo, persone)


def _sollecito(voce, cfg) -> None:
    evento = voce.evento
    persone = _persone(voce, vice=True)
    testo = (f"La voce «{voce.descrizione}» andava fatta {_quando(voce, cfg)} e non è ancora confermata.\n"
             f"Chiusura «{evento.nome}». Se è fatta confermala dal portale; se non serve segnala «Non serve».\n"
             f"Senza conferma, {cfg.allarme_dopo_min} minuti dopo l'orario parte l'ALLARME.")
    _notifica(persone, "checklist", testo, evento)
    _mail(evento, ChiusuraInvio.TIPO_VOCE_SOLLECITO, f"Non confermata: {voce.descrizione[:80]} ({_quando(voce, cfg)})", testo, persone)


def _allarme(voce, cfg, adesso) -> None:
    evento = voce.evento
    persone, indirizzi = destinatari_allarme(voce, cfg)
    ritardo = int((adesso - voce.scadenza(cfg)).total_seconds() // 60)
    ore, minuti = divmod(ritardo, 60)
    testo = (f"ALLARME: la voce «{voce.descrizione}» andava fatta {_quando(voce, cfg)} e dopo {ore} h {minuti:02d} min "
             f"non è ancora confermata.\n"
             f"Chiusura «{evento.nome}». Responsabile: {voce.responsabile or 'nessuno'}.\n"
             "Controlla subito sul posto. Appena fatta confermala dal portale: l'allarme si ferma "
             "(«Conferma per conto» se la fa un collega, «Non serve» se non va fatta).")
    oggetto = f"[ALLARME] Checklist chiusura: «{voce.descrizione[:70]}» non confermata"
    _notifica(persone, TIPO_NOTIFICA_ALLARME, testo, evento)
    n_mail = _mail(evento, ChiusuraInvio.TIPO_ALLARME, oggetto, testo, persone, indirizzi, allarme=True)
    tutti = [i for i in [_indirizzo(p) for p in persone] + indirizzi if i]
    _teams(cfg, oggetto, testo, tutti, evento)
    _telegram(voce, cfg, ritardo)
    try:
        allarme_voce.send(sender=ChiusuraVoce, voce=voce, oggetto=oggetto, testo=testo, indirizzi=tutti)
    except Exception:  # noqa: BLE001 - un canale agganciato non ferma gli altri
        logger.exception("Checklist: canale aggiuntivo dell'allarme fallito")
    logger.warning("Checklist: ALLARME voce %s (%s mail, %s persone)", voce.pk, n_mail, len(persone))


def controlla(adesso=None) -> dict:
    """Un giro di controllo: ritorna quanti promemoria, solleciti e allarmi sono partiti."""
    adesso = adesso or timezone.now()
    esito = {"promemoria": 0, "solleciti": 0, "allarmi": 0}
    cfg = ChecklistImpostazioni.carica()
    if not cfg.scadenze_attive:
        return esito
    oggi = timezone.localdate(adesso)
    voci = (ChiusuraVoce.objects.filter(evento__stato=ChiusuraEvento.STATO_APERTA, confermato=False,
                                        da_fare_il__isnull=False, da_fare_il__lte=oggi)
            .select_related("evento", "evento__creato_da", "responsabile").prefetch_related("vice_responsabili"))
    ora_promemoria = cfg.ora_promemoria
    for voce in voci:
        limite = voce.scadenza(cfg)
        try:
            if voce.promemoria_il is None and voce.da_fare_il == oggi and timezone.localtime(adesso).time() >= ora_promemoria \
                    and adesso < limite:
                _promemoria(voce, cfg)
                voce.promemoria_il = adesso
                voce.save(update_fields=["promemoria_il"])
                esito["promemoria"] += 1
            if voce.sollecito_il is None and adesso >= limite + timedelta(minutes=cfg.sollecito_dopo_min) \
                    and adesso < limite + timedelta(minutes=cfg.allarme_dopo_min):
                _sollecito(voce, cfg)
                voce.sollecito_il = adesso
                voce.save(update_fields=["sollecito_il"])
                esito["solleciti"] += 1
            if adesso >= limite + timedelta(minutes=cfg.allarme_dopo_min) and voce.allarmi_n < max(1, cfg.allarme_max):
                prossimo = voce.allarme_il is None or (
                    cfg.allarme_ripeti_min and adesso >= voce.allarme_il + timedelta(minutes=cfg.allarme_ripeti_min))
                if prossimo:
                    _allarme(voce, cfg, adesso)
                    voce.allarme_il = adesso
                    voce.allarmi_n += 1
                    voce.save(update_fields=["allarme_il", "allarmi_n"])
                    esito["allarmi"] += 1
        except Exception:  # noqa: BLE001 - una voce rotta non ferma le altre
            logger.exception("Checklist: avvisi della voce %s non partiti", voce.pk)
    return esito


def assenti_alla_chiusura(evento, voci) -> list:
    """Responsabili di voci ancora aperte che il primo giorno di chiusura risultano assenti e non hanno un vice."""
    from .riapertura import assenze_il

    persone = {v.responsabile_id: v.responsabile for v in voci
               if v.responsabile_id and not v.confermato and not v.vice_responsabili.all()}
    assenti = assenze_il(evento.data_inizio, persone)
    return [persone[pk] for pk in persone if assenti.get(pk) == "assente"]


def allarmi_attivi_per(legacy_user_id) -> list[ChiusuraVoce]:
    """Voci in allarme (allarme partito, ancora da confermare) che riguardano la persona: avviso rosso nelle pagine."""
    if not legacy_user_id:
        return []
    from django.db.models import Q

    base = ChiusuraVoce.objects.filter(evento__stato=ChiusuraEvento.STATO_APERTA, confermato=False, allarme_il__isnull=False)
    if not base.exists():  # il caso di tutti i giorni: una query sola per pagina
        return []
    cfg = ChecklistImpostazioni.carica()
    filtro = Q(responsabile__utente_id=legacy_user_id) | Q(vice_responsabili__utente_id=legacy_user_id)
    if cfg.allarme_altri.filter(utente_id=legacy_user_id).exists():
        filtro = Q()
    return list(base.filter(filtro).select_related("evento").distinct().order_by("da_fare_il", "entro_le")[:5])


GIORNI_BREVI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]


def annota(voci, adesso=None, cfg=None) -> list:
    """Aggiunge a ogni voce ``limite``, ``stato_scadenza`` e ``testo_scadenza`` per le pagine.

    ``stato_scadenza``: "" (senza data o chiusa), "programmata", "oggi", "ritardo" (orario passato),
    "sollecito" (sollecito partito), "allarme" (allarme partito). Dal ritardo in poi la riga è rossa.
    """
    adesso = adesso or timezone.now()
    cfg = cfg or ChecklistImpostazioni.carica()
    oggi = timezone.localdate(adesso)
    for v in voci:
        v.limite = v.scadenza(cfg) if v.da_fare_il else None
        v.stato_scadenza, v.testo_scadenza = "", ""
        if not v.limite:
            continue
        locale = timezone.localtime(v.limite)
        quando = f"{GIORNI_BREVI[locale.weekday()]} {locale:%d/%m} entro le {locale:%H:%M}"
        if v.confermato:
            v.testo_scadenza = f"Da fare il {quando}"
            continue
        if adesso <= v.limite:
            v.stato_scadenza = "oggi" if v.da_fare_il == oggi else "programmata"
            v.testo_scadenza = f"Da fare il {quando}"
        elif v.allarme_il:
            v.stato_scadenza = "allarme"
            v.testo_scadenza = (f"ALLARME · andava fatta {quando} · {v.allarmi_n} allarm{'e' if v.allarmi_n == 1 else 'i'} "
                                f"mandat{'o' if v.allarmi_n == 1 else 'i'}, l'ultimo alle {timezone.localtime(v.allarme_il):%H:%M}")
        elif v.sollecito_il:
            v.stato_scadenza = "sollecito"
            v.testo_scadenza = (f"In ritardo · andava fatta {quando} · sollecito mandato alle "
                                f"{timezone.localtime(v.sollecito_il):%H:%M}")
        else:
            v.stato_scadenza = "ritardo"
            v.testo_scadenza = f"In ritardo · andava fatta {quando}"
    return voci
