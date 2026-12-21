"""Dal file «Asset Inventory» (Excel) agli script SQL che completano i dati di rete del portale.

NON scrive niente: legge l'Excel (solo i fogli Management e TVCC, solo le colonne che servono) e il database di
produzione in sola lettura, e produce due file .sql da controllare e lanciare a mano in SSMS:

- 01_switch_ip_e_telecamere.sql: IP di switch e firewall, telecamere collegate all'asset del loro switch;
- 02_sorveglianza.sql: switch, firewall, server e VM messi tra gli Asset critici (solo chi risponde al ping).

Ogni file parte in PROVA (ROLLBACK finale): si applica mettendo @conferma = 1. Rilanciarlo non fa danni: ogni riga
controlla che il dato sia ancora quello letto. Le righe dubbie finiscono commentate, con il motivo.
I file prodotti contengono IP interni: non vanno in git.

Uso (dalla radice del repo, con .env.prod_readonly):
    python tools/inventario_rete_sql.py --file "...\\CN - Asset Inventory.xlsx" --out C:\\Dev\\sql-inventario
        [--dubbi "T14,T21,T22"] [--escludi IT-VM-NOVISQL]
"""
from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import json
import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
AUTORE = "Script inventario rete"


def testo(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def foglio(wb, chiave: str, colonne: dict[str, str]) -> list[dict]:
    """Righe del foglio il cui nome contiene ``chiave``; ``colonne`` = {nome nostro: intestazione}. Aggiunge l'IP intero."""
    ws = next(w for w in wb if chiave.lower() in w.title.lower())
    base = re.search(r"(\d+\.\d+\.\d+)\.x", ws.title, re.I).group(1)
    righe = list(ws.iter_rows(values_only=True))
    n = next(i for i, r in enumerate(righe) if {"NOME PC", "IP"} <= {testo(x).upper() for x in r})
    intest = [testo(x).upper() for x in righe[n]]
    idx = {k: intest.index(v) for k, v in colonne.items()}
    out = []
    for r in righe[n + 1:]:
        voce = {k: testo(r[i]) for k, i in idx.items()}
        ultimo = voce["ip"].split(".")[-1]
        voce["ip"] = f"{base}.{int(ultimo)}" if ultimo.isdigit() else ""
        if voce["nome"] and voce["ip"]:
            out.append(voce)
    return out


def risponde(ip: str) -> bool:
    try:
        esito = subprocess.run(["ping", "-n", "2", "-w", "800", str(ipaddress.ip_address(ip))], capture_output=True, timeout=10)
        return b"TTL=" in esito.stdout.upper()
    except (ValueError, subprocess.TimeoutExpired):
        return False


class Sql:
    """Letterali e INSERT ricavati dai modelli Django (stesse colonne e stessi valori predefiniti del portale)."""

    def __init__(self, connection):
        self.c = connection
        with connection.cursor() as cur:
            cur.execute("SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS")
            self.tipi = {(t, c): d for t, c, d in cur.fetchall()}

    @staticmethod
    def n(v: str) -> str:
        return "N'" + str(v).replace("'", "''").replace("\r", " ").replace("\n", " ") + "'"

    def valore(self, campo, v, tabella: str) -> str:
        from django.db.models import JSONField

        if isinstance(v, dt.datetime):
            offset = self.tipi[(tabella, campo.column)] == "datetimeoffset"
            return "SYSDATETIMEOFFSET()" if offset else "SYSUTCDATETIME()"
        if isinstance(campo, JSONField):
            return self.n(json.dumps(v, ensure_ascii=False))
        if v is None:
            return "NULL"
        if isinstance(v, bool):
            return str(int(v))
        if isinstance(v, int):
            return str(v)
        return self.n(v)

    def insert(self, ogg) -> str:
        from django.utils import timezone

        tab = ogg._meta.db_table
        col, val = [], []
        for f in ogg._meta.concrete_fields:
            if f.primary_key:
                continue
            if (tab, f.column) not in self.tipi:
                raise SystemExit(f"Il database non ha la colonna {tab}.{f.column}: usa il codice della versione installata.")
            v = timezone.now() if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False) else getattr(ogg, f.attname)
            col.append(f"[{f.column}]")
            val.append(self.valore(f, v, tab))
        return f"INSERT INTO [{tab}] ({', '.join(col)})\n    SELECT {', '.join(val)}"


def racchiudi(titolo: str, corpo: list[str], database: str, controllo: str) -> str:
    return "\n".join([
        f"-- {titolo}", f"-- Creato il {dt.datetime.now():%d/%m/%Y %H:%M} da tools/inventario_rete_sql.py.",
        "-- 1) Lancialo così com'è: è una PROVA, mostra il risultato e annulla tutto.",
        "-- 2) Se va bene metti @conferma = 1 e rilancialo.",
        "SET NOCOUNT ON; SET XACT_ABORT ON; SET QUOTED_IDENTIFIER ON; SET ANSI_NULLS ON;", "DECLARE @conferma bit = 0;", "DECLARE @fatte int = 0;",
        f"IF DB_NAME() <> {Sql.n(database)}", "BEGIN", f"    RAISERROR(N'Database sbagliato: seleziona {database}.', 16, 1);",
        "    RETURN;", "END;", "BEGIN TRANSACTION;", "", *corpo, "", controllo, "",
        "PRINT CONCAT(N'Righe scritte: ', @fatte);",
        "IF @conferma = 1", "BEGIN COMMIT; PRINT N'FATTO: modifiche salvate.'; END",
        "ELSE", "BEGIN ROLLBACK; PRINT N'PROVA: nessuna modifica salvata. Metti @conferma = 1 per applicare.'; END;", ""])


def commenta(sql: str) -> str:
    return "\n".join("-- " + r for r in sql.split("\n"))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", required=True)
    p.add_argument("--out", default=r"C:\Dev\sql-inventario")
    p.add_argument("--dubbi", default="", help="Telecamere da non collegare in automatico (T14,T21).")
    p.add_argument("--escludi", default="", help="Codici asset da non mettere sotto sorveglianza.")
    a = p.parse_args()
    out = Path(a.out).resolve()
    if RADICE == out or RADICE in out.parents:
        raise SystemExit("--out deve stare fuori dal repo: i file contengono IP interni.")
    file = Path(a.file).resolve()

    sys.path.insert(0, str(RADICE / "django_app"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.prod_readonly"
    import django
    import openpyxl

    django.setup()
    from django.db import connection

    from assets.models import Asset, AssetEndpoint
    from contatori.models import DispositivoSNMP, EventoSorveglianza, SorveglianzaAsset
    from core.models import AuditLog

    with connection.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
    q = Sql(connection)
    database = connection.settings_dict["NAME"]
    wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
    mgmt = foglio(wb, "Management", {"reparto": "REPARTO", "nome": "NOME PC", "ip": "IP", "tipo": "TIPO", "modello": "MODELLO",
                                     "matricola": "ID", "vlan": "VLAN"})
    cam = foglio(wb, "TVCC", {"nome": "NOME PC", "ip": "IP", "tipo": "TIPO", "switch": "SWITCH", "porta": "PORTA SW"})

    asset = list(Asset.objects.exclude(status=Asset.STATUS_RETIRED).prefetch_related("endpoints"))
    ip_di: dict[str, list] = {}
    for x in asset:
        for e in x.endpoints.all():
            if e.ip:
                ip_di.setdefault(str(e.ip), []).append((x, e))
    apparati = [r for r in mgmt if r["tipo"].upper() in ("SWITCH", "FIREWALL") and r["matricola"]]
    server = [x for x in asset if re.match(r"IT-(VM|SRV-ESXI)", x.asset_tag or "")]
    da_provare = {r["ip"] for r in apparati} | {str(e.ip) for x in server for e in x.endpoints.all() if e.ip}
    with ThreadPoolExecutor(16) as pool:
        vivi = {ip for ip, ok in zip(sorted(da_provare), pool.map(risponde, sorted(da_provare))) if ok}

    t_ep, t_sv = AssetEndpoint._meta.db_table, SorveglianzaAsset._meta.db_table
    uno, dubbi, rapporto = [], [], []

    # --- IP di switch e firewall, per matricola ---
    per_matricola = {(r["matricola"]).upper(): r for r in apparati}
    asset_di: dict[str, Asset] = {}
    ip_nuovi: dict[int, str] = {}
    uno.append("-- === IP di switch e firewall (agganciati per matricola) ===")
    for mat, r in per_matricola.items():
        trovati = [x for x in asset if (x.serial_number or "").strip().upper() == mat]
        if len(trovati) != 1:
            rapporto.append(f"{r['nome']} {r['reparto']} matricola {mat}: {len(trovati)} asset nel portale, saltato")
            continue
        x = asset_di[mat] = trovati[0]
        if any(str(e.ip) == r["ip"] for e in x.endpoints.all()):
            continue
        ep = AssetEndpoint(asset=x, endpoint_name=x.name, vlan=int(r["vlan"]) if r["vlan"].isdigit() else None, ip=r["ip"])
        sql = (f"-- {x.asset_tag} · {r['nome']} {r['reparto']} -> {r['ip']}\n{q.insert(ep)}\n"
               f"    WHERE NOT EXISTS (SELECT 1 FROM [{t_ep}] WHERE ip = {q.n(r['ip'])});\nSET @fatte += @@ROWCOUNT;")
        if r["ip"] in vivi and r["ip"] not in ip_di:
            uno.append(sql)
            ip_nuovi[x.pk] = r["ip"]
        else:
            perche = "l'IP non risponde al ping" if r["ip"] not in vivi else "l'IP è già di un altro asset"
            dubbi.append(f"-- DUBBIO: {perche}\n{commenta(sql)}")
            rapporto.append(f"{x.asset_tag} {r['reparto']} {r['ip']}: {perche}")

    # --- Telecamere -> switch ---
    uno.append("\n-- === Telecamere collegate all'asset del loro switch (prima era solo un nome a testo libero) ===")
    esclusi = {s.strip().upper() for s in a.dubbi.split(",") if s.strip()}
    porte = Counter((r["switch"].upper(), r["porta"].upper().lstrip("C")) for r in cam if r["porta"])
    for r in cam:
        if r["tipo"].upper() != "TVCC":
            continue
        trovati = ip_di.get(r["ip"], [])
        if len(trovati) != 1:
            rapporto.append(f"{r['nome']} ({r['ip']}): {len(trovati)} asset nel portale con questo IP, saltata")
            continue
        x, e = trovati[0]
        parole = r["switch"].upper().split()
        candidati = [m for m, s in per_matricola.items() if m in asset_di and s["tipo"].upper() == "SWITCH" and len(parole) == 2
                     and parole[0] in f"{s['nome']} {s['modello']}".upper() and s["reparto"].upper() == parole[1]]
        if len(candidati) != 1:
            rapporto.append(f"{r['nome']}: switch «{r['switch']}» non riconoscibile ({len(candidati)} possibili), saltata")
            continue
        sw = asset_di[candidati[0]]
        if porte[(r["switch"].upper(), r["porta"].upper().lstrip("C"))] > 1 and r["porta"]:
            rapporto.append(f"{r['nome']}: porta {r['porta']} di {r['switch']} scritta anche per un'altra telecamera (la porta non viene toccata)")
        if (e.switch_name or "").strip().upper() == sw.asset_tag.upper():
            continue
        sql = (f"-- {x.asset_tag} · {r['nome']}: «{e.switch_name}» -> {sw.asset_tag} ({r['switch']})\n"
               f"UPDATE [{t_ep}] SET switch_name = {q.n(sw.asset_tag)} WHERE id = {e.pk} AND asset_id = {x.pk} "
               f"AND switch_name = {q.n(e.switch_name)};\nSET @fatte += @@ROWCOUNT;")
        if r["nome"].upper().split()[0] in esclusi:
            dubbi.append(f"-- DUBBIO: collegamento da verificare sul posto\n{commenta(sql)}")
            rapporto.append(f"{r['nome']}: collegamento a {r['switch']} da verificare sul posto")
        else:
            uno.append(sql)

    # --- Monitor SNMP: indirizzi diversi da quelli del file (solo segnalati) ---
    for d in DispositivoSNMP.objects.exclude(asset=None).select_related("asset"):
        r = per_matricola.get((d.asset.serial_number or "").strip().upper())
        if r and r["tipo"].upper() == "SWITCH" and r["ip"] != d.host:
            rapporto.append(f"Monitor SNMP «{d.nome}»: indirizzo {d.host}, ma per la matricola {d.asset.serial_number} il file dice {r['ip']}")
    if dubbi:
        uno += ["\n-- === DA VERIFICARE: togli i commenti solo se confermato ===", *dubbi]

    def audit(azione, dettaglio):
        return ("\n-- Traccia nell'audit del portale\nIF @fatte > 0\n" + q.insert(AuditLog(
            utente_display=AUTORE, azione=azione, modulo="assets", dettaglio=dettaglio)) + ";")

    uno.append(audit("inventario_rete_sql", {"fonte": file.name, "contenuto": "IP di switch e firewall, switch delle telecamere"}))

    # --- Sorveglianza ---
    due = ["-- === Asset critici: solo ping, le altre verifiche si aggiungono da «Modifica» ==="]
    no = {s.strip().upper() for s in a.escludi.split(",") if s.strip()}
    gia = set(SorveglianzaAsset.objects.values_list("asset_id", flat=True))
    quanti = 0
    for x in sorted([*asset_di.values(), *server], key=lambda v: v.asset_tag):
        ip = next((str(e.ip) for e in x.endpoints.all() if e.ip), "") or ip_nuovi.get(x.pk, "")
        if x.pk in gia:
            continue
        if x.asset_tag.upper() in no:
            rapporto.append(f"{x.asset_tag}: escluso dalla sorveglianza su richiesta")
            continue
        if not ip or ip not in vivi:
            rapporto.append(f"{x.asset_tag} {x.name}: {'nessun IP certo' if not ip else ip + ' non risponde al ping'}, non messo sotto sorveglianza")
            continue
        s = SorveglianzaAsset(asset=x, creato_da=AUTORE)
        ev = EventoSorveglianza(tipo="MODIFICA", inizio=dt.datetime.now(dt.timezone.utc), utente=AUTORE,
                                testo="messo sotto sorveglianza (dal file Asset Inventory)")
        ins_ev = q.insert(ev).replace("SELECT NULL,", "SELECT SCOPE_IDENTITY(),", 1)
        due.append(f"-- {x.asset_tag} · {x.name} ({ip})\n"
                   f"IF NOT EXISTS (SELECT 1 FROM [{t_sv}] WHERE asset_id = {x.pk})\n"
                   f"   AND EXISTS (SELECT 1 FROM [{t_ep}] WHERE asset_id = {x.pk} AND ip = {q.n(ip)})\nBEGIN\n"
                   f"{q.insert(s)};\n{ins_ev};\nSET @fatte += 1;\nEND;")
        quanti += 1
    due.append(audit("asset_critici_sql", {"fonte": file.name, "contenuto": f"{quanti} asset messi sotto sorveglianza"}))

    out.mkdir(parents=True, exist_ok=True)
    t_a = Asset._meta.db_table
    (out / "01_switch_ip_e_telecamere.sql").write_text(racchiudi(
        "Switch e firewall con IP, telecamere collegate al loro switch", uno, database,
        f"SELECT a.asset_tag, a.name, e.ip, e.switch_name, e.switch_port FROM [{t_ep}] e JOIN [{t_a}] a ON a.id = e.asset_id\n"
        "WHERE a.asset_tag LIKE N'IT-SW%' OR a.asset_tag LIKE N'IT-FW%' OR a.asset_tag LIKE N'IT-PHYSEC%' ORDER BY a.asset_tag;"),
        encoding="utf-8-sig")
    (out / "02_sorveglianza.sql").write_text(racchiudi(
        "Switch, firewall, server e VM negli Asset critici (dopo lo script 01)", due, database,
        f"SELECT a.asset_tag, a.name, s.ping, s.stato FROM [{t_sv}] s JOIN [{t_a}] a ON a.id = s.asset_id ORDER BY a.asset_tag;"),
        encoding="utf-8-sig")
    (out / "da_verificare.txt").write_text("\n".join(rapporto) + "\n", encoding="utf-8-sig")
    print(f"IP: {len(ip_nuovi)} · telecamere collegate: {sum(r.startswith('-- IT-PHYSEC') for r in uno)} · "
          f"nuovi asset critici: {quanti} · da verificare: {len(rapporto)}")
    print("\n".join("  - " + r for r in rapporto))
    print("File in", out)


if __name__ == "__main__":
    main()
