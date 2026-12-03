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
from .permessi import richiede_gestione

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
    for s in sorvegliati:
        s.ip_effettivo = sv.ip_di(s)
        s.disp_30 = sv.disponibilita(s, 30)
        s.controlli = [(sv.ETICHETTE[k], s.ultimo_esito.get(k)) for k in ("ping", "tcp", "snmp", "porta")
                       if isinstance(s.ultimo_esito.get(k), dict)]
    vedi = request.GET.get("vedi", "")
    eventi = EventoSorveglianza.objects.select_related("sorveglianza__asset")
    if vedi != "tutto":
        eventi = eventi.exclude(tipo=EventoSorveglianza.Tipo.MODIFICA)
    return render(request, "contatori/sorveglianza.html", {
        "cfg": cfg, "sorvegliati": sorvegliati, "riepilogo": sv.riepilogo(), "guardia": sv.stato_guardia(cfg),
        "proposte": sv.proposte(), "eventi": eventi[:60], "vedi": vedi,
        "switch": DispositivoSNMP.objects.filter(categoria__in=CATEGORIE_SWITCH, attivo=True).order_by("nome"),
        "destinatari": sv.destinatari(cfg), "soglia_minuti": cfg.soglia * sv.INTERVALLO_MINUTI,
        "intervallo": sv.INTERVALLO_MINUTI, "guardia_minuti": sv.GUARDIA_MINUTI,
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
    prima = {"ip": s.ip, "ping": s.ping, "porta_tcp": s.porta_tcp, "switch": s.switch_id, "porta_switch": s.porta_switch,
             "soglia": s.soglia, "attivo": s.attivo, "note": s.note}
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
    if (prima["switch"], prima["porta_switch"]) != (s.switch_id, s.porta_switch):
        s.porta_if_index = None
    if not s.attivo and prima["attivo"]:
        s.esito_in_corso, s.giri_esito = "", 0
    s.save()
    dopo = {"ip": s.ip, "ping": s.ping, "porta_tcp": s.porta_tcp, "switch": s.switch_id, "porta_switch": s.porta_switch,
            "soglia": s.soglia, "attivo": s.attivo, "note": s.note}
    cambi = {k: [prima[k], dopo[k]] for k in dopo if prima[k] != dopo[k]}
    if cambi:
        log_action(request, "sorveglianza_asset_modificato", "contatori", {"cambi": cambi}, oggetto=s)
        _storico(s, request, "modificati: " + ", ".join(cambi))
    messages.success(request, f"{s.asset.name}: salvato.")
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
    righe = " · ".join(f"{sv.ETICHETTE[k]}: {'OK' if esiti[k]['ok'] else ('NO' if esiti[k]['ok'] is False else '—')}"
                       for k in ("ping", "tcp", "snmp", "porta") if isinstance(esiti.get(k), dict))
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
    prima = {"destinatari": cfg.destinatari, "soglia": cfg.soglia, "avvisi_attivi": cfg.avvisi_attivi}
    voci = [x.strip() for x in (request.POST.get("destinatari") or "").replace(";", ",").replace("\n", ",").split(",") if x.strip()]
    sbagliate = [x for x in voci if "@" not in x or " " in x]
    if sbagliate:
        messages.error(request, "Indirizzi non validi: " + ", ".join(sbagliate[:5]))
        return redirect("contatori:sorveglianza")
    cfg.destinatari = ", ".join(voci)
    soglia = request.POST.get("soglia") or ""
    cfg.soglia = min(30, max(1, int(soglia))) if soglia.isdigit() else cfg.soglia
    cfg.avvisi_attivi = request.POST.get("avvisi_attivi") == "1"
    cfg.save(update_fields=["destinatari", "soglia", "avvisi_attivi"])
    dopo = {"destinatari": cfg.destinatari, "soglia": cfg.soglia, "avvisi_attivi": cfg.avvisi_attivi}
    cambi = {k: [prima[k], dopo[k]] for k in dopo if prima[k] != dopo[k]}
    if cambi:
        log_action(request, "sorveglianza_impostazioni", "contatori", {"cambi": cambi})
        EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.MODIFICA, inizio=timezone.now(), utente=_utente(request),
                                          testo="impostazioni: " + ", ".join(cambi))
    messages.success(request, "Impostazioni della sorveglianza salvate.")
    return redirect("contatori:sorveglianza")
