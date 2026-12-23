"""Report dai moduli collegati, stato dell'indice, copertura per norma e verbale di riesame. Dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import copertura, stato
from .acl_bootstrap import PERM_AREA, PERM_VIEW
from .registry import AREA_PARITA, AREA_QUALITA, ISO_9001, ISO_27001, NORME, Kpi, ReportParams, ReportResult, all_reports, get_report
from .reports.integrazioni import _anonimizza, _anonimizza_kpi

HTMX = {"HTTP_HX_REQUEST": "true"}


def _params() -> ReportParams:
    oggi = timezone.localdate()
    return ReportParams(date_from=oggi - timedelta(days=365), date_to=oggi, today=oggi)


def _kpi(slug: str) -> dict:
    return {k.label: k.value for k in get_report(slug).build(_params()).kpis}


class ReportIntegratiTest(TestCase):
    def test_suggerimenti_scaduti_aperti_e_senza_nome(self):
        from suggestion_corner.models import SuggestionCorner, SuggestionCornerStorico

        oggi = timezone.localdate()
        S = SuggestionCorner.Stato
        base = {"opportunity": "Proposta sintetica", "segnalante_nome": "Persona Sintetica"}
        SuggestionCorner.objects.create(stato=S.DO_IN_CORSO, data_limite_esecuzione=oggi - timedelta(days=2), **base)
        SuggestionCorner.objects.create(stato=S.DA_CLASSIFICARE, data_segnalazione=oggi - timedelta(days=800), **base)
        chiusa = SuggestionCorner.objects.create(stato=S.CHIUSA, data_segnalazione=oggi - timedelta(days=10),
                                                 esito_check="POSITIVO", **base)
        SuggestionCornerStorico.objects.create(segnalazione=chiusa, stato_precedente="ACT_INSERITO", stato_nuovo="CHIUSA")
        result = get_report("suggerimenti").build(_params())
        kpi = {k.label: k.value for k in result.kpis}
        self.assertEqual((kpi["Segnalazioni nel periodo"], kpi["Segnalazioni aperte"], kpi["Fasi scadute"]), (2, 2, 1))
        self.assertEqual((kpi["Chiuse nel periodo"], kpi["Giorni medi di chiusura"], kpi["Verifiche con esito positivo"]), (1, 10, "100%"))
        self.assertEqual(len(result.rows), 3)
        self.assertNotIn("Persona Sintetica", str(result.rows))

    def test_sostanze_senza_scheda_e_da_rivedere(self):
        from schede_sicurezza.models import ProdottoChimico, SchedaSicurezza

        ProdottoChimico.objects.create(nome="Solvente A")
        vecchio = ProdottoChimico.objects.create(nome="Solvente B")
        SchedaSicurezza.objects.create(prodotto=vecchio, pdf="x.pdf", is_corrente=True,
                                       data_revisione_fornitore=timezone.localdate() - timedelta(days=1500))
        ProdottoChimico.objects.create(nome="Dismesso", attivo=False)
        result = get_report("sostanze-chimiche").build(_params())
        self.assertEqual({r[0]: r[-1] for r in result.rows},
                         {"Solvente A": "Manca la scheda", "Solvente B": "Da rivedere (oltre 36 mesi)"})
        self.assertEqual(result.row_tones, ["danger", "warn"])

    def test_rifiuti_giacenza_oltre_soglia_e_formulario(self):
        from rentri.models import RegistroRifiuti

        oggi = timezone.localdate()
        RegistroRifiuti.objects.create(tipo="C", data=oggi - timedelta(days=700), codice="150106", quantita=100, unita="kg", salva=True)
        RegistroRifiuti.objects.create(tipo="C", data=oggi, codice="120109*", quantita=5, unita="kg", annullato=True)
        RegistroRifiuti.objects.create(tipo="O", data=oggi, codice="150106", quantita=30, unita="kg")
        result = get_report("rifiuti").build(_params())
        kpi = {k.label: k.value for k in result.kpis}
        self.assertEqual((kpi["Movimenti nel periodo"], kpi["Scarichi"], kpi["Scarichi senza formulario"]), (1, 1, 1))
        self.assertEqual((kpi["Codici oltre la soglia di deposito"], kpi["Da trasmettere al RENTRI"]), (1, 1))
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.row_tones, ["danger"])

    def test_incidenti_notifiche_in_ritardo_senza_titolo(self):
        from security.models import SecurityIncident

        ora = timezone.now()
        SecurityIncident.objects.create(title="Titolo riservato", code="INC-1", is_significant=True, detected_at=ora - timedelta(days=5))
        SecurityIncident.objects.create(title="Altro", code="INC-2", status="closed", root_cause="Causa",
                                        detected_at=ora - timedelta(days=9), resolved_at=ora - timedelta(days=5))
        result = get_report("incidenti-informatici").build(_params())
        kpi = {k.label: k.value for k in result.kpis}
        self.assertEqual((kpi["Incidenti nel periodo"], kpi["Incidenti aperti"]), (2, 1))
        self.assertEqual(kpi["Notifiche di legge in ritardo"], 2)  # pre-notifica 24 h e notifica 72 h
        self.assertEqual((kpi["Risolti con causa individuata"], kpi["Giorni medi di risoluzione"]), ("100%", 4))
        self.assertNotIn("Titolo riservato", str(result.rows))

    def test_registro_accessi_e_database_non_raggiungibile(self):
        from registro_log.models import AmministratoreSistema

        AmministratoreSistema.objects.create(nome="Amministratore Sintetico")
        result = get_report("registro-accessi").build(_params())
        self.assertEqual({k.label: k.value for k in result.kpis}["Amministratori nominati"], 1)
        self.assertEqual(len(result.rows), 8)
        with patch("registro_log.stato.fatti", side_effect=DatabaseError("giù")), self.assertLogs("report_conformita", "ERROR"):
            result = get_report("registro-accessi").build(_params())
        self.assertEqual(result.kpis[0].value, "Non leggibile")
        self.assertEqual(result.rows, [])

    def test_parita_nasconde_i_gruppi_piccoli(self):
        riga = _anonimizza({"donne": "<3", "uomini": 10, "nd": 0, "totale": 12, "pct_donne": "17%"})
        self.assertEqual((riga["totale"], riga["pct_donne"]), ("nascosto", "nascosto"))
        self.assertEqual(_anonimizza_kpi(Kpi("D", "17%", hint="2 su 12")).value, "nascosto")
        self.assertEqual(_anonimizza_kpi(Kpi("D", "92%", hint="11 su 12")).value, "nascosto")
        self.assertEqual(_anonimizza_kpi(Kpi("D", "0%", hint="0 su 12 nel periodo")).value, "0%")
        self.assertEqual(_anonimizza_kpi(Kpi("D", "50%", hint="6 su 12")).value, "50%")


class StatoTest(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_tono_peggiore_e_indicatore_che_lo_determina(self):
        definizione = get_report("rifiuti")
        kpis = [Kpi("Uno", 1), Kpi("Due", 2, "warn"), Kpi("Tre", 3, "danger"), Kpi("Quattro", 4, "danger")]
        with patch("report_conformita.stato.corrected_result", return_value=ReportResult(kpis=kpis)):
            s = stato.calcola(definizione)
        self.assertEqual((s["tono"], s["kpi"], s["valore"], s["altri"]), ("danger", "Tre", "3", 1))

    def test_senza_dati_non_e_a_posto(self):
        for kpis, rows, atteso in (([Kpi("A", 0), Kpi("B", 0, "ok")], [], "senza-dati"), ([Kpi("A", "n/d"), Kpi("B", 0, "ok")], [["x"]], "senza-dati"),
                                   ([Kpi("A", 0), Kpi("B", 0, "ok")], [["x"]], "ok"), ([Kpi("A", 3), Kpi("B", 0, "ok")], [], "ok")):
            with patch("report_conformita.stato.corrected_result", return_value=ReportResult(kpis=kpis, rows=rows)):
                self.assertEqual(stato.calcola(get_report("rifiuti"))["tono"], atteso)

    def test_errore_non_blocca_e_non_si_ripete(self):
        with patch("report_conformita.stato.corrected_result", side_effect=RuntimeError), self.assertLogs("report_conformita", "ERROR"):
            out, mancanti = stato.stati([get_report("rifiuti")], calcolare=True)
        self.assertEqual((out["rifiuti"]["tono"], mancanti), ("errore", 0))

    def test_calcola_a_giri(self):
        tre = all_reports()[:3]
        with patch("report_conformita.stato.BUDGET", -1), patch("report_conformita.stato.corrected_result", return_value=ReportResult()):
            self.assertEqual(stato.stati(tre, calcolare=False)[1], 3)
            self.assertEqual([stato.stati(tre, calcolare=True)[1] for _ in range(3)], [2, 1, 0])


class CoperturaTest(TestCase):
    def test_punti_citati(self):
        codici = {p for p, _t in copertura.punti(ISO_9001)}
        self.assertEqual(copertura.punti_citati("§8.5.1 f)", codici), {"8.5"})
        self.assertEqual(copertura.punti_citati("7.1.5.2 / 10.2", codici), {"7.1.5", "10.2"})
        self.assertEqual(copertura.punti_citati("procedura interna", codici), set())
        codici = {p for p, _t in copertura.punti(ISO_27001)}
        self.assertEqual(copertura.punti_citati("A.5.19–5.22", codici), {"A.5.19", "A.5.20", "A.5.21", "A.5.22"})
        self.assertEqual(copertura.punti_citati("5.15", codici), {"A.5.15"})
        self.assertEqual(copertura.punti_citati("5.2", codici), {"5.2"})
        self.assertEqual(copertura.punti_citati("6.1.3 d)", codici), {"6.1.3"})

    def test_ogni_clausola_dichiarata_ha_una_riga(self):
        for norma in NORME:
            codici = {p for p, _t in copertura.punti(norma)}
            for r in all_reports():
                for clausola in r.clausole:
                    if clausola.norma == norma:
                        self.assertTrue(copertura.punti_citati(clausola.punto, codici), f"{r.slug}: {clausola}")


class PagineTest(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.admin = get_user_model().objects.create_user("rc_int", password="x", is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)

    def test_indice_si_apre_senza_calcolare_e_si_completa(self):
        url = reverse("report_conformita:index")
        with patch("report_conformita.stato.calcola") as calcola:
            prima = self.client.get(url)
        calcola.assert_not_called()
        self.assertContains(prima, "hx-get")
        self.assertContains(prima, "In calcolo…")
        with patch("report_conformita.stato.BUDGET", 600):
            dopo = self.client.get(url, **HTMX)
        self.assertNotContains(dopo, 'hx-trigger="load" hx-select')
        self.assertNotContains(dopo, "Non calcolabile")
        self.assertContains(dopo, "Ricalcola ora")
        self.assertRedirects(self.client.get(url, {"aggiorna": 1}), url)
        self.assertContains(self.client.get(url), "In calcolo…")

    def test_copertura_di_ogni_norma_con_rilievi_e_audit(self):
        from gestione_specifiche.models import RegistroOFI

        RegistroOFI.objects.create(numero=9101, data_apertura=timezone.localdate(), norma_en9100=True, rif_norma="8.7", opportunita="x")
        url = reverse("report_conformita:copertura")
        for norma in NORME:
            with self.subTest(norma=norma):
                self.assertEqual(self.client.get(url, {"norma": norma}).status_code, 200)
        r = self.client.get(url, {"norma": "EN 9100"})
        righe = {x["punto"]: x for _t, righe in r.context["sezioni"] for x in righe}
        self.assertEqual(righe["8.7"]["rilievi"], 1)
        self.assertIn("albo-fornitori", [v["report"].slug for v in righe["8.4"]["reports"]])
        self.assertContains(r, "Certificato valido fino al")
        self.assertNotContains(r, "{#")

    def test_copertura_rispetta_i_permessi(self):
        consentiti = {PERM_VIEW, PERM_AREA[AREA_QUALITA]}
        with patch("report_conformita.views._has_perm", side_effect=lambda req, code: code in consentiti), \
                patch("report_conformita.views.allowed_links", return_value=[]):
            r = self.client.get(reverse("report_conformita:copertura"), {"norma": "EN 9100"})
        self.assertIsNone(r.context["situazione"])
        self.assertNotContains(r, get_report("competenze").title)
        self.assertNotContains(r, reverse("sistema_gestione:audit_index") + '"')

    def test_senza_permessi_si_torna_alla_home(self):
        for nome in ("index", "copertura", "riesame"):
            with self.subTest(pagina=nome), patch("report_conformita.views._has_perm", return_value=False):
                r = self.client.get(reverse(f"report_conformita:{nome}"))
                self.assertRedirects(r, reverse("dashboard_home"), fetch_redirect_response=False)

    def test_parita_solo_con_il_suo_permesso(self):
        url = reverse("report_conformita:report", args=["parita-genere"])
        consentiti = {PERM_VIEW, *PERM_AREA.values()} - {PERM_AREA[AREA_PARITA]}
        with patch("report_conformita.views._has_perm", side_effect=lambda req, code: code in consentiti):
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_filtro_pdr125_nel_registro_nc(self):
        from gestione_specifiche.models import RegistroOFI

        oggi = timezone.localdate()
        RegistroOFI.objects.create(numero=9201, data_apertura=oggi, norma_pdr125=True)
        RegistroOFI.objects.create(numero=9202, data_apertura=oggi)
        r = self.client.get(reverse("report_conformita:report", args=["registro-nc-ofi"]), {"norma": "PdR 125"})
        aperte = next(k for k in r.context["kpis"] if k.label == "Aperte")
        self.assertEqual(aperte.value, 1)
        self.assertEqual(len(self.client.get(aperte.url).context["voci"]), 1)


class VerbaleTest(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user("rc_verb", password="x", is_superuser=True, is_staff=True)
        self.client.force_login(self.admin)

    def test_ogni_report_ha_un_argomento_del_verbale(self):
        from sistema_gestione.services.riesame import argomento_per_report

        argomenti = argomento_per_report()
        # I report con un permesso dedicato (Backup e integrità) restano fuori: il verbale controlla solo l'area.
        self.assertEqual([r.slug for r in all_reports() if not r.permesso and r.slug not in argomenti], [])
        self.assertEqual([s for s in argomenti if get_report(s) is None], [])

    def test_crea_il_verbale_sullo_stesso_periodo_poi_lo_riapre(self):
        from sistema_gestione.models import Riesame

        url = reverse("report_conformita:riesame")
        r = self.client.get(url, {"da": "2026-01-01", "a": "2026-06-30"})
        self.assertContains(r, "Crea il verbale con questo periodo")
        form = self.client.get(r.context["verbale"]["nuovo_url"]).context["form"]
        self.assertEqual((str(form.initial["periodo_dal"]), str(form.initial["periodo_al"])), ("2026-01-01", "2026-06-30"))
        self.assertEqual(self.client.get(reverse("sistema_gestione:riesame_nuovo") + "?periodo_dal=2026-99-99").status_code, 200)
        v = Riesame.objects.create(anno=2026, data="2026-07-01", periodo_dal="2026-01-01", periodo_al="2026-06-30")
        r = self.client.get(url, {"da": "2026-01-01", "a": "2026-06-30"})
        self.assertContains(r, reverse("sistema_gestione:riesame_dettaglio", args=[v.pk]))
        self.assertNotContains(r, "Crea il verbale")
        self.assertNotContains(r, "periodo diverso")

    def test_senza_permesso_sui_verbali_niente_riquadro(self):
        with patch("report_conformita.views.allowed_links", return_value=[]):
            r = self.client.get(reverse("report_conformita:riesame"))
        self.assertIsNone(r.context["verbale"])
        self.assertNotContains(r, "Verbale MOD.062")
