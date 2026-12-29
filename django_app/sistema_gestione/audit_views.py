"""Viste fail-closed della Fase 2: audit interni EN 9100."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action

from .acl_bootstrap import PERM_AUDIT_APPROVA, PERM_AUDIT_EDIT, PERM_AUDIT_ESEGUI, PERM_AUDIT_VIEW
from .audit_exports import piano_audit_pdf, piano_isms_pdf, programma_pdf, rapporto_audit_pdf, rapporto_isms_pdf
from .audit_forms import (
    AuditAgendaForm,
    AuditDomandaAggiuntivaForm,
    AuditEsitoForm,
    AuditForm,
    AuditPersonaForm,
    AuditRapportoForm,
    AuditorForm,
    ComunicazioneAuditForm,
    ProgrammaAuditForm,
    RigaProgrammaForm,
    ValutazioneRddForm,
)
from .forms import CopiaFirmataForm
from .models import (
    Audit,
    AuditAgenda,
    AuditEsito,
    AuditPersona,
    Auditor,
    CellaProgramma,
    ChecklistModello,
    Processo,
    ProgrammaAudit,
    RigaProgramma,
)
from .services import requisiti, ripresa
from .services import audit as service
from .services import audit_automation as automation
from .services import procedure
from .services.qualifiche import tipo_auditor_id
from .views import MODULE, _has_perm, _nega

logger = logging.getLogger(__name__)

def _deny(request):
    return _nega(request, "Non hai i permessi richiesti per gli audit interni.")


def _assigned_executor(request, audit: Audit) -> bool:
    return _has_perm(request, PERM_AUDIT_ESEGUI) and (
        request.user.is_superuser or audit.utente_e_auditor(request.user)
    )


def _audit_url(audit: Audit, anchor: str = "") -> str:
    url = reverse("sistema_gestione:audit_dettaglio", kwargs={"pk": audit.pk})
    return f"{url}#{anchor}" if anchor else url


def _rapporto_modificabile(audit: Audit) -> bool:
    return (
        audit.stato in {Audit.STATO_IN_CORSO, Audit.STATO_RAPPORTO}
        and not audit.rapporto_firmato_auditor_il
    )


def _puo_convalidare_ente(request, audit: Audit) -> bool:
    if _has_perm(request, PERM_AUDIT_APPROVA):
        return True
    email = (getattr(request.user, "email", "") or "").strip()
    return bool(
        email
        and _has_perm(request, PERM_AUDIT_VIEW)
        and audit.persone.filter(ruolo=AuditPersona.RUOLO_PROCESSO, email__iexact=email).exists()
    )


def _rapporto_firmato_redirect(request, audit: Audit):
    messages.error(request, "Il rapporto firmato non è modificabile: riaprilo prima di apportare variazioni.")
    return redirect(_audit_url(audit, "rapporto"))


@login_required
def audit_index(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    oggi = timezone.localdate()
    try:
        anno = int(request.GET.get("anno") or oggi.year)
    except (TypeError, ValueError):
        anno = oggi.year
    programmi = ProgrammaAudit.objects.filter(anno=anno).order_by("-revisione")
    audit = Audit.objects.filter(data_inizio__year=anno).select_related("lead_auditor", "programma")
    # Le tessere filtrano l'elenco «Audit» qui sotto con la stessa condizione del numero.
    filtri_stato = {
        "programmati": audit.exclude(stato=Audit.STATO_ANNULLATO),
        "chiusi": audit.filter(stato=Audit.STATO_CHIUSO),
    }
    stato = request.GET.get("stato", "")
    if stato not in filtri_stato:
        stato = ""
    return render(request, "sistema_gestione/pages/audit_index.html", {
        "page_title": "Audit interni",
        "anno": anno,
        "programmi": programmi,
        "audit_list": filtri_stato[stato] if stato else audit,
        "stato": stato,
        "n_audit_anno": audit.count(),
        "auditor_attivi": Auditor.objects.filter(attivo=True).count(),
        "audit_chiusi": filtri_stato["chiusi"].count(),
        "audit_programmati": filtri_stato["programmati"].count(),
        "da_verificare": [r for r in automation.priorita_processi(Processo.objects.filter(attivo=True))
                          if r["mesi_dall_ultimo"] is None or r["oltre_frequenza"]],
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
        "puo_eseguire": _has_perm(request, PERM_AUDIT_ESEGUI),
        "puo_approvare": _has_perm(request, PERM_AUDIT_APPROVA),
    })


# ---------------------------------------------------------------------------
# Auditor
# ---------------------------------------------------------------------------

@login_required
def auditor_elenco(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    auditor_list = Auditor.objects.select_related("user", "approvato_ceo_da")
    # «?attivi=1» dalla tessera «Auditor attivi» degli Audit interni.
    solo_attivi = request.GET.get("attivi") == "1"
    if solo_attivi:
        auditor_list = auditor_list.filter(attivo=True)
    return render(request, "sistema_gestione/pages/auditor_elenco.html", {
        "page_title": "Auditor",
        "auditor_list": auditor_list,
        "solo_attivi": solo_attivi,
        "formazione_collegata": bool(tipo_auditor_id()),
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
        "puo_approvare": _has_perm(request, PERM_AUDIT_APPROVA),
    })


@login_required
def auditor_modifica(request, pk: int | None = None):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    auditor = get_object_or_404(Auditor, pk=pk) if pk else Auditor()
    form = AuditorForm(request.POST or None, instance=auditor)
    if request.method == "POST" and form.is_valid():
        auditor = form.save()
        log_action(request, "auditor_salvato", MODULE, {"auditor": auditor.nome}, oggetto=auditor)
        messages.success(request, "Auditor salvato.")
        return redirect("sistema_gestione:auditor_elenco")
    return render(request, "sistema_gestione/pages/audit_form.html", {
        "page_title": "Nuovo auditor" if not pk else f"Auditor - {auditor.nome}",
        "form": form,
        "indietro": reverse("sistema_gestione:auditor_elenco"),
    })


@login_required
@require_POST
@transaction.atomic
def auditor_approva_esterno(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_APPROVA):
        return _deny(request)
    auditor = get_object_or_404(Auditor, pk=pk, interno=False)
    auditor.approvato_ceo_da = request.user
    auditor.approvato_ceo_il = timezone.now()
    auditor.save(update_fields=["approvato_ceo_da", "approvato_ceo_il", "updated_at"])
    log_action(request, "auditor_esterno_approvato", MODULE, {"auditor": auditor.nome}, oggetto=auditor)
    messages.success(request, "Auditor esterno approvato dalla Direzione.")
    return redirect("sistema_gestione:auditor_elenco")


# ---------------------------------------------------------------------------
# Programma MOD.034
# ---------------------------------------------------------------------------

@login_required
def programma_nuovo(request):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    form = ProgrammaAuditForm(request.POST or None, initial={
        "anno": timezone.localdate().year,
        "esclusioni_27002": service.esclusioni_soa_in_vigore(),
    })
    if request.method == "POST" and form.is_valid():
        try:
            programma = service.nuovo_programma(anno=form.cleaned_data["anno"], utente=request.user)
        except service.TransizioneNonAmmessa as exc:
            form.add_error("anno", str(exc))
        else:
            programma.rif_riesame = form.cleaned_data["rif_riesame"]
            programma.periodi = form.cleaned_data["periodi"]
            programma.esclusioni_27002 = form.cleaned_data["esclusioni_27002"]
            programma.save()
            log_action(request, "programma_audit_creato", MODULE, {"anno": programma.anno}, oggetto=programma)
            return redirect("sistema_gestione:programma_dettaglio", pk=programma.pk)
    return render(request, "sistema_gestione/pages/audit_form.html", {
        "page_title": "Nuovo programma audit (MOD.034)", "form": form,
        "indietro": reverse("sistema_gestione:audit_index"),
    })


@login_required
def programma_dettaglio(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    programma = get_object_or_404(
        ProgrammaAudit.objects.select_related(
            "preparato_da", "proposto_da", "approvato_da", "convalidato_da",
        ), pk=pk,
    )
    if request.method == "POST":
        if not _has_perm(request, PERM_AUDIT_EDIT) or not programma.modificabile:
            return _deny(request)
        form = ProgrammaAuditForm(request.POST, instance=programma)
        if form.is_valid():
            form.save()
            log_action(request, "programma_audit_modificato", MODULE, {"campi": form.changed_data}, oggetto=programma)
            messages.success(request, "Programma aggiornato.")
            return redirect("sistema_gestione:programma_dettaglio", pk=pk)
    else:
        form = ProgrammaAuditForm(instance=programma)
    celle = {
        (c.riga_id, c.mese): c
        for c in CellaProgramma.objects.filter(riga__programma=programma).select_related("audit")
    }
    righe = []
    for riga in programma.righe.all():
        righe.append({"riga": riga, "mesi": [celle.get((riga.pk, mese)) for mese in range(1, 13)]})
    return render(request, "sistema_gestione/pages/programma_dettaglio.html", {
        "copertura": procedure.copertura_annuale(programma),
        "page_title": str(programma), "programma": programma, "righe": righe, "mesi": range(1, 13),
        "form": form, "form_firmata": CopiaFirmataForm(),
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT) and programma.modificabile,
        "puo_gestire": _has_perm(request, PERM_AUDIT_EDIT),
        "puo_approvare": _has_perm(request, PERM_AUDIT_APPROVA),
    })


@login_required
def programma_riga(request, programma_pk: int, pk: int | None = None):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    programma = get_object_or_404(ProgrammaAudit, pk=programma_pk, stato=ProgrammaAudit.STATO_BOZZA)
    riga = get_object_or_404(RigaProgramma, pk=pk, programma=programma) if pk else RigaProgramma(programma=programma)
    form = RigaProgrammaForm(request.POST or None, instance=riga)
    if request.method == "POST" and form.is_valid():
        riga = form.save(commit=False)
        riga.programma = programma
        riga.save()
        log_action(request, "programma_riga_salvata", MODULE, {"area": riga.area}, oggetto=programma)
        return redirect("sistema_gestione:programma_dettaglio", pk=programma.pk)
    return render(request, "sistema_gestione/pages/audit_form.html", {
        "page_title": "Riga del programma", "form": form,
        "indietro": reverse("sistema_gestione:programma_dettaglio", kwargs={"pk": programma.pk}),
    })


@login_required
@require_POST
@transaction.atomic
def programma_cella(request, riga_pk: int, mese: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    riga = get_object_or_404(RigaProgramma.objects.select_related("programma"), pk=riga_pk)
    if not riga.programma.modificabile or mese not in range(1, 13):
        return _deny(request)
    stato = (request.POST.get("stato") or "").upper()
    if not stato:
        CellaProgramma.objects.filter(riga=riga, mese=mese, audit__isnull=True).delete()
    elif stato in dict(CellaProgramma.STATO_CHOICES):
        CellaProgramma.objects.update_or_create(riga=riga, mese=mese, defaults={"stato": stato})
    else:
        messages.error(request, "Stato cella non valido.")
    log_action(request, "programma_cella_modificata", MODULE, {"riga": riga.pk, "mese": mese, "stato": stato}, oggetto=riga.programma)
    return redirect("sistema_gestione:programma_dettaglio", pk=riga.programma_id)


def _programma_transizione(request, pk: int, azione, evento: str, messaggio: str):
    if not _has_perm(request, PERM_AUDIT_APPROVA if evento in {"programma_approvato", "programma_convalidato"} else PERM_AUDIT_EDIT):
        return _deny(request)
    programma = get_object_or_404(ProgrammaAudit, pk=pk)
    try:
        azione(programma)
    except service.TransizioneNonAmmessa as exc:
        messages.error(request, str(exc))
    else:
        log_action(request, evento, MODULE, {"stato": programma.stato}, oggetto=programma)
        messages.success(request, messaggio)
    return redirect("sistema_gestione:programma_dettaglio", pk=pk)


@login_required
@require_POST
@transaction.atomic
def programma_proponi(request, pk: int):
    return _programma_transizione(
        request, pk, lambda p: service.proponi_programma(p, utente=request.user),
        "programma_proposto", "Programma proposto alla Direzione.",
    )


@login_required
@require_POST
@transaction.atomic
def programma_approva(request, pk: int):
    return _programma_transizione(
        request, pk, lambda p: service.approva_programma(p, utente=request.user),
        "programma_approvato", "Approvazione della Direzione registrata.",
    )


@login_required
@require_POST
@transaction.atomic
def programma_convalida(request, pk: int):
    return _programma_transizione(
        request, pk, lambda p: service.convalida_programma(p, utente=request.user),
        "programma_convalidato", "Programma convalidato e in vigore.",
    )


@login_required
@require_POST
@transaction.atomic
def programma_nuova_revisione(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    programma = get_object_or_404(ProgrammaAudit, pk=pk)
    try:
        nuova = service.nuova_revisione_programma(
            programma, motivo=request.POST.get("motivo", ""), utente=request.user,
        )
    except service.TransizioneNonAmmessa as exc:
        messages.error(request, str(exc))
        return redirect("sistema_gestione:programma_dettaglio", pk=pk)
    log_action(request, "programma_revisionato", MODULE, {"da": pk, "motivo": nuova.motivo_revisione}, oggetto=nuova)
    return redirect("sistema_gestione:programma_dettaglio", pk=nuova.pk)


@login_required
def programma_export_pdf(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    programma = get_object_or_404(ProgrammaAudit, pk=pk)
    log_action(request, "programma_pdf", MODULE, {"anno": programma.anno, "revisione": programma.revisione}, oggetto=programma)
    response = HttpResponse(programma_pdf(programma), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="MOD034_{programma.anno}_Rev{programma.revisione}.pdf"'
    return response


@login_required
@require_POST
@transaction.atomic
def programma_carica_firmata(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    programma = get_object_or_404(ProgrammaAudit, pk=pk)
    form = CopiaFirmataForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, " ".join(form.errors.get("file", ["File non valido."])))
    else:
        file = form.cleaned_data["file"]
        programma.copia_firmata.save(f"MOD034_{programma.anno}_Rev{programma.revisione}_firmato.pdf", file, save=False)
        programma.copia_firmata_nome = Path(file.name).name[:255]
        programma.copia_firmata_caricata_il = timezone.now()
        programma.save()
        log_action(request, "programma_copia_firmata", MODULE, {}, oggetto=programma)
        messages.success(request, "Copia firmata caricata.")
    return redirect("sistema_gestione:programma_dettaglio", pk=pk)


@login_required
def programma_copia_firmata(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    programma = get_object_or_404(ProgrammaAudit, pk=pk)
    if not programma.copia_firmata:
        raise Http404
    log_action(request, "programma_copia_firmata_scaricata", MODULE, {}, oggetto=programma)
    response = FileResponse(
        programma.copia_firmata.open("rb"), content_type="application/pdf", as_attachment=True,
        filename=f"MOD034_{programma.anno}_Rev{programma.revisione}_firmato.pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------------------------------------------------------------------------
# Piano, esecuzione e rapporto del singolo audit
# ---------------------------------------------------------------------------

def _initial_da_cella(cella: CellaProgramma) -> dict:
    riga, anno = cella.riga, cella.riga.programma.anno
    giorno = date(anno, cella.mese, 15)
    return {
        "programma": riga.programma,
        "righe": [riga],
        "en9100": bool(riga.punti_9100), "iso45001": bool(riga.punti_45001), "iso14001": bool(riga.punti_14001),
        "iso27001": bool(riga.punti_27001), "pdr125": bool(riga.punti_pdr125),
        "processi": riga.area + (f" - {riga.enti}" if riga.enti else ""),
        "processi_catalogo": [riga.processo_id] if riga.processo_id else [],
        "punti_norma": "; ".join(filter(None, [riga.punti_9100, riga.punti_45001, riga.punti_14001, riga.punti_27001, riga.punti_pdr125])),
        "procedure_criteri": riga.altre_normative,
        "data_inizio": giorno,
    }


@login_required
@transaction.atomic
def audit_modifica(request, pk: int | None = None):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk) if pk else Audit(created_by=request.user)
    if pk and audit.stato != Audit.STATO_PIANIFICATO:
        messages.error(request, "Il piano non è più modificabile.")
        return redirect("sistema_gestione:audit_dettaglio", pk=pk)
    cella = None
    if not pk and request.GET.get("cella"):
        cella = get_object_or_404(CellaProgramma.objects.select_related("riga__programma"), pk=request.GET["cella"])
    initial = _initial_da_cella(cella) if cella else None
    if not pk and not cella and request.GET.get("da_audit", "").isdigit():
        precedente = get_object_or_404(Audit.objects.exclude(stato=Audit.STATO_ANNULLATO), pk=int(request.GET["da_audit"]))
        initial = ripresa.dati_iniziali(precedente)
    form = AuditForm(request.POST or None, instance=audit, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            audit = form.save(commit=False)
            if not audit.numero:
                audit.numero = service.prossimo_numero_audit(audit.data_inizio.year, audit.tipo)
            audit.created_by = audit.created_by or request.user
            audit.save()
            form.save_m2m()
            non_attive = ripresa.riprendi(audit) if audit.ripresa_da_id and (not pk or "ripresa_da" in form.changed_data) else []
            service.prepara_nuovo_audit(audit, cella=cella, nuovo=not pk)
            service.invalida_approvazione_piano(audit)
        if non_attive:
            messages.warning(request, "Checklist senza una revisione attiva, non riprese: " + ", ".join(non_attive))
        conflitti = service.conflitti_imparzialita(
            processi=audit.processi, lead=audit.lead_auditor, auditor=audit.auditor.all(),
        )
        if conflitti and audit.imparzialita_deroga_motivo:
            log_action(request, "audit_deroga_imparzialita", MODULE, {
                "conflitti": conflitti, "motivo": audit.imparzialita_deroga_motivo,
            }, oggetto=audit)
        non_qualificati = service.auditor_non_qualificati(
            lead=audit.lead_auditor, auditor=audit.auditor.all(),
        )
        if non_qualificati:
            messages.warning(request, "Auditor non ancora qualificati: " + ", ".join(non_qualificati))
        log_action(request, "audit_salvato", MODULE, {"numero": audit.numero}, oggetto=audit)
        messages.success(request, "Piano di audit salvato.")
        return redirect("sistema_gestione:audit_dettaglio", pk=audit.pk)
    return render(request, "sistema_gestione/pages/audit_form.html", {
        "page_title": "Nuovo audit" if not pk else f"Modifica {audit.numero}",
        "form": form, "indietro": reverse("sistema_gestione:audit_index"),
    })


@login_required
def audit_dettaglio(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    audit = get_object_or_404(
        Audit.objects.select_related("programma", "lead_auditor__user").prefetch_related(
            "auditor__user", "persone", "agenda", "esiti__domanda__sezione", "car_sezioni__sezione",
        ), pk=pk,
    )
    gruppi = []
    esiti_processo = []
    by_section = {}
    for esito in audit.esiti.select_related("domanda__sezione", "sezione", "processo", "ofi").prefetch_related("allegati", "verifiche_efficacia"):
        esito.mancanti = automation.problemi_esito(esito)
        esito.completo = not esito.mancanti and not (esito.esito in AuditEsito.ESITI_RILIEVO and not esito.ofi_id)
        esito.efficacia_label = automation.stato_efficacia(esito) if esito.ofi_id else ""
        sezione = esito.sezione_effettiva
        # Anche i follow-up, che non hanno né processo né sezione: prima non comparivano nella scheda.
        if esito.modello_processo_id or esito.processo_id or not sezione:
            esiti_processo.append(esito)
        if sezione:
            by_section.setdefault(sezione, []).append(esito)
    precedenti = ripresa.precedenti(audit)
    da_riverificare = requisiti.per_audit(audit)
    for gruppo in (esiti_processo, *by_section.values()):
        for esito in gruppo:
            esito.precedente = precedenti.get(esito.pk)
            esito.requisiti = da_riverificare.get(esito.pk, [])
    car = {c.sezione_id: c for c in audit.car_sezioni.all()}
    for sezione in sorted(by_section, key=ChecklistModello.chiave_sezione):
        gruppi.append({"sezione": sezione, "esiti": by_section[sezione], "car": car.get(sezione.pk)})
    executor_assegnato = _assigned_executor(request, audit)
    puo_approvare = _has_perm(request, PERM_AUDIT_APPROVA)
    puo_convalidare_ente = _puo_convalidare_ente(request, audit)
    return render(request, "sistema_gestione/pages/audit_dettaglio.html", {
        "page_title": f"Audit {audit.numero}", "audit": audit, "gruppi": gruppi,
        "esiti_processo": esiti_processo, "versioni_rapporto": audit.versioni_rapporto.all(),
        "puo_verificare_efficacia": executor_assegnato or puo_approvare,
        "contatori": service.contatori_rilievi(audit),
        "completezza": service.verifica_completezza(audit),
        "form_persona": AuditPersonaForm(), "form_agenda": AuditAgendaForm(audit=audit),
        "form_comunicazione": ComunicazioneAuditForm(initial={"metodo": Audit.COM_EMAIL}),
        "form_rapporto": AuditRapportoForm(instance=audit),
        "form_domanda": AuditDomandaAggiuntivaForm(audit=audit),
        "form_valutazione": ValutazioneRddForm(instance=audit),
        "form_firmata": CopiaFirmataForm(),
        **_contesto_fascicolo(request, audit),
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
        "puo_eseguire": executor_assegnato and not audit.rapporto_firmato_auditor_il,
        "puo_approvare": puo_approvare,
        "puo_riaprire_rapporto": bool(
            executor_assegnato
            and audit.rapporto_firmato_auditor_il
            and not audit.rapporto_convalidato_ente_il
            and not audit.rapporto_valutato_rdd_il
        ),
        "puo_convalidare_ente_senza_approvare": puo_convalidare_ente and not puo_approvare,
        "rapporto_modificabile": _rapporto_modificabile(audit),
        "proposte_auditati": _proposte_auditati(request, audit),
        "contatori_isms": _contatori_isms(audit),
    })


def _contesto_fascicolo(request, audit) -> dict:
    from .esterni_forms import DocumentoAuditForm
    from .fascicolo_views import documenti_attivi, puo_gestire, puo_vedere

    vede = puo_vedere(request, audit)
    return {"documenti": documenti_attivi(audit) if vede else [], "documenti_visibili": vede,
            "documento_form": DocumentoAuditForm(), "puo_gestire_documenti": puo_gestire(request, audit)}


def _contatori_isms(audit) -> dict | None:
    if not audit.is_isms:
        return None
    from .services.audit_isms import contatori_isms

    return contatori_isms(audit)


def _proposte_auditati(request, audit) -> list:
    """Owner ed esecutori dei processi dell'audit dalla struttura organizzativa (solo piano modificabile). Fail-safe."""
    if audit.stato != Audit.STATO_PIANIFICATO or not _has_perm(request, PERM_AUDIT_EDIT):
        return []
    from anagrafica.services.struttura_processo import proposte_auditati

    try:
        return proposte_auditati(audit)
    except Exception:
        return []


@login_required
@require_POST
@transaction.atomic
def audit_persona_salva(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk, stato=Audit.STATO_PIANIFICATO)
    form = AuditPersonaForm(request.POST)
    if form.is_valid():
        persona = form.save(commit=False)
        persona.audit = audit
        persona.save()
        service.invalida_approvazione_piano(audit)
        log_action(request, "audit_persona_aggiunta", MODULE, {"ruolo": persona.ruolo}, oggetto=audit)
    else:
        messages.error(request, "Persona non valida: " + " ".join(sum(form.errors.values(), [])))
    return redirect(_audit_url(audit, "persone"))


@login_required
@require_POST
@transaction.atomic
def audit_agenda_salva(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk, stato=Audit.STATO_PIANIFICATO)
    form = AuditAgendaForm(request.POST, audit=audit)
    if form.is_valid():
        voce = form.save(commit=False)
        voce.audit = audit
        voce.save()
        service.invalida_approvazione_piano(audit)
        log_action(request, "audit_agenda_aggiunta", MODULE, {"voce": voce.pk}, oggetto=audit)
    else:
        messages.error(request, "Voce agenda non valida: " + " ".join(sum(form.errors.values(), [])))
    return redirect(_audit_url(audit, "agenda"))


@login_required
@transaction.atomic
def audit_elemento_modifica(request, pk: int, tipo: str, elemento_pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk, stato=Audit.STATO_PIANIFICATO)
    if tipo == "persona":
        elemento = get_object_or_404(AuditPersona, audit=audit, pk=elemento_pk)
        form = AuditPersonaForm(request.POST or None, instance=elemento)
        ancora = "persone"
    elif tipo == "agenda":
        elemento = get_object_or_404(AuditAgenda, audit=audit, pk=elemento_pk, processo__isnull=False)
        form = AuditAgendaForm(request.POST or None, instance=elemento, audit=audit)
        ancora = "agenda"
    else:
        raise Http404
    if request.method == "POST":
        if request.POST.get("azione") == "rimuovi":
            elemento.delete()
        elif form.is_valid():
            form.save()
        else:
            return render(request, "sistema_gestione/pages/audit_form.html", {
                "page_title": "Correggi " + tipo, "form": form, "indietro": _audit_url(audit, ancora),
                "puo_rimuovere": True,
            })
        service.invalida_approvazione_piano(audit)
        log_action(request, "audit_elemento_modificato", MODULE,
                   {"tipo": tipo, "id": elemento_pk, "rimosso": request.POST.get("azione") == "rimuovi"}, oggetto=audit)
        return redirect(_audit_url(audit, ancora))
    return render(request, "sistema_gestione/pages/audit_form.html", {
        "page_title": "Correggi " + tipo, "form": form, "indietro": _audit_url(audit, ancora),
        "puo_rimuovere": True,
    })


@login_required
@require_POST
@transaction.atomic
def audit_approva_lead(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update().select_related("lead_auditor"), pk=pk)
    if not _assigned_executor(request, audit) or (
        not request.user.is_superuser and audit.lead_auditor.user_id != request.user.id
    ):
        return _deny(request)
    if audit.stato != Audit.STATO_PIANIFICATO:
        messages.error(request, "Stato non compatibile con l'approvazione del piano.")
    elif service.verifica_completezza(audit)["piano"]:
        messages.error(request, "Completa il piano: " + " ".join(v["testo"] for v in service.verifica_completezza(audit)["piano"]))
    else:
        audit.piano_approvato_lead_da = request.user
        audit.piano_approvato_lead_il = timezone.now()
        audit.save(update_fields=["piano_approvato_lead_da", "piano_approvato_lead_il", "updated_at"])
        log_action(request, "audit_piano_approvato_lead", MODULE, {}, oggetto=audit)
    return redirect(_audit_url(audit, "approvazioni"))


@login_required
@require_POST
@transaction.atomic
def audit_approva_direzione(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_APPROVA):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if audit.stato != Audit.STATO_PIANIFICATO or not audit.piano_approvato_lead_il:
        messages.error(request, "Serve prima l'approvazione del Lead Auditor.")
    elif audit.piano_approvato_lead_da_id == request.user.id:
        messages.error(request, "L'approvazione della Direzione deve essere di una persona diversa dal Lead Auditor.")
    elif service.verifica_completezza(audit)["piano"]:
        messages.error(request, "Il piano contiene informazioni mancanti: consulta la guida di compilazione.")
    else:
        audit.piano_approvato_direzione_da = request.user
        audit.piano_approvato_direzione_il = timezone.now()
        audit.stato = Audit.STATO_PIANO_APPROVATO
        audit.save(update_fields=[
            "piano_approvato_direzione_da", "piano_approvato_direzione_il", "stato", "updated_at",
        ])
        log_action(request, "audit_piano_approvato_direzione", MODULE, {}, oggetto=audit)
    return redirect(_audit_url(audit, "approvazioni"))


@login_required
@require_POST
def audit_comunica(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    form = ComunicazioneAuditForm(request.POST)
    with transaction.atomic():
        audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
        if audit.stato not in {Audit.STATO_PIANIFICATO, Audit.STATO_PIANO_APPROVATO}:
            messages.error(request, "Il piano può essere comunicato solo prima dell'avvio dell'audit.")
            return redirect(_audit_url(audit, "comunicazione"))
        if not form.is_valid():
            return redirect(_audit_url(audit, "comunicazione"))
        metodo = form.cleaned_data["metodo"]
        try:
            destinatari = service.comunica_audit(audit, metodo=metodo, deroga_motivo=form.cleaned_data["deroga_motivo"])
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
            return redirect(_audit_url(audit, "comunicazione"))
    # Invio fuori dalla transazione (SMTP o Graph): se fallisce la comunicazione non vale.
    try:
        if metodo == Audit.COM_OUTLOOK:
            from .services import audit_outlook

            audit_outlook.invia_invito(audit)
        else:
            service.invia_email_comunicazione(audit, metodo=metodo, destinatari=list(destinatari or []))
    except Exception as exc:  # noqa: BLE001 - errore di invio mostrato all'utente e registrato
        logger.warning("Comunicazione audit %s non inviata", audit.numero, exc_info=True)
        Audit.objects.filter(pk=audit.pk).update(comunicazione_il=None, comunicazione_metodo="")
        log_action(request, "audit_comunicazione_fallita", MODULE, {"metodo": metodo, "errore": str(exc)[:300]}, oggetto=audit)
        dettaglio = str(exc) if isinstance(exc, RuntimeError) else "errore del servizio di invio"
        messages.error(request, f"Comunicazione non inviata ({dettaglio}): il piano resta da comunicare.")
        return redirect(_audit_url(audit, "comunicazione"))
    if audit.preavviso_deroga_motivo:
        log_action(request, "audit_deroga_preavviso", MODULE, {"motivo": audit.preavviso_deroga_motivo}, oggetto=audit)
    log_action(request, "audit_comunicato", MODULE, {"metodo": metodo}, oggetto=audit)
    messages.success(request, "Invito Outlook inviato: le risposte si aggiornano da «Aggiorna conferme»."
                     if metodo == Audit.COM_OUTLOOK else "Piano comunicato agli auditati.")
    return redirect(_audit_url(audit, "comunicazione"))


@login_required
@require_POST
@transaction.atomic
def audit_avvia(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if not _assigned_executor(request, audit):
        return _deny(request)
    if audit.stato != Audit.STATO_PIANO_APPROVATO:
        messages.error(request, "Il piano deve essere approvato dalla Direzione.")
    elif not audit.comunicazione_il:
        messages.error(request, "Comunica il piano agli auditati prima di avviare la verifica.")
    elif procedure.problemi_preparazione(audit):
        messages.error(request, "Completa e conferma la preparazione sul piano approvato prima di avviare l'audit (MT CN 12).")
    else:
        audit.stato = Audit.STATO_IN_CORSO
        audit.save(update_fields=["stato", "updated_at"])
        service.inizializza_checklist(audit)
        if audit.is_isms:
            from .services.audit_isms import assicura_isms

            assicura_isms(audit)
        log_action(request, "audit_avviato", MODULE, {}, oggetto=audit)
        if audit.is_isms:
            return redirect("sistema_gestione:audit_isms", pk=audit.pk)
    return redirect(_audit_url(audit, "checklist"))


@login_required
@require_POST
@transaction.atomic
def audit_esito_salva(request, pk: int, esito_pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if not _assigned_executor(request, audit) or audit.stato not in {Audit.STATO_IN_CORSO, Audit.STATO_RAPPORTO}:
        return _deny(request)
    if audit.rapporto_firmato_auditor_il:
        return _rapporto_firmato_redirect(request, audit)
    esito = get_object_or_404(AuditEsito, pk=esito_pk, audit=audit)
    form = AuditEsitoForm(request.POST, instance=esito)
    if form.is_valid():
        service.salva_esito(form.save(commit=False), utente=request.user)
        log_action(request, "audit_esito_salvato", MODULE, {"esito": esito.esito, "punti": esito.punti}, oggetto=audit)
        mancanti = automation.problemi_esito(esito)
        if mancanti:
            messages.warning(request, "Bozza salvata. Da completare: " + "; ".join(mancanti) + ".")
        else:
            messages.success(request, "Esito registrato.")
    else:
        return render(request, "sistema_gestione/pages/audit_form.html", {
            "page_title": "Completa l'esito della verifica", "form": form,
            "indietro": _audit_url(audit, f"esito-{esito.pk}"),
        })
    return redirect(_audit_url(audit, f"esito-{esito.pk}"))


@login_required
@require_POST
@transaction.atomic
def audit_domanda_aggiuntiva(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if _assigned_executor(request, audit) and audit.rapporto_firmato_auditor_il:
        return _rapporto_firmato_redirect(request, audit)
    if not _assigned_executor(request, audit) or audit.stato != Audit.STATO_IN_CORSO:
        return _deny(request)
    form = AuditDomandaAggiuntivaForm(request.POST, audit=audit)
    if form.is_valid():
        esito = form.save(commit=False)
        esito.audit = audit
        esito.strutturato = True
        service.salva_esito(esito, utente=request.user)
        messages.success(request, "Domanda aggiuntiva registrata.")
    else:
        messages.error(request, "Domanda aggiuntiva non valida.")
    return redirect(_audit_url(audit, "checklist"))


@login_required
@require_POST
@transaction.atomic
def audit_car_sezione(request, pk: int, car_pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if not _assigned_executor(request, audit) or audit.stato not in {Audit.STATO_IN_CORSO, Audit.STATO_RAPPORTO}:
        return _deny(request)
    if audit.rapporto_firmato_auditor_il:
        return _rapporto_firmato_redirect(request, audit)
    car = get_object_or_404(audit.car_sezioni, pk=car_pk)
    car.car_aperta = request.POST.get("car_aperta") == "1"
    car.save(update_fields=["car_aperta"])
    log_action(request, "audit_car_sezione", MODULE, {"sezione": car.sezione.codice, "aperta": car.car_aperta}, oggetto=audit)
    return redirect(_audit_url(audit, "checklist"))


@login_required
@require_POST
@transaction.atomic
def audit_rapporto_salva(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if not _assigned_executor(request, audit) or audit.stato not in {Audit.STATO_IN_CORSO, Audit.STATO_RAPPORTO}:
        return _deny(request)
    if audit.rapporto_firmato_auditor_il:
        return _rapporto_firmato_redirect(request, audit)
    form = AuditRapportoForm(request.POST, instance=audit)
    if form.is_valid():
        audit = form.save(commit=False)
        audit.stato = Audit.STATO_RAPPORTO
        audit.riepilogo_generato = automation.riepilogo_rapporto(audit)
        audit.save()
        log_action(request, "audit_rapporto_preparato", MODULE, {}, oggetto=audit)
        messages.success(request, "Rapporto salvato e inviato alla firma.")
    return redirect(_audit_url(audit, "rapporto"))


@login_required
@require_POST
@transaction.atomic
def audit_firma_rapporto(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if not _assigned_executor(request, audit) or audit.stato != Audit.STATO_RAPPORTO:
        return _deny(request)
    if audit.rapporto_firmato_auditor_il:
        return redirect(_audit_url(audit, "rapporto"))
    problemi = service.verifica_completezza(audit)["rapporto"]
    if problemi:
        messages.error(request, "Firma non disponibile: " + " ".join(v["testo"] for v in problemi[:8]))
        return redirect(_audit_url(audit, "guida"))
    audit.riepilogo_generato = automation.riepilogo_rapporto(audit)
    audit.rapporto_firmato_auditor_da = request.user
    audit.rapporto_firmato_auditor_il = timezone.now()
    audit.save(update_fields=["riepilogo_generato", "rapporto_firmato_auditor_da", "rapporto_firmato_auditor_il", "updated_at"])
    log_action(request, "audit_rapporto_firmato", MODULE, {}, oggetto=audit)
    return redirect(_audit_url(audit, "rapporto"))


@login_required
@require_POST
@transaction.atomic
def audit_riapri_rapporto(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk, stato=Audit.STATO_RAPPORTO)
    if not _assigned_executor(request, audit):
        return _deny(request)
    if audit.rapporto_convalidato_ente_il or audit.rapporto_valutato_rdd_il:
        messages.error(request, "Il rapporto già convalidato o valutato non può essere riaperto.")
    elif not audit.rapporto_firmato_auditor_il:
        messages.error(request, "Il rapporto non risulta firmato.")
    else:
        audit.rapporto_firmato_auditor_da = None
        audit.rapporto_firmato_auditor_il = None
        audit.save(update_fields=["rapporto_firmato_auditor_da", "rapporto_firmato_auditor_il", "updated_at"])
        log_action(request, "audit_rapporto_riaperto", MODULE, {}, oggetto=audit)
        messages.success(request, "Rapporto riaperto: è nuovamente modificabile.")
    return redirect(_audit_url(audit, "rapporto"))


@login_required
@require_POST
@transaction.atomic
def audit_convalida_ente(request, pk: int):
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk, stato=Audit.STATO_RAPPORTO)
    if not _puo_convalidare_ente(request, audit):
        return _deny(request)
    if not audit.rapporto_firmato_auditor_il:
        messages.error(request, "Serve prima la firma dell'auditor.")
    elif audit.rapporto_firmato_auditor_da_id == request.user.id or audit.utente_e_auditor(request.user):
        messages.error(request, "La convalida dell'ente deve essere di una persona esterna al team di audit.")
    else:
        audit.rapporto_convalidato_ente_da = request.user
        audit.rapporto_convalidato_ente_il = timezone.now()
        audit.save(update_fields=["rapporto_convalidato_ente_da", "rapporto_convalidato_ente_il", "updated_at"])
        log_action(request, "audit_rapporto_convalidato_ente", MODULE, {}, oggetto=audit)
    return redirect(_audit_url(audit, "rapporto"))


@login_required
@require_POST
@transaction.atomic
def audit_valuta_rdd(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_APPROVA):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk, stato=Audit.STATO_RAPPORTO)
    if not audit.rapporto_firmato_auditor_il or not audit.rapporto_convalidato_ente_il:
        messages.error(request, "Servono firma dell'auditor e convalida del responsabile dell'ente.")
        return redirect(_audit_url(audit, "rapporto"))
    if (audit.rapporto_firmato_auditor_da_id == request.user.id or audit.rapporto_convalidato_ente_da_id == request.user.id
            or audit.utente_e_auditor(request.user)):
        messages.error(request, "La valutazione RDD deve essere di una persona diversa dal team di audit e da chi ha convalidato per l'ente.")
        return redirect(_audit_url(audit, "rapporto"))
    problemi_chiusura = service.problemi_chiusura_audit(audit)
    if problemi_chiusura:
        messages.error(request, "Audit non chiudibile: " + " ".join(problemi_chiusura))
        return redirect(_audit_url(audit, "rapporto"))
    form = ValutazioneRddForm(request.POST, instance=audit)
    if form.is_valid():
        from .services.rapporto import emetti_rapporto
        from .services.requisiti import registra_verifiche

        audit = form.save(commit=False)
        audit.rapporto_valutato_rdd_da = request.user
        audit.rapporto_valutato_rdd_il = timezone.now()
        audit.stato = Audit.STATO_CHIUSO
        audit.save()
        registra_verifiche(audit)
        emissione = emetti_rapporto(audit, autore=request.user)
        transaction.on_commit(lambda: service.distribuisci_rapporto(audit))
        log_action(request, "audit_chiuso", MODULE, {"versione": emissione.numero, "sha256": emissione.sha256}, oggetto=audit)
        messages.success(request, "Audit chiuso: rapporto emesso, archiviato con impronta SHA-256 e distribuito.")
    return redirect(_audit_url(audit, "rapporto"))


@login_required
def audit_export(request, pk: int, documento: str):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    audit = get_object_or_404(Audit, pk=pk)
    codice_rapporto = audit.codice_rapporto.replace(".", "")
    genera_rapporto = rapporto_isms_pdf if audit.is_isms else rapporto_audit_pdf
    if documento == "piano":
        if audit.is_isms:
            body, name = piano_isms_pdf(audit), f"MOD171_{audit.numero}.pdf"
        else:
            body, name = piano_audit_pdf(audit), f"MOD035A_{audit.numero}.pdf"
    elif documento == "rapporto":
        from .services.rapporto import rapporto_emesso

        emesso = rapporto_emesso(audit)
        if emesso:
            # Il rapporto emesso non si rigenera: si consegna il PDF archiviato alla chiusura,
            # dopo averne riverificato l'impronta.
            from hashlib import sha256 as _sha256

            with emesso.pdf.open("rb") as file:
                corpo = file.read()
            if emesso.sha256 and _sha256(corpo).hexdigest() != emesso.sha256:
                log_action(request, "audit_rapporto_impronta_errata", MODULE, {"versione": emesso.numero}, oggetto=audit)
                messages.error(request, "Il file del rapporto emesso non corrisponde all'impronta archiviata: segnala a RSGI.")
                return redirect(_audit_url(audit, "rapporto"))
            log_action(request, "audit_pdf", MODULE, {"documento": documento, "versione": emesso.numero,
                                                       "sha256": emesso.sha256}, oggetto=audit)
            response = HttpResponse(corpo, content_type="application/pdf")
            response["Content-Disposition"] = f'attachment; filename="{codice_rapporto}_{audit.numero}_v{emesso.numero}.pdf"'
            response["X-Content-Type-Options"] = "nosniff"
            response["Cache-Control"] = "private, no-store"
            response["X-Content-SHA256"] = emesso.sha256
            return response
        if audit.stato == Audit.STATO_CHIUSO:
            # Audit chiuso prima dell'archiviazione delle emissioni: rigenerato, senza filigrana,
            # dichiarandolo nel documento (non è il file consegnato all'epoca).
            nota = (f"Documento rigenerato il {timezone.localtime():%d/%m/%Y %H:%M} dai dati registrati: l'audit è stato "
                    "chiuso prima dell'archiviazione del rapporto emesso. Fa fede la copia firmata, se presente.")
            body, name = genera_rapporto(audit, nota=nota), f"{codice_rapporto}_{audit.numero}_rigenerato.pdf"
        else:
            body, name = genera_rapporto(audit, bozza=True), f"{codice_rapporto}_{audit.numero}_BOZZA.pdf"
    else:
        raise Http404
    log_action(request, "audit_pdf", MODULE, {"documento": documento}, oggetto=audit)
    response = HttpResponse(body, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


@login_required
@require_POST
@transaction.atomic
def audit_carica_firmata(request, pk: int, documento: str):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    audit = get_object_or_404(Audit.objects.select_for_update(), pk=pk)
    if documento not in {"piano", "rapporto"}:
        raise Http404
    campo = "copia_firmata_piano" if documento == "piano" else "copia_firmata_rapporto"
    nome_campo = campo + "_nome"
    # La copia firmata documenta un atto concluso: il piano dopo l'approvazione della Direzione,
    # il rapporto dopo la chiusura. Sostituirla resta possibile solo a un approvatore, tracciato.
    if documento == "piano" and not audit.piano_approvato_direzione_il:
        messages.error(request, "La copia firmata del piano si carica dopo l'approvazione della Direzione.")
        return redirect(_audit_url(audit, "documenti"))
    if documento == "rapporto" and audit.stato != Audit.STATO_CHIUSO:
        messages.error(request, "La copia firmata del rapporto si carica dopo la chiusura dell'audit.")
        return redirect(_audit_url(audit, "documenti"))
    precedente = getattr(audit, nome_campo)
    if getattr(audit, campo) and not _has_perm(request, PERM_AUDIT_APPROVA):
        messages.error(request, "Una copia firmata è già archiviata: solo un approvatore può sostituirla.")
        return redirect(_audit_url(audit, "documenti"))
    form = CopiaFirmataForm(request.POST, request.FILES)
    if form.is_valid():
        from hashlib import sha256 as _sha256

        file = form.cleaned_data["file"]
        digest = _sha256()
        for chunk in file.chunks():
            digest.update(chunk)
        file.seek(0)
        getattr(audit, campo).save(f"{documento}_{audit.numero}_firmato.pdf", file, save=False)
        setattr(audit, nome_campo, Path(file.name).name[:255])
        audit.save(update_fields=[campo, nome_campo, "updated_at"])
        if documento == "rapporto":
            # La copia firmata si lega all'emissione in vigore, con la sua impronta.
            from .services.rapporto import rapporto_emesso

            emesso = rapporto_emesso(audit)
            if emesso:
                emesso.copia_firmata = audit.copia_firmata_rapporto.name
                emesso.snapshot = {**(emesso.snapshot or {}), "copia_firmata_sha256": digest.hexdigest(),
                                   "copia_firmata_caricata_il": timezone.now().isoformat()}
                emesso.save(update_fields=["copia_firmata", "snapshot"])
        log_action(request, "audit_copia_firmata", MODULE,
                   {"documento": documento, "sostituisce": precedente or None, "sha256": digest.hexdigest()}, oggetto=audit)
        messages.success(request, "Copia firmata caricata.")
    else:
        messages.error(request, "File non valido.")
    return redirect(_audit_url(audit, "documenti"))


@login_required
def audit_copia_firmata(request, pk: int, documento: str):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    audit = get_object_or_404(Audit, pk=pk)
    campo = {"piano": "copia_firmata_piano", "rapporto": "copia_firmata_rapporto"}.get(documento)
    if not campo or not getattr(audit, campo):
        raise Http404
    log_action(request, "audit_copia_firmata_scaricata", MODULE, {"documento": documento}, oggetto=audit)
    response = FileResponse(
        getattr(audit, campo).open("rb"), content_type="application/pdf", as_attachment=True,
        filename=f"{documento}_{audit.numero}_firmato.pdf",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
