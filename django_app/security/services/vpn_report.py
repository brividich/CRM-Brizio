"""Report PDF ed Excel di SOC › Accessi VPN: stessi filtri e stessi numeri della pagina.

I numeri vengono da ``vpn_history`` (le funzioni della pagina); l'impaginazione è quella dei report di
Rete e VPN (``assets.services.rete_report.pdf/excel``). Contiene nomi utente e IP di origine: si scarica
solo con il permesso della pagina e il download resta nel registro.
"""
from __future__ import annotations

from django.db.models import Count, Max, Q
from django.utils import timezone

from security.models import SecurityVpnAccess
from security.services.vpn_history import vpn_daily_series, vpn_findings, vpn_history_summary, vpn_hour_profile

MAX_ACCESSI = 5000
GIORNI_BREVI = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")
VERDE, ROSSO = "16A34A", "DC3C3D"
LIVELLI = {"high": "Alta", "warning": "Media", "info": "Informativa"}


def _dt(v) -> str:
    return timezone.localtime(v).strftime("%d/%m/%Y %H:%M") if v else ""


def _durata(secondi) -> str:
    if not secondi:
        return ""
    ore, resto = divmod(int(secondi), 3600)
    return f"{ore} h {resto // 60:02d} min" if ore else f"{resto // 60} min"


def descrivi_filtro(filters: dict, day_from, day_to) -> str:
    parti = []
    if day_from and day_to:
        parti.append(f"dal {day_from:%d/%m/%Y} al {day_to:%d/%m/%Y}")
    tipo = {"vpn": "solo VPN", "firewall": "solo accessi al firewall", "guest": "solo ospiti", "other": "altri accessi"}.get(filters.get("kind"))
    if tipo:
        parti.append(tipo)
    if filters.get("utente"):
        parti.append(f"utente «{filters['utente']}»")
    elif filters.get("user"):
        parti.append(f"utente contiene «{filters['user']}»")
    if filters.get("ip"):
        parti.append(f"IP inizia con «{filters['ip']}»")
    if filters.get("action") in (SecurityVpnAccess.ACTION_ALLOWED, SecurityVpnAccess.ACTION_DENIED):
        parti.append("solo consentiti" if filters["action"] == SecurityVpnAccess.ACTION_ALLOWED else "solo negati")
    return " · ".join(parti) or "Tutti gli accessi"


def dati_report(qs, filters: dict, day_from, day_to, ora=None, *, max_accessi: int = MAX_ACCESSI) -> dict:
    """Riepilogo, accessi per giorno, utenti, IP, segnali e l'elenco degli accessi (al massimo ``MAX_ACCESSI``)."""
    ora = ora or timezone.now()
    s = vpn_history_summary(qs)
    giorni = vpn_daily_series(qs, day_from, day_to, max_days=400)["days"] if day_from and day_to else []
    utenti = list(qs.exclude(username="").order_by().values("username")
                  .annotate(n=Count("id"), negati=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)),
                            ip=Count("source_ip", distinct=True), ultimo=Max("login_at")).order_by("-n", "username"))
    ips = list(qs.exclude(source_ip="").order_by().values("source_ip")
               .annotate(n=Count("id"), negati=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)),
                         utenti=Count("username", distinct=True), ultimo=Max("login_at")).order_by("-n", "source_ip"))
    ore = vpn_hour_profile(qs)
    totale = s["total"]
    accessi = list(qs.select_related("source").order_by("-login_at")[:max_accessi])
    filtro = descrivi_filtro(filters, day_from, day_to)
    r = {
        "pagina": "vpn", "prefisso_file": "accessi", "titolo": "SOC · Accessi VPN", "generato": ora, "filtro": filtro,
        "sottotitolo": f"dai report dei firewall WatchGuard · generato {_dt(ora)}",
        "copertura": {"mancanti": []}, "filtrato": True,
        "riepilogo": [("Accessi", totale), ("Consentiti", s["allowed"]), ("Negati", s["denied"]), ("% negati", s["denied_pct"]),
                      ("Utenti diversi", s["unique_users"]), ("Durata media (min)", round((s["avg"] or 0) / 60))],
        "grafici": {"barre": [
            {"titolo": "Esito degli accessi", "voci": [("Consentiti", s["allowed"], VERDE), ("Negati", s["denied"], ROSSO)]},
            {"titolo": "Utenti con più accessi", "voci": [(u["username"], u["n"], None) for u in utenti[:10]], "colonna": "Accessi"},
        ]},
        "sezioni": [
            {"titolo": "Accessi per giorno", "foglio": "Per giorno", "grafico": ("Accessi al giorno", 2, 3), "colori_grafico": (VERDE, ROSSO),
             "colonne": ["Giorno", "Consentiti", "Negati", "Utenti diversi"],
             "righe": [[f"{GIORNI_BREVI[g['date'].weekday()]} {g['date']:%d/%m/%Y}", g["allowed"], g["denied"], g["users"]] for g in giorni],
             "larghezze": [3, 2, 2, 2]},
            {"titolo": "Segnali da verificare", "foglio": "Segnali", "colonne": ["Gravità", "Segnale", "Perché"],
             "righe": [[LIVELLI.get(f["level"], f["level"]), f["title"], f["detail"]] for f in vpn_findings(qs)],
             "larghezze": [1.4, 4, 7]},
            {"titolo": "Utenti", "foglio": "Utenti", "colonne": ["Utente", "Accessi", "Negati", "IP diversi", "Ultimo accesso"],
             "righe": [[u["username"], u["n"], u["negati"], u["ip"], _dt(u["ultimo"])] for u in utenti], "larghezze": [4, 1.5, 1.5, 1.5, 2.5]},
            {"titolo": "IP di origine", "foglio": "IP di origine", "colonne": ["IP", "Accessi", "Negati", "Utenti diversi", "Ultimo accesso"],
             "righe": [[i["source_ip"], i["n"], i["negati"], i["utenti"], _dt(i["ultimo"])] for i in ips], "larghezze": [3, 1.5, 1.5, 1.5, 2.5]},
            {"titolo": "Accessi per ora del giorno", "foglio": "Per ora", "colonne": ["Ora", "Consentiti", "Di notte"],
             "righe": [[f"{h['hour']:02d}-{(h['hour'] + 1) % 24:02d}", h["n"], "sì" if h["night"] else ""] for h in ore],
             "larghezze": [2, 2, 2]},
            {"titolo": "Accessi", "foglio": "Accessi",
             "colonne": ["Esito", "Utente", "IP origine", "Accesso", "Uscita", "Durata", "Tipo", "Motivo", "Firewall"],
             "righe": [[a.get_action_display(), a.username, a.source_ip, _dt(a.login_at), _dt(a.logout_at), _durata(a.duration_seconds),
                        a.method or a.kind, a.reason, a.firebox_name or (a.source.name if a.source_id else "")] for a in accessi],
             "larghezze": [1.5, 2.6, 2, 2.2, 2.2, 1.5, 1.5, 3, 2]},
        ],
    }
    if totale > max_accessi:
        r["sezioni"][-1]["nota"] = f"I {max_accessi} più recenti su {totale}: per l'elenco completo usa CSV."
    return r
