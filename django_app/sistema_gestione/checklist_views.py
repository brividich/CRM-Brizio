"""Fase 4: checklist di audit per norma (EN 9100 Folder B, ISO 45001, UNI/PdR 125). Viste fail-closed."""
from __future__ import annotations

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from core.audit import log_action
from core.excel_export import XLSX_CONTENT_TYPE, make_xlsx_response
from core.upload_limits import DOCUMENT_MAX_BYTES
from core.upload_mime import UploadMimeValidationError, validate_extension_and_mime

from .acl_bootstrap import PERM_AUDIT_EDIT, PERM_AUDIT_VIEW
from .audit_views import _deny
from .models import ChecklistDomanda, ChecklistModello, ChecklistSezione
from .requisiti_views import puo_vedere_specifiche
from .services import checklist_excel as excel
from .services import checklist_norme as service
from .services import requisiti
from .views import MODULE, _has_perm


class ChecklistSezioneForm(forms.ModelForm):
    class Meta:
        model = ChecklistSezione
        fields = ["codice", "titolo", "criteri", "ordine"]
        widgets = {"criteri": forms.Textarea(attrs={"rows": 2})}
        labels = {"codice": "Codice (es. §4)", "criteri": "Criteri di verifica (procedure, moduli)"}


class ChecklistDomandaForm(forms.ModelForm):
    class Meta:
        model = ChecklistDomanda
        fields = ["specifica", "punti", "requisito", "testo", "evidenza_richiesta", "ordine", "attiva"]
        widgets = {campo: forms.Textarea(attrs={"rows": 2}) for campo in ("requisito", "testo", "evidenza_richiesta")}
        labels = {"punti": "Paragrafo", "testo": "Domanda guida"}


class ChecklistTestataForm(forms.ModelForm):
    class Meta:
        model = ChecklistModello
        fields = ["titolo", "norma", "cliente"]
        labels = {"titolo": "Argomento"}


class ChecklistExcelForm(forms.Form):
    file = forms.FileField(label="File Excel (.xlsx)", widget=forms.ClearableFileInput(attrs={"accept": ".xlsx"}))

    def clean_file(self):
        caricato = self.cleaned_data["file"]
        try:
            validate_extension_and_mime(
                caricato, allowed_extensions={".xlsx"}, max_bytes=DOCUMENT_MAX_BYTES, label="Checklist", allow_empty=False,
                allowed_mimes={XLSX_CONTENT_TYPE, "application/zip", "application/octet-stream"})
        except UploadMimeValidationError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return caricato


def _url(modello: ChecklistModello, anchor: str = "") -> str:
    url = reverse("sistema_gestione:checklist_modello", kwargs={"pk": modello.pk})
    return f"{url}#{anchor}" if anchor else url


@login_required
def checklist_norme(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    norme = []
    for codice, info in service.NORME.items():
        revisioni = list(ChecklistModello.objects.filter(codice=codice).order_by("-revisione"))
        for modello in revisioni:
            modello.n_domande = ChecklistDomanda.objects.filter(sezione__modello=modello, attiva=True).count()
        norme.append({
            "codice": codice, "info": info, "revisioni": revisioni,
            "attiva": next((m for m in revisioni if m.attivo), None),
            "bozza_disponibile": codice in service.BOZZE and not revisioni,
        })
    argomenti: dict[str, dict] = {}
    for modello in ChecklistModello.objects.filter(codice__startswith=ChecklistModello.PREFISSO_ARGOMENTO).annotate(
            n_domande=Count("sezioni__domande", filter=Q(sezioni__domande__attiva=True))).order_by("codice", "-revisione"):
        voce = argomenti.setdefault(modello.codice, {"ultima": modello, "attiva": None, "revisioni": []})
        voce["revisioni"].append(modello)
        if modello.attivo:
            voce["attiva"] = modello
    return render(request, "sistema_gestione/pages/checklist_norme.html", {
        "page_title": "Checklist di audit", "norme": norme,
        "argomenti": sorted(argomenti.values(), key=lambda v: (v["ultima"].cliente.lower(), v["ultima"].titolo.lower())),
        "form_argomento": ChecklistTestataForm(),
        "da_riverificare": requisiti.con_domanda(requisiti.aperti()), "vede_specifiche": puo_vedere_specifiche(request),
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
    })


@login_required
@require_POST
def checklist_proponi(request, codice: str):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    if codice not in service.NORME:
        raise Http404
    try:
        modello = service.proponi_bozza(codice, utente=request.user)
    except service.ChecklistNonModificabile as exc:
        messages.error(request, str(exc))
        return redirect("sistema_gestione:checklist_norme")
    log_action(request, "checklist_bozza_proposta", MODULE, {"codice": codice}, oggetto=modello)
    messages.success(request, "Bozza creata, inattiva: verifica domande e criteri, poi attivala.")
    return redirect(_url(modello))


@login_required
@require_POST
def checklist_argomento_nuova(request):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    form = ChecklistTestataForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Indica argomento e specifica con la revisione.")
        return redirect("sistema_gestione:checklist_norme")
    try:
        modello = service.nuovo_argomento(utente=request.user, **form.cleaned_data)
    except service.ChecklistNonModificabile as exc:
        messages.error(request, str(exc))
        return redirect("sistema_gestione:checklist_norme")
    log_action(request, "checklist_argomento_creata", MODULE, {"codice": modello.codice}, oggetto=modello)
    messages.success(request, "Checklist creata: scrivi le domande o caricale da Excel, poi attivala.")
    return redirect(_url(modello))


@login_required
def checklist_excel(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    modello = get_object_or_404(ChecklistModello, pk=pk)
    log_action(request, "checklist_excel_scaricato", MODULE, {"revisione": modello.revisione}, oggetto=modello)
    return make_xlsx_response(
        filename=f"checklist_{slugify(modello.titolo)[:60]}_rev{modello.revisione}.xlsx", columns=excel.COLONNE,
        rows=excel.righe(modello), sheet_title="Checklist", title=str(modello), subtitle=modello.norma)


@login_required
@require_POST
def checklist_importa(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    modello = get_object_or_404(ChecklistModello, pk=pk)
    form = ChecklistExcelForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, " ".join(sum(form.errors.values(), [])))
        return redirect(_url(modello, "excel"))
    try:
        numero = excel.importa(modello, form.cleaned_data["file"])
    except (excel.FileNonValido, service.ChecklistNonModificabile) as exc:
        messages.error(request, str(exc))
        return redirect(_url(modello, "excel"))
    log_action(request, "checklist_excel_importato", MODULE, {"domande": numero}, oggetto=modello)
    messages.success(request, f"Caricate {numero} domande: controllale e attiva la revisione.")
    return redirect(_url(modello))


@login_required
@transaction.atomic
def checklist_modello(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    modello = get_object_or_404(ChecklistModello, pk=pk)
    puo_modificare = _has_perm(request, PERM_AUDIT_EDIT)
    modificabile = puo_modificare and service.modificabile(modello)
    if request.method == "POST":
        if not modificabile:
            if not puo_modificare:
                return _deny(request)
            messages.error(request, "Questa revisione non è modificabile: aprine una nuova.")
            return redirect(_url(modello))
        return _salva(request, modello)
    da_riverificare = requisiti.per_modello(modello)
    sezioni = []
    for sezione in modello.sezioni.prefetch_related("domande"):
        sezioni.append({
            "sezione": sezione,
            "form": ChecklistSezioneForm(instance=sezione, prefix=f"s{sezione.pk}"),
            "domande": [{"domanda": d, "form": ChecklistDomandaForm(instance=d, prefix=f"d{d.pk}"),
                         "requisiti": da_riverificare.get(d.chiave, [])} for d in sezione.domande.all()],
            "nuova": ChecklistDomandaForm(prefix=f"n{sezione.pk}", initial={"ordine": (sezione.domande.count() + 1) * 10}),
        })
    return render(request, "sistema_gestione/pages/checklist_modello.html", {
        "page_title": f"{modello.titolo} Rev.{modello.revisione}", "modello": modello, "sezioni": sezioni,
        "info": service.NORME.get(modello.codice, {}), "form_excel": ChecklistExcelForm(),
        "form_testata": ChecklistTestataForm(instance=modello, prefix="t") if modello.per_argomento else None,
        "nuova_sezione": ChecklistSezioneForm(prefix="ns", initial={"ordine": (modello.sezioni.count() + 1) * 10}),
        "puo_modificare": puo_modificare, "modificabile": modificabile, "usato": service.usato(modello),
    })


def _salva(request, modello: ChecklistModello):
    azione = request.POST.get("azione", "")
    try:
        if azione == "sezione":
            sezione = get_object_or_404(ChecklistSezione, pk=request.POST.get("id"), modello=modello)
            form = ChecklistSezioneForm(request.POST, instance=sezione, prefix=f"s{sezione.pk}")
            ancora = f"sez-{sezione.pk}"
        elif azione == "testata" and modello.per_argomento:
            form = ChecklistTestataForm(request.POST, instance=modello, prefix="t")
            ancora = "stato"
        elif azione == "nuova_sezione":
            form = ChecklistSezioneForm(request.POST, instance=ChecklistSezione(modello=modello), prefix="ns")
            ancora = "nuova-sezione"
        elif azione == "domanda":
            domanda = get_object_or_404(ChecklistDomanda, pk=request.POST.get("id"), sezione__modello=modello)
            form = ChecklistDomandaForm(request.POST, instance=domanda, prefix=f"d{domanda.pk}")
            ancora = f"dom-{domanda.pk}"
        elif azione == "nuova_domanda":
            sezione = get_object_or_404(ChecklistSezione, pk=request.POST.get("id"), modello=modello)
            form = ChecklistDomandaForm(request.POST, instance=ChecklistDomanda(sezione=sezione), prefix=f"n{sezione.pk}")
            ancora = f"sez-{sezione.pk}"
        elif azione == "rimuovi_domanda":
            domanda = get_object_or_404(ChecklistDomanda, pk=request.POST.get("id"), sezione__modello=modello)
            ancora = f"sez-{domanda.sezione_id}"
            service.rimuovi_domanda(domanda)
            log_action(request, "checklist_domanda_rimossa", MODULE, {"punti": domanda.punti}, oggetto=modello)
            messages.success(request, "Domanda rimossa.")
            return redirect(_url(modello, ancora))
        elif azione == "rimuovi_sezione":
            sezione = get_object_or_404(ChecklistSezione, pk=request.POST.get("id"), modello=modello)
            service.rimuovi_sezione(sezione)
            log_action(request, "checklist_sezione_rimossa", MODULE, {"codice": sezione.codice}, oggetto=modello)
            messages.success(request, "Sezione rimossa con le sue domande.")
            return redirect(_url(modello))
        else:
            raise Http404
        if not form.is_valid():
            messages.error(request, "Dati non validi: " + " ".join(sum(form.errors.values(), [])))
            return redirect(_url(modello, ancora))
        oggetto = form.save(commit=False)
        if isinstance(oggetto, ChecklistSezione):
            service.salva_sezione(oggetto)
        elif isinstance(oggetto, ChecklistModello):
            service.salva_testata(oggetto)
        else:
            service.salva_domanda(oggetto)
    except service.ChecklistNonModificabile as exc:
        messages.error(request, str(exc))
        return redirect(_url(modello))
    except ValidationError as exc:
        messages.error(request, "Dati non validi: " + " ".join(exc.messages))
        return redirect(_url(modello))
    log_action(request, "checklist_modificata", MODULE, {"azione": azione}, oggetto=modello)
    messages.success(request, "Salvato.")
    return redirect(_url(modello, ancora))


@login_required
@require_POST
@transaction.atomic
def checklist_revisione(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    modello = get_object_or_404(ChecklistModello, pk=pk)
    azione = request.POST.get("azione", "")
    try:
        if azione == "nuova":
            nuovo = service.nuova_revisione(modello, utente=request.user, motivo=request.POST.get("motivo", ""))
            log_action(request, "checklist_nuova_revisione", MODULE,
                       {"da": modello.revisione, "a": nuovo.revisione, "motivo": nuovo.motivo}, oggetto=nuovo)
            messages.success(request, f"Aperta la Rev.{nuovo.revisione}, inattiva: modificala e poi attivala.")
            return redirect(_url(nuovo))
        if azione == "attiva":
            service.attiva(modello, utente=request.user)
            log_action(request, "checklist_attivata", MODULE, {"revisione": modello.revisione}, oggetto=modello)
            messages.success(request, "Revisione attiva: si può scegliere nel piano degli audit." if modello.per_argomento else
                             "Revisione attiva: verrà caricata negli audit avviati da ora con questa norma.")
        elif azione == "disattiva":
            service.disattiva(modello)
            log_action(request, "checklist_disattivata", MODULE, {"revisione": modello.revisione}, oggetto=modello)
            messages.success(request, "Revisione disattivata: i nuovi audit non possono sceglierla." if modello.per_argomento else
                             "Revisione disattivata: gli audit avviati da ora non caricano domande per questa norma.")
        else:
            raise Http404
    except service.ChecklistNonModificabile as exc:
        messages.error(request, str(exc))
    return redirect(_url(modello))
