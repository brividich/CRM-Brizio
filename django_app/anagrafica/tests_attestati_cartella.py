"""«Attestati da cartella»: lettura in blocco, proposta, caricamento (dati sintetici)."""
from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from anagrafica.models import (
    AttestatiCartellaLotto,
    AttestatiCartellaRegola,
    AttestatiCartellaRiga,
    DipendenteAnagraficaAziendale,
)
from anagrafica.models_formazione import TrainingCertificate, TrainingCourse, TrainingEmployeeRecord, TrainingPlan
from anagrafica.services import attestati_cartella as svc
from core.test_lettura_documenti import pdf_con_testo

RIGHE_DIP = [
    {"id": 701, "nome": "Anna", "cognome": "Sintetica", "reparto": "OFFICINA"},
    {"id": 702, "nome": "Marco", "cognome": "Esempio", "reparto": "MAGAZZINO"},
    {"id": 703, "nome": "Luca", "cognome": "Prova", "reparto": "UFFICIO"},
]
R = AttestatiCartellaRiga


def _patch_anagrafica():
    return patch("core.legacy_anagrafica.fetch_anagrafica_rows", return_value=RIGHE_DIP)


class CartellaCorsoTests(SimpleTestCase):
    def test_cartella_che_non_torna_col_corso(self):
        self.assertIn("antincendio", svc.cartella_non_torna("_Antincendio/2023/ROSSI.pdf", "Aggiustaggio"))
        self.assertIn("rspp", svc.cartella_non_torna("RSPP/2022/attestato.pdf", "CQI"))
        self.assertEqual(svc.cartella_non_torna("_Antincendio/2023/ROSSI.pdf", "Addetto antincendio rischio medio"), "")
        self.assertEqual(svc.cartella_non_torna("Preposto/ROSSI.pdf", "Refresh Formazione PREPOSTI Sicurezza"), "")
        self.assertEqual(svc.cartella_non_torna("Varie/ROSSI.pdf", "Aggiustaggio"), "")  # cartella senza tema
        self.assertEqual(svc.cartella_non_torna("ROSSI antincendio.pdf", "Aggiustaggio"), "")  # solo il nome file
        self.assertIn("piattaform", svc.cartella_non_torna("_Piattaforma Aerea_PLE/x.pdf",
                                                          "La Qualifica Fornitori: completa"))  # «ple» non è «completa»
        self.assertEqual(svc.cartella_non_torna("_Piattaforma Aerea_PLE/x.pdf", "Addetto PLE"), "")
        self.assertIn("pes", svc.cartella_non_torna("_PES_PEI/x.pdf", "Reporting di sostenibilità ESRS"))
        self.assertIn("dpi", svc.cartella_non_torna("_ DPI III° Categoria/Attestati/x.pdf",
                                                    "Processo Critico in caso di Lavorazioni Meccaniche"))


class PercorsiTests(SimpleTestCase):
    def test_tipo_documento(self):
        self.assertEqual(svc.tipo_documento("_Antincendio/Attestati/SINTETICA ANNA_2024_8h.pdf"), R.ATTESTATO)
        self.assertEqual(svc.tipo_documento("_Antincendio/Nomine/21.06.2024 Nomina.pdf"), R.NOMINA)
        self.assertEqual(svc.tipo_documento("Preposto/Registri_Test/2024_Registro.pdf"), R.REGISTRO)
        self.assertEqual(svc.tipo_documento("Dirigenti/Test/TestVerifica_ANNA_2025.pdf"), R.REGISTRO)
        self.assertEqual(svc.tipo_documento("BLSD/Corso 08-03-2024/Anna SINTETICA.jpg"), R.ATTESTATO)
        self.assertEqual(svc.tipo_documento("RSPP/Contratto incarico.pdf"), R.ALTRO)

    def test_storico_e_sottocartella(self):
        self.assertTrue(svc.storico("_Antincendio/Attestati/EX/Rossi_1998.pdf"))
        self.assertFalse(svc.storico("_Antincendio/Attestati/Rossi_2024.pdf"))
        self.assertEqual(svc.sottocartella("_Antincendio/Attestati/x.pdf"), "_Antincendio")
        self.assertEqual(svc.sottocartella("_Sicurezza Lavoratori/2_Corso Aggiornamento/Attestati/x.pdf"),
                         "_Sicurezza Lavoratori/2_Corso Aggiornamento")
        self.assertTrue(svc.escluso("ASPP/Modulo A/Dispense Modulo A/lezione.pdf"))

    def test_date_anno_ore_dal_percorso(self):
        self.assertEqual(svc.data_dal_percorso("_Antincendio/PRATICA 18_09_2025/DANESI.pdf"), date(2025, 9, 18))
        self.assertEqual(svc.data_dal_percorso("_Primo Soccorso/2025.01.09-ALBARELLA INTEGRAZIONE.pdf"), date(2025, 1, 9))
        self.assertIsNone(svc.data_dal_percorso("Preposto/Attestati/ROSSI MARIO_2023_6h.pdf"))
        self.assertEqual(svc.anno_dal_percorso("Preposto/Attestati/ROSSI MARIO_2023_6h.pdf"), 2023)
        self.assertEqual(svc.anno_dal_percorso("RSPP/Attestati/2019_40h/Agg.pdf"), 2019)
        self.assertEqual(str(svc.ore_dal_nome("ROSSI MARIO_2023_6h.pdf")), "6")
        self.assertIsNone(svc.ore_dal_nome("ROSSI MARIO_2023.pdf"))

    def test_data_dal_testo_salta_la_nascita(self):
        testo = "NATO IL 20/11/1994 A PONTEDERA CORSO SVOLTO IL 24/03/2026 E 25/03/2026"
        self.assertEqual(svc.data_dal_testo(testo, None), date(2026, 3, 25))
        self.assertEqual(svc.data_dal_testo(testo, 2026), date(2026, 3, 25))
        self.assertIsNone(svc.data_dal_testo(testo, 2019))

    def test_dentro_rifiuta_uscite(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNotNone(svc.dentro(root, "a/b.pdf"))
            self.assertIsNone(svc.dentro(root, "../fuori.pdf"))

    def test_cartella_ammessa(self):
        from anagrafica.views_attestati_cartella import cartella_ammessa

        self.assertTrue(cartella_ammessa(r"\\server\condivisione\corsi")[0])
        self.assertFalse(cartella_ammessa(r"C:\Windows")[0])
        self.assertFalse(cartella_ammessa(r"\\server\condivisione\..\altro")[0])
        self.assertFalse(cartella_ammessa("")[0])
        with override_settings(ATTESTATI_CARTELLE_CONSENTITE=[r"D:\Archivio"]):
            self.assertTrue(cartella_ammessa(r"D:\Archivio\Corsi")[0])
            self.assertFalse(cartella_ammessa(r"\\server\condivisione")[0])


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        piano = TrainingPlan.objects.create(codice="PLS", nome="Sicurezza")
        cls.antincendio = TrainingCourse.objects.create(
            piano=piano, codice="ANT", titolo="Addetto antincendio", durata_ore_teorica=8, validita_mesi=60, stato="ATTIVO")
        cls.preposto = TrainingCourse.objects.create(
            piano=piano, codice="PRE", titolo="Formazione Preposto", durata_ore_teorica=6, validita_mesi=24, stato="ATTIVO")
        AttestatiCartellaRegola.objects.create(testo="_Antincendio", corso=cls.antincendio)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.priv = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.priv.cleanup)
        self.root = Path(self.tmp.name)
        self.user = get_user_model().objects.create_superuser("ac_admin", "ac@example.invalid", "x")

    def _file(self, rel: str, righe: list[str]) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(pdf_con_testo(righe))

    def _leggi(self):
        lotto = AttestatiCartellaLotto.objects.create(cartella=str(self.root), creato_da=self.user)
        lotto.totale_file = svc.elenca(lotto)
        with _patch_anagrafica():
            while svc.leggi_blocco(lotto):
                pass
        return lotto


class LetturaCaricamentoTests(_Base):
    def test_giro_completo(self):
        self._file("_Antincendio/Attestati/SINTETICA ANNA_2024_8h.pdf",
                   ["Attestato corso antincendio", "Sintetica Anna nata il 01/01/1980", "svolto il 06/06/2024"])
        self._file("_Antincendio/Attestati/ESEMPIO MARCO_2023.pdf", ["Attestato", "senza data leggibile"])
        self._file("_Antincendio/Nomine/21.06.2024 Nomina.pdf", ["Nomina addetti"])
        self._file("_Antincendio/Materiale/slide corso.pdf", ["Slide"])
        self._file("Preposto/Attestati/PROVA LUCA_2024_6h.pdf", ["Formazione Preposto", "25/09/2024"])
        # Completamento già registrato (da Excel) per Marco nel 2023, senza attestato
        rec_marco = TrainingEmployeeRecord.objects.create(
            corso=self.antincendio, legacy_anagrafica_id=702, data_completamento=date(2023, 5, 10),
            ore_frequentate=8, idoneo=True)

        lotto = self._leggi()
        righe = {r.nome_file: r for r in lotto.righe.all()}
        self.assertEqual(lotto.totale_file, 5)

        anna = righe["SINTETICA ANNA_2024_8h.pdf"]
        self.assertEqual((anna.legacy_anagrafica_id, anna.corso_id, anna.data_completamento),
                         (701, self.antincendio.pk, date(2024, 6, 6)))
        self.assertEqual(anna.esito, R.CREA)
        self.assertEqual(str(anna.ore.normalize()), "8")

        marco = righe["ESEMPIO MARCO_2023.pdf"]
        self.assertEqual(marco.esito, R.COLLEGA)  # solo l'anno, ma c'è il completamento del 2023
        self.assertEqual(marco.record_id, rec_marco.pk)

        self.assertEqual(righe["21.06.2024 Nomina.pdf"].esito, R.ESCLUSO)
        self.assertEqual(righe["slide corso.pdf"].esito, R.ESCLUSO)

        luca = righe["PROVA LUCA_2024_6h.pdf"]
        self.assertEqual(luca.esito, R.INCERTO)  # nessuna regola per «Preposto»
        self.assertIn("Corso", luca.nota)

        # La regola nuova rivaluta senza rileggere i file
        AttestatiCartellaRegola.objects.create(testo="Preposto", corso=self.preposto)
        svc.rivaluta(lotto)
        luca.refresh_from_db()
        self.assertEqual((luca.esito, luca.data_completamento), (R.CREA, date(2024, 9, 25)))

        lotto.stato = AttestatiCartellaLotto.IN_CARICAMENTO
        lotto.save()
        with override_settings(ANAGRAFICA_PRIVATE_ROOT=self.priv.name), _patch_anagrafica():
            while svc.carica_blocco(lotto, self.user):
                pass

        rec_anna = TrainingEmployeeRecord.objects.get(corso=self.antincendio, legacy_anagrafica_id=701)
        self.assertEqual(rec_anna.data_completamento, date(2024, 6, 6))
        self.assertEqual(rec_anna.data_scadenza, date(2029, 6, 6))
        self.assertTrue(TrainingCertificate.objects.get(record=rec_anna).file_attestato_id)
        self.assertTrue(TrainingCertificate.objects.get(record=rec_marco).file_attestato_id)
        self.assertEqual(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=702).count(), 1)  # nessun doppione
        self.assertEqual(lotto.righe.filter(esito=R.CARICATO).count(), 3)

        # Una seconda lettura della stessa cartella non ricarica nulla
        lotto2 = self._leggi()
        esiti = set(lotto2.righe.filter(tipo_documento=R.ATTESTATO).values_list("esito", flat=True))
        self.assertEqual(esiti, {R.GIA_PRESENTE})

    def test_cessato_e_omonimi(self):
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=703, data_cessazione=date(2020, 1, 1))
        self._file("_Antincendio/Attestati/EX/PROVA LUCA_2015.pdf", ["Antincendio", "12/10/2015"])
        self._file("_Antincendio/Attestati/Attestati di gruppo 2016.pdf", ["SINTETICA ANNA", "ESEMPIO MARCO", "10/10/2016"])
        lotto = self._leggi()
        righe = {r.nome_file: r for r in lotto.righe.all()}
        luca = righe["PROVA LUCA_2015.pdf"]
        self.assertTrue(luca.storico)
        self.assertEqual(luca.esito, R.CREA)
        self.assertIn("cessato", luca.persona_nome)
        gruppo = righe["Attestati di gruppo 2016.pdf"]
        self.assertEqual(gruppo.esito, R.INCERTO)
        self.assertIn("Più persone", gruppo.nota)

    def test_file_cambiato_dopo_la_lettura_non_si_carica(self):
        self._file("_Antincendio/Attestati/SINTETICA ANNA_2024.pdf", ["Antincendio", "06/06/2024"])
        lotto = self._leggi()
        self._file("_Antincendio/Attestati/SINTETICA ANNA_2024.pdf", ["Antincendio cambiato", "07/06/2024"])
        with override_settings(ANAGRAFICA_PRIVATE_ROOT=self.priv.name):
            svc.carica_blocco(lotto, self.user)
        riga = lotto.righe.get()
        self.assertEqual(riga.esito, R.ERRORE)
        self.assertIn("cambiato", riga.nota)
        self.assertFalse(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=701).exists())


class PagineTests(_Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_pagina_e_nuova_lettura(self):
        url = reverse("anagrafica:formazione_attestati_cartella")
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {"cartella": r"C:\Windows"}, follow=True)
        self.assertContains(r, "percorso di rete")
        self.assertFalse(AttestatiCartellaLotto.objects.exists())
        with override_settings(ATTESTATI_CARTELLE_CONSENTITE=[str(self.root)]), \
                patch("anagrafica.tasks._accoda_attestati_cartella", return_value=True) as accoda:
            r = self.client.post(url, {"cartella": str(self.root)})
        lotto = AttestatiCartellaLotto.objects.get()
        self.assertRedirects(r, reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk]),
                             fetch_redirect_response=False)
        accoda.assert_called_once_with("run_attestati_cartella_lettura", lotto.pk)

    def test_dettaglio_correzione_e_carica(self):
        self._file("_Antincendio/Attestati/ESEMPIO MARCO_2023.pdf", ["Attestato senza data"])
        lotto = self._leggi()
        lotto.stato = AttestatiCartellaLotto.DA_VERIFICARE
        lotto.save()
        riga = lotto.righe.get()
        self.assertEqual(riga.esito, R.INCERTO)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        with _patch_anagrafica():
            r = self.client.get(url)
            self.assertContains(r, "ESEMPIO MARCO_2023.pdf")
            self.assertContains(r, "Carica 0 attestati")
            self.client.post(url, {"azione": "modifica_riga", "riga": riga.pk, "data": "2023-04-04",
                                   "dipendente": "ESEMPIO MARCO · #702", "corso": ""})
        riga.refresh_from_db()
        self.assertEqual((riga.esito, riga.data_completamento), (R.CREA, date(2023, 4, 4)))
        with patch("anagrafica.tasks._accoda_attestati_cartella", return_value=True) as accoda:
            self.client.post(url, {"azione": "carica"})
        lotto.refresh_from_db()
        self.assertEqual(lotto.stato, AttestatiCartellaLotto.IN_CARICAMENTO)
        accoda.assert_called_once_with("run_attestati_cartella_caricamento", lotto.pk, self.user.pk)

    def test_file_aperto_solo_dentro_la_cartella(self):
        self._file("_Antincendio/Attestati/ESEMPIO MARCO_2023.pdf", ["x"])
        lotto = self._leggi()
        riga = lotto.righe.get()
        r = self.client.get(reverse("anagrafica:formazione_attestati_cartella_file", args=[riga.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"".join(r.streaming_content).startswith(b"%PDF"))
        riga.percorso = "../fuori.pdf"
        riga.save()
        r = self.client.get(reverse("anagrafica:formazione_attestati_cartella_file", args=[riga.pk]))
        self.assertEqual(r.status_code, 404)

    def test_senza_permesso_di_modifica(self):
        from core.models import UserOnboarding

        normale = get_user_model().objects.create_user("ac_user", "u@example.invalid", "x")
        UserOnboarding.objects.create(user=normale, completed=True)
        self.client.force_login(normale)
        with patch("anagrafica.views._helpers._can_view_formazione", return_value=True), \
                patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            r = self.client.post(reverse("anagrafica:formazione_attestati_cartella"), {"cartella": r"\\srv\x"}, follow=True)
        # Fermato dall'ACL (403) o dalla vista (messaggio): in ogni caso nessuna lettura parte.
        self.assertFalse(AttestatiCartellaLotto.objects.exists())
        if r.status_code != 403:
            self.assertContains(r, "permesso di modifica")


class AzioniInBloccoTests(_Base):
    """Corso, data e tipo assegnati ai file selezionati o a tutti quelli del filtro."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def _lotto(self):
        self._file("Varie/SINTETICA ANNA_2024.pdf", ["Attestato", "06/06/2024"])
        self._file("Varie/ESEMPIO MARCO_2023.pdf", ["Attestato", "10/03/2023"])
        self._file("Varie/elenco presenze.pdf", ["Elenco"])
        lotto = self._leggi()
        lotto.stato = AttestatiCartellaLotto.DA_VERIFICARE
        lotto.save()
        return lotto, reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])

    def test_corso_a_tutti_i_file_del_filtro_tipo(self):
        lotto, url = self._lotto()
        righe = {r.nome_file: r for r in lotto.righe.all()}
        self.assertEqual(righe["elenco presenze.pdf"].tipo_documento, R.REGISTRO)
        with _patch_anagrafica():
            r = self.client.get(url + "?tipo=ATTESTATO")
            self.assertContains(r, "ESEMPIO MARCO_2023.pdf")
            self.assertNotContains(r, "elenco presenze.pdf")
            self.client.post(url, {"azione": "assegna", "tutti_filtro": "1", "torna": url + "?tipo=ATTESTATO",
                                   "massa_corso": f"PRE · Formazione Preposto · #{self.preposto.pk}"})
        for nome in ("SINTETICA ANNA_2024.pdf", "ESEMPIO MARCO_2023.pdf"):
            riga = righe[nome]
            riga.refresh_from_db()
            self.assertEqual((riga.corso_id, riga.esito), (self.preposto.pk, R.CREA))
            self.assertEqual(riga.motivo_corso, "assegnato in blocco")
        altro = righe["elenco presenze.pdf"]
        altro.refresh_from_db()
        self.assertIsNone(altro.corso_id)  # fuori dal filtro: non toccato

    def test_tipo_e_data_ai_selezionati(self):
        lotto, url = self._lotto()
        righe = {r.nome_file: r for r in lotto.righe.all()}
        anna, marco = righe["SINTETICA ANNA_2024.pdf"], righe["ESEMPIO MARCO_2023.pdf"]
        with _patch_anagrafica():
            self.client.post(url, {"azione": "assegna", "righe": [anna.pk], "massa_tipo": R.NOMINA})
            self.client.post(url, {"azione": "assegna", "righe": [marco.pk], "massa_data": "2023-04-04",
                                   "massa_corso": f"ANT · Addetto antincendio · #{self.antincendio.pk}"})
            futuro = self.client.post(url, {"azione": "assegna", "righe": [marco.pk], "massa_data": "2999-01-01"},
                                      follow=True)
        anna.refresh_from_db()
        marco.refresh_from_db()
        self.assertEqual((anna.tipo_documento, anna.esito), (R.NOMINA, R.ESCLUSO))
        self.assertEqual((marco.data_completamento, marco.corso_id, marco.esito),
                         (date(2023, 4, 4), self.antincendio.pk, R.CREA))
        self.assertContains(futuro, "nel futuro")

    def test_dipendente_a_piu_file(self):
        lotto, url = self._lotto()
        righe = {r.nome_file: r for r in lotto.righe.all()}
        anna, marco = righe["SINTETICA ANNA_2024.pdf"], righe["ESEMPIO MARCO_2023.pdf"]
        with _patch_anagrafica():
            self.client.post(url, {"azione": "assegna", "righe": [anna.pk, marco.pk],
                                   "massa_dipendente": "PROVA LUCA · #703",
                                   "massa_corso": f"PRE · Formazione Preposto · #{self.preposto.pk}"})
            sbagliato = self.client.post(url, {"azione": "assegna", "righe": [anna.pk],
                                               "massa_dipendente": "nessuno · #999"}, follow=True)
        for riga in (anna, marco):
            riga.refresh_from_db()
            self.assertEqual((riga.legacy_anagrafica_id, riga.corso_id, riga.motivo_persona),
                             (703, self.preposto.pk, "assegnato in blocco"))
        self.assertContains(sbagliato, "Dipendente non trovato")

    def test_voce_in_impostazioni_non_in_formazione(self):
        r = self.client.get(reverse("anagrafica:impostazioni"))
        self.assertContains(r, reverse("anagrafica:formazione_attestati_cartella"))
        r = self.client.get(reverse("anagrafica:formazione_dashboard"))
        self.assertNotContains(r, reverse("anagrafica:formazione_attestati_cartella"))


class FileAltroTests(_Base):
    """File «Altro» (il percorso non dice cosa sono): il testo decide se sono attestati."""

    def _altro(self):
        self._file("_Antincendio/SINTETICA ANNA.pdf",
                   ["Si attesta che Sintetica Anna", "ha frequentato il corso antincendio", "il 06/06/2024"])
        self._file("_Antincendio/elenco partecipanti.pdf",
                   ["Registro presenze", "rilascio dell'attestato", "Sintetica Anna"])
        self._file("_Antincendio/varie.pdf", ["Documento qualsiasi"])
        self._file("_Antincendio/Materiale/dispensa.pdf", ["Attestato"])  # escluso dal percorso: mai aperto

    def test_attestato_dal_testo(self):
        self.assertEqual(svc.attestato_dal_testo("SI ATTESTA CHE ROSSI")[0], True)
        self.assertEqual(svc.attestato_dal_testo("REGISTRO PRESENZE PER IL RILASCIO DELL'ATTESTATO")[0], False)
        self.assertEqual(svc.attestato_dal_testo("FATTURA")[0], False)
        self.assertIn("non leggibile", svc.attestato_dal_testo("  ")[1])

    def test_nuova_lettura_apre_gli_altro(self):
        self._altro()
        lotto = self._leggi()
        righe = {r.nome_file: r for r in lotto.righe.all()}
        anna = righe["SINTETICA ANNA.pdf"]
        self.assertTrue(anna.tipo_dal_testo)
        self.assertEqual((anna.tipo_documento, anna.esito, anna.legacy_anagrafica_id, anna.data_completamento),
                         (R.ATTESTATO, R.INCERTO, 701, date(2024, 6, 6)))
        self.assertIn("Riconosciuto dal testo", anna.nota)  # da confermare prima di «Carica»
        registro = righe["elenco partecipanti.pdf"]
        self.assertEqual((registro.tipo_documento, registro.esito), (R.ALTRO, R.ESCLUSO))
        self.assertIn("registro presenze", registro.nota)
        self.assertIn("«attestato»", righe["varie.pdf"].nota)
        dispensa = righe["dispensa.pdf"]
        self.assertFalse(dispensa.testo_letto)
        self.assertEqual(dispensa.esito, R.ESCLUSO)
        # La rivalutazione non cancella il motivo della lettura
        svc.rivaluta(lotto)
        registro.refresh_from_db()
        self.assertIn("registro presenze", registro.nota)
        self.assertEqual(svc.altro_da_leggere(lotto), [])

    def test_lotto_vecchio_rilegge_solo_gli_altro_mai_aperti(self):
        self._altro()
        lotto = self._leggi()
        # Come una lettura fatta prima: gli «Altro» erano esclusi senza aprirli
        lotto.righe.filter(tipo_dal_testo=True).update(
            tipo_documento=R.ALTRO, tipo_dal_testo=False, esito=R.ESCLUSO, legacy_anagrafica_id=None)
        lotto.righe.filter(tipo_documento=R.ALTRO).update(testo_letto=False, nota="Non è un attestato (altro).")
        lotto.stato = AttestatiCartellaLotto.CARICATO
        lotto.save()
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        with _patch_anagrafica():
            r = self.client.get(url)
        self.assertContains(r, "3 file «Altro» non sono mai stati aperti")
        with patch("anagrafica.tasks._accoda_attestati_cartella", return_value=True) as accoda:
            self.client.post(url, {"azione": "leggi_altro"})
        accoda.assert_called_once_with("run_attestati_cartella_lettura", lotto.pk)
        lotto.refresh_from_db()
        self.assertEqual((lotto.stato, lotto.file_letti), (AttestatiCartellaLotto.IN_LETTURA, 1))
        with _patch_anagrafica():
            while svc.leggi_blocco(lotto):
                pass
        anna = lotto.righe.get(percorso__endswith="SINTETICA ANNA.pdf")
        self.assertEqual((anna.tipo_dal_testo, anna.esito), (True, R.INCERTO))
        self.assertEqual(lotto.righe.get(percorso__endswith="dispensa.pdf").sha256 != "", True)
        lotto.stato = AttestatiCartellaLotto.DA_VERIFICARE  # come a fine lettura nel worker
        lotto.save()
        with _patch_anagrafica():
            r = self.client.get(url + "?esito=dal_testo")
        self.assertContains(r, "Riconosciuti dal testo")
        self.assertContains(r, "SINTETICA ANNA.pdf")
        self.assertNotContains(r, "elenco partecipanti.pdf")


class SpostaNelCorsoDellaRegolaTests(_Base):
    """Attestati già caricati sul corso sbagliato: «Sposta nel corso della regola» e ripristino."""

    def test_sposta_e_ripristina(self):
        from anagrafica.models_formazione import TrainingSnapshot
        from anagrafica.services.formazione_foto import ripristina

        sbagliato = TrainingCourse.objects.create(piano=self.antincendio.piano, codice="AGG", titolo="Aggiustaggio",
                                                  durata_ore_teorica=4, stato="ATTIVO")
        self._file("_Antincendio/Attestati/SINTETICA ANNA_2024_8h.pdf",
                   ["Attestato corso antincendio", "Sintetica Anna nata il 01/01/1980", "svolto il 06/06/2024"])
        lotto = self._leggi()
        lotto.righe.update(corso=sbagliato, esito=R.CREA)  # come se il titolo letto avesse scelto il corso sbagliato
        lotto.stato = AttestatiCartellaLotto.IN_CARICAMENTO
        lotto.save()
        with override_settings(ANAGRAFICA_PRIVATE_ROOT=self.priv.name), _patch_anagrafica():
            while svc.carica_blocco(lotto, self.user):
                pass
        vecchio = TrainingEmployeeRecord.objects.get(corso=sbagliato, legacy_anagrafica_id=701)
        self.assertTrue(TrainingCertificate.objects.filter(record=vecchio).exists())

        gruppi = svc.gruppi_da_spostare(lotto)
        self.assertEqual([(g["da"].pk, g["a"].pk, g["n"]) for g in gruppi], [(sbagliato.pk, self.antincendio.pk, 1)])
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        AttestatiCartellaLotto.objects.filter(pk=lotto.pk).update(stato=AttestatiCartellaLotto.DA_VERIFICARE)
        self.assertContains(self.client.get(url), "Sposta nel corso della regola")
        self.client.post(url, {"azione": "sposta_regola", "gruppo": [gruppi[0]["chiave"]]})

        giusto = TrainingEmployeeRecord.objects.get(corso=self.antincendio, legacy_anagrafica_id=701)
        self.assertEqual((giusto.data_completamento, giusto.data_scadenza), (date(2024, 6, 6), date(2029, 6, 6)))
        self.assertTrue(TrainingCertificate.objects.filter(record=giusto).exists())
        self.assertIsNotNone(TrainingEmployeeRecord.tutti.get(pk=vecchio.pk).annullato_il)
        riga = lotto.righe.get()
        self.assertEqual((riga.corso_id, riga.record_id), (self.antincendio.pk, giusto.pk))
        self.assertEqual(svc.gruppi_da_spostare(lotto), [])

        ripristina([TrainingSnapshot.objects.get(tipo=svc.TIPO_FOTO_SPOSTA).pk], self.user)
        self.assertIsNone(TrainingEmployeeRecord.tutti.get(pk=vecchio.pk).annullato_il)
        self.assertIsNotNone(TrainingEmployeeRecord.tutti.get(pk=giusto.pk).annullato_il)
        self.assertTrue(TrainingCertificate.objects.filter(record=vecchio).exists())
        self.assertEqual(lotto.righe.get().corso_id, sbagliato.pk)


class ControlloPrimaDiCaricareTests(_Base):
    """n.69: prima di «Carica» il portale controlla le righe pronte; quelle con un avviso restano fuori."""

    def _riga(self, lotto, lid, data, *, sha, corso=None, manuale=False, esito=R.CREA):
        return R.objects.create(lotto=lotto, percorso=f"_Antincendio/{sha}.pdf", sha256=sha, tipo_documento=R.ATTESTATO,
                                legacy_anagrafica_id=lid, persona_nome=f"Persona {lid}", corso=corso or self.antincendio,
                                data_completamento=data, esito=esito, modificata_a_mano=manuale)

    def test_avvisi_e_carica_solo_le_controllate(self):
        from datetime import timedelta

        from django.utils import timezone

        from anagrafica.models import DipendenteAnagraficaCivile

        archiviato = TrainingCourse.objects.create(piano=self.antincendio.piano, codice="OLD", titolo="Antincendio vecchio",
                                                   durata_ore_teorica=8, stato="ARCHIVIATO")
        lotto = AttestatiCartellaLotto.objects.create(cartella=str(self.root), creato_da=self.user,
                                                      stato=AttestatiCartellaLotto.DA_VERIFICARE, totale_file=7)
        ok = self._riga(lotto, 801, date(2024, 6, 6), sha="a1")
        futura = self._riga(lotto, 802, timezone.localdate() + timedelta(days=30), sha="b1")
        arch = self._riga(lotto, 803, date(2024, 6, 6), sha="c1", corso=archiviato)
        TrainingEmployeeRecord.objects.create(corso=self.antincendio, legacy_anagrafica_id=804,
                                              data_completamento=date(2024, 1, 1), ore_frequentate=8, idoneo=True)
        vicino = self._riga(lotto, 804, date(2024, 3, 1), sha="d1")
        TrainingEmployeeRecord.objects.create(corso=self.antincendio, legacy_anagrafica_id=805,
                                              data_completamento=date(2024, 1, 1), ore_frequentate=8, idoneo=True)
        confermata = self._riga(lotto, 805, date(2024, 3, 1), sha="e1", manuale=True)
        DipendenteAnagraficaCivile.objects.create(legacy_anagrafica_id=806, data_nascita=date(2015, 1, 1))
        giovane = self._riga(lotto, 806, date(2024, 6, 6), sha="f1")
        doppio = self._riga(lotto, 807, date(2024, 6, 6), sha="a1")  # stesso file di «ok»

        c = svc.controllo_prima_di_caricare(lotto)
        self.assertEqual({k: sorted(v) for k, v in c["avvisi"].items()}, {
            futura.pk: ["data_futura"], arch.pk: ["corso_archiviato"], vicino.pk: ["vicino_a_esistente"],
            giovane.pk: ["troppo_giovane"], ok.pk: ["stesso_file"], doppio.pk: ["stesso_file"]})
        self.assertEqual((c["totale"], c["con_avviso"], c["pronte"]), (7, 6, 1))
        self.assertNotIn(confermata.pk, c["avvisi"])  # confermata a mano: l'avviso «soft» non vale

        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        with _patch_anagrafica():
            r = self.client.get(url)
        self.assertContains(r, "Controllo prima di caricare")
        self.assertContains(r, "Accanto a un completamento già registrato")
        self.assertContains(r, "Carica 1 attestati")
        with patch("anagrafica.tasks._accoda_attestati_cartella", return_value=True):
            self.client.post(url, {"azione": "carica"})
        esiti = dict(R.objects.filter(lotto=lotto).values_list("pk", "esito"))
        self.assertEqual(esiti[confermata.pk], R.CREA)
        for riga in (futura, arch, vicino, giovane, ok, doppio):
            self.assertEqual(esiti[riga.pk], R.INCERTO)
        self.assertIn("Controllo prima di caricare: data nel futuro", R.objects.get(pk=futura.pk).nota)
