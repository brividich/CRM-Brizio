"""Import dello storico del «Registro L.68/99» (Excel, un foglio per anno).

Colonne attese (riconosciute per nome, l'ordine non conta): Rif, Valutazione,
DATA Colloquio, Provenienza CV, Candidato, Mansione, Feedback Colloquio o
Valutazione CV, Assunzione.

Ogni riga diventa un candidato del Recruiting con categoria «Iscritto L.68/99
(articolo da indicare)»: l'articolo e la percentuale non sono nel registro e si
completano a mano. Si importano solo dati certi:

- date valide (gg.mm.aaaa o data Excel) → «CV ricevuto / valutato il», 1° colloquio,
  data di assunzione; un testo al posto della data (es. «Rif. Riga 14 del 2024»,
  «N/A») non diventa una data ma finisce nel diario;
- «Provenienza CV» → «Società / ente che invia il candidato» così com'è; il
  canale è dedotto solo se certo (collocamento mirato/ARTI, autocandidatura,
  agenzie note), altrimenti «Altro»; un codice offerta «PI-123456» va nel campo
  «Rif. offerta collocamento mirato»;
- «Feedback» → una voce di diario con il testo integrale, alla data di valutazione;
- «Candidato» → nominativo intero nel cognome (``--ordine`` per dividerlo);
- stato: con data di assunzione «Assunto»; anni passati senza assunzione «In
  database»; anno in corso secondo le date (1° colloquio / CV valutato).

Valori dubbi (es. «???» in Assunzione) sono elencati nel riepilogo e non
importati. Il riferimento ``L68-<anno>-<rif>`` evita i doppioni a un reimport:
una riga già presente si salta (``--aggiorna`` per riscriverla).

Uso:
    python manage.py import_registro_l68_xlsx "C:/tmp/Registro L.68_99.xlsx" --dry-run
    python manage.py import_registro_l68_xlsx "C:/tmp/Registro L.68_99.xlsx" --anno 2026
"""
from __future__ import annotations

import re
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from anagrafica.models_recruiting import Candidato, RecruitingEvento

from .import_recruiting_xlsx import _data, _norm, _testo

COLONNE = {
    "rif": ["rif", "riferimento", "n"],
    "valutazione": ["valutazione", "data valutazione"],
    "colloquio": ["data colloquio", "colloquio"],
    "provenienza": ["provenienza cv", "provenienza"],
    "candidato": ["candidato", "nominativo"],
    "mansione": ["mansione"],
    "feedback": ["feedback colloquio o valutazione cv", "feedback"],
    "assunzione": ["assunzione", "data assunzione"],
}

AGENZIE = (
    "adecco", "gigroup", "gi group", "randstad", "ranstad", "humangest", "lavoro piu", "lavoropiu",
    "maw", "nam", "smartskills", "sapiens", "la risorsa umana", "manpower", "umana", "openjob",
    "etjca", "synergie", "temporary", "orienta",
)
RE_OFFERTA = re.compile(r"\bPI[- ]?\d{4,}\b", re.IGNORECASE)


def _colonna(intestazione) -> str | None:
    testa = _norm(intestazione)
    if not testa:
        return None
    for campo, sinonimi in COLONNE.items():
        if testa in sinonimi:
            return campo
    for campo, sinonimi in COLONNE.items():
        if any(testa.startswith(s) for s in sinonimi if len(s) > 2):
            return campo
    return None


def canale_da_provenienza(testo: str) -> str:
    """Canale solo se certo: collocamento mirato/ARTI, autocandidatura, agenzie note."""
    n = _norm(testo)
    if not n:
        return Candidato.CANALE_ALTRO
    if "collocamento" in n or re.search(r"\barti\b", n):
        return Candidato.CANALE_COLLOCAMENTO_MIRATO
    if "autocandidatura" in n:
        return Candidato.CANALE_AUTOCANDIDATURA
    if any(re.search(rf"\b{re.escape(a)}\b", n) for a in AGENZIE):
        return Candidato.CANALE_AGENZIA
    return Candidato.CANALE_ALTRO


def dividi_nome(testo: str, ordine: str) -> tuple[str, str]:
    """(cognome, nome). «intero» = tutto nel cognome: nessuna divisione inventata."""
    testo = _testo(testo, 240)
    parti = testo.split(" ")
    if ordine == "intero" or len(parti) < 2:
        return testo[:120], ""
    if ordine == "cognome-nome":
        return parti[0][:120], " ".join(parti[1:])[:120]
    return parti[-1][:120], " ".join(parti[:-1])[:120]  # nome-cognome


def _anno_foglio(nome: str) -> int | None:
    m = re.search(r"(19|20)\d{2}", nome or "")
    return int(m.group(0)) if m else None


def stato_iniziale(*, assunzione: date | None, colloquio: date | None, anno: int, anno_corrente: int) -> str:
    if assunzione:
        return Candidato.STATO_ASSUNTO
    if anno < anno_corrente:
        return Candidato.STATO_IN_DATABASE
    if colloquio:
        return Candidato.STATO_COLLOQUIO_1
    return Candidato.STATO_CV_VALUTATO


class Command(BaseCommand):
    help = "Importa lo storico del Registro L.68/99 (Excel, un foglio per anno) nel Recruiting."

    def add_arguments(self, parser):
        parser.add_argument("percorso")
        parser.add_argument("--dry-run", action="store_true", help="Mostra cosa farebbe, senza scrivere.")
        parser.add_argument("--anno", type=int, help="Solo il foglio di questo anno.")
        parser.add_argument("--ordine", choices=["intero", "cognome-nome", "nome-cognome"], default="intero",
                            help="Come leggere la colonna Candidato (default: intero nel cognome).")
        parser.add_argument("--aggiorna", action="store_true",
                            help="Riscrive le righe già importate (stesso riferimento) invece di saltarle.")

    def handle(self, *args, **opts):
        try:
            import openpyxl
        except ImportError as exc:  # pragma: no cover
            raise CommandError("openpyxl non installato") from exc
        try:
            wb = openpyxl.load_workbook(opts["percorso"], data_only=True, read_only=True)
        except Exception as exc:
            raise CommandError(f"File non leggibile: {exc}") from exc

        risultato = importa_workbook(
            wb, dry_run=opts["dry_run"], solo_anno=opts.get("anno"), ordine=opts["ordine"],
            aggiorna=opts["aggiorna"],
        )
        for riga in risultato["log"]:
            self.stdout.write(riga)
        self.stdout.write(self.style.SUCCESS(
            f"{'[PROVA] ' if opts['dry_run'] else ''}Creati {risultato['creati']}, aggiornati "
            f"{risultato['aggiornati']}, già presenti {risultato['saltati']}, righe vuote {risultato['vuote']}."
        ))
        if risultato["dubbi"]:
            self.stdout.write(self.style.WARNING(f"Dubbi da verificare a mano ({len(risultato['dubbi'])}):"))
            for dubbio in risultato["dubbi"]:
                self.stdout.write(f"  - {dubbio}")


def importa_workbook(wb, *, dry_run: bool = False, solo_anno: int | None = None, ordine: str = "intero",
                     aggiorna: bool = False) -> dict:
    esito = {"creati": 0, "aggiornati": 0, "saltati": 0, "vuote": 0, "dubbi": [], "log": []}
    anno_corrente = timezone.localdate().year
    try:
        with transaction.atomic():
            for ws in wb.worksheets:
                anno = _anno_foglio(ws.title)
                if anno is None or (solo_anno and anno != solo_anno):
                    continue
                _importa_foglio(ws, anno, anno_corrente, ordine, aggiorna, esito)
            if dry_run:
                raise _Annulla()  # la prova annulla tutto: stessi conteggi, nessuna scrittura
    except _Annulla:
        pass
    return esito


class _Annulla(Exception):
    pass


def _importa_foglio(ws, anno: int, anno_corrente: int, ordine: str, aggiorna: bool, esito: dict) -> None:
    righe = ws.iter_rows(values_only=True)
    mappa: dict[int, str] = {}
    for intestazioni in righe:
        mappa = {i: c for i, c in ((i, _colonna(v)) for i, v in enumerate(intestazioni or [])) if c}
        if "rif" in mappa.values() and ("feedback" in mappa.values() or "provenienza" in mappa.values()):
            break
    if not mappa:
        esito["log"].append(f"Foglio {ws.title}: intestazioni non trovate, saltato.")
        return
    esito["log"].append(f"Foglio {ws.title}: colonne {sorted(set(mappa.values()))}")

    for valori in righe:
        dati = {campo: (valori[i] if i < len(valori) else None) for i, campo in mappa.items()}
        if all(v in (None, "") for v in dati.values()):
            esito["vuote"] += 1
            continue
        rif = _testo(dati.get("rif"), 20)
        if not rif or not any(dati.get(k) for k in ("provenienza", "feedback", "candidato", "mansione")):
            esito["vuote"] += 1
            continue
        if rif.endswith(".0"):
            rif = rif[:-2]
        codice = f"L68-{anno}-{rif}"
        _importa_riga(dati, anno, codice, anno_corrente, ordine, aggiorna, esito)


def _importa_riga(dati: dict, anno: int, codice: str, anno_corrente: int, ordine: str, aggiorna: bool,
                  esito: dict) -> None:
    esistente = Candidato.objects.filter(codice_riferimento=codice).first()
    if esistente and not aggiorna:
        esito["saltati"] += 1
        return

    valutazione = _data(dati.get("valutazione"))
    colloquio = _data(dati.get("colloquio"))
    assunzione = _data(dati.get("assunzione"))
    note_date = []
    for etichetta, chiave, valore in (("Valutazione", "valutazione", valutazione),
                                      ("Data colloquio", "colloquio", colloquio)):
        grezzo = _testo(dati.get(chiave), 120)
        if grezzo and valore is None:
            note_date.append(f"{etichetta}: {grezzo}")
    grezzo_ass = _testo(dati.get("assunzione"), 60)
    if grezzo_ass and assunzione is None:
        esito["dubbi"].append(f"{codice}: Assunzione «{grezzo_ass}» non è una data, non importata.")
        note_date.append(f"Assunzione: {grezzo_ass}")

    provenienza = _testo(dati.get("provenienza"), 160)
    offerta = RE_OFFERTA.search(provenienza or "")
    cognome, nome = dividi_nome(dati.get("candidato") or "", ordine)

    campi = {
        "cognome": cognome, "nome": nome,
        "canale_provenienza": canale_da_provenienza(provenienza),
        "canale_dettaglio": provenienza,
        "mansione_cercata": _testo(dati.get("mansione"), 160),
        "data_valutazione_cv": valutazione,
        "data_primo_colloquio": colloquio,
        "colloquio_effettuato": bool(colloquio),
        "data_assunzione": assunzione,
        "categoria_protetta": Candidato.CAT_L68,
        "l68_offerta_rif": offerta.group(0).upper().replace(" ", "-") if offerta else "",
        "stato": stato_iniziale(assunzione=assunzione, colloquio=colloquio, anno=anno, anno_corrente=anno_corrente),
    }
    if esistente:
        for k, v in campi.items():
            setattr(esistente, k, v)
        esistente.save()
        candidato = esistente
        candidato.eventi.filter(created_by__isnull=True, created_by_display="").delete()
        esito["aggiornati"] += 1
    else:
        candidato = Candidato.objects.create(codice_riferimento=codice, **campi)
        esito["creati"] += 1

    testo = str(dati.get("feedback") or "").strip()
    if note_date:
        testo = (testo + "\n\n" if testo else "") + " · ".join(note_date)
    if testo:
        RecruitingEvento.objects.create(
            candidato=candidato, data=valutazione or colloquio or date(anno, 1, 1),
            tipo=RecruitingEvento.TIPO_NOTA, testo=testo,
        )
