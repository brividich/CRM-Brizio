"""Report del Registro accessi (PROGETTO §5, R15): periodo unico, nove report in PDF ed Excel, sigilli per flusso,
impronta, archivio dei report prodotti con file privato, pacchetto per l'auditor, invio programmato.

Solo dati sintetici: account, host e indirizzi inventati (example.com).
"""
from __future__ import annotations

import hashlib
import io
import shutil
import tempfile
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import report, reportistica
from .models import (
    ConsultazioneDaArchiviare,
    EventoRegistro,
    Impostazioni,
    InvioReport,
    ReportProdotto,
    RiepilogoMese,
    SigilloGiorno,
)

NESSUN_ADS = (set(), set())


def _utente(nome, **kw):
    from core.models import UserOnboarding

    u = get_user_model().objects.create_user(nome, password="pass-di-prova-123", **kw)
    UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
    return u


def _testo_xlsx(dati: bytes) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(dati))
    return "\n".join(str(c.value) for ws in wb.worksheets for riga in ws.iter_rows() for c in riga if c.value is not None)


class _Base(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-report-"))
        self._privati = override_settings(PRIVATE_ATTACHMENTS_ROOT=self.tmp / "privati")
        self._privati.enable()
        imp = Impostazioni.corrente()
        imp.cartella_archivio = str(self.tmp / "archivio")
        imp.attivo = True
        imp.save()
        self.admin = _utente("admin.report", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.oggi = timezone.localdate()
        ora = timezone.now()
        for i in range(3):
            EventoRegistro.objects.create(quando=ora - timedelta(minutes=i), categoria="accesso_fallito", esito="ko",
                                          gravita="warning", account="utente.finto", host="SRV-FINTO",
                                          descrizione="Accesso non riuscito", fonte_nome="SRV-FINTO")
        EventoRegistro.objects.create(quando=ora, categoria="gruppo_privilegiato", gravita="high", account="adm.finto",
                                      privilegiato=True, host="DC-FINTO", descrizione="Aggiunto a un gruppo di amministratori",
                                      account_target="altro.finto", fonte_nome="DC-FINTO")
        EventoRegistro.objects.create(quando=ora, categoria="share_negata", esito="ko", account="utente.finto",
                                      host="FS-FINTO", oggetto="\\\\*\\Finta", descrizione="Accesso negato alla cartella",
                                      fonte_nome="FS-FINTO")
        ieri = self.oggi - timedelta(days=1)
        SigilloGiorno.objects.create(giorno=ieri, flusso="ads", righe=4, hash_precedente="0" * 64, hash_sigillo="a" * 64,
                                     verifica_ok=True)
        SigilloGiorno.objects.create(giorno=ieri, flusso="accessi", righe=9, hash_precedente="0" * 64,
                                     hash_sigillo="b" * 64, verifica_ok=False)

    def tearDown(self):
        self._privati.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)


class PeriodoTests(TestCase):
    OGGI = date(2026, 12, 2)

    def test_mese_trimestre_anno_personalizzato(self):
        s = reportistica.scelta_periodo({"periodo": "mese", "mese": "2026-02"}, self.OGGI)
        self.assertEqual((s["dal"], s["al"], s["etichetta"]), (date(2026, 2, 1), date(2026, 2, 28), "febbraio 2026"))
        s = reportistica.scelta_periodo({"periodo": "trimestre", "trimestre": "2026-3"}, self.OGGI)
        self.assertEqual((s["dal"], s["al"]), (date(2026, 7, 1), date(2026, 9, 30)))
        self.assertEqual(s["qs"], "periodo=trimestre&trimestre=2026-3")
        s = reportistica.scelta_periodo({"periodo": "anno", "anno": "2025"}, self.OGGI)
        self.assertEqual((s["dal"], s["al"]), (date(2025, 1, 1), date(2025, 12, 31)))
        s = reportistica.scelta_periodo({"dal": "2026-11-03", "al": "2026-11-20"}, self.OGGI)
        self.assertEqual((s["tipo"], s["dal"], s["al"]), ("personalizzato", date(2026, 11, 3), date(2026, 11, 20)))

    def test_di_serie_e_mai_oltre_oggi(self):
        s = reportistica.scelta_periodo({}, self.OGGI)
        self.assertEqual((s["tipo"], s["dal"], s["al"]), ("mese", date(2026, 12, 1), self.OGGI))
        s = reportistica.scelta_periodo({"periodo": "anno", "anno": "2026"}, self.OGGI)
        self.assertEqual(s["al"], self.OGGI)
        self.assertIn("fino a oggi", s["etichetta"])
        # periodo nel futuro o non valido: quello in corso
        s = reportistica.scelta_periodo({"periodo": "mese", "mese": "2027-05"}, self.OGGI)
        self.assertEqual(s["dal"], date(2026, 12, 1))
        s = reportistica.scelta_periodo({"periodo": "trimestre", "trimestre": "2026-9"}, self.OGGI)
        self.assertEqual(s["dal"], date(2026, 10, 1))
        self.assertEqual(len(s["scelte_trimestre"]), 8)
        self.assertEqual(s["scelte_trimestre"][4]["valore"], "2025-4")
        self.assertEqual(reportistica.scelta_periodo({}, self.OGGI)["scelte_mese"][12]["valore"], "2025-12")

    def test_periodo_chiuso_per_frequenza(self):
        oggi = date(2026, 12, 2)  # mercoledì
        self.assertEqual(reportistica.periodo_chiuso("settimana", oggi)[:2], (date(2026, 11, 23), date(2026, 11, 29)))
        self.assertEqual(reportistica.periodo_chiuso("mese", oggi)[:2], (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(reportistica.periodo_chiuso("trimestre", oggi)[:2], (date(2026, 7, 1), date(2026, 9, 30)))
        self.assertEqual(reportistica.periodo_chiuso("trimestre", date(2026, 2, 1))[:2], (date(2025, 10, 1), date(2025, 12, 31)))
        self.assertEqual(reportistica.periodo_chiuso("anno", oggi)[:2], (date(2025, 1, 1), date(2025, 12, 31)))


class SigilliPerFlussoTests(_Base):
    def test_esito_per_flusso(self):
        dal = self.oggi - timedelta(days=6)
        SigilloGiorno.objects.create(giorno=dal, flusso="ads", righe=1, hash_precedente="0" * 64, hash_sigillo="c" * 64,
                                     verifica_ok=True, versione="v2")
        per = {x["flusso"]: x for x in reportistica.sigilli_per_flusso(dal, self.oggi)}
        self.assertEqual(per["accessi"]["esito"], "NON integro")
        self.assertEqual(per["ads"]["attesi"], 6)  # dal primo sigillo fino a ieri
        self.assertEqual(per["ads"]["sigilli"], 2)
        self.assertEqual(per["ads"]["esito"], "mancano 4 giorni")
        self.assertEqual(per["ads"]["con_chiave"], 1)
        self.assertNotIn("riservati", per)  # un flusso mai scritto non compare


class GenerazioneTests(_Base):
    def test_ogni_report_in_ogni_formato(self):
        dal = self.oggi - timedelta(days=6)
        for rep in reportistica.REPORT:
            for formato in rep.formati:
                p = reportistica.produci(rep.codice, dal, self.oggi, formato, "admin.report", "settimana di prova")
                self.assertEqual(p["formato"], formato, rep.codice)
                self.assertEqual(len(p["impronta"]), 64, rep.codice)
                if formato == "pdf":
                    self.assertTrue(p["dati"].startswith(b"%PDF"), rep.codice)
                elif formato == "xlsx":
                    testo = _testo_xlsx(p["dati"])
                    self.assertIn("Sigilli del periodo per flusso", testo, rep.codice)
                    self.assertIn("Impronta SHA-256", testo, rep.codice)
                    self.assertIn("NON integro", testo, rep.codice)
                else:
                    self.assertIn("INDICE.txt", zipfile.ZipFile(io.BytesIO(p["dati"])).namelist())

    def test_testa_e_righe_di_un_report(self):
        r = reportistica.calcola("falliti", self.oggi, self.oggi, "oggi")
        self.assertEqual(r["totale"], 3)
        self.assertIn("oggi (dal", r["periodo"])
        testo = _testo_xlsx(reportistica.xlsx(r, "admin.report"))
        self.assertIn("Periodo: oggi", testo)
        self.assertIn("utente.finto", testo)
        self.assertIn(r["impronta"], testo)
        # l'impronta riguarda il contenuto: non cambia rigenerando, cambia con una riga in più
        self.assertEqual(reportistica.calcola("falliti", self.oggi, self.oggi)["impronta"], r["impronta"])
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso_fallito", esito="ko",
                                      account="altro.finto", host="SRV-FINTO", descrizione="Accesso non riuscito")
        self.assertNotEqual(reportistica.calcola("falliti", self.oggi, self.oggi)["impronta"], r["impronta"])

    def test_formato_non_previsto_torna_al_primo(self):
        p = reportistica.produci("pacchetto", self.oggi, self.oggi, "pdf")
        self.assertEqual(p["formato"], "zip")


class VerificaAnnualeTests(_Base):
    def test_numeri_dai_riepiloghi_mensili(self):
        anno = self.oggi.year - 1
        RiepilogoMese.objects.create(anno=anno, mese=3, giorni_letti=31, eventi=7, impronta="d" * 64,
                                     per_account={"adm.finto": {"accessi": 5, "fuori_orario": 1, "falliti": 0,
                                                                "modifiche": 2, "sistemi": {"DC-FINTO": 5}}})
        c, _ = reportistica.calcola_verifica(date(anno, 12, 31))
        mesi = report.mesi_dettaglio(c)
        self.assertEqual(len(mesi), 12)
        marzo = mesi[2]
        self.assertTrue(marzo["da_riepilogo"])
        self.assertEqual(marzo["impronta"], "d" * 64)
        self.assertIn("contato dal catalogo", mesi[0]["fonte"])
        testo = _testo_xlsx(reportistica.verifica_xlsx(c, "admin.report"))
        self.assertIn("riepilogo dell'archivio", testo)
        self.assertIn(c["impronta"], testo)
        self.assertTrue(report.pdf(c).startswith(b"%PDF"))


class PaginaTests(_Base):
    def test_pagina_periodo_e_invii(self):
        r = self.client.get(reverse("security:registro_log_report"), {"periodo": "trimestre"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["p"]["tipo"], "trimestre")
        self.assertContains(r, 'name="trimestre"')
        self.assertContains(r, "periodo=trimestre&amp;trimestre=")
        self.assertContains(r, 'id="invii"')
        ieri = self.oggi - timedelta(days=1)
        r = self.client.get(reverse("security:registro_log_report"), {"periodo": "personalizzato", "dal": ieri.isoformat(),
                                                                       "al": self.oggi.isoformat()})
        self.assertContains(r, "flussi da guardare")  # «accessi» non integro
        self.assertEqual([x["flusso"] for x in r.context["sigilli_problemi"]], ["accessi"])

    def test_chi_non_configura_non_vede_gli_invii(self):
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            r = self.client.get(reverse("security:registro_log_report"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'id="invii"')

    def test_download_conserva_il_file_e_si_riscarica(self):
        url = reverse("security:registro_log_report_scarica", args=["falliti"])
        r = self.client.get(url, {"periodo": "mese", "formato": "xlsx"})
        self.assertEqual(r.status_code, 200)
        rp = ReportProdotto.objects.get(codice="falliti")
        self.assertEqual(rp.formato, "xlsx")
        self.assertEqual(rp.origine, "pagina")
        self.assertEqual(rp.impronta_file, hashlib.sha256(r.content).hexdigest())
        self.assertTrue(rp.file.name.startswith("registro_log/report/"))
        with self.assertRaises(NotImplementedError):
            rp.file.url  # noqa: B018 - niente URL pubblica
        consultazione = ConsultazioneDaArchiviare.objects.get(azione="registro_log_report")
        self.assertEqual(consultazione.dettagli["prodotto"], rp.pk)
        self.assertTrue(consultazione.dettagli["periodo"].startswith(f"{reportistica.MESI[self.oggi.month - 1]} {self.oggi.year}"))

        di_nuovo = self.client.get(reverse("security:registro_log_report_prodotto", args=[rp.pk]))
        self.assertEqual(di_nuovo.status_code, 200)
        self.assertEqual(b"".join(di_nuovo.streaming_content), r.content)
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_report_riscaricato").exists())

    def test_riscaricare_rispetta_i_permessi(self):
        self.client.get(reverse("security:registro_log_report_scarica", args=["consultazioni"]))
        rp = ReportProdotto.objects.get(codice="consultazioni")
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            r = self.client.get(reverse("security:registro_log_report_prodotto", args=[rp.pk]))
            self.assertEqual(r.status_code, 403)
            pagina = self.client.get(reverse("security:registro_log_report"))
            self.assertNotContains(pagina, reverse("security:registro_log_report_prodotto", args=[rp.pk]))

    def test_file_tolto_dopo_la_conservazione(self):
        self.client.get(reverse("security:registro_log_report_scarica", args=["falliti"]))
        rp = ReportProdotto.objects.get(codice="falliti")
        nome = rp.file.name
        ReportProdotto.objects.filter(pk=rp.pk).update(creato_il=timezone.now() - timedelta(days=500))
        self.assertEqual(reportistica.pulisci_file(), 1)
        rp.refresh_from_db()
        self.assertFalse(rp.file)
        self.assertIsNotNone(rp.file_tolto_il)
        self.assertFalse(rp._meta.get_field("file").storage.exists(nome))
        self.assertEqual(len(rp.impronta), 64)  # la riga con le impronte resta
        self.assertEqual(self.client.get(reverse("security:registro_log_report_prodotto", args=[rp.pk])).status_code, 404)

    def test_pacchetto_indice_e_impronte(self):
        r = self.client.get(reverse("security:registro_log_report_scarica", args=["pacchetto"]), {"periodo": "mese"})
        z = zipfile.ZipFile(io.BytesIO(r.content))
        nomi = z.namelist()
        for nome in ("INDICE.txt", "SHA256SUMS.txt", "MANIFEST.json", "sigilli.json", "falliti.pdf", "falliti.xlsx",
                     f"verifica-{self.oggi.year}.pdf", f"verifica-{self.oggi.year}.xlsx"):
            self.assertIn(nome, nomi)
        somme = [riga.split("  ", 1) for riga in z.read("SHA256SUMS.txt").decode().splitlines()]
        self.assertEqual(len(somme), len(nomi) - 3)
        for sha, nome in somme:
            self.assertEqual(hashlib.sha256(z.read(nome)).hexdigest(), sha, nome)
        self.assertIn("Periodo:", z.read("INDICE.txt").decode())


@mock.patch("registro_log.ricevute._ads", return_value=({"adm.finto@example.com"}, {"adm.finto"}))
class InvioProgrammatoTests(_Base):
    def _salva(self, codice, **campi):
        dati = {f"{codice}-{k}": v for k, v in campi.items()}
        return self.client.post(reverse("security:registro_log_report_invio", args=[codice]), dati)

    def test_spento_di_serie(self, _ads):
        self.assertEqual(InvioReport.objects.count(), 0)
        self.assertTrue(all(not i.attivo for i in reportistica.invii()))
        self.assertEqual(len(reportistica.invii()), 9)
        self.assertEqual(reportistica.invia_programmati()["invii"], [])

    def test_salva_e_rifiuta_gli_amministratori(self, _ads):
        r = self._salva("ads", attivo="on", frequenza="mese", formato="pdf", destinatari="adm.finto@example.com")
        self.assertEqual(r.status_code, 302)
        self.assertFalse(InvioReport.objects.filter(codice="ads").exists())
        self._salva("ads", attivo="on", frequenza="mese", formato="pdf", destinatari="dpo.finto@example.com")
        inv = InvioReport.objects.get(codice="ads")
        self.assertTrue(inv.attivo)
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_report_invio").exists())
        # i report che non controllano gli amministratori accettano anche loro
        self._salva("falliti", attivo="on", frequenza="settimana", formato="xlsx", destinatari="adm.finto@example.com")
        self.assertEqual(InvioReport.objects.get(codice="falliti").formato, "xlsx")
        # acceso senza destinatari: rifiutato
        self._salva("share", attivo="on", frequenza="mese", formato="pdf", destinatari="")
        self.assertFalse(InvioReport.objects.filter(codice="share").exists())

    def test_solo_chi_configura(self, _ads):
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            r = self._salva("falliti", attivo="on", frequenza="mese", formato="pdf", destinatari="dpo.finto@example.com")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(InvioReport.objects.exists())

    def test_invio_del_periodo_chiuso_una_volta(self, _ads):
        InvioReport.objects.create(codice="falliti", attivo=True, frequenza="mese", formato="pdf",
                                   destinatari="dpo.finto@example.com, adm.finto@example.com")
        InvioReport.objects.create(codice="ads", attivo=True, frequenza="mese", formato="pdf",
                                   destinatari="adm.finto@example.com")
        InvioReport.objects.create(codice="share", attivo=False, frequenza="mese", destinatari="dpo.finto@example.com")
        oggi = date(2026, 12, 2)
        esito = reportistica.invia_programmati(oggi)
        per = {e["codice"]: e for e in esito["invii"]}
        self.assertTrue(per["falliti"]["inviato"])
        self.assertFalse(per["ads"]["inviato"])  # solo un amministratore: nessun destinatario valido
        self.assertNotIn("share", per)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(sorted(msg.to), ["adm.finto@example.com", "dpo.finto@example.com"])
        self.assertIn("novembre 2026", msg.subject)
        nome, dati, tipo = msg.attachments[0]
        self.assertEqual((nome, tipo), ("registro-falliti-20261101-20261130.pdf", "application/pdf"))
        rp = ReportProdotto.objects.get(codice="falliti")
        self.assertEqual((rp.origine, rp.dal, rp.al), ("invio", date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(rp.impronta_file, hashlib.sha256(dati).hexdigest())
        inv = InvioReport.objects.get(codice="falliti")
        self.assertEqual(inv.ultimo_al, date(2026, 11, 30))
        self.assertIn("Non inviato", InvioReport.objects.get(codice="ads").ultimo_esito)
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_report_inviato").exists())
        # il giorno dopo lo stesso mese non riparte
        reportistica.invia_programmati(oggi + timedelta(days=1))
        self.assertEqual(len(mail.outbox), 1)

    def test_task_spento_con_raccolta_spenta(self, _ads):
        from automazioni.schedules import SCHEDULES

        from . import tasks

        nomi = {s["name"]: s["func"] for s in SCHEDULES}
        self.assertEqual(nomi["registro_log_report"], "registro_log.tasks.run_report_programmati")
        Impostazioni.objects.update(attivo=False)
        self.assertEqual(tasks.run_report_programmati(), {"attivo": False})
