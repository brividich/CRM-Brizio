"""Cura dell'anagrafica asset: «Da sistemare», «Dalle fonti», «Riordina categorie», «Uniforma nomi», «Aggiorna da Excel».

Tutte le pagine stanno sotto ``/assets/edit/``: vale il permesso ACL «Modifica asset»,
senza binding nuovi. Si lavora solo sugli asset visibili all'utente (``services/visibilita``).
«Riordina categorie» cambia la struttura per tutti: in più richiede l'amministratore del modulo.
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from core.audit import log_action

from .models import Asset, AssetCategory, AssetFieldHistory
from .services import categoria_tipo, excel_anagrafica, nomi, qualita, storico_asset
from .services.visibilita import filtra as filtra_visibili

PER_PAGINA = 200
SESSIONE_EXCEL = "assets_excel_anagrafica"


def _shell(request, titolo: str, ancora: str) -> dict:
    from .views import _assets_shell_context, _is_assets_admin

    return {
        **_assets_shell_context(request, search_placeholder="Cerca asset, seriali o utenti"),
        "page_title": titolo,
        "guida_url": reverse("assets:guida") + ancora,
        "puo_categorie": _is_assets_admin(request),
    }


def _visibili(request):
    return filtra_visibili(request, Asset.objects.all())


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


# ── Dalle fonti ──────────────────────────────────────────────────────────────

def _torna_sicuro(request, predefinito: str) -> str:
    from django.utils.http import url_has_allowed_host_and_scheme

    torna = request.POST.get("torna", "")
    return torna if torna and url_has_allowed_host_and_scheme(torna, allowed_hosts={request.get_host()}) else predefinito


@login_required
def dalle_fonti(request: HttpRequest) -> HttpResponse:
    """Coda delle proposte dalle fonti (Intune, WatchGuard, AD, SNMP): conferma o scarta, anche in blocco."""
    from .models import PropostaFonte as P
    from .services import proposte_fonti
    from .views import _is_assets_admin

    visibili = set(_visibili(request).values_list("id", flat=True))
    puo_creare = _is_assets_admin(request)
    if request.method == "POST" and request.POST.get("azione") in ("regola_sempre", "togli_regola"):
        return _regola_fonte(request, visibili, puo_creare)
    if request.method == "POST":
        azione = request.POST.get("azione")
        ids = [int(x) for x in request.POST.getlist("id") if str(x).isdigit()][:500]
        fatte, errori = 0, []
        for p in P.objects.filter(pk__in=ids, stato=P.APERTA).select_related("asset"):
            if (p.asset_id and p.asset_id not in visibili) or (p.campo == P.CREA and not puo_creare):
                errori.append(f"{p.valore_proposto}: non hai il permesso")
                continue
            try:
                if azione == "conferma":
                    p = proposte_fonti.applica(p, utente=request.user)
                elif azione == "scarta":
                    proposte_fonti.scarta(p, utente=request.user)
                elif azione == "mai" and p.asset_id:
                    proposte_fonti.non_chiedere_piu(p, utente=request.user)
                else:
                    continue
            except ValueError as exc:
                errori.append(f"{p.valore_proposto}: {exc}")
                continue
            fatte += 1
            log_action(request, f"asset_proposta_fonte_{'confermata' if azione == 'conferma' else 'scartata'}", "assets",
                       {"asset": getattr(p.asset, "asset_tag", ""), "campo": p.campo, "prima": p.valore_attuale,
                        "dopo": p.valore_proposto, "fonte": p.fonte, "non_chiedere_piu": azione == "mai"})
        if fatte:
            messages.success(request, f"{_plurale(fatte, 'proposta', 'proposte')} {'confermat' if azione == 'conferma' else 'scartat'}{'a' if fatte == 1 else 'e'}"
                                      + (": quel campo di quegli asset non verrà più proposto." if azione == "mai" else "."))
        for e in errori[:10]:
            messages.warning(request, e)
        return redirect(_torna_sicuro(request, reverse("assets:dalle_fonti")))

    campo = request.GET.get("campo", "")
    fonte = request.GET.get("fonte", "")
    vista = request.GET.get("vista", "aperte")
    qs = P.objects.select_related("asset")
    if vista == "applicate":
        qs = qs.filter(stato=P.APPLICATA, deciso_il__gte=timezone.now() - timedelta(days=30))
    else:
        qs = qs.filter(stato=P.APERTA)
    tutte = [p for p in qs if (p.asset_id in visibili) or (p.campo == P.CREA and puo_creare)]
    conteggi = {c: sum(1 for p in tutte if p.campo == c) for c, _l in P.CAMPI}
    fonti = sorted({p.fonte for p in tutte})
    righe = [p for p in tutte if (not campo or p.campo == campo) and (not fonte or p.fonte == fonte)]
    from .models import RegolaFonte as R

    regole = list(R.objects.select_related("asset").order_by("azione", "campo", "fonte"))
    return render(request, "assets/pages/dalle_fonti.html", {
        **_shell(request, "Dalle fonti", "#dalle-fonti"),
        "righe": righe[:PER_PAGINA], "oltre": max(0, len(righe) - PER_PAGINA), "totale": len(tutte),
        "campi": [(c, label, conteggi[c]) for c, label in P.CAMPI], "campo": campo, "fonti": fonti, "fonte": fonte,
        "vista": vista, "puo_creare": puo_creare,
        "regole_sempre": [r for r in regole if r.azione == R.SEMPRE],
        "regole_mai": [r for r in regole if r.azione == R.MAI and r.asset_id in visibili],
        "suggerimenti": proposte_fonti.suggerimenti() if puo_creare else [],
        "campi_regola": [(c, label) for c, label in P.CAMPI if c not in P.SENZA_REGOLA],
        "fonti_regola": ["Intune", "WatchGuard", "SNMP"],
    })


def _regola_fonte(request: HttpRequest, visibili: set, puo_creare: bool) -> HttpResponse:
    """«Applica sempre» un campo da una fonte (amministratore degli asset) o togli una regola imparata."""
    from .models import PropostaFonte as P, RegolaFonte as R
    from .services import proposte_fonti

    torna = redirect(reverse("assets:dalle_fonti") + "#regole")
    if request.POST.get("azione") == "regola_sempre":
        if not puo_creare:
            messages.error(request, "«Applica sempre» lo decide l'amministratore degli asset.")
            return torna
        campo, fonte = request.POST.get("campo", ""), request.POST.get("fonte", "")
        try:
            regola, applicate, errori = proposte_fonti.applica_sempre(campo, fonte, utente=request.user)
        except ValueError as exc:
            messages.error(request, str(exc))
            return torna
        log_action(request, "asset_regola_fonte_creata", "assets", {"campo": campo, "fonte": fonte, "applicate": applicate})
        messages.success(request, f"«{regola.get_campo_display()}» da {fonte}: d'ora in poi si applica da sola"
                                  + (f"; {_plurale(applicate, 'proposta aperta applicata', 'proposte aperte applicate')}" if applicate else "")
                                  + (f"; {errori} rimaste da decidere perché l'asset è cambiato" if errori else "") + ".")
        return torna
    regola = R.objects.filter(pk=request.POST.get("regola") or 0).first()
    if regola is None:
        messages.error(request, "Regola non trovata.")
    elif (regola.azione == R.SEMPRE and not puo_creare) or (regola.azione == R.MAI and regola.asset_id not in visibili):
        messages.error(request, "Non hai il permesso di togliere questa regola.")
    else:
        log_action(request, "asset_regola_fonte_tolta", "assets", {"regola": str(regola)})
        messages.success(request, f"Regola tolta: {regola}.")
        regola.delete()
        if regola.azione == R.MAI:
            P.objects.filter(asset_id=regola.asset_id, campo=regola.campo, stato=P.SCARTATA).update(stato=P.SUPERATA)
    return torna


# ── Da sistemare ─────────────────────────────────────────────────────────────

@login_required
def da_sistemare(request: HttpRequest) -> HttpResponse:
    visibili = _visibili(request)
    if request.method == "POST":
        azione = request.POST.get("azione")
        if azione == "reparto":
            da, a = request.POST.get("da", ""), request.POST.get("a", "")
            with storico_asset.traccia(qualita.ids_reparto(visibili, da), fonte=AssetFieldHistory.FONTE_BULK,
                                       utente=request.user, dettaglio="Da sistemare: reparto fuori elenco"):
                fatti = qualita.correggi_reparto(visibili, da, a)
            if fatti:
                log_action(request, "asset_reparto_corretto", "assets", {"da": da, "a": a, "asset": fatti})
                messages.success(request, f"«{da}» → «{a}»: {_plurale(fatti, 'asset corretto', 'asset corretti')}.")
            else:
                messages.warning(request, "Scegli il reparto dell'elenco con cui sostituire il valore.")
            return redirect(reverse("assets:da_sistemare") + f"?d={qualita.FUORI_ELENCO}")
        if azione == "unisci":
            return _unisci_doppione(request, visibili)
        if azione in ("correggi", "collega", "ignora", "segnala"):
            return _controllo_fonti(request, visibili, azione)
        if azione == "tipo":
            fatti = categoria_tipo.allinea_al_tipo_della_categoria(qualita.ids_tipo_da_allineare(visibili))
            log_action(request, "asset_tipo_allineato", "assets", {"asset": fatti})
            messages.success(request, f"{_plurale(fatti, 'asset allineato', 'asset allineati')} al tipo della categoria.")
            return redirect(reverse("assets:da_sistemare") + f"?d={qualita.TIPO}")
        return redirect("assets:da_sistemare")

    from .services import qualita_fonti

    gruppi = [qualita_fonti.Gruppo("Scheda dell'asset", qualita.difetti(visibili)), *qualita_fonti.gruppi(visibili)]
    difetti = [d for g in gruppi for d in g.difetti]
    scelto = next((d for d in difetti if d.codice == request.GET.get("d")), None) \
        or next((d for d in difetti if d.quanti), difetti[0])
    vedi_ignorati = bool(request.GET.get("ignorati")) and bool(scelto.ignorati)
    ids = scelto.ignorati if vedi_ignorati else scelto.ids
    righe = list(Asset.objects.filter(id__in=ids[:PER_PAGINA]).select_related("asset_category")
                 .order_by("name", "asset_tag"))
    for a in righe:
        a.nota_difetto = scelto.note.get(a.id, "")
        a.uguali = scelto.altri.get(a.id, [])
        a.correzione = scelto.correzioni.get(a.id)
    return render(request, "assets/pages/da_sistemare.html", {
        **_shell(request, "Da sistemare", "#da-sistemare"),
        "gruppi": gruppi,
        "difetti": difetti,
        "vedi_ignorati": vedi_ignorati,
        "scelto": scelto,
        "righe": righe,
        "oltre": max(0, len(ids) - PER_PAGINA),
        "fuori_elenco": qualita.valori_fuori_elenco(visibili) if scelto.codice == qualita.FUORI_ELENCO else [],
        "reparti": qualita.reparti_in_elenco(),
        "codici": {"acronimo": qualita.ACRONIMO, "fuori_elenco": qualita.FUORI_ELENCO, "tipo": qualita.TIPO,
                   "scheda": qualita.SCHEDA, "doppioni": qualita.DOPPIONI},
    })


def _controllo_fonti(request: HttpRequest, visibili, azione: str) -> HttpResponse:
    """Correzioni e «Va bene così» dei controlli su fonti, rete, assegnazioni e coerenza (``qualita_fonti``)."""
    from .services import qualita_fonti

    codice = request.POST.get("codice", "")
    torna = redirect(reverse("assets:da_sistemare") + f"?d={codice}")
    if codice not in qualita_fonti.codici():
        return torna
    grezzo = str(request.POST.get("asset") or "")
    asset_id = int(grezzo) if grezzo.isdigit() else 0
    if azione == "correggi":
        testo = qualita_fonti.correggi(visibili, codice, asset_id, utente=request.user)
    elif azione == "collega":
        testo = qualita_fonti.collega_intune(visibili, request.POST.get("chiave", ""), utente=request.user)
    elif azione == "ignora":
        testo = "Non verrà più segnalato qui." if qualita_fonti.ignora(visibili, codice, asset_id, utente=request.user) else ""
    else:
        testo = "Torna tra le segnalazioni." if qualita_fonti.segnala_di_nuovo(visibili, codice, asset_id) else ""
    if testo:
        log_action(request, f"asset_difetto_{azione}", "assets",
                   {"codice": codice, "asset": asset_id, "chiave": request.POST.get("chiave", "")})
        messages.success(request, testo)
    else:
        messages.warning(request, "Niente da fare: la segnalazione è cambiata, ricarica la pagina.")
    return torna


def _unisci_doppione(request: HttpRequest, visibili) -> HttpResponse:
    """«Unisci»: il doppione passa tutto all'asset giusto e viene eliminato (solo amministratore degli asset)."""
    from .services import unisci_asset
    from .views import _is_assets_admin

    torna = redirect(reverse("assets:da_sistemare") + f"?d={qualita.DOPPIONI}")
    if not _is_assets_admin(request):
        messages.error(request, "Unire due asset spetta all'amministratore del modulo Asset.")
        return torna
    doppione = visibili.filter(pk=request.POST.get("doppione") or 0).first()
    giusto = visibili.filter(pk=request.POST.get("giusto") or 0).first()
    if doppione is None or giusto is None:
        messages.error(request, "Asset non trovato.")
        return torna
    try:
        esito = unisci_asset.unisci(doppione, giusto, utente=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
        return torna
    log_action(request, "asset_unito", "assets", {"doppione": esito["doppione"], "giusto": giusto.asset_tag,
                                                  "spostati": esito["spostati"], "completati": esito["completati"]})
    spostati = ", ".join(f"{n} {cosa}" for cosa, n in esito["spostati"].items())
    messages.success(request, f"«{esito['doppione']['name']}» unito in «{giusto.name}» ed eliminato"
                              + (f": passati {spostati}" if spostati else "") + ".")
    return torna


# ── Riordina categorie ───────────────────────────────────────────────────────

def _parole(etichetta: str) -> set[str]:
    return {p for p in "".join(c if c.isalnum() else " " for c in etichetta.casefold()).split() if len(p) > 2}


def _righe_categorie() -> list[dict]:
    categorie = list(AssetCategory.objects.filter(is_active=True).select_related("parent")
                     .annotate(n_asset=Count("assets")).order_by("label", "id"))
    righe = []
    for c in categorie:
        fuori = categoria_tipo.asset_da_allineare(c).count()
        parole = _parole(c.label)
        # doppione probabile: tutte le parole di un'etichetta stanno nell'altra («CNC» / «Macchine CNC»)
        simili = [o for o in categorie if o.id != c.id and parole and _parole(o.label)
                  and (parole <= _parole(o.label) or _parole(o.label) <= parole)]
        righe.append({"cat": c, "fuori": fuori, "simili": simili,
                      "da_sistemare": bool(fuori or simili)})
    righe.sort(key=lambda r: (not r["da_sistemare"], r["cat"].label.casefold()))
    return righe


@login_required
def categorie_riordina(request: HttpRequest) -> HttpResponse:
    from .views import _is_assets_admin

    if not _is_assets_admin(request):
        messages.error(request, "Riordinare le categorie spetta all'amministratore del modulo Asset.")
        return redirect("assets:da_sistemare")
    if request.method == "POST":
        azione = request.POST.get("azione")
        cat = AssetCategory.objects.filter(pk=request.POST.get("categoria") or 0, is_active=True).first()
        if cat is None:
            messages.error(request, "Categoria non trovata.")
        elif azione == "famiglia":
            famiglia = request.POST.get("famiglia", "")
            if famiglia not in dict(Asset.TYPE_CHOICES):
                messages.error(request, "Famiglia tecnica non valida.")
            else:
                prima = cat.base_asset_type
                cat.base_asset_type = famiglia
                cat.save(update_fields=["base_asset_type", "updated_at"])
                fatti = categoria_tipo.allinea_asset(cat, prima)
                log_action(request, "asset_categoria_famiglia_cambiata", "assets",
                           {"categoria": cat.id, "da": prima, "a": famiglia, "asset": fatti})
                messages.success(request, f"«{cat.label}»: famiglia «{cat.get_base_asset_type_display()}», "
                                          f"{_plurale(fatti, 'asset allineato', 'asset allineati')}.")
        elif azione == "allinea":
            fatti = categoria_tipo.asset_da_allineare(cat).update(asset_type=cat.base_asset_type,
                                                                 updated_at=timezone.now())
            log_action(request, "asset_tipo_allineato", "assets", {"categoria": cat.id, "asset": fatti})
            messages.success(request, f"«{cat.label}»: {_plurale(fatti, 'asset allineato', 'asset allineati')}.")
        elif azione == "unisci":
            dest = AssetCategory.objects.filter(pk=request.POST.get("destinazione") or 0, is_active=True).first()
            try:
                if dest is None:
                    raise ValueError("Scegli la categoria in cui unire.")
                ids = list(Asset.objects.filter(asset_category=cat).values_list("id", flat=True))
                with storico_asset.traccia(ids, fonte=AssetFieldHistory.FONTE_BULK, utente=request.user,
                                           dettaglio=f"Categoria «{cat.label}» unita in «{dest.label}»"):
                    fatti = categoria_tipo.unisci(cat, dest)
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                log_action(request, "asset_categoria_unita", "assets",
                           {"da": cat.id, "a": dest.id, "asset": fatti})
                messages.success(request, f"«{cat.label}» unita in «{dest.label}»: "
                                          f"{_plurale(fatti, 'asset spostato', 'asset spostati')}. "
                                          "La categoria vuota è stata disattivata.")
        return redirect("assets:categorie_riordina")

    righe = _righe_categorie()
    return render(request, "assets/pages/categorie_riordina.html", {
        **_shell(request, "Riordina categorie", "#riordina-categorie"),
        "righe": righe,
        "n_da_sistemare": sum(1 for r in righe if r["da_sistemare"]),
        "famiglie": Asset.TYPE_CHOICES,
        "categorie": [r["cat"] for r in sorted(righe, key=lambda r: r["cat"].label.casefold())],
    })


# ── Uniforma nomi ────────────────────────────────────────────────────────────

@login_required
def nomi_uniforma(request: HttpRequest) -> HttpResponse:
    visibili = _visibili(request)
    if request.method == "POST":
        scelte = {int(pk): request.POST.get(f"nome_{pk}", "")
                  for pk in request.POST.getlist("sel")[:PER_PAGINA] if pk.isdigit()}
        with storico_asset.traccia(list(scelte), fonte=AssetFieldHistory.FONTE_BULK, utente=request.user,
                                   dettaglio="Uniforma nomi"):
            salvati = nomi.applica(visibili, scelte)
        if salvati:
            log_action(request, "asset_nomi_uniformati", "assets", {"asset": len(salvati), "asset_ids": salvati[:200]})
            messages.success(request, f"{_plurale(len(salvati), 'nome salvato', 'nomi salvati')}.")
        else:
            messages.warning(request, "Nessun nome salvato: spunta almeno una riga.")
        return redirect("assets:nomi_uniforma")
    righe = nomi.righe(visibili)
    return render(request, "assets/pages/nomi_uniforma.html", {
        **_shell(request, "Uniforma nomi", "#uniforma-nomi"),
        "righe": righe[:PER_PAGINA],
        "totale": len(righe),
        "oltre": max(0, len(righe) - PER_PAGINA),
    })


# ── Aggiorna da Excel ────────────────────────────────────────────────────────

@login_required
def excel_aggiorna(request: HttpRequest) -> HttpResponse:
    visibili = _visibili(request)
    if request.GET.get("scarica") == "1":
        risposta = HttpResponse(
            excel_anagrafica.esporta(visibili),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        risposta["Content-Disposition"] = f'attachment; filename="anagrafica_asset_{timezone.localdate():%Y%m%d}.xlsx"'
        log_action(request, "asset_excel_scaricato", "assets", {})
        return risposta

    anteprima = None
    if request.method == "POST" and request.POST.get("azione") == "salva":
        in_attesa = request.session.pop(SESSIONE_EXCEL, None) or {}
        valori = {int(k): v for k, v in in_attesa.items()}
        with storico_asset.traccia(list(valori), fonte=AssetFieldHistory.FONTE_IMPORT, utente=request.user,
                                   dettaglio="Aggiorna da Excel"):
            fatti = excel_anagrafica.applica(visibili, valori)
        if fatti:
            log_action(request, "asset_excel_aggiornato", "assets", {"asset": len(fatti), "asset_ids": fatti[:200]})
            messages.success(request, f"{_plurale(len(fatti), 'asset aggiornato', 'asset aggiornati')} da Excel.")
        else:
            messages.warning(request, "Niente da salvare: ricarica il file.")
        return redirect("assets:excel_aggiorna")
    if request.method == "POST":
        request.session.pop(SESSIONE_EXCEL, None)
        file = request.FILES.get("file")
        if file is None:
            messages.error(request, "Scegli il file .xlsx da caricare.")
            return redirect("assets:excel_aggiorna")
        try:
            lette = excel_anagrafica.leggi(file)
        except excel_anagrafica.FileNonValido as exc:
            messages.error(request, str(exc))
            return redirect("assets:excel_aggiorna")
        righe = excel_anagrafica.confronta(visibili, lette)
        buone = [r for r in righe if not r.errore]
        request.session[SESSIONE_EXCEL] = {str(r.asset_id): r.valori for r in buone}
        anteprima = {
            "righe": righe[:PER_PAGINA],
            "oltre": max(0, len(righe) - PER_PAGINA),
            "n_buone": len(buone),
            "n_errori": len(righe) - len(buone),
            "n_invariate": len(lette) - len(righe),
            "nome_file": file.name,
        }
    return render(request, "assets/pages/excel_aggiorna.html", {
        **_shell(request, "Aggiorna da Excel", "#aggiorna-da-excel"),
        "anteprima": anteprima,
        "colonne": excel_anagrafica.COLONNE,
    })


# ── Acronimo già usato ───────────────────────────────────────────────────────

@login_required
def acronimo_controlla(request: HttpRequest) -> JsonResponse:
    """Altri asset attivi con la stessa sigla: è un avviso, non un blocco."""
    sigla = " ".join((request.GET.get("q") or "").split())
    escludi = request.GET.get("id") or ""
    if not sigla:
        return JsonResponse({"usato_da": []})
    qs = Asset.objects.filter(acronimo__iexact=sigla).exclude(status=Asset.STATUS_RETIRED)
    if escludi.isdigit():
        qs = qs.exclude(pk=int(escludi))
    return JsonResponse({"usato_da": [f"{a.name} (#{a.asset_tag})" for a in qs.order_by("name")[:5]]})
