"""Allegati del ticket copiati nei Documenti dell'asset alla chiusura.

Quando un ticket (IT o MAN) collegato a un asset passa a «Chiuso», ogni suo
allegato *validato* e non ancora copiato diventa un documento dell'asset nella
cartella «Interventi», sottocartella «Ticket <numero>». È una copia: il file
resta anche nel ticket, e il documento dell'asset si sposta, si rinomina o si
cancella come gli altri senza toccare il ticket.

- gli allegati «Da validare» o «Rifiutati» non si copiano; uno validato dopo
  la chiusura si copia al momento della validazione;
- ogni allegato si copia una volta sola (``copiato_in_asset_doc_id``): riaprire
  e richiudere il ticket copia solo i file nuovi;
- la copia si rilegge dal disco e si confronta con l'originale (SHA-256): se
  non coincide il documento si toglie e l'allegato resta da copiare;
- nel ticket resta un commento interno con quanti file sono stati copiati e dove.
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
    """«Ticket MAN-2026-0123» (ripulita come le sottocartelle caricate a mano)."""
    from assets.services.documenti_asset import pulisci_sottocartella

    return pulisci_sottocartella(f"Ticket {ticket.numero_ticket or ticket.pk}") or f"Ticket {ticket.pk}"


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
    """Copia gli allegati validati del ticket chiuso nei Documenti dell'asset.

    Ritorna quanti file ha copiato. Non solleva: un errore su un file lo lascia
    da copiare (si riprova alla prossima chiusura o validazione).
    """
    ticket = Ticket.objects.select_related("asset").filter(pk=ticket_id).first()
    if ticket is None or not ticket.asset_id or ticket.stato != StatoTicket.CHIUSO:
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
            quanti = "1 allegato copiato" if len(copiati) == 1 else f"{len(copiati)} allegati copiati"
            righe.append(f"{quanti} nei Documenti dell'asset {dove}: " + ", ".join(copiati) + ".")
        if falliti:
            righe.append("Non copiati (si riprova alla prossima chiusura): " + ", ".join(falliti) + ".")
        TicketCommento.objects.create(ticket=ticket, autore_nome=AUTORE, is_interno=True, testo="\n".join(righe))
    return len(copiati)


def archivia_dopo_commit(ticket_id: int) -> None:
    """Pianifica la copia a transazione confermata (mai dentro il cambio di stato)."""
    def _esegui():
        try:
            archivia_allegati_nell_asset(ticket_id)
        except Exception:
            logger.exception("Ticket %s: copia degli allegati nell'asset fallita", ticket_id)

    transaction.on_commit(_esegui)
