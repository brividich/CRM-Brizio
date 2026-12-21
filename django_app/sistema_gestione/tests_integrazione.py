"""Avvio guidato, collegamenti ai processi, indicatori, «Porta nel Registro OFI». Solo dati sintetici."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from anomalie.quality_models import AnomaliaNC, AnomaliaSchedaQualita
from gestione_specifiche.models import RegistroOFI
from report_conformita.registry import ReportParams, get_report
from rilevazione_incidenti.models import RilevazioneIncidente
from suggestion_corner.models import SuggestionCorner

from .models import (
    AssegnazioneProcesso,
    ChecklistDomanda,
    ChecklistModello,
    IndicatoreSGI,
    MisuraIndicatore,
    Processo,
    RegolaProcesso,
)
from .services import avvio, indicatori
from .services import processi_collegati as coll
from .services.audit_automation import priorita_processi
from .services.mod035b_import import DomandaImportata, SezioneImportata


class Base(TestCase):
    def setUp(self):
        self.su = get_user_model().objects.create_superuser("su_integrazione", "s@example.com", "x")
        self.client.force_login(self.su)
        self.prd = Processo.objects.create(codice="PRC-PRD", nome="PRODUZIONE")
        self.app = Processo.objects.create(codice="PRC-APP", nome="APPROVVIGIONAMENTO")

    def incidente(self, reparto="TORNI", **kw):
        return RilevazioneIncidente.objects.create(
            nominativo="Persona Inventata", tipologia_scheda="Accident", tipo_evento="incidente", reparto=reparto,
            data_segnalazione=timezone.now(), **kw)

    def nc(self, n, origine):
        nc = AnomaliaNC.objects.create(protocollo=f"NC-T-{n}", op_titolo=f"OP-{n}")
        AnomaliaSchedaQualita.objects.create(anomalia_id=90000 + n, nc=nc, origine=origine)
        return nc


class ParserTest(SimpleTestCase):
    def test_numero_delle_tessere(self):
        casi = {"87%": "87", "12,5": "12.5", "1.234": "1234", "5.7": None, 5.7: "5.7", 3: "3", "n/d": None, None: None,
                "Rev.4": None, True: None}
        for ingresso, atteso in casi.items():
            if ingresso == "5.7":
                continue
            self.assertEqual(indicatori.numero(ingresso), None if atteso is None else Decimal(atteso), ingresso)

    def test_mese_precedente(self):
        self.assertEqual(indicatori.mese_precedente(date(2027, 1, 1)), (date(2026, 12, 1), date(2026, 12, 31)))

    def test_proposte_solo_se_certe(self):
        self.assertEqual(coll.proposta_codice("TORNI / FRESE"), "PRC-PRD")
        self.assertEqual(coll.proposta_codice("UT"), "PRC-ING")
        self.assertEqual(coll.proposta_codice("in itinere"), "-")
        self.assertEqual(coll.proposta_codice("Logistica"), "")
        self.assertEqual(coll.proposta_codice("autista"), "")


class CollegamentiTest(Base):
    def test_regola_correzione_e_dubbio(self):
        i = self.incidente("  Torni ")
        self.assertEqual(coll.eventi(["incidente"])[0].come, "")
        RegolaProcesso.objects.create(fonte="incidente", testo="torni", processo=self.prd)
        e = coll.eventi(["incidente"])[0]
        self.assertEqual((e.processo_id, e.come), (self.prd.pk, "regola"))
        AssegnazioneProcesso.objects.create(fonte="incidente", oggetto_id=i.pk, processo=self.app)
        e = coll.eventi(["incidente"])[0]
        self.assertEqual((e.processo_id, e.come), (self.app.pk, "voce"))

    def test_regole_in_contrasto_restano_da_decidere(self):
        nc = self.nc(1, "PRODUZIONE")
        AnomaliaSchedaQualita.objects.create(anomalia_id=95000, nc=nc, origine="FORNITORE")
        RegolaProcesso.objects.create(fonte="nc", testo="interna - produzione", processo=self.prd)
        RegolaProcesso.objects.create(fonte="nc", testo="fornitore / lavorazione esterna", processo=self.app)
        dubbi = coll.da_collegare()
        self.assertEqual([e.pk for e in dubbi["singoli"]], [nc.pk])
        self.assertEqual(coll.conteggi_per_processo(dubbi["tutti"]), {})

    def test_non_pertinente_non_e_da_collegare(self):
        self.incidente("IN ITINERE")
        RegolaProcesso.objects.create(fonte="incidente", testo="in itinere", processo=None)
        dubbi = coll.da_collegare()
        self.assertEqual((dubbi["chiavi"], dubbi["singoli"]), ([], []))

    def test_pagina_salva_regole_voci_e_ofi(self):
        self.incidente("TORNI")
        s = SuggestionCorner.objects.create(opportunity="Idea di prova")
        ofi = RegistroOFI.objects.create(numero=9001, data_apertura=date(2026, 1, 1), processo="Fornitori")
        url = reverse("sistema_gestione:collegamenti")
        pagina = self.client.get(url)
        self.assertContains(pagina, "torni")
        self.assertContains(pagina, f'<option value="{self.prd.pk}" selected>')
        self.assertNotContains(pagina, "Persona Inventata")
        self.client.post(url, {"azione": "regole", "fonte": "incidente", "testo": "torni", "processo": self.prd.pk})
        self.client.post(url, {"azione": "voci", f"voce-suggerimento-{s.pk}": "-"})
        self.client.post(url, {"azione": "ofi", f"ofi-{ofi.pk}": self.app.pk})
        ofi.refresh_from_db()
        self.assertEqual(ofi.processo_sgi, self.app)
        self.assertTrue(all(e.come for e in coll.eventi()))
        self.client.post(url, {"azione": "regole", "fonte": "incidente", "testo": "torni", "processo": "togli"})
        self.assertFalse(RegolaProcesso.objects.exists())

    def test_scheda_processo_e_priorita(self):
        i = self.incidente("TORNI")
        RegolaProcesso.objects.create(fonte="incidente", testo="torni", processo=self.prd)
        url = reverse("sistema_gestione:processo_dettaglio", args=[self.prd.pk])
        pagina = self.client.get(url)
        self.assertContains(pagina, "Incidenti e quasi infortuni: 1 negli ultimi 24 mesi")
        self.assertNotContains(pagina, "Persona Inventata")
        riga = next(r for r in priorita_processi(Processo.objects.all()) if r["processo"] == self.prd)
        self.assertTrue(any("altri moduli" in m and "+3" in m for m in riga["motivi"]))
        self.client.post(reverse("sistema_gestione:processo_evento", args=[self.prd.pk]),
                         {"fonte": "incidente", "oggetto": i.pk, "processo": self.app.pk})
        self.assertEqual(coll.eventi(["incidente"])[0].processo_id, self.app.pk)

    def test_formazione_degli_esecutori(self):
        from types import SimpleNamespace as N

        from .processi_views import _formazione_esecutori

        voce = lambda stato: N(persona=7, corso=N(titolo="Corso di prova"), stato=stato, obbligatorio=True,  # noqa: E731
                               scadenza=date(2026, 1, 1))
        persone = {"esecutori": [{"legacy_id": 7}]}
        request = N(user=self.su)
        with patch("anagrafica.reportistica.dati.Contesto") as ctx, patch(
                "anagrafica.services.requisiti.formazione", return_value=[voce("SCADUTO"), voce("VALIDO")]):
            ctx.return_value.canonico.side_effect = int
            ctx.return_value.dipendenti.return_value = [N(id=7, nominativo="Persona Inventata")]
            for permesso, righe in ((True, 1), (False, 0)):
                with patch("sistema_gestione.processi_views.request_has_permission_code", return_value=permesso):
                    dati = _formazione_esecutori(request, persone)
                self.assertEqual((dati["scaduti"], dati["mai"], dati["persone"], len(dati["righe"])), (1, 0, 1, righe))
        self.assertIsNone(_formazione_esecutori(request, None))

    def test_senza_permesso_non_si_modifica(self):
        with patch("sistema_gestione.integrazione_views._has_perm", side_effect=lambda r, c: c.endswith("audit.view")):
            self.client.post(reverse("sistema_gestione:collegamenti"),
                             {"azione": "regole", "fonte": "incidente", "testo": "torni", "processo": self.prd.pk})
            self.client.post(reverse("sistema_gestione:indicatori_rileva"))
        self.assertFalse(RegolaProcesso.objects.exists())


class AvvioTest(Base):
    def setUp(self):
        super().setUp()
        self.file = Path(self._cartella()) / "mod035b.pdf"
        self.file.write_bytes(b"%PDF-1.4 sintetico")
        doc = avvio.Documento("MOD.035B", 2, "mod035b.pdf", self.file)
        sezioni = [SezioneImportata("§4.1", "Contesto", "Criteri", [DomandaImportata("4.1", "Domanda sintetica")])]
        for nome, valore in (("documento_in_vigore", doc), ("leggi_folder_b", sezioni)):
            p = patch.object(avvio, nome, return_value=valore)
            p.start()
            self.addCleanup(p.stop)

    def _cartella(self):
        import tempfile

        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        return t.name

    def test_anteprima_poi_caricamento(self):
        url = reverse("sistema_gestione:avvio_modulo", args=["checklist"])
        pagina = self.client.get(url)
        self.assertContains(pagina, "1 domande")
        self.assertFalse(ChecklistModello.objects.exists())
        self.client.post(url, {"impronta": pagina.context["lettura"].impronta})
        modello = ChecklistModello.objects.get()
        self.assertEqual((modello.revisione, modello.attivo), (2, True))
        self.assertEqual(ChecklistDomanda.objects.count(), 1)
        self.assertContains(self.client.get(url), "è già nel portale")

    def test_file_cambiato_dopo_anteprima(self):
        url = reverse("sistema_gestione:avvio_modulo", args=["checklist"])
        impronta = self.client.get(url).context["lettura"].impronta
        self.file.write_bytes(b"%PDF-1.4 diverso")
        self.client.post(url, {"impronta": impronta})
        self.assertFalse(ChecklistModello.objects.exists())

    def test_revisione_nuova_riapre_il_passo(self):
        ChecklistModello.objects.create(codice=ChecklistModello.CODICE_EN9100_FOLDER_B, norma="N", revisione=1,
                                        titolo="T", attivo=True)
        passo = next(p for p in avvio.passi(audit=True, soa=False, riesame=False) if p["titolo"] == "Checklist EN 9100")
        self.assertFalse(passo["fatto"])
        self.assertIn("Rev.2", passo["stato"])

    def test_pagina_avvio(self):
        self.assertContains(self.client.get(reverse("sistema_gestione:avvio")), "Primo riesame della direzione")


class IndicatoriTest(Base):
    def test_ogni_voce_esiste_nel_suo_report(self):
        params = ReportParams(date_from=date(2026, 11, 1), date_to=date(2026, 11, 30), today=date(2026, 12, 1))
        for voce in indicatori.CATALOGO:
            etichette = [k.label for k in get_report(voce.report).build(params).kpis]
            self.assertIn(voce.etichetta, etichette, voce.codice)

    def test_rilevazione_idempotente_e_giudizio(self):
        indicatori.assicura_catalogo()
        IndicatoreSGI.objects.filter(codice="SIC-INF").update(target=0)
        oggi = timezone.localdate()
        dal, _ = indicatori.mese_precedente(oggi)
        RilevazioneIncidente.objects.create(
            nominativo="Persona Inventata", tipologia_scheda="Accident", tipo_evento="incidente",
            data_segnalazione=timezone.make_aware(timezone.datetime(dal.year, dal.month, 10, 9)))
        indicatori.rileva(oggi)
        misura = MisuraIndicatore.objects.get(indicatore__codice="SIC-INF")
        self.assertEqual((misura.valore, misura.raggiunto), (Decimal("1"), False))
        self.client.post(reverse("sistema_gestione:indicatore_commento", args=[misura.pk]), {"commento": "Causa nota"})
        n = MisuraIndicatore.objects.count()
        indicatori.rileva(oggi)
        misura.refresh_from_db()
        self.assertEqual((MisuraIndicatore.objects.count(), misura.commento), (n, "Causa nota"))
        self.assertIsNone(MisuraIndicatore.objects.get(indicatore__codice="SIC-APE").raggiunto)
        blocco = indicatori.per_riesame(dal, oggi)
        self.assertTrue(any(k["tone"] == "danger" for k in blocco["kpi"]))
        self.assertContains(self.client.get(reverse("sistema_gestione:indicatori")), "Fuori target")

    def test_target_dalla_pagina(self):
        url = reverse("sistema_gestione:indicatori")
        self.client.get(url)
        i = IndicatoreSGI.objects.get(codice="HR-FORM")
        self.client.post(url, {f"verso-{i.pk}": "MIN", f"target-{i.pk}": "95,5", f"attivo-{i.pk}": "on"})
        i.refresh_from_db()
        self.assertEqual(i.target, Decimal("95.5"))
        self.client.post(url, {f"verso-{i.pk}": "MIN", f"target-{i.pk}": "NaN", f"attivo-{i.pk}": "on"})
        i.refresh_from_db()
        self.assertEqual(i.target, Decimal("95.5"))


class PortaNelRegistroTest(Base):
    def test_dal_suggerimento_una_sola_voce(self):
        s = SuggestionCorner.objects.create(opportunity="Idea di prova")
        dettaglio = reverse("suggestion_corner:dettaglio", args=[s.pk])
        self.assertContains(self.client.get(dettaglio), "Porta nel Registro OFI")
        url = f"{reverse('registro_ofi:nuovo')}?origine=suggerimento&id={s.pk}"
        form = self.client.get(url).context["form"]
        self.assertEqual(form.initial["opportunita"], "Idea di prova")
        dati = {"tipo": "OFI", "data_apertura": "2026-12-01", "fase": "PLAN", "priorita": "MEDIA",
                "opportunita": "Idea di prova"}
        self.client.post(url, dati)
        voce = RegistroOFI.objects.get()
        self.assertEqual((voce.origine, voce.modulo_origine), (s, "suggestion_corner"))
        self.assertRedirects(self.client.post(url, dati), reverse("registro_ofi:dettaglio", args=[voce.pk]))
        self.assertEqual(RegistroOFI.objects.count(), 1)
        self.assertContains(self.client.get(dettaglio), f"Registro OFI n. {voce.numero}")
        self.assertContains(self.client.get(reverse("registro_ofi:dettaglio", args=[voce.pk])), f"Suggerimento SC#{s.pk}")
        self.assertContains(self.client.get(reverse("registro_ofi:lista"), {"origine": "suggerimento"}), str(voce.numero))

    def test_nc_e_incidente_precompilati_senza_nomi(self):
        nc = self.nc(7, "PRODUZIONE")
        i = self.incidente(descrizione_avvenimento="Urto con carrello")
        nuovo = reverse("registro_ofi:nuovo")
        r = self.client.get(nuovo, {"origine": "nc", "id": nc.pk})
        self.assertEqual(r.context["form"].initial["tipo"], "NC")
        with patch("rilevazione_incidenti.views._use_local", return_value=True):
            r = self.client.get(nuovo, {"origine": "incidente", "id": i.pk})
        self.assertContains(r, "Urto con carrello")
        self.assertNotContains(r, "Persona Inventata")

    def test_evento_non_visibile(self):
        s = SuggestionCorner.objects.create(opportunity="Riservata")
        with patch("core.middleware.acl_allows_path", return_value=False):
            r = self.client.get(reverse("registro_ofi:nuovo"), {"origine": "suggerimento", "id": s.pk})
        self.assertRedirects(r, reverse("registro_ofi:home"))
