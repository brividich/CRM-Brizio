"""Disegno ballonato (anteprima): lettura dei numeri in un cerchio, doppio controllo con l'AI, completezza, storico.
Disegno PDF inventato, AI finta."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from . import ballon_lettore as lettore
from . import disegni_ballon as db
from .models import DisegnoBallonato, PosizioneBallon, QuotaCapacita
from .tests import ProduzioneBase
from .tests_quote_migliorie import QuoteBase

PN = "PN-ALFA-1"


def _pdf(percorso: str) -> None:
    """Pagina 600×400: «12» in un cerchio, «13» in due cerchi, «14» senza cerchio, più testo qualunque."""
    import fitz

    doc = fitz.open()
    pg = doc.new_page(width=600, height=400)
    for (x, y), testo in (((100, 100), "12"), ((300, 100), "13"), ((400, 300), "13")):
        pg.draw_circle(fitz.Point(x, y), 11)
        pg.insert_text((x - 6, y + 4), testo, fontsize=10)
    pg.insert_text((200, 250), "14", fontsize=10)
    pg.insert_text((20, 380), " ".join(f"NOTA{i}" for i in range(30)), fontsize=6)
    doc.save(percorso)


class NumeroTests(SimpleTestCase):
    def test_numero_dal_nome_della_quota(self):
        self.assertEqual(db.numero_da_nome("012,01 Pos D"), "12")
        self.assertEqual(db.numero_da_nome("12,00 Diam L"), "12")
        self.assertEqual(db.numero_da_nome("142A,00 Planarità"), "142A")
        self.assertEqual(db.numero_da_nome("Dia_Cerchio5"), "")
        self.assertEqual(db.numero_da_nome("000,00"), "")

    def test_lettura_ai_normalizzata(self):
        self.assertEqual(db.normalizza_numero(" 022 "), "22")
        self.assertEqual(db.normalizza_numero("NO"), "")
        self.assertEqual(db.normalizza_numero("183.00"), "")
        self.assertEqual(db.normalizza_numero("2:2"), "")      # 15/12: sul ballon 32 l'AI rispondeva «2:2»


class DisegnoBase(ProduzioneBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.radice = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.radice, True)
        os.makedirs(os.path.join(self.radice, PN, "BALLONATI"))
        _pdf(os.path.join(self.radice, PN, "BALLONATI", "BALLONATO PN-ALFA-1.pdf"))
        impostazioni = override_settings(PRODUZIONE_DISEGNI_ROOT=self.radice, OLLAMA_BASE_URL="http://ai.finta", SMO_AI_MODELLO_VISIONE="finto",
                                         PRODUZIONE_BALLON_LETTORE_DIR="")
        impostazioni.enable()
        self.addCleanup(impostazioni.disable)
        for i, nome in enumerate(("12,00 Diam A", "13,00 Pos B", "014,01 Planarità", "Senza numero")):
            QuotaCapacita.objects.create(pn=PN, prog="PRG_A", quota_id=f"Q{i}", nome=nome, caratteristica=nome, nominale=1.0)

    def azione(self, **corpo):
        return self.client.post(reverse("produzione:api_disegno_azione"), json.dumps({"pn": PN, **corpo}), content_type="application/json")


class LetturaTests(DisegnoBase):
    def test_solo_il_numero_in_un_cerchio_una_volta(self):
        d = db.leggi(PN)
        self.assertEqual((d.tipo, d.pagine, d.errore), ("testo", [[600.0, 400.0]], ""))
        attive = {p.numero: p for p in PosizioneBallon.objects.filter(disegno=d, attiva=True)}
        self.assertEqual(list(attive), ["12"])                 # 13 due volte, 14 senza cerchio: da mettere a mano
        self.assertAlmostEqual(attive["12"].x, 100, delta=1)
        self.assertEqual(attive["12"].fonte, "pdf")
        st = db.stato(PN)
        self.assertEqual([r["n"] for r in st["numeri"]], ["12", "13", "14"])
        self.assertEqual((st["fatti"], st["totale"], st["completo"]), (1, 3, False))

    def test_proposte_per_chi_posiziona(self):
        d = db.leggi(PN)
        self.assertEqual(len(db.proposte(d, "13")), 2)
        self.assertEqual(len(db.proposte(d, "14")), 1)

    def test_disegno_mancante(self):
        shutil.rmtree(os.path.join(self.radice, PN))
        cache.clear()
        d = db.leggi(PN)
        self.assertEqual(d.percorso, "")
        self.assertIn("non c'è un disegno ballonato", d.errore)


class PreparazioneTests(DisegnoBase):
    def test_metti_con_ai_che_conferma(self):
        with mock.patch.object(db, "leggi_ai", return_value="14"):
            r = self.azione(azione="metti", numero="14", pagina=0, x=205, y=247)
        self.assertEqual(r.json()["esito"], "valida")
        p = PosizioneBallon.objects.get(numero="14", attiva=True)
        self.assertEqual((p.fonte, p.creata_da, p.lettura_ai, p.confermata_diversa), ("mano", self.admin, "14", False))

    def test_ai_che_legge_altro_chiede_conferma(self):
        with mock.patch.object(db, "leggi_ai", return_value="183.00"):
            r = self.azione(azione="metti", numero="14", pagina=0, x=50, y=50)
            self.assertEqual(r.json()["esito"], "chiedi")
            self.assertTrue(r.json()["ritaglio"])
            self.assertFalse(PosizioneBallon.objects.filter(numero="14").exists())
            r = self.azione(azione="metti", numero="14", pagina=0, x=50, y=50, conferma=True)
        self.assertEqual(r.json()["esito"], "valida")
        self.assertTrue(PosizioneBallon.objects.get(numero="14", attiva=True).confermata_diversa)

    def test_ai_spenta_resta_da_verificare_e_non_completa(self):
        with mock.patch.object(db, "leggi_ai", side_effect=db.AINonDisponibile("giù")):
            self.azione(azione="metti", numero="13", pagina=0, x=300, y=100)
            self.azione(azione="metti", numero="14", pagina=0, x=205, y=247)
        st = db.stato(PN)
        self.assertEqual({r["n"]: r["stato"] for r in st["numeri"]}, {"12": "valida", "13": "verifica", "14": "verifica"})
        self.assertFalse(st["completo"])
        with mock.patch.object(db, "leggi_ai", side_effect=["13", "NO"]):
            self.assertEqual(self.azione(azione="riverifica").json()["confermate"], 1)
        self.assertEqual(PosizioneBallon.objects.get(numero="14", attiva=True).stato, "verifica")

    def test_spostare_tiene_lo_storico(self):
        with mock.patch.object(db, "leggi_ai", return_value="13"):
            self.azione(azione="metti", numero="13", pagina=0, x=300, y=100)
            self.azione(azione="metti", numero="13", pagina=0, x=400, y=300)
        righe = list(PosizioneBallon.objects.filter(numero="13").order_by("creata_il", "pk"))
        self.assertEqual([r.attiva for r in righe], [False, True])
        self.assertEqual(righe[0].tolta_da, self.admin)

    def test_numero_che_non_e_una_quota_cmm(self):
        db.leggi(PN)
        r = self.azione(azione="metti", numero="99", pagina=0, x=10, y=10)
        self.assertEqual(r.status_code, 400)

    def test_punto_fuori_pagina(self):
        db.leggi(PN)
        with mock.patch.object(db, "leggi_ai", return_value="14"):
            r = self.azione(azione="metti", numero="14", pagina=0, x=900, y=10)
        self.assertEqual(r.status_code, 400)


class VisibilitaTests(DisegnoBase):
    def _operatore(self):
        from tasks.tests_utils import _create_user_with_legacy

        self.client.force_login(_create_user_with_legacy(username="prod-op3", legacy_user_id=684, role_id=2, role_name="operatore"))

    def test_si_mostra_a_tutti_con_quello_che_ricava_da_solo(self):
        # nessun passo manuale: il disegno si vede subito con i ballon messi in automatico, gli altri numeri senza punto
        db.leggi(PN)
        self._operatore()
        with mock.patch("produzione.views.request_has_permission_code", side_effect=lambda r, c: c != "produzione.quote.manage"):
            st = self.client.get(reverse("produzione:api_disegno"), {"pn": PN}).json()
            self.assertEqual((st["pagine"], st["completo"], st["puo_preparare"], st["sul_disegno"]), ([[600.0, 400.0]], False, False, 1))
            self.assertEqual(self.client.get(reverse("produzione:api_disegno_pagina"), {"pn": PN, "p": 0}).status_code, 200)
            self.assertEqual(self.azione(azione="assente", numero="13").status_code, 403)      # correggere resta di chi gestisce

    def test_completo_si_mostra_a_tutti(self):
        db.leggi(PN)
        d = DisegnoBallonato.objects.get(pn=PN)
        with mock.patch.object(db, "leggi_ai", return_value="14"):
            db.metti(d, "14", 0, 205, 247, self.admin)
        db.non_sul_disegno(d, "13", self.admin)
        self._operatore()
        with mock.patch("produzione.views.request_has_permission_code", side_effect=lambda r, c: c != "produzione.quote.manage"):
            st = self.client.get(reverse("produzione:api_disegno"), {"pn": PN}).json()
            self.assertTrue(st["completo"])
            self.assertEqual(st["pagine"], [[600.0, 400.0]])
            img = self.client.get(reverse("produzione:api_disegno_pagina"), {"pn": PN, "p": 0})
        self.assertEqual((img.status_code, img["Content-Type"]), (200, "image/png"))



def _scansione(percorso: str) -> None:
    """Scansione inventata (solo immagine, A4 orizzontale): ballon «12» e «14» come anelli a mano, una linea e un
    rettangolo che non sono ballon."""
    import io

    import fitz
    from PIL import Image, ImageDraw, ImageFont

    k = 200 / 72
    im = Image.new("L", (int(600 * k), int(400 * k)), 255)
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(int(9 * k))
    for (x, y), testo in (((100, 100), "12"), ((400, 300), "14")):
        r = 12 * k
        d.ellipse([x * k - r, y * k - r, x * k + r, y * k + r], outline=0, width=4)
        d.text((x * k, y * k), testo, fill=0, font=font, anchor="mm")
    # «16»: ovale toccato dalla linea di richiamo (contorno esterno non tondo, interno sì)
    d.ellipse([200 * k, 280 * k, 236 * k, 304 * k], outline=0, width=4)
    d.text((218 * k, 292 * k), "16", fill=0, font=font, anchor="mm")
    d.line([236 * k, 292 * k, 300 * k, 340 * k], fill=0, width=3)
    d.line([20 * k, 200 * k, 580 * k, 200 * k], fill=0, width=3)
    d.rectangle([250 * k, 60 * k, 330 * k, 120 * k], outline=0, width=3)
    b = io.BytesIO()
    im.save(b, "PNG")
    doc = fitz.open()
    doc.new_page(width=600, height=400).insert_image(fitz.Rect(0, 0, 600, 400), stream=b.getvalue())
    doc.save(percorso)


class ScansioneTests(DisegnoBase):
    """Scansione: OpenCV trova i cerchi, l'AI (finta) legge il numero, restano solo proposte."""

    def setUp(self):
        super().setUp()
        self.file = os.path.join(self.radice, PN, "BALLONATI", "BALLONATO PN-ALFA-1.pdf")
        _scansione(self.file)
        self.coda = mock.patch("django_q.tasks.async_task")
        self.accodati = self.coda.start()
        self.addCleanup(self.coda.stop)

    def test_cerchi_trovati_sulla_scansione(self):
        import fitz

        with fitz.open(self.file) as doc:
            c = db.cerchi_scansione(doc)
        punti = sorted((round(x), round(y)) for _p, x, y, _r in c)
        self.assertEqual(len(c), 3, punti)
        self.assertTrue(all(abs(x - ax) <= 3 and abs(y - ay) <= 3 for (x, y), (ax, ay) in zip(punti, [(100, 100), (218, 292), (400, 300)])), punti)

    def test_ritaglio_ballon_centrato_e_mascherato(self):
        import cv2
        import fitz
        import numpy as np

        doc = fitz.open()
        pg = doc.new_page(width=300, height=300)
        pg.draw_circle((100, 100), 10, color=(0.6, 0.6, 0.6), width=1)               # matita chiara
        pg.draw_rect(fitz.Rect(118, 90, 130, 110), color=(0, 0, 0), fill=(0, 0, 0))  # testo vicino
        g = cv2.imdecode(np.frombuffer(db.ritaglio_ballon(pg, 100, 100, 10), np.uint8), cv2.IMREAD_GRAYSCALE)
        h, w = g.shape
        self.assertTrue((g[:, int(w * 0.92):] == 255).all())                          # fuori dal cerchio: bianco
        self.assertLess(int(g[h // 2, int(w * (0.5 + 10 / 32))]), 120)                # l'anello chiaro diventa scuro

    def test_ricerca_in_background_e_proposte(self):
        d = db.leggi(PN)
        self.assertEqual((d.tipo, d.ricerca_stato), ("immagine", "coda"))
        self.assertEqual(self.accodati.call_args[0][:2], ("produzione.tasks.run_cerca_ballon", PN))
        self.assertFalse(PosizioneBallon.objects.filter(disegno=d).exists())        # una scansione non mette niente da sola
        # due letture per candidato (la seconda solo se la prima è un numero): uguali → sicura, diverse → due incerte
        letture = iter(["012", "12", "Il numero è 99", "54", "254"])
        with mock.patch.object(db, "leggi_ai", side_effect=lambda png: next(letture)):
            esito = db.cerca_passo(PN)
        self.assertEqual((esito["stato"], esito["letti"], esito["proposte"]), ("fatta", 3, 3))
        d.refresh_from_db()
        c0, c2 = d.ricerca_candidati[0], d.ricerca_candidati[2]
        self.assertEqual(db.proposte(d, "12"), [[0, c0[1], c0[2], 1]])
        self.assertEqual(db.proposte(d, "54"), [[0, c2[1], c2[2], 0]])
        self.assertEqual(db.proposte(d, "254"), [[0, c2[1], c2[2], 0]])
        self.assertEqual(db.proposte(d, "99"), [])                                   # risposta che non è solo un numero
        # il 12 (due letture uguali, unico punto, numero CMM) va da solo sul disegno; il 54/254 incerto no
        self.assertEqual(list(PosizioneBallon.objects.filter(disegno=d, attiva=True).values_list("numero", "fonte")), [("12", "ai")])
        st = self.client.get(reverse("produzione:api_disegno"), {"pn": PN}).json()["ricerca"]
        self.assertEqual((st["stato"], st["proposte"], st["sicure"]), ("fatta", 1, 1))   # solo i numeri CMM

    def test_automatiche_solo_se_sicure_e_uniche(self):
        p = lambda pg, x, n, s=1: [pg, x, 10.0, n, s]
        numeri = {"12", "13", "14", "15", "16"}
        prop = [p(0, 10, "12"),                                   # sicura, unica → sì
                p(0, 50, "13"), p(0, 90, "13"),                   # due punti → no
                p(0, 130, "14"), p(0, 170, "14", 0),              # sicura ma letta incerta altrove → no
                p(0, 210, "15"), p(0, 212, "16"),                 # stesso punto, due numeri sicuri → nessuno
                p(0, 250, "99")]                                  # non è un numero CMM
        self.assertEqual(db.automatiche(prop, numeri), {"12": [0, 10, 10.0]})

    def test_correzione_vince_sulla_lettura(self):
        d = db.leggi(PN)
        letture = iter(["12", "12", "NO", "NO"])
        with mock.patch.object(db, "leggi_ai", side_effect=lambda png: next(letture)):
            db.cerca_passo(PN)
        db.togli(d, "12", self.admin)                             # una persona lo toglie: la rilettura non lo rimette
        d.refresh_from_db()
        self.assertEqual(db.metti_automatiche(d), 0)
        self.assertFalse(PosizioneBallon.objects.filter(disegno=d, attiva=True).exists())

    def test_una_sola_lettura_non_basta(self):
        db.leggi(PN)
        letture = iter(["12", "NO", "NO", "NO"])
        with mock.patch.object(db, "leggi_ai", side_effect=lambda png: next(letture)):
            self.assertEqual(db.cerca_passo(PN)["proposte"], 0)

    def test_ai_che_non_risponde_ferma_la_ricerca(self):
        db.leggi(PN)
        with mock.patch.object(db, "leggi_ai", side_effect=db.AINonDisponibile("spenta")):
            self.assertEqual(db.cerca_passo(PN)["stato"], "errore")
        self.assertIn("non risponde", DisegnoBallonato.objects.get(pn=PN).ricerca_errore)

    def test_passo_a_tempo_riaccoda_il_seguito(self):
        db.leggi(PN)
        with mock.patch.object(db, "leggi_ai", return_value="NO"):
            esito = db.cerca_passo(PN, secondi=0)
        self.assertEqual((esito["stato"], esito["letti"]), ("corso", 0))
        self.assertEqual(self.accodati.call_count, 2)

    def test_file_nuovo_azzera_le_proposte(self):
        d = db.leggi(PN)
        with mock.patch.object(db, "leggi_ai", return_value="12"):
            db.cerca_passo(PN)
        os.utime(self.file, (1, 1))
        d = db.leggi(PN)
        self.assertEqual((d.ricerca_stato, d.ricerca_proposte), ("coda", []))

    def _col_lettore(self, terza_e_quarta, **kw):
        """«12» sicuro dall'AI; il lettore (finto) vede il 13 sul secondo cerchio e l'AI rilegge solo lì."""
        db.leggi(PN)
        letture = iter(["12", "12", "NO", "NO", *terza_e_quarta])

        def cerca(doc, cand, numeri, messi):
            self.assertEqual(set(messi), {"12"})
            return [[*cand[1][:3], "13"]]

        with mock.patch.object(db, "leggi_ai", side_effect=lambda png: next(letture)), mock.patch.object(lettore, "cerca", side_effect=cerca):
            self.assertEqual(db.cerca_passo(PN, **kw)["stato"], "fatta")
        d = DisegnoBallonato.objects.get(pn=PN)
        return d, sorted(PosizioneBallon.objects.filter(disegno=d, attiva=True).values_list("numero", flat=True))

    def test_lettore_e_ai_d_accordo(self):
        d, messi = self._col_lettore(["NO", "13"])                # basta una delle due letture
        self.assertEqual(messi, ["12", "13"])
        self.assertEqual(db.proposte(d, "13"), [[*d.ricerca_candidati[1][:3], 1]])

    def test_lettore_da_solo_non_basta(self):
        d, messi = self._col_lettore(["15", "NO"])
        self.assertEqual(messi, ["12"])
        self.assertEqual(db.proposte(d, "13"), [])                # punto scartato: non è nemmeno una proposta
        self.assertEqual(self.client.get(reverse("produzione:api_disegno"), {"pn": PN}).json()["ricerca"]["proposte"], 1)

    def test_senza_reti_restano_le_due_letture_uguali(self):
        db.leggi(PN)
        letture = iter(["12", "12", "NO", "NO"])
        with mock.patch.object(db, "leggi_ai", side_effect=lambda png: next(letture)), self.assertLogs("produzione.disegni_ballon", "WARNING"):
            self.assertEqual(db.cerca_passo(PN)["stato"], "fatta")
        self.assertEqual(list(PosizioneBallon.objects.filter(attiva=True).values_list("numero", flat=True)), ["12"])

    def test_secondo_sguardo_interrotto_riprende(self):
        cand = [[0, 10.0, 10.0, 8.0], [0, 50.0, 10.0, 8.0]]
        prop = [[0, 10.0, 10.0, "13", db.SCARTATA]]
        chiamate = []
        with mock.patch.object(lettore, "cerca", return_value=[[0, 10.0, 10.0, "13"], [0, 50.0, 10.0, "14"]]), \
                mock.patch.object(db, "ritaglio_ballon", return_value=b""), \
                mock.patch.object(db, "leggi_ai", side_effect=lambda png: chiamate.append(1) or "14"):
            self.assertFalse(db._secondo_sguardo([None], cand, prop, {"13", "14"}, 0))
            self.assertTrue(db._secondo_sguardo([None], cand, prop, {"13", "14"}, float("inf")))
        self.assertEqual((len(chiamate), prop[-1]), (1, [0, 50.0, 10.0, "14", db.LETTORE]))

    def test_pulsante_cerca(self):
        db.leggi(PN)
        self.assertEqual(self.azione(azione="cerca").json()["esito"], "in coda")


class LettoreTests(SimpleTestCase):
    """Regole del lettore dedicato su probabilità inventate (le reti vere stanno solo nella cartella interna)."""

    punti = [[0, 100.0, 100.0, 10], [0, 160.0, 100.0, 10], [0, 900.0, 100.0, 10]]
    numeri = ["12", "13", "14"]

    def scegli(self, *righe):
        import numpy as np

        return lettore.scegli(self.punti, self.numeri, np.log(np.array(righe)), {"12": [0, 100.0, 100.0]})

    def test_numero_netto_e_vicino(self):
        self.assertEqual(self.scegli([.9, .01, .01], [.01, .9, .01], [.01, .01, .05]), [[0, 160.0, 100.0, "13"]])

    def test_incerto_fra_due_numeri(self):
        self.assertEqual(self.scegli([.9, .01, .01], [.01, .5, .45], [.01, .01, .01]), [])

    def test_stesso_numero_in_due_punti(self):
        self.assertEqual(self.scegli([.9, .01, .01], [.01, .9, .01], [.01, .8, .01]), [])

    def test_lontano_dai_numeri_prossimi(self):
        self.assertEqual(self.scegli([.9, .01, .01], [.01, .01, .01], [.01, .9, .01]), [])

    def test_punto_gia_occupato(self):
        self.assertEqual(self.scegli([.01, .9, .01], [.01, .01, .01], [.01, .01, .01]), [])

    def test_probabilita_ctc(self):
        import numpy as np

        lp = np.full((1, 19, 4), 1e-6)
        for t, segno in enumerate((2, 2, 0, 2)):                  # «1», «1», niente, «1» → 11
            lp[0, segno, t] = 1.0
        self.assertGreater(float(np.exp(lettore._ctc(np.log(lp), "11"))[0]), 0.99)
        self.assertLess(float(np.exp(lettore._ctc(np.log(lp), "1"))[0]), 0.01)

    def test_cartella_assente_o_vuota(self):
        vuota = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, vuota, True)
        for cartella in ("", vuota, os.path.join(vuota, "manca")):
            with override_settings(PRODUZIONE_BALLON_LETTORE_DIR=cartella), self.assertRaises(FileNotFoundError):
                lettore._reti()


class PaginaTests(QuoteBase):
    def test_scheda_nella_pagina_analisi(self):
        self.report("SN1", [("12,00 D10", 10.0, 10.0, 0.02, -0.02)])
        with override_settings(PRODUZIONE_DISEGNI_ROOT="C:/finto"):
            pagina = self.client.get(reverse("produzione:pn_quote"), {"pn": PN})
        self.assertContains(pagina, 'data-tab="disegno"')
        self.assertContains(pagina, "anteprima")
        with override_settings(PRODUZIONE_DISEGNI_ROOT=""):
            self.assertNotContains(self.client.get(reverse("produzione:pn_quote"), {"pn": PN}), 'data-tab="disegno"')
