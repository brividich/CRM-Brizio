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
    "pomeriggio": ("14:00", "18:00"),
}
SHORTCUT_CUSTOM = "custom"

# Orari proposti in «Certifica presenza» (nuova richiesta e pagina admin). Ogni
# orario ha le sue pause pranzo (inizio, fine): un clic compila le due righe
# «Prima della pausa pranzo» / «Dopo la pausa pranzo», che restano modificabili.
# Mezzo turno: i due pezzi di ogni variante (prima e dopo la pausa), una riga sola.
PRESENZA_PRESET = (
    {"nome": "Turno 8h mattina", "icona": "alba", "entrata": "06:00", "uscita": "14:00",
     "pause": (("12:00", "12:30"), ("12:30", "13:00"))},
    {"nome": "Turno 8h pomeriggio", "icona": "sera", "entrata": "14:00", "uscita": "22:00",
     "pause": (("19:00", "19:30"), ("19:30", "20:00"))},
    {"nome": "Turno normale", "icona": "giorno", "entrata": "08:00", "uscita": "17:00",
     "pause": (("12:00", "13:00"), ("13:00", "14:00"))},
    {"nome": "Turno normale 2", "icona": "giorno", "entrata": "09:00", "uscita": "18:00",
     "pause": (("13:00", "14:00"),)},
    {"nome": "Giornata lunga", "icona": "giorno", "entrata": "08:00", "uscita": "18:00",
     "pause": (("12:00", "14:00"),)},
)

# Limite Permesso (stesso giorno). "0.30h" = 30 minuti (vedi spec). Nessun tetto
# di ore: c'è chi ha turni lunghi o pause ampie (es. 8-18), basta il giorno.
PERMESSO_MIN_MINUTES = 30

# Se l'ora di fine non e' successiva a quella di inizio, la fine viene
# riallineata a inizio + questo scarto, sullo STESSO giorno dell'inizio.
AUTO_FINE_MINUTI = 30

# Motivazioni proposte nella richiesta e nei contatori HR. Fino al 29/12/2026 si leggevano
# dalla lista SharePoint: i testi sono gli stessi, refusi compresi, perché lo storico e i
# contatori confrontano la motivazione per testo.
MOTIVAZIONI_ASSENZA = (
    "Personale",
    "Visita medica",
    "Donazione sangue",
    "Per malattia",
    "Congedo parentale",
    "Traffico",
    "Altro",
    "Legge . n. 104/1992",
    "Assemblea sindacale",
    "Allattamento",
    "Congedo matrimoniale",
    "Maternità'",
    "Maternità padre",
    "Permesso sindacale",
    "Permesso eventi straordinari",
    "Flessibilità",
    "Permesso elettorale",
)
