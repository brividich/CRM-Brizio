"""Pagine ticket ridisegnate: sezioni di «I miei ticket», percorso, conversazione,
etichette di scadenza della bacheca, tessere del nuovo ticket. Solo dati sintetici."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Profile, UserOnboarding
from tickets import views
from tickets.models import StatoTicket, Ticket, TicketCommento, TipoTicket
from tickets.services import vista

User = get_user_model()


def _utente(username, legacy):
    u = User.objects.create_user(username=username, first_name="Syn", last_name=username[-4:])
    Profile.objects.create(user=u, legacy_user_id=legacy)
    UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
    return u


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class MieiTicketSezioniTests(TestCase):
    def setUp(self):
        self.rich = _utente("syn.rd.rich", 994001)
        base = {"tipo": TipoTicket.IT, "descrizione": "x", "categoria": "PC", "richiedente_nome": "Syn Rich",
                "richiedente_user": self.rich, "richiedente_legacy_user_id": 994001}
        self.risolto = Ticket.objects.create(titolo="Monitor sintetico", stato=StatoTicket.RISOLTO, **base)
        self.aperto = Ticket.objects.create(titolo="Tastiera sintetica", stato=StatoTicket.APERTA, **base)
        self.chiuso = Ticket.objects.create(titolo="Mouse sintetico", stato=StatoTicket.CHIUSO, **base)
        TicketCommento.objects.create(ticket=self.risolto, autore_nome="Tecnico Syn", testo="Cavo sostituito")
        TicketCommento.objects.create(ticket=self.risolto, autore_nome="Tecnico Syn", testo="Nota segreta", is_interno=True)
        for nome in ("_can_manage_tickets", "_can_open_tickets"):
            p = patch(f"tickets.views.{nome}", return_value=False)
            p.start()
            self.addCleanup(p.stop)
        self.client.force_login(self.rich)

    def test_tre_sezioni_e_conferma_dalla_scheda(self):
        page = self.client.get(reverse("tickets:dashboard"))
        self.assertContains(page, "Tocca a te")
        self.assertContains(page, "Sì, funziona: chiudi")
        self.assertEqual([t.pk for t in page.context["da_confermare"]], [self.risolto.pk])
        self.assertEqual([t.pk for t in page.context["in_corso"]], [self.aperto.pk])
        self.assertEqual(page.context["n_conclusi"], 1)

    def test_ultimo_messaggio_senza_note_interne(self):
        page = self.client.get(reverse("tickets:dashboard"))
        self.assertContains(page, "Cavo sostituito")
        self.assertNotContains(page, "Nota segreta")

    def test_conferma_torna_alla_pagina_di_partenza(self):
        url = reverse("tickets:azione_richiedente", args=[self.risolto.pk])
        risposta = self.client.post(url, {"azione": "conferma", "next": reverse("tickets:dashboard")})
        self.assertRedirects(risposta, reverse("tickets:dashboard"), fetch_redirect_response=False)
        self.risolto.refresh_from_db()
        self.assertEqual(self.risolto.stato, StatoTicket.CHIUSO)

    def test_next_esterno_ignorato(self):
        url = reverse("tickets:azione_richiedente", args=[self.risolto.pk])
        risposta = self.client.post(url, {"azione": "conferma", "next": "https://esterno.example/"})
        self.assertRedirects(risposta, reverse("tickets:detail", args=[self.risolto.pk]), fetch_redirect_response=False)

    def test_scheda_con_percorso_e_conversazione(self):
        page = self.client.get(reverse("tickets:detail", args=[self.risolto.pk]))
        self.assertContains(page, "Conversazione")
        self.assertContains(page, "Cavo sostituito")
        self.assertNotContains(page, "Nota segreta")
        self.assertEqual([p["nome"] for p in page.context["percorso"]][-1], "Chiuso")


class VistaTests(TestCase):
    def _ticket(self, stato):
        return Ticket.objects.create(tipo=TipoTicket.IT, titolo="Syn", descrizione="Richiesta syn", categoria="PC",
                                     richiedente_nome="Syn Rich", stato=stato)

    def test_percorso_in_attesa_e_annullato(self):
        passi = vista.percorso(self._ticket(StatoTicket.IN_ATTESA))
        self.assertEqual(passi[2]["nome"], "In attesa")
        self.assertEqual(passi[2]["classe"], "c")
        annullato = vista.percorso(self._ticket(StatoTicket.ANNULLATO))
        self.assertEqual(annullato[-1]["nome"], "Annullato")
        self.assertEqual(annullato[-1]["classe"], "ko")

    def test_conversazione_in_ordine_e_richiesta_come_primo_messaggio(self):
        t = self._ticket(StatoTicket.IN_CARICO)
        TicketCommento.objects.create(ticket=t, autore_nome="Tecnico Syn", testo="Arrivo")
        eventi = vista.conversazione(t, t.commenti.all(), [], io_nome="Syn Rich", io_email="")
        self.assertEqual(eventi[0]["testo"], "Richiesta syn")
        self.assertTrue(eventi[0]["me"])
        self.assertEqual(eventi[-1]["testo"], "Arrivo")
        self.assertFalse(eventi[-1]["me"])

    def test_iniziali(self):
        self.assertEqual(vista.iniziali("mario rossi"), "MR")
        self.assertEqual(vista.iniziali(""), "?")


class EtichettaScadenzaTests(TestCase):
    def _t(self, ore, libero=True, stato=StatoTicket.APERTA):
        adesso = timezone.now()
        scad = adesso + timedelta(hours=ore)
        return SimpleNamespace(stato=stato, assegnato_a="" if libero else "Tecnico Syn", delegato_fornitore_id=None,
                               sla_scadenza_risposta=scad, sla_scadenza_risoluzione=scad), adesso

    def test_soglie(self):
        t, adesso = self._t(-1)
        self.assertEqual(views._etichetta_scadenza(t, adesso)[1], "r")
        t, adesso = self._t(1)
        self.assertEqual(views._etichetta_scadenza(t, adesso)[1], "r")
        t, adesso = self._t(5)
        self.assertEqual(views._etichetta_scadenza(t, adesso)[1], "o")
        t, adesso = self._t(30, libero=False)
        testo, classe, _ = views._etichetta_scadenza(t, adesso)
        self.assertEqual(classe, "g")
        self.assertIn("risoluzione", testo)

    def test_in_attesa_senza_scadenza(self):
        t, adesso = self._t(-5, stato=StatoTicket.IN_ATTESA)
        self.assertEqual(views._etichetta_scadenza(t, adesso), ("in attesa", "g", None))


class TessereNuovoTicketTests(TestCase):
    def test_solo_tipi_apribili_e_icona(self):
        req = SimpleNamespace(user=None)
        with patch("tickets.views._can_open_tickets", side_effect=lambda r, t: t == TipoTicket.MAN):
            tessere = views._tessere_nuovo_ticket(req)
        self.assertTrue(tessere)
        self.assertTrue(all(t["tipo"] == TipoTicket.MAN for t in tessere))
        self.assertEqual(views._icona_categoria("CNC", "Macchina CNC", TipoTicket.MAN), "⚙")
