"""Lettura delle righe di un protocollo ZEISS (PiWeb/CALYPSO) da uno screenshot.

Le righe di testo sono quelle restituite davvero da Tesseract su catture di protocolli
(valori tecnici, nessun dato personale), compresi gli errori tipici dell'OCR.
"""
from __future__ import annotations

import shutil
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from anomalie import report_cmm as rc

User = get_user_model()

RIGHE_OCR = [
    "DIMENSIONE DEI DENTI",
    "Length",
    "m 178,00 9? 4 0539 40000 0,1000 0,0000 0,0539 | : |",       # virgola letta come spazio
    "® 175,00 Y 0,3025 0,0000 02500 00000 03025 00525",           # virgole perse + eccedenza
    "Paralaism",
    "® 176,00 J/ 0,0057 0,0000 0,1000 0,0000 0,0057",
    "m 178,02 e 3,9910 4,0000 01000 00000 -0,0000 _ 0:0090",      # scostamento letto male
    "m 17503 Y 0,3316 0,0000 02500 00000 03316 _ 20816",          # nome senza virgola
    "W 141,00 Dist M-N of 12519842 12520000 02500 -0.2500 -0,0158 .,",
    "® 163,01 DiaG e 69,0570 69,0000 0,0300 0,0000 0,0570 9,0270",
    "FORI o 8.050-8.070 LATO PIANO N",
    "® 170,00 Dia C %) 8,0854 80760 00100 00000 00094",
]


class LetturaRigheTests(SimpleTestCase):
    def setUp(self):
        self.righe = {r["nome"].split()[0]: r for r in rc.righe_da_testo(RIGHE_OCR)}

    def test_righe_e_nomi(self):
        self.assertEqual(list(self.righe), ["178,00", "175,00", "176,00", "178,02", "175,03", "141,00", "163,01", "170,00"])
        self.assertEqual(self.righe["141,00"]["nome"], "141,00 Dist M-N")
        self.assertEqual(self.righe["170,00"]["nome"], "170,00 Dia C")

    def test_valori_corretti_anche_senza_virgola(self):
        r = self.righe["178,00"]
        self.assertEqual((r["misurato"], r["nominale"], r["tol_sup"], r["tol_inf"]), (4.0539, 4.0, 0.1, 0.0))
        self.assertEqual(self.righe["175,00"]["tol_sup"], 0.25)
        self.assertEqual(self.righe["141,00"]["misurato"], 1251.9842)

    def test_scostamento_letto_male_da_verificare(self):
        r = self.righe["178,02"]
        self.assertTrue(r["da_verificare"])
        self.assertEqual(r["scostamento"], -0.009)
        self.assertFalse(self.righe["178,00"]["da_verificare"])

    def test_tipo_da_etichetta_storpiata_o_dal_nome(self):
        self.assertEqual(self.righe["178,00"]["tipo"], "length")
        self.assertEqual(self.righe["176,00"]["tipo"], "parallelism")
        self.assertEqual(self.righe["163,01"]["tipo"], "diameter")   # «Dia» nel nome
        self.assertEqual(self.righe["141,00"]["tipo"], "distance")

    def test_sezione(self):
        self.assertEqual(self.righe["178,00"]["sezione"], "Dimensione Dei Denti")
        self.assertEqual(self.righe["170,00"]["sezione"], "Fori O 8.050-8.070 Lato Piano N")


class RigheDaParoleTests(SimpleTestCase):
    def test_righe_vicine_non_si_uniscono(self):
        # (centro_y, altezza, x, testo): due righe del protocollo a 20 px, etichetta piccola in mezzo
        parole = [(10, 14, 10, "178,00"), (11, 14, 300, "4,0539"), (10, 14, 400, "4,0000"),
                  (21, 6, 200, "Position"),
                  (30, 14, 10, "175,00"), (31, 14, 300, "0,3025"), (29, 14, 400, "0,0000")]
        self.assertEqual(rc.righe_da_parole(parole), ["178,00 4,0539 4,0000", "Position", "175,00 0,3025 0,0000"])

    def test_tipo_dal_simbolo_letto_come_testo(self):
        righe = rc.righe_da_testo([
            "m 175,00 Q 0,3025 0,0000 0,2500 0,0000 0,3025 '",
            "m 178,00 ? 4,0539 4,0000 0,1000 0,0000 0,0539",
            "m 178,01 L:If 4,0499 4,0000 0,1000 0,0000 0,0499",
            "m 176,00 // 0,0057 0,0000 0,1000 0,0000 0,0057",
        ])
        self.assertEqual([r["tipo"] for r in righe], ["position", "length", "length", "parallelism"])

    def test_etichetta_spezzata(self):
        righe = rc.righe_da_testo(["T engh e", "m 178,03 9 4,0554 4,0000 0,1000 0,0000 0,0554"])
        self.assertEqual(righe[0]["tipo"], "length")

    def test_doppioni_fra_le_due_letture(self):
        a = {"nome": "178,00", "tipo": "length", "misurato": 4.0539, "nominale": 4.0, "tol_sup": 0.1, "tol_inf": 0.0,
             "scostamento": 0.0539, "da_verificare": False}
        b = {**a, "nome": "176,00"}  # stesso valore, nome letto male nella seconda lettura
        self.assertEqual(len(rc.unisci_letture([a], [b])), 1)


class PropostaMisuraTests(SimpleTestCase):
    def test_minmax_e_fuori(self):
        p = rc.proposta_misura({"nome": "163,01 Dia G", "tipo": "diameter", "misurato": 69.057, "nominale": 69.0,
                                "tol_sup": 0.03, "tol_inf": 0.0, "scostamento": 0.057, "sezione": "Diametro G"})
        self.assertEqual((p["car"], p["modo"], p["a"], p["b"], p["ril"]), ("diametro", "minmax", "69", "69.03", "69.057"))
        self.assertTrue(p["fuori"])
        self.assertEqual(p["dove"], "car. 163,01 Dia G · Diametro G")

    def test_geometrica_max_e_tolleranza_negativa_senza_segno(self):
        g = rc.proposta_misura({"nome": "175,00", "tipo": "position", "misurato": 0.3025, "nominale": 0.0,
                                "tol_sup": 0.25, "tol_inf": 0.0, "scostamento": 0.3025})
        self.assertEqual((g["car"], g["modo"], g["a"]), ("posizione", "max", "0.25"))
        q = rc.proposta_misura({"nome": "141,00", "tipo": "distance", "misurato": 1251.9842, "nominale": 1252.0,
                                "tol_sup": 0.25, "tol_inf": 0.25, "scostamento": -0.0158})
        self.assertEqual((q["a"], q["b"]), ("1251.75", "1252.25"))  # -0,25 anche se l'OCR perde il segno
        self.assertFalse(q["fuori"])

    def test_unisci_letture_tiene_la_riga_coerente(self):
        buona = {"nome": "178,01", "tipo": "", "misurato": 4.0188, "nominale": 4.0, "tol_sup": 0.1, "tol_inf": 0.0,
                 "scostamento": 0.0188, "da_verificare": False, "sezione": "S"}
        cattiva = {**buona, "tol_sup": 0.0, "tipo": "length"}
        unite = rc.unisci_letture([cattiva], [buona])
        self.assertEqual(len(unite), 1)
        self.assertEqual(unite[0]["tol_sup"], 0.1)
        self.assertEqual(unite[0]["tipo"], "length")


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class EndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(username="cmm-op", password="pass12345", email="c@example.local")
        self.client.force_login(self.user)
        self.url = reverse("api_anomalie_report_cmm_leggi")

    def test_proposte_senza_salvare_l_immagine(self):
        finto = {"righe": [{"car": "diametro", "fuori": True}], "testo": ["x"]}
        with patch("anomalie.report_cmm.leggi_screenshot", return_value=finto) as leggi, \
                patch("anomalie.views._can_create_anomalie_for_op", return_value=True):
            r = self.client.post(self.url, {"op_id": "OP/2026/0001",
                                            "immagine": SimpleUploadedFile("r.png", b"\x89PNG", "image/png")})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["righe"], finto["righe"])
        leggi.assert_called_once()

    def test_permesso_e_parametri(self):
        with patch("anomalie.views._can_create_anomalie_for_op", return_value=False), \
                patch("anomalie.controllo_views._op_ancora_da_creare", return_value=False):
            r = self.client.post(self.url, {"op_id": "OP/2026/0001",
                                            "immagine": SimpleUploadedFile("r.png", b"x", "image/png")})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.post(self.url, {}).status_code, 400)

    def test_errore_leggibile(self):
        with patch("anomalie.report_cmm.leggi_screenshot", side_effect=rc.ErroreReport("Tesseract non installato")), \
                patch("anomalie.views._can_create_anomalie_for_op", return_value=True):
            r = self.client.post(self.url, {"op_id": "OP/2026/0001",
                                            "immagine": SimpleUploadedFile("r.png", b"x", "image/png")})
        self.assertEqual(r.status_code, 422)
        self.assertIn("Tesseract", r.json()["error"])


class OcrVeroTests(SimpleTestCase):
    """Con Tesseract installato: un'immagine sintetica di una riga del protocollo."""

    def test_riga_disegnata(self):
        from anagrafica.services.referti_ocr import percorso_tesseract

        if not percorso_tesseract() and not shutil.which("tesseract"):
            self.skipTest("Tesseract non installato")
        import io

        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGB", (1100, 90), "white")
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 22)
        except OSError:
            font = ImageFont.load_default()
        d.text((10, 10), "DIAMETRO F - PIANO M", fill="black", font=font)
        d.text((10, 50), "196,00      131,3309    131,3610    0,0250    0,0000    -0,0301", fill="black", font=font)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        righe = rc.leggi_screenshot(buf.getvalue())["righe"]
        self.assertEqual(len(righe), 1)
        self.assertEqual((righe[0]["ril"], righe[0]["a"], righe[0]["b"]), ("131.3309", "131.361", "131.386"))
        self.assertTrue(righe[0]["fuori"])


def _pdf_report_sintetico(seriale="SN00001", odl="OP/2026/0001", titolo_lungo=False) -> bytes:
    """PDF con la disposizione del report CALYPSO «Mod. 009 - CMM» (valori inventati)."""
    import fitz

    doc = fitz.open()
    pagina = doc.new_page(width=595, height=842)

    def scrivi(x, y, testo):
        pagina.insert_text((x, y), testo, fontsize=8)

    scrivi(28, 92, "Part Program Name"); scrivi(482, 92, "Date")
    scrivi(28, 108, "PRG_PROVA_REV0"); scrivi(482, 108, "01/01/2026")
    scrivi(28, 126, "Part Number"); scrivi(156, 126, "Working Sheet"); scrivi(269, 126, "Description")
    scrivi(28, 142, "PN-PROVA"); scrivi(156, 142, odl); scrivi(269, 142, "PEZZO DI PROVA")
    scrivi(28, 163, "Inspector"); scrivi(156, 163, "Serial Number")
    scrivi(28, 179, "ROSSI P."); scrivi(156, 179, seriale)
    for x, t in ((34, "Name"), (215, "ID"), (261, "Actual"), (320, "Nominal"), (377, "Pos"), (396, "Tol"),
                 (428, "Neg"), (447, "Tol"), (486, "Diff"), (536, "+/-")):
        scrivi(x, 204, t)
    scrivi(28, 230, "DIAMETRI ESTERNI")

    def riga(y, nome, tipo, att, nom, pos, neg, diff, ecc=None):
        scrivi(210, y - 8, tipo)
        if ecc:
            scrivi(526, y - 5, ecc)
        scrivi(51, y, nome)
        for x, v in ((261, att), (324, nom), (379, pos), (430, neg), (479, diff)):
            scrivi(x, y, v)

    riga(252, "178,00", "Length", "4,0309", "4,0000", "0,1000", "0,0000", "0,0309")
    riga(275, "196,00", "Diameter", "131,3364", "131,3610", "0,0250", "0,0000", "-0,0246", ecc="-0,0246")
    scrivi(28, 300, "FORI LATO PIANO N")
    riga(322, "163,00 Dia F", "Diameter", "69,0751", "69,0000", "0,0300", "0,0000", "0,0751", ecc="0,0451")
    riga(345, "160,00", "Length", "59,9721", "60,0000", "0,2500", "-0,2500", "-0,0279")
    if titolo_lungo:
        # titolo che arriva fin sotto le colonne ID/Actual: prima restava la sezione di sopra
        pagina.insert_text((28, 370), "ALETTE QUOTA INTERNA 184.291-184.342 LATO PIANO", fontsize=10)
        riga(392, "016,00", "Length", "184,2335", "184,3160", "0,0420", "0,0000", "-0,0825")
    scrivi(28, 832, "Mod. 009 - CMM - Rev. 3"); scrivi(526, 832, "Page 1 of 1")
    dati = doc.tobytes()
    doc.close()
    return dati


class LetturaPdfTests(SimpleTestCase):
    def test_righe_testata_e_fuori_tolleranza(self):
        esito = rc.leggi_pdf(_pdf_report_sintetico())
        self.assertEqual(esito["metodo"], "testo")
        self.assertEqual(esito["intestazione"]["seriale"], "SN00001")
        self.assertEqual(esito["intestazione"]["odl"], "OP/2026/0001")
        righe = esito["righe"]
        self.assertEqual([r["caratteristica"] for r in righe], ["178,00", "196,00", "163,00 Dia F", "160,00"])
        self.assertEqual([r["fuori"] for r in righe], [False, True, True, False])
        self.assertEqual(righe[1]["car"], "diametro")         # tipo sulla stessa riga dell'eccedenza
        self.assertEqual(righe[0]["car"], "lunghezza")
        self.assertEqual(righe[1]["sezione"], "DIAMETRI ESTERNI")
        self.assertEqual(righe[2]["sezione"], "FORI LATO PIANO N")
        self.assertEqual(righe[3]["a"], "59.75")               # toll. negativa con segno
        self.assertEqual(righe[2]["eccedenza"], 0.0451)
        self.assertFalse(any(r["da_verificare"] for r in righe))

    def test_titolo_di_sezione_lungo_non_resta_alla_sezione_sopra(self):
        righe = rc.leggi_pdf(_pdf_report_sintetico(titolo_lungo=True))["righe"]
        self.assertEqual(righe[3]["sezione"], "FORI LATO PIANO N")
        self.assertEqual(righe[4]["caratteristica"], "016,00")
        self.assertEqual(righe[4]["sezione"], "ALETTE QUOTA INTERNA 184.291-184.342 LATO PIANO")

    def test_file_non_pdf_o_vuoto(self):
        with self.assertRaises(rc.ErroreReport):
            rc.leggi_pdf(b"")
        with self.assertRaises(rc.ErroreReport):
            rc.leggi_pdf(b"\x89PNG non un pdf")
        with self.assertRaises(rc.ErroreReport):
            rc.leggi_pdf(b"%PDF-1.7 rotto")


def _pdf_casi_reali() -> bytes:
    """Casi visti sui report veri (valori inventati): sottotitoli allineati ai nomi, angoli in gradi/primi/
    secondi, rilevato in radianti, toll. inferiore positiva, tipo solo nel nome o «Profile of a surface»."""
    import fitz

    doc = fitz.open()
    pagina = doc.new_page(width=595, height=842)

    def scrivi(x, y, testo):
        pagina.insert_text((x, y), testo, fontsize=8)

    for x, t in ((34, "Name"), (215, "ID"), (261, "Actual"), (320, "Nominal"), (377, "Pos"), (396, "Tol"),
                 (428, "Neg"), (447, "Tol"), (486, "Diff"), (536, "+/-")):
        scrivi(x, 204, t)

    def riga(y, nome, tipo, valori, ecc=None):
        if tipo:
            scrivi(204, y - 8, tipo)
        if ecc:
            scrivi(526, y - 5, ecc)
        scrivi(51, y, nome)
        for x, v in zip((261, 324, 379, 430, 479), valori):
            scrivi(x, y, v)

    scrivi(28, 230, "= PIANO J - DIAMETRO F =")
    scrivi(36, 250, "PIANO -J- E DIAM -F- 46.982-46.995")            # sottotitolo allineato ai nomi
    riga(270, "060,00", "Flatness", ("0,0319", "0,0000", "0,0350", "0,0000", "0,0319"))
    scrivi(36, 292, "DIAMETRO 8 E6")
    riga(314, "Diametro_Cerchio2", "", ("8,0248", "8,0000", "0,0340", "0,0250", "0,0248"), ecc="-0,0002")
    riga(338, "Inclinazione cilindro 2", "", ("0,7856", "45,0000", "0,5000", "-0,5000", "0,0128"))
    scrivi(28, 362, "ANGOLI")
    # angolo in gradi/primi/secondi: ogni cella ha tre parole
    scrivi(51, 384, "Proiezione Angolo A2")
    for x, v in ((255, "24\u00b0 57' 32\""), (318, "25\u00b0 0' 0\""), (373, "0\u00b0 30' 0\""),
                 (424, "-0\u00b0 30' 0\""), (473, "-0\u00b0 2' 28\"")):
        scrivi(x, 384, v)
    riga(408, "822,00 Forma-Sup1", "105 - Profile of a surface", ("0,0486", "0,0000", "0,0500", "0,0000", "0,0486"))
    riga(430, "Wrap", "Length", ("10,0100", "10,0000", "0,1000", "-0,1000", "0,0100"))
    # posizione con le coordinate stampate senza tolleranze (Pos Tol / Neg Tol vuote)
    scrivi(28, 452, "POSIZIONE ASSI P5")
    riga(474, "1762,00_250 Pos P5", "Position", ("0,0342", "0,0000", "0,0600", "0,0000", "0,0342"))
    scrivi(51, 490, "1762,00_250 Pos P5.Y")
    for x, v in ((261, "88,2622"), (324, "88,2790"), (479, "-0,0168")):
        scrivi(x, 490, v)
    scrivi(51, 506, "1762,00_250 Pos P5.Z")
    for x, v in ((261, "64,8154"), (324, "64,8120"), (479, "0,0034")):
        scrivi(x, 506, v)
    scrivi(51, 522, "Nota 12,0000")                                   # testo con un numero: non è una misura
    dati = doc.tobytes()
    doc.close()
    return dati


class CasiRealiPdfTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.righe = {r["caratteristica"]: r for r in rc.leggi_pdf(_pdf_casi_reali())["righe"]}

    def test_sottotitolo_allineato_ai_nomi(self):
        self.assertEqual(self.righe["060,00"]["sezione"], "= PIANO J - DIAMETRO F = › PIANO -J- E DIAM -F- 46.982-46.995")
        self.assertEqual(self.righe["Diametro_Cerchio2"]["sezione"], "= PIANO J - DIAMETRO F = › DIAMETRO 8 E6")

    def test_tolleranza_inferiore_positiva_fuori(self):
        r = self.righe["Diametro_Cerchio2"]
        self.assertTrue(r["fuori"])                       # 8,0248 sotto il limite 8,025
        self.assertEqual((r["a"], r["b"]), ("8.025", "8.034"))
        self.assertEqual(r["fuori_di"], -0.0002)
        self.assertFalse(r["da_verificare"])
        self.assertEqual(r["car"], "diametro")            # tipo dal nome italiano

    def test_rilevato_in_radianti(self):
        r = self.righe["Inclinazione cilindro 2"]
        self.assertFalse(r["fuori"])
        self.assertAlmostEqual(r["misurato"], 45.0116, places=3)
        self.assertFalse(r["da_verificare"])
        self.assertEqual(r["car"], "angolo")

    def test_angolo_in_gradi_primi_secondi(self):
        r = self.righe["Proiezione Angolo A2"]
        self.assertAlmostEqual(r["misurato"], 24.9589, places=3)
        self.assertAlmostEqual(r["tol_inf"], -0.5, places=4)
        self.assertFalse(r["fuori"])
        self.assertFalse(r["da_verificare"])
        self.assertEqual(r["sezione"], "ANGOLI")

    def test_profile_of_a_surface(self):
        self.assertEqual(self.righe["822,00 Forma-Sup1"]["car"], "profilo")

    def test_coordinate_senza_tolleranza_registrate(self):
        y, z = self.righe["1762,00_250 Pos P5.Y"], self.righe["1762,00_250 Pos P5.Z"]
        self.assertTrue(y["senza_tolleranza"])
        self.assertEqual((y["misurato"], y["nominale"], y["tol_sup"], y["tol_inf"]), (88.2622, 88.279, 0.0, 0.0))
        self.assertEqual(y["scostamento"], -0.0168)
        self.assertFalse(y["fuori"] or z["fuori"] or y["da_verificare"] or z["da_verificare"])
        self.assertIsNone(y["eccedenza"])
        self.assertEqual(y["sezione"], "POSIZIONE ASSI P5")
        self.assertFalse(self.righe["1762,00_250 Pos P5"]["senza_tolleranza"])
        self.assertNotIn("Nota", " ".join(self.righe))

    def test_coordinate_in_segnalazione_con_il_solo_nominale(self):
        from anomalie.dettaglio_controllo import esito_misura, frase_misura

        y = self.righe["1762,00_250 Pos P5.Y"]
        self.assertEqual((y["modo"], y["nom"], y["a"], y["b"], y["ril"]), ("minmax", "88.279", "", "", "88.2622"))
        self.assertIsNone(esito_misura(y)["fuori"])          # niente limiti: non si giudica
        self.assertIn("nom. 88.279 rilevato 88.2622", frase_misura(y))

    def test_ocr_toll_inferiore_senza_segno_resta_negativa(self):
        p = rc.proposta_misura({"nome": "1", "tipo": "length", "misurato": 4.9, "nominale": 5.0, "tol_sup": 0.1,
                                "tol_inf": 0.1, "scostamento": -0.1})
        self.assertEqual((p["a"], p["b"]), ("4.9", "5.1"))
        self.assertFalse(p["fuori"])


def _pdf_formato_vecchio(seriale="SN00002") -> bytes:
    """Report CALYPSO del formato vecchio (stampato con novaPDF, fino al 2024), valori inventati: colonne
    «Aktual / pos Tol / neg Tol / <--|-->», testata in italiano, barretta grafica al posto dell'eccedenza."""
    import fitz

    doc = fitz.open()
    pagina = doc.new_page(width=595, height=842)

    def scrivi(x, y, testo):
        pagina.insert_text((x, y), testo, fontsize=8)

    scrivi(38, 34, "Report ZEISS Calypso")
    scrivi(38, 74, "Nome piano"); scrivi(228, 74, "Data"); scrivi(358, 74, "Ordine")
    scrivi(38, 84, "101_PN-PROVA_EC_ZP_A_REV0"); scrivi(228, 84, "21 Novembre 2014"); scrivi(358, 84, "23000")
    scrivi(38, 104, "No. di disegno"); scrivi(228, 104, "Commento:")
    scrivi(38, 114, "PN-PROVA"); scrivi(228, 114, "PEZZO DI PROVA")
    scrivi(38, 134, "Firma:"); scrivi(228, 134, "CMM"); scrivi(358, 134, "Numero pezzo incrementale")
    scrivi(38, 144, "ROSSI P."); scrivi(228, 144, "Prismo"); scrivi(358, 144, seriale)
    for x, t in ((50, "Name"), (161, "ID"), (240, "Aktual"), (300, "Nominal"), (350, "pos"), (367, "Tol"),
                 (405, "neg"), (422, "Tol"), (461, "Diff"), (512, "<--|-->")):
        scrivi(x, 190, t)

    def riga(y, nome, tipo, att, nom, pos, neg, diff, ecc):
        if nome:
            scrivi(43, y, nome)
        scrivi(158, y, tipo)
        for x, v in ((249, att), (308, nom), (359, pos), (412, neg), (460, diff), (513, ecc)):
            if v:
                scrivi(x, y, v)

    scrivi(38, 210, "PIANO -E- LATO PROVA")
    riga(236, "005,00", "Plan", "0.0302", "0.0000", "0.1000", "", "0.0302", "|--")       # forma: «neg Tol» vuota
    scrivi(38, 260, "DIAMETRO -F-")
    riga(286, "063,00", "D", "33.9984", "34.0000", "0.0390", "0.0000", "-0.0016", "-0.0016")
    riga(301, "064,00", "Pos2D", "0.0584", "0.0000", "0.0500", "0.0500", "0.0584", "0.0084")
    riga(313, "", "X", "0.0018", "0.0000", "", "", "0.0018", "")                          # senza tolleranze
    riga(330, "070,00", "Po2d DIN", "0.081", "0.000", "0.250", "0.278", "0.081", "|-")   # bonus di materiale
    riga(345, "071,00", "Po2d DIN", "0.557", "0.000", "0.250", "0.287", "0.557", "0.270")
    riga(360, "002,00", "DistCart", "11.0441", "11.0000", "0.1000", "-0.1000", "0.0441", "-|")
    scrivi(38, 832, "Mod. 009 - CMM - Rev. 2")
    dati = doc.tobytes()
    doc.close()
    return dati


class FormatoVecchioPdfTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.esito = rc.leggi_pdf(_pdf_formato_vecchio())
        cls.righe = {r["caratteristica"]: r for r in cls.esito["righe"]}

    def test_testata_in_italiano(self):
        t = self.esito["intestazione"]
        self.assertEqual(t["programma"], "101_PN-PROVA_EC_ZP_A_REV0")
        self.assertEqual(t["part_number"], "PN-PROVA")
        self.assertEqual(t["seriale"], "SN00002")
        self.assertEqual(t["data"], "21 Novembre 2014")
        self.assertEqual(t["odl"], "23000")

    def test_righe_e_colonne(self):
        self.assertEqual(list(self.righe), ["005,00", "063,00", "064,00", "064,00 X", "070,00", "071,00", "002,00"])
        self.assertTrue(self.righe["064,00 X"]["senza_tolleranza"])   # coordinata senza nome: prende quello della quota
        self.assertFalse(any(r["da_verificare"] for r in self.righe.values()))
        self.assertEqual(self.righe["063,00"]["sezione"], "DIAMETRO -F-")

    def test_forma_senza_toll_negativa(self):
        r = self.righe["005,00"]
        self.assertEqual((r["modo"], r["a"], r["tol_inf"]), ("max", "0.1", 0.0))
        self.assertFalse(r["fuori"])
        self.assertIsNone(r["eccedenza"])                 # barretta grafica, non un numero

    def test_fuori_con_eccedenza_stampata(self):
        r = self.righe["063,00"]
        self.assertTrue(r["fuori"])
        self.assertEqual(r["fuori_di"], -0.0016)
        self.assertEqual(self.righe["064,00"]["fuori_di"], 0.0084)
        self.assertEqual(self.righe["064,00"]["tol_inf"], 0.0)

    def test_posizione_con_bonus_di_materiale(self):
        dentro, fuori = self.righe["070,00"], self.righe["071,00"]
        self.assertFalse(dentro["fuori"])
        self.assertEqual(dentro["tol_sup"], 0.278)
        self.assertTrue(fuori["fuori"])
        self.assertEqual(fuori["fuori_di"], 0.27)

    def test_toll_negativa_con_segno(self):
        r = self.righe["002,00"]
        self.assertEqual((r["a"], r["b"]), ("10.9", "11.1"))
        self.assertFalse(r["fuori"])


class EndpointPdfTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(username="cmm-pdf", password="pass12345", email="p@example.local")
        self.client.force_login(self.user)
        self.url = reverse("api_anomalie_report_cmm_leggi")

    def test_pdf_completo(self):
        with patch("anomalie.views._can_create_anomalie_for_op", return_value=True):
            r = self.client.post(self.url, {"op_id": "OP/2026/0001", "pdf": SimpleUploadedFile(
                "report.pdf", _pdf_report_sintetico(), "application/pdf")})
        self.assertEqual(r.status_code, 200, r.content)
        dati = r.json()
        self.assertEqual(len(dati["righe"]), 4)
        self.assertEqual(dati["intestazione"]["seriale"], "SN00001")
        self.assertEqual(dati["file"], "report.pdf")

    def test_pdf_illeggibile_422(self):
        with patch("anomalie.views._can_create_anomalie_for_op", return_value=True):
            r = self.client.post(self.url, {"op_id": "OP/2026/0001", "pdf": SimpleUploadedFile(
                "report.pdf", b"non un pdf", "application/pdf")})
        self.assertEqual(r.status_code, 422)


def _pdf_descrizioni(intestazione: str = "Nome") -> bytes:
    """Due pagine (valori inventati): intestazione allineata ai titoli, titolo lungo sotto le colonne dei valori, titoli
    di fila anche a cavallo della pagina, riga di valori a sinistra dei nomi, piè di pagina della stampante."""
    import fitz

    doc = fitz.open()
    pagina = None

    def scrivi(x, y, testo):
        pagina.insert_text((x, y), testo, fontsize=8)

    def nuova():
        nonlocal pagina
        pagina = doc.new_page(width=595, height=842)
        for x, t in ((28, intestazione), (215, "ID"), (261, "Actual"), (320, "Nominal"), (377, "Pos"), (396, "Tol"),
                     (428, "Neg"), (447, "Tol"), (486, "Diff"), (536, "+/-")):
            scrivi(x, 204, t)

    def riga(y, nome):
        scrivi(203, y - 8, "202 - Diameter")
        scrivi(51, y, nome)
        for x, v in zip((261, 324, 379, 430, 479), ("6,0091", "6,0000", "0,0120", "0,0000", "0,0091")):
            scrivi(x, y, v)

    nuova()
    scrivi(31, 230, "QUOTE PIANO DISTRIBUZIONE E SPINE, VISTA FRONT, SEZ. B-B e VISTA DA C lunga fin qui")
    riga(252, "233,00")
    riga(275, "234,00")
    scrivi(31, 300, "PIANO -E- FG.OP.2")
    scrivi(31, 315, "PIANO -E-")
    riga(337, "235,00")
    scrivi(31, 360, "Punto di appoggio 32,2786 35,0969 -2,8183")
    riga(382, "236,00")
    scrivi(31, 405, "FORI PIANO -F-")
    scrivi(28, 800, "You created this PDF from an application (http://www.novapdf.com)")
    scrivi(28, 832, "Mod. 009 - CMM - Rev. 3"); scrivi(526, 832, "Pagina 1 di 2")
    nuova()
    scrivi(31, 230, "8 SPINE")
    riga(252, "237,00")
    scrivi(31, 275, "ALTRO LATO")
    riga(297, "238,00")
    dati = doc.tobytes()
    doc.close()
    return dati


class DescrizioniPdfTests(SimpleTestCase):
    def test_nessuna_descrizione_persa(self):
        for intestazione in ("Nome", "Name"):
            righe = rc.leggi_pdf(_pdf_descrizioni(intestazione))["righe"]
            self.assertEqual([(r["caratteristica"], r["sezione"]) for r in righe], [
                ("233,00", "QUOTE PIANO DISTRIBUZIONE E SPINE, VISTA FRONT, SEZ. B-B e VISTA DA C lunga fin qui"),
                ("234,00", "QUOTE PIANO DISTRIBUZIONE E SPINE, VISTA FRONT, SEZ. B-B e VISTA DA C lunga fin qui"),
                ("235,00", "PIANO -E- FG.OP.2"),               # la riga che ripete l'altra non si aggiunge
                ("236,00", "PIANO -E- FG.OP.2"),               # i valori a sinistra non sono una descrizione
                ("237,00", "FORI PIANO -F- › 8 SPINE"),         # titoli di fila, anche da una pagina all'altra
                ("238,00", "ALTRO LATO"),                       # dopo una misura si ricomincia
            ])


def _pdf_vecchio_a_sinistra(punti: int = 0, ricalcolata: bool = False) -> bytes:
    """Formato vecchio (valori inventati) con i nomi a sinistra dell'intestazione «Name»: angoli in gradi, valori senza
    tolleranza, tipo lungo sotto «Aktual», coordinate a inizio pagina, due valori sovrapposti. ``punti`` = righe in più;
    ``ricalcolata`` = una quota con il valore di prima trasparente sotto quello stampato."""
    import fitz

    doc = fitz.open()
    pagina = None

    def scrivi(x, y, testo):
        pagina.insert_text((x, y), testo, fontsize=8)

    def nuova():
        nonlocal pagina
        pagina = doc.new_page(width=595, height=842)
        for x, t in ((50, "Name"), (161, "ID"), (240, "Aktual"), (300, "Nominal"), (350, "pos"), (367, "Tol"),
                     (405, "neg"), (422, "Tol"), (461, "Diff"), (512, "<--|-->")):
            scrivi(x, 100, t)

    def riga(y, nome, tipo, *celle):
        if nome:
            scrivi(43, y, nome)
        scrivi(158 if nome else 185, y, tipo)
        for x, v in zip((241, 304, 359, 410, 458, 516), celle):
            if v:
                scrivi(x, y, v)

    nuova()
    scrivi(38, 120, "DIAMETRO -H- \u00d8162 +0.045 -0.039")                   # titolo con dei numeri: resta un titolo
    riga(140, "Angolo_Piano6", "A1", "-10\u00b0 0'36\"", "-10\u00b0 0' 0\"", "0\u00b010' 0\"", "-0\u00b010' 0\"", "-0\u00b0 0'36\"", "-|")
    riga(155, "Dia_Cerchio21", "D", "4.2346", "4.2000", "", "", "0.0346")
    scrivi(43, 170, "Perpend1"); scrivi(158, 170, "Lunghezza"); scrivi(203, 170, "Asse")
    for x, v in ((246, "49.9355"), (304, "49.5000"), (359, "0.1500"), (410, "-0.1500"), (460, "0.4355"), (516, "0.2855")):
        scrivi(x, 170, v)
    riga(185, "Doppio_Cerchio", "D", "12.0002", "12.0000", "0.0180", "0.0000", "0.0002", "|-")
    scrivi(243, 185, "12.0082"); scrivi(462, 185, "0.0082")                     # secondo valore sopra il primo
    riga(200, "064,00", "Pos2D", "0.0584", "0.0000", "0.1000", "", "0.0584", "|--")
    if ricalcolata:
        for x, v in ((241, "219.2578"), (458, "0.1608"), (516, "0.0108")):
            pagina.insert_text((x, 215), v, fontsize=8, fill_opacity=0)
        riga(215, "070,00", "DistCart", "219.2378", "219.0970", "0.1500", "0.0000", "0.1408", "|----")
    nuova()
    riga(120, "", "X", "0.0018", "0.0000", "", "", "0.0018")                   # coordinata della 064,00
    for n in range(punti):
        if n % 60 == 0:
            nuova()
        riga(120 + 11 * (n % 60), f"P{n + 1}", "Dist", "5.0100", "5.0000", "0.1000", "-0.1000", "0.0100", "|-")
    dati = doc.tobytes()
    doc.close()
    return dati


class RigheASinistraTests(SimpleTestCase):
    def test_angoli_senza_tolleranza_e_tipi_lunghi(self):
        righe = {r["caratteristica"]: r for r in rc.leggi_pdf(_pdf_vecchio_a_sinistra())["righe"]}
        self.assertEqual(list(righe), ["Angolo_Piano6", "Dia_Cerchio21", "Perpend1", "064,00", "064,00 X"])
        self.assertEqual({r["sezione"] for r in righe.values()}, {"DIAMETRO -H- \u00d8162 +0.045 -0.039"})
        ang = righe["Angolo_Piano6"]
        self.assertAlmostEqual(float(ang["misurato"]), -10.01, places=4)
        self.assertAlmostEqual(float(ang["tol_sup"]), 10 / 60, places=3)
        self.assertFalse(ang["fuori"])
        self.assertTrue(righe["Dia_Cerchio21"]["senza_tolleranza"])
        self.assertFalse(righe["Dia_Cerchio21"]["fuori"])
        self.assertEqual(float(righe["Perpend1"]["misurato"]), 49.9355)
        self.assertTrue(righe["Perpend1"]["fuori"])
        self.assertFalse(any(r["da_verificare"] for r in righe.values()))

    def test_due_valori_sovrapposti_non_si_registrano(self):
        self.assertNotIn("Doppio_Cerchio", [r["caratteristica"] for r in rc.leggi_pdf(_pdf_vecchio_a_sinistra())["righe"]])

    def test_quota_ricalcolata_vale_il_valore_stampato(self):
        righe = [r for r in rc.leggi_pdf(_pdf_vecchio_a_sinistra(ricalcolata=True))["righe"] if r["caratteristica"] == "070,00"]
        self.assertEqual(len(righe), 1)
        self.assertEqual(float(righe[0]["misurato"]), 219.2378)
        self.assertFalse(righe[0]["fuori"])
        self.assertFalse(righe[0]["da_verificare"])

    def test_il_testo_nascosto_non_entra_mai(self):
        """Dell'angolo ricalcolato si ristampano solo le cifre cambiate; il nome nascosto non sta sotto quello stampato."""
        import fitz

        doc = fitz.open()
        pagina = doc.new_page(width=595, height=842)
        largo = lambda t: fitz.get_text_length(t, fontsize=8)  # noqa: E731
        x = 241
        for vecchia, nuova in (("-21", "40"), ("\u00b0", None), ("16", "13"), ("'", None), ("15", "35"), ('"', None)):
            if nuova:
                pagina.insert_text((x, 100), vecchia, fontsize=8, fill_opacity=0)
                pagina.insert_text((x + largo(vecchia) - largo(nuova), 100), nuova, fontsize=8)
            else:
                pagina.insert_text((x, 100), vecchia, fontsize=8)
            x += largo(vecchia)
        pagina.insert_text((43, 100), "041A,00", fontsize=8, fill_opacity=0)
        pagina.insert_text((90, 100), "039,00", fontsize=8)
        pagina.insert_text((304, 99.5), "8.1000", fontsize=8, fill_opacity=0)
        pagina.insert_text((304, 99.5), "8.0000", fontsize=8)
        self.assertEqual(sorted(w[4] for w in rc._parole_stampate(pagina)), ["039,00", "40\u00b013'35\"", "8.0000"])

    def test_pagina_tutta_trasparente_si_legge_lo_stesso(self):
        import fitz

        doc = fitz.open()
        pagina = doc.new_page()
        for x in (50, 51):
            pagina.insert_text((x, 100), "testo", fontsize=8, fill_opacity=0)
        self.assertEqual(len(rc._parole_stampate(pagina)), 2)

    def test_report_con_piu_di_800_quote(self):
        self.assertEqual(len(rc.leggi_pdf(_pdf_vecchio_a_sinistra(punti=1200))["righe"]), 1205)
