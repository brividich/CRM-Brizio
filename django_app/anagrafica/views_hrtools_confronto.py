"""«Confronto HR TOOLS» (n.57-58 Fase 3, 10/12/2026): carica l'export, prova a secco, applica, ripristina.

Riservata a chi gestisce la formazione (come «Integrità dati»). L'elenco «Da sistemare» si cerca e si
filtra nella pagina. Le correzioni partono solo dal pulsante, con la foto prima.
"""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .views import _audit_formazione, _can_edit_formazione

PER_PAGINA = 100


@login_required
def hrtools_confronto(request):
    from .models_formazione import HrtoolsConfronto, HrtoolsConfrontoRiga as R
    from .services import hrtools_confronto as hc

    if not _can_edit_formazione(request):
        messages.error(request, "Il confronto HR TOOLS è riservato a chi gestisce la formazione.")
        return redirect("anagrafica:formazione_dashboard")
    qui = reverse("anagrafica:formazione_hrtools_confronto")

    if request.method == "POST":
        azione = request.POST.get("azione") or ""
        if azione == "carica":
            f = request.FILES.get("file")
            if f is None or not f.name.lower().endswith(".xlsx"):
                messages.error(request, "Scegli il file courses-person.xlsx dell'export HR TOOLS.")
                return redirect(qui)
            try:
                conf = hc.analizza(f, user=request.user, nome_file=f.name)
            except Exception as exc:  # noqa: BLE001 — file non leggibile o colonne diverse
                messages.error(request, f"File non letto: {exc}"[:300])
                return redirect(qui)
            _audit_formazione(request, "hrtools_confronto_caricato", {"confronto": conf.pk, "righe": conf.righe_totali,
                                                                      **conf.conteggi.get("gruppi", {})})
            messages.success(request, f"Export letto: {conf.righe_totali} righe confrontate. Niente è cambiato.")
            return redirect(qui)
        conf = get_object_or_404(HrtoolsConfronto, pk=request.POST.get("confronto") or 0)
        try:
            if azione == "applica":
                esito = hc.applica(conf, request.user)
                _audit_formazione(request, "hrtools_confronto_applicato", {"confronto": conf.pk, **{
                    k: v for k, v in esito.items() if k != "errori"}})
                messages.success(request, f"Applicato: {esito['edizioni']} edizioni, {esito['iscrizioni']} iscrizioni, "
                                          f"{esito['completamenti']} completamenti creati; {esito['date']} date allineate. "
                                          "«Ripristina» riporta tutto com'era.")
            elif azione == "ripristina":
                esito = hc.ripristina(conf, request.user)
                _audit_formazione(request, "hrtools_confronto_ripristinato", {"confronto": conf.pk, **esito})
                messages.success(request, "Ripristinato: date com'erano, edizioni, iscrizioni e completamenti creati "
                                          "annullati. Per riprovare ricarica il file.")
        except ValueError as exc:
            messages.error(request, str(exc)[:300])
        return redirect(qui)

    conf = HrtoolsConfronto.objects.first()
    ctx = {"conf": conf, "gruppi": R.GRUPPI}
    if conf is not None:
        qs = conf.righe.all()
        f = {"gruppo": request.GET.get("gruppo") or "", "esito": request.GET.get("esito") or "",
             "q": (request.GET.get("q") or "").strip()}
        if f["gruppo"]:
            qs = qs.filter(gruppo=f["gruppo"])
        if f["esito"]:
            qs = qs.filter(esito=f["esito"])
        if f["q"]:
            qs = qs.filter(Q(persona_nome__icontains=f["q"]) | Q(codice__icontains=f["q"]) | Q(corso_titolo__icontains=f["q"])
                           | Q(codice_fiscale__icontains=f["q"]) | Q(corso_portale__icontains=f["q"]))
        ctx.update({
            "prova": hc.prova(conf), "filtri": f, "n_filtrate": qs.count(),
            "pagina": Paginator(qs, PER_PAGINA).get_page(request.GET.get("p")),
            "motivi": list(conf.righe.values_list("esito").order_by("esito").annotate(n=Count("id"))),
            "conta_gruppi": dict(conf.righe.values_list("gruppo").annotate(n=Count("id"))),
            "ok": conf.conteggi.get("esiti", {}).get("ok", 0),
        })
    return render(request, "anagrafica/pages/formazione_hrtools_confronto.html", ctx)
