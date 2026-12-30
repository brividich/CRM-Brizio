"""Pagina «Asset critici»: sorveglianza con controlli incrociati, avvisi, storico e prova dell'allarme.

Consultazione con il permesso del modulo; ogni modifica richiede «Contatori - Gestione» ed è registrata
nell'audit (``log_action``) e nello storico della sorveglianza.
"""
from __future__ import annotations

from datetime import datetime

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action

from . import sorveglianza as sv
from .models import ControlloSNMP, DispositivoSNMP, EventoSorveglianza, SorveglianzaAsset
from .permessi import puo_gestire, richiede_gestione

CATEGORIE_SWITCH = (DispositivoSNMP.Categoria.RETE, DispositivoSNMP.Categoria.FIREWALL)


def _telegram_configurato() -> bool:
    from core.telegram import configurato

    return configurato()


def _telegram_domande() -> bool:
    from core.telegram_bot import attivo

    return attivo()


def _utente(request) -> str:
    return (request.user.get_username() if request.user.is_authenticated else "")[:150]


def _storico(s, request, testo):
    EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(),
                                      utente=_utente(request), testo=testo[:500])


def sorveglianza(request):
    cfg = sv.impostazioni()
    sorvegliati = list(SorveglianzaAsset.objects.select_related("asset", "switch", "ups").prefetch_related("controlli_snmp")
                       .order_by("asset__name"))
    ordine = {SorveglianzaAsset.Stato.GIU: 0, SorveglianzaAsset.Stato.ATTENZIONE: 1, SorveglianzaAsset.Stato.NUOVO: 2,
              SorveglianzaAsset.Stato.OK: 3}
    sorvegliati.sort(key=lambda s: (not s.attivo, ordine.get(s.stato, 9), s.asset.name.lower()))
    gestione = puo_gestire(request)
    barre = sv.storico_barre(sorvegliati)
    for s in sorvegliati:
        s.barre = barre.get(s.pk, {}).get("giorni", [])
        s.cadute_30 = barre.get(s.pk, {}).get("cadute", 0)
        s.ip_effettivo = sv.ip_di(s)
        s.disp_30 = sv.disponibilita(s, 30)
        s.controlli = sv.controlli_di(s.ultimo_esito or {})
        s.sugg = sv.suggerimento(s) if gestione else None
        s.azione = _azione_riga(s) if gestione else None
        s.cosa = sv.cosa_controllare(s) if s.azione and s.azione[0] == "cosa" else []
    vedi = request.GET.get("vedi", "")
    eventi = EventoSorveglianza.objects.select_related("sorveglianza__asset")
    if vedi != "tutto":
        eventi = eventi.exclude(tipo=EventoSorveglianza.Tipo.MODIFICA)
    tipi = dict(sv.tipi_scelta())
    scelti = sv.tipi_proposti(cfg)
    switch_mancanti = sv.switch_da_aggiungere() if gestione else []
    passi = sv.messa_a_punto(cfg, sorvegliati) if gestione else []
    fatti = sum(1 for p in passi if p["fatto"])
    return render(request, "contatori/sorveglianza.html", {
        "cfg": cfg, "sorvegliati": sorvegliati, "riepilogo": sv.riepilogo(), "guardia": sv.stato_guardia(cfg),
        "proposte": sv.proposte() if gestione else [], "switch_mancanti": switch_mancanti,
        "da_fare": sv.da_fare(cfg, sorvegliati, gestione=gestione, switch_mancanti=switch_mancanti),
        "passi": passi, "passi_fatti": fatti, "passi_pct": int(100 * fatti / len(passi)) if passi else 100,
        "prossimo": next((p for p in passi if not p["fatto"]), None),
        "eventi": eventi[:60], "vedi": vedi,
        "switch": DispositivoSNMP.objects.filter(categoria__in=CATEGORIE_SWITCH, attivo=True).order_by("nome"),
        "destinatari": sv.destinatari(cfg), "soglia_minuti": cfg.soglia * sv.INTERVALLO_MINUTI,
        "intervallo": sv.INTERVALLO_MINUTI, "guardia_minuti": sv.GUARDIA_MINUTI,
        "tipi": [(k, v, k in scelti) for k, v in tipi.items()], "tipi_scelti": ", ".join(tipi.get(k, k) for k in scelti),
        "mese_scorso": sv.mese_di("scorso")[0], "mese_corrente": sv.mese_di("corrente")[0],
        "ups": DispositivoSNMP.objects.filter(categoria=DispositivoSNMP.Categoria.UPS, attivo=True).order_by("nome"),
        "giorni_settimana": GIORNI, "confronti": ControlloSNMP.Confronto.choices, "teams": _endpoint_teams(),
        "telegram_configurato": _telegram_configurato(),
        "telegram_domande": _telegram_domande(),
        "prova": sv.ultima_prova(), "ha_mappa": sv.ha_mappa(),
    })


def _azione_riga(s):
    """(tipo, etichetta) del pulsante che serve su questa riga, o None."""
    S = SorveglianzaAsset.Stato
    if not s.attivo:
        return None
    if s.stato == S.GIU and not s.in_manutenzione:
        return ("cosa", "Cosa controllare")
    if s.stato == S.ATTENZIONE and not s.in_manutenzione:
        return ("cosa", "Perché?")
    if s.manutenzione_fino and s.in_manutenzione:
        return ("fine", "Termina ora")
    if not s.ip_effettivo and not (s.switch_id and s.porta_switch):
        return ("ip", "Completa l'IP")
    if not (s.switch_id and s.porta_switch) and not s.sugg:
        return ("switch", "Indica lo switch")
    return None


GIORNI = (("0", "lun"), ("1", "mar"), ("2", "mer"), ("3", "gio"), ("4", "ven"), ("5", "sab"), ("6", "dom"))


def _endpoint_teams():
    try:
        from automazioni.models import list_teams_flow_endpoints

        return list_teams_flow_endpoints(active_only=True)[0]
    except Exception:  # noqa: BLE001 - Automazioni non disponibile: niente Teams
        return []


def _ora(testo):
    try:
        return datetime.strptime((testo or "").strip(), "%H:%M").time()
    except ValueError:
        return None


def _salva_controlli(s, p) -> tuple[list[str], str]:
    """Righe ``ctl_etichetta/ctl_oid/ctl_confronto/ctl_valore`` del popup → ControlloSNMP. (descrizioni, errore)."""
    righe = list(zip(p.getlist("ctl_etichetta"), p.getlist("ctl_oid"), p.getlist("ctl_confronto"), p.getlist("ctl_valore")))
    nuovi = []
    validi = {k for k, _ in ControlloSNMP.Confronto.choices}
    for etichetta, oid, confronto, valore in righe:
        etichetta, oid, valore = etichetta.strip()[:60], oid.strip().lstrip(".")[:200], valore.strip()[:80]
        if not (etichetta or oid or valore):
            continue
        if not oid or not valore:
            return [], "ogni controllo SNMP in più vuole l'OID e il valore"
        if not all(c.isdigit() or c == "." for c in oid):
            return [], f"OID non valido: {oid}"
        confronto = confronto if confronto in validi else ControlloSNMP.Confronto.UGUALE
        if confronto != ControlloSNMP.Confronto.UGUALE:
            try:
                float(valore)
            except ValueError:
                return [], f"«{etichetta or oid}»: con «almeno» o «al massimo» il valore è un numero"
        nuovi.append(ControlloSNMP(sorveglianza=s, etichetta=etichetta or "Controllo SNMP", oid=oid, confronto=confronto,
                                   valore=valore, ordine=len(nuovi)))
    prima = [str(c) for c in s.controlli_snmp.all()]
    dopo = [str(c) for c in nuovi]
    if prima != dopo:
        s.controlli_snmp.all().delete()
        ControlloSNMP.objects.bulk_create(nuovi)
        return dopo, ""
    return None, ""


@require_POST
@richiede_gestione
def sorveglianza_aggiungi(request):
    from assets.models import Asset

    ids = [int(x) for x in request.POST.getlist("asset") if x.isdigit()]
    tag = (request.POST.get("asset_tag") or "").strip()
    if tag:
        trovato = Asset.objects.filter(asset_tag__iexact=tag).first()
        if trovato is None:
            messages.error(request, f"Nessun asset con codice «{tag}».")
            return redirect("contatori:sorveglianza")
        ids.append(trovato.pk)
    porta_tcp = request.POST.get("porta_tcp") or ""
    porta_tcp = int(porta_tcp) if porta_tcp.isdigit() and 0 < int(porta_tcp) < 65536 else None
    aggiunti = [sv.aggiungi(a, _utente(request), porta_tcp=porta_tcp) for a in Asset.objects.filter(pk__in=ids)]
    if aggiunti:
        log_action(request, "sorveglianza_asset_aggiunti", "contatori",
                   {"asset": [s.asset_id for s in aggiunti], "porta_tcp": porta_tcp})
        messages.success(request, f"{len(aggiunti)} asset sotto sorveglianza: il primo controllo parte entro {sv.INTERVALLO_MINUTI} minuti.")
    else:
        messages.warning(request, "Nessun asset scelto.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_modifica(request, pk):
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset"), pk=pk)
    campi = ("ip", "ping", "porta_tcp", "switch_id", "porta_switch", "soglia", "attivo", "note", "snapshot_url",
             "snapshot_utente", "ups_id", "manut_giorni", "manut_dalle", "manut_alle", "manut_motivo_ricorrente")
    prima = {k: getattr(s, k) for k in campi}
    p = request.POST
    s.ip = (p.get("ip") or "").strip()[:80]
    s.ping = p.get("ping") == "1"
    tcp = (p.get("porta_tcp") or "").strip()
    s.porta_tcp = int(tcp) if tcp.isdigit() and 0 < int(tcp) < 65536 else None
    sw = (p.get("switch") or "").strip()
    s.switch = DispositivoSNMP.objects.filter(pk=int(sw)).first() if sw.isdigit() else None
    s.porta_switch = (p.get("porta_switch") or "").strip()[:120]
    soglia = (p.get("soglia") or "").strip()
    s.soglia = min(30, max(1, int(soglia))) if soglia.isdigit() else None
    s.attivo = p.get("attivo") == "1"
    s.note = (p.get("note") or "").strip()[:255]
    url = (p.get("snapshot_url") or "").strip()[:300]
    if url and not url.lower().startswith(("http://", "https://")):
        messages.error(request, "L'indirizzo del fotogramma deve iniziare con http:// o https://.")
        return redirect("contatori:sorveglianza")
    if url != s.snapshot_url:
        s.immagine_hash, s.immagine_hash_dal, s.immagine_controllata_il = "", None, None
    s.snapshot_url = url
    s.snapshot_utente = (p.get("snapshot_utente") or "").strip()[:120] if url else ""
    password_cambiata = False
    if not url:
        password_cambiata = bool(s.snapshot_password)
        s.snapshot_password = ""
    elif p.get("snapshot_password"):
        s.snapshot_password, password_cambiata = p["snapshot_password"][:200], True
    ups = (p.get("ups") or "").strip()
    s.ups = DispositivoSNMP.objects.filter(pk=int(ups), categoria=DispositivoSNMP.Categoria.UPS).first() if ups.isdigit() else None
    s.manut_giorni = ",".join(g for g, _ in GIORNI if g in p.getlist("manut_giorni"))
    s.manut_dalle, s.manut_alle = _ora(p.get("manut_dalle")), _ora(p.get("manut_alle"))
    s.manut_motivo_ricorrente = (p.get("manut_motivo_ricorrente") or "").strip()[:120]
    if s.manut_giorni and (s.manut_dalle is None or s.manut_alle is None or s.manut_dalle == s.manut_alle):
        messages.error(request, "Per la manutenzione che si ripete servono i giorni, l'ora di inizio e quella di fine (diverse).")
        return redirect("contatori:sorveglianza")
    if not s.manut_giorni:
        s.manut_dalle = s.manut_alle = None
        s.manut_motivo_ricorrente = ""
    controlli, errore = _salva_controlli(s, p)
    if errore:
        messages.error(request, f"Non salvato: {errore}.")
        return redirect("contatori:sorveglianza")
    rete_cambiata = (prima["switch_id"], prima["porta_switch"]) != (s.switch_id, s.porta_switch)
    if rete_cambiata:
        s.porta_if_index = None
    if not s.attivo and prima["attivo"]:
        s.esito_in_corso, s.giri_esito = "", 0
    s.save()
    dopo = {k: getattr(s, k) for k in campi}
    cambi = {k.removesuffix("_id"): [str(prima[k] or ""), str(dopo[k] or "")] for k in campi if prima[k] != dopo[k]}
    if controlli is not None:
        cambi["controlli_snmp"] = controlli
    if password_cambiata:
        cambi["snapshot_password"] = ["***", "***"]   # mai la password nell'audit
    scritto = sv.scrivi_su_asset(s) if rete_cambiata else ""
    if cambi:
        log_action(request, "sorveglianza_asset_modificato", "contatori", {"cambi": cambi, "scheda_asset": scritto}, oggetto=s)
        _storico(s, request, "modificati: " + ", ".join(cambi) + (f"; {scritto}" if scritto else ""))
    messages.success(request, f"{s.asset.name}: salvato." + (f" Anche nella scheda asset: {scritto}." if scritto else ""))
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_togli(request, pk):
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset"), pk=pk)
    motivo = (request.POST.get("motivo") or "").strip()
    if not motivo:
        messages.error(request, "Scrivi perché togli l'asset dalla sorveglianza.")
        return redirect("contatori:sorveglianza")
    nome, asset_id = s.asset.name, s.asset_id
    log_action(request, "sorveglianza_asset_tolto", "contatori", {"asset": asset_id, "motivo": motivo[:300]})
    EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=_utente(request),
                                      testo=f"{nome}: tolto dalla sorveglianza · {motivo}"[:500])
    s.delete()
    messages.success(request, f"{nome} non è più sorvegliato.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_manutenzione(request, pk):
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset"), pk=pk)
    if request.POST.get("fine") == "1":
        s.manutenzione_fino, s.manutenzione_motivo = None, ""
        s.save(update_fields=["manutenzione_fino", "manutenzione_motivo", "aggiornato_il"])
        log_action(request, "sorveglianza_manutenzione_finita", "contatori", oggetto=s)
        EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MANUTENZIONE, inizio=timezone.now(),
                                          utente=_utente(request), testo="manutenzione finita: avvisi di nuovo attivi")
        messages.success(request, f"{s.asset.name}: avvisi di nuovo attivi.")
        return redirect("contatori:sorveglianza")
    motivo = (request.POST.get("motivo") or "").strip()[:255]
    try:
        fino = timezone.make_aware(datetime.fromisoformat(request.POST.get("fino") or ""))
    except ValueError:
        fino = None
    if not motivo or fino is None or fino <= timezone.now():
        messages.error(request, "Per la manutenzione servono il motivo e una fine futura.")
        return redirect("contatori:sorveglianza")
    s.manutenzione_fino, s.manutenzione_motivo = fino, motivo
    s.save(update_fields=["manutenzione_fino", "manutenzione_motivo", "aggiornato_il"])
    log_action(request, "sorveglianza_manutenzione", "contatori", {"fino": fino.isoformat(), "motivo": motivo}, oggetto=s)
    EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MANUTENZIONE, inizio=timezone.now(), fine=fino,
                                      utente=_utente(request), testo=f"in manutenzione: {motivo}")
    messages.success(request, f"{s.asset.name}: niente avvisi fino al {timezone.localtime(fino):%d/%m %H:%M}.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_controlla(request, pk):
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset", "switch"), pk=pk)
    _controlla_e_dimmi(request, s)
    return redirect("contatori:sorveglianza")


def _controlla_e_dimmi(request, s):
    esiti = sv.esegui_controlli(s)
    stato, motivo = sv.verdetto(dict(esiti))
    log_action(request, "sorveglianza_controllo_manuale", "contatori", {"esito": stato, "motivo": motivo}, oggetto=s)
    righe = " · ".join(f"{nome}: {'OK' if e['ok'] else ('NO' if e['ok'] is False else '—')}" for nome, e in sv.controlli_di(esiti))
    etichetta = dict(SorveglianzaAsset.Stato.choices).get(stato, "non valutabile")
    (messages.success if stato == SorveglianzaAsset.Stato.OK else messages.warning)(
        request, f"{s.asset.name}: {etichetta} ({motivo}). {righe}. Lo stato cambia solo con i giri automatici.")


@require_POST
@richiede_gestione
def sorveglianza_prova(request):
    s = None
    if (request.POST.get("pk") or "").isdigit():
        s = SorveglianzaAsset.objects.filter(pk=int(request.POST["pk"])).select_related("asset").first()
    if s is None and not SorveglianzaAsset.objects.exists():
        messages.error(request, "Metti almeno un asset sotto sorveglianza prima di provare l'allarme.")
        return redirect("contatori:sorveglianza")
    evento = sv.prova_allarme(_utente(request), s)
    log_action(request, "sorveglianza_prova_allarme", "contatori", {"avvisati": evento.avvisati}, oggetto=evento)
    if evento.avvisati:
        messages.success(request, f"Prova inviata: email a {evento.avvisati} destinatar{'io' if evento.avvisati == 1 else 'i'}, "
                                  "notifica nel portale e alert nel SOC (chiuso da solo). Controlla che siano arrivati.")
    else:
        messages.error(request, "Prova registrata ma nessuna email partita: imposta i destinatari qui sotto.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_impostazioni(request):
    cfg = sv.impostazioni()
    if request.POST.get("azione") == "prova_telegram":
        from core.telegram import configurato, invia

        if not configurato():
            messages.error(request, "Telegram non è configurato: servono TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID nel .env del server.")
        else:
            ok, motivo = invia("Prova di invio da NOVICROM HUB (Asset critici): se leggi questo messaggio il canale funziona.")
            log_action(request, "sorveglianza_prova_telegram", "contatori", {"ok": ok, "motivo": motivo})
            if ok:
                messages.success(request, "Messaggio di prova inviato su Telegram: controlla il gruppo.")
            else:
                messages.error(request, f"Telegram non ha accettato il messaggio ({motivo}). Controlla token, chat e l'uscita del firewall verso api.telegram.org.")
        return redirect(reverse("contatori:sorveglianza") + "#sv-telegram")
    campi = ("destinatari", "soglia", "avvisi_attivi", "ripeti_ore", "ticket_automatico", "tipi_proposti", "aggiungi_nuovi",
             "rapporto_mensile", "immagine_ogni_minuti", "immagine_ferma_minuti", "escalation_minuti", "escalation_destinatari",
             "teams_endpoint_id", "telegram_attivo", "prova_mensile", "prova_sollecito_ore", "istruzioni_semaforo")
    prima = {k: getattr(cfg, k) for k in campi}
    voci = [x.strip() for x in (request.POST.get("destinatari") or "").replace(";", ",").replace("\n", ",").split(",") if x.strip()]
    sbagliate = [x for x in voci if "@" not in x or " " in x]
    if sbagliate:
        messages.error(request, "Indirizzi non validi: " + ", ".join(sbagliate[:5]))
        return redirect("contatori:sorveglianza")
    cfg.destinatari = ", ".join(voci)
    secondo = [x.strip() for x in (request.POST.get("escalation_destinatari") or "").replace(";", ",").replace("\n", ",").split(",") if x.strip()]
    sbagliate = [x for x in secondo if "@" not in x or " " in x]
    if sbagliate:
        messages.error(request, "Indirizzi del secondo livello non validi: " + ", ".join(sbagliate[:5]))
        return redirect("contatori:sorveglianza")
    cfg.escalation_destinatari = ", ".join(secondo)

    def numero(nome, minimo, massimo, attuale):
        v = request.POST.get(nome) or ""
        return min(massimo, max(minimo, int(v))) if v.isdigit() else attuale

    cfg.immagine_ogni_minuti = numero("immagine_ogni_minuti", 2, 240, cfg.immagine_ogni_minuti)
    cfg.immagine_ferma_minuti = numero("immagine_ferma_minuti", 10, 1440, cfg.immagine_ferma_minuti)
    cfg.escalation_minuti = numero("escalation_minuti", 0, 1440, cfg.escalation_minuti)
    cfg.prova_sollecito_ore = numero("prova_sollecito_ore", 1, 168, cfg.prova_sollecito_ore)
    cfg.prova_mensile = request.POST.get("prova_mensile") == "1"
    cfg.telegram_attivo = request.POST.get("telegram_attivo") == "1"
    if "istruzioni_semaforo" in request.POST:
        cfg.istruzioni_semaforo = " ".join((request.POST.get("istruzioni_semaforo") or "").split())[:300]
    teams = (request.POST.get("teams_endpoint") or "").strip()
    cfg.teams_endpoint_id = next((e.pk for e in _endpoint_teams() if str(e.pk) == teams), None)
    soglia = request.POST.get("soglia") or ""
    cfg.soglia = min(30, max(1, int(soglia))) if soglia.isdigit() else cfg.soglia
    cfg.avvisi_attivi = request.POST.get("avvisi_attivi") == "1"
    ripeti = request.POST.get("ripeti_ore") or ""
    cfg.ripeti_ore = min(72, int(ripeti)) if ripeti.isdigit() else cfg.ripeti_ore
    cfg.ticket_automatico = request.POST.get("ticket_automatico") == "1"
    validi = {k for k, _ in sv.tipi_scelta()}
    tipi = [t for t in request.POST.getlist("tipi") if t in validi]
    cfg.tipi_proposti = ",".join(tipi) or "CCTV"
    nuovi = request.POST.get("aggiungi_nuovi") == "1"
    if nuovi and not cfg.aggiungi_nuovi:
        cfg.nuovi_dal = timezone.now()  # riacceso: entrano solo gli asset creati da adesso
    cfg.aggiungi_nuovi = nuovi
    cfg.rapporto_mensile = request.POST.get("rapporto_mensile") == "1"
    cfg.save(update_fields=[*(c.removesuffix("_id") for c in campi), "nuovi_dal"])
    dopo = {k: getattr(cfg, k) for k in campi}
    cambi = {k.removesuffix("_id"): [prima[k], dopo[k]] for k in campi if prima[k] != dopo[k]}
    from core import telegram_bot

    domande_prima, domande = telegram_bot.attivo(), request.POST.get("telegram_domande") == "1"
    if domande != domande_prima:
        telegram_bot.imposta_attivo(domande)
        cambi["telegram_domande"] = [domande_prima, domande]
    if cambi:
        log_action(request, "sorveglianza_impostazioni", "contatori", {"cambi": cambi})
        EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=_utente(request),
                                          testo="impostazioni: " + ", ".join(cambi))
    if cfg.escalation_minuti and not cfg.escalation_destinatari:
        messages.info(request, "Escalation senza destinatari del secondo livello: non partirà finché non li indichi.")
    messages.success(request, "Impostazioni della sorveglianza salvate.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_presa(request, pk):
    """«Me ne occupo»: ferma gli avvisi ripetuti della caduta fino al ripristino."""
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset"), pk=pk)
    if s.stato not in (SorveglianzaAsset.Stato.GIU, SorveglianzaAsset.Stato.ATTENZIONE):
        messages.warning(request, f"{s.asset.name} funziona: non c'è niente da prendere in carico.")
        return redirect("contatori:sorveglianza")
    nome = (request.user.get_full_name() or _utente(request)) if request.user.is_authenticated else _utente(request)
    sv.prendi_in_carico(s, nome)
    log_action(request, "sorveglianza_presa_in_carico", "contatori", {"stato": s.stato}, oggetto=s)
    messages.success(request, f"{s.asset.name}: te ne occupi tu. Gli avvisi ripetuti si fermano fino al ripristino.")
    return redirect("contatori:sorveglianza_mappa" if request.POST.get("torna") == "mappa" else "contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_ticket(request, pk):
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset", "ticket"), pk=pk)
    if s.ticket_id:
        messages.info(request, f"{s.asset.name}: c'è già il ticket {s.ticket.numero_ticket}.")
        return redirect("contatori:sorveglianza")
    if s.stato != SorveglianzaAsset.Stato.GIU:
        messages.warning(request, f"{s.asset.name} non è «Non raggiungibile»: il ticket si apre per una caduta in corso.")
        return redirect("contatori:sorveglianza")
    nome = (request.user.get_full_name() or _utente(request)) if request.user.is_authenticated else _utente(request)
    ticket = sv.apri_ticket(s, nome, django_user=request.user if request.user.is_authenticated else None)
    log_action(request, "sorveglianza_ticket_aperto", "contatori", {"ticket": ticket.numero_ticket}, oggetto=s)
    messages.success(request, f"{s.asset.name}: aperto il ticket {ticket.numero_ticket}. Si risolve da solo quando l'asset torna raggiungibile.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_suggerimento(request, pk):
    """Usa switch e porta trovati nel punto rete dell'asset o nella tabella MAC."""
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset", "switch"), pk=pk)
    prima = (s.switch_id, s.porta_switch)
    sug = sv.usa_suggerimento(s, _utente(request))
    if sug is None:
        messages.warning(request, f"{s.asset.name}: nessun suggerimento diverso da quello già impostato.")
        return redirect("contatori:sorveglianza")
    log_action(request, "sorveglianza_suggerimento_usato", "contatori",
               {"prima": list(prima), "switch": sug["switch"].pk, "porta": sug["porta"], "fonte": sug["fonte"]}, oggetto=s)
    messages.success(request, f"{s.asset.name}: switch {sug['switch'].nome}, porta {sug['porta']} (da {sug['fonte']}).")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_suggerimenti(request):
    """«Usa i suggerimenti» del riquadro Da fare: switch e porta per tutti gli asset che non li hanno."""
    fatti = sv.usa_tutti_i_suggerimenti(_utente(request))
    if not fatti:
        messages.info(request, "Nessun suggerimento da usare: switch e porta vanno indicati a mano in «Modifica».")
        return redirect("contatori:sorveglianza")
    log_action(request, "sorveglianza_suggerimenti_usati", "contatori",
               {"asset": [s.asset_id for s, _ in fatti], "switch": [sug["switch"].pk for _, sug in fatti]})
    elenco = ", ".join(f"{s.asset.name} → {sug['switch'].nome} {sug['porta']}" for s, sug in fatti[:5])
    messages.success(request, f"Switch e porta indicati per {len(fatti)} asset: {elenco}{'…' if len(fatti) > 5 else ''}.")
    return redirect("contatori:sorveglianza")


@richiede_gestione
def sorveglianza_fotogramma(request, pk):
    """Fotogramma di una telecamera, scaricato adesso e mostrato a richiesta (non si salva). Ogni visione finisce nel
    registro: storico dell'asset critico (chi e quando) e audit. Solo con la gestione degli asset critici."""
    from django.http import HttpResponse

    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset"), pk=pk)
    if request.GET.get("img") == "1":
        if not s.snapshot_url:
            return HttpResponse(status=404)
        try:
            dati = sv.jpeg_fotogramma(s.snapshot_url, s.snapshot_utente, s.snapshot_password or "")
        except Exception as exc:  # noqa: BLE001 - telecamera muta o indirizzo sbagliato
            return HttpResponse(f"Fotogramma non scaricato ({exc.__class__.__name__}).", status=502, content_type="text/plain; charset=utf-8")
        utente = (request.user.get_full_name() or _utente(request)) if request.user.is_authenticated else _utente(request)
        evento = sv.registra_visione_fotogramma(s, utente)
        log_action(request, "sorveglianza_fotogramma_visto", "contatori", {"asset": s.asset_id}, oggetto=evento)
        risposta = HttpResponse(dati, content_type="image/jpeg")
        risposta["Cache-Control"] = "no-store, private"
        return risposta
    visioni = list(s.eventi.filter(tipo=EventoSorveglianza.Tipo.FOTOGRAMMA).order_by("-inizio")[:30])
    return render(request, "contatori/sorveglianza_fotogramma.html", {"s": s, "visioni": visioni,
                                                                       "mostra": request.GET.get("mostra") == "1"})


@require_POST
@richiede_gestione
def sorveglianza_verifica(request, pk):
    """«Cosa controllare»: registra le verifiche fatte sul posto e poi, a scelta, prende in carico, apre il ticket o
    ricontrolla subito."""
    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset", "switch", "ticket"), pk=pk)
    fatti = [" ".join(x.split())[:200] for x in request.POST.getlist("fatto") if x.strip()][:12]
    nota = " ".join((request.POST.get("nota") or "").split())[:300]
    poi = request.POST.get("poi") or ""
    utente = (request.user.get_full_name() or _utente(request)) if request.user.is_authenticated else _utente(request)
    if fatti or nota:
        evento = sv.registra_verifica(s, utente, fatti, nota)
        log_action(request, "sorveglianza_verifica", "contatori", {"fatti": len(fatti), "poi": poi}, oggetto=evento)
    in_corso = s.stato in (SorveglianzaAsset.Stato.GIU, SorveglianzaAsset.Stato.ATTENZIONE)
    if poi == "occupo" and in_corso and not s.preso_in_carico_da:
        sv.prendi_in_carico(s, utente)
        log_action(request, "sorveglianza_presa_in_carico", "contatori", {"stato": s.stato}, oggetto=s)
        messages.success(request, f"{s.asset.name}: te ne occupi tu. Gli avvisi ripetuti si fermano fino al ripristino.")
    elif poi == "ticket" and s.stato == SorveglianzaAsset.Stato.GIU and not s.ticket_id:
        ticket = sv.apri_ticket(s, utente, django_user=request.user if request.user.is_authenticated else None)
        log_action(request, "sorveglianza_ticket_aperto", "contatori", {"ticket": ticket.numero_ticket}, oggetto=s)
        messages.success(request, f"{s.asset.name}: aperto il ticket {ticket.numero_ticket}; le verifiche sono nello storico.")
    elif poi == "ricontrolla":
        _controlla_e_dimmi(request, s)
    elif fatti or nota:
        messages.success(request, f"{s.asset.name}: verifiche salvate nello storico.")
    else:
        messages.info(request, "Niente da salvare: spunta quello che hai controllato o scrivi una nota.")
    return redirect("contatori:sorveglianza")


@require_POST
@richiede_gestione
def sorveglianza_switch_monitor(request):
    """Mette nel Monitor SNMP uno switch dell'inventario a cui sono collegati asset critici."""
    from assets.models import Asset

    sw = Asset.objects.filter(pk=int(request.POST.get("asset") or 0) if (request.POST.get("asset") or "").isdigit() else 0).first()
    if sw is None:
        messages.error(request, "Switch non trovato.")
        return redirect("contatori:sorveglianza")
    try:
        disp, collegati = sv.aggiungi_switch_al_monitor(sw, _utente(request))
    except ValueError as exc:
        messages.error(request, f"Non aggiunto: {exc}.")
        return redirect("contatori:sorveglianza")
    log_action(request, "sorveglianza_switch_nel_monitor", "contatori",
               {"switch_asset": sw.pk, "dispositivo": disp.pk, "host": disp.host, "collegati": collegati}, oggetto=disp)
    messages.success(request, f"{disp.nome} ({disp.host}) è nel Monitor SNMP"
                              f"{' come bozza: si verifica alla prima lettura SNMP' if not disp.verificato else ''}. "
                              f"{collegati} asset sorvegliat{'o' if collegati == 1 else 'i'} ora con la porta dello switch.")
    return redirect("contatori:sorveglianza")


def sorveglianza_rapporto(request):
    """PDF del rapporto di disponibilità del mese (?mese=AAAA-MM, «scorso» o «corrente»)."""
    from django.http import HttpResponse

    try:
        nome, pdf = sv.rapporto_pdf((request.GET.get("mese") or "scorso").strip())
    except ValueError:
        messages.error(request, "Mese non valido: usa il formato AAAA-MM.")
        return redirect("contatori:sorveglianza")
    log_action(request, "sorveglianza_rapporto_scaricato", "contatori", {"file": nome})
    risposta = HttpResponse(pdf, content_type="application/pdf")
    risposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    return risposta


def sorveglianza_semaforo(request):
    """Sola lettura per reception e sicurezza: verde funziona, rosso no. Si aggiorna da sola ogni minuto."""
    voci = sv.semaforo()
    return render(request, "contatori/sorveglianza_semaforo.html", {
        "voci": voci, "rossi": sum(1 for v in voci if v["colore"] == "rosso"),
        "gialli": sum(1 for v in voci if v["colore"] == "giallo"), "guardia": sv.stato_guardia(),
        "ora": timezone.localtime(), "schermo": request.GET.get("schermo") == "1", "ha_mappa": sv.ha_mappa(),
        "istruzioni": sv.impostazioni().istruzioni_semaforo,
    })


def sorveglianza_conferma(request, pk):
    """«Ho ricevuto la prova»: dal pulsante dell'email. GET mostra la conferma, POST la registra."""
    evento = get_object_or_404(EventoSorveglianza.objects.select_related("sorveglianza__asset"), pk=pk,
                               tipo=EventoSorveglianza.Tipo.PROVA)
    utente = (request.user.get_full_name() or _utente(request)) if request.user.is_authenticated else _utente(request)
    if request.method == "POST":
        if sv.conferma_prova(evento, utente[:120]):
            log_action(request, "sorveglianza_prova_confermata", "contatori", {"evento": evento.pk}, oggetto=evento)
            messages.success(request, "Grazie: la prova dell'allarme risulta ricevuta.")
        else:
            messages.info(request, "L'avevi già confermata.")
        return redirect("contatori:sorveglianza_conferma", pk=pk)
    gia = utente in [x.strip() for x in (evento.confermata_da or "").split(",")]
    return render(request, "contatori/sorveglianza_conferma.html", {"evento": evento, "gia": gia})


def sorveglianza_mappa(request):
    """Asset critici sulle planimetrie, colorati come nel Semaforo; clic sul punto = scheda a lato; livelli «Coni di
    visuale» e «Collegamenti agli switch». Si aggiorna da sola ogni minuto (in pausa mentre si disegna un cono)."""
    gestione = bool(puo_gestire(request))
    piante = sv.mappa(gestione=gestione)
    giu = {sw["id"]: sw for p in piante for sw in p["switch"] if sw["giu"]}
    return render(request, "contatori/sorveglianza_mappa.html", {
        "piante": piante, "rossi": sum(p["rossi"] for p in piante), "gialli": sum(p["gialli"] for p in piante),
        "punti_tot": sum(len(p["punti"]) for p in piante), "switch_giu": list(giu.values()), "ora": timezone.localtime(),
        "schermo": request.GET.get("schermo") == "1", "gestione": gestione,
        "dati_mappa": {"piante": piante, "gestione": gestione},
    })


@require_POST
@richiede_gestione
def sorveglianza_cono(request, pk):
    """Salva il cono di visuale disegnato sulla Mappa (JSON). Direzione vuota = togli il cono."""
    from django.http import JsonResponse

    s = get_object_or_404(SorveglianzaAsset.objects.select_related("asset"), pk=pk)
    prima = [s.cono_direzione, s.cono_apertura, s.cono_portata]
    try:
        sv.salva_cono(s, request.POST.get("direzione"), request.POST.get("apertura"), request.POST.get("portata"))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "errore": "Valori del cono non validi."}, status=400)
    dopo = [s.cono_direzione, s.cono_apertura, s.cono_portata]
    if prima != dopo:
        log_action(request, "sorveglianza_cono", "contatori", {"prima": prima, "dopo": dopo}, oggetto=s)
    return JsonResponse({"ok": True, "cono": {"dir": s.cono_direzione, "ap": s.cono_apertura, "port": s.cono_portata}
                         if s.cono_direzione is not None else None})
