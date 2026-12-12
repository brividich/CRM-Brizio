"""Tetto alle parole cercate nei dati (``core.ricerca_contenuti.MAX_PAROLE``).

Misura di produzione dell'11/12/2026: una frase lunga scritta in «Cerca o vai a…» ha fatto compilare a SQL Server
198 query nuove in un minuto (una forma diversa per ogni numero di parole e per ogni fonte) e ha fermato il portale.
"""
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from assets.services import ricerca_flessibile
from core import ricerca_contenuti as rc
from core import views

FRASE = "come si fa a registrare una nuova attrezzatura per il collaudo dimensionale del particolare"


class TettoParoleTests(SimpleTestCase):
    def test_frase_corta_resta_uguale(self):
        self.assertEqual(rc.parole("pompa olio idraulica"), ["pompa", "olio", "idraulica"])
        self.assertEqual(rc.parole("a carrelli"), ["carrelli"])
        self.assertEqual(rc.parole("x"), ["x"])                    # niente da 2 caratteri: tutta la frase
        self.assertIsNone(rc.parole_lasciate("pompa olio idraulica"))

    def test_frase_lunga_tiene_le_piu_lunghe_nell_ordine_scritto(self):
        trovate = rc.parole(FRASE)
        self.assertEqual(len(trovate), rc.MAX_PAROLE)
        self.assertEqual(trovate, ["registrare", "nuova", "attrezzatura", "collaudo", "dimensionale", "particolare"])

    def test_a_parita_di_lunghezza_vince_la_prima_scritta(self):
        self.assertEqual(rc.limita_parole(["aaa", "bbb", "ccc", "ddd"], massimo=2), ["aaa", "bbb"])

    def test_parole_ripetute_contano_una_volta(self):
        self.assertEqual(rc.parole("Pompa pompa POMPA olio"), ["Pompa", "olio"])
        self.assertIsNone(rc.parole_lasciate("pompa " * 20))

    def test_il_filtro_ha_lo_stesso_numero_di_condizioni_oltre_il_tetto(self):
        """La forma della query non cresce più con la frase: è questo che evita le compilazioni nuove."""
        campi = ("titolo", "codice")
        sei = str(rc.q_parole(" ".join(f"parola{i:02d}" for i in range(6)), campi)).count("icontains")
        venti = str(rc.q_parole(" ".join(f"parola{i:02d}" for i in range(20)), campi)).count("icontains")
        self.assertEqual(sei, 6 * len(campi))
        self.assertEqual(venti, sei)

    def test_ricerca_asset_stesso_tetto(self):
        self.assertEqual(len(ricerca_flessibile.parole(FRASE)), rc.MAX_PAROLE)
        self.assertEqual(ricerca_flessibile.parole("pompa olio"), ["pompa", "olio"])

    def test_sotto_i_risultati_si_dice_cosa_si_e_cercato(self):
        lasciate = rc.parole_lasciate(FRASE)
        self.assertEqual(lasciate["massimo"], rc.MAX_PAROLE)
        self.assertEqual(lasciate["in_tutto"], len({p.casefold() for p in FRASE.split() if len(p) >= 2}))
        self.assertEqual(lasciate["cercate"], rc.parole(FRASE))
        riepilogo = views._gs_riepilogo_tempi([{"nome": "Prova", "ms": 5, "n": 0, "esito": "ok"}], 5, FRASE)
        self.assertEqual(riepilogo["parole"], lasciate)
        self.assertNotIn("parole", views._gs_riepilogo_tempi([{"nome": "Prova", "ms": 5, "n": 0, "esito": "ok"}], 5, "pompa olio"))


class FormaDellaQueryTests(TestCase):
    def test_venti_parole_stessa_query_di_sei(self):
        """Stesso testo SQL (cambiano solo i valori): il piano già compilato viene riusato."""
        from core.models import SiteConfig

        def sql(frase):
            with CaptureQueriesContext(connection) as viste:
                list(SiteConfig.objects.filter(rc.q_parole(frase, ("chiave", "valore"))).values_list("pk", flat=True))
            return viste[0]["sql"]

        sei = " ".join(f"parola{i:02d}" for i in range(6))
        venti = " ".join(f"parola{i:02d}" for i in range(20))
        self.assertEqual(sql(sei).count("LIKE"), sql(venti).count("LIKE"))
        self.assertGreater(sql(sei).count("LIKE"), sql("parola00 parola01").count("LIKE"))
