"""Lettura con l'AI delle SMO cartacee scritte a mano (modello di visione sul server Ollama interno).

L'OCR del server legge lo stampato ma non la calligrafia: qui un modello di visione (``SMO_AI_MODELLO_VISIONE``,
default ``qwen3-vl:8b-instruct`` su ``OLLAMA_BASE_URL``) guarda la scansione e **propone** i campi del MOD.003.
La proposta resta in ``SmoCartacea.proposta`` e non è mai un dato: diventa una SMO del portale solo quando una
persona la confronta con il PDF e salva («Trascrivi», ``smo/trascrizione.py``). Le scansioni non escono
dall'azienda: il server AI è in rete interna.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import time
import urllib.error
import urllib.request
from datetime import date

from django.conf import settings
from django.utils import timezone

from . import archivio
from .models import SmoCartacea, SmoImpostazioni

logger = logging.getLogger(__name__)

DPI = 150
MAX_PAGINE = 2                 # la scheda è una pagina; la seconda a volte è il retro o un allegato
TIMEOUT_RICHIESTA = 240        # secondi per scheda (in prova ~25 s con il modello 8b)

# Campi chiesti al modello: (chiave, tipo, lunghezza massima). Tipo: t testo, b sì/no, d data.
CAMPI = (
    ("redattore", "t", 200), ("articolo", "t", 100), ("denominazione", "t", 200), ("esp", "t", 20),
    ("motivazione", "t", 4000),
    ("attrezzatura_spuntata", "b", 0), ("attrezzatura_utensili", "t", 300),
    ("programma_spuntato", "b", 0), ("programma", "t", 120),
    ("ciclo_spuntato", "b", 0), ("ciclo_fasi", "t", 200),
    ("allegati", "t", 1000), ("note", "t", 2000), ("descrizione", "t", 4000),
    ("data_redattore", "d", 0), ("firma_redattore", "b", 0),
    ("data_esecutore", "d", 0), ("firma_esecutore", "b", 0), ("timbro_esecutore", "t", 200),
    ("metodo_controllo", "t", 4000),
    ("data_cqu", "d", 0), ("firma_cqu", "b", 0), ("timbro_cqu", "t", 200),
    ("revisione_modulo", "t", 60),
)
CHIAVI = tuple(c[0] for c in CAMPI)

PROMPT = """Questa è la scansione di un modulo «Scheda modifica lavorazioni - SMO» (MOD. 003) compilato a mano.
Trascrivi SOLO quello che leggi con certezza, parola per parola, in maiuscolo come è scritto.
Se un campo è vuoto metti null. Se è illeggibile metti null e aggiungi la chiave a "incerti". Non indovinare,
non completare, non correggere. Rispondi solo con un JSON con queste chiavi:
redattore, articolo, denominazione, esp,
motivazione (testo della riga «Motivazione modifica»),
attrezzatura_spuntata (true/false: casella «Attrezzatura / Utensili» segnata), attrezzatura_utensili (testo),
programma_spuntato (true/false), programma (testo), ciclo_spuntato (true/false), ciclo_fasi (testo),
allegati, note, descrizione (testo di «Descrizione modifica»),
data_redattore (come scritta, es. 29/01/2020), firma_redattore (true/false: c'è una firma o un timbro),
data_esecutore, firma_esecutore (true/false), timbro_esecutore (testo del timbro o nome, se leggibile),
metodo_controllo (testo), data_cqu, firma_cqu (true/false), timbro_cqu (testo del timbro o nome, se leggibile),
revisione_modulo (il piè di pagina, es. «MOD. 003 – SMO – Rev. 3»),
incerti (elenco delle chiavi lette con dubbio)."""


class ServerNonRaggiungibile(Exception):
    """Il server AI non risponde: si ferma il giro senza segnare le schede."""


def modello() -> str:
    return (getattr(settings, "SMO_AI_MODELLO_VISIONE", "") or "").strip()


def attiva() -> bool:
    return bool(modello() and getattr(settings, "OLLAMA_BASE_URL", "") and archivio.attivo())


def _immagini(percorso) -> list[str]:
    import fitz

    with fitz.open(str(percorso)) as doc:
        return [base64.b64encode(doc[i].get_pixmap(dpi=DPI).tobytes("png")).decode()
                for i in range(min(len(doc), MAX_PAGINE))]


def _chiedi(immagini: list[str]) -> dict:
    corpo = {
        "model": modello(), "stream": False, "format": "json", "keep_alive": "10m",
        "options": {"temperature": 0},
        "messages": [{"role": "user", "content": PROMPT, "images": immagini}],
    }
    req = urllib.request.Request(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/chat",
                                 data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_RICHIESTA) as r:
            risposta = json.load(r)
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        raise ServerNonRaggiungibile(str(e)) from e
    testo = (risposta.get("message") or {}).get("content") or ""
    return json.loads(testo)


def _data(testo: str) -> str:
    """«29/01/2020», «18/02/20», «3.4.19» → ISO; '' se non è una data sicura (la data scritta resta comunque)."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2}|\d{4})\s*", testo or "")
    if not m:
        return ""
    g, me, a = (int(x) for x in m.groups())
    if a < 100:
        a += 2000 if a <= timezone.localdate().year % 100 else 1900
    try:
        d = date(a, me, g)
    except ValueError:
        return ""
    return d.isoformat() if date(1980, 1, 1) <= d <= timezone.localdate() else ""


def normalizza(grezza: dict) -> dict:
    """Solo le chiavi note, tipi puliti e lunghezze nei limiti. Le date restano come scritte (+ ``<chiave>_iso``)."""
    out: dict = {}
    if not isinstance(grezza, dict):
        return out
    for chiave, tipo, lung in CAMPI:
        v = grezza.get(chiave)
        if tipo == "b":
            out[chiave] = v if isinstance(v, bool) else None
            continue
        if v is None or isinstance(v, (dict, list)):
            v = ""
        v = " ".join(str(v).split()).strip()
        if v.lower() in ("null", "none", "n/a", "-", "—"):
            v = ""
        if tipo == "d":
            out[chiave] = v[:30]
            out[f"{chiave}_iso"] = _data(v)
        else:
            out[chiave] = v[:lung]
    incerti = grezza.get("incerti") or []
    if isinstance(incerti, str):
        incerti = [incerti]
    puliti = []
    for x in incerti if isinstance(incerti, list) else []:
        k = str(x).strip().split(" ")[0].split("(")[0].strip().lower()
        if k in CHIAVI and k not in puliti:
            puliti.append(k)
    out["incerti"] = puliti
    return out


def leggi_una(s: SmoCartacea) -> SmoCartacea:
    """Propone i campi di una scheda e li salva in ``s.proposta``. ``ServerNonRaggiungibile`` passa sopra."""
    p = archivio.percorso_file(s)
    s.proposta_modello = modello()[:80]
    s.proposta_il = timezone.now()
    try:
        if p is None:
            raise FileNotFoundError("file fuori dalla cartella dell'archivio")
        s.proposta = normalizza(_chiedi(_immagini(p)))
        s.proposta_errore = ""
    except ServerNonRaggiungibile:
        raise
    except Exception as e:  # file illeggibile, JSON non valido: si segna e si va avanti
        logger.warning("SMO cartacea %s: lettura AI non riuscita", s.pk, exc_info=True)
        s.proposta, s.proposta_errore = {}, f"{type(e).__name__}: {e}"[:500]
    s.save(update_fields=["proposta", "proposta_modello", "proposta_il", "proposta_errore"])
    return s


def da_leggere():
    return (SmoCartacea.objects.filter(presente=True, scheda__isnull=True, scartata_motivo="", proposta_il__isnull=True)
            .order_by("-data_file", "pk"))


def leggi(minuti: int = 13) -> dict:
    """Un giro: legge le schede senza proposta, dalle più recenti, finché c'è tempo. Esito nelle Impostazioni."""
    n = {"lette": 0, "errori": 0, "rimaste": 0, "server": ""}
    if not attiva():
        n["server"] = "lettura con l'AI spenta (modello o cartella non impostati)"
    else:
        fine = time.monotonic() + minuti * 60
        # Prima gli id, poi una scheda alla volta: niente query aperta per tutto il giro mentre si salva
        # (SQL Server: «connessione occupata» / HY010) e niente blocchi lunghi sulla tabella.
        for pk in list(da_leggere().values_list("pk", flat=True)[:500]):
            if time.monotonic() >= fine:
                break
            s = SmoCartacea.objects.filter(pk=pk, proposta_il__isnull=True, scheda__isnull=True).first()
            if s is None:
                continue
            try:
                leggi_una(s)
            except ServerNonRaggiungibile as e:
                n["server"] = f"server AI non raggiungibile ({e})"[:300]
                break
            n["lette"] += 1
            n["errori"] += bool(s.proposta_errore)
    n["rimaste"] = da_leggere().count()
    imp = SmoImpostazioni.attuali()
    imp.ai_letto_il = timezone.now()
    imp.ai_esito = (
        f"{n['lette']} schede lette con {modello() or 'nessun modello'}"
        + (f", {n['errori']} non riuscite" if n["errori"] else "")
        + (f"; ne restano {n['rimaste']}" if n["rimaste"] else "; nessuna in attesa")
        + (f". Fermata: {n['server']}." if n["server"] else ".")
    )
    imp.save(update_fields=["ai_letto_il", "ai_esito"])
    return n
