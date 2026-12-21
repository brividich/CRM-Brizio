"""Un dato per più persone insieme, con anteprima (21/12/2026): CCNL, reparto, responsabile.

Ogni dato passa dallo stesso percorso della scheda:

- **CCNL**: sul contratto in vigore (``contratto_in_vigore.scegli``); chi non ne ha uno si salta;
- **reparto**: uno spostamento organizzativo (``assegnazioni.crea_assegnazione``) con
  decorrenza, che lascia mansione e ruolo come sono;
- **responsabile**: l'eccezione sul capo di «Coerenza capi», con il motivo; vuoto = toglie l'eccezione.

Ogni persona si registra nel suo savepoint: un errore su una non ferma le altre.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

from ..models import DipendenteAnagraficaAziendale, Reparto, StoricoContratto
from .contratto_in_vigore import contratti_per_persona, scegli
from .ruoli_in_blocco import MAX_PERSONE, Esito

logger = logging.getLogger(__name__)

CCNL, REPARTO, RESPONSABILE = "ccnl", "reparto", "responsabile"
CAMPI = {CCNL: "CCNL", REPARTO: "Reparto", RESPONSABILE: "Responsabile"}


def _controlla(ids, campo, *, valore, data, motivo) -> str:
    if campo not in CAMPI:
        raise ValueError("Scegli che cosa cambiare.")
    if not ids:
        raise ValueError("Scegli almeno una persona.")
    if len(ids) > MAX_PERSONE:
        raise ValueError(f"Al massimo {MAX_PERSONE} persone alla volta.")
    valore = str(valore or "").strip()
    if campo == CCNL and not valore:
        raise ValueError("Indica il CCNL.")
    if campo == REPARTO:
        reparto = Reparto.objects.filter(nome__iexact=valore, is_active=True).first() if valore else None
        if reparto is None:
            raise ValueError("Scegli il reparto.")
        if data is None:
            raise ValueError("Indica da quando vale il reparto.")
        return reparto.nome
    if campo == RESPONSABILE and valore and not motivo:
        raise ValueError("Per un responsabile indicato a mano serve il motivo (es. distacco, interim).")
    return valore[:100]


def esegui(righe: dict[int, dict], campo: str, *, valore, data=None, motivo: str = "", nomi: dict[int, str] | None = None,
           user=None, applica: bool = False) -> list[Esito]:
    """Anteprima (``applica=False``) o registrazione. ``righe``: {id: riga anagrafica} delle persone scelte."""
    from core import naming

    motivo = (motivo or "").strip()[:200]
    valore = _controlla(list(righe), campo, valore=valore, data=data, motivo=motivo)
    oggi = timezone.localdate()
    nomi = nomi or {}
    contratti = contratti_per_persona(set(righe)) if campo == CCNL else {}
    schede = {a.legacy_anagrafica_id: a for a in DipendenteAnagraficaAziendale.objects.filter(
        legacy_anagrafica_id__in=list(righe))} if campo == RESPONSABILE else {}
    capo_id = int(valore) if campo == RESPONSABILE and valore.isdigit() else None
    if campo == RESPONSABILE and valore and capo_id not in nomi:
        raise ValueError("Il responsabile scelto non è in forza.")

    esiti = []
    for lid, riga in righe.items():
        nome = naming.nome_completo(riga.get("nome"), riga.get("cognome"))
        contratto = None
        if campo == CCNL:
            contratto = scegli(contratti.get(lid, []), oggi)
            if contratto is None or (contratto["data_fine"] and contratto["data_fine"] < oggi):
                esiti.append(Esito(lid, nome, "", "salta", "non ha un contratto in vigore"))
                continue
            prima, dopo = contratto["ccnl"] or "", valore
        elif campo == REPARTO:
            prima, dopo = (riga.get("reparto") or "").strip(), valore
        else:
            az = schede.get(lid)
            attuale = az.capo_eccezione_legacy_id if az else None
            prima = nomi.get(attuale, f"#{attuale}") if attuale else ""
            dopo = nomi[capo_id] if capo_id else ""
            if capo_id == lid:
                esiti.append(Esito(lid, nome, prima, "salta", "non può essere responsabile di sé stessa"))
                continue
            if attuale == capo_id:
                dopo = prima
        if prima.casefold() == dopo.casefold():
            esiti.append(Esito(lid, nome, prima, "salta", "è già così"))
            continue
        dettaglio = dopo or "torna la regola (reparto, area, organigramma)"
        if campo == REPARTO:
            dettaglio += f" dal {data:%d/%m/%Y}" + (" (programmato)" if data > oggi else "")
        if applica:
            try:
                with transaction.atomic():
                    if campo == CCNL:
                        c = StoricoContratto.objects.get(pk=contratto["id"])
                        c.ccnl = valore
                        c.save(update_fields=["ccnl"])
                    elif campo == REPARTO:
                        from .assegnazioni import crea_assegnazione

                        crea_assegnazione(lid, data_inizio=data, reparto=valore, note=motivo, user=user)
                    else:
                        az, _ = DipendenteAnagraficaAziendale.objects.get_or_create(
                            legacy_anagrafica_id=lid, defaults={"updated_by": user})
                        az.capo_eccezione_legacy_id = capo_id
                        az.capo_eccezione_motivo = motivo if capo_id else ""
                        az.updated_by = user
                        az.save(update_fields=["capo_eccezione_legacy_id", "capo_eccezione_motivo", "updated_by", "updated_at"])
            except Exception:
                logger.exception("Modifica in blocco (%s) non riuscita per %s", campo, lid)
                esiti.append(Esito(lid, nome, prima, "errore", "non registrato: riprova dalla scheda"))
                continue
        esiti.append(Esito(lid, nome, prima, "cambia", dettaglio))
    esiti.sort(key=lambda e: e.nome.casefold())
    return esiti
