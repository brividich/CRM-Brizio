from __future__ import annotations

import logging

from django import template
from django.urls import NoReverseMatch, reverse

from core import naming


register = template.Library()


@register.filter(name="livello_num")
def livello_num(codice):
    """Livello di una competenza come numero 0-3 ('' se non valutata)."""
    from anagrafica.models_skillmatrix import numero_competenza

    return numero_competenza(codice)


@register.simple_tag
def reparto_unico_attivo():
    """Vero se le aree coincidono coi reparti: le pagine mostrano e chiedono solo il reparto."""
    from ..services import reparto_unico

    return reparto_unico.attiva()


@register.filter(name="get_valore")
def get_valore(valori, chiave):
    """Testo di una colonna configurabile dell'elenco (``riga["valori"][chiave] = (testo, ordine)``)."""
    voce = (valori or {}).get(chiave) if isinstance(valori, dict) else None
    return voce[0] if voce else ""


@register.filter(name="get_ordine")
def get_ordine(valori, chiave):
    voce = (valori or {}).get(chiave) if isinstance(valori, dict) else None
    return voce[1] if voce else ""
logger = logging.getLogger(__name__)


@register.filter(name="matricola_fmt")
def matricola_fmt(value):
    """Matricola nella forma unica «CNO…» (``core.matricole``), anche se salvata con gli zeri."""
    from core.matricole import matricola_canonica
    return matricola_canonica(value)


@register.filter(name="section_fields")
def section_fields(form, names):
    """Ritorna i bound-field del form indicati (nomi separati da virgola), nell'ordine.

    Usato con ``partials/_fmd_section.html`` per comporre un form a sezioni
    verticali dichiarando SOLO quali campi vanno in ogni sezione. Campi non
    presenti nel form (es. opzionali/condizionali) sono ignorati senza errore.
    """
    out = []
    try:
        for raw in str(names or "").split(","):
            n = raw.strip()
            if n and n in form.fields:
                out.append(form[n])
    except Exception:
        return []
    return out


@register.filter(name="strip_leading_emoji")
def strip_leading_emoji(label):
    """Rimuove eventuali emoji/simboli iniziali (e spazi) da un'etichetta,
    così che — quando si mostra un'icona SVG — non resti anche l'emoji del
    vecchio convenzionamento. Si ferma al primo carattere alfanumerico."""
    s = label or ""
    i = 0
    n = len(s)
    while i < n and not s[i].isalnum():
        i += 1
    cleaned = s[i:].strip()
    return cleaned or s.strip()


@register.filter(name="subnav_svg_icon")
def subnav_svg_icon(label):
    """Mappa l'etichetta di una voce subnav a un'icona line dello sprite
    `_fm_icons.html` (id `#i-*`). Ritorna "" se nessuna corrispondenza
    (la subnav mostra allora solo il testo). Best-effort per le etichette
    standard del modulo Anagrafica HR."""
    s = (label or "").strip().lower()
    if not s:
        return ""
    rules = [
        ("impostazion", "i-gear"),
        ("dashboard", "i-grid"),
        ("organizzazion", "i-building"),
        ("chiedi", "i-search"),
        ("report", "i-clipboard"),
        ("persone", "i-users"),
        ("team", "i-users"),
        ("competenze", "i-cap"),
        ("amministrazion", "i-coins"),
        ("referti", "i-doc"),
        ("sessioni", "i-calendar"),
        ("conformit", "i-check"),
        ("cambi", "i-refresh"),
        ("mansion", "i-clipboard"),
        ("reparti", "i-building"),
        ("recruiting", "i-search"),
        ("posizion", "i-building"),
        ("dipendent", "i-users"),
        ("retribuzion", "i-coins"),
        ("analisi", "i-coins"),
        ("ratei", "i-calendar"),
        ("ferie", "i-calendar"),
        ("visite", "i-pill"),
        ("medic", "i-pill"),
        ("sanitar", "i-pill"),
        ("document", "i-doc"),
        # «i-id» non esiste nello sprite _fm_icons.html: l'icona restava vuota.
        ("onboarding", "i-check"),
        ("pratich", "i-clipboard"),
        ("scadenz", "i-alarm"),
        ("sicurezza", "i-shield"),
        ("salute", "i-shield"),
        ("formazion", "i-cap"),
        ("qualific", "i-cap"),
        ("organigramma", "i-building"),
        ("rubrica", "i-users"),
        ("anagrafica", "i-grid"),
    ]
    for needle, icon in rules:
        if needle in s:
            return icon
    return ""


# ---------------------------------------------------------------------------
# Glossario informativo: spiegazioni dei termini «strani» del modulo, mostrate
# come tooltip «ⓘ» accanto alle etichette. Fonte unica: si aggiunge qui una volta
# e si richiama nei template con {% info_hint "chiave" %}.
# ---------------------------------------------------------------------------
GLOSSARIO_INFO = {
    # Documenti
    "retention": (
        "Per quanto tempo conservare il documento (GDPR). Calcolata in automatico: "
        "data di caricamento + N anni (default 10, secondo la normativa italiana). "
        "I documenti manuali ereditano gli anni impostati sulla cartella. Alla scadenza "
        "il documento può essere eliminato: la pulizia automatica rimuove solo i documenti "
        "scaduti dei dipendenti cessati."
    ),
    "cartella_riservata": (
        "Cartella privata: nell'archivio i suoi documenti sono visibili solo ai "
        "super-amministratori, nascosti agli altri ruoli HR. Per documenti sensibili "
        "(provvedimenti, dati riservati)."
    ),
    # Qualifiche
    "qualifica_evidenza": (
        "Il file del certificato/patentino (PDF o immagine) allegato come prova della "
        "qualifica. Conservato in area privata fuori dal web, scaricabile solo da admin/HR."
    ),
    "qualifica_verifica": (
        "Controllo HR: conferma che l'evidenza caricata è stata verificata. Caricando una "
        "nuova evidenza la verifica si azzera e va rifatta."
    ),
    "qualifica_permanente": "Qualifica senza scadenza: resta valida a tempo indeterminato.",
    "qualifica_storico": (
        "Cronologia dei rilasci e rinnovi della qualifica: ogni evento conserva date, "
        "estremi ed evidenza di quel momento (la qualifica corrente non li sovrascrive)."
    ),
    "qualifica_stato_rag": (
        "Semaforo di validità: Scaduta (rossa), in scadenza ≤30 o ≤60 giorni (arancio/ambra), "
        "Valida (verde), Permanente (senza scadenza)."
    ),
    # Salute & Sicurezza / Conformità
    "conformita": (
        "Semaforo di idoneità alla mansione: aggrega formazione obbligatoria, visite "
        "mediche, qualifiche e DPI → In regola (verde) / In scadenza (giallo) / Non "
        "conforme (rosso) / N.D. (grigio = requisito mai registrato, non scaduto). "
        "È un avviso tracciato, non un blocco operativo."
    ),
    "matrice_competenze": (
        "Dipendenti in forza × qualifiche. Ogni cella: valido (verde) / in scadenza ≤90gg "
        "(giallo) / scaduto (rosso) / mancante (!, solo se la qualifica è richiesta) / "
        "non richiesta (·). Le colonne sono le qualifiche richieste da ruolo, mansione o "
        "processi MOD.128 più quelle possedute. Per audit ISO 45001."
    ),
    "livello_rischio": (
        "Livello di rischio della mansione (Accordo Stato-Regioni): A = alto (16h) · "
        "M = medio (12h) · B = basso (8h). Determina le ore della formazione lavoratori "
        "e il rinnovo quinquennale."
    ),
    # Codici di modulo e sigle (fuori dai menu: qui come spiegazione)
    "mod128": (
        "MOD.128 — Matrice dei processi qualificati: chi è abilitato a eseguire un processo "
        "speciale (es. controlli non distruttivi, EN 4179) e con quale timbro personale."
    ),
    "mod187": (
        "MOD.187 — Skill Matrix delle abilitazioni macchina: per ogni persona e macchina il "
        "livello raggiunto, con revisione semestrale."
    ),
    "livelli_ilou": (
        "Livelli della Skill Matrix: I = in formazione, L = lavora con supervisione, "
        "U = lavora in autonomia, O = può formare gli altri. Le etichette si cambiano "
        "dalle impostazioni Skill Matrix."
    ),
    "skm": "SKM = Skill Matrix (MOD.187): abilitazioni persona × macchina.",
    "mod155": "MOD.155 — Verbale di consegna DPI al dipendente.",
    "mod040": "MOD.040 — Registro presenze della sessione di formazione.",
    "car": "CAR = capo reparto: approva le richieste di assenza del proprio reparto.",
    # Ratei
    "ratei": (
        "Saldi maturati da cedolino: Ferie, ROL (Riduzione Orario di Lavoro, ex permessi "
        "retribuiti) ed Ex-festività (festività soppresse). Per ciascuno: maturato, goduto "
        "e residuo."
    ),
}


# Spiegazione (tooltip) delle voci di menu che hanno un codice di modulo: il codice
# esce dall'etichetta e resta qui. Chiave = etichetta senza emoji, minuscola.
GLOSSARIO_MENU = {
    "processi qualificati": GLOSSARIO_INFO["mod128"],
    "abilitazioni macchina": GLOSSARIO_INFO["mod187"],
    "validazione abbinamento macchine": GLOSSARIO_INFO["skm"],
    "scadenzario abilitazioni": GLOSSARIO_INFO["skm"],
    "copertura abilitazioni": GLOSSARIO_INFO["skm"],
    "refresh semestrale": GLOSSARIO_INFO["skm"],
}


@register.filter(name="menu_hint")
def menu_hint(label) -> str:
    """Tooltip di una voce di menu (codici MOD.xxx e sigle), vuoto se non serve."""
    testo = "".join(ch for ch in str(label or "") if ch.isalnum() or ch in " ()./-").strip().lower()
    testo = " ".join(testo.split())
    return GLOSSARIO_MENU.get(testo, "")


@register.inclusion_tag("anagrafica/components/_info.html")
def info_hint(key: str = "", testo: str = ""):
    """Icona informativa «ⓘ» con popup. Uso:

    - ``{% info_hint "retention" %}`` → testo dal glossario centralizzato;
    - ``{% info_hint testo="spiegazione libera" %}`` → testo ad hoc.
    """
    return {"testo": testo or GLOSSARIO_INFO.get(key, "")}


@register.filter(name="dictlookup")
def dictlookup(value, key):
    """Lookup ``value[key]`` con coercion safe a int/str e default ''.

    Permette nei template di scrivere ``mappa|dictlookup:obj.id`` per recuperare
    valori da un dict indicizzato per id (gli interi e le stringhe di interi
    sono considerati equivalenti).
    """
    if value is None or key is None:
        return ""
    try:
        if isinstance(value, dict):
            if key in value:
                return value[key]
            try:
                ikey = int(key)
                if ikey in value:
                    return value[ikey]
            except (TypeError, ValueError):
                pass
            try:
                skey = str(key)
                if skey in value:
                    return value[skey]
            except Exception:
                pass
        return ""
    except Exception:
        return ""


@register.simple_tag(takes_context=True)
def subnav_anagrafica(context):
    # Tutti i controlli dei link in un blocco: permessi letti una volta (core.acl_resolver).
    from core.acl_resolver import memo_permessi

    with memo_permessi():
        return _subnav_anagrafica_calcola(context)


def _subnav_anagrafica_calcola(context):
    """Carica categorie e link subnav anagrafica dal DB.

    Ritorna una struttura ``{"items": [...]}`` dove ogni item è:
    - ``{"type": "link", "label": ..., "url": ..., "active": bool, "target": ...}``
    - ``{"type": "category", "label": ..., "icona": ..., "links": [...], "active": bool}``
    """
    from anagrafica.models import SubnavCategoriaAnagrafica, SubnavLinkAnagrafica

    request = context.get("request")
    current_view = ""
    current_path = ""
    if request:
        try:
            current_view = request.resolver_match.view_name
        except Exception:
            pass
        current_path = getattr(request, "path", "")

    def _resolve_url(link):
        if link.url_type == "named":
            try:
                return reverse(link.url_value)
            except NoReverseMatch:
                return "#"
        return link.url_value

    def _resolve_landing(cat):
        """URL di atterraggio del «pilastro» (clic sul testo categoria).

        Ritorna "" se la categoria non ha landing (resta solo-dropdown)."""
        value = (getattr(cat, "landing_url_value", "") or "").strip()
        if not value:
            return ""
        if getattr(cat, "landing_url_type", "named") == "named":
            try:
                return reverse(value)
            except NoReverseMatch:
                return ""
        return value

    def _is_active(link, resolved_url):
        if link.active_view_names:
            names = [n.strip() for n in link.active_view_names.split(",") if n.strip()]
            if current_view in names:
                return True
        if link.url_type == "raw" and resolved_url and resolved_url != "#":
            return current_path.startswith(resolved_url)
        return False

    # Una voce che l'utente non può aprire non va mostrata: si interroga la
    # stessa politica dell'ACLMiddleware (`acl_allows_path`) e poi l'eventuale
    # cancello in-view della pagina (`subnav_gates`). Memo per path, perché
    # landing e link possono puntare alla stessa pagina.
    user = getattr(request, "user", None) if request else None
    acl_memo: dict[str, bool] = {}

    def _can_open(url):
        if not url or user is None or not getattr(user, "is_authenticated", False):
            return True
        if not url.startswith("/") or url.startswith("//"):
            return True  # link esterno: fuori dal perimetro ACL del portale
        path = url.split("?", 1)[0].split("#", 1)[0] or "/"
        if path not in acl_memo:
            from anagrafica.subnav_gates import section_gate_allows
            from core.middleware import acl_allows_path

            try:
                acl_memo[path] = bool(acl_allows_path(
                    path,
                    django_user=user,
                    legacy_user=getattr(request, "legacy_user", None),
                    request=None,  # il path è quello del link, non della pagina corrente
                )) and section_gate_allows(request, path)
            except Exception:
                logger.exception("Subnav anagrafica: verifica ACL fallita per %s", path)
                acl_memo[path] = False
        return acl_memo[path]

    condizioni_memo: dict[str, bool] = {}

    def _voce_utile(link):
        """«MOD.176 in officina» compare solo se esiste almeno un Technical Plan approvato."""
        if link.url_value != "anagrafica:mpq_officina":
            return True
        if link.url_value not in condizioni_memo:
            try:
                from anagrafica.models_mpq import TechnicalPlanRevisione

                condizioni_memo[link.url_value] = TechnicalPlanRevisione.objects.filter(
                    stato=TechnicalPlanRevisione.STATO_APPROVATA).exists()
            except Exception:
                logger.exception("Subnav anagrafica: verifica Technical Plan fallita")
                condizioni_memo[link.url_value] = True
        return condizioni_memo[link.url_value]

    def _build_link_item(link):
        if not _voce_utile(link):
            return None
        resolved = _resolve_url(link)
        if resolved == "#" or not _can_open(resolved):
            return None
        return {
            "type": "link",
            "label": link.etichetta,
            "icona": link.icona,
            "gruppo": getattr(link, "gruppo", "") or "",
            "url": resolved,
            "active": _is_active(link, resolved),
            "target": "_blank" if link.apri_nuova_tab else "_self",
            "is_sistema": link.is_sistema,
            "id": link.pk,
        }

    try:
        categorie = list(SubnavCategoriaAnagrafica.objects.filter(is_active=True).prefetch_related("links"))
        cat_ids = {c.pk for c in categorie}
        links_qs = list(SubnavLinkAnagrafica.objects.filter(is_active=True).order_by("ordine", "etichetta"))
    except Exception:
        logger.exception("Errore caricamento subnav anagrafica")
        return {"items": []}

    cat_map = {c.pk: c for c in categorie}
    ungrouped = [l for l in links_qs if l.categoria_id is None or l.categoria_id not in cat_ids]
    grouped = {c.pk: [] for c in categorie}
    for link in links_qs:
        if link.categoria_id and link.categoria_id in grouped:
            grouped[link.categoria_id].append(link)

    items = []
    # Build ordered list: place grouped categories at their position based on min ordine of their links
    cat_ordine = {}
    for c in categorie:
        child_links = grouped.get(c.pk, [])
        if child_links:
            cat_ordine[c.pk] = min(l.ordine for l in child_links)
        else:
            cat_ordine[c.pk] = c.ordine

    # Merge ungrouped links and categories in order
    entries = []
    for link in ungrouped:
        entries.append(("link", link.ordine, link))
    for cat in categorie:
        child_links = grouped.get(cat.pk, [])
        if not child_links:
            continue
        entries.append(("cat", cat_ordine[cat.pk], (cat, child_links)))

    entries.sort(key=lambda e: e[1])

    for kind, _, obj in entries:
        if kind == "link":
            item = _build_link_item(obj)
            if item:
                items.append(item)
        else:
            cat, child_links = obj
            built_children = [item for item in (_build_link_item(l) for l in child_links) if item]
            if not built_children:
                continue
            # Raggruppa i figli per «gruppo» preservando l'ordine: link consecutivi
            # con la stessa intestazione formano una colonna del mega-menu.
            groups: list[dict] = []
            for child in built_children:
                header = child.get("gruppo") or ""
                if groups and groups[-1]["header"] == header:
                    groups[-1]["links"].append(child)
                else:
                    groups.append({"header": header, "links": [child]})
            has_headers = any(g["header"] for g in groups)
            landing = _resolve_landing(cat)
            if landing and not _can_open(landing):
                landing = ""  # pilastro senza dashboard accessibile: resta solo-dropdown
            landing_active = bool(landing) and current_path == landing
            items.append({
                "type": "category",
                "label": cat.nome,
                "icona": cat.icona,
                "id": cat.pk,
                "landing_url": landing,
                # Il pilastro è un link: alla sua dashboard o, senza, alla prima voce che si può aprire.
                "url": landing or built_children[0]["url"],
                "is_sicurezza": (getattr(cat, "landing_url_value", "") or "").strip() == _SAFETY_LANDING,
                "active": landing_active or any(c["active"] for c in built_children),
                "links": built_children,
                "groups": groups,
                "has_headers": has_headers,
            })

    _accendi_per_percorso(items, current_path)
    seconda = _completa_barra(context, request, items)
    return {"items": items, "seconda": seconda}


def _accendi_per_percorso(items: list[dict], percorso: str) -> None:
    """Sottopagina senza voce propria: si accende la voce col percorso più lungo che la contiene.

    Così una pagina nuova o una sotto-scheda resta dentro il suo pilastro senza registrarla a
    mano; la voce dichiarata con ``active_view_names`` ha sempre la precedenza.
    """
    if not percorso or any(i["active"] for i in items):
        return
    try:
        radice = reverse("anagrafica:index")
    except NoReverseMatch:
        radice = "/"
    candidati = []
    for item in items:
        for voce in item.get("links") or [item]:
            url = (voce.get("url") or "").split("?", 1)[0]
            if url.startswith("/") and url != radice and percorso.startswith(url):
                candidati.append((len(url), voce, item))
    if candidati:
        _lunghezza, voce, item = max(candidati, key=lambda c: c[0])
        voce["active"] = True
        item["active"] = True


def _seconda_riga_da_voci(cat: dict) -> dict | None:
    """Seconda riga di un pilastro: sezioni (i gruppi delle voci) e voci della sezione accesa."""
    links = cat["links"]
    if len(links) < 2:
        return None
    gruppi: dict[str, list[dict]] = {}
    for voce in links:
        gruppi.setdefault(voce.get("gruppo") or "", []).append(voce)
    accesa = next((g for g, voci in gruppi.items() if any(v["active"] for v in voci)), next(iter(gruppi)))
    sezioni = []
    if len(gruppi) > 1:
        sezioni = [
            {"titolo": g or cat["label"], "url": voci[0]["url"], "active": g == accesa, "n": 0}
            for g, voci in gruppi.items()
        ]
    voci = [{"label": v["label"], "url": v["url"], "active": v["active"], "n": 0, "target": v["target"]}
            for v in gruppi[accesa]]
    return {"aria": cat["label"], "sezioni": sezioni, "voci": voci}


def _seconda_riga_sicurezza(gruppi: list[dict]) -> dict | None:
    if not gruppi:
        return None
    accesa = next(g for g in gruppi if g["active"])
    return {
        "aria": "Salute e sicurezza",
        "sezioni": [{"titolo": g["titolo"], "url": g["url"], "active": g["active"], "n": g["n"]} for g in gruppi],
        # Sezione con una pagina sola: niente riga di schede che ripete il nome della sezione.
        "voci": [{"label": v["label"], "url": v["url"], "active": v["active"], "n": v["n"], "target": "_self"}
                 for v in accesa["voci"]] if len(accesa["voci"]) > 1 else [],
    }


def _completa_barra(context, request, items: list[dict]) -> dict | None:
    """Numeri sui pilastri, voce a destra e seconda riga del pilastro acceso.

    I numeri sono quelli di Salute e sicurezza (``safety_subnav``), nessun conteggio nuovo. Sul
    pilastro non si somma per sezione: le visite scadute sono già dentro le scadenze scadute.
    """
    gruppi: list[dict] = []
    if request is not None:
        try:
            gruppi = safety_subnav(context, "")
        except Exception:
            logger.warning("Subnav anagrafica: sezioni di sicurezza non disponibili", exc_info=True)
    numeri = {v["contatore"]: v["n"] for g in gruppi for v in g["voci"] if v["contatore"]}
    try:
        url_scadenzario = reverse("anagrafica:scadenzario")
        url_impostazioni = reverse("anagrafica:impostazioni")
    except NoReverseMatch:
        url_scadenzario = url_impostazioni = ""
    sicurezza = None
    for item in items:
        item["fine"] = bool(url_impostazioni) and item.get("url") == url_impostazioni
        if item.get("is_sicurezza"):
            sicurezza = item
            item["n"] = sum(numeri.get(k, 0) for k in ("adempimenti", "scadute", "referti"))
        elif url_scadenzario and item.get("url") == url_scadenzario:
            item["n"] = numeri.get("scadute", 0)

    attiva = next((i for i in items if i["type"] == "category" and i["active"]), None)
    if (attiva is not None and attiva is not sicurezza and sicurezza is not None and request is not None
            and request.GET.get("da") == "sicurezza" and _pagina_di_sicurezza(request)):
        # Pagina che sta anche in un altro pilastro (la Matrice qualifiche è a casa in Competenze):
        # aperta dalla scheda di Salute e sicurezza (?da=sicurezza) mostra il menu di sicurezza.
        for i in items:
            i["active"] = False
        sicurezza["active"] = True
        return _seconda_riga_sicurezza(gruppi)
    if attiva is None and request is not None and _pagina_di_sicurezza(request):
        # Pagine della sezione senza una voce propria nel menu (es. Esposizioni); lo Scadenzario
        # ha la sua voce diretta, che resta quella accesa, e mostra comunque le sezioni.
        if sicurezza is not None and not any(i["active"] for i in items):
            sicurezza["active"] = True
        return _seconda_riga_sicurezza(gruppi)
    if attiva is None:
        return None
    if attiva is sicurezza:
        return _seconda_riga_sicurezza(gruppi)
    return _seconda_riga_da_voci(attiva)


@register.simple_tag(name="nominativo")
def nominativo(oggetto=None, nome=None, cognome=None):
    """Nominativo dipendente nel formato canonico ``COGNOME NOME`` (maiuscolo).

    Accetta sia un oggetto con attributi/chiavi ``nome``/``cognome``
    (``{% nominativo dip %}``) sia i due valori sciolti
    (``{% nominativo nome=r.nome cognome=r.cognome %}``).
    """
    if oggetto is not None and nome is None and cognome is None:
        nome, cognome = _nome_cognome_da(oggetto)
    return naming.nome_completo(nome, cognome)


@register.simple_tag(name="nominativo_iniziali")
def nominativo_iniziali(oggetto=None, nome=None, cognome=None):
    """Iniziali per l'avatar, nello stesso ordine del nominativo."""
    if oggetto is not None and nome is None and cognome is None:
        nome, cognome = _nome_cognome_da(oggetto)
    return naming.iniziali(nome, cognome)


@register.simple_tag(name="nominativo_sort")
def nominativo_sort(oggetto=None, nome=None, cognome=None):
    """Chiave di ordinamento delle liste: ``COGNOME NOME``."""
    if oggetto is not None and nome is None and cognome is None:
        nome, cognome = _nome_cognome_da(oggetto)
    return naming.chiave_ordinamento(nome, cognome)


@register.filter(name="parte_nome")
def parte_nome(value):
    """Normalizza in MAIUSCOLO un singolo nome o cognome."""
    return naming.normalizza_parte(value)


def _nome_cognome_da(oggetto):
    if isinstance(oggetto, dict):
        return oggetto.get("nome"), oggetto.get("cognome")
    return getattr(oggetto, "nome", ""), getattr(oggetto, "cognome", "")


# ── Subnav «Salute e sicurezza» (riordino del 30/11/2026) ────────────────────
# Otto sezioni (una per lavoro; «Attestati» dal 01/12/2026) al posto di 16 voci in 4 gruppi: la seconda riga
# mostra le sezioni e, sotto, le schede della sezione accesa (nessuna riga di schede
# se la sezione ha una pagina sola). Ogni voce: (chiave, etichetta, url name, view
# che la tengono accesa anche nelle sottopagine, contatore).
_SAFETY_LANDING = "anagrafica:sicurezza_hub"
_SAFETY_GRUPPI = (
    ("Cruscotto", (
        ("hub", "Cruscotto", "anagrafica:sicurezza_hub",
         ("anagrafica:sicurezza_ricerca", "anagrafica:sicurezza_wizard"), None),
    )),
    ("Scadenzario", (
        ("scadenzario", "Scadenzario", "anagrafica:scadenzario", (), "scadute"),
    )),
    # Attestati dei corsi di sicurezza (ISO 45001): a portata, una pagina sola.
    ("Attestati", (
        ("attestati", "Attestati sicurezza", "anagrafica:sicurezza_attestati", (), None),
    )),
    ("Conformità", (
        ("conformita", "Per persona", "anagrafica:conformita_report", (), None),
        ("libretto", "Per obbligo", "anagrafica:libretto_sanitario_generale", (), None),
        ("matrice", "Qualifiche", "anagrafica:matrice_competenze", (), None),
    )),
    ("Sorveglianza sanitaria", (
        ("visite", "Visite in scadenza", "anagrafica:visite_mediche_dashboard", (), "visite_scadute"),
        ("sessioni", "Sessioni", "anagrafica:visite_mediche_sessioni",
         ("anagrafica:visite_mediche_sessione_detail", "anagrafica:visite_mediche_nuova_sessione"), None),
        ("referti", "Referti", "anagrafica:referti_coda", ("anagrafica:referti_registro", "anagrafica:referti_impostazioni"), "referti"),
    )),
    ("Cambi mansione", (
        ("cambi", "Cambi mansione", "anagrafica:cambi_mansione", (), "adempimenti"),
    )),
    ("Rischi e mansioni", (
        # Il catalogo Mansione è quello delle mansioni di rischio (spec Mansionario
        # 15/10/2026); le pagine del vecchio modello MansioneRischio rimandano qui.
        ("mansioni", "Mansioni di rischio", "anagrafica:mansioni_list", ("anagrafica:mansione_requisiti",), None),
        ("fattori", "Fattori ed esposizioni", "anagrafica:fattori_rischio_list", ("anagrafica:esposizioni_rischio_list",), None),
        ("categorie", "Categorie", "anagrafica:categorie_corso_list", (), None),
        ("organigramma_rischio", "Organigramma rischi", "anagrafica:organigramma_mansioni_rischio", (), None),
    )),
    ("DPI", (
        ("dpi", "DPI", "dpi:dashboard", (), None),
    )),
)
# Voci che aprono la pagina già su una vista (la stessa pagina ha anche altre viste).
_SAFETY_QUERY = {"libretto": "?vista=requisiti", "matrice": "?da=sicurezza"}


_SAFETY_CACHE_TTL = 300


def _scadenze_scadute(request) -> dict[str, int]:
    """Scadenze già scadute (tutte e solo visite) per l'utente: stessa fonte dello scadenzario,
    che applica da sé i permessi per sorgente. In cache per utente: la subnav compare ovunque."""
    from django.core.cache import cache

    from anagrafica.services.scadenze import versione_badge

    user_id = getattr(getattr(request, "user", None), "pk", None)
    # La versione cambia a ogni salvataggio di dati anagrafica: il badge segue la
    # lista subito, la cache serve solo fra un salvataggio e l'altro.
    chiave = f"anagrafica:safety_subnav:scadute:v{versione_badge()}:{user_id}"
    valori = cache.get(chiave)
    if valori is None:
        from anagrafica.views import _build_scadenzario_voci

        voci = _build_scadenzario_voci(request, filtro_stato="scaduta")
        voci = [v for v in voci if v.get("scaduta")]
        valori = {"scadute": len(voci), "visite_scadute": sum(1 for v in voci if v.get("kind") == "visita")}
        cache.set(chiave, valori, _SAFETY_CACHE_TTL)
    return valori


def _safety_conteggi(chiavi: set[str], request=None) -> dict[str, int]:
    out: dict[str, int] = {}
    try:
        if request is not None and chiavi & {"scadute", "visite_scadute"}:
            out.update(_scadenze_scadute(request))
        if "adempimenti" in chiavi:
            from anagrafica.models import AdempimentoCambioMansione as A
            out["adempimenti"] = A.objects.filter(stato=A.STATO_APERTO, attivo=True).count()
        if "referti" in chiavi:
            from anagrafica.models_sorveglianza import RefertoIntakeRiga
            out["referti"] = RefertoIntakeRiga.objects.filter(esito=RefertoIntakeRiga.ESITO_DA_RIVEDERE).count()
    except Exception:
        logger.warning("Subnav sicurezza: conteggi non disponibili", exc_info=True)
    return out


@register.simple_tag(takes_context=True)
def safety_subnav(context, active=""):
    # Tutti i controlli dei link in un blocco: permessi letti una volta (core.acl_resolver).
    from core.acl_resolver import memo_permessi

    with memo_permessi():
        return _safety_subnav_calcola(context, active)


def _safety_subnav_calcola(context, active=""):
    """Gruppi della subnav Salute e sicurezza, filtrati per ACL e cancelli in-view.

    Una voce che l'utente non può aprire non compare (stessa politica di
    ``subnav_anagrafica``); un gruppo senza voci sparisce. La voce resta accesa
    anche nelle sottopagine (view elencate nella voce).
    """
    request = context.get("request")
    user = getattr(request, "user", None) if request else None
    view_name = ""
    try:
        view_name = request.resolver_match.view_name if request else ""
    except Exception:
        pass

    def _apribile(path: str) -> bool:
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        from anagrafica.subnav_gates import section_gate_allows
        from core.middleware import acl_allows_path
        try:
            return bool(acl_allows_path(path, django_user=user, legacy_user=getattr(request, "legacy_user", None),
                                        request=None)) and section_gate_allows(request, path)
        except Exception:
            logger.exception("Subnav sicurezza: verifica ACL fallita per %s", path)
            return False

    gruppi, contatori_voluti = [], set()
    for titolo, voci in _SAFETY_GRUPPI:
        visibili = []
        for chiave, etichetta, nome_url, sottopagine, contatore in voci:
            try:
                url = reverse(nome_url)
            except NoReverseMatch:
                continue
            if not _apribile(url):
                continue
            url += _SAFETY_QUERY.get(chiave, "")
            visibili.append({
                "chiave": chiave, "label": etichetta, "url": url, "contatore": contatore,
                "active": chiave == active or view_name == nome_url or view_name in sottopagine,
            })
            if contatore:
                contatori_voluti.add(contatore)
        if visibili:
            gruppi.append({
                "titolo": titolo, "voci": visibili, "url": visibili[0]["url"],
                "active": any(v["active"] for v in visibili),
            })
    # Due livelli: la sezione accesa mostra le sue voci; senza voce accesa
    # (pagina non mappata) si apre la prima sezione.
    if gruppi and not any(g["active"] for g in gruppi):
        gruppi[0]["active"] = True
    conteggi = _safety_conteggi(contatori_voluti, request)
    for gruppo in gruppi:
        for voce in gruppo["voci"]:
            voce["n"] = conteggi.get(voce["contatore"] or "", 0)
        gruppo["n"] = sum(v["n"] for v in gruppo["voci"])
    return gruppi


def _pagina_di_sicurezza(request) -> bool:
    """La pagina corrente e' una voce (o sottopagina) di Salute e sicurezza."""
    try:
        view_name = request.resolver_match.view_name
    except Exception:
        return False
    for _titolo, voci in _SAFETY_GRUPPI:
        for _chiave, _etichetta, nome_url, sottopagine, _contatore in voci:
            if view_name == nome_url or view_name in sottopagine:
                return True
    return False


@register.simple_tag(takes_context=True)
def stati_operativi_da_segnalare(context):
    """Persone con stato operativo da segnalare, con nome ed etichetta visibile.

    Senza permesso visite l'etichetta è neutra (non distingue la causa)."""
    try:
        request = context.get("request")
        from anagrafica.views import _can_view_visite_mediche
        can_view = bool(request) and _can_view_visite_mediche(request)
        from core import naming
        from core.legacy_anagrafica import fetch_anagrafica_rows
        from anagrafica.services import stato_operativo

        stati = [s for s in stato_operativo.calcola().values() if s.codice != stato_operativo.OK]
        if not stati:
            return []
        nomi = {int(r["id"]): naming.nome_completo(r.get("nome"), r.get("cognome"))
                for r in fetch_anagrafica_rows(ids=[s.legacy_id for s in stati])}
        for s in stati:
            s.nome = nomi.get(s.legacy_id) or f"#{s.legacy_id}"
            s.etichetta_mostrata = s.etichetta_visibile(can_view)
        return sorted(stati, key=lambda s: (not s.bloccante, s.nome.casefold()))
    except Exception:
        logger.warning("Stati operativi non calcolabili", exc_info=True)
        return []



@register.simple_tag(takes_context=True)
def torna_a_url(context) -> str:
    """URL «Torna a dove eri» dal parametro ?back= (stesso host), altrimenti vuoto."""
    request = context.get("request")
    if request is None:
        return ""
    from ..views._helpers import back_sicuro

    return back_sicuro(request, request.GET.get("back"))


@register.simple_tag(takes_context=True)
def permessi_azioni(context) -> dict:
    """Chi può fare cosa dai pulsanti degli adempimenti (decide comunque la view)."""
    request = context.get("request")
    if request is None:
        return {}
    from ..views import _helpers

    return {
        "formazione": _helpers._can_edit_formazione(request),
        "visite": _helpers._can_view_visite_mediche(request) and _helpers._can_edit_visite_mediche(request),
        "qualifiche": _helpers._qualifiche_can_edit(request),
    }


# ── Copertura e lacune: una barra di schede comune alle 5 pagine (analisi 26/11/2026) ──
_SCHEDE_COPERTURA = (
    ("anagrafica:formazione_copertura", "Corsi richiesti", "Completamento per corso e reparto, e chi manca"),
    ("anagrafica:mansionario_lacune", "Lacune di mansione", "Competenze della mansione non ancora raggiunte"),
    ("anagrafica:mansionario_matrice_competenze", "Matrice competenze", "Persone × competenze della mansione"),
    ("anagrafica:skm_copertura", "Copertura macchine", "Skill matrix MOD.187: chi sa usare cosa"),
    ("anagrafica:matrice_competenze", "Matrice qualifiche", "Qualifiche richieste e possedute per persona"),
)


@register.inclusion_tag("anagrafica/components/_copertura_schede.html", takes_context=True)
def copertura_schede(context):
    """Schede di «Copertura e lacune» che la persona può aprire (stessa decisione ACL v2 del middleware)."""
    from django.urls import reverse

    request = context.get("request")
    attuale = getattr(getattr(request, "resolver_match", None), "view_name", "")
    user = getattr(request, "user", None)
    legacy = None
    if user is not None and getattr(user, "is_authenticated", False) and not user.is_superuser:
        try:
            from core.legacy_utils import get_legacy_user
            legacy = get_legacy_user(user)
        except Exception:
            legacy = None
    schede = []
    for nome, etichetta, aiuto in _SCHEDE_COPERTURA:
        try:
            url = reverse(nome)
        except Exception:
            continue
        ok = True
        if user is not None and not getattr(user, "is_superuser", False):
            try:
                from core.acl_v2 import check_acl_access_v2
                ok = bool(check_acl_access_v2(path=url, legacy_user=legacy, django_user=user, request=request))
            except Exception:
                ok = False
        if ok or nome == attuale:
            schede.append({"url": url, "etichetta": etichetta, "aiuto": aiuto, "attiva": nome == attuale})
    return {"schede": schede if len(schede) > 1 else []}
