"""Periodicità di aggiornamento delle nomine e abilitazioni di sicurezza, in mesi (14/12/2026).

Una sola tabella per i tipi suggeriti della pagina Qualifiche e per ``import_asr``: prima la
pagina proponeva 60 mesi per RLS e preposto, l'import 12 e 24.

- Preposto: aggiornamento almeno biennale (D.Lgs. 81/2008 art. 37 c. 7-ter, da DL 146/2021).
- RLS: aggiornamento annuale (art. 37 c. 11).
- RSPP/ASPP, addetti antincendio, carrellisti, PLE, gru: quinquennale.
- Primo soccorso: triennale (DM 388/2003).
Valori modificabili sul tipo di qualifica: questi sono solo la proposta.
"""
from __future__ import annotations

MESI_AGGIORNAMENTO = {
    "preposto": 24,
    "rls": 12,
    "rspp": 60,
    "aspp": 60,
    "primo_soccorso": 36,
    "blsd": 36,
    "antincendio": 60,
    "carrellista": 60,
    "ple": 60,
    "funi_carroponti": 60,
    "pes_pav": 60,
    "anticaduta": 60,
}
