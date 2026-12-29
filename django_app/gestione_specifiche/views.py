"""View dell'app gestione_specifiche.

F1: elenco base + download allegato protetto. L'elenco ricco con pill di stato,
filtri e azioni inline arriva in F7; il flusso MOD.133 (HTMX) in F3.
Gating: `@login_required` + ACLMiddleware (binding canonico per rotta).
"""
from __future__ import annotations

import io
import json
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from core.csv_export import safe_csv_writer
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from django_fsm import TransitionNotAllowed
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from core.copertine_librerie import ICONE as ICONE_COPERTINA

from . import constants as C
from .admin_views import utente_puo_admin
from .notifiche_gs import notifica_nuova_specifica, pool_utenti
from .ai_copilota import (
    proponi_righe_da_diff, proponi_righe_mod133, proponi_tag, ricerca_semantica,
)
from .distribuzione import DerogaCopieRichiesta, crea_distribuzione
from .forms import ApprovazioneForm, DistribuzioneForm, RigaMOD133FormSet, SpecificaForm
from .models import (
    AutoApprovazioneConfig, AzioneOFI, EventoSpecifica,
    MOD133, RigaMOD133, Specifica,
)
from .ofi import approva_azione_ofi, crea_ofi_da_riga
from .timeline import eventi_umanizzati

_INHERIT_FIELDS = ["codice", "titolo", "tipo", "fonte", "cliente", "tag",
                   "note", "commessa_ref", "famiglia_ref"]


def _incrementa_revisione(rev: str) -> str:
    rev = (rev or "").strip()
    if rev.isdigit():
        return str(int(rev) + 1)
    m = re.search(r"(\d+)$", rev)
    if m:
        return rev[: m.start()] + str(int(m.group(1)) + 1)
    return "1" if not rev else rev + ".1"


def _scadenza_verifica_giorni() -> int:
    cfg = getattr(settings, "GESTIONE_SPECIFICHE", {}) or {}
    return int(cfg.get("SCADENZA_VERIFICA_GIORNI", 30))


# Filtri condivisi fra tessere KPI e elenco (?verifica=..., ?ofi=aperti): stessa metrica, una funzione.
VERIFICA_IN_SCADENZA = "in_scadenza"
VERIFICA_SCADUTA = "scaduta"
OFI_APERTI_STATI = (C.AZIONE_OFI_BOZZA, C.AZIONE_OFI_IN_APPROVAZIONE)


# Fasce della dashboard KPI: (giorni da, giorni a) da oggi; «30» comprende anche le scadute.
VERIFICA_FASCE = {"f30": (None, 30), "f60": (31, 60), "f90": (61, 90)}
VERIFICA_CHIAVI = (VERIFICA_IN_SCADENZA, VERIFICA_SCADUTA, *VERIFICA_FASCE)


def filtra_verifica(qs, chiave: str, oggi=None):
    """Specifiche in validità con verifica periodica: in scadenza (entro la soglia, scadute
    comprese), già scaduta, o nella fascia f30/f60/f90 della dashboard KPI."""
    oggi = oggi or timezone.localdate()
    qs = qs.filter(stato=C.STATO_IN_VALIDITA, data_verifica__isnull=False)
    if chiave == VERIFICA_SCADUTA:
        return qs.filter(data_verifica__lt=oggi)
    if chiave in VERIFICA_FASCE:
        da, a = VERIFICA_FASCE[chiave]
        if da is not None:
            qs = qs.filter(data_verifica__gte=oggi + timedelta(days=da))
        return qs.filter(data_verifica__lte=oggi + timedelta(days=a))
    return qs.filter(data_verifica__lte=oggi + timedelta(days=_scadenza_verifica_giorni()))


def azioni_ofi_aperte():
    """Azioni OFI ancora aperte (bozza o in approvazione)."""
    return AzioneOFI.objects.filter(stato__in=OFI_APERTI_STATI)


def _stato_mod133(spec):
    """Etichetta + tipo grafico dello 'Stato MOD.133' per la riga di elenco.

    Usa i contatori annotati `n_righe`/`n_ofi` (vedi `lista`) per evitare N+1.
    Ritorna (label, kind) dove kind ∈ {green,blue,orange,amber,danger,grey}.
    """
    mod = getattr(spec, "mod133", None)
    n_ofi = getattr(spec, "n_ofi", 0) or 0
    n_righe = getattr(spec, "n_righe", 0) or 0
    if spec.stato == C.STATO_ERRORE_TECNICO:
        return ("Errore tecnico", "danger")
    if spec.stato in C.STATI_TERMINALI:
        if spec.stato == C.STATO_RESPINTO:
            return ("Non applicabile", "danger")
        return ("Archiviato", "grey")
    if mod is None:
        return ("Da avviare", "grey")
    if spec.stato == C.STATO_SOSPESO:
        return ("In pausa", "amber")
    if n_ofi:
        return (f"{n_ofi} OFI → MOD.174", "orange")
    if mod.esito == C.ESITO_APPROVATO:
        return ("Approvato", "green")
    if mod.esito in (C.ESITO_RESPINTO, C.ESITO_NON_APPLICABILE):
        return (mod.get_esito_display(), "danger")
    if mod.data_chiusura_compilazione:
        return ("In approvazione", "blue")
    if n_righe:
        return (f"In compilazione · {n_righe} rig{'a' if n_righe == 1 else 'he'}", "blue")
    return ("Da compilare", "grey")


@login_required
def lista(request):
    """Cruscotto/archivio ricercabile. Default = solo specifiche attive; lo storico
    (incluse superate/terminali S4/S6/S7/S8) è raggiungibile col toggle o filtrando
    per stato/intervallo date."""
    mostra_storico = request.GET.get("storico") == "1"
    f_stato = request.GET.get("stato", "").strip()
    f_tipo = request.GET.get("tipo", "").strip()
    f_cliente = request.GET.get("cliente", "").strip()
    f_tag = request.GET.get("tag", "").strip()
    f_q = request.GET.get("q", "").strip()
    # Catalogo a copertine (una per cliente, come la libreria CN-SGI) o elenco; la scelta resta in un cookie.
    f_cartella = request.GET.get("cartella", "").strip()[:200]
    vista = request.GET.get("vista") or request.COOKIES.get("gs_vista") or "copertine"
    if vista not in ("copertine", "elenco"):
        vista = "copertine"
    # M12: date parse-ate in modo sicuro (None se vuote/invalide) -> niente 500 su input errato.
    f_dal = parse_date(request.GET.get("dal", "").strip())
    f_al = parse_date(request.GET.get("al", "").strip())
    f_verifica = request.GET.get("verifica", "").strip()
    if f_verifica not in VERIFICA_CHIAVI:
        f_verifica = ""
    f_ofi = "aperti" if request.GET.get("ofi", "").strip() == "aperti" else ""

    qs = Specifica.objects.all().select_related("mod133").annotate(
        n_righe=Count("mod133__righe", distinct=True),
        n_ofi=Count("mod133__righe__azioni_ofi", distinct=True),
    )
    if not mostra_storico and not f_stato:
        qs = qs.filter(stato__in=C.STATI_ATTIVI)
    if f_stato:
        qs = qs.filter(stato=f_stato)
    if f_tipo:
        qs = qs.filter(tipo=f_tipo)
    if f_cliente:
        qs = qs.filter(cliente__icontains=f_cliente)
    if f_cartella:
        from .scaffale_clienti import q_della_cartella

        qs = qs.filter(q_della_cartella(f_cartella))
    if f_tag:
        qs = qs.filter(tag__icontains=f_tag)
    if f_q:
        qs = qs.filter(Q(codice__icontains=f_q) | Q(titolo__icontains=f_q))
    if f_dal:
        qs = qs.filter(data_inserimento__date__gte=f_dal)
    if f_al:
        qs = qs.filter(data_inserimento__date__lte=f_al)
    if f_verifica:
        qs = filtra_verifica(qs, f_verifica)
    if f_ofi:
        qs = qs.filter(pk__in=azioni_ofi_aperte().values("riga_mod133__mod133__specifica_id"))
    qs = qs.order_by("-data_inserimento", "codice")

    filtri = any([f_stato, f_tipo, f_cliente, f_tag, f_q, f_dal, f_al, f_cartella, f_verifica, f_ofi])
    mostra_copertine = vista == "copertine" and not filtri
    specifiche = [] if mostra_copertine else list(qs[:500])
    for s in specifiche:
        s.mod_label, s.mod_kind = _stato_mod133(s)

    # KPI cruscotto (su tutto l'archivio, indipendenti dai filtri di elenco).
    per_stato = dict(
        Specifica.objects.values_list("stato").order_by().annotate(n=Count("id"))
    )
    n_verifica_scad = filtra_verifica(Specifica.objects.all(), VERIFICA_IN_SCADENZA).count()
    kpi = {
        "in_validita": per_stato.get(C.STATO_IN_VALIDITA, 0),
        "flow_down": per_stato.get(C.STATO_FLOW_DOWN, 0),
        "sospeso": per_stato.get(C.STATO_SOSPESO, 0),
        "verifica_scad": n_verifica_scad,
    }

    from . import scaffale_clienti

    context = {
        "vista": vista,
        "mostra_copertine": mostra_copertine,
        "copertine": scaffale_clienti.copertine(storico=mostra_storico, scadenza_giorni=_scadenza_verifica_giorni()) if mostra_copertine else [],
        "cartella": (scaffale_clienti.copertina_di(f_cartella, storico=True, scadenza_giorni=_scadenza_verifica_giorni())
                     if f_cartella else None),
        "f_cartella": f_cartella,
        "icone_copertina": ICONE_COPERTINA,
        "specifiche": specifiche,
        "tot": qs.count(),
        "mostra_storico": mostra_storico,
        "kpi": kpi,
        "f": {"stato": f_stato, "tipo": f_tipo, "cliente": f_cliente,
              "tag": f_tag, "q": f_q, "dal": f_dal, "al": f_al,
              "verifica": f_verifica, "ofi": f_ofi},
        "n_ofi_aperti_filtro": (
            azioni_ofi_aperte().filter(riga_mod133__mod133__specifica_id__in=list(qs.values_list("pk", flat=True))).count() if f_ofi else None
        ),
        "STATO_CHOICES": C.STATO_CHOICES,
        "TIPO_CHOICES": C.TIPO_CHOICES,
        "C": C,
        "puo_admin": utente_puo_admin(request),
    }
    response = render(request, "gestione_specifiche/lista.html", context)
    if request.GET.get("vista") in ("copertine", "elenco"):
        response.set_cookie("gs_vista", vista, max_age=365 * 24 * 3600, samesite="Lax", httponly=True)
    return response


@login_required
def allegato_download(request, pk: int):
    """Download protetto dell'allegato di una specifica.

    Due modalità: (1) COLLEGAMENTO alla share (`percorso_esterno`, precedenza) — il PDF
    resta sul master aziendale e si serve on-demand, ma SOLO se il percorso è dentro una
    radice consentita (allowlist + anti-traversal); (2) copia locale cifrata (`allegato`).
    In entrambe l'accesso passa da questa view ACL-protetta.
    """
    import os

    spec = get_object_or_404(Specifica, pk=pk)

    if spec.percorso_esterno:
        from .share_link import risolvi_consentito

        # risolvi_consentito ritorna il path REALE (realpath) solo se dentro una radice
        # allowlist: si serve la forma canonica (chiude ADS/junction/spazi finali).
        reale = risolvi_consentito(spec.percorso_esterno)
        if reale is None:
            raise Http404("Percorso allegato non consentito")
        if not os.path.isfile(reale):
            raise Http404("File non trovato sulla share")
        return FileResponse(open(reale, "rb"), as_attachment=True, filename=os.path.basename(reale))

    if not spec.allegato:
        raise Http404("Allegato non presente")
    try:
        fh = spec.allegato.open("rb")
    except FileNotFoundError as exc:
        raise Http404("File non trovato") from exc
    filename = spec.allegato.name.rsplit("/", 1)[-1]
    return FileResponse(fh, as_attachment=True, filename=filename)


# ---------------------------------------------------------------------------
# F3 — Flusso MOD.133 (metadati specifica, compilazione, approvazione)
# ---------------------------------------------------------------------------

@login_required
def dettaglio(request, pk: int):
    import os

    spec = get_object_or_404(Specifica.objects.select_related("mod133", "revisione_precedente"), pk=pk)
    # Nome mostrato per il download: dalla copia locale OPPURE dal collegamento share.
    if spec.allegato:
        spec.allegato_nome = spec.allegato.name.rsplit("/", 1)[-1]
    elif spec.percorso_esterno:
        spec.allegato_nome = os.path.basename(spec.percorso_esterno)
    # Cartella share = cliente/categoria REALE (fonte di verità dell'organizzazione).
    if spec.percorso_esterno:
        from .share_write import cartella_top_da_percorso

        spec.cartella_share = cartella_top_da_percorso(spec.percorso_esterno)
    mod = MOD133.objects.filter(specifica=spec).first()
    righe = list(mod.righe.prefetch_related("documenti")) if mod else []
    azioni_ofi = (
        AzioneOFI.objects.filter(riga_mod133__mod133=mod).select_related("approvatore", "riga_mod133")
        if mod else []
    )
    # MOD.133 <-> checklist di audit: dove il requisito è da riverificare e com'è andata.
    from sistema_gestione.acl_bootstrap import PERM_AUDIT_EDIT, PERM_AUDIT_VIEW
    from sistema_gestione.services import requisiti as requisiti_audit
    from sistema_gestione.views import _has_perm

    collegati = requisiti_audit.per_righe(righe) if righe else {}
    for r in righe:
        r.requisiti = collegati.get(r.pk, [])
    # Righe a impatto che possono ancora generare un OFI (per la modale di conferma).
    righe_ofi_candidate = [r for r in righe if r.genera_ofi and not r.ofi]
    n_impatto = sum(1 for r in righe if r.impatto_documenti or r.impatto_operativo or r.genera_ofi)
    context = {
        "spec": spec,
        "mod": mod,
        "righe": righe,
        "n_righe": len(righe),
        "n_impatto": n_impatto,
        "azioni_ofi": azioni_ofi,
        "righe_ofi_candidate": righe_ofi_candidate,
        "vede_audit": _has_perm(request, PERM_AUDIT_VIEW),
        "puo_collegare": spec.stato == C.STATO_IN_VALIDITA and _has_perm(request, PERM_AUDIT_EDIT),
        "distribuzioni": spec.distribuzioni.prefetch_related("destinatari"),
        "eventi": eventi_umanizzati(spec, mod, limit=50),
        "C": C,
    }
    return render(request, "gestione_specifiche/dettaglio.html", context)


@login_required
def nuova_specifica(request):
    """Crea una nuova specifica; con ?da=<pk> eredita i campi e incrementa rev."""
    da = request.GET.get("da") or request.POST.get("da")
    prev = get_object_or_404(Specifica, pk=da) if da else None

    if request.method == "POST":
        form = SpecificaForm(request.POST, request.FILES)
        if form.is_valid():
            spec = form.save(commit=False)
            if prev is not None:
                spec.revisione_precedente = prev
            spec.save()
            _salva_mappatura_cartella(request, spec)  # Fase 2: ricorda cliente→cartella confermata
            # #5: incaricato scelto ("" = gruppo IN1) + notifica (in-app + email)
            _inc = (request.POST.get("incaricato") or "").strip()
            if _inc.isdigit():
                spec.incaricato_id = int(_inc)
                spec.save(update_fields=["incaricato"])
            notifica_nuova_specifica(spec)
            messages.success(request, "Specifica creata.")
            # F6b-2: se abilitato e con destinazione share risolvibile, deposita la forma "in attesa".
            # Il deposito scrive sulla share: gira nel worker, non nella richiesta.
            from .composito_deposito import accoda_deposito_auto

            if accoda_deposito_auto(spec, attore=request.user):
                messages.info(request, "Deposito del composito 'in attesa MOD.133' sulla share avviato in background: "
                                       "a deposito riuscito compare nello storico della specifica.")
            return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    else:
        initial = {}
        if prev is not None:
            initial = {f: getattr(prev, f) for f in _INHERIT_FIELDS}
            initial["revisione"] = _incrementa_revisione(prev.revisione)
        elif request.GET.get("cliente"):
            # Dalla copertina di un cliente: il cliente è già scritto.
            initial = {"cliente": request.GET["cliente"].strip()[:200], "fonte": C.FONTE_CLIENTE}
        form = SpecificaForm(initial=initial)

    return render(request, "gestione_specifiche/specifica_form.html",
                  {"form": form, "prev": prev, "is_new": True,
                   "pool_incaricati": pool_utenti()})


@login_required
def modifica_specifica(request, pk: int):
    spec = get_object_or_404(Specifica, pk=pk)
    if spec.stato not in (C.STATO_BOZZA, C.STATO_FLOW_DOWN):
        messages.error(request, "Metadati modificabili solo in bozza o flow-down.")
        return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    if request.method == "POST":
        form = SpecificaForm(request.POST, request.FILES, instance=spec)
        if form.is_valid():
            spec = form.save()
            _salva_mappatura_cartella(request, spec)  # Fase 2: ricorda cliente→cartella confermata
            messages.success(request, "Specifica aggiornata.")
            return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    else:
        form = SpecificaForm(instance=spec)
    return render(request, "gestione_specifiche/specifica_form.html",
                  {"form": form, "spec": spec, "is_new": False})


@login_required
@require_POST
def avvia_flow_down_view(request, pk: int):
    """S1→S2: crea il MOD.133 e apre la compilazione (DM)."""
    spec = get_object_or_404(Specifica, pk=pk)
    try:
        spec.avvia_flow_down(attore=request.user)
        spec.save()
        messages.success(request, "Flow-down avviato: MOD.133 creato.")
    except (TransitionNotAllowed, ValidationError) as exc:
        messages.error(request, f"Operazione non consentita: {exc}")
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


def _blocca_fuori_stato(request, spec, stati_ok):
    """Enforcement di stato SERVER-SIDE: ritorna un redirect se lo stato non e' ammesso.

    La UI nasconde i pulsanti, ma le URL restano azionabili via POST diretto: senza questa
    guardia si potrebbero (es.) modificare le righe di un MOD.133 gia' approvato o distribuire
    una bozza. Ritorna None se lo stato e' ok.
    """
    if spec.stato not in stati_ok:
        messages.error(request, "Operazione non consentita nello stato attuale della specifica.")
        return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    return None


@login_required
@require_POST
def claim(request, pk: int):
    """Presa in carico ('dito'): assegna l'utente come compilatore del MOD.133."""
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_FLOW_DOWN])
    if resp:
        return resp
    mod = MOD133.objects.filter(specifica=spec).first()
    if mod is None:
        messages.error(request, "MOD.133 non ancora creato.")
    elif mod.compilatore_id and mod.compilatore_id != request.user.id:
        messages.error(request, "Task già preso in carico da un altro utente.")
    else:
        mod.compilatore = request.user
        mod.save(update_fields=["compilatore", "updated_at"])
        messages.success(request, "Task preso in carico.")
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


@login_required
def mod133_compila(request, pk: int):
    """Compilazione righe MOD.133 con formset (HTMX add/remove lato client).

    Editabile SOLO durante il flow-down (S2): dopo l'approvazione il MOD.133 e' congelato
    (il composito ufficiale F6a legge le righe live → un edit post-approvazione cambierebbe
    il documento ufficiale in silenzio).
    """
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_FLOW_DOWN])
    if resp:
        return resp
    mod = MOD133.objects.filter(specifica=spec).first()
    if mod is None:
        messages.error(request, "Avvia prima il flow-down.")
        return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    # claim implicito del compilatore
    if not mod.compilatore_id:
        mod.compilatore = request.user
        mod.save(update_fields=["compilatore", "updated_at"])

    if request.method == "POST":
        formset = RigaMOD133FormSet(request.POST, instance=mod, prefix="righe")
        if formset.is_valid():
            formset.save()
            messages.success(request, "Righe MOD.133 salvate.")
            return redirect("gestione_specifiche:mod133_compila", pk=spec.pk)
    else:
        formset = RigaMOD133FormSet(instance=mod, prefix="righe")
    return render(request, "gestione_specifiche/mod133_compila.html",
                  {"spec": spec, "mod": mod, "formset": formset, "C": C})


@login_required
def mod133_riga_add(request, pk: int):
    """HTMX: ritorna una nuova riga vuota del formset all'indice richiesto (solo in flow-down)."""
    spec = get_object_or_404(Specifica, pk=pk)
    if spec.stato != C.STATO_FLOW_DOWN:
        return HttpResponse(status=409)  # MOD.133 congelato fuori dal flow-down
    mod = get_object_or_404(MOD133, specifica=spec)
    try:
        idx = int(request.GET.get("i", "0"))
    except ValueError:
        idx = 0
    formset = RigaMOD133FormSet(instance=mod, prefix="righe")
    form = formset.empty_form
    html = render(request, "gestione_specifiche/partials/_riga_form.html",
                  {"form": form, "index": idx}).content.decode("utf-8")
    # sostituisce il placeholder __prefix__ con l'indice reale
    html = html.replace("__prefix__", str(idx))
    return HttpResponse(html)


def _auto_approva_se_configurata(request, spec, mod) -> bool:
    """#3: se l'auto-approvazione è attiva e c'è un MSO configurato, approva il MOD.133 a suo nome.

    Ritorna True se ha approvato (transizione S2→S3 + audit `auto_approvazione`), False altrimenti.
    La segregazione resta rispettata: l'approvatore di record è l'MSO (≠ compilatore).
    """
    cfg = AutoApprovazioneConfig.get_config()
    if not cfg.attiva or not cfg.approvatore_id:
        return False
    nome = cfg.approvatore.get_full_name() or cfg.approvatore.username
    # Data di approvazione "umanizzata": primo giorno lavorativo dopo la compilazione,
    # ora casuale in orario ufficio. Vive SOLO sul campo documento (mod.data_approvazione):
    # l'audit immutabile EventoSpecifica NON viene toccato.
    from .date_utils import next_business_datetime

    base = mod.data_chiusura_compilazione or timezone.now()
    data_appr = next_business_datetime(base)
    try:
        with transaction.atomic():
            mod.approvatore_id = cfg.approvatore_id
            mod.esito = C.ESITO_APPROVATO
            mod.data_approvazione = data_appr
            mod.save(update_fields=["approvatore", "esito", "data_approvazione", "updated_at"])
            spec.approva_flow_down(attore=cfg.approvatore)
            spec.save()
            EventoSpecifica.objects.create(
                specifica=spec, stato_da=C.STATO_FLOW_DOWN, stato_a=spec.stato, attore=request.user,
                trigger="auto_approvazione",
                payload={"auto": True, "per_conto_di": nome,
                         "avviata_da": (request.user.get_full_name() or request.user.username),
                         "data_approvazione": data_appr.isoformat()},
            )
    except (TransitionNotAllowed, ValidationError) as exc:
        messages.error(request, f"Auto-approvazione non riuscita: {exc}")
        return False
    # #3 + F6b-2: se il deposito automatico è attivo, deposita la forma "approvato" (best-effort).
    try:
        from .composito_deposito import accoda_deposito_auto
        accoda_deposito_auto(spec, attore=cfg.approvatore)
    except Exception:  # noqa: BLE001
        pass
    messages.success(request, f"MOD.133 approvato automaticamente per conto di {nome}.")
    return True


@login_required
@require_POST
def mod133_chiudi(request, pk: int):
    """Chiusura compilazione: firma compilatore + data, pronta per approvazione (solo in flow-down)."""
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_FLOW_DOWN])
    if resp:
        return resp
    mod = get_object_or_404(MOD133, specifica=spec)
    if not mod.compilatore_id:
        mod.compilatore = request.user
    mod.data_chiusura_compilazione = timezone.now()
    mod.save(update_fields=["compilatore", "data_chiusura_compilazione", "updated_at"])
    from .ai_storico import registra_esito_compilazione

    registra_esito_compilazione(spec, user=request.user)
    vai_approva = request.POST.get("vai") == "approva"
    # #3: se l'auto-approvazione e' attiva, "Procedi con l'approvazione" approva a nome dell'MSO.
    if vai_approva and _auto_approva_se_configurata(request, spec, mod):
        return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    messages.success(request, "Compilazione chiusa: in attesa di approvazione.")
    # #7: "Procedi con l'approvazione" = chiudi + vai diretto alla pagina di approvazione.
    if vai_approva:
        return redirect("gestione_specifiche:mod133_approva", pk=spec.pk)
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


@login_required
def mod133_approva(request, pk: int):
    """Approvazione/respingimento del flow-down (approvatore ≠ compilatore)."""
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_FLOW_DOWN])
    if resp:
        return resp
    mod = get_object_or_404(MOD133, specifica=spec)
    righe = list(mod.righe.all())
    extra = {
        "righe": righe,
        "n_impatto": sum(1 for r in righe if r.impatto_documenti or r.impatto_operativo or r.genera_ofi),
        # Guardia di segregazione dei compiti: l'approvatore deve essere ≠ compilatore.
        "guard_attiva": bool(mod.compilatore_id and mod.compilatore_id == request.user.id),
        "C": C,
    }
    if request.method != "POST":
        return render(request, "gestione_specifiche/mod133_approva.html",
                      {"spec": spec, "mod": mod, "form": ApprovazioneForm(), **extra})

    form = ApprovazioneForm(request.POST)
    if not form.is_valid():
        return render(request, "gestione_specifiche/mod133_approva.html",
                      {"spec": spec, "mod": mod, "form": form, **extra})

    esito = form.cleaned_data["esito"]
    note = form.cleaned_data.get("note", "")
    # Segregazione dei compiti: l'approvatore deve essere diverso dal compilatore.
    if esito == C.ESITO_APPROVATO and mod.compilatore_id == request.user.id:
        messages.error(request, "L'approvatore deve essere diverso dal compilatore.")
        return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
    # Esito + transizione ATOMICI: se la transizione FSM fallisce, l'esito/approvatore/data NON
    # restano persistiti (evita "Approvato" su un flow-down ancora in S2). L'approvatore prende
    # in carico l'approvazione ('dito').
    try:
        with transaction.atomic():
            mod.approvatore = request.user
            mod.esito = esito
            mod.data_approvazione = timezone.now()
            mod.save(update_fields=["approvatore", "esito", "data_approvazione", "updated_at"])
            if esito == C.ESITO_APPROVATO:
                spec.approva_flow_down(attore=request.user)
            else:
                spec.respingi_flow_down(attore=request.user, motivo=note)
            spec.save()
        messages.success(request, "Esito registrato.")
        # F6b-2: se abilitato, deposita la forma "approvato" (MOD.133 + originale) sulla share.
        # Best-effort e gated dal flag: un problema di deposito non tocca l'approvazione (gia' committata).
        if esito == C.ESITO_APPROVATO:
            from .composito_deposito import accoda_deposito_auto

            if accoda_deposito_auto(spec, attore=request.user):
                messages.info(request, "Deposito del composito ufficiale (MOD.133) sulla share avviato in background: "
                                       "a deposito riuscito compare nello storico della specifica.")
    except (TransitionNotAllowed, ValidationError) as exc:
        messages.error(request, f"Operazione non consentita: {exc}")
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


# ---------------------------------------------------------------------------
# F5 — OFI → MOD.174 + sotto-flusso documento CN
# ---------------------------------------------------------------------------

@login_required
@require_POST
def riga_genera_ofi(request, pk: int, riga_id: int):
    """Genera l'OFI per una riga con impatto, SU CONFERMA (mai automatica); solo in validita' (S3)."""
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_IN_VALIDITA])
    if resp:
        return resp
    riga = get_object_or_404(RigaMOD133, pk=riga_id, mod133__specifica=spec)
    try:
        azione = crea_ofi_da_riga(riga, attore=request.user)
        messages.success(request, f"OFI {azione.ofi} generato per la riga «{riga.argomento}».")
    except ValidationError as exc:
        messages.error(request, f"Impossibile generare l'OFI: {exc.messages[0] if exc.messages else exc}")
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


@login_required
@require_POST
def riga_documento_add(request, pk: int, riga_id: int):
    """Aggiunge un documento CN **ulteriore** a una riga MOD.133 (4.1).

    Modificabile solo durante il flow-down (S2), come le righe: dopo l'approvazione
    il MOD.133 è congelato.
    """
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_FLOW_DOWN])
    if resp:
        return resp
    riga = get_object_or_404(RigaMOD133, pk=riga_id, mod133__specifica=spec)
    from .models import RigaMOD133Documento
    codice = (request.POST.get("codice_documento") or "").strip()[:150]
    if codice:
        RigaMOD133Documento.objects.create(
            riga=riga, codice_documento=codice,
            rif_paragrafo=(request.POST.get("rif_paragrafo") or "").strip()[:100],
        )
        messages.success(request, f"Documento «{codice}» aggiunto alla riga.")
    else:
        messages.error(request, "Indicare il codice del documento CN.")
    return redirect("gestione_specifiche:mod133_compila", pk=spec.pk)


@login_required
@require_POST
def riga_documento_delete(request, pk: int, documento_id: int):
    """Rimuove un documento CN ulteriore da una riga MOD.133 (4.1). Solo in flow-down."""
    spec = get_object_or_404(Specifica, pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_FLOW_DOWN])
    if resp:
        return resp
    from .models import RigaMOD133Documento
    doc = get_object_or_404(RigaMOD133Documento, pk=documento_id, riga__mod133__specifica=spec)
    doc.delete()
    messages.success(request, "Documento rimosso dalla riga.")
    return redirect("gestione_specifiche:mod133_compila", pk=spec.pk)


@login_required
@require_POST
def azione_ofi_approva(request, azione_id: int):
    """Approva/respinge il sotto-flusso documento CN (modo da APPROVAZIONE_DOC_CN_MODE)."""
    azione = get_object_or_404(
        AzioneOFI.objects.select_related("riga_mod133__mod133__specifica"), pk=azione_id)
    spec = azione.riga_mod133.mod133.specifica
    esito = request.POST.get("esito", "")  # M7: nessun default 'approvata' -> l'esito va esplicitato
    try:
        approva_azione_ofi(azione, approvatore=request.user, esito=esito)
        messages.success(request, f"Azione OFI {azione.ofi}: {azione.get_stato_display()}.")
    except ValidationError as exc:
        messages.error(request, f"Operazione non consentita: {exc.messages[0] if exc.messages else exc}")
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


# ---------------------------------------------------------------------------
# F6 — Distribuzione + tracciamento copie
# ---------------------------------------------------------------------------

@login_required
def distribuzione_nuova(request, pk: int):
    """Crea una distribuzione tracciata; per le cartacee applica la regola copie
    (warning + deroga giustificata, no blocco rigido)."""
    from .distribuzione import copie_distribuite_rev_precedente
    spec = get_object_or_404(Specifica.objects.select_related("revisione_precedente"), pk=pk)
    resp = _blocca_fuori_stato(request, spec, [C.STATO_IN_VALIDITA])
    if resp:
        return resp
    deroga_richiesta = False
    if request.method == "POST":
        form = DistribuzioneForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                dist = crea_distribuzione(
                    spec, canale=cd["canale"], reparti=cd["destinatari"],
                    cartacea=cd["cartacea"],
                    n_copie_distribuite=cd.get("n_copie_distribuite") or 0,
                    n_copie_ritirate=cd.get("n_copie_ritirate") or 0,
                    deroga_giustificazione=cd.get("deroga_giustificazione", ""),
                    attore=request.user,
                )
                if dist.deroga_giustificazione:
                    messages.warning(request, "Distribuzione registrata CON deroga sulle copie.")
                else:
                    messages.success(request, "Distribuzione registrata.")
                return redirect("gestione_specifiche:dettaglio", pk=spec.pk)
            except DerogaCopieRichiesta as exc:
                deroga_richiesta = True
                messages.warning(
                    request,
                    f"Copie non corrispondenti: la revisione precedente aveva {exc.attese} copie "
                    f"distribuite ma ne risultano {exc.ritirate} ritirate. Inserisci una "
                    f"giustificazione di deroga per procedere.",
                )
    else:
        form = DistribuzioneForm()
    return render(request, "gestione_specifiche/distribuzione_form.html",
                  {"spec": spec, "form": form, "deroga_richiesta": deroga_richiesta,
                   "copie_attese": copie_distribuite_rev_precedente(spec),
                   "distribuzioni": spec.distribuzioni.prefetch_related("destinatari"),
                   "C": C})


# ---------------------------------------------------------------------------
# F7 — Azioni di stato SSR (inline) + storico consultabile + export
# ---------------------------------------------------------------------------

def _esegui_transizione(request, spec, azione_label, fn, **kwargs):
    try:
        fn(attore=request.user, **kwargs)
        spec.save()
        messages.success(request, f"{azione_label} eseguita.")
    except (TransitionNotAllowed, ValidationError) as exc:
        msg = exc.messages[0] if isinstance(exc, ValidationError) and exc.messages else str(exc)
        messages.error(request, f"Operazione non consentita: {msg}")


@login_required
@require_POST
def sospendi_view(request, pk: int):
    spec = get_object_or_404(Specifica, pk=pk)
    motivo = request.POST.get("motivo", "").strip()
    _esegui_transizione(request, spec, "Sospensione", spec.sospendi,
                        motivo=motivo, data=timezone.now().date())
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


@login_required
@require_POST
def ripristina_view(request, pk: int):
    spec = get_object_or_404(Specifica, pk=pk)
    motivo = request.POST.get("motivo", "").strip()
    _esegui_transizione(request, spec, "Ripristino", spec.ripristina, motivo=motivo)
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


@login_required
@require_POST
def annulla_view(request, pk: int):
    spec = get_object_or_404(Specifica, pk=pk)
    motivo = request.POST.get("motivo", "").strip()
    _esegui_transizione(request, spec, "Annullamento", spec.annulla, motivo=motivo)
    return redirect("gestione_specifiche:dettaglio", pk=spec.pk)


def _catena_revisioni(spec: Specifica):
    """Restituisce la catena lineare di revisioni dalla radice all'ultima."""
    radice = spec
    visti = set()
    while radice.revisione_precedente_id and radice.revisione_precedente_id not in visti:
        visti.add(radice.id)
        radice = radice.revisione_precedente
    catena, nodo, visti2 = [], radice, set()
    while nodo is not None and nodo.id not in visti2:
        visti2.add(nodo.id)
        catena.append(nodo)
        nodo = nodo.revisioni_successive.order_by("data_inserimento").first()
    return catena


def _ricostruzione_punto_nel_tempo(spec: Specifica):
    """Ultimo snapshot dei metadati di quando la specifica era 'In validità'
    (dal payload di EventoSpecifica), per ricostruire il punto-nel-tempo."""
    evt = (
        spec.eventi.filter(stato_a=C.STATO_IN_VALIDITA).order_by("-timestamp").first()
        or spec.eventi.order_by("-timestamp").first()
    )
    if evt and isinstance(evt.payload, dict):
        return evt.payload.get("snapshot")
    return None


@login_required
def scheda_storico(request, pk: int):
    spec = get_object_or_404(Specifica.objects.select_related("mod133"), pk=pk)
    mod = MOD133.objects.filter(specifica=spec).first()
    azioni_ofi = AzioneOFI.objects.filter(riga_mod133__mod133=mod) if mod else []
    context = {
        "spec": spec,
        "catena": _catena_revisioni(spec),
        "eventi": eventi_umanizzati(spec, mod),
        "righe": mod.righe.all() if mod else [],
        "azioni_ofi": azioni_ofi,
        "distribuzioni": spec.distribuzioni.prefetch_related("destinatari"),
        "snapshot": _ricostruzione_punto_nel_tempo(spec),
        "C": C,
    }
    return render(request, "gestione_specifiche/scheda_storico.html", context)


@login_required
def storico_export_csv(request, pk: int):
    spec = get_object_or_404(Specifica, pk=pk)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="storico_{spec.codice}_{spec.revisione or "0"}.csv"'
    response.write("﻿")  # BOM per Excel
    writer = safe_csv_writer(response, delimiter=";")
    writer.writerow(["timestamp", "stato_da", "stato_a", "trigger", "attore", "payload"])
    for e in spec.eventi.all():
        writer.writerow([
            e.timestamp.isoformat(), e.stato_da, e.stato_a, e.trigger,
            str(e.attore or ""), json.dumps(e.payload, ensure_ascii=False),
        ])
    return response


@login_required
def storico_export_pdf(request, pk: int):
    spec = get_object_or_404(Specifica, pk=pk)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 50
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, f"Storico specifica {spec.codice} rev.{spec.revisione or '0'}")
    y -= 18
    c.setFont("Helvetica", 9)
    c.drawString(40, y, f"{spec.titolo} — stato attuale: {spec.get_stato_display()}")
    y -= 24
    c.setFont("Helvetica-Bold", 10)
    c.drawString(40, y, "Cronologia eventi (audit ISO 9001 / EN 9100)")
    y -= 16
    c.setFont("Helvetica", 8)
    for e in spec.eventi.all():
        if y < 50:
            c.showPage()
            y = height - 50
            c.setFont("Helvetica", 8)
        riga = f"{e.timestamp:%Y-%m-%d %H:%M}  {e.stato_da or '-'} -> {e.stato_a}  [{e.trigger}]  {e.attore or ''}"
        c.drawString(40, y, riga[:120])
        y -= 12
    c.showPage()
    c.save()
    buf.seek(0)
    return FileResponse(buf, as_attachment=True,
                        filename=f"storico_{spec.codice}_{spec.revisione or '0'}.pdf",
                        content_type="application/pdf")


# ---------------------------------------------------------------------------
# F9 — Copilota AI locale (proposte; l'umano valida e firma — mai auto-applicate)
# ---------------------------------------------------------------------------

@login_required
def ai_precompila_mod133(request, pk: int):
    """Proposta AI di righe MOD.133 dal PDF (JSON). NON salva nulla."""
    spec = get_object_or_404(Specifica, pk=pk)
    proposta = proponi_righe_mod133(spec)
    proposta["nota"] = "Proposta AI: rivedi e inserisci manualmente. Nessuna riga è stata salvata."
    from .ai_storico import registra_proposta_righe

    registra_proposta_righe(spec, proposta["righe"], user=request.user)
    return JsonResponse(proposta)


@login_required
def ai_proponi_tag(request, pk: int):
    """Proposta AI del TAG di processo (JSON). NON salva nulla."""
    spec = get_object_or_404(Specifica, pk=pk)
    testo = f"{spec.titolo}\n{spec.note}\n{spec.cliente}"
    proposta = proponi_tag(testo, spec=spec)
    proposta["nota"] = "Proposta AI: applica il TAG manualmente se corretto. Nessuna modifica salvata."
    from .ai_storico import registra_proposta_tag

    registra_proposta_tag(spec, proposta["tag"], user=request.user)
    return JsonResponse(proposta)


@login_required
def ai_diff_mod133(request, pk: int):
    """Proposta AI di righe MOD.133 dal DIFF rev. precedente ↔ nuova (JSON). NON salva nulla.

    Usa `spec.revisione_precedente` come termine di confronto (F5). Il diff a paragrafi è
    deterministico; l'AI interpreta i cambiamenti in righe MOD.133 (proposta, l'umano firma).
    """
    spec = get_object_or_404(Specifica, pk=pk)
    proposta = proponi_righe_da_diff(spec)
    from .ai_storico import registra_proposta_righe

    registra_proposta_righe(spec, proposta["righe"], user=request.user)
    proposta.setdefault(
        "nota",
        "Proposta AI dal confronto con la revisione precedente: rivedi e inserisci manualmente. "
        "Nessuna riga è stata salvata.",
    )
    return JsonResponse(proposta)


@login_required
def guida(request):
    """Guida operativa (HTML autoconsistente) alla gestione Specifiche/MOD.133."""
    return render(request, "gestione_specifiche/guida.html")


@login_required
def composito_preview(request, pk: int):
    """F6b-1: ANTEPRIMA scaricabile del composito ufficiale — NESSUNA scrittura sulla share.

    Forma "approvato" ([pagina MOD.133] + originale) se il MOD.133 e' approvato; altrimenti forma
    "in attesa" ([cover] + originale + filigrana). Anteprima NON protetta (la cifratura e' solo sul
    file depositato sulla share, F6b-2): qui serve solo a vedere il layout risultante.
    """
    spec = get_object_or_404(Specifica, pk=pk)
    from .composito import componi_attesa_da_spec, componi_composito_da_spec

    mod = MOD133.objects.filter(specifica=spec).first()
    approvato = bool(mod and mod.esito == C.ESITO_APPROVATO)
    try:
        if approvato:
            pdf = componi_composito_da_spec(spec, proteggi=False)
            nome = f"{spec.codice}_composito_MOD133.pdf"
        else:
            pdf = componi_attesa_da_spec(spec, proteggi=False)
            nome = f"{spec.codice}_in_attesa_MOD133.pdf"
    except ValueError as exc:
        messages.error(request, f"Anteprima composito non disponibile: {exc}")
        return redirect("gestione_specifiche:dettaglio", pk=spec.pk)

    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{nome}"'
    return resp


@login_required
def cartella_suggerita(request):
    """HTMX (Fase 2 mappatura): partial con la cartella share mappata/suggerita per un cliente.

    Cliente già in memoria → mostra la cartella confermata (campo nascosto). Cliente nuovo → menu
    con le cartelle REALI (suggerite in cima), da confermare: la scelta viene ricordata al salvataggio.
    """
    from .cartelle_cliente import cartelle_disponibili, risolvi, suggerisci
    from .models import ClienteCartellaShare

    from .cartelle_cliente import share_raggiungibile

    cliente = (request.GET.get("cliente") or "").strip()
    mappata = ""
    suggerite: list[str] = []
    altre: list[str] = []
    share_giu = False
    if cliente:
        share_giu = not share_raggiungibile()
        _path, fonte = risolvi(cliente)
        m = ClienteCartellaShare.objects.filter(cliente__iexact=cliente, attivo=True).first()
        # Share giù: la mappatura confermata resta valida, non si sa solo se la
        # cartella esiste ancora. Meglio tenerla che proporre di sceglierne un'altra.
        mappata = m.cartella if (m and fonte in ("mappatura", "share_non_raggiungibile")) else ""
        if not mappata:
            suggerite = suggerisci(cliente)
        disponibili = cartelle_disponibili()
        altre = [c for c in disponibili if c not in suggerite]
    return render(request, "gestione_specifiche/partials/_cartella_suggerita.html",
                  {"cliente": cliente, "mappata": mappata, "suggerite": suggerite, "altre": altre,
                   "share_giu": share_giu})


def _salva_mappatura_cartella(request, spec):
    """Conferma/ricorda la mappatura cliente→cartella dalla POST del form (Fase 2)."""
    cart = (request.POST.get("cartella_share") or "").strip()
    cliente = (getattr(spec, "cliente", "") or "").strip()
    if cart and cliente:
        from .cartelle_cliente import salva_mappatura
        salva_mappatura(cliente, cart, note="confermata da form")


@login_required
def composito_thumb(request, pk: int):
    """Miniatura PNG della 1a pagina del composito (anteprima in-portale). NESSUNA scrittura share."""
    spec = get_object_or_404(Specifica, pk=pk)
    from .composito import componi_attesa_da_spec, componi_composito_da_spec

    mod = MOD133.objects.filter(specifica=spec).first()
    approvato = bool(mod and mod.esito == C.ESITO_APPROVATO)
    try:
        pdf = (componi_composito_da_spec(spec, proteggi=False) if approvato
               else componi_attesa_da_spec(spec, proteggi=False))
    except ValueError:
        raise Http404("Anteprima composito non disponibile")

    import fitz

    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        pix = doc.load_page(0).get_pixmap(matrix=fitz.Matrix(0.7, 0.7))
        png = pix.tobytes("png")
    finally:
        doc.close()
    resp = HttpResponse(png, content_type="image/png")
    resp["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------------------
# Dashboard direzionale KPI qualità (ISO 9001 / EN 9100)
# ---------------------------------------------------------------------------

_MESI_IT = ["", "Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"]


def _scala(valore, massimo, px):
    """Altezza/larghezza in px proporzionale (per le barre dei grafici)."""
    if not massimo:
        return 0
    return max(2, round(px * (valore / massimo)))


@login_required
def kpi(request):
    """Dashboard direzionale: KPI di processo sulle specifiche (dati reali)."""
    oggi = timezone.localdate()
    now = timezone.localtime()

    per_stato = dict(
        Specifica.objects.values_list("stato").order_by().annotate(n=Count("id"))
    )
    n_attive = sum(per_stato.get(s, 0) for s in C.STATI_ATTIVI)

    # OFI aperti (sotto-flusso documento CN non ancora chiuso) + clienti coinvolti.
    aperti = azioni_ofi_aperte()
    n_ofi_aperti = aperti.count()
    cli_field = "riga_mod133__mod133__specifica__cliente"
    n_clienti_ofi = aperti.exclude(**{f"{cli_field}": ""}).values(cli_field).distinct().count()
    ofi_cli_raw = list(
        aperti.values(cli_field).order_by().annotate(n=Count("id")).order_by("-n")[:5]
    )
    max_ofi = max([r["n"] for r in ofi_cli_raw], default=0)
    ofi_per_cliente = [
        {"cliente": r[cli_field] or "—", "n": r["n"], "h": _scala(r["n"], max_ofi, 112)}
        for r in ofi_cli_raw
    ]

    # Tempo medio flow-down (gg): da avvio (timer_anchor) ad approvazione.
    durate = []
    durate_per_mese = {}
    for mod in MOD133.objects.filter(timer_anchor__isnull=False, data_approvazione__isnull=False):
        giorni = (mod.data_approvazione - mod.timer_anchor).days
        if giorni < 0:
            continue
        durate.append(giorni)
        chiave = (mod.data_approvazione.year, mod.data_approvazione.month)
        durate_per_mese.setdefault(chiave, []).append(giorni)
    tempo_medio = round(sum(durate) / len(durate), 1) if durate else 0

    # Trend tempo medio flow-down — ultimi 6 mesi.
    trend = []
    anno, mese = now.year, now.month
    mesi_chiave = []
    for _ in range(6):
        mesi_chiave.append((anno, mese))
        mese -= 1
        if mese == 0:
            mese = 12
            anno -= 1
    mesi_chiave.reverse()
    valori_trend = []
    for (a, m) in mesi_chiave:
        vals = durate_per_mese.get((a, m), [])
        media = round(sum(vals) / len(vals), 1) if vals else 0
        valori_trend.append(media)
    max_trend = max(valori_trend, default=0)
    for (a, m), val in zip(mesi_chiave, valori_trend):
        trend.append({"label": _MESI_IT[m], "val": val, "h": _scala(val, max_trend, 100)})

    # Specifiche in ritardo: in validità con verifica scaduta.
    n_ritardo = filtra_verifica(Specifica.objects.all(), VERIFICA_SCADUTA, oggi).count()
    pct_ritardo = round(100 * n_ritardo / n_attive, 1) if n_attive else 0

    # Distribuzione per stato (barre orizzontali).
    voci = [
        ("In validità", C.STATO_IN_VALIDITA, "#2f9e6f"),
        ("Superate", C.STATO_SUPERATO, "#b3bdcc"),
        ("In flow-down", C.STATO_FLOW_DOWN, "#1f87cd"),
        ("Bozza", C.STATO_BOZZA, "#8794a8"),
        ("Sospese", C.STATO_SOSPESO, "#d9912a"),
    ]
    max_stato = max([per_stato.get(s, 0) for _, s, _ in voci], default=0)
    dist_stato = [
        {"label": lbl, "stato": s, "n": per_stato.get(s, 0), "colore": col,
         "pct": _scala(per_stato.get(s, 0), max_stato, 100)}
        for lbl, s, col in voci
    ]

    # Verifiche periodiche in scadenza per fascia (≤30 / 31–60 / 61–90 gg): stessa funzione
    # del filtro ?verifica=f30|f60|f90 dell'elenco.
    verifiche = {
        chiave: filtra_verifica(Specifica.objects.all(), chiave, oggi).count() for chiave in VERIFICA_FASCE
    }

    # Azioni in scadenza (tabella sintetica).
    azioni_scad = []
    for spec in Specifica.objects.filter(
        stato=C.STATO_IN_VALIDITA, data_verifica__isnull=False,
        data_verifica__lte=oggi + timedelta(days=90)).order_by("data_verifica")[:6]:
        gg = (spec.data_verifica - oggi).days
        azioni_scad.append({
            "codice": spec.codice, "revisione": spec.revisione, "pk": spec.pk,
            "cliente": spec.cliente or spec.get_fonte_display(),
            "azione": "Verifica periodica", "gg": gg,
            "urg": "danger" if gg <= 7 else ("warn" if gg <= 30 else "flat"),
        })
    for mod in MOD133.objects.select_related("specifica").filter(
        data_chiusura_compilazione__isnull=False, data_approvazione__isnull=True,
        specifica__stato=C.STATO_FLOW_DOWN)[:4]:
        azioni_scad.append({
            "codice": mod.specifica.codice, "revisione": mod.specifica.revisione,
            "pk": mod.specifica.pk,
            "cliente": mod.specifica.cliente or mod.specifica.get_fonte_display(),
            "azione": "Approvazione MOD.133", "gg": None, "urg": "flat",
        })

    context = {
        "kpi": {
            "attive": n_attive, "attive_delta": per_stato.get(C.STATO_FLOW_DOWN, 0),
            "ofi_aperti": n_ofi_aperti, "ofi_clienti": n_clienti_ofi,
            "tempo_medio": tempo_medio,
            "ritardo_pct": pct_ritardo, "ritardo_n": n_ritardo,
        },
        "dist_stato": dist_stato,
        "trend": trend,
        "ofi_per_cliente": ofi_per_cliente,
        "verifiche": verifiche,
        "azioni_scad": azioni_scad,
        "C": C,
    }
    return render(request, "gestione_specifiche/kpi.html", context)


@login_required
def ricerca_semantica_view(request):
    """Ricerca semantica sull'archivio specifiche (sola lettura)."""
    q = request.GET.get("q", "").strip()
    risultati = ricerca_semantica(q) if q else []
    if request.GET.get("format") == "json" or request.headers.get("HX-Request"):
        return JsonResponse({"query": q, "risultati": risultati})
    return render(request, "gestione_specifiche/ricerca.html",
                  {"q": q, "risultati": risultati})
