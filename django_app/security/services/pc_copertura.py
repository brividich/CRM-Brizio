"""Dispositivi del SOC: un elenco solo, una riga per PC o server, con tutto ciò che lo riguarda.

Unisce le due pagine di prima («PC e fonti» e «Asset»): per ogni dispositivo quali fonti lo vedono
(Intune, WatchGuard, Defender), l'esito dei backup, le CVE che lo colpiscono e l'asset del registro
a cui è collegato (o quello proposto, da confermare). Backup e vulnerabilità sono attività del
dispositivo: qui si vedono sulla sua riga, il dettaglio sta nella scheda del dispositivo.

Sola lettura. Il dispositivo si riconosce dal nome host senza dominio e senza maiuscole
(«PC-01.dominio.local» = «pc-01»): è lo stesso criterio con cui le fonti scrivono i nomi. Un PC rinominato
(stesso ID in Intune, WatchGuard o AD: ``identita_pc``) resta una riga sola col nome nuovo e «era: …».
Entrano anche i computer del dominio usati negli ultimi 60 giorni e i PC che WatchGuard trova in rete senza
agente: una macchina appena installata (es. una VM) si vede subito, anche prima di agente e backup.
"""
from __future__ import annotations

from django.urls import reverse

from core.memo_richiesta import per_richiesta

FILTRI = [
    ("tutti", "Tutti"),
    ("nuovi", "Nuovi (14 giorni)"),
    ("da_collegare", "Senza asset"),
    ("backup_ko", "Backup ko"),
    ("con_cve", "Con CVE"),
    ("problemi", "Problemi Intune"),
    ("non_intune", "Non in Intune"),
    ("senza_edr", "Senza WatchGuard"),
    ("senza_backup", "Senza backup"),
    ("sistema_fuori", "Sistema fuori supporto"),
    ("sistema_in_scadenza", "Supporto in scadenza"),
]
# Filtri senza chip: si aprono da un link (es. «collegati a un asset» nel testo in testa, vecchio /soc/assets/?stato=collegati).
FILTRI_LINK = [("collegati", "Con asset")]


def norm(host):
    return (host or "").strip().lower().split(".")[0]


def _riga(nome):
    return {"nome": nome, "intune": None, "watchguard": False, "defender": False, "backup": None, "asset": None,
            "soc": [], "cve": None, "proposta": None, "motivo": "", "sistema": None, "ad": None, "wg": None,
            "wg_senza_agente": None, "era": None}


def _unisci(nuova: dict, vecchia: dict) -> None:
    """La riga rimasta col nome vecchio di un PC rinominato confluisce in quella del nome nuovo."""
    for campo in ("intune", "backup", "asset", "cve", "sistema", "ad", "wg", "wg_senza_agente"):
        if not nuova.get(campo) and vecchia.get(campo):
            nuova[campo] = vecchia[campo]
    nuova["watchguard"] = nuova["watchguard"] or vecchia["watchguard"]
    nuova["defender"] = nuova["defender"] or vecchia["defender"]
    nuova["soc"] = nuova["soc"] + [s for s in vecchia["soc"] if s not in nuova["soc"]]


@per_richiesta  # ricalcolato più volte nella stessa pagina (core/memo_richiesta.py)
def righe(proposte=True):
    """Una riga per dispositivo visto da almeno una fonte (Intune, inventario, backup, report SOC)."""
    from datetime import timedelta

    from django.utils import timezone

    from assets.models import DispositivoIntune
    from security.models import ComputerAD, SecurityAsset, SoftwareInstallation, WatchGuardDispositivo
    from security.services.identita_pc import AD_ATTIVO_GIORNI, GIORNI_NUOVO, alias
    from security.services.metriche import backup_dispositivi, backup_ko, cve_per_pc

    ora = timezone.now()
    pcs = {}
    for d in DispositivoIntune.objects.filter(presente=True).select_related("asset"):
        key = norm(d.nome) or norm(d.seriale)
        if not key:
            continue
        r = pcs.setdefault(key, _riga(d.nome))
        r["intune"], r["asset"] = d, d.asset
    for host, display, fonti in SoftwareInstallation.objects.filter(still_detected=True).values_list("host", "host_display", "fonti").iterator():
        key = norm(host)
        if not key or not fonti or set(fonti) <= {"snmp_firmware"}:
            continue  # i firmware letti via SNMP sono apparati di rete, non PC
        r = pcs.setdefault(key, _riga(display or host))
        r["watchguard"] = r["watchguard"] or "watchguard" in fonti
        r["defender"] = r["defender"] or "defender" in fonti
    # WatchGuard: i PC con l'agente anche prima del primo inventario; quelli trovati in rete senza agente.
    for w in WatchGuardDispositivo.objects.filter(presente=True).order_by("-gestito", "host"):
        key = norm(w.host)
        if not key:
            continue
        r = pcs.setdefault(key, _riga(w.host_display or w.host))
        if w.gestito:
            r["watchguard"], r["wg"] = True, r["wg"] or w
        elif not r["watchguard"]:
            r["wg_senza_agente"] = w
    # Computer del dominio: chi ha un accesso recente o è appena stato creato entra anche senza altre fonti.
    limite_ad = ora - timedelta(days=AD_ATTIVO_GIORNI)
    for c in ComputerAD.objects.filter(sparito_il__isnull=True, abilitato=True):
        if c.nome in pcs:
            pcs[c.nome]["ad"] = c
        elif (c.ultimo_accesso and c.ultimo_accesso >= limite_ad) or (c.creato_ad_il and c.creato_ad_il >= limite_ad):
            pcs[c.nome] = _riga(c.nome_display or c.nome)
            pcs[c.nome]["ad"] = c
    from security.services.rischio_asset import sistemi_per_host

    for host, stato in sistemi_per_host().items():
        key = norm(host)
        if key in pcs:
            pcs[key]["sistema"] = stato
    # Stessa finestra e stessa regola del numero sul menu e della barra di stato.
    for dev in backup_dispositivi():
        key = norm(dev["name"])
        if key:
            pcs.setdefault(key, _riga(dev["name"]))["backup"] = dev
    # Dispositivi citati dai report (backup, Endpoint Security): portano il collegamento all'asset del registro.
    for sa in SecurityAsset.objects.select_related("hub_asset").order_by("hostname"):
        key = norm(sa.hostname)
        if not key:
            continue
        r = pcs.setdefault(key, _riga(sa.hostname))
        r["soc"].append(sa)
        if not r["asset"] and sa.hub_asset_id:
            r["asset"] = sa.hub_asset
    # CVE uniche per PC (inventario + Defender): lo stesso numero della scheda e del pannello del PC.
    for key, dati in cve_per_pc().items():
        if key in pcs and dati["cves"]:
            pcs[key]["cve"] = dati
    try:
        from assets.services.rete_windows import rete_dei_dispositivi

        rete_asset, rete_nome = rete_dei_dispositivi()
    except Exception:  # noqa: BLE001 - la rete è un dettaglio della riga, non ferma l'elenco
        rete_asset, rete_nome = {}, {}
    # PC rinominati: quello che arriva ancora col nome vecchio va sulla riga del nome nuovo.
    for vecchio, rin in alias(ora).items():
        riga_vecchia = pcs.pop(vecchio, None)
        if riga_vecchia is None:
            if rin["nuovo"] in pcs:  # nome vecchio già sostituito ovunque: la riga nuova dice lo stesso «era: …»
                pcs[rin["nuovo"]]["era"] = rin
            continue
        nuova = pcs.get(rin["nuovo"])
        if nuova is None:
            nuova = pcs[rin["nuovo"]] = riga_vecchia
            nuova["nome"] = rin["nuovo_display"]
        else:
            _unisci(nuova, riga_vecchia)
        nuova["era"] = rin
    limite_nuovo = ora - timedelta(days=GIORNI_NUOVO)
    out = []
    for key, r in pcs.items():
        r["key"] = key
        # Da quando una fonte lo vede: iscrizione a Intune, creazione in AD, prima lettura di WatchGuard.
        date = [x for x in (r["intune"].registrato_il if r["intune"] else None, r["ad"].creato_ad_il if r["ad"] else None,
                            (r["wg"] or r["wg_senza_agente"]).primo_visto if (r["wg"] or r["wg_senza_agente"]) else None) if x]
        r["visto_dal"] = min(date) if date else None
        r["nuovo"] = bool(r["visto_dal"] and r["visto_dal"] >= limite_nuovo)
        # Indirizzo dal DHCP/DNS: prima quello collegato all'asset, poi lo stesso nome host.
        rete = (rete_asset.get(r["asset"].pk) if r["asset"] else None) or rete_nome.get(key) or []
        r["rete"] = rete[0] if rete else None
        r["url"] = reverse("security:pc_detail") + "?nome=" + r["nome"]
        r["fonti"] = sum(bool(x) for x in (r["intune"], r["watchguard"], r["defender"], r["backup"]))
        r["problemi"] = list(r["intune"].problemi_label) if r["intune"] else []
        r["backup_ko"] = backup_ko(r["backup"])
        # Il collegamento all'asset si conferma sul dispositivo SOC: senza, l'unica via è la riconciliazione Intune.
        r["soc_da_collegare"] = next((sa for sa in r["soc"] if not sa.hub_asset_id), None) if not r["asset"] else None
        out.append(r)
    if proposte:
        from security.services.asset_signals import suggest_hub_asset

        for r in out:
            if r["soc_da_collegare"]:
                r["proposta"], r["motivo"] = suggest_hub_asset(r["soc_da_collegare"])
    # Prima chi ha qualcosa che non va: backup ko, problemi Intune, CVE gravi; poi chi è visto da meno fonti.
    out.sort(key=lambda r: (not r["backup_ko"], not r["problemi"], not (r["cve"] and r["cve"]["gravi"]), r["fonti"], r["nome"].casefold()))
    return out


def filtra(rows, codice):
    if codice == "nuovi":
        return [r for r in rows if r.get("nuovo")]
    if codice == "da_collegare":
        return [r for r in rows if not r["asset"]]
    if codice == "collegati":
        return [r for r in rows if r["asset"]]
    if codice == "backup_ko":
        return [r for r in rows if r["backup_ko"]]
    if codice == "con_cve":
        return [r for r in rows if r["cve"]]
    if codice == "problemi":
        return [r for r in rows if r["problemi"]]
    if codice == "non_intune":
        return [r for r in rows if not r["intune"]]
    if codice == "senza_edr":
        return [r for r in rows if not r["watchguard"]]
    if codice == "senza_backup":
        return [r for r in rows if not r["backup"]]
    if codice == "sistema_fuori":
        return [r for r in rows if r.get("sistema") and r["sistema"]["fuori"]]
    if codice == "sistema_in_scadenza":
        return [r for r in rows if r.get("sistema") and r["sistema"]["in_scadenza"]]
    return rows


def conteggi(rows):
    return {codice: len(filtra(rows, codice)) for codice, _label in FILTRI}
