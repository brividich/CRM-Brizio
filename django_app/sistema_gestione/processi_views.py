"""Catalogo processi revisionato; permessi del modulo audit, nessuna cancellazione."""
import logging
from calendar import monthrange

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Max, Count
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.utils import timezone

from core.acl_v2 import request_has_permission_code
from core.audit import log_action
from .acl_bootstrap import PERM_AUDIT_EDIT, PERM_AUDIT_VIEW
from .audit_forms import ProcessoForm
from .models import Audit, Processo
from .views import MODULE, _has_perm, _nega

logger = logging.getLogger(__name__)


@login_required
def catalogo(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _nega(request, "Non hai accesso al catalogo processi.")
    query = request.GET.get("q", "").strip()[:200]
    stato = request.GET.get("stato", "attivi")
    processi = Processo.objects.select_related("responsabile", "ruolo_owner").annotate(
        ultimo_audit=Max("audit__data_inizio", filter=Q(audit__stato=Audit.STATO_CHIUSO)),
        audit_totali=Count("audit", distinct=True),
    )
    if stato != "tutti":
        processi = processi.filter(attivo=stato != "archiviati")
    if query:
        processi = processi.filter(Q(codice__icontains=query) | Q(nome__icontains=query) | Q(enti__icontains=query))
    righe = list(processi)
    oggi = timezone.localdate()
    for processo in righe:
        processo.prossimo_audit = None
        if processo.ultimo_audit:
            mesi = processo.ultimo_audit.year * 12 + processo.ultimo_audit.month - 1 + min(processo.frequenza_mesi, 12)
            anno, mese = divmod(mesi, 12)
            mese += 1
            processo.prossimo_audit = processo.ultimo_audit.replace(year=anno, month=mese,
                day=min(processo.ultimo_audit.day, monthrange(anno, mese)[1]))
        processo.da_pianificare = not processo.prossimo_audit or processo.prossimo_audit <= oggi
    return render(request, "sistema_gestione/pages/processi_catalogo.html", {
        "processi": righe, "q": query, "stato": stato,
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
    })


@login_required
@transaction.atomic
def modifica(request, pk=None):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _nega(request, "Non hai il permesso di gestire il catalogo processi.")
    processo = get_object_or_404(Processo.objects.select_for_update(), pk=pk) if pk else Processo()
    form = ProcessoForm(request.POST or None, instance=processo)
    if request.method == "POST" and form.is_valid():
        from .services.processi import salva_processo

        processo = salva_processo(form.save(commit=False), motivo=form.cleaned_data["motivo"],
                                  user=request.user, nuovo=not pk)
        log_action(request, "processo_revisionato", MODULE,
                   {"codice": processo.codice, "revisione": processo.revisione, "campi": form.changed_data}, oggetto=processo)
        messages.success(request, "Scheda processo salvata. Gli audit esistenti conservano la loro copia.")
        return redirect("sistema_gestione:processo_dettaglio", pk=processo.pk)
    return render(request, "sistema_gestione/pages/audit_form.html", {
        "page_title": f"Modifica {processo}" if pk else "Nuovo processo",
        "form": form, "indietro": reverse("sistema_gestione:processi_catalogo"),
    })


@login_required
def dettaglio(request, pk):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _nega(request, "Non hai accesso al catalogo processi.")
    processo = get_object_or_404(Processo.objects.select_related("responsabile", "ruolo_owner"), pk=pk)
    from .guida import link_pagina
    from .integrazione_views import contesto_processo

    checklist = list(processo.checklist.all())
    norme = [(etichetta, getattr(processo, campo)) for etichetta, campo in (
        ("EN 9100", "punti_9100"), ("ISO 45001", "punti_45001"), ("ISO 14001", "punti_14001"),
        ("ISO/IEC 27001", "punti_27001"), ("UNI/PdR 125", "punti_pdr125"),
    )]
    return render(request, "sistema_gestione/pages/processo_dettaglio.html", {
        "processo": processo, "revisioni": list(processo.revisioni.select_related("autore")),
        "audit_list": list(processo.audit.select_related("lead_auditor")),
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
        "persone_processo": (persone := _persone_processo(processo)),
        "formazione_esecutori": _formazione_esecutori(request, persone),
        "checklist": checklist,
        "n_domande_attive": sum(1 for d in checklist if d.attiva),
        "norme": norme,
        "n_mansioni": processo.mansioni_lavorative.count(),
        "guida_url": link_pagina("sistema_gestione:processo_dettaglio"),
        **_voci_ofi(request, processo),
        **contesto_processo(request, processo),
    })


def _voci_ofi(request, processo) -> dict:
    """Voci del Registro OFI / NC collegate al processo (aperte prima) e permessi del registro."""
    from gestione_specifiche.acl_bootstrap import PERM_OFI_ADD
    from registro_ofi.acl_bootstrap import PERM_OFI_VIEW

    voci = list(processo.voci_ofi.select_related("responsabile").order_by("-data_apertura", "-numero"))
    aperte = [v for v in voci if not v.is_chiuso]
    return {
        "voci_ofi": aperte + [v for v in voci if v.is_chiuso],
        "n_ofi_aperte": len(aperte),
        "n_ofi_nc_aperte": sum(1 for v in aperte if v.tipo == v.TIPO_NC),
        "ofi_vede_registro": request_has_permission_code(request, PERM_OFI_VIEW),
        "ofi_puo_inserire": request_has_permission_code(request, PERM_OFI_ADD),
    }


def _formazione_esecutori(request, persone) -> dict | None:
    """Formazione obbligatoria scaduta o mai fatta di chi esegue il processo.

    Stesso calcolo di Report conformità › Competenze. Il dettaglio per persona solo con
    l'accesso alla formazione; gli altri vedono i totali. ``None`` se non calcolabile.
    """
    if not persone or not persone["esecutori"]:
        return None
    from anagrafica.acl_bootstrap import PERM_FORMAZIONE_VIEW
    from anagrafica.reportistica.dati import Contesto, Perimetro
    from anagrafica.services import requisiti

    oggi = timezone.localdate()
    try:
        ctx = Contesto(date_from=oggi, date_to=oggi, perimetro=Perimetro(), today=oggi)
        ids = {ctx.canonico(p["legacy_id"]) for p in persone["esecutori"]}
        in_forza = {p.id: p for p in ctx.dipendenti() if p.id in ids}
        mancanti = [v for v in requisiti.formazione(ctx, in_forza)
                    if v.obbligatorio and v.stato in {"SCADUTO", "MAI_FREQUENTATO"}]
    except Exception:
        logger.exception("Scheda processo: formazione degli esecutori non calcolata")
        return None
    righe = [{"persona": in_forza[v.persona].nominativo, "legacy_id": v.persona,
              "corso": getattr(v.corso, "titolo", "") or getattr(v.corso, "codice", ""),
              "scadenza": v.scadenza, "scaduto": v.stato == "SCADUTO"} for v in mancanti]
    righe.sort(key=lambda r: (r["persona"].casefold(), r["corso"].casefold()))
    return {"persone": len({r["legacy_id"] for r in righe}), "scaduti": sum(r["scaduto"] for r in righe),
            "mai": sum(not r["scaduto"] for r in righe),
            "righe": righe if request_has_permission_code(request, PERM_FORMAZIONE_VIEW) else []}


def _persone_processo(processo):
    """Owner ed esecutori dalla struttura organizzativa (anagrafica). Fail-safe."""
    from anagrafica.services.struttura_processo import persone_processo

    try:
        return persone_processo(processo)
    except Exception:
        return None
