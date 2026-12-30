"""Filtri degli Archivi del Registro accessi: un solo posto che trasforma i filtri della pagina in un elenco.

La pagina Archivi, i suoi export (CSV, Excel, PDF), i riquadri della Panoramica e i report usano
:func:`filtri_da` + :func:`elenco`: un numero mostrato porta sempre all'elenco che mostra esattamente
quelle righe, e un file scaricato contiene le stesse righe della pagina, con i filtri scritti in testa.

La ricerca (``q``) è una casella sola: se individua una persona, un PC o un indirizzo IP apre la sua
giornata (ex «Persona o PC»), altrimenti cerca il testo in account, sistemi, IP e descrizioni.
"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from . import regole, schede, sezioni

PERIODI = (("1", "Ultime 24 ore"), ("7", "7 giorni"), ("30", "30 giorni"), ("90", "90 giorni"), ("365", "Un anno"))
FILTRI_RAPIDI = (
    ("", "Tutti"),
    ("ads", "Solo amministratori"),
    ("fuori", "Fuori orario"),
    ("critici", "Critici"),
    ("importanti", "Da guardare"),
)
ESITI = (("", "Tutti"), ("ok", "Riusciti"), ("ko", "Non riusciti"))
# Link vecchi (?vista=falliti, ?vista=modifiche): ora sono sezioni.
VISTE_DIVENTATE_SEZIONI = {"falliti": "falliti", "modifiche": "account"}
LIMITE_EXPORT = 20000  # righe massime in un file scaricato (scritto in testa al file)
LIMITE_PDF = 2000  # il PDF è per leggere: oltre, Excel o CSV
TIPI_CHI = {"account": "Persona", "pc": "PC", "ip": "Indirizzo IP"}
# «Da guardare»: critici e da guardare, o amministratori fuori orario. Lo usano la Panoramica e gli Archivi.
Q_IMPORTANTI = Q(gravita__in=("high", "warning")) | Q(privilegiato=True, fuori_orario=True)


@dataclass
class Filtri:
    giorni: str = "1"
    sezione: str = ""
    vista: str = ""
    categoria: str = ""
    fonte: str = ""
    esito: str = ""
    account: str = ""  # gli account scritti in chiaro, separati da virgola (per la pagina e i file)
    accounts: list = field(default_factory=list)  # ?account= ripetibile: gli account di una stessa persona
    host: str = ""
    chi: str = ""  # persona, PC o IP individuati dalla ricerca (o dal vecchio ?chi=)
    testo: str = ""  # ricerca libera, quando la casella non individua nessuno
    silenziati: bool = False
    tipo_chi: str = ""  # account | pc | ip
    # ?esatto=1: account e sistema esattamente come scritti, anche vuoti (le righe di «Da guardare»)
    esatto: bool = False
    extra: dict = field(default_factory=dict)
    # ?giorni=date&dal=&al=: due date a scelta, comprese (``giorni`` resta "date")
    dal: date | None = None
    al: date | None = None
    # &dalle=&alle=: ora d'inizio (del giorno «dal») e di fine (del giorno «al», compresa); vuote = giorni interi
    dalle: time | None = None
    alle: time | None = None

    @property
    def periodo_testo(self) -> str:
        if self.giorni == "date":
            dalle = f" ore {self.dalle:%H:%M}" if self.dalle else ""
            alle = f" ore {self.alle:%H:%M}" if self.alle else ""
            return f"dal {self.dal:%d/%m/%Y}{dalle} al {self.al:%d/%m/%Y}{alle}"
        return dict(PERIODI)[self.giorni].lower()

    def parametri_periodo(self) -> dict:
        if self.giorni == "date":
            ore = {k: v.isoformat() for k, v in (("dalle", self.dalle), ("alle", self.alle)) if v}
            return {"giorni": "date", "dal": self.dal.isoformat(), "al": self.al.isoformat(), **ore}
        return {"giorni": self.giorni}

    def nel_periodo(self, qs):
        if self.giorni == "date":
            inizio = timezone.make_aware(datetime.combine(self.dal, self.dalle or time.min))
            if self.alle:
                fine = timezone.make_aware(datetime.combine(self.al, self.alle)) + timedelta(seconds=1)
            else:
                fine = timezone.make_aware(datetime.combine(self.al + timedelta(days=1), time.min))
            return qs.filter(quando__gte=inizio, quando__lt=fine)
        return qs.filter(quando__gte=timezone.now() - timedelta(days=int(self.giorni)))

    def parametri(self) -> dict:
        """I filtri come parametri dell'indirizzo della pagina Archivi (per i link e per i test)."""
        p = self.parametri_periodo()
        for k in ("sezione", "vista", "categoria", "fonte", "esito", "host"):
            if getattr(self, k):
                p[k] = getattr(self, k)
        if self.accounts:
            p["account"] = self.accounts[0] if len(self.accounts) == 1 else list(self.accounts)
        if self.chi or self.testo:
            p["q"] = self.chi or self.testo
        if self.silenziati:
            p["silenziati"] = "1"
        if self.esatto:
            p["esatto"] = "1"
            p["account"] = self.accounts[0] if self.accounts else ""
            p["host"] = self.host
        return p


def tipo_ricerca(q: str) -> str:
    """«ip», «pc» (un sistema visto negli eventi o tra i PC del dominio), «account» (visto negli eventi o in AD)
    oppure «» se la casella contiene un testo qualsiasi."""
    from .models import AccountAD, EventoRegistro, Postazione

    q = (q or "").strip()
    if not q:
        return ""
    try:
        ipaddress.ip_address(q)
        return "ip"
    except ValueError:
        pass
    if " " in q:
        return ""
    if EventoRegistro.objects.filter(Q(host__iexact=q) | Q(host__istartswith=q + ".")).exists() \
            or Postazione.objects.filter(nome__iexact=q).exists():
        return "pc"
    nome = nome_account(q)
    if nome and (EventoRegistro.objects.filter(Q(account__iexact=nome) | Q(account__iendswith="\\" + nome)).exists()
                 or AccountAD.objects.filter(sam__iexact=nome).exists()):
        return "account"
    return ""


def nome_account(q: str) -> str:
    return q.split("\\")[-1].split("@")[0].strip()


def condizione_chi(q: str, tipo: str | None = None):
    """(tipo, nome, Q) degli eventi di una persona, un PC o un IP. Un nome mai visto vale come account."""
    tipo = tipo or tipo_ricerca(q) or "account"
    nome = nome_account(q)
    if tipo == "account":
        cond = Q(account__iexact=nome) | Q(account__iendswith="\\" + nome) | Q(account_target__iexact=nome)
    elif tipo == "pc":
        cond = Q(host__iexact=q) | Q(host__istartswith=q + ".") | Q(ip_origine__iexact=q)
    else:
        cond = Q(ip_origine=q) | Q(host=q)
    return tipo, nome, cond


def data_da(valore) -> date | None:
    try:
        return date.fromisoformat(str(valore or "").strip()[:10])
    except ValueError:
        return None


def ora_da(valore) -> time | None:
    try:
        return time.fromisoformat(str(valore or "").strip()[:8]).replace(tzinfo=None)
    except ValueError:
        return None


def filtri_da(get) -> Filtri:
    """I filtri dalla querystring (``request.GET`` o un dict), validati."""
    f = Filtri()
    giorni = get.get("giorni") or ""
    vista = get.get("vista", "") or ""
    sezione = get.get("sezione", "") or ""
    if vista in VISTE_DIVENTATE_SEZIONI:
        sezione, vista = VISTE_DIVENTATE_SEZIONI[vista], ""
    f.sezione = sezioni.codice(sezione)
    f.vista = vista if vista in dict(FILTRI_RAPIDI) else ""
    categoria = get.get("categoria", "") or ""
    f.categoria = categoria if categoria in regole.CATEGORIE and categoria not in regole.CATEGORIE_RISERVATE else ""
    fonte = get.get("fonte", "") or ""
    f.fonte = fonte if fonte.isdigit() else ""
    esito = get.get("esito", "") or ""
    f.esito = esito if esito in ("ok", "ko") else ""
    if hasattr(get, "getlist"):
        valori = get.getlist("account")
    else:
        valori = get.get("account") or []
        valori = [valori] if isinstance(valori, str) else list(valori)
    f.accounts = [a for a in dict.fromkeys(str(x or "").strip()[:150] for x in valori[:20]) if a]
    f.account = ", ".join(f.accounts)
    f.host = (get.get("host") or "").strip()[:255]
    f.silenziati = get.get("silenziati") == "1"
    f.esatto = get.get("esatto") == "1"
    if f.esatto:
        f.accounts = f.accounts[:1]
        f.account = ", ".join(f.accounts)
    chi = (get.get("chi") or "").strip()[:150]
    q = (get.get("q") or "").strip()[:150]
    if chi:
        f.chi, f.tipo_chi = chi, tipo_ricerca(chi) or "account"
    elif q:
        tipo = tipo_ricerca(q)
        if tipo:
            f.chi, f.tipo_chi = q, tipo
        else:
            f.testo = q
    # Chi cerca una persona o un PC guarda di solito la settimana: è il periodo di partenza.
    f.giorni = giorni if giorni in dict(PERIODI) else ("7" if f.chi else "1")
    dal, al = data_da(get.get("dal")), data_da(get.get("al"))
    if giorni == "date" and (dal or al):
        dal, al = dal or al, al or timezone.localdate()
        f.giorni, f.dal, f.al = "date", min(dal, al), max(dal, al)
        f.dalle, f.alle = ora_da(get.get("dalle")), ora_da(get.get("alle"))
    return f


def periodo(f: Filtri):
    """Il catalogo del periodo, senza file/stampe/USB (solo nelle indagini). Silenziati esclusi se non richiesti."""
    from . import silenzi
    from .models import EventoRegistro

    base = f.nel_periodo(EventoRegistro.objects.exclude(categoria__in=regole.CATEGORIE_RISERVATE))
    regole_s = silenzi.regole_in_vigore()
    if f.silenziati:
        return base, base, regole_s
    return base, silenzi.escludi(base, regole_s), regole_s


def applica(qs, f: Filtri, *, con_sezione: bool = True):
    """Tutti i filtri tranne il periodo (già nel queryset)."""
    if con_sezione:
        qs = sezioni.filtra(qs, f.sezione)
    if f.vista == "ads":
        qs = qs.filter(privilegiato=True)
    elif f.vista == "fuori":
        qs = qs.filter(fuori_orario=True, categoria__in=("accesso", "accesso_privilegiato"))
    elif f.vista == "critici":
        qs = qs.filter(gravita="high")
    elif f.vista == "importanti":
        qs = qs.filter(Q_IMPORTANTI)
    if f.categoria:
        qs = qs.filter(categoria=f.categoria)
    if f.fonte:
        qs = qs.filter(fonte_id=int(f.fonte))
    if f.esito:
        qs = qs.filter(esito=f.esito)
    # Stesse condizioni dei riquadri delle schede PC e persona (registro_log/schede.py):
    # l'account vale anche come DOMINIO\nome, il sistema anche col nome completo NOME.dominio.
    if f.esatto:
        qs = qs.filter(account=f.accounts[0] if f.accounts else "", host=f.host)
    else:
        if f.accounts:
            qs = qs.filter(schede.condizione_account(f.accounts))
        if f.host:
            qs = qs.filter(schede.condizione_host(f.host))
    if f.chi:
        qs = qs.filter(condizione_chi(f.chi, f.tipo_chi)[2])
    if f.testo:
        t = f.testo
        qs = qs.filter(Q(account__icontains=t) | Q(host__icontains=t) | Q(ip_origine__icontains=t)
                       | Q(descrizione__icontains=t) | Q(account_target__icontains=t))
    return qs


def elenco(f: Filtri):
    """Le voci del catalogo che la pagina Archivi mostra con questi filtri."""
    _base, per, _regole = periodo(f)
    return applica(per, f)


def conta(parametri: dict) -> int:
    """Quante righe mostra la pagina Archivi con questi parametri (riquadri della Panoramica)."""
    return elenco(filtri_da(parametri)).count()


def descrizione(f: Filtri, *, righe: int | None = None, limite: int | None = None) -> str:
    """I filtri in chiaro, per la testa dei file scaricati e per la pagina."""
    from .models import FonteLog

    parti = [f"Periodo: {f.periodo_testo}"]
    if f.sezione:
        parti.append(f"Archivio: {regole.SEZIONI[f.sezione][0]}")
    if f.vista:
        parti.append(f"Mostra: {dict(FILTRI_RAPIDI)[f.vista].lower()}")
    if f.categoria:
        parti.append(f"Tipo di evento: {regole.CATEGORIE[f.categoria][0]}")
    if f.fonte:
        nome = FonteLog.objects.filter(pk=int(f.fonte)).values_list("nome", flat=True).first() or f.fonte
        parti.append(f"Fonte: {nome}")
    if f.esito:
        parti.append(f"Esito: {dict(ESITI)[f.esito].lower()}")
    if f.chi:
        parti.append(f"{TIPI_CHI.get(f.tipo_chi, 'Persona')}: {f.chi}")
    if f.testo:
        parti.append(f"Testo cercato: {f.testo}")
    if f.esatto:
        parti.append(f"Account esatto: {f.account or 'nessuno'}")
        parti.append(f"Sistema esatto: {f.host or 'nessuno'}")
    else:
        if f.account:
            parti.append(f"Account: {f.account}")
        if f.host:
            parti.append(f"Sistema: {f.host}")
    parti.append("silenziati compresi" if f.silenziati else "senza gli eventi silenziati")
    parti.append("senza file, stampe e USB (solo nelle indagini)")
    if righe is not None:
        testo = f"{righe} righe"
        if limite and righe >= limite:
            testo += f" (prime {limite})"
        parti.append(testo)
    return " · ".join(parti)


COLONNE_EXPORT = ["Quando", "Cosa", "Esito", "Account", "Su", "Da", "Sistema", "Fonte", "Evento", "Giorno archivio",
                  "Flusso", "Riga"]


def righe_export(qs, limite: int = LIMITE_EXPORT) -> list[list]:
    righe = []
    for e in qs.order_by("-quando", "-id")[:limite]:
        righe.append([timezone.localtime(e.quando).strftime("%d/%m/%Y %H:%M:%S"), e.descrizione,
                      {"ok": "riuscito", "ko": "non riuscito"}.get(e.esito, e.esito), e.account, e.account_target,
                      e.ip_origine, e.host, e.fonte_nome, e.event_id or "", e.archivio_giorno or "", e.flusso,
                      e.archivio_riga or ""])
    return righe
