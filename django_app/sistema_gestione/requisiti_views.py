"""MOD.133 -> checklist di audit: collega una riga alla domanda da riverificare, o crea la domanda che manca.

Si usa dalla scheda della specifica (finestra caricata con HTMX). Serve il permesso di modifica audit.
"""
from __future__ import annotations

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.audit import log_action
from gestione_specifiche.models import RigaMOD133

from .acl_bootstrap import PERM_AUDIT_EDIT
from .models import ChecklistDomanda, ChecklistSezione, RequisitoDaRiverificare
from .services import requisiti as service
from .views import MODULE, _has_perm


def puo_vedere_specifiche(request) -> bool:
    from gestione_specifiche.acl_bootstrap import PERM_VIEW

    return _has_perm(request, PERM_VIEW)


class DomandaMancanteForm(forms.ModelForm):
    class Meta:
        model = ChecklistDomanda
        fields = ["punti", "testo", "requisito", "evidenza_richiesta"]


def _riga(riga_pk: int) -> RigaMOD133:
    return get_object_or_404(RigaMOD133.objects.select_related("mod133__specifica"), pk=riga_pk)


def _specifica_url(riga) -> str:
    return reverse("gestione_specifiche:dettaglio", args=[riga.mod133.specifica_id]) + "#mod133"


@login_required
def requisito_collega(request, riga_pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return HttpResponseForbidden("Non puoi modificare le checklist di audit.")
    riga = _riga(riga_pk)
    if request.method != "POST":
        return render(request, "sistema_gestione/components/_requisito_collega.html", {
            "riga": riga, "spec": riga.mod133.specifica, "elenco": service.checklist_collegabili(riga),
            "collegati": service.per_righe([riga]).get(riga.pk, []),
        })
    try:
        if request.POST.get("azione") == "crea":
            _crea(request, riga)
        else:
            _collega(request, riga)
    except (service.CollegamentoNonValido, service.ChecklistNonModificabile) as exc:
        messages.error(request, str(exc))
    except ValidationError as exc:
        messages.error(request, "Dati non validi: " + " ".join(exc.messages))
    return redirect(_specifica_url(riga))


def _collega(request, riga) -> None:
    scelte = [int(v) for v in request.POST.getlist("domanda") if v.isdecimal()]
    domande = list(ChecklistDomanda.objects.filter(pk__in=scelte, attiva=True).select_related("sezione__modello"))
    if not domande:
        messages.error(request, "Scegli almeno una domanda.")
        return
    nuovi = service.collega(riga, domande, utente=request.user)
    if nuovi:
        log_action(request, "requisito_da_riverificare", MODULE, {"riga": riga.pk, "domande": [d.pk for d in domande]},
                   oggetto=riga.mod133.specifica)
    messages.success(request, "Requisito da riverificare nel primo audit con questa checklist." if nuovi else "Già collegato.")


def _crea(request, riga) -> None:
    sezione_pk = request.POST.get("sezione", "")
    if not sezione_pk.isdecimal():
        messages.error(request, "Scegli la sezione della checklist.")
        return
    sezione = get_object_or_404(ChecklistSezione.objects.select_related("modello"), pk=sezione_pk)
    form = DomandaMancanteForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Servono paragrafo e domanda guida.")
        return
    domanda = service.crea_domanda(riga, sezione, form.cleaned_data, utente=request.user)
    modello = domanda.sezione.modello
    log_action(request, "requisito_domanda_creata", MODULE,
               {"riga": riga.pk, "domanda": domanda.pk, "revisione": modello.revisione}, oggetto=modello)
    messages.success(request, f"Domanda aggiunta in «{modello.titolo}» Rev.{modello.revisione}: "
                              "entra negli audit quando la revisione viene attivata.")


@login_required
@require_POST
def requisito_scollega(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return HttpResponseForbidden("Non puoi modificare le checklist di audit.")
    requisito = get_object_or_404(RequisitoDaRiverificare.objects.select_related("riga__mod133__specifica"), pk=pk)
    riga = requisito.riga
    dati = {"riga": riga.pk, "checklist": requisito.checklist, "domanda": str(requisito.chiave)}
    try:
        service.scollega(requisito)
    except service.CollegamentoNonValido as exc:
        messages.error(request, str(exc))
    else:
        log_action(request, "requisito_scollegato", MODULE, dati, oggetto=riga.mod133.specifica)
        messages.success(request, "Collegamento tolto.")
    return redirect(_specifica_url(riga))
