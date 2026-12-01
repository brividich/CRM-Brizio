"""Catalogo dei titoli di studio, elenco dipendenti e report «Titoli di studio del personale».

Solo testi di titolo e persone sintetiche.
"""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaCivile as C
from anagrafica.reportistica import sezioni as catalogo
from anagrafica.reportistica.dati import Contesto, Dipendente, Perimetro
from anagrafica.services.colonne_elenco import REGISTRO, arricchisci
from anagrafica.services.titoli_studio import classifica, indirizzi_a_catalogo, ordine_livello

OGGI = timezone.localdate()


class CatalogoTitoliTest(SimpleTestCase):
    def test_livelli_e_indirizzi(self):
        casi = {
            "LICENZA MEDIA": (C.TITOLO_PRIMO_GRADO, ""),
            "QUALIFICA TRIENNALE OPERATORE TERMICO": (C.TITOLO_QUALIFICA, "Operatore termico"),
            "QUALIFICA TRIENNALLE ADDETTO CONTABILE AZIENDA": (C.TITOLO_QUALIFICA, "Addetto contabile"),
            "PERITO MECCANICO": (C.TITOLO_SECONDO_GRADO, "Perito meccanico (meccanica e meccatronica)"),
            "MECCANICA MECCATRONICA": (C.TITOLO_SECONDO_GRADO, "Perito meccanico (meccanica e meccatronica)"),
            "TECNICO INDUSTRIA E MECCANICO": (C.TITOLO_SECONDO_GRADO, "Tecnico delle industrie meccaniche"),
            "MATURITA' DI LICEO SCIENTIFICO": (C.TITOLO_SECONDO_GRADO, "Liceo scientifico"),
            "GEOMETRI": (C.TITOLO_SECONDO_GRADO, "Geometra (costruzioni, ambiente e territorio)"),
            "RAGIONIERE AMMINISTRATIVO": (C.TITOLO_SECONDO_GRADO, "Ragioneria (amministrazione, finanza e marketing)"),
            "LICEO DELLE SCIENZE UMANE": (C.TITOLO_SECONDO_GRADO, "Liceo delle scienze umane"),
            "INGEGNERIA MECCANICA TRIENNALE": (C.TITOLO_LAUREA_TRIENNALE, "Ingegneria meccanica"),
            "LAUREA SPECIALISTICA IN INGEGNERIA DELLE TELECOMUN": (
                C.TITOLO_LAUREA_MAGISTRALE, "Ingegneria delle telecomunicazioni"),
            "SCIENZE POLITICHE": (C.TITOLO_LAUREA, "Scienze politiche"),
            "": ("", ""),
        }
        for testo, atteso in casi.items():
            with self.subTest(testo=testo):
                t = classifica(testo)
                self.assertEqual((t.livello, t.indirizzo), atteso)

    def test_fuori_catalogo_tiene_il_testo_ripulito(self):
        t = classifica("DIPLOMA DI ODONTOTECNICO")
        self.assertEqual(t.livello, C.TITOLO_SECONDO_GRADO)
        self.assertEqual(t.indirizzo, "Odontotecnico")
        self.assertFalse(t.a_catalogo)

    def test_ordine_livelli_dal_piu_basso(self):
        self.assertLess(ordine_livello(C.TITOLO_PRIMO_GRADO), ordine_livello(C.TITOLO_QUALIFICA))
        self.assertLess(ordine_livello(C.TITOLO_QUALIFICA), ordine_livello(C.TITOLO_SECONDO_GRADO))
        self.assertLess(ordine_livello(C.TITOLO_SECONDO_GRADO), ordine_livello(C.TITOLO_LAUREA_MAGISTRALE))
        self.assertGreater(ordine_livello(""), ordine_livello(C.TITOLO_LAUREA_CICLO_UNICO))
        self.assertEqual(indirizzi_a_catalogo()[0][0], "Qualifica professionale (3 anni)")

    def test_titolo_completo(self):
        civ = C(legacy_anagrafica_id=1, titolo_studio=C.TITOLO_SECONDO_GRADO, titolo_studio_dettaglio="Geometra")
        self.assertEqual(civ.titolo_studio_completo, "Diploma di scuola superiore (5 anni) · Geometra")
        self.assertEqual(C(legacy_anagrafica_id=2).titolo_studio_completo, "")


class ElencoEtichetteTest(TestCase):
    def test_elenco_mostra_l_etichetta_non_il_codice(self):
        C.objects.create(legacy_anagrafica_id=71001, titolo_studio=C.TITOLO_LAUREA_TRIENNALE,
                         titolo_studio_dettaglio="Ingegneria gestionale")
        rows = [{"id": 71001}]
        arricchisci(rows, [REGISTRO["titolo_studio"], REGISTRO["titolo_studio_dettaglio"]])
        self.assertEqual(rows[0]["valori"]["titolo_studio"][0], "Laurea triennale")
        self.assertEqual(rows[0]["valori"]["titolo_studio_dettaglio"][0], "Ingegneria gestionale")


def _persone():
    base = {"data_assunzione": OGGI - timedelta(days=900)}
    return [
        Dipendente(id=1, nominativo="A", titolo_livello=C.TITOLO_SECONDO_GRADO,
                   titolo_studio="Diploma di scuola superiore (5 anni)", titolo_dettaglio="Geometra", **base),
        Dipendente(id=2, nominativo="B", titolo_livello=C.TITOLO_SECONDO_GRADO,
                   titolo_studio="Diploma di scuola superiore (5 anni)", titolo_dettaglio="Geometra", **base),
        Dipendente(id=3, nominativo="C", titolo_livello=C.TITOLO_LAUREA,
                   titolo_studio="Laurea (tipo da precisare)", titolo_dettaglio="Scienze politiche", **base),
        Dipendente(id=4, nominativo="D", titolo_livello=C.TITOLO_PRIMO_GRADO, titolo_studio="Licenza media", **base),
        Dipendente(id=5, nominativo="E", **base),
    ]


class ReportTitoliStudioTest(TestCase):
    def setUp(self):
        p = patch("anagrafica.reportistica.dati.carica_dipendenti", side_effect=_persone)
        p.start()
        self.addCleanup(p.stop)
        self.ctx = Contesto(date_from=OGGI - timedelta(days=365), date_to=OGGI,
                            perimetro=Perimetro.from_dict({}), today=OGGI)

    def test_livelli_in_ordine_e_indirizzi(self):
        res = catalogo.get("titoli_studio").calcola(self.ctx)
        righe = [(r["livello"], r["indirizzo"], r["n"]) for r in res.righe]
        self.assertEqual(righe, [
            ("Licenza media", "Totale livello", 1),
            ("Diploma di scuola superiore (5 anni)", "Totale livello", 2),
            ("Diploma di scuola superiore (5 anni)", "Geometra", 2),
            ("Laurea (tipo da precisare)", "Totale livello", 1),
            ("Laurea (tipo da precisare)", "Scienze politiche", 1),
            ("Non registrato", "Totale livello", 1),
        ])
        kpi = {k.label: k.value for k in res.kpis}
        self.assertEqual(kpi["Persone in forza"], 5)
        self.assertEqual(kpi["Titolo registrato"], "80%")
        self.assertEqual(kpi["Laureati"], "25%")
        self.assertEqual(kpi["Lauree da precisare"], 1)

    def test_organico_ordina_i_titoli_per_livello(self):
        res = catalogo.get("organico_indicatori").calcola(self.ctx, {"dimensioni": ["titolo_studio"]})
        voci = [r["voce"] for r in res.righe]
        self.assertEqual(voci, ["Licenza media", "Diploma di scuola superiore (5 anni)",
                                "Laurea (tipo da precisare)", "Non registrato"])
