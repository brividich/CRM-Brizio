"""Info grafiche delle pagine SOC › Rete e VPN (vista «Tabelle»): composizione per tipo, andamento delle letture.

Funzioni pure sui dati di ``rete_presenze``: niente query. I colori sono per *tipo* di dispositivo e restano
gli stessi in tutte le pagine (classe ``g-s1`` … ``g-s7``); i tipi rari finiscono in «Altro», i dispositivi
da riconoscere hanno il colore di stato (``g-ignoto``). Palette e ordine verificati per daltonismo
(stesso ordine dei colori = segmenti vicini sempre distinguibili).
"""
from __future__ import annotations

from collections import Counter

# Ordine fisso dei colori: il tipo tiene il suo colore anche quando un filtro ne toglie altri.
SLOT_TIPO = {"pc": 1, "macchina": 2, "telecamera": 3, "stampante": 4, "misura": 5, "telefono_ip": 6, "server": 7}
ETICHETTA_ALTRO = "Altro"
PAUSA_SECONDI = 3600  # oltre un'ora senza letture il grafico si interrompe


def classe_tipo(tipo: str) -> str:
    if tipo == "sconosciuto":
        return "g-ignoto"
    slot = SLOT_TIPO.get(tipo)
    return f"g-s{slot}" if slot else "g-altro"


def composizione(dispositivi, *, totale: int | None = None) -> list[dict]:
    """Segmenti di una barra per tipo, in ordine di colore; «Altro» e «Da riconoscere» in fondo.

    ``totale`` (es. porte dello switch) fa sì che la barra lasci vuoto lo spazio libero.
    """
    from .rete_presenze import TIPI

    conta = Counter(d["tipo"] for d in dispositivi)
    base = totale or sum(conta.values()) or 1
    segmenti, altro = [], 0
    for tipo, slot in sorted(SLOT_TIPO.items(), key=lambda kv: kv[1]):
        if conta.get(tipo):
            segmenti.append({"chiave": tipo, "etichetta": TIPI[tipo][0], "n": conta[tipo], "classe": classe_tipo(tipo)})
    for tipo, n in conta.items():
        if tipo not in SLOT_TIPO and tipo != "sconosciuto":
            altro += n
    if altro:
        segmenti.append({"chiave": "altro", "etichetta": ETICHETTA_ALTRO, "n": altro, "classe": "g-altro"})
    if conta.get("sconosciuto"):
        segmenti.append({"chiave": "sconosciuto", "etichetta": TIPI["sconosciuto"][0], "n": conta["sconosciuto"],
                         "classe": "g-ignoto"})
    for s in segmenti:
        s["perc"] = round(s["n"] * 100 / base, 2)
    return segmenti


def grafico_linea(serie: list[dict], *, larghezza: int = 640, altezza: int = 120) -> dict | None:
    """Andamento dei collegati (``serie_letture``): area + linea in coordinate SVG, punti per il passaggio del mouse.

    L'asse x è il tempo vero (letture mancanti = linea dritta, non barre fitte), l'asse y parte da zero.
    """
    if len(serie) < 2:
        return None
    t0, t1 = serie[0]["quando"], serie[-1]["quando"]
    durata = (t1 - t0).total_seconds() or 1
    massimo = max(r["collegati"] for r in serie) or 1
    alto = altezza - 6  # margine per la linea spessa in cima

    def xy(r):
        x = round((r["quando"] - t0).total_seconds() / durata * larghezza, 1)
        y = round(altezza - r["collegati"] / massimo * alto, 1)
        return x, y

    punti = []
    for r in serie:
        x, y = xy(r)
        punti.append({"x": x, "y": y, "n": r["collegati"], "sc": r["sconosciuti"], "quando": r["quando"]})
    # Dove mancano letture per più di un'ora (notte, domenica, switch spenti) la linea si interrompe:
    # niente valori inventati fra due letture lontane, la pausa si vede come fascia grigia.
    tratti, pause = [[punti[0]]], []
    for prima, dopo, r0, r1 in zip(punti, punti[1:], serie, serie[1:]):
        if (r1["quando"] - r0["quando"]).total_seconds() > PAUSA_SECONDI:
            pause.append({"x": prima["x"], "w": round(dopo["x"] - prima["x"], 1)})
            tratti.append([])
        tratti[-1].append(dopo)
    linea = " ".join("M" + " L".join(f"{p['x']},{p['y']}" for p in t) for t in tratti)
    area = " ".join(f"M{t[0]['x']},{altezza} L" + " L".join(f"{p['x']},{p['y']}" for p in t) + f" L{t[-1]['x']},{altezza} Z"
                    for t in tratti)
    # Tacche ogni 3 ore piene (ora locale), al massimo 9.
    from datetime import timedelta

    from django.utils import timezone

    tacche = []
    t = timezone.localtime(t0).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    while t <= t1 and len(tacche) < 9:
        if t.hour % 3 == 0:
            tacche.append({"x": round((t - t0).total_seconds() / durata * larghezza, 1), "testo": t.strftime("%H")})
        t += timedelta(hours=1)
    ultimo = punti[-1]
    return {"larghezza": larghezza, "altezza": altezza, "linea": linea, "area": area, "punti": punti, "pause": pause,
            "massimo": massimo, "minimo": min(p["n"] for p in punti), "tacche": tacche, "ultimo": ultimo,
            "con_sconosciuti": sum(1 for p in punti if p["sc"])}
