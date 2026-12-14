"""Test per la sessione visite mediche "consona" e la coerenza delle scadenze.

Spec:  docs/superpowers/specs/2026-07-15-visite-mediche-sessione-design.md (rimosso dal repo, storico git 018367f1)
Piano: docs/superpowers/plans/2026-07-15-visite-mediche-sessione-scadenze.md (rimosso dal repo, storico git 018367f1)
"""
from __future__ import annotations

import json
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.db import connection
from django.test import RequestFactory, TestCase
from django.utils import timezone

from .models import (
    DipendenteAnagraficaAziendale,
    DipendenteRuoloOperativo,
    RuoloOperativo,
    TipoVisitaMedica,
    VisitaMedica,
)
from .services.visite import ultime_visite_correnti_ids

User = get_user_model()


class UltimeVisiteCorrentiIdsTests(TestCase):
    def setUp(self):
        self.tipo = TipoVisitaMedica.objects.create(nome="Periodica corrente", durata_mesi=12)
        self.tipo_b = TipoVisitaMedica.objects.create(nome="Audiometria corrente", durata_mesi=24)
        self.oggi = timezone.localdate()

    def test_ultima_per_coppia_dipendente_tipo(self):
        VisitaMedica.objects.create(
            legacy_anagrafica_id=1, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=400),
        )
        recente = VisitaMedica.objects.create(
            legacy_anagrafica_id=1, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=10),
        )
        altro_tipo = VisitaMedica.objects.create(
            legacy_anagrafica_id=1, tipo=self.tipo_b,
            data_svolgimento=self.oggi - timedelta(days=200),
        )
        self.assertEqual(ultime_visite_correnti_ids(), {recente.pk, altro_tipo.pk})

    def test_retrodatata_inserita_dopo_non_diventa_corrente(self):
        recente = VisitaMedica.objects.create(
            legacy_anagrafica_id=2, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=5),
        )
        # Inserita DOPO (pk maggiore) ma con data più vecchia: non deve vincere.
        VisitaMedica.objects.create(
            legacy_anagrafica_id=2, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=500),
        )
        self.assertEqual(ultime_visite_correnti_ids(), {recente.pk})

    def test_spareggio_stessa_data_vince_pk_maggiore(self):
        # Stesso tipo e stessa data e' vietato dal vincolo unico (0166): il pareggio
        # resta possibile tra due tipi della stessa famiglia.
        annuale = TipoVisitaMedica.objects.create(nome="Spareggio annuale", durata_mesi=12, categoria="Spareggio")
        biennale = TipoVisitaMedica.objects.create(nome="Spareggio biennale", durata_mesi=24, categoria="Spareggio")
        VisitaMedica.objects.create(
            legacy_anagrafica_id=3, tipo=annuale,
            data_svolgimento=self.oggi - timedelta(days=30),
        )
        seconda = VisitaMedica.objects.create(
            legacy_anagrafica_id=3, tipo=biennale,
            data_svolgimento=self.oggi - timedelta(days=30),
        )
        self.assertEqual(ultime_visite_correnti_ids(), {seconda.pk})

    def test_filtri_legacy_ids_e_tipo_ids(self):
        v1 = VisitaMedica.objects.create(
            legacy_anagrafica_id=4, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=10),
        )
        v2 = VisitaMedica.objects.create(
            legacy_anagrafica_id=5, tipo=self.tipo_b,
            data_svolgimento=self.oggi - timedelta(days=10),
        )
        self.assertEqual(ultime_visite_correnti_ids(legacy_ids=[4]), {v1.pk})
        self.assertEqual(ultime_visite_correnti_ids(tipo_ids=[self.tipo_b.pk]), {v2.pk})

    def test_stessa_categoria_la_recente_supera_altro_tipo(self):
        quinq = TipoVisitaMedica.objects.create(
            nome="VM quinquennale", durata_mesi=60, categoria="Visita medica")
        annuale = TipoVisitaMedica.objects.create(
            nome="VM annuale", durata_mesi=12, categoria=" visita MEDICA ")
        VisitaMedica.objects.create(
            legacy_anagrafica_id=6, tipo=quinq, data_svolgimento=date(2020, 6, 30))
        recente = VisitaMedica.objects.create(
            legacy_anagrafica_id=6, tipo=annuale, data_svolgimento=date(2025, 5, 23))
        self.assertEqual(ultime_visite_correnti_ids(), {recente.pk})
        # Il filtro per tipo non deve far "risorgere" la quinquennale superata.
        self.assertEqual(ultime_visite_correnti_ids(tipo_ids=[quinq.pk]), set())
        self.assertEqual(ultime_visite_correnti_ids(tipo_ids=[annuale.pk]), {recente.pk})

    def test_senza_categoria_resta_il_confronto_per_tipo(self):
        a = VisitaMedica.objects.create(
            legacy_anagrafica_id=7, tipo=self.tipo, data_svolgimento=self.oggi - timedelta(days=400))
        b = VisitaMedica.objects.create(
            legacy_anagrafica_id=7, tipo=self.tipo_b, data_svolgimento=self.oggi - timedelta(days=10))
        self.assertEqual(ultime_visite_correnti_ids(), {a.pk, b.pk})

    def test_cessato_congelato_e_ripristinato_se_rimesso_in_forza(self):
        v = VisitaMedica.objects.create(
            legacy_anagrafica_id=9, tipo=self.tipo, data_svolgimento=self.oggi - timedelta(days=400))
        az = DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=9, data_cessazione=self.oggi - timedelta(days=5))
        self.assertEqual(ultime_visite_correnti_ids(), set())
        self.assertEqual(ultime_visite_correnti_ids(includi_cessati=True), {v.pk})
        self.assertTrue(VisitaMedica.objects.filter(pk=v.pk).exists())
        az.data_cessazione = None
        az.save()
        self.assertEqual(ultime_visite_correnti_ids(), {v.pk})

    def test_superata_a_mano_non_e_corrente_e_non_rende_il_posto(self):
        VisitaMedica.objects.create(
            legacy_anagrafica_id=8, tipo=self.tipo, data_svolgimento=self.oggi - timedelta(days=800))
        ultima = VisitaMedica.objects.create(
            legacy_anagrafica_id=8, tipo=self.tipo, data_svolgimento=self.oggi - timedelta(days=400),
            superata_il=timezone.now(), superata_motivo="già rinnovata")
        self.assertEqual(ultime_visite_correnti_ids(), set())
        ultima.superata_il = None
        ultima.save()
        self.assertEqual(ultime_visite_correnti_ids(), {ultima.pk})


class VisitaSuperataViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username="su-visite-sup", email="su-visite-sup@test.local", password="x")
        self.client.force_login(self.user)
        tipo = TipoVisitaMedica.objects.create(nome="Periodica superata", durata_mesi=12)
        self.visita = VisitaMedica.objects.create(
            legacy_anagrafica_id=71, tipo=tipo, data_svolgimento=date(2024, 3, 10))
        from django.urls import reverse
        self.url = reverse("anagrafica:visita_medica_superata", args=[self.visita.pk])

    def test_motivo_obbligatorio(self):
        self.client.post(self.url, {"motivo": "  "})
        self.visita.refresh_from_db()
        self.assertIsNone(self.visita.superata_il)

    def test_segna_e_ripristina_con_audit(self):
        from core.models import AuditLog
        self.client.post(self.url, {"motivo": "rinnovata con altro tipo"})
        self.visita.refresh_from_db()
        self.assertIsNotNone(self.visita.superata_il)
        self.assertEqual(self.visita.superata_da, self.user)
        self.assertNotIn(self.visita.pk, ultime_visite_correnti_ids())
        self.assertTrue(AuditLog.objects.filter(
            azione="VISITA_MEDICA_SUPERATA", oggetto_id=str(self.visita.pk)).exists())

        self.client.post(self.url, {"azione": "ripristina"})
        self.visita.refresh_from_db()
        self.assertIsNone(self.visita.superata_il)
        self.assertEqual(self.visita.superata_motivo, "")
        self.assertIn(self.visita.pk, ultime_visite_correnti_ids())
        self.assertTrue(AuditLog.objects.filter(
            azione="VISITA_MEDICA_RIPRISTINATA", oggetto_id=str(self.visita.pk)).exists())

    def test_get_non_ammesso(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_scheda_mostra_segna_poi_ripristina(self):
        from django.urls import reverse
        scheda = reverse("anagrafica:visita_medica_dettaglio", args=[self.visita.pk])
        self.assertContains(self.client.get(scheda), "Segna come superata")
        self.client.post(self.url, {"motivo": "cambio periodicità"})
        resp = self.client.get(scheda)
        self.assertContains(resp, "Ripristina nello scadenziario")
        self.assertContains(resp, "cambio periodicità")


class FamigliaVisitaMedicaMigrationTests(TestCase):
    def test_regex_solo_visita_medica_periodica(self):
        import importlib
        mod = importlib.import_module("anagrafica.migrations.0127_visitamedica_superata_e_famiglia")
        ok = ["Visita Medica Annuale", "Visita medica (quinquennale)", "VISITA MEDICA", "Visita Medica Biennale"]
        ko = ["Visita Medica Preassuntiva", "Visita Oculistica Terminalisti (biennale)", "Audiometria"]
        for nome in ok:
            self.assertTrue(mod._VISITA_MEDICA_PERIODICA.match(mod._normalizza(nome)), nome)
        for nome in ko:
            self.assertFalse(mod._VISITA_MEDICA_PERIODICA.match(mod._normalizza(nome)), nome)


class DashboardScadenzeConfermateTests(TestCase):
    """Dopo la registrazione di una nuova visita la vecchia scadenza è
    "confermata": non deve più comparire come scaduta nella dashboard."""

    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su-visite-dash", email="su-visite-dash@test.local", password="x"
        )
        self.tipo = TipoVisitaMedica.objects.create(nome="Periodica coerenza", durata_mesi=12)
        self.oggi = timezone.localdate()

    def _dashboard_body(self) -> str:
        from .views import visite_mediche_dashboard
        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/")
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        resp = visite_mediche_dashboard(request)
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode("utf-8", errors="ignore")

    def test_scadenza_superata_sparisce_dopo_nuova_visita(self):
        # Visita del 10-03-2024 → scadenza 10-03-2025 (passata).
        VisitaMedica.objects.create(
            legacy_anagrafica_id=70, tipo=self.tipo,
            data_svolgimento=date(2024, 3, 10),
        )
        body = self._dashboard_body()
        # Da sola è la visita corrente: la scadenza vecchia compare sia nella
        # tabella "scadute o in scadenza" sia nel log "ultime registrazioni".
        self.assertGreaterEqual(body.count("10-03-2025"), 2)

        # Rinnovo: la vecchia riga resta SOLO nel log "ultime registrazioni"
        # (storico delle registrazioni), non più tra scadute/KPI/per-tipo.
        VisitaMedica.objects.create(
            legacy_anagrafica_id=70, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=5),
        )
        body = self._dashboard_body()
        self.assertEqual(body.count("10-03-2025"), 1)

    def test_cessato_esce_dalle_scadute(self):
        VisitaMedica.objects.create(
            legacy_anagrafica_id=72, tipo=self.tipo, data_svolgimento=date(2024, 4, 11))
        self.assertGreaterEqual(self._dashboard_body().count("11-04-2025"), 2)
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=72, data_cessazione=self.oggi - timedelta(days=1))
        # Resta solo nel log "ultime registrazioni".
        self.assertEqual(self._dashboard_body().count("11-04-2025"), 1)


class DigestVisiteCorrentiTests(TestCase):
    def test_digest_esclude_righe_superate(self):
        from io import StringIO
        from django.core.management import call_command

        tipo = TipoVisitaMedica.objects.create(nome="Digest corrente", durata_mesi=12)
        oggi = timezone.localdate()
        # Riga vecchia: scadrebbe tra ~20 giorni (dentro la finestra 60gg)...
        VisitaMedica.objects.create(
            legacy_anagrafica_id=90, tipo=tipo,
            data_svolgimento=oggi - timedelta(days=345),
        )
        # ...ma è stata rinnovata ieri: la corrente scade tra ~1 anno.
        VisitaMedica.objects.create(
            legacy_anagrafica_id=90, tipo=tipo,
            data_svolgimento=oggi - timedelta(days=1),
        )
        out = StringIO()
        call_command("send_visite_mediche_digest", "--dry-run", stdout=out)
        self.assertIn("Nessuna visita medica in scadenza", out.getvalue())


class CandidatiSessioneTests(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.ruolo = RuoloOperativo.objects.create(nome="Verniciatore")
        self.tipo = TipoVisitaMedica.objects.create(nome="Vernici", durata_mesi=12)
        self.tipo.ruoli_operativi.add(self.ruolo)

    def _candidati(self, tipo=None):
        from .views import _build_candidati_sessione
        return _build_candidati_sessione(tipo or self.tipo, self.oggi)

    def _candidati_ids(self, tipo=None):
        return {c["legacy_id"] for c in self._candidati(tipo)}

    def test_mai_effettuata_proposta_per_ruolo(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=20, ruolo=self.ruolo)
        cand = self._candidati()
        self.assertEqual({c["legacy_id"] for c in cand}, {20})
        self.assertEqual(cand[0]["origine"], "ruolo")
        self.assertEqual(cand[0]["status"], "mai_effettuata")

    def test_cessato_escluso(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=21, ruolo=self.ruolo)
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=21,
            data_cessazione=self.oggi - timedelta(days=30),
        )
        self.assertEqual(self._candidati_ids(), set())

    def test_abilitato_processo_mod128_incluso(self):
        from .models_mpq import (
            AbilitazioneProcesso, ClienteQualificante, ProcessoQualificato,
        )
        cliente = ClienteQualificante.objects.create(nome="Cliente MPQ test")
        proc = ProcessoQualificato.objects.create(nome="Saldatura speciale", cliente=cliente)
        from .models_mpq import RequisitoPersona

        RequisitoPersona.objects.create(processo=proc, tipo=RequisitoPersona.TIPO_VISITA, tipo_visita=self.tipo)
        AbilitazioneProcesso.objects.create(legacy_anagrafica_id=22, processo=proc)
        cand = [c for c in self._candidati() if c["legacy_id"] == 22]
        self.assertEqual(len(cand), 1)
        self.assertEqual(cand[0]["origine"], "processo")

    def test_ruolo_configurato_senza_assegnatari_non_degrada_a_storico(self):
        # Il tipo HA un ruolo collegato ma nessuno lo possiede: chi ha solo
        # storico (senza ruolo) NON va proposto.
        VisitaMedica.objects.create(
            legacy_anagrafica_id=33, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=400),
        )
        self.assertEqual(self._candidati_ids(), set())

    def test_tipo_senza_vincoli_propone_solo_storico(self):
        tipo_libero = TipoVisitaMedica.objects.create(nome="Libera", durata_mesi=12)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=40, tipo=tipo_libero,
            data_svolgimento=self.oggi - timedelta(days=400),
        )
        cand = self._candidati(tipo_libero)
        self.assertEqual({c["legacy_id"] for c in cand}, {40})
        self.assertEqual(cand[0]["origine"], "storico")
        self.assertEqual(cand[0]["data_scadenza"], cand[0]["ultima_visita"].data_scadenza)

    def test_visita_senza_scadenza_non_riproposta(self):
        tipo0 = TipoVisitaMedica.objects.create(nome="Una tantum", durata_mesi=0)
        tipo0.ruoli_operativi.add(self.ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=50, ruolo=self.ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=50, tipo=tipo0,
            data_svolgimento=self.oggi - timedelta(days=1000),
        )
        self.assertEqual(self._candidati_ids(tipo0), set())

    def test_visita_valida_oltre_soglia_non_proposta(self):
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=51, ruolo=self.ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=51, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=10),
        )
        self.assertEqual(self._candidati_ids(), set())


class ApiCercaDipendenteTests(TestCase):
    def setUp(self):
        from .tests import _ensure_anagrafica_table
        _ensure_anagrafica_table()
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM anagrafica_dipendenti")
            cursor.execute(
                "INSERT INTO anagrafica_dipendenti (aliasusername, nome, cognome, attivo)"
                " VALUES (%s, %s, %s, %s)",
                ["m.verdi", "Marco", "Verdi", 1],
            )
            cursor.execute(
                "SELECT id FROM anagrafica_dipendenti WHERE aliasusername = %s",
                ["m.verdi"],
            )
            self.legacy_id = int(cursor.fetchone()[0])
        self.user_super = User.objects.create_superuser(
            username="su-api-visite", email="su-api-visite@test.local", password="x"
        )
        self.ruolo = RuoloOperativo.objects.create(nome="Carrellista")
        self.tipo = TipoVisitaMedica.objects.create(nome="Carrelli", durata_mesi=12)
        self.tipo.ruoli_operativi.add(self.ruolo)

    def _get(self, **params):
        from .views import visite_mediche_api_cerca_dipendente
        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/api/cerca-dipendente/", params)
        request.user = self.user_super
        resp = visite_mediche_api_cerca_dipendente(request)
        return json.loads(resp.content)

    def test_flag_pertinente_false_se_tipo_non_richiesto(self):
        data = self._get(q="verdi", tipo_id=str(self.tipo.pk))
        self.assertEqual(len(data["results"]), 1)
        self.assertFalse(data["results"][0]["pertinente"])

    def test_flag_pertinente_true_se_ruolo_collegato(self):
        DipendenteRuoloOperativo.objects.create(
            legacy_anagrafica_id=self.legacy_id, ruolo=self.ruolo,
        )
        data = self._get(q="verdi", tipo_id=str(self.tipo.pk))
        self.assertTrue(data["results"][0]["pertinente"])

    def test_tipo_senza_vincoli_sempre_pertinente(self):
        tipo_libero = TipoVisitaMedica.objects.create(nome="Libera api", durata_mesi=12)
        data = self._get(q="verdi", tipo_id=str(tipo_libero.pk))
        self.assertTrue(data["results"][0]["pertinente"])

    def test_cessato_escluso_dalla_ricerca(self):
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=self.legacy_id,
            data_cessazione=timezone.localdate() - timedelta(days=10),
        )
        data = self._get(q="verdi", tipo_id=str(self.tipo.pk))
        self.assertEqual(data["results"], [])


class VisitaSessioneModelTests(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.tipo = TipoVisitaMedica.objects.create(nome="Giornata VDT", durata_mesi=12)

    def test_crea_sessione_e_collega_visita(self):
        from .models import VisitaSessione
        sess = VisitaSessione.objects.create(
            data_svolgimento=self.oggi, medico_competente="Dr. Test",
        )
        v = VisitaMedica.objects.create(
            legacy_anagrafica_id=1, tipo=self.tipo,
            data_svolgimento=self.oggi, sessione=sess,
        )
        self.assertEqual(v.sessione_id, sess.pk)
        self.assertEqual(list(sess.visite.all()), [v])

    def test_elimina_sessione_conserva_visite(self):
        from .models import VisitaSessione
        sess = VisitaSessione.objects.create(
            data_svolgimento=self.oggi, medico_competente="Dr. Test",
        )
        v = VisitaMedica.objects.create(
            legacy_anagrafica_id=2, tipo=self.tipo,
            data_svolgimento=self.oggi, sessione=sess,
        )
        sess.delete()
        v.refresh_from_db()
        self.assertIsNone(v.sessione_id)  # SET_NULL: la visita resta


class CandidatiGiornataTests(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.ruolo = RuoloOperativo.objects.create(nome="Multi")
        self.tipo_a = TipoVisitaMedica.objects.create(nome="VDT", durata_mesi=12)
        self.tipo_b = TipoVisitaMedica.objects.create(nome="Rumore", durata_mesi=12)
        self.tipo_a.ruoli_operativi.add(self.ruolo)
        self.tipo_b.ruoli_operativi.add(self.ruolo)
        # legacy 30 ha il ruolo → entrambi i tipi dovuti (mai effettuati)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=30, ruolo=self.ruolo)

    def _giornata(self, tipo_id=None):
        from .views import _build_candidati_giornata
        return _build_candidati_giornata(self.oggi, tipo_id=tipo_id)

    def test_persona_con_due_tipi_dovuti_due_righe(self):
        righe = [r for r in self._giornata() if r["legacy_id"] == 30]
        self.assertEqual(len(righe), 2)
        self.assertEqual({r["tipo"].nome for r in righe}, {"VDT", "Rumore"})

    def test_filtro_tipo_id_limita_a_un_tipo(self):
        righe = self._giornata(tipo_id=self.tipo_a.pk)
        self.assertTrue(all(r["tipo"].pk == self.tipo_a.pk for r in righe))
        self.assertEqual({r["legacy_id"] for r in righe}, {30})

    def test_preselect_su_scaduta_e_in_scadenza(self):
        VisitaMedica.objects.create(
            legacy_anagrafica_id=30, tipo=self.tipo_a,
            data_svolgimento=self.oggi - timedelta(days=400),
        )
        riga_a = next(r for r in self._giornata(tipo_id=self.tipo_a.pk) if r["legacy_id"] == 30)
        self.assertEqual(riga_a["status"], "scaduta")
        self.assertTrue(riga_a["preselect"])

    def test_cessato_escluso(self):
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=30,
            data_cessazione=self.oggi - timedelta(days=10),
        )
        self.assertEqual(self._giornata(), [])


class SessioniHubTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su-hub", email="su-hub@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.ruolo = RuoloOperativo.objects.create(nome="HubR")
        self.tipo = TipoVisitaMedica.objects.create(nome="HubT", durata_mesi=12)
        self.tipo.ruoli_operativi.add(self.ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=77, ruolo=self.ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=77, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=400),  # scaduta
        )

    def test_hub_mostra_proposta_e_deeplink(self):
        from .views import visite_mediche_sessioni
        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/sessioni/")
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        resp = visite_mediche_sessioni(request)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn("HubT", body)
        self.assertIn(f"nuova-sessione/?tipo={self.tipo.pk}", body)


class SessioneDetailTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su-det", email="su-det@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.tipo = TipoVisitaMedica.objects.create(nome="DetT", durata_mesi=12)

    def _mk_sess(self):
        from .models import VisitaSessione
        sess = VisitaSessione.objects.create(data_svolgimento=self.oggi, medico_competente="Dr. Det")
        VisitaMedica.objects.create(
            legacy_anagrafica_id=88, tipo=self.tipo,
            data_svolgimento=self.oggi, sessione=sess,
        )
        return sess

    def test_dettaglio_render(self):
        from .views import visite_mediche_sessione_detail
        sess = self._mk_sess()
        rf = RequestFactory()
        request = rf.get(f"/anagrafica/visite-mediche/sessioni/{sess.pk}/")
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        resp = visite_mediche_sessione_detail(request, sess.pk)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Dr. Det", resp.content.decode())

    def test_aggiungi_partecipante_crea_visita_nella_sessione(self):
        from .tests_visite_robustezza import _crea_dipendenti
        from .views import visite_mediche_sessione_partecipante_add
        _crea_dipendenti(99)  # la visita nasce solo per un dipendente esistente
        sess = self._mk_sess()
        rf = RequestFactory()
        request = rf.post(
            f"/anagrafica/visite-mediche/sessioni/{sess.pk}/partecipante/aggiungi/",
            {"legacy_id": "99", "tipo_id": str(self.tipo.pk), "esito": "IDONEO"},
        )
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        resp = visite_mediche_sessione_partecipante_add(request, sess.pk)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(
            VisitaMedica.objects.filter(legacy_anagrafica_id=99, sessione=sess).exists()
        )

    def test_elimina_sessione_conserva_visite(self):
        from .views import visite_mediche_sessione_delete
        from .models import VisitaSessione
        sess = self._mk_sess()
        rf = RequestFactory()
        request = rf.post(f"/anagrafica/visite-mediche/sessioni/{sess.pk}/elimina/")
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        visite_mediche_sessione_delete(request, sess.pk)
        self.assertFalse(VisitaSessione.objects.filter(pk=sess.pk).exists())
        self.assertTrue(VisitaMedica.objects.filter(legacy_anagrafica_id=88).exists())


class GiornataPostTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su-giornata", email="su-giornata@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.ruolo = RuoloOperativo.objects.create(nome="MultiG")
        self.tipo_a = TipoVisitaMedica.objects.create(nome="VDT-G", durata_mesi=12)
        self.tipo_b = TipoVisitaMedica.objects.create(nome="Rumore-G", durata_mesi=12)
        self.tipo_a.ruoli_operativi.add(self.ruolo)
        self.tipo_b.ruoli_operativi.add(self.ruolo)
        from .tests_visite_robustezza import _crea_dipendenti
        _crea_dipendenti(41, 55, 66)  # la giornata registra solo dipendenti esistenti
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=41, ruolo=self.ruolo)

    def _post(self, data):
        from .views import visite_mediche_nuova_sessione
        rf = RequestFactory()
        request = rf.post("/anagrafica/visite-mediche/nuova-sessione/", data)
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        return visite_mediche_nuova_sessione(request)

    def test_giornata_crea_sessione_e_visite_di_tipi_misti(self):
        from .models import VisitaSessione
        a, b = self.tipo_a.pk, self.tipo_b.pk
        data = {
            "data_svolgimento": (self.oggi - timedelta(days=1)).isoformat(),
            "medico_competente": "Dr. Giornata", "luogo": "Infermeria",
            f"sel_41_{a}": "1", f"esito_41_{a}": "IDONEO",
            f"prescrizioni_41_{a}": "DPI", f"note_41_{a}": "",
            f"sel_41_{b}": "1", f"esito_41_{b}": "IDONEO",
            f"prescrizioni_41_{b}": "", f"note_41_{b}": "",
        }
        resp = self._post(data)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(VisitaSessione.objects.count(), 1)
        sess = VisitaSessione.objects.get()
        self.assertEqual(sess.medico_competente, "Dr. Giornata")
        self.assertEqual(sess.visite.count(), 2)
        self.assertEqual({v.tipo_id for v in sess.visite.all()}, {a, b})

    def test_data_futura_respinta_nessuna_sessione(self):
        from .models import VisitaSessione
        a = self.tipo_a.pk
        self._post({
            "data_svolgimento": (self.oggi + timedelta(days=3)).isoformat(),
            "medico_competente": "X",
            f"sel_41_{a}": "1", f"esito_41_{a}": "IDONEO",
        })
        self.assertEqual(VisitaSessione.objects.count(), 0)
        self.assertEqual(VisitaMedica.objects.count(), 0)

    def test_doppione_saltato(self):
        a = self.tipo_a.pk
        VisitaMedica.objects.create(
            legacy_anagrafica_id=41, tipo=self.tipo_a,
            data_svolgimento=self.oggi - timedelta(days=1),
        )
        self._post({
            "data_svolgimento": (self.oggi - timedelta(days=1)).isoformat(),
            "medico_competente": "X",
            f"sel_41_{a}": "1", f"esito_41_{a}": "IDONEO",
        })
        self.assertEqual(
            VisitaMedica.objects.filter(legacy_anagrafica_id=41, tipo=self.tipo_a).count(), 1
        )


class CandidatiHtmxTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su-htmx", email="su-htmx@test.local", password="x"
        )
        self.user_plain = User.objects.create_user(
            username="plain-htmx", email="plain-htmx@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.ruolo = RuoloOperativo.objects.create(nome="HtmxR")
        self.tipo = TipoVisitaMedica.objects.create(nome="HtmxT", durata_mesi=12)
        self.tipo.ruoli_operativi.add(self.ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=55, ruolo=self.ruolo)

    def _get(self, user, **params):
        from .views import visite_mediche_candidati
        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/candidati/", params)
        request.user = user
        request.session = SessionStore()
        return visite_mediche_candidati(request)

    def test_403_senza_permesso(self):
        from .models import AnagraficaVisiteMedichePermission
        perm = AnagraficaVisiteMedichePermission.get_instance()
        perm.accesso = AnagraficaVisiteMedichePermission.ACCESSO_ADMIN
        perm.save()
        resp = self._get(self.user_plain, tipo=str(self.tipo.pk))
        self.assertEqual(resp.status_code, 403)

    def test_rende_righe_per_tipo(self):
        resp = self._get(self.user_super, tipo=str(self.tipo.pk))
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn(f'name="sel_55_{self.tipo.pk}"', body)
        self.assertIn("HtmxT", body)


class GiornataRenderTests(TestCase):
    def setUp(self):
        self.user_super = User.objects.create_superuser(
            username="su-grender", email="su-grender@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.ruolo = RuoloOperativo.objects.create(nome="GRR")
        self.tipo = TipoVisitaMedica.objects.create(nome="GRT", durata_mesi=12)
        self.tipo.ruoli_operativi.add(self.ruolo)
        DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=66, ruolo=self.ruolo)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=66, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=400),
        )

    def _get(self, **params):
        from .views import visite_mediche_nuova_sessione
        rf = RequestFactory()
        request = rf.get("/anagrafica/visite-mediche/nuova-sessione/", params)
        request.user = self.user_super
        request.session = SessionStore()
        request._messages = FallbackStorage(request)
        return visite_mediche_nuova_sessione(request)

    def test_pagina_ha_form_multipart_e_htmx(self):
        resp = self._get()
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn('enctype="multipart/form-data"', body)
        self.assertIn("visite-mediche/candidati", body)
        self.assertIn("Giornata visite", body)

    def test_deeplink_tipo_rende_candidati_server_side(self):
        resp = self._get(tipo=str(self.tipo.pk))
        body = resp.content.decode()
        self.assertIn(f'name="sel_66_{self.tipo.pk}"', body)

    def test_filtro_tipo_usa_param_letto_dalla_view(self):
        # Bug 1.1: il select "Filtra per tipo" inviava name="_tipo_filtro" ma la
        # view `visite_mediche_candidati` legge ?tipo → cambiando tipo la lista
        # non si riaggiornava mai. Il name del filtro deve combaciare col param
        # consumato dall'endpoint HTMX (tipo).
        resp = self._get()
        body = resp.content.decode()
        self.assertIn('name="tipo"', body)
        self.assertNotIn("_tipo_filtro", body)


class ScadenzarioRinnovoVisiteTests(TestCase):
    def setUp(self):
        from .tests import _ensure_anagrafica_table
        _ensure_anagrafica_table()
        self.user_super = User.objects.create_superuser(
            username="su-scad-rin", email="su-scad-rin@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.tipo = TipoVisitaMedica.objects.create(nome="ScadRinT", durata_mesi=12)
        VisitaMedica.objects.create(
            legacy_anagrafica_id=111, tipo=self.tipo,
            data_svolgimento=self.oggi - timedelta(days=400),  # scaduta
        )

    def test_voce_visita_porta_tipo_id(self):
        from .views import _build_scadenzario_voci
        from django.test import RequestFactory
        rf = RequestFactory()
        request = rf.get("/anagrafica/scadenzario/")
        request.user = self.user_super
        voci = _build_scadenzario_voci(request, filtro_tipo="visita", filtro_stato="", filtro_reparto="")
        vis = [v for v in voci if v["kind"] == "visita"]
        self.assertTrue(vis)
        self.assertEqual(vis[0]["tipo_id"], self.tipo.pk)

    def test_gruppo_visita_ha_pulsante_rinnovo(self):
        from django.urls import reverse
        self.client.force_login(self.user_super)
        resp = self.client.get(reverse("anagrafica:scadenzario"), {"tipo": "visita"})
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn(f"nuova-sessione/?tipo={self.tipo.pk}", body)


class ScadenzarioCessatiTests(TestCase):
    """Bug 1.3: gli ex dipendenti (cessati) NON devono comparire nello scadenzario,
    in NESSUNA sorgente (qualifiche, visite, formazione). Prima del fix il filtro
    cessati era applicato solo al ramo contratti."""

    def setUp(self):
        from .tests import _ensure_anagrafica_table
        _ensure_anagrafica_table()
        self.user_super = User.objects.create_superuser(
            username="su-cess", email="su-cess@test.local", password="x"
        )
        self.oggi = timezone.localdate()
        self.soon = self.oggi + timedelta(days=20)
        # 910 = cessato, 911 = attivo (controllo anti sovra-esclusione)
        DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=910, data_cessazione=self.oggi - timedelta(days=5),
        )

    def _voci_ids(self):
        from .views import _build_scadenzario_voci
        request = RequestFactory().get("/anagrafica/scadenzario/")
        request.user = self.user_super
        voci = _build_scadenzario_voci(request)
        return {(v["kind"], v["legacy_id"]) for v in voci}

    def test_cessato_escluso_da_qualifiche_visite_formazione(self):
        from .models import DipendenteQualifica, TipoQualifica
        from .models_formazione import TrainingCourse, TrainingDeadline, TrainingPlan
        tipo_q = TipoQualifica.objects.create(nome="Q-cess")
        tipo_v = TipoVisitaMedica.objects.create(nome="V-cess", durata_mesi=12)
        plan = TrainingPlan.objects.create(codice="P-CESS", nome="Piano cess")
        corso = TrainingCourse.objects.create(
            piano=plan, codice="C-CESS", titolo="Corso cess", durata_ore_teorica=1,
        )
        for lid in (910, 911):
            DipendenteQualifica.objects.create(
                legacy_anagrafica_id=lid, tipo=tipo_q, data_scadenza=self.soon,
            )
            VisitaMedica.objects.create(
                legacy_anagrafica_id=lid, tipo=tipo_v,
                data_svolgimento=self.soon - timedelta(days=365),
            )
            TrainingDeadline.objects.create(
                corso=corso, legacy_anagrafica_id=lid,
                data_scadenza=self.soon, is_required=True,
            )
        # Qui conta solo il filtro cessati: la regola «qualifica da seguire» (ruolo/mansione che la
        # richiede, 14/12/2026) è provata in tests_regola_unica_formazione.
        from unittest import mock
        with mock.patch("anagrafica.services.requisiti.qualifica_da_seguire",
                        return_value=lambda _lid, _tipo: True):
            ids = self._voci_ids()
        # Il cessato 910 non deve comparire in nessuna sorgente.
        self.assertNotIn(("qualifica", 910), ids)
        self.assertNotIn(("visita", 910), ids)
        self.assertNotIn(("formazione", 910), ids)
        # Il dipendente attivo 911 deve invece comparire (nessuna sovra-esclusione).
        self.assertIn(("qualifica", 911), ids)
        self.assertIn(("visita", 911), ids)
        self.assertIn(("formazione", 911), ids)


class DashboardLinkHubTests(TestCase):
    def test_dashboard_linka_hub_sessioni(self):
        from django.urls import reverse
        user = User.objects.create_superuser(username="su-lnk", email="su-lnk@test.local", password="x")
        self.client.force_login(user)
        resp = self.client.get(reverse("anagrafica:visite_mediche_dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("visite-mediche/sessioni/", resp.content.decode())
