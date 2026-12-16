"""Sezione Backup del SOC: panoramica con KPI, statistiche per PC e per job, log, scheda dispositivo."""
from django.shortcuts import get_object_or_404, render

from .models import BackupJobRecord
from .permissions import can_view_security_center
from .services import backup_center as svc
from .services import veeam_api
from .services.alert_simili import ESITI


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


def _days(request, default=30):
    value = request.GET.get("giorni", "")
    allowed = {days for days, _label in svc.PERIODS}
    return int(value) if value.isdigit() and int(value) in allowed else default


def backup_overview(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    days = _days(request)
    data = svc.overview(days)
    query = request.GET.get("q", "").strip()
    devices = data["devices"]
    data = {**data, "findings": _server_da_sistemare() + data["findings"]}
    solo_ko = request.GET.get("stato") == "ko"
    if solo_ko:
        devices = [row for row in devices if row["stale"] or row["last_status"] == svc.FAIL]
    if query:
        devices = [row for row in devices if query.casefold() in row["name"].casefold() or any(query.casefold() in j.casefold() for j in row["jobs"])]
    return render(request, "security/backup.html", {
        **data,
        "devices": devices,
        "devices_total": len(data["devices"]),
        "periods": svc.PERIODS,
        "query": query,
        "solo_ko": solo_ko,
        "stale_days": svc.stale_days(),
        "veeam": veeam_api.panel(),
        "esiti": ESITI,
    })


def _server_da_sistemare() -> list[dict]:
    """In cima a «Da controllare»: i server senza backup o con il backup fermo (Backup › Server)."""
    from django.urls import reverse

    from .services import backup_server as bs

    try:
        dati = bs.copertura()
    except Exception:  # noqa: BLE001 - la panoramica resta su
        return []
    righe = [r for r in dati["righe"] if r["stato"] in ("senza", "fallito", "vecchio")]
    if not righe:
        return []
    senza = [r["server"] for r in righe if r["stato"] == "senza"]
    altri = [r["server"] for r in righe if r["stato"] != "senza"]
    titolo = (f"{len(senza)} server senza backup" if senza else "") + (" · " if senza and altri else "") + \
             (f"{len(altri)} con il backup fallito o fermo" if altri else "")
    return [{"level": "high", "title": titolo, "detail": ", ".join(senza + altri)[:300], "device": "",
             "url": reverse("security:backup_server")}]


def backup_device(request):
    """Vecchio indirizzo della scheda backup del PC: ora tutto sta nella scheda PC unica."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from urllib.parse import urlencode

    from django.shortcuts import redirect
    from django.urls import reverse

    return redirect(reverse("security:pc_detail") + "?" + urlencode({"nome": request.GET.get("nome", "")}))


def backup_log(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    if request.GET.get("formato") == "csv":
        return _log_csv(request, svc.log_rows(request.GET, limit=None))
    rows = svc.log_rows(request.GET)
    jobs = BackupJobRecord.objects.order_by().values_list("job_name", flat=True).distinct()
    return render(request, "security/backup_log.html", {
        "rows": rows,
        "jobs": sorted(set(jobs)),
        "filters": {k: request.GET.get(k, "") for k in ("esito", "job", "giorni", "q", "dal", "al")},
        "status_choices": [(k, v) for k, v in svc.STATUS_LABELS.items() if k != "unknown"],
        "periods": svc.PERIODS,
        "esiti": ESITI,
    })


def _log_csv(request, rows):
    """Tutte le esecuzioni del filtro (la pagina si ferma alle prime 300)."""
    from .services import esporta_csv

    return esporta_csv.risposta(
        request, "log-backup",
        ["Quando", "Esito", "Oggetti in errore", "Job", "Prodotto", "NAS", "Dispositivi", "Dati (GB)", "Durata (minuti)", "Report"],
        ([esporta_csv.data_ora(r["at"]), r["label"], r["objects_error"] or "", r["record"].job_name, (r["vendor"] or "").capitalize(),
          (r["record"].payload or {}).get("nas_name") or "", ", ".join(r["devices"]), esporta_csv.numero(r["gb"]),
          esporta_csv.numero(r["minutes"], 0), r["record"].source.name] for r in rows),
        azione="soc_backup_log_export", filtri=esporta_csv.filtri_get(request, "esito", "job", "giorni", "q", "dal", "al"),
    )


def _ripristini_csv(request, prove):
    """Registro completo delle prove di ripristino: evidenza ISO 27001 8.13."""
    from .services import esporta_csv

    return esporta_csv.risposta(
        request, "prove-ripristino",
        ["Data", "Esito", "Sistema", "Job", "Cosa è stato ripristinato", "Durata (minuti)", "Eseguita da", "Note", "Allegato",
         "Alert", "Registrata il"],
        ([esporta_csv.data(p.data), p.get_esito_display(), p.sistema, p.job, p.cosa_ripristinato, p.durata_minuti or "", p.eseguito_da, p.note,
          esporta_csv.si_no(p.allegato), f"#{p.alert_id}" if p.alert_id else "", esporta_csv.data_ora(p.created_at)] for p in prove),
        azione="soc_prove_ripristino_export",
    )


def backup_ripristini(request):
    """Prove di ripristino (ISO 27001 8.13): registro, nuova prova, stato della cadenza."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.contrib import messages
    from django.shortcuts import redirect

    from core.audit import log_action
    from core.paginazione import pagina_elenco

    from .forms import BackupRestoreTestForm
    from .models import BackupRestoreTest
    from .services import ripristini

    if request.method == "POST":
        form = BackupRestoreTestForm(request.POST, request.FILES)
        if form.is_valid():
            prova = ripristini.registra(request.user, **form.cleaned_data)
            log_action(request, "prova_ripristino", "security", {"sistema": prova.sistema, "esito": prova.esito}, oggetto=prova)
            if prova.esito == BackupRestoreTest.ESITO_KO:
                messages.warning(request, "Prova di ripristino registrata come fallita: è stato aperto un alert del SOC.")
            else:
                messages.success(request, "Prova di ripristino registrata.")
            return redirect("security:backup_ripristini")
    else:
        if request.GET.get("formato") == "csv":
            return _ripristini_csv(request, BackupRestoreTest.objects.all())
        form = BackupRestoreTestForm(initial={"eseguito_da": request.user.get_full_name() or request.user.username})
    return render(request, "security/backup_ripristini.html", {
        "form": form,
        "stato": ripristini.stato(),
        "prove": pagina_elenco(request, BackupRestoreTest.objects.select_related("alert")),
    })


def backup_ripristino_allegato(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.http import FileResponse, Http404

    from .models import BackupRestoreTest

    prova = get_object_or_404(BackupRestoreTest, pk=pk)
    if not prova.allegato:
        raise Http404
    return FileResponse(prova.allegato.open("rb"), as_attachment=True, filename=prova.allegato.name.rsplit("/", 1)[-1])


def backup_server(request):
    """Backup › Server: ogni server conosciuto è in un backup recente? Abbinamento correggibile dal portale."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.contrib import messages
    from django.shortcuts import redirect

    from .services import backup_server as bs
    from .services.configuration import can_configure_soc

    puo = can_configure_soc(request)
    if request.method == "POST":
        if not puo:
            return _denied(request)
        server = request.POST.get("server", "").strip()
        azione = request.POST.get("azione", "")
        if server:
            if azione == "abbina" and request.POST.get("come", "").strip():
                bs.salva_abbinamento(server, come=request.POST["come"], actor=request.user)
                messages.success(request, f"{server}: abbinato a «{request.POST['come'].strip()}».")
            elif azione == "non_serve" and request.POST.get("motivo", "").strip():
                bs.salva_abbinamento(server, non_serve=request.POST["motivo"], actor=request.user)
                messages.success(request, f"{server}: segnato come «non serve backup».")
            elif azione == "automatico":
                bs.salva_abbinamento(server, actor=request.user)
                messages.success(request, f"{server}: torna all'abbinamento automatico.")
            else:
                messages.error(request, "Scegli il nome nel backup o scrivi il motivo.")
        return redirect(request.path + "#" + server.lower())
    dati = bs.copertura()
    return render(request, "security/backup_server.html", {**dati, "can_edit": puo, "stale_days": svc.stale_days()})
