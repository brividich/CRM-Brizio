"""Percorso guidato di preparazione di una sessione formativa (27-28/11/2026).

Dopo «Crea sessione» l'utente non torna alla pagina della sessione a cercare i
pezzi: resta qui e passa Dati → Giornate → Iscritti → Gruppi → Pronta. Ogni passo
usa le azioni che esistono già (generatore giornate, aggiunta lezione, candidati
del corso, iscrizione in blocco) e ci ritorna con ``next``; le azioni proprie del
percorso (sala, prenotazione Outlook, programma per giornata, copia dall'ultima
edizione, gruppi) passano da ``formazione_sessione_prepara_azione``. Nessuno
stato proprio: un passo è fatto quando i dati ci sono, quindi si esce e si
riprende quando si vuole. Le sessioni «Online: slide + test» hanno già il loro
percorso (``sessione_online_prepara``) e vengono mandate lì.
"""
from __future__ import annotations

import math
from datetime import datetime, time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import TrainingLezioniGeneraForm
from .models_formazione import TrainingLessonAttendance, TrainingSession
from .services import formazione_preparazione as prep
from .views import _helpers

ETICHETTE = {
    "dati": "Dati",
    "giornate": "Giornate",
    "iscritti": "Iscritti",
    "gruppi": "Gruppi",
    "pronta": "Pronta",
}
# Passi che non bloccano «pronta»: si fanno solo se servono.
FACOLTATIVI = ("gruppi",)
# Modalità che hanno lezioni, presenze e foglio firme in azienda.
MODALITA_AULA = ("IN_SEDE", "MISTO")
MAX_GRUPPI = 8


def passi_per(sessione) -> list[str]:
    """Passi del percorso per la modalità della sessione. Presso ente esterno il
    calendario lo tiene l'ente: si iscrivono le persone e si carica l'attestato."""
    if sessione.modalita == "ESTERNO":
        return ["dati", "iscritti", "pronta"]
    return ["dati", "giornate", "iscritti", "gruppi", "pronta"]


def stato_preparazione(sessione, *, n_lezioni: int | None = None, n_iscritti: int | None = None) -> dict:
    """Passi fatti e primo passo mancante: è la stessa regola per il percorso e per
    il richiamo «Riprendi la preparazione» sulla pagina della sessione."""
    if n_lezioni is None:
        n_lezioni = sessione.lezioni.count()
    if n_iscritti is None:
        n_iscritti = sessione.iscrizioni.exclude(stato="RITIRATO").count()
    passi = passi_per(sessione)
    fatti = {"dati": True, "giornate": n_lezioni > 0, "iscritti": n_iscritti > 0}
    if "gruppi" in passi:
        from .services.formazione_gruppi import divisa
        fatti["gruppi"] = divisa(sessione)
    mancanti = [p for p in passi if p != "pronta" and p not in FACOLTATIVI and not fatti.get(p)]
    return {
        "passi": passi,
        "fatti": fatti,
        "mancanti": mancanti,
        "primo_mancante": mancanti[0] if mancanti else "pronta",
        "completa": not mancanti,
    }


def _blocco(request, sessione):
    """Redirect se la sessione non si può preparare, altrimenti None."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per preparare edizioni formative.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione.pk)
    if sessione.modalita == "ONLINE":
        return redirect("anagrafica:sessione_online_prepara", sessione_id=sessione.pk)
    from .services.formazione_integrita import motivo_blocco_edizione
    motivo = motivo_blocco_edizione(sessione)
    if motivo or sessione.stato == "ANNULLATA":
        messages.info(request, motivo or "L'edizione è annullata: non c'è niente da preparare.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione.pk)
    return None


def _persone_info(ids) -> dict[int, dict]:
    from core.legacy_models import AnagraficaDipendente
    return {
        r["id"]: {"reparto": (r["reparto"] or "").strip(), "mansione": (r["mansione"] or "").strip()}
        for r in AnagraficaDipendente.objects.filter(id__in=list(ids)).values("id", "reparto", "mansione")
    }


@login_required
def formazione_sessione_prepara(request, sessione_id: int):
    sessione = get_object_or_404(
        TrainingSession.objects.select_related("corso", "docente", "docente_ente", "sala"), pk=sessione_id,
    )
    if (blocco := _blocco(request, sessione)) is not None:
        return blocco

    lezioni = list(sessione.lezioni.select_related("docente").order_by("data", "ora_inizio"))
    iscrizioni = list(sessione.iscrizioni.exclude(stato="RITIRATO").order_by("pk"))
    stato = stato_preparazione(sessione, n_lezioni=len(lezioni), n_iscritti=len(iscrizioni))
    passi = stato["passi"]
    passo = request.GET.get("passo")
    if passo not in passi:
        passo = stato["primo_mancante"]
    idx = passi.index(passo)

    from .models_formazione import ore_per_partecipante
    from .services import formazione_gruppi as fg
    ore_pianificate = ore_per_partecipante(lezioni)
    ore_teoriche = float(sessione.corso.durata_ore_teorica or 0)
    nomi = _helpers._build_nomi_map()
    for isc in iscrizioni:
        isc.nome = nomi.get(isc.legacy_anagrafica_id, f"#{isc.legacy_anagrafica_id}")
    iscrizioni.sort(key=lambda i: i.nome.lower())
    posti = sessione.sala.capienza if sessione.sala_id and sessione.sala.capienza else 0
    gruppi = fg.gruppi(sessione) if "gruppi" in passi else []

    ctx = {
        "sessione": sessione,
        "passo": passo,
        "passi": [
            {"codice": p, "etichetta": ETICHETTE[p], "n": i + 1, "facoltativo": p in FACOLTATIVI,
             "fatto": stato["fatti"].get(p, False), "attivo": p == passo}
            for i, p in enumerate(passi)
        ],
        "n_passo": idx + 1,
        "n_passi": len(passi),
        "passo_prec": passi[idx - 1] if idx > 0 else "",
        "passo_succ": passi[idx + 1] if idx + 1 < len(passi) else "",
        "stato": stato,
        "mancanti_etichette": [ETICHETTE[p] for p in stato["mancanti"]],
        "lezioni": lezioni,
        "iscrizioni": iscrizioni,
        "ore_pianificate": ore_pianificate,
        "ore_teoriche": ore_teoriche,
        "ore_scostamento": round(ore_pianificate - ore_teoriche, 2) if ore_teoriche else 0.0,
        "in_aula": sessione.modalita in MODALITA_AULA,
        "qui": f"{request.path}?passo={passo}",
        "azione_url": reverse("anagrafica:formazione_sessione_prepara", args=[sessione.pk]),  # + "<azione>/"
        "posti": posti,
        "oltre_posti": bool(posti and len(iscrizioni) > posti),
        "gruppi_suggeriti": max(2, math.ceil(len(iscrizioni) / posti)) if posti and len(iscrizioni) > posti else 2,
        "n_gruppi_edizione": len(gruppi),
        "gruppi_edizione": gruppi,
        "prenotazione": prep.stato_prenotazione(sessione, lezioni),
    }

    if passo == "giornate":
        ultima = lezioni[-1] if lezioni else None
        ctx["genera_form"] = TrainingLezioniGeneraForm(initial={
            "ora_inizio": ultima.ora_inizio if ultima else "08:00",
            "ora_fine": ultima.ora_fine if ultima else "17:00",
            "pausa_minuti": ultima.pausa_minuti if ultima else 60,
        })
        avvisi = prep.conflitti_lezioni(sessione, lezioni)
        for lz in lezioni:
            lz.avvisi = avvisi.get(lz.pk, [])
        ctx["n_avvisi_giornate"] = sum(1 for lz in lezioni if lz.avvisi)
        from tasks.services.sale import sale_attive
        ctx["sale"] = list(sale_attive())
        if not lezioni:
            precedente = prep.ultima_edizione(sessione)
            if precedente is not None:
                lz_prec = list(precedente.lezioni.order_by("data", "ora_inizio"))
                ctx["precedente"] = {
                    "sessione": precedente, "n": len(lz_prec),
                    "ore": round(sum(lz.durata_ore for lz in lz_prec), 2),
                    "orario": f"{lz_prec[0].ora_inizio:%H:%M}–{lz_prec[0].ora_fine:%H:%M}",
                }
        programma = list(sessione.programma.all())
        if programma and lezioni:
            scelti = {lz.pk: set(lz.argomenti_svolti.values_list("pk", flat=True)) for lz in lezioni}
            coperti = set().union(*scelti.values()) if scelti else set()
            ctx["programma"] = [
                {"voce": v, "celle": [{"lz": lz, "on": v.pk in scelti[lz.pk]} for lz in lezioni],
                 "coperto": v.pk in coperti}
                for v in programma
            ]
            ctx["programma_scoperti"] = sum(1 for v in programma if v.pk not in coperti)
    elif passo == "iscritti":
        ctx.update(_contesto_iscritti(sessione, iscrizioni, lezioni, nomi, len(gruppi) > 1))
    elif passo == "gruppi":
        ctx.update(_contesto_gruppi(sessione, gruppi, lezioni, nomi))
    elif passo == "pronta":
        ids = {i.legacy_anagrafica_id for i in iscrizioni}
        ctx["n_iscritti_conflitto"] = len(prep.conflitti_persone(sessione, lezioni, ids)) if ids else 0
        ctx["n_avvisi_giornate"] = len(prep.conflitti_lezioni(sessione, lezioni))
        if len(gruppi) > 1:
            ctx["riepilogo_gruppi"] = [{"nome": g.nome, "n": len(g.iscrizioni), "lezioni": len(g.lezioni),
                                        "quando": g.quando} for g in gruppi]
    return render(request, "anagrafica/pages/formazione_sessione_prepara.html", ctx)


def _contesto_iscritti(sessione, iscrizioni, lezioni, nomi, divisa: bool) -> dict:
    """Tutte le persone del passo «Iscritti» in un elenco solo, che la pagina filtra e
    sposta da sé: iscritti, da formare per il corso e gli altri in forza."""
    from core.persone_tendine import cessati_anagrafica_ids

    from .services.training_eligibility import candidati_corso

    candidati = candidati_corso(sessione.corso, sessione=sessione)
    per_id = {c["legacy_id"]: c for c in candidati["idonei"] + candidati["non_idonei"]}
    attuali = {i.legacy_anagrafica_id: i for i in iscrizioni}
    ritirati = set(sessione.iscrizioni.filter(stato="RITIRATO").values_list("legacy_anagrafica_id", flat=True))
    cessati = cessati_anagrafica_ids()
    ids = set(attuali) | {lid for lid in nomi if lid not in cessati}
    conflitti = prep.conflitti_persone(sessione, lezioni, set(attuali) | {c["legacy_id"] for c in candidati["idonei"]})
    presenze = prep.con_presenze(sessione)
    info, ordine = _persone_info(ids), _helpers._build_ordine_map()
    persone = []
    for lid in ids:
        c, isc, dati = per_id.get(lid), attuali.get(lid), info.get(lid, {})
        blocco = ""
        if lid in ritirati:
            blocco = prep.RITIRATO_MOTIVO
        elif c and not c["idoneo"] and isc is None:
            blocco = "senza prerequisiti: " + ", ".join(c["prerequisiti_mancanti"])
        conferma = ""
        if isc is not None:
            if lid in presenze:
                conferma = "ha già presenze registrate"
            elif isc.stato != "ISCRITTO":
                conferma = f"è «{isc.get_stato_display()}»"
            elif isc.note:
                conferma = "ha una nota sull'iscrizione"
            elif divisa:
                conferma = "è in un gruppo"
        persone.append({
            "id": lid, "nome": nomi.get(lid, f"#{lid}"),
            "reparto": dati.get("reparto", ""), "mansione": dati.get("mansione", ""),
            "iscritto": isc is not None, "stato": isc.get_stato_display() if isc else "",
            "corso": c["stato"] if c else "",
            "scade": c["data_scadenza"].strftime("%d-%m-%Y") if c and c["data_scadenza"] else "",
            "altrove": bool(c and c["gia_iscritto_altrove"]),
            "scelto": bool(c and c["preselect"] and not blocco),
            "blocco": blocco, "conferma": conferma, "avvisi": conflitti.get(lid, []),
        })
    persone.sort(key=lambda p: (ordine.get(p["id"]) or p["nome"]).casefold())
    return {
        "candidati": candidati,
        "iscritti_dati": {
            "persone": persone,
            "posti": sessione.sala.capienza if sessione.sala_id and sessione.sala.capienza else 0,
            "sala": sessione.sala.nome if sessione.sala_id else "",
            "gruppi": "gruppi" in passi_per(sessione),
        },
    }


def _contesto_gruppi(sessione, gruppi, lezioni, nomi) -> dict:
    """Dati della lavagna dei gruppi (trascina e rilascia + tabella a scelta multipla).

    I gruppi stanno dentro l'edizione (``formazione_gruppi``): colonna = numero del gruppo."""
    divisa = len(gruppi) > 1
    if divisa:
        posizione = {e.pk: n for n, g in enumerate(gruppi) for e in g.iscrizioni}
        iscrizioni = [e for g in gruppi for e in g.iscrizioni]
    else:
        iscrizioni = list(sessione.iscrizioni.exclude(stato="RITIRATO").order_by("legacy_anagrafica_id"))
        posizione = {}
    firmati = set(TrainingLessonAttendance.objects.filter(lezione__sessione=sessione)
                  .values_list("legacy_anagrafica_id", flat=True))
    info = _persone_info({i.legacy_anagrafica_id for i in iscrizioni})
    persone = []
    for isc in iscrizioni:
        dati = info.get(isc.legacy_anagrafica_id, {})
        persone.append({
            "id": isc.pk, "lid": isc.legacy_anagrafica_id,
            "nome": nomi.get(isc.legacy_anagrafica_id, f"#{isc.legacy_anagrafica_id}"),
            "reparto": dati.get("reparto", ""), "mansione": dati.get("mansione", ""),
            "g": posizione.get(isc.pk, 0), "bloccata": isc.legacy_anagrafica_id in firmati,
        })
    persone.sort(key=lambda p: p["nome"].lower())
    colonne = [{"id": g.n, "nome": g.nome,
                "codice": f"{len(g.lezioni)} giornat{'a' if len(g.lezioni) == 1 else 'e'} · {g.ore:g} h",
                "quando": g.quando, "prepara": "", "attuale": True} for g in gruppi]
    if not divisa:
        lezioni = [lz for lz in lezioni if not lz.gruppo]
    prima = lezioni[0] if lezioni else None
    durata = 0
    if prima:
        durata = int((datetime.combine(prima.data, prima.ora_fine)
                      - datetime.combine(prima.data, prima.ora_inizio)).total_seconds() // 60)
    return {
        "divisa": divisa,
        "lavagna": {
            "divisa": divisa, "gruppi": colonne, "persone": persone,
            "posti": sessione.sala.capienza if sessione.sala_id and sessione.sala.capienza else 0,
            "inizio": prima.ora_inizio.strftime("%H:%M") if prima else "08:00",
            "durata": durata or 240,
            "giornate": len({lz.data for lz in lezioni}) or 1,
            "max": MAX_GRUPPI,
        },
    }


# ── Azioni del percorso ─────────────────────────────────────────────────

def _torna(request, sessione, passo: str):
    from core.redirects import safe_next
    fallback = reverse("anagrafica:formazione_sessione_prepara", args=[sessione.pk]) + f"?passo={passo}"
    return redirect(safe_next(request, request.POST.get("next"), fallback))


def _ora(valore: str) -> time | None:
    try:
        return datetime.strptime((valore or "").strip(), "%H:%M").time()
    except ValueError:
        return None


def _iscritti_json(request, sessione, azione: str) -> JsonResponse:
    """«iscrivi» e «togli» del passo Iscritti: rispondono in JSON, la pagina non si ricarica."""
    from .services.formazione_integrita import motivo_blocco_edizione
    from .views.formazione import _audit_formazione

    if not _helpers._can_edit_formazione(request):
        return JsonResponse({"errore": "Non hai i permessi per gestire le iscrizioni."}, status=403)
    if motivo := motivo_blocco_edizione(sessione):
        return JsonResponse({"errore": motivo}, status=409)
    ids = [int(v) for v in request.POST.getlist("persone") if v.isascii() and v.isdigit() and 0 < int(v) < 2**31]
    if not ids:
        return JsonResponse({"errore": "Nessuna persona selezionata."}, status=400)
    if azione == "iscrivi":
        esito = prep.iscrivi_persone(sessione, ids, request.user)
        lezioni = list(sessione.lezioni.all())
        return JsonResponse({"fatti": esito["iscritti"], "saltati": esito["saltati"],
                             "avvisi": prep.conflitti_persone(sessione, lezioni, esito["iscritti"])})
    esito = prep.togli_persone(sessione, ids)
    for dettaglio in esito["tolti"]:
        _audit_formazione(request, "iscrizione_eliminata", {"sessione_id": sessione.pk, **dettaglio})
    # Chi non è più tra gli iscritti (già tolto da un'altra finestra) conta come tolto.
    return JsonResponse({"fatti": [i for i in ids if i not in esito["saltati"]], "saltati": esito["saltati"]})


@login_required
@require_POST
def formazione_sessione_prepara_azione(request, sessione_id: int, azione: str):
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso", "sala"), pk=sessione_id)
    if azione in ("iscrivi", "togli"):
        return _iscritti_json(request, sessione, azione)
    if (blocco := _blocco(request, sessione)) is not None:
        return blocco
    from .views.formazione import _audit_formazione

    if azione == "sala":
        valore = (request.POST.get("sala") or "").strip()
        from tasks.models import MeetingRoom
        nuova = MeetingRoom.objects.filter(pk=int(valore), attiva=True).first() if valore.isdigit() else None
        if valore and nuova is None:
            messages.error(request, "Sala non trovata.")
            return _torna(request, sessione, "giornate")
        if (nuova.pk if nuova else None) != sessione.sala_id:
            liberate = prep.libera_sala(sessione)
            sessione.sala = nuova
            campi = ["sala"]
            if nuova and not sessione.sede:
                sessione.sede = nuova.nome
                campi.append("sede")
            sessione.save(update_fields=campi)
            testo = f"Sala {nuova.nome} scelta" if nuova else "Sala tolta"
            if liberate:
                testo += f": {liberate} prenotazioni Outlook della sala di prima cancellate"
            messages.success(request, testo + ".")
        return _torna(request, sessione, "giornate")

    if azione == "prenota":
        livello, testo = prep.prenota_sala(sessione, getattr(request.user, "email", ""))
        getattr(messages, livello if livello in ("success", "info", "warning", "error") else "info")(request, testo)
        return _torna(request, sessione, "giornate")

    if azione == "copia":
        sorgente = TrainingSession.objects.filter(
            pk=request.POST.get("sorgente") or 0, corso_id=sessione.corso_id).exclude(pk=sessione.pk).first()
        if sorgente is None:
            messages.error(request, "Edizione da copiare non trovata.")
        else:
            n = prep.copia_giornate(sessione, sorgente, user=request.user)
            messages.success(request, f"{n} giornat{'a' if n == 1 else 'e'} copiat{'a' if n == 1 else 'e'} da {sorgente.codice_sessione}."
                             if n else "Nessuna giornata nuova: quei giorni erano già pianificati.")
        return _torna(request, sessione, "giornate")

    if azione == "programma":
        scelte: dict[int, set[int]] = {}
        for chiave in request.POST:
            parti = chiave.split("_")
            if len(parti) == 3 and parti[0] == "p" and parti[1].isdigit() and parti[2].isdigit():
                scelte.setdefault(int(parti[1]), set()).add(int(parti[2]))
        n = prep.salva_programma(sessione, scelte)
        messages.success(request, f"Programma per giornata salvato ({n} argomenti assegnati).")
        return _torna(request, sessione, "giornate")

    if azione == "dividi":
        return _dividi(request, sessione, _audit_formazione)

    if azione == "sposta":
        mappa = {}
        for chiave, valore in request.POST.items():
            if chiave.startswith("m_") and chiave[2:].isdigit() and str(valore).isdigit():
                mappa[int(chiave[2:])] = int(valore)
        from .services.formazione_gruppi import sposta
        n, avvisi = sposta(sessione, mappa, request.user)
        for a in avvisi:
            messages.warning(request, a)
        if n:
            _audit_formazione(request, "gruppi_iscritti_spostati", {"sessione_id": sessione.pk, "spostati": n})
        messages.success(request, f"{n} person{'a spostata' if n == 1 else 'e spostate'} fra i gruppi." if n
                         else "Nessuno spostamento da salvare.")
        return _torna(request, sessione, "gruppi")

    messages.error(request, "Azione non riconosciuta.")
    return _torna(request, sessione, "dati")


def _dividi(request, sessione, audit):
    from .services import formazione_gruppi as fg

    try:
        n = int(request.POST.get("n_gruppi") or 0)
    except ValueError:
        n = 0
    if not 2 <= n <= fg.MAX_GRUPPI:
        messages.error(request, f"I gruppi vanno da 2 a {fg.MAX_GRUPPI}.")
        return _torna(request, sessione, "gruppi")
    modello = request.POST.get("modello") or "giorni"
    assegnazione = {}
    for chiave, valore in request.POST.items():
        if chiave.startswith("a_") and chiave[2:].isdigit() and str(valore).isdigit():
            assegnazione[int(chiave[2:])] = int(valore)
    orari, giorni = None, 0
    if modello == "orari":
        orari = {}
        for k in range(1, n):
            ora = _ora(request.POST.get(f"ora_{k}"))
            if ora is None:
                messages.error(request, f"Manca l'ora di inizio del Gruppo {k + 1}.")
                return _torna(request, sessione, "gruppi")
            orari[k] = ora
    elif modello == "giorni":
        try:
            giorni = max(1, min(60, int(request.POST.get("giorni") or 1)))
        except ValueError:
            giorni = 1
    elif modello != "libero":
        messages.error(request, "Calendario dei gruppi non riconosciuto.")
        return _torna(request, sessione, "gruppi")
    try:
        gruppi = fg.dividi(sessione, n, request.user, assegnazione=assegnazione or None,
                           giorni_tra_gruppi=giorni, orari_gruppi=orari)
    except ValueError as exc:
        messages.error(request, str(exc))
        return _torna(request, sessione, "gruppi")
    audit(request, "sessione_divisa_in_gruppi", {
        "sessione_id": sessione.pk, "gruppi": len(gruppi), "modello": modello})
    messages.success(request, f"Divisa in {len(gruppi)} gruppi dentro l'edizione {sessione.codice_sessione}: "
                              "ognuno ha le sue giornate, registro e chiusura restano uno."
                     + (" Ora sistema le giornate di ogni gruppo." if modello == "libero" else ""))
    return _torna(request, sessione, "gruppi")