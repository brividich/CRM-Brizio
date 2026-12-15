"""Registro identità: di chi è ogni account (``IdentitaAccount``).

Una persona o una ditta compare nei sistemi con nomi diversi: l'account di Active Directory, quello di
Microsoft 365, l'utente della VPN, l'account del portale, il badge delle presenze. Questa lettura li
raccoglie in una tabella sola e propone il titolare:

- **dipendente** (id dell'anagrafica): stesse chiavi del riesame degli accessi (``core.account_m365``:
  email aziendale o di notifica, login AD), oppure l'abbinamento già fatto dal SOC sull'account;
- **fornitore** (e suo tecnico): email del tecnico registrato nella scheda della ditta, oppure dominio
  email della ditta (campo «Domini email» del fornitore);
- **servizio**: account classificati come servizio o casella condivisa in AD o Microsoft 365.

Esiti: ``abbinato`` (chiave certa), ``proposto`` (indizio da confermare), ``conflitto`` (più titolari
possibili: nessuna scelta silenziosa), ``senza_titolare``. Le righe confermate a mano non si toccano più.
Una conferma su un account AD o Microsoft 365 viene riportata anche sull'account (``AccountAD`` /
``UtenteM365``), così le altre pagine del SOC vedono lo stesso titolare.

I controlli (``controlli``) leggono solo questa tabella: ex dipendenti che usano ancora VPN, portale o
badge, utenti VPN senza titolare, accessi di fornitori senza contratto valido. Gli alert nascono da
``segnala`` se acceso in Impostazioni › Avvisi e automatismi › Registro identità.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

VPN_GIORNI_LETTI = 365
BADGE_GIORNI_LETTI = 120
EVENT_TYPE = "identita_controllo"
SOURCE_NAME = "Registro identità"


# --- Chiavi ---------------------------------------------------------------------------------------

def norm_account(valore) -> str:
    """Nome account confrontabile: minuscolo, senza «DOMINIO\\» davanti e senza spazi."""
    v = str(valore or "").strip().lower()
    if "\\" in v:
        v = v.rsplit("\\", 1)[1]
    return "".join(v.split())


def _dominio(valore: str) -> str:
    v = norm_account(valore)
    if "#ext#" in v:  # ospite di Entra: mario_ditta.it#EXT#@tenant.onmicrosoft.com
        prima = v.split("#ext#", 1)[0]
        return prima.rsplit("_", 1)[1] if "_" in prima else ""
    return v.rsplit("@", 1)[1] if "@" in v else ""


def _nome_ditta(v) -> str:
    v = re.sub(r"[^a-z0-9 ]", " ", str(v or "").lower())
    parole = [p for p in v.split() if p not in {"srl", "spa", "snc", "sas", "srls", "s", "r", "l", "p", "a"}]
    return " ".join(parole)


# --- Indici dei titolari --------------------------------------------------------------------------

class Indici:
    """Persone e fornitori con le chiavi di confronto; le chiavi condivise da più titolari sono ambigue."""

    def __init__(self):
        from anagrafica.models import DipendenteAnagraficaAziendale, Fornitore
        from core import account_m365
        from fornitori.models import TecnicoFornitore

        self.persone: dict[int, dict] = {}
        self.per_chiave: dict[str, set[int]] = defaultdict(set)
        for p in account_m365.persone_per_confronto():
            self.persone[p["id"]] = p
            for k in p["chiavi"]:
                self.per_chiave[k].add(p["id"])
        self.cessazioni = {
            a["legacy_anagrafica_id"]: a["data_cessazione"]
            for a in DipendenteAnagraficaAziendale.objects.exclude(data_cessazione=None).values("legacy_anagrafica_id", "data_cessazione")
        }
        self.fornitori = {f.pk: f for f in Fornitore.objects.all()}
        self.per_dominio: dict[str, set[int]] = defaultdict(set)
        self.per_ditta: dict[str, set[int]] = defaultdict(set)
        for f in self.fornitori.values():
            for d in f.domini_lista:
                self.per_dominio[d].add(f.pk)
            nome = _nome_ditta(f.ragione_sociale)
            if len(nome) >= 4:
                self.per_ditta[nome].add(f.pk)
        self.tecnici: dict[str, list] = defaultdict(list)
        for t in TecnicoFornitore.objects.filter(attivo=True).exclude(email="").select_related("fornitore"):
            self.tecnici[t.email.strip().lower()].append(t)
        # Nomi per le proposte: «mario.rossi», «rossi.mario», «mrossi», «rossim» → persona (solo proposta).
        from core.legacy_models import AnagraficaDipendente

        self.per_nome: dict[str, set[int]] = defaultdict(set)
        for pid, nome, cognome in AnagraficaDipendente.objects.values_list("id", "nome", "cognome"):
            no, co = _lettere(nome), _lettere(cognome)
            if len(no) < 2 or len(co) < 2:
                continue
            for k in (no + co, co + no, no[0] + co, co + no[0]):
                if len(k) >= 5:
                    self.per_nome[k].add(pid)
        self.tecnici_per_nome: dict[str, list] = defaultdict(list)
        for t in TecnicoFornitore.objects.filter(attivo=True).select_related("fornitore"):
            parole = [_lettere(x) for x in (t.nome or "").split() if _lettere(x)]
            if len(parole) >= 2:
                for k in (parole[0] + parole[-1], parole[-1] + parole[0]):
                    self.tecnici_per_nome[k].append(t)
        self.ditta_token: dict[str, set[int]] = defaultdict(set)
        for f in self.fornitori.values():
            if not f.is_active:
                continue
            for t in _nome_ditta(f.ragione_sociale).split():
                if len(t) >= 5 and t not in PAROLE_DITTA_GENERICHE:
                    self.ditta_token[t].add(f.pk)

    def nome_persona(self, pid) -> str:
        p = self.persone.get(pid)
        return p["nome"] if p else ""

    def persone_da(self, valori) -> set[int]:
        """Persone che corrispondono a uno dei valori (email intere o login prima della @)."""
        out: set[int] = set()
        for v in valori:
            v = norm_account(v)
            if not v:
                continue
            if "@" in v:
                out |= self.per_chiave.get(v, set())
                out |= self.per_chiave.get(f"login:{v.split('@', 1)[0]}", set())
            else:
                out |= self.per_chiave.get(f"login:{v}", set())
        return out

    def tecnico_da(self, valori):
        for v in valori:
            trovati = self.tecnici.get(norm_account(v), [])
            if len(trovati) == 1:
                return trovati[0]
        return None

    def fornitori_da_dominio(self, valori) -> set[int]:
        out: set[int] = set()
        for v in valori:
            d = _dominio(v)
            if d:
                out |= self.per_dominio.get(d, set())
        return out


# --- Esiti ----------------------------------------------------------------------------------------

def _esito(stato, titolare="", *, anagrafica_id=None, nome="", fornitore_id=None, tecnico_id=None, motivo="", candidati=None):
    return {"stato": stato, "titolare": titolare, "anagrafica_id": anagrafica_id, "anagrafica_nome": nome,
            "fornitore_id": fornitore_id, "tecnico_id": tecnico_id, "motivo": motivo[:255], "candidati": candidati or []}


def _senza(motivo=""):
    from security.models import IdentitaAccount as I

    return _esito(I.STATO_SENZA, motivo=motivo)


def _da_persone(ids: set[int], idx: Indici, motivo: str, *, certo=True):
    from security.models import IdentitaAccount as I

    if len(ids) == 1:
        pid = next(iter(ids))
        return _esito(I.STATO_ABBINATO if certo else I.STATO_PROPOSTO, I.TITOLARE_PERSONA, anagrafica_id=pid,
                      nome=idx.nome_persona(pid), motivo=motivo)
    if len(ids) > 1:
        cand = sorted(({"anagrafica_id": i, "nome": idx.nome_persona(i)} for i in ids), key=lambda c: c["nome"].casefold())
        return _esito(I.STATO_CONFLITTO, motivo=f"{motivo}: corrisponde a {len(ids)} persone", candidati=cand)
    return None


def _da_fornitore(valori, idx: Indici, *, azienda=""):
    """Tecnico registrato (email esatta), poi dominio della ditta, poi nome dell'azienda (solo proposta)."""
    from security.models import IdentitaAccount as I

    tecnico = idx.tecnico_da(valori)
    if tecnico is not None:
        return _esito(I.STATO_ABBINATO, I.TITOLARE_FORNITORE, fornitore_id=tecnico.fornitore_id, tecnico_id=tecnico.pk,
                      motivo=f"email del tecnico {tecnico.nome} registrato nella scheda della ditta")
    ditte = idx.fornitori_da_dominio(valori)
    if len(ditte) == 1:
        fid = next(iter(ditte))
        return _esito(I.STATO_ABBINATO, I.TITOLARE_FORNITORE, fornitore_id=fid,
                      motivo=f"dominio email di {idx.fornitori[fid].ragione_sociale}")
    if len(ditte) > 1:
        cand = [{"fornitore_id": f, "nome": idx.fornitori[f].ragione_sociale} for f in sorted(ditte)]
        return _esito(I.STATO_CONFLITTO, motivo="dominio email registrato su più fornitori", candidati=cand)
    nome = _nome_ditta(azienda)
    if nome and len(idx.per_ditta.get(nome, ())) == 1:
        fid = next(iter(idx.per_ditta[nome]))
        return _esito(I.STATO_PROPOSTO, I.TITOLARE_FORNITORE, fornitore_id=fid,
                      motivo=f"azienda «{azienda}» indicata in Microsoft 365")
    return None


# --- Proposte quando non c'è una chiave certa -------------------------------------------------------
# Solo indizi: lo stato è sempre «Proposta da confermare», col motivo scritto, e si conferma in blocco.

PAROLE_DITTA_GENERICHE = {"service", "services", "sistemi", "impianti", "italia", "group", "gruppo", "costruzioni",
                          "tecnologie", "solutions", "consulting", "engineering", "industria", "industriale", "meccanica"}
# Account di sistema creati da Exchange, Entra Connect o Windows: mai di una persona.
SISTEMA_RE = re.compile(r"^(sm_|healthmailbox|msol_|aad_|sync_|\$)|_[0-9a-f]{6,}", re.I)
SERVIZIO_PAROLE = {"svc", "service", "servizio", "servizi", "srv", "server", "admin", "administrator", "backup", "scan", "scanner",
                   "print", "printer", "stampa", "stampante", "sql", "noreply", "test", "prova", "helpdesk", "support",
                   "sync", "system", "sistema", "info", "ufficio", "amministrazione", "acquisti", "commerciale", "qualita",
                   "reception", "magazzino", "sala", "meeting", "room", "officina", "produzione", "logistica", "spedizioni",
                   "paghe", "fatture", "ordini", "tecnico", "segreteria", "direzione", "hr", "it", "cad", "plc", "cnc", "lab"}
AMMINISTRATIVE = {"adm", "admin", "administrator", "amm", "a"}


def _lettere(valore) -> str:
    import unicodedata

    v = unicodedata.normalize("NFKD", str(valore or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", v)


def _parti_login(valore) -> list[str]:
    locale = norm_account(valore).split("#ext#")[0].split("@", 1)[0]
    return [p for p in re.split(r"[._\-\s]+", locale) if p]


def _persona_dal_nome(idx: Indici, valori, nome_visualizzato: str = ""):
    """(persona, come) se login, email o nome visualizzato portano a una sola persona per nome e cognome."""
    for v in valori:
        parti = [_lettere(p) for p in _parti_login(v)]
        parti = [p for p in parti if p]
        amministrativo = len(parti) >= 2 and (parti[0] in AMMINISTRATIVE or parti[-1] in AMMINISTRATIVE)
        if amministrativo:
            parti = parti[1:] if parti[0] in AMMINISTRATIVE else parti[:-1]
        if not parti:
            continue
        chiave = "".join(parti) if len(parti) <= 2 else ""
        trovati = set(idx.per_nome.get(chiave, set())) if chiave else set()
        if len(parti) == 2:
            trovati |= idx.per_nome.get(parti[1] + parti[0], set())
        if len(trovati) == 1:
            come = "account amministrativo con il nome di" if amministrativo else "il nome dell'account corrisponde a"
            return next(iter(trovati)), come
    if nome_visualizzato:
        parole = [_lettere(x) for x in nome_visualizzato.split() if _lettere(x)]
        if len(parole) >= 2:
            trovati = idx.per_nome.get(parole[0] + parole[-1], set()) | idx.per_nome.get(parole[-1] + parole[0], set())
            if len(trovati) == 1:
                return next(iter(trovati)), "il nome visualizzato corrisponde a"
    return None


def _proposta_persona(idx: Indici, valori, nome_visualizzato: str = ""):
    from security.models import IdentitaAccount as I

    trovato = _persona_dal_nome(idx, valori, nome_visualizzato)
    if trovato is None:
        return None
    pid, come = trovato
    return _esito(I.STATO_PROPOSTO, I.TITOLARE_PERSONA, anagrafica_id=pid, nome=idx.nome_persona(pid),
                  motivo=f"{come} {idx.nome_persona(pid)}")


def _proposta_tecnico(idx: Indici, valori):
    from security.models import IdentitaAccount as I

    for v in valori:
        parti = [_lettere(p) for p in _parti_login(v)]
        parti = [p for p in parti if p]
        if len(parti) == 2:
            trovati = {t.pk: t for k in (parti[0] + parti[1], parti[1] + parti[0]) for t in idx.tecnici_per_nome.get(k, [])}
            if len(trovati) == 1:
                t = next(iter(trovati.values()))
                return _esito(I.STATO_PROPOSTO, I.TITOLARE_FORNITORE, fornitore_id=t.fornitore_id, tecnico_id=t.pk,
                              motivo=f"il nome dell'account corrisponde al tecnico {t.nome} di {t.fornitore.ragione_sociale}")
    return None


def _motivo_servizio(valori, nome_visualizzato: str = "") -> str:
    """Perché sembra un account di servizio o una casella condivisa; vuoto se non sembra."""
    for v in valori:
        locale = norm_account(v).split("@", 1)[0]
        if locale and SISTEMA_RE.search(locale):
            return "account di sistema (Exchange, Entra Connect o Windows)"
    parole = set()
    for v in valori:
        parole |= {_lettere(p) for p in _parti_login(v)}
    parole |= {_lettere(x) for x in re.split(r"[\s._\-]+", nome_visualizzato or "")}
    trovate = sorted(p for p in parole if p in SERVIZIO_PAROLE)
    if trovate:
        return f"nome da servizio o da ufficio («{trovate[0]}»)"
    return ""


def _proposta_servizio(motivo: str):
    from security.models import IdentitaAccount as I

    return _esito(I.STATO_PROPOSTO, I.TITOLARE_SERVIZIO, motivo=motivo) if motivo else None


def _proposta_ditta_simile(idx: Indici, valori):
    """Ospite con un dominio che contiene il nome di una sola ditta (es. «rossiimpianti.it» → Rossi Impianti Srl)."""
    from security.models import IdentitaAccount as I

    for v in valori:
        d = _dominio(v) if "#ext#" in norm_account(v) else (norm_account(v).split("@", 1)[1] if "@" in norm_account(v) else "")
        base = _lettere(d.split(".")[0]) if d else ""
        if len(base) < 5:
            continue
        ditte = {fid for t, fids in idx.ditta_token.items() if t in base for fid in fids}
        if len(ditte) == 1:
            fid = next(iter(ditte))
            return _esito(I.STATO_PROPOSTO, I.TITOLARE_FORNITORE, fornitore_id=fid,
                          motivo=f"il dominio {d} somiglia a {idx.fornitori[fid].ragione_sociale}: confermando, aggiungi il dominio nella scheda")
    return None


# --- Raccolta per sistema -------------------------------------------------------------------------

def _righe_m365(idx: Indici) -> list[dict]:
    from security.models import IdentitaAccount as I, UtenteM365

    out = []
    for u in UtenteM365.objects.all():
        chiave = norm_account(u.upn) or norm_account(u.entra_id)
        base = {"tipo": I.TIPO_M365, "chiave": chiave, "nome": u.nome or u.upn, "abilitato": u.abilitato,
                "ultimo_accesso": u.ultimo_accesso, "presente": u.presente}
        valori = [u.email, u.upn, *(u.alias_mail or [])]
        if u.anagrafica_id:
            e = _esito(I.STATO_CONFERMATO if u.abbinamento_manuale else I.STATO_ABBINATO, I.TITOLARE_PERSONA,
                       anagrafica_id=u.anagrafica_id, nome=u.anagrafica_nome or idx.nome_persona(u.anagrafica_id),
                       motivo="abbinamento confermato in SOC › Persone" if u.abbinamento_manuale else "stesso indirizzo email o login dell'anagrafica")
        elif u.tipo in (u.TIPO_SERVIZIO, u.TIPO_CONDIVISA):
            e = _esito(I.STATO_CONFERMATO if u.tipo_manuale else I.STATO_ABBINATO, I.TITOLARE_SERVIZIO,
                       motivo=f"classificato «{u.get_tipo_display()}» in SOC › Persone")
        else:
            esterno = u.ospite or u.tipo == u.TIPO_ESTERNO
            persona = None if esterno else _da_persone(idx.persone_da(valori), idx, "stesso indirizzo email o login dell'anagrafica")
            e = persona or _da_fornitore(valori, idx, azienda=u.azienda if esterno else "")
            if e is None and esterno:
                e = _proposta_ditta_simile(idx, [u.email, u.upn])
            elif e is None:
                e = (_proposta_persona(idx, valori, u.nome)
                     or _proposta_servizio(_motivo_servizio(valori, u.nome)
                                           or ("casella senza licenza: condivisa, sala o servizio" if not u.licenze else "")))
            e = e or _senza()
        out.append({**base, **e})
    return out


def _righe_ad(idx: Indici) -> list[dict]:
    from registro_log.models import AccountAD
    from security.models import IdentitaAccount as I

    out = []
    for a in AccountAD.objects.all():
        base = {"tipo": I.TIPO_AD, "chiave": norm_account(a.sam), "nome": a.nome or a.sam, "abilitato": a.abilitato,
                "ultimo_accesso": a.ultimo_accesso, "presente": a.sparito_il is None}
        if a.anagrafica_id:
            e = _esito(I.STATO_CONFERMATO if a.abbinamento_manuale else I.STATO_ABBINATO, I.TITOLARE_PERSONA,
                       anagrafica_id=a.anagrafica_id, nome=a.anagrafica_nome or idx.nome_persona(a.anagrafica_id),
                       motivo="abbinamento confermato in Account AD" if a.abbinamento_manuale else "stesso login o email dell'anagrafica")
        elif a.tipo == a.TIPO_SERVIZIO:
            e = _esito(I.STATO_ABBINATO, I.TITOLARE_SERVIZIO, motivo="classificato «Account di servizio» in Account AD")
        else:
            valori = [a.sam, a.upn, a.email]
            e = (_da_persone(idx.persone_da(valori), idx, "stesso login o email dell'anagrafica")
                 or _da_fornitore([a.upn, a.email], idx)
                 or _proposta_persona(idx, valori, a.nome)
                 or _proposta_servizio(_motivo_servizio(valori, a.nome)
                                       or ("password che non scade e nessun dipendente con questo nome" if a.password_non_scade else ""))
                 or _senza())
        out.append({**base, **e})
    return out


def _righe_vpn(idx: Indici, gia: dict[tuple[str, str], dict]) -> list[dict]:
    """Utenti VPN dell'ultimo anno: il titolare viene dall'account AD o Microsoft 365 con lo stesso nome,
    poi dalle chiavi dell'anagrafica e dei fornitori."""
    from security.models import IdentitaAccount as I, SecurityVpnAccess

    dal = timezone.now() - timedelta(days=VPN_GIORNI_LETTI)
    # Solo chi è entrato almeno una volta: i nomi con soli tentativi falliti non sono account (stanno nella
    # cronologia VPN e nel Registro accessi). Esclusi i login «Firewall» e l'hotspot Wi-Fi degli ospiti.
    qs = (SecurityVpnAccess.objects.filter(login_at__gte=dal).exclude(kind__in=["firewall", "guest"]).exclude(username="")
          .exclude(method__icontains="hotspot")
          .values("username").annotate(ultimo=Max("login_at", filter=Q(action=SecurityVpnAccess.ACTION_ALLOWED)),
                                       visto=Max("login_at"))
          .filter(ultimo__isnull=False))
    m365_per_locale: dict[str, list[dict]] = defaultdict(list)
    for (tipo, chiave), r in gia.items():
        if tipo == I.TIPO_M365 and "@" in chiave:
            m365_per_locale[chiave.split("@", 1)[0]].append(r)
    unite: dict[str, dict] = {}
    for r in qs:
        chiave = norm_account(r["username"])
        if not chiave:
            continue
        prima = unite.get(chiave)
        if prima is None:
            unite[chiave] = {"nome": r["username"], "ultimo": r["ultimo"], "visto": r["visto"]}
        else:  # «DOMINIO\mario» e «mario» sono lo stesso utente
            prima["ultimo"] = max(filter(None, [prima["ultimo"], r["ultimo"]]), default=None)
            prima["visto"] = max(filter(None, [prima["visto"], r["visto"]]), default=None)
    out = []
    for chiave, r in unite.items():
        base = {"tipo": I.TIPO_VPN, "chiave": chiave, "nome": r["nome"], "abilitato": None,
                "ultimo_accesso": r["ultimo"], "presente": True}
        locale = chiave.split("@", 1)[0]
        collegati = [x for x in (gia.get((I.TIPO_AD, locale)), gia.get((I.TIPO_M365, chiave))) if x]
        if "@" not in chiave:
            collegati += m365_per_locale.get(locale, [])
        titolari = {}
        for x in collegati:
            if x["titolare"]:
                k = (x["titolare"], x["anagrafica_id"], x["fornitore_id"])
                titolari.setdefault(k, x)
        if len(titolari) == 1:
            x = next(iter(titolari.values()))
            sistema = "Active Directory" if x["tipo"] == I.TIPO_AD else "Microsoft 365"
            e = _esito(I.STATO_ABBINATO if x["stato"] in (I.STATO_ABBINATO, I.STATO_CONFERMATO) else I.STATO_PROPOSTO,
                       x["titolare"], anagrafica_id=x["anagrafica_id"], nome=x["anagrafica_nome"],
                       fornitore_id=x["fornitore_id"], tecnico_id=x["tecnico_id"],
                       motivo=f"stesso nome dell'account {sistema} {x['chiave']}")
        elif len(titolari) > 1:
            cand = [{"anagrafica_id": x["anagrafica_id"], "fornitore_id": x["fornitore_id"],
                     "nome": x["anagrafica_nome"] or (idx.fornitori[x["fornitore_id"]].ragione_sociale if x["fornitore_id"] else x["chiave"])}
                    for x in titolari.values()]
            e = _esito(I.STATO_CONFLITTO, motivo="gli account AD e Microsoft 365 con questo nome hanno titolari diversi", candidati=cand)
        else:
            e = (_da_persone(idx.persone_da([chiave]), idx, "stesso login o email dell'anagrafica")
                 or _da_fornitore([chiave], idx)
                 or _proposta_tecnico(idx, [chiave])
                 or _proposta_persona(idx, [chiave])
                 or _proposta_servizio(_motivo_servizio([chiave]))
                 or _senza())
        out.append({**base, **e})
    return out


def _righe_portale(idx: Indici) -> list[dict]:
    from core.legacy_models import AnagraficaDipendente, UtenteLegacy
    from security.models import IdentitaAccount as I

    collegati = dict(AnagraficaDipendente.objects.exclude(utente_id=None).values_list("utente_id", "id"))
    out = []
    for u in UtenteLegacy.objects.all().only("id", "nome", "email", "attivo"):
        base = {"tipo": I.TIPO_PORTALE, "chiave": f"u{u.pk}", "nome": u.email or u.nome or f"utente {u.pk}",
                "abilitato": bool(u.attivo), "ultimo_accesso": None, "presente": True}
        pid = collegati.get(u.pk)
        if pid:
            e = _esito(I.STATO_ABBINATO, I.TITOLARE_PERSONA, anagrafica_id=pid, nome=idx.nome_persona(pid),
                       motivo="account collegato nella scheda anagrafica")
        else:
            e = (_da_persone(idx.persone_da([u.email]), idx, "stesso login dell'anagrafica", certo=False)
                 or _proposta_persona(idx, [u.email], u.nome)
                 or _proposta_servizio(_motivo_servizio([u.email], u.nome))
                 or _senza())
        out.append({**base, **e})
    _ultimi_accessi_portale(out)
    return out


def _ultimi_accessi_portale(righe: list[dict]) -> None:
    """Ultimo accesso dal profilo Django collegato all'utente legacy (``Profile.legacy_user_id``)."""
    from core.models import Profile

    per_legacy = dict(Profile.objects.exclude(legacy_user_id=None).values_list("legacy_user_id", "user__last_login"))
    for r in righe:
        r["ultimo_accesso"] = per_legacy.get(int(r["chiave"][1:]))


def _righe_badge(idx: Indici) -> list[dict] | None:
    """Badge usati negli ultimi mesi, letti da Solari; None se Solari non è configurato o non risponde."""
    try:
        from presenti import solari

        if not solari.configurato():
            return None
        usati = solari.leggi_badge_usati(timezone.localdate() - timedelta(days=BADGE_GIORNI_LETTI))
    except Exception as exc:  # noqa: BLE001 - Solari spento non ferma il resto del registro
        logger.warning("Registro identità: badge non letti da Solari: %s", exc)
        return None
    from anagrafica.models import DipendenteAnagraficaCivile
    from security.models import IdentitaAccount as I

    per_cf = defaultdict(set)
    for cf, pid in DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="").values_list("codice_fiscale", "legacy_anagrafica_id"):
        if pid:
            per_cf[cf.strip().upper()].add(pid)
    out = []
    for b in usati:
        quando = b["ultima"]
        if isinstance(quando, datetime) and timezone.is_naive(quando):
            quando = timezone.make_aware(quando)
        base = {"tipo": I.TIPO_BADGE, "chiave": norm_account(b["badge"]), "nome": b["badge"], "abilitato": None,
                "ultimo_accesso": quando, "presente": True}
        e = _da_persone(per_cf.get(b["codice_fiscale"], set()), idx, "codice fiscale del titolare del badge in Solari") or _senza(
            "codice fiscale di Solari non trovato in anagrafica")
        out.append({**base, **e})
    return out


# --- Scrittura ------------------------------------------------------------------------------------

CAMPI_LETTI = ("nome", "abilitato", "ultimo_accesso", "presente")
CAMPI_ESITO = ("stato", "titolare", "anagrafica_id", "anagrafica_nome", "fornitore_id", "tecnico_id", "motivo", "candidati")


def _salva(righe: list[dict], tipo: str, ora) -> dict:
    from security.models import IdentitaAccount

    esistenti = {r.chiave: r for r in IdentitaAccount.objects.filter(tipo=tipo)}
    nuovi, cambiati, viste = [], 0, set()
    for r in righe:
        if not r["chiave"] or r["chiave"] in viste:
            continue
        viste.add(r["chiave"])
        obj = esistenti.get(r["chiave"])
        if obj is None:
            obj = IdentitaAccount(tipo=tipo, chiave=r["chiave"][:255])
            nuovi.append(obj)
        prima = (obj.stato, obj.titolare, obj.anagrafica_id, obj.fornitore_id)
        for c in CAMPI_LETTI:
            setattr(obj, c, r[c] if c != "nome" else str(r[c] or "")[:255])
        obj.visto_il = ora
        if not obj.manuale:
            for c in CAMPI_ESITO:
                setattr(obj, c, r[c])
        if obj.pk:
            obj.save()
            cambiati += prima != (obj.stato, obj.titolare, obj.anagrafica_id, obj.fornitore_id)
    IdentitaAccount.objects.bulk_create(nuovi, batch_size=500)
    spariti = IdentitaAccount.objects.filter(tipo=tipo, presente=True).exclude(chiave__in=viste) if viste else IdentitaAccount.objects.none()
    n_spariti = 0
    for obj in spariti:
        obj.presente = False
        obj.save(update_fields=["presente", "aggiornato_il"])
        n_spariti += 1
    return {"letti": len(viste), "nuovi": len(nuovi), "cambiati": cambiati, "spariti": n_spariti}


def aggiorna() -> dict:
    """Rilegge tutti i sistemi e aggiorna il registro. Ritorna il riepilogo per Letture automatiche."""
    from security.models import IdentitaAccount as I

    ora = timezone.now()
    idx = Indici()
    riepilogo: dict = {}
    m365, ad = _righe_m365(idx), _righe_ad(idx)
    gia = {(r["tipo"], r["chiave"]): r for r in [*m365, *ad]}
    blocchi = [(I.TIPO_M365, m365), (I.TIPO_AD, ad), (I.TIPO_VPN, _righe_vpn(idx, gia)), (I.TIPO_PORTALE, _righe_portale(idx))]
    badge = _righe_badge(idx)
    if badge is not None:
        blocchi.append((I.TIPO_BADGE, badge))
    else:
        riepilogo["badge"] = "Solari non configurato o non raggiungibile: badge non letti"
    for tipo, righe in blocchi:
        with transaction.atomic():
            riepilogo[tipo] = _salva(righe, tipo, ora)
    try:
        riepilogo["alert"] = segnala(ora)
    except Exception as exc:  # noqa: BLE001 - gli alert non fermano la lettura
        logger.exception("Registro identità: alert non creati")
        riepilogo["errori"] = [f"alert: {exc}"]
    from security.services.identita_persone import dimentica

    dimentica()  # i numeri dei controlli in cache ripartono dai dati nuovi
    return riepilogo


def run(**_kwargs) -> dict:
    """Funzione della lettura ``identita`` (``services.letture``)."""
    return aggiorna()


# --- Assegnazione a mano --------------------------------------------------------------------------

def assegna(obj, titolare: str, *, anagrafica_id=None, fornitore=None, tecnico=None, utente: str = "") -> None:
    """Conferma o cambia il titolare di un account. Riporta la scelta sull'account AD o Microsoft 365."""
    from security.models import IdentitaAccount as I

    obj.titolare = titolare if titolare in dict(I.TITOLARI) else I.TITOLARE_NESSUNO
    obj.anagrafica_id = anagrafica_id if obj.titolare == I.TITOLARE_PERSONA else None
    obj.anagrafica_nome = ""
    if obj.anagrafica_id:
        from core.legacy_models import AnagraficaDipendente

        p = AnagraficaDipendente.objects.filter(pk=obj.anagrafica_id).first()
        obj.anagrafica_nome = str(p) if p else ""
    if obj.titolare == I.TITOLARE_FORNITORE:
        obj.tecnico = tecnico
        obj.fornitore = tecnico.fornitore if tecnico is not None else fornitore
    else:
        obj.fornitore = obj.tecnico = None
    obj.stato = I.STATO_CONFERMATO if obj.titolare else I.STATO_SENZA
    obj.manuale = True
    obj.candidati = []
    obj.motivo = "scelto a mano" if obj.titolare else "segnato senza titolare a mano"
    obj.confermato_da = (utente or "")[:150]
    obj.confermato_il = timezone.now()
    obj.save()
    _riporta_su_account(obj)


def conferma_proposta(obj, utente: str = "") -> None:
    """Rende definitiva la proposta automatica così com'è."""
    from security.models import IdentitaAccount as I

    if obj.stato not in (I.STATO_PROPOSTO, I.STATO_ABBINATO) or not obj.titolare:
        return
    assegna(obj, obj.titolare, anagrafica_id=obj.anagrafica_id, fornitore=obj.fornitore, tecnico=obj.tecnico, utente=utente)


def riapri(obj) -> None:
    """Torna alle proposte automatiche: la prossima lettura ricalcola il titolare."""
    obj.manuale = False
    obj.confermato_da = ""
    obj.confermato_il = None
    obj.save(update_fields=["manuale", "confermato_da", "confermato_il", "aggiornato_il"])


def _riporta_su_account(obj) -> None:
    from registro_log.models import AccountAD
    from security.models import IdentitaAccount as I, UtenteM365

    if obj.tipo == I.TIPO_M365:
        u = UtenteM365.objects.filter(upn__iexact=obj.chiave).first() or UtenteM365.objects.filter(entra_id__iexact=obj.chiave).first()
        if u is None:
            return
        u.anagrafica_id = obj.anagrafica_id
        u.anagrafica_nome = obj.anagrafica_nome
        u.abbinamento_manuale = True
        tipo = {I.TITOLARE_PERSONA: u.TIPO_PERSONA, I.TITOLARE_FORNITORE: u.TIPO_ESTERNO,
                I.TITOLARE_SERVIZIO: u.TIPO_SERVIZIO if u.tipo != u.TIPO_CONDIVISA else u.TIPO_CONDIVISA}.get(obj.titolare)
        if tipo:
            u.tipo, u.tipo_manuale = tipo, True
        if obj.titolare == I.TITOLARE_FORNITORE and obj.fornitore_id and not u.azienda:
            u.azienda = obj.fornitore.ragione_sociale[:200]
        u.save()
    elif obj.tipo == I.TIPO_AD:
        a = AccountAD.objects.filter(sam__iexact=obj.chiave).first()
        if a is None:
            return
        a.anagrafica_id = obj.anagrafica_id
        a.anagrafica_nome = obj.anagrafica_nome
        a.abbinamento_manuale = True
        if obj.titolare == I.TITOLARE_SERVIZIO:
            a.tipo = a.TIPO_SERVIZIO
        elif obj.titolare == I.TITOLARE_PERSONA:
            a.tipo = a.TIPO_PERSONA
        a.save()


# --- Letture per le altre pagine ------------------------------------------------------------------

def account_di_persona(anagrafica_id) -> list:
    """Tutti gli account di una persona (scheda anagrafica, scheda SOC)."""
    from security.models import IdentitaAccount as I

    if not anagrafica_id:
        return []
    return list(I.objects.filter(titolare=I.TITOLARE_PERSONA, anagrafica_id=anagrafica_id).order_by("tipo", "chiave"))


def account_di_fornitore(fornitore_id) -> list:
    from security.models import IdentitaAccount as I

    return list(I.objects.filter(titolare=I.TITOLARE_FORNITORE, fornitore_id=fornitore_id)
                .select_related("tecnico").order_by("-presente", "tipo", "chiave"))


def titolare_di(tipo: str, nome: str):
    """La riga del registro per un account visto in un log (es. utente VPN o account di un alert)."""
    from security.models import IdentitaAccount as I

    chiave = norm_account(nome)
    if not chiave:
        return None
    return I.objects.filter(tipo=tipo, chiave=chiave).select_related("fornitore", "tecnico").first()


def titolare_da_nome(nome: str):
    """Prima riga con titolare per un nome visto in un log, cercando in tutti i sistemi (AD, M365, VPN)."""
    from security.models import IdentitaAccount as I

    chiave = norm_account(nome)
    if not chiave:
        return None
    candidati = [chiave]
    if "@" in chiave:
        candidati.append(chiave.split("@", 1)[0])
    righe = list(I.objects.filter(chiave__in=candidati, tipo__in=[I.TIPO_AD, I.TIPO_M365, I.TIPO_VPN])
                 .exclude(titolare="").select_related("fornitore", "tecnico"))
    righe.sort(key=lambda r: (r.chiave != chiave, [I.TIPO_AD, I.TIPO_M365, I.TIPO_VPN].index(r.tipo)))
    return righe[0] if righe else None


# --- Contratti dei fornitori ----------------------------------------------------------------------

def contratto_fornitore(fornitore, oggi: date | None = None) -> dict:
    """Copertura contrattuale di una ditta: il contratto valido con la scadenza più lontana.

    Fonti: contratti di assistenza (``AssistanceContract``) attivi e documenti di tipo Contratto della scheda
    fornitore. Esiti: ``valido`` (con scadenza o senza), ``scaduto`` (l'ultimo è finito), ``nessuno``.
    """
    from anagrafica.models import FornitoreDocumento
    from assets.models import AssistanceContract

    oggi = oggi or timezone.localdate()
    voci = []
    for c in AssistanceContract.objects.filter(supplier=fornitore, is_active=True).only("title", "end_date", "start_date"):
        voci.append({"titolo": c.title, "scadenza": c.end_date, "fonte": "Contratto di assistenza"})
    for d in FornitoreDocumento.objects.filter(fornitore=fornitore, tipo=FornitoreDocumento.TIPO_CONTRATTO):
        voci.append({"titolo": getattr(d, "titolo", "") or getattr(d, "descrizione", "") or "Contratto",
                     "scadenza": d.data_scadenza, "fonte": "Documento della scheda fornitore"})
    if not voci:
        return {"stato": "nessuno", "scadenza": None, "titolo": "", "fonte": ""}
    validi = [v for v in voci if v["scadenza"] is None or v["scadenza"] >= oggi]
    if validi:
        v = max(validi, key=lambda v: v["scadenza"] or date.max)
        return {"stato": "valido", **v}
    v = max(voci, key=lambda v: v["scadenza"])
    return {"stato": "scaduto", **v}


# --- Controlli ------------------------------------------------------------------------------------

CONTROLLI = [
    ("cessati", "Ex dipendenti che usano ancora VPN, portale o badge", "critical"),
    ("fornitori", "Fornitori senza contratto valido che accedono", "critical"),
    ("vpn_senza", "Utenti VPN senza titolare", "warning"),
    ("conflitti", "Più titolari possibili", "warning"),
    ("proposte", "Proposte da confermare", "info"),
    ("portale_inattivi", "Utenti del portale senza accessi", "info"),
    ("senza_titolare", "Altri account attivi senza titolare", "info"),
]

# Controlli che aprono un alert: impostazione che lo accende, titolo, gravità.
ALERT_CONTROLLI = {
    "cessati": ("identita.alert.cessati", "Ex dipendente: account ancora in uso", "high"),
    "fornitori": ("identita.alert.fornitori", "Accesso di un fornitore senza contratto valido", "high"),
    "vpn_senza": ("identita.alert.vpn_senza_titolare", "Utente VPN senza titolare", "medium"),
}
# Controlli raggruppati per ditta: un alert e un «Non segnalare più» valgono per tutti gli account della ditta.
CONTROLLI_PER_DITTA = {"fornitori"}
# Fine dell'episodio su un alert chiuso a mano: il problema è sparito, se torna nasce un alert nuovo.
FINE_EPISODIO = "identita_fine_episodio"


def _giorni_recenti() -> int:
    from security.services import soc_settings

    return soc_settings.value("identita.giorni_recenti")


def _giorni_portale() -> int:
    from security.services import soc_settings

    return soc_settings.value("identita.portale_inattivi_giorni")


def controlli(oggi: date | None = None, silenziati: list | None = None) -> dict[str, list[dict]]:
    """{codice controllo: [{"riga": IdentitaAccount, "dettaglio": testo}]} dai dati del registro.

    Le voci con un «Non segnalare più» attivo restano fuori; se ``silenziati`` è una lista, ci finiscono
    come {"codice", "riga", "dettaglio", "regola"}.
    """
    grezzi = _controlli_grezzi(oggi)
    silenzi = silenzi_attivi()
    if not silenzi:
        return grezzi
    out = {}
    for codice, voci in grezzi.items():
        out[codice] = []
        for v in voci:
            regola = silenzi.get(_chiave_silenzio(codice, v["riga"]))
            if regola is None:
                out[codice].append(v)
            elif silenziati is not None:
                silenziati.append({"codice": codice, "riga": v["riga"], "dettaglio": v["dettaglio"], "regola": regola})
    return out


def _controlli_grezzi(oggi: date | None = None) -> dict[str, list[dict]]:
    from anagrafica.models import DipendenteAnagraficaAziendale
    from security.models import IdentitaAccount as I

    oggi = oggi or timezone.localdate()
    recente = timezone.now() - timedelta(days=_giorni_recenti())
    limite_portale = timezone.now() - timedelta(days=_giorni_portale())
    iscritti = _iscrizioni_portale()
    righe = list(I.objects.filter(presente=True).select_related("fornitore", "tecnico"))
    cessazioni = dict(DipendenteAnagraficaAziendale.objects.exclude(data_cessazione=None)
                      .values_list("legacy_anagrafica_id", "data_cessazione"))
    out: dict[str, list[dict]] = {c: [] for c, _, _ in CONTROLLI}
    contratti: dict[int, dict] = {}
    for r in righe:
        if r.titolare == I.TITOLARE_PERSONA and r.anagrafica_id in cessazioni and r.tipo in (I.TIPO_VPN, I.TIPO_PORTALE, I.TIPO_BADGE):
            cess = cessazioni[r.anagrafica_id]
            if cess <= oggi:
                dopo = r.ultimo_accesso and timezone.localtime(r.ultimo_accesso).date() > cess
                if dopo:
                    out["cessati"].append({"riga": r, "dettaglio": f"cessato il {cess:%d/%m/%Y}, ultimo uso il {timezone.localtime(r.ultimo_accesso):%d/%m/%Y}"})
                elif r.tipo == I.TIPO_PORTALE and r.abilitato:
                    out["cessati"].append({"riga": r, "dettaglio": f"cessato il {cess:%d/%m/%Y}, account del portale ancora attivo"})
        if r.titolare == I.TITOLARE_FORNITORE and r.fornitore_id and r.ultimo_accesso and r.ultimo_accesso >= recente:
            if r.fornitore_id not in contratti:
                contratti[r.fornitore_id] = contratto_fornitore(r.fornitore, oggi)
            c = contratti[r.fornitore_id]
            motivo = ""
            if not r.fornitore.is_active:
                motivo = "ditta disattivata nell'anagrafica fornitori"
            elif c["stato"] == "scaduto" and c["scadenza"] and timezone.localtime(r.ultimo_accesso).date() > c["scadenza"]:
                motivo = f"contratto scaduto il {c['scadenza']:%d/%m/%Y}"
            elif c["stato"] == "nessuno":
                motivo = "nessun contratto registrato"
            elif r.tecnico_id and r.tecnico.attestati_fino_al and r.tecnico.attestati_fino_al < oggi:
                motivo = f"attestati del tecnico scaduti il {r.tecnico.attestati_fino_al:%d/%m/%Y}"
            if motivo:
                out["fornitori"].append({"riga": r, "dettaglio": f"{motivo}; ultimo accesso il {timezone.localtime(r.ultimo_accesso):%d/%m/%Y}"})
        if r.tipo == I.TIPO_VPN and r.stato == I.STATO_SENZA and r.ultimo_accesso and r.ultimo_accesso >= recente:
            out["vpn_senza"].append({"riga": r, "dettaglio": f"ultimo accesso il {timezone.localtime(r.ultimo_accesso):%d/%m/%Y}"})
        if r.stato == I.STATO_CONFLITTO:
            out["conflitti"].append({"riga": r, "dettaglio": ", ".join(c.get("nome", "") for c in r.candidati or [])})
        elif r.stato == I.STATO_PROPOSTO:
            out["proposte"].append({"riga": r, "dettaglio": f"{r.titolare_testo}: {r.motivo}"})
        elif r.stato == I.STATO_SENZA and r.tipo != I.TIPO_VPN and r.abilitato is not False:
            out["senza_titolare"].append({"riga": r, "dettaglio": r.motivo})
        if (r.tipo == I.TIPO_PORTALE and r.abilitato and (r.ultimo_accesso is None or r.ultimo_accesso < limite_portale)
                and not (iscritti.get(r.chiave) and iscritti[r.chiave] >= limite_portale)
                and not any(v["riga"] is r for v in out["cessati"])):
            out["portale_inattivi"].append({"riga": r, "dettaglio": (
                f"ultimo accesso il {timezone.localtime(r.ultimo_accesso):%d/%m/%Y}" if r.ultimo_accesso
                else "mai entrato nel portale")})
    return out


def _iscrizioni_portale() -> dict:
    """{chiave «u<id legacy>»: data di creazione dell'utente Django}: chi è appena arrivato non conta come inattivo."""
    from core.models import Profile

    return {f"u{lid}": quando for lid, quando in
            Profile.objects.exclude(legacy_user_id=None).values_list("legacy_user_id", "user__date_joined") if quando}


def conteggi_controlli(dati=None) -> dict[str, int]:
    dati = dati if dati is not None else controlli()
    return {c: len(v) for c, v in dati.items()}


# --- Alert ----------------------------------------------------------------------------------------

def _source():
    from security.models import SecuritySource, SourceType

    source, _ = SecuritySource.objects.get_or_create(name=SOURCE_NAME, defaults={"source_type": SourceType.API, "vendor": "novicrom"})
    return source


def _dedup(source, codice: str, riga) -> str:
    from security.services.dedup import make_hash

    if codice in CONTROLLI_PER_DITTA and riga.fornitore_id:
        return make_hash(source.pk, EVENT_TYPE, codice, "ditta", riga.fornitore_id)
    return make_hash(source.pk, EVENT_TYPE, codice, riga.tipo, riga.chiave)


def _accesi() -> dict:
    from security.services import soc_settings

    return {c: bool(soc_settings.value(k)) for c, (k, _, _) in ALERT_CONTROLLI.items()}


def _attesi(source, dati, accesi) -> dict:
    """{dedup: (codice, [voci])}: gli alert che oggi devono essere aperti."""
    out: dict = {}
    for codice, acceso in accesi.items():
        if not acceso:
            continue
        for voce in dati.get(codice, []):
            out.setdefault(_dedup(source, codice, voce["riga"]), (codice, []))[1].append(voce)
    return out


def _payload(codice: str, voci: list) -> dict:
    _, titolo, _ = ALERT_CONTROLLI[codice]
    r = voci[0]["riga"]
    if codice in CONTROLLI_PER_DITTA and r.fornitore_id:
        elenco = [f"{v['riga'].get_tipo_display()} {v['riga'].nome or v['riga'].chiave}" for v in voci]
        sistemi = sorted({v["riga"].get_tipo_display() for v in voci})
        return {"controllo": codice, "titolo": titolo, "sistema": ", ".join(sistemi),
                "account": f"{len(voci)} account" if len(voci) > 1 else (r.nome or r.chiave),
                "account_elenco": elenco[:30], "titolare": str(r.fornitore), "fornitore_id": r.fornitore_id,
                "dettaglio": voci[0]["dettaglio"].split(";")[0] + f"; account usati: {', '.join(elenco[:10])}"
                             + (f" e altri {len(elenco) - 10}" if len(elenco) > 10 else ""),
                "alert_candidate": True}
    return {"controllo": codice, "titolo": titolo, "sistema": r.get_tipo_display(), "account": r.nome or r.chiave,
            "username": r.chiave if r.tipo != r.TIPO_PORTALE else r.nome,
            "titolare": r.titolare_testo, "fornitore_id": r.fornitore_id, "anagrafica_id": r.anagrafica_id,
            "dettaglio": voci[0]["dettaglio"], "identita_id": r.pk, "alert_candidate": True}


STATI_CHIUSI_A_MANO = ("closed", "false_positive", "suppressed")


def _chiusi_a_mano(source, dedups) -> set:
    """Dedup con un alert chiuso a mano nell'episodio in corso: non si riapre finché il problema non sparisce."""
    from security.models import SecurityAlert

    if not dedups:
        return set()
    return {a.dedup_hash for a in SecurityAlert.objects.filter(source=source, dedup_hash__in=list(dedups),
                                                                 status__in=STATI_CHIUSI_A_MANO).only("id", "dedup_hash", "decision_trace")
            if not (a.decision_trace or {}).get(FINE_EPISODIO)}


def _segna_fine_episodio(alert) -> None:
    trace = dict(alert.decision_trace or {})
    trace[FINE_EPISODIO] = timezone.now().isoformat()
    alert.decision_trace = trace
    alert.save(update_fields=["decision_trace"])


def _chiudi_superati(source, attesi: set, motivo: str) -> int:
    """Chiude gli alert aperti che non valgono più; sugli alert chiusi a mano segna la fine dell'episodio."""
    from security.models import SecurityAlert
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
    from security.services.auto_resolution import resolve_alert

    chiusi = 0
    for alert in SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES, event__event_type=EVENT_TYPE):
        if alert.dedup_hash not in attesi:
            resolve_alert(alert, motivo, rule_code=EVENT_TYPE)
            chiusi += 1
    for alert in (SecurityAlert.objects.filter(source=source, status__in=STATI_CHIUSI_A_MANO, event__event_type=EVENT_TYPE)
                  .only("id", "dedup_hash", "decision_trace")):
        if alert.dedup_hash not in attesi and not (alert.decision_trace or {}).get(FINE_EPISODIO):
            _segna_fine_episodio(alert)
    return chiusi


# Tolleranza: questi controlli aprono l'alert solo se la condizione dura da almeno TOLLERANZA_ORE. Analisi SOC
# 14/12/2026 (blocco 5): il rientro più lungo osservato è 38,4 h (ritardi di sincronizzazione), 23 alert → 1 in 30 gg.
TOLLERANZA_CONTROLLI = ("vpn_senza", "fornitori")
TOLLERANZA_ORE = 40
CHIAVE_PRIMA_VISTA = "identita.alert.prima_vista"


def _in_tolleranza(attesi: dict, ora) -> set:
    """Chiavi ancora dentro la tolleranza (vista da meno di TOLLERANZA_ORE). Ricorda la prima vista; dimentica i rientri."""
    import json
    from datetime import datetime

    from core.models import SiteConfig

    try:
        viste = json.loads(SiteConfig.get(CHIAVE_PRIMA_VISTA, "") or "{}")
    except (TypeError, ValueError):
        viste = {}
    nuove, dentro = {}, set()
    for dedup, (codice, _voci) in attesi.items():
        if codice not in TOLLERANZA_CONTROLLI:
            continue
        try:
            prima = datetime.fromisoformat(viste[dedup]) if dedup in viste else ora
        except ValueError:
            prima = ora
        nuove[dedup] = prima.isoformat()
        if ora - prima < timedelta(hours=TOLLERANZA_ORE):
            dentro.add(dedup)
    if nuove != viste:
        SiteConfig.set(CHIAVE_PRIMA_VISTA, json.dumps(nuove), "Prima vista dei controlli del Registro identità con tolleranza")
    return dentro


def segnala(ora=None) -> dict:
    """Alert dei controlli gravi accesi: uno per account (per ditta nel controllo fornitori).

    Si chiude da solo quando il controllo torna a posto. Un alert chiuso a mano (risolto, non rilevante,
    rischio accettato, falso positivo) non si riapre finché il problema resta lo stesso; se sparisce e
    poi torna, nasce un alert nuovo. Le voci con «Non segnalare più» non aprono niente.
    """
    from security.models import SecurityEventRecord
    from security.services.rule_engine import _active_alert

    ora = ora or timezone.now()
    accesi = _accesi()
    if not any(accesi.values()):
        return {"spenti": True}
    source = _source()
    attesi = _attesi(source, controlli(), accesi)
    gia_chiusi = _chiusi_a_mano(source, attesi)
    in_attesa = _in_tolleranza(attesi, ora)
    nuovi = 0
    for dedup, (codice, voci) in attesi.items():
        if dedup in gia_chiusi or dedup in in_attesa or _active_alert(source, dedup):
            continue
        SecurityEventRecord.objects.create(
            source=source, event_type=EVENT_TYPE, severity=ALERT_CONTROLLI[codice][2], occurred_at=ora,
            fingerprint=dedup, dedup_hash=dedup, payload=_payload(codice, voci))
        nuovi += 1
    chiusi = _chiudi_superati(source, set(attesi), "Controllo del Registro identità tornato a posto")
    return {"eventi": nuovi, "chiusi": chiusi, "aperti": len(attesi), "chiusi_a_mano": len(gia_chiusi),
            "in_tolleranza": len(in_attesa)}


def riallinea(motivo: str, dati: dict | None = None) -> int:
    """Dopo una scelta a mano: chiude subito gli alert che non valgono più, senza aprirne di nuovi.

    ``dati``: i controlli già calcolati (:func:`controlli`), per non rifarli."""
    from security.models import SecuritySource

    source = SecuritySource.objects.filter(name=SOURCE_NAME).first()
    if source is None:
        return 0
    return _chiudi_superati(source, set(_attesi(source, controlli() if dati is None else dati, _accesi())), motivo)


def alert_delle_righe(codice: str, righe) -> dict:
    """{id riga: ultimo alert (qualunque stato)} per mostrare nel registro l'alert di ogni voce."""
    from security.models import SecurityAlert, SecuritySource

    if codice not in ALERT_CONTROLLI:
        return {}
    source = SecuritySource.objects.filter(name=SOURCE_NAME).first()
    if source is None:
        return {}
    per_dedup = defaultdict(list)
    for r in righe:
        per_dedup[_dedup(source, codice, r)].append(r.pk)
    out = {}
    for a in SecurityAlert.objects.filter(source=source, dedup_hash__in=list(per_dedup)).order_by("created_at"):
        for pk in per_dedup[a.dedup_hash]:
            out[pk] = a
    return out


# --- «Non segnalare più» (soppressioni del SOC con event_type del registro) ----------------------------

def _chiave_silenzio(codice: str, riga) -> tuple:
    if codice in CONTROLLI_PER_DITTA and riga.fornitore_id:
        return (codice, "fornitore_id", riga.fornitore_id)
    return (codice, "identita_id", riga.pk)


def _chiave_regola(regola):
    m = regola.match_payload or {}
    codice = m.get("controllo")
    for campo in ("fornitore_id", "identita_id"):
        if codice and campo in m:
            return (codice, campo, m[campo])
    return None


def silenzi_attivi() -> dict:
    """{(controllo, campo, id): regola} dei «Non segnalare più» attivi e non scaduti."""
    from security.models import SecurityAlertSuppressionRule
    from security.services import soppressioni_scadenza

    out = {}
    for regola in SecurityAlertSuppressionRule.objects.filter(soppressioni_scadenza.attive_q(), event_type=EVENT_TYPE).select_related("created_by"):
        chiave = _chiave_regola(regola)
        if chiave:
            out[chiave] = regola
    return out


def non_segnalare(codice: str, righe, motivo: str, user, scadenza=None) -> list:
    """Crea un «Non segnalare più» per ogni voce (una per ditta nel controllo fornitori) e chiude il suo alert aperto.

    La regola sta tra le soppressioni del SOC (con scadenza, promemoria e revoca con motivo); l'alert chiuso
    passa a «Rischio accettato» con il motivo, e alla revoca il problema, se c'è ancora, torna a segnalare.
    """
    from security.models import SecurityAlert, SecurityAlertSuppressionRule
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES, close_alert

    etichette = {c: lab for c, lab, _ in CONTROLLI}
    if codice not in etichette:
        return []
    source = _source()
    attive = silenzi_attivi()
    actor = user.get_username() if getattr(user, "pk", None) else "ui"
    create = []
    for r in righe:
        chiave = _chiave_silenzio(codice, r)
        if chiave in attive:
            continue
        cosa = str(r.fornitore) if chiave[1] == "fornitore_id" else f"{r.get_tipo_display()} {r.nome or r.chiave}"
        regola = SecurityAlertSuppressionRule.objects.create(
            name=f"Registro identità · {etichette[codice]}: {cosa}"[:160], source=source, event_type=EVENT_TYPE,
            match_payload={"controllo": codice, chiave[1]: chiave[2]}, scope_type="identita", reason=motivo[:1000],
            owner=actor[:120], created_by=user if getattr(user, "pk", None) else None, expires_at=scadenza)
        attive[chiave] = regola
        create.append(regola)
        if codice in ALERT_CONTROLLI:
            for alert in SecurityAlert.objects.filter(source=source, dedup_hash=_dedup(source, codice, r), status__in=ACTIVE_ALERT_STATUSES):
                try:
                    close_alert(alert, actor=actor, reason=f"Non segnalare più: {motivo}", outcome="accepted_risk", user=user)
                except Exception:  # noqa: BLE001 - transizione non ammessa: l'alert resta e si chiude alla lettura
                    logger.exception("Alert %s non chiuso dal «Non segnalare più»", alert.pk)
                    continue
                alert.refresh_from_db()
                _segna_fine_episodio(alert)
    return create


def persona_da_nome(nome: str):
    """(id, nome) della persona dell'anagrafica con questo nome e cognome (in qualunque ordine), o None se nessuna o più di una."""
    from core.legacy_models import AnagraficaDipendente

    parole = sorted(_nome_ditta(nome).split()) if nome else []
    if len(parole) < 2:
        return None
    trovati = [p for p in AnagraficaDipendente.objects.only("id", "nome", "cognome", "aliasusername")
               if sorted(_nome_ditta(f"{p.nome or ''} {p.cognome or ''}").split()) == parole]
    if len(trovati) != 1:
        return None
    p = trovati[0]
    return p.pk, f"{(p.nome or '').strip().title()} {(p.cognome or '').strip().title()}".strip() or str(p)


def confronto_pc(nome_pc: str, *, sec_assets=(), backup=None, intune=None) -> dict:
    """Scheda PC: asset del registro e utente secondo ogni fonte, con i disaccordi.

    Asset: collegamento del SOC (``SecurityAsset.hub_asset``), backup, Intune. Utente: utente principale di
    Intune (UPN → titolare nel Registro identità), assegnatario dell'asset (nome → anagrafica).
    """
    from security.models import IdentitaAccount as I

    fonti_asset = []
    for a in sec_assets:
        if getattr(a, "hub_asset_id", None):
            fonti_asset.append(("SOC", a.hub_asset))
    if backup and backup.get("asset"):
        fonti_asset.append(("Backup", backup["asset"]))
    if intune is not None and intune.asset_id:
        fonti_asset.append(("Intune", intune.asset))
    diversi = {a.pk for _, a in fonti_asset}
    asset = fonti_asset[0][1] if fonti_asset else None

    utenti = []
    if intune is not None and (intune.utente_upn or intune.utente_nome):
        r = titolare_di(I.TIPO_M365, intune.utente_upn) if intune.utente_upn else None
        pid = r.anagrafica_id if r is not None and r.titolare == I.TITOLARE_PERSONA else None
        utenti.append({"fonte": "Intune (utente principale)", "nome": intune.utente_nome or intune.utente_upn,
                       "account": intune.utente_upn, "persona_id": pid, "persona": r.titolare_testo if pid else ""})
    if asset is not None and asset.assignment_to:
        trovata = persona_da_nome(asset.assignment_to)
        utenti.append({"fonte": "Assegnatario dell'asset", "nome": asset.assignment_to, "account": "",
                       "persona_id": trovata[0] if trovata else None, "persona": trovata[1] if trovata else ""})
    persone = {u["persona_id"] for u in utenti if u["persona_id"]}
    nomi = {_nome_ditta(u["persona"] or u["nome"]) for u in utenti}
    disaccordo = len(utenti) > 1 and (len(persone) > 1 or (not persone and len(nomi) > 1)
                                      or (len(persone) == 1 and any(not u["persona_id"] for u in utenti) and len(nomi) > 1))
    proposta = next((u for u in utenti if u["fonte"].startswith("Intune") and u["persona_id"]), None)
    return {"fonti_asset": fonti_asset, "asset_diversi": len(diversi) > 1, "utenti": utenti,
            "utenti_diversi": disaccordo, "asset": asset, "proposta": proposta if disaccordo else None}
