"""Mansionario: competenze della mansione, livello calcolato, esito.

Ogni mansione ha le sue competenze (``VoceMacchinaCatalogo.mansione``), con requisiti formali facoltativi
(corso valido, qualifica valida, MOD.128). La persona ha **un livello per competenza**, valido su tutte le
mansioni (``LivelloCompetenza``): a video 0 non la possiede, 1 base, 2 autonomo, 3 esperto. Senza il
requisito formale la competenza resta a 0.

Regola del 21/12/2026 (``SkillMatrixConfig.REGOLA_MIN``): sulla mansione vale la competenza più bassa,
0 → I, 1 → L, 2 → U, 3 → O. Una competenza non ancora valutata conta come 0, ma resta distinta a video.
Il risultato si scrive su ``AbilitazioneMacchina.livello``, così skill matrix, pool capacità e carichi
macchina leggono già il valore giusto. Finché dalla pagina «Regole» non si applica la regola nuova valgono
quelle di prima, con livello minimo e «bloccante» della singola competenza.

Esito per persona e mansione:

- **abilitato**: livello ≥ soglia operativa e requisiti formali presenti;
- **in addestramento**: manca solo livello;
- **non abilitato**: manca un requisito formale. Il livello sulla mansione resta sotto la soglia operativa.

Una mansione senza competenze definite usa il livello assegnato a mano.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from ..models import (
    AbilitazioneMacchina,
    AbilitazioneMacchinaStorico,
    CompetenzaSkm,
    LivelloSkm,
    SkillMatrixConfig,
    VoceMacchinaCatalogo,
    numero_competenza,
    ordinale_livello,
)

ABILITATO = "abilitato"
IN_ADDESTRAMENTO = "in_addestramento"
NON_ABILITATO = "non_abilitato"
ESITI_LABEL = {ABILITATO: "Abilitato", IN_ADDESTRAMENTO: "In addestramento", NON_ABILITATO: "Non abilitato"}
_DA_ORDINALE = {v: k for k, v in {c: ordinale_livello(c) for c, _ in LivelloSkm.choices}.items()}


def competenze(mansione: CompetenzaSkm, *, solo_attive: bool = True):
    qs = (VoceMacchinaCatalogo.objects.filter(mansione=mansione)
          .select_related("corso", "qualifica", "processo_mpq").order_by("ordine", "pk"))
    return qs.filter(attiva=True) if solo_attive else qs


def _codice(mansione: CompetenzaSkm, nome: str) -> str:
    base = f"M{mansione.pk}-" + re.sub(r"[^0-9A-Z]+", "-", (nome or "").upper()).strip("-")[:40]
    codice, n = base, 2
    while VoceMacchinaCatalogo.objects.filter(codice=codice).exists():
        codice, n = f"{base}-{n}", n + 1
    return codice


def _scrivi_percorso(voce: VoceMacchinaCatalogo, percorso: dict) -> None:
    from decimal import Decimal, InvalidOperation

    modalita = (percorso.get("modalita") or "").strip().upper()
    if modalita and modalita not in dict(VoceMacchinaCatalogo.PERCORSO_CHOICES):
        raise ValueError("Modalità del percorso non valida.")
    ore = str(percorso.get("ore") or "").strip().replace(",", ".")
    try:
        ore = Decimal(ore) if ore else None
    except InvalidOperation:
        raise ValueError("Le ore previste sono un numero, es. 16 o 7,5.") from None
    if ore is not None and not (0 < ore <= 2000):
        raise ValueError("Le ore previste vanno da 0,5 a 2000.")
    giorni = str(percorso.get("giorni") or "").strip()
    if giorni and not giorni.isdigit():
        raise ValueError("I giorni previsti sono un numero intero.")
    giorni = int(giorni) if giorni else None
    if giorni is not None and not (0 < giorni <= 730):
        raise ValueError("I giorni previsti vanno da 1 a 730.")
    if modalita == "C" and not voce.corso_id:
        raise ValueError("Per un percorso «Corso» scegli il corso richiesto.")
    voce.modalita_prevista = modalita
    voce.ore_previste = ore
    voce.giorni_previsti = giorni
    voce.tutor_proposto = (percorso.get("tutor") or "").strip()[:160] if modalita in ("", "A") else ""


@transaction.atomic
def salva_competenza(mansione: CompetenzaSkm, *, voce: VoceMacchinaCatalogo | None = None, nome: str,
                     livello_minimo: str | None = None, bloccante: bool | None = None, corso_id=None, qualifica_id=None,
                     processo_id=None, ordine: int = 0, percorso: dict | None = None) -> VoceMacchinaCatalogo:
    """``percorso`` (modalita, ore, giorni, tutor) si scrive solo se passato: import e struttura non lo toccano."""
    nome = (nome or "").strip()[:150]
    if not nome:
        raise ValueError("Il nome della competenza è obbligatorio.")
    # Con «vale la competenza più bassa» minimo e bloccante non si scelgono più: se non arrivano restano com'erano.
    if livello_minimo is None:
        livello_minimo = voce.livello_minimo if voce is not None else LivelloSkm.AUTONOMO
    if bloccante is None:
        bloccante = voce.bloccante if voce is not None else False
    if livello_minimo not in dict(LivelloSkm.choices):
        raise ValueError(f"Livello minimo non valido: {livello_minimo!r}")
    doppione = VoceMacchinaCatalogo.objects.filter(mansione=mansione, attiva=True, nome__iexact=nome)
    if voce is not None:
        doppione = doppione.exclude(pk=voce.pk)
    if doppione.exists():
        raise ValueError(f"La mansione ha già la competenza «{nome}».")
    if voce is None:
        # Una competenza tolta in passato con lo stesso nome si riattiva: una voce
        # nuova lascerebbe orfani i livelli già registrati sulla vecchia.
        voce = (VoceMacchinaCatalogo.objects.filter(mansione=mansione, attiva=False, nome__iexact=nome)
                .order_by("pk").first())
    if voce is None:
        voce = VoceMacchinaCatalogo(mansione=mansione, codice=_codice(mansione, nome))
    voce.nome = nome
    voce.livello_minimo = livello_minimo
    voce.bloccante = bool(bloccante)
    voce.corso_id = corso_id or None
    voce.qualifica_id = qualifica_id or None
    voce.processo_mpq_id = processo_id or None
    voce.ordine = int(ordine or 0)
    voce.attiva = True
    if percorso is not None:
        _scrivi_percorso(voce, percorso)
    voce.save()
    from .competenze_catalogo import collega

    collega(voce)  # catalogo unico: stessa competenza su più mansioni
    return voce


def livello_calcolato(livelli_voci: list[tuple[VoceMacchinaCatalogo, str]], regola: str) -> str:
    """Livello sulla mansione dai livelli per competenza. Una competenza senza livello vale 0."""
    if not livelli_voci:
        return ""
    if regola == SkillMatrixConfig.REGOLA_MIN:
        return _DA_ORDINALE[min(ordinale_livello(lv) or 1 for _v, lv in livelli_voci)]
    ordinali = [(v, ordinale_livello(lv)) for v, lv in livelli_voci]
    tutti = [o for _, o in ordinali]
    bloccanti = [o for v, o in ordinali if v.bloccante]
    if regola == SkillMatrixConfig.REGOLA_MEDIA:
        valore = math.floor(sum(tutti) / len(tutti))
    elif regola == SkillMatrixConfig.REGOLA_BLOCCANTI:
        valore = min(bloccanti) if bloccanti else min(tutti)
    else:  # MEDIA_TETTO (D16)
        valore = math.floor(sum(tutti) / len(tutti))
        if bloccanti:
            valore = min(valore, min(bloccanti))
    return _DA_ORDINALE.get(valore, "") if valore > 0 else ""


def richiesto(voce: VoceMacchinaCatalogo, config: SkillMatrixConfig, obiettivo: str = "") -> str:
    """Il livello che serve su una competenza: l'obiettivo della richiesta, altrimenti la soglia operativa."""
    if not config.vale_la_piu_bassa:
        return voce.livello_minimo
    if obiettivo and ordinale_livello(obiettivo) > ordinale_livello(LivelloSkm.IN_FORMAZIONE):
        return obiettivo
    return config.soglia_operativa


class Requisiti:
    """Livelli sulle competenze e requisiti formali precaricati per un gruppo di persone.

    Stesse regole di ``_requisito_mancante`` con tre query in tutto invece di
    fino a tre per persona e competenza: le pagine che valutano molte persone
    (home del Mansionario, lacune, scheda della mansione) restano veloci anche
    con l'intero organico in lista.
    """

    def __init__(self, legacy_ids, voci, *, oggi=None):
        from ..models import DipendenteQualifica

        self.oggi = oggi or timezone.localdate()
        ids = {int(i) for i in legacy_ids if i}
        voci = list(voci)
        corsi = {v.corso_id for v in voci if v.corso_id}
        qualifiche = {v.qualifica_id for v in voci if v.qualifica_id}
        processi = {v.processo_mpq_id for v in voci if v.processo_mpq_id}
        self.corsi_ok = set()
        self.qualifiche_ok = set()
        self.mpq_ok = set()
        self.livelli: dict[tuple[int, int], str] = {}
        if not ids:
            return
        from .competenze_catalogo import livelli_persone
        self.livelli = livelli_persone(ids)
        if corsi:
            # Completamenti reali (regola unica di formazione_completamento), non la cache.
            from .formazione_completamento import ids_con_completamento_valido_multi
            self.corsi_ok = ids_con_completamento_valido_multi(corsi, ids, oggi=self.oggi)
        if qualifiche:
            # Vale la registrazione corrente (conseguita per ultima) e la scadenza utile:
            # revocata o sospesa non vale (``scadenza_utile_qualifica``).
            from datetime import date as _date

            from ..models import scadenza_utile_qualifica
            correnti: dict = {}
            for lid, tid, dc, pk, scad, sd, sf, rv in DipendenteQualifica.objects.filter(
                    legacy_anagrafica_id__in=ids, tipo_id__in=qualifiche,
            ).values_list("legacy_anagrafica_id", "tipo_id", "data_conseguimento", "pk", "data_scadenza",
                          "sospesa_dal", "sospesa_fino_al", "revocata_il"):
                ordine = (dc or _date.min, pk)
                if (lid, tid) not in correnti or ordine > correnti[(lid, tid)][0]:
                    correnti[(lid, tid)] = (ordine, scadenza_utile_qualifica(scad, sd, sf, rv, self.oggi))
            self.qualifiche_ok = {k for k, (_o, scad) in correnti.items() if scad is None or scad >= self.oggi}
        if processi:
            from .mpq_persone import qualificati
            self.mpq_ok = qualificati(ids, processi, oggi=self.oggi)

    def livello(self, voce: VoceMacchinaCatalogo, legacy_id: int) -> str:
        """Il livello registrato, senza il tetto del requisito formale; '' se non ancora valutata."""
        return self.livelli.get((legacy_id, voce.catalogo_id), "")

    def mancante(self, voce: VoceMacchinaCatalogo, legacy_id: int) -> str:
        if voce.corso_id and (legacy_id, voce.corso_id) not in self.corsi_ok:
            return f"corso «{voce.corso.titolo}»"
        if voce.qualifica_id and (legacy_id, voce.qualifica_id) not in self.qualifiche_ok:
            return f"qualifica «{voce.qualifica.nome}»"
        if voce.processo_mpq_id and (legacy_id, voce.processo_mpq_id) not in self.mpq_ok:
            return f"qualifica MOD.128 «{voce.processo_mpq.nome}»"
        return ""


@dataclass
class Valutazione:
    esito: str
    livello: str
    voci: list[dict] = field(default_factory=list)      # {voce, livello, minimo, sotto, requisito}
    mancanze: list[str] = field(default_factory=list)

    @property
    def esito_label(self) -> str:
        return ESITI_LABEL[self.esito]


def valuta(abilitazione: AbilitazioneMacchina, *, voci=None, config=None, oggi=None,
           requisiti: Requisiti | None = None) -> Valutazione:
    config = config or SkillMatrixConfig.get_instance()
    oggi = oggi or timezone.localdate()
    soglia = config.soglia_operativa_ordinale
    voci = list(voci) if voci is not None else list(competenze(abilitazione.competenza)) if abilitazione.competenza_id else []
    if not voci:
        ok = abilitazione.is_operativa(soglia)
        return Valutazione(esito=ABILITATO if ok else IN_ADDESTRAMENTO, livello=abilitazione.livello,
                           mancanze=[] if ok else [f"livello {abilitazione.livello or '—'} sotto la soglia"])
    requisiti = requisiti or Requisiti([abilitazione.legacy_anagrafica_id], voci, oggi=oggi)
    righe, mancanze = [], []
    non_abilitato = False
    for v in voci:
        lv = requisiti.livello(v, abilitazione.legacy_anagrafica_id)
        requisito = requisiti.mancante(v, abilitazione.legacy_anagrafica_id)
        minimo = richiesto(v, config)
        if requisito:
            # Senza requisito formale la competenza resta a 0.
            lv = "I" if lv else ""
        sotto = ordinale_livello(lv) < ordinale_livello(minimo)
        righe.append({"voce": v, "livello": lv, "minimo": minimo, "sotto": sotto, "requisito": requisito})
        if requisito:
            non_abilitato = True
            mancanze.append(f"{v.nome}: manca {requisito}")
        elif sotto:
            non_abilitato = non_abilitato or (v.bloccante and not config.vale_la_piu_bassa)
            mancanze.append(f"{v.nome}: {'livello ' + numero_competenza(lv) if lv else 'non valutata'}, serve {numero_competenza(minimo)}")
    livello = livello_calcolato([(r["voce"], r["livello"]) for r in righe], config.regola_multivoce)
    if non_abilitato:
        esito = NON_ABILITATO
        # Chi non è abilitato non può risultare operativo: il livello sulla mansione
        # resta sotto la soglia, così anche skill matrix e pool capacità lo escludono.
        if ordinale_livello(livello) >= soglia:
            livello = _DA_ORDINALE.get(soglia - 1, "")
    elif mancanze or ordinale_livello(livello) < soglia or abilitazione.stato != AbilitazioneMacchina.STATO_ATTIVA:
        esito = IN_ADDESTRAMENTO
    else:
        esito = ABILITATO
    return Valutazione(esito=esito, livello=livello, voci=righe, mancanze=mancanze)


@transaction.atomic
def registra_livelli(abilitazione: AbilitazioneMacchina, livelli: dict[int, str], *, user=None) -> Valutazione:
    """Salva i livelli per competenza, ricalcola il livello sulla mansione e lo storicizza.

    Il livello vale ovunque: si ricalcolano anche le altre mansioni della persona con le stesse competenze.
    """
    from .competenze_catalogo import scrivi_livello
    from .competenze_ricalcolo import ricalcola

    voci = {v.pk: v for v in competenze(abilitazione.competenza)}
    da = (user.get_full_name() or user.get_username()) if user is not None and getattr(user, "pk", None) else ""
    cambiate = 0
    for voce_id, lv in livelli.items():
        voce = voci.get(int(voce_id))
        if voce is None or not voce.catalogo_id:
            continue
        lv = (lv or "").strip().upper()
        lv = lv if lv in dict(LivelloSkm.choices) else ""
        cambiate += scrivi_livello(abilitazione.legacy_anagrafica_id, voce.catalogo_id, lv, voce=voce,
                                   mansione_id=abilitazione.competenza_id, da=da) is not None
    val = valuta(abilitazione, voci=list(voci.values()))
    if val.livello and val.livello != abilitazione.livello:
        abilitazione.livello = val.livello
        abilitazione.save(update_fields=["livello", "updated_at"])
    AbilitazioneMacchinaStorico.objects.create(
        legacy_anagrafica_id=abilitazione.legacy_anagrafica_id, asset_id=abilitazione.asset_id,
        competenza_id=abilitazione.competenza_id, livello=abilitazione.livello,
        data_rilevazione=timezone.localdate(), fonte=AbilitazioneMacchinaStorico.FONTE_MANUALE,
        note=f"Mansionario: valutazione competenze ({val.esito_label})"[:255],
    )
    if cambiate:
        ricalcola([abilitazione.legacy_anagrafica_id], motivo="livelli sulle competenze cambiati")
    return val


def scheda_persona(legacy_id: int) -> dict:
    """Mansioni della persona con esito, reparto principale e mansioni di rischio ricavate."""
    from .mansionario_struttura import reparto_principale

    abil = list(
        AbilitazioneMacchina.objects.filter(legacy_anagrafica_id=legacy_id, in_lista=True, competenza__isnull=False)
        .select_related("competenza__asset", "competenza__reparto")
        .prefetch_related("competenza__mansioni_rischio", "competenza__ruoli")
    )
    config = SkillMatrixConfig.get_instance()
    voci_per_mansione: dict[int, list] = {}
    for v in VoceMacchinaCatalogo.objects.filter(mansione_id__in={a.competenza_id for a in abil}, attiva=True) \
            .select_related("corso", "qualifica", "processo_mpq").order_by("ordine", "pk"):
        voci_per_mansione.setdefault(v.mansione_id, []).append(v)
    requisiti = Requisiti([legacy_id], [v for vs in voci_per_mansione.values() for v in vs])
    righe, rischi = [], {}
    for a in abil:
        val = valuta(a, voci=voci_per_mansione.get(a.competenza_id, []), config=config, requisiti=requisiti)
        righe.append({"abilitazione": a, "mansione": a.competenza, "valutazione": val})
        for m in a.competenza.mansioni_rischio.all():
            rischi.setdefault(m.pk, {"mansione": m, "da": []})["da"].append(a.competenza.nome)
    righe.sort(key=lambda r: (-ordinale_livello(r["abilitazione"].livello), r["mansione"].nome.casefold()))
    return {
        "righe": righe,
        "reparto_principale": reparto_principale(legacy_id),
        "rischi": sorted(rischi.values(), key=lambda r: r["mansione"].nome.casefold()),
    }


def lacune() -> list[dict]:
    """Tutte le persone in lista che non sono abilitate sulla loro mansione, con cosa manca.

    Gli ex dipendenti (rapporto cessato) restano in lista per lo storico ma non
    sono lacune da colmare: sono esclusi.
    """
    from core import naming
    from core.legacy_anagrafica import fetch_anagrafica_rows

    from .organigramma_albero import cessati_legacy_ids

    config = SkillMatrixConfig.get_instance()
    cessati = cessati_legacy_ids()
    abil = [
        a for a in AbilitazioneMacchina.objects.filter(in_lista=True, competenza__isnull=False, competenza__attiva=True)
        .select_related("competenza__asset", "competenza__reparto")
        if a.legacy_anagrafica_id not in cessati
    ]
    voci_per_mansione: dict[int, list] = {}
    for v in VoceMacchinaCatalogo.objects.filter(mansione_id__in={a.competenza_id for a in abil}, attiva=True) \
            .select_related("corso", "qualifica", "processo_mpq").order_by("ordine", "pk"):
        voci_per_mansione.setdefault(v.mansione_id, []).append(v)
    nomi = {int(r["id"]): naming.nome_completo(r.get("nome"), r.get("cognome"))
            for r in fetch_anagrafica_rows(ids=list({a.legacy_anagrafica_id for a in abil}))} if abil else {}
    requisiti = Requisiti({a.legacy_anagrafica_id for a in abil},
                          [v for vs in voci_per_mansione.values() for v in vs])
    out = []
    for a in abil:
        val = valuta(a, voci=voci_per_mansione.get(a.competenza_id, []), config=config, requisiti=requisiti)
        if val.esito == ABILITATO:
            continue
        out.append({"legacy_id": a.legacy_anagrafica_id, "nome": nomi.get(a.legacy_anagrafica_id, f"#{a.legacy_anagrafica_id}"),
                    "mansione": a.competenza, "reparto": a.competenza.reparto_effettivo, "valutazione": val})
    ordine = {NON_ABILITATO: 0, IN_ADDESTRAMENTO: 1}
    out.sort(key=lambda r: (ordine[r["valutazione"].esito], r["nome"].casefold(), r["mansione"].nome.casefold()))
    return out
