"""Righe per l'archivio che non arrivano da un raccoglitore: Microsoft 365 / Entra ID e audit del portale.

Due fonti «virtuali» (PROGETTO §4), una per tipo, create a mano in Fonti come le altre:

- **Microsoft 365** (``FonteLog.TIPO_M365``): nessuna chiamata Graph in più. Il SOC legge già
  ``auditLogs/directoryAudits`` e ``auditLogs/signIns`` (``security.services.entra_signals``); con la fonte
  attiva quelle stesse righe passano da :func:`da_entra_audit` e :func:`da_entra_accessi`, che tengono solo:
  le modifiche amministrative (ruoli, utenti, gruppi, criteri, app, directory) e, tra gli accessi, quelli
  non riusciti, quelli degli amministratori e quelli da un Paese mai visto per l'account.
- **NOVICROM HUB** (``FonteLog.TIPO_HUB``): ogni giro del ciclo (:func:`accoda_hub`) rilegge ``core.AuditLog``
  dopo l'ultimo id letto e tiene solo le operazioni amministrative (:func:`amministrativa`): moduli di
  amministrazione e permessi, modifiche a utenti, gruppi e permessi, accessi degli amministratori del portale,
  accessi al portale non riusciti, impersonazioni.

Dati minimi: chi, cosa, su cosa, quando, da dove, esito; dei dati cambiati solo i nomi dei campi, mai i valori.
Il portale scrive solo la coda :class:`~registro_log.models.RigaEsterna`; il raccoglitore (unico scrittore
dell'archivio) la preleva, la classifica (``regole.classifica_m365`` / ``regole.classifica_hub``), la scrive
nel file del suo flusso e la segna come archiviata. Se il raccoglitore è fermo la coda aspetta.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from datetime import timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

LOTTO = 500
HUB_PER_GIRO = 2000
HUB_PRIMA_VOLTA_ORE = 24
CHIAVE_CURSORE_HUB = "registro_log.hub_ultimo"  # «*_ultimo»: cursore di un task, fuori dall'audit (audit_policy)

# directoryAudits: categorie amministrative tenute nel registro.
CATEGORIE_AUDIT_M365 = {"rolemanagement", "usermanagement", "groupmanagement", "policy", "directorymanagement",
                        "applicationmanagement", "administrativeunit", "devicemanagement"}
# Codici di signIns che non sono un tentativo fallito ma un passaggio intermedio (MFA chiesta, «resta connesso»…).
INTERRUZIONI_ENTRA = {50140, 50074, 50076, 50158, 50199, 50125, 50072, 16000, 16001, 50097, 50129, 81010, 81012}

# Audit del portale: moduli tutti amministrativi e modelli i cui cambi sono operazioni amministrative.
MODULI_ADMIN_HUB = {"admin_portale", "permessi", "admin"}
MODELLI_ADMIN_HUB = {
    "auth": None,  # User, Group, Permission: tutti
    "core": {"UserPermissionOverride", "PermissionDefinition", "RolePermissionGrant", "UserPermissionGrant",
             "RoutePermissionBinding", "AccessGroup", "AccessGroupMembership", "GroupPermissionGrant",
             "RuoloPermessoModulo", "EccezionePermessoPersona", "PresetPermessiModulo", "NavigationRoleAccess",
             "SiteConfig", "LoginBanner"},
    "security": {"SecurityCenterSetting"},
}
AZIONI_SEMPRE_HUB = {"login_fallito"}


def fonte(tipo: str):
    """La fonte attiva di quel tipo, o None: senza fonte attiva (o con la raccolta spenta) nulla va nel registro."""
    from .models import FonteLog, Impostazioni

    if not Impostazioni.corrente().attivo:
        return None
    return FonteLog.objects.filter(tipo=tipo, attiva=True).order_by("pk").first()


def _quando(testo) -> object:
    q = parse_datetime(str(testo or "")) if testo else None
    if q is None:
        return timezone.now()
    return q if timezone.is_aware(q) else timezone.make_aware(q, dt_timezone.utc)


def accoda(f, chiave: str, quando, dati: dict) -> bool:
    """Una riga in coda per l'archivio. Idempotente sulla ``chiave`` (vincolo unico): mai doppioni."""
    from .models import RigaEsterna

    chiave = chiave[:120]
    if RigaEsterna.objects.filter(chiave=chiave).exists():
        return False
    try:
        with transaction.atomic(using=RigaEsterna.objects.db):
            RigaEsterna.objects.create(fonte_id=f.pk, chiave=chiave, quando=quando, dati=dati)
    except IntegrityError:
        return False  # scritta nel frattempo da un altro giro
    return True


def _letta(f, n: int) -> None:
    """La fonte virtuale ha appena portato ``n`` righe: stato «letta» come le fonti vere."""
    from .models import FonteLog

    ora = timezone.now()
    campi = {"stato": FonteLog.STATO_OK, "ultima_lettura_il": ora, "ultimo_errore": ""}
    if n:
        campi["ultimo_evento_il"] = ora
    FonteLog.objects.filter(pk=f.pk).update(**campi)


# ── Microsoft 365 ────────────────────────────────────────────────────────────


def _nome_breve(account: str) -> str:
    return (account or "").split("\\")[-1].split("@")[0].strip().lower()


def da_entra_audit(righe: list[dict]) -> int:
    """directoryAudits già letti dal SOC → righe amministrative per il registro. Mai un'eccezione verso il SOC."""
    try:
        f = fonte("m365")
        if f is None:
            return 0
        from security.services import entra_signals

        messe = 0
        for r in righe or []:
            categoria = str(r.get("category") or "")
            if categoria.lower() not in CATEGORIE_AUDIT_M365 or not r.get("id"):
                continue
            attivita = str(r.get("activityDisplayName") or "")[:200]
            sensibile = entra_signals.classifica(attivita)
            chi = r.get("initiatedBy") or {}
            dati = {
                "m365": "audit", "id": str(r["id"])[:80], "t": str(r.get("activityDateTime") or ""),
                "attivita": attivita, "categoria": categoria[:60], "esito": str(r.get("result") or "")[:20],
                "autore": entra_signals._autore(r), "da_app": bool(chi.get("app") and not chi.get("user")),
                "target": entra_signals._nomi_target(r),
                "proprieta": sorted({str(p.get("displayName") or "")[:60] for t in (r.get("targetResources") or [])
                                     if isinstance(t, dict) for p in (t.get("modifiedProperties") or [])
                                     if isinstance(p, dict) and p.get("displayName")})[:10],
                "sensibile": bool(sensibile and sensibile[1] in ("critical", "high")),
            }
            messe += accoda(f, f"m365a|{dati['id']}", _quando(dati["t"]), dati)
        _letta(f, messe)
        return messe
    except Exception:  # noqa: BLE001 - il registro non deve fermare il SOC
        logger.exception("Registro accessi: modifiche di Microsoft 365 non accodate")
        return 0


def _paese_nuovo(account: str, paese: str, quando) -> bool:
    """True se l'account non era mai entrato da quel Paese. Il primo Paese visto di un account è la sua base."""
    from .models import PaeseAccesso

    if not (account and paese):
        return False
    noto = PaeseAccesso.objects.filter(account=account, paese=paese).first()
    if noto is not None:
        if quando > noto.ultimo_il:
            PaeseAccesso.objects.filter(pk=noto.pk).update(ultimo_il=quando)
        return False
    primo = not PaeseAccesso.objects.filter(account=account).exists()
    try:
        with transaction.atomic(using=PaeseAccesso.objects.db):
            PaeseAccesso.objects.create(account=account, paese=paese, primo_il=quando, ultimo_il=quando)
    except IntegrityError:
        return False
    return not primo


def da_entra_accessi(righe: list[dict], privilegiati=None) -> int:
    """signIns già letti dal SOC → accessi non riusciti, degli amministratori o da un Paese nuovo."""
    try:
        f = fonte("m365")
        if f is None:
            return 0
        if privilegiati is None:
            from .raccoglitore import privilegiati as _privilegiati

            privilegiati = _privilegiati()
        messe = 0
        for r in sorted(righe or [], key=lambda x: str(x.get("createdDateTime") or "")):
            upn = str(r.get("userPrincipalName") or "").lower()
            if not upn or not r.get("id"):
                continue
            stato = r.get("status") or {}
            try:
                errore = int(stato.get("errorCode") or 0)
            except (TypeError, ValueError):
                errore = 0
            if errore in INTERRUZIONI_ENTRA:
                continue
            luogo = r.get("location") or {}
            paese = str(luogo.get("countryOrRegion") or "").upper()[:8]
            quando = _quando(r.get("createdDateTime"))
            admin = _nome_breve(upn) in privilegiati or upn in privilegiati
            nuovo = not errore and _paese_nuovo(upn, paese, quando)
            if not (errore or admin or nuovo):
                continue
            dati = {
                "m365": "signin", "id": str(r["id"])[:80], "t": str(r.get("createdDateTime") or ""), "upn": upn[:255],
                "app": str(r.get("appDisplayName") or "")[:80], "client": str(r.get("clientAppUsed") or "")[:60],
                "ip": str(r.get("ipAddress") or "")[:60], "paese": paese, "citta": str(luogo.get("city") or "")[:60],
                "errore": errore, "motivo": str(stato.get("failureReason") or "")[:200], "admin": admin,
                "paese_nuovo": nuovo,
            }
            messe += accoda(f, f"m365s|{dati['id']}", quando, dati)
        _letta(f, messe)
        return messe
    except Exception:  # noqa: BLE001 - il registro non deve fermare il SOC
        logger.exception("Registro accessi: accessi a Microsoft 365 non accodati")
        return 0


# ── NOVICROM HUB ─────────────────────────────────────────────────────────────


def _admin_portale(username: str, cache: dict) -> bool:
    nome = (username or "").strip().lower()
    if not nome:
        return False
    if nome not in cache:
        from django.contrib.auth import get_user_model
        from django.db.models import Q

        User = get_user_model()
        cache[nome] = User.objects.filter(username__iexact=nome).filter(Q(is_superuser=True) | Q(is_staff=True)).exists()
    return cache[nome]


def amministrativa(log, cache: dict | None = None) -> bool:
    """Una riga di ``core.AuditLog`` è un'operazione amministrativa da portare nel registro?"""
    cache = {} if cache is None else cache
    dettaglio = log.dettaglio if isinstance(log.dettaglio, dict) else {}
    azione, modulo = (log.azione or ""), (log.modulo or "")
    if modulo == "registro_log":
        return False  # già nel flusso «consultazioni» (consultazioni.registra)
    if azione in AZIONI_SEMPRE_HUB or "impersonat" in azione:
        return True
    if azione == "login_ok":
        return _admin_portale(str(dettaglio.get("username") or log.utente_display or ""), cache)
    if modulo in MODULI_ADMIN_HUB:
        return True
    if azione.startswith("auto_") and modulo in MODELLI_ADMIN_HUB:
        if "registro_log." in str(dettaglio.get("oggetto") or ""):
            return False  # stato tecnico del registro stesso (es. il cursore di questa lettura)
        modelli = MODELLI_ADMIN_HUB[modulo]
        return modelli is None or str(dettaglio.get("model") or "") in modelli
    return False


def riga_hub(log, cache: dict | None = None) -> dict:
    """I dati minimi di una riga di audit: mai i valori cambiati, solo i nomi dei campi."""
    dettaglio = log.dettaglio if isinstance(log.dettaglio, dict) else {}
    campi = dettaglio.get("modifiche") or dettaglio.get("nuovi_valori") or dettaglio.get("valori") or {}
    nomi_campi = sorted(campi)[:20] if isinstance(campi, dict) else sorted(dettaglio.get("campi") or [])[:20]
    utente = str(dettaglio.get("username") or "") if log.azione in ("login_ok", "login_fallito") else ""
    utente = utente or log.utente_display or ""
    return {
        "hub": (log.azione or "")[:100], "id": log.pk, "t": log.created_at.isoformat(timespec="seconds"),
        "utente": utente[:150], "ip": str(log.ip_address or dettaglio.get("ip") or "")[:64], "modulo": (log.modulo or "")[:100],
        "modello": str(dettaglio.get("model") or "")[:100], "oggetto": str(dettaglio.get("oggetto") or log.oggetto_id or "")[:200],
        "campi": [str(c)[:60] for c in nomi_campi],
        "admin": _admin_portale(utente, cache if cache is not None else {}) if log.azione == "login_fallito" else True,
    }


def accoda_hub() -> int:
    """Le operazioni amministrative di ``core.AuditLog`` dopo l'ultimo id letto (ciclo, ogni 5 minuti)."""
    from core.models import AuditLog, SiteConfig

    f = fonte("hub")
    if f is None:
        return 0
    try:
        cursore = int(SiteConfig.get(CHIAVE_CURSORE_HUB, "") or 0)
    except (TypeError, ValueError):
        cursore = 0
    qs = AuditLog.objects.order_by("id")
    if cursore:
        qs = qs.filter(pk__gt=cursore)
    else:  # prima volta: solo le ultime 24 ore
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(hours=HUB_PRIMA_VOLTA_ORE))
    cache: dict = {}
    messe, ultimo = 0, cursore
    for log in qs[:HUB_PER_GIRO]:
        ultimo = log.pk
        if amministrativa(log, cache):
            messe += accoda(f, f"hub|{log.pk}", log.created_at, riga_hub(log, cache))
    if ultimo != cursore:
        SiteConfig.objects.update_or_create(chiave=CHIAVE_CURSORE_HUB, defaults={"valore": str(ultimo)})
    _letta(f, messe)
    return messe


# ── Coda verso l'archivio (lato raccoglitore) ────────────────────────────────


def da_archiviare(escludi=(), quante: int = LOTTO) -> list:
    """Le righe non ancora nell'archivio, le più vecchie prima (per il raccoglitore)."""
    from .models import RigaEsterna

    qs = RigaEsterna.objects.filter(archiviata_il__isnull=True)
    if escludi:
        qs = qs.exclude(pk__in=list(escludi))
    return list(qs.order_by("id")[:quante])


def segna_archiviate(scritte) -> int:
    """``scritte`` = [(id, giorno, riga)] già su disco: le segna come archiviate."""
    from .models import RigaEsterna

    ora = timezone.now()
    for pk, giorno, riga in scritte:
        RigaEsterna.objects.filter(pk=pk).update(archiviata_il=ora, archivio_giorno=giorno, archivio_riga=riga)
    return len(scritte)


def in_attesa() -> int:
    from .models import RigaEsterna

    return RigaEsterna.objects.filter(archiviata_il__isnull=True).count()


def pulisci() -> int:
    """Toglie dalla coda le righe già archiviate da più di ``GIORNI_TENUTI`` giorni."""
    from .models import RigaEsterna

    limite = timezone.now() - timedelta(days=RigaEsterna.GIORNI_TENUTI)
    tolte = 0
    while True:
        ids = list(RigaEsterna.objects.filter(archiviata_il__lt=limite).values_list("pk", flat=True)[:5000])
        if not ids:
            return tolte
        tolte += RigaEsterna.objects.filter(pk__in=ids).delete()[0]
