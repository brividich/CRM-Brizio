"""Domande preimpostate al bot Telegram: si scrive /menu nel gruppo, si tocca un pulsante, arriva la risposta.

Il task ``core.tasks.run_telegram_domande`` (schedule ``core_telegram_domande``, ogni minuto) chiede a Telegram i
messaggi nuovi (``getUpdates``, niente webhook: nessuna pagina del portale si apre da internet) e risponde solo:

- nel gruppo del .env (``TELEGRAM_CHAT_ID``): chat private e altri gruppi vengono ignorati, senza risposta;
- se l'interruttore «Risposte alle domande nel gruppo» (Asset critici › Impostazioni) è acceso, spento di serie;
- in sola lettura: nessuna risposta cambia qualcosa nel portale.

Le risposte escono dall'azienda come gli avvisi: codici, stati e conteggi, mai IP o nomi di persone; il dettaglio
resta nel portale. Ogni domanda resta nel registro attività (azione ``telegram_domanda``).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone

from core import telegram

logger = logging.getLogger(__name__)

CHIAVE_ATTIVO = "telegram.domande_attive"
CHIAVE_OFFSET = "telegram.domande_offset"
MAX_PER_GIRO = 30            # domande lette per giro: oltre, il resto al giro dopo
VECCHIA_DOPO_MINUTI = 10     # domande più vecchie (bot spento, server fermo): lette ma senza risposta
MAX_RIGHE = 15

DOMANDE = [
    ("asset", "Asset critici", "Stato degli asset critici"),
    ("checklist", "Checklist", "Allarmi aperti della checklist chiusura"),
    ("soc", "SOC", "Alert SOC aperti e letture ferme"),
    ("backup", "Backup e server", "Backup e lavori del server"),
]
COMANDI_MENU = {"start", "menu", "aiuto", "help"}
PULSANTI = [[(etichetta, codice) for codice, etichetta, _ in DOMANDE[:2]],
            [(etichetta, codice) for codice, etichetta, _ in DOMANDE[2:]]]


def attivo() -> bool:
    from core.models import SiteConfig

    return SiteConfig.get(CHIAVE_ATTIVO, "") == "1"


def imposta_attivo(acceso: bool) -> None:
    from core.models import SiteConfig

    SiteConfig.set(CHIAVE_ATTIVO, "1" if acceso else "", "Bot Telegram: risposte alle domande preimpostate nel gruppo")
    if acceso:  # i comandi compaiono nel menu «/» di Telegram
        telegram.chiama("setMyCommands", {"commands": [{"command": "menu", "description": "Domande al portale"}]
                                          + [{"command": c, "description": d} for c, _, d in DOMANDE]})


def _ora(dt) -> str:
    return f"{timezone.localtime(dt):%d/%m %H:%M}" if dt else "-"


def _da_quanto(dt, adesso) -> str:
    if not dt:
        return ""
    minuti = max(0, int((adesso - dt).total_seconds() // 60))
    if minuti < 60:
        return f"da {minuti} min"
    if minuti < 48 * 60:
        return f"da {minuti // 60} h {minuti % 60:02d} min"
    return f"da {minuti // 1440} giorni"


# ── Risposte ────────────────────────────────────────────────────────────────

def risposta_asset(adesso=None) -> str:
    from contatori.models import SorveglianzaAsset
    from contatori.sorveglianza import stato_guardia

    adesso = adesso or timezone.now()
    S = SorveglianzaAsset.Stato
    giu, attenzione, manutenzione, ok, altri = [], [], 0, 0, 0
    for s in SorveglianzaAsset.objects.filter(attivo=True).select_related("asset"):
        if s.in_manutenzione:
            manutenzione += 1
        elif s.stato == S.GIU:
            giu.append(s)
        elif s.stato == S.ATTENZIONE:
            attenzione.append(s)
        elif s.stato == S.OK:
            ok += 1
        else:
            altri += 1
    totale = len(giu) + len(attenzione) + manutenzione + ok + altri
    if not totale:
        return "Asset critici: nessun asset sorvegliato."
    righe = [f"Asset critici ({totale}): {ok} funzionano, {len(giu)} non raggiungibili, {len(attenzione)} in attenzione"
             + (f", {manutenzione} in manutenzione" if manutenzione else "") + (f", {altri} da verificare" if altri else "") + "."]
    for titolo, elenco in (("Non raggiungibili", giu), ("In attenzione", attenzione)):
        if not elenco:
            continue
        righe.append(f"{titolo}:")
        for s in sorted(elenco, key=lambda x: x.stato_dal or adesso)[:MAX_RIGHE]:
            tipo = s.asset.get_asset_type_display() if hasattr(s.asset, "get_asset_type_display") else ""
            righe.append(f"- {s.asset.asset_tag or f'asset {s.asset_id}'}{f' ({tipo})' if tipo else ''} {_da_quanto(s.stato_dal, adesso)}"
                         + (" · preso in carico" if s.preso_in_carico_da else ""))
        if len(elenco) > MAX_RIGHE:
            righe.append(f"- e altri {len(elenco) - MAX_RIGHE}")
    guardia = stato_guardia(ora=adesso)
    if guardia.get("ferma"):
        righe.append(f"ATTENZIONE: i controlli sono fermi (ultimo giro {_ora(guardia.get('ultimo_giro'))}): lo stato può essere vecchio.")
    righe.append("Dettagli: Contatori IT › Asset critici.")
    return "\n".join(righe)


def risposta_checklist(adesso=None) -> str:
    from checklist_operativa.models import ChecklistImpostazioni, ChiusuraEvento, ChiusuraVoce

    adesso = adesso or timezone.now()
    cfg = ChecklistImpostazioni.carica()
    voci = list(ChiusuraVoce.objects.filter(evento__stato=ChiusuraEvento.STATO_APERTA, confermato=False,
                                            da_fare_il__isnull=False, da_fare_il__lte=timezone.localdate(adesso))
                .select_related("evento").order_by("da_fare_il", "entro_le", "ordine"))
    in_ritardo = [v for v in voci if v.scadenza(cfg) and v.scadenza(cfg) <= adesso]
    allarmi = [v for v in in_ritardo if v.allarme_il]
    if not in_ritardo:
        aperte = ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_APERTA).count()
        return (f"Checklist chiusura: nessuna voce in ritardo né in allarme ({aperte} chiusur{'a' if aperte == 1 else 'e'} aperte)."
                + (f" Oggi ancora da fare: {len(voci)}." if voci else ""))
    righe = [f"Checklist chiusura: {len(allarmi)} in ALLARME, {len(in_ritardo) - len(allarmi)} in ritardo."]
    for v in (allarmi + [x for x in in_ritardo if not x.allarme_il])[:MAX_RIGHE]:
        righe.append(f"- {'ALLARME ' if v.allarme_il else ''}«{v.evento.nome}» voce {v.ordine}: {v.descrizione[:120]} "
                     f"(entro {_ora(v.scadenza(cfg))}, {_da_quanto(v.scadenza(cfg), adesso).replace('da ', 'in ritardo da ')})")
    if len(in_ritardo) > MAX_RIGHE:
        righe.append(f"- e altre {len(in_ritardo) - MAX_RIGHE}")
    righe.append("Conferma nel portale: Checklist chiusura.")
    return "\n".join(righe)


ATTIVI_SOC = ("new", "open", "acknowledged", "in_progress")
GRAVITA = (("critical", "critici"), ("high", "alti"), ("warning", "attenzione"), ("medium", "medi"), ("low", "bassi"), ("info", "info"))


def risposta_soc(adesso=None) -> str:
    from django.db.models import Count

    from security.models import SecurityAlert, SecurityLetturaLog
    from security.services.letture import LETTURE, attiva

    adesso = adesso or timezone.now()
    per_gravita = dict(SecurityAlert.objects.filter(status__in=ATTIVI_SOC).values_list("severity").annotate(n=Count("id")))
    totale = sum(per_gravita.values())
    nuovi_24h = SecurityAlert.objects.filter(status__in=ATTIVI_SOC, created_at__gte=adesso - timedelta(hours=24)).count()
    righe = [f"SOC: {totale} alert aperti" + (f" ({nuovi_24h} nelle ultime 24 ore)" if totale else "") + "."]
    if totale:
        righe.append("Per gravità: " + ", ".join(f"{per_gravita[k]} {nome}" for k, nome in GRAVITA if per_gravita.get(k)) + ".")
    ferme = []
    for lettura in LETTURE:
        if not attiva(lettura):
            continue
        ultimo = (SecurityLetturaLog.objects.filter(codice=lettura.codice, finita_il__isnull=False)
                  .exclude(stato=SecurityLetturaLog.SPENTA).order_by("-finita_il", "-pk").first())
        if ultimo and ultimo.stato == SecurityLetturaLog.ERRORE:
            riuscito = (SecurityLetturaLog.objects.filter(codice=lettura.codice, stato__in=(SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE))
                        .order_by("-finita_il").values_list("finita_il", flat=True).first())
            ferme.append(f"- {lettura.nome}: ultimo giro non riuscito {_ora(ultimo.finita_il)}"
                         + (f", ultimo riuscito {_ora(riuscito)}" if riuscito else ", mai riuscita"))
    righe.append(f"Letture dei dati non riuscite: {len(ferme)}." if ferme else "Letture dei dati: tutte riuscite all'ultimo giro.")
    righe += ferme[:MAX_RIGHE]
    righe.append("Dettagli: Security Center (Segnalazioni, Fonti dei dati).")
    return "\n".join(righe)


CONTROLLI_BACKUP = (
    ("backup_full", "Backup completo del database"),
    ("backup_log", "Backup orari del log"),
    ("backup_offsite", "Copia fuori sede"),
    ("restore_drill", "Prova di ripristino"),
    ("db_integrity", "Integrità del database"),
    ("disk_space", "Spazio sui dischi"),
)
SEGNO = {"ok": "OK", "warn": "ATTENZIONE", "fail": "NON OK"}


def risposta_backup(adesso=None) -> str:
    from monitoring import health
    from monitoring.schedule_health import STATUS_FAILED, STATUS_LATE, schedule_rows

    adesso = adesso or timezone.now()
    righe = ["Backup e server:"]
    for nome, etichetta in CONTROLLI_BACKUP:
        try:
            esito = health._resolve_check(nome)().status
        except Exception:  # noqa: BLE001 - un controllo rotto non toglie la risposta
            logger.warning("Bot Telegram: controllo %s non leggibile", nome, exc_info=True)
            esito = ""
        righe.append(f"- {etichetta}: {SEGNO.get(esito, 'non verificato')}")
    try:
        from security.services.backup_center import FAIL, overview

        lavori = [j for j in overview(days=7, now=adesso)["jobs"] if j["runs"]]
        falliti = sum(1 for j in lavori if j["last_status"] == FAIL)
        fermi = sum(1 for j in lavori if j.get("fermo"))
        righe.append(f"- Veeam (7 giorni): {len(lavori)} job, ultimo esito fallito {falliti}, fermi {fermi}"
                     if lavori else "- Veeam: nessun report negli ultimi 7 giorni")
    except Exception:  # noqa: BLE001
        logger.warning("Bot Telegram: backup Veeam non leggibili", exc_info=True)
        righe.append("- Veeam: non leggibile")
    try:
        problemi = [r for r in schedule_rows(adesso) if r["status"] in (STATUS_LATE, STATUS_FAILED)]
        righe.append(f"- Lavori pianificati: {len(problemi)} in ritardo o in errore" if problemi
                     else "- Lavori pianificati: tutti in regola")
    except Exception:  # noqa: BLE001
        logger.warning("Bot Telegram: salute degli schedule non leggibile", exc_info=True)
    righe.append("Dettagli: Amministrazione › Centrale di comando.")
    return "\n".join(righe)


RISPOSTE = {"asset": risposta_asset, "checklist": risposta_checklist, "soc": risposta_soc, "backup": risposta_backup}
TESTO_MENU = "Cosa vuoi sapere? Tocca un pulsante. Le risposte hanno solo codici, stati e conteggi: il dettaglio è nel portale."


def rispondi(codice: str, adesso=None) -> str:
    funzione = RISPOSTE.get(codice)
    if not funzione:
        return TESTO_MENU
    try:
        return funzione(adesso)
    except Exception:  # noqa: BLE001
        logger.exception("Bot Telegram: risposta %s non costruita", codice)
        return "Non riesco a leggere questi dati adesso: guarda nel portale."


# ── Lettura dei messaggi ────────────────────────────────────────────────────

def _comando(testo: str) -> str:
    """«/asset@hubcn_bot ciao» → «asset»; testo senza «/» → ""."""
    testo = (testo or "").strip()
    if not testo.startswith("/"):
        return ""
    return testo[1:].split()[0].split("@")[0].lower() if len(testo) > 1 else ""


def _registra(codice: str, da: dict) -> None:
    from core.models import AuditLog

    try:
        nome = da.get("username") or da.get("first_name") or ""
        AuditLog.objects.create(azione="telegram_domanda", modulo="core", utente_display=f"Telegram {nome}"[:200],
                                dettaglio={"domanda": codice, "telegram_id": da.get("id")})
    except Exception:  # noqa: BLE001 - il registro non ferma la risposta
        logger.warning("Bot Telegram: domanda non registrata", exc_info=True)


def giro(adesso=None) -> dict:
    """Legge i messaggi nuovi e risponde. Ritorna i conteggi del giro."""
    from core.models import SiteConfig

    esito = {"letti": 0, "risposte": 0, "ignorati": 0}
    if not telegram.configurato() or not attivo():
        return {**esito, "saltato": "spento o non configurato"}
    adesso = adesso or timezone.now()
    offset = int(SiteConfig.get(CHIAVE_OFFSET, "0") or 0)
    ok, aggiornamenti, motivo = telegram.chiama("getUpdates", {"offset": offset, "limit": MAX_PER_GIRO, "timeout": 0,
                                                              "allowed_updates": ["message", "callback_query"]})
    if not ok:
        return {**esito, "errore": motivo}
    gruppo = str(settings.TELEGRAM_CHAT_ID)
    for agg in aggiornamenti or []:
        offset = max(offset, int(agg.get("update_id", 0)) + 1)
        esito["letti"] += 1
        domanda = agg.get("callback_query")
        messaggio = (domanda or {}).get("message") if domanda else agg.get("message")
        chat = str(((messaggio or {}).get("chat") or {}).get("id", ""))
        if not messaggio or chat != gruppo:
            esito["ignorati"] += 1
            continue
        if domanda:
            telegram.chiama("answerCallbackQuery", {"callback_query_id": domanda.get("id")})
            codice, da, quando = str(domanda.get("data") or ""), domanda.get("from") or {}, adesso
        else:
            codice, da = _comando(messaggio.get("text", "")), messaggio.get("from") or {}
            quando = datetime.fromtimestamp(int(messaggio.get("date") or 0), tz=dt_timezone.utc)
            if not codice or (codice not in RISPOSTE and codice not in COMANDI_MENU):
                esito["ignorati"] += 1
                continue
        if da.get("is_bot") or quando < adesso - timedelta(minutes=VECCHIA_DOPO_MINUTI):
            esito["ignorati"] += 1
            continue
        _registra(codice, da)
        telegram.invia(rispondi(codice, adesso), pulsanti=PULSANTI)
        esito["risposte"] += 1
    SiteConfig.set(CHIAVE_OFFSET, str(offset), "Bot Telegram: ultimo messaggio letto (+1)")
    return esito
