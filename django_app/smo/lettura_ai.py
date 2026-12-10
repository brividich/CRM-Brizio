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

from . import archivio, simboli
from .models import SmoCartacea, SmoImpostazioni

logger = logging.getLogger(__name__)

DPI = 200
MAX_PAGINE = 1                 # la scheda è una pagina; la seconda è il retro o un allegato e confonde il modello
TIMEOUT_RICHIESTA = 300        # secondi per scheda
# Il contesto di default di Ollama (4096 token) non basta per una pagina a 200 dpi + la risposta: il testo si
# troncava e le proposte uscivano sbagliate.
CONTESTO = 16384
# Tetto ai token della risposta: con ``format: json`` il modello a volte non chiude il JSON e continua a
# scrivere spazi e a capo fino a riempire il contesto; la richiesta superava i 5 minuti e la scheda bloccava
# la coda (vedi ``TempoScaduto``). La risposta più lunga possibile (tutti i campi pieni) sta sotto i 3000 token.
RISPOSTA_MAX = 4096
# Una scheda che supera il tempo si riprova una volta, in coda alle altre; la seconda volta resta «non riuscita».
SEGNO_TEMPO = "Tempo scaduto"
# Due schede di fila oltre il tempo = server AI troppo lento o bloccato: il giro si ferma e riprova dopo.
TEMPO_DI_FILA = 2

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
    ("revisione_modulo", "t", 60), ("cliente", "t", 200),
)
# Campi di testo che finiscono in ``testo_ai`` (ricerca nell'archivio), nell'ordine in cui si leggono.
CAMPI_TESTO = ("articolo", "denominazione", "cliente", "redattore", "motivazione", "attrezzatura_utensili", "programma",
               "ciclo_fasi", "descrizione", "note", "allegati", "metodo_controllo", "timbro_esecutore", "timbro_cqu")
CHIAVI = tuple(c[0] for c in CAMPI)

PROMPT = """Questa è la scansione di un modulo SMO (MOD. 003) di Costruzioni Novicrom compilato a mano. Può essere:
- la Rev. 3 «Scheda modifica lavorazioni - SMO» (verticale), con i campi che hanno gli stessi nomi delle chiavi sotto;
- la vecchia Rev. 2 «Scheda di richiesta: 1) modifiche di lavorazione 2) variazione date di consegna»: lì
  articolo = «Dis. compless.», denominazione = «Denom. compless.», cliente = «Cliente», data_redattore = la «Data»
  accanto al Redattore, descrizione = il testo di «NOTE», programma = la riga «Programma» della tipologia,
  data_esecutore e firma_esecutore = la data e la firma scritte come «eseguito» nella colonna «Da apportare»;
  i campi che la Rev. 2 non ha restano null;
- la vecchissima Rev. 1 «Scheda modifica lavorazioni» (verticale, «Su richiesta del Cliente», «Accettazione cliente»
  in fondo): lì articolo = «Dis. partic.» (o «Dis. compless.» se è quello scritto), denominazione = «Denom. partic.»
  (o «Denom. compless.»), cliente = «Su richiesta del Cliente», esp = il numero dopo «a Esp.» della riga «Disegno»,
  programma, attrezzatura e ciclo = le righe della «Tipologia modifica» (spuntata = casella segnata con X),
  descrizione = «Variazioni quote» e le righe scritte sotto, note = «Note», data_redattore e firma_redattore =
  «Data» e «Firma» in basso, data_esecutore e firma_esecutore = firma/data nelle colonne «Da apportare»;
  non ha CQU né metodo di controllo (null). Nella Rev. 1 e nella Rev. 2 se «Dis. compless.» è vuoto
  l'articolo è «Dis. partic.».
Trascrivi SOLO quello che leggi con certezza, parola per parola, in maiuscolo come è scritto.
Riporta TUTTI i simboli tecnici con il loro carattere, mai a parole e mai tralasciati: diametro sempre «Ø»
(anche se è scritto come ⌀, φ o un cerchio barrato), tolleranze «±», gradi «°», raggio «R», e i simboli di
tolleranza geometrica e finitura: {simboli}. Le tolleranze nei riquadri trascrivile come «⊥ 0,02 A».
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
revisione_modulo (il piè di pagina, es. «MOD. 003 – SMO – Rev. 3»), cliente (solo Rev. 1 e Rev. 2),
incerti (elenco delle chiavi lette con dubbio).""".replace("{simboli}", simboli.per_prompt())


class ServerNonRaggiungibile(Exception):
    """Il server AI non risponde: si ferma il giro senza segnare le schede."""


class TempoScaduto(Exception):
    """Il server ha accettato la richiesta ma il modello non ha risposto entro ``TIMEOUT_RICHIESTA``.

    Prima finiva in ``ServerNonRaggiungibile``: la scheda restava la prima della coda e ogni ripresa automatica
    (ogni 15 minuti) ripartiva da lei, aspettava 5 minuti e si fermava di nuovo, per sempre.
    """


def modello() -> str:
    return (getattr(settings, "SMO_AI_MODELLO_VISIONE", "") or "").strip()


def attiva() -> bool:
    return bool(modello() and getattr(settings, "OLLAMA_BASE_URL", "") and archivio.attivo())


def _immagini(percorso) -> list[str]:
    import fitz

    out = []
    with fitz.open(str(percorso)) as doc:
        for i in range(min(len(doc), MAX_PAGINE)):
            pg = doc[i]
            # La vecchia Rev. 2 è scansionata in orizzontale con il testo in verticale: si raddrizza, altrimenti
            # il modello la legge storta e mette i valori nei campi sbagliati.
            giro = 90 if pg.rect.width > pg.rect.height else 0
            pix = pg.get_pixmap(matrix=fitz.Matrix(DPI / 72, DPI / 72).prerotate(giro))
            out.append(base64.b64encode(pix.tobytes("png")).decode())
    return out


def _chiedi(immagini: list[str]) -> dict:
    corpo = {
        "model": modello(), "stream": False, "format": "json", "keep_alive": "10m",
        "options": {"temperature": 0, "num_ctx": CONTESTO, "num_predict": RISPOSTA_MAX},
        "messages": [{"role": "user", "content": PROMPT, "images": immagini}],
    }
    req = urllib.request.Request(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/chat",
                                 data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_RICHIESTA) as r:
            risposta = json.load(r)
    except (urllib.error.URLError, ConnectionError) as e:
        # Connessione rifiutata o non riuscita (anche per tempo, durante la connessione): server spento.
        raise ServerNonRaggiungibile(str(e)) from e
    except TimeoutError as e:
        # Connessi, ma nessuna risposta entro il tempo: è la scheda (o il modello) a non finire, non il server.
        raise TempoScaduto(str(e) or "timed out") from e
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
            out[chiave] = simboli.normalizza(v)[:lung]
    incerti = grezza.get("incerti") or []
    if isinstance(incerti, str):
        incerti = [incerti]
    puliti = []
    for x in incerti if isinstance(incerti, list) else []:
        k = str(x).strip().split(" ")[0].split("(")[0].strip().lower()
        if k in CHIAVI and k not in puliti:
            puliti.append(k)
    out["incerti"] = puliti
    # Rev. 2: il testo della modifica sta nel riquadro «NOTE», che i modelli mettono in note invece che in descrizione.
    if "rev. 2" in out.get("revisione_modulo", "").lower().replace("rev.2", "rev. 2") and not out.get("descrizione"):
        out["descrizione"], out["note"] = out.get("note", ""), ""
        out["incerti"] = ["descrizione" if k == "note" else k for k in out["incerti"]]
    return out


def testo_ricerca(proposta: dict) -> str:
    """I campi di testo della proposta in una riga, per cercarla nell'archivio prima che qualcuno la trascriva."""
    return " · ".join(v for k in CAMPI_TESTO if (v := str((proposta or {}).get(k) or "").strip()))[:8000]


def estratto(testo: str, q: str, margine: int = 70) -> str:
    """Il pezzo di ``testo`` intorno a ``q`` (per far vedere perché una scheda è uscita nella ricerca)."""
    i = (testo or "").lower().find((q or "").lower())
    if not q or i < 0:
        return ""
    a, b = max(0, i - margine), min(len(testo), i + len(q) + margine)
    return ("…" if a else "") + testo[a:b] + ("…" if b < len(testo) else "")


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
        s.testo_ai = testo_ricerca(s.proposta)
        from .trascrizione import aperta_sulla_carta

        s.aperta_carta = aperta_sulla_carta(s.proposta)
    except ServerNonRaggiungibile:
        raise
    except TempoScaduto:
        if not s.proposta_errore.startswith(SEGNO_TEMPO):
            # Prima volta: resta da leggere, ma in coda alle altre (``da_leggere``), e si riprova più tardi.
            s.proposta_il = None
            s.proposta_errore = (f"{SEGNO_TEMPO}: il modello non ha risposto entro {TIMEOUT_RICHIESTA // 60} minuti, "
                                 "si riprova una volta dopo le altre schede.")
            s.save(update_fields=["proposta_modello", "proposta_il", "proposta_errore"])
            raise
        s.proposta, s.testo_ai, s.aperta_carta = {}, "", False
        s.proposta_errore = (f"{SEGNO_TEMPO} due volte: il modello non ha risposto entro {TIMEOUT_RICHIESTA // 60} "
                             "minuti. Si trascrive leggendo il PDF.")
        s.save(update_fields=["proposta", "proposta_modello", "proposta_il", "proposta_errore", "testo_ai",
                              "aperta_carta"])
        raise
    except Exception as e:  # file illeggibile, JSON non valido: si segna e si va avanti
        logger.warning("SMO cartacea %s: lettura AI non riuscita", s.pk, exc_info=True)
        s.proposta, s.proposta_errore, s.testo_ai = {}, f"{type(e).__name__}: {e}"[:500], ""
        s.aperta_carta = False
    s.save(update_fields=["proposta", "proposta_modello", "proposta_il", "proposta_errore", "testo_ai", "aperta_carta"])
    return s


def da_leggere():
    """Schede senza proposta, dalle più recenti; quelle già andate oltre il tempo una volta in fondo."""
    from django.db.models import Case, IntegerField, Value, When

    return (SmoCartacea.objects.filter(presente=True, scheda__isnull=True, scartata_motivo="", proposta_il__isnull=True)
            .annotate(_riprova=Case(When(proposta_errore="", then=Value(0)), default=Value(1),
                                    output_field=IntegerField()))
            .order_by("_riprova", "-data_file", "pk"))


def leggi(minuti: int = 13) -> dict:
    """Un giro: legge le schede senza proposta, dalle più recenti, finché c'è tempo. Esito nelle Impostazioni."""
    n = {"lette": 0, "errori": 0, "tempo": 0, "rimaste": 0, "server": ""}
    if not attiva():
        n["server"] = "lettura con l'AI spenta (modello o cartella non impostati)"
    else:
        fine = time.monotonic() + minuti * 60
        di_fila = 0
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
            except TempoScaduto:
                n["tempo"] += 1
                n["errori"] += bool(s.proposta_il)          # seconda volta: non riuscita
                di_fila += 1
                if di_fila >= TEMPO_DI_FILA:
                    n["server"] = (f"il server AI non ha risposto in tempo su {di_fila} schede di fila "
                                   f"(oltre {TIMEOUT_RICHIESTA // 60} minuti ciascuna)")
                    break
                continue
            di_fila = 0
            n["lette"] += 1
            n["errori"] += bool(s.proposta_errore)
    n["rimaste"] = da_leggere().count()
    imp = SmoImpostazioni.attuali()
    imp.ai_letto_il = timezone.now()
    imp.ai_esito = (
        f"{n['lette']} schede lette con {modello() or 'nessun modello'}"
        + (f", {n['errori']} non riuscite" if n["errori"] else "")
        + (f", {n['tempo']} oltre il tempo" if n["tempo"] else "")
        + (f"; ne restano {n['rimaste']}" if n["rimaste"] else "; nessuna in attesa")
        + (f". Fermata: {n['server']}." if n["server"] else ".")
    )
    # Resta «avviata» finché ci sono schede: se il server AI non risponde la ripresa automatica riprova dopo.
    imp.ai_continua = bool(n["rimaste"]) and attiva()
    imp.save(update_fields=["ai_letto_il", "ai_esito", "ai_continua"])
    return n
