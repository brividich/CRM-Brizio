"""Riquadri del Registro accessi dentro le schede del SOC: «Chi ha usato questo PC» e «Dove è entrato».

Unica definizione dei numeri: ogni riquadro conta con gli stessi filtri del link che apre l'elenco
del registro (periodo, sezione, eventi silenziati esclusi, file/stampe/USB esclusi). Il link passa da
:func:`url_elenco`, l'unico punto da cambiare quando l'elenco cambia indirizzo.

Chi può vedere questi riquadri lo decide ``security.permissions.can_view_registro_accessi``.
"""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils import timezone

from . import regole

GIORNI = 7
RIGHE = 10
GRUPPI_MAX = 500
CATEGORIE_FUORI_ORARIO = ("accesso", "accesso_privilegiato")


def condizione_host(nome: str) -> Q:
    """Eventi di un sistema: nome uguale (maiuscole ignorate) o nome completo ``NOME.dominio``."""
    nome = (nome or "").strip()
    if not nome:
        return Q(pk__in=[])
    return Q(host__iexact=nome) | Q(host__istartswith=nome + ".")


def condizione_account(nomi) -> Q:
    """Eventi di uno o più account: nome uguale o ``DOMINIO\\nome`` (come le regole di silenzio)."""
    q = Q(pk__in=[])
    for n in dict.fromkeys((str(x or "").strip() for x in nomi)):
        if n:
            q |= Q(account__iexact=n) | Q(account__iendswith="\\" + n)
    return q


def url_elenco(*, host: str = "", account=(), **filtri) -> str:
    """Link all'elenco del registro con i filtri dei riquadri."""
    parametri = [("giorni", str(GIORNI))]
    if host:
        parametri.append(("host", host))
    parametri += [("account", a) for a in account]
    parametri += [(k, v) for k, v in filtri.items() if v]
    return reverse("security:registro_log_eventi") + "?" + urlencode(parametri)


def _base(cond: Q):
    from . import silenzi
    from .models import EventoRegistro

    qs = EventoRegistro.objects.filter(quando__gte=timezone.now() - timedelta(days=GIORNI)).exclude(
        categoria__in=regole.CATEGORIE_RISERVATE).filter(cond)
    return silenzi.escludi(qs, silenzi.regole_in_vigore())


def _riepilogo(cond: Q, *, per: str, link: dict) -> dict:
    """Quattro conteggi (una query) e i gruppi per ``per`` (``account`` o ``host``, una query)."""
    qs = _base(cond)
    falliti = regole.SEZIONI["falliti"][1]
    fuori = Q(fuori_orario=True, categoria__in=CATEGORIE_FUORI_ORARIO)
    conti = qs.aggregate(
        accessi=Count("id", filter=Q(categoria="accesso")),
        privilegi=Count("id", filter=Q(privilegiato=True)),
        fuori=Count("id", filter=fuori),
        falliti=Count("id", filter=Q(categoria__in=falliti)),
    )
    gruppi = list(
        qs.exclude(**{per: ""}).values(per)
        .annotate(n=Count("id"), accessi=Count("id", filter=Q(categoria="accesso")),
                  privilegi=Count("id", filter=Q(privilegiato=True)), fuori=Count("id", filter=fuori),
                  falliti=Count("id", filter=Q(categoria__in=falliti)), ultimo=Max("quando"))
        .order_by("-ultimo")[:GRUPPI_MAX]
    )
    for g in gruppi:
        g["nome"] = g[per]
        filtro = {"host": g[per]} if per == "host" else {"account": [g[per]]}
        g["url"] = url_elenco(**{**link, **filtro})
    return {
        "giorni": GIORNI,
        "conti": conti,
        "url": {
            "tutti": url_elenco(**link),
            "accessi": url_elenco(**link, categoria="accesso"),
            "privilegi": url_elenco(**link, vista="ads"),
            "fuori": url_elenco(**link, vista="fuori"),
            "falliti": url_elenco(**link, sezione="falliti"),
        },
        "gruppi": gruppi[:RIGHE],
        "gruppi_n": len(gruppi),
        "gruppi_troncati": len(gruppi) >= GRUPPI_MAX,
        "righe": RIGHE,
    }


def registra_consultazione(request, scheda: str, chi) -> None:
    """Chi ha visto i riquadri del registro in una scheda del SOC resta nell'audit del portale (R9)."""
    from core.audit import log_action

    log_action(request, "registro_log_scheda", "registro_log", {"scheda": scheda, "chi": chi})


def per_host(nome: str) -> dict | None:
    """«Chi ha usato questo PC»: eventi del registro con quel sistema come host, raggruppati per account."""
    if not (nome or "").strip():
        return None
    return _riepilogo(condizione_host(nome), per="account", link={"host": nome})


def per_account(nomi) -> dict | None:
    """«Dove è entrato»: eventi di tutti gli account di una persona, raggruppati per sistema."""
    visti, unici = set(), []
    for n in (str(x or "").strip() for x in nomi):
        if n and n.casefold() not in visti:
            visti.add(n.casefold())
            unici.append(n)
    nomi = unici
    if not nomi:
        return None
    dati = _riepilogo(condizione_account(nomi), per="host", link={"account": nomi})
    dati["account"] = nomi
    return dati
