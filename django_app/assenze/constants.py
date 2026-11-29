from __future__ import annotations


TIPI_ASSENZA_UI = (
    "Ferie",
    "Permesso",
    "Malattia",
    "Flessibilit\u00e0",
    "Certifica presenza",
    "Altro",
)

TIPI_ASSENZA_STORAGE = (
    "Ferie",
    "Permesso",
    "Malattia",
    "Flessibilit\u00e0",
    "Certifica presenza",
    "Altro",
)

# Preset "durata rapida": (ora_inizio, ora_fine) sullo STESSO giorno.
SHORTCUT_PRESETS = {
    "mattina": ("06:00", "14:00"),
    "sera":    ("14:00", "22:00"),
    "normale": ("08:00", "17:00"),
    "lunga":   ("08:00", "18:00"),
    "mezza1":  ("08:00", "12:00"),
    "mezza2":  ("13:00", "17:00"),
}
SHORTCUT_CUSTOM = "custom"

# Orari proposti in «Certifica presenza» (nuova richiesta e pagina admin): un
# clic compila entrata e uscita, che restano modificabili a mano.
PRESENZA_PRESET = (
    {"entrata": "06:00", "uscita": "14:00", "nome": "Primo turno", "icona": "alba"},
    {"entrata": "14:00", "uscita": "22:00", "nome": "Secondo turno", "icona": "sera"},
    {"entrata": "08:00", "uscita": "17:00", "nome": "Giornata", "icona": "giorno"},
    {"entrata": "09:00", "uscita": "18:00", "nome": "Giornata", "icona": "giorno"},
)

# Limite Permesso (stesso giorno). "0.30h" = 30 minuti (vedi spec). Nessun tetto
# di ore: c'è chi ha turni lunghi o pause ampie (es. 8-18), basta il giorno.
PERMESSO_MIN_MINUTES = 30

# Se l'ora di fine non e' successiva a quella di inizio, la fine viene
# riallineata a inizio + questo scarto, sullo STESSO giorno dell'inizio.
AUTO_FINE_MINUTI = 30
