"""Test dell'archivio a flussi (PROGETTO.md §3, R3, R5, R11, R12).

Solo dati sintetici: account, host e indirizzi inventati.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import archivio, flussi, regole
from .models import (
    AmministratoreSistema,
    ConsultazioneDaArchiviare,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    RiepilogoMese,
    SigilloGiorno,
)
from .tests import evento_xml


def _ora(giorno: date, ore: int = 10, secondi: int = 0):
    return timezone.make_aware(datetime.combine(giorno, time(ore, 0))) + timedelta(seconds=secondi)


class _Base(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-flussi-"))
        imp = Impostazioni.corrente()
        imp.cartella_archivio = str(self.tmp / "archivio")
        imp.save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scrivi(self, giorno: date, flusso: str, righe: int, *, inizio: int = 0, scrittore=None):
        s = scrittore or archivio.Scrittore()
        for i in range(righe):
            s.scrivi(1, {"id": 4624, "i": inizio + i, "flusso_prova": flusso}, _ora(giorno, secondi=inizio + i), flusso=flusso)
        if scrittore is None:
            s.chiudi()
        return s


# ── Classificazione prima della scrittura ───────────────────────────────────


class ClassificazioneTests(TestCase):
    PRIV = {"admin.it"}

    def _w(self, eid, **dati):
        return {"id": eid, "dati": dati}

    def test_regole_in_ordine(self):
        c = flussi.classifica
        # account privilegiato (anche solo nei dati grezzi, riga fuori dal catalogo) → ads
        self.assertEqual(c(self._w(4624, TargetUserName="ESEMPIO\\Admin.IT", LogonType="3"), None, self.PRIV,
                           syslog=False), flussi.ADS)
        idx = regole.Indice("accesso_fallito", "x", "admin.it@esempio.local")
        self.assertEqual(c(self._w(4625), idx, self.PRIV, syslog=False), flussi.ADS)
        # operazione amministrativa di un utente qualunque → ads
        idx = regole.Indice("account_creato", "x", "mrossi", account_target="nuovo.utente")
        self.assertEqual(c(self._w(4720), idx, self.PRIV, syslog=False), flussi.ADS)
        # file, stampe, USB → riservati (anche senza voce di catalogo)
        idx = regole.Indice("file_letto", "x", "mrossi")
        self.assertEqual(c(self._w(4663), idx, self.PRIV, syslog=False), flussi.RISERVATI)
        self.assertEqual(c(self._w(4663, SubjectUserName="mrossi"), None, self.PRIV, syslog=False), flussi.RISERVATI)
        self.assertEqual(c({"id": 307, "prov": "Microsoft-Windows-PrintService", "dati": {}}, None, self.PRIV,
                           syslog=False), flussi.RISERVATI)
        # file, stampe e USB di un AdS restano riservati (R12: flussi separati, durata dei riservati)
        self.assertEqual(c(self._w(4663, SubjectUserName="admin.it"), None, self.PRIV, syslog=False), flussi.RISERVATI)
        self.assertEqual(c(self._w(6416, SubjectUserName="admin.it"), None, self.PRIV, syslog=False), flussi.RISERVATI)
        idx = regole.Indice("file_eliminato", "x", "admin.it")
        self.assertEqual(c(self._w(4660), idx, self.PRIV, syslog=False), flussi.RISERVATI)
        # syslog senza account → apparati; con un account non AdS → accessi
        self.assertEqual(c({"raw": "link down", "msg": "link down"}, None, self.PRIV, syslog=True), flussi.APPARATI)
        idx = regole.Indice("accesso", "x", "operatore")
        self.assertEqual(c({"raw": "x"}, idx, self.PRIV, syslog=True), flussi.ACCESSI)
        idx = regole.Indice("configurazione", "x")
        self.assertEqual(c({"raw": "x"}, idx, self.PRIV, syslog=True), flussi.ADS)
        # il resto → accessi
        idx = regole.Indice("accesso_fallito", "x", "mrossi")
        self.assertEqual(c(self._w(4625, TargetUserName="mrossi"), idx, self.PRIV, syslog=False), flussi.ACCESSI)
        self.assertEqual(c(self._w(4634), None, self.PRIV, syslog=False), flussi.ACCESSI)
        # consultazioni del registro
        self.assertEqual(c({"flusso": "consultazioni"}, None, self.PRIV, syslog=False), flussi.CONSULTAZIONI)

    def test_conservazione_minimi(self):
        imp = Impostazioni.corrente()
        imp.conservazione_mesi = 1  # sotto il minimo del Garante: vale 6
        imp.conservazione_accessi_mesi = 0
        imp.conservazione_consultazioni_mesi = 3
        self.assertEqual(flussi.mesi(flussi.ADS, imp), 6)
        self.assertEqual(flussi.mesi(flussi.ACCESSI, imp), flussi.FLUSSI[flussi.ACCESSI].predefinito)  # 0 = non impostato
        self.assertEqual(flussi.mesi(flussi.CONSULTAZIONI, imp), 12)
        imp.conservazione_accessi_mesi = 2
        imp.conservazione_riservati_mesi = 1
        imp.conservazione_apparati_mesi = 1
        # lo storico «tutto» tiene la durata più lunga dei flussi di dati
        self.assertEqual(flussi.mesi(flussi.TUTTO, imp), 6)

    def test_modulo_rifiuta_sotto_il_minimo(self):
        from .forms import ImpostazioniForm

        base = {"attivo": "on", "syslog_indirizzo": "0.0.0.0", "syslog_porta": 514, "orario_inizio": "07:00",
                "orario_fine": "19:00", "conservazione_mesi": 12}
        f = ImpostazioniForm({**base, "conservazione_mesi": 5}, instance=Impostazioni.corrente())
        self.assertFalse(f.is_valid())
        self.assertIn("6 mesi", str(f.errors["conservazione_mesi"]))
        f = ImpostazioniForm({**base, "conservazione_accessi_mesi": 0, "conservazione_consultazioni_mesi": 11},
                             instance=Impostazioni.corrente())
        self.assertFalse(f.is_valid())
        self.assertIn("conservazione_accessi_mesi", f.errors)
        self.assertIn("conservazione_consultazioni_mesi", f.errors)
        f = ImpostazioniForm({**base, "conservazione_accessi_mesi": 2, "conservazione_riservati_mesi": 1},
                             instance=Impostazioni.corrente())
        self.assertTrue(f.is_valid(), f.errors)
        imp = f.save()
        self.assertEqual((imp.conservazione_accessi_mesi, imp.conservazione_riservati_mesi,
                          imp.conservazione_consultazioni_mesi), (2, 1, 24))


class RaccoglitoreFlussiTests(_Base):
    def _accesso(self, rec, utente, ora, tipo="10"):
        from defusedxml import ElementTree

        quando = ora.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
        return regole.normalizza_windows(ElementTree.fromstring(evento_xml(
            4624, rec, {"TargetUserName": utente, "LogonType": tipo, "IpAddress": "10.0.0.5"}, quando=quando)))

    def test_ogni_riga_nel_suo_flusso_e_catalogo_che_punta_al_file_giusto(self):
        from .raccoglitore import Raccoglitore

        AmministratoreSistema.objects.create(nome="Admin Prova", account="ESEMPIO\\admin.it")
        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        sw = FonteLog.objects.create(nome="SW01", tipo=FonteLog.TIPO_SYSLOG, ruolo="switch", indirizzi_ip="10.0.0.30")
        r = Raccoglitore()
        r.carica()
        ora = timezone.now()
        r.coda.put(("windows", dc.pk, self._accesso(1, "admin.it", ora), ora))
        r.coda.put(("windows", dc.pk, self._accesso(2, "admin.it", ora), ora))  # doppione: fuori dal catalogo, non dall'archivio
        r.coda.put(("windows", dc.pk, self._accesso(3, "mrossi", ora), ora))
        r.coda.put(("syslog", sw.pk, b"<14>Oct 20 08:00:01 sw01 interfaccia Gi1/0/1 down", "10.0.0.30", ora))
        r._fermo.set()
        r.ciclo_scrittore()
        oggi = timezone.localdate(ora)
        conta = {f: len(archivio.percorso(oggi, flusso=f).read_text(encoding="utf-8").splitlines())
                 for f in flussi.CODICI if archivio.percorso(oggi, flusso=f).exists()}
        # R3: nel flusso degli amministratori ogni riga letta degli AdS, anche quella accorpata nel catalogo
        self.assertEqual(conta, {"ads": 2, "accessi": 1, "apparati": 1})
        self.assertFalse(archivio.percorso(oggi).exists())  # niente più file storico
        self.assertEqual(r.scrittore.righe_per_flusso(), {"ads": 2, "accessi": 1, "apparati": 1})
        ev_admin = EventoRegistro.objects.get(account="admin.it")
        ev_rossi = EventoRegistro.objects.get(account="mrossi")
        self.assertEqual((ev_admin.flusso, ev_rossi.flusso), ("ads", "accessi"))
        for ev in (ev_admin, ev_rossi):
            riga = archivio.leggi_riga(ev.archivio_giorno, ev.archivio_riga, ev.flusso)
            self.assertEqual(riga["d"]["dati"]["TargetUserName"], ev.account)
        # Ricatalogo dall'archivio: stesse voci, stessi flussi
        EventoRegistro.objects.all().delete()
        self.assertEqual(r.ricataloga_giorni([oggi]), 2)
        self.assertEqual(sorted(EventoRegistro.objects.values_list("flusso", flat=True)), ["accessi", "ads"])

    def test_consultazioni_nel_loro_flusso(self):
        from .raccoglitore import Raccoglitore

        c = ConsultazioneDaArchiviare.objects.create(utente="revisore.prova", azione="registro_log_ricerca",
                                                     dettagli={"account": "mrossi"})
        r = Raccoglitore()
        r.carica()
        r.accoda_consultazioni()
        r._fermo.set()
        r.ciclo_scrittore()
        c.refresh_from_db()
        p = archivio.percorso(c.archivio_giorno, flusso="consultazioni")
        self.assertTrue(p.exists())
        self.assertEqual(c.archivio_riga, 1)
        self.assertEqual(archivio.ricalcola(p.read_text(encoding="utf-8").splitlines(), c.archivio_giorno,
                                            "consultazioni")["errore"], "")


# ── Catena, sigilli e manomissioni per flusso ───────────────────────────────


class CatenaPerFlussoTests(_Base):
    def test_numerazione_e_catena_indipendenti(self):
        g = date(2026, 10, 1)
        s = archivio.Scrittore()
        for i in range(3):  # righe alternate tra due flussi nello stesso giorno
            s.scrivi(1, {"id": 4672, "i": i}, _ora(g, secondi=i), flusso="ads")
            s.scrivi(1, {"id": 4625, "i": i}, _ora(g, secondi=i), flusso="accessi")
        s.chiudi()
        for f in ("ads", "accessi"):
            righe = archivio.percorso(g, flusso=f).read_text(encoding="utf-8").splitlines()
            self.assertEqual([json.loads(x)["n"] for x in righe], [1, 2, 3])
            self.assertEqual(archivio.ricalcola(righe, g, f)["errore"], "")
            # la catena parte dal seme del flusso: lo stesso file letto come un altro flusso non torna
            self.assertNotEqual(archivio.ricalcola(righe, g, flussi.TUTTO)["errore"], "")

    def test_sigilli_per_giorno_e_flusso_legati_al_giorno_prima_dello_stesso_flusso(self):
        g1, g2 = date(2026, 10, 1), date(2026, 10, 2)
        self.scrivi(g1, "ads", 2)
        self.scrivi(g1, "accessi", 3)
        self.scrivi(g2, "accessi", 1)
        creati = archivio.sigilla_mancanti(date(2026, 10, 4))
        chiavi = sorted((s.giorno, s.flusso) for s in creati)
        # ads parte dal suo primo file e ha il sigillo anche nei giorni senza righe (continuità)
        self.assertEqual(chiavi, [(g1, "accessi"), (g1, "ads"), (g2, "accessi"), (g2, "ads"),
                                  (date(2026, 10, 3), "accessi"), (date(2026, 10, 3), "ads")])
        ads1 = SigilloGiorno.objects.get(giorno=g1, flusso="ads")
        ads2 = SigilloGiorno.objects.get(giorno=g2, flusso="ads")
        acc1 = SigilloGiorno.objects.get(giorno=g1, flusso="accessi")
        self.assertEqual((ads1.righe, acc1.righe, ads2.righe), (2, 3, 0))
        self.assertEqual(ads1.hash_precedente, archivio.ZERO)
        self.assertEqual(ads2.hash_precedente, ads1.hash_sigillo)
        self.assertEqual(SigilloGiorno.objects.get(giorno=g2, flusso="accessi").hash_precedente, acc1.hash_sigillo)
        self.assertEqual(ads1.file, "2026/10/ads/registro-2026-10-01.jsonl.gz")
        # la formula dei flussi comprende il nome del flusso
        testo = f"v1|2026-10-01|ads|{ads1.righe}|{ads1.hash_ultima_riga}|{ads1.sha256_file}|{ads1.hash_precedente}"
        self.assertEqual(ads1.hash_sigillo, hashlib.sha256(testo.encode()).hexdigest())
        self.assertEqual(archivio.verifica(SigilloGiorno.objects.all())["rotti"], [])
        meta = json.loads(archivio.meta_sigillo(ads1))
        self.assertEqual(meta["flusso"], "ads")
        self.assertIn("<flusso>", meta["come_verificare"])

    def test_manomissione_rilevata_solo_nel_flusso_toccato(self):
        g = date(2026, 10, 5)
        self.scrivi(g, "ads", 3)
        self.scrivi(g, "accessi", 2)
        archivio.sigilla_mancanti(date(2026, 10, 6))
        gz = archivio.percorso_gz(g, flusso="ads")
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            righe = fh.read().splitlines()
        righe[1] = righe[1].replace('"i":1', '"i":99')
        with gzip.open(gz, "wt", encoding="utf-8") as fh:
            fh.write("\n".join(righe) + "\n")
        esito = archivio.verifica(SigilloGiorno.objects.filter(giorno=g))
        self.assertEqual(esito["rotti"], [g])
        self.assertFalse(SigilloGiorno.objects.get(giorno=g, flusso="ads").verifica_ok)
        self.assertTrue(SigilloGiorno.objects.get(giorno=g, flusso="accessi").verifica_ok)
        self.assertEqual(archivio.stato_giorni(SigilloGiorno.objects.filter(giorno=g))[g]["ok"], False)

    def test_file_spostato_in_un_altro_flusso_non_torna(self):
        g = date(2026, 10, 7)
        self.scrivi(g, "accessi", 2)
        archivio.sigilla_mancanti(date(2026, 10, 8))
        s = SigilloGiorno.objects.get(giorno=g, flusso="accessi")
        # qualcuno «sposta» il sigillo e il file nel flusso degli amministratori
        dest = archivio.percorso_gz(g, flusso="ads")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(archivio.percorso_gz(g, flusso="accessi"), dest)
        SigilloGiorno.objects.filter(pk=s.pk).update(flusso="ads", file="2026/10/ads/registro-2026-10-07.jsonl.gz")
        ok, testo = archivio.verifica_sigillo(SigilloGiorno.objects.get(pk=s.pk))
        self.assertFalse(ok, testo)

    def test_riavvio_a_meta_giornata_riprende_ogni_flusso(self):
        g = date(2026, 10, 9)
        prima = archivio.Scrittore()
        self.scrivi(g, "ads", 2, scrittore=prima)
        self.scrivi(g, "accessi", 2, scrittore=prima)
        prima.chiudi()
        with open(archivio.percorso(g, flusso="accessi"), "a", encoding="utf-8") as fh:
            fh.write('{"d":{"id":4625')  # arresto a metà scrittura
        dopo = archivio.Scrittore()
        self.assertEqual(dopo.scrivi(1, {"id": 4672}, _ora(g, 15), flusso="ads"), (g, 3))
        self.assertEqual(dopo.scrivi(1, {"id": 4625}, _ora(g, 15), flusso="accessi"), (g, 3))
        dopo.chiudi()
        self.assertEqual(dopo.n, 6)
        self.assertTrue(any("accessi" in x for x in dopo.riparazioni))
        for f in ("ads", "accessi"):
            s = archivio.sigilla(g, f)
            self.assertTrue(s.verifica_ok, s.verifica_esito)
            self.assertEqual(s.righe, 3)

    def test_cambio_giorno_chiude_i_file_dei_flussi_del_giorno_prima(self):
        g1, g2 = date(2026, 10, 10), date(2026, 10, 11)
        s = archivio.Scrittore()
        s.scrivi(1, {"id": 1}, _ora(g1), flusso="riservati")
        s.scrivi(1, {"id": 2}, _ora(g2), flusso="accessi")
        # il file di ieri del flusso «riservati» non resta aperto: il ciclo lo può comprimere e sigillare
        self.assertNotIn("riservati", s.righe_per_flusso())
        sig = archivio.sigilla(g1, "riservati")
        self.assertEqual(sig.righe, 1)
        s.chiudi()


# ── Compatibilità con i file di prima dei flussi ────────────────────────────


class StoricoTests(_Base):
    def test_file_vecchi_leggibili_verificabili_con_la_formula_di_prima(self):
        g = date(2026, 9, 1)
        self.scrivi(g, flussi.TUTTO, 3)
        self.assertTrue(archivio.percorso(g).exists())
        self.assertEqual(archivio.percorso(g).parent.name, "09")  # nessuna cartella di flusso
        s = archivio.sigilla(g)
        self.assertEqual(s.flusso, flussi.TUTTO)
        testo = f"v1|2026-09-01|{s.righe}|{s.hash_ultima_riga}|{s.sha256_file}|{s.hash_precedente}"
        self.assertEqual(s.hash_sigillo, hashlib.sha256(testo.encode()).hexdigest())
        self.assertEqual(archivio.leggi_riga(g, 2)["d"]["i"], 1)
        self.assertTrue(archivio.verifica_sigillo(s)[0])

    def test_sigillo_creato_prima_della_migrazione_resta_valido(self):
        # Un sigillo di prima: nel database senza flusso (default «tutto»), percorso con le barre di Windows.
        g = date(2026, 9, 2)
        self.scrivi(g, flussi.TUTTO, 2)
        s = archivio.sigilla(g)
        SigilloGiorno.objects.filter(pk=s.pk).update(file="2026\\09\\registro-2026-09-02.jsonl.gz")
        ok, testo = archivio.verifica_sigillo(SigilloGiorno.objects.get(pk=s.pk))
        self.assertTrue(ok, testo)

    def test_giorno_del_rilascio_storico_e_flussi_insieme_poi_solo_flussi(self):
        g1, g2, g3 = date(2026, 9, 3), date(2026, 9, 4), date(2026, 9, 5)
        self.scrivi(g1, flussi.TUTTO, 2)
        self.scrivi(g2, flussi.TUTTO, 1)  # mattina, prima del riavvio con i flussi
        self.scrivi(g2, "accessi", 2, inizio=10)  # pomeriggio
        self.scrivi(g3, "accessi", 1)
        archivio.sigilla_mancanti(date(2026, 9, 8))
        storico = list(SigilloGiorno.objects.filter(flusso=flussi.TUTTO).order_by("giorno").values_list("giorno", "righe"))
        self.assertEqual(storico, [(g1, 2), (g2, 1)])  # lo storico si ferma al suo ultimo file
        self.assertEqual(SigilloGiorno.objects.get(giorno=g2, flusso="accessi").righe, 2)
        self.assertEqual(SigilloGiorno.objects.filter(flusso="accessi").count(), 4)  # dal 4 al 7
        self.assertEqual(archivio.verifica(SigilloGiorno.objects.all())["rotti"], [])
        stato = archivio.stato_giorni(SigilloGiorno.objects.filter(giorno=g2))
        self.assertEqual((stato[g2]["righe"], stato[g2]["flussi"]), (3, 2))

    def test_sposta_archivio_con_flussi_e_unione_del_giorno_aperto(self):
        oggi = timezone.localdate()
        ieri = oggi - timedelta(days=1)
        vecchia, nuova = self.tmp / "vecchia", self.tmp / "nuova"
        archivio.Scrittore(vecchia).scrivi(1, {"id": 1}, _ora(ieri), flusso="ads")
        s = archivio.Scrittore(vecchia)
        s.scrivi(1, {"id": 2}, _ora(oggi, 8), flusso="ads")
        s.scrivi(1, {"id": 3}, _ora(oggi, 8), flusso=flussi.TUTTO)
        s.chiudi()
        s = archivio.Scrittore(nuova)
        s.scrivi(1, {"id": 4}, _ora(oggi, 9), flusso="ads")
        s.chiudi()
        esiti = dict(archivio.sposta_archivio(vecchia, nuova))
        self.assertEqual(esiti[str(Path(f"{oggi:%Y}") / f"{oggi:%m}" / "ads" / f"registro-{oggi:%Y-%m-%d}.jsonl")], "unito")
        righe = archivio.percorso(oggi, nuova, "ads").read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(x)["d"]["id"] for x in righe], [2, 4])
        self.assertEqual(archivio.ricalcola(righe, oggi, "ads")["errore"], "")
        self.assertTrue(archivio.percorso(ieri, nuova, "ads").exists())
        self.assertTrue(archivio.percorso(oggi, nuova).exists())  # anche lo storico


# ── Conservazione per flusso ────────────────────────────────────────────────


class ConservazioneTests(_Base):
    def test_file_e_catalogo_per_flusso(self):
        imp = Impostazioni.corrente()
        imp.conservazione_mesi = 6
        imp.conservazione_accessi_mesi = 1
        imp.conservazione_riservati_mesi = 1
        imp.conservazione_apparati_mesi = 1
        imp.save()
        oggi = date(2026, 11, 30)
        vecchio = date(2026, 8, 1)  # 4 mesi fa: oltre accessi (1), dentro ads (6) e storico (6)
        self.scrivi(vecchio, "ads", 1)
        self.scrivi(vecchio, "accessi", 1)
        self.scrivi(vecchio, flussi.TUTTO, 1)
        for f in ("ads", "accessi", flussi.TUTTO):
            archivio.sigilla(vecchio, f)
        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, host="DC01")
        quando = _ora(vecchio)
        comuni = {"quando": quando, "fonte_id": dc.pk, "archivio_giorno": vecchio, "archivio_riga": 1}
        EventoRegistro.objects.create(categoria="accesso", account="admin.it", privilegiato=True, flusso="ads", **comuni)
        EventoRegistro.objects.create(categoria="accesso", account="mrossi", flusso="accessi", **comuni)
        # voci di prima dei flussi: seguono il flusso in cui finirebbero oggi
        EventoRegistro.objects.create(categoria="accesso", account="admin.vecchio", privilegiato=True, flusso="tutto", **comuni)
        EventoRegistro.objects.create(categoria="accesso", account="bianchi", flusso="tutto", **comuni)
        EventoRegistro.objects.create(categoria="gruppo_modificato", account="verdi", flusso="tutto", **comuni)
        esito = archivio.applica_conservazione(oggi=oggi)
        self.assertEqual(esito["per_flusso"]["accessi"]["giorni"], 1)
        self.assertEqual(esito["per_flusso"]["ads"]["giorni"], 0)
        self.assertEqual(esito["per_flusso"][flussi.TUTTO]["giorni"], 0)
        self.assertFalse(archivio.percorso_gz(vecchio, flusso="accessi").exists())
        self.assertTrue(archivio.percorso_gz(vecchio, flusso="ads").exists())
        self.assertTrue(archivio.percorso_gz(vecchio).exists())
        self.assertIsNotNone(SigilloGiorno.objects.get(giorno=vecchio, flusso="accessi").eliminato_il)
        self.assertEqual(sorted(EventoRegistro.objects.values_list("account", flat=True)),
                         ["admin.it", "admin.vecchio", "verdi"])
        # il sigillo eliminato resta verificabile come «eliminato a fine conservazione»
        self.assertEqual(archivio.verifica(SigilloGiorno.objects.all())["rotti"], [])
        # 7 mesi dopo vanno anche amministratori e storico: mai prima dei 6 mesi
        esito = archivio.applica_conservazione(oggi=date(2027, 3, 15))
        self.assertEqual(esito["per_flusso"]["ads"]["giorni"], 1)
        self.assertEqual(esito["per_flusso"][flussi.TUTTO]["giorni"], 1)
        self.assertFalse(EventoRegistro.objects.exists())

    def test_amministratori_mai_sotto_sei_mesi(self):
        imp = Impostazioni.corrente()
        imp.conservazione_mesi = 1
        imp.save()
        g = date(2026, 6, 1)
        self.scrivi(g, "ads", 1)
        archivio.sigilla(g, "ads")
        self.assertEqual(archivio.applica_conservazione(oggi=date(2026, 10, 1))["per_flusso"]["ads"]["giorni"], 0)
        self.assertEqual(archivio.applica_conservazione(oggi=date(2026, 12, 15))["per_flusso"]["ads"]["giorni"], 1)


# ── Copia, riepiloghi, ricevuta e pagine ────────────────────────────────────


class UsiDelleFunzioniTests(_Base):
    def test_copia_su_cartella_rispecchia_i_flussi(self):
        imp = Impostazioni.corrente()
        imp.copia_cartella = str(self.tmp / "copia")
        imp.save()
        g = date(2026, 10, 12)
        self.scrivi(g, "ads", 1)
        self.scrivi(g, flussi.TUTTO, 1)
        archivio.sigilla(g, "ads")
        archivio.sigilla(g)
        esito = archivio.copia_mancanti()
        self.assertEqual((esito["copiati"], esito["errori"]), (2, 0))
        base = self.tmp / "copia" / "2026" / "10"
        self.assertTrue((base / "ads" / "registro-2026-10-12.jsonl.gz").exists())
        meta = json.loads((base / "ads" / "registro-2026-10-12.sigillo.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["flusso"], "ads")
        self.assertTrue((base / "registro-2026-10-12.jsonl.gz").exists())

    def test_riepilogo_mese_legge_storico_e_flussi_non_le_consultazioni(self):
        from . import riepiloghi

        AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it")
        g1, g2 = date(2026, 9, 10), date(2026, 9, 20)
        accesso = {"id": 4624, "pc": "DC01", "canale": "Security", "t": "2026-09-10T08:00:00Z",
                   "dati": {"TargetUserName": "admin.it", "LogonType": "10", "IpAddress": "10.0.0.5"}}
        s = archivio.Scrittore()
        s.scrivi(None, accesso, _ora(g1), flusso=flussi.TUTTO)
        s.scrivi(None, dict(accesso, t="2026-09-20T08:00:00Z"), _ora(g2), flusso="ads")
        s.scrivi(None, {"flusso": "consultazioni", "azione": "registro_log_ricerca"}, _ora(g2), flusso="consultazioni")
        s.chiudi()
        archivio.sigilla_mancanti(date(2026, 10, 2))
        self.assertTrue(riepiloghi.mese_chiuso(2026, 9, date(2026, 10, 2)))
        rm = riepiloghi.calcola_mese(2026, 9)
        self.assertEqual(rm.per_account["admin.it"]["accessi"], 2)
        self.assertEqual(rm.righe_lette, 2)  # la consultazione non conta
        self.assertEqual(rm.giorni_senza_file, [])
        # un file di un flusso eliminato: il giorno risulta senza file, anche se c'è lo storico di altri giorni
        SigilloGiorno.objects.filter(giorno=g2, flusso="ads").update(eliminato_il=timezone.now())
        archivio.percorso_gz(g2, flusso="ads").unlink()
        rm = riepiloghi.calcola_mese(2026, 9)
        self.assertEqual(rm.giorni_senza_file, [g2.isoformat()])
        self.assertIsInstance(RiepilogoMese.objects.get(anno=2026, mese=9).impronta, str)

    def test_ricevuta_elenca_il_flusso_di_ogni_sigillo(self):
        from . import ricevute

        g = date(2026, 10, 13)
        self.scrivi(g, "ads", 1)
        self.scrivi(g, "accessi", 1)
        archivio.sigilla_mancanti(date(2026, 10, 14))
        dati = ricevute.contenuto(SigilloGiorno.objects.order_by("giorno", "flusso"))
        self.assertEqual([r["flusso"] for r in dati["sigilli"]], ["accessi", "ads"])

    def test_pagina_archivio_e_download_per_flusso(self):
        from core.models import UserOnboarding

        admin = get_user_model().objects.create_user(username="admin.flussi", password="pass-di-prova-123",
                                                    is_staff=True, is_superuser=True)
        UserOnboarding.objects.update_or_create(user=admin, defaults={"completed": True})
        self.client.force_login(admin)
        g = date(2026, 10, 14)
        self.scrivi(g, "ads", 2)
        self.scrivi(g, "accessi", 1)
        archivio.sigilla_mancanti(date(2026, 10, 15))
        r = self.client.get(reverse("security:registro_log_archivio"), {"flusso": "ads"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(self.client.get(reverse("security:registro_log_conservazione")), "Flussi e conservazione")
        self.assertEqual([s.flusso for s in r.context["sigilli"]], ["ads"])
        self.assertEqual(r.context["totali"]["giorni"], 1)  # due flussi, un giorno
        url = reverse("security:registro_log_archivio_scarica", args=[g.isoformat()])
        r = self.client.get(url, {"flusso": "ads"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("registro-ads-2026-10-14.jsonl.gz", r["Content-Disposition"])
        r = self.client.get(url, {"flusso": "ads", "sigillo": "1"})
        self.assertEqual(json.loads(r.content)["flusso"], "ads")
        self.assertEqual(self.client.get(url, {"flusso": "sconosciuto"}).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)  # nessun file storico quel giorno
        az = ConsultazioneDaArchiviare.objects.filter(azione="registro_log_scarica").first()
        self.assertEqual(az.dettagli["flusso"], "ads")
