"""Report del Registro accessi (PROGETTO §5, R15): un periodo, nove report, PDF ed Excel con impronta.

Ogni report tabellare è una funzione ``(dal, al) -> {"colonne", "righe", "note"}``; :func:`calcola` aggiunge
periodo, filtri, stato dei sigilli del periodo per flusso e impronta SHA-256 del contenuto, così il PDF,
l'Excel, l'invio programmato e il pacchetto per l'auditor portano gli stessi numeri.

Un solo punto per produrre un file (:func:`produci`) e uno per conservarlo (:func:`salva`): il file resta
nello storage privato cifrato in :class:`ReportProdotto`. Chi lo produce passa da ``consultazioni.registra``.

I report sugli eventi leggono il catalogo **con** gli eventi silenziati (completezza) e **senza** file,
stampe e USB (quelli restano nelle indagini); il limite di righe è scritto in testa al file.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from django.utils import timezone

from . import archivio, flussi, regole, sezioni

logger = logging.getLogger(__name__)

LIMITE = 5000


@dataclass(frozen=True)
class Report:
    codice: str
    titolo: str
    contenuto: str
    solo_chi_configura: bool = False
    formati: tuple = ("pdf", "xlsx")
    # Il report controlla gli amministratori: l'invio programmato rifiuta i loro indirizzi.
    controlla_ads: bool = False
    # Flussi da cui legge i dati: il file prodotto si tiene quanto il più breve di questi (R11).
    flussi: tuple = (flussi.ADS,)


REPORT = (
    Report("falliti", "Accessi non riusciti", "Tentativi falliti e account bloccati su dispositivi, server, apparati, SQL Server e Microsoft 365.",
           flussi=(flussi.ADS, flussi.ACCESSI, flussi.APPARATI)),
    Report("ads", "Attività degli amministratori", "Tutto ciò che hanno fatto gli account privilegiati e gli amministratori di sistema nominati.", controlla_ads=True),
    Report("privilegi", "Modifiche ad account e gruppi privilegiati", "Account creati, eliminati, modificati; gruppi di amministratori, GPO, criteri del dominio.", controlla_ads=True),
    Report("share", "Cartelle negate", "Accessi negati alle cartelle condivise, per persona e cartella.",
           flussi=(flussi.ADS, flussi.ACCESSI, flussi.RISERVATI)),
    Report("integrita", "Integrità e continuità dell'archivio", "Sigilli per giorno e flusso, verifiche, copie e interruzioni della raccolta.", controlla_ads=True),
    Report("consultazioni", "Chi ha consultato il registro", "Ricerche, eventi aperti, export, download e modifiche al registro.", True, controlla_ads=True,
           flussi=(flussi.CONSULTAZIONI,)),
    Report("conservazione", "Conservazione e cancellazioni", "Durata per flusso, giorni eliminati a fine conservazione, operazioni di manutenzione."),
    Report("verifica", "Verifica annuale degli amministratori", "Verbale del Garante §4.4 dell'anno in cui finisce il periodo, dai riepiloghi mensili dell'archivio.", controlla_ads=True),
    Report("pacchetto", "Pacchetto per l'auditor (zip)", "Tutti i report del periodo in PDF ed Excel, i sigilli, l'indice e il file delle impronte.", True, ("zip",), controlla_ads=True,
           flussi=flussi.CODICI),
)
PER_CODICE = {r.codice: r for r in REPORT}
TABELLARI = ("falliti", "ads", "privilegi", "share", "integrita", "consultazioni", "conservazione")
CONTENT_TYPE = {"pdf": "application/pdf", "zip": "application/zip",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


# ── Periodo ──────────────────────────────────────────────────────────────────

TIPI_PERIODO = (("mese", "Mese"), ("trimestre", "Trimestre"), ("anno", "Anno"), ("personalizzato", "Personalizzato"))
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre")


def limiti(dal: date, al: date) -> tuple[datetime, datetime]:
    tz = timezone.get_current_timezone()
    return datetime.combine(dal, time.min, tzinfo=tz), datetime.combine(al + timedelta(days=1), time.min, tzinfo=tz)


def _fine_mese(anno: int, mese: int) -> date:
    return date(anno + (mese == 12), mese % 12 + 1, 1) - timedelta(days=1)


def _mese(anno: int, mese: int) -> tuple[date, date, str]:
    return date(anno, mese, 1), _fine_mese(anno, mese), f"{MESI[mese - 1]} {anno}"


def _trimestre(anno: int, t: int) -> tuple[date, date, str]:
    return date(anno, 3 * t - 2, 1), _fine_mese(anno, 3 * t), f"{t}° trimestre {anno}"


def _anno(anno: int) -> tuple[date, date, str]:
    return date(anno, 1, 1), date(anno, 12, 31), f"anno {anno}"


def _ultimi_mesi(oggi: date, quanti: int) -> list[tuple[int, int]]:
    n = oggi.year * 12 + oggi.month - 1
    return [((n - i) // 12, (n - i) % 12 + 1) for i in range(quanti)]


def _ultimi_trimestri(anno: int, t: int, quanti: int) -> list[tuple[int, int]]:
    out = []
    for _ in range(quanti):
        out.append((anno, t))
        anno, t = (anno, t - 1) if t > 1 else (anno - 1, 4)
    return out


def scelta_periodo(get, oggi: date | None = None) -> dict:
    """Il periodo unico della pagina Report: mese, trimestre, anno o dal/al personalizzato.

    Querystring: ``periodo=mese&mese=AAAA-MM`` · ``periodo=trimestre&trimestre=AAAA-T`` · ``periodo=anno&anno=AAAA``
    · ``periodo=personalizzato&dal=AAAA-MM-GG&al=AAAA-MM-GG`` (solo ``dal``/``al`` vale come personalizzato).
    Di serie il mese in corso. La fine non va mai oltre oggi; un periodo nel futuro torna a quello in corso.
    """
    oggi = oggi or timezone.localdate()
    tipo = get.get("periodo") or ("personalizzato" if (get.get("dal") or get.get("al")) else "mese")
    if tipo not in dict(TIPI_PERIODO):
        tipo = "mese"
    trimestre_oggi = (oggi.month - 1) // 3 + 1
    try:
        if tipo == "mese":
            a, m = (int(x) for x in (get.get("mese") or "").split("-"))
            dal, al, etichetta = _mese(a, m)
        elif tipo == "trimestre":
            a, t = (int(x) for x in (get.get("trimestre") or "").split("-"))
            if not 1 <= t <= 4:
                raise ValueError
            dal, al, etichetta = _trimestre(a, t)
        elif tipo == "anno":
            dal, al, etichetta = _anno(int(get.get("anno") or ""))
        else:
            raise ValueError
        if dal > oggi:
            raise ValueError
    except (ValueError, TypeError):
        if tipo == "mese":
            dal, al, etichetta = _mese(oggi.year, oggi.month)
        elif tipo == "trimestre":
            dal, al, etichetta = _trimestre(oggi.year, trimestre_oggi)
        elif tipo == "anno":
            dal, al, etichetta = _anno(oggi.year)
        else:
            try:
                al = date.fromisoformat(get.get("al") or "")
            except ValueError:
                al = oggi
            try:
                dal = date.fromisoformat(get.get("dal") or "")
            except ValueError:
                dal = al - timedelta(days=29)
            al = min(al, oggi)
            dal = min(dal, al)
            etichetta = f"dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
    if al > oggi:
        al = oggi
        etichetta += f" (fino a oggi, {oggi:%d/%m/%Y})"
    parametri = {"periodo": tipo}
    if tipo == "mese":
        parametri["mese"] = f"{dal:%Y-%m}"
    elif tipo == "trimestre":
        parametri["trimestre"] = f"{dal.year}-{(dal.month - 1) // 3 + 1}"
    elif tipo == "anno":
        parametri["anno"] = str(dal.year)
    else:
        parametri.update(dal=dal.isoformat(), al=al.isoformat())
    return {
        **parametri, "tipo": tipo, "dal": dal, "al": al, "etichetta": etichetta, "qs": urlencode(parametri),
        "scelte_mese": [{"valore": f"{a}-{m:02d}", "etichetta": _mese(a, m)[2]} for a, m in _ultimi_mesi(oggi, 24)],
        "scelte_trimestre": [{"valore": f"{a}-{t}", "etichetta": _trimestre(a, t)[2]} for a, t in
                             _ultimi_trimestri(oggi.year, trimestre_oggi, 8)],
        "scelte_anno": [str(oggi.year - i) for i in range(6)],
    }


def periodo_da(get, oggi: date | None = None) -> tuple[date, date]:
    """(dal, al) della querystring: vedi :func:`scelta_periodo`."""
    s = scelta_periodo(get, oggi)
    return s["dal"], s["al"]


def periodo_chiuso(frequenza: str, oggi: date) -> tuple[date, date, str]:
    """L'ultimo periodo chiuso di una frequenza d'invio: la settimana, il mese, il trimestre o l'anno prima di oggi."""
    if frequenza == "settimana":
        al = oggi - timedelta(days=oggi.weekday() + 1)
        dal = al - timedelta(days=6)
        return dal, al, f"settimana dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
    if frequenza == "trimestre":
        t = (oggi.month - 1) // 3 + 1
        return _trimestre(oggi.year, t - 1) if t > 1 else _trimestre(oggi.year - 1, 4)
    if frequenza == "anno":
        return _anno(oggi.year - 1)
    fine = oggi.replace(day=1) - timedelta(days=1)
    return _mese(fine.year, fine.month)


def _ora(v) -> str:
    return timezone.localtime(v).strftime("%d/%m/%Y %H:%M:%S") if v else ""


def _eventi(dal, al, sezione: str):
    from .models import EventoRegistro

    da, a = limiti(dal, al)
    qs = EventoRegistro.objects.filter(quando__gte=da, quando__lt=a).exclude(categoria__in=regole.CATEGORIE_RISERVATE)
    return sezioni.filtra(qs, sezione).order_by("quando", "id")


def _righe_eventi(qs, *, con_esito=True) -> list[list]:
    out = []
    for e in qs[:LIMITE]:
        riga = [_ora(e.quando), e.account, e.descrizione, e.host or e.fonte_nome, e.ip_origine]
        if con_esito:
            riga.append({"ok": "riuscito", "ko": "non riuscito"}.get(e.esito, e.esito))
        riga += ["sì" if e.fuori_orario else "", e.flusso, f"{e.archivio_giorno or ''}#{e.archivio_riga or ''}".strip("#")]
        out.append(riga)
    return out


COLONNE_EVENTI = ["Quando", "Account", "Cosa", "Sistema", "Da", "Esito", "Fuori orario", "Flusso", "Riga d'archivio"]


def _r_falliti(dal, al):
    qs = _eventi(dal, al, "falliti")
    return {"colonne": COLONNE_EVENTI, "righe": _righe_eventi(qs), "totale": qs.count()}


def _r_ads(dal, al):
    qs = _eventi(dal, al, "amministratori")
    return {"colonne": COLONNE_EVENTI, "righe": _righe_eventi(qs), "totale": qs.count()}


def _r_privilegi(dal, al):
    qs = _eventi(dal, al, "account")
    righe = [[_ora(e.quando), e.account, regole.CATEGORIE.get(e.categoria, (e.categoria,))[0], e.descrizione,
              e.account_target, e.host or e.fonte_nome, "sì" if e.privilegiato else "", "critico" if e.gravita == "high" else ""]
             for e in qs[:LIMITE]]
    return {"colonne": ["Quando", "Fatto da", "Tipo", "Cosa", "Su", "Sistema", "Amministratore", "Gravità"],
            "righe": righe, "totale": qs.count()}


def _r_share(dal, al):
    from .models import EventoRegistro

    da, a = limiti(dal, al)
    gruppi = sezioni.share_negate_raggruppate(EventoRegistro.objects.filter(quando__gte=da, quando__lt=a))
    righe = [[g["account"], g["oggetto"], g["n"], _ora(g["primo"]), _ora(g["ultimo"]), g["da"]] for g in gruppi[:LIMITE]]
    return {"colonne": ["Account", "Cartella condivisa", "Tentativi", "Primo", "Ultimo", "Da"], "righe": righe,
            "totale": gruppi.count()}


def _r_integrita(dal, al):
    from .models import Interruzione, SigilloGiorno

    righe = []
    for s in SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al).order_by("giorno", "flusso"):
        integrita = ("eliminato a fine conservazione" if s.eliminato_il else "integro" if s.verifica_ok
                     else "NON integro" if s.verifica_ok is False else "da verificare")
        righe.append([f"{s.giorno:%d/%m/%Y}", s.flusso_etichetta, s.righe, s.versione, integrita,
                      _ora(s.verificato_il), _ora(s.copia_il) or s.copia_esito, s.hash_sigillo])
    da, a = limiti(dal, al)
    note = []
    for i in Interruzione.objects.filter(dal__lt=a).exclude(al__lt=da).order_by("dal"):
        note.append(f"Interruzione dal {_ora(i.dal)} al {_ora(i.al) or 'in corso'}: {i.get_motivo_display()}"
                    f"{' · ' + i.fonte_nome if i.fonte_nome else ''}. Giustificazione: {i.giustificazione or 'nessuna'}.")
    return {"colonne": ["Giorno", "Flusso", "Righe", "Versione", "Integrità", "Verificato il", "Seconda copia", "Sigillo"],
            "righe": righe, "totale": len(righe), "note": note or ["Nessuna interruzione della raccolta nel periodo."]}


def _r_consultazioni(dal, al):
    from core.models import AuditLog

    da, a = limiti(dal, al)
    qs = AuditLog.objects.filter(modulo="registro_log", created_at__gte=da, created_at__lt=a).order_by("created_at")
    righe = []
    for x in qs[:LIMITE]:
        d = x.dettaglio if isinstance(x.dettaglio, dict) else {}
        righe.append([_ora(x.created_at), x.utente_display, x.ip_address or "", x.azione.removeprefix("registro_log_"),
                      ", ".join(f"{k}: {v}" for k, v in d.items() if v not in ("", None, []))[:300]])
    return {"colonne": ["Quando", "Chi", "IP", "Cosa", "Dettaglio"], "righe": righe, "totale": qs.count(),
            "note": ["Dall'audit del portale; la stessa riga è nel flusso «consultazioni» dell'archivio sigillato."]}


def _r_conservazione(dal, al):
    from .models import Impostazioni, OperazioneManutenzione, SigilloGiorno

    imp = Impostazioni.corrente()
    da, a = limiti(dal, al)
    righe = [[f"{s.giorno:%d/%m/%Y}", s.flusso_etichetta, s.righe, _ora(s.eliminato_il), s.hash_sigillo]
             for s in SigilloGiorno.objects.filter(eliminato_il__gte=da, eliminato_il__lt=a).order_by("eliminato_il")]
    note = [f"{r['etichetta']}: {r['mesi']} mesi (minimo {r['minimo']}). {r['finalita']}." for r in flussi.tabella(imp)]
    for op in OperazioneManutenzione.objects.filter(avviata_il__gte=da, avviata_il__lt=a).order_by("avviata_il"):
        note.append(f"{_ora(op.avviata_il)} · {op.get_tipo_display()} · {op.get_stato_display()} · {op.avviata_da}"
                    f"{' · ' + op.esito[:200] if op.esito else ''}")
    return {"colonne": ["Giorno", "Flusso", "Righe", "File eliminato il", "Sigillo (resta)"], "righe": righe,
            "totale": len(righe), "note": note}


FUNZIONI = {"falliti": _r_falliti, "ads": _r_ads, "privilegi": _r_privilegi, "share": _r_share,
            "integrita": _r_integrita, "consultazioni": _r_consultazioni, "conservazione": _r_conservazione}


# ── Sigilli del periodo ──────────────────────────────────────────────────────


def sigilli_periodo(dal: date, al: date) -> dict:
    """Stato dei sigilli del periodo: un giorno conta una volta con tutti i suoi flussi (``archivio.stato_giorni``)."""
    from .models import SigilloGiorno

    giorni = archivio.stato_giorni(SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al))
    return {
        "giorni": len(giorni), "attesi": (al - dal).days + 1,
        "integri": sum(1 for g in giorni.values() if g["ok"] is True),
        "non_integri": sum(1 for g in giorni.values() if g["ok"] is False),
        "da_verificare": sum(1 for g in giorni.values() if g["ok"] is None),
        "con_chiave": SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al, versione=archivio.VERSIONE_HMAC).exists(),
        "per_flusso": sigilli_per_flusso(dal, al),
    }


def sigilli_per_flusso(dal: date, al: date, oggi: date | None = None) -> list[dict]:
    """Per ogni flusso: giorni sigillati del periodo su quelli attesi, integri, non integri, da verificare,
    file già eliminati a fine conservazione, sigilli con chiave.

    Attesi: i giorni chiusi (fino a ieri) dal primo sigillo del flusso; per lo storico fino al suo ultimo sigillo.
    """
    from django.db.models import Count, Max, Min, Q

    from .models import SigilloGiorno

    oggi = oggi or timezone.localdate()
    estremi = {r["flusso"]: (r["primo"], r["ultimo"]) for r in
               SigilloGiorno.objects.values("flusso").annotate(primo=Min("giorno"), ultimo=Max("giorno"))}
    conti = {r["flusso"]: r for r in SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al).values("flusso").annotate(
        sigilli=Count("id"), integri=Count("id", filter=Q(verifica_ok=True)),
        non_integri=Count("id", filter=Q(verifica_ok=False)), da_verificare=Count("id", filter=Q(verifica_ok__isnull=True)),
        eliminati=Count("id", filter=Q(eliminato_il__isnull=False)),
        con_chiave=Count("id", filter=Q(versione=archivio.VERSIONE_HMAC)))}
    out = []
    for codice in flussi.TUTTI:
        if codice not in estremi:
            continue
        primo, ultimo = estremi[codice]
        fine = min(al, ultimo if codice == flussi.TUTTO else oggi - timedelta(days=1))
        attesi = max(0, (fine - max(dal, primo)).days + 1)
        c = conti.get(codice, {})
        if not attesi and not c:
            continue
        n = c.get("sigilli", 0)
        if c.get("non_integri"):
            esito = "NON integro"
        elif n < attesi:
            esito = f"mancano {attesi - n} giorni"
        elif c.get("da_verificare"):
            esito = "da verificare"
        else:
            esito = "integro"
        out.append({"flusso": codice, "etichetta": flussi.ETICHETTE.get(codice, codice), "attesi": attesi, "sigilli": n,
                    "integri": c.get("integri", 0), "non_integri": c.get("non_integri", 0),
                    "da_verificare": c.get("da_verificare", 0), "eliminati": c.get("eliminati", 0),
                    "con_chiave": c.get("con_chiave", 0), "esito": esito, "ok": esito == "integro"})
    return out


COLONNE_SIGILLI = ["Flusso", "Giorni sigillati", "Attesi", "Integri", "Non integri", "Da verificare",
                   "File eliminati", "Con chiave", "Esito"]


def righe_sigilli(per_flusso: list[dict]) -> list[list]:
    return [[x["etichetta"], x["sigilli"], x["attesi"], x["integri"], x["non_integri"], x["da_verificare"],
             x["eliminati"], x["con_chiave"], x["esito"]] for x in per_flusso]


def testo_sigilli(s: dict) -> str:
    return (f"Sigilli del periodo: {s['giorni']} giorni sigillati su {s['attesi']}, {s['integri']} integri, "
            f"{s['non_integri']} non integri, {s['da_verificare']} da verificare"
            + (", sigilli con chiave presenti." if s["con_chiave"] else ", nessun sigillo con chiave."))


def impronta(dati: dict) -> str:
    testo = json.dumps(dati, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(testo.encode("utf-8")).hexdigest()


# ── Report tabellari ─────────────────────────────────────────────────────────


def calcola(codice: str, dal: date, al: date, etichetta: str = "") -> dict:
    """Un report tabellare con periodo, filtri, stato dei sigilli per flusso e impronta del contenuto."""
    rep = PER_CODICE[codice]
    dati = FUNZIONI[codice](dal, al)
    totale = dati.get("totale", len(dati["righe"]))
    periodo = f"{etichetta} (dal {dal:%d/%m/%Y} al {al:%d/%m/%Y})" if etichetta else f"dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
    filtri = f"{totale} righe"
    if totale > len(dati["righe"]):
        filtri += f" (prime {len(dati['righe'])})"
    if codice in ("falliti", "ads", "privilegi", "share"):
        filtri += " · silenziati compresi · senza file, stampe e USB"
    s = sigilli_periodo(dal, al)
    contenuto = {"codice": codice, "dal": dal.isoformat(), "al": al.isoformat(), "colonne": dati["colonne"],
                 "righe": dati["righe"], "note": dati.get("note", [])}
    return {"report": rep, "codice": codice, "titolo": rep.titolo, "dal": dal, "al": al, "periodo": periodo,
            "colonne": dati["colonne"], "righe": dati["righe"], "totale": totale, "note": dati.get("note", []),
            "filtri": filtri, "sigilli": s, "testo_sigilli": testo_sigilli(s), "impronta": impronta(contenuto),
            "generato_il": timezone.now()}


def conteggi(dal: date, al: date) -> dict:
    """Quante righe ha ogni report tabellare nel periodo (per la pagina, senza costruire i file)."""
    from core.models import AuditLog

    from .models import EventoRegistro, SigilloGiorno

    da, a = limiti(dal, al)
    periodo = EventoRegistro.objects.filter(quando__gte=da, quando__lt=a).exclude(categoria__in=regole.CATEGORIE_RISERVATE)
    return {
        "falliti": sezioni.filtra(periodo, "falliti").count(),
        "ads": sezioni.filtra(periodo, "amministratori").count(),
        "privilegi": sezioni.filtra(periodo, "account").count(),
        "share": sezioni.share_negate_raggruppate(EventoRegistro.objects.filter(quando__gte=da, quando__lt=a)).count(),
        "integrita": SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al).count(),
        "consultazioni": AuditLog.objects.filter(modulo="registro_log", created_at__gte=da, created_at__lt=a).count(),
        "conservazione": SigilloGiorno.objects.filter(eliminato_il__gte=da, eliminato_il__lt=a).count(),
    }


def _testa(d, r: dict, utente: str) -> None:
    d.facts([("Periodo", r["periodo"]), ("Filtri", r["filtri"]),
             ("Generato il", f"{timezone.localtime(r['generato_il']):%d/%m/%Y %H:%M}"), ("Da", utente or "-")])


def _piede(d, r: dict) -> None:
    """In fondo a ogni PDF: sigilli del periodo per flusso e impronta del contenuto."""
    d.section("Sigilli del periodo e impronta")
    d.table(COLONNE_SIGILLI, righe_sigilli(r["sigilli"]["per_flusso"]), widths=[3, 1.3, 1, 1, 1, 1.2, 1.2, 1.1, 1.8],
            empty="Nessun sigillo nel periodo.")
    d.para(r["testo_sigilli"])
    d.para(f"Impronta SHA-256 del contenuto: {r['impronta']}")


def pdf(r: dict, utente: str = "") -> bytes:
    from security.services.soc_pdf import _Doc

    d = _Doc(f"Registro accessi · {r['titolo']}", r["periodo"], landscape="auto")
    _testa(d, r, utente)
    d.section(r["titolo"])
    d.table(r["colonne"], r["righe"], empty="Nessuna riga nel periodo.")
    if r["note"]:
        d.section("Note")
        for n in r["note"]:
            d.para(n)
    _piede(d, r)
    return d.build()


def _aggiungi_piede_xlsx(dati: bytes, note: list[str], per_flusso: list[dict], testo: str, impronta_: str) -> bytes:
    """Sotto la tabella (fuori dal filtro automatico): note, sigilli del periodo per flusso e impronta."""
    from openpyxl import load_workbook
    from openpyxl.styles import Font

    from core.excel_export import write_cell, write_row

    wb = load_workbook(io.BytesIO(dati))
    ws = wb.active
    r = ws.max_row + 2
    if note:
        write_cell(ws, r, 1, "Note").font = Font(bold=True)
        for n in note:
            r += 1
            write_cell(ws, r, 1, n)
        r += 2
    write_cell(ws, r, 1, "Sigilli del periodo per flusso").font = Font(bold=True)
    r += 1
    for cella in write_row(ws, r, COLONNE_SIGILLI):
        cella.font = Font(bold=True)
    for riga in righe_sigilli(per_flusso):
        r += 1
        write_row(ws, r, riga)
    r += 2
    write_cell(ws, r, 1, testo)
    write_cell(ws, r + 1, 1, f"Impronta SHA-256 del contenuto: {impronta_}")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx(r: dict, utente: str = "") -> bytes:
    from core.excel_export import build_xlsx_bytes

    dati = build_xlsx_bytes(columns=r["colonne"], rows=r["righe"], sheet_title=r["titolo"][:31],
                            title=f"Registro accessi · {r['titolo']}",
                            subtitle=f"Periodo: {r['periodo']} · generato il "
                                     f"{timezone.localtime(r['generato_il']):%d/%m/%Y %H:%M}" + (f" da {utente}" if utente else ""),
                            filters_label=r["filtri"])
    return _aggiungi_piede_xlsx(dati, r["note"], r["sigilli"]["per_flusso"], r["testo_sigilli"], r["impronta"])


# ── Verifica annuale ─────────────────────────────────────────────────────────


def calcola_verifica(al: date) -> tuple[dict, object]:
    """Riepilogo della verifica annuale dell'anno di ``al`` (somma dei riepiloghi mensili) e verifica registrata."""
    from . import report
    from .models import VerificaAnnuale

    return report.riepilogo(al.year), VerificaAnnuale.objects.filter(anno=al.year).first()


def verifica_pdf(al: date) -> tuple[bytes, dict]:
    from . import report

    c, v = calcola_verifica(al)
    return report.pdf(c, v), c


def verifica_xlsx(c: dict, utente: str = "") -> bytes:
    """La verifica annuale in Excel: amministratori nell'anno, poi lista di controllo, mesi, sigilli e impronta."""
    from core.excel_export import build_xlsx_bytes

    from . import report

    righe = [[x["nome"], x["account"], x["tipo"], x["nominato_il"], x["revocato_il"], "sì" if x["nomina"] else "no",
              x["accessi"], x["fuori_orario"], x["falliti"], x["modifiche"], x["sistemi"]] for x in c["amministratori"]]
    dati = build_xlsx_bytes(
        columns=["Nome", "Account", "Tipo", "Nominato il", "Revocato il", "Nomina", "Accessi", "Fuori orario",
                 "Non riusciti", "Modifiche", "Sistemi più usati"],
        rows=righe, sheet_title=f"Verifica {c['anno']}", title=f"Verifica annuale degli amministratori · {c['anno']}",
        subtitle=f"Generato il {timezone.localtime(c['generato_il']):%d/%m/%Y %H:%M}" + (f" da {utente}" if utente else ""),
        filters_label=f"Anno {c['anno']} · numeri dai riepiloghi mensili dell'archivio")
    note = [f"{'OK' if x['ok'] else 'Da vedere'} · {x['voce']}: {x['nota']}" for x in c["controlli"]]
    note += [f"{m['mese']}: {m['fonte']}" for m in report.mesi_dettaglio(c)]
    per_flusso = sigilli_per_flusso(date(c["anno"], 1, 1), min(date(c["anno"], 12, 31), timezone.localdate()))
    s = c["archivio"]
    testo = f"Archivio: {s['giorni_sigillati']} giorni sigillati su {s['giorni_attesi']}, {s['verificati_ok']} verificati integri."
    return _aggiungi_piede_xlsx(dati, note, per_flusso, testo, c["impronta"])


# ── Produzione, archivio dei report prodotti ────────────────────────────────


def nome_file(codice: str, dal: date, al: date, formato: str) -> str:
    return f"registro-{codice}-{dal:%Y%m%d}-{al:%Y%m%d}.{formato}"


def produci(codice: str, dal: date, al: date, formato: str = "pdf", utente: str = "", etichetta: str = "") -> dict:
    """L'unico punto che costruisce il file di un report: torna byte, nome, tipo, impronta, righe e filtri."""
    rep = PER_CODICE[codice]
    if formato not in rep.formati:
        formato = rep.formati[0]
    if codice == "pacchetto":
        dati, impronta_, righe = pacchetto(dal, al, utente, etichetta)
        filtri = f"Periodo: {etichetta + ' ' if etichetta else ''}dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
    elif codice == "verifica":
        c, v = calcola_verifica(al)
        from . import report

        dati = report.pdf(c, v) if formato == "pdf" else verifica_xlsx(c, utente)
        impronta_, righe = c["impronta"], len(c["amministratori"])
        filtri = f"Anno {al.year} · numeri dai riepiloghi mensili dell'archivio"
    else:
        r = calcola(codice, dal, al, etichetta)
        dati = xlsx(r, utente) if formato == "xlsx" else pdf(r, utente)
        impronta_, righe, filtri = r["impronta"], r["totale"], f"Periodo: {r['periodo']} · {r['filtri']}"
    return {"codice": codice, "titolo": rep.titolo, "dal": dal, "al": al, "formato": formato, "dati": dati,
            "nome": nome_file(codice, al.replace(month=1, day=1) if codice == "verifica" else dal, al, formato),
            "content_type": CONTENT_TYPE[formato], "impronta": impronta_, "righe": righe, "filtri": filtri}


def salva(p: dict, utente: str = "", origine: str = "pagina", destinatari=()) -> "ReportProdotto":  # noqa: F821
    """Conserva il report prodotto: riga con le impronte e file nello storage privato cifrato."""
    from django.core.files.base import ContentFile

    from .models import ReportProdotto

    rp = ReportProdotto(codice=p["codice"], titolo=p["titolo"], dal=p["dal"], al=p["al"], formato=p["formato"],
                        righe=p["righe"], filtri=p["filtri"][:500], impronta=p["impronta"], creato_da=utente[:150],
                        origine=origine, destinatari=", ".join(destinatari)[:1000],
                        impronta_file=hashlib.sha256(p["dati"]).hexdigest(), dimensione=len(p["dati"]))
    try:
        rp.file.save(p["nome"], ContentFile(p["dati"]), save=False)
    except Exception:  # noqa: BLE001 - il download non si ferma: resta la riga con le impronte
        logger.exception("Registro accessi: file del report %s non salvato", p["nome"])
    rp.save()
    return rp


def mesi_file(codice: str | None = None, imp=None) -> int:
    """Per quanti mesi si tiene il file di un report: quanto il più breve dei flussi da cui legge i dati (R11).

    Senza codice: il più breve tra tutti i report (per la nota della pagina Report).
    """
    if imp is None:
        from .models import Impostazioni

        imp = Impostazioni.corrente()
    rep = PER_CODICE.get(codice) if codice else None
    elenco = rep.flussi if rep else {f for r in REPORT for f in r.flussi}
    return min(flussi.mesi(f, imp) for f in elenco)


def mesi_file_massimo(imp=None) -> int:
    """Il più lungo tra i report (per la nota della pagina Report: «da X a Y mesi»)."""
    return max(mesi_file(r.codice, imp) for r in REPORT)


def limite_file(codice: str, oggi: date, imp=None) -> date:
    """Primo giorno di creazione da tenere per i file di un report: quello del suo flusso più breve."""
    rep = PER_CODICE.get(codice)
    elenco = rep.flussi if rep else (flussi.ADS,)
    return max(flussi.limite(f, oggi, imp) for f in elenco)


def pulisci_file(oggi: date | None = None) -> int:
    """Toglie i file dei report oltre la conservazione del più breve dei loro flussi; righe e impronte restano."""
    from .models import Impostazioni, ReportProdotto

    oggi = oggi or timezone.localdate()
    imp = Impostazioni.corrente()
    tolti = 0
    for codice in ReportProdotto.objects.filter(file_tolto_il__isnull=True).exclude(file="").values_list(
            "codice", flat=True).distinct():
        limite = limite_file(codice, oggi, imp)
        for rp in ReportProdotto.objects.filter(codice=codice, creato_il__date__lt=limite,
                                                file_tolto_il__isnull=True).exclude(file=""):
            try:
                rp.file.delete(save=False)
            except Exception:  # noqa: BLE001 - si riprova il giorno dopo
                logger.exception("Registro accessi: file del report %s non tolto", rp.pk)
                continue
            ReportProdotto.objects.filter(pk=rp.pk).update(file="", file_tolto_il=timezone.now())
            tolti += 1
    return tolti


# ── Pacchetto per l'auditor ──────────────────────────────────────────────────


def pacchetto(dal: date, al: date, utente: str = "", etichetta: str = "") -> tuple[bytes, str, int]:
    """Zip per l'auditor: i report tabellari in PDF ed Excel, la verifica annuale, i sigilli del periodo,
    l'indice (INDICE.txt), le impronte (SHA256SUMS.txt, formato di ``sha256sum -c``) e MANIFEST.json.
    Torna (byte, impronta del manifest, righe totali)."""
    from .models import SigilloGiorno

    buf = io.BytesIO()
    manifest, righe = [], 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def aggiungi(nome: str, dati: bytes, descrizione: str):
            z.writestr(nome, dati)
            manifest.append({"file": nome, "sha256": hashlib.sha256(dati).hexdigest(), "contenuto": descrizione})

        for codice in TABELLARI:
            r = calcola(codice, dal, al, etichetta)
            righe += r["totale"]
            aggiungi(f"{codice}.pdf", pdf(r, utente), f"{r['titolo']}, {r['totale']} righe (impronta del contenuto {r['impronta']})")
            aggiungi(f"{codice}.xlsx", xlsx(r, utente), f"{r['titolo']} in Excel")
        c, v = calcola_verifica(al)
        from . import report

        aggiungi(f"verifica-{al.year}.pdf", report.pdf(c, v), f"Verifica annuale {al.year} (impronta {c['impronta']})")
        aggiungi(f"verifica-{al.year}.xlsx", verifica_xlsx(c, utente), f"Verifica annuale {al.year} in Excel")
        sigilli = [json.loads(archivio.meta_sigillo(s)) for s in
                   SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al).order_by("giorno", "flusso")]
        aggiungi("sigilli.json", json.dumps(sigilli, ensure_ascii=False, indent=2).encode("utf-8"),
                 f"{len(sigilli)} sigilli del periodo, con le regole per verificarli")
        ora = timezone.localtime()
        periodo = f"{etichetta + ' ' if etichetta else ''}dal {dal:%d/%m/%Y} al {al:%d/%m/%Y}"
        indice = ["Registro accessi - pacchetto per l'auditor", f"Periodo: {periodo}",
                  f"Generato il {ora:%d/%m/%Y %H:%M}" + (f" da {utente}" if utente else ""), "",
                  "Contenuto:"] + [f"- {m['file']}: {m['contenuto']}" for m in manifest] + [
                  "", "SHA256SUMS.txt: impronta SHA-256 di ogni file (controllo: sha256sum -c SHA256SUMS.txt).",
                  "MANIFEST.json: lo stesso elenco in JSON, con periodo e autore.",
                  "Ogni PDF ed Excel porta in fondo lo stato dei sigilli del periodo per flusso e l'impronta del contenuto."]
        z.writestr("INDICE.txt", "\n".join(indice) + "\n")
        z.writestr("SHA256SUMS.txt", "".join(f"{m['sha256']}  {m['file']}\n" for m in manifest))
        testo = json.dumps({"periodo": {"dal": dal.isoformat(), "al": al.isoformat(), "etichetta": etichetta},
                            "generato_il": timezone.now().isoformat(), "da": utente, "file": manifest},
                           ensure_ascii=False, indent=2).encode("utf-8")
        z.writestr("MANIFEST.json", testo)
    return buf.getvalue(), hashlib.sha256(testo).hexdigest(), righe


# ── Invio programmato ────────────────────────────────────────────────────────


def invii() -> list:
    """Un invio per ogni report (spento finché non lo si accende), nell'ordine della pagina."""
    from .models import InvioReport

    esistenti = {i.codice: i for i in InvioReport.objects.all()}
    return [esistenti.get(r.codice) or InvioReport(codice=r.codice) for r in REPORT]


def destinatari_invio(codice: str, testo: str) -> tuple[list[str], list[str]]:
    """(destinatari validi, scartati). Per i report che controllano gli amministratori i loro indirizzi si scartano."""
    from . import ricevute

    tutti = ricevute.leggi_indirizzi(testo)
    scartati = set(ricevute.indirizzi_non_validi(tutti))
    if PER_CODICE[codice].controlla_ads:
        scartati |= set(ricevute.indirizzi_di_amministratori(tutti))
    return [i for i in tutti if i not in scartati], sorted(scartati)


def invia(inv, oggi: date | None = None) -> dict:
    """Manda il report dell'ultimo periodo chiuso della frequenza, se non già mandato. Messaggio costruito qui
    (non con ``send_hub_mail``): le regole dei flussi mail non devono poter aggiungere destinatari."""
    from django.conf import settings
    from django.core.mail import EmailMultiAlternatives

    from core.email_utils import email_facts_table, render_hub_email_html

    from . import consultazioni
    from .models import InvioReport

    oggi = oggi or timezone.localdate()
    dal, al, etichetta = periodo_chiuso(inv.frequenza, oggi)
    if inv.ultimo_al and inv.ultimo_al >= al:
        return {"codice": inv.codice, "inviato": False, "motivo": "già mandato"}
    a, scartati = destinatari_invio(inv.codice, inv.destinatari)
    if not a:
        InvioReport.objects.filter(pk=inv.pk).update(ultimo_esito="Non inviato: nessun destinatario valido."
                                                     + (f" Scartati: {', '.join(scartati)}." if scartati else ""))
        return {"codice": inv.codice, "inviato": False, "motivo": "nessun destinatario valido", "scartati": scartati}
    p = produci(inv.codice, dal, al, inv.formato, "invio programmato", etichetta)
    oggetto = f"Registro accessi: {p['titolo']} · {etichetta}"
    fatti = [("Report", p["titolo"]), ("Periodo", f"{etichetta} (dal {dal:%d/%m/%Y} al {al:%d/%m/%Y})"),
             ("Righe", str(p["righe"])), ("Impronta SHA-256 del contenuto", p["impronta"])]
    testo = ("Invio programmato del Registro accessi di NOVICROM HUB.\n\n"
             + "\n".join(f"{k}: {v}" for k, v in fatti)
             + "\n\nIl file allegato porta in fondo lo stato dei sigilli del periodo per flusso.")
    html = render_hub_email_html("<p>Invio programmato del Registro accessi.</p>" + email_facts_table(fatti)
                                 + "<p>Il file allegato porta in fondo lo stato dei sigilli del periodo per flusso.</p>",
                                 title=p["titolo"], email_type="Registro accessi")
    msg = EmailMultiAlternatives(oggetto, testo, getattr(settings, "DEFAULT_FROM_EMAIL", None) or None, a)
    msg.attach_alternative(html, "text/html")
    msg.attach(p["nome"], p["dati"], p["content_type"])
    try:
        msg.send()
    except Exception as exc:  # noqa: BLE001 - si riprova il giorno dopo dallo stesso periodo
        InvioReport.objects.filter(pk=inv.pk).update(ultimo_esito=f"Invio non riuscito: {exc}"[:500])
        logger.exception("Registro accessi: invio programmato %s non riuscito", inv.codice)
        return {"codice": inv.codice, "inviato": False, "motivo": str(exc)[:200]}
    rp = salva(p, "invio programmato", "invio", a)
    InvioReport.objects.filter(pk=inv.pk).update(
        ultimo_al=al, ultimo_invio_il=timezone.now(),
        ultimo_esito=(f"Inviato a {len(a)} destinatari: {etichetta}."
                      + (f" Scartati: {', '.join(scartati)}." if scartati else ""))[:500])
    consultazioni.registra(None, "registro_log_report_inviato", {
        "report": inv.codice, "formato": p["formato"], "dal": dal, "al": al, "righe": p["righe"],
        "impronta": p["impronta"], "destinatari": a, "scartati": scartati, "prodotto": rp.pk})
    return {"codice": inv.codice, "inviato": True, "destinatari": a, "scartati": scartati, "impronta": p["impronta"]}


def invia_programmati(oggi: date | None = None) -> dict:
    """``registro_log_report`` (ogni mattina): gli invii accesi, poi la pulizia dei file vecchi dei report."""
    from .models import InvioReport

    esiti = [invia(inv, oggi) for inv in InvioReport.objects.filter(attivo=True).order_by("codice")]
    return {"invii": esiti, "file_tolti": pulisci_file(oggi)}
