"""La CVE impatta i nostri asset? Esito per (CVE, host) con spiegazione leggibile.

- **IMPATTA**: prodotto mappato (CPE confermato) e versione installata nel range vulnerabile.
- **NON IMPATTA**: prodotto presente con versione fuori range, oppure prodotto assente da un
  inventario aggiornato di recente (si dichiara la data dell'inventario).
- **DA VERIFICARE**: versione non confrontabile, mappatura CPE mancante, inventario vecchio,
  configurazione CVE ambigua (es. vulnerabile solo su una certa piattaforma).

Nel dubbio il sistema dice «da verificare», mai «sicuro». Nessuna chiusura automatica qui:
``closure_proposal`` dice solo se una CVE *può essere proposta* per la chiusura (mai se è
in CISA KEV o critica).
"""
from __future__ import annotations

import logging
import re
import time
from collections import Counter, defaultdict
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Max, Min, Q
from django.utils import timezone

from security.models import (
    DefenderVulnerabilita,
    SecurityCveImpact,
    SecurityCveRecord,
    SecurityCveRisoluzione,
    SoftwareCpeMapping,
    SoftwareInstallation,
)
from security.services import soc_settings, software_inventory, wg_inventario, windows_build
from security.services.versioning import in_range

logger = logging.getLogger(__name__)

RANK = {SecurityCveImpact.IMPACTS: 2, SecurityCveImpact.TO_VERIFY: 1, SecurityCveImpact.NOT_IMPACTED: 0}

# Un solo ricalcolo completo alla volta: più copie in parallelo si bloccavano a vicenda
# (deadlock 40001) e tenevano occupato SQL per ore. Le chiavi stanno nella cache condivisa.
LOCK_KEY = "security:cve_recompute:in_corso"
QUEUED_KEY = "security:cve_recompute:accodato"
RERUN_KEY = "security:cve_recompute:da_rifare"
LOCK_TTL = 900
# Giro a tappe: un solo task da 110 s non bastava più per tutte le CVE. La coda lo uccideva a metà e il successivo
# ricominciava dalle stesse, quindi le altre restavano ferme (dal 15 al 21/12/2026). Ogni tappa si ferma da sola prima
# del limite, salva dove è arrivata (``impact_computed_at``) e mette in coda la successiva.
GIRO_KEY = "security:cve_recompute:giro"  # {"inizio", "errate"}: restano da fare le CVE calcolate prima di «inizio»
GIRO_TTL = 6 * 3600
IN_CORSO_TTL = 180  # poco più del limite del task: una tappa uccisa non blocca le successive
TAPPA_SECONDI = 70  # la tappa finisce prima dei 110 s del task (``cve_feeds.queue_recompute``)
CHIUSURA_ENTRO_SECONDI = 30  # oltre, i passi finali del giro vanno in una tappa loro
LOTTO = 200  # CVE lette per volta (SQL Server: massimo 2100 parametri)

# Componenti di Windows aggiornati da Windows Update: la versione nell'inventario (2.0.0.0, 4.0.0.0…) è quella del
# componente e resta uguale dopo le patch, quindi il confronto con i criteri NVD («= 2.0») non prova niente.
# Con ``cve.dotnet.da_defender`` decide solo Defender, PC per PC (``_aggiungi_defender``).
AGGIORNATI_DA_WINDOWS_UPDATE = frozenset({("microsoft", ".net_framework")})


def freshness_days():
    return soc_settings.value("cve.inventario.freschezza_giorni")


def fresh_since(today=None):
    return (today or timezone.localdate()) - timedelta(days=freshness_days())


def _key(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _range_text(c):
    parts = []
    if c.get("start_including"):
        parts.append(f">= {c['start_including']}")
    if c.get("start_excluding"):
        parts.append(f"> {c['start_excluding']}")
    if c.get("end_including"):
        parts.append(f"<= {c['end_including']}")
    if c.get("end_excluding"):
        parts.append(f"< {c['end_excluding']}")
    if not parts and c.get("version") not in ("", "*", "-"):
        parts.append(f"= {c['version']}")
    return "vulnerabile " + (" e ".join(parts) if parts else "in tutte le versioni")


def _source_text(install):
    if install.source_kind == "snmp_firmware":
        return f"fonte: monitoraggio SNMP del {install.last_inventory_date:%d/%m/%Y}"
    fonti = install.fonti_etichette
    nome = fonti[0] if len(fonti) == 1 else " + ".join(fonti)
    return f"fonte: export {nome} del {install.last_inventory_date:%d/%m/%Y}"


def _confirmed_mappings():
    out = defaultdict(list)
    for m in SoftwareCpeMapping.objects.filter(confirmed=True, not_applicable=False):
        out[(m.cpe_vendor.lower(), m.cpe_product.lower())].append((m.vendor, m.product))
    return out


def _inventario_vecchio(install, stale_before, cosa):
    """Perché l'inventario di questa riga non prova niente («» se è recente)."""
    fermo = getattr(install, "fermo_dal", None)
    if fermo:
        return (f"L'inventario WatchGuard di questo PC è fermo (ultima novità il {fermo:%d/%m/%Y}), anche se la lettura riesce: "
                f"{cosa} può essere cambiata. Va sistemato l'agente WatchGuard.")
    if install.last_inventory_date < stale_before:
        return f"Inventario vecchio (oltre {freshness_days()} giorni): {cosa} può essere cambiata."
    return ""


def _evaluate_install(record, criterion, install, stale_before, auto_pairs=frozenset()):
    name = f"{install.product_raw} {install.version_raw}".strip()
    where = install.host_display or install.host
    rng = _range_text(criterion)
    base = f"{name} installato su {where}; {rng}; {_source_text(install)}"
    if (install.vendor, install.product) in auto_pairs:
        base += f"; collegamento automatico a {criterion.get('vendor')}:{criterion.get('product')} (nome identico in NVD)"
    if criterion.get("version") == "-":
        return SecurityCveImpact.TO_VERIFY, f"{base}. La CVE non indica versioni confrontabili."
    exact = criterion.get("version") if criterion.get("version") not in ("", "*", "-") else None
    verdict = in_range(
        install.version_raw, exact=exact,
        start_including=criterion.get("start_including"), start_excluding=criterion.get("start_excluding"),
        end_including=criterion.get("end_including"), end_excluding=criterion.get("end_excluding"),
    )
    vecchio = _inventario_vecchio(install, stale_before, "la versione")
    if vecchio:
        return SecurityCveImpact.TO_VERIFY, f"{base}. {vecchio}"
    if verdict is None:
        return SecurityCveImpact.TO_VERIFY, f"{base}. Versione «{install.version_raw}» non confrontabile in modo affidabile."
    if verdict and (criterion.get("requires_platform") or record.ambiguous_configuration):
        return SecurityCveImpact.TO_VERIFY, f"{base}. Versione nel range, ma la CVE vale solo con una piattaforma/configurazione specifica."
    if verdict:
        return SecurityCveImpact.IMPACTS, f"{base}."
    return SecurityCveImpact.NOT_IMPACTED, f"{base}: versione fuori dal range vulnerabile."


def _ci(text):
    """Confronto senza maiuscole, come la collation CI di SQL Server."""
    return str(text or "").lower()


def _verifiche_accettate():
    try:
        from security.services.cpe_ai import verifiche_accettate

        return verifiche_accettate()
    except Exception:  # noqa: BLE001 - senza verifiche il ricalcolo resta quello di sempre
        logger.exception("Verifiche accettate non lette")
        return {}


def _applica_verifica(ctx, record, install, outcome, text):
    """Un «da verificare» deciso da una persona (proposta AI accettata) vale finché la versione resta quella.

    La decisione è della persona che ha premuto «Accetta», non dell'AI: nella spiegazione restano
    chi, quando e la motivazione, così l'esito resta verificabile.
    """
    if outcome != SecurityCveImpact.TO_VERIFY or not ctx.verifiche:
        return outcome, text
    verifica = ctx.verifiche.get((record.cve_id.upper(), _ci(install.host)))
    if verifica is None or verifica.versione != install.version_raw:
        return outcome, text
    deciso = SecurityCveImpact.IMPACTS if verifica.proposta == "impatta" else SecurityCveImpact.NOT_IMPACTED
    chi = verifica.decisa_da.get_username() if verifica.decisa_da_id else "una persona"
    quando = f" il {verifica.decisa_il:%d/%m/%Y}" if verifica.decisa_il else ""
    return deciso, f"{text} Verificato da {chi}{quando} accettando la proposta dell'AI: {verifica.motivazione}"


class Contesto:
    """Mappature e installazioni lette UNA volta per tutto il ricalcolo, non per ogni criterio.

    Prima ogni criterio di ogni CVE rifaceva una ricerca ``icontains`` su tutto l'inventario:
    decine di migliaia di scansioni per un ricalcolo completo.
    """

    def __init__(self, windows_per_build=None):
        self.mappings = _confirmed_mappings()
        self.auto_pairs = frozenset(
            SoftwareCpeMapping.objects.filter(confirmed=True, origin=SoftwareCpeMapping.ORIGIN_AUTO).values_list("vendor", "product")
        )
        self.not_applicable = set(SoftwareCpeMapping.objects.filter(not_applicable=True).values_list("vendor", "product"))
        # Senza versione non c'è niente da confrontare con i range: il programma resta nell'inventario, non qui.
        self.installs = list(SoftwareInstallation.objects.filter(still_detected=True).exclude(version_raw=""))
        # PC con l'elenco WatchGuard fermo: la data della lettura è di oggi, i programmi no.
        fermi = wg_inventario.fermi()
        for install in self.installs:
            install.fermo_dal = fermi.get(install.host) if wg_inventario.solo_watchguard(install) else None
        # Esiti «da verificare» decisi da una persona accettando una proposta dell'AI (services.cpe_ai).
        self.verifiche = _verifiche_accettate()
        self.per_prodotto = defaultdict(list)
        self.per_host = defaultdict(list)
        self.per_pk = {install.pk: install for install in self.installs}
        # Lo stesso programma sta su molti PC e la stessa domanda torna per migliaia di CVE: i nomi si confrontano una
        # volta per programma (non per installazione) e le risposte si tengono per tutto il giro.
        self._per_nome = defaultdict(list)
        self._simili: dict = {}
        self._da_defender: dict = {}
        for posto, install in enumerate(self.installs):
            self.per_prodotto[(_ci(install.vendor), _ci(install.product))].append(install)
            self.per_host[install.host].append(install)
            self._per_nome[(install.vendor, install.product)].append((posto, install))
        # Release di Windows dalla build (services.windows_build): sistemi operativi Windows con famiglia e build.
        # None = come da impostazione; True/False forzato (anteprima di windows_build).
        self.windows_per_build = (bool(soc_settings.value("cve.windows.per_build")) if windows_per_build is None
                                  else bool(windows_per_build))
        self.dotnet_da_defender = bool(soc_settings.value("cve.dotnet.da_defender"))
        self.defender = defaultdict(list)
        from security.services import defender_vuln

        if defender_vuln.ibrido_attivo():
            for riga in DefenderVulnerabilita.objects.all():
                self.defender[riga.cve_id].append(riga)
        self.windows = []
        if self.windows_per_build:
            for install in self.installs:
                famiglia = windows_build.famiglia_installazione(install)
                if famiglia and (install.vendor, install.product) not in self.not_applicable:
                    self.windows.append((install, famiglia, windows_build.build_da_versione(install.version_raw)))

    def installazioni_di(self, products):
        visti = {}
        for vendor, product in products:
            for install in self.per_prodotto.get((_ci(vendor), _ci(product)), []):
                visti.setdefault(install.pk, install)
        return list(visti.values())

    def simili(self, cpe_name):
        """Installazioni dal nome simile al prodotto CPE (già passato da ``_key``), escluse quelle «non applicabile»."""
        if cpe_name not in self._simili:
            parola, trovate = cpe_name.split(" ")[0], []
            for (vendor, product), installs in self._per_nome.items():
                if parola not in _ci(product) or (vendor, product) in self.not_applicable:
                    continue
                chiave = _key(product)
                if cpe_name in chiave or chiave in cpe_name:
                    trovate.extend(installs)
            self._simili[cpe_name] = [install for _posto, install in sorted(trovate, key=lambda t: t[0])]
        return self._simili[cpe_name]

    def installazione_defender(self, riga):
        chiave = (riga.host, riga.produttore, riga.prodotto)
        if chiave not in self._da_defender:
            self._da_defender[chiave] = _installazione_defender(self, riga)
        return self._da_defender[chiave]


def evaluate(record, today=None, ctx=None):
    """Esiti per host (dict host → (esito, [spiegazioni], installazione, data inventario)) + criteri non mappati."""
    stale_before = fresh_since(today)
    ctx = ctx or Contesto()
    per_host, unmapped = {}, []
    criteri_windows = windows_build.criteri_windows(record.configurations) if ctx.windows_per_build else []
    for criterion in record.configurations or []:
        pair = (criterion.get("vendor", "").lower(), criterion.get("product", "").lower())
        if criteri_windows and pair[0] == "microsoft" and windows_build.famiglia_cpe(pair[1]):
            continue  # i criteri di Windows li abbina _valuta_windows, PC per PC sulla sua release
        if pair in AGGIORNATI_DA_WINDOWS_UPDATE and ctx.dotnet_da_defender:
            continue  # versione del componente, non delle patch: decide Defender
        products = ctx.mappings.get(pair, [])
        if products:
            for install in ctx.installazioni_di(products):
                outcome, text = _evaluate_install(record, criterion, install, stale_before, ctx.auto_pairs)
                outcome, text = _applica_verifica(ctx, record, install, outcome, text)
                _merge(per_host, install, outcome, text)
            continue
        # Nessuna mappatura confermata: cerco prodotti dal nome simile, da verificare.
        cpe_name = _key(criterion.get("product"))
        if not cpe_name:
            continue
        similar = ctx.simili(cpe_name)
        unmapped.append({"cpe": f"{pair[0]}:{pair[1]}", "similar": len(similar)})
        for install in similar:
            text = (f"{install.product_raw} {install.version_raw} installato su {install.host_display or install.host}; "
                    f"possibile corrispondenza con {pair[0]}:{pair[1]} ma la mappatura CPE non è confermata; {_source_text(install)}.")
            _merge(per_host, install, SecurityCveImpact.TO_VERIFY, text)
    if criteri_windows:
        _valuta_windows(record, criteri_windows, ctx, stale_before, per_host, today)
    _aggiungi_defender(record, ctx, per_host)
    return per_host, unmapped


def _installazione_defender(ctx, riga):
    """Il programma del PC che corrisponde alla riga di Defender («windows_11» = «Windows 11 Pro»), se c'è."""
    nome = riga.prodotto.replace("_", " ")
    migliore, punti = None, 0.0
    for install in ctx.per_host.get(riga.host, []):
        if (install.vendor, install.product) in ctx.not_applicable:
            continue
        punteggio = software_inventory.somiglianza_prodotti(riga.produttore, nome, install.vendor, install.product)
        if punteggio > punti:
            migliore, punti = install, punteggio
    return migliore


def _aggiungi_defender(record, ctx, per_host):
    """Quello che Defender vede su un PC vale come «impatta», anche senza CPE collegato. Se il calcolo sulle versioni
    dice che il PC è a posto i due non concordano: «da verificare». Senza un programma corrispondente sul PC
    (o se è «non applicabile») non si aggiunge niente: resta nel confronto come «solo Defender»."""
    for riga in ctx.defender.get(record.cve_id, []):
        install = ctx.installazione_defender(riga)
        if install is None:
            continue
        testo = (f"Defender la segnala su {install.host_display or install.host}: {riga.prodotto} {riga.versione}"
                 + (f", corretta da {riga.kb}" if riga.kb else "") + ".")
        attuale = per_host.get(install.host)
        if attuale is not None and attuale[0] == SecurityCveImpact.NOT_IMPACTED:
            outcome, testo = SecurityCveImpact.TO_VERIFY, f"{testo} Il calcolo sulle versioni dice invece che è a posto: da controllare."
        else:
            outcome = SecurityCveImpact.IMPACTS
        outcome, testo = _applica_verifica(ctx, record, install, outcome, testo)
        _merge(per_host, install, outcome, testo)


def _valuta_windows(record, criteri, ctx, stale_before, per_host, today=None):
    """Passo 3 di ``windows_build``: ogni PC Windows contro i soli criteri della sua famiglia e build."""
    famiglie = {c.famiglia for c in criteri}
    for install, famiglia, build in ctx.windows:
        if famiglia not in famiglie:
            continue
        release = windows_build.nome_release(famiglia, build)
        stessi, motivo = windows_build.abbina(criteri, famiglia, build, today)
        if stessi:
            for c in stessi:
                outcome, text = _evaluate_install(record, c.criterio, install, stale_before)
                text = f"{text} Release riconosciuta dalla build: {release}."
                outcome, text = _applica_verifica(ctx, record, install, outcome, text)
                _merge(per_host, install, outcome, text)
            continue
        base = (f"{install.product_raw} {install.version_raw} installato su {install.host_display or install.host}; "
                f"release {release}")
        if motivo:
            outcome, text = SecurityCveImpact.TO_VERIFY, f"{base}: {motivo}; {_source_text(install)}."
        elif _inventario_vecchio(install, stale_before, "la release"):
            outcome, text = (SecurityCveImpact.TO_VERIFY,
                             f"{base}; {_source_text(install)}. {_inventario_vecchio(install, stale_before, 'la release')}")
        else:
            colpite = sorted({windows_build.nome_release(famiglia, c.build) for c in criteri if c.famiglia == famiglia})
            outcome, text = (SecurityCveImpact.NOT_IMPACTED,
                             f"{base}: la CVE non riguarda questa release (release colpite: {', '.join(colpite)}); {_source_text(install)}.")
        outcome, text = _applica_verifica(ctx, record, install, outcome, text)
        _merge(per_host, install, outcome, text)


def _merge(per_host, install, outcome, text):
    current = per_host.get(install.host)
    if current is None:
        per_host[install.host] = [outcome, [text], install, install.last_inventory_date]
        return
    if RANK[outcome] > RANK[current[0]]:
        current[0], current[2] = outcome, install
    if text not in current[1]:
        current[1].append(text)


APERTI = (SecurityCveImpact.IMPACTS, SecurityCveImpact.TO_VERIFY)


def _risoluzione(record, prima, inst, ctx, now):
    """Perché il PC di ``prima`` (riga del giro precedente, installazione ``inst``) non è più esposto."""
    from security.services.software_catalog import stesso_programma

    attuali = ctx.per_host.get(prima.host, [])
    come, dopo = SecurityCveRisoluzione.PC_ASSENTE, ""
    if inst is not None and inst.still_detected:
        come, dopo = SecurityCveRisoluzione.RIVALUTATA, inst.version_raw
    elif inst is not None and attuali:
        stesso = [i for i in attuali if stesso_programma(inst.vendor, inst.product, i.vendor, i.product)]
        if stesso:
            come = SecurityCveRisoluzione.AGGIORNATO
            dopo = ", ".join(sorted({i.version_raw for i in stesso if i.version_raw}))
        else:
            come = SecurityCveRisoluzione.RIMOSSO
    elif inst is None and attuali:
        come = SecurityCveRisoluzione.RIVALUTATA
    return SecurityCveRisoluzione(
        cve=record, host=prima.host, host_display=((inst.host_display if inst else "") or prima.host)[:255],
        hub_asset_id=prima.hub_asset_id, software=(inst.product_raw if inst else "")[:255],
        chiave=f"{inst.vendor}|{inst.product}"[:300] if inst else "", versione_prima=(inst.version_raw if inst else "")[:120],
        versione_dopo=dopo[:120], come=come, esito_prima=prima.outcome, aperta_dal=prima.aperta_dal or prima.computed_at, risolta_il=now,
    )


def _uguali(vecchie, nuove):
    """Gli esiti salvati sono già quelli appena calcolati?"""
    def dati(r):
        return r.outcome, r.explanation, r.installation_id, r.hub_asset_id, r.inventory_date

    return {r.host: dati(r) for r in vecchie} == {r.host: dati(r) for r in nuove}


def recompute(record, today=None, ctx=None, vuote=None):
    """Ricalcola e salva gli esiti di una CVE. ``vuote``: lista dove mettere le CVE senza esiti né prima né dopo,
    che chi chiama segna come calcolate tutte insieme."""
    ctx = ctx or Contesto()
    per_host, _unmapped = evaluate(record, today, ctx)
    now = timezone.now()
    salvate = list(record.impacts.all())
    prima = {r.host: r for r in salvate if r.outcome in APERTI}
    before = {host for host, r in prima.items() if r.outcome == SecurityCveImpact.IMPACTS}
    rows = []
    for host, (outcome, texts, install, inventory_date) in per_host.items():
        aperta_dal = None
        if outcome in APERTI:
            aperta_dal = (prima[host].aperta_dal or prima[host].computed_at) if host in prima else now
        rows.append(SecurityCveImpact(
            cve=record, host=host[:255], installation=install, hub_asset_id=install.hub_asset_id, outcome=outcome,
            explanation="\n".join(texts)[:4000], inventory_date=inventory_date, computed_at=now, aperta_dal=aperta_dal,
        ))
    record._new_impact_event = None
    if not rows and not salvate and vuote is not None:
        vuote.append(record.pk)
        return 0
    # Il PC esposto al giro prima e non più adesso lascia la traccia della risoluzione.
    uscite = [r for host, r in prima.items() if per_host.get(host, (None,))[0] not in APERTI]
    # Le installazioni ancora rilevate sono già nel contesto; si legge solo quella che non c'è più.
    mancanti = {r.installation_id for r in uscite if r.installation_id and r.installation_id not in ctx.per_pk}
    altre = SoftwareInstallation.objects.in_bulk(mancanti) if mancanti else {}
    risolte = [_risoluzione(record, r, ctx.per_pk.get(r.installation_id) or altre.get(r.installation_id), ctx, now) for r in uscite]
    with transaction.atomic():
        if _uguali(salvate, rows):
            SecurityCveImpact.objects.filter(cve=record).update(computed_at=now)
        else:
            SecurityCveImpact.objects.filter(cve=record).delete()
            SecurityCveImpact.objects.bulk_create(rows, batch_size=100)
        if risolte:
            SecurityCveRisoluzione.objects.bulk_create(risolte, batch_size=100)
        record.impact_computed_at = now
        record.save(update_fields=["impact_computed_at"])
    impacted = {host: per_host[host] for host in per_host if per_host[host][0] == SecurityCveImpact.IMPACTS}
    record._new_impact_event = record_new_impacts(record, impacted, set(impacted) - before, now)
    if risolte or set(impacted) != before:
        # L'alert aperto della CVE segue il progresso: PC usciti in timeline, «N PC su M» nel titolo.
        try:
            from security.services import cve_chiusura

            cve_chiusura.aggiorna_alert(record, risolte)
        except Exception:  # noqa: BLE001 - l'alert è un di più: il ricalcolo non deve fallire per lui
            logger.exception("Aggiornamento dell'alert della CVE %s non riuscito", record.cve_id)
        try:
            from security.services import cve_lavoro

            cve_lavoro.aggiorna(record)
        except Exception:  # noqa: BLE001 - come sopra: il caso è un di più
            logger.exception("Aggiornamento del lavoro della CVE %s non riuscito", record.cve_id)
    return len(rows)


def _da_calcolare(giro):
    """CVE del giro ancora da fare: prima quelle mai calcolate (NULL viene prima), poi le più vecchie."""
    saltate = set(giro["errate"])
    pks = (SecurityCveRecord.objects.filter(Q(impact_computed_at__isnull=True) | Q(impact_computed_at__lt=giro["inizio"]))
           .order_by("impact_computed_at", "pk").values_list("pk", flat=True))
    return [pk for pk in pks if pk not in saltate]


def _tappa(giro, today, scadenza, clock):
    """Calcola le CVE del giro fino alla ``scadenza``. Ritorna (esiti, eventi nuovi, finito).

    Una CVE che va in errore si salta fino al giro dopo: non deve fermare le altre.
    """
    da_fare = _da_calcolare(giro)
    if not da_fare:
        return 0, 0, True
    total, events, ctx = 0, 0, Contesto()
    for start in range(0, len(da_fare), LOTTO):
        vuote, tempo_finito = [], False
        lotto = da_fare[start:start + LOTTO]
        records = SecurityCveRecord.objects.prefetch_related("impacts").in_bulk(lotto)
        try:
            for pk in lotto:
                record = records.get(pk)
                if record is None:
                    continue
                try:
                    total += recompute(record, today, ctx, vuote)
                    events += 1 if record._new_impact_event else 0
                except Exception:  # noqa: BLE001 - si riprova al giro dopo
                    logger.exception("Impatti della CVE %s non calcolati", record.cve_id)
                    giro["errate"].append(pk)
                if clock() >= scadenza:
                    tempo_finito = True
                    break
        finally:
            if vuote:
                SecurityCveRecord.objects.filter(pk__in=vuote).update(impact_computed_at=timezone.now())
        if tempo_finito:
            break
    return total, events, not _da_calcolare(giro)


def recompute_all(today=None, clock=time.monotonic):
    """Una tappa del ricalcolo di tutte le CVE (di norma basta una); se il tempo finisce accoda la successiva.

    Una richiesta che arriva a giro iniziato non lo fa ripartire da capo: il giro finisce, poi se ne fa un altro.
    """
    if not cache.add(LOCK_KEY, timezone.now().isoformat(), IN_CORSO_TTL):
        # Un ricalcolo è già in corso: lo si rifà alla sua fine, per non perdere le modifiche arrivate nel frattempo.
        cache.delete(QUEUED_KEY)
        cache.set(RERUN_KEY, 1, GIRO_TTL)
        logger.info("Ricalcolo impatti CVE già in corso: rimandato alla sua fine")
        return 0
    cache.delete(QUEUED_KEY)
    partenza, finito, continua = clock(), False, False
    try:
        giro = cache.get(GIRO_KEY) or {"inizio": timezone.now(), "errate": []}
        cache.set(GIRO_KEY, giro, GIRO_TTL)
        total, events, calcolate = _tappa(giro, today, partenza + TAPPA_SECONDI, clock)
        cache.set(GIRO_KEY, giro, GIRO_TTL)
        if events:
            # Gli eventi passano dal motore regole come tutti gli altri: soppressioni, alert, ticket, notifiche.
            from security.services.rule_engine import evaluate_security_rules

            evaluate_security_rules()
        if calcolate and clock() - partenza <= CHIUSURA_ENTRO_SECONDI:
            _fine_giro(today)
            cache.delete(GIRO_KEY)
            finito = True
        continua = not finito  # dopo un'eccezione no: riparte alla prossima richiesta, senza girare a vuoto
        return total
    finally:
        cache.delete(LOCK_KEY)
        from security.services.cve_feeds import queue_recompute

        if continua:
            queue_recompute(continua=True)
        elif finito and cache.get(RERUN_KEY):
            cache.delete(RERUN_KEY)
            queue_recompute()


def esiti_fermi(ore=24, now=None):
    """Quante CVE hanno esiti più vecchi di ``ore`` (con un inventario arrivato dopo) e da quando è ferma la più vecchia."""
    limite = (now or timezone.now()) - timedelta(hours=ore)
    ultimo = SoftwareInstallation.objects.aggregate(u=Max("last_seen_at"))["u"]
    if ultimo is None:
        return 0, None
    vecchie = SecurityCveRecord.objects.filter(impact_computed_at__lt=min(limite, ultimo)).aggregate(
        n=Count("pk"), prima=Min("impact_computed_at"))
    return vecchie["n"], vecchie["prima"]


def _fine_giro(today=None):
    try:
        # Un alert per programma da aggiornare: gli esiti sono completi solo adesso.
        from security.services import cve_programmi

        cve_programmi.sincronizza()
    except Exception:  # noqa: BLE001 - il ciclo del SOC ci riprova
        logger.exception("Alert per programma non aggiornati")
    try:
        # Il piano di aggiornamento Windows segue lo stesso inventario: PC aggiornati = attività spuntate.
        from security.services import windows_lavoro

        windows_lavoro.aggiorna(today)
    except Exception:  # noqa: BLE001 - il caso è un di più: il ricalcolo non deve fallire per lui
        logger.exception("Aggiornamento del piano Windows non riuscito")
    try:
        # Chiusura con prove degli alert «PC con versione vulnerabile» (regola cve_impatto_risolto).
        from security.services.auto_resolution import run_cve_impatto_risolto

        run_cve_impatto_risolto()
    except Exception:  # noqa: BLE001 - una chiusura mancata si ritenta al ciclo SOC successivo
        logger.exception("Chiusura automatica degli alert CVE non riuscita")


# --- Alert sui PC impattati ---------------------------------------------------------------

IMPACT_EVENT_TYPE = "cve_impact_confirmed"
IMPACT_SOURCE_NAME = "Inventario software (impatto CVE)"


def alert_worthy(record):
    """Solo CVE sfruttate (CISA KEV) o critiche: il resto si guarda nella pagina Vulnerabilità."""
    return bool(record.kev) or (record.severity or "").lower() == "critical" or (record.cvss or 0) >= 9


def impact_source():
    from security.models import SecuritySource, SourceType

    source, _ = SecuritySource.objects.get_or_create(
        name=IMPACT_SOURCE_NAME, defaults={"source_type": SourceType.MANUAL, "vendor": "inventario"},
    )
    return source


def alert_dedup_hash(source, record):
    from security.services.dedup import make_hash

    return make_hash(source.pk, IMPACT_EVENT_TYPE, record.cve_id.upper())


def record_new_impacts(record, impacted, new_hosts, now=None):
    """Un evento quando almeno un PC *diventa* impattato da una CVE critica o sfruttata.

    Un PC già impattato al giro precedente non rigenera nulla: l'evento nasce solo per i PC nuovi.
    L'alert è uno per CVE (dedup sulla CVE) e si aggiorna se altri PC si aggiungono dopo.
    """
    if not new_hosts or not alert_worthy(record) or not soc_settings.value("cve.impatto.alert"):
        return None
    from security.models import SecurityEventRecord, Severity

    now = now or timezone.now()
    source = impact_source()
    dedup = alert_dedup_hash(source, record)
    products = Counter(entry[2].product_raw for entry in impacted.values() if entry[2] is not None)
    severity = Severity.CRITICAL
    payload = {
        "cve": record.cve_id,
        "cvss": record.cvss,
        "severity": severity,
        "nvd_severity": record.severity,
        "kev": record.kev,
        "kev_due": record.kev_due.isoformat() if record.kev_due else None,
        "epss": record.epss,
        "affected_product": products.most_common(1)[0][0] if products else "",
        "impacted_hosts": sorted(impacted)[:200],
        "impacted_count": len(impacted),
        "new_hosts": sorted(new_hosts)[:200],
        "explanations": [impacted[h][1][0] for h in sorted(new_hosts)[:20]],
        "inventory_date": max((entry[3] for entry in impacted.values() if entry[3]), default=None),
        "alert_candidate": True,
    }
    if payload["inventory_date"]:
        payload["inventory_date"] = payload["inventory_date"].isoformat()
    return SecurityEventRecord.objects.create(
        source=source, event_type=IMPACT_EVENT_TYPE, severity=severity, occurred_at=now,
        fingerprint=dedup, dedup_hash=dedup, payload=payload,
    )


def latest_inventory_date():
    return SoftwareInstallation.objects.aggregate(last=Max("last_inventory_date"))["last"]


def summary(record, today=None):
    """Conteggi per esito, host senza il prodotto (non impatta) e proposta di chiusura."""
    counts = Counter(record.impacts.values_list("outcome", flat=True))
    stale_before = fresh_since(today)
    fresh_hosts = set(SoftwareInstallation.objects.filter(last_inventory_date__gte=stale_before).values_list("host", flat=True).distinct())
    fresh_hosts -= set(wg_inventario.fermi())  # elenco fermo: «prodotto assente» non si può dire
    with_rows = set(record.impacts.values_list("host", flat=True))
    _per_host, unmapped = evaluate(record, today) if record.configurations else ({}, [])
    absent = len(fresh_hosts - with_rows)
    latest = latest_inventory_date()
    info = {
        "impacts": counts.get(SecurityCveImpact.IMPACTS, 0),
        "to_verify": counts.get(SecurityCveImpact.TO_VERIFY, 0),
        "not_impacted": counts.get(SecurityCveImpact.NOT_IMPACTED, 0),
        "absent_hosts": absent,
        "inventory_date": latest,
        "inventory_fresh": bool(latest and latest >= stale_before),
        "computed_at": record.impact_computed_at,
        "computed_old": bool(record.impact_computed_at and latest and timezone.localdate(record.impact_computed_at) < latest),
        "no_configurations": not record.configurations,
        "nvd_missing": record.nvd_fetched_at is None,
        "unmapped": unmapped,
    }
    info["closure"] = closure_proposal(record, info)
    return info


def closure_proposal(record, info):
    """(proponibile, motivo). Mai chiusa da sola: al massimo proposta a una persona."""
    if info["nvd_missing"] or info["no_configurations"]:
        return False, "Configurazioni CVE non disponibili: da verificare."
    if info["impacts"] or info["to_verify"]:
        return False, "Ci sono host impattati o da verificare."
    if info["computed_at"] is None:
        return False, "Impatto non ancora calcolato: zero PC non vuol dire nessun PC."
    if info["computed_old"]:
        return False, "Gli esiti sono più vecchi dell'inventario: serve il ricalcolo."
    if not info["inventory_fresh"]:
        return False, "Inventario software non aggiornato di recente."
    if any(item["similar"] for item in info["unmapped"]):
        return False, "Prodotti simili senza mappatura CPE confermata."
    if record.kev:
        return False, ("CVE sfruttata attivamente (CISA KEV): l'alert si chiude da solo solo con due prove concordi per ogni PC "
                       "(regola «CVE critica corretta con prove»), altrimenti a mano dopo verifica.")
    if (record.severity or "").lower() == "critical" or (record.cvss or 0) >= 9:
        return False, ("CVE critica: l'alert si chiude da solo solo con due prove concordi per ogni PC "
                       "(regola «CVE critica corretta con prove»), altrimenti a mano dopo verifica.")
    return True, f"Nessun host impattato secondo l'inventario del {info['inventory_date']:%d/%m/%Y}: si può proporre la chiusura."


# --- Dashboard ------------------------------------------------------------------------------

def impacting_cves(limit=50):
    rows = (
        SecurityCveRecord.objects.annotate(
            impacted=Count("impacts", filter=Q(impacts__outcome=SecurityCveImpact.IMPACTS)),
            to_verify=Count("impacts", filter=Q(impacts__outcome=SecurityCveImpact.TO_VERIFY)),
        )
        .filter(Q(impacted__gt=0) | Q(to_verify__gt=0))
        .order_by("-kev", "-cvss", "-epss", "-impacted", "cve_id")
    )
    return list(rows[:limit])


def most_exposed_hosts(limit=20):
    return list(
        SecurityCveImpact.objects.filter(outcome=SecurityCveImpact.IMPACTS)
        .values("host").order_by()
        .annotate(cves=Count("cve", distinct=True), kev=Count("cve", filter=Q(cve__kev=True), distinct=True))
        .order_by("-kev", "-cves", "host")[:limit]
    )


def exposed_hosts_count():
    """Quanti host hanno almeno una CVE che impatta (il totale dietro «Asset più esposti»)."""
    return SecurityCveImpact.objects.filter(outcome=SecurityCveImpact.IMPACTS).values("host").order_by().distinct().count()


def unmapped_software(limit=50):
    mapped = set(SoftwareCpeMapping.objects.filter(Q(confirmed=True) | Q(not_applicable=True)).values_list("vendor", "product"))
    rows = (
        SoftwareInstallation.objects.filter(still_detected=True)
        .values("vendor", "product").order_by()
        .annotate(hosts=Count("host", distinct=True))
        .order_by("-hosts", "vendor", "product")
    )
    out = []
    for row in rows:
        if (row["vendor"], row["product"]) in mapped:
            continue
        out.append(row)
        if len(out) >= limit:
            break
    return out


def impacts_for_hub_asset(asset):
    return list(
        SecurityCveImpact.objects.filter(hub_asset=asset).exclude(outcome=SecurityCveImpact.NOT_IMPACTED)
        .select_related("cve").order_by("-cve__kev", "-cve__cvss", "cve__cve_id")[:50]
    )
