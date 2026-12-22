"""Pagina «Riepilogo» delle assenze: blocchi per perimetro e regole di conteggio (dati sintetici)."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.template.loader import render_to_string
from django.utils import timezone

from . import riepilogo


def _evento(rid, nome, tipo, inizio, fine, stato="Approvato"):
    return {"id": rid, "title": nome, "start": inizio.isoformat(), "end": fine.isoformat(),
            "extendedProps": {"tipo": tipo, "consenso": stato}}


class RiepilogoTests(SimpleTestCase):
    def setUp(self):
        self.oggi = datetime.combine(timezone.localdate(), datetime.min.time())
        self.fine_oggi = self.oggi + timedelta(hours=23, minutes=59)

    def _contesto(self, scope, *, personali=(), eventi=(), coda=(), n=0, mie=0):
        with patch("assenze.views._helpers._assenze_permissions", return_value={"view_scope": scope}), \
                patch("assenze.views._helpers._legacy_identity", return_value=("ANNA PROVA", "a@example.local", 1)), \
                patch("assenze.views._helpers._load_personal", return_value=list(personali)), \
                patch("assenze.mie_richieste._durate"), \
                patch("assenze.views._helpers.count_pending_for_manager", return_value=mie), \
                patch("assenze.views._helpers._load_pending_for_manager", return_value=list(coda)), \
                patch("assenze.views.richieste._load_all_pending", return_value=list(coda)), \
                patch("assenze.views.richieste.count_all_pending", return_value=n), \
                patch("assenze.views.eventi._events_manager_scope", return_value=None), \
                patch("assenze.views.eventi._load_events", return_value=list(eventi)) as carica:
            self.carica = carica
            return riepilogo.contesto(SimpleNamespace())

    def _personale(self, rid, tipo, giorni, stato="Approvato"):
        inizio = self.oggi + timedelta(days=giorni)
        return {"id": rid, "tipo": tipo, "tipo_raw": tipo, "stato": stato, "creata_label": "",
                "inizio_iso": inizio.isoformat(), "fine_iso": (inizio + timedelta(hours=23, minutes=59)).isoformat()}

    def test_solo_proprie_niente_dati_altrui(self):
        ctx = self._contesto("own", personali=[
            self._personale(1, "Ferie", 13), self._personale(2, "Permesso", 5, "In attesa"),
            self._personale(3, "Certifica presenza", -2), self._personale(4, "Certifica presenza", 2),
        ])
        self.carica.assert_not_called()
        self.assertNotIn("rp_team", ctx)
        self.assertNotIn("rp_coda", ctx)
        self.assertEqual(ctx["rp_prossima"]["id"], 1)  # la certificazione non è un'assenza
        self.assertEqual([r["id"] for r in ctx["rp_attesa"]], [2])
        self.assertEqual(len(ctx["rp_cert"]), 2)
        html = render_to_string("assenze/pages/menu.html", ctx)
        self.assertNotIn('id="assenti"', html)
        self.assertNotIn('id="da-decidere"', html)

    def test_assenti_oggi_una_volta_per_persona_senza_presenti(self):
        o, f = self.oggi, self.fine_oggi
        ctx = self._contesto("all", n=3, mie=1, eventi=[
            _evento(1, "ROSSI PROVA", "Ferie", o - timedelta(days=2), f),
            _evento(2, "ROSSI PROVA", "Permesso", o + timedelta(hours=8), o + timedelta(hours=9)),
            _evento(3, "VERDI PROVA", "Certifica presenza", o + timedelta(hours=8), o + timedelta(hours=12)),
            _evento(4, "BIANCHI PROVA", "Flessibilità", o + timedelta(hours=7), o + timedelta(hours=16)),
            _evento(5, "NERI PROVA", "Ferie", o, f, "Rifiutato"),
            _evento(6, "GIALLI PROVA", "Ferie", o, f, "In attesa"),
        ])
        self.assertEqual((ctx["rp_oggi"]["n"], ctx["rp_oggi"]["n_attesa"]), (1, 1))
        self.assertEqual([p["dipendente"] for p in ctx["rp_oggi"]["persone"]], ["ROSSI PROVA", "GIALLI PROVA"])
        self.assertEqual(len(ctx["rp_giorni"]), 7)
        self.assertEqual([c["dipendente"] for c in ctx["rp_cert"]], ["VERDI PROVA"])
        self.assertEqual((ctx["rp_coda"]["n"], ctx["rp_coda"]["mie"]), (3, 1))

    def test_coda_reparto_prima_le_vicine(self):
        def riga(nome, giorni):
            g = (self.oggi + timedelta(days=giorni)).strftime("%d-%m-%Y")
            return {"dipendente": nome, "tipo": "Ferie", "inizio_label": f"{g} 00:00", "fine_label": f"{g} 23:59"}
        ctx = self._contesto("reparto", mie=2, coda=[riga("LONTANA", 40), riga("VICINA", 1)])
        self.assertEqual([r["dipendente"] for r in ctx["rp_coda"]["righe"]], ["VICINA", "LONTANA"])
        self.assertEqual([r["urgenza"] for r in ctx["rp_coda"]["righe"]], ["domani", ""])
        self.assertFalse(ctx["rp_coda"]["azienda"])
