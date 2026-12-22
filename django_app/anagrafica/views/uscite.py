"""Amministrazione › Uscite previste, e modifica di più persone dall'elenco dipendenti."""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from ..services import persone_in_blocco as blocco
from ..services import uscite as U
from . import _helpers


def _intero(v, predefinito: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return predefinito


def _data(v) -> date | None:
    try:
        return date.fromisoformat((v or "").strip())
    except ValueError:
        return None


def uscite_filtri(request) -> dict:
    anni = _intero(request.GET.get("anni"), 5)
    eta = _intero(request.GET.get("eta"), U.ETA_PREDEFINITA)
    return {
        "anni": anni if anni in U.ANNI else 5,
        "eta": min(max(eta, U.ETA_MIN), U.ETA_MAX),
        "solo": request.GET.get("solo") if request.GET.get("solo") in ("anno", "scoperte") else "",
    }


def uscite_righe(filtri: dict) -> tuple[list[dict], dict]:
    """(righe filtrate, calcolo completo): stessa fonte per pagina ed export."""
    calcolo = U.calcola(eta=filtri["eta"], anni=filtri["anni"])
    righe = calcolo["righe"]
    if filtri["solo"] == "anno":
        righe = [r for r in righe if r["entro_anno"]]
    elif filtri["solo"] == "scoperte":
        righe = [r for r in righe if r["scoperte"]]
    return righe, calcolo


@login_required
def uscite_previste(request):
    if not _helpers._check_hr_permission(request):
        messages.error(request, "Accesso riservato agli utenti HR.")
        return redirect("anagrafica:index")
    if request.method == "POST":
        return _salva_uscita(request)
    filtri = uscite_filtri(request)
    righe, calcolo = uscite_righe(filtri)
    tutte = calcolo["righe"]
    U.collega_formazione(righe, ritorno=request.get_full_path())
    base = f"{reverse('anagrafica:uscite_previste')}?anni={filtri['anni']}&eta={filtri['eta']}"
    scoperte = {(d["tipo"], d["nome"]) for r in tutte for d in r["scoperte"]}
    n_scoperte = sum(1 for r in tutte if r["scoperte"])
    kpi = [
        dict(tono="navy", icona="i-users", valore=len(tutte), label=f"Uscite entro {filtri['anni']} ann{'o' if filtri['anni'] == 1 else 'i'}",
             sub=f"su {calcolo['n_organico']} in organico", url=base, title="Tutte le uscite previste nel periodo"),
        dict(tono="orange", icona="i-clock", valore=sum(1 for r in tutte if r["entro_anno"]), label="Entro 12 mesi",
             sub="comprese le date già passate", url=base + "&solo=anno", title="Solo chi esce entro 12 mesi"),
        dict(tono="amber", icona="i-alert-tri", valore=n_scoperte, label="Persone da affiancare",
             sub="lasciano qualcosa di scoperto", url=base + "&solo=scoperte", title="Solo chi lascia mansioni o ruoli scoperti"),
        dict(tono="violet", icona="i-clipboard", valore=len(scoperte), label="Mansioni e ruoli scoperti",
             sub="nessuno che resta li copre", url=base + "&solo=scoperte", title="Apri le persone che li coprono oggi"),
        dict(tono="cyan", icona="i-calendar", valore=len(calcolo["senza_nascita"]), label="Senza data di nascita",
             sub="non si può stimare", url=base + "#senza-nascita" if calcolo["senza_nascita"] else "", title="Persone senza data di nascita"),
    ]
    return render(request, "anagrafica/pages/uscite_previste.html", {
        "righe": righe, "kpi": kpi, "filtri": filtri, "anni_scelte": U.ANNI, "limite": calcolo["limite"],
        "eta_min": U.ETA_MIN, "eta_max": U.ETA_MAX, "senza_nascita": calcolo["senza_nascita"],
        "persone": calcolo["persone"], "filtrata": bool(filtri["solo"]), "url_base": base,
    })


def _salva_uscita(request):
    from ..models import UscitaPrevista

    ritorno = redirect(reverse("anagrafica:uscite_previste") + (f"?{request.GET.urlencode()}" if request.GET else ""))
    lid = _intero(request.POST.get("legacy_id"), 0)
    persone = dict(U.calcola(anni=1)["persone"])
    if lid not in persone:
        messages.error(request, "Persona non trovata nell'organico.")
        return ritorno
    grezza = (request.POST.get("data_prevista") or "").strip()
    quando = _data(grezza)
    if grezza and quando is None:
        messages.error(request, "Data non valida.")
        return ritorno
    affianca = _intero(request.POST.get("affianca"), 0) or None
    if affianca is not None and (affianca == lid or affianca not in persone):
        messages.error(request, "Scegli un'altra persona per il passaggio di consegne.")
        return ritorno
    nota = (request.POST.get("nota") or "").strip()[:300]
    if quando is None and affianca is None and not nota:
        UscitaPrevista.objects.filter(legacy_anagrafica_id=lid).delete()
        messages.success(request, f"{persone[lid]}: indicazioni tolte, vale la stima.")
    else:
        UscitaPrevista.objects.update_or_create(legacy_anagrafica_id=lid, defaults={
            "data_prevista": quando, "affianca_legacy_id": affianca, "nota": nota, "aggiornato_da": request.user})
        messages.success(request, f"{persone[lid]}: indicazioni salvate.")
    _helpers._audit_safe(request, "uscita_prevista", "anagrafica", {
        "legacy_anagrafica_id": lid, "data_prevista": quando.isoformat() if quando else "", "affianca": affianca})
    return ritorno


def campi_in_blocco(request) -> dict[str, str]:
    """I dati che l'utente può cambiare a più persone insieme (vuoto = nessuna selezione in elenco)."""
    campi = {}
    if _helpers._check_hr_permission(request):
        campi[blocco.CCNL] = blocco.CAMPI[blocco.CCNL]
    if _helpers._is_anagrafica_admin(request):
        campi[blocco.REPARTO] = blocco.CAMPI[blocco.REPARTO]
        campi[blocco.RESPONSABILE] = blocco.CAMPI[blocco.RESPONSABILE]
    return campi


@login_required
def persone_in_blocco(request):
    """Le persone spuntate nell'elenco → dato da cambiare → anteprima → registrazione."""
    from core import naming

    from ..models import Reparto, StoricoContratto
    from .dipendenti import build_dipendenti_rows

    elenco = reverse("anagrafica:dipendenti_list")
    campi = campi_in_blocco(request)
    if not campi:
        messages.error(request, "Non hai i permessi per modificare più persone insieme.")
        return redirect(elenco)
    if request.method != "POST":
        return redirect(elenco)
    scelti = {int(x) for x in request.POST.getlist("persone") if x.isdigit()}
    # Solo righe che l'utente vede nell'elenco: un id scritto a mano non passa.
    visibili = {int(r.get("id") or 0): r for r in build_dipendenti_rows(request, apply_filters=False)}
    righe = {lid: visibili[lid] for lid in sorted(scelti) if lid in visibili}
    if not righe:
        messages.error(request, "Scegli almeno una persona dall'elenco.")
        return redirect(elenco)
    nomi = {lid: naming.nome_completo(r.get("nome"), r.get("cognome")) for lid, r in visibili.items()}
    campo = request.POST.get("campo") if request.POST.get("campo") in campi else next(iter(campi))
    scelta = {"campo": campo, "ccnl": (request.POST.get("ccnl") or "").strip(),
              "reparto": (request.POST.get("reparto") or "").strip(),
              "responsabile": (request.POST.get("responsabile") or "").strip(),
              "data": request.POST.get("data") or timezone.localdate().isoformat(),
              "motivo": (request.POST.get("motivo") or "").strip()[:200]}
    azione = request.POST.get("azione")
    esiti = None
    if azione in ("prova", "applica"):
        try:
            esiti = blocco.esegui(righe, campo, valore=scelta[campo], data=_data(scelta["data"]), motivo=scelta["motivo"],
                                  nomi=nomi, user=request.user, applica=azione == "applica")
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            if azione == "applica":
                fatti = [e.legacy_id for e in esiti if e.azione == "cambia"]
                errori = [e for e in esiti if e.azione == "errore"]
                _helpers._audit_safe(request, "persone_in_blocco", "anagrafica", {
                    "campo": campo, "valore": scelta[campo], "data": scelta["data"] if campo == blocco.REPARTO else "",
                    "motivo": scelta["motivo"], "persone": fatti, "errori": [e.legacy_id for e in errori]})
                messages.success(request, f"{campi[campo]}: {len(fatti)} person{'a aggiornata' if len(fatti) == 1 else 'e aggiornate'}.")
                if errori:
                    messages.error(request, "Non registrate: " + ", ".join(e.nome for e in errori) + ". Riprova dalla scheda.")
                return redirect(elenco)
    return render(request, "anagrafica/pages/persone_in_blocco.html", {
        "campi": campi, "campo_label": campi[campo], "scelta": scelta, "esiti": esiti,
        "n_cambia": sum(1 for e in esiti or [] if e.azione == "cambia"),
        "persone_scelte": [(lid, nomi[lid], (r.get("reparto") or "").strip()) for lid, r in righe.items()],
        "ccnl_noti": sorted(set(StoricoContratto.objects.exclude(ccnl="").values_list("ccnl", flat=True)))
        if blocco.CCNL in campi else [],
        "reparti": list(Reparto.objects.filter(is_active=True).order_by("nome").values_list("nome", flat=True)),
        "responsabili": sorted(nomi.items(), key=lambda kv: kv[1].casefold()),
    })
