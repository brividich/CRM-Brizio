"""Allegati del ticket copiati nei Documenti dell'asset appena validati.

  * alla chiusura gli allegati validati vanno in Interventi › Ticket <numero>,
    con peso, impronta e contenuto identici, e restano anche nel ticket;
  * da validare e rifiutati no; uno validato a ticket chiuso si copia allora;
  * riaprire e richiudere non duplica; ticket senza asset nulla; cambio asset li sposta;
  * nel ticket resta il commento interno con quanto copiato.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from assets.models import Asset, AssetDocument
from core.models import UserOnboarding

from .allegati import valida_allegato
from .models import (
    StatoTicket,
    StatoValidazioneAllegato,
    Ticket,
    TicketAllegato,
    TicketCommento,
    TipoTicket,
)
from .services.stato import cambia_stato_ticket

_PDF = b"%PDF-1.4\n% rapportino sintetico\n" + b"x" * 200


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ArchivioAllegatiAssetTests(TestCase):
    def setUp(self):
        super().setUp()
        root = Path.cwd() / "django_app" / ".tmp_tests"
        root.mkdir(parents=True, exist_ok=True)
        self.root = root / f"tickets-archivio-{uuid4().hex}"
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        override = override_settings(TICKETS_PRIVATE_ROOT=self.root / "t", ASSETS_PRIVATE_ROOT=self.root / "a",
                                     MEDIA_ROOT=self.root / "m")
        override.enable()
        self.addCleanup(override.disable)
        self.asset = Asset.objects.create(name="Pressa sintetica", asset_tag="SYN-PRS-1", asset_type=Asset.TYPE_OTHER)
        self.ticket = Ticket.objects.create(
            tipo=TipoTicket.MAN, titolo="Perdita olio", descrizione="x", categoria="ALTRO",
            richiedente_nome="Prova", asset=self.asset, stato=StatoTicket.RISOLTO,
        )

    def _allegato(self, nome="rapportino.pdf", stato=StatoValidazioneAllegato.VALIDATO, dati=_PDF):
        a = TicketAllegato(ticket=self.ticket, nome_originale=nome, tipo_mime="application/pdf",
                           uploaded_by_nome="Tecnico", stato_validazione=stato)
        a.file.save(nome, ContentFile(dati), save=False)
        a.save()
        return a

    def _chiudi(self):
        with self.captureOnCommitCallbacks(execute=True):
            cambia_stato_ticket(self.ticket, StatoTicket.CHIUSO, utente_nome="Gestore")

    def test_chiusura_copia_validati_in_interventi_ticket(self):
        ok = self._allegato("rapportino.pdf")
        da_validare = self._allegato("foto.pdf", stato=StatoValidazioneAllegato.DA_VALIDARE)
        rifiutato = self._allegato("scarto.pdf", stato=StatoValidazioneAllegato.RIFIUTATO)

        self._chiudi()

        docs = list(AssetDocument.objects.filter(asset=self.asset))
        self.assertEqual(len(docs), 1)
        doc = docs[0]
        self.assertEqual(doc.category, AssetDocument.CATEGORY_INTERVENTI)
        self.assertEqual(doc.relative_folder, f"Ticket {self.ticket.numero_ticket} - Perdita olio")
        self.assertEqual(doc.original_name, "rapportino.pdf")
        self.assertEqual(doc.size_bytes, len(_PDF))
        with doc.file.open("rb") as fh:
            self.assertEqual(fh.read(), _PDF)
        ok.refresh_from_db()
        self.assertEqual(ok.copiato_in_asset_doc_id, doc.pk)
        with ok.file.open("rb") as fh:  # resta anche nel ticket
            self.assertEqual(fh.read(), _PDF)
        for a in (da_validare, rifiutato):
            a.refresh_from_db()
            self.assertIsNone(a.copiato_in_asset_doc_id)
        commento = TicketCommento.objects.filter(ticket=self.ticket, autore_nome="Archivio asset").get()
        self.assertTrue(commento.is_interno)
        self.assertIn("1 allegato copiato", commento.testo)
        self.assertIn("SYN-PRS-1 › Interventi › Ticket", commento.testo)

    def test_riapri_e_richiudi_non_duplica(self):
        self._allegato()
        self._chiudi()
        cambia_stato_ticket(self.ticket, StatoTicket.IN_CARICO, utente_nome="Gestore")
        self._allegato("secondo.pdf", dati=_PDF + b"2")
        self._chiudi()
        self.assertEqual(
            sorted(AssetDocument.objects.filter(asset=self.asset).values_list("original_name", flat=True)),
            ["rapportino.pdf", "secondo.pdf"],
        )

    def test_validato_dopo_la_chiusura_si_copia(self):
        a = self._allegato(stato=StatoValidazioneAllegato.DA_VALIDARE)
        self._chiudi()
        self.assertFalse(AssetDocument.objects.filter(asset=self.asset).exists())
        a.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            valida_allegato(a, esito=StatoValidazioneAllegato.VALIDATO, nome="Gestore")
        self.assertEqual(AssetDocument.objects.filter(asset=self.asset).count(), 1)

    def test_foto_subito_nell_asset_in_una_sola_cartella_e_una_sola_nota(self):
        Ticket.objects.filter(pk=self.ticket.pk).update(stato=StatoTicket.IN_CARICO)
        with self.captureOnCommitCallbacks(execute=True):
            self._allegato("foto1.pdf")
        Ticket.objects.filter(pk=self.ticket.pk).update(titolo="Titolo cambiato")
        with self.captureOnCommitCallbacks(execute=True):
            self._allegato("foto2.pdf", dati=_PDF + b"2")
        docs = AssetDocument.objects.filter(asset=self.asset)
        self.assertEqual(docs.count(), 2)
        self.assertEqual({d.relative_folder for d in docs}, {f"Ticket {self.ticket.numero_ticket} - Perdita olio"})
        nota = TicketCommento.objects.get(ticket=self.ticket, autore_nome="Archivio asset")
        self.assertIn("2 allegati copiati", nota.testo)

    def test_cambio_asset_porta_i_documenti_e_asset_collegato_dopo_copia(self):
        utente = get_user_model().objects.create_user("arch-gestore", "a@example.com", "x")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        p = patch("tickets.views._can_manage_tickets", return_value=True)
        p.start()
        self.addCleanup(p.stop)
        altro = Asset.objects.create(name="Tornio sintetico", asset_tag="SYN-TOR-1", asset_type=Asset.TYPE_OTHER)

        def collega(asset):
            with self.captureOnCommitCallbacks(execute=True):
                r = self.client.post(reverse("tickets:api_asset"), json.dumps(
                    {"ticket_id": self.ticket.pk, "asset_id": asset.pk, "motivo": "prova"}), content_type="application/json")
            self.assertEqual(r.status_code, 200, r.content)

        Ticket.objects.filter(pk=self.ticket.pk).update(asset=None)
        self._allegato()
        self.assertFalse(AssetDocument.objects.exists())
        collega(self.asset)
        self.assertEqual(AssetDocument.objects.get().asset, self.asset)
        collega(altro)
        doc = AssetDocument.objects.get()
        self.assertEqual(doc.asset, altro)
        with doc.file.open("rb") as fh:
            self.assertEqual(fh.read(), _PDF)

    def test_annullato_o_senza_asset_non_copia(self):
        self._allegato()
        with self.captureOnCommitCallbacks(execute=True):
            cambia_stato_ticket(self.ticket, StatoTicket.ANNULLATO, utente_nome="Tecnico")
        self.assertFalse(AssetDocument.objects.exists())
        Ticket.objects.filter(pk=self.ticket.pk).update(stato=StatoTicket.RISOLTO)
        Ticket.objects.filter(pk=self.ticket.pk).update(asset=None)
        self.ticket.refresh_from_db()
        self._chiudi()
        self.assertFalse(AssetDocument.objects.exists())

    def test_vale_anche_per_ticket_it(self):
        Ticket.objects.filter(pk=self.ticket.pk).update(tipo=TipoTicket.IT)
        self.ticket.refresh_from_db()
        self._allegato()
        self._chiudi()
        self.assertEqual(AssetDocument.objects.filter(asset=self.asset).count(), 1)
