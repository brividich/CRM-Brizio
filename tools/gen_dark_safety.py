"""Genera django_app/core/static/core/css/dark-safety.css: rete di sicurezza del tema scuro
per i colori scritti INLINE (style="...") nei template.

Uso: python tools/gen_dark_safety.py django_app/core/static/core/css/dark-safety.css
Le stesse mappe sono usate da tools/gen_dark_block.py per i <style> di pagina.
"""
import json
import os
import sys

# testo scuro -> token del tema / tinta chiara
TEXT = {
    "var(--text)": ["0b1b2e", "10233f", "0f172a", "0c2545", "1e293b", "182232", "1c2b42", "334155", "374151", "1a202c", "111827", "244973", "1e2333", "0f2338",
                    "0b1220", "1f2937", "263238", "2d3748", "000", "000000", "111", "222", "333", "1a1a1a"],
    "var(--text-mid)": ["52627a", "3a4a63", "475569", "4a5568", "4b5563", "5b6b82", "6b7280", "1e3a5f", "555", "666", "444"],
    "var(--text-light)": ["6b7a90", "7a8ca6", "8794a8", "5a6580", "64748b", "7c8aa2", "92a0b5", "718096", "777", "888"],
    # semantici: scuri in chiaro -> chiari in scuro
    "#fca5a5": ["c0392b", "ef4444", "a02e2e", "cf3a3a", "b5564f", "7a4a4a", "b42318", "9f1239", "991b1b", "b91c1c", "c53030", "7f1d1d", "a94442", "dc2626", "b53d3d"],
    "#fdba74": ["713f12", "9a3412", "c2410c", "ea580c", "7c2d12"],
    "#fcd34d": ["a97114", "8a5a12", "8a6a3a", "d97706", "92400e", "b45309", "a86a14", "854d0e", "78350f", "a16207"],
    "#93c5fd": ["1565a8", "3b82f6", "155e75", "0e7490", "0f6cbd", "1f64d8", "4d6890", "334e77", "6c84a6", "1a6fc4", "1d4ed8", "1e40af", "0369a1", "1665a3", "2563eb", "1e3a8a", "075985", "0c4a6e", "1f87cd", "002b5c", "2f5f89", "1f5fb3", "1f5c91"],
    "#86efac": ["059669", "22a35a", "4b7a5c", "1f7a52", "1f9d63", "166534", "15803d", "065f46", "0f766e", "16a34a", "14532d", "047857", "115e59"],
    "#c4b5fd": ["3730a3", "6b21a8", "7c3aed", "5b21b6", "6d28d9", "7e22ce", "4c1d95"],
}
# sfondi chiari -> superficie scura / tinta traslucida
BG = {
    "var(--surface)": ["fafbfc", "fbfcfe", "fafff7", "fff", "ffffff", "fafafa"],
    "var(--surface-alt,#1b2738)": ["f6f9fc", "e8edf3", "e8f3fb", "f5f9ff", "ededf1", "f6f9fd", "f6f8fc", "fdf3f3", "f8fafc", "f1f5f9", "f9fafb", "f3f4f6", "eef2f7", "eef3f8", "eef1f6", "e2e8f0", "f5f7fa", "f4f6f8", "f8fbff", "fbfdff", "f6f8fb", "f5f7fb", "f7f9fc", "f9fbfd", "f5f5f5", "f0f3f7"],
    "rgba(229,62,62,.16)": ["fbeaea", "fbe3e3", "fee2e2", "fef2f2", "fff5f5", "fecaca", "fde2e2"],
    "rgba(214,158,46,.16)": ["fffaf0", "fffde7", "fffff0", "fef3c7", "fffbeb", "fff7ed", "ffedd5", "fdf1de", "fff1e3", "fff5ec", "fef9c3", "fef08a", "fed7aa", "fef4d0", "f8f0e2"],
    "rgba(59,130,246,.18)": ["f0f9ff", "ebf8ff", "dbeafe", "eff6ff", "e0f2fe", "e4f1fb", "e0f7ff", "bfdbfe", "dfedfe", "ecfeff", "cffafe"],
    "rgba(56,161,105,.18)": ["e4f5ec", "ccfbf1", "f0fff4", "dcfce7", "d1fae5", "f0fdf4", "f0fdfa", "ecfdf5", "bbf7d0", "daf8e5"],
    "rgba(139,92,246,.2)": ["ede9fe", "f5f3ff", "ddd6fe", "e0e7ff", "eef2ff"],
}
# variabili fittizie usate inline (non esistono in theme.css: resta sempre la riserva chiara)
FAKE_VARS = ["var(--bg-alt", "var(--bg-card", "var(--bg-hover", "var(--surface-2"]
# bordi chiari -> bordo del tema
BORDER = {
    "var(--border)": ["e2e8f0", "e5e7eb", "d7e0ea", "cbd5e1", "dde3ea", "e6ebf1", "eef2f7", "f1f5f9", "ddd", "ccc", "eee", "d1d5db", "d8e1ec", "d1d9e3",
                      "eef3f8", "e6ecf3", "dbeafe", "dbe1ea", "f8fafc", "e8edf4", "dbe3f0", "e6eaf0", "e6ecf4", "e6eef7", "dce7f3", "dde8f5", "d1d9e6"],
    "rgba(229,62,62,.42)": ["fca5a5", "fecaca", "f1c9c9"],
    "rgba(214,158,46,.42)": ["fcd34d", "fde68a", "fed7aa", "f3d9a8", "fdba74"],
    "rgba(56,161,105,.42)": ["86efac", "a7f3d0", "bbf7d0", "bbe6c8", "d1fae5", "6ee7b7", "99f6e4"],
    "rgba(59,130,246,.42)": ["bfdbfe", "c7d2fe", "bae6fd"],
    "rgba(139,92,246,.42)": ["ddd6fe"],
}

# colori inline comparsi dopo: li aggiunge da solo gen_dark_block.py (--apply e gancio del commit).
# "lasciati" = colori che in scuro devono restare com'e' (campioni, anteprime, segnali), decisi a mano.
EXTRA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dark_inline.json")
with open(EXTRA_PATH, encoding="utf-8") as _f:
    EXTRA = json.load(_f)
for _nome, _tab in (("TEXT", TEXT), ("BG", BG), ("BORDER", BORDER)):
    for _tok, _hexes in EXTRA.get(_nome, {}).items():
        _tab.setdefault(_tok, []).extend(_hexes)

HEADER = """/* Rete di sicurezza del tema scuro per gli stili INLINE (style="...") nei template.
   Un colore scritto nell'attributo style vince su qualsiasi regola di classe: l'unico modo per
   ribaltarlo in tema scuro senza toccare centinaia di template e' intercettarlo con un selettore
   di attributo e !important. Vale SOLO sotto body.theme-dark: il tema chiaro resta identico.
   Nuovo codice: non scrivere colori inline, usare i token (--text, --text-mid, --surface...).
   Generato da tools/gen_dark_safety.py: modificare la mappa li', non questo file a mano. */
"""


def _rgb(h):
    """#0f172a -> 'rgb(15, 23, 42)': cosi' il browser riscrive l'attributo style quando lo tocca JavaScript."""
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return "rgb(%d, %d, %d)" % tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def attr_sels(prop, hexes):
    """Selettori di attributo per una proprieta' ("" = qualsiasi) e un elenco di colori, forme #hex e rgb()."""
    out = []
    for h in hexes:
        out += [f'[style*="{prop}:#{h}" i]', f'[style*="{prop}: #{h}" i]', f'[style*="{prop}: {_rgb(h)}"]']
    return ",".join(dict.fromkeys(out))


def main(out_path):
    # sfondi inline che la sezione 2 sa ribaltare: solo su questi (o senza sfondo inline) il testo va ribaltato;
    # su uno sfondo colorato che resta com'e' (giallo, verde...) il testo scuro era giusto e deve restare
    mapped_bg = attr_sels("", [h for hh in BG.values() for h in hh]) + "," + ",".join(f'[style*="{v}" i]' for v in (*FAKE_VARS, "background:none", "background: none", "background:transparent", "background: transparent"))
    lines = [HEADER, "/* 1. Testo scuro -> token del tema: se l'elemento non ha uno sfondo inline, oppure ha uno sfondo che la",
             "   sezione 2 ribalta. Il testo chiaro inline (es. #fff su bottoni colorati) non viene toccato. */"]
    for tok, hexes in TEXT.items():
        text_sels = attr_sels("color", hexes)
        lines.append(f'body.theme-dark :is({text_sels}):not([style*="background" i]),\n'
                     f'body.theme-dark :is({mapped_bg}):is({text_sels}){{color:{tok}!important}}')
    lines.append("/* 1b. Il blu del marchio come testo: in scuro --primary e' tarato per fare da sfondo al bianco. */")
    blu = ",".join(f'[style*="color:{sp}var({v}"]' for v in ("--primary", "--fmd-navy", "--hub-color-navy", "--i-navy", "--sw-primary") for sp in ("", " "))
    lines.append(f'body.theme-dark :is({blu})'
                 ':not([style*="background" i]):not([style*="border-color" i]){color:#93c5fd!important}')
    lines.append('body.theme-dark :is([style*="color:var(--danger" i],[style*="color: var(--danger" i]):not([style*="-color:var(--danger" i]){color:#fca5a5!important}')
    lines.append("")
    lines.append("/* 2. Sfondi chiari -> superficie del tema o tinta semantica traslucida. Prima i neutri (#fff), poi le tinte")
    lines.append("   (#fff7ed...): il selettore e' per sottostringa e a pari specificita' vince l'ultima regola. */")
    for tok, hexes in BG.items():
        lines.append(f'body.theme-dark :is({attr_sels("background", hexes)},{attr_sels("background-color", hexes)})'
                     f"{{background-color:{tok}!important;background-image:none!important}}")
    lines.append("")
    lines.append("/* 2b. Variabili inesistenti con riserva chiara (var(--bg-alt,#f5f5f5) ecc.): non sono in theme.css, vince sempre la riserva. */")
    lines.append(",".join(f'body.theme-dark [style*="{v}" i]' for v in FAKE_VARS)
                 + "{background-color:var(--surface-alt,#1b2738)!important;background-image:none!important}")
    lines.append("")
    lines.append("/* 3. Bordi chiari -> bordo del tema, o bordo della stessa tinta. Restano fuori gli elementi con un filo colorato")
    lines.append("   a sinistra o in alto oltre al bordo: li' il colore e' un segnale e va lasciato (gli altri tre lati si convertono comunque). */")
    for tok, hexes in BORDER.items():
        solid = ",".join(f'[style*="{st} #{h}" i],[style*="{st} {_rgb(h)}"]' for h in hexes for st in ("solid", "dashed"))
        lines.append(f'body.theme-dark :is({solid},{attr_sels("border-color", hexes)})'
                     f':not([style*="border-left"]):not([style*="border-top"][style*="border:"]){{border-color:{tok}!important}}')
        intero = ",".join(f'[style*="border:{sp}1px solid #{h}" i]' for h in hexes for sp in ("", " "))
        lines.append(f'body.theme-dark :is({intero})[style*="border-left"]'
                     f'{{border-top-color:{tok}!important;border-right-color:{tok}!important;border-bottom-color:{tok}!important}}')
    css = "\n".join(lines) + "\n"
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(css)
    print("scritto", out_path, len(css), "byte")


if __name__ == "__main__":
    main(sys.argv[1])
