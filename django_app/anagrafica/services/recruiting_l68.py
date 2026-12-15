"""Recruiting · categorie protette L.68/99: diario, allegati, mail, registro.

- ``leggi_mail``: oggetto, mittente, destinatari e data da un .eml (libreria
  standard) o da un .msg di Outlook (contenitore OLE letto con ``xlrd.compdoc``,
  già fra le dipendenze: nessuna libreria nuova). Se il file non si legge la mail
  si salva lo stesso, solo senza i campi letti.
- ``salva_allegato``: file nello storage privato + voce di diario per le mail.
- ``candidati_registro`` / ``anni_registro``: il Registro L.68/99 per anno.
"""
from __future__ import annotations

import email
import email.policy
import io
import logging
import struct
from datetime import date, datetime, timedelta, timezone as dt_timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from django.db.models import Q
from django.utils import timezone

from core.upload_limits import DOCUMENT_MAX_BYTES
from core.upload_mime import UploadMimeValidationError, safe_filename, valida_per_estensione

from ..models_recruiting import Candidato, ObbligoL68Anno, RecruitingAllegato, RecruitingEvento

logger = logging.getLogger(__name__)

ESTENSIONI_MAIL = {".msg", ".eml"}
ESTENSIONI_ALLEGATI = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".jpg", ".jpeg", ".png", ".txt", ".csv",
} | ESTENSIONI_MAIL


# ---------------------------------------------------------------------------
# Lettura delle mail
# ---------------------------------------------------------------------------

def _pulisci(testo, limite: int) -> str:
    return " ".join(str(testo or "").split())[:limite]


def _leggi_eml(dati: bytes) -> dict:
    msg = email.message_from_bytes(dati, policy=email.policy.default)
    quando = None
    try:
        quando = parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
    except (TypeError, ValueError, IndexError):
        quando = None
    oggetto = str(msg.get("Subject") or "")
    pec = bool(msg.get("X-Trasporto") or msg.get("X-Riferimento-Message-ID")) or \
        oggetto.upper().startswith("POSTA CERTIFICATA")
    return {
        "oggetto": oggetto,
        "mittente": str(msg.get("From") or ""),
        "destinatari": ", ".join(x for x in (str(msg.get("To") or ""), str(msg.get("Cc") or "")) if x),
        "data": quando,
        "pec": pec,
    }


# Proprietà MAPI del .msg (stream ``__substg1.0_<id><tipo>``): 001F = Unicode, 001E = ANSI.
_MSG_OGGETTO = "0037"
_MSG_MITTENTE_NOME = "0C1A"
_MSG_MITTENTE_SMTP = "5D01"
_MSG_MITTENTE_MAIL = "0C1F"
_MSG_A = "0E04"
_MSG_CC = "0E03"
_MSG_INTESTAZIONI = "007D"
# Date (PT_SYSTIME) nello stream delle proprietà a lunghezza fissa.
_MSG_DATA_INVIO = 0x0039
_MSG_DATA_CONSEGNA = 0x0E06


def _msg_stringa(doc, prop: str) -> str:
    for tipo, codifica in (("001F", "utf-16-le"), ("001E", "cp1252")):
        try:
            grezzo = doc.get_named_stream(f"__substg1.0_{prop}{tipo}")
        except Exception:
            grezzo = None
        if grezzo:
            return grezzo.decode(codifica, errors="replace").rstrip("\x00")
    return ""


def _filetime(valore: int) -> datetime | None:
    if not valore:
        return None
    try:
        return datetime(1601, 1, 1, tzinfo=dt_timezone.utc) + timedelta(microseconds=valore // 10)
    except OverflowError:
        return None


def _msg_data(doc) -> datetime | None:
    try:
        props = doc.get_named_stream("__properties_version1.0")
    except Exception:
        props = None
    if not props:
        return None
    trovate: dict[int, datetime] = {}
    # Messaggio principale: 32 byte di intestazione, poi voci da 16 byte
    # (tag 4 + flag 4 + valore 8). Tag = (id << 16) | tipo; 0x0040 = PT_SYSTIME.
    for inizio in range(32, len(props) - 15, 16):
        tag, _flag, valore = struct.unpack_from("<IIQ", props, inizio)
        if tag & 0xFFFF == 0x0040 and (tag >> 16) in (_MSG_DATA_INVIO, _MSG_DATA_CONSEGNA):
            quando = _filetime(valore)
            if quando:
                trovate[tag >> 16] = quando
    return trovate.get(_MSG_DATA_INVIO) or trovate.get(_MSG_DATA_CONSEGNA)


def _leggi_msg(dati: bytes) -> dict:
    from xlrd.compdoc import CompDoc

    doc = CompDoc(dati, logfile=io.StringIO())
    nome = _msg_stringa(doc, _MSG_MITTENTE_NOME)
    indirizzo = _msg_stringa(doc, _MSG_MITTENTE_SMTP) or _msg_stringa(doc, _MSG_MITTENTE_MAIL)
    if indirizzo and "@" not in indirizzo:
        indirizzo = ""  # indirizzo Exchange interno (/O=…): non leggibile, si tiene il nome
    mittente = f"{nome} <{indirizzo}>" if nome and indirizzo and nome != indirizzo else (nome or indirizzo)
    intestazioni = _msg_stringa(doc, _MSG_INTESTAZIONI)
    oggetto = _msg_stringa(doc, _MSG_OGGETTO)
    quando = _msg_data(doc)
    if quando is None and intestazioni:
        quando = _leggi_eml(intestazioni.encode("utf-8", errors="replace")).get("data")
    return {
        "oggetto": oggetto,
        "mittente": mittente,
        "destinatari": ", ".join(x for x in (_msg_stringa(doc, _MSG_A), _msg_stringa(doc, _MSG_CC)) if x),
        "data": quando,
        "pec": "x-trasporto: posta-certificata" in intestazioni.lower()
               or oggetto.upper().startswith("POSTA CERTIFICATA"),
    }


def leggi_mail(nome_file: str, dati: bytes) -> dict:
    """Campi della mail; dizionario vuoto se il file non si legge (si salva comunque)."""
    estensione = Path(nome_file or "").suffix.lower()
    try:
        if estensione == ".eml":
            return _leggi_eml(dati)
        if estensione == ".msg":
            return _leggi_msg(dati)
    except Exception:
        logger.info("Mail %s non leggibile: salvata senza campi letti", estensione, exc_info=True)
    return {}


# ---------------------------------------------------------------------------
# Allegati e diario
# ---------------------------------------------------------------------------

def _autore(user) -> str:
    if user is None:
        return ""
    return ((getattr(user, "get_full_name", lambda: "")() or getattr(user, "username", "")) or "").strip()[:160]


def _data_locale(quando: datetime | None) -> date:
    if quando is None:
        return timezone.localdate()
    if timezone.is_naive(quando):
        return quando.date()
    return timezone.localtime(quando).date()


def salva_allegato(
    uploaded_file, *, candidato: Candidato | None = None, obbligo: ObbligoL68Anno | None = None,
    tipo: str = "", descrizione: str = "", user=None,
) -> RecruitingAllegato:
    """Valida e salva un file. Una mail crea anche la sua voce di diario.

    Solleva ``UploadMimeValidationError`` se il file non è ammesso.
    """
    if (candidato is None) == (obbligo is None):
        raise ValueError("L'allegato va su un candidato oppure su un anno del quadro d'obbligo.")
    mime = valida_per_estensione(
        uploaded_file, ESTENSIONI_ALLEGATI, max_bytes=DOCUMENT_MAX_BYTES, label="Allegato",
    )
    nome = safe_filename(getattr(uploaded_file, "name", "") or "allegato")
    estensione = Path(nome).suffix.lower()

    letti: dict = {}
    if estensione in ESTENSIONI_MAIL:
        dati = uploaded_file.read()
        uploaded_file.seek(0)
        letti = leggi_mail(nome, dati)
        if mime in ("", "text/plain", "application/octet-stream"):
            mime = "message/rfc822" if estensione == ".eml" else "application/vnd.ms-outlook"

    tipi_validi = {c[0] for c in RecruitingAllegato.TIPO_CHOICES}
    if tipo not in tipi_validi:
        if estensione in ESTENSIONI_MAIL:
            tipo = RecruitingAllegato.TIPO_PEC if letti.get("pec") else RecruitingAllegato.TIPO_MAIL
        else:
            tipo = RecruitingAllegato.TIPO_DOCUMENTO

    allegato = RecruitingAllegato(
        candidato=candidato, obbligo=obbligo, tipo=tipo,
        nome_originale=nome[:255], tipo_mime=(mime or "")[:100],
        dimensione_bytes=int(getattr(uploaded_file, "size", 0) or 0),
        descrizione=_pulisci(descrizione, 300),
        mail_oggetto=_pulisci(letti.get("oggetto"), 300),
        mail_mittente=_pulisci(letti.get("mittente"), 300),
        mail_destinatari=_pulisci(letti.get("destinatari"), 600),
        mail_data=letti.get("data"),
        created_by=user, created_by_display=_autore(user),
    )
    allegato.file.save(nome, uploaded_file, save=False)
    allegato.save()

    if estensione in ESTENSIONI_MAIL:
        testo = allegato.mail_oggetto or allegato.descrizione or nome
        if allegato.mail_mittente:
            testo = f"{testo}\nDa: {allegato.mail_mittente}"
        RecruitingEvento.objects.create(
            candidato=candidato, obbligo=obbligo, data=_data_locale(allegato.mail_data),
            tipo=RecruitingEvento.TIPO_PEC if tipo == RecruitingAllegato.TIPO_PEC else RecruitingEvento.TIPO_MAIL,
            testo=testo, allegato=allegato, created_by=user, created_by_display=_autore(user),
        )
    return allegato


def aggiungi_evento(
    *, testo: str, data: date | None = None, tipo: str = "", candidato: Candidato | None = None,
    obbligo: ObbligoL68Anno | None = None, user=None,
) -> RecruitingEvento:
    if (candidato is None) == (obbligo is None):
        raise ValueError("La voce va su un candidato oppure su un anno del quadro d'obbligo.")
    testo = (testo or "").strip()
    if not testo:
        raise ValueError("Scrivi il testo della voce.")
    if tipo not in {c[0] for c in RecruitingEvento.TIPO_CHOICES}:
        tipo = RecruitingEvento.TIPO_NOTA
    return RecruitingEvento.objects.create(
        candidato=candidato, obbligo=obbligo, data=data or timezone.localdate(), tipo=tipo,
        testo=testo, created_by=user, created_by_display=_autore(user),
    )


def elimina_allegato(allegato: RecruitingAllegato) -> None:
    """Toglie il file dallo storage e la riga; le voci di diario collegate restano."""
    nome = allegato.file.name if allegato.file else ""
    storage = allegato.file.storage if allegato.file else None
    allegato.delete()
    if nome and storage is not None:
        try:
            storage.delete(nome)
        except Exception:
            logger.warning("File allegato recruiting non rimosso: %s", nome, exc_info=True)


# ---------------------------------------------------------------------------
# Registro L.68/99
# ---------------------------------------------------------------------------

def _q_anno(anno: int) -> Q:
    """Stessa regola di ``Candidato.anno_registro``, scritta come filtro."""
    senza_date = Q(data_valutazione_cv__isnull=True, data_primo_colloquio__isnull=True)
    return (
        Q(data_valutazione_cv__year=anno)
        | Q(data_valutazione_cv__isnull=True, data_primo_colloquio__year=anno)
        | (senza_date & Q(codice_riferimento__startswith=f"L68-{anno}-"))
        | (senza_date & ~Q(codice_riferimento__startswith="L68-") & Q(created_at__year=anno))
    )


def candidati_l68():
    return Candidato.objects.exclude(categoria_protetta="")


def candidati_registro(anno: int | None):
    qs = candidati_l68()
    if anno:
        qs = qs.filter(_q_anno(anno))
    return qs.order_by("data_valutazione_cv", "data_primo_colloquio", "created_at", "id")


def data_registro(c: Candidato):
    """Data con cui il candidato entra nel registro: CV → 1° colloquio → inserimento.

    Le righe importate senza date (codice «L68-…») non hanno una data vera: vanno in fondo.
    """
    if c.data_valutazione_cv:
        return c.data_valutazione_cv
    if c.data_primo_colloquio:
        return c.data_primo_colloquio
    if (c.codice_riferimento or "").startswith("L68-") or not c.created_at:
        return None
    return timezone.localtime(c.created_at).date()


def anni_registro() -> list[int]:
    """Anni con almeno un candidato L.68/99 o un quadro d'obbligo, più l'anno in corso."""
    anni = {timezone.localdate().year}
    for c in candidati_l68().only("data_valutazione_cv", "data_primo_colloquio", "codice_riferimento", "created_at"):
        anni.add(c.anno_registro)
    anni.update(ObbligoL68Anno.objects.values_list("anno", flat=True))
    return sorted(anni, reverse=True)


__all__ = [
    "ESTENSIONI_ALLEGATI", "UploadMimeValidationError", "aggiungi_evento", "anni_registro",
    "candidati_l68", "candidati_registro", "data_registro", "elimina_allegato", "leggi_mail", "salva_allegato",
]
