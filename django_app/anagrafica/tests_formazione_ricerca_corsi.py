"""Ricerca nell'elenco corsi: mentre si scrive (HTMX), codice esatto, filtri attivi, campi delle edizioni.

Dati sintetici.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models_formazione import TrainingCourse, TrainingCourseType, TrainingInstructor, TrainingPlan, TrainingSession
from .services import formazione_catalogo as cat


class RicercaCorsiTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("hr.ricerca", "hr-r@example.com", "pwd12345")
        self.client.force_login(self.admin)
        self.url = reverse("anagrafica:formazione_corsi_list")
        self.piano = TrainingPlan.objects.create(codice="PR1", nome="Piano Sicurezza Prova")
        self.tipo = TrainingCourseType.objects.create(nome="Tipo Prova Ricerca")
        self.seminario = TrainingCourse.objects.create(
            piano=self.piano, codice="99078", titolo="Seminario gestione prova",
            durata_ore_teorica=Decimal("2"), stato="ATTIVO")
        self.altro = TrainingCourse.objects.create(
            piano=self.piano, codice="99079", titolo="Carrelli prova", durata_ore_teorica=Decimal("4"),
            stato="ATTIVO", tipo=self.tipo)
        docente = TrainingInstructor.objects.create(nome="Docente Zeta Prova")
        TrainingSession.objects.create(corso=self.seminario, codice_sessione="99078-20261126", modalita="IN_SEDE",
                                       docente=docente, data_inizio=date(2026, 11, 26), data_fine=date(2026, 11, 26))
        TrainingSession.objects.create(corso=self.seminario, codice_sessione="99078-20261201", modalita="IN_SEDE",
                                       docente=docente, data_inizio=date(2026, 12, 1), data_fine=date(2026, 12, 1))

    def _trovati(self, **params):
        r = self.client.get(self.url, params)
        self.assertEqual(r.status_code, 200)
        return [c.pk for c in r.context["page_obj"]]

    def test_cerca_anche_edizione_docente_piano_senza_doppioni(self):
        self.assertEqual(self._trovati(q="99078-20261126"), [self.seminario.pk])
        self.assertEqual(self._trovati(q="Zeta"), [self.seminario.pk])  # docente, due edizioni: una riga
        self.assertEqual(sorted(self._trovati(q="Sicurezza Prova")), sorted([self.seminario.pk, self.altro.pk]))

    def test_codice_esatto_con_invio_apre_la_scheda(self):
        dettaglio = reverse("anagrafica:formazione_corso_detail", args=[self.seminario.pk])
        self.assertRedirects(self.client.get(self.url, {"q": "99078", "vai": "1"}), dettaglio, fetch_redirect_response=False)
        self.assertRedirects(self.client.get(self.url, {"q": "99078-20261201", "vai": "1"}), dettaglio,
                             fetch_redirect_response=False)
        # Senza Invio (ricarica di un URL) e mentre si scrive (HTMX): nessun salto.
        self.assertEqual(self.client.get(self.url, {"q": "99078"}).status_code, 200)
        self.assertEqual(self.client.get(self.url, {"q": "99078", "vai": "1"}, HTTP_HX_REQUEST="true").status_code, 200)
        # Un testo non esatto con Invio resta sull'elenco.
        self.assertEqual(self.client.get(self.url, {"q": "9907", "vai": "1"}).status_code, 200)

    def test_htmx_restituisce_solo_i_risultati(self):
        r = self.client.get(self.url, {"q": "Carrelli"}, HTTP_HX_REQUEST="true")
        html = r.content.decode()
        self.assertIn("Carrelli prova", html)
        self.assertNotIn("Seminario gestione prova", html)
        self.assertNotIn("<html", html.lower())
        self.assertIn('id="cl-n-corsi" hx-swap-oob="true"', html)
        self.assertIn('id="cl-export" hx-swap-oob="true"', html)
        self.assertNotIn("Risultati dell'elenco corsi", html)  # commento del template non stampato
        self.assertIn("HX-Request", r.headers.get("Vary", ""))
        # Indietro senza cache htmx: pagina intera.
        intera = self.client.get(self.url, {"q": "Carrelli"}, HTTP_HX_REQUEST="true",
                                 HTTP_HX_HISTORY_RESTORE_REQUEST="true").content.decode()
        self.assertIn("<html", intera.lower())

    def test_cerca_nome_docente_storico_dell_edizione(self):
        TrainingSession.objects.create(corso=self.altro, codice_sessione="99079-B", modalita="IN_SEDE",
                                       docente_nome="Formatore Storico Kappa",
                                       data_inizio=date(2026, 10, 1), data_fine=date(2026, 10, 1))
        self.assertEqual(self._trovati(q="Kappa"), [self.altro.pk])

    def test_filtri_attivi_e_ricerca_in_tutti(self):
        r = self.client.get(self.url, {"q": "Seminario", "tipo": str(self.tipo.pk)})
        html = r.content.decode()
        self.assertEqual(r.context["page_obj"].paginator.count, 0)
        self.assertEqual(r.context["n_in_tutto"], 1)
        self.assertIn("Filtri attivi", html)
        self.assertIn("Tipo: Tipo Prova Ricerca", html)
        self.assertIn("Cerca «Seminario» in tutti i corsi", html)
        # La × del tipo toglie il filtro e tiene la ricerca.
        self.assertIn('href="?q=Seminario&amp;"', html)

    def test_conteggi_modi_uguali_al_calcolo_per_pastiglia(self):
        TrainingSession.objects.create(corso=self.altro, codice_sessione="99079-A", modalita="REMOTO",
                                       data_inizio=date(2026, 11, 2), data_fine=date(2026, 11, 2), stato="ANNULLATA")
        qs = TrainingCourse.objects.all()
        attesi = [(k, e, qs.filter(cat.q_modo(m)).count()) for k, e, m in cat.MODI_CORSO]
        self.assertEqual(cat.conteggi_modi(qs), attesi)


class BarraFiltriCorsiTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("hr.barra", "hr-b@example.com", "pwd12345"))
        piano = TrainingPlan.objects.create(codice="PB1", nome="Piano Barra")
        TrainingCourse.objects.create(piano=piano, codice="99100", titolo="Corso barra", durata_ore_teorica=Decimal("1"))

    def test_tendine_si_applicano_da_sole_e_azioni_in_blocco_nascoste(self):
        html = self.client.get(reverse("anagrafica:formazione_corsi_list")).content.decode()
        for nome in ("piano", "stato", "obbligatorio"):
            self.assertRegex(html, rf'<select name="{nome}"[^>]*hx-trigger="change"')
        self.assertIn("Obbligatori e facoltativi", html)
        self.assertIn("spunta uno o più corsi", html)
        self.assertIn('class="cl-az"', html)
        self.assertIn(">Cerca</button>", html)
