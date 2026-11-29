import io
import json

import openpyxl
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import UserOnboarding

from .models import Asset, AssetCategory, AssetFieldHistory, AssetListOption, AssetSidebarButton
from .services import categoria_tipo, excel_anagrafica, nomi, qualita


class _Base(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("cura_admin", "cura@example.com", "x")
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        for valore in ("Reparto A", "Reparto B"):
            AssetListOption.objects.create(field_key=AssetListOption.FIELD_REPARTO, value=valore)
        self.torni = AssetCategory.objects.create(code="c-torni", label="Torni", base_asset_type=Asset.TYPE_WORK_MACHINE)
        self.frese = AssetCategory.objects.create(code="c-frese", label="Frese")


class DaSistemareTests(_Base):
    def _per_codice(self):
        return {d.codice: d for d in qualita.difetti(Asset.objects.all())}

    def test_difetti_riconosciuti(self):
        ok = Asset.objects.create(asset_tag="Q-1", name="Tornio Alfa 200", acronimo="TR1", reparto="Reparto A",
                                  asset_category=self.torni, asset_type=Asset.TYPE_WORK_MACHINE, serial_number="S1")
        storto = Asset.objects.create(asset_tag="Q-2", name="Tornio Alfa 300", reparto="rep. A",
                                      asset_category=self.torni, asset_type=Asset.TYPE_OTHER)
        nudo = Asset.objects.create(asset_tag="Q-3", name="tornio alfa-200", asset_type=Asset.TYPE_OTHER)
        Asset.objects.create(asset_tag="Q-4", name="Dismesso", status=Asset.STATUS_RETIRED)
        d = self._per_codice()
        self.assertEqual(set(d[qualita.ACRONIMO].ids), {storto.id, nudo.id})
        self.assertEqual(d[qualita.FUORI_ELENCO].ids, [storto.id])
        self.assertEqual(d[qualita.TIPO].ids, [storto.id])
        self.assertEqual(d[qualita.CATEGORIA].ids, [nudo.id])
        self.assertIn(nudo.id, d[qualita.REPARTO].ids)
        self.assertEqual(d[qualita.SCHEDA].ids, [ok.id])
        self.assertEqual(set(d[qualita.DOPPIONI].ids), {ok.id, nudo.id})

    def test_pagina_e_correzioni(self):
        a = Asset.objects.create(asset_tag="Q-5", name="Tornio uno", reparto="rep. A", acronimo="T1",
                                 asset_category=self.torni, asset_type=Asset.TYPE_OTHER)
        url = reverse("assets:da_sistemare")
        risposta = self.client.get(url, {"d": qualita.FUORI_ELENCO})
        self.assertContains(risposta, "rep. A")
        self.assertContains(risposta, "Riordina categorie")
        self.client.post(url, {"azione": "reparto", "da": "rep. A", "a": "Reparto A"})
        self.client.post(url, {"azione": "tipo"})
        a.refresh_from_db()
        self.assertEqual((a.reparto, a.asset_type), ("Reparto A", Asset.TYPE_WORK_MACHINE))
        self.assertTrue(AssetFieldHistory.objects.filter(asset=a, campo="reparto", valore_dopo="Reparto A").exists())

    def test_reparto_fuori_elenco_non_accetta_valori_liberi(self):
        a = Asset.objects.create(asset_tag="Q-6", name="Tornio due", reparto="rep. A")
        self.client.post(reverse("assets:da_sistemare"), {"azione": "reparto", "da": "rep. A", "a": "Inventato"})
        a.refresh_from_db()
        self.assertEqual(a.reparto, "rep. A")

    def test_voce_di_menu(self):
        self.assertTrue(AssetSidebarButton.objects.filter(code="da_sistemare", is_visible=True).exists())


class RiordinaCategorieTests(_Base):
    def test_unisci_sposta_asset_e_disattiva(self):
        cnc = AssetCategory.objects.create(code="c-cnc", label="CNC", base_asset_type=Asset.TYPE_OTHER)
        macchine = AssetCategory.objects.create(code="c-mcnc", label="Macchine CNC",
                                                base_asset_type=Asset.TYPE_WORK_MACHINE)
        figlia = AssetCategory.objects.create(code="c-cnc-f", label="Figlia", parent=cnc)
        a = Asset.objects.create(asset_tag="R-1", name="Centro", asset_category=cnc, asset_type=Asset.TYPE_OTHER)
        url = reverse("assets:categorie_riordina")
        self.assertContains(self.client.get(url), "Simile a «Macchine CNC»")
        risposta = self.client.post(url, {"azione": "unisci", "categoria": cnc.id, "destinazione": macchine.id},
                                    follow=True)
        self.assertContains(risposta, "1 asset spostato")
        a.refresh_from_db(), cnc.refresh_from_db(), figlia.refresh_from_db()
        self.assertEqual((a.asset_category_id, a.asset_type), (macchine.id, Asset.TYPE_WORK_MACHINE))
        self.assertFalse(cnc.is_active)
        self.assertEqual(figlia.parent_id, macchine.id)

    def test_non_si_unisce_in_una_sottocategoria(self):
        figlia = AssetCategory.objects.create(code="c-torni-f", label="Torni piccoli", parent=self.torni)
        with self.assertRaises(ValueError):
            categoria_tipo.unisci(self.torni, figlia)

    def test_famiglia_e_allinea(self):
        a = Asset.objects.create(asset_tag="R-2", name="Fresa", asset_category=self.frese)
        url = reverse("assets:categorie_riordina")
        self.client.post(url, {"azione": "famiglia", "categoria": self.frese.id, "famiglia": Asset.TYPE_WORK_MACHINE})
        a.refresh_from_db()
        self.assertEqual(a.asset_type, Asset.TYPE_WORK_MACHINE)
        Asset.objects.filter(pk=a.pk).update(asset_type=Asset.TYPE_OTHER)
        self.client.post(url, {"azione": "allinea", "categoria": self.frese.id})
        a.refresh_from_db()
        self.assertEqual(a.asset_type, Asset.TYPE_WORK_MACHINE)

    def test_solo_amministratore(self):
        utente = get_user_model().objects.create_user("cura_base", "base@example.com", "x")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        risposta = self.client.post(reverse("assets:categorie_riordina"),
                                    {"azione": "famiglia", "categoria": self.frese.id, "famiglia": Asset.TYPE_CNC})
        self.frese.refresh_from_db()
        self.assertEqual(self.frese.base_asset_type, Asset.TYPE_OTHER)
        self.assertNotEqual(risposta.status_code, 200)


class UniformaNomiTests(_Base):
    def setUp(self):
        super().setUp()
        AssetListOption.objects.create(field_key=AssetListOption.FIELD_MANUFACTURER, value="Alfa")

    def test_proposte(self):
        marche = ["Alfa"]
        caso = lambda **kw: nomi.proposta(Asset(**kw), marche)  # noqa: E731
        r = caso(name="ALFA 300 tornio", asset_tag="N-1")
        self.assertEqual((r.proposta, r.produttore, r.modello, r.spuntata), ("Tornio Alfa 300", "Alfa", "300", False))
        r = caso(name="Beta 5X (fresa)", asset_tag="N-2", manufacturer="Beta", model="5X")
        self.assertEqual((r.proposta, r.spuntata), ("Fresa Beta 5X", True))
        r = caso(name="TR9 - Gamma 13", asset_tag="N-3", acronimo="TR9", asset_category=self.torni)
        self.assertEqual(r.proposta, "Tornio Gamma 13")
        self.assertIsNone(caso(name="Tornio Alfa 300", asset_tag="N-4"))  # già a posto
        self.assertIsNone(caso(name="Banco prova 2", asset_tag="N-5"))  # tipo non riconosciuto

    def test_salva_solo_le_righe_spuntate(self):
        a = Asset.objects.create(asset_tag="N-6", name="ALFA 300 tornio")
        b = Asset.objects.create(asset_tag="N-7", name="ALFA 400 tornio")
        url = reverse("assets:nomi_uniforma")
        self.assertContains(self.client.get(url), "Tornio Alfa 300")
        self.client.post(url, {"sel": [a.id], f"nome_{a.id}": "Tornio Alfa 300", f"nome_{b.id}": "Tornio Alfa 400"})
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((a.name, a.manufacturer, a.model), ("Tornio Alfa 300", "Alfa", "300"))
        self.assertEqual(b.name, "ALFA 400 tornio")
        self.assertTrue(AssetFieldHistory.objects.filter(asset=a, campo="name", valore_prima="ALFA 300 tornio").exists())


class AggiornaDaExcelTests(_Base):
    def _file(self, righe):
        wb = openpyxl.Workbook()
        wb.active.append(excel_anagrafica.COLONNE)
        for r in righe:
            wb.active.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("anagrafica.xlsx", buf.getvalue())

    def test_esporta_e_rilegge_senza_differenze(self):
        Asset.objects.create(asset_tag="E-1", name="Tornio", acronimo="TR1", reparto="Reparto A",
                             asset_category=self.torni)
        dati = excel_anagrafica.esporta(Asset.objects.all())
        righe = excel_anagrafica.leggi(io.BytesIO(dati))
        self.assertEqual(len(righe), 1)
        self.assertEqual(excel_anagrafica.confronta(Asset.objects.all(), righe), [])

    def test_anteprima_poi_salva_saltando_gli_errori(self):
        a = Asset.objects.create(asset_tag="E-2", name="Fresa vecchia", reparto="Reparto A", asset_category=self.frese)
        b = Asset.objects.create(asset_tag="E-3", name="Altra", reparto="Reparto A")
        url = reverse("assets:excel_aggiorna")
        risposta = self.client.post(url, {"file": self._file([
            [a.id, "E-2", "FR1", "Fresa Beta 5X", "Reparto B", "Torni", "Beta", "5X"],
            [b.id, "E-3", "", "Altra", "Rep. Z", "", "", ""],
            [999999, "", "", "Fantasma", "", "", "", ""],
        ])})
        self.assertContains(risposta, "Reparto «Rep. Z» non in elenco")
        self.assertContains(risposta, "Id «999999» non trovato")
        self.assertContains(risposta, "Salva 1 asset")
        a.refresh_from_db()
        self.assertEqual(a.name, "Fresa vecchia")  # l'anteprima non scrive
        self.assertContains(self.client.post(url, {"azione": "salva"}, follow=True), "1 asset aggiornato")
        a.refresh_from_db(), b.refresh_from_db()
        self.assertEqual((a.acronimo, a.name, a.reparto, a.manufacturer, a.model),
                         ("FR1", "Fresa Beta 5X", "Reparto B", "Beta", "5X"))
        self.assertEqual((a.asset_category_id, a.asset_type), (self.torni.id, Asset.TYPE_WORK_MACHINE))
        self.assertEqual(b.reparto, "Reparto A")

    def test_file_non_valido(self):
        risposta = self.client.post(reverse("assets:excel_aggiorna"),
                                    {"file": SimpleUploadedFile("x.xlsx", b"non un excel")}, follow=True)
        self.assertContains(risposta, "Il file non si apre")

    def test_scarica(self):
        risposta = self.client.get(reverse("assets:excel_aggiorna"), {"scarica": "1"})
        self.assertEqual(risposta.status_code, 200)
        self.assertIn("spreadsheetml", risposta["Content-Type"])


class ModificaInBloccoTests(_Base):
    def _post(self, corpo):
        return self.client.post(reverse("assets:asset_bulk_update"), json.dumps(corpo),
                                content_type="application/json")

    def test_anteprima_non_scrive_e_il_tipo_segue_la_categoria(self):
        a = Asset.objects.create(asset_tag="B-1", name="Uno", asset_category=self.frese)
        b = Asset.objects.create(asset_tag="B-2", name="Due", asset_category=self.torni,
                                 asset_type=Asset.TYPE_WORK_MACHINE)
        corpo = {"ids": [a.id, b.id], "fields": {"asset_category_id": self.torni.id, "asset_type": Asset.TYPE_PC}}
        dati = self._post({**corpo, "anteprima": True}).json()
        self.assertEqual((dati["selezionati"], dati["modificati"]), (2, 1))
        self.assertEqual({c["campo"] for c in dati["righe"][0]["cambi"]}, {"Categoria", "Tipo"})
        a.refresh_from_db()
        self.assertEqual(a.asset_category_id, self.frese.id)
        self.assertTrue(self._post(corpo).json()["ok"])
        a.refresh_from_db()
        self.assertEqual((a.asset_category_id, a.asset_type), (self.torni.id, Asset.TYPE_WORK_MACHINE))

    def test_seleziona_tutti_i_risultati(self):
        for i in range(12):
            Asset.objects.create(asset_tag=f"B-T{i}", name=f"Blocco {i:02d}")
        risposta = self.client.get(reverse("assets:asset_list"), {"q": "Blocco", "rows": 10})
        self.assertContains(risposta, "Seleziona tutti i 12 risultati")
        self.assertEqual(len(risposta.context["bulk_tutti_ids"]), 12)


class AcronimoAvvisoTests(_Base):
    def test_avviso_se_gia_usato(self):
        a = Asset.objects.create(asset_tag="A-1", name="Tornio Alfa", acronimo="TR1")
        Asset.objects.create(asset_tag="A-2", name="Dismesso", acronimo="TR1", status=Asset.STATUS_RETIRED)
        url = reverse("assets:acronimo_controlla")
        self.assertEqual(self.client.get(url, {"q": "tr1"}).json()["usato_da"], ["Tornio Alfa (#A-1)"])
        self.assertEqual(self.client.get(url, {"q": "TR1", "id": a.id}).json()["usato_da"], [])
        self.assertEqual(self.client.get(url, {"q": "ZZ9"}).json()["usato_da"], [])
