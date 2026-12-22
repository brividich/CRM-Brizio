"""«Sposta nei piani»: le scadenze amministrative diventano piani di manutenzione.

Il registro delle scadenze amministrative (``AssetAdministrativeDeadline``) e i piani di
manutenzione si accorpano: ogni scadenza diventa l'applicazione su quell'asset di un piano
di tipo «Scadenza amministrativa» con lo stesso titolo (un piano per titolo, riusato fra
gli asset), ogni N mesi, prima scadenza = la data della scadenza, ancorato alla scadenza
teorica. Da li' in poi si registra come le altre manutenzioni (Da fare, Scadenzario, OdL).

Prima di spostare si controllano i doppioni:

- **gia' coperta da un piano**: sull'asset c'e' gia' un piano attivo con lo stesso titolo
  o la stessa sigla (VTS, SAT...), anche ereditato da gruppo o categoria → non si crea
  niente, la scadenza si spegne e fa fede il piano;
- **serie**: piu' righe dello stesso titolo sullo stesso asset (una per data) → una sola
  applicazione, periodicita' dalla distanza fra le date;
- **stesso titolo su piu' asset** → un piano solo, un'applicazione per asset.

- **forse doppione**: coincide solo la sigla → si sceglie riga per riga, niente di preselezionato;
- **gia' doppione ma con date diverse** → non preselezionato, si vedono le due date.

Le scadenze adempiute da una verifica impianto dello stesso asset passano alla verifica, che
ha gia' data, preavviso e documenti; se l'impianto e' di un altro asset (o senza asset) restano
nel registro. Senza periodicita' si indica ogni quanti mesi, oppure «una volta sola».

Nessuna riga si cancella: la scadenza resta, non attiva, con il suo storico e il
riferimento al piano (``moved_to_plan``). Sola lettura finche' non si chiama ``applica``.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from ..models import (
    AssetAdministrativeDeadline,
    MaintenanceInterventionTemplate,
    MaintenancePlanAssignment,
    PeriodicCheckType,
)

from .impianti import copre

AZIONE_SPOSTA = "sposta"
AZIONE_DOPPIONE = "doppione"
AZIONE_SENZA_PERIODO = "senza_periodo"
AZIONE_RESTA = "resta"
AZIONE_FORSE = "forse"
AZIONE_VERIFICA = "verifica"
AZIONI_LABEL = {
    AZIONE_SPOSTA: "Diventa piano",
    AZIONE_DOPPIONE: "Doppione di un piano",
    AZIONE_FORSE: "Forse doppione",
    AZIONE_VERIFICA: "La tiene la verifica impianto",
    AZIONE_SENZA_PERIODO: "Senza periodicità",
    AZIONE_RESTA: "Resta nel registro",
}
AUDIT_ACTION = "ASSET_SCADENZA_AMMINISTRATIVA_SPOSTATA_NEI_PIANI"
_SIGLA = re.compile(r"\b[A-Z]{3,}\b")
_SPAZI = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _SPAZI.sub(" ", (text or "").strip().lower())


def _sigle(text: str) -> set[str]:
    return set(_SIGLA.findall(text or ""))


def _mesi_fra(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


@dataclass
class Proposta:
    """Una riga dell'anteprima: una scadenza (o una serie) su un asset."""

    chiave: str
    azione: str
    righe: list[AssetAdministrativeDeadline]
    etichetta_piano: str
    mesi: int | None = None
    motivo: str = ""
    piano_esistente: MaintenanceInterventionTemplate | None = None
    prossima_del_piano: date | None = None
    verifica: PeriodicCheckType | None = None

    @property
    def prima(self) -> AssetAdministrativeDeadline:
        return self.righe[0]

    @property
    def asset(self):
        return self.prima.asset

    @property
    def scadenza(self) -> date:
        return min(r.due_date for r in self.righe)

    @property
    def azione_label(self) -> str:
        return AZIONI_LABEL[self.azione]

    @property
    def selezionabile(self) -> bool:
        return self.azione != AZIONE_RESTA

    @property
    def scelta_di_base(self) -> bool:
        if self.azione == AZIONE_DOPPIONE:
            return not self.date_diverse
        return self.azione in (AZIONE_SPOSTA, AZIONE_VERIFICA)

    @property
    def date_diverse(self) -> bool:
        return self.prossima_del_piano is not None and self.prossima_del_piano != self.scadenza


@dataclass
class Analisi:
    proposte: list[Proposta] = field(default_factory=list)

    def conta(self, azione: str) -> int:
        return sum(1 for p in self.proposte if p.azione == azione)

    @property
    def da_spostare(self) -> int:
        return sum(1 for p in self.proposte if p.selezionabile)


def _etichetta(d: AssetAdministrativeDeadline) -> str:
    titolo = _SPAZI.sub(" ", d.title.strip())
    if d.component_id and d.component:
        titolo = f"{titolo} · {d.component}"
    return titolo[:120]


def _piani_sugli_asset(asset_ids: set[int]) -> dict[int, list]:
    """asset -> [(piano, prossima scadenza aperta)] dei piani attivi applicati (anche ereditati)."""
    from ..models import Asset, MaintenanceOccurrence
    from . import maintenance_domain as domain

    if not asset_ids:
        return {}
    resolutions = domain.build_plan_resolutions(asset_queryset=Asset.objects.filter(pk__in=asset_ids))
    aperte: dict[tuple[int, int], date] = {}
    for occ in MaintenanceOccurrence.objects.filter(
        asset_id__in=asset_ids, status=MaintenanceOccurrence.STATUS_OPEN,
    ).only("plan_id", "asset_id", "due_date").order_by("due_date"):
        aperte.setdefault((occ.plan_id, occ.asset_id), occ.due_date)
    fatte: dict[tuple[int, int], date] = {}
    for occ in MaintenanceOccurrence.objects.filter(
        asset_id__in=asset_ids, status=MaintenanceOccurrence.STATUS_DONE, assignment__one_time=True,
    ).only("plan_id", "asset_id", "due_date").order_by("due_date"):
        fatte[(occ.plan_id, occ.asset_id)] = occ.due_date
    out: dict[int, list] = defaultdict(list)
    for (plan_id, asset_id), resolution in resolutions.items():
        if resolution.is_conflict or resolution.is_excluded or resolution.assignment is None:
            continue
        if not resolution.plan.is_active:
            continue
        unica = resolution.assignment
        if unica.one_time and (plan_id, asset_id) in fatte and unica.first_due_date and unica.first_due_date <= fatte[(plan_id, asset_id)]:
            continue  # Scadenza unica gia' fatta: una nuova con lo stesso nome non e' un doppione.
        out[asset_id].append((resolution.plan, aperte.get((plan_id, asset_id))))
    return out


def analizza(*, asset_ids: set[int] | None = None) -> Analisi:
    """Anteprima: cosa succede a ogni scadenza amministrativa attiva."""
    qs = AssetAdministrativeDeadline.objects.filter(is_active=True).select_related("asset", "component", "fornitore")
    if asset_ids is not None:
        qs = qs.filter(asset_id__in=asset_ids)
    attive = list(qs.order_by("asset__asset_tag", "title", "due_date", "id"))
    collegate = {
        t.administrative_deadline_id: t
        for t in PeriodicCheckType.objects.filter(is_active=True, administrative_deadline__isnull=False)
        .select_related("system").order_by("id")
    }
    serie: dict[tuple, list[AssetAdministrativeDeadline]] = defaultdict(list)
    for d in attive:
        serie[(_norm(d.title), d.asset_id, d.component_id)].append(d)

    # Periodicita' ricavata dalle serie, per titolo: vale anche sugli asset con una riga sola.
    mesi_titolo: dict[str, int] = {}
    for (titolo, _a, _c), righe in serie.items():
        date_serie = sorted({r.due_date for r in righe})
        salti = [g for g in (_mesi_fra(a, b) for a, b in zip(date_serie, date_serie[1:])) if g > 0]
        if salti:
            mesi_titolo[titolo] = min(min(salti), mesi_titolo.get(titolo, 10**6))

    piani = _piani_sugli_asset({d.asset_id for d in attive})
    analisi = Analisi()
    for (titolo, asset_id, _comp), righe in sorted(serie.items(), key=lambda kv: (kv[1][0].asset.asset_tag, kv[0][0])):
        lead = righe[0]
        chiave = ",".join(str(r.id) for r in righe)
        etichetta = _etichetta(lead)
        verifica = next((collegate[r.id] for r in righe if r.id in collegate), None)
        if verifica is not None:
            passa = verifica.system.is_active and copre(verifica.system, asset_id) and verifica.next_due_date
            analisi.proposte.append(Proposta(
                chiave, AZIONE_VERIFICA if passa else AZIONE_RESTA, righe, etichetta,
                verifica=verifica, prossima_del_piano=verifica.next_due_date if passa else None,
                motivo=(
                    "La verifica impianto ha già data, preavviso e documenti: la riga si spegne." if passa
                    else "La rinnova una verifica impianto senza data o di un altro asset: resta qui."
                ),
            ))
            continue
        date_serie = sorted({r.due_date for r in righe})
        salti = [g for g in (_mesi_fra(a, b) for a, b in zip(date_serie, date_serie[1:])) if g > 0]
        mesi = lead.recurrence_months or (min(salti) if salti else None) or mesi_titolo.get(titolo)
        doppione = forse = None
        sigle = _sigle(lead.title)
        for piano, prossima in piani.get(asset_id, []):
            if _norm(piano.label) == _norm(etichetta) or (not lead.component_id and _norm(piano.label) == titolo):
                doppione = (piano, prossima)
                break
            if forse is None and sigle & _sigle(piano.label):
                forse = (piano, prossima)
        if doppione is not None:
            p = Proposta(
                chiave, AZIONE_DOPPIONE, righe, etichetta, piano_esistente=doppione[0],
                prossima_del_piano=doppione[1],
                motivo="Sull'asset c'è già il piano: la scadenza si spegne e fa fede il piano.",
            )
            if p.date_diverse:
                p.motivo = "Stesso nome ma date diverse: controlla quale è giusta. Se la scegli fa fede il piano."
            analisi.proposte.append(p)
            continue
        if forse is not None:
            analisi.proposte.append(Proposta(
                chiave, AZIONE_FORSE, righe, etichetta, mesi=int(mesi) if mesi else None,
                piano_esistente=forse[0], prossima_del_piano=forse[1],
                motivo="Il piano ha la stessa sigla: indica se è la stessa cosa o un adempimento diverso.",
            ))
            continue
        if not mesi:
            analisi.proposte.append(Proposta(
                chiave, AZIONE_SENZA_PERIODO, righe, etichetta,
                motivo="Indica ogni quanti mesi si ripete, oppure «una volta sola»; senza resta nel registro.",
            ))
            continue
        motivo = f"Serie di {len(righe)} righe: una sola applicazione." if len(righe) > 1 else ""
        analisi.proposte.append(Proposta(chiave, AZIONE_SPOSTA, righe, etichetta, mesi=int(mesi), motivo=motivo))
    return analisi


def _codice_piano(etichetta: str) -> str:
    return f"amm-{slugify(etichetta)}"[:80].rstrip("-") or "amm-scadenza"


def _piano_per(etichetta: str, cache: dict) -> tuple[MaintenanceInterventionTemplate, bool]:
    chiave = _norm(etichetta)
    if chiave in cache:
        return cache[chiave], False
    base = codice = _codice_piano(etichetta)
    n = 1
    # Un piano spento non si riaccende: riporterebbe in vita anche le sue altre applicazioni.
    while True:
        piano = MaintenanceInterventionTemplate.objects.filter(code=codice).first()
        if piano is None or (piano.is_active and _norm(piano.label) == chiave):
            break
        n += 1
        codice = f"{base[:75]}-{n}"
    creato = False
    if piano is None:
        piano = MaintenanceInterventionTemplate.objects.create(
            code=codice,
            label=etichetta,
            maintenance_type=MaintenanceInterventionTemplate.TYPE_ADMINISTRATIVE,
            attachment_required=True,
            is_active=True,
        )
        creato = True
    cache[chiave] = piano
    return piano, creato


def _fornitore_ente(issuer: str):
    from fornitori.ingressi import _fornitore_con_nome

    return _fornitore_con_nome(issuer) if (issuer or "").strip() else None


@dataclass
class Esito:
    piani_creati: int = 0
    applicazioni: int = 0
    doppioni: int = 0
    verifiche: int = 0
    righe_spostate: int = 0
    saltate: list[str] = field(default_factory=list)
    occorrenze: int = 0


def _spegni(p: Proposta, *, piano, nota: str) -> None:
    for r in p.righe:
        r.is_active = False
        r.moved_to_plan = piano
        r.notes = f"{r.notes}\n{nota}".strip()
        r.save(update_fields=["is_active", "moved_to_plan", "notes", "updated_at"])


def nascono_nei_piani() -> bool:
    from django.conf import settings

    return bool(getattr(settings, "ASSETS_SCADENZE_NEI_PIANI", True))


def porta_nei_piani(scadenze, *, user=None) -> Esito:
    """Scadenze appena create dal modulo: diventano subito piani (senza periodicita' = una volta sola)."""
    ids = {d.id for d in scadenze}
    proposte = [p for p in analizza(asset_ids={d.asset_id for d in scadenze}).proposte if ids & {r.id for r in p.righe}]
    return applica(
        [p.chiave for p in proposte if p.azione != AZIONE_DOPPIONE], user=user,
        una_volta={p.chiave for p in proposte if not p.mesi},
        # Chi l'ha appena scritta sa che serve: la sola sigla in comune non la annulla.
        esiti={p.chiave: AZIONE_SPOSTA for p in proposte},
    )


def applica(chiavi: list[str], *, mesi: dict[str, int] | None = None, una_volta=(), esiti: dict[str, str] | None = None,
            user=None) -> Esito:
    """Sposta le proposte scelte (``chiavi`` = id delle righe, separati da virgola).

    Si rifa' l'analisi al momento: una scelta non piu' valida (scadenza gia' spostata o
    cambiata) si salta e lo si dice. ``mesi`` = periodicita' indicate a mano, ``una_volta`` =
    chiavi che non si ripetono, ``esiti`` = scelta sui «forse doppione» (sposta/doppione).
    """
    from core.audit import log_action

    from . import maintenance_domain as domain

    mesi = mesi or {}
    esiti = esiti or {}
    scelte = set(chiavi)
    analisi = analizza()
    proposte = {p.chiave: p for p in analisi.proposte}
    esito = Esito()
    for chiave in scelte - set(proposte):
        esito.saltate.append(f"#{chiave}: non più da spostare (già spostata o modificata)")
    oggi = timezone.localdate()
    timbro = f"{oggi:%d/%m/%Y}"
    autore = user if getattr(user, "is_authenticated", False) else None
    cache: dict = {}
    piani_toccati: set[int] = set()
    with transaction.atomic():
        for chiave in sorted(scelte & set(proposte)):
            p = proposte[chiave]
            if not p.selezionabile:
                esito.saltate.append(f"{p.asset.asset_tag} «{p.prima.title}»: {p.motivo}")
                continue
            if p.azione == AZIONE_VERIFICA:
                # Il collegamento si toglie: da qui la verifica compare da sola nelle scadenze.
                PeriodicCheckType.objects.filter(administrative_deadline__in=p.righe).update(administrative_deadline=None)
                _spegni(p, piano=None, nota=f"[{timbro}] La tiene la verifica impianto «{p.verifica.name}» (n. {p.verifica.id}).")
                esito.verifiche += 1
                esito.righe_spostate += len(p.righe)
                log_action(None, AUDIT_ACTION, "assets", {
                    "operazione": "passata_alla_verifica", "deadline_ids": [r.id for r in p.righe],
                    "check_type_id": p.verifica.id, "asset_id": p.asset.id, "utente": getattr(autore, "username", ""),
                }, oggetto=p.prima)
                continue
            azione = esiti.get(chiave, "") if p.azione == AZIONE_FORSE else p.azione
            if not azione:
                esito.saltate.append(f"{p.asset.asset_tag} «{p.prima.title}»: indica se è un doppione o un adempimento diverso")
                continue
            if azione == AZIONE_DOPPIONE:
                _spegni(p, piano=p.piano_esistente,
                        nota=f"[{timbro}] Doppione del piano «{p.piano_esistente.label}»: fa fede il piano.")
                esito.doppioni += 1
                esito.righe_spostate += len(p.righe)
                piani_toccati.add(p.piano_esistente.id)
                log_action(None, AUDIT_ACTION, "assets", {
                    "operazione": "doppione_spento", "deadline_ids": [r.id for r in p.righe],
                    "plan_id": p.piano_esistente.id, "asset_id": p.asset.id,
                    "utente": getattr(autore, "username", ""),
                }, oggetto=p.prima)
                continue
            unica = chiave in una_volta
            n_mesi = 1 if unica else (mesi.get(chiave) or p.mesi)
            if not n_mesi or n_mesi <= 0:
                esito.saltate.append(f"{p.asset.asset_tag} «{p.prima.title}»: manca ogni quanti mesi si ripete")
                continue
            piano, creato = _piano_per(p.etichetta_piano, cache)
            esito.piani_creati += int(creato)
            piani_toccati.add(piano.id)
            fornitore = p.prima.fornitore or _fornitore_ente(p.prima.issuer)
            tempi = {
                "frequency": MaintenancePlanAssignment.FREQ_MONTHS,
                "interval": int(n_mesi),
                "one_time": unica,
                "first_due_date": p.scadenza,
                "warning_days": p.prima.warning_days,
                "schedule_anchor": MaintenancePlanAssignment.ANCHOR_FIXED_CALENDAR,
                "auto_generate": True,
                "is_active": True,
                "is_excluded": False,
                "execution_mode": MaintenanceInterventionTemplate.MODE_EXTERNAL if fornitore else "",
                "supplier": fornitore,
            }
            assignment, nuova = MaintenancePlanAssignment.objects.get_or_create(
                plan=piano,
                asset=p.asset,
                target_type=MaintenancePlanAssignment.TARGET_ASSET,
                defaults=tempi,
            )
            if not nuova and (assignment.is_excluded or not assignment.is_active or assignment.one_time):
                for campo, valore in tempi.items():
                    setattr(assignment, campo, valore)
                assignment.save()
            ids = ", ".join(f"#{r.id}" for r in p.righe)
            dati = [p.prima.get_deadline_type_display()]
            if p.prima.reference_code:
                dati.append(f"rif. {p.prima.reference_code}")
            if p.prima.issuer:
                dati.append(f"rilasciato da {p.prima.issuer}")
            if p.prima.issued_on:
                dati.append(f"emesso il {p.prima.issued_on:%d/%m/%Y}")
            note = [assignment.notes, f"[{timbro}] Dalle scadenze amministrative {ids}: {', '.join(dati)}."]
            # Le note del registro seguono la scadenza, senza le righe di servizio.
            note += [r.notes for r in p.righe if r.notes]
            assignment.notes = "\n".join(n for n in note if n).strip()
            assignment.save(update_fields=["notes", "updated_at"])
            _spegni(p, piano=piano, nota=f"[{timbro}] Spostata nel piano di manutenzione «{piano.label}».")
            esito.applicazioni += 1
            esito.righe_spostate += len(p.righe)
            log_action(None, AUDIT_ACTION, "assets", {
                "operazione": "spostata_nel_piano", "deadline_ids": [r.id for r in p.righe], "plan_id": piano.id,
                "assignment_id": assignment.id, "asset_id": p.asset.id, "mesi": 0 if unica else int(n_mesi),
                "piano_creato": creato, "utente": getattr(autore, "username", ""),
            }, oggetto=p.prima)
    if piani_toccati:
        esito.occorrenze = int(domain.generate_occurrences(plan_ids=piani_toccati).get("created", 0) or 0)
    return esito
