"""Fonti di ricerca/assistente del Sistema di gestione (dati sintetici)."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from gestione_specifiche.models import RegistroOFI

from . import ricerca_fonti as rf
from .models import (
    Audit, AuditEsito, AuditEsterno, Auditor, AzioneCorrettivaAudit, Certificazione, Processo, Riesame,
    RiesameArgomento, RiesameObiettivo,
)

User = get_user_model()


def _fonte(chiave):
    return next(f for f in rf.FONTI if f.chiave == chiave)


def _testo(chiave, pk) -> str:
    brano = next(b for b in _fonte(chiave).brani() if b.chiave == f"{chiave}:{pk}")
    return "\n".join(brano.righe)


class RicercaFontiSistemaGestioneTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="sg-ricerca", password="x", first_name="Ada", last_name="Prova")
        self.request = RequestFactory().get("/api/search/")
        self.request.user = self.user
        self.processo = Processo.objects.create(codice="QA-77", nome="Saldatura sintetica", scopo="Scopo di prova")
        self.auditor = Auditor.objects.create(
            user=self.user, interno=True, req_diploma=True, req_norme=True, req_tecniche_audit=True,
            req_settore=True, req_esperienza_2_anni=True, requisiti_verificati_il=date(2026, 1, 10),
        )
        self.audit = Audit.objects.create(
            numero="RAIS-2099-07", lead_auditor=self.auditor, processi="Saldatura", punti_norma="8.5.1",
            data_inizio=date(2099, 3, 1), giudizio="Sistema efficace con rilievi minori",
        )
        self.audit.processi_catalogo.add(self.processo)
        self.registro = RegistroOFI.objects.create(
            numero=9901, data_apertura=date(2099, 3, 2), tipo="NC", processo="Saldatura",
            opportunita="Registrazione dei parametri mancante",
        )
        AuditEsito.objects.create(
            audit=self.audit, testo_aggiuntivo="I parametri di saldatura sono registrati?", esito="NC",
            gravita="MINORE", clausola="8.5.1", evidenze="Due schede senza parametri", ofi=self.registro,
            responsabile_azione=self.user, scadenza_azione=date(2099, 4, 30),
        )
        self.car = AzioneCorrettivaAudit.objects.create(
            registro=self.registro, data_richiesta=date(2099, 3, 2), responsabile=self.user,
            causa="Modulo non aggiornato", azione="Revisione del modulo parametri",
        )
        self.riesame = Riesame.objects.create(
            anno=2099, data=date(2099, 2, 10), periodo_dal=date(2098, 1, 1), periodo_al=date(2098, 12, 31),
            documenti_esaminati="Cruscotto KPI sintetico",
        )
        RiesameArgomento.objects.create(riesame=self.riesame, codice="U1", gruppo=Riesame.GRUPPO_USCITA,
                                        titolo="Decisioni sul miglioramento", analisi="Investire nella formazione")
        RiesameObiettivo.objects.create(riesame=self.riesame, descrizione="Ridurre gli scarti del 10%",
                                        indicatore="Scarti/ore", scadenza=date(2099, 12, 31))
        self.cert = Certificazione.objects.create(norma="EN9100", ente="Ente Sintetico", numero="CERT-123",
                                                  scade_il=date(2099, 6, 30), campo_applicazione="Lavorazioni")
        self.esterno = AuditEsterno.objects.create(tipo="SORVEGLIANZA", ente="Ente Sintetico", certificazione=self.cert,
                                                   data_inizio=date(2099, 5, 5), en9100=True,
                                                   ambito="Reparto saldatura", sintesi="Nessuna NC maggiore")

    def _con_permessi(self, ammesso=True):
        return patch.multiple(rf, _has_perm=lambda *a, **k: ammesso, _path_ok=lambda *a, **k: ammesso)

    def test_audit_cerca_parole_in_ordine_diverso_e_link(self):
        with self._con_permessi():
            fonte = _fonte("audit")
            self.assertTrue(fonte.puo_vedere(self.request))
            righe = fonte.cerca(self.request, "Saldatura RAIS-2099")
        self.assertEqual(len(righe), 1)
        self.assertEqual(righe[0]["url"], reverse("sistema_gestione:audit_dettaglio", kwargs={"pk": self.audit.pk}))

    def test_gate_negato_nasconde(self):
        with self._con_permessi(False):
            for fonte in rf.FONTI:
                self.assertFalse(fonte.puo_vedere(self.request), fonte.chiave)
                self.assertEqual(fonte.chiavi_consentite(self.request), set())

    def test_brano_audit_completo(self):
        testo = _testo("audit", self.audit.pk)
        for atteso in ("8.5.1", "Due schede senza parametri", "I parametri di saldatura", "NC minore",
                       "30/04/2099", "Sistema efficace", "QA-77"):
            self.assertIn(atteso, testo)

    def test_car_cerca_per_numero_e_brano(self):
        with self._con_permessi():
            righe = _fonte("azionecorrettiva").cerca(self.request, "saldatura 9901")
        self.assertEqual(righe[0]["url"], reverse("sistema_gestione:procedura_car", kwargs={"pk": self.registro.pk}))
        testo = _testo("azionecorrettiva", self.car.pk)
        for atteso in ("Modulo non aggiornato", "Revisione del modulo parametri", "ADA PROVA",
                       "Registrazione dei parametri mancante", "RAIS-2099-07"):
            self.assertIn(atteso, testo)

    def test_riesame_cerca_e_brano(self):
        with self._con_permessi():
            righe = _fonte("riesame").cerca(self.request, "formazione riesame 2099")
        self.assertEqual(righe[0]["url"], reverse("sistema_gestione:riesame_dettaglio", kwargs={"pk": self.riesame.pk}))
        testo = _testo("riesame", self.riesame.pk)
        self.assertIn("Investire nella formazione", testo)
        self.assertIn("Ridurre gli scarti", testo)
        self.assertIn("Decisione/uscita", testo)

    def test_certificazione_e_audit_esterno(self):
        with self._con_permessi():
            cert = _fonte("certificazione").cerca(self.request, "sintetico 9100")
            est = _fonte("auditesterno").cerca(self.request, "saldatura ente")
        self.assertEqual(cert[0]["url"],
                         reverse("sistema_gestione:esterni_certificazione_scheda", kwargs={"pk": self.cert.pk}))
        self.assertEqual(est[0]["url"], reverse("sistema_gestione:esterni_audit", kwargs={"pk": self.esterno.pk}))
        testo = _testo("certificazione", self.cert.pk)
        self.assertIn("CERT-123", testo)
        self.assertIn("30/06/2099", testo)
        self.assertIn("Sorveglianza", testo)

    def test_processo(self):
        with self._con_permessi():
            righe = _fonte("processo_sgi").cerca(self.request, "sintetica QA-77")
        self.assertEqual(righe[0]["url"], reverse("sistema_gestione:processo_dettaglio", kwargs={"pk": self.processo.pk}))
        testo = _testo("processo_sgi", self.processo.pk)
        self.assertIn("Scopo di prova", testo)
