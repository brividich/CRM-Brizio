"""Genera il blocco gemello `body.theme-dark` per i <style> di pagina e i CSS di modulo.

Uso:
  python tools/gen_dark_block.py <template.html|file.css> ...           mostra i blocchi
  python tools/gen_dark_block.py --apply <template.html|file.css> ...   li scrive nei file
  python tools/gen_dark_block.py --tutti [--apply|--check]              tutto il portale (--check: esce con 1 se
                                                                        qualche file va rigenerato)
  python tools/gen_dark_block.py --staged [<base>]                      file nel commit in corso (gancio git): li
                                                                        sistema nell'indice e nella cartella

--apply e --staged correggono da soli anche gli errori delle regole a mano (prefers-color-scheme, classe del body
scritta come discendente), il testo leggibile in chiaro ma non in scuro (`correzioni_contrasto`) e i colori scritti
negli attributi style che dark-safety.css non conosce ancora (finiscono in tools/dark_inline.json).

Ogni colore del tema chiaro viene convertito in base al RUOLO (testo, sfondo, bordo) e alla LUMINOSITA', non con un
elenco chiuso di codici: le tabelle di gen_dark_safety.py valgono come eccezioni decise a mano, tutto il resto passa
da `testo_scuro` / `sfondo_scuro` / `bordo_scuro`. Le regole scritte a mano sotto body.theme-dark nello stesso file
vincono sempre: per quelle coppie selettore/proprieta' non viene generato nulla.
"""
from __future__ import annotations

import colorsys
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(__file__))
import gen_dark_safety  # noqa: E402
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


def _inverti(tab: dict) -> dict[str, str]:
    inv: dict[str, str] = {}
    for tok, hexes in tab.items():
        for x in hexes:
            inv.setdefault("".join(k * 2 for k in x) if len(x) == 3 else x, tok)
    return inv


_INVERSE = {id(t): _inverti(t) for t in (TEXT, BG, BORDER)}


def _tabella(tab: dict, c: Rgba) -> str | None:
    return None if c[3] < 1 else _INVERSE[id(tab)].get("%02x%02x%02x" % c[:3])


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


GRAFFE_RE = re.compile(r"[{}]")


def regole(css: str):
    """(contesto @media o '', selettore, dichiarazioni) in ordine; salta @print, @keyframes, @font-face e nidificate."""
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            return
        testa = css[i:j].rsplit(";", 1)[-1].strip().lstrip("}").strip()
        prof, k = 1, j + 1
        for m in GRAFFE_RE.finditer(css, k):
            prof += 1 if m.group(0) == "{" else -1
            k = m.end()
            if not prof:
                break
        else:
            k = n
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
        self.base: tuple[dict[str, str], dict[str, str]] = ({}, {})  # token di theme.css: (chiaro, scuro)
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


def sotto_scuro(s: str, tk: Token) -> tuple[str, str]:
    """(prefisso, resto) del selettore `s` portato sotto body.theme-dark."""
    if s in (":root", "html", "body"):
        return "body.theme-dark", ""
    if s.startswith("body "):
        return "body.theme-dark ", s[5:]
    if s.startswith("body"):
        return "body.theme-dark", s[4:]
    if (m := re.match(r"\.([\w-]+)", s)) and m.group(1) in tk.corpo:
        return "body.theme-dark", s
    return "body.theme-dark ", s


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
            pref, base = sotto_scuro(s, tk)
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


# ── contrasto ──────────────────────────────────────────────────────────────────────────────────────────────────────
CSS_CORE = os.path.join(RADICE, "django_app", "core", "static", "core", "css")
MINIMO = 2.5  # sotto e' illeggibile; il bianco sull'arancio del marchio (2,9:1) e' una scelta di tutto il portale


def token_base() -> tuple[dict[str, str], dict[str, str]]:
    """Valori dei token del portale nel tema chiaro e in quello scuro."""
    css = "\n".join(strip_comments(leggi_file(os.path.join(CSS_CORE, f))) for f in ("tokens.css", "theme.css"))
    chiaro: dict[str, str] = {}
    scuro: dict[str, str] = {}
    for ctx, sel, corpo in regole(css):
        for dest, chi in ((chiaro, ":root"), (scuro, "body.theme-dark")):
            if not ctx and chi in dividi(sel):
                dest.update({p: v for p, v, _i in dichiarazioni(corpo) if p.startswith("--")})
    return chiaro, {**chiaro, **scuro}


def _sopra(c: Rgba, fondo: Rgba) -> Rgba:
    r, g, b = (round(c[i] * c[3] + fondo[i] * (1 - c[3])) for i in range(3))
    return r, g, b, 1.0


def contrasto(a: Rgba, b: Rgba) -> float:
    alto, basso = sorted((luminanza(a), luminanza(b)), reverse=True)
    return (alto + 0.05) / (basso + 0.05)


def correzioni_contrasto(css: str, tk: Token) -> str:
    """Regole che rimettono leggibile il testo quando la coppia testo/sfondo di un selettore va in chiaro ma non in scuro.

    `css` e' tutto il CSS del file, blocco generato compreso. Si giudicano solo le coppie certe: colori pieni, token con
    un solo valore nel file; sfumature, immagini e color-mix restano fuori.
    """
    coppie: tuple[dict, dict] = ({}, {})
    locali: tuple[dict, dict] = ({}, {})
    lette = [("theme-dark" in s, s, list(dichiarazioni(b))) for ctx, s, b in regole(strip_comments(css)) if not ctx]
    for scura, sel, decl in sorted(lette, key=lambda r: r[0]):
        for p, v, _i in decl:
            if p.startswith("--"):
                locali[scura].setdefault(p, set()).add(v)
        for s in dividi(sel):
            chiave = re.sub(r"^(html )?(body)?\.theme-dark ?", "", s)
            for p, v, imp in decl:
                p = "background" if p == "background-color" else p
                if p not in ("color", "background"):
                    continue
                for tema in (1,) if scura else (0, 1):
                    voce = coppie[tema].setdefault(chiave, {})
                    if imp or not voce.get(p, ("", False))[1]:
                        voce[p] = (v, imp)

    def risolvi(v: str, tema: int) -> Rgba | None:
        for _ in range(12):
            m = VAR_RE.search(v)
            if not m:
                break
            nome = m.group(1)
            qui = (locali[1].get(nome) if tema else None) or locali[0].get(nome)
            if qui and len(qui) > 1:
                return None
            x = next(iter(qui)) if qui else tk.base[tema].get(nome) or (None if tk.esiste(nome) else m.group(2))
            if x is None:
                return None
            v = v[:m.start()] + x + v[m.end():]
        if re.search(r"gradient|url\(|color-mix", v):
            return None
        m = COLORE_RE.search(v)
        return leggi(m.group(0)) if m else None

    righe = []
    for chiave, voce in coppie[1].items():
        esiti = []
        for tema in (0, 1):
            v = coppie[tema].get(chiave, {})
            testo, fondo = (risolvi(v[p][0], tema) if p in v else None for p in ("color", "background"))
            if not testo or not fondo or not fondo[3]:
                break
            fondo = _sopra(fondo, leggi(tk.base[tema]["--surface"]) or (255, 255, 255, 1.0))
            esiti.append((contrasto(_sopra(testo, fondo), fondo), fondo))
        if len(esiti) == 2 and esiti[1][0] < MINIMO and esiti[0][0] > esiti[1][0] + 0.3:
            nuovo = "#1a202c" if luminanza(esiti[1][1]) > 0.3 else "var(--text)"
            righe.append(f"{''.join(sotto_scuro(chiave, tk))}{{color:{nuovo}{'!important' if voce['color'][1] else ''}}}")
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
    src = correggi_a_mano(path, senza_gemello(originale.replace("\r\n", "\n")), tk)
    tutto = css_di(path, src)
    fogli = [src] if path.endswith(".css") else [m.group(2) for m in STYLE_RE.finditer(src)]
    gemelli = [build_block(f, tutto, tk) for f in fogli]
    if gemelli and (c := correzioni_contrasto("\n".join([tutto, *gemelli]), tk)):
        gemelli[-1] = (gemelli[-1] + "\n" + c).lstrip("\n")
    if path.endswith(".css"):
        b = gemelli[0]
        nuovo = src.rstrip() + ("\n\n" + MARK + "\n" + b + "\n" if b else "\n")
    else:
        coda = iter(gemelli)

        def sost(m: re.Match) -> str:
            b = next(coda)
            return m.group(1) + m.group(2).rstrip() + "\n" + MARK + "\n" + b + "\n" + m.group(3) if b else m.group(0)
        nuovo = STYLE_RE.sub(sost, src)
    blocco = "\n".join(b for b in gemelli if b)
    if not blocco and MARK not in originale:
        nuovo = src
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


PREFERS_RE = re.compile(r"@media([^{]*?)\(\s*prefers-color-scheme\s*:\s*dark\s*\)([^{]*)\{(?!\s*body\.public-shell)")


def problemi_a_mano(testo: str, corpo: set[str]) -> list[str]:
    """Regole a mano sbagliate rimaste (--apply le corregge, salvo i casi che non sa riscrivere)."""
    css = strip_comments(testo)
    out = []
    if PREFERS_RE.search(css):
        out.append("prefers-color-scheme: dark segue il PC, non la preferenza utente: usare body.theme-dark")
    for c in sorted(set(re.findall(r"body\.theme-dark\s+\.([\w-]+)", css)) & corpo):
        out.append(f"body.theme-dark .{c} non si applica mai: la classe e' sul body, scrivere body.theme-dark.{c}")
    return out


def _da_prefers(css: str, tk: Token) -> str:
    """`@media (prefers-color-scheme:dark){.a{..}}` -> `body.theme-dark .a{..}` (le altre condizioni @media restano)."""
    da = 0
    while (m := PREFERS_RE.search(css, da)):
        da = m.end()
        prof, fine = 1, -1
        for g in GRAFFE_RE.finditer(css, m.end()):
            prof += 1 if g.group(0) == "{" else -1
            if not prof:
                fine = g.end()
                break
        corpo = css[m.end():fine - 1] if fine > 0 else ""
        if fine < 0 or "," in m.group(1) + m.group(2) or re.search(r"\{%|\{\{|@", corpo):
            continue  # caso ambiguo: resta segnalato da problemi_a_mano
        fuori = []
        for _c, sel, decl in regole(strip_comments(corpo)):
            sels = [s if "theme-dark" in s else "".join(sotto_scuro(s, tk)) for s in dividi(sel)]
            fuori.append(f"{','.join(sels)}{{{decl.strip()}}}")
        resto = re.sub(r"^\s*and\b|\band\s*$", "", re.sub(r"\band\s+and\b", "and", f"{m.group(1)} {m.group(2)}".strip())).strip()
        testo = "\n".join(fuori)
        css = css[:m.start()] + (f"@media {resto}{{\n{testo}\n}}" if resto and resto != "screen" else testo) + css[fine:]
        da = m.start()
    return css


def correggi_a_mano(path: str, src: str, tk: Token) -> str:
    """Corregge le regole a mano che in scuro non funzionerebbero mai (vedi problemi_a_mano)."""
    def css(testo: str) -> str:
        testo = re.sub(r"(body\.theme-dark)\s+\.([\w-]+)",
                       lambda m: f"{m[1]}.{m[2]}" if m[2] in tk.corpo else m[0], testo)
        return _da_prefers(testo, tk) if "prefers-color-scheme" in testo else testo
    if path.endswith(".css"):
        return css(src)
    return STYLE_RE.sub(lambda m: m.group(1) + css(m.group(2)) + m.group(3), src)


# ── colori negli attributi style ───────────────────────────────────────────────────────────────────────────────────
STYLE_ATTR_RE = re.compile(r"""\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""")
INLINE = {"TEXT": (TEXT, testo_scuro), "BG": (BG, sfondo_scuro), "BORDER": (BORDER, bordo_scuro)}


def inline_scoperti(testi: dict[str, str]) -> dict[str, dict[str, set[str]]]:
    """Colori #hex scritti inline che in scuro andrebbero ribaltati e che dark-safety.css non conosce."""
    lasciati = gen_dark_safety.EXTRA.get("lasciati", {})
    out: dict[str, dict[str, set[str]]] = {}
    for p, t in testi.items():
        if not p.endswith(".html") or ESCLUSI.search(p) or ("<html" in t.lower() and not re.search(r"<body[^>]*theme_mode", t)):
            continue
        for m in STYLE_ATTR_RE.finditer(t):
            for prop, v, _i in dichiarazioni(m.group(1) or m.group(2) or ""):
                tipo = {"color": "TEXT", "background": "BG", "background-color": "BG"}.get(prop) or (
                    "BORDER" if prop.startswith("border") else None)
                if not tipo or "gradient(" in v:
                    continue
                tab, scuro = INLINE[tipo]
                for x in re.findall(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z])", VAR_RE.sub(" ", v)):
                    x = x.lower()
                    c = leggi("#" + x)
                    if c and x not in lasciati.get(tipo, []) and not _tabella(tab, c) and (tok := scuro(c)):
                        out.setdefault(tipo, {}).setdefault(tok, set()).add(x)
    return out


def aggiungi_inline(nuovi: dict[str, dict[str, set[str]]]) -> list[str]:
    """Aggiunge i colori a dark_inline.json e rigenera dark-safety.css; restituisce i file scritti."""
    extra = gen_dark_safety.EXTRA
    for tipo, toks in nuovi.items():
        for tok, hexes in toks.items():
            voce = extra.setdefault(tipo, {}).setdefault(tok, [])
            voce[:] = sorted({*voce, *hexes})
            INLINE[tipo][0].setdefault(tok, []).extend(sorted(hexes))
    with open(gen_dark_safety.EXTRA_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(extra, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    # in un processo nuovo: l'ordine delle tabelle deve essere quello che si ottiene rileggendo il JSON
    css = os.path.join(CSS_CORE, "dark-safety.css")
    subprocess.run([sys.executable, gen_dark_safety.__file__, css], check=True, stdout=subprocess.DEVNULL)
    return [gen_dark_safety.EXTRA_PATH, css]


# ── commit in corso ────────────────────────────────────────────────────────────────────────────────────────────────
def git(*args: str, dati: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=RADICE, input=dati, capture_output=True, check=True).stdout


def leggi_indice() -> dict[str, str]:
    """Contenuto dei file HTML e CSS come sono nell'indice, cioe' come finiranno nel commit."""
    voci = []
    for r in git("ls-files", "-s", "-z", "--", "django_app/*.html", "django_app/*.css").decode("utf-8").split("\0"):
        if r and "/vendor/" not in r and "/migrations/" not in r:
            testa, nome = r.split("\t", 1)
            _modo, sha, stadio = testa.split()
            if stadio == "0":
                voci.append((nome, sha))
    grezzo = git("cat-file", "--batch", dati="".join(f"{sha}\n" for _n, sha in voci).encode())
    testi, i = {}, 0
    for nome, _sha in voci:
        fine = grezzo.index(b"\n", i)
        n = int(grezzo[i:fine].split()[-1])
        percorso = os.path.join(RADICE, nome).replace("\\", "/")
        testi[percorso] = grezzo[fine + 1:fine + 1 + n].decode("utf-8", errors="surrogateescape")
        i = fine + n + 2
    return testi


def metti_in_indice(rel: str, testo: str) -> None:
    """Scrive `testo` nell'indice del commit in corso.

    Con `git commit -- <file>` git usa un indice provvisorio e quello vero resta alla versione di prima: le differenze
    si annotano e le riporta il gancio post-commit (tools/git-hooks/post-commit).
    """
    modo, prima = git("ls-files", "-s", "--", rel).decode("utf-8").split()[:2]
    sha = git("hash-object", "-w", "--stdin", dati=testo.encode("utf-8", errors="surrogateescape")).decode().strip()
    git("update-index", "--cacheinfo", f"{modo},{sha},{rel}")
    if os.path.basename(os.environ.get("GIT_INDEX_FILE", "")).startswith("next-index-"):
        nota = os.path.join(RADICE, git("rev-parse", "--git-path", "tema-scuro-indice").decode("utf-8").strip())
        with open(nota, "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{modo} {prima} {sha} {rel}\n")


def staged(base: str) -> int:
    """Sistema il tema scuro dei file cambiati fra `base` e l'indice, nell'indice e nella cartella di lavoro."""
    nomi = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR", *([base] if base else []), "--",
               "django_app/*.html", "django_app/*.css").decode("utf-8").split("\0")
    nel_commit = {os.path.join(RADICE, n).replace("\\", "/") for n in nomi if n}
    if not nel_commit:
        return 0
    testi = leggi_indice()
    tk = prepara(testi)
    fatti = []
    for p in sorted(nel_commit & set(testi)):
        if not nel_perimetro(p, testi[p]):
            continue
        nuovo, _b = genera(p, testi[p], tk)
        if nuovo == testi[p]:
            continue
        rel = os.path.relpath(p, RADICE).replace("\\", "/")
        metti_in_indice(rel, nuovo)
        if os.path.exists(p):  # la cartella puo' avere altre modifiche non ancora aggiunte: si sistema quella, non si copia
            qui = leggi_file(p)
            sistemato, _b = genera(p, qui, tk)
            if sistemato != qui:
                scrivi_file(p, sistemato)
        fatti.append(rel)
    if (nuovi := inline_scoperti({p: testi[p] for p in nel_commit & set(testi)})):
        for f in aggiungi_inline(nuovi):
            rel = os.path.relpath(f, RADICE).replace("\\", "/")
            metti_in_indice(rel, leggi_file(f).replace("\r\n", "\n"))
            fatti.append(rel)
    if fatti:
        print(f"tema scuro: sistemati da soli {len(fatti)} file nel commit")
        for f in fatti:
            print("  " + f)
    return 0


def scrivi_file(path: str, testo: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(testo)


def prepara(testi: dict[str, str]) -> Token:
    """Token e classi del body raccolti su tutto il portale."""
    tk = Token()
    for t in testi.values():
        for m in re.finditer(r"\{% block body_class %\}(.*?)\{% endblock", t, re.S):
            tk.corpo.update(re.findall(r"[\w-]+", re.sub(r"\{[{%].*?[%}]\}", " ", m.group(1))))
    tk.corpo -= {"theme-dark"}
    for p, t in testi.items():
        if p.endswith(".css") or "<style" in t:
            tk.aggiungi(strip_comments(css_di(p, senza_gemello(t.replace("\r\n", "\n")))), app_di(p))
    tk.base = token_base()
    return tk


def main(args: list[str]) -> int:
    if "--staged" in args:
        return staged(next((a for a in args if not a.startswith("--")), ""))
    apply, check = "--apply" in args, "--check" in args
    tutti = file_del_portale()
    with ThreadPoolExecutor(8) as ex:
        testi = dict(zip(tutti, ex.map(leggi_file, tutti)))
    tk = prepara(testi)
    if "--tutti" in args:
        scelti = [p for p in tutti if nel_perimetro(p, testi[p])]
    else:
        scelti = [os.path.abspath(a).replace("\\", "/") for a in args if not a.startswith("--")]
    cambiati = 0
    errori: list[str] = []
    for p in scelti:
        vecchio = testi.get(p) or leggi_file(p)
        nuovo, blocco = genera(p, vecchio, tk)
        if apply or check:
            errori += [f"{os.path.relpath(p, RADICE)}: {e}" for e in problemi_a_mano(nuovo if apply else vecchio, tk.corpo)]
        if nuovo == vecchio:
            continue
        cambiati += 1
        if apply:
            scrivi_file(p, nuovo)
        elif check:
            errori.append(f"{os.path.relpath(p, RADICE)}: tema scuro da rigenerare")
        else:
            print(f"== {p}\n{blocco}\n")
    if (apply or check) and (nuovi := inline_scoperti({p: testi.get(p) or leggi_file(p) for p in (tutti if "--tutti" in args else scelti)})):
        if apply:
            aggiungi_inline(nuovi)
        else:
            errori += [f"colore inline senza versione scura ({tipo}): #{x}" for tipo, toks in nuovi.items()
                       for hexes in toks.values() for x in sorted(hexes)]
    print(f"file esaminati: {len(scelti)}, {'aggiornati' if apply else 'da aggiornare'}: {cambiati}")
    for e in errori:
        print("  " + e)
    if check and errori:
        print("Rimedio: python tools/gen_dark_block.py --tutti --apply")
    if check and not scelti:
        print("nessun file esaminato: controllo non valido")
        return 1
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
