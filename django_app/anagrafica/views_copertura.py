"""Copertura formativa: report da scaricare e azioni sulle persone spuntate nell'elenco."""
from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models_formazione import TrainingAssignment, TrainingCourse, TrainingExportLog
from .services import copertura_reparti as cr, copertura_report as rep
from .views import _helpers

logger = logging.getLogger(__name__)

MIME = {"pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


@login_required
@require_GET
def formazione_copertura_report(request, tipo: str):
    """Report con i filtri della pagina (vista, reparto, corso)."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    if tipo not in rep.TIPI:
        raise Http404
    filtri = {"vista": cr.vista_valida(request.GET.get("vista")), "reparto": (request.GET.get("reparto") or "").strip(),
              "corso": (request.GET.get("corso") or "").strip()}
    if tipo == "corso" and not filtri["corso"].isdigit():
        messages.info(request, "Scegli prima un corso.")
        return redirect("anagrafica:formazione_copertura")
    dati = rep.raccogli(**filtri, visibili=_helpers._ambito_visibili(request))
    contenuto = rep.COSTRUISCI[tipo](dati)
    try:
        TrainingExportLog.objects.create(
            tipo="KPI",
            filtri_json={"report": f"copertura_{tipo}", **filtri}, righe_esportate=len(dati["voci"]), generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None)
    except Exception:
        logger.exception("Log del report di copertura non scritto (%s)", tipo)
    est = rep.TIPI[tipo]
    risposta = HttpResponse(contenuto, content_type=MIME[est])
    risposta["Content-Disposition"] = (
        f'attachment; filename="copertura_formativa_{tipo}_{timezone.localdate():%Y%m%d}.{est}"')
    return risposta


@login_required
@require_POST
def formazione_copertura_azione(request):
    """Iscrive a un'edizione (un corso solo) o assegna il corso alle persone spuntate.

    ``voce`` = «corso:persona». Le persone fuori dall'ambito di chi chiede si scartano."""
    torna = _helpers.back_sicuro(request, request.POST.get("back")) or reverse("anagrafica:formazione_copertura")
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per iscrivere o assegnare corsi.")
        return redirect(torna)
    visibili = _helpers._ambito_visibili(request)
    from .services.esterni import esterni_ids

    esterni = esterni_ids()  # mai candidati ai corsi
    scelte: dict[int, list[int]] = {}
    for grezza in request.POST.getlist("voce"):
        corso, _, persona = grezza.partition(":")
        if corso.isdigit() and persona.isdigit() and int(persona) not in esterni and (visibili is None or int(persona) in visibili):
            ids = scelte.setdefault(int(corso), [])
            if int(persona) not in ids:
                ids.append(int(persona))
    corsi = {c.pk: c for c in TrainingCourse.objects.filter(pk__in=scelte, is_active=True).exclude(stato="ARCHIVIATO")
             .select_related("piano")}
    if not corsi:
        messages.warning(request, "Nessuna persona scelta, oppure il corso non è più attivo.")
        return redirect(torna)

    if request.POST.get("azione") == "edizione":
        if len(scelte) != 1:
            messages.warning(request, "Per iscrivere a un'edizione scegli persone di un solo corso.")
            return redirect(torna)
        corso_id, ids = next(iter(scelte.items()))
        request.session["rinnovo_preselect"] = {"corso": corso_id, "ids": ids, "back": torna}
        messages.info(request, f"{len(ids)} {'persona' if len(ids) == 1 else 'persone'} da iscrivere: scegli "
                               "un'edizione già pianificata oppure compila la nuova edizione.")
        return redirect(f"{reverse('anagrafica:formazione_sessione_create')}?corso={corso_id}&rinnovo=1")

    from .services.elearning_fruizione import ciclo_per_nuova_assegnazione
    from .services.formazione_completamento import ids_in_regola

    nuove = saltate = 0
    for corso_id, corso in corsi.items():
        in_regola = ids_in_regola(corso, scelte[corso_id])
        for persona in scelte[corso_id]:
            creata = persona not in in_regola and TrainingAssignment.objects.get_or_create(
                corso=corso, legacy_anagrafica_id=persona, ciclo=ciclo_per_nuova_assegnazione(corso, persona),
                defaults={"stato": "ASSEGNATO", "piano": corso.piano, "assigned_by": request.user})[1]
            nuove += bool(creata)
            saltate += not creata
    if nuove:
        messages.success(request, "1 assegnazione creata." if nuove == 1 else f"{nuove} assegnazioni create.")
    if saltate:
        messages.info(request, "1 persona era già assegnata o in regola." if saltate == 1
                      else f"{saltate} persone erano già assegnate o in regola.")
    return redirect(torna)
