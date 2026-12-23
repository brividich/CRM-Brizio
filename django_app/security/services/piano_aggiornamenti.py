"""Dispositivi › Esposizione › Da correggere › «Per aggiornamento»: una riga per programma da aggiornare.

La vista «Per PC» dice quali macchine sono indietro; questa dice quale gesto fare: «Chrome alla 131 su 5 PC»
chiude da sola tutte le CVE di Chrome su quei PC e gli alert che le seguono. Non calcola niente di nuovo:

- **esposizioni** del calcolo del SOC (``cve_sla.esposizioni_aperte``: «Impatta», senza rischio accettato), con il
  programma dell'inventario raggruppato come nel Catalogo (``software_catalog.families``);
- **CVE viste solo da Defender** (``DefenderVulnerabilita``), per le CVE degli alert aperti che l'inventario non
  collega a un programma (es. le mail di Defender): il programma è quello che dice Defender;
- **alert aperti** di tipo CVE (mail di Defender, impatto confermato, oltre il termine) attaccati al programma
  delle loro CVE: sono quelli che la Riverifica chiude quando il programma è aggiornato.

Windows è un programma solo per edizione («Windows 11», «Windows Server 2019»): il gesto è Windows Update.
«Aggiorna a» è la versione più alta da cui l'NVD dice corrette le CVE del programma (limite «<» dei range);
se l'NVD non lo dice: «all'ultima versione».
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from security.models import DefenderVulnerabilita, SecurityAlert, SecurityCveRecord, SoftwareInstallation

CHIAVE_CACHE = "soc.piano_aggiornamenti"
DURATA_CACHE = 300  # secondi: dopo una Riverifica dalla pagina si ricalcola subito («aggiorna=1»)
TIPI_ALERT = ("vulnerability_finding", "cve_impact_confirmed", "cve_sla_scaduta")
TIPO_PROGRAMMA = "cve_programma"  # un alert per programma (services.cve_programmi): va sulla riga con la sua chiave
_CVE = re.compile(r"CVE-\d{4}-\d{4,7}", re.I)
_WINDOWS = re.compile(r"\bwindows[\s_]+(server[\s_]+\d{4}(?:[\s_]+r2)?|1[01]|8\.1|7)\b", re.I)
_PAROLE_VUOTE = {"based", "chromium", "x64", "x86", "64", "bit", "bits", "version", "the", "for"}


def chiave_pc(nome: str) -> str:
    return (nome or "").strip().split(".")[0].upper()


def _versione(testo: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", testo or "")[:6])


def _parole(testo: str) -> set:
    return {p for p in re.split(r"[^a-z0-9]+", (testo or "").lower()) if p and p not in _PAROLE_VUOTE}


# Produttori scritti da una fonte sì e dall'altra no: «Edge» e «Microsoft Edge» sono lo stesso programma.
_PRODUTTORI = {"microsoft", "google", "mozilla", "adobe", "oracle", "java", "apache", "erlang", "ericsson"}


def identita(nome: str) -> str:
    """Lo stesso programma scritto in due modi dà lo stesso testo: «Openssl» = «OpenSSL v3.0.0», «Oracle Jre» = «Java (JRE)»."""
    from security.services.cosa_fare import _programma

    testo = _programma(nome or "").lower()
    # «+» e «#» restano: Notepad++ non è Notepad.
    parole = {p for p in re.split(r"[^a-z0-9+#]+", testo) if p and p not in _PAROLE_VUOTE}
    return " ".join(sorted(parole - _PRODUTTORI or parole)) or testo


def _windows(nome: str) -> str:
    """«Windows 11» / «Windows Server 2019» per i sistemi operativi; '' per il resto."""
    m = _WINDOWS.search(nome or "")
    if not m:
        return ""
    edizione = re.sub(r"[\s_]+", " ", m.group(1)).strip()
    return "Windows " + (edizione.title().replace(" R2", " R2") if edizione.lower().startswith("server") else edizione)


def _maiuscola(nome: str) -> str:
    return nome[:1].upper() + nome[1:] if nome and nome == nome.lower() else nome


def _nome_defender(prodotto: str, produttore: str = "") -> str:
    """«edge_chromium-based» di «microsoft» → «Microsoft Edge»; «windows_11» → «Windows 11»."""
    base = re.sub(r"[_-]+", " ", prodotto or "").strip()
    win = _windows(base)
    if win:
        return win
    base = re.sub(r"\s*chromium\s*based$", "", base, flags=re.I).strip()
    nome = " ".join(p.capitalize() if not p.isupper() else p for p in base.split())
    prod = (produttore or "").strip()
    if prod and prod.lower() not in nome.lower():
        nome = f"{prod.capitalize()} {nome}"
    return nome or "Programma non indicato"


def _riga(gruppi: dict, chiave: str, nome: str) -> dict:
    g = gruppi.get(chiave)
    if g is None:
        g = gruppi[chiave] = {
            "chiave": chiave, "nome": nome, "sistema": nome.startswith("Windows "), "pc": {}, "cve": set(), "kev": set(),
            "oltre": set(), "gravi": set(), "critiche": set(), "cvss": 0, "correzioni": set(), "kb": set(), "alert": set(), "fonti": set(), "nomi": Counter(),
        }
    return g


def _aggiungi_pc(g: dict, host: str, nome_pc: str, versione: str, oltre: bool = False, grave: bool = False) -> None:
    pc = g["pc"].setdefault(chiave_pc(host or nome_pc), {"nome": nome_pc or host, "versioni": set(), "oltre": False, "grave": False})
    if versione:
        pc["versioni"].add(versione)
    pc["oltre"] = pc["oltre"] or oltre
    pc["grave"] = pc["grave"] or grave


def _cpe_per_programma() -> dict:
    """{(vendor, product) dell'inventario: {(cpe_vendor, cpe_product)}} dalle mappature confermate."""
    from security.models import SoftwareCpeMapping

    out = defaultdict(set)
    for v, p, cv, cp in SoftwareCpeMapping.objects.filter(confirmed=True, not_applicable=False).values_list(
            "vendor", "product", "cpe_vendor", "cpe_product"):
        out[(v, p)].add(((cv or "").lower(), (cp or "").lower()))
    return out


def _correzioni(record, inst, cpe) -> set:
    """Le versioni che correggono la CVE per *questa* installazione: solo i range del suo CPE che contengono la
    versione installata (una CVE di Chromium ha anche i range di altri prodotti, che qui non c'entrano)."""
    from security.services.versioning import in_range

    coppie = cpe.get((inst.vendor, inst.product), set()) | {((inst.vendor or "").lower(), (inst.product or "").lower())}
    out = set()
    for c in record.configurations or []:
        if not c.get("end_excluding") or ((c.get("vendor") or "").lower(), (c.get("product") or "").lower()) not in coppie:
            continue
        if in_range(inst.version_raw, start_including=c.get("start_including") or None,
                    start_excluding=c.get("start_excluding") or None, end_excluding=c["end_excluding"]):
            out.add(c["end_excluding"])
    return out


def _cve_degli_alert() -> dict:
    """{CVE: {id degli alert aperti}} per gli alert CVE."""
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    per_cve = defaultdict(set)
    for pk, payload, titolo in SecurityAlert.objects.filter(
            status__in=ACTIVE_ALERT_STATUSES, event__event_type__in=TIPI_ALERT).values_list("pk", "event__payload", "title"):
        p = payload or {}
        cve = str(p.get("cve") or p.get("cve_id") or "").upper()
        for c in ({cve} if cve else {x.upper() for x in _CVE.findall(titolo or "")}):
            per_cve[c].add(pk)
    return per_cve


def _alert_dei_programmi() -> dict:
    """{chiave della riga: (id, CVE seguite, identità del programma)} degli alert aperti per programma."""
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    out = {}
    for pk, p in SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES, event__event_type=TIPO_PROGRAMMA).values_list(
            "pk", "event__payload"):
        blocco = (p or {}).get("blocco") or {}
        out[blocco.get("chiave")] = (pk, (p or {}).get("cve_elenco") or [], identita(blocco.get("nome")))
    return out


def cve_dei_programmi() -> set:
    return {c for _pk, cve, _id in _alert_dei_programmi().values() for c in cve}


def calcola(oggi=None, cve_in_piu=None, voci=None) -> dict:
    """Righe del piano (dal gesto che chiude più alert) e totali.

    ``cve_in_piu``: CVE senza un alert proprio da cercare in Defender (se manca: quelle degli alert per programma).
    ``cve_gravi``: critiche, sfruttate o oltre il termine, cioè quelle per cui nasce l'alert del programma."""
    from security.services import cve_sla
    from security.services.cve_impact import alert_worthy
    from security.services import software_catalog as sc

    famiglie = sc.families()
    cpe = _cpe_per_programma()
    alert_per_cve = _cve_degli_alert()
    gruppi: dict[str, dict] = {}
    cve_con_programma = set()
    dei_programmi = _alert_dei_programmi()
    if cve_in_piu is None:
        cve_in_piu = {c for _pk, cve, _id in dei_programmi.values() for c in cve}
    voci = [v for v in (cve_sla.esposizioni_aperte(oggi) if voci is None else voci) if not v["accettata"]]
    installazioni = SoftwareInstallation.objects.in_bulk({v["impatto"].installation_id for v in voci} - {None})
    for v in voci:
        inst = installazioni.get(v["impatto"].installation_id)
        if inst is None:
            continue
        canon = famiglie.get((inst.vendor, inst.product), (inst.vendor, inst.product))
        nome = inst.product_raw or inst.product or "?"
        win = _windows(nome) or _windows(inst.product)
        g = _riga(gruppi, ("os:" + win) if win else sc.inventory_key(*canon), win or nome)
        g["nomi"][nome] += 1
        g["fonti"].add("Inventario")
        record = v["record"]
        critica = alert_worthy(record)
        grave = critica or v["giorni_ritardo"] > 0
        _aggiungi_pc(g, v["host"], inst.host_display or v["host"], inst.version_raw, v["giorni_ritardo"] > 0, grave)
        if grave:
            g["gravi"].add(record.cve_id)
            g["cvss"] = max(g["cvss"], record.cvss or 0)
        if critica:
            g["critiche"].add(record.cve_id)
        g["cve"].add(record.cve_id)
        if record.kev:
            g["kev"].add(record.cve_id)
        if v["giorni_ritardo"] > 0:
            g["oltre"].add(record.cve_id)
        g["correzioni"] |= _correzioni(record, inst, cpe)
        g["alert"] |= alert_per_cve.get(record.cve_id, set())
        cve_con_programma.add(record.cve_id)

    # CVE degli alert che l'inventario non lega a nessun programma: il programma lo dice Defender.
    solo_defender = sorted((set(alert_per_cve) | set(cve_in_piu)) - cve_con_programma)
    for inizio in range(0, len(solo_defender), 1000):  # SQL Server: al massimo 2100 parametri
        lotto = solo_defender[inizio:inizio + 1000]
        kev = set(SecurityCveRecord.objects.filter(cve_id__in=lotto, kev=True).values_list("cve_id", flat=True))
        for r in DefenderVulnerabilita.objects.filter(cve_id__in=lotto).order_by("prodotto", "host"):
            nome = _nome_defender(r.prodotto, r.produttore)
            g = _gruppo_per_nome(gruppi, nome) or _riga(gruppi, "def:" + nome.lower(), nome)
            g["fonti"].add("Defender")
            _aggiungi_pc(g, r.host, r.host_display or r.host, r.versione, grave=True)
            g["gravi"].add(r.cve_id)
            g["critiche"].add(r.cve_id)
            g["cve"].add(r.cve_id)
            if r.cve_id in kev:
                g["kev"].add(r.cve_id)
            if len(r.kb.strip()) >= 6:
                g["kb"].add("KB" + r.kb.strip().upper().removeprefix("KB"))
            g["alert"] |= alert_per_cve.get(r.cve_id, set())
            cve_con_programma.add(r.cve_id)

    gruppi = _unisci_gemelli(gruppi)
    for g in gruppi.values():
        for chiave, (pk, _cve, chi) in dei_programmi.items():
            if chiave in g["chiavi"] or (not g["sistema"] and chi == g["identita"]):
                g["alert"].add(pk)
    righe = [_finale(g) for g in gruppi.values()]
    righe.sort(key=lambda r: (-r["n_alert"], -r["n_kev"], -r["n_oltre"], -r["n_pc"], r["nome"].lower()))
    alert_totali = {pk for pk, _cve, _id in dei_programmi.values()}.union(*alert_per_cve.values())
    senza = sorted(set().union(*(ids for c, ids in alert_per_cve.items() if c not in cve_con_programma)) if alert_per_cve else set())
    coperti, cumulata = set(), []
    for r in righe:
        coperti |= r["alert_ids"]
        cumulata.append(len(coperti))
    for r, n in zip(righe, cumulata):
        r["cumulata"] = n
    primi = next((i + 1 for i, n in enumerate(cumulata) if alert_totali and n >= 0.8 * len(alert_totali)), None)
    return {"righe": righe, "alert_totali": len(alert_totali), "alert_senza_programma": senza, "primi_80": primi,
            "pc_totali": len({k for r in righe for k in r["pc_chiavi"]})}


def _gruppo_per_nome(gruppi: dict, nome: str):
    """Il programma dell'inventario con lo stesso nome di quello di Defender («chrome» → «Google Chrome»)."""
    if nome.startswith("Windows "):
        return gruppi.get("os:" + nome)
    parole = _parole(nome)
    if not parole:
        return None
    candidati = [g for g in gruppi.values() if not g["sistema"] and parole <= _parole(g["nome"])]
    return max(candidati, key=lambda g: len(g["pc"]), default=None)


def _nome(g: dict) -> str:
    return g["nome"] if g["sistema"] else _maiuscola(g["nomi"].most_common(1)[0][0] if g["nomi"] else g["nome"])


def _unisci_gemelli(gruppi: dict) -> dict:
    """Una riga sola per programma: due fonti (o due produttori) che lo scrivono in modo diverso non fanno due righe."""
    per_nome = defaultdict(list)
    for chiave, g in gruppi.items():
        g["identita"] = _nome(g) if g["sistema"] else identita(_nome(g))
        per_nome[g["sistema"], g["identita"]].append(chiave)
    out = {}
    for chiavi in per_nome.values():
        chiavi.sort(key=lambda c: (c.startswith("def:"), c))  # sempre la stessa, qualunque sia l'ordine di lettura
        primo = gruppi[chiavi[0]]
        for altra in chiavi[1:]:
            g = gruppi[altra]
            for k, p in g["pc"].items():
                qui = primo["pc"].setdefault(k, p)
                if qui is not p:
                    qui["versioni"] |= p["versioni"]
                    qui["oltre"], qui["grave"] = qui["oltre"] or p["oltre"], qui["grave"] or p["grave"]
            for campo in ("cve", "kev", "oltre", "gravi", "critiche", "correzioni", "kb", "alert", "fonti"):
                primo[campo] |= g[campo]
            primo["cvss"] = max(primo["cvss"], g["cvss"])
            primo["nomi"] += g["nomi"]
        primo["chiavi"] = chiavi
        out[chiavi[0]] = primo
    return out


def _finale(g: dict) -> dict:
    correzioni = sorted(g["correzioni"], key=_versione)
    nome = _nome(g)
    if g["sistema"]:
        cosa = "Installa gli aggiornamenti di Windows (Windows Update) e riavvia"
        if g["kb"]:
            cosa += ": " + ", ".join(sorted(g["kb"])[:4]) + ("…" if len(g["kb"]) > 4 else "")
    elif correzioni:
        cosa = f"Aggiorna alla versione {correzioni[-1]} o successiva"
    else:
        cosa = "Aggiorna all'ultima versione (o disinstalla se non serve)"
    pc = sorted(({"nome": p["nome"], "versioni": sorted(p["versioni"], key=_versione), "oltre": p["oltre"], "grave": p["grave"]}
                 for p in g["pc"].values()), key=lambda p: (not p["oltre"], p["nome"].lower()))
    return {
        "chiave": g["chiave"], "chiavi": g["chiavi"], "identita": g["identita"], "nome": nome, "sistema": g["sistema"], "cosa": cosa, "pc": pc, "pc_chiavi": set(g["pc"]),
        "n_pc": len(pc), "cve": sorted(g["cve"]), "n_cve": len(g["cve"]), "n_kev": len(g["kev"]), "n_oltre": len(g["oltre"]),
        "kev": g["kev"], "oltre": g["oltre"], "cve_gravi": g["gravi"], "n_critiche": len(g["critiche"]), "cvss": g["cvss"],
        "alert_ids": g["alert"], "n_alert": len(g["alert"]), "fonti": sorted(g["fonti"]),
        "versioni": sorted({v for p in pc for v in p["versioni"]}, key=_versione),
    }


def piano(aggiorna: bool = False) -> dict:
    """Il piano in cache per qualche minuto; il calcolo legge tutte le esposizioni (qualche secondo) e in produzione
    può incrociarsi con il ricalcolo CVE che le scrive: un deadlock si riprova invece di dare errore."""
    from django.core.cache import cache
    from django.db import Error as DbError
    from django.utils import timezone

    if not aggiorna:
        dati = cache.get(CHIAVE_CACHE)
        if dati is not None:
            return dati
    for tentativo in range(3):
        try:
            dati = {**calcola(), "calcolato_il": timezone.now()}
            break
        except DbError as exc:  # 1205 = vittima di un deadlock: si riprova
            if "1205" not in str(exc) or tentativo == 2:
                raise
    cache.set(CHIAVE_CACHE, dati, DURATA_CACHE)
    return dati
