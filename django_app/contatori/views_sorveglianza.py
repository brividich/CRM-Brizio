"""Pagina «Asset critici»: sorveglianza con controlli incrociati, avvisi, storico e prova dell'allarme.

Consultazione con il permesso del modulo; ogni modifica richiede «Contatori - Gestione» ed è registrata
nell'audit (``log_action``) e nello storico della sorveglianza.
"""
from __future__ import annotations

from datetime import datetime

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action

from . import sorveglianza as sv
from .models import DispositivoSNMP, EventoSorveglianza, SorveglianzaAsset
from .permessi import puo_gestire, richiede_gestione

CATEGORIE_SWITCH = (DispositivoSNMP.Categoria.RETE, DispositivoSNMP.Categoria.FIREWALL)


def _utente(request) -> str:
    return (request.user.get_username() if request.user.is_authenticated else "")[:150]


def _storico(s, request, testo):
    EventoSorveglianza.objects.create(sorveglianza=s, tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(),
                                      utente=_utente(request), testo=testo[:500])


def sorveglianza(request):
    cfg = sv.impostazioni()
    sorvegliati = list(SorveglianzaAsset.objects.select_related("asset", "switch").order_by("asset__name"))
    ordine = {SorveglianzaAsset.Stato.GIU: 0, SorveglianzaAsset.Stato.ATTENZIONE: 1, SorveglianzaAsset.Stato.NUOVO: 2,
              SorveglianzaAsset.Stato.OK: 3}
    sorvegliati.sort(key=lambda s: (not s.attivo, ordine.get(s.stato, 9), s.asset.name.lower()))
    gestione = puo_gestire(request)
    for s in sorvegliati:
        s.ip_effettivo = sv.ip_di(s)
        s.disp_30 = sv.disponibilita(s, 30)
        s.controlli = sv.controlli_di(s.ultimo_esito or {})
        s.sugg = sv.suggerimento(s) if gestione else None
    vedi = request.GET.get("vedi", "")
    eventi = EventoSorveglianza.objects.select_related("sorveglianza__asset")
    if vedi != "tutto":
        eventi = eventi.exclude(tipo=EventoSorveglianza.Tipo.MODIFICA)
    tipi = dict(sv.tipi_scelta())
    scelti = sv.tipi_proposti(cfg)
    return render(request, "contatori/sorveglianza.html", {
        "cfg": cfg, "sorvegliati": sorvegliati, "riepilogo": sv.riepilogo(), "guardia": sv.stato_guardia(cfg),
        "proposte": sv.proposte() if gestione else [], "switch_mancanti": sv.switch_da_aggiungere() if gestione else [],
        "eventi": eventi[:60], "vedi": vedi,
        "switch": DispositivoSNMP.objects.filter(categoria__in=CATEGORIE_SWITCH, attivo=True).order_by("nome"),
        "destinatari": sv.destinatari(cfg), "soglia_minuti": cfg.soglia * sv.INTERVALLO_MINUTI,
        "intervallo": sv.INTERVALLO_MINUTI, "guardia_minuti": sv.GUARDIA_MINUTI,
        "tipi": [(k, v, k in scelti) for k, v in tipi.items()], "tipi_scelti": ", ".join(tipi.get(k, k) for k in scelti),
        "mese_scorso": sv.mese_di("scorso")[0], "mese_corrente": sv.mese_di("corrente")[0],
    })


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
    campi = ("ip", "ping", "porta_tcp", "switch_id", "porta_switch", "soglia", "attivo", "note",
             "oid_extra", "oid_extra_atteso", "oid_extra_etichetta")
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
    s.oid_extra = (p.get("oid_extra") or "").strip().lstrip(".")[:200]
    s.oid_extra_atteso = (p.get("oid_extra_atteso") or "").strip()[:80]
    s.oid_extra_etichetta = (p.get("oid_extra_etichetta") or "").strip()[:60]
    if s.oid_extra and not s.oid_extra_atteso:
        messages.error(request, "Per il controllo SNMP in più servono l'OID e il valore atteso.")
        return redirect("contatori:sorveglianza")
    rete_cambiata = (prima["switch_id"], prima["porta_switch"]) != (s.switch_id, s.porta_switch)
    if rete_cambiata:
        s.porta_if_index = None
    if not s.attivo and prima["attivo"]:
        s.esito_in_corso, s.giri_esito = "", 0
    s.save()
    dopo = {k: getattr(s, k) for k in campi}
    cambi = {k.removesuffix("_id"): [prima[k], dopo[k]] for k in campi if prima[k] != dopo[k]}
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
    esiti = sv.esegui_controlli(s)
    stato, motivo = sv.verdetto(dict(esiti))
    log_action(request, "sorveglianza_controllo_manuale", "contatori", {"esito": stato, "motivo": motivo}, oggetto=s)
    righe = " · ".join(f"{nome}: {'OK' if e['ok'] else ('NO' if e['ok'] is False else '—')}" for nome, e in sv.controlli_di(esiti))
    etichetta = dict(SorveglianzaAsset.Stato.choices).get(stato, "non valutabile")
    (messages.success if stato == SorveglianzaAsset.Stato.OK else messages.warning)(
        request, f"{s.asset.name}: {etichetta} ({motivo}). {righe}. Lo stato cambia solo con i giri automatici.")
    return redirect("contatori:sorveglianza")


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
    campi = ("destinatari", "soglia", "avvisi_attivi", "ripeti_ore", "ticket_automatico", "tipi_proposti", "aggiungi_nuovi",
             "rapporto_mensile")
    prima = {k: getattr(cfg, k) for k in campi}
    voci = [x.strip() for x in (request.POST.get("destinatari") or "").replace(";", ",").replace("\n", ",").split(",") if x.strip()]
    sbagliate = [x for x in voci if "@" not in x or " " in x]
    if sbagliate:
        messages.error(request, "Indirizzi non validi: " + ", ".join(sbagliate[:5]))
        return redirect("contatori:sorveglianza")
    cfg.destinatari = ", ".join(voci)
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
    cfg.save(update_fields=[*campi, "nuovi_dal"])
    dopo = {k: getattr(cfg, k) for k in campi}
    cambi = {k: [prima[k], dopo[k]] for k in campi if prima[k] != dopo[k]}
    if cambi:
        log_action(request, "sorveglianza_impostazioni", "contatori", {"cambi": cambi})
        EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=_utente(request),
                                          testo="impostazioni: " + ", ".join(cambi))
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
    return redirect("contatori:sorveglianza")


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
        "ora": timezone.localtime(),
    })
