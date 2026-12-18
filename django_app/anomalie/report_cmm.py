"""Lettura delle righe di un protocollo ZEISS (PiWeb / CALYPSO) da uno screenshot.

Il controllore cattura con lo strumento di cattura le righe del report che gli
interessano e le incolla nella scheda dell'anomalia: qui l'immagine passa da
Tesseract (OCR, nessun salvataggio) e ogni riga diventa una *proposta* di misura
(caratteristica, limiti, rilevato, dove) che il controllore conferma o scarta.

Riga tipica del protocollo::

    ■ 178,00   Length   4,0539   4,0000   0,1000   0,0000   0,0539   [eccedenza]
      nome     tipo     misurato nominale toll.+   toll.-   scostam.

Il nome della caratteristica puo' essere numerico («178,00», «180,00 - 148,00») o
con testo («163,01 Dia G»): per non confonderlo con i valori si cerca la sequenza di
cinque numeri in cui ``misurato - nominale = scostamento``; cio' che sta prima e' il
nome, cio' che segue (l'eccedenza sopra la barra) si ignora.
"""
from __future__ import annotations

import csv
import io
import math
import re
import subprocess
import tempfile
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_RIGHE = 60

# Tipo del protocollo (etichetta sopra il simbolo) -> caratteristica della scheda.
TIPI_ZEISS = {
    "length": "lunghezza", "distance": "quota", "width": "quota", "diameter": "diametro", "radius": "raggio",
    "angle": "angolo", "position": "posizione", "parallelism": "parallelismo", "perpendicularity": "perpendicolarita",
    "angularity": "perpendicolarita", "concentricity": "concentricita", "coaxiality": "concentricita",
    "symmetry": "simmetria", "flatness": "planarita", "straightness": "planarita", "roundness": "circolarita",
    "circularity": "circolarita", "cylindricity": "circolarita", "runout": "oscillazione",
    "totalrunout": "oscillazione", "profile": "profilo", "lineprofile": "profilo", "surfaceprofile": "profilo",
    "profileofasurface": "profilo", "profileofaline": "profilo", "circularrunout": "oscillazione",
}
# I valori del protocollo hanno sempre 4 decimali (4,0539 · 0,1000 · -0,0090): cosi' non si
# confondono con il nome della caratteristica (178,00). L'OCR a volte perde la virgola
# («01000», «12519842»): una cifra pura di almeno 4 caratteri vale /10000.
_VAL = re.compile(r"^[-−–]?\d+[.,]\d{3,4}$")  # 3 decimali: una cifra persa dall'OCR
_CIFRE = re.compile(r"^[-−–]?\d{4,9}$")
_NOME = re.compile(r"^\d{2,4}[A-Z]?[.,]\d{2}$|^\d{5,6}$")  # «175,03» o «17503» senza virgola
_PAROLA_NOME = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]*$|^[-–]$|^\d{2,4}[A-Z]?[.,]\d{2}$")


class ErroreReport(Exception):
    """Messaggio leggibile per il controllore."""


def _num(token: str) -> float:
    return float(token.replace("−", "-").replace("–", "-").replace(",", "."))


def _valore(token: str) -> float | None:
    """Valore a 4 decimali del protocollo, anche senza virgola; None se non lo e'."""
    t = token.replace("−", "-").replace("–", "-").replace(":", ",").strip(".;")
    if _VAL.match(t):
        return _num(t)
    if _CIFRE.match(t):
        segno = -1 if t.startswith("-") else 1
        return segno * int(t.lstrip("-")) / 10000
    return None


def _unisci_spezzati(token: list[str]) -> list[str]:
    """«4 0539» (virgola letta come spazio) -> «4,0539»."""
    out: list[str] = []
    for t in token:
        if out and re.fullmatch(r"\d{4}", t) and re.fullmatch(r"-?\d{1,4}", out[-1]):
            out[-1] = f"{out[-1]},{t}"
        else:
            out.append(t)
    return out


def _fmt(valore: float) -> str:
    testo = f"{valore:.4f}".rstrip("0").rstrip(".")
    return "0" if testo in ("-0", "") else testo


def _tipo(parola: str) -> str:
    """Etichetta del tipo anche se l'OCR la storpia («Lorgth» -> length, «Daymater» -> diameter)."""
    import difflib

    chiave = re.sub(r"[^a-z]", "", parola.lower())
    if len(chiave) < 4:
        return ""
    if chiave in TIPI_ZEISS:
        return chiave
    simili = difflib.get_close_matches(chiave, list(TIPI_ZEISS), n=1, cutoff=0.6)
    return simili[0] if simili else ""


def leggi_riga(testo: str) -> dict | None:
    """Una riga di testo del protocollo -> dati grezzi, None se non e' una riga di misura."""
    token = _unisci_spezzati([t.strip(";") for t in testo.replace("\t", " ").split() if t.strip(";")])
    numeri = [(i, v) for i, v in ((i, _valore(t)) for i, t in enumerate(token)) if v is not None]
    # Cinque valori consecutivi con misurato - nominale = scostamento.
    for k in range(len(numeri) - 4):
        (ia, a), (_in, n), (_ip, p), (_im, m), (_id, d) = numeri[k:k + 5]
        if abs((a - n) - d) <= max(0.0011, abs(d) * 0.002):
            return {"nome": _nome(token[:ia]), "tipo": _tipo_in_riga(token[:ia]), "simbolo": _simbolo_in_riga(token[:ia]),
                    "misurato": a, "nominale": n, "tol_sup": p, "tol_inf": m, "scostamento": d, "da_verificare": False}
    # Scostamento letto male: con il nome della caratteristica davanti si prendono i primi
    # quattro valori dopo il nome e lo scostamento si ricalcola (riga da controllare).
    inizio = next((i for i, t in enumerate(token) if _NOME.match(t)), None)
    if inizio is not None:
        dopo = [(i, v) for i, v in numeri if i > inizio]
        if len(dopo) >= 4:
            (ia, a), (_in, n), (_ip, p), (_im, m) = dopo[:4]
            return {"nome": _nome(token[:ia]), "tipo": _tipo_in_riga(token[:ia]), "simbolo": _simbolo_in_riga(token[:ia]),
                    "misurato": a, "nominale": n, "tol_sup": p, "tol_inf": m, "scostamento": round(a - n, 4),
                    "da_verificare": True}
    return None


def _tipo_in_riga(prima: list[str]) -> str:
    """Etichetta del tipo finita sulla riga dei valori (es. «Length» accanto al nome)."""
    for t in prima:
        if not _NOME.match(t) and len(t) >= 4 and _tipo(t):
            return _tipo(t)
    return ""


def _simbolo_in_riga(prima: list[str]) -> str:
    """Tipo dal simbolo letto come testo subito prima dei valori («Y» = ⊕ posizione…)."""
    return _tipo_da_simbolo(prima[-1]) if prima and not _NOME.match(prima[-1]) else ""


# Abbreviazioni nel nome della caratteristica («163,01 Dia G», «172,00 Pos C»).
_ABBREVIAZIONI = (("dia", "diameter"), ("pos", "position"), ("perp", "perpendicularity"), ("conc", "concentricity"),
                  ("dist", "distance"), ("par", "parallelism"), ("run", "runout"), ("flat", "flatness"),
                  ("rad", "radius"), ("ang", "angle"), ("sym", "symmetry"), ("round", "roundness"))


def _tipo_da_nome(nome: str) -> str:
    for parola in nome.split()[1:]:
        p = parola.lower()
        for abbr, tipo in _ABBREVIAZIONI:
            if p.startswith(abbr):
                return tipo
    return ""


# Nomi scritti dal programmatore CMM in italiano («Diametro_Cerchio2», «Pos D1-D2», «Rotondità1»):
# valgono solo se il report non ha l'etichetta del tipo. Prefissi in ordine, il primo vince.
_PAROLE_TIPO_IT = (
    ("diam", "diameter"), ("dia", "diameter"), ("ø", "diameter"), ("raggio", "radius"),
    ("localizz", "position"), ("posiz", "position"), ("pos", "position"), ("distanz", "distance"), ("dist", "distance"),
    ("quota", "distance"), ("valore", "distance"), ("val", "distance"), ("lungh", "length"),
    ("angol", "angle"), ("inclinaz", "angle"), ("planar", "flatness"), ("plan", "flatness"), ("parall", "parallelism"),
    ("perpend", "perpendicularity"), ("perp", "perpendicularity"), ("l-perp", "perpendicularity"),
    ("concentr", "concentricity"), ("conc", "concentricity"), ("coass", "coaxiality"),
    ("rotond", "roundness"), ("circolar", "roundness"), ("rot", "roundness"), ("cilindric", "cylindricity"),
    ("rettilin", "straightness"), ("profilo", "profile"), ("forma", "profile"), ("simmetr", "symmetry"),
    ("oscillaz", "runout"), ("runout", "runout"),
)


def _tipo_da_nome_it(nome: str) -> str:
    for parola in re.split(r"[\s_.]+", nome.lower()):
        if not parola or re.match(r"^\d", parola):
            continue
        for prefisso, tipo in _PAROLE_TIPO_IT:
            if parola.startswith(prefisso):
                return tipo
    return ""


# Simboli del protocollo letti dall'OCR come testo -> tipo (ultima risorsa, dopo etichetta e nome).
_SIMBOLI_TIPO = (
    # ricavate da letture vere di Tesseract sui protocolli (⊕ -> «Q», «Q}»; lunghezza -> «?», «L:%»…)
    (re.compile(r"^[QO][}\])]?[.,]?$|^(Y|\+|®|@|\$|&|©|⊕|\(\+\))$"), "position"),
    (re.compile(r"^\?$|^L[:;]|^9\?$|^(of|ol|o\]|q)$"), "length"),
    (re.compile(r"//|/'|^(J/|/l|ll|II|f/|1/)$"), "parallelism"),
    (re.compile(r"^(1|L|_L|⊥|J_|_l_)$"), "perpendicularity"),
    (re.compile(r"^(%\)|\(%\)\}?|\(%\)|%|Ø|ø|0\)|\(\)|\(o\))$"), "diameter"),
    (re.compile(r"^(/|7|f)$"), "runout"),
    (re.compile(r"^(\[|\(@\)|@\)|◎)$"), "concentricity"),
)


def _tipo_da_simbolo(token: str) -> str:
    for regex, tipo in _SIMBOLI_TIPO:
        if regex.match(token or ""):
            return tipo
    return ""


def _nome(prima: list[str]) -> str:
    """Nome della caratteristica dai token prima dei valori: dal primo «178,00» in poi,
    senza il pallino iniziale e senza il simbolo letto come testo subito prima dei valori."""
    inizio = next((i for i, t in enumerate(prima) if _NOME.match(t)), None)
    if inizio is None:
        return ""
    parti = prima[inizio:]
    if len(parti) > 1 and not _NOME.match(parti[-1]) and (len(parti[-1]) <= 2 or not _PAROLA_NOME.match(parti[-1])):
        parti = parti[:-1]  # simbolo del tipo (⊕ ∅ // …) letto come «Y», «of», «%)»
    parti = [t for t in parti if _PAROLA_NOME.match(t) or re.fullmatch(r"\d{5,6}", t)]
    if parti and re.fullmatch(r"\d{5,6}", parti[0]):
        parti[0] = f"{parti[0][:-2]},{parti[0][-2:]}"  # 17503 -> 175,03
    return " ".join(parti).strip(" -")


def righe_da_testo(linee: list[str]) -> list[dict]:
    """Righe del protocollo da righe di testo (OCR o testo incollato), con sezione e tipo.

    Il tipo («Length», «Position»…) nel protocollo e' scritto piccolo sopra il simbolo:
    l'OCR lo restituisce spesso su una riga a parte, che vale per la riga di misura dopo.
    """
    out: list[dict] = []
    sezione = ""
    tipo_sospeso = ""
    for linea in linee:
        testo = " ".join(str(linea or "").split())
        if not testo:
            continue
        riga = leggi_riga(testo)
        if riga is None and any(_NOME.match(t) for t in testo.split()[:3]):
            tipo_sospeso = ""  # riga di misura illeggibile: il tipo in sospeso era suo
            continue
        if riga is None:
            parole = testo.split()
            # etichetta del tipo, anche spezzata dall'OCR («T engh e» -> length)
            tipo = (_tipo(parole[0]) or _tipo("".join(parole))) if parole and len(parole) <= 4 else ""
            lettere = [c for c in testo if c.isalpha()]
            maiuscole = sum(1 for c in lettere if c.isupper())
            if tipo and len(parole) <= 4:
                tipo_sospeso = tipo
            elif (len(lettere) >= 5 and maiuscole / len(lettere) >= 0.85 and re.search(r"[A-Z]{3}", testo)
                  and not re.search(r"\b(NAME|ACTUAL|NOMINAL)\b", testo.upper())):
                sezione = testo.title()
            continue
        # Priorità: abbreviazione nel nome («Dia», «Pos»), etichetta sulla riga o sopra, simbolo letto come testo.
        riga["tipo"] = _tipo_da_nome(riga["nome"]) or riga.get("tipo") or tipo_sospeso or riga.get("simbolo") or ""
        tipo_sospeso = ""
        riga["sezione"] = sezione
        out.append(riga)
        if len(out) >= MAX_RIGHE:
            break
    return out


def proposta_misura(riga: dict) -> dict:
    """Riga del protocollo -> misura della scheda (stessi campi di dettaglio_controllo)."""
    car = TIPI_ZEISS.get(riga.get("tipo") or "", "altro")
    n, p, m, a = riga["nominale"], riga["tol_sup"], riga["tol_inf"], riga["misurato"]
    # Toll. negativa: nel PDF e' col segno e puo' essere positiva (Ø8 +0,034/+0,025: zona tutta sopra il
    # nominale); dall'OCR il meno si perde, quindi li' un valore positivo vale come negativo.
    inf = m if (m <= 0 or riga.get("tol_con_segno")) else -m
    if riga.get("senza_tolleranza"):
        misura = {"modo": "minmax", "nom": _fmt(n), "a": "", "b": ""}   # solo il nominale: nessun limite da giudicare
    elif n == 0 and inf == 0:
        misura = {"modo": "max", "nom": "", "a": _fmt(p), "b": ""}
    else:
        misura = {"modo": "minmax", "nom": _fmt(n), "a": _fmt(n + inf), "b": _fmt(n + p)}
    d = riga["scostamento"]
    senza = bool(riga.get("senza_tolleranza"))
    fuori = not senza and (d > p + 1e-9 or d < inf - 1e-9)
    fuori_di = round(d - p, 4) if fuori and d > p else round(d - inf, 4) if fuori else 0.0
    dove = " · ".join(x for x in (f"car. {riga['nome']}" if riga.get("nome") else "", riga.get("sezione") or "") if x)
    return {
        "car": car, "nome": "" if car != "altro" else (riga.get("tipo") or "Misura"),
        **misura, "ril": _fmt(a), "dove": dove[:120],
        "fuori": fuori, "fuori_di": fuori_di, "tol_inf_limite": inf, "scostamento": d, "tipo_zeiss": riga.get("tipo") or "",
        "da_verificare": bool(riga.get("da_verificare")), "caratteristica": riga.get("nome") or "",
        "senza_tolleranza": senza,
    }


def _ocr_linee(contenuto: bytes, timeout: int = 60, *, netto: bool = False) -> list[str]:
    """OCR dello screenshot: righe di testo ricostruite dalle posizioni delle parole.

    ``netto`` passa l'immagine a bianco/nero: aiuta sulle catture piu' grandi, peggiora
    su quelle piccole. ``leggi_screenshot`` le prova entrambe e tiene la riga coerente.
    """
    from PIL import Image

    from anagrafica.services.referti_ocr import _ambiente, percorso_tesseract

    exe = percorso_tesseract()
    if not exe:
        raise ErroreReport("Il riconoscimento del testo (Tesseract) non è installato su questo server.")
    try:
        img = Image.open(io.BytesIO(contenuto))
        img.load()
    except Exception as exc:
        raise ErroreReport("L'immagine incollata non si riesce ad aprire.") from exc
    larghezza, altezza = img.size
    # Le catture dello schermo hanno testo piccolo: si ingrandisce per Tesseract.
    # Un «1» sottile dopo la virgola sparisce a bassa risoluzione: ingrandire, rendere
    # nitido e passare a bianco/nero aiuta Tesseract sulle cifre.
    from PIL import ImageFilter, ImageOps

    lato = max(larghezza, altezza)
    fattore = 4 if lato < 1400 else 3 if lato < 2200 else 2 if lato < 3200 else 1
    lavoro = ImageOps.autocontrast(img.convert("L"))
    if fattore > 1:
        lavoro = lavoro.resize((larghezza * fattore, altezza * fattore), Image.LANCZOS)
    lavoro = lavoro.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=2))
    if netto:
        lavoro = lavoro.point(lambda v: 255 if v > 165 else 0)
    with tempfile.TemporaryDirectory(prefix="report-cmm-") as tmp:
        ingresso = Path(tmp) / "report.png"
        lavoro.save(ingresso)
        uscita = Path(tmp) / "testo"
        try:
            subprocess.run([exe, str(ingresso), str(uscita), "-l", "eng", "--psm", "6", "tsv"],
                           check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout, env=_ambiente())
        except subprocess.TimeoutExpired:
            raise ErroreReport("La lettura dell'immagine ha impiegato troppo ed è stata interrotta.") from None
        except subprocess.CalledProcessError:
            try:
                subprocess.run([exe, str(ingresso), str(uscita), "--psm", "6", "tsv"],
                               check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout, env=_ambiente())
            except Exception as exc:
                raise ErroreReport("Il riconoscimento del testo è fallito su questa immagine.") from exc
        tsv = uscita.with_suffix(".tsv").read_text(encoding="utf-8", errors="replace")
    parole = []
    for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        testo = (r.get("text") or "").strip()
        if not testo:
            continue
        try:
            sx, top, alt = int(r.get("left") or 0), int(r.get("top") or 0), int(r.get("height") or 0)
        except ValueError:
            continue
        parole.append((top + alt / 2, alt, sx, testo))
    return righe_da_parole(parole)


def righe_da_parole(parole: list[tuple[float, int, int, str]]) -> list[str]:
    """Righe di testo dalle parole ``(centro_y, altezza, x, testo)``.

    Non ci si fida delle righe di Tesseract: con righe del protocollo fitte ne unisce
    due in una (e si leggeva solo la prima). Le parole con il centro alla stessa
    altezza (entro mezza altezza tipica) formano una riga, ordinata da sinistra.
    """
    if not parole:
        return []
    altezze = sorted(a for _c, a, _x, _t in parole if a > 0)
    tipica = altezze[len(altezze) // 2] if altezze else 10
    soglia = max(3.0, tipica * 0.5)
    linee: list[list[tuple[float, int, int, str]]] = []
    for p in sorted(parole):
        if linee:
            centro = sum(q[0] for q in linee[-1]) / len(linee[-1])
            if abs(p[0] - centro) <= soglia:
                linee[-1].append(p)
                continue
        linee.append([p])
    return [" ".join(t for _c, _a, _x, t in sorted(linea, key=lambda q: q[2])) for linea in linee]


def leggi_screenshot(contenuto: bytes) -> dict:
    """Screenshot -> ``{"righe": [misure proposte], "testo": [righe OCR]}``."""
    if not contenuto:
        raise ErroreReport("Nessuna immagine ricevuta.")
    if len(contenuto) > MAX_BYTES:
        raise ErroreReport("L'immagine è troppo grande: cattura solo le righe che servono.")
    linee = _ocr_linee(contenuto)
    righe = unisci_letture(righe_da_testo(linee), righe_da_testo(_ocr_linee(contenuto, netto=True)))
    return {"righe": [proposta_misura(r) for r in righe], "testo": linee[:80]}


def _affidabilita(riga: dict) -> int:
    """Quanto e' credibile una riga letta: coerente con lo scostamento, banda di tolleranza non nulla, tipo noto."""
    punti = 0 if riga.get("da_verificare") else 4
    if not (riga["tol_sup"] == 0 and riga["tol_inf"] == 0):
        punti += 2
    if riga.get("tipo"):
        punti += 1
    return punti


def unisci_letture(*letture: list[dict]) -> list[dict]:
    """Piu' letture OCR della stessa immagine: per ogni caratteristica la riga piu' credibile,
    nell'ordine in cui compaiono; le righe senza nome restano dalla prima lettura."""
    scelte: dict[str, dict] = {}
    ordine: list[str] = []
    anonime: list[dict] = []
    for lettura in letture:
        for riga in lettura:
            chiave = (riga.get("nome") or "").split(" ")[0]
            # stessa riga letta con un nome diverso (178,00 / 176,00): stessi valori = stessa riga
            gemella = next((k for k, v in scelte.items() if k != chiave and v["misurato"] == riga["misurato"]
                            and v["nominale"] == riga["nominale"] and v["tol_sup"] == riga["tol_sup"]), None)
            if gemella:
                chiave = gemella
            if not chiave:
                if lettura is letture[0]:
                    anonime.append(riga)
                continue
            if chiave not in scelte:
                scelte[chiave] = riga
                ordine.append(chiave)
            elif not scelte[chiave].get("tipo") and riga.get("tipo") and _affidabilita(riga) >= _affidabilita(scelte[chiave]) - 1:
                scelte[chiave] = {**scelte[chiave], "tipo": riga["tipo"]}
            elif _affidabilita(riga) > _affidabilita(scelte[chiave]):
                if gemella:
                    riga = {**riga, "nome": scelte[chiave]["nome"]}
                if not riga.get("tipo") and scelte[chiave].get("tipo"):
                    riga = {**riga, "tipo": scelte[chiave]["tipo"]}
                if not riga.get("sezione"):
                    riga = {**riga, "sezione": scelte[chiave].get("sezione", "")}
                scelte[chiave] = riga
    return [scelte[k] for k in ordine] + anonime


# ── Report completo in PDF (CALYPSO «Mod. 009 - CMM») ─────────────────────────────────
#
# Il PDF esportato da CALYPSO e' testuale: le parole si leggono con la loro posizione
# esatta (PyMuPDF), senza OCR. Le colonne si ricavano dalla riga d'intestazione della
# tabella («Name  ID  Actual  Nominal  Pos Tol  Neg Tol  Diff  +/-»); ogni parola va
# nella colonna piu' vicina. Il tipo («Length», «Position»…) sta in colonna ID poco
# sopra la riga dei valori e l'eccedenza («+/-») poco sopra a destra: due righe a se',
# che valgono per la riga di misura successiva. Un PDF scansionato (senza testo) passa
# dall'OCR pagina per pagina.

MAX_PDF_BYTES = 25 * 1024 * 1024
MAX_PAGINE = 80
MAX_RIGHE_PDF = 5000     # i report di profili a punti superano le 2.000 righe
MAX_PAGINE_OCR = 10

_NUMERO = re.compile(r"^[-−–]?\d+(?:[.,]\d+)?$")
# Angolo scritto in gradi, primi e secondi («24° 57' 32"», «-0° 2' 28"»): stesso valore in gradi decimali.
_DMS = re.compile(r"""^([-−–]?)(\d+)°\s*(?:(\d+)['′]\s*)?(?:(\d+(?:[.,]\d+)?)["″])?$""")


def _valore_cella(testo: str) -> float | None:
    """Valore di una cella del report: numero oppure angolo in gradi/primi/secondi; None se non lo e'."""
    testo = testo.strip()
    if _NUMERO.match(testo):
        return _num(testo)
    m = _DMS.match(testo)
    if not m:
        return None
    gradi = int(m.group(2)) + int(m.group(3) or 0) / 60 + _num(m.group(4) or "0") / 3600
    return round(-gradi if m.group(1) else gradi, 4)
_COLONNE_VALORI = ("actual", "nominal", "pos", "neg", "diff", "ecc")
_SINONIMI_COLONNE = {"aktual": "actual"}
# Etichette dell'intestazione del report -> chiave restituita al browser.
_ETICHETTE_TESTATA = (
    ("Part Program Name", "programma"), ("Part Number", "part_number"), ("Working Sheet", "odl"),
    ("Serial Number", "seriale"), ("Description", "descrizione"), ("Inspector", "ispettore"),
    ("CMM Model", "cmm"), ("CMM S/N", "cmm_sn"), ("Criticality", "criticita"), ("Date", "data"),
    # testata in italiano dei report vecchi
    ("Nome piano", "programma"), ("No. di disegno", "part_number"), ("Ordine", "odl"),
    ("Numero pezzo incrementale", "seriale"), ("Commento:", "descrizione"), ("Firma:", "ispettore"),
    ("Data", "data"), ("CMM", "cmm"),
)


def _righe_pdf(parole: list[tuple]) -> list[list[tuple]]:
    """Parole ``(x0, y0, x1, y1, testo)`` -> righe (stesso centro verticale entro 3 pt), da sinistra."""
    ordinate = sorted(parole, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    righe: list[list[tuple]] = []
    for w in ordinate:
        centro = (w[1] + w[3]) / 2
        if righe:
            ultima = righe[-1]
            c = sum((q[1] + q[3]) / 2 for q in ultima) / len(ultima)
            if abs(centro - c) <= 3.0:
                ultima.append(w)
                continue
        righe.append([w])
    return [sorted(r, key=lambda w: w[0]) for r in righe]


def _colonne_da_intestazione(riga: list[tuple]) -> dict | None:
    """Riga «Name ID Actual Nominal Pos Tol Neg Tol Diff +/-» -> centro x di ogni colonna.

    Formato vecchio (CALYPSO stampato con novaPDF, fino al 2024): «Name ID Aktual Nominal pos Tol neg Tol
    Diff <--|-->»; nella colonna «<--|-->» c'e' la barretta grafica oppure, fuori tolleranza, l'eccedenza."""
    testi = [_SINONIMI_COLONNE.get(w[4].lower(), w[4].lower()) for w in riga]
    if not {"actual", "nominal", "diff"} <= set(testi):
        return None

    def centro(*ws):
        return (min(w[0] for w in ws) + max(w[2] for w in ws)) / 2

    col: dict[str, float] = {}
    for i, t in enumerate(testi):
        w = riga[i]
        chiave = {"name": "name", "id": "id", "actual": "actual", "nominal": "nominal", "diff": "diff",
                  "+/-": "ecc", "±": "ecc", "<--|-->": "ecc", "pos": "pos", "neg": "neg"}.get(t)
        if not chiave or chiave in col:
            continue  # pagina con intestazione doppia: parole ripetute
        if chiave == "name":
            col["name"] = w[0]
        elif chiave in ("pos", "neg"):
            succ = riga[i + 1] if i + 1 < len(riga) and testi[i + 1] == "tol" else w
            col[chiave] = centro(w, succ)
        else:
            col[chiave] = centro(w)
    if not {"actual", "nominal", "pos", "neg", "diff"} <= set(col):
        return None
    col.setdefault("name", 30.0)
    col.setdefault("id", col["actual"] - 55)
    col.setdefault("ecc", col["diff"] + 50)
    col["vecchio"] = any(w[4].lower() in ("aktual", "<--|-->") for w in riga)
    return col


def _colonna(w: tuple, col: dict) -> str:
    """Colonna di una parola: nome a sinistra, tipo in colonna ID, valori per vicinanza."""
    cx = (w[0] + w[2]) / 2
    if w[2] < col["id"] - 18:
        return "name"
    if cx < (col["id"] + col["actual"]) / 2:
        return "id"
    return min(_COLONNE_VALORI, key=lambda k: abs(col[k] - cx))


def _testata_pdf(righe: list[list[tuple]]) -> dict:
    """Coppie etichetta/valore sopra la tabella (il valore sta sotto l'etichetta, stessa x)."""
    out: dict[str, str] = {}
    for i, riga in enumerate(righe[:-1]):
        testo = [w[4] for w in riga]
        inizi: list[tuple[float, str]] = []
        j = 0
        while j < len(testo):
            for etichetta, chiave in _ETICHETTE_TESTATA:
                parti = etichetta.split()
                if testo[j:j + len(parti)] == parti:
                    inizi.append((riga[j][0], chiave))
                    j += len(parti)
                    break
            else:
                j += 1
        if not inizi:
            continue
        valori = righe[i + 1]
        for k, (x0, chiave) in enumerate(inizi):
            fine = inizi[k + 1][0] - 4 if k + 1 < len(inizi) else 10_000
            parole = [w[4] for w in valori if x0 - 4 <= w[0] < fine]
            if parole and chiave not in out:
                out[chiave] = " ".join(parole)[:120]
    return out


MAX_SEZIONE = 200
_DECIMALE = re.compile(r"^[-−–]?\d+[.,]\d{3,}$")


def _unisci_titoli(titoli: list[str]) -> str:
    """Titoli scritti uno sotto l'altro -> uno solo («FORI PIANO E › 8 SPINE»). Se uno ripete l'altro
    («PIANO -E- FG.OP.2» sopra «PIANO -E-») resta il più completo."""
    out: list[str] = []
    for t in titoli:
        if any(t == x or x.startswith(f"{t} ") for x in out):
            continue
        out = [x for x in out if not t.startswith(f"{x} ")] + [t]
    return " › ".join(out)[:MAX_SEZIONE]


def _numeri_riga(celle: dict[str, list[str]]) -> dict[str, float]:
    """Valori di una riga, colonna per colonna. Una parola davanti al numero è la coda del tipo finita sotto «Actual»
    («Lunghezza Asse 47,0187»)."""
    out = {}
    for k in _COLONNE_VALORI:
        parole = list(celle.get(k, []))
        while len(parole) > 1 and parole[0].isalpha():
            parole.pop(0)
        v = _valore_cella(" ".join(parole)) if parole else None
        if v is not None:
            out[k] = v
    return out


def _rilevato_coerente(numeri: dict[str, float]) -> float | None:
    """Il rilevato, se rilevato − nominale = Diff (anche con l'angolo rilevato stampato in radianti); ``None`` se non torna."""
    a, n, d = (numeri.get(k) for k in ("actual", "nominal", "diff"))
    if a is None or n is None or d is None:
        return None
    if abs((a - n) - d) <= max(0.0011, abs(d) * 0.002):
        return a
    return round(math.degrees(a), 4) if n and abs((math.degrees(a) - n) - d) <= 0.006 else None


def _bordo_nomi(righe: list[list[tuple]], col: dict) -> float | None:
    """Dove cominciano davvero i nomi delle quote nella pagina (l'intestazione «Name» può stare più a sinistra)."""
    inizi = [r[0][0] for r in righe if _colonna(r[0], col) == "name"
             and sum(1 for w in r if _colonna(w, col) in _COLONNE_VALORI and _DECIMALE.match(w[4])) >= 3]
    return min(inizi) if inizi else None


def righe_da_pagina_pdf(parole: list[tuple], pagina: int = 1, sezione: str = "",
                        stato: dict | None = None) -> tuple[list[dict], str, dict]:
    """Parole di una pagina -> (righe di misura, ultima sezione, testata). La sezione prosegue fra le pagine;
    ``stato`` (lo stesso dizionario per tutte le pagine) porta anche i titoli rimasti in fondo alla pagina prima."""
    stato = {} if stato is None else stato
    righe = _righe_pdf([(w[0], w[1], w[2], w[3], str(w[4])) for w in parole if str(w[4]).strip()])
    idx = next((i for i, r in enumerate(righe) if _colonne_da_intestazione(r)), None)
    if idx is None:
        return [], sezione, {}
    col = _colonne_da_intestazione(righe[idx])
    testata = _testata_pdf(righe[:idx])
    out: list[dict] = []
    tipo_sospeso = ""
    sospesi: list[str] = []   # sottotitoli, o nome andato a capo, in attesa della misura
    ultimo_nome = stato.get("ultimo_nome", "")     # l'ultima quota con tolleranze: dà il nome alle sue coordinate senza nome
    ecc_sospesa = None
    # Titolo principale (parte a sinistra dei nomi) e sottotitolo (riga di solo testo allineata ai nomi,
    # es. «PIANO -J- E DIAM -F- Ø46.982÷46.995»): se la misura dopo ha un nome suo, il testo era un
    # sottotitolo; se non ce l'ha, era il suo nome andato a capo.
    principale = stato.get("principale") or (sezione.split(" › ")[0] if sezione else "")
    # Un titolo sta a sinistra dei nomi veri, non dell'intestazione: in certi report «Nome» è allineato ai titoli e un
    # titolo lungo, finendo sotto i valori, si perdeva. Il più a sinistra è il principale, uno più rientrato il sottotitolo.
    corpo = righe[idx + 1:]
    bordo = _bordo_nomi(corpo, col)

    def titolo(riga: list[tuple]) -> bool:
        x = riga[0][0]
        if _NOME.match(riga[0][4]) or _colonna(riga[0], col) != "name":
            return False
        # Nel formato vecchio anche i nomi stanno a sinistra dell'intestazione: se i conti tornano è una misura (angoli
        # in gradi, valori senza tolleranza), non un titolo.
        celle: dict[str, list[str]] = {}
        for w in riga:
            celle.setdefault(_colonna(w, col), []).append(w[4])
        if _rilevato_coerente(_numeri_riga(celle)) is not None:
            return False
        if x < col["name"] - 2:
            return sum(1 for w in riga if _colonna(w, col) in _COLONNE_VALORI and _NUMERO.match(w[4])) < 4
        return bordo is not None and x < bordo - 8 and not any(_colonna(w, col) in _COLONNE_VALORI and _DECIMALE.match(w[4])
                                                        for w in riga)

    def da_saltare(riga: list[tuple]) -> bool:
        unito = " ".join(w[4] for w in riga)
        return bool(_colonne_da_intestazione(riga) or re.match(r"^Mod\.\s", unito)
                    or "novapdf.com" in unito.lower() or re.search(r"\b(?:Page \d+ of|Pagina \d+ di) \d+\b", unito))

    margini = [r[0][0] for r in corpo if not da_saltare(r) and titolo(r)
               and not any(_DECIMALE.match(w[4]) for w in r)]
    margine = min([*margini, *([stato["margine"]] if "margine" in stato else [])], default=None)
    if margine is not None:
        stato["margine"] = margine
    titoli: list[str] = stato.get("titoli") or []     # titoli principali di fila, finché non arriva una misura
    for riga in corpo:
        if da_saltare(riga):
            continue  # intestazione ripetuta, piè di pagina
        unito = " ".join(w[4] for w in riga)
        celle: dict[str, list[str]] = {}
        for w in riga:
            celle.setdefault(_colonna(w, col), []).append(w[4])
        valori = {k: " ".join(v) for k, v in celle.items() if k in _COLONNE_VALORI}
        nome = " ".join(celle.get("name", []))
        # Titolo di sezione: parte piu' a sinistra dei nomi delle caratteristiche e non porta i
        # valori di una misura. Un titolo lungo («ALETTE QUOTA INTERNA 184.291÷184.342») sconfina
        # nelle colonne ID/valori: non conta dove finisce, conta che non ci siano i numeri di una riga.
        if titolo(riga):
            if sum(1 for w in riga if _DECIMALE.match(w[4]) or re.match(r"^[-−–]?\d+°", w[4])) >= 2:
                continue  # riga di valori scritta a sinistra dei nomi: né misura né descrizione
            if riga[0][0] < col["name"] - 2 or riga[0][0] <= margine + 3:
                titoli = [*titoli, unito]
                sezione = principale = _unisci_titoli(titoli)
                sospesi = []
            else:
                sospesi.append(unito)
            tipo_sospeso = ultimo_nome = ""
            ecc_sospesa = None
            continue
        if not valori:
            etichetta = " ".join(celle.get("id", []))
            tipo_id = (_tipo(etichetta) or _tipo(etichetta.replace(" ", ""))) if etichetta else ""
            if etichetta and not nome:
                tipo_sospeso = tipo_id
            elif nome:
                # nome andato a capo o sottotitolo; un sottotitolo lungo sconfina anche in colonna ID
                sospesi.append(nome if (tipo_id or not etichetta) else unito)
                if tipo_id:
                    tipo_sospeso = tipo_id
            continue
        if set(valori) == {"ecc"}:
            # Eccedenza sopra la riga (a volte alla stessa altezza del tipo): vale per la riga dopo.
            if "id" in celle:
                tipo_sospeso = _tipo(" ".join(celle["id"])) or tipo_sospeso
            ecc_sospesa = _valore_cella(valori["ecc"])  # anche in gradi/primi/secondi
            continue
        numeri = _numeri_riga(celle)
        if col["vecchio"] and "pos" in numeri and "neg" not in numeri:
            numeri["neg"] = 0.0  # formato vecchio: tolleranza di forma o posizione, «neg Tol» vuota
        # Valore senza tolleranze (coordinate di una posizione «… Pos P5.Y», «Valore X_…»): si registra per seguirne
        # l'andamento, con tolleranze a zero e ``senza_tolleranza``; non si giudica mai fuori.
        senza_tolleranza = not ({"pos", "neg"} & set(numeri))
        if not {"actual", "nominal"} <= set(numeri) or (not senza_tolleranza and not {"pos", "neg"} <= set(numeri)):
            continue
        if senza_tolleranza:
            numeri["pos"] = numeri["neg"] = 0.0
        a, n, p, m = numeri["actual"], numeri["nominal"], numeri["pos"], numeri["neg"]
        if col["vecchio"] and n == 0 and m > 0:
            # Posizione nel formato vecchio: in «neg Tol» c'e' la tolleranza effettiva (con il bonus di
            # massimo materiale, mai sotto quella a disegno); l'eccedenza stampata si calcola su questa.
            p, m = max(p, m), 0.0
        d = numeri.get("diff")
        esatto = _rilevato_coerente(numeri)
        coerente = esatto is not None
        a = esatto if coerente else a
        if senza_tolleranza and not coerente:
            continue  # senza tolleranze vale solo una riga certa (rilevato − nominale = Diff): niente titoli o note
        tipo = (_tipo(" ".join(celle["id"])) if "id" in celle else "") or tipo_sospeso
        if nome and sospesi:
            sezione = _unisci_titoli([principale, *sospesi] if principale else sospesi)
            sospesi = []
        nome = (nome or (sospesi[-1] if sospesi else "")).strip(" -")
        if senza_tolleranza and not nome:
            # coordinata senza nome sotto la sua quota (formato vecchio: «X» in colonna ID sotto «064,00 Pos2D»)
            etichetta = " ".join(celle.get("id", [])).strip()
            if not (ultimo_nome and etichetta):
                continue
            nome = f"{ultimo_nome} {etichetta}"
        elif not senza_tolleranza:
            ultimo_nome = nome
        out.append({
            "nome": nome[:80], "tipo": _tipo_da_nome(nome) or tipo or _tipo_da_nome_it(nome), "misurato": a,
            "nominale": n, "tol_sup": p, "tol_inf": m, "tol_con_segno": True,
            "scostamento": d if coerente else round(a - n, 4),
            "da_verificare": not coerente, "sezione": sezione, "pagina": pagina,
            "eccedenza": None if senza_tolleranza else numeri.get("ecc", ecc_sospesa),
            "senza_tolleranza": senza_tolleranza,
        })
        tipo_sospeso = ""
        sospesi = []
        titoli = []
        ecc_sospesa = None
    stato.update(titoli=titoli, principale=principale, ultimo_nome=ultimo_nome)
    return out, sezione, testata


def _pdf_ocr(doc) -> list[dict]:
    """PDF scansionato: ogni pagina diventa un'immagine e passa dal lettore degli screenshot."""
    righe: list[dict] = []
    for i, pagina in enumerate(doc):
        if i >= MAX_PAGINE_OCR:
            break
        png = pagina.get_pixmap(dpi=220).tobytes("png")
        linee = _ocr_linee(png)
        for r in unisci_letture(righe_da_testo(linee), righe_da_testo(_ocr_linee(png, netto=True))):
            righe.append({**r, "pagina": i + 1, "da_verificare": True})
    return righe


def _si_toccano(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.3 and min(a[3], b[3]) - max(a[1], b[1]) > 3


def _parole_stampate(pagina) -> list[tuple]:
    """Parole della pagina fatte solo di caratteri stampati: dopo un ricalcolo il programma della CMM lascia il valore di
    prima, trasparente, sotto quello nuovo, e degli angoli ristampa solo le cifre cambiate (le due scritte si mescolano).
    Una pagina quasi tutta trasparente (testo di un OCR sopra la scansione) resta com'è."""
    import fitz

    parole = pagina.get_text("words")
    blocchi = pagina.get_text("dict", flags=fitz.TEXTFLAGS_WORDS)["blocks"]
    tratti = [t for b in blocchi for ln in b.get("lines", []) for t in ln["spans"] if t["text"].strip()]
    nascosti = [t for t in tratti if t.get("alpha", 255) == 0]
    if not nascosti or len(nascosti) * 2 > len(tratti):
        return parole
    # via le parole toccate da un tratto trasparente (e quelle sovrapposte a loro), poi si rifanno con i soli caratteri stampati
    zone, resto, toccate = [t["bbox"] for t in nascosti], parole, []
    while zone:
        nuove = [w for w in resto if any(_si_toccano(w, z) for z in zone)]
        resto = [w for w in resto if w not in nuove]
        toccate += nuove
        zone = nuove
    caratteri = [
        c["bbox"] + (c["c"],)
        for b in pagina.get_text("rawdict", flags=fitz.TEXTFLAGS_WORDS)["blocks"] for ln in b.get("lines", [])
        for t in ln["spans"] if t.get("alpha", 255) != 0 for c in t["chars"]
        if c["c"].strip() and any(_si_toccano(c["bbox"], w) for w in toccate)
    ]
    rifatte: list[list] = []
    for x0, y0, x1, y1, c in sorted(caratteri, key=lambda c: (round(c[1]), c[0])):
        u = rifatte[-1] if rifatte else None
        if u and abs(u[1] - y0) < 1.5 and -2 < x0 - u[2] < 1.5:
            u[2], u[4] = max(u[2], x1), u[4] + c
        else:
            rifatte.append([x0, y0, x1, y1, c])
    return resto + [tuple(u) for u in rifatte]


def leggi_pdf(contenuto: bytes, ocr: bool = True) -> dict:
    """PDF del report CMM -> ``{"intestazione", "righe": [misure proposte], "pagine", "metodo"}``.

    Fra le righe anche i valori senza tolleranze (``senza_tolleranza``): solo nominale e rilevato, mai fuori."""
    if not contenuto:
        raise ErroreReport("Nessun file ricevuto.")
    if len(contenuto) > MAX_PDF_BYTES:
        raise ErroreReport("Il PDF è troppo grande (massimo 25 MB).")
    if not contenuto.lstrip()[:5].startswith(b"%PDF"):
        raise ErroreReport("Il file non è un PDF.")
    import fitz

    try:
        doc = fitz.open(stream=contenuto, filetype="pdf")
    except Exception as exc:
        raise ErroreReport("Il PDF non si riesce ad aprire.") from exc
    try:
        if doc.needs_pass:
            raise ErroreReport("Il PDF è protetto da password.")
        if doc.page_count > MAX_PAGINE:
            raise ErroreReport(f"Il PDF ha {doc.page_count} pagine: il massimo è {MAX_PAGINE}.")
        intestazione: dict[str, str] = {}
        righe: list[dict] = []
        sezione = ""
        stato: dict = {}
        con_testo = 0
        for i, pagina in enumerate(doc):
            parole = _parole_stampate(pagina)
            if parole:
                con_testo += 1
            trovate, sezione, testata = righe_da_pagina_pdf(parole, i + 1, sezione, stato)
            for k, v in testata.items():
                intestazione.setdefault(k, v)
            righe.extend(trovate)
            if len(righe) >= MAX_RIGHE_PDF:
                righe = righe[:MAX_RIGHE_PDF]
                break
        metodo = "testo"
        if not righe and not con_testo and ocr:
            righe = _pdf_ocr(doc)
            metodo = "ocr"
        pagine = doc.page_count
    finally:
        doc.close()
    proposte = []
    for n, r in enumerate(righe):
        p = proposta_misura(r)
        p.update({"pagina": r.get("pagina"), "sezione": r.get("sezione") or "", "indice": n,
                  "misurato": r["misurato"], "nominale": r["nominale"], "tol_sup": r["tol_sup"], "tol_inf": r["tol_inf"],
                  "eccedenza": r.get("eccedenza")})
        # Il report segna l'eccedenza («+/-») solo fuori tolleranza: se non torna col calcolo, da controllare.
        if bool(p["eccedenza"]) != p["fuori"]:
            p["da_verificare"] = True
        if p["eccedenza"]:
            p["fuori_di"] = p["eccedenza"]
        proposte.append(p)
    return {"intestazione": intestazione, "righe": proposte, "pagine": pagine, "metodo": metodo}
