"""Soppressioni (manuali e apprese): elenco, scadenze, hit, nuova, modifica e revoca con motivo.

Il modulo si apre qui; lo salva ``views.admin_config_suppressions`` (permesso di configurazione).
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import SecurityAlertDismissal, SecurityAlertSuppressionRule
from .permissions import can_view_security_center
from .services import soc_settings, soppressioni_scadenza
from .services.configuration import can_configure_soc
from .services.learned_suppression import revoke_rule

KIND_FILTERS = {"apprese": "Apprese", "manuali": "Manuali", "tutte": "Tutte"}
# «Crea soppressione» dallo Storico apre il modulo già compilato con questi parametri.
CAMPI_PRECOMPILATI = ("name", "source", "event_type", "severity", "reason")
MAX_REGOLE = 500
STATE_FILTERS = {"attive": "Attive", "in-scadenza": "In scadenza", "scadute": "Scadute o revocate", "tutte": "Tutte"}


def _denied(request):
    from .views import _security_center_denied

    return _security_center_denied(request)


def _filtri(request):
    kind = request.GET.get("tipo", "tutte")
    state = request.GET.get("stato", "attive")
    return kind if kind in KIND_FILTERS else "tutte", state if state in STATE_FILTERS else "attive"


def qs_filtri(request) -> str:
    kind, state = _filtri(request)
    return urlencode({"tipo": kind, "stato": state})


def _modulo(request) -> dict:
    """Modulo della soppressione manuale: vuoto (?nuova=1), già compilato da querystring o per la modifica (?edit=)."""
    from .forms import SecurityAlertSuppressionRuleForm

    if request.GET.get("edit"):
        pk = request.GET["edit"]
        editing = get_object_or_404(SecurityAlertSuppressionRule, pk=pk if pk.isdigit() else 0)
        return {"form": SecurityAlertSuppressionRuleForm(instance=editing), "editing": editing}
    # Solo valori iniziali (il modulo non è legato): si salva solo con «Crea», dopo la revisione.
    initial = {k: request.GET[k][:500] for k in CAMPI_PRECOMPILATI if request.GET.get(k)}
    if initial or request.GET.get("nuova"):
        return {"form": SecurityAlertSuppressionRuleForm(initial=initial), "editing": None}
    return {}


def suppressions_list(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    context = contesto_elenco(request)
    if context["can_edit"]:
        context.update(_modulo(request))
    return render(request, "security/suppressions.html", context)


def contesto_elenco(request) -> dict:
    now = timezone.now()
    kind, state = _filtri(request)
    qs = SecurityAlertSuppressionRule.objects.select_related("source", "created_by").order_by("-is_active", "expires_at", "-created_at")
    learned_q = Q(owner=SecurityAlertSuppressionRule.LEARNED_OWNER)
    if kind == "apprese":
        qs = qs.filter(learned_q)
    elif kind == "manuali":
        qs = qs.exclude(learned_q)
    # Una sola definizione di «attiva» e «in scadenza» (soglia di /soc/impostazioni/, la stessa del promemoria).
    live_q = soppressioni_scadenza.attive_q(now)
    expiring_q = soppressioni_scadenza.in_scadenza_q(now)
    if state == "attive":
        qs = qs.filter(live_q)
    elif state == "in-scadenza":
        qs = qs.filter(expiring_q)
    elif state == "scadute":
        qs = qs.exclude(live_q)
    expiring_ids = set(SecurityAlertSuppressionRule.objects.filter(expiring_q).values_list("pk", flat=True))
    trovate = qs.count()
    rules = list(qs[:MAX_REGOLE])
    for rule in rules:
        rule.is_live = rule.is_active and not rule.is_expired
        rule.expiring = rule.pk in expiring_ids
    all_rules = SecurityAlertSuppressionRule.objects.all()
    counts = {
        "learned_active": all_rules.filter(learned_q).filter(live_q).count(),
        "manual_active": all_rules.exclude(learned_q).filter(live_q).count(),
        "expiring": len(expiring_ids),
    }
    filtri = qs_filtri(request)
    return {
        "rules": rules, "trovate": trovate, "qs_filtri": filtri, "toggle_field": "is_active", "deletable": True,
        "page_url": reverse("security:suppressions"),
        "form_action": reverse("security:admin_config_suppressions") + "?" + filtri, "kind": kind, "state": state, "kind_filters": KIND_FILTERS, "state_filters": STATE_FILTERS,
        "counts": counts, "can_edit": can_configure_soc(request), "expiring_days": soppressioni_scadenza.giorni(),
        "expiring_alert": soc_settings.value("soppressione.scadenza.alert"),
        "learning_enabled": soc_settings.value("soppressione.appresa.attivo"),
        "threshold": soc_settings.value("soppressione.appresa.soglia"),
        "window_days": soc_settings.value("soppressione.appresa.finestra_giorni"),
        "recent_dismissals": SecurityAlertDismissal.objects.select_related("alert", "learned_rule")[:20],
        **_silenzi_registro(request),
    }


def _silenzi_registro(request) -> dict:
    """Seconda sezione: le regole di silenzio del Registro accessi, solo per chi può consultarlo (R10)."""
    try:
        from registro_log import silenzi
        from registro_log.permessi import puo_configurare, puo_consultare

        if not puo_consultare(request):
            return {"silenzi_visibili": False}
        return {"silenzi_visibili": True, "righe": silenzi.righe_pagina(), "puo_configurare": puo_configurare(request.user),
                "silenzi_next": reverse("security:suppressions") + "#silenzi"}
    except Exception:  # noqa: BLE001 - senza il modulo del registro la pagina mostra solo le soppressioni
        return {"silenzi_visibili": False}


@require_POST
def suppression_revoke(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    if not can_configure_soc(request):
        messages.error(request, "Per revocare una soppressione serve il permesso di configurazione del SOC.")
        return redirect("security:suppressions")
    rule = get_object_or_404(SecurityAlertSuppressionRule, pk=pk)
    reason = request.POST.get("reason", "").strip()
    if not reason:
        messages.error(request, "Scrivi il motivo della revoca.")
        return redirect("security:suppressions")
    if revoke_rule(rule, user=request.user, reason=f"Revocata da {request.user.get_username()}: {reason}"):
        messages.success(request, f"Soppressione «{rule.name}» revocata: le prossime occorrenze torneranno a creare alert.")
    else:
        messages.info(request, "La soppressione era già spenta.")
    return redirect("security:suppressions")


@require_POST
def suppressions_bulk(request):
    """Revoca insieme le soppressioni selezionate, con un motivo unico che resta su ognuna."""
    if not can_view_security_center(request.user):
        return _denied(request)
    if not can_configure_soc(request):
        messages.error(request, "Per revocare una soppressione serve il permesso di configurazione del SOC.")
        return redirect("security:suppressions")
    ids = [int(v) for v in request.POST.getlist("rule_ids") if str(v).isdigit()]
    reason = request.POST.get("reason", "").strip()[:500]
    back = request.POST.get("next", "")
    back = back if back.startswith("/soc/") and "//" not in back else reverse("security:suppressions")
    if not ids:
        messages.error(request, "Nessuna soppressione selezionata.")
        return redirect(back)
    if not reason:
        messages.error(request, "Scrivi il motivo della revoca: resta su ogni soppressione.")
        return redirect(back)
    fatte = sum(1 for rule in SecurityAlertSuppressionRule.objects.filter(pk__in=ids)
                if revoke_rule(rule, user=request.user, reason=f"Revocata da {request.user.get_username()}: {reason}"))
    messages.success(request, f"{fatte} soppression{'e revocata' if fatte == 1 else 'i revocate'}: le prossime occorrenze torneranno a creare alert."
                     if fatte else "Le soppressioni selezionate erano già spente.")
    return redirect(back)
