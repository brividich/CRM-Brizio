"""Regole comuni dei promemoria di scadenza (formazione, visite, qualifiche) — 14/12/2026.

Prima ogni comando faceva da sé: mail HR ogni mattina con lo stesso elenco, «Dipendente #id»
senza link, campanella del dipendente verso pagine HR che non può aprire, niente al capo.

- :func:`nomi` / :func:`url_assoluto` / :func:`url_persona`: nome vero e link nel portale;
- :func:`mail_hr_oggi`: la mail all'HR parte il lunedì (elenco completo) o quando almeno una
  voce è a un giorno di promemoria (90/30… vedi ``core.notifiche.giorno_di_promemoria``);
- :data:`URL_MIA_SCHEDA`: dove porta la campanella del dipendente (la sua scheda);
- :func:`scadenze_team`: le scadenze delle persone di un capo, con la stessa fonte dello
  scadenzario HR (``_build_scadenzario_voci``) e la stessa regola capo/team di «Il mio team».
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.urls import reverse

URL_MIA_SCHEDA = "/anagrafica/la-mia-scheda/"
GIORNI_TEAM = 30  # al capo: scadute e in scadenza entro 30 giorni (GIORNI_URGENTE)
KIND_TEAM = ("formazione", "visita", "qualifica")
ETICHETTE_KIND = {"formazione": "Corso obbligatorio", "visita": "Visita medica", "qualifica": "Qualifica"}


def nomi(legacy_ids) -> dict[int, str]:
    """``{legacy_id: "Nome Cognome"}`` dall'anagrafica (regola unica ``core.naming``)."""
    from core import naming
    from core.legacy_models import AnagraficaDipendente

    ids = sorted({int(i) for i in legacy_ids if i})
    out: dict[int, str] = {}
    for i in range(0, len(ids), 1000):
        for r in AnagraficaDipendente.objects.filter(pk__in=ids[i:i + 1000]).values("id", "nome", "cognome"):
            out[r["id"]] = naming.nome_completo(r["nome"] or "", r["cognome"] or "") or f"#{r['id']}"
    return out


def url_assoluto(path: str) -> str:
    """Link cliccabile in una mail (``SITE_URL`` + percorso); senza ``SITE_URL`` il percorso."""
    return f"{str(getattr(settings, 'SITE_URL', '') or '').rstrip('/')}{path}"


def url_persona(legacy_id: int, ancora: str = "") -> str:
    path = reverse("anagrafica:dipendente_detail", args=[int(legacy_id)])
    return url_assoluto(path + (f"#{ancora}" if ancora else ""))


def mail_hr_oggi(giorni_mancanti, anticipo: int, oggi) -> bool:
    """La mail di riepilogo all'HR parte oggi? Il lunedì sempre (elenco completo della settimana),
    gli altri giorni solo se almeno una voce è a un giorno di promemoria: prima partiva ogni
    mattina con lo stesso elenco."""
    from automazioni.chiusure import giorni_coperti
    from core.notifiche import giorno_di_promemoria

    # Al rientro da una chiusura che comprendeva il lunedì, l'elenco completo parte oggi.
    if any(g.weekday() == 0 for g in giorni_coperti(oggi)):
        return True
    return any(g is not None and giorno_di_promemoria(int(g), anticipo) for g in giorni_mancanti)


def team_per_capo(oggi=None) -> dict[int, set[int]]:
    """``{capo: {persone}}`` con la regola capo/team di «Il mio team» (``build_responsabile_effettivo_map``:
    regola unica capo_team quando è accesa); ex dipendenti esclusi."""
    from .in_forza import mai_candidati_ids
    from .reparto_canonico import build_responsabile_effettivo_map

    cessati = mai_candidati_ids(oggi)
    out: dict[int, set[int]] = {}
    for lid, capo in build_responsabile_effettivo_map().items():
        if capo and int(capo) != int(lid) and lid not in cessati:
            out.setdefault(int(capo), set()).add(int(lid))
    return out


def scadenze_tutte(oggi, giorni: int = GIORNI_TEAM) -> list[dict]:
    """Voci dello scadenzario HR (corsi obbligatori, visite, qualifiche da seguire) scadute o in
    scadenza entro ``giorni``: la stessa fonte della pagina, calcolata una volta sola."""
    from ..views._helpers import _build_scadenzario_voci

    voci = _build_scadenzario_voci(None, periodo=(oggi - timedelta(days=3650), oggi + timedelta(days=giorni)),
                                   tutte_le_fonti=True)
    return [v for v in voci if v.get("kind") in KIND_TEAM]


def scadenze_team(membri, voci: list[dict], oggi, *, solo_promemoria: bool) -> list[dict]:
    """Le voci delle persone ``membri``; con ``solo_promemoria`` solo quelle a un giorno di
    promemoria (il digest quotidiano del capo non ripete ogni mattina lo stesso elenco)."""
    from core.notifiche import giorno_di_promemoria

    membri = set(membri or ())
    out = [v for v in voci if v.get("legacy_id") in membri]
    if solo_promemoria:
        out = [v for v in out if v.get("giorni") is not None and giorno_di_promemoria(int(v["giorni"]), GIORNI_TEAM)]
    return sorted(out, key=lambda v: (v["data_scadenza"], v.get("cognome") or ""))
