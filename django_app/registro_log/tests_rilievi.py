"""Test dei rilievi della revisione del Registro accessi (archivio, sigilli, ricevuta, conservazione, report,
indirizzi degli AdS, regole syslog, «Da guardare», semaforo). Solo dati sintetici."""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from django.core import mail
from django.core.files.base import ContentFile
from django.http import QueryDict
from django.test import TestCase, override_settings
from django.utils import timezone

from . import archivio, consulta, esterni, flussi, regole, reportistica, ricevute, stato
from .models import (
    AccountAD,
    AmministratoreSistema,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    ReportProdotto,
    RigaEsterna,
    SigilloGiorno,
)

CHIAVE = "chiave-di-prova-dei-rilievi"


def _ora(giorno: date, ore: int = 10):
    return timezone.make_aware(datetime.combine(giorno, time(ore, 0)))


class _Base(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-rilievi-"))
        imp = Impostazioni.corrente()
        imp.attivo = True
        imp.cartella_archivio = str(self.tmp / "archivio")
        imp.save()
        self.oggi = timezone.localdate()
        self.ieri = self.oggi - timedelta(days=1)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scrivi(self, giorno: date, flusso: str = flussi.ADS, righe: int = 1):
        s = archivio.Scrittore()
        for i in range(righe):
            s.scrivi(1, {"id": 4624, "i": i}, _ora(giorno) + timedelta(seconds=i), flusso=flusso)
        s.chiudi()


# ── 1. Righe di un giorno già sigillato ──────────────────────────────────────


class GiornoChiusoTests(_Base):
    def test_riga_di_un_giorno_sigillato_va_nel_giorno_in_corso(self):
        self.scrivi(self.ieri)
        archivio.sigilla(self.ieri, flussi.ADS)
        self.assertTrue(archivio.percorso_gz(self.ieri, flusso=flussi.ADS).exists())
        s = archivio.Scrittore()
        giorno, n = s.scrivi(1, {"id": 4624, "tardi": True}, _ora(self.ieri, 23), flusso=flussi.ADS)
        s.chiudi()
        self.assertEqual((giorno, n), (self.oggi, 1))
        self.assertFalse(archivio.percorso(self.ieri, flusso=flussi.ADS).exists())  # niente file orfano accanto al .gz

    def test_mai_indietro_rispetto_al_giorno_aperto(self):
        s = archivio.Scrittore()
        s.scrivi(1, {"id": 1}, flusso=flussi.ACCESSI)
        giorno, n = s.scrivi(1, {"id": 2}, _ora(self.ieri, 23), flusso=flussi.ACCESSI)
        s.chiudi()
        self.assertEqual((giorno, n), (self.oggi, 2))

    def test_riga_esterna_rimasta_in_coda_dopo_la_chiusura(self):
        from .raccoglitore import Raccoglitore

        FonteLog.objects.create(nome="Microsoft 365", tipo=FonteLog.TIPO_M365, ruolo="altro", silenzio_max_ore=0)
        esterni.da_entra_audit([{
            "id": "aud-tardi", "activityDisplayName": "Add member to role", "category": "RoleManagement",
            "result": "success", "activityDateTime": "2026-11-20T08:00:00Z",
            "initiatedBy": {"user": {"userPrincipalName": "admin.finto@esempio.invalid"}},
            "targetResources": [{"userPrincipalName": "utente.finto@esempio.invalid", "modifiedProperties": []}]}])
        riga = RigaEsterna.objects.get(chiave="m365a|aud-tardi")
        RigaEsterna.objects.filter(pk=riga.pk).update(creata_il=_ora(self.ieri, 23))
        archivio.sigilla(self.ieri, flussi.ADS)  # il ciclo ha chiuso ieri mentre la riga era in coda
        r = Raccoglitore()
        r.carica()
        self.assertEqual(r.accoda_esterne(), 1)
        r._fermo.set()
        r.ciclo_scrittore()
        riga.refresh_from_db()
        self.assertEqual(riga.archivio_giorno, self.oggi)
        self.assertFalse(archivio.percorso(self.ieri, flusso=flussi.ADS).exists())
        ev = EventoRegistro.objects.get(categoria="gruppo_privilegiato")
        self.assertEqual(ev.archivio_giorno, self.oggi)
        self.assertEqual(archivio.leggi_riga(self.oggi, ev.archivio_riga, flussi.ADS)["d"]["id"], "aud-tardi")


# ── 3. Scrittura: niente righe ferme nel buffer ──────────────────────────────


class ScritturaSubitoTests(_Base):
    def test_riga_subito_nel_file(self):
        s = archivio.Scrittore()
        giorno, n = s.scrivi(1, {"id": 4624}, flusso=flussi.ACCESSI)
        # Senza flush né chiusura: la riga è già nel file (un errore dopo non la perde).
        testo = archivio.percorso(giorno, flusso=flussi.ACCESSI).read_text(encoding="utf-8")
        self.assertEqual(json.loads(testo.splitlines()[-1])["n"], n)
        s.chiudi()

    def test_errore_di_scrittura_perde_solo_la_riga_in_corso(self):
        s = archivio.Scrittore()
        s.scrivi(1, {"id": 1}, flusso=flussi.ACCESSI)
        s.scrivi(1, {"id": 2}, flusso=flussi.ACCESSI)
        f = s._aperti[flussi.ACCESSI]
        vero = f.fh

        class Pieno:
            def write(self, testo):
                vero.write(testo[:5])  # metà riga
                raise OSError(28, "No space left on device")

            def flush(self):
                vero.flush()

            def close(self):
                vero.close()

        f.fh = Pieno()
        with self.assertRaises(OSError):
            s.scrivi(1, {"id": 3}, flusso=flussi.ACCESSI)
        giorno, n = s.scrivi(1, {"id": 3}, flusso=flussi.ACCESSI)  # riprova: la riga a metà viene tolta
        s.chiudi()
        self.assertEqual(n, 3)
        righe = archivio.percorso(giorno, flusso=flussi.ACCESSI).read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(x)["d"]["id"] for x in righe], [1, 2, 3])


# ── 2. Declassamento dei sigilli v2 → v1 ─────────────────────────────────────


class DeclassamentoTests(_Base):
    def _falso_v1(self, s, precedente):
        h = archivio.hash_sigillo(s.giorno, s.righe, s.hash_ultima_riga, s.sha256_file, precedente, "v1", s.flusso)
        SigilloGiorno.objects.filter(pk=s.pk).update(versione="v1", hash_precedente=precedente, hash_sigillo=h)
        s.refresh_from_db()
        return s

    @override_settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE)
    def test_v1_dopo_un_v2_rifiutato(self):
        g1, g2 = date(2026, 10, 1), date(2026, 10, 2)
        for g in (g1, g2):
            self.scrivi(g)
        s1, s2 = archivio.sigilla(g1, flussi.ADS), archivio.sigilla(g2, flussi.ADS)
        self.assertEqual((s1.versione, s2.versione), ("v2", "v2"))
        s2 = self._falso_v1(s2, s1.hash_sigillo)
        ok, testo = archivio.verifica_sigillo(s2)
        self.assertFalse(ok)
        self.assertIn("dopo un sigillo con chiave", testo)

    @override_settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE)
    def test_catena_intera_rifatta_v1_scoperta_dall_audit(self):
        g1, g2 = date(2026, 10, 3), date(2026, 10, 4)
        for g in (g1, g2):
            self.scrivi(g)
        s1, s2 = archivio.sigilla(g1, flussi.ADS), archivio.sigilla(g2, flussi.ADS)
        s1 = self._falso_v1(s1, archivio.ZERO)
        s2 = self._falso_v1(s2, s1.hash_sigillo)
        for s in (s1, s2):
            ok, testo = archivio.verifica_sigillo(s)
            self.assertFalse(ok, s.giorno)
        self.assertIn("audit del portale", archivio.verifica_sigillo(s1)[1])

    def test_v1_legittimo_resta_integro_con_la_chiave(self):
        g = date(2026, 10, 5)
        self.scrivi(g)
        s = archivio.sigilla(g, flussi.ADS)
        self.assertEqual(s.versione, "v1")
        with self.settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE):
            ok, testo = archivio.verifica_sigillo(s)
        self.assertTrue(ok, testo)


# ── 4. Ricevuta: ogni sigillo una volta, anche se nasce tardi ────────────────


class RicevutaTardiTests(_Base):
    def test_sigillo_nato_dopo_l_invio_parte_con_la_ricevuta_dopo(self):
        oggi = date(2026, 10, 12)
        sabato, domenica = date(2026, 10, 10), date(2026, 10, 11)
        for g in (sabato, domenica):
            self.scrivi(g, flussi.ADS)
            archivio.sigilla(g, flussi.ADS)
        Impostazioni.objects.filter(pk=Impostazioni.corrente().pk).update(ricevuta_destinatari="dpo@esempio.invalid")
        self.assertTrue(ricevute.invia(oggi)["inviata"])
        # Il file accessi di sabato era bloccato: il suo sigillo nasce dopo la ricevuta.
        self.scrivi(sabato, flussi.ACCESSI)
        tardi = archivio.sigilla(sabato, flussi.ACCESSI)
        esito = ricevute.invia(oggi + timedelta(days=1))
        self.assertTrue(esito["inviata"])
        allegato = json.loads(mail.outbox[-1].attachments[0][1])
        self.assertIn({"giorno": sabato.isoformat(), "flusso": flussi.ACCESSI, "righe": 1, "versione": tardi.versione,
                       "hash_sigillo": tardi.hash_sigillo}, allegato["sigilli"])
        self.assertEqual(len(allegato["sigilli"]), 1)  # quelli già mandati non ripartono
        self.assertFalse(SigilloGiorno.objects.filter(ricevuta_il__isnull=True).exists())
        self.assertEqual(Impostazioni.corrente().ricevuta_fino_al, domenica)


# ── 5. Conservazione in mesi di calendario ───────────────────────────────────


class LimiteCalendarioTests(TestCase):
    def test_sei_mesi_compiuti_anche_nell_ultima_ora(self):
        imp = Impostazioni.corrente()
        imp.conservazione_mesi = 6
        # 01/02/2027: il 01/08/2026 ha appena compiuto 6 mesi a mezzanotte, la sera non ancora → si tiene.
        limite = flussi.limite(flussi.ADS, date(2027, 2, 1), imp)
        self.assertLess(limite, date(2026, 8, 1))
        self.assertEqual(limite, date(2026, 7, 31))
        self.assertEqual(flussi.limite(flussi.ADS, date(2026, 8, 31), imp), date(2026, 2, 27))


# ── 6. File dei report: quanto il flusso più breve dei dati ──────────────────


class FileReportTests(_Base):
    def setUp(self):
        super().setUp()
        self._privati = override_settings(PRIVATE_ATTACHMENTS_ROOT=self.tmp / "privati")
        self._privati.enable()

    def tearDown(self):
        self._privati.disable()
        super().tearDown()

    def _prodotto(self, codice, giorni_fa):
        rp = ReportProdotto(codice=codice, titolo=codice, dal=self.oggi, al=self.oggi, formato="pdf", impronta="0" * 64)
        rp.file.save(f"{codice}.pdf", ContentFile(b"%PDF finto"), save=False)
        rp.save()
        ReportProdotto.objects.filter(pk=rp.pk).update(creato_il=timezone.now() - timedelta(days=giorni_fa))
        return rp

    def test_report_degli_accessi_segue_la_durata_degli_accessi(self):
        imp = Impostazioni.corrente()
        imp.conservazione_accessi_mesi = 1
        imp.conservazione_apparati_mesi = 1
        imp.save()
        self.assertEqual(reportistica.mesi_file("falliti", imp), 1)
        self.assertEqual(reportistica.mesi_file("ads", imp), flussi.mesi(flussi.ADS, imp))
        self.assertEqual(reportistica.mesi_file("consultazioni", imp), flussi.mesi(flussi.CONSULTAZIONI, imp))
        falliti, ads = self._prodotto("falliti", 70), self._prodotto("ads", 70)
        self.assertEqual(reportistica.pulisci_file(), 1)
        falliti.refresh_from_db()
        ads.refresh_from_db()
        self.assertFalse(falliti.file)
        self.assertTrue(ads.file)


# ── 9. Destinatari: la casella personale di un AdS con account amministrativo separato ──


class IndirizziAdsTests(TestCase):
    def test_casella_personale_di_un_ads_rifiutata(self):
        AccountAD.objects.create(sam="adm-finto", gruppi_privilegiati=["Domain Admins"], anagrafica_id=77)
        AccountAD.objects.create(sam="mario.finto", email="mario.finto@esempio.invalid", anagrafica_id=77)
        AccountAD.objects.create(sam="altra.persona", email="altra.persona@esempio.invalid", anagrafica_id=78)
        self.assertEqual(ricevute.indirizzi_di_amministratori(
            ["mario.finto@esempio.invalid", "altra.persona@esempio.invalid"]), ["mario.finto@esempio.invalid"])

    def test_nomina_con_persona_e_casella_m365(self):
        from security.models import UtenteM365

        AmministratoreSistema.objects.create(nome="Persona Finta", account="ESEMPIO\\adm-pf", anagrafica_id=91,
                                             nominato_il=date(2026, 1, 1))
        UtenteM365.objects.create(entra_id="e-91", upn="p.finta@esempio.invalid", email="p.finta@esempio.invalid",
                                  alias_mail=["pf@esempio.invalid"], anagrafica_id=91)
        self.assertEqual(sorted(ricevute.indirizzi_di_amministratori(
            ["p.finta@esempio.invalid", "pf@esempio.invalid", "dpo@esempio.invalid"])),
            ["p.finta@esempio.invalid", "pf@esempio.invalid"])


# ── 11. Regole syslog: utenti cancellati sul NAS ─────────────────────────────


class SyslogNasTests(TestCase):
    def test_utente_cancellato_sul_nas_attribuito_all_amministratore(self):
        for msg in ("User [admin] deleted user [bob].", "User [admin] removed user [bob] from group [administrators]."):
            idx = regole.classifica_syslog({"msg": msg})
            self.assertEqual(idx.account, "admin", msg)
            self.assertNotIn("iLO", idx.descrizione)

    def test_ilo_resta_riconosciuto(self):
        idx = regole.classifica_syslog({"msg": "Added user operatore by admin."})
        self.assertEqual(idx.categoria, "account_modificato")
        self.assertIn("iLO", idx.descrizione)


# ── 12. «Da guardare»: il numero è quello delle righe che il link apre ───────


class DaGuardareTests(TestCase):
    def test_link_apre_esattamente_le_volte_contate(self):
        ora = timezone.now() - timedelta(hours=1)
        base = {"categoria": "accesso_privilegiato", "account": "adm.finto", "host": "DC01", "privilegiato": True,
                "gravita": "info", "descrizione": "Accesso"}
        for i in range(3):
            EventoRegistro.objects.create(quando=ora - timedelta(minutes=i), fuori_orario=True, **base)
        for i in range(37):
            EventoRegistro.objects.create(quando=ora - timedelta(minutes=10 + i), fuori_orario=False, **base)
        # stesso account scritto con il dominio: altra riga, non va contata nella prima
        EventoRegistro.objects.create(quando=ora, fuori_orario=True, **{**base, "account": "ESEMPIO\\adm.finto"})
        # evento critico senza account: il link non deve aprire gli eventi di tutti gli account
        EventoRegistro.objects.create(quando=ora, categoria="registro_cancellato", gravita="high", account="", host="SRV01",
                                      descrizione="Registro cancellato")
        EventoRegistro.objects.create(quando=ora, categoria="registro_cancellato", gravita="high", account="altro.finto",
                                      host="SRV01", descrizione="Registro cancellato")
        righe = stato.da_guardare()["righe"]
        self.assertTrue(righe)
        for r in righe:
            parametri = QueryDict(urlsplit(r["url"]).query)
            self.assertEqual(consulta.conta(parametri), r["n"], r["url"])
        prima = next(r for r in righe if r["account"] == "adm.finto")
        self.assertEqual(prima["n"], 3)


# ── 16. Semaforo: i non valutabili non sono «a posto» ────────────────────────


class SemaforoTests(TestCase):
    def test_non_valutabili_contati_a_parte(self):
        s = stato.semaforo()  # appena installato: niente sigilli, niente ricevuta, verifica non dovuta
        self.assertTrue(s["non_valutabili"])
        self.assertEqual(s["a_posto"], sum(1 for c in s["controlli"] if c["ok"] is True))
        self.assertEqual(s["non_valutabili"], sum(1 for c in s["controlli"] if c["ok"] is None))
        self.assertEqual(s["a_posto"] + s["non_valutabili"] + s["da_sistemare"], s["totale"])
