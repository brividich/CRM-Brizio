"""Rack di rete (``/assets/rete/rack/``): armadi, switch che contengono e dispositivi collegati.

Lettura con il binding ACL v2 di ``/assets/rete/`` (lo stesso di «Indirizzi IP»). Creare,
modificare o eliminare un rack richiede il permesso di modificare gli asset (come
collegare un indirizzo): il server ricontrolla nel POST. Da qui si aggiungono gli apparati
(già censiti o nuovi), si cambiano tipo, porte e membro, si tolgono dal rack e si spostano
i dispositivi rimasti su uno switch dismesso o scritto a mano (``services/rete_rack.py``).
"""
from __future__ import annotations

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from core.audit import log_action

from .models import Asset, AssetEndpoint, RackRete
from .services import rete_rack as servizio
from .services import rete_switch
from .views_rete import _puo_collegare, _puo_creare_asset

GUIDA_ANCORA = "#rete-rack"


class RackForm(forms.ModelForm):
    class Meta:
        model = RackRete
        fields = ["codice", "nome", "ubicazione", "prefisso_porte", "prefisso_patch", "note"]
        labels = {
            "codice": "Codice",
            "nome": "Nome",
            "ubicazione": "Ubicazione",
            "prefisso_porte": "Prefisso porte switch",
            "prefisso_patch": "Prefisso patch panel",
            "note": "Note",
        }
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["codice"].widget.attrs["placeholder"] = "Es. R0"
        self.fields["nome"].widget.attrs["placeholder"] = "Es. Armadio CED"
        self.fields["ubicazione"].widget.attrs["placeholder"] = "Es. CED piano terra"
        self.fields["prefisso_porte"].widget.attrs["placeholder"] = "Es. A0"
        self.fields["prefisso_patch"].widget.attrs["placeholder"] = "Es. Q0"

    def clean_codice(self):
        return (self.cleaned_data.get("codice") or "").strip().upper()

    def _prefisso(self, campo: str) -> str:
        grezzo = (self.cleaned_data.get(campo) or "").strip()
        valore = rete_switch.prefisso_valido(grezzo)
        if grezzo and not valore:
            raise forms.ValidationError("Solo lettere e cifre, es. A0.")
        altri = RackRete.objects.filter(**{campo: valore}).exclude(pk=self.instance.pk) if valore else None
        if altri is not None and (altro := altri.first()):
            raise forms.ValidationError(f"Già usato dal rack {altro.codice}.")
        return valore

    def clean_prefisso_porte(self):
        return self._prefisso("prefisso_porte")

    def clean_prefisso_patch(self):
        return self._prefisso("prefisso_patch")


def _shell(request: HttpRequest) -> dict:
    from .views import _assets_shell_context

    return _assets_shell_context(request, search_placeholder="Cerca asset, seriali o utenti")


def _salva(request: HttpRequest) -> tuple[bool, RackForm | None]:
    """POST di creazione, modifica o eliminazione. ``(fatto, form con errori)``."""
    azione = request.POST.get("azione") or ""
    rack_id = request.POST.get("rack") or ""
    rack = RackRete.objects.filter(pk=int(rack_id)).first() if rack_id.isdigit() else None
    if azione == "elimina":
        if rack is None:
            messages.error(request, "Rack non trovato: ricarica la pagina.")
            return True, None
        switch = rack.switch.count()
        log_action(request, "rete_rack_eliminato", "assets", {"codice": rack.codice, "switch": switch})
        rack.delete()
        messages.success(request, f"Rack {rack.codice} eliminato." + (f" I suoi {switch} switch restano senza rack." if switch else ""))
        return True, None
    form = RackForm(request.POST, instance=rack)
    if not form.is_valid():
        return False, form
    nuovo = rack is None
    rack = form.save()
    log_action(request, "rete_rack_creato" if nuovo else "rete_rack_modificato", "assets",
               {"codice": rack.codice, "prefisso_porte": rack.prefisso_porte, "prefisso_patch": rack.prefisso_patch})
    messages.success(request, f"Rack {rack.codice} {'creato' if nuovo else 'salvato'}.")
    return True, None


def _puo_modificare_asset(request: HttpRequest, asset_id: int) -> bool:
    from .views import _can_edit_asset

    return _can_edit_asset(request, asset_id)


def _asset_da_post(request: HttpRequest) -> Asset:
    """Apparato scelto: per id (dalle righe) o per matricola (dalla casella con i suggerimenti)."""
    asset_id, tag = request.POST.get("asset") or "", (request.POST.get("matricola") or "").strip()
    asset = None
    if asset_id.isdigit():
        asset = Asset.objects.filter(pk=int(asset_id)).select_related("rack").first()
    elif tag:
        asset = Asset.objects.filter(asset_tag__iexact=tag).select_related("rack").first()
    if asset is None:
        raise servizio.ErroreRack("Apparato non trovato: scegli la matricola dall'elenco.")
    if not _puo_modificare_asset(request, asset.pk):
        raise servizio.ErroreRack(f"Non hai il permesso di modificare {asset.asset_tag}.")
    return asset


def _azione_apparato(request: HttpRequest, azione: str) -> int | None:
    """Azioni sugli apparati. Torna l'id del rack da riaprire, se serve."""
    if azione == "apparato_nuovo":
        if not _puo_creare_asset(request):
            raise servizio.ErroreRack("Per censire un apparato nuovo serve il permesso di creare asset.")
        rack_id = request.POST.get("rack") or ""
        rack = RackRete.objects.filter(pk=int(rack_id)).first() if rack_id.isdigit() else None
        if rack is None:
            raise servizio.ErroreRack("Scegli il rack.")
        asset, esito = servizio.crea_apparato(rack, request.POST, request.user)
        log_action(request, "rete_apparato_creato", "assets", {"asset": asset.pk, "rack": rack.codice, "tipo": asset.rete_tipo})
        messages.success(request, f"Apparato {asset.asset_tag} creato.")
    elif azione == "sposta":
        esito = _sposta(request)
        rack = None
    else:
        asset = _asset_da_post(request)
        if azione == "apparato_togli":
            codice = asset.rack.codice if asset.rack_id else ""
            servizio.togli(asset, request.user)
            log_action(request, "rete_apparato_tolto", "assets", {"asset": asset.pk, "rack": codice})
            esito = [("success", f"{asset.asset_tag} tolto dal rack {codice}: resta censito.")]
            rack = None
        else:
            esito = servizio.colloca(asset, request.POST, request.user)
            log_action(request, "rete_apparato_collocato", "assets", {
                "asset": asset.pk, "rack": asset.rack.codice if asset.rack_id else "", "tipo": asset.rete_tipo,
                "porte": asset.rete_porte, "membro": asset.switch_membro})
            rack = asset.rack
    for livello, testo in esito:
        getattr(messages, livello)(request, testo)
    return rack.pk if rack else None


def _sposta(request: HttpRequest) -> list[tuple[str, str]]:
    switch = _asset_da_post(request)
    if switch.status == Asset.STATUS_RETIRED:
        raise servizio.ErroreRack(f"{switch.asset_tag} è dismesso: scegli lo switch in uso.")
    if rete_switch.tipo_apparato(switch) not in (Asset.RETE_SWITCH, Asset.RETE_FIREWALL):
        raise servizio.ErroreRack(f"{switch.asset_tag} non è uno switch né un firewall.")
    ids = [int(v) for v in request.POST.getlist("punto") if v.isdigit()]
    endpoints = list(AssetEndpoint.objects.filter(pk__in=ids[:500]).select_related("asset"))
    if not endpoints:
        raise servizio.ErroreRack("Spunta almeno un dispositivo da spostare.")
    vietati = [ep.asset.asset_tag for ep in endpoints if not _puo_modificare_asset(request, ep.asset_id)]
    if vietati:
        raise servizio.ErroreRack(f"Non hai il permesso di modificare {', '.join(vietati[:5])}.")
    n = servizio.sposta_su(endpoints, switch, request.user)
    log_action(request, "rete_dispositivi_spostati", "assets", {"switch": switch.pk, "dispositivi": n})
    return [("success", f"{n} dispositiv{'o collegato' if n == 1 else 'i collegati'} a {switch.asset_tag}. Le porte sono rimaste quelle.")]


def _apparati_da_aggiungere() -> list[dict]:
    """Suggerimenti per «già censito»: apparati di rete, storage e server non ancora in un rack."""
    from django.db.models import Q

    qs = (Asset.objects.filter(rete_switch._filtro_switch() | Q(asset_category__label__icontains="server")
                               | Q(asset_type=Asset.TYPE_SERVER) | Q(asset_tag__icontains="-SAN-") | Q(asset_tag__icontains="-UPS-"))
          .filter(rack__isnull=True).exclude(status=Asset.STATUS_RETIRED).order_by("asset_tag").distinct()[:300])
    return [{"tag": a.asset_tag, "nome": a.name} for a in qs]


AZIONI_APPARATO = {"apparato_salva", "apparato_nuovo", "apparato_togli", "sposta"}


def _contesto_moduli(puo_modificare: bool, request: HttpRequest) -> dict:
    """Dati dei moduli di modifica (vuoti per chi guarda e basta)."""
    if not puo_modificare:
        return {}
    return {
        "tipi_apparato": Asset.RETE_TIPO_CHOICES,
        "da_aggiungere": _apparati_da_aggiungere(),
        "switch_disponibili": rete_switch.switch_disponibili(),
        "puo_creare": _puo_creare_asset(request),
    }


def _torna_a(request: HttpRequest, predefinito: int | None = None) -> HttpResponse:
    destinazione = request.POST.get("torna") or ""
    if destinazione.isdigit() and RackRete.objects.filter(pk=int(destinazione)).exists():
        return redirect("assets:rete_rack_detail", id=int(destinazione))
    if predefinito:
        return redirect("assets:rete_rack_detail", id=predefinito)
    return redirect("assets:rete_rack")


@login_required
def rete_rack(request: HttpRequest) -> HttpResponse:
    puo_modificare = _puo_collegare(request)
    form_errori = None
    if request.method == "POST":
        if not puo_modificare:
            messages.error(request, "Per gestire i rack serve il permesso di modificare gli asset.")
            return redirect("assets:rete_rack")
        azione = request.POST.get("azione") or ""
        if azione in AZIONI_APPARATO:
            try:
                rack_id = _azione_apparato(request, azione)
            except servizio.ErroreRack as errore:
                messages.error(request, str(errore))
                rack_id = None
            return _torna_a(request, rack_id)
        fatto, form_errori = _salva(request)
        if fatto:
            return _torna_a(request)
        messages.error(request, "Rack non salvato: correggi i campi segnalati.")
    data = rete_switch.panoramica_rack()
    return render(request, "assets/pages/rete_rack.html", {
        **_shell(request),
        "page_title": "Rack e switch",
        **data,
        **_contesto_moduli(puo_modificare, request),
        "puo_modificare": puo_modificare,
        "form": form_errori or RackForm(),
        "form_aperto": form_errori is not None,
        "guida_url": reverse("assets:guida") + GUIDA_ANCORA,
    })


@login_required
def rete_rack_detail(request: HttpRequest, id: int) -> HttpResponse:
    rack = get_object_or_404(RackRete, pk=id)
    puo_modificare = _puo_collegare(request)
    data = rete_switch.dettaglio_rack(rack)
    return render(request, "assets/pages/rete_rack_detail.html", {
        **_shell(request),
        "page_title": f"Rack {rack.codice}",
        "rack": rack,
        **data,
        **_contesto_moduli(puo_modificare, request),
        "puo_modificare": puo_modificare,
        "form": RackForm(instance=rack),
        "guida_url": reverse("assets:guida") + GUIDA_ANCORA,
    })
