"""Sessioni in aula, gestione: presenze in un tocco, QR d'aula, test, chiusura, Da chiudere, efficacia.

La logica sta in ``services.formazione_aula``; qui solo permessi, form e messaggi.
"""
from __future__ import annotations

import io
import logging
from datetime import time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models_formazione import TrainingEfficacia, TrainingEnrollment, TrainingLesson, TrainingSession
from .services import formazione_aula as aula
from .views import _helpers

logger = logging.getLogger(__name__)


def _puo(request) -> bool:
    return _helpers._can_edit_formazione(request)


def _blocco(request, sessione) -> str:
    from .services.formazione_integrita import motivo_blocco_edizione
    return motivo_blocco_edizione(sessione)


def _ora(valore):
    try:
        h, m = str(valore or "").strip().split(":")[:2]
        return time(int(h), int(m))
    except (ValueError, TypeError):
        return None


def _url_presenze(sessione_id, lezione_id):
    return reverse("anagrafica:formazione_lezione_presenze", args=[sessione_id, lezione_id])


# ── Presenze in un tocco ───────────────────────────────────────────────────

def vuole_json(request) -> bool:
    return "application/json" in (request.headers.get("Accept") or "").lower()


def presenze_rifiuto(request, sessione) -> JsonResponse | None:
    """Risposta JSON se le presenze dell'edizione non si possono modificare, None se si può."""
    if not _puo(request):
        return JsonResponse({"errore": "Non hai i permessi per gestire le presenze."}, status=403)
    if motivo := _blocco(request, sessione):
        return JsonResponse({"errore": motivo}, status=409)
    return None


def presenze_audit(request, lezione, esito) -> None:
    """Una voce per ogni presenza esistente ritoccata, più una per le registrazioni tolte da «Annulla»."""
    from .views.formazione import _audit_formazione
    base = {"sessione_id": lezione.sessione_id, "lezione_id": lezione.pk}
    for voce in esito.ritocchi:
        _audit_formazione(request, "presenza_modificata", {**base, **voce})
    if esito.tolte:
        _audit_formazione(request, "presenze_annullate", {**base, "persone": esito.tolte})


def presenze_json(lezione, esito, *, tutte: bool = False) -> JsonResponse:
    """Esito di un salvataggio con le righe aggiornate: la pagina non si ricarica."""
    from .services.formazione_presenze import righe_presenze
    from .services.training_turni import iscritti_attesi_lezione
    toccati = set(esito.fatti) | set(esito.saltati)
    righe = [e for e in iscritti_attesi_lezione(lezione.sessione, lezione)
             if tutte or e.legacy_anagrafica_id in toccati]
    return JsonResponse({"fatti": esito.fatti, "saltati": esito.saltati, "annulla": esito.annulla,
                         "righe": righe_presenze(lezione, righe)})


@login_required
@require_POST
def presenze_tutti(request, sessione_id: int, lezione_id: int):
    from .services.formazione_presenze import segna_tutti
    lezione = get_object_or_404(TrainingLesson.objects.select_related("sessione"), pk=lezione_id, sessione_id=sessione_id)
    json = vuole_json(request)
    if json and (no := presenze_rifiuto(request, lezione.sessione)) is not None:
        return no
    if not _puo(request) or _blocco(request, lezione.sessione):
        messages.error(request, "Non puoi modificare le presenze di questa edizione.")
        return redirect(_url_presenze(sessione_id, lezione_id))
    try:
        esito = segna_tutti(lezione, request.user)
        if json:
            return presenze_json(lezione, esito, tutte=True)
        n = len(esito.fatti)
        messages.success(request, f"{n} presenti registrati: ora tocca solo chi manca o è arrivato in ritardo." if n
                         else "Tutti gli attesi avevano già una presenza registrata.")
    except aula.AulaError as exc:
        if json:
            return JsonResponse({"errore": str(exc)}, status=400)
        messages.error(request, str(exc))
    return redirect(_url_presenze(sessione_id, lezione_id) + "#lezione-registro")


def _presenza_rapida_json(request, lezione) -> JsonResponse:
    """``persone`` (una o più) + ``stato`` ed eventuali orari, oppure ``annulla`` col gettone
    dell'ultima azione. Se il blocco tocca presenze firmate risponde 409 con ``firmate``: si
    riprova con ``firmate`` = quel numero."""
    from .services import formazione_presenze as fp
    if (no := presenze_rifiuto(request, lezione.sessione)) is not None:
        return no
    dati = request.POST
    try:
        if dati.get("annulla"):
            esito = fp.annulla(lezione, dati["annulla"], request.user)
        else:
            ids = [int(v) for v in dati.getlist("persone") if v.isascii() and v.isdigit() and 0 < int(v) < 2**31]
            if not ids:
                return JsonResponse({"errore": "Nessuna persona selezionata."}, status=400)
            conferma = dati.get("firmate") or ""
            esito = fp.segna_persone(lezione, ids, dati.get("stato") or "", request.user,
                                     _ora(dati.get("ingresso")), _ora(dati.get("uscita")),
                                     int(conferma) if conferma.isascii() and conferma.isdigit() else None)
    except fp.FirmateDaConfermare as exc:
        return JsonResponse({"errore": str(exc), "firmate": exc.n}, status=409)
    except aula.AulaError as exc:
        return JsonResponse({"errore": str(exc)}, status=400)
    presenze_audit(request, lezione, esito)
    return presenze_json(lezione, esito)


@login_required
@require_POST
def presenza_rapida(request, sessione_id: int, lezione_id: int):
    from .services.formazione_presenze import segna_persone
    lezione = get_object_or_404(TrainingLesson.objects.select_related("sessione"), pk=lezione_id, sessione_id=sessione_id)
    if vuole_json(request):
        return _presenza_rapida_json(request, lezione)
    if not _puo(request) or _blocco(request, lezione.sessione):
        messages.error(request, "Non puoi modificare le presenze di questa edizione.")
        return redirect(_url_presenze(sessione_id, lezione_id))
    enr = get_object_or_404(TrainingEnrollment, sessione_id=sessione_id,
                            legacy_anagrafica_id=request.POST.get("legacy_anagrafica_id") or 0)
    try:
        esito = segna_persone(lezione, [enr.legacy_anagrafica_id], request.POST.get("stato") or "", request.user,
                              _ora(request.POST.get("ingresso")), _ora(request.POST.get("uscita")))
        presenze_audit(request, lezione, esito)
        for motivo in esito.saltati.values():
            messages.error(request, f"Presenza non registrata: la persona {motivo}.")
    except aula.AulaError as exc:
        messages.error(request, str(exc))
    return redirect(_url_presenze(sessione_id, lezione_id) + "#lezione-registro")


@login_required
def presenze_griglia(request, sessione_id: int):
    """Presenze di tutte le giornate in una griglia sola. POST = salvataggio JSON di una cella, di una
    riga, di una colonna o di tutto (``lezione`` / ``persona`` facoltativi), oppure ``annulla``."""
    from decimal import Decimal, InvalidOperation

    from .services import formazione_presenze as fp
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    if request.method != "POST":
        if not _helpers._can_view_formazione(request):
            messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
            return redirect("anagrafica:index")
        motivo = _blocco(request, sessione)
        return render(request, "anagrafica/pages/formazione_presenze_griglia.html", {
            "sessione": sessione, "motivo_blocco": motivo, "modifica": _puo(request) and not motivo,
            "dati": fp.griglia(sessione)})
    if (no := presenze_rifiuto(request, sessione)) is not None:
        return no
    dati = request.POST
    intero = lambda v: int(v) if v and v.isascii() and v.isdigit() and len(v) < 10 else None  # noqa: E731
    try:
        if gettoni := dati.getlist("annulla"):
            esiti = fp.annulla_griglia(sessione, gettoni, request.user)
        else:
            ore = None
            if dati.get("stato") == "PARZIALE":
                try:
                    ore = Decimal((dati.get("ore") or "").replace(",", ".")).quantize(Decimal("0.01"))
                except InvalidOperation:
                    return JsonResponse({"errore": "Scrivi quante ore ha fatto."}, status=400)
            esiti = fp.segna_griglia(sessione, dati.get("stato") or "", request.user, ore=ore,
                                     lezione_id=intero(dati.get("lezione")), persona_id=intero(dati.get("persona")))
    except (aula.AulaError, InvalidOperation) as exc:
        return JsonResponse({"errore": str(exc) or "Ore non valide."}, status=400)
    except fp.FirmateDaConfermare as exc:  # firmata in questo istante dal telefono
        return JsonResponse({"errore": f"{exc} Ricarica la pagina."}, status=409)
    for lezione, esito in esiti:
        presenze_audit(request, lezione, esito)
    return JsonResponse({"dati": fp.griglia(sessione), "n": sum(len(e.fatti) for _, e in esiti),
                         "saltati": sum(len(e.saltati) for _, e in esiti),
                         "annulla": [f"{lz.pk}:{e.annulla}" for lz, e in esiti if e.annulla]})


# ── QR d'aula e test ───────────────────────────────────────────────────────

def _url_qr(request, sessione) -> str:
    from django.conf import settings
    path = reverse("corso_aperto:aula", args=[aula.token(sessione)])
    base = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    if base:
        return base + path
    return request.build_absolute_uri(path)


@login_required
def qr(request, sessione_id: int):
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    if not _puo(request):
        messages.error(request, "Non hai i permessi per gestire l'edizione.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    lezione = aula.lezione_di_oggi(sessione)
    presenze = []
    if lezione is not None:
        nomi = _helpers._build_nomi_map()
        for p in lezione.presenze.filter(firma_ingresso=True).order_by("ora_ingresso"):
            presenze.append({"nome": nomi.get(p.legacy_anagrafica_id, f"#{p.legacy_anagrafica_id}"),
                             "ingresso": p.ora_ingresso, "uscita": p.ora_uscita})
    from .services.sessione_online import config, domande_valide
    cfg = config(sessione)
    ctx = {
        "sessione": sessione, "lezione": lezione, "aperta": aula.lezione_aperta(sessione) is not None,
        "url": _url_qr(request, sessione), "presenze": presenze,
        "n_iscritti": sessione.iscrizioni.exclude(stato="RITIRATO").count(),
        "test_aperto": bool(cfg and cfg.test_in_aula), "n_domande": len(domande_valide(sessione)) if cfg else 0,
        "bloccata": bool(_blocco(request, sessione)),
    }
    if request.headers.get("HX-Request"):
        return render(request, "anagrafica/components/_aula_qr_presenze.html", ctx)
    return render(request, "anagrafica/pages/formazione_aula_qr.html", ctx)


@login_required
def qr_png(request, sessione_id: int):
    import qrcode

    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    if not _puo(request):
        return HttpResponse(status=403)
    code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=14, border=2)
    code.add_data(_url_qr(request, sessione))
    code.make(fit=True)
    buf = io.BytesIO()
    code.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    resp = HttpResponse(buf.getvalue(), content_type="image/png")
    resp["Cache-Control"] = "private, no-store"
    return resp


@login_required
@require_POST
def test_aula(request, sessione_id: int):
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    if not _puo(request) or _blocco(request, sessione):
        messages.error(request, "Non puoi aprire il test di questa edizione.")
    else:
        try:
            aperto = request.POST.get("aperto") == "1"
            aula.apri_chiudi_test(sessione, aperto)
            messages.success(request, "Test aperto: si fa dal telefono con lo stesso QR." if aperto else "Test chiuso.")
        except aula.AulaError as exc:
            messages.error(request, str(exc))
    nxt = request.POST.get("next") or ""
    if nxt.startswith("/anagrafica/") and "//" not in nxt:
        return redirect(nxt)
    return redirect("anagrafica:formazione_aula_qr", sessione_id=sessione_id)


# ── Chiudi l'edizione ──────────────────────────────────────────────────────

@login_required
def chiudi(request, sessione_id: int):
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    if not _puo(request):
        messages.error(request, "Non hai i permessi per chiudere l'edizione.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    if request.method == "POST":
        if sessione.is_approvata:
            messages.error(request, "L'edizione è già approvata: per cambiarla va riaperta.")
            return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
        esiti = {int(k[6:]): v for k, v in request.POST.items() if k.startswith("esito_") and k[6:].isdigit()}
        carta = {int(k[6:]): v for k, v in request.POST.items() if k.startswith("carta_") and k[6:].isdigit()}
        date = {int(k[5:]): v for k, v in request.POST.items() if k.startswith("data_") and k[5:].isdigit() and v}
        try:
            out = aula.chiudi(sessione, request.user, esiti, carta, date)
        except aula.AulaError as exc:
            messages.error(request, str(exc))
            return redirect("anagrafica:formazione_aula_chiudi", sessione_id=sessione_id)
        for b in out.bloccati[:8]:
            messages.warning(request, f"Non completato: {b}")
        if out.chiusa:
            messages.success(request, f"Edizione chiusa: {out.completati} completament{'o' if out.completati == 1 else 'i'} "
                                      "registrati sulle schede. L'approvazione MOD.040 è tra le attività di MSM/MSO.")
            return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
        messages.info(request, f"Salvato. Restano {out.aperti} person{'a' if out.aperti == 1 else 'e'} senza esito: "
                               + ("le registri man mano che finiscono, l'edizione resta aperta." if sessione.is_continua
                                  else "l'edizione si chiude quando tutti ne hanno uno."))
        return redirect("anagrafica:formazione_aula_chiudi", sessione_id=sessione_id)
    righe = aula.proposta(sessione)
    soglia_pres, esame, soglia_test = aula._soglie(sessione)
    from .services.formazione_efficacia import aggiungi_mesi, mesi_efficacia_richiesti

    class _R:  # record fittizio per sapere se ci sarà l'efficacia
        sessione_id = sessione.pk
    _R.sessione = sessione
    mesi_eff = mesi_efficacia_richiesti(sessione.corso, _R)
    return render(request, "anagrafica/pages/formazione_aula_chiudi.html", {
        "sessione": sessione, "righe": righe, "ESITI": aula.ESITI_SCELTA,
        "soglia_pres": soglia_pres, "esame": esame, "soglia_test": soglia_test,
        "n_completati": sum(1 for r in righe if r.proposto == "COMPLETATO" and not r.finale),
        "n_da_decidere": sum(1 for r in righe if not r.proposto),
        "mesi_eff": mesi_eff,
        "data_eff": aggiungi_mesi(min(sessione.data_fine, _oggi()), mesi_eff) if mesi_eff and sessione.data_fine else None,
        "approvata": sessione.is_approvata,
        "continua": sessione.is_continua,
        "esterno": sessione.modalita == "ESTERNO" and not sessione.lezioni.exists(),
        "oggi": _oggi(),
        "giornate_vuote": [] if sessione.is_approvata else _giornate_vuote_con_nomi(sessione, righe),
    })


def _giornate_vuote_con_nomi(sessione, righe):
    giornate = aula.giornate_senza_presenze(sessione)
    nomi = {r.enrollment.legacy_anagrafica_id: r.nome for r in righe}
    for g in giornate:
        for e in g.attesi:
            e.nome = nomi.get(e.legacy_anagrafica_id, f"#{e.legacy_anagrafica_id}")
    return giornate


def _coppie(valori) -> set[tuple[int, int]]:
    out = set()
    for v in valori:
        a, _, b = (v or "").partition("-")
        if a.isdigit() and b.isdigit():
            out.add((int(a), int(b)))
    return out


@login_required
@require_POST
def presenze_eccezione(request, sessione_id: int):
    """Giornate senza presenze confermate in un colpo: tutti presenti tranne i tolti."""
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    if not _puo(request) or _blocco(request, sessione):
        messages.error(request, "Non puoi modificare le presenze di questa edizione.")
        return redirect("anagrafica:formazione_aula_chiudi", sessione_id=sessione_id)
    from .services.formazione_integrita import EdizioneChiusa
    try:
        n_pres, n_ass = aula.presenze_per_eccezione(sessione, request.user, _coppie(request.POST.getlist("visto")),
                                                    _coppie(request.POST.getlist("presente")))
    except (aula.AulaError, EdizioneChiusa) as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:formazione_aula_chiudi", sessione_id=sessione_id)
    if n_pres or n_ass:
        from .views.formazione import _audit_formazione
        _audit_formazione(request, "presenze_per_eccezione",
                          {"sessione_id": sessione_id, "presenti": n_pres, "assenti": n_ass})
        messages.success(request, f"Presenze registrate: {n_pres} present{'e' if n_pres == 1 else 'i'}, "
                                  f"{n_ass} assent{'e' if n_ass == 1 else 'i'}. Gli esiti qui sotto ne tengono conto.")
    else:
        messages.info(request, "Niente da registrare: le giornate hanno già le loro presenze.")
    return redirect("anagrafica:formazione_aula_chiudi", sessione_id=sessione_id)


def _oggi():
    from django.utils import timezone
    return timezone.localdate()


# ── Da chiudere: azioni in blocco dall'elenco Sessioni ─────────────────────

@login_required
@require_POST
def da_chiudere_azione(request):
    torna = reverse("anagrafica:formazione_sessioni_list") + "?da_chiudere=1"
    if not _puo(request):
        messages.error(request, "Non hai i permessi per chiudere le edizioni.")
        return redirect(torna)
    ids = [int(x) for x in request.POST.getlist("sel") if str(x).isdigit()]
    azione = request.POST.get("azione")
    sessioni = list(aula.da_chiudere().filter(pk__in=ids))
    if not sessioni:
        messages.info(request, "Seleziona almeno un'edizione.")
        return redirect(torna)
    chiuse, parziali, annullate, ritirati, errori = 0, 0, 0, 0, []
    for s in sessioni:
        try:
            if azione == "annulla":
                ritirati += aula.annulla(s)
                annullate += 1
            else:
                out = aula.chiudi_con_proposta(s, request.user)
                chiuse += out.chiusa
                parziali += not out.chiusa
        except aula.AulaError as exc:
            errori.append(str(exc))
        except Exception:
            logger.exception("Chiusura in blocco: sessione %s", s.pk)
            errori.append(f"{s.codice_sessione}: errore imprevisto, aprila e chiudila a mano.")
    if azione == "annulla":
        messages.success(request, f"{annullate} edizioni annullate." + (
            f" {ritirati} iscrizioni ancora aperte sono passate a «Ritirato»." if ritirati else ""))
    else:
        messages.success(request, f"{chiuse} edizioni chiuse." + (
            f" {parziali} restano aperte perché qualcuno non ha un esito proponibile: aprile e decidi." if parziali else ""))
    for e in errori[:8]:
        messages.warning(request, e)
    return redirect(torna)


# ── Efficacia (MT CN 06 §9.5) ──────────────────────────────────────────────

@login_required
def efficacia(request):
    from .services.formazione_aula import METODI_EFFICACIA, efficacie_da_valutare
    tutte = _helpers._can_view_formazione(request) and request.GET.get("mie") != "1"
    mio = _helpers_legacy_id(request)
    if request.method == "POST":
        v = get_object_or_404(TrainingEfficacia, pk=request.POST.get("id") or 0, valutata_il__isnull=True)
        visibili = {x.pk for x in efficacie_da_valutare(mio, tutte=_helpers._can_edit_formazione(request))}
        if v.pk not in visibili:
            messages.error(request, "Questa valutazione non è tra le tue.")
        else:
            try:
                aula.salva_efficacia(v, request.POST.get("esito") or "", request.user,
                                     request.POST.get("metodo") or "", request.POST.get("azione") or "",
                                     request.POST.get("note") or "")
                messages.success(request, "Valutazione salvata.")
            except aula.AulaError as exc:
                messages.error(request, str(exc))
        return redirect(request.get_full_path())
    elenco = efficacie_da_valutare(mio, tutte=tutte)
    nomi = _helpers._build_nomi_map()
    # Chi salva: chi gestisce la formazione, o il capo per le sue persone. Chi vede soltanto
    # (permesso di sola lettura) non trova il modulo: il server lo rifiuterebbe comunque.
    puo_tutte_salvare = _helpers._can_edit_formazione(request)
    mie = set() if puo_tutte_salvare else {x.pk for x in efficacie_da_valutare(mio)}
    reparti = _reparti_di({v.legacy_anagrafica_id for v in elenco})
    for v in elenco:
        v.nome = nomi.get(v.legacy_anagrafica_id, f"#{v.legacy_anagrafica_id}")
        v.dovuta = v.attesa_dal <= _oggi()
        v.puo_salvare = puo_tutte_salvare or v.pk in mie
        v.reparto = reparti.get(v.legacy_anagrafica_id, "")
    elenco_reparti = sorted({v.reparto for v in elenco if v.reparto}, key=str.casefold)
    filtro_reparto = (request.GET.get("reparto") or "").strip()
    if filtro_reparto:
        elenco = [v for v in elenco if v.reparto.casefold() == filtro_reparto.casefold()]
    fatte = []
    if tutte:
        fatte = list(TrainingEfficacia.objects.filter(valutata_il__isnull=False).select_related("record", "record__corso")
                     .order_by("-valutata_il", "-id")[:30])
        for v in fatte:
            v.nome = nomi.get(v.legacy_anagrafica_id, f"#{v.legacy_anagrafica_id}")
    # MT CN 06 §9.5: l'esito conferma o aggiorna il livello nel MOD.187 → link alla cella.
    from .services.skillmatrix_requisiti import link_skill_matrix
    _tutte_le_righe = list(elenco) + list(fatte)
    _link = link_skill_matrix({(v.legacy_anagrafica_id, v.record.corso_id) for v in _tutte_le_righe if v.record.corso_id})
    for v in _tutte_le_righe:
        v.link_skm = _link.get((v.legacy_anagrafica_id, v.record.corso_id), "")
    return render(request, "anagrafica/pages/formazione_efficacia.html", {
        "elenco": elenco, "fatte": fatte, "tutte": tutte, "METODI": METODI_EFFICACIA,
        "ESITI": TrainingEfficacia.ESITO_CHOICES, "puo_tutte": _helpers._can_view_formazione(request),
        "elenco_reparti": elenco_reparti, "filtro_reparto": filtro_reparto,
    })


def _reparti_di(legacy_ids: set) -> dict[int, str]:
    """{legacy_anagrafica_id: reparto} per il filtro della pagina Efficacia."""
    if not legacy_ids:
        return {}
    try:
        from core.legacy_models import AnagraficaDipendente
        return {int(r["id"]): str(r["reparto"] or "").strip()
                for r in AnagraficaDipendente.objects.filter(id__in=list(legacy_ids)).values("id", "reparto")}
    except Exception:
        logger.exception("Reparti per la pagina Efficacia non letti")
        return {}


def _helpers_legacy_id(request) -> int | None:
    """legacy_anagrafica_id dell'utente collegato (None se non collegato)."""
    try:
        from .views_elearning import _ctx_utente
        legacy_id, _ = _ctx_utente(request)
        return legacy_id
    except Exception:
        return None
