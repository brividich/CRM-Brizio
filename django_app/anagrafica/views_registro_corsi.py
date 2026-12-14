"""«Registro corsi» (14/12/2026): carica l'Excel del registro, prova a secco, applica, ripristina.

Riservata a chi gestisce la formazione (come «Integrità dati»). Le scritture partono solo dai
pulsanti, con la foto prima; le righe «a scelta» si scrivono solo se spuntate.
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
def registro_corsi(request):
    from .models_formazione import RegistroCorsiConfronto, RegistroCorsiRiga as R
    from .services import registro_corsi as rc

    if not _can_edit_formazione(request):
        messages.error(request, "Il registro corsi è riservato a chi gestisce la formazione.")
        return redirect("anagrafica:formazione_dashboard")
    qui = reverse("anagrafica:formazione_registro_corsi")

    if request.method == "POST":
        azione = request.POST.get("azione") or ""
        if azione == "carica":
            f = request.FILES.get("file")
            if f is None or not f.name.lower().endswith(".xlsx"):
                messages.error(request, "Scegli il file Excel (.xlsx) del registro corsi.")
                return redirect(qui)
            try:
                conf = rc.analizza(f, user=request.user, nome_file=f.name)
            except Exception as exc:  # noqa: BLE001 — file non leggibile o colonne diverse
                messages.error(request, f"File non letto: {exc}"[:300])
                return redirect(qui)
            _audit_formazione(request, "registro_corsi_caricato", {"confronto": conf.pk, "corsi": conf.righe_totali,
                                                                   **conf.conteggi.get("gruppi", {})})
            messages.success(request, f"Registro letto: {conf.righe_totali} corsi confrontati. Niente è cambiato.")
            return redirect(qui)
        conf = get_object_or_404(RegistroCorsiConfronto, pk=request.POST.get("confronto") or 0)
        ritorno = qui
        try:
            if azione in ("applica", "applica_scelte"):
                scelte = None
                if azione == "applica_scelte":
                    scelte = [int(x) for x in request.POST.getlist("riga") if x.isdigit()]
                    ritorno = qui + "?gruppo=SCELTA#elenco"
                    if not scelte:
                        raise ValueError("Spunta almeno una riga.")
                esito = rc.applica(conf, request.user, righe_scelte=scelte)
                _audit_formazione(request, "registro_corsi_applicato", {"confronto": conf.pk, "a_scelta": scelte is not None, **esito})
                messages.success(request, f"Allineato: {esito['scritte']} valori scritti su {esito['edizioni']} edizioni e "
                                          f"{esito['corsi']} corsi"
                                          + (f"; {esito['saltate']} saltati perché cambiati nel frattempo" if esito["saltate"] else "")
                                          + (f"; il prossimo corso nuovo parte dopo il numero {esito['contatore']}" if esito.get("contatore") else "")
                                          + ". «Ripristina com'era» riporta tutto indietro.")
            elif azione == "ripristina":
                esito = rc.ripristina(conf, request.user)
                _audit_formazione(request, "registro_corsi_ripristinato", {"confronto": conf.pk, **esito})
                messages.success(request, f"Ripristinato: {esito['righe']} tra edizioni e corsi sono tornati com'erano.")
        except ValueError as exc:
            messages.error(request, str(exc)[:300])
        return redirect(ritorno)

    conf = RegistroCorsiConfronto.objects.first()
    ctx = {"conf": conf, "gruppi": R.GRUPPI, "campi": R.CAMPI}
    if conf is not None:
        qs = conf.righe.all()
        f = {"gruppo": request.GET.get("gruppo") or "", "campo": request.GET.get("campo") or "",
             "q": (request.GET.get("q") or "").strip()}
        if f["gruppo"]:
            qs = qs.filter(gruppo=f["gruppo"])
        if f["campo"]:
            qs = qs.filter(campo=f["campo"])
        if f["q"]:
            qs = qs.filter(Q(codice__icontains=f["q"]) | Q(corso_titolo__icontains=f["q"]) | Q(codice_sessione__icontains=f["q"])
                           | Q(prima__icontains=f["q"]) | Q(dopo__icontains=f["q"]) | Q(nota__icontains=f["q"]))
        pagina = Paginator(qs, PER_PAGINA).get_page(request.GET.get("p"))
        ctx.update({
            "prova": rc.prova(conf), "filtri": f, "n_filtrate": qs.count(), "pagina": pagina,
            "conta_gruppi": dict(conf.righe.values_list("gruppo").annotate(n=Count("id"))),
            "conta_campi": dict(conf.righe.values_list("campo").annotate(n=Count("id"))),
            "ci_sono_scelte": any(r.gruppo == R.SCELTA and not r.applicata_il for r in pagina),
        })
    return render(request, "anagrafica/pages/formazione_registro_corsi.html", ctx)
