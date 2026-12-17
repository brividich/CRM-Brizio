from __future__ import annotations

from dataclasses import dataclass
import logging
from urllib.parse import urlsplit

from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.urls import NoReverseMatch, reverse

from core.acl_v2 import (
    evaluate_legacy_permission_code_compat,
    normalize_permission_code,
    resolve_canonical_target,
)
from core.legacy_cache import normalize_legacy_path
from core.module_registry import navigation_code_label_map
from core.models import (
    ModuleCategory,
    NavigationItem,
    NavigationRoleAccess,
    NavigationSnapshot,
    RolePermissionGrant,
    UserNavigationOverride,
    UserPermissionGrant,
)


NAV_REGISTRY_VERSION_KEY = "nav_registry_version"
_DEFAULT_VERSION = 1
_NAV_CACHE_TTL = 300
_NAV_LOG_ONCE_TTL_SECONDS = 300
logger = logging.getLogger(__name__)


@dataclass
class NavigationNode:
    label: str
    href: str
    active: bool
    order_hint: int
    coming: bool
    legacy_url: str
    modulo: str
    codice: str
    icon: str = ""
    group: str = ""
    active_patterns: str = ""
    description: str = ""
    category_color: str = ""
    category_key: str = ""
    category_label: str = ""
    category_icon: str = ""
    category_order: int = 0
    new_tab: bool = False
    scorciatoie: tuple = ()


def _safe_int(value, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return default


_MEMO_VERSIONE = ("nav_registry", "versione")


def _memo_richiesta() -> dict | None:
    """Memoria della richiesta GET/HEAD in corso: la versione del menu si legge una volta per pagina
    (in produzione la cache è una tabella SQL e ogni lettura è una query)."""
    try:
        from core.acl_resolver import memo_attiva

        return memo_attiva()
    except Exception:
        return None


def get_navigation_registry_version() -> int:
    memo = _memo_richiesta()
    if memo is not None:
        nota = memo.get(_MEMO_VERSIONE)
        if nota is not None:
            return nota
    versione = _leggi_versione_registro()
    if memo is not None:
        memo[_MEMO_VERSIONE] = versione
    return versione


def _leggi_versione_registro() -> int:
    cached = cache.get(NAV_REGISTRY_VERSION_KEY)
    if isinstance(cached, int) and cached > 0:
        return cached
    cache.add(NAV_REGISTRY_VERSION_KEY, _DEFAULT_VERSION, timeout=None)
    cached = cache.get(NAV_REGISTRY_VERSION_KEY)
    if isinstance(cached, int) and cached > 0:
        return cached
    cache.set(NAV_REGISTRY_VERSION_KEY, _DEFAULT_VERSION, timeout=None)
    return _DEFAULT_VERSION


def bump_navigation_registry_version() -> int:
    memo = _memo_richiesta()
    if memo is not None:  # chi cambia il menu dentro una GET rilegge la versione vera
        memo.pop(_MEMO_VERSIONE, None)
    try:
        return int(cache.incr(NAV_REGISTRY_VERSION_KEY))
    except Exception:
        next_value = _leggi_versione_registro() + 1
        cache.set(NAV_REGISTRY_VERSION_KEY, next_value, timeout=None)
        return next_value


def _versioned_key(base: str) -> str:
    return f"{base}:v{get_navigation_registry_version()}"


# Campi "di codice" di NavigationItem: li decide il modulo e si possono riallineare.
# Tutti gli altri (label, order, icon, visibilita', categoria, gruppo, descrizione)
# sono dell'utente: Navigation Builder e `riorganizza_topbar` non vanno annullati.
NAV_CODE_FIELDS = frozenset({"route_name", "url_path", "section", "required_permission_code", "parent_code", "active_patterns"})


def ensure_navigation_item(code: str, defaults: dict) -> tuple[NavigationItem, bool]:
    """Seed idempotente di una voce, per i bootstrap che girano a ogni avvio.

    Alla creazione usa tutti i `defaults`; su una voce esistente aggiorna solo i
    campi di codice (`NAV_CODE_FIELDS`). Sostituisce `update_or_create`, che a ogni
    riavvio riportava etichetta, ordine e visibilita' ai valori del modulo.
    Ritorna (voce, cambiata).
    """
    item, created = NavigationItem.objects.get_or_create(code=code, defaults=defaults)
    if created:
        return item, True
    updates = [
        field for field, value in defaults.items()
        if field in NAV_CODE_FIELDS and getattr(item, field) != value
    ]
    for field in updates:
        setattr(item, field, defaults[field])
    if updates:
        item.save(update_fields=[*updates, "updated_at"])
    return item, bool(updates)


def _log_nav_warning_once(cache_key: str, message: str, **extra) -> None:
    throttle_key = f"navigation_registry:warning:{cache_key}"
    try:
        if not cache.add(throttle_key, 1, timeout=_NAV_LOG_ONCE_TTL_SECONDS):
            return
    except Exception:
        pass
    logger.warning(message, extra=extra)


def _path_variants(path: str) -> set[str]:
    norm = normalize_legacy_path(path)
    variants = {norm}
    if norm == "/":
        variants.add("/dashboard")
    elif norm == "/dashboard":
        variants.add("/")
    return variants


def _resolve_item_href(item: NavigationItem) -> tuple[str, bool]:
    route_name = (item.route_name or "").strip()
    if route_name:
        try:
            return reverse(route_name), False
        except NoReverseMatch:
            _log_nav_warning_once(
                cache_key=f"invalid-route:{item.code}:{route_name}",
                message="NavigationItem non risolvibile su route_name: fallback a coming_admin.",
                item_id=int(item.id),
                item_code=item.code,
                route_name=route_name,
            )
            return reverse("coming_admin"), True
    url_path = (item.url_path or "").strip()
    if url_path:
        return url_path, False
    _log_nav_warning_once(
        cache_key=f"missing-target:{item.code}",
        message="NavigationItem privo di route_name/url_path: fallback a coming_admin.",
        item_id=int(item.id),
        item_code=item.code,
    )
    return reverse("coming_admin"), True


# Stati del permesso di una voce, mostrati anche nel Navigation Builder.
PERMESSO_DALLA_PAGINA = "pagina"
PERMESSO_ESPLICITO = "esplicito"
PERMESSO_ESPLICITO_IGNORATO = "esplicito_ignorato"
PERMESSO_ESPLICITO_E_PAGINA = "esplicito_e_pagina"
PERMESSO_ASSENTE = "assente"


def _bound_permission_codes(target_cache: dict) -> frozenset[str]:
    """Permessi che proteggono almeno una pagina (binding di rotta attivo)."""
    cache_key = "bound_codes"
    if cache_key not in target_cache:
        from core.models import RoutePermissionBinding

        try:
            codes = RoutePermissionBinding.objects.filter(is_active=True).values_list("permission_id", flat=True)
            target_cache[cache_key] = frozenset(normalize_permission_code(str(c or "")) for c in codes)
        except DatabaseError:
            target_cache[cache_key] = frozenset()
    return target_cache[cache_key]


def _target_permission_code(item: NavigationItem, *, target_cache: dict) -> str:
    """Permesso con cui il middleware protegge la pagina a cui porta la voce."""
    route_name = str(item.route_name or "").strip()
    if route_name:
        cache_key = f"route:{route_name.lower()}"
        if cache_key not in target_cache:
            resolved = resolve_canonical_target(route_name=route_name)
            binding = resolved.get("binding") or {}
            target_cache[cache_key] = normalize_permission_code(str(binding.get("permission_code") or ""))
        return target_cache[cache_key]

    url_path = str(item.url_path or "").strip()
    if url_path:
        normalized_path = normalize_legacy_path(urlsplit(url_path).path or url_path or "/")
        cache_key = f"path:{normalized_path}"
        if cache_key not in target_cache:
            resolved = resolve_canonical_target(path=normalized_path)
            binding = resolved.get("binding") or {}
            target_cache[cache_key] = normalize_permission_code(str(binding.get("permission_code") or ""))
        return target_cache[cache_key]
    return ""


def _item_permission_info(item: NavigationItem, *, target_cache: dict) -> dict:
    """Quale permesso decide la voce e perche'.

    Il menu deve dire si' o no come la pagina: decide il permesso della rotta.
    Il permission code esplicito resta valido quando protegge davvero qualche
    pagina (restringe la voce, es. «Impostazioni HR» su una rotta larga: allora
    servono entrambi, cosi' la voce non porta a un 403) o quando la voce non
    porta a una pagina protetta. Un code esplicito che non
    protegge nessuna pagina (residuo del bootstrap legacy, ``legacy.*``) la
    matrice dei ruoli non lo concede mai: la voce sparirebbe a chi apre la
    pagina, quindi si ignora.

    Vale con il sistema dei ruoli acceso; spento, il menu resta alle regole
    storiche (esplicito, altrimenti la rotta).
    """
    explicit = normalize_permission_code(str(item.required_permission_code or ""))
    target = _target_permission_code(item, target_cache=target_cache)
    if explicit and target and explicit != target:
        if explicit in _bound_permission_codes(target_cache):
            # Restringe la voce, ma la pagina deve comunque lasciar entrare.
            effective, stato, codes = explicit, PERMESSO_ESPLICITO_E_PAGINA, [explicit, target]
        else:
            effective, stato, codes = target, PERMESSO_ESPLICITO_IGNORATO, [target]
    elif explicit:
        effective, stato, codes = explicit, PERMESSO_ESPLICITO, [explicit]
    elif target:
        effective, stato, codes = target, PERMESSO_DALLA_PAGINA, [target]
    else:
        effective, stato, codes = "", PERMESSO_ASSENTE, []
    return {"explicit": explicit, "target": target, "effective": effective, "stato": stato, "codes": codes}


def _item_required_permission_code(
    item: NavigationItem,
    *,
    target_cache: dict,
) -> str:
    from core.permessi.motore import sistema_ruoli_attivo

    info = _item_permission_info(item, target_cache=target_cache)
    if sistema_ruoli_attivo():
        return info["effective"]
    return info["explicit"] or info["target"]


def resolve_navigation_item_permission_code(item: NavigationItem) -> str:
    """Restituisce il permission code canonico associato alla voce di navigazione."""
    return _item_required_permission_code(item, target_cache={})


def is_external_navigation_item(item: NavigationItem) -> bool:
    """Link a un sito esterno (https://…): nessuna pagina del portale lo protegge."""
    return not str(item.route_name or "").strip() and str(item.url_path or "").strip().lower().startswith(("http://", "https://"))


def describe_navigation_items_permission(items) -> dict[int, dict]:
    """``item.id`` -> esplicito, pagina, effettivo e stato (per il Navigation Builder)."""
    target_cache: dict = {}
    return {int(item.id): _item_permission_info(item, target_cache=target_cache) for item in items}


def _compiled_items_for_role(
    *,
    role_id: int | None,
    is_admin: bool,
    section: str,
    legacy_user_id: int | None = None,
) -> list[dict]:
    role_key = role_id if role_id is not None else 0
    user_key = legacy_user_id if legacy_user_id is not None else 0
    cache_key = _versioned_key(
        f"nav_registry:role:{role_key}:user:{user_key}:admin:{1 if is_admin else 0}:section:{section}"
    )
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    qs = NavigationItem.objects.filter(section=section, is_visible=True, is_enabled=True).select_related("category").order_by("order", "id")
    items = list(qs)
    item_ids = [int(item.id) for item in items]
    access_rows = list(NavigationRoleAccess.objects.filter(item_id__in=item_ids))

    access_map: dict[int, dict[int, bool]] = {}
    for row in access_rows:
        access_map.setdefault(int(row.item_id), {})[int(row.legacy_role_id)] = bool(row.can_view)

    from core.permessi.motore import sistema_ruoli_attivo

    # Con i ruoli del portale attivi il ruolo legacy non concede voci di menu.
    ruoli_attivi = sistema_ruoli_attivo()
    role_grants_map: dict[str, bool] = {}
    if role_id is not None and not ruoli_attivi:
        role_grants_map = {
            normalize_permission_code(str(row.permission_id or "")): bool(row.enabled)
            for row in RolePermissionGrant.objects.filter(legacy_role_id=int(role_id))
            if str(row.permission_id or "").strip()
        }

    user_grants_map: dict[str, bool] = {}
    if legacy_user_id is not None:
        user_grants_map = {
            normalize_permission_code(str(row.permission_id or "")): bool(row.enabled)
            for row in UserPermissionGrant.objects.filter(legacy_user_id=int(legacy_user_id))
            if str(row.permission_id or "").strip()
        }

    from core.acl_resolver import group_grants_map

    # I gruppi stanno fra l'override utente e il ruolo, come nel risolutore:
    # la mappa arriva gia' risolta per priorita'.
    group_map: dict[str, bool] = group_grants_map(legacy_user_id)

    def _code_allowed(code: str) -> bool:
        # Stessa precedenza del risolutore: utente, gruppi, ruolo, poi compat.
        if code in user_grants_map:
            return bool(user_grants_map[code])
        if code in group_map:
            return bool(group_map[code])
        if code in role_grants_map:
            return bool(role_grants_map[code])
        if ruoli_attivi:
            return False
        legacy_compat = evaluate_legacy_permission_code_compat(
            permission_code=code,
            legacy_role_id=role_id,
            legacy_user_id=legacy_user_id,
        )
        return bool(legacy_compat and legacy_compat.get("enabled", False))

    compiled: list[dict] = []
    label_overrides = navigation_code_label_map(surface="menu")
    target_cache: dict = {}
    for item in items:
        permission_info = _item_permission_info(item, target_cache=target_cache)
        if ruoli_attivi:
            required_permission_code = permission_info["effective"]
            required_codes = permission_info["codes"]
        else:
            # Sistema spento: regole storiche, decide il code esplicito se c'e'.
            required_permission_code = permission_info["explicit"] or permission_info["target"]
            required_codes = [required_permission_code] if required_permission_code else []
        if not is_admin:
            if required_permission_code:
                allowed = all(_code_allowed(code) for code in required_codes)
            elif ruoli_attivi:
                # Con i ruoli del portale il ruolo legacy non concede nulla:
                # una voce senza permesso la vedono solo gli amministratori,
                # tranne i link esterni (nessuna pagina del portale dietro).
                allowed = is_external_navigation_item(item)
            else:
                item_access = access_map.get(int(item.id), {})
                allowed = bool(role_id is not None and item_access.get(int(role_id), False))
            if not allowed:
                continue
        href, coming = _resolve_item_href(item)
        normalized_code = str(item.code or "").strip().lower()
        compiled.append(
            {
                "id": int(item.id),
                "code": item.code,
                "label": label_overrides.get(normalized_code, item.label),
                "href": href,
                "order": _safe_int(item.order, 100),
                "coming": coming,
                "route_name": item.route_name,
                "url_path": item.url_path,
                "required_permission_code": required_permission_code,
                "parent_code": item.parent_code or "",
                "icon": item.icon or "",
                "group": item.group or "",
                "active_patterns": item.active_patterns or "",
                "description": item.description or "",
                "scorciatoie": list(item.scorciatoie or []) if isinstance(item.scorciatoie, list) else [],
                "category_color": (item.category.topbar_color if item.category_id and item.category else ""),
                "category_key": (item.category.key if item.category_id and item.category else ""),
                "category_label": (item.category.label if item.category_id and item.category else ""),
                "category_icon": (item.category.icon if item.category_id and item.category else ""),
                "category_order": (item.category.order if item.category_id and item.category else 0),
                "new_tab": bool(item.open_in_new_tab),
            }
        )
    # ── Dedup guard (stesso target) ──────────────────────────────────────────
    # Se esistono più NavigationItem con lo stesso target (route_name o url_path)
    # nella stessa sezione (es. da bootstrap legacy eseguito più volte), teniamo
    # solo il primo incontrato (ordine asc → id asc) e logghiamo un warning.
    seen_targets: set[str] = set()
    deduped: list[dict] = []
    for node in compiled:
        target = (node.get("route_name") or "").strip() or (node.get("url_path") or "").strip()
        if not target:
            deduped.append(node)
            continue
        if target in seen_targets:
            logger.warning(
                "navigation_registry: voce duplicata ignorata (section=%s target=%s code=%s id=%s) "
                "— eseguire 'python manage.py deduplicate_nav' per rimuovere i duplicati dal DB.",
                section,
                target,
                node.get("code"),
                node.get("id"),
            )
            continue
        seen_targets.add(target)
        deduped.append(node)
    compiled = deduped

    # ── Dedup guard (stessa etichetta, topbar flat) ──────────────────────────
    # Se la sezione è topbar e ci sono più voci con la stessa etichetta E prive
    # di categoria, teniamo solo la prima (ordine asc → id asc). Causa tipica:
    # bootstrap_from_legacy crea un item per ogni pulsante legacy dello stesso
    # modulo, tutti con la stessa etichetta ma route diverse.
    # Fix: eseguire 'python manage.py deduplicate_nav --by-label' per pulire il DB.
    if section == "topbar":
        seen_labels: set[str] = set()
        label_deduped: list[dict] = []
        for node in compiled:
            if node.get("category_key"):
                # Voci con categoria: nessun dedup per etichetta (gruppi dropdown)
                label_deduped.append(node)
                continue
            label_key = str(node.get("label") or "").strip().lower()
            if label_key and label_key in seen_labels:
                logger.warning(
                    "navigation_registry: topbar flat label duplicata ignorata "
                    "(label=%r code=%s id=%s) — eseguire "
                    "'python manage.py deduplicate_nav --by-label' per pulire il DB.",
                    label_key,
                    node.get("code"),
                    node.get("id"),
                )
                continue
            if label_key:
                seen_labels.add(label_key)
            label_deduped.append(node)
        compiled = label_deduped
    # ── Fine dedup guard ──────────────────────────────────────────────────────

    cache.set(cache_key, compiled, timeout=_NAV_CACHE_TTL)
    return compiled


def _apply_user_nav_overrides(
    compiled: list[dict],
    legacy_user_id: int,
    section: str,
    is_admin: bool,
) -> list[dict]:
    """Applica gli override per-utente alla lista di voci compilate per ruolo.

    - enabled=False: rimuove la voce anche se il ruolo la vedrebbe.
    - enabled=True:  legacy positivo deprecato, ignorato a runtime.
    Non usa la cache (gli override sono rari e la tabella è piccola).
    """
    try:
        overrides = list(
            UserNavigationOverride.objects.filter(legacy_user_id=legacy_user_id)
            .select_related("item")
        )
    except Exception:
        return compiled

    if not overrides:
        return compiled

    override_map: dict[int, bool] = {int(ov.item_id): bool(ov.enabled) for ov in overrides}
    return [row for row in compiled if override_map.get(int(row["id"]), True)]


def get_subnav_nodes(
    *,
    parent_code: str,
    role_id: int | None,
    is_admin: bool,
    legacy_user_id: int | None = None,
) -> list[NavigationNode]:
    """Restituisce le voci subnav per la sezione corrente (parent_code)."""
    if not parent_code:
        return []
    compiled = _compiled_items_for_role(
        role_id=role_id,
        is_admin=is_admin,
        section="subnav",
        legacy_user_id=legacy_user_id,
    )
    if legacy_user_id is not None and not is_admin:
        compiled = _apply_user_nav_overrides(compiled, legacy_user_id, "subnav", is_admin)
    nodes: list[NavigationNode] = []
    for row in compiled:
        if row.get("parent_code", "") != parent_code:
            continue
        nodes.append(
            NavigationNode(
                label=row["label"],
                href=row["href"],
                active=False,  # calcolato nel context processor
                order_hint=_safe_int(row["order"], 100),
                coming=bool(row["coming"]),
                legacy_url=row.get("route_name") or row.get("url_path") or "",
                modulo="navigation",
                codice=row["code"],
                icon=row.get("icon", ""),
                group=row.get("group", ""),
                active_patterns=row.get("active_patterns", ""),
            )
        )
    nodes.sort(key=lambda n: (n.order_hint, n.label.lower()))
    return nodes


def get_sidebar_children_map(
    *,
    role_id: int | None,
    is_admin: bool,
    legacy_user_id: int | None = None,
) -> dict[str, list[NavigationNode]]:
    """Mappa parent_code -> voci subnav (ACL-filtrate) per il 3° livello sidebar.

    Riusa la stessa compilazione ACL-aware di get_subnav_nodes (section='subnav'),
    raggruppando per parent_code invece di filtrare su un singolo gruppo.
    Lo stato attivo è calcolato dal context processor (active=False qui).
    """
    compiled = _compiled_items_for_role(
        role_id=role_id,
        is_admin=is_admin,
        section="subnav",
        legacy_user_id=legacy_user_id,
    )
    if legacy_user_id is not None and not is_admin:
        compiled = _apply_user_nav_overrides(compiled, legacy_user_id, "subnav", is_admin)
    out: dict[str, list[NavigationNode]] = {}
    for row in compiled:
        parent = str(row.get("parent_code", "") or "")
        if not parent:
            continue
        out.setdefault(parent, []).append(
            NavigationNode(
                label=row["label"],
                href=row["href"],
                active=False,  # calcolato nel context processor
                order_hint=_safe_int(row["order"], 100),
                coming=bool(row["coming"]),
                legacy_url=row.get("route_name") or row.get("url_path") or "",
                modulo="navigation",
                codice=row["code"],
                icon=row.get("icon", ""),
                group=row.get("group", ""),
                active_patterns=row.get("active_patterns", ""),
                new_tab=bool(row.get("new_tab", False)),
            )
        )
    for parent in out:
        out[parent].sort(key=lambda n: (n.order_hint, n.label.lower()))
    return out


def get_topbar_nodes(
    *,
    current_path: str,
    role_id: int | None,
    is_admin: bool,
    legacy_user_id: int | None = None,
) -> list[NavigationNode]:
    compiled = _compiled_items_for_role(
        role_id=role_id,
        is_admin=is_admin,
        section="topbar",
        legacy_user_id=legacy_user_id,
    )
    if legacy_user_id is not None and not is_admin:
        compiled = _apply_user_nav_overrides(compiled, legacy_user_id, "topbar", is_admin)
    current_variants = _path_variants(current_path)
    nodes: list[NavigationNode] = []
    for row in compiled:
        href = row["href"]
        href_path = normalize_legacy_path(urlsplit(href).path or "/")
        active = bool(current_variants.intersection({href_path}))
        nodes.append(
            NavigationNode(
                label=row["label"],
                href=href,
                active=active,
                order_hint=_safe_int(row["order"], 100),
                coming=bool(row["coming"]),
                legacy_url=href_path,
                modulo="navigation",
                codice=row["code"],
                icon=row.get("icon", ""),
                group=row.get("group", ""),
                active_patterns=row.get("active_patterns", ""),
                category_color=row.get("category_color", ""),
                category_key=row.get("category_key", ""),
                category_label=row.get("category_label", ""),
                category_icon=row.get("category_icon", ""),
                category_order=row.get("category_order", 0),
                new_tab=bool(row.get("new_tab", False)),
                description=row.get("description", ""),
                scorciatoie=tuple(row.get("scorciatoie") or ()),
            )
        )
    nodes.sort(key=lambda n: (n.order_hint, n.label.lower()))
    return nodes


def export_navigation_state() -> dict:
    items_payload = []
    for item in NavigationItem.objects.select_related("category").order_by("section", "order", "id"):
        items_payload.append(
            {
                "code": item.code,
                "label": item.label,
                "section": item.section,
                "parent_code": item.parent_code or "",
                "route_name": item.route_name,
                "url_path": item.url_path,
                "required_permission_code": item.required_permission_code or "",
                "order": item.order,
                "is_visible": item.is_visible,
                "is_enabled": item.is_enabled,
                "open_in_new_tab": item.open_in_new_tab,
                "icon": item.icon or "",
                "group": item.group or "",
                "active_patterns": item.active_patterns or "",
                "description": item.description,
                "scorciatoie": list(item.scorciatoie or []),
                "category_key": item.category.key if item.category_id else "",
            }
        )
    categories_payload = [
        {"key": c.key, "label": c.label, "icon": c.icon or "", "topbar_color": c.topbar_color, "order": c.order}
        for c in ModuleCategory.objects.all().order_by("order", "key")
    ]
    access_payload = []
    for acc in NavigationRoleAccess.objects.select_related("item").all().order_by("item__code", "legacy_role_id"):
        access_payload.append(
            {
                "item_code": acc.item.code,
                "legacy_role_id": int(acc.legacy_role_id),
                "can_view": bool(acc.can_view),
            }
        )
    return {"items": items_payload, "role_access": access_payload, "categories": categories_payload}


def publish_navigation_snapshot(*, created_by=None, note: str = "") -> NavigationSnapshot:
    payload = export_navigation_state()
    latest = NavigationSnapshot.objects.order_by("-version", "-id").first()
    next_version = (int(latest.version) + 1) if latest else 1
    snap = NavigationSnapshot.objects.create(
        version=next_version,
        payload=payload,
        note=(note or "").strip(),
        created_by=created_by,
    )
    transaction.on_commit(bump_navigation_registry_version)
    return snap


def get_admin_subnav_nodes(current_view_name: str) -> list[NavigationNode]:
    """Voci della subnav interna all'admin portale (section='admin_subnav').

    Non applica ACL: l'intera area è già gated da @legacy_admin_required.
    Cache versioned identica alle altre sezioni; invalidata da bump_navigation_registry_version().
    """
    cache_key = _versioned_key("nav_registry:admin_subnav")
    compiled = cache.get(cache_key)
    if compiled is None:
        qs = NavigationItem.objects.filter(
            section="admin_subnav", is_visible=True, is_enabled=True
        ).order_by("order", "id")
        compiled = []
        for item in qs:
            href, coming = _resolve_item_href(item)
            compiled.append(
                {
                    "code": item.code,
                    "label": item.label,
                    "href": href,
                    "order": _safe_int(item.order, 100),
                    "coming": coming,
                    "route_name": item.route_name or "",
                    "url_path": item.url_path or "",
                    "icon": item.icon or "",
                    "group": item.group or "",
                    "active_patterns": item.active_patterns or "",
                    "description": item.description or "",
                }
            )
        cache.set(cache_key, compiled, timeout=_NAV_CACHE_TTL)

    nodes: list[NavigationNode] = []
    for row in compiled:
        patterns = [p.strip() for p in row.get("active_patterns", "").split(",") if p.strip()]
        if not patterns and row.get("route_name"):
            patterns = [row["route_name"]]
        active = bool(current_view_name and current_view_name in patterns)
        nodes.append(
            NavigationNode(
                label=row["label"],
                href=row["href"],
                active=active,
                order_hint=_safe_int(row["order"], 100),
                coming=bool(row["coming"]),
                legacy_url=row.get("route_name") or row.get("url_path") or "",
                modulo="admin_subnav",
                codice=row["code"],
                icon=row.get("icon", ""),
                group=row.get("group", ""),
                active_patterns=row.get("active_patterns", ""),
                description=row.get("description", ""),
            )
        )
    return nodes


def restore_navigation_snapshot(snapshot: NavigationSnapshot) -> dict:
    """Riporta il menu com'era nello snapshot, aggiornando le voci al loro posto.

    Le voci si ritrovano per codice: restano gli stessi record, quindi le scelte
    personali (``UserNavigationOverride``) non si perdono. Le voci nate dopo lo
    snapshot non si cancellano: si tolgono dal menu (``is_visible=False``).
    Categorie: si ripristinano per chiave; quelle nate dopo restano (vuote).
    Snapshot vecchi senza categorie: la categoria delle voci resta quella di oggi.
    """
    payload = snapshot.payload if isinstance(snapshot.payload, dict) else {}
    items_payload = payload.get("items") if isinstance(payload.get("items"), list) else []
    access_payload = payload.get("role_access") if isinstance(payload.get("role_access"), list) else []
    categories_payload = payload.get("categories") if isinstance(payload.get("categories"), list) else None

    esito = {"aggiornate": 0, "ricreate": 0, "nascoste": 0}
    with transaction.atomic():
        cat_map: dict[str, ModuleCategory] = {c.key: c for c in ModuleCategory.objects.all()}
        for row in categories_payload or []:
            key = str((row or {}).get("key") or "").strip() if isinstance(row, dict) else ""
            if not key:
                continue
            cat = cat_map.get(key) or ModuleCategory(key=key)
            cat.label = str(row.get("label") or key)[:80]
            cat.icon = str(row.get("icon") or "")[:500]
            cat.topbar_color = str(row.get("topbar_color") or cat.topbar_color or "#1e3a5f")[:20]
            cat.order = _safe_int(row.get("order"), 100)
            cat.save()
            cat_map[key] = cat

        esistenti = {i.code: i for i in NavigationItem.objects.all()}
        item_map: dict[str, NavigationItem] = {}
        for row in items_payload:
            if not isinstance(row, dict):
                continue
            code = str(row.get("code") or "").strip()
            if not code:
                continue
            item = esistenti.get(code)
            if item is None:
                item = NavigationItem(code=code)
                esito["ricreate"] += 1
            else:
                esito["aggiornate"] += 1
            item.label = str(row.get("label") or code)
            item.section = str(row.get("section") or "topbar")
            item.parent_code = str(row.get("parent_code") or "").strip()
            item.route_name = str(row.get("route_name") or "").strip()
            item.url_path = str(row.get("url_path") or "").strip()
            item.required_permission_code = normalize_permission_code(str(row.get("required_permission_code") or ""))
            item.order = _safe_int(row.get("order"), 100)
            item.is_visible = bool(row.get("is_visible", True))
            item.is_enabled = bool(row.get("is_enabled", True))
            item.open_in_new_tab = bool(row.get("open_in_new_tab", False))
            item.icon = str(row.get("icon") or "").strip()
            item.group = str(row.get("group") or "").strip()
            item.active_patterns = str(row.get("active_patterns") or "").strip()
            item.description = str(row.get("description") or "").strip()
            item.scorciatoie = row.get("scorciatoie") if isinstance(row.get("scorciatoie"), list) else []
            if categories_payload is not None:
                item.category = cat_map.get(str(row.get("category_key") or "").strip())
            item.save()
            item_map[code] = item

        for code, item in esistenti.items():
            if code not in item_map and item.is_visible:
                item.is_visible = False
                item.save(update_fields=["is_visible", "updated_at"])
                esito["nascoste"] += 1

        NavigationRoleAccess.objects.filter(item__in=list(item_map.values())).delete()
        for row in access_payload:
            if not isinstance(row, dict):
                continue
            code = str(row.get("item_code") or "").strip()
            item = item_map.get(code)
            if item is None:
                continue
            role_id = row.get("legacy_role_id")
            try:
                legacy_role_id = int(role_id)
            except Exception:
                continue
            NavigationRoleAccess.objects.get_or_create(
                item=item,
                legacy_role_id=legacy_role_id,
                defaults={"can_view": bool(row.get("can_view", True))},
            )
        transaction.on_commit(bump_navigation_registry_version)
    return esito
