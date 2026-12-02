"""Report del Registro accessi (PROGETTO §5, R15): un periodo, nove report, PDF ed Excel con impronta.

Ogni report è una funzione ``(dal, al) -> {"colonne", "righe", "note"}``; :func:`calcola` aggiunge filtri,
stato dei sigilli del periodo e impronta SHA-256 del contenuto, così il PDF, l'Excel e il pacchetto per
l'auditor portano gli stessi numeri. Ogni download resta in :class:`ReportProdotto` e nelle consultazioni.

I report sugli eventi leggono il catalogo **con** gli eventi silenziati (completezza) e **senza** file,
stampe e USB (quelli restano nelle indagini); il limite di righe è scritto in testa al file.
"""
from __future__ import annotations

import hashlib
import io
import json
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from . import archivio, flussi, regole, sezioni

LIMITE = 5000


@dataclass(frozen=True)
class Report:
    codice: str
    titolo: str
    contenuto: str
    solo_chi_configura: bool = False


REPORT = (
    Report("falliti", "Accessi non riusciti", "Tentativi falliti e account bloccati su dispositivi, server, apparati, SQL Server e Microsoft 365."),
    Report("ads", "Attività degli amministratori", "Tutto ciò che hanno fatto gli account privilegiati e gli amministratori di sistema nominati."),
    Report("privilegi", "Modifiche ad account e gruppi privilegiati", "Account creati, eliminati, modificati; gruppi di amministratori, GPO, criteri del dominio."),
    Report("share", "Share negate", "Accessi negati alle cartelle condivise, per persona e cartella."),
    Report("integrita", "Integrità e continuità dell'archivio", "Sigilli per giorno e flusso, verifiche, copie e interruzioni della raccolta."),
    Report("consultazioni", "Chi ha consultato il registro", "Ricerche, eventi aperti, export, download e modifiche al registro.", True),
    Report("conservazione", "Conservazione e cancellazioni", "Durata per flusso, giorni eliminati a fine conservazione, operazioni di manutenzione."),
    Report("verifica", "Verifica annuale degli amministratori", "Verbale del Garante §4.4 per l'anno della fine del periodo."),
    Report("pacchetto", "Pacchetto per l'auditor (zip)", "Tutti i report del periodo in PDF ed Excel, i sigilli e l'elenco delle impronte.", True),
)
PER_CODICE = {r.codice: r for r in REPORT}
TABELLARI = ("falliti", "ads", "privilegi", "share", "integrita", "consultazioni", "conservazione")


def limiti(dal: date, al: date) -> tuple[datetime, datetime]:
    tz = timezone.get_current_timezone()
    return datetime.combine(dal, time.min, tzinfo=tz), datetime.combine(al + timedelta(days=1), time.min, tzinfo=tz)


def periodo_da(get, oggi: date | None = None) -> tuple[date, date]:
    """Periodo dalla querystring (``dal``/``al`` AAAA-MM-GG), di serie gli ultimi 30 giorni; mai oltre oggi."""
    oggi = oggi or timezone.localdate()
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
    return dal, al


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
    }


def testo_sigilli(s: dict) -> str:
    return (f"Sigilli del periodo: {s['giorni']} giorni sigillati su {s['attesi']}, {s['integri']} integri, "
            f"{s['non_integri']} non integri, {s['da_verificare']} da verificare"
            + (", sigilli con chiave presenti." if s["con_chiave"] else ", nessun sigillo con chiave."))


def impronta(dati: dict) -> str:
    testo = json.dumps(dati, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(testo.encode("utf-8")).hexdigest()


def calcola(codice: str, dal: date, al: date) -> dict:
    """Un report tabellare con filtri, stato dei sigilli e impronta del contenuto."""
    rep = PER_CODICE[codice]
    dati = FUNZIONI[codice](dal, al)
    totale = dati.get("totale", len(dati["righe"]))
    filtri = f"Periodo: dal {dal:%d/%m/%Y} al {al:%d/%m/%Y} · {totale} righe"
    if totale > len(dati["righe"]):
        filtri += f" (prime {len(dati['righe'])})"
    if codice in ("falliti", "ads", "privilegi", "share"):
        filtri += " · silenziati compresi · senza file, stampe e USB"
    s = sigilli_periodo(dal, al)
    contenuto = {"codice": codice, "dal": dal.isoformat(), "al": al.isoformat(), "colonne": dati["colonne"],
                 "righe": dati["righe"], "note": dati.get("note", [])}
    return {"report": rep, "codice": codice, "titolo": rep.titolo, "dal": dal, "al": al, "colonne": dati["colonne"],
            "righe": dati["righe"], "totale": totale, "note": dati.get("note", []), "filtri": filtri, "sigilli": s,
            "testo_sigilli": testo_sigilli(s), "impronta": impronta(contenuto), "generato_il": timezone.now()}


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


def pdf(r: dict, utente: str = "") -> bytes:
    from security.services.soc_pdf import _Doc

    d = _Doc(f"Registro accessi · {r['titolo']}", f"Dal {r['dal']:%d/%m/%Y} al {r['al']:%d/%m/%Y}", landscape=True)
    d.facts([("Filtri", r["filtri"]), ("Generato il", f"{timezone.localtime(r['generato_il']):%d/%m/%Y %H:%M}"),
             ("Da", utente or "-"), ("Sigilli", r["testo_sigilli"])])
    d.section(r["titolo"])
    d.table(r["colonne"], r["righe"], empty="Nessuna riga nel periodo.")
    if r["note"]:
        d.section("Note")
        for n in r["note"]:
            d.para(n)
    d.para(f"Impronta SHA-256 del contenuto: {r['impronta']}")
    return d.build()


def xlsx(r: dict, utente: str = "") -> bytes:
    from core.excel_export import build_xlsx_bytes

    righe = list(r["righe"])
    if r["note"]:
        righe += [[""], ["Note"]] + [[n] for n in r["note"]]
    righe += [[""], [f"Impronta SHA-256 del contenuto: {r['impronta']}"]]
    return build_xlsx_bytes(columns=r["colonne"], rows=righe, sheet_title=r["titolo"][:31],
                            title=f"Registro accessi · {r['titolo']}",
                            subtitle=f"{r['testo_sigilli']} Generato il {timezone.localtime(r['generato_il']):%d/%m/%Y %H:%M}"
                                     + (f" da {utente}" if utente else ""),
                            filters_label=r["filtri"])


def verifica_pdf(al: date) -> tuple[bytes, dict]:
    from . import report
    from .models import VerificaAnnuale

    c = report.riepilogo(al.year)
    return report.pdf(c, VerificaAnnuale.objects.filter(anno=al.year).first()), c


def pacchetto(dal: date, al: date, utente: str = "") -> tuple[bytes, str, int]:
    """Zip per l'auditor: i report tabellari in PDF ed Excel, la verifica annuale, i sigilli del periodo e un
    MANIFEST con l'impronta di ogni file. Torna (byte, impronta del manifest, righe totali)."""
    from .models import SigilloGiorno

    buf = io.BytesIO()
    manifest, righe = [], 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def aggiungi(nome: str, dati: bytes, descrizione: str):
            z.writestr(nome, dati)
            manifest.append({"file": nome, "sha256": hashlib.sha256(dati).hexdigest(), "contenuto": descrizione})

        for codice in TABELLARI:
            r = calcola(codice, dal, al)
            righe += r["totale"]
            aggiungi(f"{codice}.pdf", pdf(r, utente), f"{r['titolo']} (impronta del contenuto {r['impronta']})")
            aggiungi(f"{codice}.xlsx", xlsx(r, utente), r["titolo"])
        dati_verifica, c = verifica_pdf(al)
        aggiungi(f"verifica-{al.year}.pdf", dati_verifica, f"Verifica annuale {al.year} (impronta {c['impronta']})")
        sigilli = [json.loads(archivio.meta_sigillo(s)) for s in
                   SigilloGiorno.objects.filter(giorno__gte=dal, giorno__lte=al).order_by("giorno", "flusso")]
        aggiungi("sigilli.json", json.dumps(sigilli, ensure_ascii=False, indent=2).encode("utf-8"),
                 f"{len(sigilli)} sigilli del periodo, con le regole per verificarli")
        testo = json.dumps({"periodo": {"dal": dal.isoformat(), "al": al.isoformat()}, "generato_il": timezone.now().isoformat(),
                            "da": utente, "file": manifest}, ensure_ascii=False, indent=2).encode("utf-8")
        z.writestr("MANIFEST.json", testo)
    return buf.getvalue(), hashlib.sha256(testo).hexdigest(), righe
