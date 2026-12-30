"""Accessi non riusciti a raffica: quanti tentativi veri ci sono dietro gli eventi e da dove arrivano.

Un solo tentativo con la password sbagliata lascia più eventi: il controller di dominio che risponde chiede
conferma al principale (evento su tutti e due) e Windows riprova da solo più volte in pochi secondi. Contare gli
eventi apriva alert per chi aveva sbagliato una volta. Un **tentativo** qui è: stesso account, stessa provenienza,
entro :data:`SECONDI_TENTATIVO` secondi dal primo evento (finestra fissa: una raffica lunga resta tanti tentativi).

Lo usano la regola del SOC (``ciclo.invia_al_soc``) e la scheda dell'alert.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

MINUTI = 15
SECONDI_TENTATIVO = 10
# Molti eventi in pochi secondi (password provate da un programma) restano un alert anche se i tentativi sono pochi.
FATTORE_EVENTI = 3
RIGHE = 10


def conta(eventi) -> int:
    """Tentativi dentro ``eventi``: coppie (quando, provenienza) in ordine di ora."""
    inizio, n = {}, 0
    for quando, da in eventi:
        da = (da or "").lower()
        primo = inizio.get(da)
        if primo is None or (quando - primo).total_seconds() >= SECONDI_TENTATIVO:
            inizio[da] = quando
            n += 1
    return n


def raffica(tentativi: int, eventi: int, soglia: int) -> bool:
    return tentativi >= soglia or eventi >= soglia * FATTORE_EVENTI


def dell_alert(alert) -> dict | None:
    """Provenienze, motivi e sistemi dei tentativi di un alert «accessi non riusciti»; None per gli altri alert.

    I numeri sono quelli dell'elenco aperto dal link (stessi filtri, stesso periodo)."""
    from django.urls import reverse
    from urllib.parse import urlencode

    from . import consulta

    ev = alert.event if alert.event_id else None
    p = (ev.payload or {}) if ev else {}
    if ev is None or ev.event_type != "registro_log" or p.get("motivo") != "falliti" or not p.get("account"):
        return None
    fine = timezone.localtime(ev.occurred_at or alert.created_at)
    inizio = fine - timedelta(minutes=MINUTI)
    parametri = {"sezione": "falliti", "categoria": "accesso_fallito", "account": str(p["account"]), "giorni": "date",
                 "dal": inizio.date().isoformat(), "dalle": f"{inizio:%H:%M:%S}",
                 "al": fine.date().isoformat(), "alle": f"{fine:%H:%M:%S}", "silenziati": "1"}
    righe = list(consulta.elenco(consulta.filtri_da(parametri)).order_by("quando", "id")
                 .values_list("quando", "ip_origine", "descrizione", "host", "fonte_nome"))
    gruppi = {}
    for quando, da, motivo, host, fonte in righe:
        g = gruppi.setdefault((da or "").lower(), {"da": da, "eventi": [], "motivi": {}, "sistemi": {}})
        g["eventi"].append((quando, da))
        g["motivi"][motivo] = True
        g["sistemi"][(host or fonte or "").split(".")[0]] = True
        g["ultimo"] = quando
    nomi = _nomi([g["da"] for g in gruppi.values() if g["da"]])
    elenco = [{"da": g["da"], "nome": nomi.get(g["da"], ""), "tentativi": conta(g["eventi"]), "eventi": len(g["eventi"]),
               "motivi": list(g["motivi"]), "sistemi": [s for s in g["sistemi"] if s], "ultimo": g["ultimo"]}
              for g in gruppi.values()]
    elenco.sort(key=lambda g: (-g["tentativi"], -g["eventi"]))
    base = reverse("security:registro_log_eventi") + "?"
    return {
        "account": p["account"], "inizio": inizio, "fine": fine, "eventi": len(righe),
        "tentativi": sum(g["tentativi"] for g in elenco), "provenienze": elenco[:RIGHE],
        "altre": max(0, len(elenco) - RIGHE), "secondi": SECONDI_TENTATIVO,
        "url": base + urlencode({**parametri, "gruppo": "evento"}),
        "url_giorno": base + urlencode({"sezione": "falliti", "account": p["account"], "giorni": "date",
                                        "dal": fine.date().isoformat(), "al": fine.date().isoformat(),
                                        "silenziati": "1", "gruppo": "ip_origine"}),
    }


def _nomi(indirizzi: list[str]) -> dict[str, str]:
    """IP → nome del PC secondo il DHCP di oggi."""
    from assets.models import IndirizzoRete

    return {ip: nome.split(".")[0] for ip, nome in IndirizzoRete.objects.filter(ip__in=indirizzi[:200])
            .exclude(nome_dhcp="").values_list("ip", "nome_dhcp")}
