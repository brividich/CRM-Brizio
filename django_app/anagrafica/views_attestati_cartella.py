"""«Attestati da cartella»: carica in blocco gli attestati di una cartella di rete.

Flusso: indica la cartella → il worker la legge (anteprima con persona, corso, data ed esito
per ogni file) → si sistemano le sottocartelle e i file «da completare» → «Carica» collega
ogni attestato al suo completamento o lo crea. Servizio in ``services.attestati_cartella``.

Vedere serve il permesso di vista della formazione; leggere, correggere e caricare quello di
modifica (``_can_edit_formazione``). Si leggono solo cartelle di rete (UNC): una lettera di unità
o un percorso locale del server non sono ammessi, a meno che non siano nell'elenco
``ATTESTATI_CARTELLE_CONSENTITE`` delle impostazioni.
"""
from __future__ import annotations

import logging
import mimetypes
import re
from datetime import date
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

PER_PAGINA = 100


def _helpers():
    from .views import _helpers as h

    return h


def cartella_ammessa(cartella: str) -> tuple[bool, str]:
    """Solo percorsi di rete ``\\\\server\\condivisione\\…`` (o quelli elencati nelle impostazioni)."""
    c = (cartella or "").strip().rstrip("\\/")
    if not c:
        return False, "Indica la cartella."
    if len(c) > 500:
        return False, "Percorso troppo lungo."
    if any(p == ".." for p in re.split(r"[\\/]", c)):
        return False, "Il percorso non può contenere «..»."
    consentite = [x.strip().rstrip("\\/").casefold() for x in getattr(settings, "ATTESTATI_CARTELLE_CONSENTITE", []) if x.strip()]
    if consentite:
        if any(c.casefold() == x or c.casefold().startswith(x + "\\") or c.casefold().startswith(x + "/") for x in consentite):
            return True, ""
        return False, "Cartella non tra quelle consentite dalle impostazioni del portale."
    if not re.match(r"^\\\\[^\\/]+[\\/][^\\/]+", c):
        return False, "Indica un percorso di rete, per esempio \\\\server\\cartella\\corsi."
    return True, ""


def _accoda(funzione: str, *args) -> bool:
    from .tasks import _accoda_attestati_cartella

    return _accoda_attestati_cartella(funzione, *args)


def _audit(request, azione: str, dettaglio: dict) -> None:
    _helpers()._audit_safe(request, azione, "formazione", dettaglio)


def _azione_nomine(request, lotto, azione: str, torna):
    """Nomine dai file «Nomina» (n.55/62): lettura, conferma riga per riga, registrazione e annullamento."""
    from .models import AttestatiCartellaNomina as N
    from .models import RuoloOperativo
    from .services import attestati_cartella as svc
    from .services import nomine_cartella as nc

    if azione == "leggi_nomine":
        n = nc.da_leggere(lotto).count()
        accodata = _accoda("run_attestati_cartella_nomine", lotto.pk) if n else False
        _audit(request, "attestati_cartella_nomine_lettura", {"lotto_id": lotto.pk, "file": n, "accodata": accodata})
        if n and not accodata:
            messages.error(request, "Lettura non avviata: il servizio di elaborazione in background non risponde.")
        else:
            messages.success(request, f"Lettura di {n} file «Nomina» avviata: ricarica la pagina tra poco.")
        return redirect(torna + "#nomine")
    if azione == "conferma_nomina":
        nomina = get_object_or_404(N, pk=request.POST.get("nomina") or 0, riga__lotto=lotto)
        if nomina.esito == N.REGISTRATA:
            messages.error(request, "Nomina già registrata: annullala prima di cambiarla.")
            return redirect(torna + "#nomine")
        ruolo = RuoloOperativo.objects.filter(pk=request.POST.get("ruolo") or 0, is_active=True).first()
        try:
            data = date.fromisoformat(request.POST.get("data") or "")
        except ValueError:
            data = None
        persona = request.POST.get("persona") or None
        an = svc.Anagrafica() if persona else None
        nc.conferma(nomina, legacy_id=persona, ruolo=ruolo, data=data, anagrafica=an)
        _audit(request, "attestati_cartella_nomina_confermata", {"lotto_id": lotto.pk, "nomina": nomina.pk,
                                                                 "esito": nomina.esito})
        return redirect(torna + "#nomine")
    if azione == "registra_nomine":
        fatte = nc.registra(lotto, request.user)
        _audit(request, "attestati_cartella_nomine_registrate", {"lotto_id": lotto.pk, "incarichi": fatte})
        messages.success(request, f"{fatte} incarichi registrati dalle nomine. «Annulla le nomine registrate» li toglie.")
        return redirect(torna + "#nomine")
    tolte = nc.annulla(lotto)
    _audit(request, "attestati_cartella_nomine_annullate", {"lotto_id": lotto.pk, "incarichi": tolte})
    messages.success(request, f"{tolte} incarichi tolti: le nomine tornano «Pronte».")
    return redirect(torna + "#nomine")


# ── Pagine ───────────────────────────────────────────────────────────────────

@login_required
def attestati_cartella(request):
    """Elenco delle letture + nuova lettura + completamenti ancora senza attestato."""
    from .models import AttestatiCartellaLotto as L
    from .services.attestati_cartella import completamenti_senza_attestato

    h = _helpers()
    if not h._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    puo = h._can_edit_formazione(request)

    if request.method == "POST":
        if not puo:
            messages.error(request, "Per leggere una cartella serve il permesso di modifica della formazione.")
            return redirect("anagrafica:formazione_attestati_cartella")
        cartella = (request.POST.get("cartella") or "").strip().rstrip("\\/")
        ok, motivo = cartella_ammessa(cartella)
        if not ok:
            messages.error(request, motivo)
            return redirect("anagrafica:formazione_attestati_cartella")
        if L.objects.filter(stato__in=(L.IN_CODA, L.IN_LETTURA, L.IN_CARICAMENTO), cartella__iexact=cartella).exists():
            messages.error(request, "Questa cartella è già in lettura: attendi che finisca.")
            return redirect("anagrafica:formazione_attestati_cartella")
        # Rilettura: con «solo file nuovi o cambiati» si saltano i file già letti (stesso percorso, dimensione, data).
        solo_nuovi = request.POST.get("solo_nuovi") == "1" and L.objects.filter(cartella__iexact=cartella).exists()
        lotto = L.objects.create(cartella=cartella, creato_da=request.user, solo_nuovi=solo_nuovi)
        accodata = _accoda("run_attestati_cartella_lettura", lotto.pk)
        _audit(request, "attestati_cartella_lettura", {"lotto_id": lotto.pk, "cartella": cartella, "accodata": accodata,
                                                       "solo_nuovi": solo_nuovi})
        if not accodata:
            messages.error(request, "Lettura non avviata: il servizio di elaborazione in background non risponde.")
        return redirect("anagrafica:formazione_attestati_cartella_lotto", lotto_id=lotto.pk)

    lotti = list(L.objects.select_related("creato_da").order_by("-creato_il")[:15])
    return render(request, "anagrafica/pages/formazione_attestati_cartella.html", {
        "page_title": "Attestati da cartella",
        "puo_modificare": puo,
        "lotti": lotti,
        "ultima_cartella": lotti[0].cartella if lotti else "",
        "senza_attestato": completamenti_senza_attestato(),
    })


def _filtra(lotto, params):
    """Righe del lotto secondo i filtri della pagina (``params`` = GET o la query di «torna»)."""
    from .models import AttestatiCartellaRiga as R

    qs = lotto.righe.select_related("corso", "record")
    esito = params.get("esito") or ""
    if esito == "attestati":
        qs = qs.filter(tipo_documento="ATTESTATO")
    elif esito == "dal_testo":
        qs = qs.filter(tipo_dal_testo=True)
    elif esito == "cartella":
        qs = qs.filter(pk__in=svc.righe_cartella_non_torna(lotto))
    elif esito:
        qs = qs.filter(esito=esito)
    tipo = params.get("tipo") or ""
    if tipo in dict(R.TIPI):
        qs = qs.filter(tipo_documento=tipo)
    else:
        tipo = ""
    sotto = params.get("cartella")
    if sotto is not None and sotto != "":
        qs = qs.filter(sottocartella=sotto)
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(percorso__icontains=q) | Q(persona_nome__icontains=q))
    return qs.order_by("percorso"), esito, tipo, sotto or "", q


def _righe_scelte(request, lotto, torna: str):
    """I file su cui agire: quelli spuntati, oppure tutti quelli del filtro se è spuntato
    «tutti i file del filtro» (la query dei filtri arriva con «torna»). Mai i già caricati."""
    from .models import AttestatiCartellaRiga as R

    if request.POST.get("tutti_filtro") == "1":
        query = torna.split("?", 1)[1] if "?" in torna else ""
        qs = _filtra(lotto, QueryDict(query))[0]
    else:
        ids = [int(x) for x in request.POST.getlist("righe") if str(x).isdigit()]
        qs = lotto.righe.filter(pk__in=ids)
    return qs.exclude(esito=R.CARICATO)


@login_required
def attestati_cartella_lotto(request, lotto_id: int):
    from .models import AttestatiCartellaLotto as L
    from .models import AttestatiCartellaRiga as R
    from .models_formazione import TrainingCourse
    from .services import attestati_cartella as svc

    h = _helpers()
    if not h._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    lotto = get_object_or_404(L, pk=lotto_id)
    puo = h._can_edit_formazione(request)

    if request.method == "POST":
        if not puo:
            messages.error(request, "Serve il permesso di modifica della formazione.")
            return redirect(request.get_full_path())
        return _azione(request, lotto)

    qs, esito, tipo, sotto, q = _filtra(lotto, request.GET)
    pagina = Paginator(qs, PER_PAGINA).get_page(request.GET.get("p"))
    riep = svc.riepilogo(lotto) if lotto.stato not in (L.IN_CODA,) else {"per_esito": {}, "cartelle": [], "da_caricare": 0}
    corsi = list(TrainingCourse.objects.filter(is_active=True).exclude(stato="ARCHIVIATO").order_by("titolo")
                 .values("id", "codice", "titolo"))
    nomi_corsi = {c["id"]: c for c in corsi}
    for c in riep["cartelle"]:
        c["proposto"] = None
        if not c["corso_id"] and c["sottocartella"] and lotto.stato != L.IN_LETTURA:
            sugg = svc.suggerisci_corso(c["sottocartella"])
            c["proposto"] = sugg.pk if sugg else None
        c["corso"] = nomi_corsi.get(c["corso_id"] or c["proposto"])
        c["non_torna"] = (svc.cartella_non_torna(f"{c['sottocartella']}/x", c["corso"]["titolo"])
                          if c["corso"] and c["sottocartella"] else "")
    persone, gruppi_persone = [], []
    if puo and not lotto.in_lavorazione:
        an = svc.Anagrafica()
        persone = sorted(({"id": p.id, "nome": p.etichetta} for p in an.persone.values()), key=lambda x: x["nome"].casefold())
        gruppi_persone = svc.persone_non_riconosciute(lotto)
        # Proposte (da confermare a mano) per le righe da completare della pagina
        for r in pagina:
            if r.esito == R.INCERTO:
                r.proposte_persona = svc.proposte_persona(r, an)
                r.proposte_data = svc.proposte_data(r)
    esiti = [(k, v, riep["per_esito"].get(k, 0)) for k, v in R.ESITI]
    n_tipi = dict(lotto.righe.values_list("tipo_documento").annotate(n=Count("id")).values_list("tipo_documento", "n"))
    n_altro_da_leggere = len(svc.altro_da_leggere(lotto)) if puo and not lotto.in_lavorazione else 0
    n_dal_testo = lotto.righe.filter(tipo_dal_testo=True).count()
    cartella_ids = svc.righe_cartella_non_torna(lotto)
    n_cartella = len(cartella_ids)
    from django.db.models import Q

    # Pronte per «Carica» ma da guardare: valutate prima dei controlli di oggi.
    n_ricontrolla = (lotto.righe.filter(esito__in=(R.CREA, R.COLLEGA), modificata_a_mano=False)
                     .filter(Q(tipo_dal_testo=True) | Q(pk__in=cartella_ids)).count())
    sospette = svc.regole_sospette() if lotto.stato != L.IN_LETTURA else []
    from .models import AttestatiCartellaNomina
    from .services import nomine_cartella

    nomine_riep = nomine_cartella.riepilogo(lotto) if lotto.stato != L.IN_LETTURA else {"file": 0}
    nomine = (list(AttestatiCartellaNomina.objects.filter(riga__lotto=lotto).select_related("riga", "ruolo")
                   .order_by("esito", "riga__percorso", "pk")) if nomine_riep["file"] else [])
    ruoli_incarico = nomine_cartella.ruoli_incarico() if nomine else []
    return render(request, "anagrafica/pages/formazione_attestati_cartella_lotto.html", {
        "regole_sospette": sospette,
        "nomine_riep": nomine_riep, "nomine": nomine, "ruoli_incarico": ruoli_incarico,
        "n_altro_da_leggere": n_altro_da_leggere,
        "gruppi_persone": gruppi_persone,
        "n_file_persone": sum(g["n"] for g in gruppi_persone),
        "puo_creare_persone": puo and h._is_anagrafica_admin(request),
        "oggi": timezone.localdate(),
        "n_dal_testo": n_dal_testo,
        "n_cartella": n_cartella,
        "n_ricontrolla": n_ricontrolla,
        "gruppi_sposta": svc.gruppi_da_spostare(lotto) if cartella_ids else [],
        "prima": (svc.controllo_prima_di_caricare(lotto)
                  if puo and riep["da_caricare"] and not lotto.in_lavorazione else None),
        **_foto_sposta(request),
        "page_title": "Attestati da cartella",
        "lotto": lotto,
        "fermo": svc.lotto_fermo(lotto),
        "puo_modificare": puo,
        "pagina": pagina,
        "esito": esito, "tipo": tipo, "sotto": sotto, "q": q,
        "tipi": [(k, v, n_tipi.get(k, 0)) for k, v in R.TIPI],
        "esiti": esiti,
        "n_attestati": sum(c["n"] for c in riep["cartelle"]),
        "riep": riep,
        "corsi": corsi,
        "persone": persone,
        "filtro_qs": urlencode([(k, v) for k, v in (("esito", esito), ("tipo", tipo), ("cartella", sotto), ("q", q)) if v]),
    })


@login_required
def attestati_cartella_stato(request, lotto_id: int):
    """Partial HTMX: avanzamento della lettura o del caricamento."""
    from .models import AttestatiCartellaLotto as L
    from .services.attestati_cartella import lotto_fermo

    if not _helpers()._can_view_formazione(request):
        return HttpResponse(status=286)  # 286 = HTMX smette di interrogare
    lotto = get_object_or_404(L, pk=lotto_id)
    risposta = render(request, "anagrafica/partials/_attestati_cartella_stato.html",
                      {"lotto": lotto, "fermo": lotto_fermo(lotto), "puo_modificare": _helpers()._can_edit_formazione(request)})
    if not lotto.in_lavorazione:
        risposta["HX-Refresh"] = "true"  # finito: ricarica la pagina con i risultati
    return risposta


@login_required
def attestati_cartella_file(request, riga_id: int):
    """Apre il file della cartella (per controllare un attestato prima di caricarlo)."""
    from .models import AttestatiCartellaRiga as R
    from .services.attestati_cartella import dentro

    if not _helpers()._can_edit_formazione(request):
        raise Http404
    riga = get_object_or_404(R.objects.select_related("lotto"), pk=riga_id)
    percorso = dentro(riga.lotto.cartella, riga.percorso)
    if percorso is None or not percorso.is_file():
        raise Http404
    try:
        fh = open(percorso, "rb")  # noqa: SIM115 — lo chiude FileResponse
    except OSError as exc:
        raise Http404 from exc
    tipo = mimetypes.guess_type(riga.nome_file)[0] or "application/octet-stream"
    return FileResponse(fh, content_type=tipo, as_attachment=False, filename=riga.nome_file)


# ── Azioni ───────────────────────────────────────────────────────────────────

def _data(raw: str) -> date | None:
    try:
        return date.fromisoformat((raw or "").strip())
    except ValueError:
        return None


def _id_finale(raw) -> int:
    """L'id in coda a «COGNOME NOME · #123» (campo con elenco di suggerimenti) o un numero semplice."""
    testo = (raw or "").strip()
    m = re.search(r"#(\d+)\s*$", testo) or re.fullmatch(r"(\d+)", testo)
    return int(m.group(1)) if m else 0


def _foto_sposta(request) -> dict:
    from .services.attestati_cartella import TIPO_FOTO_SPOSTA
    from .views_formazione_foto import contesto_foto

    return contesto_foto(request, TIPO_FOTO_SPOSTA)


def _azione(request, lotto):
    from .models import AttestatiCartellaLotto as L
    from .models import AttestatiCartellaRegola
    from .models import AttestatiCartellaRiga as R
    from .models_formazione import TrainingCourse
    from .services import attestati_cartella as svc

    azione = request.POST.get("azione") or ""
    torna = request.POST.get("torna") or reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
    if not torna.startswith("/"):
        torna = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
    in_lavoro = lotto.in_lavorazione and not svc.lotto_fermo(lotto)

    from .views_formazione_foto import azione_ripristino

    risposta = azione_ripristino(request, torna.split("#")[0] + "#foto", svc.TIPO_FOTO_SPOSTA)
    if risposta is not None:
        return risposta

    if azione == "riprendi":
        if not svc.lotto_fermo(lotto):
            messages.info(request, "Il lavoro è ancora in corso.")
            return redirect(torna)
        funzione = ("run_attestati_cartella_caricamento" if lotto.stato == L.IN_CARICAMENTO
                    else "run_attestati_cartella_lettura")
        args = (lotto.pk, request.user.pk) if lotto.stato == L.IN_CARICAMENTO else (lotto.pk,)
        lotto.save(update_fields=["aggiornato_il"])
        if _accoda(funzione, *args):
            messages.info(request, "Lavoro ripreso da dove si era fermato.")
        else:
            messages.error(request, "Il servizio di elaborazione in background non risponde.")
        return redirect(torna)

    if in_lavoro:
        messages.error(request, "Attendi che la lettura o il caricamento finisca.")
        return redirect(torna)

    if azione == "salva_regole":
        n = 0
        corsi_validi = set(TrainingCourse.objects.filter(is_active=True).values_list("pk", flat=True))
        for chiave, valore in request.POST.items():
            if not chiave.startswith("regola::"):
                continue
            testo = chiave[len("regola::"):].strip()[:200]
            if not testo:
                continue
            try:
                corso_id = int(valore or 0)
            except ValueError:
                corso_id = 0
            if corso_id and corso_id in corsi_validi:
                AttestatiCartellaRegola.objects.update_or_create(
                    testo=testo, defaults={"corso_id": corso_id, "is_active": True, "aggiornato_da": request.user})
                n += 1
            else:
                AttestatiCartellaRegola.objects.filter(testo=testo).update(is_active=False, aggiornato_da=request.user)
        rivisti = svc.rivaluta(lotto)
        _audit(request, "attestati_cartella_regole", {"lotto_id": lotto.pk, "regole": n, "righe": rivisti})
        messages.success(request, f"Corsi delle sottocartelle salvati: {rivisti} file rivalutati.")
        return redirect(torna)

    if azione in ("leggi_nomine", "conferma_nomina", "registra_nomine", "annulla_nomine"):
        return _azione_nomine(request, lotto, azione, torna)

    if azione == "correggi_regola":
        regola = get_object_or_404(AttestatiCartellaRegola, pk=request.POST.get("regola") or 0, is_active=True)
        corso = TrainingCourse.objects.filter(pk=request.POST.get("corso") or 0, is_active=True).first()
        if corso is None:
            messages.error(request, "Scegli un corso attivo.")
            return redirect(torna)
        prima = regola.corso_id
        regola.corso, regola.aggiornato_da = corso, request.user
        regola.save(update_fields=["corso", "aggiornato_da", "aggiornato_il"])
        rivisti = svc.rivaluta(lotto)
        _audit(request, "attestati_cartella_regola_corretta",
               {"lotto_id": lotto.pk, "regola": regola.pk, "corso_prima": prima, "corso": corso.pk, "righe": rivisti})
        messages.success(request, f"Regola «{regola.testo}» ora su «{corso.titolo}»: {rivisti} file rivalutati. "
                                  "Gli attestati già caricati sul corso di prima si spostano da «Sposta nel corso della regola».")
        return redirect(torna)

    if azione == "modifica_riga":
        riga = get_object_or_404(R, pk=request.POST.get("riga"), lotto=lotto)
        if riga.esito == R.CARICATO:
            messages.error(request, "Il file è già caricato.")
            return redirect(torna)
        lid = _id_finale(request.POST.get("dipendente"))
        an = svc.Anagrafica()
        if lid and lid in an.persone:
            riga.legacy_anagrafica_id, riga.persona_nome = lid, an.persone[lid].etichetta[:200]
            riga.motivo_persona = "scelto a mano"
        corso_id = _id_finale(request.POST.get("corso"))
        corso = TrainingCourse.objects.filter(pk=corso_id, is_active=True).first() if corso_id else None
        if corso:
            riga.corso, riga.motivo_corso = corso, "scelto a mano"
        d = _data(request.POST.get("data"))
        if d and d <= timezone.localdate():
            riga.data_completamento, riga.motivo_data, riga.anno = d, "indicata a mano", d.year
        riga.modificata_a_mano = True
        if riga.tipo_documento != R.ATTESTATO:
            riga.tipo_documento = R.ATTESTATO  # chi lo corregge dice che è un attestato
        svc.valuta(riga)
        riga.save()
        messages.success(request, f"{riga.nome_file}: {riga.get_esito_display().lower()}.")
        return redirect(torna)

    if azione == "sposta_regola":
        chiavi = request.POST.getlist("gruppo")
        if not chiavi:
            messages.error(request, "Scegli almeno un gruppo da spostare.")
            return redirect(torna)
        esito = svc.sposta_nel_corso_della_regola(lotto, chiavi, request.user)
        _audit(request, "attestati_cartella_sposta_regola", {"lotto_id": lotto.pk, **esito})
        messages.success(request, (
            f"{esito['spostati']} attestati spostati nel corso della regola: {esito['creati']} completamenti nuovi, "
            f"{esito['collegati']} collegati a quelli che c'erano, {esito['annullati']} completamenti sbagliati annullati. "
            "Da «Foto dei dati» puoi ripristinarli.")
            + (f" Ne restano {esito['restano']}: premi di nuovo «Sposta»." if esito["restano"] else ""))
        return redirect(torna.split("#")[0] + "#sposta")

    if azione == "ricontrolla":
        rivisti = svc.rivaluta(lotto)
        _audit(request, "attestati_cartella_ricontrolla", {"lotto_id": lotto.pk, "righe": rivisti})
        messages.success(request, f"{rivisti} file ricontrollati (le righe corrette a mano e quelle caricate non cambiano).")
        return redirect(torna)

    if azione == "assegna":
        return _assegna(request, lotto, torna)

    if azione in ("escludi", "includi"):
        righe = _righe_scelte(request, lotto, torna)
        n = 0
        for riga in righe:
            if azione == "escludi":
                riga.esito, riga.nota, riga.modificata_a_mano = R.ESCLUSO, "Escluso a mano.", True
            else:
                riga.modificata_a_mano = True
                riga.tipo_documento = R.ATTESTATO
                svc.valuta(riga)
            riga.save()
            n += 1
        messages.success(request, f"{n} file {'esclusi' if azione == 'escludi' else 'rimessi in valutazione'}.")
        return redirect(torna)

    if azione == "persona_gruppo":
        return _persona_gruppo(request, lotto, torna)

    if azione == "leggi_altro":
        n = svc.rimetti_in_lettura_altro(lotto)
        if not n:
            messages.info(request, "Nessun file «Altro» da leggere.")
            return redirect(torna)
        lotto.stato = L.IN_LETTURA
        lotto.file_letti = lotto.righe.exclude(sha256="").count()
        lotto.save(update_fields=["stato", "file_letti", "aggiornato_il"])
        accodata = _accoda("run_attestati_cartella_lettura", lotto.pk)
        _audit(request, "attestati_cartella_leggi_altro", {"lotto_id": lotto.pk, "file": n, "accodata": accodata})
        if accodata:
            messages.info(request, f"Lettura di {n} file «Altro» avviata: quelli che nel testo risultano attestati "
                                   "entrano nella valutazione, gli altri restano esclusi con il motivo.")
        else:
            messages.error(request, "Lettura non avviata: il servizio di elaborazione in background non risponde. "
                                    "Usa «Riprendi» tra qualche minuto.")
        return redirect(torna)

    if azione == "carica":
        from .services import attestati_cartella as svc

        # Controllo prima di caricare: le righe con un avviso non partono, vanno in «Da completare».
        messi_da_parte = svc.metti_da_parte_con_avviso(lotto)
        if messi_da_parte:
            messages.warning(request, f"{messi_da_parte} attestat{'o' if messi_da_parte == 1 else 'i'} con un avviso "
                                      "del controllo prima di caricare: restano in «Da completare» con il motivo.")
        da_caricare = lotto.righe.filter(esito__in=R.ESITI_DA_CARICARE).count()
        if not da_caricare:
            messages.info(request, "Nessun attestato pronto da caricare.")
            return redirect(torna)
        lotto.stato, lotto.caricato_da = L.IN_CARICAMENTO, request.user
        lotto.save(update_fields=["stato", "caricato_da", "aggiornato_il"])
        accodata = _accoda("run_attestati_cartella_caricamento", lotto.pk, request.user.pk)
        _audit(request, "attestati_cartella_carica", {"lotto_id": lotto.pk, "da_caricare": da_caricare,
                                                      "messi_da_parte": messi_da_parte, "accodata": accodata})
        if not accodata:
            lotto.stato = L.DA_VERIFICARE
            lotto.save(update_fields=["stato", "aggiornato_il"])
            messages.error(request, "Caricamento non avviato: il servizio di elaborazione in background non risponde.")
        else:
            messages.info(request, f"Caricamento di {da_caricare} attestati avviato.")
        return redirect(torna)

    if azione == "elimina_lotto":
        if lotto.righe.filter(esito=R.CARICATO).exists():
            messages.error(request, "La lettura ha attestati già caricati: resta come traccia.")
            return redirect(torna)
        _audit(request, "attestati_cartella_elimina", {"lotto_id": lotto.pk, "cartella": lotto.cartella})
        lotto.delete()
        messages.success(request, "Lettura eliminata.")
        return redirect("anagrafica:formazione_attestati_cartella")

    messages.error(request, "Azione non riconosciuta.")
    return redirect(torna)

def _persona_gruppo(request, lotto, torna: str):
    """Un gruppo di «Persone non riconosciute»: ex dipendente nuovo, dipendente esistente o esterno."""
    from .models import AttestatiCartellaRiga as R
    from .services import attestati_cartella as svc

    ids = [int(x) for x in request.POST.getlist("gruppo_righe") if str(x).isdigit()]
    righe = list(lotto.righe.filter(pk__in=ids).exclude(esito=R.CARICATO))
    if not righe:
        messages.error(request, "Nessun file in questo gruppo.")
        return redirect(torna)
    scelta = request.POST.get("scelta") or ""

    if scelta == "esterno":
        for riga in righe:
            riga.esito, riga.nota, riga.modificata_a_mano = R.ESCLUSO, "Non è un dipendente (escluso a mano).", True
            riga.save()
        _audit(request, "attestati_cartella_esterno", {"lotto_id": lotto.pk, "righe": len(righe)})
        messages.success(request, f"{len(righe)} file esclusi: non sono di un dipendente.")
        return redirect(torna)

    if scelta == "dipendente":
        lid = _id_finale(request.POST.get("dipendente"))
        an = svc.Anagrafica()
        if not lid or lid not in an.persone:
            messages.error(request, "Scegli il dipendente dall'elenco.")
            return redirect(torna)
        etichetta = an.persone[lid].etichetta[:200]
    elif scelta == "ex":
        if not _helpers()._is_anagrafica_admin(request):
            messages.error(request, "Per aggiungere una persona in anagrafica serve l'amministrazione dell'anagrafica.")
            return redirect(torna)
        d = _data(request.POST.get("data_cessazione"))
        if d is None or d > timezone.localdate():
            messages.error(request, "Indica la data di cessazione (non nel futuro).")
            return redirect(torna)
        cognome, nome = request.POST.get("cognome") or "", request.POST.get("nome") or ""
        try:
            lid = svc.aggiungi_ex_dipendente(cognome, nome, d, request.user)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(torna)
        from core.naming import nome_completo, normalizza_parte

        etichetta = f"{nome_completo(normalizza_parte(nome), normalizza_parte(cognome))} (cessato)"[:200]
        _audit(request, "attestati_cartella_ex_dipendente",
               {"lotto_id": lotto.pk, "legacy_anagrafica_id": lid, "data_cessazione": d.isoformat(), "righe": len(righe)})
    else:
        messages.error(request, "Azione non riconosciuta.")
        return redirect(torna)

    for riga in righe:
        riga.legacy_anagrafica_id, riga.persona_nome = lid, etichetta
        riga.motivo_persona = "ex dipendente aggiunto da qui" if scelta == "ex" else "scelto a mano"
        riga.modificata_a_mano = True
        svc.valuta(riga)
        riga.save()
    messages.success(request, f"{etichetta}: {len(righe)} file assegnati e rivalutati.")
    return redirect(torna)


def _assegna(request, lotto, torna: str):
    """Assegna in blocco dipendente, corso, data e/o tipo ai file scelti; i campi vuoti non cambiano.

    Tipo diverso da «Attestato» (registro, nomina, altro): il file esce dal caricamento.
    Corso o data su un file che non era un attestato lo rendono un attestato, come nella
    correzione della singola riga.
    """
    from .models import AttestatiCartellaRiga as R
    from .models_formazione import TrainingCourse
    from .services import attestati_cartella as svc

    corso_id = _id_finale(request.POST.get("massa_corso"))
    corso = TrainingCourse.objects.filter(pk=corso_id, is_active=True).first() if corso_id else None
    d = _data(request.POST.get("massa_data"))
    if d and d > timezone.localdate():
        messages.error(request, "La data del corso non può essere nel futuro.")
        return redirect(torna)
    tipo = request.POST.get("massa_tipo") or ""
    if tipo not in dict(R.TIPI):
        tipo = ""
    persona = None
    if request.POST.get("massa_dipendente"):
        lid = _id_finale(request.POST.get("massa_dipendente"))
        an = svc.Anagrafica()
        persona = an.persone.get(lid) if lid else None
        if persona is None:
            messages.error(request, "Dipendente non trovato: sceglilo dall'elenco.")
            return redirect(torna)
    if request.POST.get("massa_corso") and corso is None:
        messages.error(request, "Corso non trovato: sceglilo dall'elenco.")
        return redirect(torna)
    if not (persona or corso or d or tipo):
        messages.error(request, "Indica almeno un dipendente, un corso, una data o un tipo da assegnare.")
        return redirect(torna)
    righe = list(_righe_scelte(request, lotto, torna).select_related("corso"))
    if not righe:
        messages.error(request, "Nessun file selezionato.")
        return redirect(torna)
    etichetta_tipo = dict(R.TIPI).get(tipo, "")
    for riga in righe:
        riga.modificata_a_mano = True
        if persona:
            riga.legacy_anagrafica_id, riga.persona_nome = persona.id, persona.etichetta[:200]
            riga.motivo_persona = "assegnato in blocco"
        if corso:
            riga.corso, riga.motivo_corso = corso, "assegnato in blocco"
        if d:
            riga.data_completamento, riga.motivo_data, riga.anno = d, "assegnata in blocco", d.year
        if tipo:
            riga.tipo_documento = tipo
        elif (persona or corso or d) and riga.tipo_documento != R.ATTESTATO:
            riga.tipo_documento = R.ATTESTATO
        if riga.tipo_documento != R.ATTESTATO:
            riga.esito, riga.record = R.ESCLUSO, None
            riga.nota = f"Non è un attestato ({etichetta_tipo.lower() or riga.get_tipo_documento_display().lower()}): indicato a mano."
        else:
            svc.valuta(riga)
        riga.save()
    _audit(request, "attestati_cartella_assegna", {
        "lotto_id": lotto.pk, "righe": len(righe), "corso_id": corso.pk if corso else None,
        "legacy_anagrafica_id": persona.id if persona else None,
        "data": d.isoformat() if d else None, "tipo": tipo or None,
        "tutti_filtro": request.POST.get("tutti_filtro") == "1"})
    cosa = ", ".join(x for x in (
        f"dipendente {persona.etichetta}" if persona else "", f"corso «{corso.titolo}»" if corso else "", f"data {d:%d/%m/%Y}" if d else "",
        f"tipo «{etichetta_tipo}»" if tipo else "") if x)
    messages.success(request, f"{len(righe)} file aggiornati: {cosa}.")
    return redirect(torna)
