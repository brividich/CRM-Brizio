"""Attestati da cartella (n.55/62): regole sospette e rilettura dei soli file nuovi o cambiati (dati sintetici)."""
from __future__ import annotations

from django.urls import reverse

from anagrafica.models import AttestatiCartellaLotto, AttestatiCartellaRegola
from anagrafica.models_formazione import TrainingCourse, TrainingPlan
from anagrafica.services import attestati_cartella as svc
from anagrafica.tests_attestati_cartella import _Base, _patch_anagrafica
from core.test_lettura_documenti import pdf_con_testo


class RiletturaSoloNuoviTests(_Base):
    def _rileggi(self, solo_nuovi=True):
        lotto = AttestatiCartellaLotto.objects.create(cartella=str(self.root), creato_da=self.user, solo_nuovi=solo_nuovi)
        lotto.totale_file = svc.elenca(lotto)
        with _patch_anagrafica():
            while svc.leggi_blocco(lotto):
                pass
        return lotto

    def test_salta_i_file_gia_letti_e_rilegge_i_cambiati(self):
        self._file("_Antincendio/SINTETICA ANNA_2024.pdf", ["Attestato antincendio", "Sintetica Anna", "06/06/2024"])
        self._file("_Antincendio/ESEMPIO MARCO_2024.pdf", ["Attestato antincendio", "Esempio Marco", "07/06/2024"])
        primo = self._leggi()
        self.assertEqual(primo.totale_file, 2)

        # Un file cambiato (dimensione diversa) e uno nuovo; quello di Anna resta uguale.
        (self.root / "_Antincendio/ESEMPIO MARCO_2024.pdf").write_bytes(
            pdf_con_testo(["Attestato antincendio", "Esempio Marco", "07/06/2024", "seconda pagina firmata"]))
        self._file("_Antincendio/PROVA LUCA_2024.pdf", ["Attestato antincendio", "Prova Luca", "08/06/2024"])

        secondo = self._rileggi()
        self.assertEqual((secondo.totale_file, secondo.file_saltati), (2, 1))
        letti = sorted(p.replace("\\", "/") for p in secondo.righe.values_list("percorso", flat=True))
        self.assertEqual(letti, ["_Antincendio/ESEMPIO MARCO_2024.pdf", "_Antincendio/PROVA LUCA_2024.pdf"])

        tutto = self._rileggi(solo_nuovi=False)
        self.assertEqual((tutto.totale_file, tutto.file_saltati), (3, 0))

    def test_pagina_avvia_rilettura_solo_se_la_cartella_e_gia_stata_letta(self):
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella")
        with self.settings(ATTESTATI_CARTELLE_CONSENTITE=[str(self.root)]), \
                self._no_coda(), self._ammessa():
            self.client.post(url, {"cartella": str(self.root), "solo_nuovi": "1"})
            self.assertFalse(AttestatiCartellaLotto.objects.get().solo_nuovi)  # prima lettura: tutto
            AttestatiCartellaLotto.objects.update(stato=AttestatiCartellaLotto.DA_VERIFICARE)
            self.client.post(url, {"cartella": str(self.root), "solo_nuovi": "1"})
            self.assertTrue(AttestatiCartellaLotto.objects.order_by("-pk").first().solo_nuovi)

    def _no_coda(self):
        from unittest.mock import patch
        return patch("anagrafica.views_attestati_cartella._accoda", return_value=True)

    def _ammessa(self):
        from unittest.mock import patch
        return patch("anagrafica.views_attestati_cartella.cartella_ammessa", return_value=(True, ""))


class RegoleSospetteTests(_Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        piano = TrainingPlan.objects.create(codice="ALT", nome="Altro")
        cls.esrs = TrainingCourse.objects.create(piano=piano, codice="23063", titolo="Report ESRS sostenibilità",
                                                 durata_ore_teorica=4, stato="ATTIVO")
        cls.fornitori = TrainingCourse.objects.create(piano=piano, codice="26068", titolo="Qualifica Fornitori AI",
                                                      durata_ore_teorica=2, stato="ATTIVO")
        cls.pes = TrainingCourse.objects.create(piano=piano, codice="PES", titolo="Lavori elettrici PES PAV PEI",
                                                durata_ore_teorica=16, stato="ATTIVO")
        cls.ple = TrainingCourse.objects.create(piano=piano, codice="PLE", titolo="Piattaforme di lavoro elevabili (PLE)",
                                                durata_ore_teorica=10, stato="ATTIVO")
        cls.r_pes = AttestatiCartellaRegola.objects.create(testo="_PES_PEI", corso=cls.esrs)
        cls.r_ple = AttestatiCartellaRegola.objects.create(testo="_Piattaforma Aerea_PLE", corso=cls.fornitori)
        AttestatiCartellaRegola.objects.create(testo="_Elettrici PES", corso=cls.pes)  # torna: non è sospetta

    def test_trova_le_regole_che_non_tornano_con_proposta(self):
        sospette = {s["regola"].testo: s for s in svc.regole_sospette()}
        self.assertEqual(set(sospette), {"_PES_PEI", "_Piattaforma Aerea_PLE"})
        self.assertEqual(sospette["_PES_PEI"]["proposta"], self.pes)
        self.assertEqual(sospette["_Piattaforma Aerea_PLE"]["proposta"], self.ple)
        self.assertIn("pes", sospette["_PES_PEI"]["perche"])

    def test_correggi_dalla_pagina_della_lettura(self):
        self._file("_PES_PEI/SINTETICA ANNA_2024.pdf", ["Attestato PES PEI", "Sintetica Anna", "06/06/2024"])
        lotto = self._leggi()
        riga = lotto.righe.get()
        self.assertEqual(riga.corso_id, self.esrs.pk)
        lotto.stato = AttestatiCartellaLotto.DA_VERIFICARE
        lotto.save()
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_attestati_cartella_lotto", args=[lotto.pk])
        r = self.client.get(url)
        self.assertContains(r, "Regole da controllare · 2")
        with _patch_anagrafica():
            self.client.post(url, {"azione": "correggi_regola", "regola": self.r_pes.pk, "corso": self.pes.pk})
        self.r_pes.refresh_from_db()
        riga.refresh_from_db()
        self.assertEqual((self.r_pes.corso_id, riga.corso_id), (self.pes.pk, self.pes.pk))
        self.assertContains(self.client.get(url), "Regole da controllare · 1")
