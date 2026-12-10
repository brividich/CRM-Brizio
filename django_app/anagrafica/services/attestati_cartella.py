"""Caricamento in blocco degli attestati da una cartella di rete.

Tre fasi, tutte nel worker (``anagrafica.tasks``) a blocchi di circa 80 secondi, perché il
timeout di django-q è di 120 s e una share con quasi mille file non si legge in un colpo:

1. **Elenco** (:func:`elenca`): percorre la cartella e crea una riga per ogni PDF o immagine.
2. **Lettura** (:func:`leggi_blocco`): per ogni riga calcola l'impronta SHA-256, capisce dal
   percorso se è un attestato, un registro o una nomina, e per gli attestati propone dipendente,
   corso, data, ore, ente e numero (:func:`proponi`), poi l'esito (:func:`valuta`).
3. **Caricamento** (:func:`carica_blocco`), solo dopo la conferma di una persona: collega il file
   al completamento esistente oppure lo crea, archivia il file nel box documenti del dipendente
   («Attestati formazione») e registra il ``TrainingCertificate``.

Regole di proposta (nessuna AI generativa, tutto verificabile nella pagina):

- **dipendente**: nome e cognome nel nome del file, poi il cognome se è unico in anagrafica,
  poi codice fiscale o nome e cognome nel testo del documento (anche OCR);
- **corso**: la regola della sottocartella (:class:`AttestatiCartellaRegola`), altrimenti il
  titolo del corso letto nel documento;
- **data**: data scritta nel nome del file o della cartella, poi quella del documento; se c'è
  solo l'anno vale la data del completamento già registrato in quell'anno.

Un file si collega a un completamento della stessa persona e dello stesso corso entro 15 giorni.
Se quel completamento ha già un attestato archiviato, il file risulta «Già nel portale».
"""
from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

ESTENSIONI = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
MAX_BYTES = 15 * 1024 * 1024
TEMPO_BLOCCO = 80  # secondi di lavoro per ogni passaggio del worker
TOLLERANZA_GIORNI = 15
FERMO_DOPO = timedelta(minutes=10)  # un lotto «in lavorazione» fermo da più tempo si può riprendere

# Parti di percorso che non contengono attestati: dispense, materiale, prove di evacuazione…
_ESCLUSI = ("dispense", "materiale", "slide", "formetica", "prova evacuazione", "opuscolo",
            "comunicazioni", "brochure", "programma", "curriculum", "contratto", "verbale",
            "sopralluog", "thumbs.db", "~$")
_STORICO = {"ex", "superato", "old", "vecchi", "archivio"}
_PAROLE_NOMINA = ("nomin",)
_PAROLE_REGISTRO = ("registr", "testverifica", "questionario", "presenze", "gradimento")

# Sottocartelle tipiche → parole per proporre il corso del catalogo (solo proposta: decide la persona).
ALIAS_CORSI = (
    ("aggiornamento", ("aggiornamento lavoratori", "formazione lavoratori", "lavoratori")),
    ("corso formazione", ("formazione lavoratori", "lavoratori")),
    ("sicurezza lavoratori", ("formazione lavoratori", "lavoratori")),
    ("dpi", ("dpi iii", "dpi 3", "iii categoria", "iii cat")),
    ("primo soccorso", ("primo soccorso",)),
    ("antincendio", ("antincendio",)),
    ("carrell", ("carrell", "muletto")),
    ("funi", ("funi", "carropont")),
    ("carropont", ("carropont", "funi")),
    ("piattaform", ("piattaform", "ple", "elevabil")),
    ("pes", ("pes", "pei", "pav", "elettric")),
    ("blsd", ("blsd", "bls-d", "bls d")),
    ("prepost", ("prepost",)),
    ("rls", ("rls",)),
    ("aspp", ("aspp",)),
    ("rspp", ("rspp",)),
    ("dirigent", ("dirigent",)),
)

_DATA_FILE_RES = (
    re.compile(r"(?<!\d)(\d{1,2})[._\- ](\d{1,2})[._\- ]((?:19|20)\d{2})(?!\d)"),   # 18.09.2025
    re.compile(r"(?<!\d)((?:19|20)\d{2})[._\-](\d{1,2})[._\-](\d{1,2})(?!\d)"),     # 2025.09.18
)
_ANNO_RE = re.compile(r"(?<!\d)((?:19[89]|20[0-4])\d)(?!\d)")
_ORE_FILE_RE = re.compile(r"(?<!\d)(\d{1,3})\s*(?:h|ore)(?![a-z])", re.I)
_CF_RE = re.compile(r"\b([A-Z]{6}\d{2}[A-EHLMPRST]\d{2}[A-Z]\d{3}[A-Z])\b")
_PAROLA_RE = re.compile(r"[A-Z']+")


# ── Percorsi ─────────────────────────────────────────────────────────────────

def _parti(percorso: str) -> list[str]:
    return [p for p in percorso.replace("\\", "/").split("/") if p]


def escluso(percorso: str) -> bool:
    basso = percorso.lower()
    return any(k in basso for k in _ESCLUSI)


def tipo_documento(percorso: str) -> str:
    from anagrafica.models import AttestatiCartellaRiga as R

    parti = [p.lower() for p in _parti(percorso)]
    nome, cartelle = (parti[-1] if parti else ""), parti[:-1]
    if any(k in nome for k in _PAROLE_NOMINA) or any("nomin" in c for c in cartelle):
        return R.NOMINA
    if (any(k in nome for k in _PAROLE_REGISTRO) or re.search(r"(^|[_\s])test", nome)
            or any(c.startswith(("registr", "test")) for c in cartelle)):
        return R.REGISTRO
    if any("attestat" in c for c in cartelle) or "attestat" in nome or _ANNO_RE.search(nome):
        return R.ATTESTATO
    if nome.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return R.ATTESTATO
    return R.ALTRO


# Testo di un file «Altro» (il percorso non dice cosa sia): basta per dire che è un attestato?
# Prima le parole di registri, test e verbali, che spesso citano l'attestato senza esserlo.
_TESTO_NON_ATTESTATO = (
    ("REGISTRO PRESENZE", "registro presenze"), ("REGISTRO DEL CORSO", "registro del corso"),
    ("REGISTRO DIDATTICO", "registro del corso"), ("FOGLIO FIRME", "foglio firme"),
    ("FOGLIO PRESENZE", "foglio presenze"), ("QUESTIONARIO", "questionario"),
    ("TEST DI VERIFICA", "test di verifica"), ("TEST DI APPRENDIMENTO", "test di apprendimento"),
    ("VERIFICA DI APPRENDIMENTO", "verifica di apprendimento"), ("SCHEDA DI GRADIMENTO", "scheda di gradimento"),
    ("VERBALE", "verbale"), ("PROGRAMMA DEL CORSO", "programma del corso"),
)
_TESTO_ATTESTATO = ("ATTESTATO", "ATTESTA CHE", "SI ATTESTA", "CERTIFICATO DI FREQUENZA",
                    "CERTIFICATO DI PARTECIPAZIONE", "CERTIFICA CHE", "HA FREQUENTATO", "HA PARTECIPATO")


def da_leggere(riga) -> bool:
    """Il file va aperto: attestato dal percorso, oppure «Altro» non escluso (dispense, materiale…)."""
    from anagrafica.models import AttestatiCartellaRiga as R

    if riga.tipo_documento == R.ATTESTATO:
        return True
    return riga.tipo_documento == R.ALTRO and not escluso(riga.percorso)


def attestato_dal_testo(testo_norm: str) -> tuple[bool, str]:
    """(è un attestato, perché no) dal testo normalizzato di un file «Altro»."""
    from core.lettura_documenti import contiene_parola

    if not testo_norm.strip():
        return False, "Letto: testo non leggibile, il tipo resta «Altro»."
    for frase, etichetta in _TESTO_NON_ATTESTATO:
        if contiene_parola(testo_norm, frase):
            return False, f"Letto: nel testo c'è «{etichetta}», non sembra un attestato."
    if any(contiene_parola(testo_norm, f) for f in _TESTO_ATTESTATO):
        return True, ""
    return False, "Letto: nel testo non c'è «attestato» né «ha frequentato», il tipo resta «Altro»."


def storico(percorso: str) -> bool:
    return any(p.lower() in _STORICO for p in _parti(percorso)[:-1])


def sottocartella(percorso: str) -> str:
    """La cartella che identifica il corso: la prima, o «prima/seconda» se la seconda è numerata
    (``_Sicurezza Lavoratori/1_Corso Formazione``)."""
    parti = _parti(percorso)[:-1]
    if not parti:
        return ""
    if len(parti) > 1 and re.match(r"^\d+[_ ]", parti[1]):
        return f"{parti[0]}/{parti[1]}"
    return parti[0]


def dentro(cartella: str, percorso_relativo: str) -> Path | None:
    """Percorso assoluto del file solo se resta dentro la cartella del lotto."""
    radice = Path(cartella)
    try:
        assoluto = (radice / percorso_relativo).resolve(strict=False)
        radice_r = radice.resolve(strict=False)
    except OSError:
        return None
    try:
        assoluto.relative_to(radice_r)
    except ValueError:
        return None
    return assoluto


# ── Persone ──────────────────────────────────────────────────────────────────

def _token(testo: str) -> set[str]:
    from core.lettura_documenti import normalizza

    return {t for t in _PAROLA_RE.findall(normalizza(testo)) if len(t) > 1}


@dataclass
class _Persona:
    id: int
    nome: str
    cognome: str
    cessato: bool

    @property
    def etichetta(self) -> str:
        from core.naming import nome_completo

        return (nome_completo(self.nome, self.cognome) or f"#{self.id}") + (" (cessato)" if self.cessato else "")


class Anagrafica:
    """Tutte le persone (anche cessate: gli attestati storici sono di chi non c'è più)."""

    def __init__(self):
        from anagrafica.models import DipendenteAnagraficaAziendale, DipendenteAnagraficaCivile
        from core.legacy_anagrafica import fetch_anagrafica_rows

        cessati = set(
            DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=False)
            .values_list("legacy_anagrafica_id", flat=True)
        )
        self.persone: dict[int, _Persona] = {}
        for r in fetch_anagrafica_rows(deduplicate=True):
            if not r.get("id"):
                continue
            nome, cognome = str(r.get("nome") or "").strip(), str(r.get("cognome") or "").strip()
            if len(nome) < 2 or len(cognome) < 2:
                continue
            lid = int(r["id"])
            self.persone[lid] = _Persona(lid, nome, cognome, lid in cessati)
        self.token = {lid: _token(f"{p.cognome} {p.nome}") for lid, p in self.persone.items()}
        self.per_cognome: dict[str, list[int]] = {}
        for lid, p in self.persone.items():
            for t in _token(p.cognome):
                self.per_cognome.setdefault(t, []).append(lid)
        self.cf = {
            cf.upper(): lid for cf, lid in DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="")
            .values_list("codice_fiscale", "legacy_anagrafica_id") if lid in self.persone
        }

    def _preferisci_attivi(self, ids: list[int]) -> list[int]:
        attivi = [i for i in ids if not self.persone[i].cessato]
        return attivi if len(attivi) == 1 else ids

    def dal_nome_file(self, nome_file: str) -> tuple[list[int], str]:
        tok = _token(re.sub(r"\.[a-z0-9]{2,4}$", "", nome_file, flags=re.I))
        if not tok:
            return [], ""
        pieni = [lid for lid, t in self.token.items() if t and t <= tok]
        if pieni:
            # «ROSSI MARIO» e «ROSSI MARIO ANTONIO»: vince chi copre più parole del nome.
            massimo = max(len(self.token[i]) for i in pieni)
            pieni = self._preferisci_attivi([i for i in pieni if len(self.token[i]) == massimo])
            return pieni, "nome e cognome nel nome del file"
        cognomi = [t for t in tok if len(t) >= 4 and len(self.per_cognome.get(t, [])) == 1]
        ids = sorted({self.per_cognome[t][0] for t in cognomi})
        if len(ids) == 1:
            return ids, "cognome nel nome del file (unico in anagrafica)"
        return [], ""

    def dal_testo(self, testo_norm: str) -> tuple[list[int], str]:
        from core.lettura_documenti import contiene_parola

        cf = {self.cf[c] for c in _CF_RE.findall(testo_norm.replace(" ", "")) if c in self.cf}
        if cf:
            return sorted(cf), "codice fiscale nel documento"
        tok = set(_PAROLA_RE.findall(testo_norm))
        trovati = []
        for lid, p in self.persone.items():
            if not self.token[lid] <= tok:
                continue
            if contiene_parola(testo_norm, f"{p.cognome} {p.nome}") or contiene_parola(testo_norm, f"{p.nome} {p.cognome}"):
                trovati.append(lid)
        if trovati:
            return self._preferisci_attivi(trovati), "nome e cognome nel documento"
        return [], ""


# ── Corsi ────────────────────────────────────────────────────────────────────

def regole_attive() -> list[tuple[str, int]]:
    from anagrafica.models import AttestatiCartellaRegola

    regole = [(t.casefold().replace("\\", "/"), c) for t, c in
              AttestatiCartellaRegola.objects.filter(is_active=True).values_list("testo", "corso_id")]
    return sorted(regole, key=lambda r: -len(r[0]))


# Temi riconoscibili dalle cartelle: se il corso della riga non c'entra col tema, va controllata
# (attestati antincendio finiti su «Aggiustaggio», RSPP su «CQI»…). Vince il primo tema trovato.
_TEMI_CARTELLA = (
    ("antincendio", ("antincendio", "incendi", "emergenz")),
    ("primo soccorso", ("soccorso", "blsd", "bls")),
    ("blsd", ("blsd", "bls", "soccorso", "defibrill")),
    ("carrell", ("carrell", "muletto")),
    ("carropont", ("carropont", "funi", "gru")),
    ("piattaform", ("piattaform", "ple", "elevabil")),
    ("prepost", ("prepost",)),
    ("aspp", ("aspp", "rspp", "prevenzione e protezione")),
    ("rspp", ("rspp", "prevenzione e protezione", "datore")),
    ("rls", ("rls", "rappresentant")),
    ("dirigent", ("dirigent",)),
    ("dpi", ("dpi", "iii cat", "anticaduta", "otoprotett")),
    ("pes", ("pes", "pei", "pav", "elettric")),
    ("sicurezza lavoratori", ("lavorator", "sicurezza", "asr", "stato regioni", "stato-regioni")),
)


def cartella_non_torna(percorso: str, titolo_corso: str) -> str:
    """Perché la cartella del file non torna col corso ("" = torna o non si sa)."""
    cartelle = "/".join((percorso or "").casefold().replace("\\", "/").split("/")[:-1])
    titolo = (titolo_corso or "").casefold()
    if not cartelle or not titolo:
        return ""
    for tema, alias in _TEMI_CARTELLA:
        if re.search(r"(?<![a-z])" + re.escape(tema) + (r"(?![a-z])" if len(tema) <= 3 else ""), cartelle):
            # Le sigle corte valgono solo come parola intera: «ple» non è «completa».
            if any((re.search(r"(?<![a-z])" + re.escape(a) + r"(?![a-z])", titolo) if len(a) <= 3 else a in titolo)
                   for a in alias):
                return ""
            return f"la cartella parla di «{tema}» ma il corso è «{titolo_corso}»"
    return ""


def righe_cartella_non_torna(lotto) -> list[int]:
    """Righe del lotto (anche già caricate) con la cartella che non torna col corso."""
    return [r.pk for r in lotto.righe.filter(corso__isnull=False, modificata_a_mano=False)
            .select_related("corso").only("pk", "percorso", "corso__titolo")
            if cartella_non_torna(r.percorso, r.corso.titolo)]


def regole_sospette() -> list[dict]:
    """Regole attive col corso che non torna con la sottocartella (o col corso archiviato), con una proposta.

    Esempi visti in produzione: «_PES_PEI» su un corso ESRS, «_Piattaforma Aerea_PLE» su
    «Qualifica Fornitori». La proposta (``suggerisci_corso``) va confermata a mano: niente cambia da solo.
    """
    from anagrafica.models import AttestatiCartellaRegola

    out = []
    for r in AttestatiCartellaRegola.objects.filter(is_active=True).select_related("corso").order_by("testo"):
        perche = cartella_non_torna(f"{r.testo}/x", r.corso.titolo)
        if not perche and (not r.corso.is_active or r.corso.stato == "ARCHIVIATO"):
            perche = f"il corso «{r.corso.titolo}» è archiviato"
        if not perche:
            continue
        proposta = suggerisci_corso(r.testo)
        out.append({"regola": r, "perche": perche,
                    "proposta": proposta if proposta is not None and proposta.pk != r.corso_id else None})
    return out


def corso_da_regole(percorso: str, regole: list[tuple[str, int]]) -> int | None:
    p = percorso.casefold().replace("\\", "/")
    for testo, corso_id in regole:
        if testo and testo in p:
            return corso_id
    return None


def suggerisci_corso(sotto: str):
    """Il corso del catalogo che più probabilmente corrisponde a una sottocartella."""
    from django.db.models import Count, Q

    from anagrafica.models_formazione import TrainingCourse

    basso = sotto.casefold()
    for chiave, alias in ALIAS_CORSI:
        if chiave not in basso:
            continue
        aggiornamento = "aggiornament" in basso
        base = (TrainingCourse.objects.filter(is_active=True).exclude(stato="ARCHIVIATO")
                .annotate(n=Count("record_completamenti")).order_by("-n", "titolo"))
        e_agg = Q(titolo__icontains="aggiornament") | Q(qualifica_effetto="AGGIORNAMENTO")
        # Le parole valgono in ordine (la prima che trova un corso vince); una cartella di
        # aggiornamento preferisce i corsi di aggiornamento, le altre li evitano.
        for a in alias:
            qs = base.filter(titolo__icontains=a)
            scelto = (qs.filter(e_agg).first() if aggiornamento else qs.exclude(e_agg).first()) or qs.first()
            if scelto is not None:
                return scelto
    return None


# ── Date, ore ────────────────────────────────────────────────────────────────

def _data_sicura(g: int, m: int, a: int) -> date | None:
    try:
        d = date(a, m, g)
    except ValueError:
        return None
    return d if 1990 <= a and d <= timezone.localdate() else None


def data_dal_percorso(percorso: str) -> date | None:
    for parte in reversed(_parti(percorso)):
        for i, rx in enumerate(_DATA_FILE_RES):
            for m in rx.finditer(parte):
                g, mm, a = (int(m[1]), int(m[2]), int(m[3])) if i == 0 else (int(m[3]), int(m[2]), int(m[1]))
                d = _data_sicura(g, mm, a)
                if d:
                    return d
    return None


def anno_dal_percorso(percorso: str) -> int | None:
    for parte in reversed(_parti(percorso)):
        m = _ANNO_RE.search(parte)
        if m:
            return int(m[1])
    return None


def data_dal_testo(testo_norm: str, anno: int | None) -> date | None:
    from core.lettura_documenti import data_dopo_etichetta, date_nel_testo

    from .lettura_attestato import _ETICHETTE_COMPLETAMENTO

    oggi = timezone.localdate()
    candidate = []
    for pos, d in date_nel_testo(testo_norm):
        if d > oggi:
            continue
        if "NAT" in testo_norm[max(0, pos - 16):pos]:  # «nato il …»: data di nascita
            continue
        candidate.append(d)
    if anno:
        dell_anno = [d for d in candidate if d.year == anno]
        return max(dell_anno) if dell_anno else None
    etichettata = data_dopo_etichetta(testo_norm, _ETICHETTE_COMPLETAMENTO + (r"PERIODO DI SVOLGIMENTO",))
    if etichettata and etichettata in candidate:
        # Corso su più giorni («il 24/03/2026 e 25/03/2026»): vale l'ultimo giorno.
        return max(d for d in candidate if etichettata <= d <= etichettata + timedelta(days=14))
    return max(candidate) if candidate else None


def ore_dal_nome(nome_file: str) -> Decimal | None:
    m = _ORE_FILE_RE.search(nome_file)
    if not m:
        return None
    try:
        v = Decimal(m[1])
    except InvalidOperation:
        return None
    return v if 0 < v <= 500 else None


# ── Proposta ed esito ────────────────────────────────────────────────────────

def proponi(riga, anagrafica: Anagrafica, regole, lettura=None) -> None:
    """Riempie persona, corso, data, ore, ente e numero della riga (senza salvarla)."""
    from core.lettura_documenti import normalizza

    from .lettura_attestato import _corsi, _ente, _numero, _ore

    testo = normalizza(lettura.testo) if lettura is not None else ""
    riga.testo_leggibile = bool(testo.strip())
    riga.ocr = bool(lettura and lettura.ocr)

    ids, motivo = anagrafica.dal_nome_file(riga.nome_file)
    if not ids and testo:
        ids, motivo = anagrafica.dal_testo(testo)
    riga.legacy_anagrafica_id = ids[0] if len(ids) == 1 else None
    riga.persona_nome = (anagrafica.persone[ids[0]].etichetta if len(ids) == 1 else
                         " / ".join(anagrafica.persone[i].etichetta for i in ids[:4]))[:200]
    riga.motivo_persona = (motivo if len(ids) == 1 else
                           f"{len(ids)} persone possibili" if ids else "")[:120]

    corso_id = corso_da_regole(riga.percorso, regole)
    riga.motivo_corso = "regola della sottocartella" if corso_id else ""
    if not corso_id and testo:
        trovati = _corsi(testo)
        if len(trovati) == 1:
            corso_id, riga.motivo_corso = trovati[0]["id"], "titolo del corso nel documento"
    riga.corso_id = corso_id

    riga.anno = anno_dal_percorso(riga.percorso)
    d = data_dal_percorso(riga.percorso)
    riga.motivo_data = "data nel nome del file" if d else ""
    if d is None and testo:
        d = data_dal_testo(testo, riga.anno)
        riga.motivo_data = "data nel documento" if d else ""
    riga.data_completamento = d
    if d and not riga.anno:
        riga.anno = d.year

    riga.ore = ore_dal_nome(riga.nome_file)
    if riga.ore is None and testo:
        try:
            riga.ore = Decimal(_ore(testo)) if _ore(testo) else None
        except InvalidOperation:
            riga.ore = None
    riga.ente = (_ente(testo) if testo else "")[:200]
    riga.numero = (_numero(testo) if testo else "")[:100]


def valuta(riga) -> None:
    """Esito della riga dalla proposta: collega, crea, da completare, già presente, escluso."""
    from anagrafica.models import AttestatiCartellaRiga as R
    from anagrafica.models_formazione import TrainingEmployeeRecord

    if riga.esito in (R.CARICATO,):
        return
    riga.record = None
    if riga.tipo_documento != R.ATTESTATO and not riga.modificata_a_mano:
        riga.esito = R.ESCLUSO
        if not (riga.testo_letto and riga.nota.startswith("Letto:")):
            riga.nota = f"Non è un attestato ({riga.get_tipo_documento_display().lower()})."
        return
    if riga.sha256 and R.objects.filter(sha256=riga.sha256, esito=R.CARICATO).exclude(pk=riga.pk).exists():
        riga.esito, riga.nota = R.GIA_PRESENTE, "Lo stesso file è già stato caricato."
        return
    if not riga.legacy_anagrafica_id:
        riga.esito = R.INCERTO
        riga.nota = ("Più persone possibili: scegli il dipendente." if riga.persona_nome
                     else "Dipendente non riconosciuto: sceglilo.")
        return
    if not riga.corso_id:
        riga.esito, riga.nota = R.INCERTO, "Corso non riconosciuto: assegna la sottocartella a un corso o sceglilo."
        return
    if not riga.modificata_a_mano:
        from anagrafica.models_formazione import TrainingCourse

        titolo = TrainingCourse.objects.filter(pk=riga.corso_id).values_list("titolo", flat=True).first() or ""
        problema = cartella_non_torna(riga.percorso, titolo)
        if problema:
            riga.esito = R.INCERTO
            riga.nota = f"Da controllare: {problema}. Correggi il corso, o salva la riga così per confermarla."[:300]
            return
        if riga.tipo_dal_testo:
            riga.esito = R.INCERTO
            riga.nota = ("Riconosciuto dal testo (dal percorso non era un attestato): controlla persona, corso e "
                         "data, poi salva la riga o «Rimetti in valutazione» per confermarla.")
            return

    esistenti = TrainingEmployeeRecord.objects.filter(
        corso_id=riga.corso_id, legacy_anagrafica_id=riga.legacy_anagrafica_id,
    ).select_related("attestato")
    if riga.data_completamento is None:
        if riga.anno:
            nell_anno = [r for r in esistenti if r.data_completamento.year == riga.anno]
            if len(nell_anno) == 1:
                riga.data_completamento = nell_anno[0].data_completamento
                riga.motivo_data = "data del completamento già registrato in quell'anno"
        if riga.data_completamento is None:
            riga.esito = R.INCERTO
            riga.nota = (f"C'è solo l'anno ({riga.anno}): indica la data del corso." if riga.anno
                         else "Data del corso non trovata: indicala.")
            return

    if not riga.modificata_a_mano:
        from .formazione_integrita import date_ingresso

        ingresso = date_ingresso([riga.legacy_anagrafica_id]).get(riga.legacy_anagrafica_id)
        if ingresso and riga.data_completamento < ingresso:
            riga.esito = R.INCERTO
            riga.nota = (f"Data del corso ({riga.data_completamento:%d/%m/%Y}) prima dell'assunzione "
                         f"({ingresso:%d/%m/%Y}): controlla la data, o salva la riga così se è formazione fatta prima.")
            return
    vicini = sorted(
        (r for r in esistenti if abs((r.data_completamento - riga.data_completamento).days) <= TOLLERANZA_GIORNI),
        key=lambda r: abs((r.data_completamento - riga.data_completamento).days),
    )
    if vicini:
        record = vicini[0]
        riga.record = record
        certificato = getattr(record, "attestato", None)
        if certificato is not None and certificato.file_attestato_id:
            riga.esito = R.GIA_PRESENTE
            riga.nota = f"Il completamento del {record.data_completamento:%d/%m/%Y} ha già il suo attestato."
            return
        riga.esito = R.COLLEGA
        riga.nota = f"Si collega al completamento del {record.data_completamento:%d/%m/%Y}."
        return
    riga.esito = R.CREA
    riga.nota = "Nuovo completamento storico" + (" (persona cessata)." if "(cessato)" in riga.persona_nome else ".")


# ── Fase 1: elenco ───────────────────────────────────────────────────────────

def _scansiona(radice: str):
    """(percorso relativo, dimensione, data) dei file utili, senza aprirli."""
    pila = [radice]
    while pila:
        corrente = pila.pop()
        try:
            voci = list(os.scandir(corrente))
        except OSError:
            logger.warning("Cartella attestati: %s non leggibile", corrente)
            continue
        for v in voci:
            try:
                if v.is_dir(follow_symlinks=False):
                    pila.append(v.path)
                    continue
                if Path(v.name).suffix.lower() not in ESTENSIONI:
                    continue
                st = v.stat(follow_symlinks=False)
            except OSError:
                continue
            yield os.path.relpath(v.path, radice), st.st_size, datetime.fromtimestamp(st.st_mtime).date()


def gia_letti(lotto) -> set[tuple[str, int, date | None]]:
    """(percorso, dimensione, data) dei file già letti in letture precedenti della stessa cartella.

    Per la rilettura «solo file nuovi o cambiati» (n.55/62): un file con lo stesso percorso,
    la stessa dimensione e la stessa data non si rilegge. Contano solo le righe lette davvero
    (impronta presente, non «file non leggibile»).
    """
    from anagrafica.models import AttestatiCartellaRiga as R

    qs = (R.objects.filter(lotto__cartella__iexact=lotto.cartella).exclude(lotto=lotto)
          .exclude(sha256="").exclude(sha256="-" * 64)
          .values_list("percorso", "dimensione", "data_file"))
    return {(p.casefold().replace("\\", "/"), d, g) for p, d, g in qs}


def elenca(lotto) -> int:
    from anagrafica.models import AttestatiCartellaRiga as R

    righe = []
    visti = gia_letti(lotto) if lotto.solo_nuovi else set()
    saltati = 0
    for rel, dim, giorno in _scansiona(lotto.cartella):
        if len(rel) > 500:
            continue
        if visti and (rel.casefold().replace("\\", "/"), min(dim, 2**31 - 1), giorno) in visti:
            saltati += 1
            continue
        tipo = tipo_documento(rel)
        if escluso(rel):
            tipo = R.ALTRO
        righe.append(R(
            lotto=lotto, percorso=rel, dimensione=min(dim, 2**31 - 1), data_file=giorno, sha256="",
            tipo_documento=tipo, storico=storico(rel), sottocartella=sottocartella(rel)[:200],
        ))
    R.objects.bulk_create(righe, batch_size=500)
    if lotto.solo_nuovi:
        lotto.file_saltati = saltati
        lotto.save(update_fields=["file_saltati", "aggiornato_il"])
    return len(righe)


# ── Fase 2: lettura ──────────────────────────────────────────────────────────

def _impronta(dati: bytes) -> str:
    return hashlib.sha256(dati).hexdigest()


def leggi_blocco(lotto, tempo: float = TEMPO_BLOCCO) -> bool:
    """Legge le righe non ancora lette per ``tempo`` secondi. True se ne restano."""
    from anagrafica.models import AttestatiCartellaRiga as R
    from core.lettura_documenti import DocumentoNonLeggibile, leggi, normalizza

    inizio = time.monotonic()
    anagrafica = Anagrafica()
    regole = regole_attive()
    # Niente .iterator(): su SQL Server il cursore aperto si rompe ai save() nel ciclo (HY010).
    for riga in list(lotto.righe.filter(sha256="").order_by("pk")):
        if time.monotonic() - inizio > tempo:
            return True
        percorso = dentro(lotto.cartella, riga.percorso)
        try:
            if percorso is None:
                raise OSError("percorso fuori dalla cartella")
            dati = percorso.read_bytes()
        except OSError as exc:
            riga.sha256 = "-" * 64
            riga.esito, riga.nota = R.ERRORE, f"File non leggibile: {exc}"[:300]
            riga.save()
            continue
        riga.sha256 = _impronta(dati)
        lettura = None
        if da_leggere(riga):
            if len(dati) > MAX_BYTES:
                riga.nota = "File troppo grande per la lettura del testo."
            else:
                try:
                    lettura = leggi(dati)
                except DocumentoNonLeggibile as exc:
                    riga.nota = str(exc)[:300]
                except Exception:  # noqa: BLE001 — un file storto non ferma gli altri
                    logger.warning("Cartella attestati: lettura fallita %s", riga.percorso, exc_info=True)
            riga.testo_letto = True
            if riga.tipo_documento == R.ALTRO:
                testo = normalizza(lettura.testo) if lettura is not None else ""
                riga.testo_leggibile = bool(testo.strip())
                riga.ocr = bool(lettura and lettura.ocr)
                si, perche = attestato_dal_testo(testo)
                if si:
                    riga.tipo_documento, riga.tipo_dal_testo = R.ATTESTATO, True
                elif len(dati) <= MAX_BYTES:
                    riga.nota = perche
            if riga.tipo_documento == R.ATTESTATO:
                proponi(riga, anagrafica, regole, lettura)
        valuta(riga)
        riga.save()
        lotto.file_letti = lotto.righe.exclude(sha256="").count()
        lotto.save(update_fields=["file_letti", "aggiornato_il"])
    return False


def altro_da_leggere(lotto):
    """Righe «Altro» escluse e mai aperte (lette prima che il portale aprisse anche questi file)."""
    from anagrafica.models import AttestatiCartellaRiga as R

    qs = (lotto.righe.filter(tipo_documento=R.ALTRO, esito=R.ESCLUSO, testo_letto=False, modificata_a_mano=False)
          .exclude(sha256="").only("pk", "percorso", "tipo_documento"))
    return [r.pk for r in qs if not escluso(r.percorso)]


def rimetti_in_lettura_altro(lotto) -> int:
    """Rimette in coda di lettura i file «Altro» mai aperti; il worker li legge come gli altri."""
    from anagrafica.models import AttestatiCartellaRiga as R

    ids = altro_da_leggere(lotto)
    for i in range(0, len(ids), 500):
        R.objects.filter(pk__in=ids[i:i + 500]).update(sha256="", nota="")
    return len(ids)


def rivaluta(lotto, solo_non_manuali: bool = True) -> int:
    """Rifà la proposta del corso e l'esito (dopo un cambio di regole), senza rileggere i file."""
    from anagrafica.models import AttestatiCartellaRiga as R

    regole = regole_attive()
    n = 0
    qs = lotto.righe.exclude(esito__in=(R.CARICATO, R.ERRORE)).exclude(sha256="")
    if solo_non_manuali:
        qs = qs.filter(modificata_a_mano=False)
    for riga in list(qs.order_by("pk")):  # niente .iterator(): HY010 su SQL Server coi save()
        corso_id = corso_da_regole(riga.percorso, regole)
        if corso_id:
            riga.corso_id, riga.motivo_corso = corso_id, "regola della sottocartella"
        valuta(riga)
        riga.save()
        n += 1
    return n


# ── Fase 3: caricamento ──────────────────────────────────────────────────────

def _crea_record(riga, user):
    from anagrafica.models_formazione import TrainingEmployeeRecord
    from anagrafica.views import _crea_record_diretto

    record = _crea_record_diretto(
        riga.corso, riga.legacy_anagrafica_id, data_completamento=riga.data_completamento,
        ore_frequentate=riga.ore, idoneo=True, erogato_da=riga.ente,
        note=f"Storico dalla cartella attestati: {riga.percorso}"[:500], created_by=user,
    )
    if record is None:  # creato nel frattempo (stesso giorno): si collega a quello
        record = TrainingEmployeeRecord.objects.filter(
            corso_id=riga.corso_id, legacy_anagrafica_id=riga.legacy_anagrafica_id,
            data_completamento=riga.data_completamento,
        ).first()
    return record


def carica_riga(riga, user) -> None:
    from anagrafica.models import AttestatiCartellaRiga as R
    from anagrafica.models_formazione import TrainingCertificate

    from .attestato_pdf import archivia_attestato_caricato

    percorso = dentro(riga.lotto.cartella, riga.percorso)
    if percorso is None:
        raise OSError("percorso fuori dalla cartella")
    dati = percorso.read_bytes()
    if _impronta(dati) != riga.sha256:
        raise OSError("il file è cambiato dopo la lettura: rileggi la cartella")
    with transaction.atomic():
        record = riga.record if riga.esito == R.COLLEGA and riga.record_id else _crea_record(riga, user)
        if record is None:
            raise ValueError("completamento non creato")
        file = ContentFile(dati, name=riga.nome_file)
        mime = "application/pdf" if dati[:5] == b"%PDF-" else (mimetypes.guess_type(riga.nome_file)[0] or "")
        doc = archivia_attestato_caricato(
            record, file, user=user, force=False, mime=mime,
            descrizione=("Attestato dalla cartella storica" + (f" — {riga.ente}" if riga.ente else ""))[:255],
        )
        certificato = getattr(record, "attestato", None)
        if certificato is None:
            TrainingCertificate.objects.create(
                record=record, legacy_anagrafica_id=record.legacy_anagrafica_id,
                numero_attestato=riga.numero, data_rilascio=record.data_completamento,
                rilasciato_da=riga.ente, file_attestato=doc, created_by=user,
                note=f"Dalla cartella: {riga.percorso}"[:1000],
            )
        elif not certificato.file_attestato_id:
            certificato.file_attestato = doc
            if not certificato.numero_attestato and riga.numero:
                certificato.numero_attestato = riga.numero
            if not certificato.rilasciato_da and riga.ente:
                certificato.rilasciato_da = riga.ente
            certificato.save()
        riga.record, riga.documento = record, doc
        riga.esito, riga.nota = R.CARICATO, f"Caricato sul completamento del {record.data_completamento:%d/%m/%Y}."
        riga.save()


def carica_blocco(lotto, user, tempo: float = TEMPO_BLOCCO) -> bool:
    """Carica le righe confermate per ``tempo`` secondi. True se ne restano."""
    from anagrafica.models import AttestatiCartellaRiga as R

    inizio = time.monotonic()
    for riga in (lotto.righe.filter(esito__in=R.ESITI_DA_CARICARE)
                 .select_related("corso", "record", "lotto").order_by("pk")):
        if time.monotonic() - inizio > tempo:
            return True
        try:
            carica_riga(riga, user)
        except Exception as exc:  # noqa: BLE001 — una riga storta non ferma le altre
            logger.warning("Cartella attestati: caricamento fallito %s", riga.percorso, exc_info=True)
            R.objects.filter(pk=riga.pk).update(esito=R.ERRORE, nota=f"Caricamento non riuscito: {exc}"[:300])
        lotto.file_caricati = lotto.righe.filter(esito=R.CARICATO).count()
        lotto.save(update_fields=["file_caricati", "aggiornato_il"])
    return False


# ── Controllo prima di caricare ──────────────────────────────────────────────

#: Distanza sotto la quale un completamento nuovo accanto a uno già registrato nello stesso corso
#: è probabilmente lo stesso corso con la data sbagliata (sopra è un rinnovo vero).
VICINO_GIORNI = 180

#: chiave → (titolo, cosa vuol dire, cosa fare, vale anche sulle righe confermate a mano)
CONTROLLI_PRIMA = {
    "corso_archiviato": (
        "Corso archiviato o disattivato",
        "Il completamento finirebbe in un corso che non si usa più (per esempio accorpato in Corsi doppi).",
        "Scegli il corso giusto nella riga o correggi la regola della sottocartella.", True),
    "data_futura": (
        "Data nel futuro",
        "Un corso non può essere fatto in una data che deve ancora venire: di solito è letta male dal file.",
        "Correggi la data nella riga.", True),
    "stesso_file": (
        "Lo stesso file due volte",
        "Lo stesso documento (stessa impronta) sta in più cartelle: si caricherebbe due volte.",
        "Tieni una riga sola: escludi le altre («Tipo» diverso da Attestato).", True),
    "stesso_completamento": (
        "Due file per lo stesso completamento",
        "Due righe danno la stessa persona, lo stesso corso e la stessa data: il secondo file non avrebbe dove andare.",
        "Tieni il file giusto ed escludi l'altro, o correggi la data di uno dei due.", True),
    "troppo_giovane": (
        "Persona troppo giovane alla data del corso",
        "Alla data del corso la persona aveva meno di 15 anni: il file è della persona sbagliata (omonimo) o la "
        "data è sbagliata.",
        "Correggi la persona o la data; se è giusto, salva la riga così per confermarla.", False),
    "dopo_cessazione": (
        "Data dopo la cessazione",
        "La data del corso viene dopo la fine del rapporto: persona o data sbagliata.",
        "Correggi la persona o la data; se è giusto, salva la riga così per confermarla.", False),
    "vicino_a_esistente": (
        "Accanto a un completamento già registrato",
        f"Si creerebbe un secondo completamento dello stesso corso a meno di {VICINO_GIORNI} giorni da uno che c'è "
        "già: di solito è lo stesso corso con la data letta male (un rinnovo vero è più lontano).",
        "Metti la data del completamento che c'è già (la riga si collegherà a quello) o salva la riga così se sono "
        "due corsi diversi.", False),
}


def controllo_prima_di_caricare(lotto) -> dict:
    """Cosa farà «Carica» e quali righe pronte hanno un avviso, senza scrivere niente.

    Le righe con avviso non si caricano: «Carica» le passa in «Da completare» con il motivo.
    Gli avvisi «soft» (età, cessazione, vicino a un completamento) non valgono sulle righe già
    confermate a mano; gli altri valgono sempre.
    """
    from collections import Counter, defaultdict

    from anagrafica.models import (
        AttestatiCartellaRiga as R,
        DipendenteAnagraficaAziendale,
        DipendenteAnagraficaCivile,
    )
    from anagrafica.models_formazione import TrainingEmployeeRecord

    from .formazione_integrita import ETA_MINIMA_CORSO, _eta_al

    oggi = timezone.localdate()
    righe = list(lotto.righe.filter(esito__in=R.ESITI_DA_CARICARE).select_related("corso").order_by("pk"))
    persone = {r.legacy_anagrafica_id for r in righe if r.legacy_anagrafica_id}
    nascite = dict(DipendenteAnagraficaCivile.objects.filter(legacy_anagrafica_id__in=list(persone),
                                                             data_nascita__isnull=False)
                   .values_list("legacy_anagrafica_id", "data_nascita")) if persone else {}
    cessazioni = dict(DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id__in=list(persone),
                                                                   data_cessazione__isnull=False)
                      .values_list("legacy_anagrafica_id", "data_cessazione")) if persone else {}
    esistenti: dict[tuple, list] = defaultdict(list)
    crea = [r for r in righe if r.esito == R.CREA]
    if crea:
        for lid, corso_id, d in (TrainingEmployeeRecord.objects
                                 .filter(legacy_anagrafica_id__in={r.legacy_anagrafica_id for r in crea},
                                         corso_id__in={r.corso_id for r in crea})
                                 .values_list("legacy_anagrafica_id", "corso_id", "data_completamento")):
            if d:
                esistenti[(lid, corso_id)].append(d)
    per_sha = Counter(r.sha256 for r in righe if r.sha256)
    per_completamento = Counter((r.legacy_anagrafica_id, r.corso_id, r.data_completamento) for r in crea)

    avvisi: dict[int, list[str]] = defaultdict(list)
    for r in righe:
        trovati = []
        if r.corso_id and (r.corso.stato == "ARCHIVIATO" or not r.corso.is_active):
            trovati.append("corso_archiviato")
        if r.data_completamento and r.data_completamento > oggi:
            trovati.append("data_futura")
        if r.sha256 and per_sha[r.sha256] > 1:
            trovati.append("stesso_file")
        if r.esito == R.CREA and per_completamento[(r.legacy_anagrafica_id, r.corso_id, r.data_completamento)] > 1:
            trovati.append("stesso_completamento")
        if not r.modificata_a_mano and r.data_completamento:
            nascita = nascite.get(r.legacy_anagrafica_id)
            if nascita and _eta_al(nascita, r.data_completamento) < ETA_MINIMA_CORSO:
                trovati.append("troppo_giovane")
            fine = cessazioni.get(r.legacy_anagrafica_id)
            if fine and r.data_completamento > fine:
                trovati.append("dopo_cessazione")
            if r.esito == R.CREA:
                distanze = [abs((d - r.data_completamento).days) for d in esistenti.get((r.legacy_anagrafica_id,
                                                                                         r.corso_id), [])]
                if any(TOLLERANZA_GIORNI < x < VICINO_GIORNI for x in distanze):
                    trovati.append("vicino_a_esistente")
        if trovati:
            avvisi[r.pk] = trovati

    controlli = []
    for chiave, (titolo, testo, cosa_fare, _sempre) in CONTROLLI_PRIMA.items():
        suoi = [r for r in righe if chiave in avvisi.get(r.pk, [])]
        if suoi:
            controlli.append({"chiave": chiave, "titolo": titolo, "testo": testo, "cosa_fare": cosa_fare,
                              "n": len(suoi), "righe": suoi[:30]})
    pronte = [r for r in righe if r.pk not in avvisi]
    return {
        "totale": len(righe), "con_avviso": len(avvisi), "pronte": len(pronte),
        "crea": sum(1 for r in pronte if r.esito == R.CREA),
        "collega": sum(1 for r in pronte if r.esito == R.COLLEGA),
        "persone": len({r.legacy_anagrafica_id for r in pronte}),
        "corsi": len({r.corso_id for r in pronte}),
        "controlli": controlli, "avvisi": dict(avvisi),
    }


def metti_da_parte_con_avviso(lotto) -> int:
    """Passa in «Da completare» le righe pronte che hanno un avviso, con il motivo nella nota.
    Lo chiama «Carica» prima di partire: così si caricano solo le righe controllate."""
    from anagrafica.models import AttestatiCartellaRiga as R

    esito = controllo_prima_di_caricare(lotto)
    n = 0
    for pk, chiavi in esito["avvisi"].items():
        motivi = "; ".join(CONTROLLI_PRIMA[k][0].lower() for k in chiavi)
        cosa = CONTROLLI_PRIMA[chiavi[0]][2]
        R.objects.filter(pk=pk, esito__in=R.ESITI_DA_CARICARE).update(
            esito=R.INCERTO, nota=f"Controllo prima di caricare: {motivi}. {cosa}"[:300])
        n += 1
    return n


# ── Riepiloghi per la pagina ─────────────────────────────────────────────────

def riepilogo(lotto) -> dict:
    from django.db.models import Count

    from anagrafica.models import AttestatiCartellaRiga as R

    per_esito = dict(lotto.righe.values_list("esito").annotate(n=Count("id")).values_list("esito", "n"))
    regole = regole_attive()
    cartelle = []
    for sotto, n in (lotto.righe.filter(tipo_documento=R.ATTESTATO).values("sottocartella")
                     .annotate(n=Count("id")).values_list("sottocartella", "n").order_by("sottocartella")):
        corso_id = corso_da_regole(f"{sotto}/x", regole) if sotto else None
        cartelle.append({"sottocartella": sotto, "n": n, "corso_id": corso_id})
    return {"per_esito": per_esito, "cartelle": cartelle,
            "da_caricare": sum(per_esito.get(e, 0) for e in R.ESITI_DA_CARICARE)}


# ── Persone non riconosciute e proposte ─────────────────────────────────────

# Parole dei nomi di file che non sono nomi di persona (corsi, mesi, sigle, articoli).
_NON_NOME = set("""
ATTESTATO ATTESTATI ATTESTAZIONE CERTIFICATO CERTIFICATI CORSO CORSI FORMAZIONE AGGIORNAMENTO AGG AGGIORN
LAVORATORI LAVORATORE RISCHIO ALTO MEDIO BASSO ORE ANTINCENDIO PRIMO SOCCORSO RSPP ASPP RLS BLSD BLS
PREPOSTO PREPOSTI DIRIGENTE DIRIGENTI DATORE LAVORO MODULO MOD SICUREZZA GENERALE SPECIFICA SPECIFICO
PARTE DPI III CAT CATEGORIA CARRELLI CARRELLO ELEVATORI ELEVATORE MULETTO MULETTI FUNI CATENE CARROPONTE
CARROPONTI GRU PLE PIATTAFORME PIATTAFORMA ELEVABILI PES PAV PEI LIVELLO LIV ADDETTO ADDETTI SQUADRA
EMERGENZA EMERGENZE SCAN SCANSIONE DOC COPIA DEL DELLA DELLO DEI DEGLI DI DA LA LE LO IL GLI PER CON ED AL
AI ALLA NOVICROM SRL SPA ACCORDO STATO REGIONI ASR ART DLGS GEN FEB MAR APR MAG GIU LUG AGO SET OTT NOV DIC
GENNAIO FEBBRAIO MARZO APRILE MAGGIO GIUGNO LUGLIO AGOSTO SETTEMBRE OTTOBRE NOVEMBRE DICEMBRE MANDOWN
AZOTO SPAZI CONFINATI ENERGY MANAGER FORMATORE UNI EX OLD SUPERATO NUOVO VECCHIO FINALE TEST VERIFICA
PDF JPG JPEG PNG TIF TIFF FRONTE RETRO PAG PAGINA ORIGINALE FIRMATO FIRMA ESAME TEORICO PRATICO PRATICA
TEORIA ADDESTRAMENTO OPERATORE OPERATORI ELETTRICO ELETTRICI ESPERTA AVVERTITA SALDATORE SALDATURA
""".split())


def nome_dal_file(percorso: str) -> str:
    """«COGNOME NOME» come si legge nel nome del file, tolte date, numeri e parole dei corsi.

    È solo una lettura del nome del file (da controllare): "" se non resta almeno nome e cognome.
    """
    from core.lettura_documenti import normalizza

    parti = _parti(percorso)
    if not parti:
        return ""
    cartelle = set()
    for c in parti[:-1]:
        cartelle |= _token(c)
    base = re.sub(r"\.[a-z0-9]{2,4}$", "", parti[-1], flags=re.I)
    parole = [t for t in _PAROLA_RE.findall(normalizza(base))
              if len(t) > 1 and t not in _NON_NOME and t not in cartelle]
    visti: list[str] = []
    for t in parole:
        if t not in visti:
            visti.append(t)
    return " ".join(visti[:4]) if len(visti) >= 2 else ""


def persone_non_riconosciute(lotto) -> list[dict]:
    """File «Da completare» senza nessun dipendente possibile, raggruppati per nome letto nel file.

    Senza nome nel file il gruppo è la cartella (es. la formazione di un consulente esterno).
    """
    from anagrafica.models import AttestatiCartellaRiga as R

    gruppi: dict[str, dict] = {}
    righe = (lotto.righe.filter(esito=R.INCERTO, legacy_anagrafica_id__isnull=True, motivo_persona="")
             .only("pk", "percorso", "data_completamento", "anno", "sottocartella").order_by("percorso"))
    for r in righe:
        nome = nome_dal_file(r.percorso)
        chiave = nome or f"cartella::{r.cartella_relativa}"
        g = gruppi.setdefault(chiave, {"nome": nome, "cartella": "" if nome else r.cartella_relativa,
                                       "righe": [], "cartelle": set(), "ultima": None})
        g["righe"].append(r.pk)
        g["cartelle"].add(r.sottocartella or "(cartella principale)")
        d = r.data_completamento or (date(r.anno, 12, 31) if r.anno else None)
        if d and (g["ultima"] is None or d > g["ultima"]):
            g["ultima"] = d
    out = []
    for g in gruppi.values():
        parole = g["nome"].split()
        g["cognome"], g["nome_proprio"] = (parole[0], " ".join(parole[1:])) if parole else ("", "")
        g["cartelle"] = sorted(g["cartelle"])
        g["n"] = len(g["righe"])
        out.append(g)
    out.sort(key=lambda g: (not g["nome"], -g["n"], g["nome"] or g["cartella"]))
    return out


def proposte_persona(riga, anagrafica: Anagrafica, limite: int = 4) -> list[dict]:
    """Dipendenti con lo stesso cognome (o quasi) di una parola del nome del file: solo proposte."""
    import difflib

    if riga.legacy_anagrafica_id:
        return []
    parole = [t for t in _token(re.sub(r"\.[a-z0-9]{2,4}$", "", riga.nome_file, flags=re.I))
              if len(t) >= 3 and t not in _NON_NOME]
    trovati: dict[int, str] = {}
    for t in parole:
        for lid in anagrafica.per_cognome.get(t, []):
            trovati.setdefault(lid, "stesso cognome nel nome del file")
    if len(trovati) < limite:
        cognomi = list(anagrafica.per_cognome)
        for t in parole:
            if len(t) < 5:
                continue
            for simile in difflib.get_close_matches(t, cognomi, n=2, cutoff=0.85):
                for lid in anagrafica.per_cognome[simile]:
                    trovati.setdefault(lid, f"cognome simile («{t.title()}» nel file)")
    ordine = sorted(trovati, key=lambda i: (anagrafica.persone[i].cessato, anagrafica.persone[i].etichetta))
    return [{"id": i, "nome": anagrafica.persone[i].etichetta, "motivo": trovati[i]} for i in ordine[:limite]]


def proposte_data(riga, massimo: int = 3) -> list[dict]:
    """Con solo l'anno: le date in cui quel corso risulta fatto in quell'anno (da tutti), se poche."""
    from django.db.models import Count

    from anagrafica.models_formazione import TrainingEmployeeRecord

    if riga.data_completamento or not riga.anno or not riga.corso_id:
        return []
    date_ = list(TrainingEmployeeRecord.objects.filter(corso_id=riga.corso_id, data_completamento__year=riga.anno)
                 .values("data_completamento").annotate(n=Count("id")).order_by("data_completamento"))
    if not date_ or len(date_) > massimo:
        return []
    return [{"data": d["data_completamento"], "n": d["n"]} for d in date_]


def aggiungi_ex_dipendente(cognome: str, nome: str, data_cessazione: date, user) -> int:
    """Crea la persona in anagrafica come cessata (senza account) e ne restituisce l'id.

    ValueError se in anagrafica c'è già qualcuno con lo stesso nome e cognome: si usa quello.
    """
    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_anagrafica import generate_username, upsert_anagrafica_dipendente

    cognome, nome = (cognome or "").strip(), (nome or "").strip()
    if len(cognome) < 2 or len(nome) < 2:
        raise ValueError("Servono cognome e nome.")
    chiave = _token(f"{cognome} {nome}")
    an = Anagrafica()
    for lid, tok in an.token.items():
        if tok == chiave:
            raise ValueError(f"In anagrafica c'è già {an.persone[lid].etichetta}: usa «È un dipendente».")
    from core.legacy_models import AnagraficaDipendente

    alias_esistenti = set(AnagraficaDipendente.objects.exclude(aliasusername="").exclude(aliasusername__isnull=True)
                          .values_list("aliasusername", flat=True))
    with transaction.atomic():
        riga = upsert_anagrafica_dipendente(
            aliasusername=generate_username(nome, cognome, alias_esistenti),
            nome=nome, cognome=cognome, attivo=False, utente_id=None,
        )
        lid = int(riga.get("id") or 0)
        if not lid:
            raise ValueError("Persona non creata.")
        az, _ = DipendenteAnagraficaAziendale.objects.get_or_create(legacy_anagrafica_id=lid)
        az.data_cessazione = data_cessazione
        az.updated_by = user
        az.save()
    return lid


def completamenti_senza_attestato(limite: int = 30) -> list[dict]:
    """Per corso: completamenti validi senza file di attestato (i buchi da colmare)."""
    from django.db.models import Count, Q

    from anagrafica.models_formazione import TrainingCourse

    righe = (TrainingCourse.objects.filter(is_active=True)
             .annotate(tot=Count("record_completamenti", distinct=True),
                       senza=Count("record_completamenti", distinct=True,
                                   filter=Q(record_completamenti__attestato__isnull=True)
                                   | Q(record_completamenti__attestato__file_attestato__isnull=True)))
             .filter(senza__gt=0).order_by("-senza", "titolo")[:limite])
    return [{"corso": c, "tot": c.tot, "senza": c.senza} for c in righe]


def lotto_fermo(lotto) -> bool:
    return lotto.in_lavorazione and timezone.now() - lotto.aggiornato_il > FERMO_DOPO


# ── Attestati già caricati nel corso sbagliato: spostamento nel corso della regola ──

TIPO_FOTO_SPOSTA = "SPOSTA_ATTESTATI_CORSO"
MAX_SPOSTA_PER_VOLTA = 80


def da_spostare(lotto) -> list[dict]:
    """Righe caricate con la cartella che non torna col corso, per cui una regola delle
    sottocartelle indica un corso che invece torna: ``{"riga", "da", "a"}``."""
    from anagrafica.models import AttestatiCartellaRiga as R
    from anagrafica.models_formazione import TrainingCourse

    ids = righe_cartella_non_torna(lotto)
    if not ids:
        return []
    regole = regole_attive()
    righe = list(R.objects.filter(pk__in=ids, esito=R.CARICATO, record__isnull=False)
                 .select_related("corso").order_by("percorso"))
    mete = {r.pk: corso_da_regole(r.percorso, regole) for r in righe}
    corsi = TrainingCourse.objects.in_bulk({c for c in mete.values() if c})
    out = []
    for r in righe:
        meta = corsi.get(mete[r.pk])
        if meta is None or meta.pk == r.corso_id or cartella_non_torna(r.percorso, meta.titolo):
            continue
        out.append({"riga": r, "da": r.corso, "a": meta})
    return out


def gruppi_da_spostare(lotto) -> list[dict]:
    """:func:`da_spostare` raggruppato per (corso di adesso → corso della regola)."""
    gruppi: dict[tuple, dict] = {}
    for x in da_spostare(lotto):
        g = gruppi.setdefault((x["da"].pk, x["a"].pk), {"da": x["da"], "a": x["a"], "n": 0,
                                                         "cartelle": set(), "chiave": f"{x['da'].pk}:{x['a'].pk}"})
        g["n"] += 1
        g["cartelle"].add("/".join(x["riga"].percorso.replace("\\", "/").split("/")[:-1])[:80])
    out = sorted(gruppi.values(), key=lambda g: -g["n"])
    for g in out:
        g["cartelle"] = sorted(g["cartelle"])[:4]
    return out


def sposta_nel_corso_della_regola(lotto, chiavi, user) -> dict:
    """Sposta gli attestati dei gruppi ``chiavi`` («da:a») nel corso della regola, al massimo
    :data:`MAX_SPOSTA_PER_VOLTA` per volta. Per ogni attestato, prima una foto (ripristinabile):

    - il completamento giusto è quello della persona nel corso della regola alla stessa data
      (± tolleranza), altrimenti si crea come fa «Carica»;
    - l'attestato (certificato e file) passa al completamento giusto, se non ne ha già uno;
    - il completamento sbagliato si annulla con il motivo se l'aveva creato «Carica»; se c'era
      già prima (l'attestato era stato solo collegato) resta, senza l'attestato.
    """
    from anagrafica.models import DipendenteQualifica
    from anagrafica.models_formazione import TrainingCertificate, TrainingEmployeeRecord

    from . import formazione_integrita as fi
    from .formazione_foto import crea_foto, nuovo_giro

    chiavi = set(chiavi)
    righe = [x for x in da_spostare(lotto) if f"{x['da'].pk}:{x['a'].pk}" in chiavi]
    restano = max(0, len(righe) - MAX_SPOSTA_PER_VOLTA)
    righe = righe[:MAX_SPOSTA_PER_VOLTA]
    giro = nuovo_giro()
    esito = {"spostati": 0, "creati": 0, "collegati": 0, "annullati": 0, "restano": restano, "giro": giro}
    for x in righe:
        riga, da, meta = x["riga"], x["da"], x["a"]
        vecchio = riga.record
        cert = TrainingCertificate.objects.filter(record=vecchio).first()
        creato_da_carica = (vecchio.sessione_id is None
                            and (vecchio.note or "").startswith("Storico dalla cartella attestati"))
        oggetti = [riga, vecchio] + ([cert] if cert else []) + list(
            DipendenteQualifica.objects.filter(record_formazione=vecchio))
        with transaction.atomic():
            foto = crea_foto(
                TIPO_FOTO_SPOSTA, oggetti, user=user, giro=giro,
                etichetta=f"{riga.nome_file} · {da.codice} → {meta.codice} · {meta.titolo}"[:255],
                descrizione=f"Attestato spostato nel corso della regola: {da.codice} → {meta.codice}",
                persone=[riga.legacy_anagrafica_id],
            )
            vicini = sorted(
                (r for r in TrainingEmployeeRecord.objects.filter(corso=meta, legacy_anagrafica_id=vecchio.legacy_anagrafica_id)
                 if abs((r.data_completamento - vecchio.data_completamento).days) <= TOLLERANZA_GIORNI),
                key=lambda r: abs((r.data_completamento - vecchio.data_completamento).days))
            if vicini:
                giusto, nuovo = vicini[0], False
                esito["collegati"] += 1
            else:
                riga.corso = meta
                if riga.data_completamento is None:
                    riga.data_completamento = vecchio.data_completamento
                giusto, nuovo = _crea_record(riga, user), True
                esito["creati"] += 1
                foto.chiavi = (foto.chiavi + "\n" if foto.chiavi else "") + f"nuovo:anagrafica.trainingemployeerecord:{giusto.pk}"
                foto.save(update_fields=["chiavi"])
            if cert and not TrainingCertificate.objects.filter(record=giusto).exists():
                TrainingCertificate.objects.filter(pk=cert.pk).update(record=giusto)
            if creato_da_carica:
                fi.annulla_record(vecchio, user, (
                    f"Attestato della cartella «{riga.percorso[:120]}» caricato sul corso sbagliato "
                    f"{da.codice}: spostato nel corso {meta.codice} (regola della sottocartella)."))
                esito["annullati"] += 1
            riga.corso, riga.record = meta, giusto
            riga.motivo_corso = "regola della sottocartella"
            riga.nota = (f"Spostato dal corso {da.codice} al corso {meta.codice}"
                         + (" (completamento nuovo)." if nuovo else " (collegato al completamento che c'era).")) [:300]
            riga.save(update_fields=["corso", "record", "motivo_corso", "nota", "data_completamento"])
            esito["spostati"] += 1
    return esito
