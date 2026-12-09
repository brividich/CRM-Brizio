"""Struttura → scheda macchina: chi è abilitato a lavorare su un asset.

Riquadro «Operatori abilitati» della scheda asset. Fonte unica: la skill matrix
(``AbilitazioneMacchina`` sull'asset), le mansioni lavorative legate alla
macchina (``CompetenzaSkm.asset``) e le soglie di copertura AS/EN 9100 sull'asset.

I numeri (operativi, in addestramento, copertura) li vede chi apre la scheda; i
nomi con il livello solo chi può leggere la skill matrix.
"""
from __future__ import annotations

from ..models import AbilitazioneMacchina, CompetenzaSkm, SkillMatrixConfig, SogliaCopertura, ordinale_livello


def puo_vedere_nomi(request) -> bool:
    """Nomi e livelli: amministrazione anagrafica, dati HR o lettura skill matrix."""
    from ..acl_bootstrap import PERM_SKM_VIEW
    from ..views import _check_hr_permission, _check_skm_permission, _is_anagrafica_admin
    return (_is_anagrafica_admin(request) or _check_hr_permission(request)
            or _check_skm_permission(request, PERM_SKM_VIEW))


def puo_aprire_matrice(request) -> bool:
    """Chi può aprire la pagina Skill Matrix (stesso permesso della vista)."""
    from ..acl_bootstrap import PERM_SKM_VIEW
    from ..views import _check_skm_permission
    return _check_skm_permission(request, PERM_SKM_VIEW)


def url_matrice(asset) -> str:
    """La Skill Matrix della sola macchina (``?macchina=<id asset>``)."""
    from django.urls import reverse
    return f"{reverse('anagrafica:skill_matrix_macchina')}?macchina={asset.pk}#sm-matrice"


def abilitazioni_in_lista(asset) -> list:
    """Le abilitazioni in lista sulla macchina, una per persona, come le conta la Skill Matrix.

    Vale sia la riga legata all'asset sia quella legata solo alla mansione della macchina
    (le assegnazioni nate dal Mansionario o dalle qualifiche MOD.128 non riempiono ``asset``);
    le persone cessate non contano.
    """
    from django.db.models import Q

    from .skillmatrix_vista import _cessati

    cessati = _cessati()
    per_persona: dict[int, AbilitazioneMacchina] = {}
    righe = (AbilitazioneMacchina.objects.filter(in_lista=True)
             .filter(Q(asset=asset) | Q(asset__isnull=True, competenza__asset=asset))
             .select_related("competenza").order_by("pk"))
    for ab in righe:
        if ab.legacy_anagrafica_id in cessati:
            continue
        gia = per_persona.get(ab.legacy_anagrafica_id)
        # Due righe per la stessa persona (asset + mansione): vale quella legata all'asset.
        if gia is None or (ab.asset_id and not gia.asset_id):
            per_persona[ab.legacy_anagrafica_id] = ab
    return list(per_persona.values())


def operatori(asset, *, con_nomi: bool, apri_matrice: bool = False) -> dict | None:
    """Abilitati sull'asset, mansioni della macchina e copertura. ``None`` se non c'è niente.

    ``apri_matrice``: aggiunge ``url_matrice`` (il link alla Skill Matrix della sola macchina),
    solo se la macchina è una colonna della matrice.
    """
    from core import naming
    from core.legacy_anagrafica import fetch_anagrafica_rows

    from .skillmatrix_copertura import valuta_soglia

    abil = abilitazioni_in_lista(asset)
    mansioni = list(CompetenzaSkm.objects.filter(asset=asset).order_by("display"))
    soglie = [valuta_soglia(s) for s in SogliaCopertura.objects.filter(asset=asset, attiva=True).order_by("ordine", "nome")]
    if not (abil or mansioni or soglie):
        return None
    soglia = SkillMatrixConfig.get_instance().soglia_operativa_ordinale
    nomi = {}
    if con_nomi and abil:
        nomi = {int(r["id"]): naming.nome_completo(r.get("nome"), r.get("cognome"))
                for r in fetch_anagrafica_rows(ids=[a.legacy_anagrafica_id for a in abil])}
    persone = []
    for a in abil:
        semaforo = ("sospesa" if a.stato == AbilitazioneMacchina.STATO_SOSPESA
                    else "operativa" if a.is_operativa(soglia) else "addestramento")
        persone.append({
            "legacy_id": a.legacy_anagrafica_id,
            "nome": nomi.get(a.legacy_anagrafica_id) or f"#{a.legacy_anagrafica_id}",
            "livello": a.livello, "livello_label": a.get_livello_display(),
            "semaforo": semaforo, "prossima_revisione": a.prossima_revisione,
        })
    persone.sort(key=lambda p: (p["semaforo"] != "operativa", -ordinale_livello(p["livello"]), p["nome"].casefold()))
    conta = {k: sum(1 for p in persone if p["semaforo"] == k) for k in ("operativa", "addestramento", "sospesa")}
    return {
        "persone": persone if con_nomi else [],
        "con_nomi": con_nomi,
        "n_operativi": conta["operativa"], "n_addestramento": conta["addestramento"], "n_sospesi": conta["sospesa"],
        "mansioni": mansioni,
        "soglie": soglie,
        "scoperta": any(s["coperta"] is False for s in soglie),
        # Uomo solo: una sola persona operativa sulla macchina.
        "uomo_solo": conta["operativa"] == 1,
        "url_matrice": url_matrice(asset) if apri_matrice and any(
            m.attiva and m.tipo == CompetenzaSkm.TIPO_MACCHINA for m in mansioni) else "",
    }
