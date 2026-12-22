"""Archivi del Registro accessi: una griglia per tipo di evento, come in un raccoglitore di log.

Due modi di leggere lo stesso archivio:

- **puliti** (di partenza): gli eventi significativi del catalogo (``EventoRegistro``), veloci anche su un anno;
- **tutto**: le righe originali di **un giorno**, lette dal file sigillato. Il file si scorre dall'inizio con un
  tempo massimo per pagina: se finisce, la pagina lo dice e «Continua» riparte dalla riga dopo.

File, stampe e USB sono archivi **riservati**: qui si vede solo quanti eventi ci sono nel periodo, mai di chi. Per
aprirli serve un'indagine motivata. Il flusso ``riservati`` non si apre mai da qui e le righe dello stesso tipo rimaste
nello storico (prima dei flussi) sono scartate una per una.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db.models import Count, Max, Min, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import archivio, consulta, file_ads, flussi, regole, sezioni

RIGHE_TUTTO = 200  # righe per pagina in «Mostra tutto»
SECONDI_TUTTO = 12  # tempo massimo di ricerca nel file per una pagina
SECONDI_EXPORT = 45
LIMITE_EXPORT_TUTTO = 20000

SQL_ID = (18453, 18454, 18456, 33205)
_FLUSSI_WINDOWS = (flussi.TUTTO, flussi.ADS, flussi.ACCESSI)


@dataclass(frozen=True)
class Archivio:
    codice: str
    etichetta: str
    testo: str
    ids: tuple = ()  # Event ID di Windows che ne fanno parte (per «Mostra tutto»)
    esito: str = ""  # «ok» / «ko»: solo le righe con quell'esito
    flussi: tuple = _FLUSSI_WINDOWS
    chiave: str = ""  # le righe che contengono questo campo (syslog «raw», Microsoft 365 «m365»)
    contiene: str = ""
    riservato: str = ""  # vista dell'indagine: file | stampe | usb


ARCHIVI: dict[str, Archivio] = {a.codice: a for a in (
    Archivio("accessi", "Accessi", "Entrate e uscite da PC, server e dominio",
             ids=(4624, 4634, 4647, 4672, 4768, 4769, 4776), esito="ok"),
    Archivio("falliti", "Accessi falliti", "Tentativi non riusciti e account bloccati",
             ids=(4625, 4740, 4768, 4769, 4771, 4776), esito="ko"),
    Archivio("amministratori", "Amministratori", "Tutto ciò che fanno gli account con privilegi", flussi=(flussi.ADS,)),
    Archivio("account", "Account e gruppi", "Creazioni, modifiche, gruppi, criteri del dominio",
             ids=(4648, *range(4720, 4727), *range(4728, 4734), 4738, 4739, 4756, 4757, 4767, 5136, 5137, 5141)),
    Archivio("sistema", "Sistema e servizi", "Avvii, servizi installati, registri cancellati, orologio",
             ids=(104, 1102, 4616, 4697, 4698, 4719, 6005, 6006, 6008, 7045)),
    Archivio("share", "Cartelle negate", "Accessi negati alle cartelle condivise", ids=(5145,)),
    Archivio("sql", "SQL Server", "Accessi e controlli dei database", ids=SQL_ID),
    Archivio("firewall", "Firewall e VPN", "Minacce, tunnel e collegamenti del Firebox",
             flussi=(flussi.TUTTO, flussi.ADS, flussi.ACCESSI, flussi.APPARATI), chiave="raw", contiene="msg_id="),
    Archivio("apparati", "Syslog", "Apparati di rete, server fisici, NAS, ESXi",
             flussi=(flussi.TUTTO, flussi.ADS, flussi.ACCESSI, flussi.APPARATI), chiave="raw"),
    Archivio("m365", "Microsoft 365", "Accessi e operazioni nel cloud", chiave="m365"),
    Archivio("file", "File", "File aperti, modificati, eliminati", riservato="file"),
    Archivio("stampe", "Stampe", "Documenti stampati", riservato="stampe"),
    Archivio("usb", "USB", "Chiavette collegate e file copiati", riservato="usb"),
)}
GRUPPI = (("evento", "Uno per riga"), ("account", "Per persona"), ("host", "Per sistema"), ("ip_origine", "Per provenienza"),
          ("categoria", "Per tipo di evento"))


# ── Eventi puliti (catalogo) ─────────────────────────────────────────────────


@dataclass
class Periodo:
    dal: date
    al: date
    giorni: str = ""  # il periodo pronto scelto, vuoto con le date a mano

    @property
    def testo(self) -> str:
        if self.giorni:
            return dict(consulta.PERIODI)[self.giorni].lower()
        return f"dal {self.dal:%d/%m/%Y} al {self.al:%d/%m/%Y}"

    def filtra(self, qs):
        if self.giorni:
            return qs.filter(quando__gte=timezone.now() - timedelta(days=int(self.giorni)))
        inizio = timezone.make_aware(datetime.combine(self.dal, datetime.min.time()))
        fine = timezone.make_aware(datetime.combine(self.al + timedelta(days=1), datetime.min.time()))
        return qs.filter(quando__gte=inizio, quando__lt=fine)


def data_da(valore) -> date | None:
    try:
        return date.fromisoformat(str(valore or "").strip()[:10])
    except ValueError:
        return None


def periodo_da(get) -> Periodo:
    """``giorni=`` (periodo pronto) oppure ``dal=``/``al=``; di partenza 7 giorni."""
    oggi = timezone.localdate()
    dal, al = data_da(get.get("dal")), data_da(get.get("al"))
    if get.get("giorni") == "date" and (dal or al):
        dal, al = dal or al, al or oggi
        return Periodo(min(dal, al), max(dal, al))
    giorni = get.get("giorni") if get.get("giorni") in dict(consulta.PERIODI) else "7"
    return Periodo(oggi - timedelta(days=int(giorni)), oggi, giorni)


def _filtra(qs, a: Archivio):
    return qs.filter(event_id__in=SQL_ID) if a.codice == "sql" else sezioni.filtra(qs, a.codice)


def base(f: consulta.Filtri, p: Periodo):
    """Gli eventi puliti del periodo con i filtri della pagina, senza file/stampe/USB e senza i silenziati."""
    from . import silenzi
    from .models import EventoRegistro

    qs = p.filtra(EventoRegistro.objects.exclude(categoria__in=regole.CATEGORIE_RISERVATE))
    if not f.silenziati:
        qs = silenzi.escludi(qs, silenzi.regole_in_vigore())
    return consulta.applica(qs, f, con_sezione=False)


def eventi(a: Archivio, f: consulta.Filtri, p: Periodo):
    return _filtra(base(f, p), a)


def riservati(a: Archivio, p: Periodo) -> int:
    """Quanti eventi riservati nel periodo: solo il numero, mai con i filtri per persona o testo."""
    from .models import EventoRegistro

    return p.filtra(EventoRegistro.objects.filter(categoria__in=file_ads.GRUPPI_RISERVATI[a.riservato][1])).count()


def elenco(f: consulta.Filtri, p: Periodo, *, con_numeri: bool = True) -> list[dict]:
    """Gli archivi col numero di eventi: con i filtri della pagina, tranne i riservati (solo il periodo).

    Senza numeri in «Mostra tutto»: sarebbero quelli puliti di un altro periodo, accanto alle righe di un giorno.
    """
    if not con_numeri:
        return [{"a": a, "n": None} for a in ARCHIVI.values()]
    qs = base(f, p)
    return [{"a": a, "n": riservati(a, p) if a.riservato else _filtra(qs, a).count()} for a in ARCHIVI.values()]


def raggruppa(qs, campo: str):
    return (qs.values(campo).annotate(n=Count("id"), primo=Min("quando"), ultimo=Max("quando"),
                                      falliti=Count("id", filter=Q(esito="ko")))
            .order_by("-n", campo))


def descrizione(a: Archivio, f: consulta.Filtri, p: Periodo) -> str:
    parti = [f"Archivio: {a.etichetta}", f"Periodo: {p.testo}"]
    if f.esito:
        parti.append(f"Esito: {dict(consulta.ESITI)[f.esito].lower()}")
    if f.categoria:
        parti.append(f"Tipo di evento: {regole.CATEGORIE[f.categoria][0]}")
    if f.fonte:
        from .models import FonteLog

        parti.append(f"Fonte: {FonteLog.objects.filter(pk=int(f.fonte)).values_list('nome', flat=True).first() or f.fonte}")
    if f.chi:
        parti.append(f"{consulta.TIPI_CHI.get(f.tipo_chi, 'Persona')}: {f.chi}")
    if f.testo:
        parti.append(f"Testo cercato: {f.testo}")
    if f.account:
        parti.append(f"Account: {f.account}")
    if f.host:
        parti.append(f"Sistema: {f.host}")
    parti.append("silenziati compresi" if f.silenziati else "senza gli eventi silenziati")
    return " · ".join(parti)


# ── Mostra tutto (righe originali di un giorno) ──────────────────────────────

_ID = re.compile(r'"id":(\d+)[,}]')
_NUMERO = re.compile(r'"n":(\d+),"r":"([^"]+)","x":"[0-9a-f]+"\}\s*$')


@dataclass
class Lettura:
    righe: list
    prossima: str = ""  # «flusso:numero» da cui continuare, vuoto se il giorno è finito
    motivo: str = ""  # «pagina» (piena) o «tempo» (tempo massimo raggiunto)
    lette: int = 0
    illeggibili: int = 0
    file: tuple = ()


def giorni_disponibili(a: Archivio) -> list[date]:
    per = archivio.giorni_per_flusso()
    return sorted(set().union(*(per.get(fl, set()) for fl in a.flussi)))


def _appartiene(a: Archivio, dati: dict) -> bool:
    """La riga è di questo archivio? Le righe di file, stampe e USB mai, da qualunque flusso arrivino."""
    if flussi._riservato_grezzo(dati) or dati.get("flusso") == flussi.CONSULTAZIONI:
        return False
    if a.chiave and a.chiave not in dati:
        return False
    if a.ids and dati.get("id") not in a.ids:
        return False
    if a.esito:
        # Il blocco di un account (4740) è un evento riuscito per Windows, ma sta tra i falliti.
        ko = regole.esito_errore(dati) or dati.get("id") in (4625, 4740, 4771)
        return ko == (a.esito == "ko")
    return True


def _riga(testo: str, flusso: str, fonti: dict) -> dict:
    r = json.loads(testo)
    d = r.get("d") or {}
    x = d.get("dati") if isinstance(d.get("dati"), dict) else {}
    ricevuto = parse_datetime(str(r.get("r") or ""))
    quando = ricevuto
    if "raw" in d:
        quando = regole.quando_syslog(d, ricevuto) or ricevuto
    elif d.get("canale"):
        quando = regole.quando_windows(d) or ricevuto
    elif d.get("t"):
        quando = parse_datetime(str(d["t"])) or ricevuto
    if quando is not None and timezone.is_naive(quando):
        quando = timezone.make_aware(quando)
    account = next((v for v in (str(x.get(c) or "") for c in flussi.CAMPI_ACCOUNT) if v and v != "-"), "")
    return {"n": r.get("n"), "flusso": flusso, "d": d, "quando": quando, "id": d.get("id") or "",
            "account": account, "host": d.get("pc") or d.get("host") or d.get("ip") or "",
            "ip": regole._ip(str(x.get("IpAddress") or "")) or "", "canale": d.get("canale") or d.get("app") or "",
            "messaggio": str(d.get("msg") or "")[:400], "fonte": fonti.get(r.get("f"), "")}


def leggi(a: Archivio, giorno: date, *, testo: str = "", evento: str = "", ora: str = "", da: str = "",
          limite: int = RIGHE_TUTTO, secondi: float = SECONDI_TUTTO, orologio=time.monotonic) -> Lettura:
    """Le righe originali di un giorno, nell'ordine in cui sono arrivate, a partire da ``da`` («flusso:numero»).

    I controlli veloci sul testo (ID evento, parole cercate, ora) vengono prima di aprire il JSON: su milioni di
    righe è ciò che tiene la pagina dentro il tempo. Il tempo si conta dalla prima riga nuova, così anche chi riparte
    da metà file va sempre avanti.
    """
    from .models import FonteLog

    if a.riservato:
        raise ValueError("Archivio riservato: si apre solo da un'indagine.")
    flusso_da, _, numero = da.partition(":")
    dopo = int(numero) if flusso_da in a.flussi and numero.isdigit() else 0
    flusso_da = flusso_da if flusso_da in a.flussi else ""
    # Il testo cercato va confrontato com'è scritto nel JSON (le «\» sono doppie), senza badare alle maiuscole.
    cercato = json.dumps(testo.strip(), ensure_ascii=False)[1:-1].lower()
    ids = {int(evento)} if evento.isdigit() else set(a.ids)
    parti = re.fullmatch(r"(\d{1,2}):(\d{2})", ora.strip())
    soglia = None
    if parti and int(parti[1]) < 24 and int(parti[2]) < 60:
        soglia = timezone.make_aware(datetime(giorno.year, giorno.month, giorno.day, int(parti[1]), int(parti[2])))
    fonti = dict(FonteLog.objects.values_list("pk", "nome"))
    out = Lettura(righe=[])
    presenti = [fl for fl in a.flussi if archivio.percorso_gz(giorno, flusso=fl).exists()
                or archivio.percorso(giorno, flusso=fl).exists()]
    out.file = tuple(presenti)
    fine = None
    for flusso in presenti:
        if flusso_da and a.flussi.index(flusso) < a.flussi.index(flusso_da):
            continue
        salta = dopo if flusso == flusso_da else 0
        fh = archivio._apri_lettura(giorno, flusso=flusso)
        if fh is None:
            continue
        with fh:
            for i, riga in enumerate(fh, start=1):
                if i <= salta:
                    continue
                if fine is None:
                    fine = orologio() + secondi
                elif i % 500 == 0 and orologio() > fine:
                    out.prossima, out.motivo = f"{flusso}:{i - 1}", "tempo"
                    return out
                out.lette += 1
                if ids:
                    m = _ID.search(riga)
                    if not m or int(m[1]) not in ids:
                        continue
                if a.chiave and f'"{a.chiave}":' not in riga:
                    continue
                if a.contiene and a.contiene not in riga:
                    continue
                if cercato and cercato not in riga.lower():
                    continue
                if soglia is not None:
                    m = _NUMERO.search(riga)
                    arrivo = parse_datetime(m[2]) if m else None
                    if arrivo is not None and arrivo < soglia:
                        continue
                try:
                    r = _riga(riga, flusso, fonti)
                except ValueError:
                    out.illeggibili += 1  # l'ultima riga di oggi, ancora in scrittura
                    continue
                if not _appartiene(a, r["d"]):
                    continue
                if len(out.righe) >= limite:
                    out.prossima, out.motivo = f"{flusso}:{i - 1}", "pagina"
                    return out
                out.righe.append(r)
    return out


COLONNE_TUTTO = ["Quando", "ID evento", "Canale", "Account", "Da", "Sistema", "Fonte", "Flusso", "Riga", "Contenuto"]


def righe_export_tutto(lettura: Lettura) -> list[list]:
    return [[timezone.localtime(r["quando"]).strftime("%d/%m/%Y %H:%M:%S") if r["quando"] else "", r["id"], r["canale"],
             r["account"], r["ip"], r["host"], r["fonte"], flussi.ETICHETTE.get(r["flusso"], r["flusso"]), r["n"],
             json.dumps(r["d"], ensure_ascii=False)[:30000]] for r in lettura.righe]
