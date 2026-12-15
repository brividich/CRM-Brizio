"""Vista globale cedolini: confronto di ogni cella con il mese precedente del dipendente."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from anagrafica.models import ImportazioneRetributiva, VoceRetributiva
from anagrafica.views.retribuzioni import _retribuzioni_globale_rows

CF = "RSSMRA80A01H501U"


def _ctx(qs, qs_all, colonne):
    return {
        "qs": qs, "qs_tutti_i_mesi": qs_all, "colonne": colonne,
        "_nome": lambda cf: cf, "_reparto": lambda cf: "", "_livello": lambda cf: "",
        "_sesso": lambda cf: "",
    }


class VariazioniMesePrecedenteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def voce(imp, d, key, cat, importo, manuale=False):
            VoceRetributiva.objects.create(
                importazione=imp, tax_code=CF, data_competenza=d, pay_item=key,
                pay_item_key=key, categoria=cat, importo=Decimal(importo), manuale=manuale,
            )
        apr = ImportazioneRetributiva.objects.create(data_competenza=date(2026, 4, 1))
        mag = ImportazioneRetributiva.objects.create(data_competenza=date(2026, 5, 1))
        voce(apr, date(2026, 4, 1), "paga", VoceRetributiva.CAT_FISSO, "1500")
        voce(apr, date(2026, 4, 1), "straord", VoceRetributiva.CAT_VARIABILE, "100")
        voce(apr, date(2026, 4, 1), "premio", VoceRetributiva.CAT_VARIABILE, "50")
        voce(mag, date(2026, 5, 1), "paga", VoceRetributiva.CAT_FISSO, "1500")
        voce(mag, date(2026, 5, 1), "straord", VoceRetributiva.CAT_VARIABILE, "80")
        voce(mag, date(2026, 5, 1), "bonus", VoceRetributiva.CAT_VARIABILE, "30")
        # Override manuale di aprile: la paga di aprile vale 1400 → maggio è «su»
        voce(apr, date(2026, 4, 1), "paga", VoceRetributiva.CAT_FISSO, "1400", manuale=True)

    def _colonne(self):
        return [{"key": k, "categoria": "fisso"} for k in ("paga", "straord", "premio", "bonus")]

    def test_variazioni_con_filtro_mensilita(self):
        qs_all = VoceRetributiva.objects.all()
        qs = qs_all.filter(data_competenza=date(2026, 5, 1))
        groups = [{"tax_code": CF, "data_competenza": date(2026, 5, 1)}]
        (row,) = _retribuzioni_globale_rows(_ctx(qs, qs_all, self._colonne()), groups, confronta=True)
        var = {c: cell["variazione"] for c, cell in zip(("paga", "straord", "premio", "bonus"), row["celle"])}
        self.assertEqual(var, {"paga": "su", "straord": "giu", "premio": "tolta", "bonus": "nuova"})
        self.assertEqual(row["data_prec"], date(2026, 4, 1))
        self.assertEqual(row["n_variate"], 4)
        self.assertEqual(row["celle"][0]["importo_prec"], Decimal("1400"))

    def test_primo_mese_senza_confronto(self):
        qs = VoceRetributiva.objects.all()
        groups = [{"tax_code": CF, "data_competenza": date(2026, 4, 1)}]
        (row,) = _retribuzioni_globale_rows(_ctx(qs, qs, self._colonne()), groups, confronta=True)
        self.assertIsNone(row["data_prec"])
        self.assertFalse(any(c["variazione"] for c in row["celle"]))

    def test_senza_confronta_nessuna_variazione(self):
        qs = VoceRetributiva.objects.all()
        groups = [{"tax_code": CF, "data_competenza": date(2026, 5, 1)}]
        (row,) = _retribuzioni_globale_rows(_ctx(qs, qs, self._colonne()), groups)
        self.assertEqual(row["n_variate"], 0)
