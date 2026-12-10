"""``tools/misura_prestazioni.py``: sola lettura e nessun dato personale nel risultato."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from django.test import SimpleTestCase

_PERCORSO = Path(__file__).resolve().parents[2] / "tools" / "misura_prestazioni.py"
_spec = importlib.util.spec_from_file_location("misura_prestazioni", _PERCORSO)
mp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mp)


class _Cursore:
    description = [("x",)]

    def __init__(self, eseguite):
        self.eseguite = eseguite

    def execute(self, sql, *parametri):
        self.eseguite.append(sql)

    def fetchall(self):
        return [(1,)]

    def close(self):
        pass


class BarrieraSolaLetturaTests(SimpleTestCase):
    def _db(self):
        db = mp.Db.__new__(mp.Db)
        db.eseguite = []
        db.conn = SimpleNamespace(cursor=lambda: _Cursore(db.eseguite))
        return db

    def test_solo_select(self):
        db = self._db()
        self.assertEqual(db.leggi("SELECT 1 AS x"), [{"x": 1}])
        self.assertEqual(db.leggi("WITH a AS (SELECT 1 AS x) SELECT x FROM a"), [{"x": 1}])
        for sql in (
            "UPDATE django_cache SET value = ''",
            "DELETE FROM core_auditlog",
            "SELECT 1; DROP TABLE x",
            "SELECT * INTO copia FROM utenti",
            "EXEC sp_who",
            "WITH a AS (SELECT 1 AS x) DELETE FROM a",
            "INSERT INTO x VALUES (1)",
        ):
            with self.assertRaises(RuntimeError, msg=sql):
                db.leggi(sql)
        self.assertEqual(len(db.eseguite), 2)

    def test_le_parole_dentro_le_stringhe_e_i_nomi_non_bloccano(self):
        db = self._db()
        db.leggi("SELECT creation_time FROM sys.dm_exec_query_stats WHERE name = 'delete old'")
        self.assertEqual(len(db.eseguite), 1)


class PuliziaTests(SimpleTestCase):
    def test_query_senza_valori(self):
        sql = "SELECT * FROM utenti WHERE email = N'mario.rossi@example.com' AND id IN (12, 13, 14) AND x = 'O''Brien'"
        pulita = mp.pulisci_sql(sql)
        self.assertNotIn("mario", pulita)
        self.assertNotIn("Brien", pulita)
        self.assertNotIn("12", pulita)
        self.assertIn("utenti", pulita)

    def test_percorso_senza_identificativi(self):
        self.assertEqual(mp.pulisci_percorso("/anagrafica/dipendenti/123/?q=Rossi"), "/anagrafica/dipendenti/N/")
        self.assertEqual(mp.pulisci_percorso("/x/mario.rossi@example.com/"), "/x/*/")
        self.assertEqual(mp.pulisci_percorso("/approval-actions/AbCdEf0123456789xyzQWERTY/"), "/approval-actions/T/")
        self.assertNotIn("4f1c", mp.pulisci_percorso("/doc/4f1c2a3b-1111-2222-3333-444455556666/"))
        self.assertEqual(mp.pulisci_percorso("check:backup_offsite"), "check:backup_offsite")
        self.assertEqual(mp.pulisci_percorso("check:Mario Rossi"), "*")

    def test_traccia_senza_messaggio(self):
        traccia = (
            'Traceback (most recent call last):\n'
            '  File "C:\\PortaleNovicrom\\django_app\\anagrafica\\views.py", line 42, in scheda\n'
            '  File "C:\\Python\\Lib\\site-packages\\django\\db\\x.py", line 9, in run\n'
            "ValueError: dipendente Mario Rossi non trovato\n"
        )
        punto = mp.punto_del_codice(traccia)
        self.assertEqual(punto["classe"], "ValueError")
        self.assertIn("anagrafica/views.py:42 scheda", punto["codice"])
        self.assertNotIn("Rossi", str(punto))
        self.assertNotIn("site-packages", str(punto))

    def test_passata_finale(self):
        esito = mp.passata_finale({"a": ["scrivi a x.y@example.com da 10.0.0.12"], "b": 3})
        self.assertEqual(esito, {"a": ["scrivi a <mail> da <ip>"], "b": 3})


class ErrorePowerShellTests(SimpleTestCase):
    def test_dal_clixml_esce_il_messaggio_vero(self):
        stderr = (
            '#< CLIXML\r\n<Objs Version="1.1.0.1" xmlns="http://schemas.microsoft.com/powershell/2004/04">'
            '<Obj S="progress" RefId="0"><TN RefId="0"><T>System.Management.Automation.PSCustomObject</T></TN></Obj>'
            '<S S="Error">WinRM: Accesso negato. | DCOM: Il server RPC non e disponibile._x000D__x000A_</S>'
            '<S S="Error">At line:12 char:9_x000D__x000A_</S>'
            '<S S="Error">+     catch { throw ... }_x000D__x000A_</S>'
            '<S S="Error">    + CategoryInfo          : OperationStopped_x000D__x000A_</S></Objs>'
        )
        messaggio = mp.errore_powershell(stderr)
        self.assertEqual(messaggio, "WinRM: Accesso negato. | DCOM: Il server RPC non e disponibile.")

    def test_solo_avanzamento(self):
        messaggio = mp.errore_powershell('#< CLIXML <Objs><Obj S="progress" RefId="0"></Obj></Objs>')
        self.assertIn("senza errore leggibile", messaggio)

    def test_errore_in_chiaro_e_vuoto(self):
        self.assertEqual(mp.errore_powershell("  Accesso   negato\n"), "Accesso negato")
        self.assertEqual(mp.errore_powershell(""), "PowerShell senza risposta")

    def test_lo_script_spegne_l_avanzamento_e_prova_dcom(self):
        self.assertIn("$ProgressPreference = 'SilentlyContinue'", mp._PS_PROCESSI)
        self.assertIn("-Protocol Dcom", mp._PS_PROCESSI)
        self.assertIn("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8", mp._PS_PROCESSI)


class LetturaDegliErroriTests(SimpleTestCase):
    """Misura del 10/12/2026: 994 «errori» erano quasi tutti giri di controlli in avviso, e il flusso
    in errore usciva «senza traccia» perché la traccia sta sulla riga dell'azione."""

    def test_controlli_di_salute_separati_dagli_errori(self):
        gruppi = [
            {"pagina": "check:backup_db_maintenance", "volte": 336, "classe": "healthcheck"},
            {"pagina": "GET assets:asset_qr_image", "volte": 6, "classe": "HTTP500Response"},
            {"pagina": "check:ai_rag_quality", "volte": 6, "classe": "healthcheck"},
        ]
        errori, controlli = mp.separa_controlli(gruppi)
        self.assertEqual([g["pagina"] for g in errori], ["GET assets:asset_qr_image"])
        self.assertEqual([g["pagina"] for g in controlli], ["check:backup_db_maintenance", "check:ai_rag_quality"])

    def test_causa_del_flusso_letta_dalle_azioni(self):
        traccia_azione = (
            'Traceback (most recent call last):\n'
            '  File "C:\\PortaleNovicrom\\django_app\\automazioni\\services.py", line 10, in execute_action\n'
            "TimeoutError: timed out scrivendo a mario.rossi@example.com\n"
        )
        giri = [
            {"flusso": "flusso-a", "sorgente": "assenze", "giro": 1, "traccia": None},
            {"flusso": "flusso-a", "sorgente": "assenze", "giro": 2, "traccia": ""},
            {"flusso": "flusso-b", "sorgente": "tickets", "giro": 3,
             "traccia": 'Traceback\n  File "C:\\x\\django_app\\automazioni\\services.py", line 99, in run_rule\nKeyError: 1\n'},
            {"flusso": "flusso-c", "sorgente": "tickets", "giro": 4, "traccia": None},
        ]
        azioni = [
            {"giro": 1, "azione": "send_email", "traccia": traccia_azione},
            {"giro": 2, "azione": "update_record", "traccia": None},
        ]
        cause = mp.cause_dei_flussi(giri, azioni)
        self.assertEqual(dict(cause["flusso-a"]), {
            "azione send_email: TimeoutError @ automazioni/services.py:10 execute_action": 1,
            "azione update_record: in errore senza eccezione @ ?": 1,
        })
        self.assertEqual(dict(cause["flusso-b"]), {"KeyError @ automazioni/services.py:99 run_rule": 1})
        self.assertEqual(dict(cause["flusso-c"]), {"errore senza traccia @ ?": 1})
        self.assertNotIn("rossi", str(dict(cause)).lower())
