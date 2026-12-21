"""Interfacce di rete dalla scheda «Tecnica e rete» e mappa porte dello switch.

Le route stanno sotto ``/assets/edit/<id>/rete/``: ricadono nel binding ACL v2 di
``assets_edit`` (prefisso), quindi chi modifica l'asset modifica anche la sua rete.
Ogni salvataggio passa da ``storico_asset.traccia`` ("Cosa è cambiato nella rete").
"""
from __future__ import annotations

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.forms import modelformset_factory
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from .models import Asset, AssetEndpoint, AssetFieldHistory
from .services import rete_rack, rete_switch, storico_asset
from .services.mac import normalizza_mac


class InterfacciaReteForm(forms.ModelForm):
    class Meta:
        model = AssetEndpoint
        fields = ["mezzo", "endpoint_name", "ip", "mac", "vlan", "switch_name", "switch_port", "punto"]
        labels = {
            "mezzo": "Collegamento",
            "endpoint_name": "Nome interfaccia",
            "ip": "IP",
            "mac": "MAC",
            "vlan": "VLAN",
            "switch_name": "Switch",
            "switch_port": "Porta SW",
            "punto": "Porta patch panel",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mezzo"].required = False
        self.fields["mac"].max_length = 32
        self.fields["mac"].widget.attrs.update({"maxlength": 32, "placeholder": "aa:bb:cc:dd:ee:ff"})
        self.fields["switch_name"].widget.attrs.update({"list": "asset-rete-switch-list", "placeholder": "Matricola dello switch"})
        self.fields["switch_port"].widget.attrs["placeholder"] = "Es. A0.1.37"
        self.fields["punto"].widget.attrs["placeholder"] = "Es. Q0.89"
        self.fields["vlan"].widget.attrs["min"] = 0

    @property
    def changed_data(self):
        # Modulo aperto prima dell'aggiunta di «Collegamento»: campo assente = non cambiato.
        cambiati = super().changed_data
        return cambiati if self.data.get(self.add_prefix("mezzo")) else [c for c in cambiati if c != "mezzo"]

    def clean_mezzo(self):
        return self.cleaned_data.get("mezzo") or self.instance.mezzo or AssetEndpoint.MEZZO_CAVO

    def clean_mac(self):
        valore = (self.cleaned_data.get("mac") or "").strip()
        if not valore:
            return ""
        mac = normalizza_mac(valore)
        if not mac:
            raise forms.ValidationError("MAC non valido: usa 12 cifre esadecimali (es. aa:bb:cc:dd:ee:ff).")
        return mac

    def clean_ip(self):
        return (self.cleaned_data.get("ip") or "").strip() or None

    def clean(self):
        cleaned = super().clean()
        for campo in ("endpoint_name", "switch_name", "switch_port", "punto"):
            if campo in cleaned:
                cleaned[campo] = (cleaned.get(campo) or "").strip()
        if cleaned.get("mezzo") == AssetEndpoint.MEZZO_WIFI:
            # Il Wi-Fi non occupa porte: switch e patch panel restano vuoti.
            for campo in ("switch_name", "switch_port", "punto"):
                cleaned[campo] = ""
        return cleaned


# Una riga vuota in fondo per aggiungere un'interfaccia: se resta vuota non si salva.
InterfacceFormSet = modelformset_factory(
    AssetEndpoint, form=InterfacciaReteForm, extra=1, can_delete=True,
)


def _can_edit(request: HttpRequest, asset: Asset) -> bool:
    from .views import _can_edit_asset

    return _can_edit_asset(request, asset.id)


def rete_context(request: HttpRequest, asset: Asset, *, can_edit: bool | None = None) -> dict:
    """Contesto del blocco «Interfacce e collegamenti di rete» (scheda e risposta HTMX)."""
    endpoints = list(asset.endpoints.all())
    risolti = rete_switch.collegamenti(endpoints)
    righe = [
        {
            "endpoint": ep,
            "switch": risolti[ep.id].switch if ep.id in risolti else None,
            "da_prefisso": risolti[ep.id].da_prefisso if ep.id in risolti else False,
            "rack": risolti[ep.id].rack if ep.id in risolti else None,
        }
        for ep in endpoints
    ]
    return {
        "asset": asset,
        "rete_righe": righe,
        "rete_can_edit": _can_edit(request, asset) if can_edit is None else can_edit,
    }


def switch_context(request: HttpRequest, asset: Asset, *, can_edit: bool | None = None) -> dict | None:
    """Mappa porte, solo per apparati di rete o asset a cui qualcosa e' gia' collegato."""
    mappa = rete_switch.mappa_switch(asset)
    if not mappa["totale"] and not rete_switch.is_switch(asset):
        return None
    mappa["can_edit"] = _can_edit(request, asset) if can_edit is None else can_edit
    return mappa


def _render_blocco(request: HttpRequest, asset: Asset) -> HttpResponse:
    return render(request, "assets/partials/rete_interfacce.html", rete_context(request, asset))


@login_required
@require_http_methods(["GET", "POST"])
def asset_rete_edit(request: HttpRequest, id: int) -> HttpResponse:
    asset = get_object_or_404(Asset, pk=id)
    if not _can_edit(request, asset):
        return HttpResponseForbidden("Non hai il permesso di modificare questo asset.")
    queryset = asset.endpoints.order_by("id")
    if request.GET.get("annulla") == "1":
        return _render_blocco(request, asset)
    if request.method == "POST":
        formset = InterfacceFormSet(request.POST, queryset=queryset, prefix="rete")
        if formset.is_valid():
            with storico_asset.traccia([asset.id], fonte=AssetFieldHistory.FONTE_FORM, utente=request.user,
                                       dettaglio="Modifica rete dalla scheda"):
                for form in formset.deleted_forms:
                    if form.instance.pk:
                        form.instance.delete()
                for form in formset.forms:
                    if form in formset.deleted_forms or not form.has_changed():
                        continue
                    endpoint = form.save(commit=False)
                    endpoint.asset = asset
                    if not endpoint.pk and not endpoint.endpoint_name:
                        endpoint.endpoint_name = "Wi-Fi" if endpoint.mezzo == AssetEndpoint.MEZZO_WIFI else (
                            "Collegamento principale" if not asset.endpoints.exists()
                            else f"Interfaccia {asset.endpoints.count() + 1}"
                        )
                    endpoint.save()
            if not request.headers.get("HX-Request"):
                messages.success(request, "Interfacce di rete aggiornate.")
                return redirect("assets:asset_view", id=asset.id)
            return _render_blocco(request, asset)
    else:
        formset = InterfacceFormSet(queryset=queryset, prefix="rete")
    return render(request, "assets/partials/rete_interfacce_form.html", {
        "asset": asset,
        "formset": formset,
        "switch_disponibili": rete_switch.switch_disponibili(),
    })


@login_required
@require_POST
def asset_rete_prefisso(request: HttpRequest, id: int) -> HttpResponse:
    """Colloca l'apparato: rack, tipo, numero di porte, membro dello stack e prefisso proprio (vuoto = quello del rack).

    Non scrive sui punti rete: l'appartenenza si calcola alla lettura, quindi le porte
    aggiunte dopo seguono lo switch e un errore si corregge cambiando un solo valore.
    Il form vecchio (solo ``prefisso``) resta valido: rack e membro non inviati non cambiano.
    """
    asset = get_object_or_404(Asset, pk=id)
    if not _can_edit(request, asset):
        return HttpResponseForbidden("Non hai il permesso di modificare questo asset.")
    torna = redirect(f"{reverse('assets:asset_view', args=[asset.id])}#asset-switch-mappa")
    try:
        esito = rete_rack.colloca(asset, request.POST, request.user)
    except rete_rack.ErroreRack as errore:
        messages.error(request, str(errore))
        return torna
    for livello, testo in esito:
        getattr(messages, livello)(request, testo)
    return torna


@login_required
@require_POST
def asset_rete_collega_mac(request: HttpRequest, id: int) -> HttpResponse:
    """«Collega MAC»: scrive sul punto rete il MAC che la tabella ARP degli switch vede con il suo IP.

    Ricontrolla la proposta al momento (l'IP può essere passato a un altro dispositivo) e lascia traccia nello storico.
    """
    from core.audit import log_action

    from .services.rete_presenze import proposte_mac

    asset = get_object_or_404(Asset, pk=id)
    if not _can_edit(request, asset):
        return HttpResponseForbidden("Non hai il permesso di modificare questo asset.")
    endpoint_id, mac = request.POST.get("endpoint", ""), (request.POST.get("mac") or "").lower()
    proposta = next((p for p in proposte_mac(asset) if str(p["endpoint"].pk) == endpoint_id and p["mac"] == mac), None)
    if proposta is None:
        messages.error(request, "Proposta non più valida: l'IP non è più visto con quel MAC. Ricarica la pagina.")
        return redirect("assets:asset_view", id=asset.id)
    ep = proposta["endpoint"]
    with storico_asset.traccia([asset.id], fonte=AssetFieldHistory.FONTE_FORM, utente=request.user,
                               dettaglio="MAC collegato dalla tabella ARP degli switch"):
        ep.mac = mac
        ep.save(update_fields=["mac"])
    log_action(request, "asset_rete_mac_collegato", "assets", {"asset": asset.id, "endpoint": ep.pk, "ip": ep.ip})
    messages.success(request, f"MAC {mac} collegato a «{ep.endpoint_name or ep.ip}». Da ora l'asset si vede negli switch.")
    return redirect(f"{reverse('assets:asset_view', args=[asset.id])}#asset-in-rete")


@login_required
@require_POST
def asset_rete_porta_vista(request: HttpRequest, id: int) -> HttpResponse:
    """«Aggiorna con la porta vista»: scrive sul punto rete la porta in cui gli switch vedono adesso l'asset.

    Ricalcola il confronto al momento: se l'asset si è spostato di nuovo, o la porta non è più diversa, non scrive.
    """
    from core.audit import log_action

    from .services.rete_presenze import rete_asset

    asset = get_object_or_404(Asset, pk=id)
    if not _can_edit(request, asset):
        return HttpResponseForbidden("Non hai il permesso di modificare questo asset.")
    endpoint_id, porta = request.POST.get("endpoint", ""), (request.POST.get("porta") or "").strip()
    vista = rete_asset(asset) or {}
    trovato = next((x["dichiarata"] for x in vista.get("dispositivi", []) if x.get("dichiarata")
                    and str(x["dichiarata"]["endpoint"].pk) == endpoint_id and x["dichiarata"]["esito"] == "diversa"
                    and x["dichiarata"]["come_punto"] == porta), None)
    if trovato is None:
        messages.error(request, "La porta vista è cambiata o coincide già con quella dichiarata. Ricarica la pagina.")
        return redirect(f"{reverse('assets:asset_view', args=[asset.id])}#asset-in-rete")
    ep = trovato["endpoint"]
    prima = ep.switch_port
    with storico_asset.traccia([asset.id], fonte=AssetFieldHistory.FONTE_FORM, utente=request.user,
                               dettaglio="Porta aggiornata con quella vista dagli switch"):
        ep.switch_port = porta
        ep.save(update_fields=["switch_port"])
    log_action(request, "asset_rete_porta_da_switch", "assets", {"asset": asset.id, "endpoint": ep.pk, "prima": prima, "dopo": porta})
    messages.success(request, f"Porta del punto rete aggiornata: {prima or '—'} → {porta}.")
    return redirect(f"{reverse('assets:asset_view', args=[asset.id])}#asset-in-rete")
