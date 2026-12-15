# Ballonatura automatica di un disegno PDF (prova di fattibilità).
# 1. legge le parole con la posizione: testo vero del PDF, oppure OCR Tesseract se il PDF è un'immagine
# 2. scarta cartiglio, lettere/numeri delle zone, riferimenti (A, D), quote fra parentesi
# 3. riconosce quote (Ø, R, angoli, ±, +a/-b, accoppiamenti ISO) e riquadri di tolleranza geometrica
# 4. calcola nominale e limiti (anche da tolleranze generali ISO 2768 e accoppiamenti ISO 286)
# 5. numera i ballon per zona, li posiziona senza sovrapporli, li abbina alle quote CMM del portale
# Uscite: <out>.json (per la schermata di conferma), <out>_ballonato.pdf (disegno + elenco ballon)
import sys, re, json, os, subprocess, tempfile, math
import fitz

PDF, OUT = sys.argv[1], sys.argv[2]
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

GDT = {"⌖": ("position", "Posizione"), "⌭": ("cylindricity", "Cilindricità"), "⏥": ("flatness", "Planarità"),
       "⊥": ("perpendicularity", "Perpendicolarità"), "⌓": ("profileofasurface", "Profilo di superficie"),
       "⌒": ("profileofaline", "Profilo di linea"), "∥": ("parallelism", "Parallelismo"),
       "◎": ("concentricity", "Concentricità"), "○": ("roundness", "Circolarità"), "↗": ("runout", "Oscillazione")}
# ISO 286: gradi IT in µm per campo di dimensione (fino a 120 mm, quanto serve alla prova)
CAMPI = [3, 6, 10, 18, 30, 50, 80, 120]
IT = {6: [6, 8, 9, 11, 13, 16, 19, 22], 7: [10, 12, 15, 18, 21, 25, 30, 35], 8: [14, 18, 22, 27, 33, 39, 46, 54]}
# ISO 2768 classe m (lineari) e angoli
GEN_M = [(0.5, 3, 0.1), (3, 6, 0.1), (6, 30, 0.2), (30, 120, 0.3), (120, 400, 0.5), (400, 1000, 0.8)]

def num(s): return float(s.replace(",", ".").replace("−", "-"))

# --- quote CMM del portale per lo stesso P/N (qui: le quote sintetiche del seed demo) ---
QUOTE_CMM = [
    ("074,00 Ø_Sede cuscinetto A", "diameter", 62.000, 0.019, 0.0), ("081,00 Cilindricità sede A", "cylindricity", 0, 0.010, 0),
    ("092,00 Val. Z_Spallamento", "distance", 18.5, 0.05, -0.05), ("118,00 Pos_Foro B rif A|D", "position", 0, 0.1, 0),
    ("119,00 Ø_Foro B", "diameter", 8.0, 0.022, 0.0), ("124,00 Pos_Foro C rif A|D", "position", 0, 0.1, 0),
    ("131,00 Dist-Y_Fori B-C", "distance", 96.0, 0.03, -0.03), ("210,00 Prof_Superficie C", "profileofasurface", 0, 0.2, 0),
    ("214,00 Prof_Superficie D", "profileofasurface", 0, 0.15, 0), ("220,00 Planarità piano A", "flatness", 0, 0.03, 0),
    ("231,00 Perp_Piano E rif A", "perpendicularity", 0, 0.05, 0), ("305,00 Val. X_Battuta", "length", 142.0, 0.1, -0.1),
    ("312,00 Raggio raccordo", "radius", 3.0, 0.2, -0.2), ("318,00 Angolo smusso", "angle", 45.0, 0.5, -0.5)]

doc = fitz.open(PDF); pg = doc[0]; W, H = pg.rect.width, pg.rect.height

# ---------- 1. parole con posizione ----------
parole = [(w[0], w[1], w[2], w[3], w[4]) for w in pg.get_text("words")]
fonte = "testo del PDF"
if len(parole) < 30:
    fonte = "OCR"
    dpi = 300
    with tempfile.TemporaryDirectory() as tmp:
        img = os.path.join(tmp, "p.png"); pg.get_pixmap(dpi=dpi).save(img)
        tsv = subprocess.run([TESS, img, "stdout", "--psm", "11", "-l", "eng", "tsv"], capture_output=True,
                             text=True, encoding="utf-8", errors="ignore", stdin=subprocess.DEVNULL).stdout
    k = 72 / dpi; parole = []
    for r in tsv.splitlines()[1:]:
        c = r.split("\t")
        if len(c) >= 12 and c[11].strip() and float(c[10] or -1) > 30:
            x, y, w, h = (int(v) * k for v in c[6:10]); parole.append((x, y, x + w, y + h, c[11].strip()))

# ---------- 2. zone da scartare ----------
cornice = fitz.Rect(34, 34, W - 34, H - 34)       # cornice interna (dai rettangoli del disegno, se c'è)
cartiglio = None
for d in pg.get_drawings():
    r = d["rect"]
    if r.width > W * 0.9 and r.height > H * 0.9 and r.x0 > 25: cornice = r
for w in parole:
    if w[4].upper() in ("SCALA", "FOGLIO", "MATERIALE"):
        for d in pg.get_drawings():
            r = d["rect"]
            if r.contains(fitz.Rect(w[:4])) and r.width < W * 0.6 and (cartiglio is None or r.get_area() < cartiglio.get_area()):
                if r.height > 40: cartiglio = r
if cartiglio is None:   # OCR: niente vettori, si prende l'angolo in basso a destra
    cartiglio = fitz.Rect(W * 0.64, H * 0.8, W, H)
scartate = []
def fuori_cornice(r): return r.y1 < cornice.y0 + 2 or r.y0 > cornice.y1 - 2 or r.x1 < cornice.x0 + 2 or r.x0 > cornice.x1 - 2

# ---------- 3. righe: parole vicine sulla stessa linea ----------
parole.sort(key=lambda w: (round((w[1] + w[3]) / 2 / 3), w[0]))
righe = []
for w in parole:
    r = fitz.Rect(w[:4]); cy = (r.y0 + r.y1) / 2
    for g in righe:
        if abs(g["cy"] - cy) < 4 and 0 <= r.x0 - g["r"].x1 < 14:
            g["r"] |= r; g["t"] += " " + w[4]; break
    else:
        righe.append({"r": r, "t": w[4], "cy": cy})

RE_Q = re.compile(r"^(?:(\d+)\s*[xX]\s*)?(Ø|⌀|R|M)?\s?(\d{1,4}(?:[.,]\d{1,3})?)(°)?\s*"
                  r"(?:(±)\s?(\d*[.,]?\d+)°?|([+\-]\d*[.,]?\d+)\s*/\s*([+\-−]?\d*[.,]?\d+)|([A-Za-z]{1,2})(\d{1,2}))?$")
nota_tg = None; cand = []
def correggi_ocr(t):                                  # errori tipici dell'OCR sui disegni
    t = re.sub(r"^[@©®]", "Ø", t)                          # Ø letto come @
    if "/" not in t: t = re.sub(r"^([ØR]?\d+(?:,\d+)?°?)\s\+(\d)", r"\1 ±\2", t)   # ± letto come +
    return t
for g in righe:
    t = g["t"].strip(); r = g["r"]
    if fonte == "OCR": t = correggi_ocr(t)
    if fuori_cornice(r): scartate.append({"t": t, "perche": "zona del foglio", "r": list(r)}); continue
    if cartiglio and cartiglio.intersects(r): scartate.append({"t": t, "perche": "cartiglio", "r": list(r)}); continue
    m2768 = re.search(r"2768-?\s?([fmcv])", t, re.I)
    if m2768: nota_tg = m2768.group(1).lower(); scartate.append({"t": t, "perche": "nota tolleranze generali (usata per i limiti)", "r": list(r)}); continue
    if re.match(r"^\d\.\s", t):                     # note numerate: si ballonano quelle con un requisito controllabile
        if re.search(r"\bRa\b|MARCA", t, re.I):
            cand.append({"testo": t[3:], "tipo": "nota", "desc": "Rugosità" if "Ra" in t else "Marcatura", "r": r})
        else: scartate.append({"t": t, "perche": "nota", "r": list(r)})
        continue
    if t[0] in GDT:
        p = t[1:].split(); tipo, desc = GDT[t[0]]
        try: val = num(p[0].lstrip("Ø⌀"))
        except (ValueError, IndexError): scartate.append({"t": t, "perche": "riquadro non letto", "r": list(r)}); continue
        rif = [x for x in p[1:] if re.fullmatch(r"[A-Z]", x)]
        cand.append({"testo": t, "tipo": tipo, "desc": desc + (" rif. " + "|".join(rif) if rif else ""), "nom": 0.0,
                     "ts": val, "ti": 0.0, "r": r}); continue
    if re.fullmatch(r"\(.+\)", t): scartate.append({"t": t, "perche": "quota di riferimento (fra parentesi)", "r": list(r)}); continue
    if re.fullmatch(r"[A-Z]", t): scartate.append({"t": t, "perche": "riferimento (datum)", "r": list(r)}); continue
    m = RE_Q.match(t.replace("−", "-"))
    if not m: scartate.append({"t": t, "perche": "testo", "r": list(r)}); continue
    _, pref, v, grad, pm, pmv, sup, inf, fl, fg = m.groups()
    nom = num(v); tipo = "angle" if grad else {"Ø": "diameter", "⌀": "diameter", "R": "radius", "M": "thread"}.get(pref, "length")
    q = {"testo": t, "tipo": tipo, "nom": nom, "r": r,
         "desc": {"diameter": "Diametro", "radius": "Raggio", "angle": "Angolo", "thread": "Filetto"}.get(tipo, "Quota lineare")}
    if pm: q["ts"], q["ti"] = num(pmv), -num(pmv)
    elif sup: q["ts"], q["ti"] = num(sup), num(inf)
    elif fl:                                          # accoppiamento ISO 286 (solo H e h, campi fino a 120)
        i = next((k for k, c in enumerate(CAMPI) if nom <= c), None); grado = int(fg)
        if i is not None and grado in IT and fl in ("H", "h"):
            it = IT[grado][i] / 1000; q["ts"], q["ti"] = (it, 0.0) if fl == "H" else (0.0, -it)
            q["origine"] = f"{fl}{grado} da ISO 286"
        else: q["origine"] = f"{fl}{fg}: limiti da inserire"
    cand.append(q)
for q in cand:                                       # quote senza tolleranza: si applica la generale ISO 2768
    if "ts" not in q and q["tipo"] not in ("nota",) and nota_tg == "m":
        t = next((t for a, b, t in GEN_M if a < q["nom"] <= b), None)
        if q["tipo"] == "angle": t = 0.5
        if t: q["ts"], q["ti"], q["origine"] = t, -t, "tolleranza generale ISO 2768-m"

# ---------- 4. zona, numerazione, posizione dei ballon ----------
def zona(r):
    cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
    col = 8 - int((cx - cornice.x0) / (cornice.width / 8)); riga = "DCBA"[min(3, int((cy - cornice.y0) / (cornice.height / 4)))]
    return f"{riga}{max(1, min(8, col))}"
cand.sort(key=lambda q: ("DCBA".index(zona(q["r"])[0]), -int(zona(q["r"])[1:]), q["r"].y0, q["r"].x0))
occupati = [fitz.Rect(w[:4]) for w in parole]; R = 9
for n, q in enumerate(cand, 1):
    q["n"] = n; q["zona"] = zona(q["r"]); r = q["r"]
    for dx, dy in ((-R - 6, r.height / 2), (-R - 6, -R - 4), (r.width + R + 6, -R - 4), (r.width + R + 6, r.height / 2), (r.width / 2, -R - 8), (r.width / 2, r.height + R + 6), (-2 * R - 12, -2 * R - 4)):
        c = fitz.Point(r.x0 + dx, r.y0 + dy); box = fitz.Rect(c.x - R - 2, c.y - R - 2, c.x + R + 2, c.y + R + 2)
        if cornice.contains(box) and not any(box.intersects(o) for o in occupati): break
    q["b"] = [round(c.x, 1), round(c.y, 1)]; occupati.append(box)

# ---------- 5. abbinamento alle quote CMM ----------
def abbina(q):
    if q["tipo"] == "nota" or "ts" not in q: return [], "manuale"
    simili = {"length": ("length", "distance", "width"), "distance": ("length", "distance")}.get(q["tipo"], (q["tipo"],))
    ok = [c for c in QUOTE_CMM if c[1] in simili and abs(c[2] - q["nom"]) < 1e-6 and abs(c[3] - q["ts"]) < 1e-6 and abs(c[4] - q["ti"]) < 1e-6]
    if ok: return [c[0] for c in ok], "sicura" if len(ok) == 1 else "da scegliere"
    quasi = [c for c in QUOTE_CMM if c[1] in simili and abs(c[2] - q["nom"]) < 1e-6]
    return [c[0] for c in quasi], "tolleranza diversa" if quasi else "nessuna"
usate = set()
for q in cand:
    poss, esito = abbina(q)
    libere = [p for p in poss if p not in usate]
    q["cmm"] = libere[0] if libere and esito in ("sicura", "da scegliere") else ""
    q["cmm_poss"] = poss; q["esito"] = esito
    if q["cmm"]: usate.add(q["cmm"])
    if q.get("ts") is not None:
        q["lsl"] = round(q["nom"] + q["ti"], 4); q["usl"] = round(q["nom"] + q["ts"], 4)
    q["r"] = [round(v, 1) for v in q["r"]]
non_ballonate = [c[0] for c in QUOTE_CMM if c[0] not in usate]

# ---------- 6. uscite ----------
json.dump({"fonte": fonte, "pagina": [W, H], "tolleranza_generale": nota_tg, "ballon": cand, "scartate": scartate,
           "cmm_senza_ballon": non_ballonate, "quote_cmm": [c[0] for c in QUOTE_CMM]},
          open(OUT + ".json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
BLU = (0.05, 0.3, 0.75)
for q in cand:
    c = fitz.Point(*q["b"]); r = fitz.Rect(q["r"])
    vicino = fitz.Point(min(max(c.x, r.x0), r.x1), min(max(c.y, r.y0), r.y1))
    d = math.dist(c, vicino)
    if d > R + 1: pg.draw_line(c + (vicino - c) * (R / d), vicino, color=BLU, width=0.6)
    pg.draw_circle(c, R, color=BLU, fill=(1, 1, 1), width=1)
    s = str(q["n"]); pg.insert_text((c.x - 2.6 * len(s), c.y + 3.2), s, fontsize=9, fontname="hebo", color=BLU)
el = doc.new_page(width=W, height=H)
el.insert_text((40, 50), "ELENCO BALLON - SUPPORTO DI PROVA (DISEGNO SINTETICO)", fontsize=13, fontname="hebo")
y = 80
for h, x in (("N.", 40), ("ZONA", 75), ("REQUISITO", 120), ("CARATTERISTICA", 300), ("NOMINALE", 520), ("MIN", 600), ("MAX", 670), ("QUOTA CMM", 750)):
    el.insert_text((x, y), h, fontsize=8, fontname="hebo")
for q in cand:
    y += 16
    vals = (str(q["n"]), q["zona"], q["testo"], q["desc"], f'{q.get("nom", ""):g}' if "nom" in q else "",
            f'{q["lsl"]:g}' if "lsl" in q else "", f'{q["usl"]:g}' if "usl" in q else "", q["cmm"] or "-")
    for v, x in zip(vals, (40, 75, 120, 300, 520, 600, 670, 750)):
        el.insert_text((x, y), v.replace(".", ","), fontsize=8.5, fontname="helv")
doc.save(OUT + "_ballonato.pdf")
fitz.open(OUT + "_ballonato.pdf")[0].get_pixmap(dpi=110).save(OUT + "_ballonato.png")
sicure = sum(q["esito"] == "sicura" for q in cand)
print(f"fonte: {fonte} | ballon proposti: {len(cand)} | abbinati sicuri: {sicure} | da scegliere: {sum(q['esito'] == 'da scegliere' for q in cand)}"
      f" | manuali: {sum(q['esito'] == 'manuale' for q in cand)} | scartati: {len(scartate)} | quote CMM senza ballon: {non_ballonate}")
for q in cand: print(f" {q['n']:>2} {q['zona']} {q['testo']:<22} {q['desc']:<28} {q.get('lsl', '')!s:>8} {q.get('usl', '')!s:>8}  {q['esito']:<18} {q['cmm']}")
