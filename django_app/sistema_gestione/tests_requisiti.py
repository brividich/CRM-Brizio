"""MOD.133 -> checklist di audit: collegamento, evidenza, verifica alla chiusura. Dati sintetici."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.urls import reverse

from core.models import UserOnboarding
from gestione_specifiche import constants as GS
from gestione_specifiche.models import MOD133, RegistroOFI, RigaMOD133, Specifica

from .models import Audit, AuditEsito, ChecklistDomanda, ChecklistModello, RequisitoDaRiverificare
from .services import audit as service
from .services import checklist_excel as excel
from .services import checklist_norme as checklist
from .services import requisiti
from .tests_checklist_argomenti import ArgomentiBase, _xlsx


class RequisitiBase(ArgomentiBase):
    def setUp(self):
        super().setUp()
        self.modello = self.argomento()
        self.domanda = ChecklistDomanda.objects.get(sezione__modello=self.modello)
        self.riga = self.crea_riga()

    def crea_riga(self, codice="SPEC-1", stato=GS.STATO_IN_VALIDITA, **kw):
        spec = Specifica.objects.create(codice=codice, revisione="B", titolo="Specifica di prova", cliente="Cliente Prova", stato=stato)
        mod = MOD133.objects.create(specifica=spec)
        return RigaMOD133.objects.create(mod133=mod, ordine=1, rif_paragrafo="§ 4", argomento="Registrazioni",
                                         descrizione_modifiche="Conservare 10 anni", **kw)

    def audit_con_checklist(self, modello=None, **kw):
        audit = self.make_audit(checklist_norme=False, **kw)
        audit.checklist_argomenti.add(modello or self.modello)
        service.inizializza_checklist(audit)
        return audit


class ServizioTests(RequisitiBase):
    def test_collega_una_volta_sola_e_niente_mod174(self):
        self.assertEqual(requisiti.collega(self.riga, [self.domanda], utente=self.user), 1)
        self.assertEqual(requisiti.collega(self.riga, [self.domanda], utente=self.user), 0)
        self.assertFalse(RegistroOFI.objects.exists())

    def test_solo_con_specifica_in_validita(self):
        riga = self.crea_riga("SPEC-2", stato=GS.STATO_FLOW_DOWN)
        with self.assertRaises(requisiti.CollegamentoNonValido):
            requisiti.collega(riga, [self.domanda], utente=self.user)

    def test_segue_la_domanda_nella_nuova_revisione(self):
        requisiti.collega(self.riga, [self.domanda], utente=self.user)
        nuova = checklist.nuova_revisione(self.modello, utente=self.user, motivo="Prova")
        checklist.attiva(nuova, utente=self.user)
        audit = self.audit_con_checklist(nuova)
        self.assertEqual(list(requisiti.per_audit(audit)), [audit.esiti.get().pk])
        r = requisiti.per_righe([self.riga])[self.riga.pk][0]
        self.assertEqual((r.domanda.sezione.modello, r.in_uso), (nuova, True))

    def test_domanda_tolta_blocca_l_attivazione(self):
        requisiti.collega(self.riga, [self.domanda], utente=self.user)
        nuova = checklist.nuova_revisione(self.modello, utente=self.user, motivo="Prova")
        d = ChecklistDomanda.objects.get(sezione__modello=nuova)
        ChecklistDomanda.objects.create(sezione=d.sezione, punti="5", testo="Altra?")
        checklist.rimuovi_domanda(d)
        with self.assertRaisesMessage(checklist.ChecklistNonModificabile, "SPEC-1 § 4"):
            checklist.attiva(nuova, utente=self.user)

    def test_excel_conserva_il_collegamento(self):
        requisiti.collega(self.riga, [self.domanda], utente=self.user)
        nuova = checklist.nuova_revisione(self.modello, utente=self.user, motivo="Prova")
        excel.importa(nuova, _xlsx([["A", "", "", "", "4", "", "Domanda riscritta?", ""], ["A", "", "", "", "5", "", "Nuova?", ""]]))
        chiavi = dict(ChecklistDomanda.objects.filter(sezione__modello=nuova).values_list("punti", "chiave"))
        self.assertEqual(chiavi["4"], self.domanda.chiave)
        self.assertNotEqual(chiavi["5"], self.domanda.chiave)

    def test_crea_domanda_apre_la_nuova_revisione_e_la_riusa(self):
        dati = {"punti": "7", "testo": "Nuovo requisito?", "requisito": "", "evidenza_richiesta": ""}
        prima = requisiti.crea_domanda(self.riga, self.domanda.sezione, dati, utente=self.user)
        self.assertEqual((prima.sezione.modello.revisione, prima.sezione.modello.attivo), (1, False))
        seconda = requisiti.crea_domanda(self.riga, self.domanda.sezione, dict(dati, punti="8"), utente=self.user)
        self.assertEqual(seconda.sezione.modello_id, prima.sezione.modello_id)
        self.assertEqual(ChecklistDomanda.objects.filter(sezione__modello=self.modello).count(), 1)
        self.assertFalse(requisiti.per_righe([self.riga])[self.riga.pk][0].in_uso)

    def test_verifica_alla_chiusura(self):
        requisiti.collega(self.riga, [self.domanda], utente=self.user)
        audit = self.audit_con_checklist()
        esito = audit.esiti.get()
        self.assertEqual(requisiti.registra_verifiche(audit), 0)  # non valutata
        esito.esito = AuditEsito.ESITO_NA
        esito.save()
        self.assertEqual(requisiti.registra_verifiche(audit), 0)  # N/A non verifica
        esito.esito = AuditEsito.ESITO_CONFORME
        esito.save()
        self.assertEqual(requisiti.registra_verifiche(audit), 1)
        r = RequisitoDaRiverificare.objects.get()
        self.assertEqual(r.esito, esito)
        with self.assertRaises(requisiti.CollegamentoNonValido):
            requisiti.scollega(r)
        self.assertEqual(requisiti.per_audit(self.audit_con_checklist(numero="AUD-ALTRO")), {})
        Audit.objects.filter(pk=audit.pk).update(stato=Audit.STATO_CHIUSO)
        audit.refresh_from_db()
        self.assertEqual(list(requisiti.per_audit(audit)), [esito.pk])

    def test_domanda_valutata_prima_del_collegamento_resta_da_riverificare(self):
        audit = self.audit_con_checklist()
        esito = audit.esiti.get()
        esito.esito = AuditEsito.ESITO_CONFORME
        esito.save()
        requisiti.collega(self.riga, [self.domanda], utente=self.user)
        self.assertEqual(requisiti.registra_verifiche(audit), 0)

    def test_stesso_paragrafo_proposto(self):
        elenco = requisiti.checklist_collegabili(self.riga)
        self.assertTrue(elenco[0]["aperta"])
        self.assertTrue(elenco[0]["sezioni"][0]["domande"][0].proposta)


class RicercaTests(RequisitiBase):
    def test_checklist_dalla_domanda_e_dalla_specifica_collegata(self):
        from .ricerca_fonti import FonteChecklist

        nuova = checklist.nuova_revisione(self.modello, utente=self.user, motivo="Prova")
        self.assertEqual([r["url"] for r in FonteChecklist().cerca(None, "Domanda uno")],
                         [reverse("sistema_gestione:checklist_modello", args=[self.modello.pk])])
        self.assertEqual(FonteChecklist().cerca(None, "SPEC-77"), [])
        requisiti.collega(self.crea_riga("SPEC-77"), [self.domanda], utente=self.user)
        self.assertEqual(len(FonteChecklist().cerca(None, "SPEC-77")), 1)
        self.assertIn("SPEC-77", str([b.righe for b in FonteChecklist().brani()]))
        self.assertFalse(nuova.attivo)


class PagineTests(RequisitiBase):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser("requisiti-admin", password="x")
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.url = reverse("sistema_gestione:requisito_collega", args=[self.riga.pk])
        self.spec_url = reverse("gestione_specifiche:dettaglio", args=[self.riga.mod133.specifica_id])

    def test_giro_completo(self):
        self.assertContains(self.client.get(self.spec_url), self.url)
        self.assertContains(self.client.get(self.url), "Stesso paragrafo")
        r = self.client.post(self.url, {"azione": "collega", "domanda": [self.domanda.pk]})
        self.assertRedirects(r, self.spec_url + "#mod133", fetch_redirect_response=False)
        self.assertContains(self.client.get(self.spec_url), "Da riverificare in audit")
        audit = self.audit_con_checklist()
        esito = audit.esiti.get()
        for nome, args, testo in (
            ("audit_dettaglio", [audit.pk], "Da riverificare"), ("audit_esito_editor", [audit.pk, esito.pk], "Conservare 10 anni"),
            ("procedura_preparazione", [audit.pk], "Requisiti da riverificare"), ("checklist_norme", [], "Requisiti da riverificare"),
            ("checklist_modello", [self.modello.pk], "Da riverificare"),
        ):
            with self.subTest(nome):
                self.assertContains(self.client.get(reverse(f"sistema_gestione:{nome}", args=args)), testo)
        requisito = RequisitoDaRiverificare.objects.get()
        self.client.post(reverse("sistema_gestione:requisito_scollega", args=[requisito.pk]))
        self.assertFalse(RequisitoDaRiverificare.objects.exists())

    def test_verificato_visibile_dalla_specifica(self):
        requisiti.collega(self.riga, [self.domanda], utente=self.user)
        audit = self.audit_con_checklist()
        audit.esiti.update(esito=AuditEsito.ESITO_CONFORME)
        requisiti.registra_verifiche(audit)
        RequisitoDaRiverificare.objects.update(esito=audit.esiti.get())
        self.assertContains(self.client.get(self.spec_url), f"Verificato in {audit.numero}")

    def test_crea_dalla_finestra(self):
        self.client.post(self.url, {"azione": "crea", "sezione": self.domanda.sezione_id, "punti": "9", "testo": "Nuova?"})
        self.assertEqual(ChecklistModello.objects.filter(codice=self.modello.codice).count(), 2)
        self.assertContains(self.client.get(self.spec_url), "Rev.1 da attivare")
        self.client.post(self.url, {"azione": "crea", "sezione": self.domanda.sezione_id, "punti": "", "testo": ""})
        self.assertEqual(RequisitoDaRiverificare.objects.count(), 1)

    def test_senza_permesso(self):
        from unittest.mock import patch

        with patch("sistema_gestione.requisiti_views._has_perm", return_value=False):
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url, {"azione": "collega", "domanda": [self.domanda.pk]}).status_code, 403)
        self.assertFalse(RequisitoDaRiverificare.objects.exists())
