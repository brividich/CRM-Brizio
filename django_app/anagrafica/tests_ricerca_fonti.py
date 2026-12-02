"""Fonti di Anagrafica per «Cerca o vai a…» e per l'Assistente AI (``anagrafica/ricerca_fonti.py``).

Per ogni fonte: ricerca con parole in ordine libero, link giusto, permesso negato = niente righe,
brani completi e senza dati personali. Solo dati sintetici.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import ricerca_contenuti
from core.legacy_models import AnagraficaDipendente

from . import ricerca_fonti as rf
from .models import (
    AreaAziendale,
    CentroDiCosto,
    DipendenteRuoloOperativo,
    Fornitore,
    FornitoreDocumento,
    FornitoreValutazione,
    Mansione,
    Reparto,
    RuoloOperativo,
    RuoloQualifica,
    TipoQualifica,
)
from .models_formazione import (
    TrainingCourse,
    TrainingCourseArgomento,
    TrainingCourseDependency,
    TrainingCourseType,
    TrainingEnrollment,
    TrainingPlan,
    TrainingRequirementRule,
    TrainingSession,
)
from .models_skillmatrix import CompetenzaSkm, VoceMacchinaCatalogo
from .tests import _ensure_anagrafica_table

User = get_user_model()

NOME_PERSONA = "Zebedeo"
COGNOME_PERSONA = "Riservatissimo"


def _testo(brani) -> str:
    return "\n".join("\n".join([b.titolo, b.url, *b.righe]) for b in brani)


def _brano(fonte, chiave):
    return next(b for b in fonte.brani() if b.chiave == chiave)


@override_settings(LEGACY_AUTH_ENABLED=False)
class RicercaFontiAnagraficaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("rf_admin", "rf@example.invalid", "x")
        self.request = RequestFactory().get("/")
        self.request.user = self.admin
        self.oggi = timezone.localdate()
        self.persona = AnagraficaDipendente.objects.create(
            nome=NOME_PERSONA, cognome=COGNOME_PERSONA, aliasusername="rf.persona", mansione="SALDATORE SINT")
        self.capo = AnagraficaDipendente.objects.create(nome="Ottavio", cognome="Capoetto", aliasusername="rf.capo")

        # Organizzazione
        self.cdc = CentroDiCosto.objects.create(nome="CDC Officina sint", descrizione="Costi dell'officina sintetica")
        self.reparto = Reparto.objects.create(nome="Officina sint", descrizione="Lavorazioni meccaniche sintetiche",
                                              caporeparto_legacy_id=self.capo.pk)
        self.ruolo = RuoloOperativo.objects.create(nome="Saldatore sintetico", sigla="SLD", descrizione="Salda i pezzi")
        self.area = AreaAziendale.objects.create(nome="Saldatura sint", descrizione="Area saldatura",
                                                 reparto=self.reparto, centro_di_costo=self.cdc,
                                                 responsabile_legacy_id=self.capo.pk)
        self.area.ruoli_reparto.add(self.ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.persona.pk, ruolo=self.ruolo)

        # Qualifica e mansioni
        self.qualifica = TipoQualifica.objects.create(nome="Patentino saldatura sint", durata_mesi=24,
                                                      categoria=TipoQualifica.CAT_PROFESSIONALE,
                                                      descrizione="Abilita alla saldatura TIG")
        RuoloQualifica.objects.create(ruolo=self.ruolo, qualifica=self.qualifica, livello="Base", obbligatoria=True)
        self.mansione = Mansione.objects.create(nome="SALDATORE SINT", descrizione="Saldatura a TIG e MIG",
                                                livello_rischio=Mansione.RISCHIO_ALTO, dvr_revisione="Rev. 7")
        self.qualifica.mansioni_rischio.add(self.mansione)

        # Formazione
        self.piano = TrainingPlan.objects.create(codice="PSINT", nome="Sicurezza sintetica")
        self.tipo = TrainingCourseType.objects.create(nome="Sicurezza sint")
        self.base = TrainingCourse.objects.create(piano=self.piano, codice="SINT-000", titolo="Generale lavoratori sint",
                                                  durata_ore_teorica=Decimal("4"), stato="ATTIVO")
        self.corso = TrainingCourse.objects.create(
            piano=self.piano, tipo=self.tipo, codice="SINT-001", titolo="Saldatura sicura sintetica",
            descrizione="Rischi della saldatura e fumi", durata_ore_teorica=Decimal("8.00"), validita_mesi=60,
            obbligatorio=True, stato="ATTIVO", fonte_obbligo="LEGGE", riferimento_fonte="D.Lgs 81/08",
            articolo_fonte="art. 37", qualifica=self.qualifica)
        TrainingCourseArgomento.objects.create(corso=self.corso, ordine=1, argomento="Fumi di saldatura e aspirazione",
                                               ore_previste=Decimal("2"), riferimento="Allegato A punto 3")
        TrainingCourseDependency.objects.create(corso_principale=self.corso, prerequisito=self.base)
        TrainingRequirementRule.objects.create(corso=self.corso, mansione=self.mansione, is_mandatory=True,
                                               override_frequenza_mesi=36)
        TrainingRequirementRule.objects.create(corso=self.corso, ruolo_operativo=self.ruolo,
                                               legacy_anagrafica_id=self.persona.pk, note=f"solo per {COGNOME_PERSONA}")
        self.archiviato = TrainingCourse.objects.create(piano=self.piano, codice="SINT-OLD", titolo="Saldatura vecchia sintetica",
                                                        durata_ore_teorica=Decimal("2"), stato="ARCHIVIATO")
        piano_prova = TrainingPlan.objects.create(codice="PROVA", nome="Prova")
        self.di_prova = TrainingCourse.objects.create(piano=piano_prova, codice="SINT-PRV", titolo="Saldatura prova sintetica",
                                                      durata_ore_teorica=Decimal("1"), stato="ATTIVO")
        self.sessione = TrainingSession.objects.create(
            corso=self.corso, codice_sessione="ED-SINT-01", edizione="Gruppo saldatori",
            data_inizio=self.oggi + timedelta(days=10), data_fine=self.oggi + timedelta(days=11),
            sede="Aula magna sintetica", docente_nome="Docente Esterno Sint")
        TrainingEnrollment.objects.create(sessione=self.sessione, legacy_anagrafica_id=self.persona.pk)

        self.mansione_lav = CompetenzaSkm.objects.create(competenza_key="sint-saldatura-tig", display="Saldatura TIG sint",
                                                         tipo=CompetenzaSkm.TIPO_PROCESSO, area=self.area,
                                                         corso_qualificante=self.corso)
        self.mansione_lav.ruoli.add(self.ruolo)
        self.mansione_lav.mansioni_rischio.add(self.mansione)
        VoceMacchinaCatalogo.objects.create(codice="SINT-V1", nome="Preparazione lembi sint", mansione=self.mansione_lav,
                                            corso=self.corso, bloccante=True)

        # Fornitore
        self.fornitore = Fornitore.objects.create(
            ragione_sociale="Gas Tecnici Sintetici Srl", piva="01234567890", codice_fiscale="RSSMRA80A01H501U",
            citta="Città Sint", email="info@example.invalid", categoria=Fornitore.CATEGORIA_MATERIALI,
            accede_in_sede=True)
        FornitoreDocumento.objects.create(fornitore=self.fornitore, nome="DURC sint", tipo="DURC", file="x.pdf",
                                          data_scadenza=self.oggi + timedelta(days=90))
        FornitoreValutazione.objects.create(fornitore=self.fornitore, qualita=4, puntualita=5, comunicazione=3,
                                            note="Consegne regolari")

    # ── utilità ──
    def _cerca(self, fonte, q):
        return fonte.cerca(self.request, q)

    def assertSenzaDatiPersonali(self, testo):
        for vietato in (NOME_PERSONA, COGNOME_PERSONA, "RSSMRA80A01H501U"):
            self.assertNotIn(vietato, testo)

    # ── corsi ──
    def test_corsi_ricerca_ordine_libero_e_link(self):
        righe = self._cerca(rf.FonteCorsi(), "sintetica saldatura")
        self.assertEqual([r["url"] for r in righe], [reverse("anagrafica:formazione_corso_detail", args=[self.corso.pk])])
        self.assertTrue(self._cerca(rf.FonteCorsi(), "aspirazione fumi"), "cerca anche negli argomenti")

    def test_corsi_esclude_archiviati_e_prova(self):
        chiavi = {b.chiave for b in rf.FonteCorsi().brani()}
        self.assertIn(f"corso:{self.corso.pk}", chiavi)
        self.assertNotIn(f"corso:{self.archiviato.pk}", chiavi)
        self.assertNotIn(f"corso:{self.di_prova.pk}", chiavi)
        self.assertFalse(self._cerca(rf.FonteCorsi(), "vecchia saldatura"))

    def test_corso_brano_completo_senza_persone(self):
        testo = _testo([_brano(rf.FonteCorsi(), f"corso:{self.corso.pk}")])
        for atteso in ("SINT-001", "Rischi della saldatura e fumi", "8 h", "60 mesi", "D.Lgs 81/08 art. 37",
                       "Fumi di saldatura e aspirazione", "Allegato A punto 3", "SINT-000 Generale lavoratori sint",
                       "SALDATORE SINT", "rinnovo ogni 36 mesi", "Patentino saldatura sint", "Saldatura TIG sint",
                       "Preparazione lembi sint", "ED-SINT-01", "Aula magna sintetica", "1 iscritti"):
            self.assertIn(atteso, testo)
        self.assertSenzaDatiPersonali(testo)

    # ── edizioni ──
    def test_edizioni_ricerca_e_brano(self):
        righe = self._cerca(rf.FonteEdizioni(), "magna saldatura")
        self.assertEqual([r["url"] for r in righe],
                         [reverse("anagrafica:formazione_sessione_detail", args=[self.sessione.pk])])
        testo = _testo([_brano(rf.FonteEdizioni(), f"edizione:{self.sessione.pk}")])
        for atteso in ("ED-SINT-01", "Gruppo saldatori", "Aula magna sintetica", "Docente Esterno Sint", "Iscritti: 1"):
            self.assertIn(atteso, testo)
        self.assertSenzaDatiPersonali(testo)

    # ── mansioni ──
    def test_mansione_rischio(self):
        righe = self._cerca(rf.FonteMansioniRischio(), "mig tig")
        self.assertEqual([r["url"] for r in righe], [reverse("anagrafica:mansione_requisiti", args=[self.mansione.pk])])
        testo = _testo([_brano(rf.FonteMansioniRischio(), f"mansione:{self.mansione.pk}")])
        for atteso in ("Saldatura a TIG e MIG", "Alto (16h)", "Rev. 7", "Patentino saldatura sint",
                       "SINT-001", "Saldatura TIG sint", "Persone con questa mansione: 1"):
            self.assertIn(atteso, testo)
        self.assertSenzaDatiPersonali(testo)

    def test_mansione_lavorativa(self):
        righe = self._cerca(rf.FonteMansioniLavorative(), "lembi preparazione")
        self.assertEqual([r["url"] for r in righe],
                         [reverse("anagrafica:mansionario_mansione", args=[self.mansione_lav.pk])])
        testo = _testo([_brano(rf.FonteMansioniLavorative(), f"mansionelav:{self.mansione_lav.pk}")])
        for atteso in ("Saldatura sint", "Officina sint", "SLD · Saldatore sintetico", "SALDATORE SINT",
                       "SINT-001", "Preparazione lembi sint", "bloccante"):
            self.assertIn(atteso, testo)
        self.assertSenzaDatiPersonali(testo)

    # ── organizzazione ──
    def test_reparto_area_ruolo_cdc(self):
        url_rep = reverse("anagrafica:struttura_org") + f"#scheda-reparto-{self.reparto.pk}"
        self.assertEqual([r["url"] for r in self._cerca(rf.FonteReparti(), "meccaniche lavorazioni")], [url_rep])
        self.assertEqual([r["url"] for r in self._cerca(rf.FonteAree(), "saldatura area")], [url_rep])
        self.assertEqual([r["url"] for r in self._cerca(rf.FonteRuoli(), "pezzi salda")],
                         [reverse("anagrafica:struttura_org") + f"#scheda-ruolo-{self.ruolo.pk}"])
        self.assertEqual([r["url"] for r in self._cerca(rf.FonteCentriCosto(), "officina cdc")],
                         [reverse("anagrafica:centri_costo") + f"?centro={self.cdc.pk}"])

        reparto = _testo([_brano(rf.FonteReparti(), f"reparto:{self.reparto.pk}")])
        for atteso in ("Lavorazioni meccaniche sintetiche", "Saldatura sint", "CDC Officina sint",
                       "Saldatore sintetico", "Saldatura TIG sint"):
            self.assertIn(atteso, reparto)
        self.assertIn("capoetto", reparto.lower(), "il caporeparto è un dato organizzativo")
        ruolo = _testo([_brano(rf.FonteRuoli(), f"ruolo:{self.ruolo.pk}")])
        for atteso in ("SLD", "Salda i pezzi", "Patentino saldatura sint", "obbligatoria", "livello Base",
                       "Saldatura TIG sint", "Persone con questo ruolo: 1"):
            self.assertIn(atteso, ruolo)
        self.assertNotIn("solo per", ruolo, "le regole per singolo dipendente restano fuori")
        cdc = _testo([_brano(rf.FonteCentriCosto(), f"cdc:{self.cdc.pk}")])
        self.assertIn("Saldatura sint (reparto Officina sint)", cdc)
        area = _testo([_brano(rf.FonteAree(), f"area:{self.area.pk}")])
        self.assertIn("CDC Officina sint", area)
        for testo in (reparto, ruolo, cdc, area):
            self.assertSenzaDatiPersonali(testo)

    # ── qualifiche ──
    def test_qualifica(self):
        righe = self._cerca(rf.FonteQualifiche(), "tig abilita")
        self.assertEqual([r["url"] for r in righe], [reverse("anagrafica:tipo_qualifica_detail", args=[self.qualifica.pk])])
        testo = _testo([_brano(rf.FonteQualifiche(), f"qualifica:{self.qualifica.pk}")])
        for atteso in ("Professionale", "24 mesi", "Abilita alla saldatura TIG", "SLD · Saldatore sintetico",
                       "SALDATORE SINT", "SINT-001 Saldatura sicura sintetica"):
            self.assertIn(atteso, testo)
        self.assertSenzaDatiPersonali(testo)

    # ── fornitori ──
    def test_fornitore(self):
        righe = self._cerca(rf.FonteFornitori(), "sintetici gas")
        self.assertEqual([r["url"] for r in righe], [reverse("fornitori:fornitore_detail", args=[self.fornitore.pk])])
        self.assertFalse(self._cerca(rf.FonteFornitori(), "RSSMRA80A01H501U"), "il codice fiscale non si cerca")
        testo = _testo([_brano(rf.FonteFornitori(), f"fornitore:{self.fornitore.pk}")])
        for atteso in ("01234567890", "Materiali", "info@example.invalid", "DURC sint", "qualità 4/5",
                       "Consegne regolari", "Documenti di sicurezza"):
            self.assertIn(atteso, testo)
        self.assertSenzaDatiPersonali(testo)

    # ── permessi ──
    def test_permesso_negato_nasconde(self):
        coppie = [
            ("_vede_formazione", rf.FonteCorsi(), "saldatura sintetica"),
            ("_vede_edizioni", rf.FonteEdizioni(), "ED-SINT"),
            ("_vede_mansioni_rischio", rf.FonteMansioniRischio(), "SALDATORE"),
            ("_vede_mansionario", rf.FonteMansioniLavorative(), "Saldatura TIG"),
            ("_vede_struttura", rf.FonteReparti(), "Officina sint"),
            ("_vede_struttura", rf.FonteRuoli(), "Saldatore sintetico"),
            ("_vede_struttura", rf.FonteAree(), "Saldatura sint"),
            ("_vede_centri_costo", rf.FonteCentriCosto(), "CDC Officina"),
            ("_vede_qualifiche", rf.FonteQualifiche(), "Patentino"),
            ("_vede_fornitori", rf.FonteFornitori(), "Gas Tecnici"),
        ]
        for gate, fonte, q in coppie:
            with self.subTest(fonte=fonte.chiave):
                self.assertTrue(fonte.puo_vedere(self.request))
                self.assertIn(f"{fonte.chiave}:*", fonte.chiavi_consentite(self.request))
                with mock.patch.object(rf, gate, return_value=False):
                    self.assertFalse(fonte.puo_vedere(self.request))
                    self.assertEqual(fonte.chiavi_consentite(self.request), set())
                    urls = {r["url"] for r in ricerca_contenuti.cerca(self.request, q) if r.get("tipo") == fonte.tipo
                            and r.get("module") == fonte.etichetta}
                    self.assertEqual(urls, set())

    def test_gate_fail_closed(self):
        utente = User.objects.create_user("rf_base", "base@example.invalid", "x")
        richiesta = RequestFactory().get("/")
        richiesta.user = utente
        with mock.patch("core.middleware.acl_allows_path", side_effect=RuntimeError("guasto")):
            self.assertFalse(rf._vede_fornitori(richiesta))
            self.assertFalse(rf._vede_formazione(richiesta))
