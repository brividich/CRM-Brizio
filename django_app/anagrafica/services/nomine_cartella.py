"""Nomine dalla cartella attestati (n.55/62, 10/12/2026): persona, incarico e data dai file «Nomina».

Regola dei dati certi: «Pronta» solo se
- la persona viene dal nome del file (nome e cognome, o cognome unico) o dal codice fiscale nel documento;
- l'incarico è uno solo: la cartella (o, se tace, il testo) parla di un solo tema e nel portale c'è un solo
  ruolo-incarico per quel tema (ruolo che non alimenta il «Ruolo aziendale» della scheda);
- la data è nel nome del file.
Il resto resta «Da controllare» con il motivo, finché qualcuno conferma. «Registra» crea
``DipendenteRuoloOperativo`` (tipologia «Secondario», dalla data della nomina) e tiene l'id: «Annulla»
toglie solo quelli creati qui. I file non si spostano e non si modificano.
"""
from __future__ import annotations

import re
import time

from django.db import transaction
from django.utils import timezone

TEMPO_BLOCCO = 80
# (tema, regex sul percorso/testo, regex sul nome del ruolo-incarico)
TEMI = (
    ("antincendio", r"antincendio|incendi", r"antincendio|incendi"),
    ("primo soccorso", r"primo\s+soccorso|soccorso|\bblsd?\b", r"primo\s+soccorso|soccorso"),
    ("preposto", r"prepost", r"prepost"),
    ("rls", r"\brls\b|rappresentant", r"\brls\b|rappresentant"),
    ("aspp", r"\baspp\b", r"\baspp\b"),
    ("rspp", r"\brspp\b", r"\brspp\b"),
    ("emergenze", r"emergenz", r"emergenz"),
)


def temi_di(testo: str) -> list[str]:
    basso = (testo or "").casefold().replace("_", " ")
    return [t for t, rx, _ in TEMI if re.search(rx, basso)]


def ruoli_incarico() -> list:
    """Ruoli attivi che sono incarichi (non alimentano il «Ruolo aziendale» della scheda)."""
    from ..models import RuoloOperativo

    return [r for r in RuoloOperativo.objects.filter(is_active=True).select_related("ambito").order_by("nome")
            if not r.alimenta_ruolo_principale]


def ruolo_per_temi(temi: list[str], ruoli) -> tuple[object | None, str]:
    if not temi:
        return None, "la cartella e il documento non dicono l'incarico: sceglilo"
    if len(temi) > 1:
        return None, "più incarichi possibili (" + ", ".join(temi) + "): sceglilo"
    rx = next(r for t, _, r in TEMI if t == temi[0])
    trovati = [r for r in ruoli if re.search(rx, r.nome.casefold())]
    if len(trovati) == 1:
        return trovati[0], f"incarico «{temi[0]}» dalla cartella"
    if not trovati:
        return None, f"nessun ruolo-incarico «{temi[0]}» nel portale: crealo nell'organigramma della sicurezza"
    return None, f"{len(trovati)} ruoli per «{temi[0]}»: sceglilo"


def da_leggere(lotto):
    from ..models import AttestatiCartellaRiga as R

    return lotto.righe.filter(tipo_documento=R.NOMINA).exclude(sha256="-" * 64).filter(nomine__isnull=True)


def leggi_blocco(lotto, tempo: float = TEMPO_BLOCCO) -> bool:
    """Legge i file «Nomina» non ancora letti per ``tempo`` secondi. True se ne restano."""
    from core.lettura_documenti import DocumentoNonLeggibile, leggi, normalizza

    from . import attestati_cartella as ac

    inizio = time.monotonic()
    anagrafica = ac.Anagrafica()
    ruoli = ruoli_incarico()
    cessati = _cessati()
    for riga in list(da_leggere(lotto).order_by("pk")):
        if time.monotonic() - inizio > tempo:
            return True
        testo = ""
        percorso = ac.dentro(lotto.cartella, riga.percorso)
        try:
            if percorso is None:
                raise OSError("percorso fuori dalla cartella")
            dati = percorso.read_bytes()
            if len(dati) <= ac.MAX_BYTES:
                testo = normalizza(leggi(dati).testo)
        except (OSError, DocumentoNonLeggibile):
            testo = ""
        except Exception:  # noqa: BLE001 — un file storto non ferma gli altri
            testo = ""
        if not riga.nomine.exists():  # due letture insieme non la contano due volte
            proponi(riga, testo, anagrafica, ruoli, cessati)
    return False


def _cessati() -> set[int]:
    from .in_forza import cessati_ids

    return set(cessati_ids())


def proponi(riga, testo: str, anagrafica, ruoli, cessati: set[int]) -> list:
    """Crea le righe nomina del file (una per persona trovata), con esito e motivi."""
    from ..models import AttestatiCartellaNomina as N
    from . import attestati_cartella as ac

    ids, motivo = anagrafica.dal_nome_file(riga.nome_file)
    if not ids and testo:
        ids, motivo = anagrafica.dal_testo(testo)
    cartelle = "/".join(riga.percorso.replace("\\", "/").split("/"))
    temi = temi_di(cartelle) or temi_di(testo)
    ruolo, motivo_ruolo = ruolo_per_temi(temi, ruoli)
    d = ac.data_dal_percorso(riga.percorso)
    motivo_data = "data nel nome del file" if d else ""
    if d is None and testo:
        d = ac.data_dal_testo(testo, ac.anno_dal_percorso(riga.percorso))
        motivo_data = "data nel documento: confermala" if d else ""

    out = []
    for lid in ids or [None]:
        n = N(riga=riga, legacy_anagrafica_id=lid, ruolo=ruolo, motivo_ruolo=motivo_ruolo[:160],
              data_nomina=d, motivo_data=motivo_data[:120],
              persona_nome=(anagrafica.persone[lid].etichetta if lid else "")[:200],
              motivo_persona=(motivo if len(ids) == 1 else f"{len(ids)} persone nel documento: conferma chi è nominato"
                              if ids else "")[:120])
        valuta(n, cessati=cessati)
        n.save()
        out.append(n)
    return out


PERSONA_CERTA = ("nome e cognome nel nome del file", "cognome nel nome del file (unico in anagrafica)",
                 "codice fiscale nel documento", "scelta a mano")
DATA_CERTA = ("data nel nome del file", "scritta a mano")


def valuta(n, *, cessati: set[int]) -> None:
    from ..models import AttestatiCartellaNomina as N
    from ..models import DipendenteRuoloOperativo

    if n.esito == N.REGISTRATA:
        return
    if not n.legacy_anagrafica_id:
        n.esito, n.nota = N.DA_CONTROLLARE, "Persona non riconosciuta: sceglila."
        return
    if not n.ruolo_id:
        n.esito, n.nota = N.DA_CONTROLLARE, (n.motivo_ruolo or "Incarico non riconosciuto: sceglilo.")[:300]
        return
    esistente = DipendenteRuoloOperativo.objects.filter(
        legacy_anagrafica_id=n.legacy_anagrafica_id, ruolo_id=n.ruolo_id).first()
    if esistente is not None:
        chiuso = esistente.data_fine and esistente.data_fine < timezone.localdate()
        n.esito = N.DA_CONTROLLARE if chiuso else N.GIA_PRESENTE
        n.nota = (f"Incarico già registrato e chiuso il {esistente.data_fine:%d/%m/%Y}: va riaperto a mano."
                  if chiuso else "Incarico già registrato nel portale.")
        return
    if not n.data_nomina:
        n.esito, n.nota = N.DA_CONTROLLARE, "Data della nomina non trovata: scrivila."
        return
    if n.legacy_anagrafica_id in cessati and not n.confermata_a_mano:
        n.esito, n.nota = N.DA_CONTROLLARE, "Persona cessata: conferma se registrare l'incarico storico."
        return
    dubbi = []
    if n.motivo_persona not in PERSONA_CERTA and not n.confermata_a_mano:
        dubbi.append(n.motivo_persona if "conferma" in n.motivo_persona
                     else "nome trovato nel documento (può essere chi firma): conferma la persona")
    if n.motivo_data not in DATA_CERTA and not n.confermata_a_mano:
        dubbi.append("data letta nel documento: confermala")
    if dubbi:
        n.esito, n.nota = N.DA_CONTROLLARE, "; ".join(dubbi)[:300]
        return
    n.esito, n.nota = N.PRONTA, ""


def conferma(n, *, legacy_id=None, ruolo=None, data=None, anagrafica=None) -> None:
    """Correzione e conferma a mano di una riga (la rende «Pronta» se completa)."""
    if legacy_id:
        n.legacy_anagrafica_id = int(legacy_id)
        if anagrafica is not None and n.legacy_anagrafica_id in anagrafica.persone:
            n.persona_nome = anagrafica.persone[n.legacy_anagrafica_id].etichetta[:200]
        n.motivo_persona = "scelta a mano"
    if ruolo is not None:
        n.ruolo, n.motivo_ruolo = ruolo, "scelto a mano"
    if data:
        n.data_nomina, n.motivo_data = data, "scritta a mano"
    n.confermata_a_mano = True
    valuta(n, cessati=_cessati())
    n.save()


def riepilogo(lotto) -> dict:
    from django.db.models import Count

    from ..models import AttestatiCartellaNomina as N
    from ..models import AttestatiCartellaRiga as R

    conta = dict(N.objects.filter(riga__lotto=lotto).values_list("esito").annotate(n=Count("id")).values_list("esito", "n"))
    return {"file": lotto.righe.filter(tipo_documento=R.NOMINA).count(), "da_leggere": da_leggere(lotto).count(),
            "per_esito": conta, "pronte": conta.get(N.PRONTA, 0), "registrate": conta.get(N.REGISTRATA, 0),
            "chips": [(etichetta, conta.get(k, 0)) for k, etichetta in N.ESITI]}


@transaction.atomic
def registra(lotto, user) -> int:
    """Crea gli incarichi delle righe «Pronte» (ricontrollate adesso). Ritorna quanti."""
    from ..models import AttestatiCartellaNomina as N
    from ..models import DipendenteRuoloOperativo

    cessati = _cessati()
    fatte = 0
    for n in N.objects.select_for_update().filter(riga__lotto=lotto, esito=N.PRONTA).select_related("ruolo"):
        valuta(n, cessati=cessati)  # ricontrollo: nel frattempo può essere già presente
        if n.esito != N.PRONTA:
            n.save()
            continue
        a = DipendenteRuoloOperativo.objects.create(
            legacy_anagrafica_id=n.legacy_anagrafica_id, ruolo=n.ruolo, data_inizio=n.data_nomina,
            tipologia=DipendenteRuoloOperativo.TIPOLOGIA_SECONDARIO, assegnato_da=user)
        n.assegnazione, n.esito, n.registrata_il, n.registrata_da = a, N.REGISTRATA, timezone.now(), user
        n.nota = "Incarico registrato."
        n.save()
        fatte += 1
    if fatte:
        _invalida_capi()
    return fatte


@transaction.atomic
def annulla(lotto) -> int:
    """Toglie gli incarichi creati da «Registra» in questa lettura (solo quelli, se ci sono ancora)."""
    from ..models import AttestatiCartellaNomina as N
    from ..models import DipendenteRuoloOperativo

    tolte = 0
    for n in N.objects.select_for_update().filter(riga__lotto=lotto, esito=N.REGISTRATA):
        if n.assegnazione_id:
            DipendenteRuoloOperativo.objects.filter(pk=n.assegnazione_id).delete()
        n.assegnazione, n.registrata_il, n.registrata_da = None, None, None
        n.esito = N.PRONTA
        n.nota = "Registrazione annullata."
        n.save()
        tolte += 1
    if tolte:
        _invalida_capi()
    return tolte


def _invalida_capi() -> None:
    try:
        from .capo_team import invalida_cache

        invalida_cache()
    except Exception:  # noqa: BLE001
        pass
