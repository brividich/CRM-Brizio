import fnmatch
import json
import re

from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
from django.forms.models import model_to_dict

from security.models import (
    SecurityCenterSetting,
    SecurityConfigurationAuditLog,
    SecuritySourceConfig,
    SettingValueType,
)


REDACTED = "[redacted]"


SECURITY_CONFIG_PERMISSION_CODE = "security.config.view"


def can_manage_security_config(user):
    """Cancello della configurazione SOC.

    Riconosce tre titoli, in ordine di costo: `is_staff` e il permesso Django
    `security.manage_security_configuration` (i due ereditati dal progetto
    standalone Security-Center-AI, tenuti per compatibilita'), e il permesso
    canonico ACL v2 `security.config.view` — che e' lo stesso confine gia'
    applicato dall'`ACLMiddleware` alle rotte `/soc/admin/config/`. Senza il
    terzo, un amministratore del portale passava il middleware e si vedeva poi
    negare la pagina dalla view: nell'HUB i diritti si concedono via ACL v2, non
    via `is_staff`. Fail-closed: se l'ACL non e' interrogabile, si nega.
    """
    if not (user and getattr(user, "is_authenticated", False)):
        return False
    if user.is_staff or user.has_perm("security.manage_security_configuration"):
        return True

    from core.acl_v2 import evaluate_permission_code_access
    from core.legacy_utils import get_legacy_user

    try:
        decision = evaluate_permission_code_access(
            permission_code=SECURITY_CONFIG_PERMISSION_CODE,
            legacy_user=get_legacy_user(user),
            django_user=user,
        )
    except DatabaseError:
        return False
    return bool(decision.get("allowed"))


def can_configure_soc(request):
    """Cancello delle pagine della voce «Impostazioni» del SOC (configurazione, avvisi, letture...).

    Con il sistema dei ruoli acceso decide l'azione «impostazioni» della matrice
    (``core/permessi/impostazioni.py``), non «gestire»; spento resta
    ``can_manage_security_config``. La gestione operativa (CVE, rischi accettati,
    soppressioni dagli alert) resta su ``can_manage_security_config``.
    """
    from core.permessi.impostazioni import impostazioni_o

    return impostazioni_o(request, "soc", lambda r: can_manage_security_config(r.user))


def require_security_config_access(user):
    if not can_manage_security_config(user):
        raise PermissionDenied


_IMPOSTAZIONI = {"letto": 0.0, "righe": None, "firma": None, "verificato": 0.0}


def _firma_impostazioni():
    """(numero di righe, ultima modifica): cambia a ogni salvataggio o cancellazione, da qualunque processo."""
    from django.db.models import Count, Max

    agg = SecurityCenterSetting.objects.aggregate(n=Count("id"), ultima=Max("updated_at"))
    return agg["n"], agg["ultima"]


def _impostazioni() -> dict:
    """Tutte le impostazioni del SOC in una query, tenute ``SECURITY_SETTINGS_CACHE_SECONDS`` secondi.

    Le pagine del SOC leggono le impostazioni migliaia di volte (una per riga, per interruttore): una
    query ciascuna costava 3 ms in produzione, 17 s sulla pagina Vulnerabilità. Il salvataggio nello
    stesso processo svuota la copia subito (segnali in ``SecurityConfig.ready``). Gli altri processi
    (produzione: più processi Waitress dietro IIS, più il qcluster) confrontano al massimo ogni
    ``SECURITY_SETTINGS_VERIFICA_SECONDS`` secondi la firma della tabella (righe + ultima modifica) e
    rileggono se è cambiata: senza questo controllo, dopo «Salva» la pagina servita da un altro processo
    mostrava ancora i valori vecchi (es. nomi delle VLAN «che non si applicano»). Nei test la copia è spenta (0).
    """
    import time

    from django.conf import settings

    durata = getattr(settings, "SECURITY_SETTINGS_CACHE_SECONDS", 30)
    verifica = getattr(settings, "SECURITY_SETTINGS_VERIFICA_SECONDS", 2)
    adesso = time.monotonic()
    righe = _IMPOSTAZIONI["righe"]
    if righe is not None and durata > 0 and adesso - _IMPOSTAZIONI["letto"] <= durata:
        if adesso - _IMPOSTAZIONI["verificato"] < verifica:
            return righe
        firma = _firma_impostazioni()
        _IMPOSTAZIONI["verificato"] = adesso
        if firma == _IMPOSTAZIONI["firma"]:
            return righe
    tutte = list(SecurityCenterSetting.objects.values_list("key", "value", "value_type", "updated_at"))
    righe = {k: (v, t) for k, v, t, _u in tutte}
    firma = (len(tutte), max((u for *_r, u in tutte), default=None))  # stessa forma di _firma_impostazioni
    if durata > 0:
        _IMPOSTAZIONI.update(letto=adesso, righe=righe, firma=firma, verificato=adesso)
    return righe


def invalida_impostazioni(*args, **kwargs) -> None:
    _IMPOSTAZIONI["righe"] = None


def get_setting(key, default=None):
    import copy

    riga = _impostazioni().get(key)
    if riga is None:
        return default
    # copia: un elenco o un dizionario modificato da chi legge non deve cambiare la copia condivisa
    return _coerce_value(copy.deepcopy(riga[0]), riga[1], default)


def set_setting(key, value, actor=None, **defaults):
    setting, created = SecurityCenterSetting.objects.get_or_create(
        key=key,
        defaults={
            "value": value,
            "value_type": defaults.get("value_type", _infer_value_type(value)),
            "category": defaults.get("category", "general"),
            "description": defaults.get("description", ""),
            "is_secret": defaults.get("is_secret", False),
            "updated_by": actor if getattr(actor, "is_authenticated", False) else None,
        },
    )
    if created:
        audit_config_change(actor, "create", setting, "value", "", _audit_value(value, setting.is_secret))
        return setting
    old_value = setting.value
    setting.value = value
    if "value_type" in defaults:
        setting.value_type = defaults["value_type"]
    if "category" in defaults:
        setting.category = defaults["category"]
    if "description" in defaults:
        setting.description = defaults["description"]
    if "is_secret" in defaults:
        setting.is_secret = defaults["is_secret"]
    if getattr(actor, "is_authenticated", False):
        setting.updated_by = actor
    setting.save()
    audit_config_change(actor, "update", setting, "value", _audit_value(old_value, setting.is_secret), _audit_value(value, setting.is_secret))
    return setting


def get_bool_setting(key, default=False):
    return bool(get_setting(key, default))


def get_int_setting(key, default=0):
    try:
        return int(get_setting(key, default))
    except (TypeError, ValueError):
        return default


def get_float_setting(key, default=0.0):
    try:
        return float(get_setting(key, default))
    except (TypeError, ValueError):
        return default


def get_json_setting(key, default=None):
    value = get_setting(key, default if default is not None else {})
    return value if isinstance(value, (dict, list)) else default


def source_matches_sample(source_config, sender="", subject="", body=""):
    sender_subject_body = f"{sender or ''}\n{subject or ''}\n{body or ''}"
    sender_ok = _matches_any(source_config.mailbox_sender_patterns, sender)
    subject_ok = _matches_any(source_config.mailbox_subject_patterns, subject)
    if not source_config.mailbox_sender_patterns and not source_config.mailbox_subject_patterns:
        metadata = source_config.metadata_json or {}
        tokens = metadata.get("match_tokens", [])
        return _matches_any(tokens, sender_subject_body)
    return sender_ok and subject_ok if source_config.mailbox_sender_patterns and source_config.mailbox_subject_patterns else sender_ok or subject_ok


def audit_model_form_changes(actor, instance, old_data, new_data, request=None, secret_fields=None):
    secret_fields = set(secret_fields or [])
    changed = False
    for field, new_value in new_data.items():
        old_value = old_data.get(field)
        if old_value != new_value:
            changed = True
            audit_config_change(
                actor,
                "update",
                instance,
                field,
                _audit_value(old_value, field in secret_fields),
                _audit_value(new_value, field in secret_fields),
                request=request,
            )
    return changed


def snapshot_instance(instance):
    return model_to_dict(instance)


def audit_config_change(actor, action, instance, field_name="", old_value="", new_value="", request=None):
    SecurityConfigurationAuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        model_name=instance.__class__.__name__,
        object_id=str(getattr(instance, "pk", "") or ""),
        object_repr=str(instance)[:255],
        field_name=field_name,
        old_value=_to_audit_text(old_value),
        new_value=_to_audit_text(new_value),
        request_ip=_request_ip(request),
        user_agent=(request.META.get("HTTP_USER_AGENT", "")[:1000] if request else ""),
    )


def masked_setting_value(setting):
    return "********" if setting.is_secret and setting.value not in ("", None) else setting.value


def _matches_any(patterns, value):
    value = value or ""
    for pattern in patterns or []:
        pattern = str(pattern or "").strip()
        if not pattern:
            continue
        if pattern.startswith("regex:"):
            if re.search(pattern[6:], value, re.I):
                return True
        elif fnmatch.fnmatch(value.lower(), pattern.lower()):
            return True
        elif pattern.lower() in value.lower():
            return True
    return False


def _coerce_value(value, value_type, default):
    try:
        if value_type == SettingValueType.BOOL:
            if isinstance(value, bool):
                return value
            return str(value).lower() in {"1", "true", "yes", "on"}
        if value_type == SettingValueType.INT:
            return int(value)
        if value_type == SettingValueType.FLOAT:
            return float(value)
        if value_type == SettingValueType.JSON:
            return value if isinstance(value, (dict, list)) else json.loads(value)
        return "" if value is None else str(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def _infer_value_type(value):
    if isinstance(value, bool):
        return SettingValueType.BOOL
    if isinstance(value, int):
        return SettingValueType.INT
    if isinstance(value, float):
        return SettingValueType.FLOAT
    if isinstance(value, (dict, list)):
        return SettingValueType.JSON
    return SettingValueType.STRING


def _audit_value(value, is_secret=False):
    return REDACTED if is_secret else value


def _to_audit_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value[:2000]
    return json.dumps(value, default=str, sort_keys=True)[:2000]


def _request_ip(request):
    if not request:
        return None
    from core.net import client_ip

    return client_ip(request)


def source_config_for_parser(parser_name):
    return SecuritySourceConfig.objects.filter(parser_name=parser_name, enabled=True).first()
