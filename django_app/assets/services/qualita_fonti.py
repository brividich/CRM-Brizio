"""Controlli di «Da sistemare» che guardano oltre la scheda dell'asset: fonti (Intune, WatchGuard), rete, assegnazioni
e coerenza dei dati. I controlli sui soli campi della scheda restano in ``qualita.py``.

Ogni controllo è un ``Difetto`` con gli id degli asset (o, per i dispositivi senza asset, le ``voci``). Dove la
correzione è certa il difetto porta la ``correzione`` per asset; la pagina la applica ricalcolando il controllo, mai
con i valori arrivati dal browser. «Va bene così» (``DifettoIgnorato``) toglie un asset da un controllo.
"""
from __future__ import annotations

import ipaddress
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..models import Asset, AssetEndpoint, AssetITDetails, DifettoIgnorato, DispositivoIntune, IndirizzoRete, PeriodicVerification
from .proposte_fonti import GIORNI_WG_REGISTRA, chiavi_nome
from .qualita import Difetto

TIPI_IT = {Asset.TYPE_PC, Asset.TYPE_NOTEBOOK, Asset.TYPE_SERVER, Asset.TYPE_VM}
TIPI_PC = {Asset.TYPE_PC, Asset.TYPE_NOTEBOOK}
# Sigla del tag → tipi ammessi. IT-SRV- non c'è: le schede iLO dei server portano il seriale del server.
SIGLE_TAG = {"IT-PC-": {Asset.TYPE_PC}, "IT-NB-": {Asset.TYPE_NOTEBOOK}, "IT-VM-": {Asset.TYPE_VM, Asset.TYPE_SERVER}}
GIORNI_ATTIVO = 15  # un dismesso visto dalle fonti negli ultimi 15 giorni è ancora acceso
ANNO_MINIMO = 1950
_SERIALI_FINTI = re.compile(r"^(\d)\1+$|^0?123456789?0?$|^(test|prova|xxx+|nd|na)$", re.I)
_SOCIETA = re.compile(r"\b(inc|corp|corporation|co|ltd|srl|spa|gmbh|company)\b")

# Codici: il prefisso dice il gruppo.
F_SERIALE, F_NOME, F_DISMESSO, F_DOPPIO, F_SENZA_ASSET = "fonte-seriale", "fonte-nome", "fonte-dismesso", "fonte-doppio", "fonte-senza-asset"
R_IP, R_MAC, R_REGISTRO, R_VLAN, R_SENZA_IP = "rete-ip", "rete-mac", "rete-registro", "rete-vlan", "rete-senza-ip"
A_CESSATO, A_NON_IN_USO, A_PIU_PC, A_REPARTO = "ass-cessato", "ass-non-in-uso", "ass-piu-pc", "ass-reparto"
C_TAG, C_PIANO, C_SERIALE, C_TECNICI, C_DATE, C_PRODUTTORE = "coe-tag", "coe-piano", "coe-seriale", "coe-tecnici", "coe-date", "coe-produttore"


@dataclass
class Gruppo:
    titolo: str
    difetti: list[Difetto] = field(default_factory=list)

    @property
    def quanti(self) -> int:
        return sum(d.quanti for d in self.difetti)


def _norm(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _stesso_nome(a: str, b: str) -> bool:
    return _norm(a) == _norm(b) or bool(chiavi_nome(a) & chiavi_nome(b)) or _norm(a)[:15] == _norm(b)[:15] != ""


def _persona_scritta(testo: str) -> bool:
    """«Reparto CED», «Novicrom»: non è una persona."""
    t = (testo or "").strip().casefold()
    return bool(t) and not t.startswith("reparto") and t not in {"novicrom", "ced", "magazzino"}


def seriale_finto(seriale: str) -> bool:
    from .intune import seriale_valido

    s = _norm(seriale)
    return not seriale_valido(seriale) or len(s) < 4 or bool(_SERIALI_FINTI.match(s))


def _rete24(ip: str) -> str:
    try:
        return str(ipaddress.ip_network(f"{ip.strip()}/24", strict=False))
    except ValueError:
        return ""


def _nuovo(codice, etichetta, aiuto) -> Difetto:
    return Difetto(codice, etichetta, aiuto)


def _segna(d: Difetto, asset_id: int, nota: str, correzione: dict | None = None) -> None:
    if asset_id in d.note:
        d.note[asset_id] += f" · {nota}"
    else:
        d.ids.append(asset_id)
        d.note[asset_id] = nota
    if correzione and asset_id not in d.correzioni:
        d.correzioni[asset_id] = correzione


def gruppi(qs, ora=None) -> list[Gruppo]:
    """I quattro gruppi di controlli sugli asset visibili (``qs``), tolti quelli messi a «Va bene così»."""
    from security.models import WatchGuardDispositivo
    from security.services.sostituzione_pc import intune_attivo

    ora = ora or timezone.now()
    oggi = timezone.localdate(ora)
    tutti = {a.id: a for a in qs.select_related("asset_category")}
    vivi = {i: a for i, a in tutti.items() if a.status != Asset.STATUS_RETIRED}

    fonti = Gruppo("Confronto con le fonti", [
        _nuovo(F_SERIALE, "Seriale diverso da Intune", "Il seriale scritto non è quello che Intune legge dalla macchina."),
        _nuovo(F_NOME, "Nome diverso dalle fonti", "Intune o WatchGuard chiamano il computer in un altro modo."),
        _nuovo(F_DISMESSO, "Dismesso ma ancora acceso",
               f"Asset dismesso che Intune o WatchGuard hanno visto negli ultimi {GIORNI_ATTIVO} giorni."),
        _nuovo(F_DOPPIO, "Più dispositivi Intune", "Lo stesso asset è collegato a più dispositivi presenti in Intune."),
        _nuovo(F_SENZA_ASSET, "Dispositivi senza asset", "Attivi in Intune o WatchGuard ma non collegati a nessun asset."),
    ])
    rete = Gruppo("Rete", [
        _nuovo(R_IP, "Stesso IP su più asset", "Lo stesso indirizzo IP è scritto su asset diversi."),
        _nuovo(R_MAC, "Stesso MAC su più asset", "Lo stesso MAC è scritto su asset diversi."),
        _nuovo(R_REGISTRO, "IP di un altro asset", "Il registro IP (DHCP/DNS) dà questo indirizzo a un altro asset."),
        _nuovo(R_VLAN, "VLAN diversa dalla rete", "La VLAN non è quella degli altri indirizzi della stessa rete /24."),
        _nuovo(R_SENZA_IP, "PC in uso senza IP", "PC o portatile in uso senza indirizzo IP nei punti rete."),
    ])
    assegnazioni = Gruppo("Assegnazioni", [
        _nuovo(A_CESSATO, "Assegnato a persona cessata", "La persona ha la data di cessazione nell'anagrafica."),
        _nuovo(A_NON_IN_USO, "Fermo ma assegnato", "Dismesso o in magazzino, ma ancora assegnato a qualcuno."),
        _nuovo(A_PIU_PC, "Persona con più PC", "La stessa persona ha più PC o portatili in uso."),
        _nuovo(A_REPARTO, "Reparti diversi", "Il reparto dell'asset non è il reparto dell'assegnazione."),
    ])
    coerenza = Gruppo("Coerenza dei dati", [
        _nuovo(C_TAG, "Tag e tipo diversi", "La sigla del tag (IT-PC-, IT-NB-, IT-VM-) o la famiglia non torna col tipo."),
        _nuovo(C_PIANO, "Piano di manutenzione fuori posto",
               "Piano su un asset dismesso o di una famiglia diversa dagli altri asset del piano."),
        _nuovo(C_SERIALE, "Senza seriale o seriale finto", "PC, portatile o server senza un seriale vero."),
        _nuovo(C_TECNICI, "Dati tecnici mancanti", "PC o portatile senza sistema operativo, RAM o disco."),
        _nuovo(C_DATE, "Date impossibili", "Acquisto nel futuro o troppo vecchio, garanzia o produzione fuori ordine."),
        _nuovo(C_PRODUTTORE, "Produttore scritto diverso", "Lo stesso produttore scritto in più modi."),
    ])
    d = {x.codice: x for g in (fonti, rete, assegnazioni, coerenza) for x in g.difetti}

    _fonti(d, tutti, vivi, ora, intune_attivo, WatchGuardDispositivo)
    _rete(d, tutti, vivi)
    _assegnazioni(d, tutti, vivi, oggi)
    _coerenza(d, tutti, vivi, oggi)

    ignorati = set(DifettoIgnorato.objects.filter(asset_id__in=list(tutti)).values_list("codice", "asset_id"))
    for x in d.values():
        x.ignorati = [i for i in x.ids if (x.codice, i) in ignorati]
        x.ids = [i for i in x.ids if (x.codice, i) not in ignorati]
        x.ignorabile = x.codice != F_SENZA_ASSET
    return [fonti, rete, assegnazioni, coerenza]


def _fonti(d, tutti, vivi, ora, intune_attivo, WatchGuardDispositivo) -> None:
    per_asset = defaultdict(list)
    liberi = []
    for disp in DispositivoIntune.objects.filter(presente=True):
        if disp.asset_id in tutti:
            per_asset[disp.asset_id].append(disp)
        elif disp.asset_id is None and intune_attivo(disp, ora):
            liberi.append(disp)
    for aid, lista in per_asset.items():
        a = tutti[aid]
        attivi = [x for x in lista if intune_attivo(x, ora)]
        if len(lista) > 1:
            _segna(d[F_DOPPIO], aid, "Intune: " + ", ".join(f"{x.nome or '?'} ({x.seriale or 'senza seriale'})" for x in lista))
        if a.status == Asset.STATUS_RETIRED:
            recenti = [x for x in lista if x.ultima_sync and (ora - x.ultima_sync).days < GIORNI_ATTIVO]
            if recenti:
                _segna(d[F_DISMESSO], aid, f"Intune «{recenti[0].nome}» sincronizzato il {recenti[0].ultima_sync:%d/%m}")
            continue
        if len(lista) != 1:
            continue
        x = lista[0]
        from .intune import seriale_valido

        letto = seriale_valido(x.seriale)
        if letto and _norm(letto) != _norm(a.serial_number):
            scritto = (a.serial_number or "").strip() or "vuoto"
            _segna(d[F_SERIALE], aid, f"Scritto {scritto}, Intune legge {letto}",
                   {"azione": "seriale", "valore": letto, "testo": f"Usa {letto}"})
        if attivi and x.nome and not _stesso_nome(a.name, x.nome):
            _segna(d[F_NOME], aid, f"Intune: {x.nome}", {"azione": "nome", "valore": x.nome.upper(), "testo": f"Chiama «{x.nome.upper()}»"})

    for w in WatchGuardDispositivo.objects.filter(presente=True).exclude(hub_asset=None):
        a = tutti.get(w.hub_asset_id)
        if a is None:
            continue
        nome = w.host_display or w.host
        if a.status == Asset.STATUS_RETIRED:
            if w.ultima_connessione and (ora - w.ultima_connessione).days < GIORNI_ATTIVO:
                _segna(d[F_DISMESSO], a.id, f"WatchGuard «{nome}» connesso il {w.ultima_connessione:%d/%m}")
        elif nome and not _stesso_nome(a.name, nome):
            _segna(d[F_NOME], a.id, f"WatchGuard: {nome}")

    # Dispositivi senza asset: se nel registro c'è un asset con lo stesso seriale o lo stesso nome lo si propone.
    per_seriale = defaultdict(list)
    per_chiave = defaultdict(list)
    for a in tutti.values():
        if a.status != Asset.STATUS_RETIRED and _norm(a.serial_number) and not seriale_finto(a.serial_number):
            per_seriale[_norm(a.serial_number)].append(a)
        for k in chiavi_nome(a.name):
            per_chiave[k].append(a)

    def per_nome(nome):
        return list({a.id: a for k in chiavi_nome(nome) for a in per_chiave.get(k, [])}.values())

    collegati = {x.asset_id for x in DispositivoIntune.objects.filter(presente=True).exclude(asset=None)}
    voci = d[F_SENZA_ASSET].voci
    for disp in liberi:
        col_seriale = per_seriale.get(_norm(disp.seriale), []) if _norm(disp.seriale) else []
        col_nome = per_nome(disp.nome)
        voce = {"chiave": f"intune:{disp.pk}", "fonte": "Intune", "nome": disp.nome or disp.seriale,
                "dettaglio": ", ".join(x for x in (f"{disp.produttore} {disp.modello}".strip(),
                                                   f"seriale {disp.seriale or 'non noto'}") if x)}
        ids_s, ids_n = {a.id for a in col_seriale}, {a.id for a in col_nome}
        if len(col_seriale) == 1 and (not col_nome or ids_n == ids_s):
            a, perche = col_seriale[0], "stesso seriale" + (" e nome" if col_nome else "")
        elif not col_seriale and len(col_nome) == 1:
            a, perche = col_nome[0], "stesso nome"
        elif len(col_seriale) > 1 and len(ids_s & ids_n) == 1:
            a, perche = next(x for x in col_seriale if x.id in ids_n), "stesso nome e seriale"
        else:
            a = None
        if a is not None:
            gia = " (ha già un altro dispositivo Intune)" if a.id in collegati else ""
            voce.update(asset_id=a.id, asset_nome=a.name, asset_tag=a.asset_tag, nota=f"Corrisponde a «{a.name}» ({perche}){gia}")
        elif col_seriale or col_nome:
            nomi = ", ".join(sorted({f"«{x.name}»" for x in col_seriale + col_nome}))
            voce["nota"] = f"Seriale e nome portano ad asset diversi ({nomi}): controlla la macchina e correggi l'asset."
        else:
            voce["nota"] = "Nessun asset corrispondente: registralo da «Dalle fonti»."
        voci.append(voce)
    recente = ora - timedelta(days=GIORNI_WG_REGISTRA)
    for w in WatchGuardDispositivo.objects.filter(presente=True, gestito=True, hub_asset=None):
        visto = w.ultima_connessione or w.letto_il
        if visto is None or visto < recente:
            continue
        nome = w.host_display or w.host
        uguali = per_nome(nome)
        nota = _nota_wg(nome, uguali)
        voci.append({"chiave": f"wg:{w.device_id}", "fonte": "WatchGuard", "nome": nome,
                     "dettaglio": f"{w.sistema or 'sistema non noto'}, visto il {visto:%d/%m/%Y}", "nota": nota})
    voci.sort(key=lambda v: (v["fonte"], v["nome"].casefold()))


def _nota_wg(nome: str, uguali: list) -> str:
    """WatchGuard si collega da solo per nome a ogni lettura (``software_inventory._link_assets``), mai a un dismesso."""
    if len(uguali) != 1:
        return "Nessun asset con questo nome: registralo da «Dalle fonti»." if not uguali else \
            "Più asset con questo nome: tienine uno solo (vedi «Possibili doppioni»)."
    a = uguali[0]
    if a.status == Asset.STATUS_RETIRED:
        return f"«{a.name}» è dismesso e WatchGuard non collega i dismessi: se la macchina è accesa, cambia lo stato."
    if a.name.upper() != nome.upper():
        return f"Simile a «{a.name}»: se è lo stesso computer, dai all'asset il nome «{nome.upper()}»."
    return f"È «{a.name}»: si ricollega da solo alla prossima lettura di WatchGuard."


def _rete(d, tutti, vivi) -> None:
    punti = [e for e in AssetEndpoint.objects.filter(asset_id__in=list(vivi)) if (e.ip or "").strip() or (e.mac or "").strip()]
    per_ip, per_mac, vlan_rete = defaultdict(set), defaultdict(set), defaultdict(Counter)
    for e in punti:
        ip = (e.ip or "").strip()
        if ip:
            per_ip[ip].add(e.asset_id)
            if e.vlan and _rete24(ip):
                vlan_rete[_rete24(ip)][e.vlan] += 1
        mac = _norm(e.mac)
        if len(mac) == 12:
            per_mac[mac].add(e.asset_id)
    for codice, mappa, cosa in ((R_IP, per_ip, "IP"), (R_MAC, per_mac, "MAC")):
        for valore, ids in mappa.items():
            if len(ids) < 2:
                continue
            for i in ids:
                altri = ", ".join(sorted(vivi[j].name for j in ids if j != i))
                _segna(d[codice], i, f"{cosa} {valore} anche su: {altri}")
    for e in punti:
        ip = (e.ip or "").strip()
        conta = vlan_rete.get(_rete24(ip)) if ip else None
        if not conta or not e.vlan:
            continue
        attesa, n = conta.most_common(1)[0]
        if e.vlan != attesa and n >= 3 and n >= 2 * conta[e.vlan]:
            _segna(d[R_VLAN], e.asset_id, f"{ip} in VLAN {e.vlan}: la rete {_rete24(ip)} è VLAN {attesa}")
    registro = dict(IndirizzoRete.objects.exclude(asset=None).values_list("ip", "asset_id"))
    for e in punti:
        ip = (e.ip or "").strip()
        altro = registro.get(ip)
        if ip and altro and altro != e.asset_id:
            nome = tutti[altro].name if altro in tutti else f"#{altro}"
            _segna(d[R_REGISTRO], e.asset_id, f"Il registro dà {ip} a «{nome}»")
    con_ip = {e.asset_id for e in punti if (e.ip or "").strip()}
    for a in vivi.values():
        if a.asset_type in TIPI_PC and a.status == Asset.STATUS_IN_USE and a.id not in con_ip:
            _segna(d[R_SENZA_IP], a.id, "Nessun IP nei punti rete")


def _assegnazioni(d, tutti, vivi, oggi) -> None:
    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_models import AnagraficaDipendente

    # assigned_legacy_user_id è l'utente del portale; la persona è l'anagrafica con quell'utente.
    uid = {a.assigned_legacy_user_id for a in vivi.values() if a.assigned_legacy_user_id}
    persona_di = dict(AnagraficaDipendente.objects.filter(utente_id__in=uid).values_list("utente_id", "id")) if uid else {}
    cessati = dict(DipendenteAnagraficaAziendale.objects.filter(
        legacy_anagrafica_id__in=list(persona_di.values()), data_cessazione__lte=oggi).values_list("legacy_anagrafica_id", "data_cessazione"))
    pc_di = defaultdict(list)
    for a in tutti.values():
        persona = (a.assignment_to or "").strip()
        if a.status in (Asset.STATUS_RETIRED, Asset.STATUS_IN_STOCK) and (a.assigned_legacy_user_id or _persona_scritta(persona)):
            _segna(d[A_NON_IN_USO], a.id, f"{a.get_status_display()}, assegnato a {persona or 'un utente'}",
                   {"azione": "libera", "valore": "", "testo": "Togli l'assegnatario"})
        if a.status == Asset.STATUS_RETIRED:
            continue
        pid = persona_di.get(a.assigned_legacy_user_id)
        if pid in cessati:
            _segna(d[A_CESSATO], a.id, f"{persona or 'Assegnatario'} cessato il {cessati[pid]:%d/%m/%Y}")
        if a.asset_type in TIPI_PC and a.status == Asset.STATUS_IN_USE and (a.assigned_legacy_user_id or _persona_scritta(persona)):
            pc_di[a.assigned_legacy_user_id or persona.casefold()].append(a)
        r, ar = (a.reparto or "").strip(), (a.assignment_reparto or "").strip()
        if r and ar and r.casefold() != ar.casefold():
            _segna(d[A_REPARTO], a.id, f"Reparto {r}, assegnazione {ar}")
    for lista in pc_di.values():
        if len(lista) > 1:
            for a in lista:
                altri = ", ".join(sorted(x.name for x in lista if x.id != a.id))
                _segna(d[A_PIU_PC], a.id, f"{a.assignment_to}: anche {altri}")


def _coerenza(d, tutti, vivi, oggi) -> None:
    for a in vivi.values():
        for sigla, ammessi in SIGLE_TAG.items():
            if a.asset_tag.upper().startswith(sigla) and a.asset_type not in ammessi:
                giusto = sorted(ammessi)[0] if len(ammessi) == 1 else Asset.TYPE_VM
                etichetta = dict(Asset.TYPE_CHOICES)[giusto]
                _segna(d[C_TAG], a.id, f"Tag {sigla}… ma tipo «{a.get_asset_type_display()}»",
                       {"azione": "tipo", "valore": giusto, "testo": f"Metti tipo {etichetta}"})
        if a.asset_type in TIPI_IT and not a.asset_tag.upper().startswith("IT-"):
            famiglia = a.asset_category.label if a.asset_category_id else "nessuna"
            base = a.asset_category.base_asset_type if a.asset_category_id else ""
            corr = None
            if base and base not in TIPI_IT:
                etichetta = dict(Asset.TYPE_CHOICES).get(base, base)
                corr = {"azione": "tipo", "valore": base, "testo": f"Metti tipo {etichetta}"}
            _segna(d[C_TAG], a.id, f"Tipo informatico «{a.get_asset_type_display()}» su un asset non IT (categoria {famiglia})", corr)
        virtuale = a.asset_type == Asset.TYPE_VM or a.asset_tag.upper().startswith("IT-VM-")  # una VM non ha seriale
        if a.asset_type in TIPI_IT and not virtuale and seriale_finto(a.serial_number):
            _segna(d[C_SERIALE], a.id, f"Seriale «{a.serial_number}» non valido" if (a.serial_number or "").strip() else "Senza seriale")
        if a.purchase_date and a.purchase_date > oggi:
            _segna(d[C_DATE], a.id, f"Acquisto nel futuro ({a.purchase_date:%d/%m/%Y})")
        if a.purchase_date and a.purchase_date.year < ANNO_MINIMO:
            _segna(d[C_DATE], a.id, f"Acquisto nel {a.purchase_date.year}")
        if a.purchase_date and a.warranty_end and a.warranty_end < a.purchase_date:
            _segna(d[C_DATE], a.id, "Garanzia finita prima dell'acquisto")
        if a.purchase_date and a.production_date and a.production_date > a.purchase_date:
            _segna(d[C_DATE], a.id, "Prodotto dopo l'acquisto")

    dettagli = {x.asset_id: x for x in AssetITDetails.objects.filter(asset_id__in=list(vivi))}
    for a in vivi.values():
        if a.asset_type not in TIPI_PC:
            continue
        x = dettagli.get(a.id)
        manca = [nome for campo, nome in (("os", "sistema operativo"), ("ram", "RAM"), ("disco", "disco"))
                 if not (getattr(x, campo, "") or "").strip()]
        if manca:
            _segna(d[C_TECNICI], a.id, "Manca: " + ", ".join(manca))

    for piano in PeriodicVerification.objects.filter(is_active=True).prefetch_related("assets"):
        membri = [a for a in piano.assets.all() if a.id in tutti]
        famiglie = Counter(_famiglia(a) for a in membri if a.status != Asset.STATUS_RETIRED)
        for a in membri:
            corr = {"azione": "piano", "valore": str(piano.pk), "testo": f"Togli da «{piano.name}»"}
            if a.status == Asset.STATUS_RETIRED:
                _segna(d[C_PIANO], a.id, f"«{piano.name}» su un asset dismesso", corr)
            elif len(famiglie) > 1 and _fuori_famiglia(_famiglia(a), famiglie):
                altri = ", ".join(sorted(f for f in famiglie if f != _famiglia(a)))
                _segna(d[C_PIANO], a.id, f"«{piano.name}» è un piano di {altri}", corr)

    gruppi_prod = defaultdict(Counter)
    for a in vivi.values():
        v = (a.manufacturer or "").strip()
        if v:
            gruppi_prod[_chiave_produttore(v)][v] += 1
    for conta in gruppi_prod.values():
        if len(conta) < 2:
            continue
        giusto = conta.most_common(1)[0][0]
        for a in vivi.values():
            v = (a.manufacturer or "").strip()
            if v and v != giusto and v in conta:
                _segna(d[C_PRODUTTORE], a.id, f"«{v}», di solito «{giusto}» ({conta[giusto]} asset)",
                       {"azione": "produttore", "valore": giusto, "testo": f"«{v}» → «{giusto}» su tutti ({conta[v]})"})


def _famiglia(a) -> str:
    """Famiglia per i piani di manutenzione: informatica o il tipo dell'asset."""
    if a.asset_tag.upper().startswith("IT-") or a.asset_type in TIPI_IT:
        return "informatica"
    return a.get_asset_type_display().lower()


def _fuori_famiglia(fam: str, famiglie: Counter) -> bool:
    """Si segnala la famiglia minore; a parità, quella informatica (un PC non sta nei piani delle macchine)."""
    top = max(famiglie.values())
    if famiglie[fam] < top:
        return True
    return famiglie[fam] == top and fam == "informatica" and len([f for f, n in famiglie.items() if n == top]) > 1


def _chiave_produttore(v: str) -> str:
    t = _SOCIETA.sub(" ", v.casefold().replace("hewlett-packard", "hp").replace("hewlett packard", "hp"))
    return re.sub(r"[^a-z0-9]", "", t)


# ── Correzioni ───────────────────────────────────────────────────────────────

def trova(qs, codice: str) -> Difetto | None:
    return next((x for g in gruppi(qs) for x in g.difetti if x.codice == codice), None)


@transaction.atomic
def correggi(qs, codice: str, asset_id: int, utente=None) -> str:
    """Applica la correzione proposta dal controllo ``codice`` per quell'asset. Ritorna il messaggio, vuoto se non c'è."""
    from . import storico_asset
    from ..models import AssetFieldHistory

    difetto = trova(qs, codice)
    corr = difetto.correzioni.get(asset_id) if difetto and asset_id in difetto.ids else None
    if not corr:
        return ""
    asset = qs.get(pk=asset_id)
    azione, valore = corr["azione"], corr["valore"]
    ids = [asset.id]
    if azione == "produttore":
        ids = list(qs.filter(manufacturer=asset.manufacturer).values_list("id", flat=True))
    with storico_asset.traccia(ids, fonte=AssetFieldHistory.FONTE_BULK, utente=utente,
                               dettaglio=f"Da sistemare: {difetto.etichetta}"):
        if azione == "seriale":
            Asset.objects.filter(pk=asset.pk).update(serial_number=valore, updated_at=timezone.now())
        elif azione == "nome":
            Asset.objects.filter(pk=asset.pk).update(name=valore, updated_at=timezone.now())
        elif azione == "tipo":
            Asset.objects.filter(pk=asset.pk).update(asset_type=valore, updated_at=timezone.now())
        elif azione == "libera":
            Asset.objects.filter(pk=asset.pk).update(assignment_to="", assigned_legacy_user_id=None, updated_at=timezone.now())
        elif azione == "produttore":
            Asset.objects.filter(pk__in=ids).update(manufacturer=valore, updated_at=timezone.now())
        elif azione == "piano":
            PeriodicVerification.objects.get(pk=int(valore)).assets.remove(asset)
        else:
            return ""
    return f"«{asset.name}»: {corr['testo'][0].lower()}{corr['testo'][1:]}."


def collega_intune(qs, chiave: str, utente=None) -> str:
    """Collega il dispositivo Intune senza asset all'asset che gli corrisponde (stesso seriale o stesso nome)."""
    difetto = trova(qs, F_SENZA_ASSET)
    voce = next((v for v in (difetto.voci if difetto else []) if v["chiave"] == chiave and v.get("asset_id")), None)
    if voce is None or not chiave.startswith("intune:"):
        return ""
    fatti = DispositivoIntune.objects.filter(pk=int(chiave.split(":", 1)[1]), asset__isnull=True).update(asset_id=voce["asset_id"])
    return f"«{voce['nome']}» di Intune collegato a «{voce['asset_nome']}»." if fatti else ""


def ignora(qs, codice: str, asset_id: int, utente=None) -> bool:
    if not qs.filter(pk=asset_id).exists():
        return False
    DifettoIgnorato.objects.get_or_create(codice=codice[:40], asset_id=asset_id,
                                          defaults={"creato_da": getattr(utente, "username", "")[:150]})
    return True


def segnala_di_nuovo(qs, codice: str, asset_id: int) -> bool:
    return bool(DifettoIgnorato.objects.filter(codice=codice, asset_id=asset_id, asset__in=qs).delete()[0])


def codici() -> set[str]:
    return {F_SERIALE, F_NOME, F_DISMESSO, F_DOPPIO, F_SENZA_ASSET, R_IP, R_MAC, R_REGISTRO, R_VLAN, R_SENZA_IP,
            A_CESSATO, A_NON_IN_USO, A_PIU_PC, A_REPARTO, C_TAG, C_PIANO, C_SERIALE, C_TECNICI, C_DATE, C_PRODUTTORE}
