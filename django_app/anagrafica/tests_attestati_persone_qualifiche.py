"""Attestati da cartella: persone non riconosciute e proposte; qualifiche doppie (dati sintetici)."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from anagrafica.models import (
    AttestatiCartellaLotto,
    AttestatiCartellaRiga,
    DipendenteAnagraficaAziendale,
    DipendenteQualifica,
    TipoQualifica,
)
from anagrafica.models_formazione import TrainingEmployeeRecord, TrainingSnapshot
from anagrafica.services import attestati_cartella as svc
from anagrafica.services import qualifiche_doppie
from anagrafica.tests_attestati_cartella import _Base, _patch_anagrafica

R = AttestatiCartellaRiga


class NomeDalFileTests(SimpleTestCase):
    def test_nome_letto(self):
        self.assertEqual(svc.nome_dal_file("_Antincendio/2019/ROSSINI MARIO 12.03.2019 attestato.pdf"), "ROSSINI MARIO")
        self.assertEqual(svc.nome_dal_file("Preposto/Attestato preposto - VERDONI ANNA_8 ore.pdf"), "VERDONI ANNA")
        self.assertEqual(svc.nome_dal_file("RSPP/Mod B/M01 - Modulo A.pdf"), "")
        self.assertEqual(svc.nome_dal_file("_Primo Soccorso/BIANCHETTI.pdf"), "")


class PersoneEPropostaTests(_Base):
    def _lotto(self, percorsi):
        lotto = AttestatiCartellaLotto.objects.create(cartella=str(self.root), stato=AttestatiCartellaLotto.DA_VERIFICARE,
                                                      totale_file=len(percorsi), file_letti=len(percorsi))
        for p, extra in percorsi:
            R.objects.create(lotto=lotto, percorso=p, sha256=p[:60].ljust(64, "x"), tipo_documento=R.ATTESTATO,
                             sottocartella=p.split("/")[0], esito=R.INCERTO, **extra)
        return lotto

    def test_gruppi_per_nome_e_per_cartella(self):
        lotto = self._lotto([
            ("_Antincendio/ROSSINI MARIO 2018.pdf", {"anno": 2018}),
            ("_Primo Soccorso/ROSSINI MARIO_2019.pdf", {"anno": 2019}),
            ("RSPP/Mod B/M01 - Modulo A.pdf", {}),
            ("RSPP/Mod B/M02 - Modulo B.pdf", {}),
            ("_Antincendio/ESEMPIO X.pdf", {"motivo_persona": "2 persone possibili"}),  # ha candidati: non qui
        ])
        gruppi = svc.persone_non_riconosciute(lotto)
        self.assertEqual([(g["nome"], g["n"]) for g in gruppi], [("ROSSINI MARIO", 2), ("", 2)])
        self.assertEqual((gruppi[0]["cognome"], gruppi[0]["nome_proprio"]), ("ROSSINI", "MARIO"))
        self.assertEqual(gruppi[1]["cartella"], "RSPP/Mod B")

    def test_proposte_persona_e_data(self):
        lotto = self._lotto([
            ("_Antincendio/ESEMPIO GIOVANNI 2019.pdf", {"anno": 2019, "corso": self.antincendio}),
            ("_Antincendio/SINTETCA ANNA.pdf", {}),
        ])
        TrainingEmployeeRecord.objects.create(corso=self.antincendio, legacy_anagrafica_id=703,
                                              data_completamento=date(2019, 3, 5), idoneo=True)
        with _patch_anagrafica():
            an = svc.Anagrafica()
        giovanni, anna = lotto.righe.order_by("percorso")
        self.assertEqual([(p["id"], p["motivo"]) for p in svc.proposte_persona(giovanni, an)],
                         [(702, "stesso cognome nel nome del file")])
        self.assertEqual([p["id"] for p in svc.proposte_persona(anna, an)], [701])  # cognome simile
        self.assertEqual(svc.proposte_data(giovanni), [{"data": date(2019, 3, 5), "n": 1}])
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        with _patch_anagrafica():
            r = self.client.get(url)
        self.assertContains(r, "È ESEMPIO MARCO?")
        self.assertContains(r, "Il 05/03/2019?")
        self.assertContains(r, "Persone non riconosciute")

    def test_gruppo_esterno_dipendente_ex(self):
        lotto = self._lotto([
            ("RSPP/M01 - Modulo A.pdf", {}),
            ("_Antincendio/ROSSINI MARIO 10.10.2018.pdf", {"data_completamento": date(2018, 10, 10), "corso": self.antincendio}),
            ("_Antincendio/VERDONI ANNA 01.02.2017.pdf", {"data_completamento": date(2017, 2, 1), "corso": self.antincendio}),
        ])
        rspp, rossini, verdoni = (lotto.righe.get(percorso__startswith=x) for x in ("RSPP", "_Antincendio/ROSSINI", "_Antincendio/VERDONI"))
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        with _patch_anagrafica():
            self.client.post(url, {"azione": "persona_gruppo", "scelta": "esterno", "gruppo_righe": [rspp.pk]})
            self.client.post(url, {"azione": "persona_gruppo", "scelta": "dipendente", "gruppo_righe": [verdoni.pk],
                                   "dipendente": "ESEMPIO MARCO · #702"})
            # Stesso nome di chi è già in anagrafica: rifiutato
            r = self.client.post(url, {"azione": "persona_gruppo", "scelta": "ex", "gruppo_righe": [rossini.pk],
                                       "cognome": "Sintetica", "nome": "Anna", "data_cessazione": "2020-01-31"}, follow=True)
            self.assertContains(r, "c&#x27;è già")
            with patch("core.legacy_anagrafica.upsert_anagrafica_dipendente", return_value={"id": 950}) as up:
                self.client.post(url, {"azione": "persona_gruppo", "scelta": "ex", "gruppo_righe": [rossini.pk],
                                       "cognome": "Rossini", "nome": "Mario", "data_cessazione": "2020-01-31"})
        self.assertFalse(up.call_args.kwargs["attivo"])
        rspp.refresh_from_db(); verdoni.refresh_from_db(); rossini.refresh_from_db()
        self.assertEqual(rspp.esito, R.ESCLUSO)
        self.assertEqual((verdoni.legacy_anagrafica_id, verdoni.esito), (702, R.CREA))
        self.assertEqual((rossini.legacy_anagrafica_id, rossini.esito), (950, R.CREA))
        self.assertIn("(cessato)", rossini.persona_nome)
        self.assertEqual(DipendenteAnagraficaAziendale.objects.get(legacy_anagrafica_id=950).data_cessazione,
                         date(2020, 1, 31))


class QualificheDoppieTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model

        self.user = get_user_model().objects.create_superuser("qd_admin", "qd@example.invalid", "x")
        self.tipo = TipoQualifica.objects.create(nome="Carrellista prova", categoria=TipoQualifica.CAT_SICUREZZA)

    def test_unisce_le_copie_e_lascia_le_date_diverse(self):
        d = date(2022, 5, 4)
        a = DipendenteQualifica.objects.create(legacy_anagrafica_id=801, tipo=self.tipo, data_conseguimento=d)
        b = DipendenteQualifica.objects.create(legacy_anagrafica_id=801, tipo=self.tipo, data_conseguimento=d,
                                               numero="N-12", ente="Ente prova", note="seconda")
        DipendenteQualifica.objects.create(legacy_anagrafica_id=802, tipo=self.tipo, data_conseguimento=date(2020, 1, 1))
        DipendenteQualifica.objects.create(legacy_anagrafica_id=802, tipo=self.tipo, data_conseguimento=date(2023, 1, 1))
        s = qualifiche_doppie.situazione()
        self.assertEqual((s["copie"], [g["legacy_id"] for g in s["da_controllare"]]), (1, [802]))

        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        r = self.client.get(url)
        self.assertContains(r, "Qualifiche doppie")
        self.assertContains(r, "Unisci 1 copia")
        self.client.post(url, {"azione": "unisci_qualifiche"})
        rimaste = list(DipendenteQualifica.objects.filter(legacy_anagrafica_id=801))
        self.assertEqual(len(rimaste), 1)
        q = rimaste[0]
        self.assertEqual(q.pk, b.pk)  # la più completa (numero, ente)
        self.assertEqual((q.numero, q.ente), ("N-12", "Ente prova"))
        self.assertFalse(DipendenteQualifica.objects.filter(pk=a.pk).exists())
        self.assertEqual(DipendenteQualifica.objects.filter(legacy_anagrafica_id=802).count(), 2)
        self.assertTrue(TrainingSnapshot.objects.filter(tipo=qualifiche_doppie.TIPO_FOTO, n_righe=2).exists())
        self.assertEqual(qualifiche_doppie.situazione()["copie"], 0)

        # Ripristino di quel gruppo dalla pagina: la copia tolta torna com'era.
        foto = TrainingSnapshot.objects.get(tipo=qualifiche_doppie.TIPO_FOTO)
        r = self.client.get(url)
        self.assertContains(r, "Foto dei dati")
        self.client.post(url, {"azione": "foto_ripristina", "foto": foto.pk})
        self.assertTrue(DipendenteQualifica.objects.filter(pk=a.pk).exists())
        q.refresh_from_db()
        self.assertEqual(q.note, "seconda")


class NuovoCorsoTitoloTests(TestCase):
    def test_titolo_precompilato(self):
        from django.contrib.auth import get_user_model

        self.client.force_login(get_user_model().objects.create_superuser("nc_admin", "nc@example.invalid", "x"))
        r = self.client.get(reverse("anagrafica:formazione_corso_create") + "?titolo=Dirigenti")
        self.assertContains(r, 'value="Dirigenti"')



class PrimaAssunzioneTests(TestCase):
    """Integrità dati: completamenti con data precedente all'ingresso in azienda."""

    def setUp(self):
        from django.contrib.auth import get_user_model

        from anagrafica.models import DipendenteAnagraficaAziendale
        from anagrafica.models_formazione import TrainingCourse, TrainingPlan

        self.user = get_user_model().objects.create_superuser("pa_admin", "pa@example.invalid", "x")
        piano = TrainingPlan.objects.create(nome="P", codice="P-PA", categoria="CONSIGLIATA", stato="ATTIVO", is_active=True)
        self.corso = TrainingCourse.objects.create(piano=piano, codice="PA1", titolo="Corso prova", durata_ore_teorica=4,
                                                   stato="ATTIVO", is_active=True)
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=901, data_prima_assunzione=date(2022, 3, 1),
                                                     data_assunzione_ultima=date(2024, 1, 1))

    def _rec(self, d):
        from anagrafica.models_formazione import TrainingEmployeeRecord

        return TrainingEmployeeRecord.objects.create(corso=self.corso, legacy_anagrafica_id=901, data_completamento=d,
                                                     ore_frequentate=4, idoneo=True)

    def test_segnala_conferma_e_annulla(self):
        from anagrafica.models_formazione import TrainingEmployeeRecord
        from anagrafica.services import formazione_integrita as fi

        prima = self._rec(date(2021, 5, 4))
        sbagliato = self._rec(date(2020, 1, 10))
        self._rec(date(2023, 1, 1))  # dopo la prima assunzione: va bene anche se prima dell'ultima
        g = fi.record_prima_assunzione()
        self.assertEqual([(x["legacy_id"], x["n"], x["ingresso"]) for x in g], [(901, 2, date(2022, 3, 1))])

        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        self.assertContains(self.client.get(url), "Completamenti prima dell")
        self.client.post(url, {"azione": "prima_ok", "record_id": [prima.pk], "motivo": "ASR dal datore precedente"})
        prima.refresh_from_db()
        self.assertIsNotNone(prima.prima_assunzione_ok_il)
        self.assertIn("ASR dal datore precedente", prima.note)
        self.client.post(url, {"azione": "prima_annulla", "record_id": [sbagliato.pk], "motivo": "Data sbagliata"})
        self.assertIsNotNone(TrainingEmployeeRecord.tutti.get(pk=sbagliato.pk).annullato_il)
        self.assertEqual(fi.record_prima_assunzione(), [])
