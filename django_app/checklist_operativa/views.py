from __future__ import annotations

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.acl_v2 import request_has_permission_code
from core.audit import log_action
from core.legacy_models import AnagraficaDipendente
from core.legacy_utils import get_legacy_user, is_legacy_admin
from core.permessi.impostazioni import impostazioni_o

from .acl_bootstrap import PERM_CONFIGURAZIONE_MANAGE
from .forms import (
    ChecklistTaskTemplateForm,
    ChiusuraEventoForm,
    ChiusuraMailForm,
    ChiusuraPropostaDecisioneForm,
    ChiusuraPropostaForm,
    ChiusuraVoceForm,
    ChecklistImpostazioniForm,
    RiaperturaForm,
    SceltaRiaccensioneForm,
    VoceDaFareForm,
)
from .models import ChecklistImpostazioni, ChecklistTaskTemplate, ChiusuraEvento, ChiusuraProposta, ChiusuraVoce, Riaccensione
from .riapertura import evento_riapertura
from .scadenze import annota, assenti_alla_chiusura
from .services import (
    ChecklistStatoError,
    annulla_conferma_voce,
    avvisa_nuova_proposta,
    chiudi_evento,
    conferma_con_riaccensione,
    conferma_voce,
    crea_evento_con_voci,
    decidi_proposta,
    dipendente_di,
    eventi_con_progresso,
    invia_inviti,
    persone_da_invitare,
    persone_senza_indirizzo,
    prossimo_promemoria,
    riapri_evento,
    rimanda_voce,
    riepilogo_pdf,
    salva_voce,
    segna_eccezione,
    sollecita,
    stato_diretta,
    voci_evento_per_responsabile,
)


def _can_configure(request) -> bool:
    if not request.user.is_authenticated:
        return False
    if request.user.is_superuser:
        return True
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    return request_has_permission_code(request, PERM_CONFIGURAZIONE_MANAGE)


def configurazione_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            from django.contrib.auth.views import redirect_to_login
            return redirect_to_login(request.get_full_path())
        if not _can_configure(request):
            return render(request, "core/pages/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped


def impostazioni_required(view_func):
    """Come ``configurazione_required``, per le pagine sotto Configurazione (task del catalogo,
    eventi, coda delle proposte): con il sistema dei ruoli acceso decide l'azione
    «impostazioni» della matrice."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            from django.contrib.auth.views import redirect_to_login
            return redirect_to_login(request.get_full_path())
        if not impostazioni_o(request, "checklist_operativa", _can_configure):
            return render(request, "core/pages/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _current_dipendente(request) -> AnagraficaDipendente | None:
    if not request.user.is_authenticated:
        return None
    return dipendente_di(request)


# ---------------------------------------------------------------------------
# Gestione — i responsabili confermano i propri task
# ---------------------------------------------------------------------------

def _evento_corrente(evento_id):
    """La chiusura da mostrare: quella chiesta, altrimenti la prossima aperta, altrimenti l'ultima aperta."""
    if evento_id:
        return get_object_or_404(ChiusuraEvento, pk=evento_id)
    oggi = timezone.localdate()
    aperte = ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_APERTA)
    return (aperte.filter(data_inizio__gte=oggi).order_by("data_inizio").first()
            or aperte.order_by("-data_inizio").first())


def _mie_voci(evento, dipendente) -> list:
    """Voci dell'evento di cui la persona è responsabile o vice.

    Il vice vede la voce insieme al responsabile: è il solo modo perché possa
    spuntarla quando il titolare è in ferie o assente.
    """
    if not (evento and dipendente):
        return []
    voci = list(
        evento.voci.filter(Q(responsabile=dipendente) | Q(vice_responsabili=dipendente))
        .select_related("confermato_da", "responsabile", "riaccensione", "riaccensione__responsabile", "riaccensione__delega_a")
        .distinct()
        .order_by("ordine", "id")
    )
    for voce in voci:
        voce.come_vice = voce.responsabile_id != dipendente.pk
        voce.evento = evento  # già in mano: ``riaccensione.limite`` la legge senza un'altra query
        voce.rientro = getattr(voce, "riaccensione", None)
        if voce.rientro is not None:
            voce.rientro.voce = voce
    return annota(voci)


def _altre_voci(evento, mie: list) -> list:
    """Le voci della chiusura di cui la persona non è né responsabile né vice.

    Si vedono in sola lettura, per precauzione: chiunque può accorgersi di una voce
    rimasta indietro o senza responsabile e avvisare chi se ne occupa.
    """
    if not evento:
        return []
    escluse = [v.pk for v in mie]
    return list(
        evento.voci.exclude(pk__in=escluse)
        .select_related("confermato_da", "responsabile")
        .order_by("confermato", "ordine", "id")
    )


def _giorni_mancanti(evento) -> int | None:
    return (evento.data_inizio - timezone.localdate()).days if evento else None


def _contesto_gestione(request, evento_id, **extra) -> dict:
    dipendente = _current_dipendente(request)
    evento = _evento_corrente(evento_id)
    voci = _mie_voci(evento, dipendente)
    altre = _altre_voci(evento, voci)
    return {
        "evento": evento,
        "voci": voci,
        "altre_voci": altre,
        "altre_da_fare": sum(1 for v in altre if not v.confermato),
        "da_fare": [v for v in voci if not v.confermato],
        "fatte": [v for v in voci if v.confermato],
        "giorni": _giorni_mancanti(evento),
        "dipendente": dipendente,
        "altri_eventi": list(
            ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_APERTA).order_by("-data_inizio")
        ),
        "proposta_form": ChiusuraPropostaForm(),
        "scelta_form": SceltaRiaccensioneForm() if any(v.rientro and not v.confermato for v in voci) else None,
        "riapertura": evento_riapertura(evento.pk) if evento and evento.voci.filter(riaccensione__isnull=False).exists()
        else (None if evento else evento_riapertura()),
        "can_configure": _can_configure(request),
        "can_impostazioni": impostazioni_o(request, "checklist_operativa", _can_configure),
        **extra,
    }


@login_required
def gestione_home(request):
    return render(
        request, "checklist_operativa/pages/gestione.html",
        _contesto_gestione(request, request.GET.get("evento")),
    )


TESTO_COMPLETATA = (
    "Era l'ultima voce: la checklist è completa, la chiusura è stata archiviata "
    "e parte la mail di riepilogo con il PDF."
)


def _vuole_json(request) -> bool:
    return "application/json" in request.headers.get("Accept", "")


@login_required
@require_POST
def gestione_conferma(request, voce_id: int):
    """Conferma o annulla una voce.

    Tre chiamanti, una sola regola: il form della pagina (redirect), la conferma
    in linea della stessa pagina (HTMX: torna la pagina con l'esito, il browser
    ne sostituisce solo il corpo) e il pulsante «Confermo» di «Le mie attività»
    (JSON, campo ``action`` = ``done``/``reopen``, come le azioni KICK-OFF).
    """
    dipendente = _current_dipendente(request)
    voce = get_object_or_404(ChiusuraVoce, pk=voce_id)
    if not voce.puo_confermare(dipendente):
        if _vuole_json(request):
            return JsonResponse(
                {"ok": False, "message": "Non sei responsabile né vice di questa voce."}, status=403,
            )
        return render(request, "core/pages/forbidden.html", status=403)

    azione = request.POST.get("azione") or {"done": "conferma", "reopen": "annulla"}.get(
        request.POST.get("action", ""), "conferma"
    )
    errore = ""
    testo = ""
    try:
        if azione == "annulla":
            annulla_conferma_voce(voce.pk)
            testo = "Conferma annullata."
        elif azione == "non_serve":
            confermata = segna_eccezione(
                voce.pk, dipendente, request.POST.get("note", ""), ChiusuraVoce.ESITO_NON_SERVE,
            )
            testo = TESTO_COMPLETATA if confermata.chiusura_completata else "Voce segnata «non serve questa volta»."
            log_action(request, "checklist_voce_non_serve", "checklist_operativa",
                       {"evento_id": voce.evento_id, "voce_id": voce.pk}, oggetto=voce)
        elif azione == "rimanda":
            form = VoceDaFareForm(request.POST)
            form.is_valid()
            rimandata = rimanda_voce(voce.pk, dipendente, form.cleaned_data.get("da_fare_il"),
                                     form.cleaned_data.get("entro_le"), request.POST.get("note", ""))
            limite = timezone.localtime(rimandata.scadenza())
            testo = f"Voce rimandata: da fare il {limite:%d/%m} entro le {limite:%H:%M}."
            log_action(request, "checklist_voce_rimandata", "checklist_operativa",
                       {"evento_id": voce.evento_id, "voce_id": voce.pk, "giorno": str(rimandata.da_fare_il),
                        "ora": str(rimandata.entro_le or "")}, oggetto=voce)
        else:
            scelta = SceltaRiaccensioneForm(request.POST)
            if not scelta.is_valid():
                raise ChecklistStatoError("Riaccensione non valida: controlla collega, orario e nota.")
            confermata, rientro = conferma_con_riaccensione(
                voce.pk, dipendente, note=request.POST.get("note", "").strip(),
                scelta=scelta.cleaned_data["riaccende"], delegato=scelta.cleaned_data["delegato"],
                nota_riaccensione=scelta.cleaned_data["nota_riaccensione"], entro=scelta.cleaned_data["entro"],
            )
            testo = TESTO_COMPLETATA if confermata.chiusura_completata else "Voce confermata."
            if rientro:
                testo = f"{testo} {rientro}"
                log_action(request, "checklist_riaccensione_scelta", "checklist_operativa",
                           {"evento_id": voce.evento_id, "voce_id": voce.pk, "scelta": scelta.cleaned_data["riaccende"],
                            "delegato": str(scelta.cleaned_data["delegato"] or "")}, oggetto=voce)
    except ChecklistStatoError as exc:
        errore = str(exc)

    if _vuole_json(request):
        if errore:
            return JsonResponse({"ok": False, "message": errore}, status=409)
        return JsonResponse({"ok": True, "message": testo})

    if request.headers.get("HX-Request") == "true":
        return render(
            request, "checklist_operativa/pages/gestione.html",
            _contesto_gestione(request, voce.evento_id, esito=testo, errore=errore),
        )

    if errore:
        messages.error(request, errore)
    elif azione == "annulla":
        messages.info(request, testo)
    else:
        messages.success(request, testo)
    url = reverse("checklist_operativa:gestione")
    if voce.evento_id:
        url = f"{url}?evento={voce.evento_id}"
    return redirect(url)


@login_required
@require_POST
def gestione_al_posto(request, voce_id: int):
    """«L'ho fatta io»: chiunque chiude una voce non sua, con nota obbligatoria.

    Capita in chiusura che chi resta per ultimo faccia anche le voci dei colleghi.
    ``confermato_da`` registra chi l'ha fatta, l'esito «al posto» lo distingue dalla
    conferma del responsabile e al responsabile arriva una notifica. Annullare può
    solo chi l'ha segnata (o chi gestisce, dalla conferma per conto).
    """
    dipendente = _current_dipendente(request)
    voce = get_object_or_404(ChiusuraVoce.objects.select_related("responsabile"), pk=voce_id)
    if dipendente is None:
        if _vuole_json(request):
            return JsonResponse({"ok": False, "message": "Il tuo account non è collegato a una scheda dipendente."},
                                status=403)
        return render(request, "core/pages/forbidden.html", status=403)
    annulla = request.POST.get("azione") == "annulla"
    errore = testo = ""
    try:
        if annulla:
            if not (voce.esito == ChiusuraVoce.ESITO_AL_POSTO and voce.confermato_da_id == dipendente.pk):
                raise ChecklistStatoError("Puoi annullare solo una voce che hai segnato tu con «L'ho fatta io».")
            annulla_conferma_voce(voce.pk)
            testo = "Annullato: la voce torna da fare."
        else:
            esito = ChiusuraVoce.ESITO_FATTA if voce.puo_confermare(dipendente) else ChiusuraVoce.ESITO_AL_POSTO
            confermata = segna_eccezione(voce.pk, dipendente, request.POST.get("note", ""), esito)
            testo = TESTO_COMPLETATA if confermata.chiusura_completata else (
                f"Fatto: la voce risulta fatta da te. {voce.responsabile or 'Chi gestisce'} riceve una notifica."
                if esito == ChiusuraVoce.ESITO_AL_POSTO else "Voce confermata."
            )
    except ChecklistStatoError as exc:
        errore = str(exc)
    if not errore:
        log_action(
            request, f"checklist_voce_{'annulla_' if annulla else ''}al_posto", "checklist_operativa",
            {"evento_id": voce.evento_id, "voce_id": voce.pk, "responsabile": str(voce.responsabile or "")},
            oggetto=voce,
        )
    if _vuole_json(request):
        if errore:
            return JsonResponse({"ok": False, "message": errore}, status=409)
        return JsonResponse({"ok": True, "message": testo})
    if errore:
        messages.error(request, errore)
    else:
        messages.success(request, testo)
    return redirect(reverse("checklist_operativa:gestione") + f"?evento={voce.evento_id}")


@login_required
@require_POST
def gestione_proposta_nuova(request):
    form = ChiusuraPropostaForm(request.POST)
    evento_id = request.POST.get("evento_id") or None
    if form.is_valid():
        proposta = form.save(commit=False)
        proposta.proposto_da = request.user
        if evento_id:
            proposta.evento = get_object_or_404(ChiusuraEvento, pk=evento_id)
        proposta.save()
        avvisa_nuova_proposta(proposta)
        messages.success(request, "Proposta inviata. Verrà valutata da chi gestisce la checklist.")
    else:
        messages.error(request, "Proposta non valida: scrivi che cosa manca nella checklist.")

    url = reverse("checklist_operativa:gestione")
    if evento_id:
        url = f"{url}?evento={evento_id}"
    return redirect(url)


# ---------------------------------------------------------------------------
# Riapertura — chi riaccende cosa, al rientro
# ---------------------------------------------------------------------------

@login_required
@require_GET
def riapertura(request):
    """Checklist di riapertura: aperta a tutti come quella di chiusura, anche a chiusura archiviata."""
    from .riapertura import contesto_riapertura

    evento_id = request.GET.get("evento", "")
    evento = evento_riapertura(int(evento_id) if evento_id.isdigit() else None)
    dipendente = _current_dipendente(request)
    gestore = impostazioni_o(request, "checklist_operativa", _can_configure)
    return render(request, "checklist_operativa/pages/riapertura.html", {
        "evento": evento, "dipendente": dipendente, "can_impostazioni": gestore,
        "scelta_form": SceltaRiaccensioneForm(),
        **contesto_riapertura(evento, dipendente, gestore),
    })


@login_required
@require_POST
def riaccensione_azione(request, pk: int):
    """Le azioni su una riaccensione. JSON per «Le mie attività», altrimenti si torna alla pagina."""
    from . import riapertura as servizio

    r = get_object_or_404(Riaccensione.objects.select_related("voce"), pk=pk)
    dipendente = _current_dipendente(request)
    gestore = impostazioni_o(request, "checklist_operativa", _can_configure)
    azione = request.POST.get("azione") or {"done": "riacceso", "reopen": "annulla"}.get(request.POST.get("action", ""), "")
    responsabile = dipendente is not None and r.responsabile_id == dipendente.pk
    permesso = {
        "riacceso": dipendente is not None,
        "prendi": dipendente is not None,
        "accetta": dipendente is not None and r.delega_a_id == dipendente.pk,
        "rifiuta": dipendente is not None and r.delega_a_id == dipendente.pk,
        "delega": responsabile or gestore,
        "annulla": gestore or (dipendente is not None and r.fatta_da_id == dipendente.pk),
    }
    if azione not in permesso or not permesso[azione]:
        if _vuole_json(request):
            return JsonResponse({"ok": False, "message": "Non puoi fare questa operazione."}, status=403)
        return render(request, "core/pages/forbidden.html", status=403)
    errore = testo = ""
    try:
        if azione == "riacceso":
            servizio.segna_riaccesa(pk, dipendente)
            testo = "Segnato come riacceso."
        elif azione == "prendi":
            servizio.prendi_in_carico(pk, dipendente)
            testo = "Fatto: te ne occupi tu."
        elif azione in ("accetta", "rifiuta"):
            servizio.rispondi_delega(pk, dipendente, azione == "accetta")
            testo = "Grazie: ora è in carico a te." if azione == "accetta" else "Risposta mandata: resta a chi te l'ha chiesto."
        elif azione == "delega":
            form = SceltaRiaccensioneForm(request.POST)
            if not form.is_valid():
                raise ChecklistStatoError("Delega non valida: controlla il collega scelto e la nota.")
            fatta = servizio.delega(pk, dipendente, form.cleaned_data["delegato"], form.cleaned_data["nota_riaccensione"])
            testo = f"Richiesta mandata a {fatta.delega_a}: finché non accetta, la riaccensione resta dov'è."
        else:
            servizio.annulla_riaccesa(pk)
            testo = "Annullato: torna da riaccendere."
    except ChecklistStatoError as exc:
        errore = str(exc)
    if not errore:
        log_action(request, f"checklist_riaccensione_{azione}", "checklist_operativa",
                   {"evento_id": r.voce.evento_id, "voce_id": r.voce_id, "riaccensione_id": r.pk}, oggetto=r.voce)
    if _vuole_json(request):
        return JsonResponse({"ok": not errore, "message": errore or testo}, status=409 if errore else 200)
    (messages.error if errore else messages.success)(request, errore or testo)
    return redirect(reverse("checklist_operativa:riapertura") + f"?evento={r.voce.evento_id}")


@impostazioni_required
@require_POST
def configurazione_evento_riapertura(request, pk: int):
    """Chi gestisce: cambia giorno e ora del rientro, o sollecita chi deve riaccendere."""
    from .riapertura import sollecita_riapertura, sposta_riapertura

    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    dettagli = {"evento_id": evento.pk}
    if request.POST.get("azione") == "sollecita":
        n = sollecita_riapertura(evento)
        messages.success(request, f"Sollecito mandato per {n} riaccension{'e' if n == 1 else 'i'}.")
        log_action(request, "checklist_riapertura_sollecito", "checklist_operativa", {**dettagli, "n": n}, oggetto=evento)
    else:
        dettagli["prima"] = f"{evento.riapertura_il or ''} {evento.riapertura_ora}"
        form = RiaperturaForm(request.POST, instance=evento)
        if form.is_valid():
            giorno, ora = form.cleaned_data["riapertura_il"], form.cleaned_data["riapertura_ora"]
            sposta_riapertura(pk, giorno, ora)
            messages.success(request, f"Riapertura: {giorno:%d/%m/%Y} alle {ora:%H:%M}. Gli orari si sono spostati di conseguenza.")
            log_action(request, "checklist_riapertura_data", "checklist_operativa",
                       {**dettagli, "dopo": f"{giorno} {ora}"}, oggetto=evento)
        else:
            messages.error(request, "Riapertura non salvata: " + " ".join(e for errori in form.errors.values() for e in errori))
    return redirect(reverse("checklist_operativa:riapertura") + f"?evento={pk}")


# ---------------------------------------------------------------------------
# In diretta — chi ha la pagina segue l'avanzamento anche senza voci assegnate
# ---------------------------------------------------------------------------

@login_required
@require_GET
def diretta(request):
    """Avanzamento della chiusura che si aggiorna da solo, in sola lettura.

    Come la lista dell'appello di evacuazione: serve a chi coordina o segue la
    chiusura senza avere voci (direzione, reception, HSE). Il permesso è quello
    della pagina del modulo; niente pulsanti di scrittura.
    """
    evento = _evento_corrente(request.GET.get("evento"))
    ctx = _contesto_diretta(request, evento)
    if evento:
        ctx.update(stato_diretta(evento))
    return render(request, "checklist_operativa/pages/diretta.html", ctx)


def _contesto_diretta(request, evento) -> dict:
    return {
        "evento": evento,
        "altri_eventi": list(
            ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_APERTA).order_by("-data_inizio")
        ),
        "can_impostazioni": impostazioni_o(request, "checklist_operativa", _can_configure),
    }


@login_required
@require_GET
def diretta_parziale(request, pk: int):
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    return render(
        request, "checklist_operativa/partials/_diretta.html",
        {**_contesto_diretta(request, evento), **stato_diretta(evento)},
    )


# ---------------------------------------------------------------------------
# Configurazione — riservata via ACL
# ---------------------------------------------------------------------------

@impostazioni_required
def configurazione_home(request):
    context = {
        "templates": (
            ChecklistTaskTemplate.objects.all()
            .select_related("responsabile", "reparto")
            .prefetch_related("vice_responsabili")
        ),
        "eventi": eventi_con_progresso()[:20],
        "proposte_in_attesa": ChiusuraProposta.objects.filter(
            stato=ChiusuraProposta.STATO_IN_ATTESA
        ).count(),
        "cfg_avvisi": ChecklistImpostazioni.carica(),
        "senza_vice": ChecklistTaskTemplate.objects.filter(attivo=True, vice_responsabili__isnull=True).count(),
    }
    return render(request, "checklist_operativa/pages/configurazione.html", context)


@impostazioni_required
def configurazione_task_edit(request, pk: int | None = None):
    """Crea o modifica una mansione del template.

    Serve due chiamanti con la stessa view e la stessa validazione: la pagina
    intera (link diretto, segnalibro, browser senza JS) e il popup della
    configurazione, che chiede solo il frammento del form. Al salvataggio dal
    popup non si redirige — si risponde ``HX-Refresh`` e la tabella sottostante
    si ridisegna da sola.
    """
    instance = get_object_or_404(ChecklistTaskTemplate, pk=pk) if pk else None
    is_htmx = request.headers.get("HX-Request") == "true"

    if request.method == "POST":
        form = ChecklistTaskTemplateForm(request.POST, instance=instance)
        if form.is_valid():
            template = form.save(commit=False)
            if not pk:
                template.creato_da = request.user
            template.save()
            form.save_m2m()
            messages.success(request, "Mansione salvata.")
            if is_htmx:
                risposta = HttpResponse(status=204)
                risposta["HX-Refresh"] = "true"
                return risposta
            return redirect("checklist_operativa:configurazione")
    else:
        form = ChecklistTaskTemplateForm(instance=instance)

    contesto = {"form": form, "instance": instance, "in_modale": is_htmx}
    if is_htmx:
        return render(request, "checklist_operativa/partials/_task_form.html", contesto)
    return render(request, "checklist_operativa/pages/task_form.html", contesto)


@impostazioni_required
@require_POST
def configurazione_task_toggle(request, pk: int):
    template = get_object_or_404(ChecklistTaskTemplate, pk=pk)
    template.attivo = not template.attivo
    template.save(update_fields=["attivo", "aggiornato_il"])
    return redirect("checklist_operativa:configurazione")


@impostazioni_required
def configurazione_evento_nuovo(request):
    if request.method == "POST":
        form = ChiusuraEventoForm(request.POST)
        if form.is_valid():
            precedente = ChiusuraEvento.objects.order_by("-creato_il", "-id").first()
            nuovo = form.save(commit=False)
            if precedente:
                # Promemoria e destinatari extra si ereditano dall'ultima chiusura:
                # si impostano una volta, poi si cambiano solo se serve.
                nuovo.promemoria_attivi = precedente.promemoria_attivi
                nuovo.promemoria_giorni = precedente.promemoria_giorni
                nuovo.promemoria_ai_vice = precedente.promemoria_ai_vice
                nuovo.solleciti_dopo_inizio = precedente.solleciti_dopo_inizio
                nuovo.avvisa_indirizzi = precedente.avvisa_indirizzi
            evento, count = crea_evento_con_voci(nuovo, user=request.user)
            if precedente:
                evento.avvisa_altri.set(precedente.avvisa_altri.all())
            messages.success(request, f"Evento creato con {count} mansioni generate dal template.")
            if form.cleaned_data.get("invia_invito"):
                esito = invia_inviti(evento, user=request.user)
                _log_inviti(request, evento, esito)
                _messaggio_inviti(request, esito)
            return redirect("checklist_operativa:evento_detail", pk=evento.pk)
    else:
        form = ChiusuraEventoForm()

    return render(request, "checklist_operativa/pages/evento_form.html", {"form": form})


@impostazioni_required
def configurazione_evento_detail(request, pk: int):
    """Scheda evento di chi gestisce: avanzamento, voci per responsabile, solleciti."""
    evento = get_object_or_404(eventi_con_progresso(), pk=pk)
    tutte = list(
        evento.voci.select_related("responsabile", "confermato_da")
        .prefetch_related("vice_responsabili")
        .order_by("ordine", "id")
    )
    cfg = ChecklistImpostazioni.carica()
    annota(tutte, cfg=cfg)
    stato = request.GET.get("stato", "")
    if stato not in ("da_fare", "fatte", "ritardo"):
        stato = ""
    vista = "giorno" if request.GET.get("vista") == "giorno" else "persona"
    cerca = (request.GET.get("q") or "").strip()
    voci = tutte
    if stato == "da_fare":
        voci = [v for v in voci if not v.confermato]
    elif stato == "fatte":
        voci = [v for v in voci if v.confermato]
    elif stato == "ritardo":
        voci = [v for v in voci if v.stato_scadenza in ROSSI]
    if cerca:
        ago = cerca.lower()
        voci = [
            v for v in voci
            if ago in v.descrizione.lower() or ago in str(v.responsabile or "").lower()
            or any(ago in str(vice).lower() for vice in v.vice_responsabili.all())
        ]
    filtro = request.GET.urlencode()
    context = {
        "evento": evento,
        "gruppi": voci_evento_per_responsabile(evento, voci),
        "vista": vista,
        "per_giorno": _voci_per_giorno(voci) if vista == "giorno" else [],
        "n_ritardo": sum(1 for v in tutte if v.stato_scadenza in ROSSI),
        "n_allarme": sum(1 for v in tutte if v.stato_scadenza == "allarme"),
        "n_con_data": sum(1 for v in tutte if v.da_fare_il),
        "cfg_avvisi": cfg,
        "n_filtrate": len(voci),
        "n_tutte": len(tutte),
        "n_da_fare": sum(1 for v in tutte if not v.confermato),
        "n_fatte": sum(1 for v in tutte if v.confermato),
        "persone_mancanti": len({v.responsabile_id for v in tutte if not v.confermato and v.responsabile_id}),
        "senza_responsabile": sum(1 for v in tutte if not v.responsabile_id),
        "senza_vice": 0 if evento.is_chiusa else sum(1 for v in tutte if not v.confermato and not v.vice_responsabili.all()),
        "assenti": [] if evento.is_chiusa else assenti_alla_chiusura(evento, tutte),
        "ha_riapertura": Riaccensione.objects.filter(voce__evento=evento).exists(),
        "stato": stato,
        "cerca": cerca,
        "ritorno": f"?{filtro}" if filtro else "",
        "giorni": _giorni_mancanti(evento),
        "proposte": evento.proposte.select_related("proposto_da").order_by("-proposto_il"),
        "n_da_invitare": len(persone_da_invitare(evento)) if not evento.is_chiusa else 0,
        **_contesto_mail(evento, getattr(request, "_co_mail_form", None)),
    }
    return render(request, "checklist_operativa/pages/evento_detail.html", context)


ROSSI = ("ritardo", "sollecito", "allarme")


def _voci_per_giorno(voci) -> list[dict]:
    """Vista «Per giorno»: voci raggruppate per «Da fare il», in ordine di orario; quelle senza data in fondo."""
    gruppi: dict = {}
    for v in sorted(voci, key=lambda v: (v.limite is None, v.limite or timezone.now(), v.ordine, v.pk)):
        g = gruppi.setdefault(v.da_fare_il, {"giorno": v.da_fare_il, "voci": [], "mancanti": 0, "rosse": 0})
        g["voci"].append(v)
        g["mancanti"] += 0 if v.confermato else 1
        g["rosse"] += 1 if v.stato_scadenza in ROSSI else 0
    return list(gruppi.values())


@impostazioni_required
@require_POST
def configurazione_voce_da_fare(request, evento_pk: int, pk: int):
    """«Da fare il:» di una voce (giorno e ora) o «Togli la data». Promemoria, sollecito e allarme ripartono."""
    voce = get_object_or_404(ChiusuraVoce, pk=pk, evento_id=evento_pk)
    if voce.evento.is_chiusa:
        messages.error(request, "La chiusura è archiviata: non è più modificabile.")
        return redirect(_ritorno_per_conto(request, evento_pk))
    prima = (voce.da_fare_il, voce.entro_le)
    if request.POST.get("azione") == "togli":
        voce.da_fare_il = voce.entro_le = None
        voce.azzera_avvisi_scadenza()
        voce.save()
        messages.info(request, "Data tolta: la voce non manda più promemoria né allarmi.")
    else:
        form = VoceDaFareForm(request.POST, instance=voce)
        if not form.is_valid():
            messages.error(request, "Data non salvata: scegli almeno il giorno.")
            return redirect(_ritorno_per_conto(request, evento_pk))
        voce = form.save(commit=False)
        if (voce.da_fare_il, voce.entro_le) != prima:
            voce.azzera_avvisi_scadenza()
        voce.save()
        limite = timezone.localtime(voce.scadenza())
        messages.success(request, f"Da fare il {limite:%d/%m} entro le {limite:%H:%M}.")
    log_action(request, "checklist_voce_da_fare_il", "checklist_operativa",
               {"evento_id": evento_pk, "voce_id": voce.pk, "prima": [str(x or "") for x in prima],
                "dopo": [str(voce.da_fare_il or ""), str(voce.entro_le or "")]}, oggetto=voce)
    return redirect(_ritorno_per_conto(request, evento_pk))


@impostazioni_required
def configurazione_avvisi_scadenze(request):
    """Impostazioni della checklist: promemoria, sollecito e ALLARME delle voci con «Da fare il»."""
    cfg = ChecklistImpostazioni.carica()
    if request.method == "POST":
        form = ChecklistImpostazioniForm(request.POST, instance=cfg)
        if form.is_valid():
            cfg = form.save()
            log_action(request, "checklist_impostazioni_allarme", "checklist_operativa",
                       {"attivi": cfg.scadenze_attive, "promemoria": str(cfg.ora_promemoria),
                        "sollecito_min": cfg.sollecito_dopo_min, "allarme_min": cfg.allarme_dopo_min,
                        "ripeti_min": cfg.allarme_ripeti_min, "max": cfg.allarme_max,
                        "altri": [str(p) for p in cfg.allarme_altri.all()], "teams": str(cfg.teams_endpoint or ""),
                        "telegram": cfg.telegram_attivo})
            messages.success(request, "Impostazioni dell'allarme salvate.")
            ritorno = request.POST.get("ritorno", "")
            if ritorno.startswith("/checklist-operativa/") and "//" not in ritorno:
                return redirect(ritorno)
            return redirect("checklist_operativa:avvisi_scadenze")
        messages.error(request, "Impostazioni non salvate: correggi i campi segnati.")
    else:
        form = ChecklistImpostazioniForm(instance=cfg)
    return render(request, "checklist_operativa/pages/avvisi_scadenze.html",
                  {"form": form, "cfg": cfg, "ritorno": request.GET.get("ritorno", ""), "telegram_pronto": _telegram_pronto()})


def _telegram_pronto() -> bool:
    try:
        from core.telegram import configurato
    except ImportError:
        return False
    return configurato()


def _contesto_mail(evento, form=None) -> dict:
    """Riquadro «Mail e avvisi» della scheda evento: regole, chi resta senza mail, registro."""
    from .models import ChiusuraInvio
    from .services import destinatari_completamento

    invii = list(evento.invii.select_related("inviata_da")[:40])
    return {
        "mail_form": form or ChiusuraMailForm(instance=evento),
        "mail_apri": form is not None,
        "invii": invii,
        "n_invii": evento.invii.count(),
        "ultimo_invito": next((i for i in invii if i.tipo == ChiusuraInvio.TIPO_INVITO), None),
        "senza_indirizzo": persone_senza_indirizzo(evento) if not evento.is_chiusa else [],
        "prossimo_promemoria": prossimo_promemoria(evento),
        "n_destinatari_completamento": len(destinatari_completamento(evento)),
        "altri_avvisati": list(evento.avvisa_altri.all()),
    }


@impostazioni_required
@require_POST
def configurazione_evento_sollecita(request, pk: int):
    """Sollecito a mano: notifica + una mail per persona, a tutti i mancanti o a uno solo."""
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    responsabile = (request.POST.get("responsabile") or "").strip()
    if responsabile and not responsabile.isdigit():
        messages.error(request, "Richiesta non valida.")
        return redirect("checklist_operativa:evento_detail", pk=evento.pk)
    try:
        esito = sollecita(evento, int(responsabile) if responsabile else None, user=request.user)
    except ChecklistStatoError as exc:
        messages.error(request, str(exc))
        return redirect("checklist_operativa:evento_detail", pk=evento.pk)
    log_action(
        request, "sollecita_checklist_chiusura", "checklist_operativa",
        {"evento": evento.nome, "responsabile_id": responsabile or "tutti",
         "persone": esito["persone"], "notifiche": esito["notifiche"], "email": esito["email"]},
        oggetto=evento,
    )
    if not esito["persone"]:
        messages.info(request, "Nessuna voce da sollecitare: è tutto confermato.")
    else:
        testo = (f"Sollecito inviato a {esito['persone']} "
                 f"{'persona' if esito['persone'] == 1 else 'persone'}: "
                 f"{esito['notifiche']} notifiche, {esito['email']} email.")
        if esito["senza_email"]:
            testo += " Solo campanella, senza email: " + ", ".join(esito["senza_email"]) + "."
        messages.success(request, testo)
    return redirect(reverse("checklist_operativa:evento_detail", args=[evento.pk]) + "?stato=da_fare")


def _log_inviti(request, evento, esito: dict) -> None:
    log_action(
        request, "invito_checklist_chiusura", "checklist_operativa",
        {"evento": evento.nome, "persone": esito["persone"], "notifiche": esito["notifiche"],
         "email": esito["email"]},
        oggetto=evento,
    )


def _messaggio_inviti(request, esito: dict) -> None:
    if not esito["persone"]:
        messages.info(request, "Nessuno da avvisare: non ci sono voci da confermare con un responsabile o un vice.")
        return
    testo = (f"Link alla checklist mandato a {esito['persone']} "
             f"{'persona' if esito['persone'] == 1 else 'persone'}: {esito['email']} email, "
             f"{esito['notifiche']} notifiche nel portale.")
    if esito["senza_email"]:
        testo += " Senza indirizzo email (solo campanella): " + ", ".join(esito["senza_email"]) + "."
    messages.success(request, testo)


@impostazioni_required
@require_POST
def configurazione_evento_invita(request, pk: int):
    """Mail con il link alla propria checklist a titolari e vice con voci da confermare."""
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    try:
        esito = invia_inviti(evento, user=request.user)
    except ChecklistStatoError as exc:
        messages.error(request, str(exc))
        return redirect("checklist_operativa:evento_detail", pk=evento.pk)
    _log_inviti(request, evento, esito)
    _messaggio_inviti(request, esito)
    return redirect("checklist_operativa:evento_detail", pk=evento.pk)


@impostazioni_required
@require_POST
def configurazione_evento_avvisi(request, pk: int):
    """Mail e avvisi della chiusura: promemoria automatici e destinatari della mail di completamento."""
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    form = ChiusuraMailForm(request.POST, instance=evento)
    if not form.is_valid():
        # Si torna sulla scheda con il popup aperto e gli errori accanto ai campi.
        messages.error(request, "Mail e avvisi non salvati: correggi i campi segnati.")
        request._co_mail_form = form
        return configurazione_evento_detail(request, evento.pk)
    form.save()
    log_action(
        request, "checklist_avvisi_completamento", "checklist_operativa",
        {"evento": evento.nome, "creatore": evento.avvisa_creatore, "coinvolti": evento.avvisa_coinvolti,
         "altri": [str(p) for p in evento.avvisa_altri.all()], "indirizzi": evento.indirizzi_extra,
         "promemoria": evento.promemoria_attivi, "giorni": evento.promemoria_giorni,
         "ai_vice": evento.promemoria_ai_vice},
        oggetto=evento,
    )
    messages.success(request, "Mail e avvisi salvati.")
    return redirect("checklist_operativa:evento_detail", pk=evento.pk)


@impostazioni_required
@require_POST
def configurazione_voce_conferma_per_conto(request, evento_pk: int, pk: int):
    """Chi gestisce conferma al posto del responsabile (es. glielo ha detto a voce).

    ``confermato_da`` registra chi ha agito davvero (la scheda di chi gestisce,
    non il responsabile), la nota dice per conto di chi, l'audit lo traccia.
    """
    voce = get_object_or_404(ChiusuraVoce.objects.select_related("responsabile"), pk=pk, evento_id=evento_pk)
    azione = request.POST.get("azione", "")
    annulla = azione == "annulla"
    try:
        if annulla:
            annulla_conferma_voce(voce.pk)
            messages.info(request, "Conferma annullata.")
        elif azione == "non_serve":
            confermata = segna_eccezione(
                voce.pk, _current_dipendente(request), request.POST.get("note", ""), ChiusuraVoce.ESITO_NON_SERVE,
            )
            messages.success(
                request,
                TESTO_COMPLETATA if confermata.chiusura_completata else "Voce segnata «non serve questa volta».",
            )
        else:
            per_conto = f"Confermata da gestione per conto di {voce.responsabile or 'nessun responsabile'}"
            nota = request.POST.get("note", "").strip()
            confermata = conferma_voce(
                voce.pk, _current_dipendente(request), note=f"{per_conto}. {nota}" if nota else per_conto,
            )
            messages.success(
                request,
                TESTO_COMPLETATA if confermata.chiusura_completata else "Voce confermata per conto del responsabile.",
            )
    except ChecklistStatoError as exc:
        messages.error(request, str(exc))
        return redirect(_ritorno_per_conto(request, evento_pk))
    log_action(
        request,
        "checklist_voce_non_serve" if azione == "non_serve"
        else f"checklist_voce_{'annulla' if annulla else 'conferma'}_per_conto",
        "checklist_operativa",
        {"evento_id": evento_pk, "voce_id": voce.pk, "responsabile": str(voce.responsabile or "")},
        oggetto=voce,
    )
    return redirect(_ritorno_per_conto(request, evento_pk))


def _ritorno_per_conto(request, evento_pk: int) -> str:
    """Dopo la conferma per conto si torna dove si era: scheda evento (coi filtri) o pagina compiti."""
    if request.POST.get("torna") == "compiti":
        return reverse("checklist_operativa:gestione") + f"?evento={evento_pk}"
    url = reverse("checklist_operativa:evento_detail", args=[evento_pk])
    ritorno = request.POST.get("ritorno", "")
    if ritorno.startswith("?") and "//" not in ritorno:
        url += ritorno
    return url


@impostazioni_required
@require_POST
def configurazione_evento_chiudi(request, pk: int):
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    if chiudi_evento(evento.pk):
        messages.success(request, f"Evento '{evento.nome}' chiuso e archiviato.")
    else:
        messages.info(request, f"Evento '{evento.nome}' era già chiuso: nessuna modifica.")
    return redirect("checklist_operativa:riepilogo_detail", pk=evento.pk)


@impostazioni_required
@require_POST
def configurazione_evento_riapri(request, pk: int):
    """Riapre un evento archiviato per sbaglio, tracciando chi l'ha fatto.

    Sta dietro lo stesso ACL della chiusura: è l'unica strada per tornare
    indietro senza passare dall'admin Django.
    """
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    if riapri_evento(evento.pk):
        log_action(
            request, "riapri_evento_chiusura", "checklist_operativa",
            {"evento": evento.nome, "data_inizio": str(evento.data_inizio)},
            oggetto=evento,
        )
        messages.success(request, f"Evento '{evento.nome}' riaperto: le conferme registrate restano.")
    else:
        messages.info(request, f"Evento '{evento.nome}' era già aperto: nessuna modifica.")
    return redirect("checklist_operativa:evento_detail", pk=evento.pk)


@impostazioni_required
def configurazione_voce_edit(request, evento_pk: int, pk: int | None = None):
    evento = get_object_or_404(ChiusuraEvento, pk=evento_pk)
    instance = get_object_or_404(ChiusuraVoce, pk=pk, evento=evento) if pk else None
    # Un evento archiviato non riceve né modifica voci: si blocca già qui, così
    # non si apre nemmeno un form che poi non potrebbe salvare.
    if evento.is_chiusa:
        messages.error(request, f"La chiusura «{evento.nome}» è archiviata: non è più modificabile.")
        return redirect("checklist_operativa:evento_detail", pk=evento.pk)
    if request.method == "POST":
        form = ChiusuraVoceForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                salva_voce(evento, form.save(commit=False))
            except ChecklistStatoError as exc:
                messages.error(request, str(exc))
                return redirect("checklist_operativa:evento_detail", pk=evento.pk)
            # ``commit=False`` rimanda gli M2M: senza questa riga i vice scelti
            # nel form non verrebbero mai scritti.
            form.save_m2m()
            voce = form.instance
            if form.cleaned_data["da_riaccendere"]:
                Riaccensione.objects.get_or_create(voce=voce, defaults={"responsabile": voce.responsabile})
                if "responsabile" in form.changed_data:
                    # Il titolare è cambiato: la riaccensione lo segue, se nessuno l'ha già presa o delegata.
                    Riaccensione.objects.filter(
                        voce=voce, fatta=False, delega_a__isnull=True, responsabile_id=form.initial.get("responsabile"),
                    ).update(responsabile=voce.responsabile)
            else:
                Riaccensione.objects.filter(voce=voce, fatta=False).delete()
            messages.success(request, "Voce salvata.")
            return redirect("checklist_operativa:evento_detail", pk=evento.pk)
    else:
        form = ChiusuraVoceForm(instance=instance)

    return render(
        request, "checklist_operativa/pages/voce_form.html",
        {"form": form, "evento": evento, "instance": instance},
    )


@impostazioni_required
def configurazione_proposte(request):
    proposte = ChiusuraProposta.objects.select_related("evento", "proposto_da", "responsabile_suggerito").filter(
        stato=ChiusuraProposta.STATO_IN_ATTESA
    )
    return render(request, "checklist_operativa/pages/proposte.html", {"proposte": proposte})


@impostazioni_required
def configurazione_proposta_decidi(request, pk: int):
    proposta = get_object_or_404(ChiusuraProposta, pk=pk)
    if request.method == "POST":
        form = ChiusuraPropostaDecisioneForm(request.POST)
        if form.is_valid():
            approva = form.cleaned_data["decisione"] == "approva"
            try:
                decidi_proposta(
                    proposta.pk,
                    approva=approva,
                    note_admin=form.cleaned_data["note_admin"],
                    aggiungi_al_template=form.cleaned_data["aggiungi_al_template"],
                    user=request.user,
                )
            except ChecklistStatoError as exc:
                messages.error(request, str(exc))
                return redirect("checklist_operativa:proposte")
            if approva:
                messages.success(request, "Proposta approvata.")
            else:
                messages.info(request, "Proposta rifiutata.")
            return redirect("checklist_operativa:proposte")
    else:
        form = ChiusuraPropostaDecisioneForm()

    return render(
        request, "checklist_operativa/pages/proposta_decidi.html", {"form": form, "proposta": proposta},
    )


# ---------------------------------------------------------------------------
# Riepilogo — storico chiusure
# ---------------------------------------------------------------------------

@impostazioni_required
def riepilogo_list(request):
    return render(
        request, "checklist_operativa/pages/riepilogo.html", {"eventi": eventi_con_progresso()},
    )


@impostazioni_required
def riepilogo_detail(request, pk: int):
    evento = get_object_or_404(eventi_con_progresso(), pk=pk)
    voci = evento.voci.select_related("responsabile", "confermato_da").order_by("ordine", "id")
    return render(
        request, "checklist_operativa/pages/riepilogo_dettaglio.html", {"evento": evento, "voci": voci},
    )


@impostazioni_required
def riepilogo_detail_pdf(request, pk: int):
    """Il riepilogo di una chiusura come PDF, da archiviare.

    Il modulo ha sostituito un foglio Excel che veniva stampato e messo agli
    atti: senza un export, per un'evidenza d'audit resterebbe lo screenshot.
    Lo stesso PDF parte allegato alla mail di completamento (``riepilogo_pdf``).
    """
    evento = get_object_or_404(ChiusuraEvento, pk=pk)
    nome_file, pdf = riepilogo_pdf(evento)
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{nome_file}"'
    return response
