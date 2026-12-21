"""Formazione › Corsi per chi non entra nel portale: link aperti, elenco per reparto e fogli con il QR."""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .services import elearning_link_aperto as link_aperto
from .services import elearning_senza_accesso as S

ROTTA = "anagrafica:elearning_senza_accesso"


def _editor(request) -> bool:
    from .views import _can_edit_formazione
    return _can_edit_formazione(request)


def _nega(request):
    messages.error(request, "Pagina riservata a chi gestisce la formazione.")
    return redirect("anagrafica:formazione_dashboard")


def persone_filtrate(request, dati: dict) -> list[dict]:
    return S.filtra(dati["persone"], reparto=(request.GET.get("reparto") or "").strip(),
                    solo_corsi=request.GET.get("solo") == "corsi")


@login_required
def elearning_senza_accesso(request):
    if not _editor(request):
        return _nega(request)
    dati, base = S.calcola(), reverse(ROTTA)
    senza_link = [c for c in dati["corsi"] if not c["attivo"]]
    ferme = sum(f["n"] for f in dati["fermi"])
    kpi = [
        dict(tono="navy", icona="i-users", valore=len(dati["persone"]), label="Mai entrati nel portale",
             sub=f"su {dati['n_organico']} in organico", url=base + "#persone", title="Tutte le persone mai entrate"),
        dict(tono="orange", icona="i-cap", valore=dati["con_corsi"], label="Con un corso da fare",
             sub="tra chi non è mai entrato", url=base + "?solo=corsi#persone", title="Solo chi ha un corso online da fare"),
        dict(tono="amber", icona="i-alert-tri", valore=len(senza_link), label="Corsi senza link attivo",
             sub="non si fanno dal telefono", url=base + "#corsi", title="I corsi a cui manca il link"),
        dict(tono="violet", icona="i-clock", valore=ferme, label="Assegnazioni ferme",
             sub="corso online spento", url=base + "#fermi" if ferme else "", title="Assegnazioni che nessuno può completare"),
    ]
    return render(request, "anagrafica/pages/elearning_senza_accesso.html", {
        "dati": dati, "kpi": kpi, "senza_link": senza_link, "persone": persone_filtrate(request, dati),
        "reparti": sorted({p["reparto"] for p in dati["persone"]}, key=str.casefold),
        "reparto": (request.GET.get("reparto") or "").strip(), "solo": request.GET.get("solo") == "corsi",
        "oggi": timezone.localdate(), "si_stampa": any(c["attivo"] for c in dati["corsi"]),
    })


@login_required
@require_POST
def elearning_senza_accesso_link(request):
    """Attiva il link aperto dei corsi scelti (solo quelli che chi non entra deve ancora fare)."""
    if not _editor(request):
        return _nega(request)
    from core.audit import log_action

    oggi, grezza = timezone.localdate(), (request.POST.get("scade_il") or "").strip()
    try:
        scade_il = date.fromisoformat(grezza) if grezza else None
        valida = scade_il is None or scade_il >= oggi
    except ValueError:
        scade_il, valida = None, False
    if not valida:
        messages.error(request, "«Valido fino al» deve essere una data da oggi in poi.")
        return redirect(reverse(ROTTA) + "#corsi")
    scelti = {int(v) for v in request.POST.getlist("corsi") if v.isdigit()}
    attivati = [c["corso"] for c in S.calcola(oggi)["corsi"] if not c["attivo"] and c["corso"].pk in scelti]
    for corso in attivati:
        link_aperto.attiva_o_rigenera(corso, request.user, scade_il=scade_il)
        log_action(request, "elearning_link_aperto_attiva", "anagrafica", {"corso": corso.pk}, oggetto=corso)
    if attivati:
        messages.success(request, "Link attivo per: " + ", ".join(c.titolo for c in attivati) + ". Ora puoi stampare i fogli.")
    else:
        messages.info(request, "Nessun link da attivare.")
    return redirect(reverse(ROTTA) + "#corsi")


@login_required
def elearning_senza_accesso_foglio(request):
    """Fogli da stampare: uno per reparto con i QR; con ``?nomi=1`` anche l'elenco per il capo."""
    if not _editor(request):
        return _nega(request)
    fogli = S.fogli(S.calcola(), reparto=(request.GET.get("reparto") or "").strip())
    if not fogli:
        messages.info(request, "Nessun foglio da stampare: serve almeno un corso da fare con il link attivo.")
        return redirect(ROTTA)
    return render(request, "anagrafica/pages/elearning_senza_accesso_foglio.html",
                  {"fogli": fogli, "nomi": request.GET.get("nomi") == "1", "oggi": timezone.localdate()})
