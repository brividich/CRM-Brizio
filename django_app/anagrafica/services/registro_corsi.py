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

Codici (``CODICE``)
    Il registro dà un numero nuovo a ogni ripetizione di un corso; il portale la tiene come edizione
    del corso che c'era già. Per un codice del registro che il portale non conosce si cerca l'edizione
    libera di un corso con lo stesso titolo che inizia nello stesso giorno (oppure finisce lo stesso
    giorno e inizia entro una settimana): se è una sola, prende il numero del registro come codice
    edizione. Se quel corso ha solo quell'edizione e il suo codice non è nel registro con quel titolo,
    è il corso ad avere il numero sbagliato: cambia codice il corso. Il vecchio codice resta in
    ``codice_precedente`` («ex 26054»). Il contatore dei codici corso si porta al numero più alto del
    registro per l'anno in corso.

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
    """«26043-20260807», «26079-26E1», «575-E1» → il codice del corso nel registro."""
    return re.sub(r"-(\d{8}(-\d+)?|(\d{2})?E\d+)$", "", (codice_sessione or "").strip())


def _stesso_corso(a, b) -> bool:
    """Stesso titolo a meno di maiuscole e punteggiatura, o uno dentro l'altro (titolo accorciato)."""
    na, nb = _norm(a), _norm(b)
    return bool(na) and (na == nb or (min(len(na), len(nb)) >= 15 and (na in nb or nb in na)))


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

    from ..models_formazione import TrainingCourseCodeCounter

    oggi = oggi or timezone.localdate()
    codici = {r["codice"] for r in righe}
    registro = {r["codice"]: r for r in righe}
    tutti_corsi = list(TrainingCourse.objects.select_related("piano"))
    corsi = {c.codice.strip(): c for c in tutti_corsi if c.codice.strip() in codici}
    codice_di_corso = {c.codice.strip(): c.pk for c in tutti_corsi}
    per_titolo = defaultdict(list)
    for c in tutti_corsi:
        if c.stato != "ARCHIVIATO":
            per_titolo[_norm(c.titolo)].append(c)
    piani = {}
    for pl in TrainingPlan.objects.filter(is_active=True).exclude(stato="ARCHIVIATO").order_by("pk"):
        piani.setdefault(_norm(pl.nome), pl)
    edizioni, per_corso = defaultdict(list), defaultdict(list)
    for s in TrainingSession.objects.exclude(stato="ANNULLATA").select_related("corso").order_by("data_inizio", "pk"):
        per_corso[s.corso_id].append(s)
        cod = _codice_edizione(s.codice_sessione)
        if cod in codici:
            edizioni[cod].append(s)
    codici_edizione = set(TrainingSession.objects.values_list("codice_sessione", flat=True))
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

    def abbina(r, tolte=()):
        """``(corso, edizioni vive, edizione scelta, corso in collisione)`` per una riga del registro."""
        corso = corsi.get(r["codice"])
        vive = [x for x in edizioni.get(r["codice"], []) if x.pk not in tolte]
        collisione = None
        if corso is not None and corso.stato != "ARCHIVIATO" and not _stesso_corso(corso.titolo, r["titolo"]):
            # Nel portale questo codice è un altro corso: né lui né le sue edizioni sono la riga del registro.
            collisione, vive, corso = corso, [x for x in vive if x.corso_id != corso.pk], None
        if len(vive) == 1:
            s = vive[0]
        else:
            stesse = [x for x in vive if r["inizio"] and x.data_inizio == r["inizio"]]
            s = stesse[0] if len(stesse) == 1 else None
        return corso, vive, s, collisione

    # ── Codici: le edizioni già «prese» dal loro codice, poi i candidati per i codici sconosciuti ──
    prese: set[int] = set()
    for r in righe:
        _, vive, s, _ = abbina(r)
        if s is not None:
            if r["inizio"] and s.data_inizio == r["inizio"]:
                prese.add(s.pk)          # stessa data: è proprio lei
        else:
            prese.update(x.pk for x in vive)  # più edizioni, nessuna certa: non si toccano
    rinumera_ed: dict[int, tuple] = {}     # edizione → (codice registro, nuovo codice edizione)
    rinumera_corso: dict[int, tuple] = {}  # corso → (codice registro, edizione, nuovo codice edizione)
    sistemati: set[str] = set()
    for passata, r in [(p, r) for p in (1, 2) for r in righe]:
        corso, vive, s, _ = abbina(r)
        if vive or corso is not None or not r["inizio"] or r["codice"] in sistemati:
            continue
        libere = [x for c in per_titolo.get(_norm(r["titolo"]), []) for x in per_corso.get(c.pk, []) if x.pk not in prese]
        if passata == 1:
            scelte = [x for x in libere if x.data_inizio == r["inizio"]]
        else:
            scelte = [x for x in libere if r["fine"] and x.data_fine == r["fine"]
                      and abs((x.data_inizio - r["inizio"]).days) <= 7]
        if len(scelte) != 1:
            continue
        sistemati.add(r["codice"])
        x, c = scelte[0], scelte[0].corso
        nel_registro = registro.get(c.codice.strip())
        legittimo = nel_registro is not None and _stesso_corso(nel_registro["titolo"], c.titolo)
        if not legittimo and len(per_corso.get(c.pk, [])) == 1 and c.pk not in rinumera_corso:
            vecchio = c.codice.strip()
            nuovo = (r["codice"] + x.codice_sessione[len(vecchio):]) if x.codice_sessione.startswith(vecchio + "-") else x.codice_sessione
            rinumera_corso[c.pk] = (r["codice"], x, nuovo[:40])
        else:
            base = f"{r['codice']}-{x.data_inizio:%Y%m%d}"[:36]
            nuovo, n = base, 0
            while nuovo in codici_edizione or any(v[1] == nuovo for v in rinumera_ed.values()):
                n += 1
                nuovo = f"{base}-{n}"
            rinumera_ed[x.pk] = (r["codice"], nuovo)
        prese.add(x.pk)
    # Un corso prende il codice del registro solo se quel codice è libero o si libera nello stesso giro.
    tolto = True
    while tolto:
        tolto = False
        for pk, (cod, _x, _n) in list(rinumera_corso.items()):
            occupante = codice_di_corso.get(cod)
            if occupante is not None and occupante not in rinumera_corso:
                del rinumera_corso[pk]
                tolto = True
    per_codice_ed = {v[0]: pk for pk, v in rinumera_ed.items()}
    per_codice_corso = {v[0]: pk for pk, v in rinumera_corso.items()}
    spostate = set(rinumera_ed) | {v[1].pk for v in rinumera_corso.values()}
    per_pk = {x.pk: x for v in per_corso.values() for x in v}

    def riga(r, campo, gruppo, prima, dopo, *, vp=None, vd=None, nota="", s=None, c=None, su=None, extra=None):
        corso = c or (s.corso if s is not None else None)
        out.append({
            "codice": r["codice"], "corso_titolo": r["titolo"], "campo": campo, "gruppo": gruppo,
            "corso_id_portale": corso.pk if corso else None, "sessione_id_portale": s.pk if s else None,
            "codice_sessione": s.codice_sessione if s else "", "prima": _t(prima)[:300], "dopo": _t(dopo)[:300],
            "valori": {"prima": vp, "dopo": vd, **(extra or {}),
                       "su": su or ("sessione" if s is not None and campo not in CAMPI_CORSO else "corso")},
            "nota": nota[:300],
        })

    for r in righe:
        conta["corsi"] += 1
        n_prima = len(out)
        # Le edizioni che passano a un altro codice del registro non sono più di questa riga.
        corso, vive, s, collisione = abbina(r, tolte=spostate)
        if r["codice"] in per_codice_ed:
            x = per_pk[per_codice_ed[r["codice"]]]
            nuovo = rinumera_ed[x.pk][1]
            riga(r, "CODICE", R.AUTO, x.codice_sessione, nuovo, vp=x.codice_sessione, vd=nuovo, s=x, su="sessione",
                 nota=f"Nel registro questa ripetizione ha un numero suo. Il corso resta {x.corso.codice}.")
            continue
        if r["codice"] in per_codice_corso:
            c = next(k for k in tutti_corsi if k.pk == per_codice_corso[r["codice"]])
            _cod, x, nuovo = rinumera_corso[c.pk]
            riga(r, "CODICE", R.AUTO, f"{c.codice} · edizione {x.codice_sessione}", f"{r['codice']} · edizione {nuovo}",
                 vp=c.codice, vd=r["codice"], c=c, su="corso", extra={"edizioni": [[x.pk, x.codice_sessione, nuovo]]},
                 nota="Il corso prende il numero del registro."
                      + ("" if x.data_inizio == r["inizio"] else f" Inizio nel portale {_g(x.data_inizio)}, nel registro {_g(r['inizio'])}."))
            continue
        if not vive and corso is None:
            if collisione is not None:
                riga(r, "TITOLO", R.MANO, collisione.titolo, r["titolo"], c=collisione,
                     nota="Titolo diverso: nel portale questo codice è un altro corso. Ore e piano non confrontati.")
            else:
                riga(r, "ABBINAMENTO", R.MANO, "", f"{_g(r['inizio'])} – {_g(r['fine'])}",
                     nota="Codice non presente nel portale: forse il corso è registrato con un altro numero.")
            continue

        # ── Corso: ore, titolo, piano ────────────────────────────────────────
        if corso is not None and corso.stato != "ARCHIVIATO":
            if corso.titolo.strip() != r["titolo"]:
                riga(r, "TITOLO", R.SCELTA, corso.titolo, r["titolo"], vp=corso.titolo, vd=r["titolo"], c=corso,
                     nota="Cambiano solo maiuscole o punteggiatura." if _norm(corso.titolo) == _norm(r["titolo"])
                     else "Nel registro il titolo è più lungo o più corto.")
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
    # Contatore dei codici corso: non deve restare indietro rispetto al registro dell'anno in corso.
    yy = f"{oggi.year % 100:02d}"
    numeri = [int(c[2:]) for c in codici if re.fullmatch(yy + r"\d{3}", c)]
    ultimo = TrainingCourseCodeCounter.objects.filter(anno=oggi.year).values_list("ultimo", flat=True).first() or 0
    if numeri and max(numeri) > ultimo:
        conteggi["contatore"] = {"anno": oggi.year, "da": ultimo, "a": max(numeri)}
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
                .values_list("campo", "sessione_id_portale", "corso_id_portale", "valori"))
    conta = Counter(c for c, *_ in auto)
    per_campo = [(etichette[c], conta[c]) for c, _ in R.CAMPI if conta.get(c)]
    return {
        "per_campo": per_campo, "totale": len(auto), "contatore": _contatore_da_portare(conf),
        "edizioni": len({s for _, s, _, v in auto if (v or {}).get("su") == "sessione" and s}
                        | {e[0] for _, _, _, v in auto for e in (v or {}).get("edizioni", [])}),
        "corsi": len({k for _, _, k, v in auto if (v or {}).get("su") == "corso" and k}),
        "scelta": conf.righe.filter(gruppo=R.SCELTA, applicata_il__isnull=True).count(),
        "mano": conf.righe.filter(gruppo=R.MANO).count(),
        "applicate": conf.righe.filter(applicata_il__isnull=False).count(),
    }


def _contatore_da_portare(conf):
    """``{"anno", "da", "a"}`` se il contatore dei codici corso è ancora più indietro del registro."""
    from ..models_formazione import TrainingCourseCodeCounter

    c = (conf.conteggi or {}).get("contatore")
    if not c:
        return None
    ora = TrainingCourseCodeCounter.objects.filter(anno=c["anno"]).values_list("ultimo", flat=True).first() or 0
    return {"anno": c["anno"], "da": ora, "a": c["a"]} if ora < c["a"] else None


def _rinumera(x, sessioni, corsi) -> str:
    """Scrive una riga ``CODICE``. ``"fatta"``, ``"saltata"`` oppure ``"aspetta"`` (il codice è ancora di
    un altro corso che in questo stesso giro lo sta lasciando)."""
    from ..models_formazione import TrainingCourse, TrainingEmployeeRecord, TrainingSession

    vp, vd = x.valori.get("prima"), x.valori.get("dopo")

    def edizione(s, vecchio, nuovo) -> bool:
        if s is None or s.codice_sessione != vecchio or vecchio == nuovo:
            return s is not None and vecchio == nuovo
        if TrainingSession.objects.filter(codice_sessione=nuovo).exclude(pk=s.pk).exists():
            return False
        s.codice_precedente = s.codice_precedente or vecchio
        s.codice_sessione = nuovo
        s.save(update_fields=["codice_sessione", "codice_precedente", "updated_at"])
        return True

    if x.valori.get("su") == "sessione":
        return "fatta" if edizione(sessioni.get(x.sessione_id_portale), vp, vd) else "saltata"
    c = corsi.get(x.corso_id_portale)
    if c is None or c.codice != vp:
        return "saltata"
    if TrainingCourse.objects.filter(codice=vd).exclude(pk=c.pk).exists():
        return "aspetta"
    c.codice_precedente = c.codice_precedente or vp
    c.codice = vd
    c.save(update_fields=["codice", "codice_precedente", "updated_at"])
    # Il codice congelato sui completamenti è quello che stampa l'attestato: segue il corso.
    TrainingEmployeeRecord._base_manager.filter(corso_id=c.pk, course_code_snapshot=vp).update(course_code_snapshot=vd)
    for pk, vecchio, nuovo in x.valori.get("edizioni", []):
        edizione(sessioni.get(pk), vecchio, nuovo)
    return "fatta"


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
    contatore = _contatore_da_portare(conf) if righe_scelte is None else None
    if not righe and not contatore:
        raise ValueError("Niente da applicare.")
    oggi, adesso, giro = timezone.localdate(), timezone.now(), formazione_foto.nuovo_giro()
    esito = {"scritte": 0, "saltate": 0, "edizioni": 0, "corsi": 0}
    with transaction.atomic():
        sessioni = {s.pk: s for s in TrainingSession.objects.select_for_update().filter(
            pk__in=[x.sessione_id_portale for x in righe if x.valori.get("su") == "sessione" and x.sessione_id_portale]
            + [e[0] for x in righe for e in x.valori.get("edizioni", [])])}
        corsi = {c.pk: c for c in TrainingCourse.objects.select_for_update().filter(
            pk__in=[x.corso_id_portale for x in righe if x.valori.get("su") == "corso" and x.corso_id_portale])}
        if righe:
            formazione_foto.crea_foto(TIPO_FOTO, list(sessioni.values()) + list(corsi.values()), user=user, giro=giro,
                                      etichetta=f"Registro corsi: {len(sessioni)} edizioni e {len(corsi)} corsi prima dell'allineamento")
        toccati_s, toccati_c = defaultdict(set), defaultdict(set)
        fatte = []
        codici_da_fare = [x for x in righe if x.campo == "CODICE"]
        for x in righe:
            if x.campo == "CODICE":
                continue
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
        # I codici per ultimi, a giri: un corso può prendere il codice che un altro lascia nello stesso lancio.
        avanti = True
        while codici_da_fare and avanti:
            avanti = False
            for x in list(codici_da_fare):
                come = _rinumera(x, sessioni, corsi)
                if come == "aspetta":
                    continue
                codici_da_fare.remove(x)
                avanti = True
                if come == "fatta":
                    fatte.append(x.pk)
                    if x.valori.get("su") == "sessione":
                        toccati_s[x.sessione_id_portale].add("codice_sessione")
                    else:
                        toccati_c[x.corso_id_portale].add("codice")
                        for e in x.valori.get("edizioni", []):
                            toccati_s[e[0]].add("codice_sessione")
                else:
                    esito["saltate"] += 1
        esito["saltate"] += len(codici_da_fare)  # codice ancora occupato da un altro corso
        if contatore:
            from ..models_formazione import TrainingCourseCodeCounter

            riga_c, _ = TrainingCourseCodeCounter.objects.get_or_create(anno=contatore["anno"])
            if riga_c.ultimo < contatore["a"]:
                riga_c.ultimo = contatore["a"]
                riga_c.save(update_fields=["ultimo"])
                esito["contatore"] = contatore["a"]
        R.objects.filter(pk__in=fatte).update(applicata_il=adesso, giro=giro)
        esito.update(scritte=len(fatte), edizioni=len(toccati_s), corsi=len(toccati_c))
        conf.applicato_il, conf.applicato_da = adesso, user if getattr(user, "pk", None) else None
        conf.save(update_fields=["applicato_il", "applicato_da"])
    return esito


def ripristina(conf, user) -> dict:
    """Riporta edizioni e corsi com'erano prima di ogni «Applica» di questo confronto.

    I codici cambiati si liberano prima (un nome provvisorio), così due corsi che si erano scambiati il
    numero tornano ai loro senza urtare il vincolo di unicità. Il contatore dei codici corso non torna indietro."""
    from ..models_formazione import (RegistroCorsiRiga as R, TrainingCourse, TrainingEmployeeRecord, TrainingSession,
                                     TrainingSnapshot)
    from . import formazione_foto

    giri = set(conf.righe.exclude(giro="").values_list("giro", flat=True))
    ids = list(TrainingSnapshot.objects.filter(tipo=TIPO_FOTO, giro__in=giri, ripristinato_il__isnull=True)
               .values_list("pk", flat=True))
    if not ids:
        raise ValueError("Niente da ripristinare.")
    with transaction.atomic():
        for x in conf.righe.filter(campo="CODICE").exclude(giro=""):
            if x.valori.get("su") == "corso":
                TrainingCourse.objects.filter(pk=x.corso_id_portale, codice=x.valori.get("dopo")).update(
                    codice=f"~rc{x.corso_id_portale}")
                TrainingEmployeeRecord._base_manager.filter(
                    corso_id=x.corso_id_portale, course_code_snapshot=x.valori.get("dopo")
                ).update(course_code_snapshot=x.valori.get("prima"))
                for pk, _vecchio, nuovo in x.valori.get("edizioni", []):
                    TrainingSession.objects.filter(pk=pk, codice_sessione=nuovo).update(codice_sessione=f"~rc{pk}")
            else:
                TrainingSession.objects.filter(pk=x.sessione_id_portale, codice_sessione=x.valori.get("dopo")).update(
                    codice_sessione=f"~rc{x.sessione_id_portale}")
        esito = formazione_foto.ripristina(ids, user)
        # Il ripristino può tirarsi dietro foto più recenti delle stesse righe (altri confronti): anche quelle tornano «da fare».
        giri_fatti = set(TrainingSnapshot.objects.filter(pk__in=esito.get("ids", [])).values_list("giro", flat=True)) | giri
        toccati = set(R.objects.filter(giro__in=giri_fatti).values_list("confronto_id", flat=True))
        R.objects.filter(giro__in=giri_fatti).update(applicata_il=None, giro="")
        from ..models_formazione import RegistroCorsiConfronto

        RegistroCorsiConfronto.objects.filter(pk__in=toccati | {conf.pk}).update(applicato_il=None, applicato_da=None)
    return esito
