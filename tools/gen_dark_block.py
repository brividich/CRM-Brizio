"""Genera il blocco gemello `body.theme-dark` per i <style> di pagina e i CSS di modulo.

Uso:
  python tools/gen_dark_block.py <template.html|file.css> ...           mostra i blocchi
  python tools/gen_dark_block.py --apply <template.html|file.css> ...   li scrive nei file
  python tools/gen_dark_block.py --tutti [--apply|--check]              tutto il portale (--check: esce con 1 se
                                                                        qualche file va rigenerato)

Ogni colore del tema chiaro viene convertito in base al RUOLO (testo, sfondo, bordo) e alla LUMINOSITA', non con un
elenco chiuso di codici: le tabelle di gen_dark_safety.py valgono come eccezioni decise a mano, tutto il resto passa
da `testo_scuro` / `sfondo_scuro` / `bordo_scuro`. Le regole scritte a mano sotto body.theme-dark nello stesso file
vincono sempre: per quelle coppie selettore/proprieta' non viene generato nulla.
"""
from __future__ import annotations

import colorsys
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from gen_dark_safety import BG, BORDER, TEXT  # noqa: E402

RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = "/* ── Tema scuro: gemello generato da tools/gen_dark_block.py (non modificare a mano) ── */"

SURFACE = "var(--surface)"
SURFACE_ALT = "var(--surface-alt,#1b2738)"
BLU_PIENO = "#3267a5"  # navy del marchio usato come sfondo con testo bianco: 5,7:1 col bianco, visibile sul fondo

# famiglia di tinta -> (testo, componenti rgb della tinta traslucida)
FAMIGLIE = {
    "rosso": ("#fca5a5", "229,62,62"),
    "arancio": ("#fdba74", "249,115,22"),
    "ambra": ("#fcd34d", "214,158,46"),
    "verde": ("#86efac", "56,161,105"),
    "petrolio": ("#5eead4", "20,184,166"),
    "blu": ("#93c5fd", "59,130,246"),
    "viola": ("#c4b5fd", "139,92,246"),
    "rosa": ("#f9a8d4", "236,72,153"),
}

# token del tema base: li definisce theme.css, mai ribaltarli da qui
CORE_TOKENS = {"--bg", "--surface", "--border", "--text", "--text-mid", "--text-light", "--primary", "--primary-mid",
               "--accent", "--accent-light", "--success", "--success-bg", "--warning", "--warning-bg", "--danger",
               "--danger-bg", "--surface-alt", "--hover-bg", "--thead-bg", "--tbody-hover", "--card-head-bg", "--vh"}

# file che definiscono il tema a mano, e pagine che non hanno il tema del portale (PDF, mail, pubbliche, chiosco)
ESCLUSI = re.compile(
    r"/vendor/|/migrations/|core/css/(theme|tokens|dark-safety)\.css$|(^|/|_)(pdf|mail|email|emails)(/|_|\.)|_pdf\.html$|"
    r"corso_aperto/|/dispense/|reception/pubblica/|/chiosco/|base_public|pubblica_|setup_wizard/|approval_|"
    r"attestato_formazione|_libretto|locandin|_stampa\.html$|_print\.html$|asset_qr_landing|django_app/admin/", re.I)


# ── colori ─────────────────────────────────────────────────────────────────────────────────────────────────────────
Rgba = tuple[int, int, int, float]
NOMI = {"white": (255, 255, 255, 1.0), "black": (0, 0, 0, 1.0)}
COLORE_RE = re.compile(r"#[0-9a-fA-F]{3,8}(?![0-9a-zA-Z_-])|rgba?\([^)]*\)|(?<![\w-])(?:white|black)(?![\w-])", re.I)


def leggi(txt: str) -> Rgba | None:
    txt = txt.strip().lower()
    if txt in NOMI:
        return NOMI[txt]
    if txt.startswith("#"):
        h = txt[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8):
            return None
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), (int(h[6:8], 16) / 255 if len(h) == 8 else 1.0)
    m = re.match(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)\s*(?:[,/]\s*([\d.]+)(%?))?\s*\)$", txt)
    if not m:
        return None
    a = float(m.group(4)) / (100 if m.group(5) else 1) if m.group(4) else 1.0
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), a


def luminanza(c: Rgba) -> float:
    v = [x / 255 for x in c[:3]]
    r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def neutro(c: Rgba) -> bool:
    """Grigi e grigi-azzurri (slate): in scuro diventano token del tema, non tinte."""
    croma = max(c[:3]) - min(c[:3])
    if croma < 15:
        return True
    tinta, _, _ = colorsys.rgb_to_hls(*(x / 255 for x in c[:3]))
    return 200 <= tinta * 360 <= 235 and croma < 52


def famiglia(c: Rgba) -> str:
    g = colorsys.rgb_to_hls(*(x / 255 for x in c[:3]))[0] * 360
    for limite, nome in ((14, "rosso"), (32, "arancio"), (62, "ambra"), (160, "verde"), (188, "petrolio"),
                         (238, "blu"), (290, "viola"), (342, "rosa")):
        if g < limite:
            return nome
    return "rosso"


def _tabella(tab: dict, c: Rgba) -> str | None:
    if c[3] < 1:
        return None
    h = "%02x%02x%02x" % c[:3]
    for tok, hexes in tab.items():
        for x in hexes:
            if ("".join(k * 2 for k in x) if len(x) == 3 else x) == h:
                return tok
    return None


def testo_scuro(c: Rgba) -> str | None:
    if c[3] < 0.35:
        return None
    if (t := _tabella(TEXT, c)):
        return t
    lum = luminanza(c)
    if lum > 0.30:  # gia' leggibile sulle superfici scure
        return None
    if neutro(c):
        return "var(--text)" if lum < 0.05 else "var(--text-mid)" if lum < 0.13 else "var(--text-light)"
    return FAMIGLIE[famiglia(c)][0]


def sfondo_scuro(c: Rgba) -> str | None:
    lum = luminanza(c)
    if c[3] < 1:
        if lum < 0.7 or c[3] == 0:
            return None  # veli scuri e tinte gia' traslucide funzionano su entrambi i temi
        if c[3] < 0.5:
            return "rgba(255,255,255,.06)" if neutro(c) and c[3] > 0.07 else None
        c = (*c[:3], 1.0)
    if (t := _tabella(BG, c)):
        return SURFACE_ALT if t.startswith("var(--surface-alt") else t
    if lum < 0.62:
        return None
    if neutro(c):
        return SURFACE if lum > 0.96 else SURFACE_ALT
    return f"rgba({FAMIGLIE[famiglia(c)][1]},{'.16' if lum > 0.8 else '.24'})"


def bordo_scuro(c: Rgba) -> str | None:
    if c[3] < 0.35:
        return None
    if (t := _tabella(BORDER, c)):
        return t
    lum = luminanza(c)
    if lum > 0.5:
        return "var(--border)" if neutro(c) else f"rgba({FAMIGLIE[famiglia(c)][1]},.42)"
    if neutro(c) and lum > 0.25:
        return "var(--border-strong,#465a76)"
    if lum < 0.04:
        return "var(--border-strong,#465a76)" if neutro(c) else BLU_PIENO if famiglia(c) == "blu" else None
    return None


# ── CSS ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def strip_comments(css: str) -> str:
    css = re.sub(r"\{#.*?#\}|\{%.*?%\}", "", css, flags=re.S)
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def regole(css: str):
    """(contesto @media o '', selettore, dichiarazioni) in ordine; salta @print, @keyframes, @font-face e nidificate."""
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            return
        testa = css[i:j].rsplit(";", 1)[-1].strip().lstrip("}").strip()
        prof, k = 1, j + 1
        while k < n and prof:
            prof += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        corpo = css[j + 1:k - 1]
        i = k
        if testa.startswith("@"):
            if testa.startswith(("@media", "@supports", "@container")) and not re.search(r"print|prefers-color", testa):
                for ctx, s, b in regole(corpo):
                    if not ctx:
                        yield testa, s, b
            continue
        if testa and "{" not in corpo:
            yield "", testa, corpo


def dividi(sel: str) -> list[str]:
    out, prof, cur = [], 0, ""
    for ch in sel:
        prof += (ch in "([") - (ch in ")]")
        if ch == "," and not prof:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [re.sub(r"\s+", " ", s).strip() for s in out + [cur] if s.strip()]


def dichiarazioni(corpo: str):
    for d in re.split(r";(?![^(]*\))", corpo):
        if ":" not in d or "{" in d:
            continue
        p, _, v = d.partition(":")
        p, v = p.strip(), v.strip()
        imp = "!important" in v
        yield p if p.startswith("--") else p.lower(), v.replace("!important", "").strip(), imp


class Token:
    """Custom property dei sotto-temi, viste su tutto il portale: valori chiari, uso e presenza di un valore scuro."""

    def __init__(self) -> None:
        self.valori: dict[str, set[str]] = {}
        self.testo: set[str] = set()
        self.sfondo: set[str] = set()
        self.bordo: set[str] = set()
        self.scuri: set[str] = set()
        self.dove: dict[str, set[str]] = {}
        self.app = ""  # app del file in lavorazione
        self.corpo: set[str] = set()  # classi messe sul <body> ({% block body_class %}): stesso elemento di theme-dark

    def esiste(self, nome: str) -> bool:
        """Definita nell'app del file o nel core: altrove il nome e' lo stesso ma vale la riserva."""
        return bool(self.dove.get(nome, set()) & {self.app, "core"})

    def e_piano(self, nome: str) -> bool:
        """`background:var(--x)`: vero se --x e' una superficie o una tinta, falso se e' un colore pieno (arancio...)."""
        luci = [luminanza(c) for v in self.valori.get(nome, ()) if (c := leggi(v)) and c[3] >= 0.5]
        return not luci or max(luci) > 0.62

    def aggiungi(self, css: str, app: str) -> None:
        for _, sel, corpo in regole(css):
            scura = "theme-dark" in sel
            for p, v, _i in dichiarazioni(corpo):
                if p.startswith("--"):
                    if scura:
                        self.scuri.add(p)
                    else:
                        self.valori.setdefault(p, set()).add(v)
                        self.dove.setdefault(p, set()).add(app)
                elif not scura:
                    dove = {"color": self.testo, "fill": self.testo, "background": self.sfondo,
                            "background-color": self.sfondo}.get(p, self.bordo if p.startswith("border") else None)
                    if dove is not None:
                        dove.update(re.findall(r"var\((--[\w-]+)", v))

    def scuro(self, nome: str, val: str) -> str | None:
        """Valore scuro della proprieta', secondo come viene usata."""
        if nome in CORE_TOKENS or not re.fullmatch(COLORE_RE, val.strip()):
            return None
        c = leggi(val)
        if not c:
            return None
        if nome in self.sfondo:
            if (s := sfondo_scuro(c)):
                return s
            # colore pieno usato come sfondo (e magari anche come testo): se e' navy va schiarito quanto basta
            return BLU_PIENO if luminanza(c) < 0.06 and not neutro(c) and famiglia(c) == "blu" else None
        if nome in self.testo:
            return testo_scuro(c)
        if nome in self.bordo:
            return bordo_scuro(c)
        n = nome.lower()
        if re.search(r"line|border|rule|divider", n):
            return bordo_scuro(c)
        if re.search(r"bg|card|surface|panel|paper|soft|tint", n):
            return sfondo_scuro(c)
        if re.search(r"ink|text|navy|title|fg|muted|label|heading", n):
            return testo_scuro(c)
        return None

    def come_testo(self, nome: str, riserva: str) -> str | None:
        """`color:var(--x)` quando --x in scuro resta un colore pieno pensato per gli sfondi."""
        if nome in ("--primary", "--primary-mid", "--hub-color-navy", "--hub-color-steel"):
            return "#93c5fd"
        if nome == "--danger":
            return FAMIGLIE["rosso"][0]
        if nome in CORE_TOKENS:
            return None
        if not self.esiste(nome):  # non definita nei CSS: vale la riserva, salvo che la imposti lo style dell'elemento
            c = leggi(riserva) if riserva else None
            return f"var({nome},{t})" if c and (t := testo_scuro(c)) else None
        c = leggi(riserva) if riserva else None
        con_riserva = f"var({nome},{t})" if c and (t := testo_scuro(c)) else None
        if nome in self.scuri or nome not in self.sfondo:
            return con_riserva
        esiti = {testo_scuro(c) for v in self.valori[nome] if (c := leggi(v))}
        return (esiti.pop() if len(esiti) == 1 else None) or con_riserva


VAR_RE = re.compile(r"var\((--[\w-]+)\s*(?:,\s*((?:[^()]|\([^()]*\))*))?\)")


def scure(corpo: str, tk: Token) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pieno = mappato = False
    for p, v, imp in dichiarazioni(corpo):
        fin = "!important" if imp else ""
        var = VAR_RE.fullmatch(v)
        if p.startswith("--"):
            if (t := tk.scuro(p, v)) and f"var({p})" not in t:
                out.append((p, t + fin))
            continue
        cols = [c for m in COLORE_RE.finditer(VAR_RE.sub(" ", v)) if (c := leggi(m.group(0)))]
        if p in ("color", "fill", "stroke", "-webkit-text-fill-color"):
            t = None
            if var:
                t = tk.come_testo(var.group(1), (var.group(2) or "").strip())
            elif cols:
                t = testo_scuro(cols[0])
                if p != "color" and not t:
                    t = sfondo_scuro(cols[0]) if p == "fill" else bordo_scuro(cols[0])
            if t:
                out.append((p, t + fin))
        elif p in ("background", "background-color", "background-image"):
            if v in ("none", "transparent", "inherit", "initial", "unset", "0", "0 0"):
                continue
            t = None
            if "url(" in v:
                # icona o motivo su fondo chiaro (`#fff url(...)`): cambia solo il colore, l'immagine resta
                fondo = [c for m in COLORE_RE.finditer(re.sub(r"url\((\"[^\"]*\"|'[^']*'|[^)]*)\)", " ", v)) if (c := leggi(m.group(0)))]
                if fondo and "gradient(" not in v and (t := sfondo_scuro(fondo[0])):
                    out.append(("background-color", t + fin))
                    mappato = True
                else:
                    pieno = True
                continue
            if var:
                nome, ris = var.group(1), leggi((var.group(2) or "").strip() or "x")
                if nome not in CORE_TOKENS and not tk.esiste(nome) and ris:
                    t = sfondo_scuro(ris)
                    t = f"var({nome},{t})" if t else None
                    pieno = pieno or not t
                elif nome in ("--primary", "--primary-mid", "--accent", "--success", "--danger", "--warning"):
                    pieno = True
                elif nome not in CORE_TOKENS and not tk.e_piano(nome):
                    pieno = True
                else:
                    mappato = True
                    if nome not in CORE_TOKENS and ris and (r := sfondo_scuro(ris)):
                        t = f"var({nome},{r})"  # definita solo in alcune pagine: altrove vale la riserva
            elif "gradient(" in v:
                if cols and all(luminanza(c) > 0.62 for c in cols if c[3] > 0.5) and any(c[3] > 0.5 for c in cols):
                    # sfumatura fra colori chiari: in scuro una superficie piatta (o la tinta, se e' colorata)
                    base = next((c for c in cols if c[3] > 0.5 and not neutro(c)), cols[0])
                    t = SURFACE_ALT if neutro(base) else sfondo_scuro(base)
                elif cols:
                    pieno = True
            elif cols:
                t = sfondo_scuro(cols[0])
                if not t:
                    if cols[0][3] >= 0.5:
                        pieno = True
                        if luminanza(cols[0]) < 0.06 and not neutro(cols[0]) and famiglia(cols[0]) == "blu":
                            t = BLU_PIENO
                    else:
                        mappato = True
            if t:
                out.append(("background" if p != "background-color" else p, t + fin))
                mappato = mappato or t != BLU_PIENO
        elif re.fullmatch(r"border(-(top|right|bottom|left))?(-color)?", p):
            if len(cols) == 1 and (t := bordo_scuro(cols[0])):
                out.append((re.sub(r"-color$", "", p) + "-color", t + fin))
    if pieno and not mappato:
        # lo sfondo colorato resta (giallo, verde, arancio...): il testo era scelto per quello sfondo
        out = [(p, v) for p, v in out if p not in ("color", "fill")]
    return list(dict(out).items())


PSEUDO_RE = re.compile(r"::?[a-z-]+(?:\((?:[^()]|\([^()]*\))*\))?", re.I)
STATO_PROP = {"color": "color", "fill": "fill", "background": "background", "background-color": "background"}


def pezzi(sel: str) -> tuple[str, frozenset[str]]:
    """(tag, classi/attributi/pseudo) dell'ultimo elemento del selettore."""
    ultimo = re.split(r"[\s>+~]+(?![^(\[]*[)\]])", sel.strip())[-1]
    tag = re.match(r"[a-zA-Z][\w-]*", ultimo)
    resto = ultimo[tag.end():] if tag else ultimo
    parti = PSEUDO_RE.findall(resto) + re.findall(r"[.#][\w-]+|\[[^\]]*\]", PSEUDO_RE.sub("", resto))
    return (tag.group(0).lower() if tag else ""), frozenset(parti)


def raffina(sel: str, basi: dict[tuple[str, frozenset[str]], None]) -> bool:
    """Vero se `sel` e' uno stato o una variante (.tab.on, a:hover) di un selettore ribaltato in scuro (.tab, a)."""
    tag, parti = pezzi(sel)
    for t, p in basi:
        if p <= parti and (p or t) and (not t or t == tag):
            return True
        if not p and t in ("a", "button") and not tag:  # `.btn-primario` puo' essere un <a> o un <button>
            return True
    return False


def build_block(css: str, src: str, tk: Token) -> str:
    """Gemello scuro delle regole di `css`; `src` e' tutto il CSS del file, per riconoscere le regole a mano.

    `body.theme-dark .tab{color:X}` pesa piu' di `.tab.on{color:#fff}`: gli stati il cui colore non cambia fra i due
    temi vengono quindi ripetuti sotto body.theme-dark con il valore originale, altrimenti la regola base li copre.
    """
    a_mano: dict[str, set[str]] = {}
    for _, sel, corpo in regole(strip_comments(src)):
        if "theme-dark" not in sel:
            continue
        props = {p for p, _v, _i in dichiarazioni(corpo)}
        if "background" in props:
            props |= {"background-color", "background-image"}
        if "background-color" in props:
            props.add("background")
        for p in list(props):
            if p.startswith("border"):
                props.add(re.sub(r"-color$", "", p) + "-color")
                if p in ("border", "border-color"):
                    props |= {f"border-{x}-color" for x in ("top", "right", "bottom", "left")}
        for s in dividi(sel):
            a_mano.setdefault(re.sub(r"^(html )?(body)?\.theme-dark ?", "", s), set()).update(props)
    basi: dict[str, dict[tuple[str, frozenset[str]], None]] = {"color": {}, "background": {}, "fill": {}}
    for base, props in a_mano.items():
        for p, chi in STATO_PROP.items():
            if p in props and base:
                basi[chi][pezzi(base)] = None
    tutte = [(c, s, b, scure(b, tk)) for c, s, b in regole(strip_comments(src)) if "theme-dark" not in s]
    for _c, s, _b, decl in tutte:
        for p, _v in decl:
            if p in STATO_PROP:
                for x in dividi(s):
                    basi[STATO_PROP[p]][pezzi(x)] = None
    righe, aperto = [], ""
    for ctx, sel, corpo in regole(strip_comments(css)):
        if "theme-dark" in sel or "theme-light" in sel:
            continue
        decl = scure(corpo, tk)
        fatte = {STATO_PROP.get(p, p) for p, _v in decl}
        fermi = [(p, v + ("!important" if imp else "")) for p, v, imp in dichiarazioni(corpo)
                 if p in STATO_PROP and STATO_PROP[p] not in fatte and v not in ("inherit", "currentColor", "currentcolor")]
        if not decl and not fermi:
            continue
        gruppi: dict[str, list[str]] = {}
        for s in dividi(sel):
            base = "" if s in (":root", "html", "body") else s
            if s.startswith("body") and base:
                base = re.sub(r"^body", "", s) if not s.startswith("body ") else s[5:]
                pref = "body.theme-dark" + ("" if not s.startswith("body ") else " ")
            elif (m := re.match(r"\.([\w-]+)", base)) and m.group(1) in tk.corpo:
                pref = "body.theme-dark"
            else:
                pref = "body.theme-dark" + (" " if base else "")
            coperte = a_mano.get(base, set())
            stato = [(p, v) for p, v in fermi if p not in coperte and raffina(s, basi[STATO_PROP[p]])]
            testo = ";".join(f"{p}:{v}" for p, v in decl + stato if p not in coperte)
            if testo:
                gruppi.setdefault(testo, []).append(pref + base)
        for testo, ss in gruppi.items():
            if ctx != aperto:
                if aperto:
                    righe.append("}")
                if ctx:
                    righe.append(ctx + "{")
                aperto = ctx
            righe.append(f"{','.join(ss)}{{{testo}}}")
    if aperto:
        righe.append("}")
    return "\n".join(righe)


# ── file ───────────────────────────────────────────────────────────────────────────────────────────────────────────
STYLE_RE = re.compile(r"(<style(?![^>]*media=.print)[^>]*>)(.*?)(</style>)", re.S | re.I)


def leggi_file(path: str) -> str:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


RIGA_GENERATA = re.compile(r"body\.theme-dark[^{]*\{[^{}]*\}$")
MEDIA_GENERATA = re.compile(r"@(media|supports|container)[^{]*\{$")


def fine_blocco(righe: list[str]) -> int:
    """Indice della prima riga non scritta dal generatore, partendo dal marcatore (riga 0)."""
    i = 1
    while i < len(righe):
        r = righe[i].rstrip()
        if RIGA_GENERATA.match(r):
            i += 1
        elif MEDIA_GENERATA.match(r):
            k = i + 1
            while k < len(righe) and RIGA_GENERATA.match(righe[k].rstrip()):
                k += 1
            if k == i + 1 or k >= len(righe) or righe[k].rstrip() != "}":
                break  # @media scritta a mano in coda al blocco
            i = k + 1
        else:
            break
    return i


def senza_gemello(src: str) -> str:
    """Toglie i blocchi generati: solo le righe che il generatore scrive, subito dopo il marcatore.

    Quello che viene dopo (righe vuote, commenti, regole aggiunte in coda da altri) resta al suo posto.
    """
    while MARK in src:
        a = src.index(MARK)
        righe = src[a:].split("\n")
        i = fine_blocco(righe)
        src = src[:a].rstrip() + "\n" + "\n".join(righe[i:])
    return src


def css_di(path: str, src: str) -> str:
    return src if path.endswith(".css") else "\n".join(m.group(2) for m in STYLE_RE.finditer(src))


def app_di(path: str) -> str:
    m = re.search(r"django_app/(?:templates/)?([^/]+)/", path.replace("\\", "/"))
    return m.group(1) if m else ""


def genera(path: str, originale: str, tk: Token) -> tuple[str, str]:
    """(nuovo contenuto, blocco generato)."""
    tk.app = app_di(path)
    acapo = "\r\n" if "\r\n" in originale else "\n"
    src = senza_gemello(originale.replace("\r\n", "\n"))
    tutto = css_di(path, src)
    blocchi = []
    if path.endswith(".css"):
        b = build_block(src, tutto, tk)
        nuovo = src.rstrip() + ("\n\n" + MARK + "\n" + b + "\n" if b else "\n")
        blocchi.append(b)
    else:
        def sost(m: re.Match) -> str:
            b = build_block(m.group(2), tutto, tk)
            blocchi.append(b)
            return m.group(1) + m.group(2).rstrip() + "\n" + MARK + "\n" + b + "\n" + m.group(3) if b else m.group(0)
        nuovo = STYLE_RE.sub(sost, src)
    blocco = "\n".join(b for b in blocchi if b)
    if not blocco and MARK not in originale:
        return originale, ""
    return nuovo.replace("\n", acapo), blocco


def file_del_portale() -> list[str]:
    """HTML e CSS del portale: anche i file nuovi non ancora in git, e anche nell'export del pacchetto (senza .git)."""
    if os.path.exists(os.path.join(RADICE, ".git")):
        ls = subprocess.run(["git", "-C", RADICE, "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard",
                             "django_app/*.html", "django_app/*.css"],
                            capture_output=True, text=True, encoding="utf-8", check=True).stdout.split("\n")
        ls = [f for f in ls if f and os.path.exists(os.path.join(RADICE, f))]
    else:
        ls = []
        for cartella, sotto, nomi in os.walk(os.path.join(RADICE, "django_app")):
            sotto[:] = [s for s in sotto if s not in ("staticfiles", "media", "node_modules", "__pycache__")]
            ls += [os.path.relpath(os.path.join(cartella, n), RADICE).replace("\\", "/")
                   for n in nomi if n.endswith((".html", ".css"))]
    ls = sorted(set(ls))
    return [os.path.join(RADICE, f).replace("\\", "/") for f in ls if f and "/vendor/" not in f and "/migrations/" not in f]


def nel_perimetro(path: str, src: str) -> bool:
    if ESCLUSI.search(path.replace("\\", "/")):
        return False
    if path.endswith(".css"):
        return True
    if "<style" not in src:
        return False
    # documenti completi: solo quelli che applicano il tema dell'utente
    return "<html" not in src.lower() or re.search(r"<body[^>]*theme_mode", src) is not None


def problemi_a_mano(testo: str, corpo: set[str]) -> list[str]:
    """Errori che il generatore non puo' correggere da solo."""
    css = strip_comments(testo)
    out = []
    if re.search(r"@media[^{]*prefers-color-scheme\s*:\s*dark[^{]*\{(?!\s*body\.public-shell)", css):
        out.append("prefers-color-scheme: dark segue il PC, non la preferenza utente: usare body.theme-dark")
    for c in sorted(set(re.findall(r"body\.theme-dark\s+\.([\w-]+)", css)) & corpo):
        out.append(f"body.theme-dark .{c} non si applica mai: la classe e' sul body, scrivere body.theme-dark.{c}")
    return out


def main(args: list[str]) -> int:
    apply, check = "--apply" in args, "--check" in args
    tutti = file_del_portale()
    testi = {p: leggi_file(p) for p in tutti}
    tk = Token()
    for t in testi.values():
        for m in re.finditer(r"\{% block body_class %\}(.*?)\{% endblock", t, re.S):
            tk.corpo.update(re.findall(r"[\w-]+", re.sub(r"\{[{%].*?[%}]\}", " ", m.group(1))))
    tk.corpo -= {"theme-dark"}
    for p, t in testi.items():
        if p.endswith(".css") or "<style" in t:
            tk.aggiungi(strip_comments(css_di(p, senza_gemello(t.replace("\r\n", "\n")))), app_di(p))
    if "--tutti" in args:
        scelti = [p for p in tutti if nel_perimetro(p, testi[p])]
    else:
        scelti = [os.path.abspath(a).replace("\\", "/") for a in args if not a.startswith("--")]
    cambiati = 0
    errori: list[str] = []
    for p in scelti:
        if check:
            errori += [f"{os.path.relpath(p, RADICE)}: {e}" for e in problemi_a_mano(testi.get(p) or leggi_file(p), tk.corpo)]
        vecchio = testi.get(p) or leggi_file(p)
        nuovo, blocco = genera(p, vecchio, tk)
        if nuovo == vecchio:
            continue
        cambiati += 1
        if apply:
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(nuovo)
        elif check:
            errori.append(f"{os.path.relpath(p, RADICE)}: tema scuro da rigenerare")
        else:
            print(f"== {p}\n{blocco}\n")
    print(f"file esaminati: {len(scelti)}, {'aggiornati' if apply else 'da aggiornare'}: {cambiati}")
    for e in errori:
        print("  " + e)
    if check and cambiati:
        print("Rimedio: python tools/gen_dark_block.py --tutti --apply")
    if check and not scelti:
        print("nessun file esaminato: controllo non valido")
        return 1
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
