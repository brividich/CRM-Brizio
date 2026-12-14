"""Una quota già segnalata non si sceglie per una nuova segnalazione: al posto della casella c'è il collegamento
all'anomalia (14/12/2026)."""
from datetime import date
from types import SimpleNamespace as N

from django.template.loader import render_to_string
from django.test import SimpleTestCase


def _riga(indice, segnalazioni):
    m = N(nome=f"Q{indice}", indice=indice, nominale=1, tol_sup=0.1, tol_inf=0, misurato=1.2)
    return {"m": m, "report": N(id=7, programma_base="PROG", data=date(2026, 12, 11)), "stato": "fuori", "mia": False,
            "segnalazioni": segnalazioni, "da_segnalare": not segnalazioni, "critica": True, "idt": None, "g": None, "ecc": 0.1}


class QuoteGiaSegnalateTests(SimpleTestCase):
    def test_niente_casella_ma_collegamento(self):
        quadro = {"conta": {"tutte": 2, "fuori": 2, "da_segnalare": 1, "segnalate": 1},
                  "pezzi": [{"sn": "SN1", "fuori": 2, "da_segnalare": 1,
                             "righe": [_riga(1, [{"id": 760, "aperta": True, "certo": False}]), _riga(2, [])]}]}
        html = render_to_string("produzione/_quadro_quote.html",
                                {"quadro": quadro, "url_segnala": "/s", "url_gestione": "/g?op=OP"})
        self.assertNotIn('value="7:1"', html)
        self.assertIn('value="7:2"', html)
        self.assertIn('class="prot-gia" href="/g?op=OP&amp;anomalia=760"', html)
