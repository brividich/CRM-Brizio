"""Scarto degli orologi delle fonti (ISO 27001 A.8.17): ora di ricezione meno ora dell'evento.

- **Syslog**: ogni messaggio con l'ora porta il suo scarto (``raccoglitore._classifica``).
- **Server Windows letti in tempo reale** (fonti «Server Windows»): per ogni lettura di un registro si prende
  lo scarto più piccolo tra gli eventi letti (l'evento più recente, arrivato da pochi secondi), poi la
  **mediana** delle ultime :data:`LETTURE_MEDIANA` letture. Una lettura con soli eventi vecchi (recupero dopo
  un fermo) ha scarto grande: oltre :data:`SCARTO_MASSIMO_S` non è una misura dell'orologio e si scarta.
- **Esclusi**: PC del dominio (letti ogni 10 minuti, in differita) ed eventi inoltrati (WEF li consegna a lotti).

Tutte le pagine leggono lo scarto da ``FonteLog.scarto_orologio_s`` e la soglia da qui.
"""
from __future__ import annotations

import statistics
from collections import deque

SOGLIA_S = 60  # PROGETTO R14: oltre questo scarto l'orologio della fonte va sistemato (NTP)
LETTURE_MEDIANA = 15
SCARTO_MASSIMO_S = 6 * 3600


def sfasato(secondi) -> bool:
    return secondi is not None and abs(int(secondi)) > SOGLIA_S


def scarto_lettura(eventi, ricevuto) -> int | None:
    """Lo scarto di una lettura: ricezione meno l'ora dell'evento più recente, in secondi (None se non misurabile)."""
    from . import regole

    scarti = []
    for d in eventi or ():
        quando = regole.quando_windows(d)
        if quando is not None:
            scarti.append((ricevuto - quando).total_seconds())
    if not scarti:
        return None
    # l'evento più vicino alla lettura: in valore assoluto, così un orologio avanti (scarto negativo) resta visibile
    piu_vicino = min(scarti, key=abs)
    if abs(piu_vicino) > SCARTO_MASSIMO_S:
        return None
    return int(round(piu_vicino))


class Misure:
    """Le ultime letture per fonte e la loro mediana (in memoria nel raccoglitore)."""

    def __init__(self, quante: int = LETTURE_MEDIANA):
        self.quante = quante
        self._letture: dict[int, deque] = {}

    def aggiungi(self, fonte_id: int, scarto: int | None) -> int | None:
        """Aggiunge la misura di una lettura e torna la mediana aggiornata (None se non c'è ancora una misura)."""
        coda = self._letture.setdefault(fonte_id, deque(maxlen=self.quante))
        if scarto is not None:
            coda.append(scarto)
        return mediana(coda)


def mediana(valori) -> int | None:
    valori = list(valori)
    return int(round(statistics.median(valori))) if valori else None


def tabella() -> list[dict]:
    """Fonti attive con lo scarto misurato, dalla più sfasata (pagine Fonti e Conformità)."""
    from .models import FonteLog

    righe = []
    for f in FonteLog.objects.filter(attiva=True, scarto_orologio_s__isnull=False).order_by("nome"):
        righe.append({"fonte": f, "secondi": f.scarto_orologio_s, "misurato_il": f.scarto_orologio_il,
                      "sfasato": sfasato(f.scarto_orologio_s),
                      "come": "mediana delle letture" if f.tipo == FonteLog.TIPO_WINDOWS else "ultimo messaggio"})
    return sorted(righe, key=lambda r: -abs(r["secondi"]))
