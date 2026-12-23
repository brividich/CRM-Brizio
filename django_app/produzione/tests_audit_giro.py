"""Il giro dei report CMM non scrive nell'audit automatico e non riscrive le cartelle senza novità (politica
d'audit v6, 29/11/2026). Share e PDF sintetici."""
from __future__ import annotations

import os
from unittest import mock

from django.db import connection
from django.db.models.signals import post_delete
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from anomalie.tests_report_cmm import _pdf_report_sintetico
from core import audit_policy
from core.models import AuditLog

from . import articoli
from . import report_cmm_indice as cmm
from .models import ArticoloPN, CartellaReportCMM, ImpostazioniQuoteCMM, MisuraCMM, QuotaCapacita, ReportCMM
from .tests_report_cmm import ArchivioBase


def _auto():
    return AuditLog.objects.filter(modulo="produzione", azione__startswith="auto_")


def _scritture_cartella(queries) -> list[str]:
    tabella = CartellaReportCMM._meta.db_table
    return [q["sql"] for q in queries if tabella in q["sql"] and q["sql"].lstrip().upper().startswith(("UPDATE", "INSERT"))]


class GiroSenzaAuditTests(ArchivioBase):
    def test_registro_op_prima_delle_analisi_e_analisi_a_tempo(self):
        """Le analisi possono riempire il giro (23/12/2026): gli OP si registrano prima e il tempo totale resta sotto i 15 minuti."""
        ordine, tempi = [], []

        def analisi(secondi, pn=None):
            ordine.append("analisi")
            tempi.append(secondi)
            return 0

        with mock.patch("produzione.ordini_report.aggiorna", side_effect=lambda: ordine.append("op") or {}), \
                mock.patch("produzione.articoli.aggiorna_cpk", side_effect=analisi):
            cmm.giro(13)
        self.assertEqual(ordine, ["op", "analisi", "analisi"])
        self.assertLessEqual(max(tempi), 14 * 60)

    def test_giro_e_analisi_non_scrivono_audit(self):
        for n in range(1, 4):
            self.scrivi(f"210_OP-2026-100_ZPN_SN00{n}_A.pdf", _pdf_report_sintetico(f"SN00{n}"))
        # le impostazioni delle quote (classe A) nascono una volta sola, alla prima lettura: non è una riga del giro
        ImpostazioniQuoteCMM.attuali()
        prima = _auto().count()
        esito = cmm.giro(1)
        self.assertEqual(esito["letti"], 3)
        self.assertTrue(MisuraCMM.objects.exists())
        for a in ArticoloPN.objects.all():
            articoli.analizza(a)
        self.assertTrue(ArticoloPN.objects.filter(pn="PN-ALFA-1", analisi_il__isnull=False).exists())
        self.assertTrue(QuotaCapacita.objects.filter(pn="PN-ALFA-1").exists())
        # un report sparito e uno cambiato: cancellazioni e riletture, sempre senza audit
        os.remove(os.path.join(self.cartella_op, "210_OP-2026-100_ZPN_SN001_A.pdf"))
        self.scrivi("210_OP-2026-100_ZPN_SN002_A.pdf", _pdf_report_sintetico("SN002") + b"\n%% cambiato")
        esito = cmm.giro(1)
        self.assertEqual((esito["tolti"], esito["letti"]), (1, 1))
        for a in ArticoloPN.objects.all():
            articoli.analizza(a)
        nuove = list(_auto().order_by("id")[prima:].values_list("azione", "dettaglio__model"))
        self.assertEqual(nuove, [])

    def test_modelli_del_giro_senza_listener(self):
        for modello in (CartellaReportCMM, ReportCMM, MisuraCMM, QuotaCapacita):
            self.assertEqual(audit_policy.classify(modello), "excluded", modello.__name__)
            # nessun listener = cancellazione veloce: una DELETE sola, senza leggere le righe una a una
            self.assertFalse(post_delete.has_listeners(modello), modello.__name__)

    def test_cancellazione_misure_in_una_query(self):
        self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        cmm.leggi_pn("PN-ALFA-1")
        r = ReportCMM.objects.get()
        self.assertGreater(r.misure.count(), 1)
        with CaptureQueriesContext(connection) as q:
            r.misure.all().delete()
        self.assertEqual(len(q), 1, [x["sql"] for x in q])
        self.assertTrue(q[0]["sql"].lstrip().upper().startswith("DELETE"))

    def test_cartella_senza_novita_una_scrittura_sola(self):
        self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        percorso = os.path.join(self.radice, "PN-ALFA-1")
        with CaptureQueriesContext(connection) as q:
            stat = cmm.leggi_cartella("PN-ALFA-1", percorso)
        self.assertEqual(stat["letti"], 1)
        # prima lettura: creazione, «in lettura dal» e la scrittura finale
        self.assertEqual(len(_scritture_cartella(q)), 3, _scritture_cartella(q))
        letta = CartellaReportCMM.objects.get(percorso=percorso)
        self.assertIsNotNone(letta.letta_il)
        self.assertIsNone(letta.in_lettura_dal)

        with CaptureQueriesContext(connection) as q:
            stat = cmm.leggi_cartella("PN-ALFA-1", percorso)
        self.assertEqual((stat["letti"], stat["invariati"]), (0, 1))
        scritture = _scritture_cartella(q)
        self.assertEqual(len(scritture), 1, scritture)                 # solo «letta il», che ordina il giro
        self.assertIn("letta_il", scritture[0])
        for campo in ("in_lettura_dal", "errore", '"pn"'):
            self.assertNotIn(campo, scritture[0].split("WHERE")[0])
        dopo = CartellaReportCMM.objects.get(percorso=percorso)
        self.assertGreaterEqual(dopo.letta_il, letta.letta_il)

    def test_cartella_fuori_tempo_nessuna_scrittura(self):
        import time

        self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        percorso = os.path.join(self.radice, "PN-ALFA-1")
        cmm.leggi_cartella("PN-ALFA-1", percorso)
        with CaptureQueriesContext(connection) as q:
            stat = cmm.leggi_cartella("PN-ALFA-1", percorso, time.monotonic() - 1)
        self.assertFalse(stat["completa"])
        self.assertEqual(_scritture_cartella(q), [])

    def test_lettura_rimasta_a_meta_si_chiude(self):
        self.scrivi("210_OP-2026-100_ZPN_SN001_A.pdf", _pdf_report_sintetico("SN001"))
        percorso = os.path.join(self.radice, "PN-ALFA-1")
        cmm.leggi_cartella("PN-ALFA-1", percorso)
        from django.utils import timezone

        CartellaReportCMM.objects.filter(percorso=percorso).update(in_lettura_dal=timezone.now(), errore="Cartella non leggibile")
        cmm.leggi_cartella("PN-ALFA-1", percorso)
        c = CartellaReportCMM.objects.get(percorso=percorso)
        self.assertEqual((c.in_lettura_dal, c.errore), (None, ""))


class ArticoloAuditTests(ArchivioBase):
    def test_riepilogo_calcolato_ignorato_anagrafica_a_mano_tracciata(self):
        a = ArticoloPN.objects.create(pn="PN-ALFA-1", origine="manuale")
        prima = _auto().count()
        # come il giro: solo campi di riepilogo
        a.cpk_peggiore, a.quote_non_capaci, a.salute, a.n_report, a.andamento = 1.21, 2, 77, 9, "1,2,3"
        a.save()
        self.assertEqual(_auto().count(), prima)
        # dalla scheda del P/N: una riga, con i soli campi compilati dalla persona
        r = self.client.post(reverse("produzione:pn_anagrafica", args=["PN-ALFA-1"]),
                             {"descrizione": "Staffa di prova", "cliente": "Cliente Alfa", "stato": ""})
        self.assertEqual(r.status_code, 302)
        righe = list(_auto().order_by("id")[prima:])
        self.assertEqual([x.azione for x in righe], ["auto_update"])
        self.assertEqual(righe[0].dettaglio["model"], "ArticoloPN")
        self.assertEqual(set(righe[0].dettaglio["modifiche"]) - {"modificato_da_id"}, {"descrizione", "cliente"})

    def test_campi_ignorati_esistono_e_non_coprono_l_anagrafica(self):
        campi = audit_policy.IGNORED_FIELDS["produzione.articolopn"]
        self.assertTrue(set(articoli.CAMPI_RIEPILOGO) <= campi)
        self.assertTrue({"cpk_peggiore", "quote_non_capaci", "quote_deriva", "quote_fuori_ultimo", "rischio_max", "salute",
                         "analisi_il", "analisi_finestra", "da_rifare"} <= campi)
        self.assertFalse(campi & {"descrizione", "cliente", "disegno", "revisione", "materiale", "famiglia", "stato", "note",
                                  "origine", "pn"})
