"""Valutazioni, sessioni e mansioni che restano collegate quando cambia qualcosa altrove (22/12/2026). Dati sintetici."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .models import (AbilitazioneMacchina, CompetenzaCatalogo, DipendenteAnagraficaAziendale, DipendenteRuoloOperativo,
                     LivelloCompetenza, RuoloOperativo)
from .models_richieste import RichiestaCompetenze as R
from .models_sessioni import SessioneFormativa as S
from .models_sessioni import SessioneRiga as Riga
from .services import competenze_catalogo as cat
from .services import richieste as rq
from .services import ruoli_in_blocco as blocco
from .services import sessioni as svc
from .tests_sessioni import _Scenario


class CollegamentiSessioniTests(_Scenario):
    def _cessa(self, pid):
        DipendenteAnagraficaAziendale.objects.update_or_create(
            legacy_anagrafica_id=pid, defaults={"data_cessazione": timezone.localdate() - timedelta(days=2)})

    def _gruppo(self):
        r = rq.crea(self.hr, tipo=R.TIPO_AGGIUNTA, persona_id=self.rossi, mansione_id=self.torno.pk, livello="U",
                    motivazione="", altre_persone=[self.verdi])
        return svc.apri(self.hr, rq.decidi(self.rdd, r, approva=True))

    def test_unire_porta_con_se_sessione_e_richiesta(self):
        s = self._aperta()
        altra = CompetenzaCatalogo.objects.create(nome="Metrologia", chiave="metrologia")
        misure = self.v_misure.catalogo
        richiesta = rq.crea(self.hr, tipo=R.TIPO_COMPETENZA, persona_id=self.verdi, competenza_id=misure.pk, livello="U")
        cat.unisci(misure, altra)
        self.v_misure.refresh_from_db()
        richiesta.refresh_from_db()
        self.assertEqual((self._riga(s, self.v_misure).catalogo_id, richiesta.competenza_id), (altra.pk, altra.pk))
        self._valuta_tutto(s)
        self.assertEqual(cat.livelli_persona(self.rossi).get(altra.pk), "U")
        self.assertFalse(LivelloCompetenza.objects.filter(catalogo=misure).exists())

    def test_unire_con_livello_gia_buono_chiude_la_riga(self):
        s = self._aperta()
        altra = CompetenzaCatalogo.objects.create(nome="Metrologia", chiave="metrologia")
        LivelloCompetenza.objects.create(legacy_anagrafica_id=self.rossi, catalogo=altra, livello="O")
        cat.unisci(self.v_misure.catalogo, altra)
        riga = self._riga(s, self.v_misure)
        self.assertEqual((riga.livello_oggi, riga.stato), ("O", Riga.STATO_GIA_PRESENTE))

    def test_livello_dalla_matrice_aggiorna_la_sessione_aperta(self):
        s = self._aperta()
        catalogo = self.v_misure.catalogo_id
        cat.valuta_persone([self.rossi], catalogo, "L", da="Prova")
        self.assertEqual((self._riga(s, self.v_misure).livello_oggi, self._riga(s, self.v_misure).stato), ("L", Riga.STATO_DA_ASSEGNARE))
        cat.valuta_persone([self.rossi], catalogo, "U", da="Prova")
        self.assertEqual(self._riga(s, self.v_misure).stato, Riga.STATO_GIA_PRESENTE)
        self.assertEqual(s.eventi.filter(azione="Livello cambiato fuori dalla sessione").count(), 2)
        cat.valuta_persone([self.rossi], catalogo, "I", da="Prova")
        self.assertEqual(self._riga(s, self.v_misure).stato, Riga.STATO_DA_ASSEGNARE)

    def test_valutare_nella_sessione_non_cambia_il_prima(self):
        s = self._aperta()
        self._valuta_tutto(s)
        riga = self._riga(s, self.v_misure)
        self.assertEqual((riga.livello_oggi, riga.stato), ("", Riga.STATO_POSITIVA))
        self.assertFalse(s.eventi.filter(azione="Livello cambiato fuori dalla sessione").exists())

    def test_in_corso_per_tutto_il_gruppo(self):
        s = self._gruppo()
        dentro = svc.in_corso_per_mansione(self.torno.pk)
        self.assertEqual(set(dentro), {self.rossi, self.verdi})
        self.assertIn(s.codice, dentro[self.verdi][0]["testo"])

    def test_chi_esce_non_blocca_il_gruppo(self):
        s = self._gruppo()
        self._cessa(self.verdi)
        s = S.objects.get(pk=s.pk)
        self.assertEqual({r.legacy_anagrafica_id for r in svc.righe_mancanti(s)}, {self.rossi})
        self.assertFalse(svc.tutti_usciti(s))
        oggi = timezone.localdate()
        for riga in svc.righe_mancanti(s):
            svc.valuta(self.capo, riga, modalita="P", livello="U", descrizione="Prova pratica", data_verifica=oggi)
        s = svc.firma_approvatore(self.rdd, S.objects.get(pk=s.pk))
        s = svc.firma_persona(self.hr, S.objects.get(pk=s.pk), su_carta=True, data_firma=oggi, persona_id=self.rossi)
        s = svc.chiudi(self.hr, S.objects.get(pk=s.pk))
        self.assertEqual(s.stato, S.STATO_POSITIVA)
        self.assertEqual(rq.abilitazione(self.torno, self.verdi).livello, "I")

    def test_uscita_ferma_i_promemoria_e_chiede_di_chiudere(self):
        s = self._aperta()
        Riga.objects.filter(sessione=s).update(fine_prevista=timezone.localdate() - timedelta(days=1))
        self.assertTrue(svc.promemoria())
        self._cessa(self.rossi)
        self.assertEqual(svc.promemoria(), [])
        dati = svc.da_fare(self.hr)
        self.assertEqual([x["sessione"].pk for x in dati["usciti"]], [s.pk])
        self.assertEqual(dati["da_valutare"], [])
        self.assertEqual(svc.da_fare(self.capo)["usciti"], [])
        self.assertEqual(svc.motivo_non_chiude(self.hr, S.objects.get(pk=s.pk)), svc.MOTIVO_USCITI)
        self.assertEqual(svc.chiudi_negativa(self.hr, s, motivo="Rapporto cessato").stato, S.STATO_NEGATIVA)


class RuoloChiusoTests(_Scenario):
    def setUp(self):
        super().setUp()
        self.admin = get_user_model().objects.create_superuser("corr_admin", "corr@example.invalid", "x")
        self.r1, self.r2 = RuoloOperativo.objects.create(nome="Ruolo K1"), RuoloOperativo.objects.create(nome="Ruolo K2")
        self.fresa.ruoli.set([self.r1])
        self.a1 = DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.rossi, ruolo=self.r1)
        self.ab = AbilitazioneMacchina.objects.get(legacy_anagrafica_id=self.rossi, competenza=self.fresa)

    def _chiudi(self, **extra):
        return blocco.esegui([self.rossi], ruolo=self.r1, modo=blocco.CHIUDI, data=timezone.localdate(), user=self.admin, **extra)[0]

    def test_anteprima_dice_quali_e_non_scrive(self):
        self.assertIn("Restano senza ruolo: «", self._chiudi().dettaglio)
        self.assertIn("Mansioni tolte: «", self._chiudi(togli_mansioni=True).dettaglio)
        self.ab.refresh_from_db()
        self.assertTrue(self.ab.in_lista)

    def test_toglie_solo_se_chiesto(self):
        self._chiudi(applica=True)
        self.ab.refresh_from_db()
        self.assertTrue(self.ab.in_lista)
        DipendenteRuoloOperativo.objects.filter(pk=self.a1.pk).update(data_fine=None)
        self._chiudi(applica=True, togli_mansioni=True)
        self.ab.refresh_from_db()
        self.assertFalse(self.ab.in_lista)

    def test_un_altro_ruolo_la_copre(self):
        self.fresa.ruoli.add(self.r2)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=self.rossi, ruolo=self.r2)
        self.assertNotIn("senza ruolo", self._chiudi().dettaglio)

    def test_dalla_scheda_escono_solo_quelle_spuntate(self):
        self.client.force_login(self.admin)
        url = reverse("anagrafica:dipendente_ruolo_rimuovi", args=[self.rossi, self.a1.pk])
        pagina = self.client.get(reverse("anagrafica:dipendente_detail", args=[self.rossi]))
        self.assertContains(pagina, f'id="dp-ruolo-{self.a1.pk}"')
        estranea = AbilitazioneMacchina.objects.create(legacy_anagrafica_id=self.verdi, competenza=self.fresa, livello="U")
        self.client.post(url, {"togli_mansioni": [self.ab.pk, estranea.pk]})
        self.ab.refresh_from_db()
        estranea.refresh_from_db()
        self.assertEqual((self.ab.in_lista, estranea.in_lista), (False, True))
        self.assertFalse(DipendenteRuoloOperativo.objects.filter(pk=self.a1.pk).exists())

    def test_chiedi_formazione_dalla_scheda_della_persona(self):
        self.client.force_login(self.admin)
        cat.valuta_persone([self.rossi], self.voce.catalogo_id, "I", da="Prova")
        r = self.client.get(reverse("anagrafica:mansionario_persona", args=[self.rossi]))
        self.assertContains(r, f"competenza={self.voce.catalogo_id}")
        self.assertContains(r, "Chiedi formazione")
        self.assertContains(self.client.get(reverse("anagrafica:mansionario_matrice_competenze")), 'id="mmat-chiedi"')
