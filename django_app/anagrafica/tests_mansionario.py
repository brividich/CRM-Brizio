"""Mansionario fase 2: mansione = colonna della skill matrix, abilitazioni anche sui processi.

Dati sintetici.
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from assets.models import Asset
from core.legacy_models import AnagraficaDipendente

from .models import (
    AbilitazioneMacchina, AbilitazioneMacchinaStorico, CompetenzaSkm, Mansione, Reparto, RuoloOperativo,
)
from .services import mansionario_struttura as svc
from .tests import _ensure_anagrafica_table

User = get_user_model()


@override_settings(LEGACY_AUTH_ENABLED=False)
class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        _ensure_anagrafica_table()

    def setUp(self):
        self.admin = User.objects.create_superuser("mns_admin", "mns@example.invalid", "x")
        self.asset = Asset.objects.create(name="Tornio sintetico TC-02", reparto="TORNI")
        self.tornio = CompetenzaSkm.objects.create(competenza_key="TC-02", display="Tornio CNC TC-02",
                                                   tipo=CompetenzaSkm.TIPO_MACCHINA, asset=self.asset)
        self.processo = CompetenzaSkm.objects.create(competenza_key="P-LAV", display="Lavaggio pezzi",
                                                     tipo=CompetenzaSkm.TIPO_PROCESSO)
        self.contatore = CompetenzaSkm.objects.create(competenza_key="CORSI", tipo=CompetenzaSkm.TIPO_CONTATORE)
        self.ruolo = RuoloOperativo.objects.create(nome="Operatore MU sintetico")
        self.rischio = Mansione.objects.create(nome="ADDETTO MACCHINE UTENSILI T")
        self.reparto = Reparto.objects.create(nome="LAVAGGIO T")
        self.p1 = AnagraficaDipendente.objects.create(nome="UNO", cognome="ESEMPIO", aliasusername="esempio.uno.t")
        self.p2 = AnagraficaDipendente.objects.create(nome="DUE", cognome="ESEMPIO", aliasusername="esempio.due.t")


class ModelloTests(_Base):
    def test_abilitazione_su_macchina_si_aggancia_alla_colonna(self):
        ab = AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p1.pk, asset=self.asset, livello="U")
        self.assertEqual(ab.competenza_id, self.tornio.pk)

    def test_abilitazione_di_processo_senza_asset_unica_per_persona(self):
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p1.pk, competenza=self.processo, livello="L")
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p2.pk, competenza=self.processo, livello="U")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p1.pk, competenza=self.processo, livello="O")

    def test_due_processi_diversi_senza_asset_per_la_stessa_persona(self):
        altro = CompetenzaSkm.objects.create(competenza_key="P-VER", display="Verniciatura", tipo=CompetenzaSkm.TIPO_PROCESSO)
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p1.pk, competenza=self.processo, livello="L")
        AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.p1.pk, competenza=altro, livello="L")
        self.assertEqual(AbilitazioneMacchina.objects.filter(legacy_anagrafica_id=self.p1.pk).count(), 2)

    def test_reparto_dall_asset_o_scelto(self):
        self.assertEqual(self.tornio.reparto_effettivo, "TORNI")
        self.processo.reparto = self.reparto
        self.assertEqual(self.processo.reparto_effettivo, "LAVAGGIO T")


class ServizioTests(_Base):
    def test_riepilogo_esclude_il_contatore_e_conta_i_livelli(self):
        svc.assegna(self.tornio, legacy_anagrafica_id=self.p1.pk, livello="U")
        svc.assegna(self.tornio, legacy_anagrafica_id=self.p2.pk, livello="I")
        righe = {r["mansione"].pk: r for r in svc.riepilogo()}
        self.assertNotIn(self.contatore.pk, righe)
        r = righe[self.tornio.pk]
        self.assertEqual((r["in_lista"], r["operativi"], r["livelli"]["U"], r["livelli"]["I"]), (2, 1, 1, 1))
        self.assertEqual(svc.kpi(list(righe.values()))["scoperte"], 1)  # il processo

    def test_assegna_processo_e_storicizza(self):
        ab = svc.assegna(self.processo, legacy_anagrafica_id=self.p1.pk, livello="L")
        self.assertIsNone(ab.asset_id)
        self.assertEqual(ab.competenza_id, self.processo.pk)
        self.assertTrue(AbilitazioneMacchinaStorico.objects.filter(competenza=self.processo, livello="L").exists())
        svc.assegna(self.processo, legacy_anagrafica_id=self.p1.pk, livello="U")  # aggiorna, non duplica
        self.assertEqual(AbilitazioneMacchina.objects.filter(competenza=self.processo).count(), 1)

    def test_togli_lascia_la_riga_fuori_lista(self):
        ab = svc.assegna(self.processo, legacy_anagrafica_id=self.p1.pk, livello="L")
        svc.togli(ab)
        ab.refresh_from_db()
        self.assertFalse(ab.in_lista)
        self.assertEqual(svc.persone(self.processo), [])

    def test_livello_non_valido(self):
        with self.assertRaises(ValueError):
            svc.assegna(self.processo, legacy_anagrafica_id=self.p1.pk, livello="X")

    def test_reparto_principale_livello_poi_anzianita(self):
        self.processo.reparto = self.reparto
        self.processo.save()
        svc.assegna(self.tornio, legacy_anagrafica_id=self.p1.pk, livello="L")
        svc.assegna(self.processo, legacy_anagrafica_id=self.p1.pk, livello="U")
        self.assertEqual(svc.reparto_principale(self.p1.pk), "LAVAGGIO T")


class PagineTests(_Base):
    def test_pagine_e_scheda_della_mansione(self):
        self.client.force_login(self.admin)
        svc.assegna(self.tornio, legacy_anagrafica_id=self.p1.pk, livello="U")
        r = self.client.get(reverse("anagrafica:mansionario"), {"vista": "completa"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="mns-elenco"')
        self.assertContains(r, reverse("anagrafica:mansionario_mansione", args=[self.tornio.pk]))
        self.assertNotContains(r, reverse("anagrafica:mansionario_mansione", args=[self.contatore.pk]))
        r = self.client.get(reverse("anagrafica:mansionario_mansione", args=[self.tornio.pk]))
        self.assertContains(r, "ESEMPIO UNO")
        self.assertContains(r, "(dall'asset)")
        self.assertEqual(self.client.get(reverse("anagrafica:mansionario_mansione", args=[self.contatore.pk])).status_code, 404)

    def test_vista_semplice_elenco_e_mansione_scelta(self):
        from .models_skillmatrix import VoceMacchinaCatalogo

        self.client.force_login(self.admin)
        self.tornio.ruoli.set([self.ruolo])
        for i in range(60):
            VoceMacchinaCatalogo.objects.create(codice=f"VS-{i}", nome=f"Competenza {i}", mansione=self.tornio, livello_minimo="U")
        r = self.client.get(reverse("anagrafica:mansionario"))
        self.assertTemplateUsed(r, "anagrafica/pages/mansionario_semplice.html")
        riga = next(x for x in r.context["elenco"] if x["mansione"] == self.tornio)
        self.assertEqual((len(riga["competenze"]), riga["stato_semplice"]["nome"]), (60, "Senza persone"))
        # Le competenze stanno in un riquadro ad altezza fissa: 60 non allungano la pagina.
        self.assertContains(r, 'class="es-tab-wrap es-s-scorre"')
        for testo in ("data-sc-cerca", "Vista completa", "<template data-sc-modello>", 'data-sc-param="mansione"'):
            self.assertContains(r, testo)
        self.assertNotContains(r, "{#")
        VoceMacchinaCatalogo.objects.filter(codice="VS-0").update(modalita_prevista="A", ore_previste=16, giorni_previsti=30)
        r = self.client.get(reverse("anagrafica:mansionario"), {"mansione": self.tornio.pk})
        self.assertContains(r, "<small>Percorso: Affiancamento · 16 ore · entro 30 giorni</small>")
        campi = dict(r.context["scelta"]["scheda"]["campi"])
        self.assertEqual((campi["Mansione"], campi["Ruolo"], campi["Competenze richieste"]),
                         (self.tornio.nome, self.ruolo.nome, "60"))
        self.assertEqual(self.client.get(r.context["scelta"]["scheda"]["azioni"][0]["url"]).status_code, 200)
        for x in r.context["scelta"]["scheda"]["collegate"]:
            self.assertEqual(self.client.get(x["url"]).status_code, 200, x["nome"])

    def test_vista_semplice_filtri_ruolo_e_flag(self):
        self.client.force_login(self.admin)
        self.tornio.ruoli.set([self.ruolo])
        r = self.client.get(reverse("anagrafica:mansionario"), {"filtro": "senza-persone"})
        self.assertTrue(r.context["elenco"])
        self.assertTrue(all(x["stato_semplice"]["nome"] == "Senza persone" for x in r.context["elenco"]))
        conta = {f["chiave"]: f["n"] for f in r.context["filtri"]}
        self.assertEqual(conta["senza-persone"], len(r.context["elenco"]))
        r = self.client.get(reverse("anagrafica:mansionario"), {"ruolo": self.ruolo.pk})
        self.assertEqual([x["mansione"] for x in r.context["elenco"]], [self.tornio])
        self.assertContains(r, "mostra tutte le mansioni")
        # «da-guardare» lo filtra la vista semplice; gli altri flag aprono la completa senza cambiare la scelta.
        self.assertEqual(self.client.get(reverse("anagrafica:mansionario"), {"flag": "da-guardare"}).context["filtro"], "da-guardare")
        self.assertIn("gruppi", self.client.get(reverse("anagrafica:mansionario"), {"flag": "scoperta"}).context)
        self.assertIn("elenco", self.client.get(reverse("anagrafica:mansionario")).context)
        self.client.get(reverse("anagrafica:mansionario"), {"vista": "completa"})
        self.assertIn("gruppi", self.client.get(reverse("anagrafica:mansionario")).context)
        self.assertContains(self.client.get(reverse("anagrafica:mansionario")), "Torna alla vista semplice")

    def test_elenco_raggruppato_per_ruolo_con_quelle_da_collegare_in_fondo(self):
        self.client.force_login(self.admin)
        self.tornio.ruoli.set([self.ruolo])
        r = self.client.get(reverse("anagrafica:mansionario"), {"vista": "completa"})
        gruppi = r.context["gruppi"]
        self.assertEqual([g["nome"] for g in gruppi], ["Operatore MU sintetico", "Da collegare a un ruolo"])
        self.assertEqual([s["titolo"] for s in gruppi[0]["schede"]], ["Tornio CNC TC-02"])
        self.assertIn("senza-ruolo", gruppi[1]["schede"][0]["tags"])
        self.assertIn("lavaggio pezzi", gruppi[1]["schede"][0]["q"])
        self.assertEqual(r.context["kpi"]["ruoli"], 1)

    def test_configurazione_torna_sulla_tab_impostazioni(self):
        self.client.force_login(self.admin)
        url = reverse("anagrafica:mansionario_mansione", args=[self.processo.pk])
        r = self.client.post(url, {"attiva": "on"})
        self.assertEqual(r["Location"], url + "#impostazioni")

    def test_configurazione_salva_ruoli_rischi_e_reparto_del_processo(self):
        self.client.force_login(self.admin)
        url = reverse("anagrafica:mansionario_mansione", args=[self.processo.pk])
        self.client.post(url, {"ruoli": [self.ruolo.pk], "mansioni_rischio": [self.rischio.pk],
                               "reparto": self.reparto.pk, "attiva": "on"})
        self.processo.refresh_from_db()
        self.assertEqual(list(self.processo.ruoli.all()), [self.ruolo])
        self.assertEqual(list(self.processo.mansioni_rischio.all()), [self.rischio])
        self.assertEqual(self.processo.reparto, self.reparto)

    def test_reparto_della_macchina_non_si_sovrascrive(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("anagrafica:mansionario_mansione", args=[self.tornio.pk]),
                         {"reparto": self.reparto.pk, "attiva": "on"})
        self.tornio.refresh_from_db()
        self.assertIsNone(self.tornio.reparto)

    def test_assegna_e_togli_dalla_pagina(self):
        from .models import DipendenteRuoloOperativo

        self.client.force_login(self.admin)
        self.processo.ruoli.add(self.ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.p2.pk, ruolo=self.ruolo)
        self.client.post(reverse("anagrafica:mansionario_assegna", args=[self.processo.pk]),
                         {"persona": self.p2.pk, "livello": "O"})
        ab = AbilitazioneMacchina.objects.get(competenza=self.processo, legacy_anagrafica_id=self.p2.pk)
        self.assertEqual(ab.livello, "O")
        self.client.post(reverse("anagrafica:mansionario_togli", args=[self.processo.pk, ab.pk]))
        ab.refresh_from_db()
        self.assertFalse(ab.in_lista)

    def test_utente_senza_permessi(self):
        semplice = User.objects.create_user("mns_semplice", "s@example.invalid", "x")
        self.client.force_login(semplice)
        self.assertEqual(self.client.get(reverse("anagrafica:mansionario")).status_code, 302)
        self.client.post(reverse("anagrafica:mansionario_assegna", args=[self.processo.pk]),
                         {"persona": self.p1.pk, "livello": "O"})
        self.assertFalse(AbilitazioneMacchina.objects.filter(competenza=self.processo).exists())


class DaRivedereDopoSpostamentoTests(_Base):
    """Fase 3 riordino capo/team: dopo uno spostamento si propongono le mansioni che non tornano."""

    def setUp(self):
        super().setUp()
        from .models import DipendenteAnagraficaAziendale, DipendenteRuoloOperativo

        self.processo.reparto = self.reparto
        self.processo.save()
        self.processo.ruoli.set([self.ruolo])
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=self.p1.pk, area="TORNI")
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.p1.pk, ruolo=self.ruolo)
        self.ab_tornio = svc.assegna(self.tornio, legacy_anagrafica_id=self.p1.pk, livello="U")
        self.ab_lavaggio = svc.assegna(self.processo, legacy_anagrafica_id=self.p1.pk, livello="L")

    def test_propone_solo_le_mansioni_di_un_altro_reparto(self):
        nomi = [r["nome"] for r in svc.da_rivedere_dopo_spostamento(self.p1.pk)]
        self.assertEqual(nomi, ["Lavaggio pezzi"])

    def test_ruolo_non_piu_ricoperto(self):
        from .models import DipendenteAnagraficaAziendale, DipendenteRuoloOperativo

        # Spostato in LAVAGGIO: ora è il tornio a non tornare, il lavaggio sì.
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.p1.pk).update(area="LAVAGGIO T")
        self.assertEqual([r["nome"] for r in svc.da_rivedere_dopo_spostamento(self.p1.pk)], ["Tornio CNC TC-02"])
        # Il ruolo previsto per il lavaggio finisce: anche il lavaggio va rivisto.
        DipendenteRuoloOperativo.objects.filter(legacy_anagrafica_id=self.p1.pk).update(
            data_inizio="2020-01-01", data_fine="2020-12-31"
        )
        righe = {r["nome"]: r for r in svc.da_rivedere_dopo_spostamento(self.p1.pk)}
        self.assertEqual(sorted(righe), ["Lavaggio pezzi", "Tornio CNC TC-02"])
        self.assertIn("Operatore MU sintetico", righe["Lavaggio pezzi"]["motivi"][0])

    def test_togli_dalla_scheda_torna_alla_scheda(self):
        self.client.force_login(self.admin)
        scheda = reverse("anagrafica:dipendente_detail", args=[self.p1.pk])
        resp = self.client.post(
            reverse("anagrafica:mansionario_togli", args=[self.processo.pk, self.ab_lavaggio.pk]), {"next": scheda},
        )
        self.assertRedirects(resp, scheda, fetch_redirect_response=False)
        self.ab_lavaggio.refresh_from_db()
        self.assertFalse(self.ab_lavaggio.in_lista)

    def test_next_esterno_ignorato(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse("anagrafica:mansionario_togli", args=[self.processo.pk, self.ab_lavaggio.pk]),
            {"next": "https://esempio.invalid/x"},
        )
        self.assertRedirects(resp, reverse("anagrafica:mansionario_mansione", args=[self.processo.pk]),
                             fetch_redirect_response=False)


def regole_di_prima():
    """Media con tetto e soglia U: restano in uso finché dalla pagina «Regole» non si applica «vale la più bassa»."""
    from .models import SkillMatrixConfig

    config = SkillMatrixConfig.get_instance()
    config.regola_multivoce, config.soglia_operativa = SkillMatrixConfig.REGOLA_MEDIA_TETTO, "U"
    config.save()


