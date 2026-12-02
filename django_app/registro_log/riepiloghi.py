"""Riepiloghi mensili dall'archivio sigillato (Garante §4.4, verifica annuale degli amministratori).

Il catalogo (``EventoRegistro``) si può alleggerire: una verifica annuale calcolata da lì sottostimerebbe.
Qui ogni mese chiuso viene riletto **dall'archivio** (i file del giorno: storico e flussi di dati), con le stesse regole del
catalogo (``Raccoglitore._indice``: stesse categorie, stesso accorpamento dei doppioni), e salvato in
:class:`~registro_log.models.RiepilogoMese`. La verifica annuale (``report.riepilogo``) somma i riepiloghi.

- :func:`calcola_mancanti` (task ``registro_log_riepiloghi``, ogni notte): i mesi chiusi senza riepilogo,
  al massimo :data:`MESI_PER_GIRO` per volta (i mesi passati si ricostruiscono così, un poco per notte);
- comando ``manage.py registro_log_riepiloghi`` per ricostruire tutto o un mese, anche con ``--forza``.

Un mese è chiuso quando il suo ultimo giorno è passato e nessun suo file è ancora aperto (non sigillato).
"""
from __future__ import annotations

import calendar
import hashlib
import json
import logging
from collections import Counter, defaultdict
from datetime import date

from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

MESI_PER_GIRO = 2
SISTEMI_PER_ACCOUNT = 20
MODIFICHE_PER_MESE = 300
CATEGORIE_ACCESSO = ("accesso", "accesso_privilegiato")
CATEGORIE_CRITICHE = ("gruppo_privilegiato", "audit_modificato", "registro_cancellato")


def nome_breve(account: str) -> str:
    return (account or "").split("\\")[-1].split("@")[0].lower()


def giorni_del_mese(anno: int, mese: int) -> list[date]:
    return [date(anno, mese, g) for g in range(1, calendar.monthrange(anno, mese)[1] + 1)]


def mese_chiuso(anno: int, mese: int, oggi: date | None = None) -> bool:
    from . import archivio

    oggi = oggi or timezone.localdate()
    giorni = giorni_del_mese(anno, mese)
    if giorni[-1] >= oggi:
        return False
    from .flussi import TUTTI

    # .jsonl = giorno non ancora sigillato (in qualunque flusso)
    return not any(archivio.percorso(g, flusso=f).exists() for g in giorni for f in TUTTI)


def _classificatore():
    """Un raccoglitore non avviato, solo per le regole del catalogo (nessun file aperto, nessun filo)."""
    from .models import FonteLog, Impostazioni
    from .raccoglitore import Raccoglitore, privilegiati

    r = Raccoglitore(coda_max=1)
    r.imp = Impostazioni.corrente()
    r.fonti = {f.pk: f for f in FonteLog.objects.all()}
    r.cartelle = {pk: f.lista_cartelle() for pk, f in r.fonti.items() if f.cartelle_file}
    r.raccoglitori = r.imp.lista_raccoglitori()
    r.privilegiati = privilegiati()
    return r


def _vuoto() -> dict:
    return {"accessi": 0, "fuori_orario": 0, "falliti": 0, "modifiche": 0, "sistemi": Counter()}


def aggiungi(per_account: dict, ev) -> None:
    """Somma un evento classificato (``EventoRegistro``, salvato o no) nei contatori per account."""
    from .report import MODIFICHE_SENSIBILI

    if not ev.account or ev.categoria not in CATEGORIE_ACCESSO + ("accesso_fallito",) + MODIFICHE_SENSIBILI:
        return
    a = per_account[nome_breve(ev.account)]
    if ev.categoria in CATEGORIE_ACCESSO:
        a["accessi"] += 1
        a["fuori_orario"] += 1 if ev.fuori_orario else 0
        a["sistemi"][ev.host or "?"] += 1
    elif ev.categoria == "accesso_fallito":
        a["falliti"] += 1
    else:
        a["modifiche"] += 1


def _impronta(dati: dict) -> str:
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def calcola_mese(anno: int, mese: int):
    """Rilegge i file del mese dall'archivio e salva (o rifà) il :class:`RiepilogoMese`."""
    from . import archivio, regole
    from .flussi import CONSULTAZIONI
    from .models import RiepilogoMese, SigilloGiorno

    r = _classificatore()
    sigilli: dict = defaultdict(dict)
    for s in SigilloGiorno.objects.filter(giorno__year=anno, giorno__month=mese).exclude(flusso=CONSULTAZIONI):
        sigilli[s.giorno][s.flusso] = s
    per_account: dict = defaultdict(_vuoto)
    modifiche: list[dict] = []
    letti, senza_file, righe, eventi = 0, [], 0, 0
    for giorno in giorni_del_mese(anno, mese):
        # Storico «tutto» e flussi di dati del giorno (le consultazioni non sono attività degli amministratori).
        aperti = archivio.file_del_giorno(giorno, escludi=(CONSULTAZIONI,))
        presenti = {f for f, _fh in aperti}
        if any(s.righe and fl not in presenti for fl, s in sigilli.get(giorno, {}).items()):
            senza_file.append(giorno.isoformat())
        if not aperti:
            continue
        letti += 1
        r._dedup = {}
        for flusso, fh in aperti:
            with fh:
                for testo in fh:
                    try:
                        riga = json.loads(testo)
                        dati, fonte = riga.get("d") or {}, r.fonti.get(riga.get("f"))
                        ricevuto = parse_datetime(riga.get("r") or "") or timezone.now()
                        righe += 1
                        ev = r._indice(fonte, dati, giorno, int(riga.get("n") or 0), ricevuto, flusso)
                    except Exception:  # noqa: BLE001 - una riga illeggibile non ferma il riepilogo
                        continue
                    if ev is None:
                        continue
                    eventi += 1
                    aggiungi(per_account, ev)
                    if ev.categoria in CATEGORIE_CRITICHE and len(modifiche) < MODIFICHE_PER_MESE:
                        modifiche.append({"quando": ev.quando.isoformat(), "host": ev.host or ev.fonte_nome,
                                          "descrizione": ev.descrizione, "account": ev.account, "categoria": ev.categoria})
    conti = {acc: {**{k: v for k, v in x.items() if k != "sistemi"},
                   "sistemi": dict(x["sistemi"].most_common(SISTEMI_PER_ACCOUNT))}
             for acc, x in sorted(per_account.items())}
    dati = {"anno": anno, "mese": mese, "giorni_letti": letti, "giorni_senza_file": senza_file, "righe_lette": righe,
            "eventi": eventi, "per_account": conti, "modifiche": modifiche, "versione_regole": regole.VERSIONE_REGOLE}
    obj, _ = RiepilogoMese.objects.update_or_create(anno=anno, mese=mese, defaults={
        **{k: v for k, v in dati.items() if k not in ("anno", "mese")},
        "calcolato_il": timezone.now(), "impronta": _impronta(dati)})
    logger.info("Registro accessi: riepilogo %02d/%s, %s giorni letti, %s eventi.", mese, anno, letti, eventi)
    return obj


def _primo_giorno() -> date | None:
    from . import archivio
    from .models import SigilloGiorno

    primi = [g for g in (SigilloGiorno.objects.order_by("giorno").values_list("giorno", flat=True).first(),
                         min(archivio._giorni_su_disco(), default=None)) if g]
    return min(primi) if primi else None


def mesi_chiusi(oggi: date | None = None) -> list[tuple[int, int]]:
    """Tutti i mesi dal primo giorno d'archivio all'ultimo mese chiuso."""
    oggi = oggi or timezone.localdate()
    primo = _primo_giorno()
    if primo is None:
        return []
    out, a, m = [], primo.year, primo.month
    while (a, m) < (oggi.year, oggi.month):
        if mese_chiuso(a, m, oggi):
            out.append((a, m))
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def calcola_mancanti(massimo: int | None = MESI_PER_GIRO, oggi: date | None = None) -> dict:
    from .models import RiepilogoMese

    fatti = set(RiepilogoMese.objects.values_list("anno", "mese"))
    mancanti = [x for x in mesi_chiusi(oggi) if x not in fatti]
    calcolati = []
    for anno, mese in mancanti[:massimo] if massimo else mancanti:
        calcola_mese(anno, mese)
        calcolati.append(f"{mese:02d}/{anno}")
    return {"calcolati": calcolati, "ancora_mancanti": max(0, len(mancanti) - len(calcolati))}

