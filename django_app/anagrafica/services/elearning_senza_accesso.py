"""Chi non è mai entrato nel portale e i corsi online che deve ancora fare.

Non legge le notifiche e non può aprire il corso con il login: per queste persone la
strada è il link aperto (``elearning_link_aperto``), da telefono con il QR del foglio di
reparto. Unica fonte di pagina, foglio stampato ed export.
"""
from __future__ import annotations

from collections import defaultdict

from django.db.models import Q
from django.utils import timezone

from ..models_elearning import TrainingElearningLinkAperto
from ..models_formazione import TrainingAssignment, TrainingEmployeeRecord, TrainingEnrollment
from .elearning_fruizione import corsi_pubblicati

SENZA_UTENTE, MAI_ENTRATO = "Senza utente", "Mai entrato"
SENZA_REPARTO = "Senza reparto"
APERTE = ("ASSEGNATO", "IN_CORSO", "SCADUTO")


def mai_entrati(oggi=None) -> tuple[dict[int, dict], int]:
    """({legacy_id: {nome, reparto, motivo, corsi}}, persone in organico)."""
    from core import naming
    from core.models import Profile

    from .uscite import _organico

    entrati = set(Profile.objects.filter(user__last_login__isnull=False).values_list("legacy_user_id", flat=True))
    organico = _organico(oggi or timezone.localdate())
    out = {}
    for r in organico:
        utente = r.get("utente_id")
        if utente and int(utente) in entrati:
            continue
        lid = int(r["id"])
        out[lid] = {"legacy_id": lid, "nome": naming.nome_completo(r.get("nome"), r.get("cognome")) or f"#{lid}",
                    "reparto": (r.get("reparto") or "").strip() or SENZA_REPARTO,
                    "motivo": MAI_ENTRATO if utente else SENZA_UTENTE, "corsi": []}
    return out, len(organico)


def _da_fare(corsi: dict, oggi) -> dict[int, dict[int, object]]:
    """{corso: {persona: scadenza o None}}: assegnazioni, iscrizioni e-learning ed edizioni online
    aperte, senza chi ha già un completamento valido."""
    from .elearning_assegnazioni import iscritti_edizioni_aperte
    from .elearning_notifications import iter_corsi_da_completare
    from .formazione_aula import scadenza_online

    out: dict[int, dict] = defaultdict(dict)
    for v in iter_corsi_da_completare():
        out[v.corso_id][v.legacy_anagrafica_id] = None
    for cid, lid, entro in (TrainingAssignment.objects.filter(corso__in=list(corsi), stato__in=APERTE)
                            .order_by("ciclo").values_list("corso_id", "legacy_anagrafica_id", "due_date")):
        if lid in out.get(cid, {}):
            out[cid][lid] = entro
    fatti = set(TrainingEmployeeRecord.objects
                .filter(corso__in=list(corsi), idoneo=True, annullato_il__isnull=True, data_completamento__lte=oggi)
                .filter(Q(data_scadenza__isnull=True) | Q(data_scadenza__gte=oggi))
                .values_list("corso_id", "legacy_anagrafica_id"))
    aperti = iscritti_edizioni_aperte(corsi) - fatti
    if aperti:  # solo edizioni online: quelle in aula non si fanno dal link
        for e in (TrainingEnrollment.objects.filter(sessione__corso__in=list(corsi), sessione__modalita="ONLINE")
                  .exclude(sessione__stato__in=("COMPLETATA", "ANNULLATA")).select_related("sessione")):
            cid, lid = e.sessione.corso_id, e.legacy_anagrafica_id
            if (cid, lid) in aperti and out[cid].get(lid) is None:
                out[cid][lid] = scadenza_online(e.sessione)
    return out


def calcola(oggi=None) -> dict:
    oggi = oggi or timezone.localdate()
    persone, n_organico = mai_entrati(oggi)
    pubblicati = {c.pk: c for c in corsi_pubblicati()}
    da_fare = _da_fare(pubblicati, oggi)
    link = {li.corso_id: li for li in TrainingElearningLinkAperto.objects.filter(corso__in=list(pubblicati))}
    corsi = []
    for pk, corso in sorted(pubblicati.items(), key=lambda x: x[1].titolo.casefold()):
        voci = {lid: s for lid, s in da_fare.get(pk, {}).items() if lid in persone}
        if not voci:
            continue
        li = link.get(pk)
        funziona = bool(li and li.attivo and not (li.scade_il and li.scade_il < oggi))
        termini = [s for s in voci.values() if s]
        corsi.append({"corso": corso, "n": len(voci), "entro": min(termini) if termini else None, "link": li,
                      "attivo": funziona, "scaduto": bool(li and li.attivo and not funziona)})
        for lid, entro in voci.items():
            persone[lid]["corsi"].append({"corso": corso, "entro": entro, "attivo": funziona})
    return {
        "persone": sorted(persone.values(), key=lambda p: (p["reparto"].casefold(), p["nome"].casefold())),
        "n_organico": n_organico, "corsi": corsi, "fermi": _fermi(set(pubblicati), set(persone)),
        "con_corsi": sum(1 for p in persone.values() if p["corsi"]),
    }


def _fermi(pubblicati: set[int], mai: set[int]) -> list[dict]:
    """Corsi con slide e assegnazioni aperte che nessuno può fare: online spento o non pubblicato."""
    from .in_forza import mai_candidati_ids

    cessati, per_corso = mai_candidati_ids(), {}
    for a in (TrainingAssignment.objects.filter(stato__in=APERTE, corso__slides__is_active=True)
              .exclude(corso__in=list(pubblicati)).select_related("corso").distinct()):
        if a.legacy_anagrafica_id in cessati:
            continue
        r = per_corso.setdefault(a.corso_id, {"corso": a.corso, "persone": set(), "entro": None})
        r["persone"].add(a.legacy_anagrafica_id)
        if a.due_date and (r["entro"] is None or a.due_date < r["entro"]):
            r["entro"] = a.due_date
    return sorted(({"corso": r["corso"], "n": len(r["persone"]), "n_mai": len(r["persone"] & mai), "entro": r["entro"]}
                   for r in per_corso.values()), key=lambda r: -r["n"])


def filtra(persone: list[dict], *, reparto: str = "", solo_corsi: bool = False) -> list[dict]:
    return [p for p in persone if (not reparto or p["reparto"].casefold() == reparto.casefold())
            and (not solo_corsi or p["corsi"])]


def fogli(dati: dict, reparto: str = "") -> list[dict]:
    """Un foglio per reparto: solo i corsi con il link che funziona, con le persone che li devono fare."""
    per_reparto: dict[str, dict] = {}
    for p in filtra(dati["persone"], reparto=reparto, solo_corsi=True):
        attivi = [c for c in p["corsi"] if c["attivo"]]
        if not attivi:
            continue
        f = per_reparto.setdefault(p["reparto"], {"reparto": p["reparto"], "corsi": {}, "persone": []})
        f["persone"].append({"nome": p["nome"], "corsi": attivi})
        for c in attivi:
            f["corsi"].setdefault(c["corso"].pk, c["corso"])
    return [{**f, "corsi": list(f["corsi"].values())} for _k, f in sorted(per_reparto.items())]
