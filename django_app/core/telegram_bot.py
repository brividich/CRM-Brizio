"""Domande preimpostate al bot Telegram: si scrive /menu nel gruppo, si tocca un pulsante, arriva la risposta.

Il task ``core.tasks.run_telegram_domande`` (schedule ``core_telegram_domande``, ogni minuto) chiede a Telegram i
messaggi nuovi (``getUpdates``, niente webhook: nessuna pagina del portale si apre da internet) e risponde solo:

- nel gruppo del .env (``TELEGRAM_CHAT_ID``): chat private e altri gruppi vengono ignorati, senza risposta;
- se l'interruttore «Risposte alle domande nel gruppo» (Asset critici › Impostazioni) è acceso, spento di serie;
- in sola lettura: nessuna risposta cambia qualcosa nel portale.

Le risposte escono dall'azienda come gli avvisi: voci, codici, orari e stati, mai IP, account o nomi di persone; il
resto è nel portale. Ogni domanda resta nel registro attività (azione ``telegram_domanda``).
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
    ("asset", "🖥️ Asset critici", "Asset critici: stato e cadute delle ultime 24 ore"),
    ("checklist", "📋 Checklist", "Checklist chiusura: fatte, da fare, in ritardo"),
    ("soc", "🛡️ SOC", "Alert SOC aperti e letture dei dati"),
    ("backup", "💾 Backup e server", "Backup e lavori del server"),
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


def _ora(dt, adesso=None) -> str:
    """«14:32» se è oggi, «29/12 14:32» se no."""
    if not dt:
        return "-"
    locale = timezone.localtime(dt)
    if adesso is not None and locale.date() == timezone.localtime(adesso).date():
        return f"{locale:%H:%M}"
    return f"{locale:%d/%m %H:%M}"


def _da_quanto(dt, adesso) -> str:
    if not dt:
        return ""
    minuti = max(0, int((adesso - dt).total_seconds() // 60))
    if minuti < 60:
        return f"da {minuti} min"
    if minuti < 48 * 60:
        return f"da {minuti // 60} h {minuti % 60:02d} min" if minuti % 60 else f"da {minuti // 60} h"
    return f"da {minuti // 1440} giorni"


def _durata(da, a) -> str:
    return _da_quanto(da, a).removeprefix("da ")


def _barra(fatte: int, totali: int, larghezza: int = 10) -> str:
    piene = round(fatte * larghezza / totali) if totali else 0
    return "▰" * piene + "▱" * (larghezza - piene)


def _breve(testo, n: int = 90) -> str:
    testo = " ".join(str(testo or "").split())
    return testo if len(testo) <= n else testo[: n - 1] + "…"


# ── Risposte ────────────────────────────────────────────────────────────────
# Testo semplice con **grassetto**: ``core.telegram.invia(formato=True)`` lo trasforma in HTML di Telegram.

def _riga_asset(s) -> str:
    nome = _breve(s.asset.name, 40)
    return f"**{s.asset.asset_tag or f'asset {s.asset_id}'}**{f' {nome}' if nome else ''}"


def risposta_asset(adesso=None) -> str:
    from django.db.models import Max

    from contatori.models import EventoSorveglianza, SorveglianzaAsset
    from contatori.sorveglianza import stato_guardia

    adesso = adesso or timezone.now()
    S = SorveglianzaAsset.Stato
    giu, attenzione, manutenzione, ok, altri = [], [], [], 0, 0
    sorvegliati = list(SorveglianzaAsset.objects.filter(attivo=True).select_related("asset", "ticket"))
    for s in sorvegliati:
        if s.in_manutenzione:
            manutenzione.append(s)
        elif s.stato == S.GIU:
            giu.append(s)
        elif s.stato == S.ATTENZIONE:
            attenzione.append(s)
        elif s.stato == S.OK:
            ok += 1
        else:
            altri += 1
    if not sorvegliati:
        return "🖥️ **Asset critici**\nNessun asset sorvegliato."
    righe = [f"🖥️ **Asset critici** · {len(sorvegliati)} sorvegliati",
             " · ".join(x for x in (f"🟢 {ok} ok", f"🔴 {len(giu)} giù", f"🟠 {len(attenzione)} attenzione",
                                    f"🔧 {len(manutenzione)} manutenzione" if manutenzione else "",
                                    f"⚪ {altri} da verificare" if altri else "") if x)]
    for titolo, segno, elenco in (("Non raggiungibili", "🔴", giu), ("In attenzione", "🟠", attenzione)):
        if not elenco:
            continue
        righe.append(f"\n{segno} **{titolo}**")
        for s in sorted(elenco, key=lambda x: x.stato_dal or adesso)[:MAX_RIGHE]:
            righe.append(f"• {_riga_asset(s)}\n   {_da_quanto(s.stato_dal, adesso)} (dalle {_ora(s.stato_dal, adesso)})"
                         + (" · 👤 preso in carico" if s.preso_in_carico_da else " · ❗ nessuno se ne occupa")
                         + (f" · 🎫 #{s.ticket_id}" if s.ticket_id else ""))
        if len(elenco) > MAX_RIGHE:
            righe.append(f"• … e altri {len(elenco) - MAX_RIGHE}")
    if manutenzione:
        righe.append("\n🔧 **In manutenzione**")
        for s in manutenzione[:MAX_RIGHE]:
            fino = f"fino a {_ora(s.manutenzione_fino, adesso)}" if s.manutenzione_fino and s.manutenzione_fino > adesso else "finestra ricorrente"
            righe.append(f"• {_riga_asset(s)} · {fino}")
    eventi = list(EventoSorveglianza.objects.filter(tipo__in=(EventoSorveglianza.Tipo.GIU, EventoSorveglianza.Tipo.ATTENZIONE),
                                                    inizio__gte=adesso - timedelta(hours=24))
                  .select_related("sorveglianza__asset").order_by("-inizio")[:MAX_RIGHE + 1])
    righe.append("\n🕘 **Ultime 24 ore**")
    if eventi:
        for e in eventi[:MAX_RIGHE]:
            cosa = "giù" if e.tipo == EventoSorveglianza.Tipo.GIU else "in attenzione"
            esito = (f"✅ tornato ok alle {timezone.localtime(e.fine):%H:%M} ({_durata(e.inizio, e.fine)})" if e.fine
                     else f"⏳ ancora in corso ({_durata(e.inizio, adesso)})")
            righe.append(f"• {_ora(e.inizio, adesso)} {_riga_asset(e.sorveglianza) if e.sorveglianza else 'asset'} {cosa}\n   {esito}")
        if len(eventi) > MAX_RIGHE:
            righe.append("• … e altri prima")
    else:
        righe.append("Nessuna caduta ✅")
    guardia = stato_guardia(ora=adesso)
    if guardia.get("ferma"):
        righe.append(f"\n⚠️ **Controlli fermi** (ultimo giro {_ora(guardia.get('ultimo_giro'), adesso)}): lo stato può essere vecchio.")
    else:
        ultimo = SorveglianzaAsset.objects.filter(attivo=True).aggregate(m=Max("ultimo_controllo"))["m"]
        righe.append(f"\nUltimo controllo: {_ora(ultimo, adesso)}")
    righe.append("👉 Contatori IT › Asset critici")
    return "\n".join(righe)


def _periodo(evento) -> str:
    if evento.data_fine and evento.data_fine != evento.data_inizio:
        return f"dal {evento.data_inizio:%d/%m} al {evento.data_fine:%d/%m}"
    return f"del {evento.data_inizio:%d/%m}"


def risposta_checklist(adesso=None) -> str:
    from checklist_operativa.models import ChecklistImpostazioni, ChiusuraEvento, Riaccensione

    adesso = adesso or timezone.now()
    cfg = ChecklistImpostazioni.carica()
    eventi = list(ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_APERTA).order_by("data_inizio", "pk")[:3])
    righe = ["📋 **Checklist chiusura**"]
    if not eventi:
        ultima = ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_CHIUSA).order_by("-data_inizio", "-pk").first()
        righe.append("Nessuna chiusura aperta ✅")
        if ultima:
            righe.append(f"Ultima: **{ultima.nome}** {_periodo(ultima)}"
                         + (f", completata il {_ora(ultima.completata_il)}" if ultima.completata_il else ""))
    for evento in eventi:
        voci = list(evento.voci.all().order_by("ordine", "pk"))
        fatte = [v for v in voci if v.confermato]
        da_fare = [v for v in voci if not v.confermato]
        perc = round(len(fatte) * 100 / len(voci)) if voci else 0
        righe += ["", f"**{evento.nome}** · {_periodo(evento)}", f"{_barra(len(fatte), len(voci))} {len(fatte)}/{len(voci)} fatte ({perc}%)"]
        if da_fare:
            ritardi = sum(1 for v in da_fare if v.in_ritardo(adesso, cfg))
            righe.append(f"\n⏳ **Da fare** ({len(da_fare)}{f', {ritardi} in ritardo' if ritardi else ''})")
            for v in sorted(da_fare, key=lambda x: (x.scadenza(cfg) is None, x.scadenza(cfg) or adesso, x.ordine))[:MAX_RIGHE]:
                limite = v.scadenza(cfg)
                if limite and limite <= adesso:
                    stato = f"{'🚨 ALLARME' if v.allarme_il else '🔴'} in ritardo {_da_quanto(limite, adesso)} (entro {_ora(limite, adesso)})"
                elif limite:
                    stato = f"🕒 entro {_ora(limite, adesso)}"
                else:
                    stato = "senza data"
                righe.append(f"• {_breve(v.descrizione)}\n   {stato}")
            if len(da_fare) > MAX_RIGHE:
                righe.append(f"• … e altre {len(da_fare) - MAX_RIGHE}")
        else:
            righe.append("Tutte le voci sono fatte ✅")
        if fatte:
            righe.append("\n✅ **Fatte** (le ultime)")
            for v in sorted(fatte, key=lambda x: x.confermato_il or adesso, reverse=True)[:MAX_RIGHE]:
                come = {v.ESITO_NON_SERVE: " · non serviva", v.ESITO_AL_POSTO: " · da un collega"}.get(v.esito, "")
                righe.append(f"• {_ora(v.confermato_il, adesso)} {_breve(v.descrizione)}{come}")
            if len(fatte) > MAX_RIGHE:
                righe.append(f"• … e altre {len(fatte) - MAX_RIGHE} prima")
    riaccensioni = [r for r in Riaccensione.objects.filter(fatta=False).select_related("voce__evento")
                    .order_by("entro_il", "pk")[:200] if r.aperta]
    if riaccensioni:
        righe.append(f"\n🔁 **Da riaccendere al rientro** ({len(riaccensioni)})")
        for r in sorted(riaccensioni, key=lambda x: (x.limite is None, x.limite or adesso))[:MAX_RIGHE]:
            limite = r.limite
            quando = (f"🔴 in ritardo, entro {_ora(limite, adesso)}" if limite and limite <= adesso
                      else f"🕒 entro {_ora(limite, adesso)}" if limite else "senza data")
            righe.append(f"• {_breve(r.titolo)}\n   {quando}"
                         + (" · da verificare se è stata spenta" if r.stato == r.STATO_DA_VERIFICARE else ""))
    righe.append("\n👉 Conferma nel portale: Checklist chiusura")
    return "\n".join(righe)


ATTIVI_SOC = ("new", "open", "acknowledged", "in_progress")
GRAVITA = (("critical", "critici", "🔴"), ("high", "alti", "🟠"), ("warning", "attenzione", "🟡"), ("medium", "medi", "🟡"),
           ("low", "bassi", "🔵"), ("info", "info", "⚪"))
STATO_SOC = {"new": "nuovo", "open": "aperto", "acknowledged": "visto", "in_progress": "in lavorazione"}


def risposta_soc(adesso=None) -> str:
    from django.db.models import Case, Count, IntegerField, Value, When

    from security.models import SecurityAlert, SecurityLetturaLog
    from security.services.letture import LETTURE, attiva

    adesso = adesso or timezone.now()
    giorno_fa = adesso - timedelta(hours=24)
    aperti = SecurityAlert.objects.filter(status__in=ATTIVI_SOC)
    per_gravita = dict(aperti.values_list("severity").annotate(n=Count("id")).order_by())
    totale = sum(per_gravita.values())
    nuovi_24h = SecurityAlert.objects.filter(created_at__gte=giorno_fa).count()
    chiusi_24h = SecurityAlert.objects.filter(closed_at__gte=giorno_fa).count()
    righe = ["🛡️ **SOC**", f"**{totale} alert aperti** · ultime 24 ore: {nuovi_24h} nuovi, {chiusi_24h} chiusi"]
    icone = {k: i for k, _, i in GRAVITA}
    if totale:
        righe.append(" · ".join(f"{i} {per_gravita[k]} {nome}" for k, nome, i in GRAVITA if per_gravita.get(k)))
        peso = Case(*[When(severity=k, then=Value(n)) for n, (k, _, _) in enumerate(GRAVITA)], default=Value(len(GRAVITA)),
                    output_field=IntegerField())
        righe.append("\n⚠️ **I più gravi**")
        for a in aperti.select_related("source").annotate(peso=peso).order_by("peso", "-created_at")[:10]:
            righe.append(f"• {icone.get(a.severity, '⚪')} {_breve(a.title, 100)}\n   {getattr(a.source, 'name', '') or 'fonte'}"
                         f" · {_ora(a.created_at, adesso)} · {STATO_SOC.get(a.status, a.status)}")
        if totale > 10:
            righe.append(f"• … e altri {totale - 10}")
    ferme, riuscite, ultimo_ok = [], 0, None
    for lettura in LETTURE:
        if not attiva(lettura):
            continue
        ultimo = (SecurityLetturaLog.objects.filter(codice=lettura.codice, finita_il__isnull=False)
                  .exclude(stato=SecurityLetturaLog.SPENTA).order_by("-finita_il", "-pk").first())
        if ultimo and ultimo.stato == SecurityLetturaLog.ERRORE:
            riuscito = (SecurityLetturaLog.objects.filter(codice=lettura.codice, stato__in=(SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE))
                        .order_by("-finita_il").values_list("finita_il", flat=True).first())
            ferme.append(f"• ❌ {lettura.nome}: non riuscita alle {_ora(ultimo.finita_il, adesso)}"
                         + (f", ultima riuscita {_ora(riuscito, adesso)}" if riuscito else ", mai riuscita"))
        elif ultimo:
            riuscite += 1
            ultimo_ok = max(ultimo_ok, ultimo.finita_il) if ultimo_ok else ultimo.finita_il
    righe.append(f"\n📡 **Letture dei dati**: ✅ {riuscite} riuscite" + (f", ❌ {len(ferme)} in errore" if ferme else "")
                 + (f" · ultima {_ora(ultimo_ok, adesso)}" if ultimo_ok else ""))
    righe += ferme[:MAX_RIGHE]
    righe.append("\n👉 Security Center › Segnalazioni")
    return "\n".join(righe)


SEGNO = {"ok": "✅", "warn": "⚠️", "fail": "❌", "skipped": "➖"}


def risposta_backup(adesso=None) -> str:
    from monitoring import health
    from monitoring.digest import build_backup_digest
    from monitoring.schedule_health import STATUS_FAILED, STATUS_LATE, schedule_rows

    adesso = adesso or timezone.now()
    righe = ["💾 **Backup e server**", ""]
    try:
        for r in build_backup_digest()["rows"]:
            righe.append(f"{SEGNO.get(r['status'], '➖')} **{r['label']}**: {_breve(r['text'], 140)}")
    except Exception:  # noqa: BLE001 - una fonte rotta non toglie la risposta
        logger.warning("Bot Telegram: riepilogo backup non leggibile", exc_info=True)
        righe.append("➖ **Backup del portale**: non leggibile")
    try:
        disco = health._resolve_check("disk_space")()
        righe.append(f"{SEGNO.get(disco.status, '➖')} **Spazio sui dischi**" + (f": {_breve(disco.message, 140)}" if disco.message else ""))
    except Exception:  # noqa: BLE001
        logger.warning("Bot Telegram: controllo dischi non leggibile", exc_info=True)
        righe.append("➖ **Spazio sui dischi**: non verificato")
    try:
        from security.services.backup_center import FAIL, overview

        lavori = [j for j in overview(days=7, now=adesso)["jobs"] if j["runs"]]
        if lavori:
            falliti = sum(1 for j in lavori if j["last_status"] == FAIL)
            fermi = sum(1 for j in lavori if j.get("fermo"))
            righe.append(f"\n🗄️ **Veeam** (7 giorni): {len(lavori)} job" + (f", ❌ {falliti} falliti" if falliti else "")
                         + (f", ⏸️ {fermi} fermi" if fermi else "") + ("" if falliti or fermi else " ✅"))
            for j in lavori[:MAX_RIGHE]:
                segno = "❌" if j["last_status"] == FAIL else "⏸️" if j.get("fermo") else "✅"
                righe.append(f"{segno} {_breve(j['name'], 50)}: {_ora(j['last_at'], adesso)} · {j['ok']}/{j['runs']} riusciti"
                             + (f" · ultimo ok {_ora(j['last_ok'], adesso)}" if j["last_status"] == FAIL and j.get("last_ok") else "")
                             + (f" · fermo da {j['giorni_fermo']} giorni" if j.get("fermo") and j.get("giorni_fermo") else ""))
        else:
            righe.append("\n🗄️ **Veeam**: nessun report negli ultimi 7 giorni")
    except Exception:  # noqa: BLE001
        logger.warning("Bot Telegram: backup Veeam non leggibili", exc_info=True)
        righe.append("\n🗄️ **Veeam**: non leggibile")
    try:
        problemi = [r for r in schedule_rows(adesso) if r["status"] in (STATUS_LATE, STATUS_FAILED)]
        if problemi:
            righe.append(f"\n⏰ **Lavori pianificati**: {len(problemi)} da guardare")
            righe += [f"{'❌' if r['status'] == STATUS_FAILED else '🕒'} {r['name']}"
                      + (f" ({r['cadence']})" if r.get("cadence") else "") for r in problemi[:MAX_RIGHE]]
        else:
            righe.append("\n⏰ **Lavori pianificati**: tutti in regola ✅")
    except Exception:  # noqa: BLE001
        logger.warning("Bot Telegram: salute degli schedule non leggibile", exc_info=True)
    righe.append("\n👉 Amministrazione › Centrale di comando")
    return "\n".join(righe)


RISPOSTE = {"asset": risposta_asset, "checklist": risposta_checklist, "soc": risposta_soc, "backup": risposta_backup}
TESTO_MENU = "🤖 **Cosa vuoi sapere?**\nTocca un pulsante. Nelle risposte niente nomi di persone né indirizzi IP: il resto è nel portale."


def rispondi(codice: str, adesso=None) -> str:
    funzione = RISPOSTE.get(codice)
    if not funzione:
        return TESTO_MENU
    try:
        return funzione(adesso)
    except Exception:  # noqa: BLE001
        logger.exception("Bot Telegram: risposta %s non costruita", codice)
        return "⚠️ Non riesco a leggere questi dati adesso: guarda nel portale."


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
        telegram.invia(rispondi(codice, adesso), pulsanti=PULSANTI, formato=True)
        esito["risposte"] += 1
    SiteConfig.set(CHIAVE_OFFSET, str(offset), "Bot Telegram: ultimo messaggio letto (+1)")
    return esito
