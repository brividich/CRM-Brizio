"""Allegati del ticket copiati nei Documenti dell'asset.

Ogni allegato *validato* di un ticket (IT o MAN) collegato a un asset diventa un
documento dell'asset nella cartella «Interventi», sottocartella «Ticket <numero> -
<titolo>». È una copia: il file resta anche nel ticket, e il documento dell'asset si
sposta, si rinomina o si cancella come gli altri senza toccare il ticket.

- la copia parte appena l'allegato è validato (caricamento o validazione, vedi
  ``collega_segnali``), quando si collega l'asset e di nuovo alla chiusura, per
  riprendere i file eventualmente falliti; mai per i ticket annullati;
- gli allegati «Da validare» o «Rifiutati» non si copiano;
- ogni allegato si copia una volta sola (``copiato_in_asset_doc_id``);
- la sottocartella si decide alla prima copia: se il titolo cambia, i file nuovi
  vanno comunque insieme agli altri;
- se il ticket passa a un altro asset i documenti lo seguono (``segui_asset``);
- la copia si rilegge dal disco e si confronta con l'originale (SHA-256): se
  non coincide il documento si toglie e l'allegato resta da copiare;
- nel ticket resta un solo commento interno, aggiornato, con i file copiati e dove.
"""
from __future__ import annotations

import hashlib
import logging

from django.core.files.base import ContentFile
from django.db import transaction

from ..models import StatoTicket, StatoValidazioneAllegato, Ticket, TicketAllegato, TicketCommento

logger = logging.getLogger(__name__)

AUTORE = "Archivio asset"


def sottocartella(ticket: Ticket) -> str:
    """«Ticket MAN-2026-0123 - Perdita olio», oppure quella in cui stanno gia' le copie."""
    from assets.models import AssetDocument
    from assets.services.documenti_asset import pulisci_sottocartella

    gia = (
        AssetDocument.objects.filter(pk__in=_documenti_copiati(ticket), asset_id=ticket.asset_id)
        .exclude(relative_folder="").order_by("pk").values_list("relative_folder", flat=True).first()
    )
    if gia:
        return gia
    # Una barra nel titolo creerebbe una sottocartella in piu'.
    titolo = " ".join((ticket.titolo or "").replace("/", "-").replace("\\", "-").split())[:80].strip(" .-")
    nome = f"Ticket {ticket.numero_ticket or ticket.pk}" + (f" - {titolo}" if titolo else "")
    return pulisci_sottocartella(nome) or f"Ticket {ticket.pk}"


def _documenti_copiati(ticket: Ticket) -> list[int]:
    return list(ticket.allegati.filter(copiato_in_asset_doc_id__isnull=False)
                .values_list("copiato_in_asset_doc_id", flat=True))


def segui_asset(ticket: Ticket, vecchio, nuovo) -> int:
    """Il ticket passa da un asset a un altro: porta con se' i documenti gia' copiati.

    Quelli che nel frattempo qualcuno ha spostato su un altro asset restano dove sono."""
    from assets.models import AssetDocument
    from assets.services.documenti_asset import sposta

    ids = [str(i) for i in AssetDocument.objects.filter(
        pk__in=_documenti_copiati(ticket), asset_id=vecchio.pk).values_list("pk", flat=True)]
    return sposta(vecchio, ids, "", asset_dest=nuovo) if ids else 0


def _leggi(allegato: TicketAllegato) -> bytes:
    with allegato.file.open("rb") as fh:
        return fh.read()


def _copia(allegato: TicketAllegato, ticket: Ticket, cartella: str):
    from assets.models import AssetDocument
    from assets.services.archivio_documenti import CopiaNonVerificata, _impronta_su_disco

    data = _leggi(allegato)
    sha = hashlib.sha256(data).hexdigest()
    nome = (allegato.nome_originale or "allegato")[:255]
    note = f"Dal ticket {ticket.numero_ticket}"
    if allegato.descrizione:
        note += f": {allegato.descrizione}"
    doc = AssetDocument(
        asset_id=ticket.asset_id,
        category=AssetDocument.CATEGORY_INTERVENTI,
        relative_folder=cartella,
        original_name=nome,
        notes=note[:255],
        document_date=allegato.uploaded_at.date() if allegato.uploaded_at else None,
        size_bytes=len(data),
        sha256=sha,
    )
    doc.file.save(nome, ContentFile(data), save=False)
    doc.save()
    if _impronta_su_disco(doc.file.storage, doc.file.name) != sha:
        doc.delete()
        raise CopiaNonVerificata(f"copia di «{nome}» diversa dall'originale")
    TicketAllegato.objects.filter(pk=allegato.pk).update(copiato_in_asset_doc_id=doc.pk)
    return doc


def archivia_allegati_nell_asset(ticket_id: int) -> int:
    """Copia gli allegati validati del ticket nei Documenti dell'asset.

    Ritorna quanti file ha copiato. Non solleva: un errore su un file lo lascia
    da copiare (si riprova al prossimo allegato o alla chiusura).
    """
    ticket = Ticket.objects.select_related("asset").filter(pk=ticket_id).first()
    if ticket is None or not ticket.asset_id or ticket.stato == StatoTicket.ANNULLATO:
        return 0
    allegati = list(
        ticket.allegati.filter(
            stato_validazione=StatoValidazioneAllegato.VALIDATO,
            copiato_in_asset_doc_id__isnull=True,
        )
    )
    if not allegati:
        return 0
    cartella = sottocartella(ticket)
    copiati, falliti = [], []
    for allegato in allegati:
        try:
            _copia(allegato, ticket, cartella)
            copiati.append(allegato.nome_originale)
        except Exception:
            logger.exception("Ticket %s: allegato %s non copiato nell'asset %s",
                             ticket.pk, allegato.pk, ticket.asset_id)
            falliti.append(allegato.nome_originale)
    if copiati or falliti:
        asset = ticket.asset
        dove = f"{asset.asset_tag or asset.name} › Interventi › {cartella.replace('/', ' › ')}"
        righe = []
        if copiati:
            tutti = list(ticket.allegati.filter(copiato_in_asset_doc_id__isnull=False)
                         .order_by("pk").values_list("nome_originale", flat=True))
            quanti = "1 allegato copiato" if len(tutti) == 1 else f"{len(tutti)} allegati copiati"
            righe.append(f"{quanti} nei Documenti dell'asset {dove}: " + ", ".join(tutti) + ".")
        if falliti:
            righe.append("Non copiati (si riprova al prossimo allegato o alla chiusura): " + ", ".join(falliti) + ".")
        # Un commento solo per ticket: dieci foto non diventano dieci note.
        testo = "\n".join(righe)
        nota = TicketCommento.objects.filter(ticket=ticket, autore_nome=AUTORE, is_interno=True).order_by("-pk").first()
        if nota is None:
            TicketCommento.objects.create(ticket=ticket, autore_nome=AUTORE, is_interno=True, testo=testo)
        else:
            TicketCommento.objects.filter(pk=nota.pk).update(testo=testo)
    return len(copiati)


def archivia_dopo_commit(ticket_id: int) -> None:
    """Pianifica la copia a transazione confermata (mai dentro il cambio di stato)."""
    def _esegui():
        try:
            archivia_allegati_nell_asset(ticket_id)
        except Exception:
            logger.exception("Ticket %s: copia degli allegati nell'asset fallita", ticket_id)

    transaction.on_commit(_esegui)


def _allegato_salvato(sender, instance, raw=False, **kwargs) -> None:
    if raw or instance.copiato_in_asset_doc_id or instance.stato_validazione != StatoValidazioneAllegato.VALIDATO:
        return
    if Ticket.objects.filter(pk=instance.ticket_id, asset__isnull=False).exists():
        archivia_dopo_commit(instance.ticket_id)


def collega_segnali() -> None:
    """Qualunque strada carichi o validi un allegato (pagina, API, «Segnala guasto»,
    SharePoint) fa partire la copia: nessun chiamante deve ricordarsene."""
    from django.db.models.signals import post_save

    post_save.connect(_allegato_salvato, sender=TicketAllegato, dispatch_uid="tickets_archivio_asset")
