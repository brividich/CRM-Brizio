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
        # Anteprima riga per riga: dice prima cosa farà «Unisci» (stessa regola dell'esecuzione).
        (g,) = s["gruppi_copie"]
        self.assertEqual((g["legacy_id"], g["n_copie"], g["tolte"]), (801, 2, 1))
        self.assertEqual(g["resta_perche"], "ha il numero")
        self.assertEqual(g["riceve"], [])  # la copia tolta non ha dati in più
        self.assertIn("n. N-12", g["dopo"])
        self.assertEqual(sum(x["tolte"] for x in s["gruppi_copie"]), s["copie"])

        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_integrita")
        r = self.client.get(url)
        self.assertContains(r, "Qualifiche doppie")
        self.assertContains(r, "Un esempio")
        self.assertContains(r, "cosa fa «Unisci», riga per riga")
        self.assertContains(r, "la riga 1: ha il numero")
        self.assertNotContains(r, 'id="foto"')  # nessuna foto prima della prima unione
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
        # Il riquadro «Foto dei dati» c'è anche senza completamenti con data futura.
        self.assertContains(r, 'id="foto"')
        self.client.post(url, {"azione": "foto_ripristina", "foto": foto.pk})
        self.assertTrue(DipendenteQualifica.objects.filter(pk=a.pk).exists())
        q.refresh_from_db()
        self.assertEqual(q.note, "seconda")

    def test_anteprima_dice_cosa_passa_dalla_copia_e_coincide_con_l_esecuzione(self):
        d = date(2024, 3, 12)
        a = DipendenteQualifica.objects.create(legacy_anagrafica_id=803, tipo=self.tipo, data_conseguimento=d,
                                               verificata=True)
        DipendenteQualifica.objects.create(legacy_anagrafica_id=803, tipo=self.tipo, data_conseguimento=d,
                                           numero="ATT-118", ente="Ente Esempio", data_scadenza=date(2029, 3, 12))
        (g,) = qualifiche_doppie.situazione()["gruppi_copie"]
        self.assertEqual(g["resta_perche"], "è già verificata")
        self.assertEqual(g["riceve"], ["numero", "ente", "scadenza 12/03/2029"])
        # L'anteprima non scrive niente.
        a.refresh_from_db()
        self.assertEqual((a.numero, a.ente, a.data_scadenza), ("", "", None))
        qualifiche_doppie.unisci(user=self.user)
        (q,) = DipendenteQualifica.objects.filter(legacy_anagrafica_id=803)
        self.assertEqual((q.pk, q.numero, q.ente, q.data_scadenza, q.verificata),
                         (a.pk, "ATT-118", "Ente Esempio", date(2029, 3, 12), True))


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

    # ── Perché succede: una causa per persona, spiegata in pagina ─────────────
    def _persona(self, lid, *, prima=None, ultima=None, nascita=None):
        from anagrafica.models import DipendenteAnagraficaAziendale, DipendenteAnagraficaCivile

        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=lid, data_prima_assunzione=prima,
                                                     data_assunzione_ultima=ultima)
        if nascita:
            DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=lid, data_nascita=nascita)

    def _rec_di(self, lid, d, sessione=None):
        from anagrafica.models_formazione import TrainingEmployeeRecord

        return TrainingEmployeeRecord.objects.create(corso=self.corso, sessione=sessione, legacy_anagrafica_id=lid,
                                                     data_completamento=d, ore_frequentate=4, idoneo=True)

    def test_lo_storico_contratti_sposta_indietro_l_ingresso(self):
        """Somministrazione o tempo determinato prima dell'assunzione: il corso fatto allora non è un errore."""
        from anagrafica.models import StoricoContratto
        from anagrafica.services import formazione_integrita as fi

        self._persona(902, ultima=date(2023, 6, 1))
        self._rec_di(902, date(2022, 9, 15))
        self.assertEqual([g["causa"] for g in fi.record_prima_assunzione()], ["senza_prima"])
        StoricoContratto.objects.create(legacy_anagrafica_id=902, data_inizio=date(2022, 9, 1),
                                        data_fine=date(2023, 5, 31), tipologia_contratto="SOMMINISTRAZIONE")
        dati = fi.ingressi([902])[902]
        self.assertEqual((dati["data"], dati["fonte"], dati["certa"]),
                         (date(2022, 9, 1), "primo contratto dello storico", True))
        self.assertEqual(fi.date_ingresso([902]), {902: date(2022, 9, 1)})
        self.assertEqual(fi.record_prima_assunzione(), [])

    def test_storico_contratti_per_codice_fiscale(self):
        from anagrafica.models import DipendenteAnagraficaCivile, StoricoContratto
        from anagrafica.services import formazione_integrita as fi

        self._persona(903, ultima=date(2024, 2, 1))
        DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=903, codice_fiscale="tstcfx80a01h501x")
        StoricoContratto.objects.create(tax_code="TSTCFX80A01H501X", data_inizio=date(2021, 4, 1))
        self.assertEqual(fi.ingressi([903])[903]["data"], date(2021, 4, 1))

    def test_una_causa_per_persona_e_riepilogo(self):
        from anagrafica.models_formazione import TrainingSession
        from anagrafica.services import formazione_integrita as fi

        edizione = TrainingSession.objects.create(corso=self.corso, codice_sessione="PA1-ED1",
                                                  data_inizio=date(2019, 5, 6), data_fine=date(2019, 5, 6))
        # 901 (setUp): prima assunzione 2022, corso senza edizione → fatto altrove.
        self._rec(date(2021, 5, 4))
        # 904: solo l'assunzione corrente → manca la prima assunzione.
        self._persona(904, ultima=date(2023, 1, 9))
        self._rec_di(904, date(2019, 5, 6), edizione)
        # 905: prima assunzione presente, edizione interna precedente.
        self._persona(905, prima=date(2020, 3, 2), nascita=date(1985, 7, 1))
        self._rec_di(905, date(2019, 5, 6), edizione)
        # 906: alla data del corso aveva 9 anni → persona o data sbagliata (vince sulle altre cause).
        self._persona(906, ultima=date(2024, 9, 2), nascita=date(2003, 2, 10))
        self._rec_di(906, date(2012, 6, 1), edizione)
        self._rec_di(906, date(2022, 6, 1))

        gruppi = {g["legacy_id"]: g for g in fi.record_prima_assunzione()}
        self.assertEqual({lid: g["causa"] for lid, g in gruppi.items()},
                         {901: "altrove", 904: "senza_prima", 905: "interne", 906: "eta"})
        self.assertEqual(gruppi[906]["eta_minima"], 9)
        self.assertFalse(gruppi[904]["ingresso_certo"])
        self.assertEqual(gruppi[904]["ingresso_fonte"], "assunzione corrente")
        riepilogo = fi.cause_prima_assunzione(list(gruppi.values()))
        self.assertEqual([(c["chiave"], c["persone"], c["righe"]) for c in riepilogo],
                         [("eta", 1, 2), ("senza_prima", 1, 1), ("interne", 1, 1), ("altrove", 1, 1)])
        self.assertEqual(sum(c["persone"] for c in riepilogo), len(gruppi))

        self.client.force_login(self.user)
        r = self.client.get(reverse("anagrafica:formazione_integrita"))
        self.assertContains(r, "Perché succede")
        self.assertContains(r, "Manca la prima assunzione")
        self.assertContains(r, "Persona o data sbagliata")
        self.assertContains(r, "aveva 9 anni")
        self.assertContains(r, "assunzione corrente")
