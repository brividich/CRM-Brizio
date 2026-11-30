"""Manutenzione di indici e statistiche del database del portale (solo SQL Server).

Il motore è la **SQL Server Maintenance Solution di Ola Hallengren** (``dbo.IndexOptimize`` con
``dbo.CommandExecute`` e ``dbo.CommandLog``; script, versione e impronte in ``deployment/sql/ola/``).
Qui si decide *quando* e *con quali soglie* chiamarla, si legge ``dbo.CommandLog`` e si registra
l'esito in ``BackupRun kind=maintenance`` (oggetti trattati, durate, errori), visibile nella pagina
«Backup e ripristino» e in Hub → Database.

Se le procedure non sono installate non si modifica nulla: resta l'anteprima (dry-run), calcolata
dalle viste di sistema con le stesse soglie, e l'avviso ``AVVISO_OLA``.

Soglie (le stesse passate a ``IndexOptimize`` e usate dall'anteprima):
indici con almeno ``PAGINE_MIN`` pagine; da ``FRAMM_RIORGANIZZA``% a ``FRAMM_RICOSTRUISCI``% si
riorganizzano, da ``FRAMM_RICOSTRUISCI``% si ricostruiscono (in linea dove l'edizione lo consente,
altrimenti fuori linea: lo decide ``IndexOptimize``), ordinamento in tempdb, ``MAXDOP`` 2; statistiche
aggiornate solo se modificate; attesa massima di un blocco ``LOCK_TIMEOUT_S`` secondi; il tempo massimo
è controllato prima di ogni comando (un comando già partito non viene interrotto).
"""
from __future__ import annotations

import logging
import re
import socket
import time
from contextlib import contextmanager
from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.utils import timezone

logger = logging.getLogger(__name__)

PAGINE_MIN = 1000
FRAMM_RIORGANIZZA = 5
FRAMM_RICOSTRUISCI = 30
MAX_DOP = 2
LOCK_TIMEOUT_S = 30
MAX_MINUTI = 75
# Anteprima delle statistiche, come in ``produzione/manutenzione_db.py``: più del 10% di righe
# modificate (almeno 5.000 modifiche), oppure modificate e ferme da oltre 30 giorni.
STAT_SOGLIA = 0.10
STAT_MIN_MODIFICHE = 5000
STAT_GIORNI = 30
# Check di salute: avviso se l'ultima manutenzione riuscita è più vecchia di così.
ORE_AVVISO = 48
MAX_OGGETTI_MANIFEST = 300

LOCK_KEY = "core:db_maintenance:in_corso"
CODA_KEY = "core:db_maintenance:in_coda"
BLOCCO_GIRO_CMM = "produzione_report_cmm_giro"
TASK = "core.tasks.run_db_maintenance"

OGGETTI_OLA = (("IndexOptimize", "P"), ("CommandExecute", "P"), ("CommandLog", "U"))
AVVISO_OLA = ("Ola Hallengren non installata: la manutenzione di indici e statistiche non viene eseguita "
              "(solo anteprima). Installare gli script di deployment/sql/ola nel database del portale.")
MOTORE = "ola_hallengren"

_VERSIONE_RE = re.compile(r"--// Version: ([0-9:\- ]{19})")


def supportato() -> bool:
    return connection.vendor == "microsoft"


def classifica(pagine: int | None, frammentazione: float | None) -> str:
    """``""`` (nulla), ``"riorganizza"`` o ``"ricostruisci"`` per un indice, con le soglie del modulo."""
    if (pagine or 0) < PAGINE_MIN or frammentazione is None:
        return ""
    if frammentazione >= FRAMM_RICOSTRUISCI:
        return "ricostruisci"
    if frammentazione >= FRAMM_RIORGANIZZA:
        return "riorganizza"
    return ""


def statistica_da_aggiornare(righe: int | None, modifiche: int | None, aggiornata, adesso=None) -> bool:
    """Regola dell'anteprima per una statistica (``aggiornata`` = ``last_updated`` di SQL Server)."""
    modifiche = modifiche or 0
    if modifiche <= 0:
        return False
    if modifiche >= STAT_MIN_MODIFICHE and modifiche > (righe or 0) * STAT_SOGLIA:
        return True
    if aggiornata is None:
        return True
    adesso = adesso or timezone.localtime().replace(tzinfo=None)
    if getattr(aggiornata, "tzinfo", None) is not None:
        aggiornata = aggiornata.replace(tzinfo=None)
    return (adesso - aggiornata) > timedelta(days=STAT_GIORNI)


# ── Stato del motore ─────────────────────────────────────────────────────────

def stato_motore() -> dict:
    """Le procedure di Ola Hallengren sono installate nel database del portale?"""
    if not supportato():
        return {"supportato": False, "installata": False, "mancanti": [], "versione": ""}
    mancanti, versione = [], ""
    with connection.cursor() as cur:
        for nome, tipo in OGGETTI_OLA:
            cur.execute("SELECT OBJECT_ID(%s, %s)", [f"dbo.{nome}", tipo])
            riga = cur.fetchone()
            if not riga or riga[0] is None:
                mancanti.append(nome)
        if not mancanti:
            try:
                cur.execute("SELECT OBJECT_DEFINITION(OBJECT_ID(%s, %s))", ["dbo.IndexOptimize", "P"])
                riga = cur.fetchone()
                trovato = _VERSIONE_RE.search(str(riga[0] or "")) if riga else None
                versione = trovato.group(1).strip() if trovato else ""
            except Exception:       # la definizione può non essere leggibile (permessi): non blocca
                logger.info("versione di IndexOptimize non leggibile", exc_info=True)
    return {"supportato": True, "installata": not mancanti, "mancanti": mancanti, "versione": versione}


# ── Anteprima (dry-run) dalle viste di sistema ───────────────────────────────

_SQL_INDICI = (
    "SELECT s.name, o.name, i.name, ps.page_count, ps.avg_fragmentation_in_percent "
    "FROM sys.dm_db_index_physical_stats(DB_ID(), NULL, NULL, NULL, 'LIMITED') ps "
    "JOIN sys.indexes i ON i.object_id = ps.object_id AND i.index_id = ps.index_id "
    "JOIN sys.objects o ON o.object_id = ps.object_id "
    "JOIN sys.schemas s ON s.schema_id = o.schema_id "
    "WHERE o.is_ms_shipped = 0 AND i.name IS NOT NULL AND ps.alloc_unit_type_desc = 'IN_ROW_DATA' "
    "AND ps.page_count >= %s AND ps.avg_fragmentation_in_percent >= %s "
    "ORDER BY ps.page_count"
)
_SQL_STATISTICHE = (
    "SELECT s.name, o.name, st.name, sp.rows, sp.modification_counter, sp.last_updated "
    "FROM sys.stats st "
    "JOIN sys.objects o ON o.object_id = st.object_id "
    "JOIN sys.schemas s ON s.schema_id = o.schema_id "
    "CROSS APPLY sys.dm_db_stats_properties(st.object_id, st.stats_id) sp "
    "WHERE o.is_ms_shipped = 0 AND sp.modification_counter > 0"
)


def piano() -> dict:
    """Che cosa verrebbe trattato adesso, senza modificare nulla (indici dal più piccolo)."""
    if not supportato():
        return {"saltata": "solo SQL Server"}
    indici, statistiche, modificate = [], [], 0
    with _senza_timeout(), connection.cursor() as cur:
        cur.execute(_SQL_INDICI, [PAGINE_MIN, FRAMM_RIORGANIZZA])
        for schema, tabella, indice, pagine, framm in cur.fetchall():
            azione = classifica(pagine, float(framm))
            if azione:
                indici.append({"schema": schema, "tabella": tabella, "indice": indice, "pagine": int(pagine),
                               "frammentazione": round(float(framm), 1), "azione": azione})
        cur.execute(_SQL_STATISTICHE)
        for schema, tabella, nome, righe, modifiche, aggiornata in cur.fetchall():
            modificate += 1
            if statistica_da_aggiornare(righe, modifiche, aggiornata):
                statistiche.append({"schema": schema, "tabella": tabella, "statistica": nome,
                                    "righe": int(righe or 0), "modifiche": int(modifiche or 0)})
    return {
        "indici": indici,
        "da_riorganizzare": sum(1 for i in indici if i["azione"] == "riorganizza"),
        "da_ricostruire": sum(1 for i in indici if i["azione"] == "ricostruisci"),
        "statistiche": statistiche,
        "statistiche_modificate": modificate,
    }


# ── Esecuzione con IndexOptimize ─────────────────────────────────────────────

def parametri(max_minuti: int = MAX_MINUTI) -> dict:
    """Parametri di ``dbo.IndexOptimize`` (``@Databases`` lo aggiunge ``sql_index_optimize``)."""
    return {
        "FragmentationLow": None,
        "FragmentationMedium": "INDEX_REORGANIZE,INDEX_REBUILD_ONLINE,INDEX_REBUILD_OFFLINE",
        "FragmentationHigh": "INDEX_REBUILD_ONLINE,INDEX_REBUILD_OFFLINE",
        "FragmentationLevel1": FRAMM_RIORGANIZZA,
        "FragmentationLevel2": FRAMM_RICOSTRUISCI,
        "MinNumberOfPages": PAGINE_MIN,
        "SortInTempdb": "Y",
        "MaxDOP": MAX_DOP,
        "UpdateStatistics": "ALL",
        "OnlyModifiedStatistics": "Y",
        "TimeLimit": max(1, int(max_minuti)) * 60,
        "LockTimeout": LOCK_TIMEOUT_S,
        "LogToTable": "Y",
        "Execute": "Y",
    }


def sql_index_optimize(database: str, par: dict) -> tuple[str, list]:
    nomi = ["Databases", *par]
    valori = [database, *par.values()]
    return "EXEC dbo.IndexOptimize " + ", ".join(f"@{n} = %s" for n in nomi), valori


@contextmanager
def _senza_timeout():
    """``IndexOptimize`` dura decine di minuti in un'unica istruzione: sulla connessione pyodbc il limite
    ``DB_QUERY_TIMEOUT`` si toglie solo per questo lavoro. Va aperto **prima** del cursore: pyodbc copia
    il limite della connessione sull'istruzione quando il cursore nasce."""
    connection.ensure_connection()
    raw = connection.connection
    precedente = getattr(raw, "timeout", None)
    if precedente is None:
        yield
        return
    raw.timeout = 0
    try:
        yield
    finally:
        raw.timeout = precedente


def _svuota(cur) -> None:
    """Scorre tutti i risultati e i messaggi della procedura: senza, il driver la interrompe a metà."""
    while cur.nextset():
        pass


def _azione(tipo: str, comando: str) -> str:
    testo = (comando or "").upper()
    if tipo == "UPDATE_STATISTICS":
        return "statistica"
    if "REORGANIZE" in testo:
        return "riorganizzato"
    if "REBUILD" in testo:
        return "ricostruito"
    return (tipo or "altro").lower()


def _leggi_command_log(cur, dopo_id: int) -> list[dict]:
    cur.execute(
        "SELECT ID, SchemaName, ObjectName, IndexName, StatisticsName, CommandType, Command, StartTime, EndTime, "
        "ErrorNumber, ErrorMessage FROM dbo.CommandLog WHERE ID > %s AND DatabaseName = DB_NAME() ORDER BY ID",
        [dopo_id])
    righe = []
    for _id, schema, oggetto, indice, statistica, tipo, comando, inizio, fine, errore_n, errore in cur.fetchall():
        secondi = round((fine - inizio).total_seconds(), 1) if inizio and fine else None
        riga = {"schema": schema or "", "tabella": oggetto or "", "nome": indice or statistica or "",
                "azione": _azione(tipo, comando), "secondi": secondi}
        if "ONLINE = ON" in (comando or "").upper():
            riga["in_linea"] = True
        if errore_n:
            riga["errore"] = f"Msg {errore_n}: {(errore or '').strip()}"[:500]
        righe.append(riga)
    return righe


def riassunto(righe: list[dict]) -> dict:
    buone = [r for r in righe if not r.get("errore")]
    return {
        "indici_riorganizzati": sum(1 for r in buone if r["azione"] == "riorganizzato"),
        "indici_ricostruiti": sum(1 for r in buone if r["azione"] == "ricostruito"),
        "statistiche": sum(1 for r in buone if r["azione"] == "statistica"),
        "errori": [f"{r['schema']}.{r['tabella']}.{r['nome']}: {r['errore']}" for r in righe if r.get("errore")],
    }


def _ambiente() -> str:
    from core.backup_engine.config import default_env_name

    return default_env_name()


def _nome_database() -> str:
    return str(connection.settings_dict.get("NAME") or "")[:128]


def _chiudi_interrotte(env: str) -> None:
    """Una riga rimasta «In corso» (processo terminato a metà) non deve restare tale per sempre."""
    from monitoring.models import BackupRun

    limite = timezone.now() - timedelta(hours=6)
    BackupRun.objects.filter(env=env, kind=BackupRun.Kind.MAINTENANCE, status=BackupRun.Status.RUNNING,
                             started_at__lt=limite).update(
        status=BackupRun.Status.FAILED, finished_at=timezone.now(),
        error="Esecuzione interrotta: nessun esito registrato.")


def _registra_saltata(motivo: str, origine: str, extra: dict | None = None) -> dict:
    from monitoring.models import BackupRun

    adesso = timezone.now()
    BackupRun.objects.create(
        env=_ambiente(), kind=BackupRun.Kind.MAINTENANCE, database=_nome_database(), started_at=adesso,
        finished_at=adesso, status=BackupRun.Status.SKIPPED, error=motivo[:2000],
        manifest={"motore": MOTORE, "origine": origine, **(extra or {})}, host=socket.gethostname()[:128])
    return {"stato": "skipped", "saltata": motivo, **(extra or {})}


def esegui(*, apply: bool = False, max_minutes: int = MAX_MINUTI, origine: str = "comando") -> dict:
    """Anteprima (default) oppure esecuzione con ``apply=True``.

    Con ``apply`` e procedure installate chiama ``dbo.IndexOptimize``, legge ``dbo.CommandLog`` e registra
    ``BackupRun kind=maintenance``. Senza procedure: nessuna modifica, riga «Saltato» con l'avviso.
    """
    if not supportato():
        return {"saltata": "solo SQL Server"}
    motore = stato_motore()
    if not apply:
        esito = {"dry_run": True, "motore": motore, "parametri": parametri(max_minutes), **piano()}
        if not motore["installata"]:
            esito["avviso"] = AVVISO_OLA
        return esito
    if not motore["installata"]:
        return {**_registra_saltata(AVVISO_OLA, origine, {"mancanti": motore["mancanti"]}), "avviso": AVVISO_OLA}
    if connection.in_atomic_block:
        raise RuntimeError("La manutenzione non può girare dentro una transazione.")
    durata_blocco = max(1, int(max_minutes)) * 60 + 1800
    if not cache.add(LOCK_KEY, timezone.now().isoformat(), durata_blocco):
        return {"stato": "skipped", "saltata": "manutenzione già in corso"}
    try:
        if cache.get(BLOCCO_GIRO_CMM):
            return _registra_saltata("Lettura dei report CMM in corso: riprovare tra qualche minuto.", origine)
        return _esegui_index_optimize(motore, max_minutes, origine)
    finally:
        cache.delete(LOCK_KEY)
        cache.delete(CODA_KEY)


def _esegui_index_optimize(motore: dict, max_minutes: int, origine: str) -> dict:
    from monitoring.models import BackupRun

    env = _ambiente()
    _chiudi_interrotte(env)
    par = parametri(max_minutes)
    database = _nome_database()
    manifest = {"motore": MOTORE, "versione": motore.get("versione", ""), "origine": origine,
                "parametri": par, "max_minuti": int(max_minutes)}
    run = BackupRun.objects.create(env=env, kind=BackupRun.Kind.MAINTENANCE, database=database,
                                   status=BackupRun.Status.RUNNING, manifest=manifest,
                                   host=socket.gethostname()[:128])
    inizio = time.monotonic()
    errore_proc, righe = "", []
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT ISNULL(MAX(ID), 0) FROM dbo.CommandLog")
            ultimo_id = int(cur.fetchone()[0] or 0)
        sql, valori = sql_index_optimize(database, par)
        try:
            with _senza_timeout(), connection.cursor() as cur:
                cur.execute(sql, valori)
                _svuota(cur)
        except Exception as exc:        # IndexOptimize segnala così i comandi falliti: il dettaglio è in CommandLog
            errore_proc = f"{exc.__class__.__name__}: {exc}"[:1000]
            logger.warning("IndexOptimize ha segnalato un errore: %s", errore_proc)
        with connection.cursor() as cur:
            righe = _leggi_command_log(cur, ultimo_id)
    except Exception as exc:
        errore_proc = errore_proc or f"{exc.__class__.__name__}: {exc}"[:1000]
        logger.exception("manutenzione DB non riuscita")
    secondi = round(time.monotonic() - inizio, 1)
    conta = riassunto(righe)
    fermata = secondi >= par["TimeLimit"]
    trattati = conta["indici_riorganizzati"] + conta["indici_ricostruiti"] + conta["statistiche"]
    if errore_proc and not righe:
        stato = BackupRun.Status.FAILED
    elif errore_proc or conta["errori"] or fermata:
        stato = BackupRun.Status.WARNING
    else:
        stato = BackupRun.Status.OK
    note = []
    if fermata:
        note.append(f"Raggiunto il tempo massimo di {int(max_minutes)} minuti: il resto alla prossima esecuzione.")
    if conta["errori"]:
        note.append(f"{len(conta['errori'])} comandi con errore: " + " | ".join(conta["errori"][:5]))
    if errore_proc and not conta["errori"]:
        note.append(errore_proc)
    manifest.update({
        **{k: v for k, v in conta.items() if k != "errori"},
        "errori": conta["errori"][:50],
        "secondi": secondi,
        "fermata_per_tempo": fermata,
        "oggetti": righe[:MAX_OGGETTI_MANIFEST],
        "oggetti_totali": len(righe),
    })
    run.status, run.finished_at, run.error, run.manifest = stato, timezone.now(), " ".join(note)[:2000], manifest
    run.save(update_fields=["status", "finished_at", "error", "manifest"])
    logger.info("manutenzione DB: %s, %s oggetti in %s s", stato, trattati, secondi)
    return {"stato": str(stato), "secondi": secondi, "fermata_per_tempo": fermata, "errore": run.error,
            **{k: v for k, v in conta.items() if k != "errori"}, "errori": len(conta["errori"])}


# ── Pulsante, pagine e check di salute ───────────────────────────────────────

def accoda(origine: str = "pulsante") -> tuple[bool, str]:
    """Accoda la manutenzione sul cluster django-q; ``(False, motivo)`` se non serve o non si può."""
    if not supportato():
        return False, "Manutenzione disponibile solo su SQL Server."
    if not stato_motore()["installata"]:
        return False, AVVISO_OLA
    if cache.get(LOCK_KEY):
        return False, "Manutenzione già in corso: l'esito compare al termine."
    if not cache.add(CODA_KEY, 1, 900):
        return False, "Manutenzione già in coda."
    from django_q.tasks import async_task

    try:
        async_task(TASK, origine=origine, q_options={"timeout": timeout_task()})
    except Exception:
        cache.delete(CODA_KEY)
        raise
    return True, ("Manutenzione accodata: l'esito compare tra le esecuzioni (tipo «Manutenzione DB») "
                  f"al termine, entro {MAX_MINUTI} minuti.")


def timeout_task(max_minuti: int = MAX_MINUTI) -> int:
    """Timeout del task django-q: il tempo massimo più 20 minuti per il comando già partito."""
    return (int(max_minuti) + 20) * 60


def _riga(run) -> dict:
    m = run.manifest if isinstance(run.manifest, dict) else {}
    secondi = m.get("secondi")
    if secondi is None and run.finished_at:
        secondi = round((run.finished_at - run.started_at).total_seconds(), 1)
    return {
        "quando": run.started_at, "stato": run.status, "stato_label": run.get_status_display(),
        "secondi": secondi, "minuti": round(secondi / 60, 1) if secondi is not None else None,
        "indici_riorganizzati": m.get("indici_riorganizzati", 0), "indici_ricostruiti": m.get("indici_ricostruiti", 0),
        "indici": (m.get("indici_riorganizzati") or 0) + (m.get("indici_ricostruiti") or 0),
        "statistiche": m.get("statistiche", 0), "errori": len(m.get("errori") or []), "nota": run.error,
        "versione": m.get("versione", ""),
    }


def ultima() -> dict:
    """Per le pagine: ultima esecuzione (qualsiasi esito) e ultima riuscita."""
    from monitoring.models import BackupRun

    qs = BackupRun.objects.filter(kind=BackupRun.Kind.MAINTENANCE).order_by("-started_at", "-id")
    ultima_run = qs.first()
    riuscita = qs.filter(status__in=[BackupRun.Status.OK, BackupRun.Status.WARNING]).first()
    return {"ultima": _riga(ultima_run) if ultima_run else None,
            "riuscita": _riga(riuscita) if riuscita else None}


def pannello() -> dict:
    """Stato per la scheda «Manutenzione DB» delle pagine (una lettura leggera, nessuna vista di sistema pesante)."""
    try:
        motore = stato_motore()
    except Exception:
        logger.warning("stato del motore di manutenzione non leggibile", exc_info=True)
        motore = {"supportato": supportato(), "installata": False, "mancanti": [], "versione": "", "errore": True}
    return {"motore": motore, "avviso": AVVISO_OLA if motore["supportato"] and not motore["installata"] else "",
            "in_corso": bool(cache.get(LOCK_KEY)), "in_coda": bool(cache.get(CODA_KEY)),
            "soglie": {"pagine": PAGINE_MIN, "riorganizza": FRAMM_RIORGANIZZA, "ricostruisci": FRAMM_RICOSTRUISCI,
                       "minuti": MAX_MINUTI, "ore_avviso": ORE_AVVISO},
            **ultima()}


def controllo(adesso=None) -> dict:
    """Check di salute ``db_maintenance``: mai critico. ``level`` in ok / info / warning."""
    if not supportato():
        return {"check": "db_maintenance", "level": "info", "message": "Non SQL Server."}
    from monitoring.models import BackupRun

    adesso = adesso or timezone.now()
    try:
        installata = stato_motore()["installata"]
    except Exception as exc:
        return {"check": "db_maintenance", "level": "warning",
                "message": f"Stato della manutenzione non leggibile: {exc.__class__.__name__}"}
    if not installata:
        return {"check": "db_maintenance", "level": "warning", "message": AVVISO_OLA}
    qs = BackupRun.objects.filter(kind=BackupRun.Kind.MAINTENANCE).order_by("-started_at", "-id")
    riuscita = qs.filter(status__in=[BackupRun.Status.OK, BackupRun.Status.WARNING]).first()
    if not riuscita:
        return {"check": "db_maintenance", "level": "warning", "message": "Nessuna manutenzione riuscita registrata."}
    ore = (adesso - (riuscita.finished_at or riuscita.started_at)).total_seconds() / 3600
    r = _riga(riuscita)
    dettaglio = (f"{r['indici']} indici e {r['statistiche']} statistiche"
                 + (f" in {r['minuti']} min" if r["minuti"] is not None else ""))
    ultima_run = qs.exclude(status=BackupRun.Status.RUNNING).first()
    if ultima_run and ultima_run.status == BackupRun.Status.FAILED and ultima_run.started_at > riuscita.started_at:
        return {"check": "db_maintenance", "level": "warning",
                "message": f"Ultima manutenzione fallita: {ultima_run.error[:200] or 'vedi le esecuzioni'}.",
                "details": {"age_hours": round(ore, 1)}}
    if ore > ORE_AVVISO:
        return {"check": "db_maintenance", "level": "warning",
                "message": f"Ultima manutenzione riuscita {ore:.0f} h fa (oltre {ORE_AVVISO} h).",
                "details": {"age_hours": round(ore, 1)}}
    livello = "warning" if riuscita.status == BackupRun.Status.WARNING and r["errori"] else "ok"
    return {"check": "db_maintenance", "level": livello,
            "message": f"Ultima manutenzione {ore:.0f} h fa: {dettaglio}"
                       + (f", {r['errori']} comandi con errore." if r["errori"] else "."),
            "details": {"age_hours": round(ore, 1)}}
