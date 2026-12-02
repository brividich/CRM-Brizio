"""SMO: numerazione, flusso a tre firme, permessi, coda «Da gestire», report, export, PDF, collegamenti. Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

import io
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from anagrafica.models import DipendenteRuoloOperativo, RuoloOperativo
from core.legacy_models import AnagraficaDipendente
from core.models import PermissionDefinition, UserPermissionGrant
from tasks.tests_utils import TasksBaseTestCase, _create_user_with_legacy
from timbri.models import OperatoreTimbri, RegistroTimbro, RegistroTimbroImmagine

from . import report as rep
from . import services as sv
from .acl_bootstrap import PERM_VIEW, bootstrap_smo_acl
from .models import SchedaModifica as SMO, SmoEvento, SmoFirma, SmoImpostazioni

S = SMO.Stato


def _dati(**extra):
    d = {"pn": "PN-PROVA-1", "esponente": "B", "mod_programma": True, "programma": "MZ3-003-R0-1",
         "revisione_prima": "R0", "motivazione": "Quota in deriva", "descrizione": "Correggere offset T12",
         "metodo_controllo": "CMM sui primi 3 pezzi", "origine": SMO.Origine.MIGLIORIA}
    d.update(extra)
    return d


def _png(colore=(20, 40, 160, 255)) -> SimpleUploadedFile:
    buf = io.BytesIO()
    Image.new("RGBA", (40, 16), colore).save(buf, format="PNG")
    return SimpleUploadedFile("img.png", buf.getvalue(), content_type="image/png")


class SmoBase(TasksBaseTestCase):
    """Chi firma lo decide il ruolo dell'anagrafica (Impostazioni SMO); il permesso serve solo a vedere."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix="smo-firme-")
        self._storage_orig = []
        for campo in (RegistroTimbroImmagine._meta.get_field("image"), SmoFirma._meta.get_field("immagine_firma"),
                      SmoFirma._meta.get_field("immagine_timbro")):
            st = campo.storage
            self._storage_orig.append((st, dict(st.__dict__)))
            st.__dict__["base_location"] = self.tmp
            st.__dict__["location"] = self.tmp
        bootstrap_smo_acl(force=True)
        self.r_red = RuoloOperativo.objects.create(nome="Redattore prova", sigla="REDT")
        self.r_ese = RuoloOperativo.objects.create(nome="Esecutore prova", sigla="ESET")
        self.r_cqu = RuoloOperativo.objects.create(nome="Controllo prova", sigla="CQUT")
        self.admin = _create_user_with_legacy(username="smo-adm", legacy_user_id=901, role_id=1, role_name="admin")
        self.redattore = self._utente("smo-red", 902, self.r_red)
        self.cam = self._utente("smo-cam", 903, self.r_ese)
        self.cam2 = self._utente("smo-cam2", 906, self.r_ese)
        self.cqu = self._utente("smo-cqu", 904, self.r_cqu)
        self.lettore = self._utente("smo-let", 905)
        imp = SmoImpostazioni.attuali()
        imp.ruoli_redattore.set([self.r_red])
        imp.ruoli_esecutore.set([self.r_ese])
        imp.ruoli_verificatore.set([self.r_cqu])
        imp.avvisi_email = False
        imp.save()
        self._refresh_acl_cache()

    def tearDown(self):
        for st, orig in self._storage_orig:
            st.__dict__.clear()
            st.__dict__.update(orig)
        shutil.rmtree(self.tmp, ignore_errors=True)
        super().tearDown()

    def _utente(self, username, lid, *ruoli):
        u = _create_user_with_legacy(username=username, legacy_user_id=lid, role_id=2, role_name="operatore")
        u.first_name, u.last_name = "Prova", username.split("-")[-1].title()
        u.save()
        self.assertTrue(PermissionDefinition.objects.filter(code=PERM_VIEW).exists())
        UserPermissionGrant.objects.create(legacy_user_id=lid, permission_id=PERM_VIEW, enabled=True)
        anag = AnagraficaDipendente.objects.create(nome="Prova", cognome=u.last_name, utente_id=lid, aliasusername=username)
        for r in ruoli:
            DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=anag.id, ruolo=r)
        u.anag_id = anag.id
        return u

    def _timbro(self, user, codice="CNO T01", *, timbro=True) -> RegistroTimbro:
        op, _ = OperatoreTimbri.objects.get_or_create(legacy_anagrafica_id=user.anag_id,
                                                      defaults={"nome": user.last_name, "cognome": user.first_name})
        reg = RegistroTimbro.objects.create(operatore=op, codice_timbro=codice, tipo_timbro=RegistroTimbro.TIPO_FISICO_E_DIGITALE)
        RegistroTimbroImmagine.objects.create(registro=reg, variante="FIRMA", image=_png())
        if timbro:
            RegistroTimbroImmagine.objects.create(registro=reg, variante="TIMBRO", image=_png((200, 30, 30, 255)))
        return reg

    def _firma(self, user, scelta="TIMBRO_FIRMA", reg=None) -> dict:
        reg = reg or RegistroTimbro.objects.filter(operatore__legacy_anagrafica_id=user.anag_id).first() or self._timbro(user)
        return {"scelta": f"{reg.pk}:{scelta}", "segreto": "pass12345", "dichiarazione": "1"}

    def _smo(self, **extra) -> SMO:
        return sv.crea(_dati(**extra), self.redattore, emetti=False)


class NumerazioneTest(SmoBase):
    def test_numero_progressivo_per_anno(self):
        a, b = self._smo(), self._smo()
        anno = timezone.localdate().year
        self.assertEqual(a.numero, f"SMO-{anno}-0001")
        self.assertEqual(b.numero, f"SMO-{anno}-0002")
        self.assertEqual(a.stato, S.BOZZA)
        self.assertTrue(a.eventi.filter(tipo=SmoEvento.Tipo.CREATA).exists())


class FlussoTest(SmoBase):
    def test_tre_firme_fino_alla_chiusura(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        self.assertEqual(smo.stato, S.DA_ESEGUIRE)
        self.assertEqual(smo.scadenza, timezone.localdate() + timedelta(days=7))
        sv.prendi(smo, self.cam)
        with self.assertRaises(sv.ErroreFlusso):
            sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="")   # programma: serve la revisione
        sv.esegui(smo, self.cam, esito="Offset corretto", revisione_dopo="R1")
        self.assertEqual((smo.stato, smo.revisione_dopo, smo.eseguita_da), (S.DA_VERIFICARE, "R1", self.cam))
        sv.verifica(smo, self.cqu, conforme=True, note="ok al CMM")
        smo.refresh_from_db()
        self.assertEqual((smo.stato, smo.esito_verifica, smo.verificata_da), (S.CHIUSA, "CONFORME", self.cqu))
        tipi = list(smo.eventi.order_by("il", "id").values_list("tipo", flat=True))
        self.assertEqual(tipi, ["CREATA", "EMESSA", "PRESA", "ESEGUITA", "VERIFICATA"])

    def test_cqu_non_verifica_quello_che_ha_eseguito(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cqu, esito="fatto io", revisione_dopo="R1")
        with self.assertRaises(sv.ErroreFlusso):
            sv.verifica(smo, self.cqu, conforme=True)

    def test_respinta_torna_da_eseguire_con_motivo(self):
        smo = self._smo(priorita=SMO.Priorita.URGENTE)
        sv.emetti_smo(smo, self.redattore)
        self.assertEqual(smo.scadenza, timezone.localdate() + timedelta(days=2))
        sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        with self.assertRaises(sv.ErroreFlusso):
            sv.verifica(smo, self.cqu, conforme=False, note="")
        sv.verifica(smo, self.cqu, conforme=False, note="Quota ancora fuori")
        self.assertEqual((smo.stato, smo.n_respinte, smo.eseguita_il), (S.DA_ESEGUIRE, 1, None))

    def test_annulla_chiede_il_motivo(self):
        smo = self._smo()
        with self.assertRaises(sv.ErroreFlusso):
            sv.annulla(smo, self.redattore, motivo=" ")
        sv.annulla(smo, self.redattore, motivo="doppione")
        self.assertEqual(smo.stato, S.ANNULLATA)
        with self.assertRaises(sv.ErroreFlusso):
            sv.annulla(smo, self.redattore, motivo="ancora")

    def test_assegna_solo_a_chi_esegue(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        with self.assertRaises(sv.ErroreFlusso):
            sv.assegna(smo, self.redattore, self.lettore)
        sv.assegna(smo, self.redattore, self.cam2)
        self.assertEqual(smo.esecutore, self.cam2)

    def test_notifiche_a_esecutori_e_cqu(self):
        from core.models import Notifica

        smo = self._smo()
        with self.captureOnCommitCallbacks(execute=True):
            sv.emetti_smo(smo, self.redattore)
        self.assertEqual(set(Notifica.objects.filter(tipo="smo_da_eseguire").values_list("legacy_user_id", flat=True)), {903, 906})
        with self.captureOnCommitCallbacks(execute=True):
            sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        self.assertEqual(set(Notifica.objects.filter(tipo="smo_da_verificare").values_list("legacy_user_id", flat=True)), {904, 902})


class VistePermessiTest(SmoBase):
    def test_lettore_non_crea_ne_esegue(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        self.client.force_login(self.lettore)
        self.assertEqual(self.client.get(reverse("smo:da_gestire")).status_code, 200)
        self.assertEqual(self.client.get(reverse("smo:dettaglio", args=[smo.pk])).status_code, 200)
        self.assertIn(self.client.get(reverse("smo:nuova")).status_code, (302, 403))
        r = self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "x", "revisione_dopo": "R1"})
        self.assertEqual(r.status_code, 403)
        smo.refresh_from_db()
        self.assertEqual(smo.stato, S.DA_ESEGUIRE)

    def test_nuova_da_form_ed_emissione(self):
        self.client.force_login(self.redattore)
        r = self.client.post(reverse("smo:nuova"), {
            "pn": "pn-prova-2", "origine": "CLIENTE", "priorita": "NORMALE", "mod_ciclo": "on", "ciclo_fasi": "fase 30",
            "motivazione": "richiesta cliente", "descrizione": "aggiungere sbavatura", "azione": "emetti",
            "esecutore": str(self.cam.pk)})
        smo = SMO.objects.get()
        # «Salva e firma»: resta bozza e porta alla firma con il timbro nella scheda
        self.assertRedirects(r, reverse("smo:dettaglio", args=[smo.pk]) + "#azione", fetch_redirect_response=False)
        self.assertEqual((smo.stato, smo.esecutore, smo.pn), (S.BOZZA, self.cam, "PN-PROVA-2"))
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "emetti", **self._firma(self.redattore)})
        smo.refresh_from_db()
        self.assertEqual(smo.stato, S.DA_ESEGUIRE)
        f = smo.firme.get()
        self.assertEqual((f.casella, f.variante, f.codice_timbro), ("REDATTORE", "TIMBRO_FIRMA", "CNO T01"))
        self.assertTrue(f.immagine_firma and f.immagine_timbro)

    def test_form_senza_tipologia_rifiutato(self):
        self.client.force_login(self.redattore)
        r = self.client.post(reverse("smo:nuova"), {"pn": "PN-X", "origine": "ALTRO", "priorita": "NORMALE",
                                                     "motivazione": "m", "descrizione": "d", "azione": "bozza"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(SMO.objects.exists())

    def test_esecuzione_e_verifica_dalle_viste(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        self.client.force_login(self.cam)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "fatto", "revisione_dopo": "R2",
                                                                **self._firma(self.cam, "FIRMA")})
        self.client.force_login(self.cqu)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "verifica", "esito": "CONFORME", "note": "",
                                                                **self._firma(self.cqu)})
        smo.refresh_from_db()
        self.assertEqual(smo.stato, S.CHIUSA)
        self.assertEqual(list(smo.firme.values_list("casella", flat=True)), ["ESECUTORE", "CQU"])
        pdf = self.client.get(reverse("smo:pdf", args=[smo.pk]))
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_pdf_elenco_export_report(self):
        smo = self._smo()
        self.client.force_login(self.lettore)
        r = self.client.get(reverse("smo:pdf", args=[smo.pk]))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(reverse("smo:elenco")).status_code, 200)
        self.assertIn("spreadsheet", self.client.get(reverse("smo:elenco"), {"formato": "xlsx"})["Content-Type"])
        self.assertEqual(self.client.get(reverse("smo:elenco"), {"formato": "pdf"})["Content-Type"], "application/pdf")
        self.assertEqual(self.client.get(reverse("smo:report")).status_code, 200)
        self.assertEqual(self.client.get(reverse("smo:report"), {"formato": "pdf"})["Content-Type"], "application/pdf")
        self.assertIn("spreadsheet", self.client.get(reverse("smo:report"), {"formato": "xlsx"})["Content-Type"])
        self.assertEqual(self.client.get(reverse("smo:guida")).status_code, 200)

    def test_impostazioni_solo_admin(self):
        self.client.force_login(self.redattore)
        self.assertIn(self.client.get(reverse("smo:impostazioni")).status_code, (302, 403))
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("smo:impostazioni")).status_code, 200)


class CodaTest(SmoBase):
    def test_sezioni_per_cam_e_cqu(self):
        libera = self._smo()
        sv.emetti_smo(libera, self.redattore)
        mia = self._smo(priorita=SMO.Priorita.URGENTE)
        sv.emetti_smo(mia, self.redattore)
        sv.assegna(mia, self.redattore, self.cam)
        da_ver = self._smo()
        sv.emetti_smo(da_ver, self.redattore)
        sv.esegui(da_ver, self.cam2, esito="fatto", revisione_dopo="R1")

        self.client.force_login(self.cam)
        sezioni = {s["chiave"]: [x.pk for x in s["righe"]] for s in self.client.get(reverse("smo:da_gestire")).context["sezioni"]}
        self.assertEqual(sezioni, {"mie": [mia.pk], "libere": [libera.pk]})

        self.client.force_login(self.cqu)
        sezioni = {s["chiave"]: [x.pk for x in s["righe"]] for s in self.client.get(reverse("smo:da_gestire")).context["sezioni"]}
        self.assertEqual(sezioni, {"verifica": [da_ver.pk]})

    def test_prendo_io_dalla_coda(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        self.client.force_login(self.cam)
        r = self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "prendi", "torna": "coda"})
        self.assertRedirects(r, reverse("smo:da_gestire"))
        smo.refresh_from_db()
        self.assertEqual(smo.esecutore, self.cam)


class ReportTest(SmoBase):
    def test_numeri_del_periodo(self):
        ok = self._smo()
        sv.emetti_smo(ok, self.redattore)
        sv.esegui(ok, self.cam, esito="fatto", revisione_dopo="R1")
        sv.verifica(ok, self.cqu, conforme=False, note="no")
        sv.esegui(ok, self.cam, esito="rifatto", revisione_dopo="R2")
        sv.verifica(ok, self.cqu, conforme=True)
        aperta = self._smo(mod_programma=False, mod_attrezzatura=True, utensili="T12", programma="")
        sv.emetti_smo(aperta, self.redattore)
        SMO.objects.filter(pk=aperta.pk).update(scadenza=timezone.localdate() - timedelta(days=1))
        oggi = timezone.localdate()
        d = rep.riepilogo(oggi - timedelta(days=30), oggi)
        self.assertEqual((d["emesse"], d["chiuse"], d["aperte"], d["scadute"]), (2, 1, 1, 1))
        self.assertEqual((d["pct_respinte"], d["pct_in_tempo"]), (100, 100))
        self.assertEqual({r["chiave"]: r["n"] for r in d["per_tipologia"]}, {"programma": 1, "attrezzatura": 1})
        self.assertEqual(d["per_esecutore"][0]["n"], 1)
        self.assertEqual(sum(m["emesse"] for m in d["trend"]), 2)

    def test_periodo_predefinito_12_mesi(self):
        da, a = rep.periodo_da_richiesta({})
        self.assertEqual(a, timezone.localdate())
        self.assertEqual(da.day, 1)
        self.assertLess((a - da).days, 370)
        da, a = rep.periodo_da_richiesta({"da": "2026-05-01", "a": "2026-01-01"})
        self.assertEqual((da, a), (date(2026, 1, 1), date(2026, 5, 1)))


class CollegamentiTest(SmoBase):
    def test_precompila_da_quota_cmm(self):
        self.client.force_login(self.redattore)
        r = self.client.get(reverse("smo:nuova"), {"pn": "PN-PROVA-1", "prog": "PRG_A", "quota": "D12|12.0000"})
        form = r.context["form"]
        self.assertEqual((form.initial["origine"], form.initial["cmm_quota"], form.initial["cmm_programma"]),
                         ("CMM", "D12|12.0000", "PRG_A"))

    def test_eventi_grafico_dal_primo_report_dopo_esecuzione(self):
        from .cmm import eventi_per_grafico

        smo = self._smo(cmm_programma="PRG_A", cmm_quota="D12|12.0000")
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        oggi = timezone.localdate()
        righe = [(1, "S1", "OP", oggi - timedelta(days=3)), (2, "S2", "OP", oggi), (3, "S3", "OP", oggi + timedelta(days=1))]
        ev = eventi_per_grafico("PN-PROVA-1", "PRG_A", righe)
        self.assertEqual([(e["ri"], e["smo"], e["quota"]) for e in ev], [(1, True, "D12|12.0000")])
        self.assertEqual(eventi_per_grafico("PN-PROVA-1", "PRG_ALTRO", righe), [])


class IntegritaTest(SmoBase):
    def test_nominativi_fissati_alla_firma(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        self.cam.last_name = "Cambiato"
        self.cam.save()
        smo.refresh_from_db()
        self.assertEqual(smo.nome_eseguita_da, "CAM PROVA")
        self.assertEqual(smo.eventi.get(tipo="ESEGUITA").nome_utente, "CAM PROVA")

    def test_smo_con_cronologia_non_si_cancella(self):
        from django.db.models import ProtectedError

        smo = self._smo()
        with self.assertRaises(ProtectedError):
            smo.delete()

    def test_azione_su_stato_cambiato_non_sovrascrive(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        self.client.force_login(self.cam2)
        r = self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "anche io", "revisione_dopo": "R9",
                                                                    **self._firma(self.cam2)})
        self.assertRedirects(r, reverse("smo:dettaglio", args=[smo.pk]))
        smo.refresh_from_db()
        self.assertEqual((smo.eseguita_da, smo.revisione_dopo), (self.cam, "R1"))

    def test_modifica_scrive_prima_e_dopo(self):
        smo = self._smo(mod_ciclo=True, ciclo_fasi="fase 10")
        self.client.force_login(self.redattore)
        dati = {"pn": smo.pn, "origine": smo.origine, "priorita": "NORMALE", "mod_programma": "on", "mod_ciclo": "on",
                "programma": smo.programma, "ciclo_fasi": "fase 20", "motivazione": smo.motivazione,
                "descrizione": smo.descrizione, "azione": "bozza"}
        self.client.post(reverse("smo:modifica", args=[smo.pk]), dati)
        self.assertIn("fase 10 → fase 20", smo.eventi.get(tipo="MODIFICATA").testo)

    def test_nc_non_visibile_non_si_collega(self):
        from unittest.mock import patch

        from anomalie.quality_models import AnomaliaNC

        nc = AnomaliaNC.objects.create(protocollo="NC-2026-T1", op_titolo="OP/2026/1", part_number="PN-RIS")
        self.client.force_login(self.redattore)
        with patch("anomalie.nc_views._permessi", return_value={"vede": False, "modifica": False}):
            r = self.client.get(reverse("smo:nuova"), {"nc": nc.pk})
        self.assertNotIn("nc", r.context["form"].initial)
        self.assertNotContains(r, "NC-2026-T1")
        with patch("anomalie.nc_views._permessi", return_value={"vede": True, "modifica": False}):
            r = self.client.get(reverse("smo:nuova"), {"nc": nc.pk})
        self.assertEqual(r.context["form"].initial["pn"], "PN-RIS")


class MieAttivitaTest(SmoBase):
    def test_sezione_per_cam_cqu_e_assente_per_chi_non_ha_ruoli(self):
        from dashboard.views_mie_attivita import build_cose_da_gestire

        urgente = self._smo(priorita=SMO.Priorita.URGENTE)
        sv.emetti_smo(urgente, self.redattore)
        da_ver = self._smo()
        sv.emetti_smo(da_ver, self.redattore)
        sv.esegui(da_ver, self.cam2, esito="fatto", revisione_dopo="R1")

        def sezione(user):
            self.client.force_login(user)
            req = self.client.get(reverse("smo:da_gestire")).wsgi_request
            return next((x for x in build_cose_da_gestire(req)["sections"] if x["key"] == "smo"), None)

        cam = sezione(self.cam)
        self.assertEqual([v["code"] for v in cam["items"]], [urgente.numero])
        self.assertEqual(cam["nota"], "1 urgente")
        self.assertEqual(cam["all_url"], reverse("smo:da_gestire"))
        self.assertEqual([v["code"] for v in sezione(self.cqu)["items"]], [da_ver.numero])
        self.assertIsNone(sezione(self.lettore))



class SuggerimentiTest(SmoBase):
    """Suggerimenti del form: P/N dal catalogo, scheda del P/N, programmi già usati; JSON 403 a chi non redige."""

    def setUp(self):
        super().setUp()
        from attrezzature.models import Attrezzatura
        from produzione.models import ArticoloPN

        ArticoloPN.objects.create(pn="PN-PROVA-1", descrizione="Staffa di prova", cliente="Cliente prova", revisione="C")
        ArticoloPN.objects.create(pn="PN-ALTRO-9", descrizione="Altro articolo")
        self.at = Attrezzatura.objects.create(codice="AT-PROVA-1", descrizione="Staffaggio prova", part_number="PN-PROVA-1")

    def test_lettore_riceve_json_403(self):
        self.client.force_login(self.lettore)
        for url in (reverse("smo:api_suggerimenti") + "?campo=pn&q=PN", reverse("smo:api_pn") + "?pn=PN-PROVA-1"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r["Content-Type"], "application/json")

    def test_pn_dal_catalogo_e_dalle_smo(self):
        self._smo(pn="PN-SOLO-SMO")
        self.client.force_login(self.redattore)
        r = self.client.get(reverse("smo:api_suggerimenti"), {"campo": "pn", "q": "pn-"}).json()["risultati"]
        valori = [v["valore"] for v in r]
        self.assertIn("PN-PROVA-1", valori)
        self.assertIn("PN-SOLO-SMO", valori)
        self.assertEqual(next(v for v in r if v["valore"] == "PN-PROVA-1")["sub"], "Staffa di prova · Cliente prova")

    def test_scheda_pn_attrezzature_e_smo_aperte(self):
        aperta = self._smo()
        self.client.force_login(self.redattore)
        d = self.client.get(reverse("smo:api_pn"), {"pn": "pn-prova-1"}).json()
        self.assertEqual((d["trovato"], d["denominazione"], d["revisione"]), (True, "Staffa di prova", "C"))
        self.assertEqual([a["id"] for a in d["attrezzature"]], [self.at.pk])
        self.assertEqual([s["numero"] for s in d["smo_aperte"]], [aperta.numero])
        d = self.client.get(reverse("smo:api_pn"), {"pn": "PN-PROVA-1", "smo": aperta.pk}).json()
        self.assertEqual(d["smo_aperte"], [])

    def test_programmi_del_pn_con_revisione_attuale(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        self.client.force_login(self.redattore)
        r = self.client.get(reverse("smo:api_suggerimenti"), {"campo": "programma", "q": "", "pn": "PN-PROVA-1"}).json()
        self.assertEqual([(v["valore"], v["revisione"]) for v in r["risultati"]], [("MZ3-003-R0-1", "R1")])

    def test_campo_non_valido(self):
        self.client.force_login(self.redattore)
        self.assertEqual(self.client.get(reverse("smo:api_suggerimenti"), {"campo": "x"}).status_code, 400)


class FirmeTimbroTest(SmoBase):
    """Firma del MOD.003: ruolo dell'anagrafica, solo i propri timbri (anche più di uno), conferma con password."""

    def _emessa(self):
        smo = self._smo()
        sv.emetti_smo(smo, self.redattore)
        return smo

    def test_senza_ruolo_non_firma_anche_con_timbro(self):
        smo = self._emessa()
        self._timbro(self.lettore)
        self.client.force_login(self.lettore)
        r = self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "x", "revisione_dopo": "R1",
                                                                    **self._firma(self.lettore)})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(SmoFirma.objects.exists())

    def test_timbro_di_un_altro_rifiutato(self):
        smo = self._emessa()
        altrui = self._timbro(self.cam2, "CNO ALTRO")
        self._timbro(self.cam)
        self.client.force_login(self.cam)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "x", "revisione_dopo": "R1",
                                                                **self._firma(self.cam, reg=altrui)})
        smo.refresh_from_db()
        self.assertEqual((smo.stato, SmoFirma.objects.count()), (S.DA_ESEGUIRE, 0))

    def test_password_sbagliata_non_cambia_stato(self):
        smo = self._emessa()
        self.client.force_login(self.cam)
        dati = {"tipo": "esegui", "esito": "x", "revisione_dopo": "R1", **self._firma(self.cam), "segreto": "sbagliata"}
        self.client.post(reverse("smo:azione", args=[smo.pk]), dati)
        smo.refresh_from_db()
        self.assertEqual((smo.stato, SmoFirma.objects.count()), (S.DA_ESEGUIRE, 0))

    def test_piu_timbri_si_sceglie_quale(self):
        from . import firme

        self._timbro(self.cam, "CNO A")
        secondo = self._timbro(self.cam, "CNO B", timbro=False)
        codici = {o["codice"] for o in firme.opzioni(self.cam)}
        self.assertEqual(codici, {"CNO A", "CNO B"})
        smo = self._emessa()
        self.client.force_login(self.cam)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "x", "revisione_dopo": "R1",
                                                                **self._firma(self.cam, "FIRMA", reg=secondo)})
        f = SmoFirma.objects.get()
        self.assertEqual((f.codice_timbro, f.variante, bool(f.immagine_timbro)), ("CNO B", "FIRMA", False))

    def test_respinta_libera_la_casella_esecutore(self):
        from . import firme

        smo = self._emessa()
        self.client.force_login(self.cam)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "x", "revisione_dopo": "R1",
                                                                **self._firma(self.cam)})
        self.client.force_login(self.cqu)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "verifica", "esito": "NON_CONFORME", "note": "rifare"})
        smo.refresh_from_db()
        self.assertEqual(smo.stato, S.DA_ESEGUIRE)
        self.assertNotIn("ESECUTORE", firme.ultime(smo))
        self.assertEqual(SmoFirma.objects.filter(casella="ESECUTORE").count(), 1)

    def test_immagini_proprie_e_firmate(self):
        reg = self._timbro(self.cam)
        mia = reg.immagini.first()
        self.client.force_login(self.cam)
        self.assertEqual(self.client.get(reverse("smo:mia_immagine", args=[mia.pk])).status_code, 200)
        self.client.force_login(self.cam2)
        self.assertEqual(self.client.get(reverse("smo:mia_immagine", args=[mia.pk])).status_code, 404)

    def test_permessi_dai_ruoli(self):
        from django.test import RequestFactory

        rq = RequestFactory().get("/smo/")
        rq.user = self.cam
        p = sv.permessi(rq)
        self.assertEqual((p.redige, p.esegue, p.verifica), (False, True, False))
        self.assertEqual({u.pk for u in sv.esecutori_possibili()}, {self.cam.pk, self.cam2.pk})


class AttrezzaturaTest(SmoBase):
    """Gestione Attrezzatura: «Da modificare» all'emissione, torna com'era alla chiusura, note e storico."""

    def setUp(self):
        super().setUp()
        from attrezzature.models import Attrezzatura, AttrezzaturaPartNumber

        self.att = Attrezzatura.objects.create(codice="AT-T1", descrizione="Staffaggio prova", part_number="PN-PROVA-1",
                                               disponibilita_stato="disponibile")
        self.att2 = Attrezzatura.objects.create(codice="AT-T2", part_number="PN-ALTRO")
        AttrezzaturaPartNumber.objects.create(attrezzatura=self.att2, part_number="PN-PROVA-1", is_principale=False)

    def _smo_att(self, **kw):
        return self._smo(mod_attrezzatura=True, attrezzatura=self.att, **kw)

    def test_pn_aggiuntivo_nella_tendina(self):
        from .attrezzatura import per_pn

        self.assertEqual({a.codice for a in per_pn("pn-prova-1")}, {"AT-T1", "AT-T2"})

    def test_ciclo_da_modificare_e_ritorno(self):
        smo = self._smo_att()
        sv.emetti_smo(smo, self.redattore)
        self.att.refresh_from_db()
        self.assertEqual(self.att.disponibilita_stato, "da_modificare")
        sv.esegui(smo, self.cam, esito="rettificato", revisione_dopo="R1")
        sv.verifica(smo, self.cqu, conforme=True)
        self.att.refresh_from_db()
        self.assertEqual(self.att.disponibilita_stato, "disponibile")
        self.assertEqual(self.att.avanzamenti.filter(origine="smo").count(), 2)
        self.assertEqual(self.att.note.filter(origine="smo").count(), 3)

    def test_resta_da_modificare_se_altra_smo_aperta(self):
        a, b = self._smo_att(), self._smo_att()
        sv.emetti_smo(a, self.redattore)
        sv.emetti_smo(b, self.redattore)
        sv.annulla(a, self.redattore, motivo="doppione")
        self.att.refresh_from_db()
        self.assertEqual(self.att.disponibilita_stato, "da_modificare")
        sv.annulla(b, self.redattore, motivo="non serve")
        self.att.refresh_from_db()
        self.assertEqual(self.att.disponibilita_stato, "disponibile")

    def test_senza_spunta_attrezzatura_non_tocca(self):
        smo = self._smo(attrezzatura=self.att)  # mod_attrezzatura non spuntata
        sv.emetti_smo(smo, self.redattore)
        self.att.refresh_from_db()
        self.assertEqual((self.att.disponibilita_stato, self.att.note.count()), ("disponibile", 0))

    def test_sezione_nella_scheda_attrezzatura(self):
        smo = self._smo_att()
        self.client.force_login(self.admin)
        r = self.client.get(reverse("attrezzature:detail", args=[self.att.pk]))
        if r.status_code == 200:
            self.assertContains(r, smo.numero)

class ArchivioCartaceoTest(SmoBase):
    """Archivio delle SMO cartacee su una cartella temporanea con file sintetici: mai la share vera."""

    def setUp(self):
        super().setUp()
        import os

        import fitz
        from django.test import override_settings

        from produzione.models import ArticoloPN

        self.radice = tempfile.mkdtemp(prefix="smo-archivio-")

        def pdf(*parti, testo="SCHEDA MODIFICA LAVORAZIONI - SMO", pagine=1):
            p = os.path.join(self.radice, *parti)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            doc = fitz.open()
            for _ in range(pagine):
                doc.new_page().insert_text((72, 72), testo)
            doc.save(p)
            doc.close()
            return p

        pdf("PN-A1", "SMO", "DM3-0112-R0-2.pdf")
        pdf("PN-A1", "SMO", "DM3-0112-R0-2_1.pdf", pagine=3)
        pdf("PN-A1", "SMO", "FORO NON SEMPRE PASSANTE.pdf")
        pdf("PN-A1", "SMO", "DM3-0051-R0-2  DM3-0051-R0-4.pdf")
        pdf("PN-A1", "PN-A1_E0.pdf", testo="disegno")                 # un disegno: non va preso
        pdf("PN-B2", "PN-B2_SMO.pdf")                                 # scheda storica accanto ai disegni
        pdf("PN-C3", "File", "PN-C3_SMO.pdf")                         # scheda storica in File
        with open(os.path.join(self.radice, "PN-A1", "SMO", "note.txt"), "w") as fh:
            fh.write("x")
        with open(os.path.join(self.radice, "PN-A1", "SMO", "MK1-0001-R0-1.pdf"), "wb") as fh:
            fh.write(b"non e' un pdf")
        ArticoloPN.objects.create(pn="PN-A1")
        self._impostazioni = override_settings(SMO_ARCHIVIO_CARTACEO_ROOT=self.radice)
        self._impostazioni.enable()

    def tearDown(self):
        self._impostazioni.disable()
        shutil.rmtree(self.radice, ignore_errors=True)
        super().tearDown()

    def _leggi(self):
        from . import archivio

        return archivio.leggi(5, ocr=False)

    def test_programma_solo_dal_nome_certo(self):
        from .archivio import P_NOME, programma_dal_nome

        self.assertEqual(programma_dal_nome("DM3-0112-R0-2"), ("DM3-0112-R0-2", ""))
        self.assertEqual(programma_dal_nome("DM3-0112-R0-2_1"), ("DM3-0112-R0-2", ""))
        self.assertEqual(programma_dal_nome("DM3-0132-R0-2-3"), ("DM3-0132-R0-2-3", ""))
        self.assertEqual(programma_dal_nome("DM7-0053-R0-3 Z632GC111101"), ("DM7-0053-R0-3", ""))
        self.assertEqual(programma_dal_nome("SMO HT-541-R0-1 288304"), ("HT-541-R0-1", ""))
        self.assertEqual(programma_dal_nome("DM6-00105-R0-2"), ("DM6-00105-R0-2", ""))
        self.assertEqual(programma_dal_nome("HH-130-1 -2 1108911P01"), ("", P_NOME))   # senza revisione: non certo
        self.assertEqual(programma_dal_nome("doc019365"), ("", P_NOME))
        self.assertEqual(programma_dal_nome("FORO NON SEMPRE PASSANTE"), ("", P_NOME))
        self.assertEqual(programma_dal_nome("DM3-00510R0-2"), ("", P_NOME))           # refuso: non si indovina
        self.assertEqual(programma_dal_nome("20230316151533"), ("", P_NOME))
        prog, problema = programma_dal_nome("DM3-0051-R0-2  DM3-0051-R0-4")
        self.assertEqual(prog, "")
        self.assertIn("DM3-0051-R0-2, DM3-0051-R0-4", problema)

    def test_lettura_registra_solo_dati_certi(self):
        from .models import SmoCartacea

        n = self._leggi()
        self.assertEqual(n["nuove"], 8)
        self.assertFalse(SmoCartacea.objects.filter(nome_file="PN-A1_E0.pdf").exists())
        a = SmoCartacea.objects.get(nome_file="DM3-0112-R0-2_1.pdf")
        self.assertEqual((a.pn, a.programma, a.tipo, a.pagine, a.problemi), ("PN-A1", "DM3-0112-R0-2", "smo", 3, ""))
        foro = SmoCartacea.objects.get(nome_file="FORO NON SEMPRE PASSANTE.pdf")
        self.assertEqual(foro.programma, "")
        self.assertIn("non è un codice programma", foro.problemi)
        self.assertIn("più programmi", SmoCartacea.objects.get(nome_file__startswith="DM3-0051").problemi)
        self.assertIn("Non è un PDF", SmoCartacea.objects.get(nome_file="note.txt").problemi)
        rotto = SmoCartacea.objects.get(nome_file="MK1-0001-R0-1.pdf")
        self.assertEqual(rotto.programma, "MK1-0001-R0-1")
        self.assertIn("non si apre", rotto.problemi)
        b2 = SmoCartacea.objects.get(nome_file="PN-B2_SMO.pdf")
        self.assertEqual((b2.tipo, b2.programma), ("storica", ""))
        self.assertIn("catalogo P/N", b2.problemi)
        self.assertTrue(SmoCartacea.objects.filter(percorso="PN-C3\\File\\PN-C3_SMO.pdf").exists())
        self.assertIn("8 file letti", SmoImpostazioni.attuali().archivio_esito)

    def test_seconda_lettura_e_file_sparito(self):
        import os

        from .models import SmoCartacea

        self._leggi()
        os.remove(os.path.join(self.radice, "PN-A1", "SMO", "DM3-0112-R0-2.pdf"))
        n = self._leggi()
        self.assertEqual((n["nuove"], n["sparite"]), (0, 1))
        self.assertEqual(SmoCartacea.objects.count(), 8)
        self.assertFalse(SmoCartacea.objects.get(nome_file="DM3-0112-R0-2.pdf").presente)

    def test_percorso_non_esce_dalla_radice(self):
        from . import archivio
        from .models import SmoCartacea

        fuori = SmoCartacea(percorso="..\\..\\Windows\\win.ini", pn="X", nome_file="win.ini")
        self.assertIsNone(archivio.percorso_file(fuori))

    def test_pagine_permessi_e_collegamenti(self):
        from unittest import mock

        from . import suggerimenti
        from .models import SmoCartacea

        self._leggi()
        self.client.force_login(self.lettore)
        r = self.client.get(reverse("smo:archivio"))
        self.assertContains(r, "DM3-0112-R0-2_1.pdf")
        self.assertNotContains(r, "Il file non c'è più")
        r = self.client.get(reverse("smo:archivio"), {"vista": "controllare"})
        self.assertContains(r, "FORO NON SEMPRE PASSANTE.pdf")
        self.assertNotContains(r, "DM3-0112-R0-2_1.pdf")
        c = SmoCartacea.objects.get(nome_file="DM3-0112-R0-2.pdf")
        r = self.client.get(reverse("smo:archivio_file", args=[c.pk]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        # Leggere tutto chiude il file; niente r.close(): manderebbe request_finished e chiuderebbe il DB dei test.
        self.assertTrue(b"".join(r.streaming_content).startswith(b"%PDF"))
        # Il portale web senza permesso sulla share: messaggio chiaro, non errore 500.
        with mock.patch("builtins.open", side_effect=PermissionError(13, "Accesso negato")):
            r = self.client.get(reverse("smo:archivio_file", args=[c.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertIn("non ha il permesso di leggere la cartella", r.content.decode())
        # Leggere l'archivio: solo con «SMO - Impostazioni».
        self.assertIn(self.client.post(reverse("smo:archivio_leggi")).status_code, (302, 403))
        self.client.force_login(self.admin)
        with mock.patch("smo.tasks.accoda_lettura", return_value=True) as accoda:
            self.assertEqual(self.client.post(reverse("smo:archivio_leggi")).status_code, 302)
        accoda.assert_called_once()
        voci = suggerimenti.suggerisci("programma", "", "PN-A1")
        self.assertIn("DM3-0112-R0-2", [v["valore"] for v in voci])
        self.client.force_login(self.lettore)
        dati = self.client.get(reverse("api_global_search"), {"q": "DM3-0112"}).json()
        self.assertTrue(any(x["tipo"] == "smo" and "SMO cartacea" in x["sub"] for x in dati["results"]))

    def test_assistente_ai_con_permesso(self):
        from ai_assistant import risorse_rag

        self._leggi()
        fonti = []
        risorse_rag._chunks_smo(lambda source, *a: fonti.append(source) or [source])
        self.assertTrue(any(f.startswith("smocarta:") for f in fonti))
        self.assertTrue(risorse_rag.chunk_consentito("smocarta:1#0", frozenset({"smo:*"})))
        self.assertFalse(risorse_rag.chunk_consentito("smocarta:1#0", frozenset({"risorsa:1"})))
        self.assertFalse(risorse_rag.chunk_consentito("smo:1#0", frozenset()))
