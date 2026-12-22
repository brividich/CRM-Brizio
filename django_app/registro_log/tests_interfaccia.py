"""Interfaccia del Registro accessi (PROGETTO §5, R16, R17): menu, Panoramica, Consulta, Report, Conformità.

Solo dati sintetici: account, host e indirizzi inventati. Le pagine si rendono con il client di test.
"""
from __future__ import annotations

import csv
import io
import shutil
import tempfile
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import stato
from .models import (
    AmministratoreSistema,
    ConsultazioneDaArchiviare,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    ProvaRipristino,
    ReportProdotto,
    SigilloGiorno,
)


def _utente(nome, **kw):
    from core.models import UserOnboarding

    u = get_user_model().objects.create_user(nome, password="pass-di-prova-123", **kw)
    UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
    return u


class _Base(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-ui-"))
        self._privati = override_settings(PRIVATE_ATTACHMENTS_ROOT=self.tmp / "privati")
        self._privati.enable()
        imp = Impostazioni.corrente()
        imp.cartella_archivio = str(self.tmp)
        imp.save()
        self.admin = _utente("admin.ui", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.fonte = FonteLog.objects.create(nome="DC-PROVA", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC-PROVA")
        ora = timezone.now()
        for i in range(5):
            EventoRegistro.objects.create(quando=ora - timedelta(minutes=i), categoria="accesso_fallito", esito="ko",
                                          gravita="warning", account="utente.prova", host="DC-PROVA",
                                          descrizione="Accesso non riuscito", fonte_id=self.fonte.pk, fonte_nome="DC-PROVA")
        EventoRegistro.objects.create(quando=ora, categoria="gruppo_privilegiato", gravita="high", account="adm.prova",
                                      privilegiato=True, host="DC-PROVA", descrizione="Aggiunto a Domain Admins",
                                      fonte_id=self.fonte.pk, fonte_nome="DC-PROVA")
        EventoRegistro.objects.create(quando=ora, categoria="share_negata", esito="ko", account="utente.prova",
                                      host="FS-PROVA", oggetto="\\\\*\\Dati", descrizione="Accesso negato alla cartella",
                                      fonte_id=self.fonte.pk, fonte_nome="FS-PROVA")
        EventoRegistro.objects.create(quando=ora, categoria="accesso", esito="ok", account="utente.prova", host="PC-PROVA",
                                      ip_origine="10.9.9.9", descrizione="Accesso al dominio", fonte_id=self.fonte.pk)

    def tearDown(self):
        self._privati.disable()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pulita(self, r, nome=""):
        self.assertEqual(r.status_code, 200, nome)
        testo = r.content.decode()
        self.assertNotIn("{#", testo, nome)
        self.assertNotIn("{%", testo, nome)
        self.assertNotIn("{{", testo, nome)
        return testo


class MenuTests(_Base):
    def _nav(self, html, classe):
        return html.split(f'<nav class="{classe}"', 1)[1].split("</nav>", 1)[0] if f'class="{classe}"' in html else ""

    def test_cinque_schede_e_terza_riga_conformita(self):
        html = self.pulita(self.client.get(reverse("security:registro_log_ads")))
        sub = self._nav(html, "soc-subnav")
        self.assertEqual([x.split(">")[-1] for x in sub.split("</a>")[:-1]], ["Panoramica", "Archivi", "Indagini",
                                                                               "File degli amministratori", "Report", "Conformità"])
        self.assertIn('aria-current="page">Conformità', sub)
        terza = self._nav(html, "soc-subsub")
        for etichetta in ("Requisiti", "Amministratori di sistema", "Archivio e sigilli", "Verifica annuale",
                          "Conservazione e trattamento"):
            self.assertIn(etichetta, terza)

    def test_strumenti_tecnici_sotto_impostazioni_e_account_sotto_persone(self):
        html = self.pulita(self.client.get(reverse("security:registro_log_infra")))
        self.assertIn('aria-current="page">Raccolta del registro', self._nav(html, "soc-subnav"))
        terza = self._nav(html, "soc-subsub")
        for etichetta in ("Fonti", "Server e virtualizzazione", "Attività della raccolta", "Spazio e manutenzione"):
            self.assertIn(etichetta, terza)
        html = self.pulita(self.client.get(reverse("security:registro_log_account")))
        self.assertIn('aria-current="page">Account AD', self._nav(html, "soc-subnav"))
        html = self.pulita(self.client.get(reverse("security:registro_log_indagini")))
        self.assertIn('aria-current="page">Indagini', self._nav(html, "soc-subnav"))

    def test_senza_permesso_di_consultazione_niente_voci_del_registro(self):
        from django.test import RequestFactory

        from security.templatetags import security_config_nav as nav

        request = RequestFactory().get("/")
        request.user = self.admin
        with mock.patch("registro_log.permessi.puo_consultare", return_value=False):
            menu = nav.soc_menu({"request": request}, "dashboard")
        self.assertNotIn("Registro accessi", [v["label"] for v in menu["voci"]])
        persone = next(v for v in menu["voci"] if v["label"] == "Persone e accessi")
        self.assertNotIn("Account AD", [t["label"] for t in persone["tabs"]])


class PanoramicaTests(_Base):
    def test_semaforo_riquadri_e_da_guardare(self):
        r = self.client.get(reverse("security:registro_log"))
        self.pulita(r)
        controlli = r.context["semaforo"]["controlli"]
        self.assertEqual(len(controlli), 8)
        for c in controlli:  # ogni controllo porta a una pagina che si apre
            self.assertEqual(self.client.get(c["prova"].split("#")[0]).status_code, 200, c["codice"])
        # ogni riquadro conta le righe della pagina Archivi che apre
        riquadri = r.context["riquadri"]
        self.assertEqual(len(riquadri), 6)
        for q in riquadri:
            parti = urlsplit(q["url"])
            dest = self.client.get(parti.path + "?" + parti.query)
            self.assertEqual(dest.context["totale"], q["n"], q["codice"])
        conti = {q["codice"]: q["n"] for q in riquadri}
        self.assertEqual((conti["falliti"], conti["share"], conti["gruppi"], conti["critici"]), (5, 1, 1, 1))
        # «Da guardare»: i cinque falliti uguali sono un fatto solo
        righe = r.context["da_guardare"]["righe"]
        falliti = [g for g in righe if g["categoria"] == "accesso_fallito"]
        self.assertEqual([g["n"] for g in falliti], [5])
        self.assertEqual(righe[0]["categoria"], "gruppo_privilegiato")  # i critici prima
        dest = self.client.get(falliti[0]["url"])
        self.assertEqual(dest.context["totale"], 5)

    def test_controlli_calcolati(self):
        f = stato.fatti()
        sem = {c["codice"]: c for c in stato.semaforo(f)["controlli"]}
        self.assertFalse(sem["chiave"]["ok"])  # nei test non c'è REGISTRO_LOG_CHIAVE_SIGILLO
        self.assertFalse(sem["ads"]["ok"])  # nessun amministratore nominato
        self.assertFalse(sem["copia"]["ok"])
        AmministratoreSistema.objects.create(nome="Admin Prova", account="adm.prova", nominato_il=date(2026, 1, 1),
                                             documento_nomina="registro_log/nomine/prova.pdf",
                                             prossima_revisione=timezone.localdate() + timedelta(days=30))
        sem = {c["codice"]: c for c in stato.semaforo()["controlli"]}
        self.assertTrue(sem["ads"]["ok"], sem["ads"]["nota"])


class ConsultaTests(_Base):
    def test_export_con_filtri_in_testa(self):
        url = reverse("security:registro_log_eventi")
        r = self.client.get(url, {"giorni": "7", "sezione": "falliti", "esito": "ko", "export": "csv"})
        righe = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
        self.assertTrue(righe[1][0].startswith("Filtri: Periodo: 7 giorni · Archivio: Accessi falliti"))
        self.assertIn("Esito: non riusciti", righe[1][0])
        self.assertEqual(righe[3][0], "quando")
        self.assertEqual(len(righe) - 4, 5)
        x = self.client.get(url, {"giorni": "7", "sezione": "falliti", "export": "xlsx"})
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(x.content)).active
        celle = [c for riga in ws.iter_rows(values_only=True) for c in riga if c]
        self.assertTrue(any(str(c).startswith("Filtri: Periodo: 7 giorni") for c in celle))
        p = self.client.get(url, {"giorni": "7", "export": "pdf"})
        self.assertEqual(p["Content-Type"], "application/pdf")
        formati = {c.dettagli.get("formato") for c in ConsultazioneDaArchiviare.objects.filter(azione="registro_log_eventi_export")}
        self.assertEqual(formati, {"csv", "xlsx", "pdf"})

    def test_esito_e_indagini_solo_per_chi_configura(self):
        url = reverse("security:registro_log_eventi")
        r = self.client.get(url, {"giorni": "1", "esito": "ok"})
        self.assertEqual(r.context["totale"], 1)
        self.assertContains(r, reverse("security:registro_log_indagini"))
        # chi consulta ma non configura il SOC
        with mock.patch("registro_log.views.puo_configurare", return_value=False), \
                mock.patch("security.services.configuration.can_manage_security_config", return_value=False), \
                mock.patch("security.templatetags.security_config_nav.can_manage_security_config", return_value=False, create=True):
            r = self.client.get(url, {"giorni": "1"})
            self.pulita(r)
            self.assertNotContains(r, reverse("security:registro_log_indagini"))

    def test_account_ripetuto_e_nome_completo_come_le_schede(self):
        """?account= ripetibile (anche DOMINIO\\nome) e ?host= col nome completo: stesse righe dei riquadri delle schede."""
        from . import consulta, schede

        ora = timezone.now()
        EventoRegistro.objects.create(quando=ora, categoria="accesso", esito="ok", account="SINT\\altro.prova",
                                      host="PC-PROVA.sint.local", descrizione="Accesso al dominio", fonte_id=self.fonte.pk)
        url = reverse("security:registro_log_eventi")
        r = self.client.get(url + "?giorni=7&account=utente.prova&account=altro.prova")
        self.assertEqual(r.context["totale"], 8)
        self.assertEqual(consulta.conta({"giorni": "7", "account": ["utente.prova", "altro.prova"]}), 8)
        self.assertContains(r, 'name="account" value="altro.prova"')
        r = self.client.get(url, {"giorni": "7", "host": "PC-PROVA"})
        self.assertEqual(r.context["totale"], 2)
        self.assertEqual(schede.per_host("PC-PROVA")["conti"]["accessi"], 2)


class ReportTests(_Base):
    def test_pagina_e_download_con_impronta(self):
        url = reverse("security:registro_log_report")
        r = self.client.get(url)
        self.pulita(r)
        self.assertEqual(len(r.context["elenco"]), 9)
        dal, al = (timezone.localdate() - timedelta(days=6)).isoformat(), timezone.localdate().isoformat()
        for codice in ("falliti", "ads", "privilegi", "share", "integrita", "consultazioni", "conservazione"):
            pdf = self.client.get(reverse("security:registro_log_report_scarica", args=[codice]), {"dal": dal, "al": al})
            self.assertEqual(pdf["Content-Type"], "application/pdf", codice)
            xl = self.client.get(reverse("security:registro_log_report_scarica", args=[codice]),
                                 {"dal": dal, "al": al, "formato": "xlsx"})
            self.assertEqual(xl.status_code, 200, codice)
        falliti = ReportProdotto.objects.filter(codice="falliti")
        self.assertEqual(falliti.count(), 2)
        self.assertEqual(falliti.first().righe, 5)
        self.assertEqual(len({p.impronta for p in falliti}), 1)  # stesso periodo, stesso contenuto, stessa impronta
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_report").exists())
        v = self.client.get(reverse("security:registro_log_report_scarica", args=["verifica"]), {"al": al})
        self.assertEqual(v["Content-Type"], "application/pdf")
        self.assertEqual(self.client.get(reverse("security:registro_log_report_scarica", args=["nessuno"])).status_code, 404)

    def test_pacchetto_per_l_auditor(self):
        SigilloGiorno.objects.create(giorno=timezone.localdate() - timedelta(days=1), flusso="ads",
                                     hash_precedente="0" * 64, hash_sigillo="1" * 64)
        r = self.client.get(reverse("security:registro_log_report_scarica", args=["pacchetto"]))
        self.assertEqual(r["Content-Type"], "application/zip")
        nomi = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        for nome in ("MANIFEST.json", "sigilli.json", "falliti.pdf", "falliti.xlsx", f"verifica-{timezone.localdate().year}.pdf"):
            self.assertIn(nome, nomi)
        self.assertEqual(ReportProdotto.objects.get(codice="pacchetto").formato, "zip")

    def test_consultazioni_e_pacchetto_solo_a_chi_configura(self):
        # chi consulta ma non configura il SOC
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            self.pulita(self.client.get(reverse("security:registro_log_report")))
            for codice in ("consultazioni", "pacchetto"):
                r = self.client.get(reverse("security:registro_log_report_scarica", args=[codice]))
                self.assertEqual(r.status_code, 403, codice)
            r = self.client.get(reverse("security:registro_log_report_scarica", args=["falliti"]))
            self.assertEqual(r.status_code, 200)


class ConformitaTests(_Base):
    def test_requisiti_con_stato_e_prova(self):
        r = self.client.get(reverse("security:registro_log_conformita"))
        self.pulita(r)
        req = {x["codice"]: x for x in r.context["requisiti"]}
        self.assertEqual(list(req), [f"R{i}" for i in range(1, 18)])
        self.assertEqual(req["R5"]["stato"], stato.OK)
        self.assertEqual(req["R4"]["stato"], stato.ATTENZIONE)  # senza chiave
        self.assertEqual({x["tipo"] for x in req.values()}, {"O", "BP"})
        for x in req.values():
            if x["prova"]:
                self.assertEqual(self.client.get(x["prova"].split("#")[0]).status_code, 200, x["codice"])

    def test_conservazione_scheda_e_prova_di_ripristino(self):
        url = reverse("security:registro_log_conservazione")
        r = self.client.get(url)
        testo = self.pulita(r)
        self.assertIn("Obbligo legale", testo)  # base giuridica del flusso amministratori
        self.assertIn("Scheda per il registro dei trattamenti", testo)
        self.assertEqual(self.client.get(url, {"export": "pdf"})["Content-Type"], "application/pdf")
        self.assertEqual(self.client.get(url, {"export": "xlsx"}).status_code, 200)
        domani = (timezone.localdate() + timedelta(days=1)).isoformat()
        r = self.client.post(url, {"eseguita_il": domani, "cosa": "archivio", "esito": "ok"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(ProvaRipristino.objects.exists())
        r = self.client.post(url, {"eseguita_il": timezone.localdate().isoformat(), "cosa": "archivio", "esito": "ok",
                                   "nota": "giorno di prova ripristinato in una cartella di test"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ProvaRipristino.objects.get().registrata_da, "admin.ui")
        self.assertIsNotNone(stato.backup()["prova"])
        # chi consulta ma non configura il SOC
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            self.pulita(self.client.get(url))
            r = self.client.post(url, {"eseguita_il": timezone.localdate().isoformat(), "cosa": "archivio", "esito": "ok"})
            self.assertEqual(r.status_code, 403)
        self.assertEqual(ProvaRipristino.objects.count(), 1)
