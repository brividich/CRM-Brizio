"""Indirizzi IP dal DHCP e dal DNS di Windows Server (``/assets/rete/indirizzi/``).

I dati li scrive lo schedule ``rete_windows_sync`` (``services.rete_windows``); la
pagina filtra, incrocia con switch, WatchGuard e Intune e mostra. La stessa vista
compare nel SOC (``/soc/dispositivi/rete/``, ``security.views_work.rete_indirizzi``):
il contesto lo prepara :func:`contesto_pagina`, le azioni sulla riga :func:`azione_riga`.

Azioni sulla riga: «Conferma» collega l'indirizzo all'asset proposto (la proposta si
ricalcola: si collega solo se punta ancora allo stesso asset), «Scollega» lo stacca.
Entrambe con il permesso di modifica dell'asset, come la riconciliazione dispositivi IT.
«Crea asset» apre il modulo del nuovo asset già compilato (``?da_rete=<id>``).
"""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from core.acl import user_can_modulo_action
from core.audit import log_action

from .services import rete_windows


def _puo_configurare(request) -> bool:
    return bool(getattr(request.user, "is_superuser", False)) or user_can_modulo_action(request, "assets", "admin_assets")


def _acl_consente(request, path: str) -> bool:
    from core.middleware import acl_allows_path

    try:
        return bool(acl_allows_path(path, django_user=request.user, request=request))
    except Exception:  # noqa: BLE001 - nel dubbio il pulsante non c'è (il server decide comunque)
        return False


def _puo_creare_asset(request) -> bool:
    return _acl_consente(request, reverse("assets:asset_create"))


def _puo_collegare(request) -> bool:
    """Pulsanti Conferma/Scollega: chi può modificare gli asset (l'azione ricontrolla l'asset preciso)."""
    from .models import Asset

    primo = Asset.objects.order_by("pk").values_list("pk", flat=True).first()
    return primo is not None and _acl_consente(request, reverse("assets:asset_edit", args=[primo]))


def _azione(request: HttpRequest) -> None:
    azione = request.POST.get("azione") or ""
    if azione == "salva":
        errori = rete_windows.salva_config(request.POST.get("dhcp", ""), request.POST.get("dns", ""),
                                           request.POST.get("zone", ""), request.user)
        if errori:
            messages.error(request, " ".join(errori))
            return
        cfg = rete_windows.config()
        log_action(request, "rete_windows_config", "assets", {"dhcp": cfg["dhcp"], "dns": cfg["dns"], "zone": cfg["zone"]})
        messages.success(request, "Server DHCP e DNS salvati. Premi «Leggi adesso» per la prima lettura.")
    elif azione == "leggi":
        if not rete_windows.configurato():
            messages.error(request, "Scrivi prima almeno un server DHCP (o il server DNS con le zone).")
            return
        try:
            from security.services import letture

            ok, testo = letture.accoda("rete_windows", request.user)
        except ImportError:
            from django_q.tasks import async_task

            async_task("assets.tasks.run_rete_windows_sync")
            ok, testo = True, "Lettura in coda."
        (messages.success if ok else messages.error)(request, f"{testo} L'esito compare in cima a questa pagina.")


def puo_correggere_tipo(request) -> bool:
    """«Che cos'è» corretto a mano: chi modifica gli asset o chi configura il SOC."""
    if _puo_collegare(request) or _puo_configurare(request):
        return True
    try:
        from security.services.configuration import can_manage_security_config

        return bool(can_manage_security_config(request.user))
    except Exception:  # noqa: BLE001 - SOC non installato
        return False


def _correggi_tipo(request: HttpRequest) -> None:
    """Salva (o toglie, con «auto») il tipo scelto a mano per un MAC: vale ovunque nel portale."""
    from .models import MacRete
    from .services.mac import normalizza_mac
    from .services.rete_presenze import TIPI

    if not puo_correggere_tipo(request):
        messages.error(request, "Non hai il permesso di correggere il tipo dei dispositivi.")
        return
    mac = normalizza_mac(request.POST.get("mac"))
    tipo = request.POST.get("tipo") or ""
    if not mac or (tipo not in TIPI and tipo != "auto"):
        messages.error(request, "Dispositivo o tipo non valido: ricarica la pagina.")
        return
    ora = timezone.now()
    voce, _creata = MacRete.objects.get_or_create(mac=mac, defaults={"prima_vista": ora, "ultima_vista": ora})
    voce.tipo_manuale = "" if tipo == "auto" else tipo
    voce.tipo_corretto_da = "" if tipo == "auto" else request.user.get_username()[:150]
    voce.save(update_fields=["tipo_manuale", "tipo_corretto_da"])
    log_action(request, "rete_tipo_corretto", "assets", {"mac": mac, "tipo": voce.tipo_manuale or "automatico"})
    messages.success(request, f"{mac}: " + (f"ora è «{TIPI[tipo][0]}»." if tipo != "auto" else "tipo di nuovo automatico."))


def azione_riga(request: HttpRequest) -> bool:
    """«Conferma», «Scollega» o «Che cos'è» su un indirizzo. Ritorna True se il POST era un'azione di riga."""
    from .models import IndirizzoRete
    from .views import AUDIT_OGGETTO_ASSET, _can_edit_asset

    azione = request.POST.get("azione") or ""
    if azione == "tipo":
        _correggi_tipo(request)
        return True
    if azione not in {"collega", "scollega"}:
        return False
    riga_id = request.POST.get("riga") or ""
    riga = IndirizzoRete.objects.select_related("asset").filter(pk=int(riga_id)).first() if riga_id.isdigit() else None
    if riga is None:
        messages.error(request, "Indirizzo non trovato: ricarica la pagina.")
        return True
    if azione == "collega":
        asset, _motivo = rete_windows.proponi(riga) if riga.asset_id is None else (None, "")
        if asset is None or str(asset.pk) != (request.POST.get("asset") or ""):
            messages.warning(request, f"{riga.ip}: la proposta è cambiata, ricarica la pagina.")
            return True
        if not _can_edit_asset(request, asset.pk):
            messages.error(request, f"Non hai il permesso di modificare l'asset {asset.asset_tag}.")
            return True
        riga.asset, riga.asset_proposto, riga.motivo_proposta = asset, None, ""
        riga.save(update_fields=["asset", "asset_proposto", "motivo_proposta", "aggiornato_il"])
        log_action(request, "rete_indirizzo_collegato", "assets",
                   {"ip": riga.ip, "mac": riga.mac, "asset_id": asset.pk, "asset_tag": asset.asset_tag},
                   oggetto_tipo=AUDIT_OGGETTO_ASSET, oggetto_id=asset.pk)
        messages.success(request, f"{riga.ip} collegato a {asset.asset_tag}.")
        return True
    asset = riga.asset
    if asset is None:
        return True
    if not _can_edit_asset(request, asset.pk):
        messages.error(request, f"Non hai il permesso di modificare l'asset {asset.asset_tag}.")
        return True
    riga.asset = None
    riga.save(update_fields=["asset", "aggiornato_il"])
    log_action(request, "rete_indirizzo_scollegato", "assets",
               {"ip": riga.ip, "mac": riga.mac, "asset_id": asset.pk, "asset_tag": asset.asset_tag},
               oggetto_tipo=AUDIT_OGGETTO_ASSET, oggetto_id=asset.pk)
    messages.success(request, f"{riga.ip} scollegato da {asset.asset_tag}: la proposta torna al prossimo giro.")
    return True


def contesto_pagina(request: HttpRequest) -> dict:
    """Filtri della richiesta e dati della pagina: uguali per Asset e SOC."""
    from .models import AmbitoDhcp

    codice = request.GET.get("f") or "tutti"
    codice = codice if codice in dict(rete_windows.FILTRI) else "tutti"
    q = (request.GET.get("q") or "").strip()[:100]
    ambito_id = request.GET.get("ambito") or ""
    ambito_id = int(ambito_id) if ambito_id.isdigit() and AmbitoDhcp.objects.filter(pk=int(ambito_id)).exists() else None
    from .services.rete_presenze import TIPI

    tipo = (request.GET.get("tipo") or "")[:20]
    return {
        **rete_windows.pagina(codice, q, ambito_id, tipo=tipo),
        "puo_correggere_tipo": puo_correggere_tipo(request),
        "tipi_scelta": [(c, e) for c, (e, _acceso) in TIPI.items()],
        "q": q,
        "filter_code": codice,
        "ambito_id": ambito_id,
        "puo_creare_asset": _puo_creare_asset(request),
        "puo_collegare": _puo_collegare(request),
    }


def export_excel(request: HttpRequest, data: dict) -> HttpResponse:
    from django.utils import timezone

    from core.excel_export import make_xlsx_response

    filtro = dict(rete_windows.FILTRI).get(data["filter_code"], "Tutti")
    etichetta = filtro + (f" · «{data['q']}»" if data["q"] else "")
    log_action(request, "rete_indirizzi_export", "assets", {"filtro": data["filter_code"], "righe": len(data["righe"])})
    return make_xlsx_response(
        filename=f"indirizzi_ip_{timezone.localdate():%Y%m%d}.xlsx", columns=rete_windows.COLONNE_EXCEL,
        rows=rete_windows.righe_excel(data["righe"]), sheet_title="Indirizzi IP", title="Indirizzi IP",
        subtitle="DHCP e DNS di Windows Server, con switch, antivirus e asset del registro", filters_label=etichetta,
    )


COLONNE_PDF = ("IP", "MAC", "Che cos'è", "Nome nel DHCP", "Nomi nel DNS", "Switch", "Porta", "VLAN", "Asset", "Stato", "Ultima volta")


def dati_report_pdf(data: dict) -> dict:
    """Stessi numeri e stesse righe della pagina (e dell'Excel) nel formato dei report di Rete e VPN."""
    from .services.rete_presenze import TIPI

    filtro = dict(rete_windows.FILTRI).get(data["filter_code"], "Tutti")
    etichetta = filtro + (f" · «{data['q']}»" if data["q"] else "")
    if data.get("tipo") in TIPI:
        etichetta += f" · {TIPI[data['tipo']][0]}"
    indici = [rete_windows.COLONNE_EXCEL.index(c) for c in COLONNE_PDF]
    righe = [[r[i] for i in indici] for r in rete_windows.righe_excel(data["righe"])]
    ora = timezone.now()
    giro = data.get("ultimo_giro_at") or "mai"
    return {
        "pagina": "indirizzi", "prefisso_file": "ip", "titolo": "Indirizzi IP", "generato": ora, "filtro": etichetta,
        "sottotitolo": f"DHCP e DNS di Windows Server · ultima lettura {giro} · generato {timezone.localtime(ora):%d/%m/%Y %H:%M}",
        "copertura": {"mancanti": []}, "filtrato": etichetta != "Tutti",
        "riepilogo": [(k["label"], k["count"]) for k in data["kpi"]],
        "grafici": {"barre": [{"titolo": "Che cosa sono (indirizzi attivi)", "voci": [(t["label"], t["count"], None) for t in sorted(data["tipi"], key=lambda x: -x["count"])]}]},
        "sezioni": [
            {"titolo": "Indirizzi", "foglio": "Indirizzi", "colonne": list(COLONNE_PDF), "righe": righe,
             "larghezze": [2, 2.5, 1.8, 2.7, 2.7, 2.7, 1.2, 1.2, 2.5, 2.1, 2]},
            {"titolo": "Ambiti DHCP", "foglio": "Ambiti", "colonne": ["Server", "Ambito", "Nome", "Stato", "In uso", "Liberi", "% uso"],
             "righe": [[a.server, a.scope_id, a.nome, a.stato_label, a.in_uso, a.liberi,
                        f"{a.percentuale_uso:.0f}%" + (" · quasi pieno" if a.pieno else "") if a.percentuale_uso is not None else ""]
                       for a in data["ambiti"]], "larghezze": [2.4, 2, 3, 1.6, 1.2, 1.2, 2]},
        ],
    }


def export_pdf(request: HttpRequest, data: dict) -> HttpResponse:
    from .services import rete_report

    dati = dati_report_pdf(data)
    resp = HttpResponse(rete_report.pdf(dati), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{rete_report.nome_file(dati, "pdf")}"'
    resp["Cache-Control"] = "no-store"
    log_action(request, "rete_indirizzi_export", "assets", {"formato": "pdf", "filtro": data["filter_code"], "righe": len(data["righe"])})
    return resp


@login_required
def rete_indirizzi(request: HttpRequest) -> HttpResponse:
    from .views import _assets_shell_context

    puo_configurare = _puo_configurare(request)
    if request.method == "POST":
        if azione_riga(request):
            return redirect(request.get_full_path())
        if not puo_configurare:
            messages.error(request, "Solo gli amministratori del modulo Asset possono configurare i server DHCP e DNS.")
        else:
            _azione(request)
        return redirect(reverse("assets:rete_indirizzi") + "#config-rete")

    data = contesto_pagina(request)
    if request.GET.get("export") == "xlsx":
        return export_excel(request, data)
    if request.GET.get("export") == "pdf":
        return export_pdf(request, data)
    return render(request, "assets/pages/rete_indirizzi.html", {
        **_assets_shell_context(request, search_placeholder="Cerca IP, MAC o nome"),
        "page_title": "Indirizzi IP",
        **data,
        "puo_configurare": puo_configurare,
        "guida_url": reverse("assets:guida") + "#rete-indirizzi",
        "soc_url": _url_soc(request),
    })


def _url_soc(request) -> str:
    """Link alla stessa vista nel SOC, solo per chi vede il Security Center."""
    try:
        from security.permissions import can_view_security_center

        return reverse("security:rete_indirizzi") if can_view_security_center(request.user) else ""
    except Exception:  # noqa: BLE001 - SOC non installato
        return ""
