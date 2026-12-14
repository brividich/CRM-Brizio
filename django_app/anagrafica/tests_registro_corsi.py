"""«Registro corsi»: lettura dell'Excel, differenze per gruppo, applica dei casi certi e delle righe
spuntate, ripristino. Dati sintetici."""
from __future__ import annotations

import io
from datetime import date, datetime, time

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from anagrafica.models_formazione import (
    RegistroCorsiConfronto,
    RegistroCorsiRiga as R,
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingLesson,
    TrainingPlan,
    TrainingSession,
    TrainingSnapshot,
)
from anagrafica.services import registro_corsi as rc

TESTA = ["CODICE ATTIVITA'", "DESCRIZIONE ATTIVITA'", "CODICE CORSO", "DESCRIZIONE", "DESCRIZIONE ESTESA", "ORE OBBLIGATORIE",
         "DESCRIZIONE LUOGO", "TIPO LUOGO", "CODICE DOCENTE", "DESCRIZIONE DOCENTE", "STATO CORSO", "DATA INIZIO", "DATA FINE", "NOTE"]


def _r(codice, titolo, ore, luogo, docente, stato, inizio, fine, piano="NOVICROM"):
    g = lambda d: datetime(d.year, d.month, d.day) if d else None  # noqa: E731
    return [1, piano, codice, titolo, None, ore, "Sede", luogo, None, docente, stato, g(inizio), g(fine), None]


def _excel(righe) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Corsi"                      # versione vecchia: meno righe, non va scelta
    ws.append(TESTA[:-1])
    ws.append(_r(100, "Corso Alfa", 4, "INTERNO", "#N/A", "CHIUSO", date(2025, 3, 10), date(2025, 3, 10))[:-1])
    ws2 = wb.create_sheet("Corsi AGGIORNAMENTI")
    ws2.append(TESTA)
    for r in righe:
        ws2.append(r)
    wb.create_sheet("Piani formativi").append([1, "NOVICROM"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class RegistroCorsiTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("rc", "rc@example.invalid", "x")
        self.piano = TrainingPlan.objects.create(nome="NOVICROM", codice="P-NOVICROM", stato="ATTIVO", is_active=True)
        self.part145 = TrainingPlan.objects.create(nome="PART 145", codice="P-145", stato="ATTIVO", is_active=True)
        self.s = {}
        self.c = {}
        dati = [  # codice, titolo, ore, [(codice edizione, inizio, fine, stato)]
            ("100", "Corso Alfa", 4, [("100-20250310", date(2025, 3, 10), date(2025, 3, 10), "COMPLETATA")]),
            ("101", "Corso Beta", 7, [("101-20250401", date(2025, 4, 1), date(2025, 4, 30), "COMPLETATA")]),
            ("102", "Corso Gamma", 200, [("102-20250501", date(2025, 5, 1), date(2025, 5, 31), "COMPLETATA")]),
            ("103", "Corso Delta", 2, [("103-20250601", date(2025, 6, 1), date(2025, 6, 1), "IN_CORSO")]),
            ("104", "Corso Epsilon", 2, [("104-20250701", date(2025, 7, 1), date(2025, 7, 1), "IN_CORSO")]),
            ("105", "Corso Doppio", 2, [("105-20250801", date(2025, 8, 1), date(2025, 8, 1), "COMPLETATA"),
                                        ("105-20250801-1", date(2025, 8, 1), date(2025, 8, 1), "COMPLETATA")]),
            ("106", "Tutt'altro corso", 2, []),
            ("107", "Corso Uguale", 3, [("107-20250905", date(2025, 9, 5), date(2025, 9, 5), "COMPLETATA")]),
            ("108", "Corso Invertito", 3, [("108-20250910", date(2025, 9, 10), date(2025, 9, 10), "COMPLETATA")]),
            ("109", "Corso Preciso", "118.5", []),
        ]
        for cod, titolo, ore, edizioni in dati:
            self.c[cod] = TrainingCourse.objects.create(piano=self.piano, codice=cod, titolo=titolo, durata_ore_teorica=ore,
                                                        stato="ATTIVO", is_active=True)
            for cs, ini, fine, stato in edizioni:
                self.s[cs] = TrainingSession.objects.create(corso=self.c[cod], codice_sessione=cs, data_inizio=ini,
                                                            data_fine=fine, stato=stato, docente_nome="Docente Prova")
        TrainingSession.objects.filter(pk=self.s["100-20250310"].pk).update(docente_nome="")
        # 101: giornata e completamento dentro le date del registro; 102: una giornata fuori.
        self._giornata("101-20250401", date(2025, 4, 5))
        TrainingEmployeeRecord.objects.create(corso=self.c["101"], legacy_anagrafica_id=501, sessione=self.s["101-20250401"],
                                              data_completamento=date(2025, 4, 5), idoneo=True)
        self._giornata("102-20250501", date(2025, 5, 31))
        TrainingEnrollment.objects.create(sessione=self.s["103-20250601"], legacy_anagrafica_id=501, stato="ISCRITTO")
        TrainingEnrollment.objects.create(sessione=self.s["104-20250701"], legacy_anagrafica_id=501, stato="COMPLETATO")
        self.righe = [
            _r(100, "Corso Alfa", 4, "ESTERNO", "ENTE ESEMPIO", "CHIUSO", date(2025, 3, 10), date(2025, 3, 10)),
            _r(101, "Corso Beta", 7.5, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 4, 1), date(2025, 4, 10)),
            _r(102, "CORSO GAMMA", 600, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 5, 1), date(2025, 5, 5), piano="PART 145"),
            _r(103, "Corso Delta", 2, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 6, 1), date(2025, 6, 1)),
            _r(104, "Corso Epsilon", 2, "INTERNO", "Docente Prova", "EROGATO", date(2025, 7, 1), date(2025, 7, 1)),
            _r(105, "Corso Doppio", 2, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 8, 1), date(2025, 8, 1)),
            _r(106, "Corso Zeta", 9, "INTERNO", "Docente Prova", "APERTO", None, None, piano="PART 145"),
            _r(107, "Corso Uguale", 3, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 9, 5), date(2025, 9, 5)),
            _r(108, "Corso Invertito", 3, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 9, 20), date(2025, 9, 10)),
            _r(109, "Corso Preciso", 118, "INTERNO", "Docente Prova", "APERTO", None, None),   # il portale è più preciso
            _r(999, "Corso Mai Visto", 1, "INTERNO", "Docente Prova", "CHIUSO", date(2025, 10, 1), date(2025, 10, 1)),
        ]

    def _giornata(self, cs, giorno, numero=1):
        TrainingLesson.objects.create(sessione=self.s[cs], numero=numero, data=giorno, ora_inizio=time(9), ora_fine=time(13),
                                      argomento="Lezione")

    def _analizza(self):
        return rc.analizza(io.BytesIO(_excel(self.righe)), user=self.user, nome_file="registro.xlsx")

    def _righe(self, conf, gruppo):
        return sorted(conf.righe.filter(gruppo=gruppo).values_list("codice", "campo"))

    def test_differenze_per_gruppo_senza_scritture(self):
        conf = self._analizza()
        self.assertEqual((conf.foglio, conf.righe_totali), ("Corsi AGGIORNAMENTI", 11))
        self.assertEqual(self._righe(conf, R.AUTO), [("100", "DOCENTE"), ("100", "LUOGO"), ("101", "FINE"), ("101", "ORE"),
                                                     ("104", "STATO"), ("108", "FINE")])
        self.assertEqual(self._righe(conf, R.SCELTA), [("102", "FINE"), ("102", "ORE"), ("102", "PIANO"), ("102", "TITOLO"),
                                                       ("109", "ORE")])
        self.assertEqual(self._righe(conf, R.MANO), [("103", "STATO"), ("105", "ABBINAMENTO"), ("106", "TITOLO"),
                                                     ("999", "ABBINAMENTO")])
        self.assertEqual(conf.conteggi["uguali"], 1)             # solo il 107
        self.assertEqual(conf.conteggi["abbinate"], 7)           # 100-104, 107, 108
        self.assertIn("invertiti", conf.righe.get(codice="108").nota)
        self.assertIn("1 giornata", conf.righe.get(codice="102", campo="FINE").nota)
        p = rc.prova(conf)
        self.assertEqual((p["totale"], p["edizioni"], p["corsi"], p["scelta"], p["mano"]), (6, 4, 1, 5, 4))
        # Prova a secco: nel portale non è cambiato niente.
        s = TrainingSession.objects.get(pk=self.s["100-20250310"].pk)
        self.assertEqual((s.docente_nome, s.modalita), ("", "IN_SEDE"))
        self.assertFalse(TrainingSnapshot.objects.filter(tipo=rc.TIPO_FOTO).exists())

    def test_applica_scrive_solo_i_casi_certi_e_salta_chi_e_cambiato(self):
        conf = self._analizza()
        TrainingSession.objects.filter(pk=self.s["108-20250910"].pk).update(data_fine=date(2025, 9, 12))  # cambiata dopo la lettura
        esito = rc.applica(conf, self.user)
        self.assertEqual(esito, {"scritte": 5, "saltate": 1, "edizioni": 3, "corsi": 1})
        s100 = TrainingSession.objects.get(pk=self.s["100-20250310"].pk)
        self.assertEqual((s100.docente_nome, s100.modalita), ("ENTE ESEMPIO", "ESTERNO"))
        self.assertEqual(TrainingSession.objects.get(pk=self.s["101-20250401"].pk).data_fine, date(2025, 4, 10))
        self.assertEqual(str(TrainingCourse.objects.get(pk=self.c["101"].pk).durata_ore_teorica), "7.50")
        self.assertEqual(TrainingSession.objects.get(pk=self.s["104-20250701"].pk).stato, "COMPLETATA")
        self.assertEqual(TrainingSession.objects.get(pk=self.s["108-20250910"].pk).data_fine, date(2025, 9, 12))
        # A scelta e a mano restano com'erano.
        c102 = TrainingCourse.objects.get(pk=self.c["102"].pk)
        self.assertEqual((c102.titolo, str(c102.durata_ore_teorica), c102.piano_id), ("Corso Gamma", "200.00", self.piano.pk))
        self.assertEqual(TrainingSession.objects.get(pk=self.s["103-20250601"].pk).stato, "IN_CORSO")
        self.assertEqual(TrainingSnapshot.objects.filter(tipo=rc.TIPO_FOTO).count(), 1)
        self.assertEqual(conf.righe.filter(applicata_il__isnull=False).count(), 5)
        self.assertEqual(rc.prova(conf)["totale"], 1)            # resta la riga saltata

    def test_fine_non_piu_certa_se_arriva_una_giornata_fuori(self):
        conf = self._analizza()
        self._giornata("101-20250401", date(2025, 4, 28), numero=2)         # fuori dalla fine del registro (10/04)
        rc.applica(conf, self.user)
        self.assertEqual(TrainingSession.objects.get(pk=self.s["101-20250401"].pk).data_fine, date(2025, 4, 30))
        self.assertIsNone(conf.righe.get(codice="101", campo="FINE").applicata_il)

    def test_righe_a_scelta_solo_se_spuntate_e_ripristino(self):
        conf = self._analizza()
        rc.applica(conf, self.user)
        scelte = list(conf.righe.filter(gruppo=R.SCELTA, codice="102", campo__in=["ORE", "PIANO", "FINE"]).values_list("pk", flat=True))
        mano = conf.righe.filter(gruppo=R.MANO).values_list("pk", flat=True)[0]
        esito = rc.applica(conf, self.user, righe_scelte=scelte + [mano])
        self.assertEqual((esito["scritte"], esito["edizioni"], esito["corsi"]), (3, 1, 1))
        c102 = TrainingCourse.objects.get(pk=self.c["102"].pk)
        self.assertEqual((c102.titolo, str(c102.durata_ore_teorica), c102.piano_id), ("Corso Gamma", "600.00", self.part145.pk))
        self.assertEqual(TrainingSession.objects.get(pk=self.s["102-20250501"].pk).data_fine, date(2025, 5, 5))
        self.assertEqual(TrainingLesson.objects.filter(sessione=self.s["102-20250501"]).count(), 1)  # la giornata resta
        with self.assertRaisesMessage(ValueError, "Niente da applicare"):
            rc.applica(conf, self.user, righe_scelte=[mano])

        rc.ripristina(conf, self.user)
        c102 = TrainingCourse.objects.get(pk=self.c["102"].pk)
        self.assertEqual((str(c102.durata_ore_teorica), c102.piano_id), ("200.00", self.piano.pk))
        s100 = TrainingSession.objects.get(pk=self.s["100-20250310"].pk)
        self.assertEqual((s100.docente_nome, s100.modalita), ("", "IN_SEDE"))
        self.assertEqual(TrainingSession.objects.get(pk=self.s["104-20250701"].pk).stato, "IN_CORSO")
        self.assertEqual(TrainingSession.objects.get(pk=self.s["102-20250501"].pk).data_fine, date(2025, 5, 31))
        self.assertFalse(conf.righe.filter(applicata_il__isnull=False).exists())
        self.assertEqual(rc.prova(conf)["totale"], 6)
        with self.assertRaisesMessage(ValueError, "Niente da ripristinare"):
            rc.ripristina(conf, self.user)

    def test_file_senza_le_colonne_del_registro(self):
        wb = Workbook()
        wb.active.append(["Nome", "Cognome"])
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaisesMessage(ValueError, "nessun foglio"):
            rc.leggi(io.BytesIO(buf.getvalue()))

    def test_pagina_carica_applica_e_riservata(self):
        url = reverse("anagrafica:formazione_registro_corsi")
        altro = get_user_model().objects.create_user("lettore", "l@example.invalid", "x")
        self.client.force_login(altro)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(url), "Ancora nessun confronto")
        f = SimpleUploadedFile("registro.xlsx", _excel(self.righe),
                               content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertRedirects(self.client.post(url, {"azione": "carica", "file": f}), url, fetch_redirect_response=False)
        conf = RegistroCorsiConfronto.objects.get()
        risposta = self.client.get(url)
        self.assertContains(risposta, "Applica i 6 casi certi")
        self.assertContains(risposta, "ENTE ESEMPIO")
        self.assertContains(self.client.get(url + "?gruppo=SCELTA"), "Applica le righe spuntate")
        self.client.post(url, {"azione": "applica", "confronto": conf.pk})
        self.assertEqual(TrainingSession.objects.get(pk=self.s["100-20250310"].pk).docente_nome, "ENTE ESEMPIO")
        riga = conf.righe.get(codice="102", campo="ORE")
        self.client.post(url, {"azione": "applica_scelte", "confronto": conf.pk, "riga": [riga.pk]})
        self.assertEqual(str(TrainingCourse.objects.get(pk=self.c["102"].pk).durata_ore_teorica), "600.00")
        self.assertContains(self.client.get(url), "Ripristina com'era")
        self.client.post(url, {"azione": "ripristina", "confronto": conf.pk})
        self.assertEqual(TrainingSession.objects.get(pk=self.s["100-20250310"].pk).docente_nome, "")


class RegistroCorsiCodiciTests(TestCase):
    """Codici: il corso registrato con un altro numero, la ripetizione che nel registro ha un numero suo,
    il contatore dei codici corso, il vecchio codice che resta come «ex»."""

    def setUp(self):
        from django.utils import timezone

        self.user = get_user_model().objects.create_superuser("rc2", "rc2@example.invalid", "x")
        self.piano = TrainingPlan.objects.create(nome="NOVICROM", codice="P-NOVICROM", stato="ATTIVO", is_active=True)
        self.anno = timezone.localdate().year
        yy = self.yy = f"{self.anno % 100:02d}"
        a = self.anno

        def corso(codice, titolo):
            return TrainingCourse.objects.create(piano=self.piano, codice=codice, titolo=titolo, durata_ore_teorica=2,
                                                 stato="ATTIVO", is_active=True)

        def edizione(c, codice, inizio, fine, stato="COMPLETATA"):
            return TrainingSession.objects.create(corso=c, codice_sessione=codice, data_inizio=inizio, data_fine=fine,
                                                  stato=stato, docente_nome="Docente Prova")

        # Il corso «Modello» è nato nel portale con il numero che nel registro è di «Claims verdi».
        self.modello = corso(f"{yy}054", "Formazione Modello Organizzativo")
        self.ed_modello = edizione(self.modello, f"{yy}054-{yy}E1", date(a, 11, 25), date(a, 12, 30), "IN_CORSO")
        self.verde = corso("P-VERDE-1", "Claims verdi e comunicazione")
        self.ed_verde = edizione(self.verde, "P-VERDE-1-E1", date(a, 9, 1), date(a, 9, 1))
        # «Corpi estranei»: la ripetizione di settembre nel registro ha un numero suo.
        self.fod = corso(f"{yy}061", "Formazione Corpi Estranei")
        self.ed_fod1 = edizione(self.fod, f"{yy}061-{a}0301", date(a, 3, 1), date(a, 3, 1))
        self.ed_fod2 = edizione(self.fod, f"{yy}061-{a}0929", date(a, 9, 29), date(a, 9, 29))
        self.rec = TrainingEmployeeRecord.objects.create(corso=self.modello, legacy_anagrafica_id=501, sessione=self.ed_modello,
                                                         data_completamento=date(a, 12, 1), idoneo=True)
        TrainingEmployeeRecord.objects.filter(pk=self.rec.pk).update(course_code_snapshot=f"{yy}054")
        self.righe = [
            _r(int(f"{yy}079"), "Formazione Modello Organizzativo", 2, "INTERNO", "Docente Prova", "APERTO", date(a, 11, 26), date(a, 12, 30)),
            _r(int(f"{yy}054"), "Claims verdi e comunicazione", 2, "INTERNO", "Docente Prova", "CHIUSO", date(a, 9, 1), date(a, 9, 1)),
            _r(int(f"{yy}061"), "Formazione Corpi Estranei", 2, "INTERNO", "Docente Prova", "CHIUSO", date(a, 3, 1), date(a, 3, 1)),
            _r(int(f"{yy}069"), "Formazione Corpi Estranei", 2, "INTERNO", "Docente Prova", "CHIUSO", date(a, 9, 29), date(a, 9, 29)),
            _r(int(f"{yy}058"), "Formazione Corpi Estranei", 2, "INTERNO", "Docente Prova", "CHIUSO", date(a, 9, 24), date(a, 9, 24)),
        ]

    def _analizza(self):
        return rc.analizza(io.BytesIO(_excel(self.righe)), user=self.user, nome_file="registro.xlsx")

    def test_codici_proposti_scritti_e_ripristinati(self):
        from anagrafica.models_formazione import TrainingCourseCodeCounter
        from anagrafica.services.formazione_catalogo import corso_per_codice

        yy, a = self.yy, self.anno
        conf = self._analizza()
        codici = {x.codice: x for x in conf.righe.filter(campo="CODICE")}
        self.assertEqual(sorted(codici), [f"{yy}054", f"{yy}069", f"{yy}079"])
        self.assertTrue(all(x.gruppo == R.AUTO for x in codici.values()))
        self.assertEqual((codici[f"{yy}069"].prima, codici[f"{yy}069"].dopo), (f"{yy}061-{a}0929", f"{yy}069-{a}0929"))
        self.assertIn(f"25/11/{a}", codici[f"{yy}079"].nota)          # l'inizio diverso di un giorno è scritto
        # La ripetizione del 24/09 non ha un'edizione che inizia quel giorno: resta a mano.
        self.assertEqual(list(conf.righe.filter(gruppo=R.MANO).values_list("codice", "campo")), [(f"{yy}058", "ABBINAMENTO")])
        p = rc.prova(conf)
        self.assertEqual((p["edizioni"], p["corsi"]), (3, 2))
        self.assertEqual(p["contatore"], {"anno": a, "da": 0, "a": 79})
        self.assertEqual(TrainingCourse.objects.get(pk=self.modello.pk).codice, f"{yy}054")   # prova a secco

        esito = rc.applica(conf, self.user)
        self.assertEqual((esito["saltate"], esito["contatore"]), (0, 79))
        modello, verde = TrainingCourse.objects.get(pk=self.modello.pk), TrainingCourse.objects.get(pk=self.verde.pk)
        self.assertEqual((modello.codice, modello.codice_precedente), (f"{yy}079", f"{yy}054"))
        self.assertEqual((verde.codice, verde.codice_precedente), (f"{yy}054", "P-VERDE-1"))
        ed = TrainingSession.objects.get(pk=self.ed_modello.pk)
        self.assertEqual((ed.codice_sessione, ed.codice_precedente), (f"{yy}079-{yy}E1", f"{yy}054-{yy}E1"))
        self.assertEqual(TrainingSession.objects.get(pk=self.ed_verde.pk).codice_sessione, f"{yy}054-E1")
        fod2 = TrainingSession.objects.get(pk=self.ed_fod2.pk)
        self.assertEqual((fod2.codice_sessione, fod2.codice_precedente, fod2.corso_id), (f"{yy}069-{a}0929", f"{yy}061-{a}0929", self.fod.pk))
        self.assertEqual(TrainingSession.objects.get(pk=self.ed_fod1.pk).codice_sessione, f"{yy}061-{a}0301")
        self.assertEqual(TrainingCourse.objects.get(pk=self.fod.pk).codice, f"{yy}061")
        self.assertEqual(TrainingEmployeeRecord.objects.get(pk=self.rec.pk).course_code_snapshot, f"{yy}079")
        self.assertEqual(TrainingCourseCodeCounter.objects.get(anno=a).ultimo, 79)
        # Il vecchio codice si cerca ancora.
        self.assertEqual(corso_per_codice("P-VERDE-1"), verde)
        self.assertEqual(corso_per_codice(f"{yy}061-{a}0929"), self.fod)

        # Riletto il registro, i codici sono a posto.
        dopo = self._analizza()
        self.assertFalse(dopo.righe.filter(campo="CODICE").exists())
        self.assertNotIn("contatore", dopo.conteggi)

        rc.ripristina(conf, self.user)
        modello, verde = TrainingCourse.objects.get(pk=self.modello.pk), TrainingCourse.objects.get(pk=self.verde.pk)
        self.assertEqual((modello.codice, modello.codice_precedente), (f"{yy}054", ""))
        self.assertEqual((verde.codice, verde.codice_precedente), ("P-VERDE-1", ""))
        self.assertEqual(TrainingSession.objects.get(pk=self.ed_modello.pk).codice_sessione, f"{yy}054-{yy}E1")
        self.assertEqual(TrainingSession.objects.get(pk=self.ed_fod2.pk).codice_sessione, f"{yy}061-{a}0929")
        self.assertEqual(TrainingEmployeeRecord.objects.get(pk=self.rec.pk).course_code_snapshot, f"{yy}054")
        self.assertEqual(rc.prova(conf)["totale"], 3)

    def test_codice_occupato_da_un_corso_che_non_si_sposta(self):
        """Se il corso che occupa il codice non ha dove andare, nessuno dei due cambia numero."""
        yy = self.yy
        self.righe = [r for r in self.righe if r[2] != int(f"{yy}079")]
        conf = self._analizza()
        self.assertFalse(conf.righe.filter(campo="CODICE", codice=f"{yy}054").exists())
        self.assertEqual(conf.righe.get(codice=f"{yy}054").campo, "TITOLO")
        self.assertEqual(conf.righe.get(codice=f"{yy}054").gruppo, R.MANO)

    def test_pagine_mostrano_ex_e_contatore(self):
        yy = self.yy
        self.client.force_login(self.user)
        url = reverse("anagrafica:formazione_registro_corsi")
        conf = self._analizza()
        risposta = self.client.get(url)
        self.assertContains(risposta, "Prossimo codice corso libero")
        self.assertContains(risposta, f"{yy}079</strong>")
        self.client.post(url, {"azione": "applica", "confronto": conf.pk})
        pagina = self.client.get(reverse("anagrafica:formazione_corso_detail", args=[self.verde.pk]))
        self.assertContains(pagina, "ex P-VERDE-1")
        pagina = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.ed_fod2.pk]))
        self.assertContains(pagina, f"ex {yy}061-{self.anno}0929")
