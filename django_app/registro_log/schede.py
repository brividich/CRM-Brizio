"""Riquadri del Registro accessi dentro le schede del SOC: «Chi ha usato questo PC» e «Dove è entrato».

Unica definizione dei numeri: ogni riquadro conta con gli stessi filtri del link che apre l'elenco
del registro (periodo, sezione, eventi silenziati esclusi, file/stampe/USB esclusi). Il link passa da
:func:`url_elenco`, l'unico punto da cambiare quando l'elenco cambia indirizzo.

Chi può vedere questi riquadri lo decide ``security.permissions.can_view_registro_accessi``.
"""
from __future__ import annotations

from urllib.parse import urlencode

from django.db.models import Count, Max, Q
from django.urls import reverse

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


def url_indagine(*, account=(), host: str = "", vista: str = "", dal=None, al=None, riferimento: str = "") -> str:
    """Il modulo «Apri un'indagine» già compilato: su una persona (tutti i suoi account) o su un PC. Il motivo si scrive a mano."""
    account = ", ".join(account)[:500]
    parametri = {"soggetto": "persona" if account else "pc", "account": account, "filtro_testo": "" if account else host,
                 "vista": vista, "dal": dal.isoformat() if dal else "", "al": al.isoformat() if al else "", "riferimento": riferimento}
    return reverse("security:registro_log_indagini") + "?" + urlencode({k: v for k, v in parametri.items() if v}) + "#apri"


def url_indagine_alert(alert) -> str:
    """L'indagine che chiarisce un alert su file o USB (gli unici senza dettagli nel SOC); vuoto per gli altri alert."""
    from django.utils import timezone

    p = (alert.event.payload or {}) if alert.event_id else {}
    if alert.event_id is None or alert.event.event_type != "registro_log" or p.get("motivo") not in ("file_massivi", "usb_server"):
        return ""
    quando = alert.event.occurred_at or alert.created_at
    giorno = timezone.localtime(quando).date()
    usb = p["motivo"] == "usb_server" or str(p.get("categoria") or "").startswith("usb_")
    return url_indagine(account=[p["account"]] if p.get("account") else (), host=str(p.get("host") or p.get("fonte") or ""),
                        vista="usb" if usb else "file", dal=giorno, al=giorno, riferimento=f"Alert {alert.pk}")


def _base(cond: Q):
    """Lo stesso catalogo della pagina Archivi per il periodo dei riquadri (consulta.periodo)."""
    from . import consulta

    _tutto, per, _regole = consulta.periodo(consulta.Filtri(giorni=str(GIORNI)))
    return per.filter(cond)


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
    """Chi ha visto i riquadri del registro in una scheda del SOC: audit del portale e flusso «consultazioni» (R9)."""
    from . import consultazioni

    consultazioni.registra(request, "registro_log_scheda", {"scheda": scheda, "chi": chi})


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
