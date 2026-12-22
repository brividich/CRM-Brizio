"""Pagina «Riepilogo» (/assenze/): le mie assenze, richieste in sospeso, chi è assente, certificazioni presenza.

Solo lettura e nessuna regola propria: le righe sono quelle di ``_load_personal``,
della coda di «Assenze del reparto» e del calendario, con lo stesso perimetro di
visibilità. Chi vede solo le proprie assenze ha solo i blocchi personali.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone

from . import mie_richieste

TIPO_PRESENZA = "Certifica presenza"
# Presenti al lavoro: non contano fra gli assenti.
TIPI_NON_ASSENTI = {TIPO_PRESENZA, "Flessibilità"}
LIMITE_PERSONALI = 40
LIMITE_PROGRAMMA = 5
LIMITE_CODA = 8
GIORNI_ASSENTI = 7
GIORNI_CERTIFICAZIONI = 30
LIMITE_CERTIFICAZIONI = 8


def _naive(dt: datetime) -> datetime:
    return timezone.localtime(dt).replace(tzinfo=None) if timezone.is_aware(dt) else dt


def _riga_persona(evento: dict, oggi) -> dict | None:
    """Evento del calendario → riga con date locali ed etichette."""
    inizio, fine = mie_richieste._da_iso(evento.get("start")), mie_richieste._da_iso(evento.get("end"))
    props = evento.get("extendedProps") or {}
    stato = str(props.get("consenso") or "")
    if inizio is None or fine is None or "rifiut" in stato.lower():
        return None
    intera = fine.date() > inizio.date() or (inizio.hour, inizio.minute) == (0, 0) and (fine.hour, fine.minute) >= (23, 59)
    tipo = str(props.get("tipo") or "")
    return {
        "id": evento.get("id"),
        "dipendente": evento.get("title"),
        "tipo": tipo,
        "tipo_key": mie_richieste.chiave_tipo(tipo),
        "attesa": "approv" not in stato.lower(),
        "stato": stato,
        "inizio": inizio,
        "fine": fine,
        "orario": "" if intera else f"{inizio:%H:%M}–{fine:%H:%M}",
        "periodo_label": mie_richieste._periodo(inizio, fine, oggi.year, intera),
    }


def _giorni_assenti(righe: list[dict], oggi) -> list[dict]:
    """Oggi e i sei giorni dopo: chi è assente, una volta per persona."""
    giorni = []
    for n in range(GIORNI_ASSENTI):
        giorno = oggi + timedelta(days=n)
        persone: dict[str, dict] = {}
        for r in sorted(righe, key=lambda r: (r["attesa"], r["inizio"])):
            if r["tipo"] in TIPI_NON_ASSENTI or not (r["inizio"].date() <= giorno <= r["fine"].date()):
                continue
            persone.setdefault(str(r["dipendente"]), r)
        giorni.append({
            "label": "Oggi" if n == 0 else "Domani" if n == 1
            else f"{mie_richieste.GIORNI[giorno.weekday()]} {giorno.day} {mie_richieste.MESI[giorno.month - 1]}",
            "iso": giorno.isoformat(),
            "festivo": giorno.weekday() >= 5,
            "persone": sorted(persone.values(), key=lambda r: (r["attesa"], str(r["dipendente"]))),
            # Il numero conta solo le approvate; quelle in attesa sono segnate a parte.
            "n": sum(not r["attesa"] for r in persone.values()),
            "n_attesa": sum(r["attesa"] for r in persone.values()),
        })
    massimo = max((g["n"] for g in giorni), default=0) or 1
    for g in giorni:
        g["style"] = f"width:{g['n'] * 100 // massimo}%"
    return giorni


def _coda(request, perms) -> dict:
    """Richieste da decidere: tutta l'azienda o il proprio team, come «Assenze del reparto»."""
    from .views import _helpers
    from .views.richieste import _load_all_pending, count_all_pending

    nome, email, legacy_id = _helpers._legacy_identity(request)
    mie = _helpers.count_pending_for_manager(legacy_id, manager_name=nome, manager_email=email)
    azienda = perms.get("view_scope") == "all"
    if azienda:
        righe, n = _load_all_pending(limit=LIMITE_CODA, prima_le_vicine=True), count_all_pending()
    else:
        righe = _helpers._load_pending_for_manager(legacy_id, limit=max(mie, 1), manager_name=nome, manager_email=email)
        n = mie
    oggi = timezone.localdate()
    ora = _naive(timezone.localtime())
    out = []
    for r in righe:
        inizio = mie_richieste._da_etichetta(r.get("inizio_label"))
        fine = mie_richieste._da_etichetta(r.get("fine_label"))
        if inizio and fine:
            intera = fine.date() > inizio.date() or (fine - inizio) >= timedelta(hours=23, minutes=59)
            periodo = mie_richieste._periodo(inizio, fine, oggi.year, intera)
        else:
            periodo = r.get("inizio_label") or ""
        mancano = (inizio.date() - oggi).days if inizio else None
        out.append({
            "dipendente": r.get("dipendente"), "tipo": r.get("tipo"),
            "tipo_key": mie_richieste.chiave_tipo(r.get("tipo")),
            "periodo_label": periodo,
            "attesa_label": mie_richieste._attesa(mie_richieste._da_etichetta(r.get("creata_label")), ora)[0],
            "inizio": inizio or datetime.max,
            "urgenza": "" if mancano is None or mancano > 3 else "già iniziata" if mancano < 0
            else "oggi" if mancano == 0 else "domani" if mancano == 1 else f"fra {mancano} giorni",
        })
    out.sort(key=lambda r: r["inizio"])
    return {"righe": out[:LIMITE_CODA], "n": n, "mie": mie, "azienda": azienda}


def contesto(request) -> dict:
    from .views import _helpers, eventi

    perms = _helpers._assenze_permissions(request)
    nome, email, _legacy_id = _helpers._legacy_identity(request)
    personali = _helpers._load_personal(nome, email, limit=LIMITE_PERSONALI, prima_aperte=True)
    ctx = mie_richieste.contesto(personali)
    gruppi = {g["chiave"]: g["righe"] for g in ctx["mr_gruppi"]}
    programma = [r for r in gruppi.get("programma", []) if r["tipo"] != TIPO_PRESENZA]
    ctx.update({
        "rp_attesa": gruppi.get("attesa", []),
        "rp_programma": programma[:LIMITE_PROGRAMMA],
        "rp_n_programma": len(programma),
        "rp_prossima": programma[0] if programma else None,
        "rp_ha_storico": bool(personali),
        "rp_giorni_cert": GIORNI_CERTIFICAZIONI,
    })

    oggi = timezone.localdate()
    if perms.get("view_scope") not in {"all", "reparto"}:
        ctx["rp_cert"] = [
            {"dipendente": "", "periodo_label": r["periodo_label"], "stato": r["stato"], "attesa": r["gruppo"] == "attesa"}
            for r in sorted((r for r in personali if r["tipo"] == TIPO_PRESENZA and r["gruppo"] != "rifiutate"),
                            key=lambda r: r["_inizio"] or datetime.min, reverse=True)
        ][:LIMITE_CERTIFICAZIONI]
        return ctx

    mezzanotte = datetime.combine(oggi, datetime.min.time())
    righe = [
        r for e in eventi._load_events(
            start=mezzanotte - timedelta(days=GIORNI_CERTIFICAZIONI),
            end=mezzanotte + timedelta(days=GIORNI_ASSENTI) - timedelta(seconds=1),
            manager_scope=eventi._events_manager_scope(request),
        ) if (r := _riga_persona(e, oggi))
    ]
    cert = sorted((r for r in righe if r["tipo"] == TIPO_PRESENZA), key=lambda r: r["inizio"], reverse=True)
    giorni = _giorni_assenti(righe, oggi)
    ctx.update({
        "rp_team": True,
        "rp_coda": _coda(request, perms),
        "rp_giorni": giorni,
        "rp_oggi": giorni[0],
        "rp_cert": cert[:LIMITE_CERTIFICAZIONI],
        "rp_n_cert": len(cert),
    })
    return ctx
