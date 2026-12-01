"""SMO: numerazione, flusso a tre firme, permessi, coda «Da gestire», report, export, PDF, collegamenti. Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from core.models import PermissionDefinition, UserPermissionGrant
from tasks.tests_utils import TasksBaseTestCase, _create_user_with_legacy

from . import report as rep
from . import services as sv
from .acl_bootstrap import PERM_ESEGUI, PERM_REDIGI, PERM_VERIFICA, PERM_VIEW, bootstrap_smo_acl
from .models import SchedaModifica as SMO, SmoEvento, SmoImpostazioni

S = SMO.Stato


def _dati(**extra):
    d = {"pn": "PN-PROVA-1", "esponente": "B", "mod_programma": True, "programma": "MZ3-003-R0-1",
         "revisione_prima": "R0", "motivazione": "Quota in deriva", "descrizione": "Correggere offset T12",
         "metodo_controllo": "CMM sui primi 3 pezzi", "origine": SMO.Origine.MIGLIORIA}
    d.update(extra)
    return d


class SmoBase(TasksBaseTestCase):
    def setUp(self):
        super().setUp()
        bootstrap_smo_acl(force=True)
        self.admin = _create_user_with_legacy(username="smo-adm", legacy_user_id=901, role_id=1, role_name="admin")
        self.redattore = self._utente("smo-red", 902, PERM_REDIGI)
        self.cam = self._utente("smo-cam", 903, PERM_ESEGUI)
        self.cam2 = self._utente("smo-cam2", 906, PERM_ESEGUI)
        self.cqu = self._utente("smo-cqu", 904, PERM_VERIFICA)
        self.lettore = self._utente("smo-let", 905)
        imp = SmoImpostazioni.attuali()
        imp.esecutori.set([self.cam, self.cam2])
        imp.verificatori.set([self.cqu])
        imp.avvisi_email = False
        imp.save()
        self._refresh_acl_cache()

    def _utente(self, username, lid, *perm):
        u = _create_user_with_legacy(username=username, legacy_user_id=lid, role_id=2, role_name="operatore")
        u.first_name, u.last_name = "Prova", username.split("-")[-1].title()
        u.save()
        for code in (PERM_VIEW, *perm):
            self.assertTrue(PermissionDefinition.objects.filter(code=code).exists())
            UserPermissionGrant.objects.create(legacy_user_id=lid, permission_id=code, enabled=True)
        return u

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
        self.assertRedirects(r, reverse("smo:dettaglio", args=[smo.pk]))
        self.assertEqual((smo.stato, smo.esecutore, smo.pn), (S.DA_ESEGUIRE, self.cam, "PN-PROVA-2"))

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
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "fatto", "revisione_dopo": "R2"})
        self.client.force_login(self.cqu)
        self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "verifica", "esito": "CONFORME", "note": ""})
        smo.refresh_from_db()
        self.assertEqual(smo.stato, S.CHIUSA)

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
        r = self.client.post(reverse("smo:azione", args=[smo.pk]), {"tipo": "esegui", "esito": "anche io", "revisione_dopo": "R9"})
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

