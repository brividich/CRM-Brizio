"""Accessi di una persona o di un fornitore a partire dai suoi account del Registro identità (n.23).

Pezzo riusabile: lo usano il pannello identità del SOC e (tramite ``security:identita_accessi``) la
scheda fornitore. VPN dagli accessi letti dal Firebox; «Dove è entrato» dal Registro accessi, solo per
chi può consultarlo (``can_view_registro_accessi``), con gli stessi conteggi e link delle schede SOC
(``registro_log.schede.per_account``).
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

VPN_GIORNI = 90
VPN_RIGHE = 10


def nomi_account(righe) -> list[str]:
    """Nomi con cui gli account compaiono nei log: login AD, UPN e nome prima della @, utente VPN, login del portale."""
    nomi = []
    for r in righe:
        if r.tipo == r.TIPO_BADGE:
            continue
        valore = r.nome if r.tipo == r.TIPO_PORTALE else r.chiave
        nomi.append(valore)
        if r.tipo == r.TIPO_M365 and "@" in (r.chiave or "") and "#ext#" not in r.chiave:
            nomi.append(r.chiave.split("@", 1)[0])
    visti, out = set(), []
    for n in (str(x or "").strip() for x in nomi):
        if n and n.casefold() not in visti:
            visti.add(n.casefold())
            out.append(n)
    return out


def _vpn(righe) -> dict:
    from security.models import SecurityVpnAccess

    chiavi = sorted({r.chiave for r in righe if r.tipo == r.TIPO_VPN and r.chiave})
    if not chiavi:
        return {"elenco": [], "totale": 0, "negati": 0, "giorni": VPN_GIORNI, "letti": False}
    q = Q()
    for k in chiavi[:50]:
        q |= Q(username__iexact=k) | Q(username__iendswith="\\" + k)
    qs = SecurityVpnAccess.objects.filter(q, login_at__gte=timezone.now() - timedelta(days=VPN_GIORNI))
    conti = qs.aggregate(totale=Count("id"), negati=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)))
    elenco = list(qs.order_by("-login_at")[:VPN_RIGHE]) if conti["totale"] else []
    return {"elenco": elenco, "totale": conti["totale"], "negati": conti["negati"], "giorni": VPN_GIORNI, "letti": True}


def accessi(righe, *, vede_registro: bool) -> dict:
    righe = list(righe)
    nomi = nomi_account(righe)
    registro = None
    if vede_registro and nomi:
        from registro_log import schede

        registro = schede.per_account(nomi)
    return {"nomi": nomi, "vpn": _vpn(righe), "registro": registro, "vede_registro": vede_registro}
