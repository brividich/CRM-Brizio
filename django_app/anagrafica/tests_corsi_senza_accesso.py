"""Corsi per chi non entra nel portale e verifica di più qualifiche insieme (dati sintetici)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale as Aziendale, DipendenteQualifica, DocumentoDipendente, TipoQualifica
from anagrafica.models_elearning import TrainingElearningLinkAperto
from anagrafica.models_formazione import (
    TrainingAssignment, TrainingCertificate, TrainingCourse, TrainingEmployeeRecord, TrainingEnrollment, TrainingPlan,
    TrainingSession, TrainingSlide,
)
from anagrafica.services import elearning_senza_accesso as S
from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.models import AuditLog, Profile

from .tests import _ensure_anagrafica_table


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.oggi = timezone.localdate()
        self.anna, self.marco, self.sara = (
            AnagraficaDipendente.objects.create(nome=n, cognome=c, aliasusername=f"{n}.{c}".lower(), reparto=r)
            for n, c, r in (("ANNA", "ESEMPIO", "TORNI"), ("MARCO", "INVENTATO", "CNC"), ("SARA", "FINTIZI", "CNC")))
        for p in (self.anna, self.marco, self.sara):
            Aziendale.objects.create(legacy_anagrafica_id=p.id)
        self.hr = get_user_model().objects.create_superuser("sa_hr", "sa@example.invalid", "x")
        self.base = get_user_model().objects.create_user("sa_base", password="x")
        self.client.force_login(self.hr)

    def _corso(self, codice, titolo, *, online=True):
        piano, _ = TrainingPlan.objects.get_or_create(codice="SA-P", defaults={"nome": "Piano di prova"})
        c = TrainingCourse.objects.create(piano=piano, codice=codice, titolo=titolo, stato="ATTIVO", is_active=True,
                                          is_elearning=online, durata_ore_teorica=1)
        TrainingSlide.objects.create(corso=c, ordine=1, titolo="Pagina 1")
        return c

    def _record(self, corso, p, **extra):
        return TrainingEmployeeRecord.objects.create(corso=corso, legacy_anagrafica_id=p.id, idoneo=True,
                                                     data_completamento=self.oggi - timedelta(days=5), **extra)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class SenzaAccessoTests(_Base):
    def setUp(self):
        super().setUp()
        # Sara è entrata, Marco ha l'utente ma non è mai entrato, Anna non ha l'utente.
        for p, entrata in ((self.marco, None), (self.sara, timezone.now())):
            u = UtenteLegacy.objects.create(nome=p.nome, email=f"{p.nome.lower()}@example.invalid", password="x", attivo=True)
            AnagraficaDipendente.objects.filter(pk=p.pk).update(utente_id=u.id)
            dj = get_user_model().objects.create_user(f"sa_{p.nome}".lower(), password="x")
            get_user_model().objects.filter(pk=dj.pk).update(last_login=entrata)
            Profile.objects.update_or_create(user=dj, defaults={"legacy_user_id": u.id, "legacy_ruolo": "base"})
        self.corso = self._corso("SA1", "Corso di prova")
        self.entro = self.oggi + timedelta(days=10)
        for p in (self.anna, self.marco, self.sara):
            TrainingAssignment.objects.create(corso=self.corso, legacy_anagrafica_id=p.id, due_date=self.entro)
        self.pagina = reverse("anagrafica:elearning_senza_accesso")
        self.foglio = reverse("anagrafica:elearning_senza_accesso_foglio")
        self.attiva = reverse("anagrafica:elearning_senza_accesso_link")

    def test_chi_e_che_cosa(self):
        dati = S.calcola()
        self.assertEqual({p["legacy_id"]: p["motivo"] for p in dati["persone"]},
                         {self.anna.id: S.SENZA_UTENTE, self.marco.id: S.MAI_ENTRATO})
        c = dati["corsi"][0]
        self.assertEqual((c["n"], c["entro"], c["attivo"], dati["con_corsi"]), (2, self.entro, False, 2))
        # Fatto prima dell'assegnazione: è un rinnovo, resta da fare. Fatto dopo: chiuso.
        rec = self._record(self.corso, self.anna)
        self.assertEqual(S.calcola()["corsi"][0]["n"], 2)
        TrainingEmployeeRecord.objects.filter(pk=rec.pk).update(data_completamento=self.oggi)
        self.assertEqual(S.calcola()["corsi"][0]["n"], 1)

    def test_edizione_online_si_aula_no(self):
        for codice, modalita in (("SA2", "ONLINE"), ("SA3", "IN_SEDE")):
            corso = self._corso(codice, f"Corso {modalita}")
            s = TrainingSession.objects.create(corso=corso, codice_sessione=codice, stato="IN_CORSO", modalita=modalita,
                                               data_inizio=self.oggi, data_fine=self.entro)
            TrainingEnrollment.objects.create(sessione=s, legacy_anagrafica_id=self.anna.id)
        anna = next(p for p in S.calcola()["persone"] if p["legacy_id"] == self.anna.id)
        self.assertEqual({(c["corso"].codice, c["entro"]) for c in anna["corsi"]}, {("SA1", self.entro), ("SA2", self.entro)})

    def test_online_spento_e_fermo(self):
        TrainingCourse.objects.filter(pk=self.corso.pk).update(is_elearning=False)
        dati = S.calcola()
        self.assertEqual((dati["corsi"], dati["con_corsi"]), ([], 0))
        self.assertEqual([(f["n"], f["n_mai"], f["entro"]) for f in dati["fermi"]], [(3, 2, self.entro)])
        self.assertContains(self.client.get(self.pagina), "Assegnazioni ferme")

    def test_attiva_link_e_fogli(self):
        self.assertRedirects(self.client.get(self.foglio), self.pagina, fetch_redirect_response=False)
        ieri = (self.oggi - timedelta(days=1)).isoformat()
        for brutta in (ieri, "domani"):
            self.client.post(self.attiva, {"corsi": [self.corso.pk], "scade_il": brutta})
            self.assertFalse(TrainingElearningLinkAperto.objects.exists())
        altro = self._corso("SA9", "Corso che nessuno deve fare")
        self.client.post(self.attiva, {"corsi": [self.corso.pk, altro.pk]})
        link = TrainingElearningLinkAperto.objects.get()
        self.assertEqual((link.corso, link.attivo), (self.corso, True))
        self.client.post(self.attiva, {"corsi": [self.corso.pk]})
        self.assertEqual(TrainingElearningLinkAperto.objects.get().token, link.token)
        r = self.client.get(self.foglio)
        self.assertContains(r, "Reparto CNC"); self.assertContains(r, "Reparto TORNI")
        self.assertNotContains(r, "INVENTATO")  # il foglio da appendere non porta nomi
        r = self.client.get(self.foglio, {"nomi": "1", "reparto": "CNC"})
        self.assertContains(r, "INVENTATO"); self.assertNotContains(r, "ESEMPIO"); self.assertNotContains(r, "FINTIZI")

    def test_filtri_export_permessi(self):
        r = self.client.get(self.pagina, {"reparto": "TORNI"})
        self.assertEqual([p["legacy_id"] for p in r.context["persone"]], [self.anna.id])
        from types import SimpleNamespace

        from django.http import QueryDict

        from anagrafica.exports import EXPORT_SPECS

        spec = EXPORT_SPECS["elearning_senza_accesso"]
        req = SimpleNamespace(GET=QueryDict("reparto=CNC"), user=self.hr)
        self.assertEqual((len(spec.dataset(req, "filtered")), len(spec.dataset(req, "full"))), (1, 2))
        self.client.force_login(self.base)
        for url in (self.pagina, self.foglio):
            self.assertNotEqual(self.client.get(url).status_code, 200)
        self.client.post(self.attiva, {"corsi": [self.corso.pk]})
        self.assertFalse(TrainingElearningLinkAperto.objects.exists())


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class VerificaQualificheTests(_Base):
    def setUp(self):
        super().setUp()
        self.tipo = TipoQualifica.objects.create(nome="Qualifica di prova")
        corso = self._corso("SAQ", "Corso della qualifica", online=False)
        con_file, senza_file = self._record(corso, self.anna), self._record(corso, self.marco)
        doc = DocumentoDipendente(legacy_anagrafica_id=self.anna.id, tipo="CERTIFICATO_FORMAZIONE", nome_originale="a.pdf")
        doc.file.save("a.pdf", ContentFile(b"%PDF-1.4 prova"), save=True)
        self.addCleanup(doc.file.delete, save=False)
        TrainingCertificate.objects.create(record=con_file, legacy_anagrafica_id=self.anna.id, data_rilascio=self.oggi,
                                           file_attestato=doc)
        self.q_file, self.q_corso, self.q_nulla = (
            DipendenteQualifica.objects.create(legacy_anagrafica_id=p.id, tipo=self.tipo, data_conseguimento=self.oggi,
                                               record_formazione=rec)
            for p, rec in ((self.anna, con_file), (self.marco, senza_file), (self.sara, None)))
        self.pagina = reverse("anagrafica:qualifiche_verifica")

    def _verificate(self):
        return set(DipendenteQualifica.objects.filter(verificata=True).values_list("pk", flat=True))

    def test_prova_accanto_e_filtri(self):
        r = self.client.get(self.pagina)
        self.assertEqual([x["prova"]["tipo"] for x in r.context["righe"]], ["documento", "corso", "nessuna"])
        self.assertContains(r, reverse("anagrafica:formazione_attestato_file", args=[self.q_file.record_formazione_id]))
        r = self.client.get(self.pagina, {"prova": "corso"})
        self.assertEqual([x["q"].pk for x in r.context["righe"]], [self.q_corso.pk])
        # Il cruscotto conta le stesse qualifiche.
        r = self.client.get(reverse("anagrafica:qualifiche_dashboard"))
        self.assertEqual((r.context["n_da_verificare"], r.context["n_con_evidenza"]), (3, 1))

    def test_attestato_di_un_corso_annullato_non_e_prova(self):
        TrainingEmployeeRecord.objects.filter(pk=self.q_file.record_formazione_id).update(annullato_il=timezone.now())
        righe = self.client.get(self.pagina).context["righe"]
        self.assertEqual({r["q"].pk: r["prova"]["tipo"] for r in righe}[self.q_file.pk], "nessuna")

    def test_verifica_insieme(self):
        self.client.post(self.pagina, {"qualifiche": [self.q_file.pk, self.q_corso.pk]})
        self.assertEqual(self._verificate(), set())  # una è senza documento: serve la conferma
        self.client.post(self.pagina, {"qualifiche": [self.q_file.pk]})
        self.assertEqual(self._verificate(), {self.q_file.pk})
        self.client.post(self.pagina, {"qualifiche": [self.q_file.pk, self.q_corso.pk], "controllate": "1"})
        self.assertEqual(self._verificate(), {self.q_file.pk, self.q_corso.pk})
        self.q_corso.refresh_from_db()
        self.assertEqual(self.q_corso.verificata_da, self.hr); self.assertIsNotNone(self.q_corso.verificata_il)
        self.assertEqual(AuditLog.objects.filter(azione="qualifiche_verificate").count(), 2)

    def test_solo_hr(self):
        self.client.force_login(self.base)
        self.assertNotEqual(self.client.get(self.pagina).status_code, 200)
        self.client.post(self.pagina, {"qualifiche": [self.q_file.pk]})
        self.assertEqual(self._verificate(), set())
