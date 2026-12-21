"""«Cosa fare oggi»: un elenco solo, dal più urgente, con un problema reale per riga.

Prima le stesse cose stavano in cinque posti (Da guardare adesso, Da fare a mano, Da decidere, Da correggere, Backup) e
ogni posto le diceva con le sue parole: «CVE-2013-3171 critica (CVSS 9.3): 62 PC…». Qui ogni riga dice, in italiano
semplice, **cosa fare**, **perché** (che rischio c'è), **dove** (PC o server) e **cosa si chiude** facendolo, con il
pulsante che porta dove si fa. Le pagine di dettaglio restano com'erano.

Fonti, ognuna una volta sola:
- incidenti con una notifica di legge in scadenza (``incidents.urgent_incidents``);
- backup: server senza backup o fermi (``backup_server``), job fermi, backup attesi non arrivati, PC con backup ko;
- aggiornamenti: il piano per programma (``piano_aggiornamenti``), che dice anche quali alert si chiudono;
- ticket attivi con alert che il piano non copre: una voce per ticket, non una per alert;
- alert ancora da decidere che non stanno né nel piano né in un ticket, uno per gruppo (``alert_gruppi``);
- le cose che solo una persona può sistemare (``azioni_sospese``: letture, account, chiave NVD);
- gli altri punti della Situazione (protezione dei PC, licenze, firewall…) così come sono.

Calcolo in cache 5 minuti: legge piano e gruppi, qualche secondo in produzione.
"""
from __future__ import annotations

import logging
import re

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

CHIAVE_CACHE = "soc.cosa_fare_oggi"
DURATA_CACHE = 300

SUBITO, SETTIMANA, QUANDO_PUOI = "subito", "settimana", "quando_puoi"
URGENZE = {SUBITO: "Subito", SETTIMANA: "In settimana", QUANDO_PUOI: "Quando puoi"}
ORDINE = {SUBITO: 0, SETTIMANA: 1, QUANDO_PUOI: 2}
# Prima le aree dove si perde qualcosa (dati, termini di legge), poi le decisioni urgenti, poi gli aggiornamenti.
PESO_AREA = {"Incidenti": 0, "Backup": 1, "Da decidere": 2, "Computer": 3, "Aggiornamenti": 4}
MAX_PROGRAMMI = 12  # gli altri programmi del piano: una riga «e altri N» verso il piano completo

# Tipi di alert che il piano aggiornamenti copre programma per programma: qui non si ripetono come «da decidere».
TIPI_DEL_PIANO = ("cve_programma", "cve_impact_confirmed", "cve_sla_scaduta", "vulnerability_finding")

# Programmi che non ricevono più correzioni: non c'è una versione «giusta», vanno tolti.
FINE_VITA = {
    "silverlight": "Microsoft non lo aggiorna più dal 2021: non esiste una versione corretta",
    "flash player": "Adobe non lo aggiorna più dal 2020: non esiste una versione corretta",
    "internet explorer": "Microsoft non lo aggiorna più dal 2022: non esiste una versione corretta",
    "quicktime": "Apple non lo aggiorna più per Windows dal 2016: non esiste una versione corretta",
    "teams classic": "Microsoft l'ha ritirato nel 2025: al suo posto c'è il nuovo Teams",
}
NOMI_CHIARI = {"jre": "Java (JRE)", "jdk": "Java (JDK)"}
_VERSIONE_NEL_NOME = re.compile(r"\s+v?\d+(?:\.\d+)+\b.*$")


def _pc(nome: str) -> str:
    """«pcmrossi.cnovicrom.local» → «PCMROSSI»: un nome solo, come nelle altre pagine."""
    nome = (nome or "").strip()
    if not nome or re.match(r"^\d+\.\d+\.\d+\.\d+$", nome) or nome.startswith("_"):
        return nome
    return nome.split(".")[0].upper()


def _programma(nome: str) -> str:
    """«Mozilla Firefox 72.0.1 (x64 it)» → «Mozilla Firefox»: la versione la dice «Cosa fare»."""
    pulito = _VERSIONE_NEL_NOME.sub("", nome or "").strip() or nome
    return NOMI_CHIARI.get(pulito.lower(), pulito)


# Cosa rischio, in una frase, per i tipi di alert che arrivano a «da decidere». Il resto usa la proposta dell'AI.
PERCHE_TIPO = {
    "veeam_malware": "Veeam ha trovato possibile malware dentro un backup: se è vero, ripristinare da quel backup reinfetta la macchina.",
    "entra_accesso": "Un accesso al cloud aziendale (Microsoft 365) fuori dal solito: luogo, orario o modo insoliti.",
    "rete_mac_doppio": "Lo stesso indirizzo di rete risulta su due dispositivi: può essere un cambio di scheda o qualcuno che si spaccia per un altro PC.",
    "rete_sparito_in_orario": "Un dispositivo sempre presente è sparito dalla rete in orario di lavoro: spento, guasto o portato via.",
    "pc_ciclo_vita": "Un PC è vicino o oltre la fine del supporto: tra poco non riceverà più aggiornamenti di sicurezza.",
    "registro_log": "Un evento nei log dei server che merita uno sguardo (accessi amministrativi, modifiche, errori ripetuti).",
    "watchguard_alert_candidate": "La protezione dei PC (WatchGuard) ha segnalato un comportamento sospetto.",
}


def _cosa(urgenza, area, titolo, perche, come, url, pulsante="Apri", *, chiude=0, dove=None, chiave="") -> dict:
    dove = [d for d in (dove or []) if d]
    return {"urgenza": urgenza, "urgenza_label": URGENZE[urgenza], "area": area, "titolo": titolo, "perche": perche,
            "come": come, "url": url, "pulsante": pulsante, "chiude": chiude, "dove": dove[:12],
            "dove_altri": max(0, len(dove) - 12), "chiave": chiave or titolo}


def _elenco(nomi, n=4) -> str:
    nomi = [x for x in nomi if x]
    testo = ", ".join(nomi[:n])
    return testo + (f" e altri {len(nomi) - n}" if len(nomi) > n else "")


# --- Parti ---------------------------------------------------------------------------------------

def _incidenti(now):
    from security.services.incidents import urgent_incidents

    out = []
    for row in urgent_incidents(now):
        incident, deadline = row["incident"], row["deadline"]
        scaduta = deadline["state"] == "overdue"
        out.append(_cosa(
            SUBITO, "Incidenti", f"Invia la {deadline['label'][:1].lower() + deadline['label'][1:]} dell'incidente {incident.code}",
            ("È già scaduta: " if scaduta else "Scade il ") + f"{timezone.localtime(deadline['due_at']):%d/%m alle %H:%M}. "
            "È un termine di legge (NIS2/GDPR).",
            "Apri l'incidente, completa la notifica e segna l'invio.",
            reverse("security:incident_detail", args=[incident.pk]), "Apri l'incidente", chiave=f"inc:{incident.pk}"))
    return out


def _backup(now):
    from security.services.backup_server import copertura
    from security.services.proactive_alerts import job_fermi

    out = []
    cop = copertura(now)
    righe = cop["righe"]
    fermi = [r for r in righe if r["stato"] in ("fallito", "vecchio")]
    if fermi:
        out.append(_cosa(
            SUBITO, "Backup", f"Fai ripartire il backup di {len(fermi)} server",
            "Se uno di questi server si rompe oggi, si perde tutto quello che è cambiato dall'ultimo backup riuscito.",
            "Nella console di backup controlla che i job di questi server siano attivi e che l'ultimo giro non sia in errore; "
            "poi lancia un backup a mano.",
            reverse("security:backup_server"), "Vedi i server", dove=[_server_con_giorni(r) for r in fermi], chiave="bk:fermi"))
    senza = [r for r in righe if r["stato"] == "senza"]
    if senza:
        out.append(_cosa(
            SETTIMANA, "Backup", f"Decidi il backup di {len(senza)} server che non sono in nessun backup",
            "Questi server non compaiono in nessun report di backup degli ultimi 30 giorni: se si rompono non c'è copia.",
            "Per ognuno: mettilo in un job di backup, oppure con «Correggi» abbinalo al nome che ha nel backup "
            "(se c'è con un altro nome), oppure segna «non serve» con il motivo.",
            reverse("security:backup_server"), "Vedi i server", dove=[r["server"] for r in senza], chiave="bk:senza"))
    for j in job_fermi(now):
        out.append(_cosa(
            SUBITO, "Backup", f"Fai ripartire il job di backup «{j['name']}»",
            f"Non gira da {j['giorni_fermo']} giorni (di solito ogni {j['ritmo']}).",
            "Nella console di backup controlla che il job sia attivo e il servizio avviato.",
            reverse("security:backup") + "#job", "Apri i backup", chiave=f"bk:job:{j['name']}"))
    try:
        from security.services.backup_monitoring import missing_backup_candidates

        mancanti = [m["job_name"] for m in missing_backup_candidates()]
    except Exception:  # noqa: BLE001
        logger.exception("Cosa fare oggi: backup attesi non calcolati")
        mancanti = []
    if mancanti:
        out.append(_cosa(
            SETTIMANA, "Backup", f"Controlla {len(mancanti)} backup che non hanno mandato il report",
            "Il report di questi backup di solito arriva ogni giorno e stavolta manca: o il backup non è partito o la mail non arriva.",
            "Controlla nella console di backup che il giro ci sia stato; se c'è, controlla l'invio della mail di report.",
            reverse("security:backup"), "Apri i backup", dove=mancanti, chiave="bk:mancanti"))
    from security.services import metriche

    ko = metriche.pc_backup_ko_rows()
    if ko:
        out.append(_cosa(
            SETTIMANA, "Backup", f"Sistema il backup di {len(ko)} PC",
            "Su questi PC l'ultimo backup è fallito o non ce n'è uno riuscito di recente: i loro file non sono al sicuro.",
            "Apri l'elenco: per ogni PC c'è l'ultimo esito e da quanto non riesce.",
            metriche.url_backup_ko(), "Vedi i PC", dove=[_pc(r["name"]) for r in ko], chiave="bk:pc"))
    return out


def _server_con_giorni(riga):
    giorni = (riga.get("backup") or {}).get("days_since_ok")
    return f"{riga['server']} ({'fallito' if riga['stato'] == 'fallito' else 'fermo'}{f' da {giorni} gg' if giorni else ''})"


def _aggiornamenti():
    from security.services.piano_aggiornamenti import piano

    dati = piano()
    righe = dati["righe"]
    url_piano = reverse("security:da_correggere") + "?per=aggiornamento"
    out, coperti = [], set()
    for r in righe[:MAX_PROGRAMMI]:
        coperti |= set(r["alert_ids"])
        pcs = list(dict.fromkeys(_pc(p["nome"]) for p in r["pc"]))
        n_pc = len(pcs)
        nome = r["nome"] if r["sistema"] else _programma(r["nome"])
        fine_vita = next((v for k, v in FINE_VITA.items() if k in nome.lower()), "")
        quanti = f"{n_pc} {'server' if 'server' in nome.lower() else 'PC'}"
        if fine_vita:
            titolo = f"Togli {nome} da {pcs[0]}" if n_pc == 1 else f"Togli {nome} da {quanti}"
            come = f"Disinstallalo. {fine_vita[:1].upper() + fine_vita[1:]}."
        else:
            titolo = f"Aggiorna {nome} su {pcs[0]}" if n_pc == 1 else f"Aggiorna {nome} su {quanti}"
            come = r["cosa"] + "."
        perche = (f"{r['n_cve']} falle di sicurezza note" if r["n_cve"] != 1 else "Una falla di sicurezza nota")
        if r["n_kev"]:
            perche += f", di cui {r['n_kev']} già usat{'a' if r['n_kev'] == 1 else 'e'} dagli attaccanti"
        if r["n_oltre"]:
            perche += "; il termine per correggerle è già passato"
        perche += "."
        urgenza = SUBITO if (r["n_kev"] or r["n_oltre"]) else SETTIMANA
        out.append(_cosa(urgenza, "Aggiornamenti", titolo, perche, come, url_piano + f"#p-{r['chiave']}",
                         "Apri il piano", chiude=r["n_alert"], dove=pcs, chiave=f"agg:{r['chiave']}"))
    if len(righe) > MAX_PROGRAMMI:
        resto = righe[MAX_PROGRAMMI:]
        for r in resto:
            coperti |= set(r["alert_ids"])
        out.append(_cosa(QUANDO_PUOI, "Aggiornamenti", f"Aggiorna gli altri {len(resto)} programmi del piano",
                         "Sono meno urgenti dei precedenti: meno PC o falle meno gravi.",
                         "Il piano li elenca dal gesto che chiude più alert.", url_piano, "Apri il piano",
                         chiude=len(set().union(*(set(r["alert_ids"]) for r in resto))), chiave="agg:altri"))
    return out, coperti


def _per_ticket() -> dict:
    """{pk dell'alert: ticket attivo che lo contiene}, dal più vecchio: un alert sta in una voce sola."""
    from security.models import SecurityRemediationTicket
    from security.services.cases import ACTIVE_CASE_STATUSES

    attivi = SecurityRemediationTicket.objects.filter(status__in=ACTIVE_CASE_STATUSES)
    ticket = {t.pk: t for t in attivi.select_related("assignee")}
    coppie = list(attivi.exclude(alert=None).values_list("pk", "alert_id"))
    coppie += list(attivi.filter(linked_alerts__isnull=False).values_list("pk", "linked_alerts"))
    out: dict = {}
    for pk, alert_id in sorted(coppie):
        if pk in ticket:
            out.setdefault(alert_id, ticket[pk])
    return out


def _voci_ticket(gruppi, coperti, per_ticket) -> list[dict]:
    from security.services import alert_gruppi

    raccolti: dict = {}
    for g in gruppi:
        for a in g["alert"]:
            if a.pk in per_ticket and a.pk not in coperti:
                voce = raccolti.setdefault(per_ticket[a.pk].pk, {"ticket": per_ticket[a.pk], "alert": {}, "dove": []})
                voce["alert"][a.pk] = a
                soggetto = g["soggetto"] or ""
                if soggetto and len(soggetto) <= 60 and soggetto != alert_gruppi._NUMERI.sub("#", a.title or "")[:120] \
                        and soggetto not in voce["dove"]:
                    voce["dove"].append(soggetto)
    out = []
    for voce in raccolti.values():
        t, alert = voce["ticket"], list(voce["alert"].values())
        n = len(alert)
        chi = (t.assignee.get_full_name() or t.assignee.get_username()) if t.assignee_id else ""
        out.append(_cosa(
            SUBITO if any(a.severity == "critical" for a in alert) else SETTIMANA, "Da decidere",
            f"Porta avanti il ticket #{t.pk}: {t.title[:120]}",
            f"Raccoglie {n} alert ancora aperti." if n > 1 else "Il suo alert è ancora aperto.",
            (f"Lo segue {chi}." if chi else "Non ha un responsabile: assegnalo.") + " Alla fine chiudi il ticket: gli alert si chiudono con lui.",
            reverse("security:case_detail", args=[t.pk]), "Apri il ticket", chiude=n, dove=voce["dove"], chiave=f"tk:{t.pk}"))
    return out


def _da_decidere(coperti):
    """Alert aperti che il piano non chiude: una voce per ticket, poi una per gruppo (con la frase dell'AI se c'è)."""
    from security.services import alert_gruppi
    from security.templatetags.security_i18n import metric_label

    gruppi = alert_gruppi._con_proposte(alert_gruppi.gruppi_aperti())
    url = reverse("security:alert_proposte")
    per_ticket = _per_ticket()
    out, vuln_restanti = _voci_ticket(gruppi, coperti, per_ticket), []
    coperti = coperti | per_ticket.keys()
    for g in gruppi:
        alert = [a for a in g["alert"] if a.pk not in coperti]
        if not alert:
            continue
        evento = alert[0].event.event_type if alert[0].event_id and alert[0].event else ""
        if evento in TIPI_DEL_PIANO:
            vuln_restanti.extend(alert)
            continue
        etichetta = metric_label(evento) if evento else (g["tipo_label"].split(" · ")[-1])
        soggetto = g["soggetto"] if g["soggetto"] and len(g["soggetto"]) <= 60 else ""
        conosciuta = bool(evento) and etichetta.lower() != evento.replace("_", " ")
        if soggetto and soggetto == alert_gruppi._NUMERI.sub("#", alert[0].title or "")[:120]:
            soggetto = ""  # niente PC né job: il «soggetto» è il titolo stesso
            if not conosciuta:
                etichetta = alert[0].title[:120]
        proposta = g.get("proposta")
        perche = PERCHE_TIPO.get(evento) or (proposta.motivo if proposta and proposta.motivo else alert[0].title)
        if PERCHE_TIPO.get(evento) and not soggetto:
            perche += f" Segnalato come: «{alert[0].title[:120]}»."
        if proposta and proposta.esito != "aperto":
            come = (f"L'AI propone «{proposta.esito_label or proposta.esito}»: se sei d'accordo chiudi con un clic, "
                    "altrimenti scrivi perché no.")
        else:
            come = "Guarda il dettaglio e decidi: risolto, rischio accettato o falso allarme."
        grave = g["severita"] in ("critical",)
        out.append(_cosa(SUBITO if grave else SETTIMANA, "Da decidere",
                         f"Decidi: {(etichetta[:1].lower() + etichetta[1:]) if soggetto else etichetta}" + (f" su {soggetto}" if soggetto else ""),
                         perche, come, url + f"#g-{g['chiave']}", "Decidi", chiude=len(alert), chiave=f"dec:{g['chiave']}"))
    if vuln_restanti:
        out.append(_cosa(
            QUANDO_PUOI, "Da decidere", f"Controlla {len(vuln_restanti)} vulnerabilità che il portale non riesce a verificare",
            "Le segnala Defender ma non dice il programma, e il database delle vulnerabilità (NVD) non l'ha ancora descritto: "
            "il portale non può sapere da solo se i PC sono a posto.",
            "Aprile in Defender (link nell'alert): se non ci sono più dispositivi esposti, chiudile come risolte.",
            url, "Apri", chiude=len(vuln_restanti), chiave="dec:vuln"))
    return out


def _a_mano():
    from security.services import azioni_sospese

    out = []
    for v in azioni_sospese.elenco():
        if v["url"].startswith(reverse("security:backup")):
            continue  # backup: già sopra, con le parole di qui
        out.append(_cosa(SETTIMANA if v["livello"] == "high" else QUANDO_PUOI, "Funzionamento del portale", v["titolo"],
                         "Finché non si sistema, il portale vede meno di quello che dovrebbe.", v["cosa"], v["url"],
                         v["etichetta"], chiave=f"mano:{v['titolo']}"))
    return out


def _altri_punti(now):
    """I punti della Situazione che qui non hanno una parte loro (protezione PC, licenze, firewall…)."""
    from security.services.overview import attention_items

    out = []
    for item in attention_items(now):
        if item["area"] in ("Incidenti", "Alert", "Backup", "Vulnerabilità"):
            continue  # già sopra, con le parole di qui (le vulnerabilità sono nel piano aggiornamenti)
        dettaglio = (item.get("detail") or "").strip()
        perche = (dettaglio[:1].upper() + dettaglio[1:] + ("" if dettaglio.endswith(".") else ".")) if dettaglio else ""
        out.append(_cosa(SUBITO if item["level"] == "critical" else SETTIMANA, item["area"], item["title"], perche,
                         "Apri l'elenco: per ognuno c'è il motivo.", item.get("url") or "", "Apri l'elenco",
                         chiave=f"sit:{item['title']}"))
    return out


# --- Elenco --------------------------------------------------------------------------------------

def calcola(now=None) -> dict:
    now = now or timezone.now()
    cose: list[dict] = []
    coperti: set = set()
    for parte in (_incidenti, _backup, _altri_punti):
        try:
            cose.extend(parte(now))
        except Exception:  # noqa: BLE001 - una parte che non riesce non ferma le altre
            logger.exception("Cosa fare oggi: %s non calcolata", parte.__name__)
    try:
        aggiornamenti, coperti = _aggiornamenti()
        cose.extend(aggiornamenti)
    except Exception:  # noqa: BLE001
        logger.exception("Cosa fare oggi: aggiornamenti non calcolati")
    for parte in (lambda: _da_decidere(coperti), _a_mano):
        try:
            cose.extend(parte())
        except Exception:  # noqa: BLE001
            logger.exception("Cosa fare oggi: una parte non calcolata")
    cose.sort(key=lambda c: (ORDINE[c["urgenza"]], PESO_AREA.get(c["area"], 5), -c["chiude"]))
    conta = {u: sum(1 for c in cose if c["urgenza"] == u) for u in URGENZE}
    return {"cose": cose, "conta": conta, "alert_chiusi": sum(c["chiude"] for c in cose), "calcolato_il": now}


def oggi(aggiorna: bool = False) -> dict:
    if not aggiorna:
        dati = cache.get(CHIAVE_CACHE)
        if dati is not None:
            return dati
    dati = calcola()
    cache.set(CHIAVE_CACHE, dati, DURATA_CACHE)
    return dati
