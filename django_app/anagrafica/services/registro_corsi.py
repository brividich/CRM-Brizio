"""«Registro corsi» (14/12/2026): l'Excel del registro corsi contro il portale, e l'allineamento.

Il registro è l'Excel «Estrazioni Corsi» tenuto a mano: una riga per corso (codice, titolo, piano,
ore, luogo, docente, stato, data di inizio e di fine). HR TOOLS non si usa più: dove il registro e
il portale dicono cose diverse sullo stesso corso, vale il registro.

Come si abbina una riga del registro al portale
    * **edizione**: quella il cui codice è ``<codice corso>-AAAAMMGG`` (lo stesso abbinamento del
      Confronto HR TOOLS), non annullata. Se sono più d'una vale quella che inizia nel giorno del
      registro; se nemmeno così ne resta una sola, la riga va «a mano»;
    * **corso**: quello con lo stesso codice, non archiviato e con lo stesso titolo (a meno di
      maiuscole e punteggiatura). Se il titolo è un altro, nel portale quel codice è un altro corso:
      niente ore, titolo o piano, solo una riga «a mano».

Tre gruppi (:class:`RegistroCorsiRiga`)
    * ``AUTO`` — casi certi, li scrive «Applica»: docente mancante, corso esterno segnato in sede
      (edizione chiusa), fine diversa senza giornate né completamenti fuori dalle date del registro,
      edizione chiusa nel registro senza iscritti in attesa di esito, ore a zero o arrotondate all'intero nel portale;
    * ``SCELTA`` — si possono scrivere, ma decide chi guarda: solo le righe spuntate;
    * ``MANO`` — non si scrivono da qui (corso non trovato, edizione non certa, iscritti senza esito).

Prima di scrivere si salva una foto (``TrainingSnapshot`` tipo ``REGISTRO_CORSI``) delle edizioni e
dei corsi toccati; «Ripristina com'era» li riscrive. Ogni riga ricorda il valore di prima: se nel
frattempo è cambiato, la riga si salta. Niente viene creato né cancellato.
"""
from __future__ import annotations

import datetime as dt
import logging
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

TIPO_FOTO = "REGISTRO_CORSI"
COLONNE = ("CODICE CORSO", "DESCRIZIONE", "STATO CORSO", "DATA INIZIO", "DATA FINE")
STATI_CHIUSI_REGISTRO = ("CHIUSO", "EROGATO")
SENZA_DOCENTE = ("", "#N/A", "N/A", "-")
CAMPI_CORSO = ("ORE", "TITOLO", "PIANO")


def _t(v) -> str:
    return "" if v is None else str(v).strip()


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _t(v).lower()).strip()


def _data(v):
    if isinstance(v, dt.datetime):
        return v.date()
    return v if isinstance(v, dt.date) else None


def _ore(v):
    try:
        return Decimal(str(v).replace(",", ".")).quantize(Decimal("0.01")) if _t(v) else None
    except (InvalidOperation, ValueError):
        return None


def _g(d) -> str:
    return d.strftime("%d/%m/%Y") if d else "—"


def leggi(file) -> tuple[str, list[dict]]:
    """``(nome del foglio, righe)``: il foglio con le colonne del registro e più corsi dentro."""
    import openpyxl

    wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
    try:
        migliore: tuple[str, list[dict]] = ("", [])
        for ws in wb.worksheets:
            righe = ws.iter_rows(values_only=True)
            testa = [_t(h).upper() for h in (next(righe, None) or ())]
            if not all(c in testa for c in COLONNE):
                continue
            ix = {n: i for i, n in enumerate(testa) if n}
            piano = "PIANO FORMATIVO" if "PIANO FORMATIVO" in ix else "DESCRIZIONE ATTIVITA'"

            def cella(r, nome):
                i = ix.get(nome)
                return r[i] if i is not None and i < len(r) else None

            out = []
            for r in righe:
                cod, titolo = _t(cella(r, "CODICE CORSO")), _t(cella(r, "DESCRIZIONE"))
                if not cod or not titolo:
                    continue
                ini, fine = _data(cella(r, "DATA INIZIO")), _data(cella(r, "DATA FINE"))
                invertite = bool(ini and fine and fine < ini)
                if invertite:
                    ini, fine = fine, ini
                out.append({
                    "codice": cod[:40], "titolo": titolo[:300], "piano": _t(cella(r, piano))[:200],
                    "ore": _ore(cella(r, "ORE OBBLIGATORIE")), "tipo_luogo": _t(cella(r, "TIPO LUOGO")).upper(),
                    "docente": _t(cella(r, "DESCRIZIONE DOCENTE"))[:200], "stato": _t(cella(r, "STATO CORSO")).upper(),
                    "inizio": ini, "fine": fine, "invertite": invertite,
                })
            if len(out) > len(migliore[1]):
                migliore = (ws.title, out)
        if not migliore[1]:
            raise ValueError("nessun foglio con le colonne del registro corsi (" + ", ".join(COLONNE) + ")")
        return migliore
    finally:
        wb.close()


def _codice_edizione(codice_sessione: str) -> str:
    from .formazione_integrita import codice_edizione_hr

    return codice_edizione_hr(codice_sessione)


def differenze(righe: list[dict], oggi=None) -> tuple[list[dict], dict]:
    """Le differenze allineabili e i conteggi. Non scrive niente: è la prova a secco."""
    from ..models_formazione import (
        RegistroCorsiRiga as R,
        TrainingCourse,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingLesson,
        TrainingPlan,
        TrainingSession,
    )
    from .formazione_aula import STATI_APERTI

    oggi = oggi or timezone.localdate()
    codici = {r["codice"] for r in righe}
    corsi = {c.codice.strip(): c for c in TrainingCourse.objects.filter(codice__in=codici).select_related("piano")}
    piani = {}
    for pl in TrainingPlan.objects.filter(is_active=True).exclude(stato="ARCHIVIATO").order_by("pk"):
        piani.setdefault(_norm(pl.nome), pl)
    edizioni = defaultdict(list)
    for s in TrainingSession.objects.exclude(stato="ANNULLATA").select_related("corso").order_by("data_inizio", "pk"):
        cod = _codice_edizione(s.codice_sessione)
        if cod in codici:
            edizioni[cod].append(s)
    sids = [s.pk for v in edizioni.values() for s in v]
    aperti = Counter(TrainingEnrollment.objects.filter(sessione_id__in=sids, stato__in=STATI_APERTI)
                     .values_list("sessione_id", flat=True))
    date_dentro = defaultdict(list)  # giornate e completamenti validi dell'edizione
    for sid, d in TrainingLesson.objects.filter(sessione_id__in=sids).values_list("sessione_id", "data"):
        date_dentro[sid].append(("giornata", d))
    for sid, d in TrainingEmployeeRecord.objects.filter(sessione_id__in=sids).values_list("sessione_id", "data_completamento"):
        date_dentro[sid].append(("completamento", d))

    out: list[dict] = []
    conta = Counter()

    def riga(r, campo, gruppo, prima, dopo, *, vp=None, vd=None, nota="", s=None, c=None):
        corso = c or (s.corso if s is not None else None)
        out.append({
            "codice": r["codice"], "corso_titolo": r["titolo"], "campo": campo, "gruppo": gruppo,
            "corso_id_portale": corso.pk if corso else None, "sessione_id_portale": s.pk if s else None,
            "codice_sessione": s.codice_sessione if s else "", "prima": _t(prima)[:300], "dopo": _t(dopo)[:300],
            "valori": {"prima": vp, "dopo": vd, "su": "sessione" if s is not None and campo not in CAMPI_CORSO else "corso"},
            "nota": nota[:300],
        })

    for r in righe:
        conta["corsi"] += 1
        n_prima = len(out)
        vive = edizioni.get(r["codice"], [])
        corso = corsi.get(r["codice"])
        if not vive and corso is None:
            riga(r, "ABBINAMENTO", R.MANO, "", f"{_g(r['inizio'])} – {_g(r['fine'])}",
                 nota="Codice non presente nel portale: forse il corso è registrato con un altro numero.")
            continue

        # ── Corso: ore, titolo, piano ────────────────────────────────────────
        if corso is not None and corso.stato != "ARCHIVIATO":
            if _norm(corso.titolo) != _norm(r["titolo"]):
                riga(r, "TITOLO", R.MANO, corso.titolo, r["titolo"], c=corso,
                     nota="Titolo diverso: nel portale questo codice potrebbe essere un altro corso. Ore e piano non confrontati.")
            else:
                if corso.titolo.strip() != r["titolo"]:
                    riga(r, "TITOLO", R.SCELTA, corso.titolo, r["titolo"], vp=corso.titolo, vd=r["titolo"], c=corso,
                         nota="Cambiano solo maiuscole o punteggiatura.")
                ore_p = Decimal(corso.durata_ore_teorica or 0).quantize(Decimal("0.01"))
                if r["ore"] and r["ore"] != ore_p:
                    # Certo solo se il registro è più preciso: nel portale zero, oppure ore intere arrotondate.
                    certo = ore_p == 0 or (ore_p == ore_p.to_integral_value() and abs(r["ore"] - ore_p) < 1)
                    riga(r, "ORE", R.AUTO if certo else R.SCELTA, f"{ore_p:f}", f"{r['ore']:f}", vp=str(ore_p), vd=str(r["ore"]),
                         c=corso, nota="" if certo else "Ore diverse: controlla quale vale.")
                if r["piano"] and _norm(corso.piano.nome) != _norm(r["piano"]):
                    pl = piani.get(_norm(r["piano"]))
                    if pl is not None:
                        riga(r, "PIANO", R.SCELTA, corso.piano.nome, pl.nome, vp=corso.piano_id, vd=pl.pk, c=corso)
                    else:
                        riga(r, "PIANO", R.MANO, corso.piano.nome, r["piano"], c=corso,
                             nota="Nel portale non c'è un piano formativo con questo nome.")

        # ── Edizione ─────────────────────────────────────────────────────────
        if not vive:
            conta["senza_edizione"] += 1
            if len(out) == n_prima:
                conta["uguali"] += 1
            continue
        if len(vive) == 1:
            s = vive[0]
        else:
            stesse = [x for x in vive if r["inizio"] and x.data_inizio == r["inizio"]]
            s = stesse[0] if len(stesse) == 1 else None
        if s is None:
            riga(r, "ABBINAMENTO", R.MANO, "; ".join(f"{_g(x.data_inizio)} – {_g(x.data_fine)}" for x in vive[:5]),
                 f"{_g(r['inizio'])} – {_g(r['fine'])}", c=vive[0].corso,
                 nota=f"{len(vive)} edizioni con questo codice: quale sia quella del registro non è certo.")
            continue
        conta["abbinate"] += 1

        doc = r["docente"] if r["docente"].upper() not in SENZA_DOCENTE else ""
        if doc:
            ha = s.docente_nome.strip()
            if not ha and not s.docente_id and not s.docente_ente_id:
                riga(r, "DOCENTE", R.AUTO, "", doc, vp="", vd=doc, s=s)
            elif ha and _norm(ha) != _norm(doc):
                riga(r, "DOCENTE", R.SCELTA, ha, doc, vp=s.docente_nome, vd=doc, s=s)

        if r["tipo_luogo"] == "ESTERNO" and s.modalita == "IN_SEDE":
            chiusa = s.stato == "COMPLETATA"
            riga(r, "LUOGO", R.AUTO if chiusa else R.SCELTA, s.get_modalita_display(), "Presso ente esterno",
                 vp="IN_SEDE", vd="ESTERNO", s=s, nota="" if chiusa else "Edizione ancora aperta: cambia come si registra l'esito.")
        elif r["tipo_luogo"] == "INTERNO" and s.modalita == "ESTERNO":
            riga(r, "LUOGO", R.SCELTA, s.get_modalita_display(), "In aula, in azienda", vp="ESTERNO", vd="IN_SEDE", s=s)

        if r["inizio"] and s.data_inizio != r["inizio"]:
            riga(r, "INIZIO", R.MANO, _g(s.data_inizio), _g(r["inizio"]), s=s,
                 nota="Inizio diverso: correggilo dalla pagina dell'edizione (cambia anche il codice dell'edizione).")
        fine_nuova = s.data_fine
        if r["inizio"] and r["fine"] and s.data_inizio == r["inizio"] and s.data_fine != r["fine"]:
            fuori = Counter(k for k, d in date_dentro.get(s.pk, []) if d and not (r["inizio"] <= d <= r["fine"]))
            vp, vd = s.data_fine.isoformat(), r["fine"].isoformat()
            if fuori:
                riga(r, "FINE", R.SCELTA, _g(s.data_fine), _g(r["fine"]), vp=vp, vd=vd, s=s,
                     nota="Fuori dalle date del registro: " + ", ".join(
                         f"{n} {k if n == 1 else {'giornata': 'giornate', 'completamento': 'completamenti'}[k]}"
                         for k, n in sorted(fuori.items())) + ". Se applichi restano dove sono.")
            elif r["fine"] > oggi and s.stato == "COMPLETATA":
                riga(r, "FINE", R.SCELTA, _g(s.data_fine), _g(r["fine"]), vp=vp, vd=vd, s=s,
                     nota="Nel registro la fine è nel futuro, ma l'edizione è già chiusa.")
            else:
                riga(r, "FINE", R.AUTO, _g(s.data_fine), _g(r["fine"]), vp=vp, vd=vd, s=s,
                     nota="Nel registro inizio e fine erano invertiti." if r["invertite"] else "")
                fine_nuova = r["fine"]

        if r["stato"] in STATI_CHIUSI_REGISTRO and s.stato in ("PIANIFICATA", "IN_CORSO"):
            n = aperti.get(s.pk, 0)
            if n:
                riga(r, "STATO", R.MANO, s.get_stato_display(), "Completata", s=s,
                     nota=f"{n} iscritti senza esito: chiudi l'edizione dalla sua pagina, così registri gli esiti.")
            elif fine_nuova > oggi:
                riga(r, "STATO", R.MANO, s.get_stato_display(), "Completata", s=s,
                     nota="Nel registro è chiusa, ma la data di fine è nel futuro.")
            else:
                riga(r, "STATO", R.AUTO, s.get_stato_display(), "Completata", vp=s.stato, vd="COMPLETATA", s=s)
        if len(out) == n_prima:
            conta["uguali"] += 1

    conteggi = {k: conta.get(k, 0) for k in ("corsi", "abbinate", "uguali", "senza_edizione")}
    conteggi["gruppi"] = dict(Counter(x["gruppo"] for x in out))
    conteggi["campi"] = {g: dict(Counter(x["campo"] for x in out if x["gruppo"] == g)) for g in (R.AUTO, R.SCELTA, R.MANO)}
    return out, conteggi


def analizza(file, *, user=None, nome_file: str = ""):
    """Legge il registro e salva il confronto. Sul portale non cambia niente."""
    from ..models_formazione import RegistroCorsiConfronto, RegistroCorsiRiga as R

    foglio, righe = leggi(file)
    diff, conteggi = differenze(righe)
    with transaction.atomic():
        conf = RegistroCorsiConfronto.objects.create(
            caricato_da=user if getattr(user, "pk", None) else None, nome_file=nome_file[:255], foglio=foglio[:120],
            righe_totali=len(righe), conteggi=conteggi)
        R.objects.bulk_create([R(confronto=conf, **d) for d in diff], batch_size=200)
    return conf


def prova(conf) -> dict:
    """Cosa farà «Applica»: le righe certe non ancora scritte, per campo."""
    from ..models_formazione import RegistroCorsiRiga as R

    etichette = dict(R.CAMPI)
    auto = list(conf.righe.filter(gruppo=R.AUTO, applicata_il__isnull=True)
                .values_list("campo", "sessione_id_portale", "corso_id_portale"))
    conta = Counter(c for c, _, _ in auto)
    per_campo = [(etichette[c], conta[c]) for c, _ in R.CAMPI if conta.get(c)]
    return {
        "per_campo": per_campo, "totale": len(auto),
        "edizioni": len({s for c, s, _ in auto if c not in CAMPI_CORSO and s}),
        "corsi": len({k for c, _, k in auto if c in CAMPI_CORSO and k}),
        "scelta": conf.righe.filter(gruppo=R.SCELTA, applicata_il__isnull=True).count(),
        "mano": conf.righe.filter(gruppo=R.MANO).count(),
        "applicate": conf.righe.filter(applicata_il__isnull=False).count(),
    }


def _ancora_certa(x, s, oggi) -> bool:
    """Per le righe certe: le condizioni di :func:`differenze` valgono ancora adesso?"""
    from ..models_formazione import TrainingEmployeeRecord, TrainingEnrollment, TrainingLesson
    from .formazione_aula import STATI_APERTI

    if x.campo == "FINE":
        fine = dt.date.fromisoformat(x.valori["dopo"])
        date = list(TrainingLesson.objects.filter(sessione_id=s.pk).values_list("data", flat=True)) + list(
            TrainingEmployeeRecord.objects.filter(sessione_id=s.pk).values_list("data_completamento", flat=True))
        return not any(d and not (s.data_inizio <= d <= fine) for d in date)
    if x.campo == "STATO":
        return s.data_fine <= oggi and not TrainingEnrollment.objects.filter(sessione_id=s.pk, stato__in=STATI_APERTI).exists()
    if x.campo == "DOCENTE":
        return not s.docente_id and not s.docente_ente_id
    return True


def applica(conf, user, *, righe_scelte=None) -> dict:
    """Scrive le righe certe, oppure (``righe_scelte`` = id) le righe «a scelta» spuntate. Foto prima."""
    from ..models_formazione import RegistroCorsiRiga as R, TrainingCourse, TrainingSession
    from . import formazione_foto

    if righe_scelte is None:
        qs = conf.righe.filter(gruppo=R.AUTO, applicata_il__isnull=True)
    else:
        qs = conf.righe.filter(gruppo=R.SCELTA, applicata_il__isnull=True, pk__in=list(righe_scelte))
    # L'ordine conta: la fine prima dello stato (lo stato guarda la data di fine).
    ordine = {"FINE": 0, "STATO": 1}
    righe = sorted(qs, key=lambda x: (ordine.get(x.campo, 0), x.pk))
    if not righe:
        raise ValueError("Niente da applicare.")
    oggi, adesso, giro = timezone.localdate(), timezone.now(), formazione_foto.nuovo_giro()
    esito = {"scritte": 0, "saltate": 0, "edizioni": 0, "corsi": 0}
    with transaction.atomic():
        sessioni = {s.pk: s for s in TrainingSession.objects.select_for_update().filter(
            pk__in=[x.sessione_id_portale for x in righe if x.valori.get("su") == "sessione" and x.sessione_id_portale])}
        corsi = {c.pk: c for c in TrainingCourse.objects.select_for_update().filter(
            pk__in=[x.corso_id_portale for x in righe if x.valori.get("su") == "corso" and x.corso_id_portale])}
        formazione_foto.crea_foto(TIPO_FOTO, list(sessioni.values()) + list(corsi.values()), user=user, giro=giro,
                                  etichetta=f"Registro corsi: {len(sessioni)} edizioni e {len(corsi)} corsi prima dell'allineamento")
        toccati_s, toccati_c = defaultdict(set), defaultdict(set)
        fatte = []
        for x in righe:
            vp, vd = x.valori.get("prima"), x.valori.get("dopo")
            if x.valori.get("su") == "sessione":
                s = sessioni.get(x.sessione_id_portale)
                campo = {"DOCENTE": "docente_nome", "LUOGO": "modalita", "FINE": "data_fine", "STATO": "stato"}.get(x.campo)
                if s is None or campo is None:
                    esito["saltate"] += 1
                    continue
                ora = getattr(s, campo)
                ora = ora.isoformat() if isinstance(ora, dt.date) else ora
                if _t(ora) != _t(vp) or (x.gruppo == R.AUTO and not _ancora_certa(x, s, oggi)):
                    esito["saltate"] += 1  # cambiata nel frattempo: non è più il caso descritto dalla riga
                    continue
                setattr(s, campo, dt.date.fromisoformat(vd) if campo == "data_fine" else vd)
                toccati_s[s.pk].add(campo)
            else:
                c = corsi.get(x.corso_id_portale)
                campo = {"ORE": "durata_ore_teorica", "TITOLO": "titolo", "PIANO": "piano_id"}.get(x.campo)
                if c is None or campo is None:
                    esito["saltate"] += 1
                    continue
                ora = getattr(c, campo)
                uguale = (Decimal(ora or 0) == Decimal(vp)) if campo == "durata_ore_teorica" else (ora == vp)
                if not uguale:
                    esito["saltate"] += 1
                    continue
                setattr(c, campo, Decimal(vd) if campo == "durata_ore_teorica" else vd)
                toccati_c[c.pk].add(campo)
            fatte.append(x.pk)
        for pk, campi in toccati_s.items():
            sessioni[pk].save(update_fields=sorted(campi) + ["updated_at"])
        for pk, campi in toccati_c.items():
            corsi[pk].save(update_fields=sorted(campi) + ["updated_at"])
        R.objects.filter(pk__in=fatte).update(applicata_il=adesso, giro=giro)
        esito.update(scritte=len(fatte), edizioni=len(toccati_s), corsi=len(toccati_c))
        conf.applicato_il, conf.applicato_da = adesso, user if getattr(user, "pk", None) else None
        conf.save(update_fields=["applicato_il", "applicato_da"])
    return esito


def ripristina(conf, user) -> dict:
    """Riporta edizioni e corsi com'erano prima di ogni «Applica» di questo confronto."""
    from ..models_formazione import TrainingSnapshot
    from . import formazione_foto

    giri = set(conf.righe.exclude(giro="").values_list("giro", flat=True))
    ids = list(TrainingSnapshot.objects.filter(tipo=TIPO_FOTO, giro__in=giri, ripristinato_il__isnull=True)
               .values_list("pk", flat=True))
    if not ids:
        raise ValueError("Niente da ripristinare.")
    esito = formazione_foto.ripristina(ids, user)
    conf.righe.exclude(giro="").update(applicata_il=None, giro="")
    conf.applicato_il, conf.applicato_da = None, None
    conf.save(update_fields=["applicato_il", "applicato_da"])
    return esito
