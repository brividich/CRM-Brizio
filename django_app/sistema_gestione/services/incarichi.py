"""Chi fa cosa su CAR, rilievi di clienti ed enti e Self Audit LPT: si sceglie in Impostazioni.

Una funzione può andare a ruoli dell'organigramma, ruoli del portale, persone o gruppi già definiti
(2° e 3° livello, auditor interni). Finché non si sceglie nessuno vale il permesso ACL indicato in
``FUNZIONI``. Una delega in corso si aggiunge sempre. Le regole di indipendenza (chi risponde
dell'azione non ne verifica l'efficacia) restano nelle viste e non si delegano.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from ..acl_bootstrap import PERM_AUDIT_APPROVA, PERM_AUDIT_EDIT
from ..models import Auditor, DelegaIncarico, IncaricoAudit

LIV2, LIV3, AUDITOR_INTERNI = "SELF_LIV2", "SELF_LIV3", "AUDITOR_INTERNI"
GRUPPI = {LIV2: "2° livello", LIV3: "3° livello", AUDITOR_INTERNI: "Auditor interni"}


@dataclass(frozen=True)
class Funzione:
    codice: str
    gruppo: str  # "car" o "self": la scheda delle Impostazioni
    etichetta: str
    permesso: str = ""  # vale finché non si sceglie nessuno
    include: tuple[str, ...] = ()  # gruppi selezionabili
    proposti: tuple[str, ...] = ()  # gruppi già spuntati la prima volta


_TUTTI = (LIV2, LIV3, AUDITOR_INTERNI)
FUNZIONI = {f.codice: f for f in (
    Funzione("CAR_APPROVA", "car", "Approva analisi e azione", PERM_AUDIT_APPROVA),
    Funzione("CAR_PROROGA", "car", "Concede le proroghe", PERM_AUDIT_APPROVA),
    Funzione("CAR_CHIUDE", "car", "Verifica l'efficacia e chiude la CAR", PERM_AUDIT_APPROVA),
    Funzione("RILIEVI_ESTERNI", "car", "Trascrive i rilievi di clienti ed enti (MSO)", PERM_AUDIT_EDIT),
    Funzione(LIV2, "self", "2° livello"),
    Funzione(LIV3, "self", "3° livello"),
    Funzione("SELF_GESTIONE", "self", "Pianifica e modifica i Self Audit", PERM_AUDIT_EDIT, _TUTTI, (LIV2, LIV3)),
    Funzione("SELF_DOCUMENTI", "self", "Carica checklist e verbale PDF", PERM_AUDIT_EDIT, _TUTTI, (LIV3,)),
    Funzione("SELF_RILIEVI", "self", "Trascrive i rilievi", PERM_AUDIT_EDIT, _TUTTI, (LIV2, AUDITOR_INTERNI)),
    Funzione("SELF_CHIUDE", "self", "Chiude il Self Audit", PERM_AUDIT_APPROVA, _TUTTI, ()),
)}
CAR = ("CAR_APPROVA", "CAR_PROROGA", "CAR_CHIUDE")
SELF = tuple(c for c, f in FUNZIONI.items() if f.gruppo == "self")
PERMESSI = {PERM_AUDIT_APPROVA: "Audit: approva", PERM_AUDIT_EDIT: "Audit: prepara"}


def _utenti_portale(gruppo_ids) -> set[int]:
    """Account che hanno oggi uno di questi ruoli del portale, assegnato a mano o dall'organigramma."""
    from core.models import AccessGroupMembership, Profile
    from core.permessi.organigramma import utenti_del_gruppo
    from core.permessi.scadenze import q_appartenenze_valide

    legacy = set(AccessGroupMembership.objects.filter(q_appartenenze_valide(), group_id__in=gruppo_ids)
                 .values_list("legacy_user_id", flat=True))
    for pk in gruppo_ids:
        legacy |= utenti_del_gruppo(pk)
    return set(Profile.objects.filter(legacy_user_id__in=legacy).values_list("user_id", flat=True)) if legacy else set()


def _incarico(codice: str):
    return (IncaricoAudit.objects.filter(funzione=codice)
            .prefetch_related("ruoli_organigramma", "ruoli_portale", "persone").first())


def configurato(incarico) -> bool:
    return bool(incarico and (incarico.include or incarico.ruoli_organigramma.all() or incarico.ruoli_portale.all()
                              or incarico.persone.all()))


def _ids(incarico) -> set[int]:
    """Account scelti da un incarico, senza deleghe. 2° e 3° livello non includono altri gruppi: niente giri."""
    from core.operational_roles import get_users_for_role

    if incarico is None:
        return set()
    ids = {u.pk for u in incarico.persone.all()}
    for ruolo in incarico.ruoli_organigramma.all():
        if ruolo.is_active:
            ids |= {u.pk for u in get_users_for_role(ruolo.pk)}
    gruppi = [g.pk for g in incarico.ruoli_portale.all() if g.is_active]
    if gruppi:
        ids |= _utenti_portale(gruppi)
    for gruppo in incarico.include or []:
        if gruppo == AUDITOR_INTERNI:
            ids |= set(Auditor.objects.filter(attivo=True, interno=True, user__isnull=False)
                       .values_list("user_id", flat=True))
        elif gruppo in (LIV2, LIV3) and incarico.funzione not in (LIV2, LIV3):
            ids |= _ids(_incarico(gruppo)) | delegati(gruppo)
    return ids


def deleghe_in_corso(oggi=None):
    oggi = oggi or timezone.localdate()
    return DelegaIncarico.objects.filter(Q(al__isnull=True) | Q(al__gte=oggi), revocata_il__isnull=True, dal__lte=oggi)


def delegati(codice: str) -> set[int]:
    return set(deleghe_in_corso().filter(funzione=codice).values_list("delegato_id", flat=True))


def stato(codice: str) -> dict:
    """{configurato, ids}: chi è incaricato oggi, deleghe comprese."""
    incarico = _incarico(codice)
    scelto = configurato(incarico)
    return {"configurato": scelto, "ids": (_ids(incarico) if scelto else set()) | delegati(codice)}


def persone(codice: str) -> list:
    return list(get_user_model().objects.filter(pk__in=stato(codice)["ids"], is_active=True)
                .order_by("first_name", "last_name", "username"))


def puo(request, codice: str) -> bool:
    from ..views import _has_perm

    user = request.user
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    memo = request.__dict__.setdefault("_sg_incarichi", {})
    if codice not in memo:
        dati = stato(codice)
        permesso = FUNZIONI[codice].permesso
        memo[codice] = user.pk in dati["ids"] or bool(
            not dati["configurato"] and permesso and _has_perm(request, permesso))
    return memo[codice]


def puo_una(request, codici) -> bool:
    return any(puo(request, c) for c in codici)
