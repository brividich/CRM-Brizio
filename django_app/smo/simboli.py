"""Simboli tecnici delle SMO (quote, tolleranze geometriche ISO 1101, finiture).

Usati in tre punti: nel prompt della lettura con l'AI (``lettura_ai.PROMPT``), nella pulizia delle proposte
(``normalizza``: le varianti del diametro diventano Ø) e nella barra «Simboli» del modulo «Trascrivi». Il PDF della SMO
li stampa con un font che li contiene (``pdf.py``): Helvetica ha solo Ø ± °.
"""
from __future__ import annotations

import re

# (simbolo, nome) nell'ordine della barra «Simboli».
SIMBOLI = (
    ("Ø", "diametro"), ("±", "più o meno"), ("°", "gradi"), ("R", "raggio"),
    ("⊥", "perpendicolarità"), ("∥", "parallelismo"), ("∠", "inclinazione"), ("⌖", "posizione"),
    ("◎", "concentricità / coassialità"), ("⌯", "simmetria"), ("⏥", "planarità"), ("○", "circolarità"),
    ("⌭", "cilindricità"), ("⌒", "profilo di una linea"), ("⌓", "profilo di una superficie"),
    ("↗", "oscillazione circolare"), ("⌰", "oscillazione totale"), ("—", "rettilineità"),
    ("√", "rugosità"), ("⌴", "lamatura"), ("⌵", "svasatura"), ("↧", "profondità"),
)

# Come il diametro viene scritto (a mano o dal modello): tutto diventa Ø, il simbolo del disegno.
_DIAMETRO = re.compile(r"[⌀∅φΦϕ]")
# «+/-» e «+-» davanti a un numero: ±.
_PIU_MENO = re.compile(r"\+\s*/?\s*-(?=\s*\d)")


def normalizza(testo: str) -> str:
    if not testo:
        return testo
    return _PIU_MENO.sub("±", _DIAMETRO.sub("Ø", testo))


def per_prompt() -> str:
    return ", ".join(f"{s} {n}" for s, n in SIMBOLI if s not in ("R", "—"))
