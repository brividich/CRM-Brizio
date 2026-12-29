"""PART 145 / P11TF12: verifica con prove, riqualifica dopo intervento, configurazione proposta, fascicolo cliente.

Dati sintetici.
"""
from __future__ import annotations

import io
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import TrainingCourse, TrainingDeadline, TrainingPlan
from anagrafica.models_mpq import (
    AbilitazioneProcesso,
    ClienteQualificante,
    ParametroVerificaMacchina,
    ProcessoQualificato,
    QualificaMacchina,
    RequisitoMacchina,
    RequisitoQualifica,
    VerificaMacchina,
)
from anagrafica.services import mpq_macchine, mpq_profili
from core.models import UserOnboarding

from .models import (
    Asset,
    AssetCategory,
    AssetDocument,
    MaintenanceInterventionTemplate,
    MaintenanceOccurrence,
    MaintenancePlanAssignment,
    WorkOrder,
)
from .services import fascicolo_cliente, maintenance_domain, part145_dossier, sezione_processo

User = get_user_model()


def _utente(nome, **extra):
    user = User.objects.create_user(username=nome, password="x", email=f"{nome}@example.test", **extra)
    UserOnboarding.objects.update_or_create(
        user=user, defaults={"completed": True, "skipped": False, "completed_at": timezone.now()})
    return user


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class _Base(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.admin = _utente("prove.admin", is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)
        self.cliente = ClienteQualificante.objects.create(nome="Cliente sintetico prove")
        self.proc = ProcessoQualificato.objects.create(
            nome="Foratura sintetica", cliente=self.cliente, tipo_validita="ILLIMITATA", frequenza_macchine_mesi=12,
            sezione_dedicata=True, sezione_sigla="P11TF12")
        self.asset = Asset.objects.create(asset_tag="SYN-P11-1", name="Centro sintetico", serial_number="S1")
        self.piano = MaintenanceInterventionTemplate.objects.create(code="syn-p11", label="Qualifica P11TF12 sintetica")
        self.assegnazione = MaintenancePlanAssignment.objects.create(
            plan=self.piano, target_type="ASSET", asset=self.asset, frequency="YEARS", interval=1)
        self.occ = MaintenanceOccurrence.objects.create(
            plan=self.piano, asset=self.asset, assignment=self.assegnazione, due_date=self.oggi, source="SCHEDULER")

    def _collega(self):
        self.qm = mpq_macchine.collega(self.proc, self.asset)
        RequisitoMacchina.objects.create(processo=self.proc, tipo="VERIFICA_PERIODICA", descrizione="Annuale", piano=self.piano)
        self.giri = ParametroVerificaMacchina.objects.create(
            processo=self.proc, nome="Giri", tolleranza_pct=Decimal("10"), punti=3)

    def _verifica(self, data=None, misurato="1010", **extra):
        ver = mpq_macchine.registra_verifica(self.qm, tipo="PERIODICA", data=data or self.oggi,
                                             righe=[(self.giri, {"nominale": "1000", "misurato": misurato})], **extra)
        self.qm.refresh_from_db()
        return ver


class VerificaTests(_Base):
    def setUp(self):
        super().setUp()
        self._collega()

    def test_vuota_o_con_strumento_scaduto_rifiutata(self):
        with self.assertRaises(mpq_macchine.VerificaNonValida):
            mpq_macchine.registra_verifica(self.qm, tipo="PERIODICA", data=self.oggi, righe=[])
        with self.assertRaises(mpq_macchine.VerificaNonValida):
            self._verifica(strumento="Campione", strumento_scadenza=self.oggi - timedelta(days=1))
        self.assertFalse(VerificaMacchina.objects.exists())

    def test_manutenzione_di_qualifica_non_si_chiude_senza_misure(self):
        with self.assertRaises(maintenance_domain.OccurrenceCompletionError):
            maintenance_domain.complete_occurrence(self.occ, user=self.admin)
        veloce = self.client.post(reverse("assets:occurrence_quick_complete", args=[self.occ.pk]), HTTP_HX_REQUEST="true")
        self.assertEqual(veloce.status_code, 409)
        self.occ.refresh_from_db()
        self.assertEqual(self.occ.status, "OPEN")

    def test_registra_dalla_manutenzione_chiude_allega_e_qualifica(self):
        url = reverse("assets:occurrence_complete", args=[self.occ.pk])
        self.assertContains(self.client.get(url), "Strumento usato")
        base = {"tipo": "PERIODICA", "data": self.oggi.isoformat(), "strumento": "Tachimetro sintetico",
                f"nom_{self.giri.pk}": "1000", f"mis_{self.giri.pk}": "1020"}
        # Secondo punto compilato a metà: errore, niente registrato.
        self.assertContains(self.client.post(url, {**base, f"nom_{self.giri.pk}_1": "2000"}), "punto 2")
        self.client.post(url, {**base, f"nom_{self.giri.pk}_1": "2000", f"mis_{self.giri.pk}_1": "2050"})
        ver = VerificaMacchina.objects.get()
        self.assertEqual((ver.esito, ver.misure.count(), ver.occorrenza_id), ("OK", 2, self.occ.pk))
        self.occ.refresh_from_db()
        self.qm.refresh_from_db()
        self.assertEqual((self.occ.status, self.occ.attachments.count()), ("DONE", 1))
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_QUALIFICATA)
        self.assertTrue(MaintenanceOccurrence.objects.filter(plan=self.piano, asset=self.asset, status="OPEN").exists())

    def test_non_conforme_lascia_aperta_la_manutenzione(self):
        self._verifica(misurato="1300", occorrenza=self.occ)
        self.occ.refresh_from_db()
        self.assertEqual((self.qm.stato, self.occ.status), (QualificaMacchina.STATO_SOSPESA, "OPEN"))

    def test_verifica_vecchia_non_cambia_lo_stato_deciso_dopo(self):
        self._verifica(misurato="1300")
        self._verifica(data=self.oggi - timedelta(days=30))
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_SOSPESA)

    def test_prova_funzionale_senza_risposta_e_errore(self):
        prova = ParametroVerificaMacchina.objects.create(processo=self.proc, nome="Blocco", tipo="PROVA")
        resp = self.client.post(reverse("anagrafica:mpq_verifica_add", args=[self.qm.pk]), {
            "data": self.oggi.isoformat(), "strumento": "T", f"nom_{self.giri.pk}": "1000", f"mis_{self.giri.pk}": "1000"})
        self.assertContains(resp, "indica se la prova")
        self.assertFalse(prova.processo.qualifiche_macchina.get().verifiche.exists())

    def test_rapporto_pdf(self):
        ver = self._verifica(strumento="Tachimetro")
        resp = self.client.get(reverse("anagrafica:mpq_verifica_rapporto", args=[ver.pk]))
        self.assertTrue(resp.content.startswith(b"%PDF"))


class RiqualificaTests(_Base):
    def setUp(self):
        super().setUp()
        self._collega()

    def _rapporto(self, giorno, categoria="INTERVENTI"):
        with self.captureOnCommitCallbacks(execute=True):
            return AssetDocument.objects.create(
                asset=self.asset, category=categoria, original_name=f"Rapporto sostituzione {giorno:%d-%m-%Y}.pdf",
                file=ContentFile(b"%PDF-1.4", name="r.pdf"))

    def test_rapporto_caricato_dopo_la_verifica_chiede_valutazione(self):
        self._verifica(data=self.oggi - timedelta(days=20))
        self._rapporto(self.oggi - timedelta(days=40))
        self._rapporto(self.oggi - timedelta(days=5), categoria="MANUALI")
        self.qm.refresh_from_db()
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_QUALIFICATA)
        self._rapporto(self.oggi - timedelta(days=5))
        self.qm.refresh_from_db()
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_DA_VALUTARE)

    def test_verifica_registrata_in_ritardo_trova_l_intervento_successivo(self):
        WorkOrder.objects.create(asset=self.asset, title="Mandrino sostituito", kind="CORRECTIVE", status="DONE",
                                 closed_at=timezone.now() - timedelta(days=3))
        self._verifica(data=self.oggi - timedelta(days=30))
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_DA_VALUTARE)
        self.assertIn("Mandrino sostituito", self.qm.motivo_stato)

    def test_non_incide_chiude_gli_interventi_gia_valutati(self):
        self._rapporto(self.oggi - timedelta(days=5))
        self._verifica(data=self.oggi - timedelta(days=20))
        url = reverse("anagrafica:mpq_qualifica_macchina_stato", args=[self.qm.pk])
        self.client.post(url, {"azione": "non_incide"})
        self.qm.refresh_from_db()
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_DA_VALUTARE)  # senza motivo no
        self.client.post(url, {"azione": "non_incide", "motivo": "Solo carter"})
        self.qm.refresh_from_db()
        self.assertEqual(self.qm.stato, QualificaMacchina.STATO_QUALIFICATA)
        self.assertEqual(mpq_macchine.interventi_dopo(self.qm), [])

    def test_macchina_mai_verificata_segnala_l_intervento_dopo_la_qualifica_annuale(self):
        MaintenanceOccurrence.objects.filter(pk=self.occ.pk).update(status="DONE", completed_on=self.oggi - timedelta(days=60))
        self._rapporto(self.oggi - timedelta(days=10))
        dati = sezione_processo.costruisci("P11TF12")
        sezioni = {s.codice: s for s in dati["sezioni"]}
        alte = {r[1] for r in sezioni["aperte"].righe if r[0] == "Alta"}
        self.assertLessEqual({"Macchina da qualificare", "Intervento dopo la verifica"}, alte)
        esiti = {r[1]: r[0] for r in sezioni["audit_pronti"].righe}
        self.assertEqual(esiti["Interventi valutati per la riqualifica"], "Manca")


class ConfigurazioneTests(_Base):
    def test_p11tf12_si_compila_una_volta_sola(self):
        self.proc.frequenza_macchine_mesi = None
        self.proc.save()
        url = reverse("anagrafica:mpq_completa", args=[self.proc.pk])
        self.assertContains(self.client.get(url), "Voci della verifica (MOD.161)")
        chiavi = [p["chiave"] for p in mpq_profili.proposte(self.proc)]
        self.client.post(url, {"voce": chiavi})
        self.proc.refresh_from_db()
        self.assertEqual(self.proc.frequenza_macchine_mesi, 12)
        self.assertEqual(self.proc.parametri_verifica.count(), 6)
        self.assertEqual(self.proc.requisiti_macchina.get().piano, self.piano)
        self.assertEqual(mpq_profili.proposte(self.proc), [])

    def test_part145_applica_solo_le_scelte(self):
        p145 = ProcessoQualificato.objects.create(nome="Manutenzione sintetica", regime="PART145", cliente=self.cliente)
        cat = AssetCategory.objects.create(code="syn-controllo", label="Controllo")
        cmm = Asset.objects.create(asset_tag="SYN-CMM", name="Misura sintetica", part_145=True, asset_category=cat)
        cinematica = MaintenanceInterventionTemplate.objects.create(code="syn-cin", label="Cinematica")
        MaintenanceOccurrence.objects.create(plan=cinematica, asset=cmm, due_date=self.oggi)
        corso = TrainingCourse.objects.create(piano=TrainingPlan.objects.create(codice="SYN", nome="Piano"), codice="S145",
                                              titolo="PART 145 sintetico", durata_ore_teorica=1)
        for lid in (990101, 990102):
            TrainingDeadline.objects.create(corso=corso, legacy_anagrafica_id=lid, stato_scadenza="VALIDO",
                                            data_ultimo_completamento=self.oggi - timedelta(days=30))
        url = reverse("anagrafica:mpq_completa", args=[p145.pk])
        with patch("anagrafica.views_mpq._nomi_map", return_value={990101: "Persona Uno", 990102: "Persona Due"}):
            self.assertContains(self.client.get(url), "Persona Uno")
            # Contratto a metà: errore e niente applicato.
            self.assertContains(self.client.post(url, {"contratto_nome": "ACC-1", "prova": [cinematica.pk]}), "servono riferimento e scadenza")
            cinematica.refresh_from_db()
            self.assertFalse(cinematica.attachment_required)
            self.client.post(url, {"voce": ["corso_24"], "prova": [cinematica.pk], "persone": ["990101", "1"],
                                   "contratto_nome": "ACC-1", "contratto_scadenza": (self.oggi + timedelta(days=40)).isoformat(),
                                   "perimetro": [self.proc.pk], f"taratura_{cmm.pk}": (self.oggi - timedelta(days=100)).isoformat()})
        cinematica.refresh_from_db()
        self.proc.refresh_from_db()
        self.assertTrue(cinematica.attachment_required)
        self.assertTrue(self.proc.perimetro_part145)
        self.assertEqual(list(p145.abilitazioni.values_list("legacy_anagrafica_id", "is_part145")), [(990101, True)])
        self.assertEqual(p145.requisiti.get().tipo, RequisitoQualifica.TIPO_CONTRATTO)
        self.assertEqual(part145_dossier._controlli_attrezzi([cmm.pk])[cmm.pk]["classe"], "Taratura")
        dati = part145_dossier.costruisci(con_audit=True)
        esiti = {r[1]: r[0] for s in dati["sezioni"] if s.codice == "audit_pronti" for r in s.righe}
        self.assertEqual(esiti["Contratto quadro in vigore"], "Pronto")
        self.assertEqual(esiti["Strumenti di misura tarati"], "Pronto")
        self.assertEqual(esiti["Formazione ogni 24 mesi"], "Pronto")
        self.assertEqual(esiti[f"Audit di sistema e di prodotto {self.oggi.year}"], "Manca")

    def test_serve_la_gestione(self):
        self.client.force_login(_utente("prove.base"))
        self.client.post(reverse("anagrafica:mpq_completa", args=[self.proc.pk]), {"voce": ["parametri"]})
        self.assertFalse(self.proc.parametri_verifica.exists())


class FascicoloTests(_Base):
    def setUp(self):
        super().setUp()
        self._collega()
        AbilitazioneProcesso.objects.create(processo=self.proc, legacy_anagrafica_id=990201)

    @staticmethod
    def _testo(contenuto):
        import fitz

        with fitz.open(stream=contenuto, filetype="pdf") as doc:
            return len(doc), "\n".join(p.get_text() for p in doc)

    @staticmethod
    def _pdf(testo):
        import fitz

        doc = fitz.open()
        doc.new_page().insert_text((72, 72), testo)
        return doc.tobytes()

    def test_pdf_con_rapporto_e_stato_vero_senza_nomi(self):
        self._verifica(documento=SimpleUploadedFile("firmato.pdf", self._pdf("RAPPORTO FIRMATO"), "application/pdf"),
                       strumento="Tachimetro sintetico", occorrenza=self.occ)
        with patch("anagrafica.views_mpq._nomi_map", return_value={990201: "Persona Riservata"}):
            url = reverse("assets:processo_fascicolo", args=["P11TF12"])
            pagina = self.client.get(url)
            self.assertContains(pagina, "Prima di inviarlo")
            resp = self.client.get(url, {"formato": "pdf", "allegati": "1"})
        _n, testo = self._testo(resp.content)
        for atteso in ("SYN-P11-1", "Tachimetro sintetico", "RAPPORTO FIRMATO", "Allegato n. 1"):
            self.assertIn(atteso, testo)
        for vietato in ("Persona Riservata", "Da sistemare", "Allegato n. 2"):
            self.assertNotIn(vietato, testo)

    def test_allegato_illeggibile_resta_dichiarato(self):
        self._verifica(documento=SimpleUploadedFile("rotto.docx", b"non un pdf"), occorrenza=self.occ)
        dati = fascicolo_cliente.costruisci([self.proc], titolo="Prova", dal=self.oggi, al=self.oggi)
        _n, testo = self._testo(fascicolo_cliente.esporta_pdf(dati)[0])
        self.assertIn("Su richiesta", testo)

    def test_importate_senza_scadenza_dichiarata(self):
        MaintenanceOccurrence.objects.filter(pk=self.occ.pk).update(status="DONE", completed_on=self.oggi, source="IMPORT")
        dati = fascicolo_cliente.costruisci([self.proc], titolo="Prova", dal=self.oggi, al=self.oggi)
        self.assertEqual(dict(dati["riepilogo"])["Entro la scadenza"], "—")

    def test_rapporto_nei_documenti_e_un_intervento(self):
        for nome in (f"Mandrino {self.oggi:%d-%m-%Y}.pdf", "Senza data.pdf"):
            AssetDocument.objects.create(asset=self.asset, category="INTERVENTI", original_name=nome,
                                         file=ContentFile(self._pdf("RAPPORTO DITTA"), name="i.pdf"))
        self._verifica(strumento="Tachimetro", occorrenza=self.occ)
        dati = fascicolo_cliente.costruisci([self.proc], titolo="Prova", dal=self.oggi, al=self.oggi)
        interventi = next(t for t in dati["tabelle"] if t.titolo == "Interventi non programmati")
        self.assertEqual([r[2] for r in interventi.righe], [f"Mandrino {self.oggi:%d-%m-%Y}.pdf"])
        self.assertEqual(dati["interventi_senza_data"], 1)
        # Rapporto della verifica creato dal portale: un solo allegato, richiamato in tutte e due le tabelle.
        self.assertEqual(len(dati["allegati"]), 2)
        self.assertEqual(dati["tabelle"][1].righe[0][-1], "n. 1")
        self.assertIn("RAPPORTO DITTA", self._testo(fascicolo_cliente.esporta_pdf(dati)[0])[1])

    def test_macchina_scaduta_si_vede(self):
        self._verifica(data=self.oggi - timedelta(days=500))
        dati = fascicolo_cliente.costruisci([self.proc], titolo="Prova", dal=self.oggi, al=self.oggi)
        self.assertIn("Scaduta", dati["tabelle"][0].righe[0][3])

    def test_permesso(self):
        self.client.force_login(_utente("prove.senza"))
        with patch("anagrafica.views_mpq._check_mpq_permission", return_value=False):
            self.assertEqual(self.client.get(reverse("assets:part_145_fascicolo")).status_code, 403)
