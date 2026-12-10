"""Prova a confronto della lettura delle SMO cartacee (n.45-47): modello interno contro Claude Sonnet 5.5.

Prende al massimo ``MAX_SCHEDE`` SMO cartacee GIÀ TRASCRITTE da una persona (la trascrizione è la verità), le fa
leggere al modello di visione interno (Ollama, ``lettura_ai``) e a Claude (Messages API) con lo stesso prompt e
confronta campo per campo. Non scrive niente nel database: le proposte salvate nelle schede restano com'erano.

Spenta di default (``SMO_CONFRONTO_AI_ATTIVO``). Le scansioni mandate a Claude ESCONO dall'azienda: si lancia solo
con l'ok aziendale. Comando: ``manage.py confronto_lettura_smo`` (prima ``--prova-a-secco``).
"""
from __future__ import annotations

import base64
import csv
import difflib
import json
import re
import time
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone

from . import archivio, lettura_ai, simboli
from .models import SmoCartacea

MAX_SCHEDE = 20                       # limite rigido: oltre non parte
MODELLO_CLAUDE = "claude-sonnet-5-5"
# Prezzi Claude Sonnet 5.5 in dollari per milione di token (listino, dicembre 2026).
PREZZO_INPUT, PREZZO_OUTPUT = 2.0, 10.0
# Stima per scheda, per eccesso: una pagina A4 a 150 dpi (fino a ~4.800 token immagine), il prompt (~1.800)
# e la risposta JSON (~1.500).
TOKEN_INPUT_SCHEDA, TOKEN_OUTPUT_SCHEDA = 4800 + 1800, 1500
DPI_CLAUDE = 150
MAX_BYTE_IMMAGINE = 4_500_000         # sotto i 5 MB per immagine dell'API
RISPOSTA_MAX = lettura_ai.RISPOSTA_MAX
SOGLIA_TESTO_LUNGO = 0.9              # testi lunghi: «giusto» se simili almeno al 90% (dopo la normalizzazione)

# (campo della trascrizione umana, chiave della proposta AI, etichetta, tipo) — tipo: t testo, l testo lungo,
# b sì/no, d data. Le stesse coppie di ``trascrizione.DA_PROPOSTA`` più articolo e note.
CAMPI = (
    ("pn", "articolo", "Articolo (P/N)", "t"),
    ("esponente", "esp", "ESP", "t"),
    ("denominazione", "denominazione", "Denominazione", "t"),
    ("redattore_nome", "redattore", "Redattore", "t"),
    ("motivazione", "motivazione", "Motivazione", "l"),
    ("mod_attrezzatura", "attrezzatura_spuntata", "Attrezzatura spuntata", "b"),
    ("utensili", "attrezzatura_utensili", "Attrezzatura / utensili", "t"),
    ("mod_programma", "programma_spuntato", "Programma spuntato", "b"),
    ("programma", "programma", "Programma", "t"),
    ("mod_ciclo", "ciclo_spuntato", "Ciclo spuntato", "b"),
    ("ciclo_fasi", "ciclo_fasi", "Ciclo / fasi", "t"),
    ("descrizione", "descrizione", "Descrizione", "l"),
    ("note", "note", "Note", "l"),
    ("metodo_controllo", "metodo_controllo", "Metodo di controllo", "l"),
    ("data_redattore", "data_redattore_iso", "Data redattore", "d"),
    ("data_esecutore", "data_esecutore_iso", "Data esecutore", "d"),
    ("eseguita_da_nome", "timbro_esecutore", "Esecutore (nome/timbro)", "t"),
    ("data_cqu", "data_cqu_iso", "Data CQU", "d"),
    ("verificata_da_nome", "timbro_cqu", "CQU (nome/timbro)", "t"),
)
MODELLI = ("interno", "claude")


class ConfrontoNonPossibile(Exception):
    """Manca qualcosa per partire: il messaggio dice cosa."""


def attivo() -> bool:
    return bool(getattr(settings, "SMO_CONFRONTO_AI_ATTIVO", False))


def chiave_presente() -> bool:
    return bool((getattr(settings, "ANTHROPIC_API_KEY", "") or "").strip())


def interno_disponibile() -> bool:
    return bool(lettura_ai.modello() and getattr(settings, "OLLAMA_BASE_URL", ""))


def costo_stimato(n: int) -> float:
    """Dollari, per eccesso, per far leggere ``n`` schede a Claude."""
    return n * (TOKEN_INPUT_SCHEDA * PREZZO_INPUT + TOKEN_OUTPUT_SCHEDA * PREZZO_OUTPUT) / 1_000_000


def costo_reale(token_in: int, token_out: int) -> float:
    return (token_in * PREZZO_INPUT + token_out * PREZZO_OUTPUT) / 1_000_000


def schede(n: int = MAX_SCHEDE, ids: list[int] | None = None) -> list[SmoCartacea]:
    """Le SMO cartacee già trascritte, le più recenti prima (o quelle indicate). Mai più di ``MAX_SCHEDE``."""
    if n < 1 or n > MAX_SCHEDE:
        raise ConfrontoNonPossibile(f"Il numero di schede va da 1 a {MAX_SCHEDE}.")
    if ids and len(ids) > MAX_SCHEDE:
        raise ConfrontoNonPossibile(f"Al massimo {MAX_SCHEDE} schede.")
    qs = SmoCartacea.objects.filter(scheda__isnull=False, presente=True).select_related("scheda")
    if ids:
        qs = qs.filter(pk__in=ids)
    return list(qs.order_by("-trascritta_il", "-pk")[:n])


# ── Verità e confronto ────────────────────────────────────────────────────────────────────────────────────

def verita(c: SmoCartacea) -> dict:
    """La trascrizione della persona, con le stesse chiavi della proposta AI."""
    from .trascrizione import iniziali

    val, _ = iniziali(c)
    out = {}
    for campo, chiave, _, tipo in CAMPI:
        v = val.get(campo)
        if tipo == "b":
            out[chiave] = bool(v)
        elif tipo == "d":
            out[chiave] = v.isoformat() if v else ""
        else:
            out[chiave] = v or ""
    return out


def _norm(v) -> str:
    t = simboli.normalizza(" ".join(str(v or "").split())).upper()
    return re.sub(r"[\s.,;:]+$", "", t)


def confronta(tipo: str, umano, letto) -> tuple[bool, float]:
    """(giusto, somiglianza 0-1). Vuoto contro vuoto è giusto; un valore dove la persona non ha scritto niente no."""
    if tipo == "b":
        ok = bool(umano) == bool(letto) if letto is not None else not umano
        return ok, 1.0 if ok else 0.0
    a, b = _norm(umano), _norm(letto)
    if a == b:
        return True, 1.0
    if not a or not b:
        return False, 0.0
    sim = difflib.SequenceMatcher(None, a, b).ratio()
    return (tipo == "l" and sim >= SOGLIA_TESTO_LUNGO), round(sim, 3)


# ── Letture ───────────────────────────────────────────────────────────────────────────────────────────────

def _immagini_claude(percorso) -> list[tuple[str, str]]:
    """(media_type, base64) della prima pagina, raddrizzata come per il modello interno; JPEG sotto i 5 MB."""
    import fitz

    out = []
    with fitz.open(str(percorso)) as doc:
        for i in range(min(len(doc), lettura_ai.MAX_PAGINE)):
            pg = doc[i]
            giro = 90 if pg.rect.width > pg.rect.height else 0
            for dpi, qualita in ((DPI_CLAUDE, 85), (120, 75), (100, 70)):
                pix = pg.get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72).prerotate(giro))
                dati = pix.tobytes("jpg", jpg_quality=qualita)
                if len(dati) <= MAX_BYTE_IMMAGINE:
                    break
            out.append(("image/jpeg", base64.b64encode(dati).decode()))
    return out


def _client():
    try:
        import anthropic
    except ImportError as e:  # pacchetto non installato nel venv di chi lancia la prova
        raise ConfrontoNonPossibile("Manca il pacchetto «anthropic»: pip install anthropic") from e
    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY.strip(), max_retries=2, timeout=180)


def _json_dal_testo(testo: str) -> dict:
    testo = (testo or "").strip()
    m = re.search(r"\{.*\}", testo, re.S)
    return json.loads(m.group(0) if m else testo)


def chiedi_claude(client, immagini: list[tuple[str, str]]) -> tuple[dict, int, int]:
    """(proposta grezza, token input, token output). Stesso prompt del modello interno."""
    contenuto = [{"type": "image", "source": {"type": "base64", "media_type": mt, "data": dati}} for mt, dati in immagini]
    contenuto.append({"type": "text", "text": lettura_ai.PROMPT})
    r = client.messages.create(model=MODELLO_CLAUDE, max_tokens=RISPOSTA_MAX,
                               messages=[{"role": "user", "content": contenuto}])
    testo = "".join(getattr(b, "text", "") for b in r.content if getattr(b, "type", "") == "text")
    return _json_dal_testo(testo), int(r.usage.input_tokens or 0), int(r.usage.output_tokens or 0)


def chiedi_interno(percorso) -> dict:
    """Stessa chiamata della trascrizione assistita, senza salvare niente nella scheda."""
    return lettura_ai._chiedi(lettura_ai._immagini(percorso))


# ── Prova ─────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Esito:
    righe: list[dict] = field(default_factory=list)       # una per scheda × campo
    errori: list[dict] = field(default_factory=list)      # una per scheda × modello non riuscito
    secondi: dict = field(default_factory=lambda: {m: 0.0 for m in MODELLI})
    token_in: int = 0
    token_out: int = 0
    modelli: tuple = MODELLI

    def riepilogo(self) -> list[dict]:
        out = []
        for m in self.modelli:
            fatte = [r for r in self.righe if r.get(f"{m}_letto") is not None]
            giusti = sum(1 for r in fatte if r[f"{m}_giusto"])
            out.append({"modello": m, "campi": len(fatte), "giusti": giusti,
                        "percentuale": round(100 * giusti / len(fatte), 1) if fatte else None,
                        "errori": sum(1 for e in self.errori if e["modello"] == m),
                        "secondi": round(self.secondi.get(m, 0.0), 1)})
        return out

    def per_campo(self) -> list[dict]:
        out = []
        for _, chiave, etichetta, _ in CAMPI:
            riga = {"campo": etichetta}
            for m in self.modelli:
                fatte = [r for r in self.righe if r["chiave"] == chiave and r.get(f"{m}_letto") is not None]
                riga[m] = round(100 * sum(1 for r in fatte if r[f"{m}_giusto"]) / len(fatte), 1) if fatte else None
            out.append(riga)
        return out


def controlla(elenco: list[SmoCartacea], modelli=MODELLI, *, a_secco: bool) -> list[str]:
    """Cosa manca per partire (vuoto = si parte). La prova a secco non chiede l'interruttore né la chiave."""
    manca = []
    if not elenco:
        manca.append("Nessuna SMO cartacea trascritta da confrontare.")
    if a_secco:
        return manca
    if not attivo():
        manca.append("La prova è spenta: SMO_CONFRONTO_AI_ATTIVO=1 nel .env del server (e riavvio).")
    if "claude" in modelli and not chiave_presente():
        manca.append("Manca ANTHROPIC_API_KEY nel .env.")
    if "interno" in modelli and not interno_disponibile():
        manca.append("Modello interno non impostato (SMO_AI_MODELLO_VISIONE / OLLAMA_BASE_URL).")
    if not archivio.attivo():
        manca.append("Archivio cartaceo non impostato (SMO_ARCHIVIO_CARTACEO_ROOT).")
    return manca


def esegui(elenco: list[SmoCartacea], modelli=MODELLI, *, avanzamento=None) -> Esito:
    """Legge ogni scheda con i modelli scelti e confronta. Una scheda che non riesce si segna e si va avanti."""
    esito = Esito(modelli=tuple(modelli))
    client = _client() if "claude" in modelli else None
    for n, c in enumerate(elenco, start=1):
        vero = verita(c)
        letture: dict[str, dict | None] = {m: None for m in MODELLI}
        p = archivio.percorso_file(c)
        for m in modelli:
            inizio = time.monotonic()
            try:
                if p is None:
                    raise FileNotFoundError("file fuori dalla cartella dell'archivio")
                if m == "claude":
                    grezza, t_in, t_out = chiedi_claude(client, _immagini_claude(p))
                    esito.token_in += t_in
                    esito.token_out += t_out
                else:
                    grezza = chiedi_interno(p)
                letture[m] = lettura_ai.normalizza(grezza)
            except ConfrontoNonPossibile:
                raise
            except Exception as e:  # una scheda non riuscita non ferma la prova
                esito.errori.append({"scheda": c.pk, "file": c.nome_file, "modello": m,
                                     "errore": f"{type(e).__name__}: {e}"[:300]})
            esito.secondi[m] += time.monotonic() - inizio
        for _, chiave, etichetta, tipo in CAMPI:
            riga = {"scheda": c.pk, "smo": c.scheda.numero if c.scheda_id else "", "pn": c.pn, "file": c.nome_file,
                    "chiave": chiave, "campo": etichetta, "umano": vero[chiave]}
            for m in MODELLI:
                letto = letture[m]
                if letto is None:
                    riga[f"{m}_letto"], riga[f"{m}_giusto"], riga[f"{m}_somiglianza"] = None, None, None
                    continue
                v = letto.get(chiave)
                riga[f"{m}_letto"] = v if v is not None else ""
                riga[f"{m}_giusto"], riga[f"{m}_somiglianza"] = confronta(tipo, vero[chiave], v)
            esito.righe.append(riga)
        if avanzamento:
            avanzamento(n, len(elenco), c)
    return esito


def _testo(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "sì" if v else "no"
    return str(v)


def scrivi(esito: Esito, percorso: str) -> str:
    """Excel (.xlsx: Riepilogo, Per campo, Campi, Errori) o CSV (.csv: solo i campi). Ritorna il percorso."""
    intest = ["Scheda", "SMO", "P/N", "File", "Campo", "Trascrizione umana"]
    for m in esito.modelli:
        intest += [f"{m}: letto", f"{m}: giusto", f"{m}: somiglianza"]

    def riga(r):
        out = [r["scheda"], r["smo"], r["pn"], r["file"], r["campo"], _testo(r["umano"])]
        for m in esito.modelli:
            g = r[f"{m}_giusto"]
            out += [_testo(r[f"{m}_letto"]), "" if g is None else ("sì" if g else "no"),
                    "" if r[f"{m}_somiglianza"] is None else r[f"{m}_somiglianza"]]
        return out

    if percorso.lower().endswith(".csv"):
        with open(percorso, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(intest)
            for r in esito.righe:
                w.writerow(riga(r))
        return percorso

    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Riepilogo"
    ws.append(["Prova a confronto della lettura SMO", timezone.localtime().strftime("%d/%m/%Y %H:%M")])
    ws.append([])
    ws.append(["Modello", "Campi confrontati", "Giusti", "% giusti", "Schede non riuscite", "Secondi"])
    nomi = {"interno": f"Interno ({lettura_ai.modello() or '—'})", "claude": f"Claude ({MODELLO_CLAUDE})"}
    for r in esito.riepilogo():
        ws.append([nomi[r["modello"]], r["campi"], r["giusti"], r["percentuale"], r["errori"], r["secondi"]])
    ws.append([])
    if "claude" in esito.modelli:
        ws.append(["Token Claude (input / output)", esito.token_in, esito.token_out,
                   f"costo ≈ {costo_reale(esito.token_in, esito.token_out):.2f} $"])
    ws.append(["Regola", "Giusto = uguale alla trascrizione dopo maiuscole, spazi e simboli uniformati; testi lunghi "
                         f"(motivazione, descrizione, note, metodo) giusti se simili almeno al {SOGLIA_TESTO_LUNGO:.0%}. "
                         "Vuoto contro vuoto è giusto; un valore dove la persona non ha scritto niente no."])
    for cella in ws[3]:
        cella.font = Font(bold=True)
    pc = wb.create_sheet("Per campo")
    pc.append(["Campo"] + [f"% giusti {nomi[m]}" for m in esito.modelli])
    for r in esito.per_campo():
        pc.append([r["campo"]] + [r[m] for m in esito.modelli])
    ca = wb.create_sheet("Campi")
    ca.append(intest)
    for r in esito.righe:
        ca.append(riga(r))
    er = wb.create_sheet("Errori")
    er.append(["Scheda", "File", "Modello", "Errore"])
    for e in esito.errori:
        er.append([e["scheda"], e["file"], e["modello"], e["errore"]])
    for foglio in (pc, ca, er):
        for cella in foglio[1]:
            cella.font = Font(bold=True)
    wb.save(percorso)
    return percorso
