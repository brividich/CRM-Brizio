"""Regola unica «corso valido» = ULTIMO completamento idoneo (scelta del 14/12/2026).

Un record vecchio senza scadenza (corso allora «una tantum») non deve coprire l'ultimo
completamento scaduto: scheda corso, Skill Matrix, Mansionario, «Attestati sicurezza»,
scadenzario e promemoria devono dire la stessa cosa del motore dei requisiti.
Dati sintetici.
"""
from __future__ import annotations

from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale
from anagrafica.models_formazione import TrainingCourse, TrainingDeadline, TrainingEmployeeRecord, TrainingPlan
from anagrafica.services import attestati_sicurezza
from anagrafica.services import formazione_completamento as fc

RIGHE_DIP = [
    {"id": 951, "nome": "Anna", "cognome": "Sintetica", "reparto": "OFFICINA"},
    {"id": 952, "nome": "Marco", "cognome": "Esempio", "reparto": "OFFICINA"},
]


def _anagrafica():
    return patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=RIGHE_DIP)


class RegolaUltimoCompletamentoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        piano = TrainingPlan.objects.create(codice="PRU", nome="Piano regola unica")
        cls.corso = TrainingCourse.objects.create(
            piano=piano, codice="RU1", titolo="Carrellisti", durata_ore_teorica=12, validita_mesi=60,
            stato="ATTIVO", fonte_obbligo="ACCORDO")
        oggi = timezone.localdate()
        R = TrainingEmployeeRecord.objects
        # 951: vecchio record senza scadenza (corso allora una tantum) + ultimo scaduto.
        R.create(corso=cls.corso, legacy_anagrafica_id=951, data_completamento=date(2012, 3, 1), ore_frequentate=12)
        cls.scaduto = R.create(corso=cls.corso, legacy_anagrafica_id=951, data_completamento=date(2019, 3, 1),
                               data_scadenza=oggi - timedelta(days=20), ore_frequentate=12)
        # 952: ultimo valido.
        cls.valido = R.create(corso=cls.corso, legacy_anagrafica_id=952, data_completamento=oggi - timedelta(days=30),
                              data_scadenza=oggi + timedelta(days=1700), ore_frequentate=12)

    def test_vale_solo_l_ultimo_completamento(self):
        self.assertIsNone(fc.completamento_valido(self.corso, 951))
        self.assertEqual(fc.completamento_valido(self.corso, 952), self.valido)
        self.assertEqual(fc.ids_con_completamento_valido(self.corso, [951, 952]), {952})
        self.assertEqual(fc.ids_con_completamento_valido_multi([self.corso.pk], [951, 952]), {(952, self.corso.pk)})
        self.assertEqual(fc.ids_in_regola(self.corso, [951, 952]), {952})
        stati = fc.stati_persona_corso(self.corso, [951, 952])
        self.assertEqual(stati[951].codice, fc.SCADUTO)
        self.assertEqual(stati[951].record, self.scaduto)
        self.assertEqual(stati[952].codice, fc.COMPLETATO)

    def test_skill_matrix_stato_e_data_dallo_stesso_record(self):
        from anagrafica.services.skillmatrix_requisiti import SCADUTO, VALIDO, stati

        col = {1: [{"tipo": "corso", "id": self.corso.pk, "nome": "Carrellisti", "voce": "x", "qualificante": True}]}
        out = stati([951, 952], col, oggi=timezone.localdate())
        self.assertEqual(out[(951, "corso", self.corso.pk)]["stato"], SCADUTO)
        self.assertEqual(out[(951, "corso", self.corso.pk)]["scadenza"], self.scaduto.data_scadenza)
        self.assertEqual(out[(952, "corso", self.corso.pk)]["stato"], VALIDO)

    def test_attestati_sicurezza_dal_motore_con_mancanti(self):
        self.corso.obbligatorio = True
        self.corso.save(update_fields=["obbligatorio"])
        TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=952).delete()
        with _anagrafica():
            righe = {r["legacy_id"]: r for r in attestati_sicurezza.righe()}
        self.assertEqual(righe[951]["stato"], "SCADUTO")
        self.assertEqual(righe[951]["record_id"], self.scaduto.pk)
        self.assertEqual(righe[952]["stato"], "MANCANTE")
        self.assertIsNone(righe[952]["record_id"])
        with _anagrafica():
            solo_mancanti = attestati_sicurezza.righe(attestati_sicurezza.Filtri(stato="MANCANTE"))
            senza_file = attestati_sicurezza.righe(attestati_sicurezza.Filtri(senza_file=True))
        self.assertEqual([r["legacy_id"] for r in solo_mancanti], [952])
        self.assertEqual([r["legacy_id"] for r in senza_file], [951])  # il mancante non è «senza file»

    def test_attestati_sicurezza_ignora_completamenti_futuri(self):
        # Il salvataggio blocca le date future: un dato vecchio importato si simula con update().
        futuro = TrainingEmployeeRecord.objects.create(
            corso=self.corso, legacy_anagrafica_id=951, data_completamento=timezone.localdate(),
            data_scadenza=timezone.localdate() + timedelta(days=2000), ore_frequentate=12)
        TrainingEmployeeRecord.objects.filter(pk=futuro.pk).update(
            data_completamento=timezone.localdate() + timedelta(days=60))
        with _anagrafica():
            righe = {r["legacy_id"]: r for r in attestati_sicurezza.righe()}
        self.assertEqual(righe[951]["stato"], "SCADUTO")


class PromemoriaFormazioneTests(TestCase):
    def setUp(self):
        piano = TrainingPlan.objects.create(codice="PRM", nome="Piano promemoria")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="PRM1", titolo="Primo soccorso",
                                                   durata_ore_teorica=12, validita_mesi=36)

    def _scadenza(self, lid, giorni, stato="VALIDO"):
        oggi = timezone.localdate()
        # Stato salvato volutamente vecchio: conta la data rispetto a oggi.
        TrainingDeadline.objects.create(corso=self.corso, legacy_anagrafica_id=lid, stato_scadenza=stato,
                                        data_scadenza=oggi + timedelta(days=giorni), giorni_alla_scadenza=999,
                                        is_required=True)

    def test_preavviso_90_giorni_date_vive_e_cessati_esclusi(self):
        self._scadenza(961, 75)        # dentro i 90 giorni (prima: fuori, finestra 60)
        self._scadenza(962, -3)        # scaduto anche se la cache dice VALIDO
        self._scadenza(963, -3)        # cessato: escluso
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=963,
                                                     data_cessazione=timezone.localdate() - timedelta(days=100))
        out = StringIO()
        call_command("send_training_expiry_reminders", recipients=["hr@x.local"], sempre=True, stdout=out)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("1 scaduti + 1 in scadenza", mail.outbox[0].subject)


class ExportScadenzarioTests(TestCase):
    def test_export_usa_le_voci_della_pagina(self):
        from anagrafica.exports_persone import _scadenzario_rows

        piano = TrainingPlan.objects.create(codice="PEX", nome="Piano export")
        corso = TrainingCourse.objects.create(piano=piano, codice="EX1", titolo="Antincendio", durata_ore_teorica=8)
        oggi = timezone.localdate()
        TrainingDeadline.objects.create(corso=corso, legacy_anagrafica_id=951, stato_scadenza="IN_SCADENZA_90",
                                        data_scadenza=oggi + timedelta(days=75), is_required=True)
        request = RequestFactory().get("/anagrafica/scadenzario/export/")
        request.user = get_user_model().objects.create_superuser("ex_admin", "ex@example.invalid", "x")
        request.session = {}
        with _anagrafica():
            righe = _scadenzario_rows(request, "full")
        self.assertEqual([(r["tipo"], r["descrizione"]) for r in righe], [("Formazione", "Antincendio")])


class FamigliaRinnovoTests(TestCase):
    """Blocco B: l'aggiornamento rinnova il corso base; un solo obbligo; esonero; corsi archiviati."""

    @classmethod
    def setUpTestData(cls):
        piano = TrainingPlan.objects.create(codice="PFR", nome="Piano famiglia")
        cls.base = TrainingCourse.objects.create(piano=piano, codice="FR-B", titolo="Carrellisti base",
                                                 durata_ore_teorica=12, validita_mesi=60, obbligatorio=True)
        cls.agg = TrainingCourse.objects.create(piano=piano, codice="FR-A", titolo="Carrellisti aggiornamento",
                                                durata_ore_teorica=4, validita_mesi=60, obbligatorio=True,
                                                rinnova=cls.base)
        oggi = timezone.localdate()
        R = TrainingEmployeeRecord.objects
        R.create(corso=cls.base, legacy_anagrafica_id=951, data_completamento=date(2015, 1, 1),
                 data_scadenza=date(2020, 1, 1), ore_frequentate=12)
        cls.rinnovo = R.create(corso=cls.agg, legacy_anagrafica_id=951, data_completamento=oggi - timedelta(days=10),
                               data_scadenza=oggi + timedelta(days=1800), ore_frequentate=4)

    def _voci(self):
        from anagrafica.services import requisiti
        ctx = requisiti.ambito()
        with _anagrafica():
            persone = {p.id: p for p in ctx._tutti()}
            return {(v.persona, v.corso.pk): v for v in requisiti.formazione(ctx, persone)}

    def test_aggiornamento_rinnova_il_base_e_l_obbligo_e_uno(self):
        voci = self._voci()
        self.assertNotIn((951, self.agg.pk), voci)          # niente secondo obbligo sull'aggiornamento
        self.assertEqual(voci[(951, self.base.pk)].stato, "VALIDO")
        self.assertEqual(voci[(952, self.base.pk)].stato, "MAI_FREQUENTATO")
        self.assertEqual(fc.completamento_valido(self.base, 951), self.rinnovo)
        self.assertEqual(fc.stati_persona_corso(self.base, [951])[951].codice, fc.COMPLETATO)

    def test_esonero_toglie_l_obbligo(self):
        from anagrafica.models_formazione import TrainingAssignment
        TrainingAssignment.objects.create(corso=self.base, legacy_anagrafica_id=952, stato="ESONERATO")
        self.assertNotIn((952, self.base.pk), self._voci())

    def test_corso_archiviato_mai_frequentato_non_e_un_obbligo(self):
        TrainingCourse.objects.filter(pk=self.base.pk).update(stato="ARCHIVIATO")
        self.assertNotIn((952, self.base.pk), self._voci())

    def test_qualifiche_riallineate_dopo_correzione_date(self):
        from anagrafica.models import DipendenteQualifica, TipoQualifica
        from anagrafica.services.formazione_qualifiche import riallinea_da_record
        tipo = TipoQualifica.objects.create(nome="Carrellista sintetico")
        q = DipendenteQualifica.objects.create(legacy_anagrafica_id=951, tipo=tipo, record_formazione=self.rinnovo,
                                               data_conseguimento=date(2000, 1, 1), data_scadenza=date(2001, 1, 1))
        self.assertEqual(riallinea_da_record([self.rinnovo.pk]), 1)
        q.refresh_from_db()
        self.assertEqual((q.data_conseguimento, q.data_scadenza),
                         (self.rinnovo.data_completamento, self.rinnovo.data_scadenza))


class QualificaNonRinnovareTests(TestCase):
    """Qualifica «non più da rinnovare» (es. RLS non rinnovato): storico sì, scadenze ripetute no."""

    def setUp(self):
        from anagrafica.models import (
            DipendenteQualifica,
            DipendenteRuoloOperativo,
            RuoloOperativo,
            RuoloQualifica,
            TipoQualifica,
        )
        self.tipo = TipoQualifica.objects.create(nome="RLS sintetico")
        ruolo = RuoloOperativo.objects.create(nome="RLS ruolo sintetico")
        RuoloQualifica.objects.create(ruolo=ruolo, qualifica=self.tipo, obbligatoria=True)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=951, ruolo=ruolo)
        self.q = DipendenteQualifica.objects.create(
            legacy_anagrafica_id=951, tipo=self.tipo, data_conseguimento=date(2019, 1, 1),
            data_scadenza=timezone.localdate() - timedelta(days=200))
        self.user = get_user_model().objects.create_superuser("qnr_admin", "qnr@example.invalid", "x")
        self.client.force_login(self.user)

    def _scadenzario_qualifiche(self):
        from anagrafica.views._helpers import _build_scadenzario_voci
        with _anagrafica():
            return [v for v in _build_scadenzario_voci(None, filtro_tipo="qualifica", tutte_le_fonti=True)
                    if v["legacy_id"] == 951]

    def test_non_rinnovare_toglie_obbligo_e_scadenza_e_riattiva(self):
        from django.urls import reverse

        from anagrafica.services.requisiti import qualifiche_richieste
        self.assertIn(self.tipo.pk, qualifiche_richieste([951]).get(951, {}))
        self.assertEqual(len(self._scadenzario_qualifiche()), 1)

        url = reverse("anagrafica:dipendente_qualifica_non_rinnovare", args=[951, self.q.pk])
        r = self.client.post(url, {"motivo": "Non più RLS dal 2025"}, follow=True)
        self.q.refresh_from_db()
        self.assertEqual(self.q.non_rinnovare_dal, timezone.localdate())
        self.assertEqual(self.q.non_rinnovare_motivo, "Non più RLS dal 2025")
        self.assertContains(r, "La richiede ancora")          # il ruolo RLS è ancora assegnato
        self.assertNotIn(self.tipo.pk, qualifiche_richieste([951]).get(951, {}))
        self.assertEqual(self._scadenzario_qualifiche(), [])

        self.client.post(url)                                  # Riattiva
        self.q.refresh_from_db()
        self.assertIsNone(self.q.non_rinnovare_dal)
        self.assertEqual(len(self._scadenzario_qualifiche()), 1)

    def test_motivo_obbligatorio(self):
        from django.urls import reverse
        self.client.post(reverse("anagrafica:dipendente_qualifica_non_rinnovare", args=[951, self.q.pk]), {"motivo": " "})
        self.q.refresh_from_db()
        self.assertIsNone(self.q.non_rinnovare_dal)


class QualificaSospesaRevocataTests(TestCase):
    """Sospesa (temporanea) e revocata (definitiva): non valide, con avviso; Riattiva."""

    def setUp(self):
        from anagrafica.models import DipendenteQualifica, TipoQualifica
        self.tipo = TipoQualifica.objects.create(nome="Carrellista sospendibile")
        self.q = DipendenteQualifica.objects.create(
            legacy_anagrafica_id=951, tipo=self.tipo, data_conseguimento=date(2024, 1, 1),
            data_scadenza=timezone.localdate() + timedelta(days=900))
        self.user = get_user_model().objects.create_superuser("qsr_admin", "qsr@example.invalid", "x")
        self.client.force_login(self.user)

    def _post(self, **dati):
        from django.urls import reverse
        return self.client.post(reverse("anagrafica:dipendente_qualifica_stato", args=[951, self.q.pk]), dati)

    def test_sospensione_con_fine_poi_torna_valida(self):
        oggi = timezone.localdate()
        self._post(azione="sospendi", motivo="Limitazione medica", fino_al=(oggi + timedelta(days=30)).isoformat())
        self.q.refresh_from_db()
        self.assertEqual(self.q.blocco(oggi)[0], "SOSPESA")
        self.assertTrue(self.q.is_scaduta)
        self.assertIsNone(self.q.blocco(oggi + timedelta(days=31)))  # finita la sospensione torna valida
        from anagrafica.services.skillmatrix_requisiti import SCADUTO, stati
        col = {1: [{"tipo": "qualifica", "id": self.tipo.pk, "nome": "x", "voce": "x", "qualificante": True}]}
        self.assertEqual(stati([951], col, oggi=oggi)[(951, "qualifica", self.tipo.pk)]["stato"], SCADUTO)

    def test_revoca_e_riattiva(self):
        self._post(azione="revoca", motivo="Uso improprio del mezzo")
        self.q.refresh_from_db()
        self.assertEqual(self.q.revocata_il, timezone.localdate())
        self.assertEqual(self.q.blocco()[0], "REVOCATA")
        self.assertFalse(self.q.in_scadenza)
        self.assertTrue(self.q.is_scaduta)
        self._post(azione="riattiva")
        self.q.refresh_from_db()
        self.assertIsNone(self.q.revocata_il)
        self.assertFalse(self.q.is_scaduta)

    def test_motivo_obbligatorio(self):
        self._post(azione="revoca", motivo="")
        self.q.refresh_from_db()
        self.assertIsNone(self.q.revocata_il)


class PromemoriaBloccoCTests(TestCase):
    """Blocco C: nomi e link nelle mail, campanella verso «La mia scheda», mail HR solo il lunedì o a un
    giorno di promemoria, scadenze del team nel riepilogo mattutino del capo."""

    def setUp(self):
        piano = TrainingPlan.objects.create(codice="PBC", nome="Piano blocco C")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="BC1", titolo="Antincendio",
                                                   durata_ore_teorica=8)

    def _scadenza(self, lid, giorni):
        TrainingDeadline.objects.create(corso=self.corso, legacy_anagrafica_id=lid, stato_scadenza="VALIDO",
                                        data_scadenza=timezone.localdate() + timedelta(days=giorni),
                                        is_required=True)

    def test_mail_hr_oggi(self):
        from anagrafica.services.promemoria_scadenze import mail_hr_oggi
        lunedi, martedi = date(2026, 12, 14), date(2026, 12, 15)
        self.assertTrue(mail_hr_oggi([75], 90, lunedi))       # lunedì: elenco completo
        self.assertFalse(mail_hr_oggi([75, -3], 90, martedi))  # nessun giorno di promemoria
        self.assertTrue(mail_hr_oggi([75, 14], 90, martedi))   # 14 giorni = promemoria

    def test_nomi_link_e_campanella_alla_mia_scheda(self):
        from core.models import Notifica
        self._scadenza(971, 14)
        with patch("anagrafica.services.promemoria_scadenze.nomi", return_value={971: "Mario Rossi"}), \
             patch("anagrafica.management.commands.send_training_expiry_reminders.utente_da_anagrafica",
                   return_value=4971):
            call_command("send_training_expiry_reminders", recipients=["hr@x.local"], sempre=True, stdout=StringIO())
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("Mario Rossi", html)
        self.assertNotIn("Dipendente #971", html)
        self.assertIn("/anagrafica/dipendenti/971/", html)
        self.assertEqual(Notifica.objects.get(legacy_user_id=4971).url_azione, "/anagrafica/la-mia-scheda/")

    def test_mail_hr_saltata_fuori_promemoria(self):
        self._scadenza(972, 75)
        with patch("anagrafica.services.promemoria_scadenze.mail_hr_oggi", return_value=False):
            call_command("send_training_expiry_reminders", recipients=["hr@x.local"], stdout=StringIO())
        self.assertEqual(len(mail.outbox), 0)

    def test_scadenze_del_team_nel_riepilogo_del_capo(self):
        # Importato prima del patch: il comando lega ``destinatari_legacy_ids`` al caricamento.
        import core.management.commands.send_caporeparto_morning_digest  # noqa: F401
        from core.models import Notifica
        self._scadenza(973, 14)
        with patch("anagrafica.services.promemoria_scadenze.team_per_capo", return_value={980: {973}}), \
             patch("anagrafica.services.promemoria_scadenze.nomi", return_value={973: "Anna Bianchi"}), \
             patch("core.caporeparto_digest.capo_notification_email", return_value="capo@x.local"), \
             patch("core.management.commands.send_caporeparto_morning_digest.destinatari_legacy_ids",
                   return_value=[]), \
             patch("core.permessi.identita.utente_da_anagrafica", return_value=4980):
            call_command("send_caporeparto_morning_digest", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["capo@x.local"])
        self.assertIn("Anna Bianchi", mail.outbox[0].body)
        self.assertIn("Corso obbligatorio", mail.outbox[0].body)
        self.assertEqual(Notifica.objects.get(legacy_user_id=4980).url_azione, "/anagrafica/il-mio-team/")


class SicurezzaBloccoDTests(TestCase):
    """Blocco D: durate delle nomine da una tabella sola, DPI di III categoria → addestramento obbligatorio,
    segnalazione di sicurezza → richiesta di formazione."""

    def test_durate_nomine_uniche(self):
        from anagrafica.durate_normative import MESI_AGGIORNAMENTO
        from anagrafica.management.commands.import_asr import ABILITAZIONI
        self.assertEqual(MESI_AGGIORNAMENTO["preposto"], 24)
        self.assertEqual(MESI_AGGIORNAMENTO["rls"], 12)
        self.assertEqual(ABILITAZIONI["RLS"][2], 12)
        self.assertEqual(ABILITAZIONI["Preposto"][2], 24)

    def test_dpi_terza_categoria_richiede_addestramento(self):
        from anagrafica.models import TipoQualifica
        from anagrafica.services.requisiti import qualifiche_richieste
        from dpi.models import CategoriaDPI, ConsegnaDPI, RichiestaDPI, StatoRichiesta
        tipo = TipoQualifica.objects.create(nome="Addestramento anticaduta")
        cat = CategoriaDPI.objects.create(nome="Imbracatura", qualifica_addestramento=tipo)
        r = RichiestaDPI.objects.create(numero="DPI-T-1", richiedente_nome="Tizio", richiedente_legacy_id=991,
                                        categoria=cat, stato=StatoRichiesta.CONSEGNATA)
        ConsegnaDPI.objects.create(richiesta=r, data_consegna=timezone.localdate())
        richieste = qualifiche_richieste([991, 992])
        self.assertEqual(richieste[991][tipo.pk], ["DPI «Imbracatura»"])
        self.assertNotIn(992, richieste)

    def test_avviso_alla_consegna_senza_addestramento(self):
        from django.contrib.messages import get_messages
        from django.contrib.messages.storage.fallback import FallbackStorage

        from anagrafica.models import TipoQualifica
        from dpi.models import CategoriaDPI, RichiestaDPI, StatoRichiesta
        from dpi.views import _avviso_addestramento
        tipo = TipoQualifica.objects.create(nome="Addestramento otoprotettori")
        cat = CategoriaDPI.objects.create(nome="Cuffie", qualifica_addestramento=tipo)
        r = RichiestaDPI.objects.create(numero="DPI-T-2", richiedente_nome="Caio", richiedente_legacy_id=993,
                                        categoria=cat, stato=StatoRichiesta.INVIATA)
        request = RequestFactory().get("/")
        request.session = {}
        request._messages = FallbackStorage(request)
        _avviso_addestramento(request, r)
        self.assertIn("Addestramento «Addestramento otoprotettori» manca per Caio",
                      [str(m) for m in get_messages(request)][0])

    def test_richiedi_formazione_dalla_segnalazione(self):
        from rilevazione_incidenti.views import _richiesta_formazione_url
        request = RequestFactory().get("/")
        url = _richiesta_formazione_url(request, "12", {"Tipologia_scheda": "Near Miss", "SegnalatoDaLegacyId": 994},
                                        True)
        self.assertIn("/competenze/richieste/nuova/?", url)
        self.assertIn("persona=994", url)
        self.assertIn("Near+Miss", url)
        self.assertEqual(_richiesta_formazione_url(request, "12", {"x": 1}, False), "")


class PagineBloccoETests(TestCase):
    """Blocco E: «La mia scheda» con il corso valido (rinnovo), niente PDF «Non idoneo», ricerca delle
    sessioni formative, strumento AI «La mia formazione» solo sui dati propri."""

    def setUp(self):
        piano = TrainingPlan.objects.create(codice="PBE", nome="Piano blocco E")
        self.corso = TrainingCourse.objects.create(piano=piano, codice="BE1", titolo="Carrellisti E",
                                                   durata_ore_teorica=12, validita_mesi=60)
        R = TrainingEmployeeRecord.objects
        self.vecchio = R.create(corso=self.corso, legacy_anagrafica_id=995, data_completamento=date(2015, 1, 10),
                                data_scadenza=date(2020, 1, 10), ore_frequentate=12)
        self.nuovo = R.create(corso=self.corso, legacy_anagrafica_id=995, data_completamento=date(2024, 1, 10),
                              data_scadenza=date(2029, 1, 10), ore_frequentate=12)
        self.bocciato = R.create(corso=self.corso, legacy_anagrafica_id=995, data_completamento=date(2023, 5, 1),
                                 ore_frequentate=12, idoneo=False)

    def test_mia_scheda_conta_il_rinnovo(self):
        from anagrafica.views_mia_scheda import _formazione
        dati = _formazione(995)
        self.assertEqual([r.pk for r in dati["correnti"]], [self.nuovo.pk])
        self.assertEqual(dati["correnti"][0].stato_label, "Valido")
        self.assertEqual({r.pk for r in dati["storico"]}, {self.vecchio.pk, self.bocciato.pk})

    def test_attestato_non_idoneo_404(self):
        from django.http import Http404

        from anagrafica.views_mia_scheda import mio_attestato
        request = RequestFactory().get("/")
        request.user = get_user_model().objects.create_user("be_dip", "be@example.invalid", "x")
        with patch("anagrafica.views_mia_scheda._io", return_value=995), self.assertRaises(Http404):
            mio_attestato(request, self.bocciato.pk)

    def test_ai_mia_formazione_solo_dati_propri(self):
        from ai_assistant.tools import _mia_formazione_context
        request = RequestFactory().get("/")
        request.user = get_user_model().objects.create_user("be_ai", "ai@example.invalid", "x")
        with patch("anagrafica.views_mia_scheda._io", return_value=995):
            ctx = _mia_formazione_context(request, "quali sono i miei corsi?")
        self.assertIn("Carrellisti E", ctx.text)
        self.assertIn("valido fino al 10/01/2029", ctx.text)
        self.assertEqual(_mia_formazione_context(request, "che tempo fa").text, "")

    def test_fonte_sessioni_formative_registrata(self):
        from anagrafica.ricerca_fonti import FONTI
        self.assertIn("sessione_formativa", [f.chiave for f in FONTI])
