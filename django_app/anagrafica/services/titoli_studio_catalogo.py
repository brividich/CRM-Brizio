"""Elenco unico dei titoli di studio: abbinamento dei testi di oggi, prova a secco e foto.

Regola «solo dati certi, i dubbi a parte» (n.60, 10/12/2026):

- **certo**: livello e indirizzo della persona coincidono con una voce dell'elenco (stesso
  livello, stesso indirizzo scritto allo stesso modo, a meno di maiuscole/accenti/punteggiatura,
  o uno dei suoi sinonimi); livello senza indirizzo → la voce «indirizzo non indicato» del livello;
- **dubbio**: tutto il resto (livello mancante, indirizzo non in elenco). Va nella lista
  «Da sistemare a mano» con una proposta (dal catalogo delle regole di ``titoli_studio``) che
  l'HR conferma o cambia; nessun dubbio si scrive da solo.

Prima di abbinare in blocco si salva una foto (``TitoliStudioFoto``) che si ripristina con un clic.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from .titoli_studio import classifica, etichetta_livello, normalizza, ordine_livello


def _chiave(livello: str, indirizzo: str) -> tuple[str, str]:
    return (livello or "", normalizza(indirizzo))


def indice(voci=None) -> dict[tuple[str, str], object]:
    """``{(livello, indirizzo normalizzato): voce}`` con anche i sinonimi; solo voci attive."""
    from ..models import TitoloStudio

    out: dict[tuple[str, str], object] = {}
    for v in (voci if voci is not None else TitoloStudio.objects.filter(attivo=True)):
        out.setdefault(_chiave(v.livello, v.indirizzo), v)
        for s in (v.sinonimi or "").splitlines():
            if s.strip():
                out.setdefault(_chiave(v.livello, s), v)
    return out


def trova_esatto(livello: str, dettaglio: str, idx=None):
    """La voce con lo stesso livello e lo stesso indirizzo, o None. Mai indovinare."""
    if not livello:
        return None
    idx = idx if idx is not None else indice()
    return idx.get(_chiave(livello, dettaglio))


def allinea(civile, idx=None) -> None:
    """Chiamata da ``DipendenteAnagraficaCivile.save``: livello/indirizzo seguono la voce."""
    if civile.titolo_studio_voce_id:
        voce = civile.titolo_studio_voce
        civile.titolo_studio = voce.livello
        civile.titolo_studio_dettaglio = voce.indirizzo
        return
    if civile.titolo_studio:
        voce = trova_esatto(civile.titolo_studio, civile.titolo_studio_dettaglio, idx)
        if voce is not None:
            civile.titolo_studio_voce = voce
            civile.titolo_studio_dettaglio = voce.indirizzo


@dataclass
class Riga:
    civile: object
    testo: str                       # come è scritto oggi
    voce: object = None              # certo: voce da collegare
    proposta: object = None          # dubbio: voce proposta (da confermare)
    motivo: str = ""


@dataclass
class Analisi:
    certi: list[Riga] = field(default_factory=list)
    dubbi: list[Riga] = field(default_factory=list)
    gia_abbinati: int = 0
    senza_titolo: int = 0

    @property
    def totale(self) -> int:
        return len(self.certi) + len(self.dubbi) + self.gia_abbinati + self.senza_titolo


def testo_di(civile) -> str:
    parti = [etichetta_livello(civile.titolo_studio), civile.titolo_studio_dettaglio]
    return " · ".join(p for p in parti if p)


def analizza(qs=None) -> Analisi:
    """Prova a secco: nessuna scrittura."""
    from ..models import DipendenteAnagraficaCivile

    qs = qs if qs is not None else DipendenteAnagraficaCivile.objects.all()
    idx = indice()
    a = Analisi()
    for civ in qs.only("pk", "legacy_anagrafica_id", "titolo_studio", "titolo_studio_dettaglio",
                       "titolo_studio_voce").order_by("pk"):
        if civ.titolo_studio_voce_id:
            a.gia_abbinati += 1
            continue
        if not civ.titolo_studio and not (civ.titolo_studio_dettaglio or "").strip():
            a.senza_titolo += 1
            continue
        voce = trova_esatto(civ.titolo_studio, civ.titolo_studio_dettaglio, idx)
        if voce is not None:
            a.certi.append(Riga(civ, testo_di(civ), voce=voce))
            continue
        a.dubbi.append(_dubbio(civ, idx))
    return a


def _dubbio(civ, idx) -> Riga:
    dettaglio = (civ.titolo_studio_dettaglio or "").strip()
    stimato = classifica(dettaglio) if dettaglio else None
    livello = civ.titolo_studio or (stimato.livello if stimato else "")
    proposta = None
    if stimato and stimato.a_catalogo and stimato.indirizzo:
        proposta = idx.get(_chiave(livello, stimato.indirizzo)) or idx.get(_chiave(stimato.livello, stimato.indirizzo))
    if proposta is None and livello and not dettaglio:
        proposta = idx.get(_chiave(livello, ""))
    if not civ.titolo_studio:
        motivo = "Manca il livello" + (f": dal testo sembra «{etichetta_livello(stimato.livello)}»"
                                       if stimato and stimato.livello else "")
    elif proposta is not None:
        motivo = f"Indirizzo scritto in un altro modo: «{dettaglio}»"
    else:
        motivo = f"Indirizzo non in elenco: «{dettaglio}» (aggiungilo all'elenco o scegli una voce)"
    return Riga(civ, testo_di(civ), proposta=proposta, motivo=motivo)


@transaction.atomic
def esegui_certi(utente: str = "") -> tuple[int, object]:
    """Collega le voci certe, dopo la foto. ``(quanti, foto)``; con zero certi non crea niente."""
    from ..models import DipendenteAnagraficaCivile, TitoliStudioFoto

    a = analizza()
    if not a.certi:
        return 0, None
    foto = TitoliStudioFoto.objects.create(
        creata_da=utente[:150], descrizione=f"Prima di abbinare {len(a.certi)} titoli certi",
        righe=[{"id": r.civile.pk, "voce": None, "livello": r.civile.titolo_studio,
                "dettaglio": r.civile.titolo_studio_dettaglio} for r in a.certi])
    for r in a.certi:
        DipendenteAnagraficaCivile.objects.filter(pk=r.civile.pk, titolo_studio_voce__isnull=True).update(
            titolo_studio_voce=r.voce, titolo_studio=r.voce.livello, titolo_studio_dettaglio=r.voce.indirizzo)
    return len(a.certi), foto


@transaction.atomic
def assegna(civile_ids_voci: dict[int, int], utente: str = "") -> tuple[int, object]:
    """Scelte a mano dalla lista «Da sistemare»: ``{civile_id: voce_id}``, anche queste dopo la foto."""
    from ..models import DipendenteAnagraficaCivile, TitoliStudioFoto, TitoloStudio

    voci = {v.pk: v for v in TitoloStudio.objects.filter(pk__in=set(civile_ids_voci.values()), attivo=True)}
    righe = [c for c in DipendenteAnagraficaCivile.objects.filter(pk__in=list(civile_ids_voci))
             if civile_ids_voci[c.pk] in voci]
    if not righe:
        return 0, None
    foto = TitoliStudioFoto.objects.create(
        creata_da=utente[:150], descrizione=f"Prima di {len(righe)} scelte a mano",
        righe=[{"id": c.pk, "voce": c.titolo_studio_voce_id, "livello": c.titolo_studio,
                "dettaglio": c.titolo_studio_dettaglio} for c in righe])
    for c in righe:
        v = voci[civile_ids_voci[c.pk]]
        DipendenteAnagraficaCivile.objects.filter(pk=c.pk).update(
            titolo_studio_voce=v, titolo_studio=v.livello, titolo_studio_dettaglio=v.indirizzo)
    return len(righe), foto


@transaction.atomic
def ripristina(foto) -> int:
    """Rimette voce, livello e indirizzo com'erano nella foto."""
    from ..models import DipendenteAnagraficaCivile

    n = 0
    for r in foto.righe or []:
        n += DipendenteAnagraficaCivile.objects.filter(pk=r["id"]).update(
            titolo_studio_voce_id=r.get("voce"), titolo_studio=r.get("livello") or "",
            titolo_studio_dettaglio=r.get("dettaglio") or "")
    foto.ripristinata_il = timezone.now()
    foto.save(update_fields=["ripristinata_il"])
    return n


@transaction.atomic
def unisci(doppione, resta) -> int:
    """Sposta le persone da una voce doppia a quella che resta; il doppione si disattiva."""
    from ..models import DipendenteAnagraficaCivile

    n = DipendenteAnagraficaCivile.objects.filter(titolo_studio_voce=doppione).update(
        titolo_studio_voce=resta, titolo_studio=resta.livello, titolo_studio_dettaglio=resta.indirizzo)
    sinonimi = [s for s in (resta.sinonimi or "").splitlines() if s.strip()]
    if doppione.indirizzo and doppione.livello == resta.livello and doppione.indirizzo not in sinonimi:
        sinonimi.append(doppione.indirizzo)
    resta.sinonimi = "\n".join(sinonimi)
    resta.save(update_fields=["sinonimi", "aggiornato_il"])
    doppione.attivo = False
    doppione.save(update_fields=["attivo", "aggiornato_il"])
    return n


def voci_raggruppate(solo_attive: bool = True) -> list[tuple[str, list]]:
    """[(etichetta livello, [voci])] nell'ordine dei livelli, per select e pagina dell'elenco."""
    from ..models import TitoloStudio

    qs = TitoloStudio.objects.all()
    if solo_attive:
        qs = qs.filter(attivo=True)
    gruppi: dict[str, list] = {}
    for v in sorted(qs, key=lambda v: (ordine_livello(v.livello), v.indirizzo != "", v.indirizzo.casefold())):
        gruppi.setdefault(v.livello, []).append(v)
    return [(etichetta_livello(liv), voci) for liv, voci in gruppi.items()]
