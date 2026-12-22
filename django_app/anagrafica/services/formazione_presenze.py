"""Scrittura delle presenze di una giornata a partire dalle firme rilevate.

Esiste per una ragione sola: **una sola strada di scrittura**.

Le firme di una giornata possono arrivare da due parti — la pagina di conferma
compilata da una persona, e la cartella di acquisizione dove la fotocopiatrice
deposita le scansioni. Se ciascuna si scrivesse le presenze per conto proprio,
prima o poi le due divergerebbero: una ricalcola le ore e l'altra no, una marca
il metodo di firma e l'altra se lo dimentica. Sarebbero due verità sullo stesso
fatto, e in audit una delle due sarebbe sbagliata.

Qui invece si passa un dizionario `{id_persona: (ingresso, uscita)}` e la
scrittura è quella, identica, da qualunque parte arrivi.

Chi non compare nel dizionario, o compare senza nessuna firma, **non viene
toccato**: l'assenza di una firma non è la prova di un'assenza, e sovrascrivere
una presenza già registrata a mano sarebbe un danno.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


def applica_firme_lezione(lezione, firme: dict, *, utente=None, metodo: str = "UPLOAD",
                          sostituisci: bool = False) -> EsitoPresenze:
    """Registra sulla giornata le firme lette dal foglio.

    `firme` è `{legacy_anagrafica_id: (firma_ingresso, firma_uscita)}`.
    Presenza nuova: `PRESENTE` con entrambe le firme, `PARZIALE` con una sola.

    Presenza già registrata: il foglio **aggiunge** le firme mancanti e basta. Stato, ore, orari e
    firme già raccolte (telefono compreso) restano; chi risulta assente finisce in ``saltati``.
    Con ``sostituisci`` (scelta esplicita di una persona) lo stato diventa quello del foglio.
    ``fatti`` = persone scritte; ``ritocchi`` = voci di audit, che scrive chi chiama."""
    from django.db import transaction
    from django.utils import timezone

    from ..models_formazione import TrainingLessonAttendance as Presenza
    from ..views.formazione import _ricalcola_presenze_iscrizioni
    from .formazione_integrita import verifica_edizione_modificabile
    from .training_turni import iscritti_attesi_lezione

    # Edizione chiusa: le presenze sono già l'evidenza degli attestati.
    verifica_edizione_modificabile(lezione.sessione)

    adesso = timezone.now()
    esito, scritti = EsitoPresenze(), []
    firmati = [e for e in iscritti_attesi_lezione(lezione.sessione, lezione)
               if any(firme.get(e.legacy_anagrafica_id, ()))]
    with transaction.atomic():
        for iscritto in firmati:
            lid = iscritto.legacy_anagrafica_id
            ingresso, uscita = map(bool, firme[lid])
            p, nuova = Presenza.objects.select_for_update().get_or_create(
                lezione=lezione, legacy_anagrafica_id=lid,
                defaults={"enrollment": iscritto, "registrato_da": utente, "firma_ingresso": ingresso,
                          "firma_uscita": uscita, "signature_status": "FIRMATO", "signature_method": metodo,
                          "signed_at": adesso, "stato_presenza": "PRESENTE" if ingresso and uscita else "PARZIALE"})
            if not nuova:
                if p.stato_presenza.startswith("ASSENTE") and not sostituisci:
                    esito.saltati[lid] = "risulta assente"
                    continue
                foto, era_firmata, firma_prima = _foto(p), firmata(p), p.signature_status
                aggiunte = [n for n, c, v in (("ingresso", "firma_ingresso", ingresso), ("uscita", "firma_uscita", uscita))
                            if v and not getattr(p, c)]
                p.firma_ingresso, p.firma_uscita = p.firma_ingresso or ingresso, p.firma_uscita or uscita
                dal_foglio = "PRESENTE" if p.firma_ingresso and p.firma_uscita else "PARZIALE"
                # «Parziale» senza ore = solo la firma mancante l'aveva reso tale.
                completa = foto["stato_presenza"] == "PARZIALE" and foto["ore_effettive"] is None
                if (sostituisci or completa) and p.stato_presenza != dal_foglio:
                    p.stato_presenza, p.ore_effettive = dal_foglio, None
                    p.registrato_da = utente
                if not aggiunte and p.stato_presenza == foto["stato_presenza"]:
                    continue
                if p.signature_status != "FIRMATO":
                    p.signature_status, p.signature_method, p.signed_at = "FIRMATO", metodo, adesso
                p.save()
                if voce := _ritocco(p, foto, era_firmata, firma_prima):
                    esito.ritocchi.append({**voce, "origine": "foglio firme", "firme_aggiunte": aggiunte})
            esito.fatti.append(lid)
            scritti.append(iscritto)
        if scritti:
            _ricalcola_presenze_iscrizioni(lezione.sessione, scritti)
    return esito


# ── Presenze segnate da una persona: una o molte, e il loro «Annulla» ────────
# Usato dalla pagina presenze (invio classico e JSON) e da ``formazione_aula``.

SALE_ANNULLA = "anagrafica.presenze.annulla"
ANNULLA_VALIDO_SECONDI = 4 * 3600
_CAMPI = ("stato_presenza", "ore_effettive", "firma_ingresso", "firma_uscita", "ora_ingresso",
          "ora_uscita", "note", "registrato_da_id", "updated_at")


class FirmateDaConfermare(Exception):
    """Il cambio in blocco tocca ``n`` presenze già firmate e nessuno l'ha confermato."""

    def __init__(self, n: int):
        self.n = n
        super().__init__(f"{n} presenz{'a già firmata' if n == 1 else 'e già firmate'}: serve la conferma.")


@dataclass
class EsitoPresenze:
    fatti: list[int] = field(default_factory=list)          # legacy_id a posto (anche se già così)
    saltati: dict[int, str] = field(default_factory=dict)   # legacy_id → motivo
    ritocchi: list[dict] = field(default_factory=list)      # da scrivere in audit, uno per persona
    tolte: list[int] = field(default_factory=list)          # registrazioni eliminate da «Annulla»
    annulla: str = ""                                       # gettone firmato per tornare a prima


def firmata(p) -> bool:
    return p.signature_status == "FIRMATO" or p.firma_ingresso or p.firma_uscita


def _foto(p) -> dict:
    return {c: getattr(p, c) for c in _CAMPI}


def _ritocco(p, prima: dict, era_firmata: bool, firma_prima: str) -> dict | None:
    """Voce di audit per una presenza che esisteva già: cambio di stato o ritocco dopo la firma.
    Le prime registrazioni e le altre correzioni ordinarie non finiscono nel registro."""
    if p.stato_presenza == prima["stato_presenza"] and not era_firmata:
        return None
    ore = lambda v: None if v is None else str(v)  # noqa: E731
    return {
        "legacy_anagrafica_id": p.legacy_anagrafica_id,
        "stato_precedente": prima["stato_presenza"], "stato_nuovo": p.stato_presenza,
        "ore_precedenti": ore(prima["ore_effettive"]), "ore_nuove": ore(p.ore_effettive),
        "firma_precedente": firma_prima, "firma_attuale": p.signature_status,
    }


def _verifica_giornata(lezione) -> None:
    from django.utils import timezone

    from .formazione_aula import AulaError
    if lezione.data and lezione.data > timezone.localdate():
        raise AulaError(f"La giornata del {lezione.data:%d/%m/%Y} non si è ancora svolta: "
                        "la presenza si registra dopo.")


def _valori(lezione, p, stato, ingresso, uscita, ore_a_mano=None) -> dict:
    """Cosa diventa la presenza ``p`` (None = nuova) con lo stato scelto."""
    from .formazione_aula import AulaError, ore_da_orari
    if stato == "PRESENTE":
        return {"stato_presenza": stato, "ore_effettive": None}
    if stato != "PARZIALE":
        return {"stato_presenza": stato, "ore_effettive": Decimal("0")}
    if ore_a_mano is not None:
        if ore_a_mano <= 0:
            raise AulaError("Con zero ore usa «Assente».")
        if lezione.durata_ore > 0 and float(ore_a_mano) >= lezione.durata_ore:
            if float(ore_a_mano) > lezione.durata_ore:
                it = lambda v: f"{float(v):g}".replace(".", ",")  # noqa: E731
                raise AulaError(f"La giornata {lezione.numero} dura {it(lezione.durata_ore)} ore: "
                                f"non se ne possono segnare {it(ore_a_mano)}.")
            return {"stato_presenza": "PRESENTE", "ore_effettive": None}
        nuovi = {"stato_presenza": stato, "ore_effettive": ore_a_mano, "ora_ingresso": None, "ora_uscita": None}
        if p is not None and p.firma_ingresso:  # l'ora di una firma resta
            del nuovi["ora_ingresso"]
        if p is not None and p.firma_uscita:
            del nuovi["ora_uscita"]
        return nuovi
    dalle = ingresso or (p and p.ora_ingresso) or lezione.ora_inizio
    alle = uscita or (p and p.ora_uscita) or lezione.ora_fine
    ore = ore_da_orari(lezione, dalle, alle)
    if not ore and lezione.durata_ore > 0:
        raise AulaError(f"Gli orari {dalle:%H:%M}–{alle:%H:%M} non lasciano ore di presenza nella giornata "
                        f"({lezione.ora_inizio:%H:%M}–{lezione.ora_fine:%H:%M}).")
    nuovi = {"stato_presenza": stato, "ora_ingresso": dalle, "ora_uscita": alle, "ore_effettive": ore}
    # L'ora di una firma è una prova: gli orari scritti a mano cambiano le ore, non la firma.
    if p is not None and p.firma_ingresso and p.ora_ingresso:
        del nuovi["ora_ingresso"]
    if p is not None and p.firma_uscita and p.ora_uscita:
        del nuovi["ora_uscita"]
    return nuovi


def _testo(v):
    return v if v is None or isinstance(v, (bool, int, str)) else v.isoformat() if hasattr(v, "isoformat") else str(v)


def _iscr_valori(pks) -> dict:
    from ..models_formazione import TrainingEnrollment
    return {pk: [_testo(ore), _testo(pct)] for pk, ore, pct in TrainingEnrollment.objects
            .filter(pk__in=pks).values_list("pk", "ore_frequentate", "percentuale_presenza")}


def _chiudi_scrittura(lezione, user, scritti: list, prima: dict) -> str:
    """Ricalcola ore e percentuale di chi è stato scritto e prepara il gettone di «Annulla».

    ``scritti`` = iscrizioni toccate; ``prima`` = {legacy_id: foto di prima, None se non c'era}."""
    from django.core import signing

    from ..models_formazione import TrainingLessonAttendance
    from ..views.formazione import _ricalcola_presenze_iscrizioni

    if not scritti:
        return ""
    pks = [e.pk for e in scritti]
    iscr_prima = _iscr_valori(pks)
    _ricalcola_presenze_iscrizioni(lezione.sessione, scritti)
    iscr_dopo = _iscr_valori(pks)
    dopo = {p.legacy_anagrafica_id: p for p in TrainingLessonAttendance.objects.filter(
        lezione=lezione, legacy_anagrafica_id__in=list(prima))}
    voci = []
    for e in scritti:
        p, foto = dopo[e.legacy_anagrafica_id], prima[e.legacy_anagrafica_id]
        voci.append({
            "l": e.legacy_anagrafica_id, "e": e.pk, "v": _testo(p.updated_at),
            "p": None if foto is None else {c: _testo(v) for c, v in foto.items() if v != getattr(p, c)},
            "i": iscr_prima.get(e.pk), "d": iscr_dopo.get(e.pk),
        })
    return signing.dumps({"z": lezione.pk, "u": user.pk, "voci": voci}, salt=SALE_ANNULLA, compress=True)


def segna_persone(lezione, ids, stato: str, user, ingresso=None, uscita=None,
                  firmate_confermate: int | None = None, ore=None) -> EsitoPresenze:
    """Lo stesso stato (e gli stessi orari) a una o più persone attese alla giornata.

    In blocco, se fra le presenze da cambiare ce ne sono di già firmate, il numero deve
    essere stato confermato: altrimenti :class:`FirmateDaConfermare` e non si scrive nulla."""
    from django.db import transaction

    from ..models_formazione import TrainingLessonAttendance as Presenza
    from .formazione_aula import AulaError
    from .training_turni import iscritti_attesi_lezione

    if stato not in dict(Presenza.STATO_PRESENZA_CHOICES):
        raise AulaError("Stato di presenza non valido.")
    _verifica_giornata(lezione)
    ids = list(dict.fromkeys(ids))
    blocco = len(ids) > 1
    attesi = {e.legacy_anagrafica_id: e for e in iscritti_attesi_lezione(lezione.sessione, lezione)}
    esito, prima, scritti = EsitoPresenze(), {}, []
    with transaction.atomic():
        gia = {p.legacy_anagrafica_id: p for p in Presenza.objects.select_for_update()
               .filter(lezione=lezione, legacy_anagrafica_id__in=ids)}
        da_fare = []
        for lid in ids:
            e = attesi.get(lid)
            if e is None:
                esito.saltati[lid] = "non è attesa a questa giornata"
            elif blocco and e.stato == "RITIRATO":
                esito.saltati[lid] = "è ritirata: si corregge dalla sua riga"
            else:
                p = gia.get(lid)
                nuovi = _valori(lezione, p, stato, ingresso, uscita, ore)
                if p is None or any(getattr(p, c) != v for c, v in nuovi.items()):
                    da_fare.append((e, p, nuovi))
                esito.fatti.append(lid)
        n_firmate = sum(1 for _, p, _ in da_fare if p is not None and firmata(p))
        if blocco and n_firmate and firmate_confermate != n_firmate:
            raise FirmateDaConfermare(n_firmate)
        for e, p, nuovi in da_fare:
            lid = e.legacy_anagrafica_id
            if p is None:
                p, creata = Presenza.objects.get_or_create(
                    lezione=lezione, legacy_anagrafica_id=lid,
                    defaults={"enrollment": e, "registrato_da": user, **nuovi})
                if not creata:  # ha firmato dal telefono in questo istante
                    esito.fatti.remove(lid)
                    esito.saltati[lid] = "ha appena registrato la presenza: controlla e riprova"
                    continue
                prima[lid] = None
            else:
                foto, era_firmata = _foto(p), firmata(p)
                for c, v in nuovi.items():
                    setattr(p, c, v)
                p.registrato_da = user
                p.save()
                prima[lid] = foto
                if voce := _ritocco(p, foto, era_firmata, p.signature_status):
                    esito.ritocchi.append(voce)
            scritti.append(e)
        esito.annulla = _chiudi_scrittura(lezione, user, scritti, prima)
    return esito


def segna_tutti(lezione, user) -> EsitoPresenze:
    """Presente per chi è atteso (ritirati esclusi) e non ha ancora una presenza registrata."""
    from django.db import IntegrityError, transaction

    from ..models_formazione import TrainingLessonAttendance as Presenza
    from .formazione_aula import AulaError
    from .training_turni import iscritti_attesi_lezione

    _verifica_giornata(lezione)
    sessione = lezione.sessione
    tutte = list(sessione.iscrizioni.exclude(stato="RITIRATO").order_by("legacy_anagrafica_id"))
    attesi = iscritti_attesi_lezione(sessione, lezione, tutte)
    gia = set(Presenza.objects.filter(lezione=lezione).values_list("legacy_anagrafica_id", flat=True))
    nuovi = [e for e in attesi if e.legacy_anagrafica_id not in gia]
    esito = EsitoPresenze(fatti=[e.legacy_anagrafica_id for e in nuovi])
    if not nuovi:
        return esito
    try:
        with transaction.atomic():
            Presenza.objects.bulk_create([
                Presenza(lezione=lezione, legacy_anagrafica_id=e.legacy_anagrafica_id,
                         enrollment=e, stato_presenza="PRESENTE", registrato_da=user) for e in nuovi])
            esito.annulla = _chiudi_scrittura(lezione, user, nuovi, dict.fromkeys(esito.fatti))
    except IntegrityError as exc:
        raise AulaError("Qualcuno ha registrato una presenza in questo momento: riprova.") from exc
    return esito


def salva_modulo(lezione, enrollment, dati, user) -> tuple[EsitoPresenze | None, list[str]]:
    """Dettaglio della presenza di una persona (stato, ore, firme, nota). Ritorna (esito, errori)."""
    from django.db import transaction

    from ..forms import TrainingLessonAttendanceForm
    from ..models_formazione import TrainingLessonAttendance as Presenza

    lid = enrollment.legacy_anagrafica_id
    with transaction.atomic():
        p = Presenza.objects.select_for_update().filter(lezione=lezione, legacy_anagrafica_id=lid).first()
        foto = _foto(p) if p else None
        era_firmata, firma_prima = (firmata(p), p.signature_status) if p else (False, "")
        # Con dati non validi non resta scritto niente, nemmeno una presenza nuova.
        form = TrainingLessonAttendanceForm(
            dati, instance=p or Presenza(lezione=lezione, legacy_anagrafica_id=lid, enrollment=enrollment))
        if not form.is_valid():
            return None, [str(err) for errori in form.errors.values() for err in errori]
        p = form.save(commit=False)
        p.registrato_da = user
        p.save()
        esito = EsitoPresenze(fatti=[lid])
        if foto and (voce := _ritocco(p, foto, era_firmata, firma_prima)):
            esito.ritocchi.append(voce)
        esito.annulla = _chiudi_scrittura(lezione, user, [enrollment], {lid: foto})
    return esito, []


def annulla(lezione, gettone: str, user) -> EsitoPresenze:
    """Riporta le presenze a com'erano prima dell'azione, assenza di registrazione compresa.

    Chi nel frattempo è cambiato (altra persona, firma dal telefono) non si tocca."""
    from django.core import signing
    from django.db import transaction

    from ..models_formazione import TrainingEnrollment
    from ..models_formazione import TrainingLessonAttendance as Presenza
    from ..views.formazione import _ricalcola_presenze_iscrizioni
    from .formazione_aula import AulaError

    try:
        d = signing.loads(gettone, salt=SALE_ANNULLA, max_age=ANNULLA_VALIDO_SECONDI)
    except signing.BadSignature:
        d = {}
    if d.get("z") != lezione.pk or d.get("u") != user.pk:
        raise AulaError("Questa azione non si può più annullare: correggi le singole righe.")
    voci = {v["l"]: v for v in d["voci"]}
    esito, da_ricalcolare = EsitoPresenze(), []
    with transaction.atomic():
        ora = {p.legacy_anagrafica_id: p for p in Presenza.objects.select_for_update()
               .filter(lezione=lezione, legacy_anagrafica_id__in=list(voci))}
        iscritti = {e.pk: e for e in TrainingEnrollment.objects.filter(
            sessione_id=lezione.sessione_id, pk__in=[v["e"] for v in voci.values()])}
        valori = _iscr_valori(list(iscritti))
        for lid, v in voci.items():
            p = ora.get(lid)
            if p is None or _testo(p.updated_at) != v["v"]:
                esito.saltati[lid] = "è cambiata nel frattempo"
                continue
            if v["p"] is None:
                p.delete()
                esito.tolte.append(lid)
            else:
                foto, era_firmata, firma_prima = _foto(p), firmata(p), p.signature_status
                campi = {c: Presenza._meta.get_field(c).to_python(x) for c, x in v["p"].items()}
                Presenza.objects.filter(pk=p.pk).update(**campi)  # update(): anche updated_at torna quello di prima
                for c, x in campi.items():
                    setattr(p, c, x)
                if voce := _ritocco(p, foto, era_firmata or firmata(p), firma_prima):
                    esito.ritocchi.append({**voce, "annullamento": True})
            esito.fatti.append(lid)
            e = iscritti.get(v["e"])
            if e is None:
                continue
            if valori.get(e.pk) == v["d"] and v["i"]:
                TrainingEnrollment.objects.filter(pk=e.pk).update(
                    ore_frequentate=v["i"][0], percentuale_presenza=v["i"][1])
            else:  # le altre giornate sono cambiate dopo: vale il ricalcolo
                da_ricalcolare.append(e)
        if da_ricalcolare:
            _ricalcola_presenze_iscrizioni(lezione.sessione, da_ricalcolare)
    return esito


def righe_presenze(lezione, iscrizioni) -> list[dict]:
    """Le righe della pagina presenze per le iscrizioni indicate, pronte per il JSON."""
    from ..models_formazione import TrainingLessonAttendance as Presenza

    presenze = {p.legacy_anagrafica_id: p for p in Presenza.objects.filter(
        lezione=lezione, legacy_anagrafica_id__in=[e.legacy_anagrafica_id for e in iscrizioni])}
    hhmm = lambda t: f"{t:%H:%M}" if t else ""  # noqa: E731
    righe = []
    for e in iscrizioni:
        r = {"id": e.legacy_anagrafica_id, "ritirato": e.stato == "RITIRATO",
             "ore_tot": float(e.ore_frequentate or 0),
             "pct": None if e.percentuale_presenza is None else float(e.percentuale_presenza),
             "stato": "", "ore": None, "dalle": "", "alle": "", "ingresso": False, "uscita": False,
             "firmata": False, "telefono": False, "note": ""}
        if p := presenze.get(e.legacy_anagrafica_id):
            r.update(stato=p.stato_presenza, ore=None if p.ore_effettive is None else float(p.ore_effettive),
                     dalle=hhmm(p.ora_ingresso), alle=hhmm(p.ora_uscita), ingresso=p.firma_ingresso,
                     uscita=p.firma_uscita, firmata=firmata(p), telefono=p.signature_method == "DIGITALE",
                     note=p.note)
        righe.append(r)
    return righe


# ── Tutte le giornate insieme: persone in riga, giornate in colonna ─────────

def griglia(sessione) -> dict:
    """Dati della griglia, pronti per il JSON. Cella assente = persona non attesa a quella giornata."""
    from django.utils import timezone

    from ..models_formazione import TrainingLessonAttendance as Presenza
    from ..views import _helpers
    from .training_turni import mappa_turni_sessione

    oggi = timezone.localdate()
    lezioni = list(sessione.lezioni.order_by("data", "ora_inizio", "numero"))
    iscritti = list(sessione.iscrizioni.order_by("legacy_anagrafica_id"))
    turni = mappa_turni_sessione(sessione) or {}
    presenze = {(p.legacy_anagrafica_id, p.lezione_id): p
                for p in Presenza.objects.filter(lezione__sessione=sessione)}
    nomi = _helpers._build_nomi_map()
    persone = []
    for e in iscritti:
        celle = {}
        for lz in lezioni:
            p = presenze.get((e.legacy_anagrafica_id, lz.pk))
            if p is None and e.pk in turni and lz.pk not in turni[e.pk]:
                continue
            celle[lz.pk] = {"s": p.stato_presenza if p else "",
                            "o": float(p.ore_effettive) if p and p.ore_effettive is not None else None,
                            "f": bool(p and firmata(p)), "n": p.note if p else ""}
        persone.append({
            "id": e.legacy_anagrafica_id, "nome": nomi.get(e.legacy_anagrafica_id, f"#{e.legacy_anagrafica_id}"),
            "ritirato": e.stato == "RITIRATO", "ore": float(e.ore_frequentate or 0),
            "pct": None if e.percentuale_presenza is None else float(e.percentuale_presenza), "celle": celle})
    persone.sort(key=lambda r: r["nome"].casefold())
    return {"persone": persone, "giornate": [
        {"id": lz.pk, "n": lz.numero, "data": f"{lz.data:%d-%m}" if lz.data else "", "ore": lz.durata_ore,
         "argomento": lz.argomento, "gruppo": lz.gruppo or "", "futura": bool(lz.data and lz.data > oggi)}
        for lz in lezioni]}


def segna_griglia(sessione, stato: str, user, *, lezione_id=None, persona_id=None, ore=None) -> list[tuple]:
    """Segna dalla griglia. Persona **e** giornata = quella cella, anche se già scritta. Solo una delle
    due, o nessuna = riempie le celle vuote della riga, della colonna o di tutta la griglia: giornate
    future, ritirati e presenze già registrate non si toccano. Ritorna ``[(lezione, esito)]``."""
    from django.db import transaction

    from .formazione_aula import AulaError

    dati = griglia(sessione)
    if stato == "PARZIALE" and ore is None:
        raise AulaError("Scrivi quante ore ha fatto.")
    fuori = []
    with transaction.atomic():
        lezioni = {lz.pk: lz for lz in sessione.lezioni.select_related("sessione")}
        if lezione_id is not None and lezione_id not in lezioni:
            raise AulaError("La giornata non è di questa edizione.")
        if lezione_id is not None and persona_id is not None:
            esito = segna_persone(lezioni[lezione_id], [persona_id], stato, user, ore=ore)
            if esito.saltati:
                raise AulaError(f"Presenza non registrata: la persona {next(iter(esito.saltati.values()))}.")
            return [(lezioni[lezione_id], esito)]
        for g in dati["giornate"]:
            if g["futura"] or lezione_id not in (None, g["id"]):
                continue
            ids = [p["id"] for p in dati["persone"] if persona_id in (None, p["id"]) and not p["ritirato"]
                   and g["id"] in p["celle"] and not p["celle"][g["id"]]["s"]]
            if ids:
                fuori.append((lezioni[g["id"]], segna_persone(lezioni[g["id"]], ids, stato, user, ore=ore)))
    return fuori


def annulla_griglia(sessione, gettoni: list[str], user) -> list[tuple]:
    """Annulla un'azione della griglia: i gettoni ``lezione:gettone`` si riportano dall'ultimo al primo."""
    from django.db import transaction
    lezioni = {str(lz.pk): lz for lz in sessione.lezioni.select_related("sessione")}
    fuori = []
    with transaction.atomic():
        for g in reversed(gettoni):
            pk, _, gettone = g.partition(":")
            if pk in lezioni:
                fuori.append((lezioni[pk], annulla(lezioni[pk], gettone, user)))
    return fuori
