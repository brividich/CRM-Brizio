"""Guide d'uso in-app dei moduli come conoscenza dell'assistente AI.

Le guide che gli utenti aprono dal pulsante «? Guida» sono la descrizione più
fedele di *come si fa* una cosa nel portale (etichette reali dei pulsanti, soglie,
permessi). Questo modulo le raccoglie in testo semplice, una sezione per capitolo,
così che il RAG le possa citare con la fonte ``guida:<slug>``.

Tre formati di partenza, tutti già presenti nel repo:

- strutture Python ``SEZIONI`` con blocchi ``("p"|"ul"|"passi"|"nota"|"def", ...)``
  (timbri, anomalie, audit/OFI, contatori, presenti, produzione, scadenzario, SMO,
  diario preposto, fornitori, CN-SGI, guide rapide per ruolo);
- template HTML delle pagine guida (assets, formazione, e-learning, persone e
  account, specifiche, glossario): si prende il blocco ``content`` e si tolgono
  tag e sintassi Django;
- Markdown della guida del Security Center.

Gate ACL: una guida entra nella risposta solo se l'utente può aprire la pagina
della guida (stessa decisione ACL v2 della rotta). Fail-closed: senza request
nessuna guida. Tutto fail-safe: una guida illeggibile viene saltata, mai
un'eccezione propagata alla chat.
"""
from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)

SOURCE_PREFIX = "guida:"


@dataclass(frozen=True)
class Guida:
    slug: str
    modulo: str
    # URL della guida: link mostrato all'utente e rotta su cui si decide l'ACL.
    url: Callable[[], str]
    testo: Callable[[], str]
    # File da cui dipende il testo (per invalidare la cache dell'indice).
    file: Callable[[], list[Path]] = lambda: []
    # Parole con cui gli utenti nominano il modulo: titolo dei chunk per il BM25 e
    # riconoscimento del modulo citato nella domanda (vedi ``guide_menzionate``).
    parole: str = ""
    # Parte riservata agli amministratori del portale (configurazione, problemi,
    # manuale di emergenza): la rotta è aperta a tutti, quindi il gate ACL non basta
    # e ``guide_consentite`` la dà solo a chi passa ``puo_vedere_admin``.
    solo_admin: bool = False


@dataclass(frozen=True)
class SezioneGuida:
    slug: str
    modulo: str
    url: str
    titolo: str
    testo: str
    parole: str = ""


# ── Conversioni ─────────────────────────────────────────────────────────────


def _blocchi_in_testo(blocchi) -> str:
    righe: list[str] = []
    for blocco in blocchi or []:
        try:
            tipo, valore = blocco
        except (TypeError, ValueError):
            continue
        if tipo == "p":
            righe.append(str(valore))
        elif tipo == "nota":
            righe.append(f"Attenzione: {valore}")
        elif tipo == "ul":
            righe.extend(f"- {voce}" for voce in valore or [])
        elif tipo == "passi":
            righe.extend(f"{i}. {voce}" for i, voce in enumerate(valore or [], 1))
        elif tipo == "def":
            for coppia in valore or []:
                try:
                    termine, spiegazione = coppia
                except (TypeError, ValueError):
                    continue
                righe.append(f"- {termine}: {spiegazione}")
        righe.append("")
    return "\n".join(righe).strip()


def sezioni_in_markdown(sezioni) -> str:
    parti: list[str] = []
    for sezione in sezioni or []:
        titolo = str(sezione.get("titolo") or "").strip()
        corpo = _blocchi_in_testo(sezione.get("blocchi"))
        if titolo and corpo:
            parti.append(f"## {titolo}\n\n{corpo}")
    return "\n\n".join(parti)


_BLOCK_CONTENT_RE = re.compile(r"{%\s*block\s+content\s*%}(.*?){%\s*endblock", re.S)
_DJ_COMMENT_RE = re.compile(r"{%\s*comment\s*%}.*?{%\s*endcomment\s*%}|{#.*?#}", re.S)
_DJ_TAG_RE = re.compile(r"{%.*?%}", re.S)
_DJ_VAR_RE = re.compile(r"{{.*?}}", re.S)
# Varianti brevi per l'utente che guarda la pagina («Puoi …» / «non abilitato per te»):
# per la conoscenza condivisa non valgono, si tolgono entrambi i rami.
_DJ_IF_ELSE_SHORT_RE = re.compile(
    r"{%\s*if\b[^%]*%}(?:(?!{%\s*(?:if|endif)\b).){0,300}?{%\s*else\s*%}"
    r"(?:(?!{%\s*(?:if|endif)\b).){0,300}?{%\s*endif\s*%}",
    re.S,
)
_STYLE_SCRIPT_RE = re.compile(r"<(style|script)\b.*?</\1\s*>", re.S | re.I)
_HEADING_RE = re.compile(r"<h([1-4])\b[^>]*>(.*?)</h\1\s*>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")


def html_in_markdown(sorgente: str) -> str:
    """Testo leggibile da un template guida: headings in Markdown, elenchi a trattini.

    Le variabili di template (soglie lette da settings) non sono risolvibili senza
    request: vengono tolte, quindi il testo resta corretto ma senza quel numero.
    """
    match = _BLOCK_CONTENT_RE.search(sorgente)
    testo = match.group(1) if match else sorgente
    testo = _DJ_COMMENT_RE.sub("", testo)
    testo = _STYLE_SCRIPT_RE.sub("", testo)
    testo = _DJ_IF_ELSE_SHORT_RE.sub("", testo)
    testo = _DJ_TAG_RE.sub("", testo)
    testo = _DJ_VAR_RE.sub("", testo)
    testo = _HEADING_RE.sub(lambda m: f"\n\n{'#' * max(2, int(m.group(1)))} {_TAG_RE.sub('', m.group(2)).strip()}\n\n", testo)
    testo = re.sub(r"<li\b[^>]*>", "\n- ", testo, flags=re.I)
    testo = re.sub(r"<(dt)\b[^>]*>", "\n- ", testo, flags=re.I)
    testo = re.sub(r"</t[hd]\s*>", " · ", testo, flags=re.I)
    testo = re.sub(r"</?(p|div|ul|ol|dl|dd|section|table|tr|br|nav|header)\b[^>]*>", "\n", testo, flags=re.I)
    testo = _TAG_RE.sub("", testo)
    testo = html.unescape(testo)
    righe = [re.sub(r"[ \t]+", " ", riga).strip() for riga in testo.splitlines()]
    righe = [re.sub(r"(\s*·\s*)+$", "", riga) for riga in righe if riga not in {"-", "←", "→"}]
    testo = "\n".join(righe)
    # Primo h1 = titolo della pagina: lo porta già il titolo del chunk.
    testo = re.sub(r"^\s*##\s+[^\n]*\n", "", testo.strip(), count=1)
    return re.sub(r"\n{3,}", "\n\n", testo).strip()


# ── Registro delle guide ────────────────────────────────────────────────────


def _reverse(name: str, query: str = "", **kwargs) -> Callable[[], str]:
    def _url() -> str:
        from django.urls import reverse

        return reverse(name, kwargs=kwargs or None) + query

    return _url


def _template_source(nome: str) -> str:
    from django.template.loader import get_template

    return get_template(nome).template.source


def _template_path(nome: str) -> list[Path]:
    from django.template.loader import get_template

    origin = getattr(get_template(nome).template, "origin", None)
    nome_file = getattr(origin, "name", "")
    return [Path(nome_file)] if nome_file else []


def _da_template(nome: str) -> tuple[Callable[[], str], Callable[[], list[Path]]]:
    return (lambda: html_in_markdown(_template_source(nome)), lambda: _template_path(nome))


def _testo_timbri() -> str:
    from timbri import guida

    return sezioni_in_markdown(guida.SEZIONI)


def _testo_kickoff() -> str:
    from tasks import guida

    return sezioni_in_markdown(guida.SEZIONI)


def _testo_anomalie() -> str:
    from anomalie import guida

    return sezioni_in_markdown(guida.SEZIONI)


def _testo_audit() -> str:
    from sistema_gestione import guida

    # I capitoli del Registro OFI sono indicizzati con la guida OFI: qui solo il resto,
    # così lo stesso testo non occupa due posti nel top-k.
    ofi_ids = {sezione.get("id") for sezione in guida.GUIDA_OFI["sezioni"]}
    return sezioni_in_markdown([s for s in guida.GUIDA_AUDIT["sezioni"] if s.get("id") not in ofi_ids])


def _testo_ofi() -> str:
    from sistema_gestione import guida

    return sezioni_in_markdown(guida.GUIDA_OFI["sezioni"])


def _testo_home() -> str:
    from dashboard import guida

    # Le sezioni ``solo_admin`` restano fuori: la guida della home è per tutti.
    return sezioni_in_markdown(guida.sezioni_per(admin=False))


def _testo_assistente() -> str:
    from ai_assistant import guida

    return sezioni_in_markdown(guida.sezioni())


_TEMPLATE_MIEI_REPORT = "core/pages/miei_report_guida.html"


def _testo_miei_report() -> str:
    # La testata della pagina (titolo, sottotitolo, «← Torna a…») non è un heading:
    # si parte dal primo capitolo.
    testo = html_in_markdown(_template_source(_TEMPLATE_MIEI_REPORT))
    inizio = re.search(r"^#{2,4} ", testo, flags=re.M)
    return testo[inizio.start():] if inizio else testo


def _file_modulo(modulo: str) -> Callable[[], list[Path]]:
    def _file() -> list[Path]:
        import importlib

        percorso = getattr(importlib.import_module(modulo), "__file__", "")
        return [Path(percorso)] if percorso else []

    return _file


def _da_sezioni(modulo: str, attributo: str = "SEZIONI") -> tuple[Callable[[], str], Callable[[], list[Path]]]:
    """Guida scritta come lista ``SEZIONI`` in ``<app>/guida.py`` (blocchi ``img`` ignorati)."""

    def _testo() -> str:
        import importlib

        return sezioni_in_markdown(getattr(importlib.import_module(modulo), attributo))

    return _testo, _file_modulo(modulo)


def _da_guida_ruolo(modulo: str, ruolo: str) -> tuple[Callable[[], str], Callable[[], list[Path]]]:
    """Guida rapida per ruolo: ``GUIDE_RUOLI[<ruolo>]["sezioni"]`` di ``<app>/guida_ruoli.py``."""

    def _testo() -> str:
        import importlib

        return sezioni_in_markdown(importlib.import_module(modulo).GUIDE_RUOLI[ruolo]["sezioni"])

    return _testo, _file_modulo(modulo)


# Documenti della guida SOC rivolti a chi usa il Security Center. Restano fuori i
# documenti della prima stesura, tecnici e superati dai capitoli 12-20:
# 01 (architettura del motore), 03-06 (add-on: parser, nomi interni delle metriche),
# 10 (guida per sviluppatori) e MAILBOX_INGESTION (provider e comandi manage.py).
_SOC_DOCS = (
    "00_START_HERE.md",
    "02_ADMIN_GUIDE.md",
    "07_ALERT_LIFECYCLE.md",
    "08_CONFIGURATION_GUIDE.md",
    "09_TROUBLESHOOTING.md",
    "11_OPERATIONS_RUNBOOK.md",
    "12_AUTOMATISMI_E_VULNERABILITA.md",
    "13_LAVORO_QUOTIDIANO.md",
    "14_INCIDENTI_E_REPORT.md",
    "15_BACKUP_VPN_KPI_ASSET.md",
    "16_IMPOSTAZIONI_E_AI.md",
    "17_MODULI_DIAGNOSTICA_DOCUMENTAZIONE.md",
    "18_REGISTRO_ACCESSI.md",
    "19_CONFORMITA_ISO27001.md",
    "20_PERSONE.md",
)

_SOC_PAROLE = "soc sicurezza informatica alert allarme allarmi vulnerabilita incidente incidenti"
# Parole in più per i capitoli che gli utenti nominano senza dire «SOC».
_SOC_PAROLE_DOC = {
    "19_CONFORMITA_ISO27001.md": "27001 iso annex evidenze",
    "20_PERSONE.md": "m365 entra mfa licenza licenze exchange",
}


def _guida_soc(nome_file: str) -> Guida:
    def _percorso() -> Path:
        from security.docs_render import GUIDE_DIR

        return GUIDE_DIR / nome_file

    def _testo() -> str:
        return _percorso().read_text(encoding="utf-8", errors="replace")

    def _url() -> str:
        from django.urls import reverse

        from security.docs_render import slug_for

        return reverse("security:doc_detail", kwargs={"slug": slug_for(nome_file)})

    slug = "soc-" + nome_file[:-3].lower().replace("_", "-")
    parole = " ".join(filter(None, (_SOC_PAROLE, _SOC_PAROLE_DOC.get(nome_file, ""))))
    return Guida(slug=slug, modulo="Security Center (SOC)", url=_url, testo=_testo, file=lambda: [_percorso()],
                 parole=parole)


# Guide ``<app>/guida.py`` in formato ``SEZIONI``: (slug, modulo, rotta, query, modulo Python, parole).
# La rotta è la pagina della guida, protetta come il modulo: la guida si vede intera
# (anche i capitoli «per chi gestisce») da chiunque la possa aprire, quindi nessun ``solo_admin``.
_GUIDE_SEZIONI = (
    ("contatori", "Contatori IT (MFC, SNMP, apparati di rete)", "contatori:guida", "", "contatori.guida",
     "contatori contatore mfc multifunzione copie toner consumabili snmp ups switch nvr telecamere copylab firmware"),
    ("presenti", "Presenti in azienda", "presenti:guida", "", "presenti.guida",
     "presenti presente presenze timbratura timbrature evacuazione appello solari"),
    ("produzione", "Controllo dimensionale (OP, P/N, FAI)", "produzione:guida", "", "produzione.guida",
     "dimensionale op fai cmm cam cpk ppk quota quote"),
    ("scadenzario", "Scadenzario", "scadenzario:guida", "", "scadenzario.guida",
     "scadenzario scadenza scadenze rinnovo rinnovi promemoria"),
    ("smo", "SMO - Schede modifica lavorazione (MOD.003)", "smo:guida", "", "smo.guida",
     "smo mod003 mod.003 lavorazione cartacea cartacee"),
    ("diario-preposto", "Diario preposto", "diario_preposto:guida", "", "diario_preposto.guida",
     "diario preposto preposti segnalazione segnalazioni ispezione ispezioni"),
    ("fornitori", "Fornitori", "fornitori:guida", "", "fornitori.guida",
     "fornitore fornitori ditta ditte durc duvri chiosco reception appalto"),
    # Refresh procedure (``procedure_refresh/guida_refresh.py``) non è qui: il Centro guide
    # ne riusa gli stessi capitoli (``centro-refresh-procedure`` e ``…-admin``).
    ("cn-sgi", "CN-SGI · Procedure", "procedure_refresh:libreria", "?guida=1", "procedure_refresh.guida",
     "cn-sgi sgi libreria procedura procedure scaffale scaffali mt mtsi manuale"),
)

# Guide rapide per ruolo (``<app>/guida_ruoli.py``): passi per chi fa quel lavoro,
# aperte dalla stessa pagina della guida completa.
_GUIDE_RUOLO = (
    ("anomalie-controllore", "Gestione anomalie · guida del controllore",
     lambda: "/gestione-anomalie?guida=controllore", "anomalie.guida_ruoli", "controllore",
     "anomalia anomalie controllore controllori clona"),
    ("anomalie-capocommessa", "Gestione anomalie · guida del capocommessa e del CAR",
     lambda: "/gestione-anomalie?guida=capocommessa", "anomalie.guida_ruoli", "capocommessa",
     "anomalia anomalie capocommessa car decidere decisione"),
    ("kickoff-gestione", "KICK-OFF · chi gestisce la commessa", _reverse("tasks:guida", "?per=gestione"),
     "tasks.guida_ruoli", "gestione", "kickoff commessa vrf convocazione incontro incontri"),
    ("kickoff-team", "KICK-OFF · chi partecipa", _reverse("tasks:guida", "?per=team"),
     "tasks.guida_ruoli", "team", "kickoff attivita incontro incontri"),
)


def _guide_dettaglio() -> list[Guida]:
    """Le guide di dettaglio dei moduli (tutto tranne il Centro guide)."""
    guide = [
        Guida("timbri", "Registro Timbri (MOD.130-RTF)", _reverse("timbri:index", "?guida=1"), _testo_timbri,
              _file_modulo("timbri.guida"), parole="timbro timbri firma firme sigla sigle"),
        Guida("kickoff", "KICK-OFF (commesse, incontri, azioni)", _reverse("tasks:guida"), _testo_kickoff,
              _file_modulo("tasks.guida"), parole="kickoff incontro incontri convocazione minuta azione azioni attivita commessa"),
        Guida("anomalie", "Gestione anomalie", lambda: "/gestione-anomalie?guida=1", _testo_anomalie,
              _file_modulo("anomalie.guida"), parole="anomalia anomalie seriale seriali capocommessa"),
        Guida("audit", "Audit interni (MT CN 12)", _reverse("sistema_gestione:audit_guida"), _testo_audit,
              _file_modulo("sistema_gestione.guida"), parole="audit auditor ispettiva ispettive"),
        Guida("registro-ofi", "Registro OFI / NC (MOD.174)", _reverse("registro_ofi:guida"), _testo_ofi,
              _file_modulo("sistema_gestione.guida"), parole="ofi conformita correttiva correttive miglioramento"),
        Guida("home", "Home del portale", _reverse("home_portale:guida"), _testo_home,
              _file_modulo("dashboard.guida"), parole="home stanza stanze self-help scaffale rspp rls preposto"),
    ]
    for slug, modulo, url_name, template, parole in (
        ("assets", "Asset e manutenzione", "assets:guida", "assets/pages/guida.html",
         "asset qr etichetta etichette stampante stampanti mfc"),
        ("formazione", "Formazione", "anagrafica:formazione_guida", "anagrafica/pages/formazione_guida.html",
         "formazione corso corsi edizione edizioni attestato attestati"),
        ("formazione-online", "Formazione online (e-learning)", "anagrafica:formazione_online_guida",
         "anagrafica/pages/formazione_online_guida.html", "elearning online quiz"),
        ("persone-account", "Persone e account", "anagrafica:guida_persone_account",
         "anagrafica/pages/guida_persone_account.html", "dipendente dipendenti account"),
        ("specifiche", "Gestione specifiche", "gestione_specifiche:guida", "gestione_specifiche/guida.html",
         "specifica specifiche"),
        ("glossario", "Glossario tecnico", "glossario_tecnico:guida", "glossario_tecnico/pages/guida.html",
         "glossario"),
    ):
        testo, file = _da_template(template)
        guide.append(Guida(slug, modulo, _reverse(url_name), testo, file, parole=parole))
    for slug, modulo, url_name, query, modulo_py, parole in _GUIDE_SEZIONI:
        testo, file = _da_sezioni(modulo_py)
        guide.append(Guida(slug, modulo, _reverse(url_name, query), testo, file, parole=parole))
    for slug, modulo, url, modulo_py, ruolo, parole in _GUIDE_RUOLO:
        testo, file = _da_guida_ruolo(modulo_py, ruolo)
        guide.append(Guida(slug, modulo, url, testo, file, parole=parole))
    # «I miei report»: pagina personale condivisa, la guida è per tutti.
    guide.append(Guida("miei-report", "I miei report", _reverse("miei_report", "?guida=1"), _testo_miei_report,
                       lambda: _template_path(_TEMPLATE_MIEI_REPORT),
                       parole="report scaricamenti scaricamento"))
    # Guide amministrative: il gate ACL sulla loro pagina le riserva a chi gestisce i permessi.
    for slug, modulo, url_name, query, template, parole in (
        ("ruoli-permessi", "Ruoli e permessi", "admin_portale:ruoli_portale", "?tab=guida",
         "admin_portale/components/ruoli_portale_guida.html", "ruolo ruoli permesso permessi matrice"),
        ("accessi", "Accessi (permessi di pagina)", "admin_portale:accessi", "?guida=1",
         "admin_portale/components/accessi_guida.html", "accessi accesso gruppo gruppi acl permesso permessi"),
        ("report-centro", "Centro report (amministrazione)", "admin_portale:centro_report", "?tab=guida",
         "admin_portale/components/centro_report_guida.html",
         "report catalogo registro emissioni layout pianificazione pianificazioni"),
    ):
        testo, file = _da_template(template)
        guide.append(Guida(slug, modulo, _reverse(url_name, query), testo, file, parole=parole))
    guide.append(Guida("assistente-ai", "Assistente AI", _reverse("ai_assistant:guida"), _testo_assistente,
                       _file_modulo("ai_assistant.guida"), parole="assistente chatbot chat conversazione conversazioni"))
    guide.extend(_guida_soc(nome) for nome in _SOC_DOCS)
    return guide


def _registro() -> list[Guida]:
    return _guide_dettaglio() + _guide_centro()


def _url_dettaglio(nome: str, query: str = "") -> str:
    """Indirizzo di una voce ``dettaglio`` del Centro guide (come ``core.views_guide._url_sicuro``)."""
    if nome.startswith("/"):
        return nome + query
    from django.urls import reverse

    return reverse(nome) + query


@lru_cache(maxsize=1)
def _moduli_centro_coperti() -> frozenset[str]:
    """Moduli del Centro guide con almeno una guida di dettaglio *davvero* registrata.

    Avere ``dettaglio`` non basta: se la guida indicata non è in ``_guide_dettaglio``
    (stesso indirizzo, non ``solo_admin``) l'assistente resterebbe senza alcun testo
    d'uso del modulo. In quel caso, e a ogni errore, il modulo non è «coperto» e il
    suo «Come si usa» viene indicizzato.
    """
    from core import guide_moduli

    registrate: set[str] = set()
    for guida in _guide_dettaglio():
        if guida.solo_admin:
            continue
        try:
            registrate.add(guida.url())
        except Exception:
            continue
    coperti: set[str] = set()
    for guida in guide_moduli.tutte():
        for _etichetta, nome, *query in guida["dettaglio"]:
            try:
                if _url_dettaglio(nome, query[0] if query else "") in registrate:
                    coperti.add(guida["slug"])
                    break
            except Exception:
                continue
    return frozenset(coperti)


def _guide_centro() -> list[Guida]:
    """Centro guide (``core/guide_moduli``).

    - «Come si usa» (``centro-<modulo>``) per tutti, tranne i moduli con una guida di
      dettaglio registrata qui sopra (timbri, anomalie, asset…, vedi
      ``_moduli_centro_coperti``): la sintesi la ripeterebbe in breve e toglierebbe
      posto nel top-k al testo completo.
    - «Amministratore e configurazione» + «Se qualcosa non va» (``centro-<modulo>-admin``)
      e il Manuale di emergenza (``centro-emergenza``): ``solo_admin``, quindi solo per
      chi vede le stesse parti nella pagina guida.
    """
    from core import guide_moduli

    try:
        coperti = _moduli_centro_coperti()
    except Exception:
        coperti = frozenset()
    elenco = []
    for guida in guide_moduli.tutte():
        base = "centro-" + guida["slug"].replace("_", "-")
        file = _file_modulo(f"core.guide_moduli.contenuti.{guida['slug']}")
        parole = guida.get("parole", "")
        if guida["solo_admin"]:
            def _testo_tutto(guida=guida) -> str:
                return sezioni_in_markdown(guide_moduli.capitoli_uso(guida))

            elenco.append(Guida(base, guida["titolo"], _reverse("guida_modulo", slug=guida["slug"]),
                                _testo_tutto, file, parole=parole, solo_admin=True))
            continue
        if guida["slug"] not in coperti:
            def _testo_uso(guida=guida) -> str:
                return sezioni_in_markdown(guide_moduli.capitoli_uso(guida))

            elenco.append(Guida(base, guida["titolo"], _reverse("guida_modulo", slug=guida["slug"]),
                                _testo_uso, file, parole=parole))
        if guida["admin"] or guida["problemi"]:
            def _testo_admin(guida=guida) -> str:
                return sezioni_in_markdown(
                    guide_moduli.capitoli(guida, "admin") + guide_moduli.capitoli(guida, "problemi")
                )

            elenco.append(Guida(
                base + "-admin", f"{guida['titolo']} · amministratore",
                _reverse("guida_modulo", "?vista=admin", slug=guida["slug"]),
                _testo_admin, file,
                parole=parole,
                solo_admin=True,
            ))
    return elenco


def guide() -> list[Guida]:
    return _registro()


# ── Testo indicizzabile ─────────────────────────────────────────────────────


def _sezioni_markdown(testo: str) -> list[tuple[str, str]]:
    """(titolo, corpo) per ogni heading ``#``/``##``/``###`` del testo."""
    sezioni: list[tuple[str, list[str]]] = []
    titolo = ""
    righe: list[str] = []
    for riga in testo.splitlines():
        heading = re.match(r"^\s{0,3}#{1,3}\s+(.+?)\s*$", riga)
        if heading:
            if righe and "\n".join(righe).strip():
                sezioni.append((titolo, righe))
            titolo = heading.group(1).strip()
            righe = []
        else:
            righe.append(riga)
    if righe and "\n".join(righe).strip():
        sezioni.append((titolo, righe))
    return [(t, "\n".join(r).strip()) for t, r in sezioni]


@lru_cache(maxsize=1)
def _sezioni_cache(_firma: tuple) -> tuple[SezioneGuida, ...]:
    risultato: list[SezioneGuida] = []
    for guida in guide():
        try:
            testo = guida.testo()
            url = guida.url()
        except Exception as exc:  # guida assente/illeggibile: si salta
            logger.debug("ai_assistant: guida %s non indicizzata: %s", guida.slug, exc)
            continue
        for titolo, corpo in _sezioni_markdown(testo or ""):
            # Indici e sommari («In questa guida»): solo righe corte, nessuna frase.
            if len(corpo) < 40 or not any(len(riga) >= 50 for riga in corpo.splitlines()):
                continue
            risultato.append(SezioneGuida(guida.slug, guida.modulo, url, titolo or guida.modulo, corpo, guida.parole))
    return tuple(risultato)


def firma() -> tuple:
    """Firma economica per invalidare l'indice RAG quando cambia un file di guida."""
    voci: list[tuple] = []
    for guida in guide():
        try:
            for path in guida.file():
                stat = path.stat()
                voci.append((guida.slug, str(path), stat.st_mtime_ns, stat.st_size))
        except Exception:
            voci.append((guida.slug, "", 0, 0))
    return tuple(voci)


def sezioni() -> tuple[SezioneGuida, ...]:
    try:
        return _sezioni_cache(firma())
    except Exception as exc:
        logger.debug("ai_assistant: indicizzazione guide fallita: %s", exc)
        return ()


def guide_menzionate(tokens, tokenize: Callable[[str], list[str]] = str.split) -> frozenset[str]:
    """Slug delle guide il cui modulo è nominato fra i token della domanda.

    ``tokenize`` è lo stesso tokenizzatore del RAG (stemming compreso), così parole
    del modulo e domanda si confrontano nella stessa forma.
    """
    presenti = set(tokens or ())
    if not presenti:
        return frozenset()
    trovate: set[str] = set()
    for guida in guide():
        parole = set(tokenize(guida.parole))
        if parole & presenti:
            trovate.add(guida.slug)
    return frozenset(trovate)


# Domande da amministratore: configurazione, permessi, errori, servizi del server.
_INTENTO_ADMIN_RE = re.compile(
    r"configur|impostazion|amministr|permess|\berror|non\s+(funzion|parte|partono|arriva|arrivano|va\b|si\s+apre)|"
    r"bloccat|problem|risolv|sincronizz|riavvi|\bserver\b|\blog\b|qcluster|backup|ripristin|emergenz|\.env\b",
    re.IGNORECASE,
)


def guide_admin_pertinenti(prompt: str, tokens, tokenize: Callable[[str], list[str]] = str.split) -> frozenset[str]:
    """Guide ``solo_admin`` utili per la domanda.

    Tutte se la domanda è da amministratore («la sincronizzazione non parte»);
    altrimenti solo quelle del modulo nominato. Così configurazione e problemi non
    tolgono posto alle risposte d'uso («a chi è in carico un'anomalia?»).
    """
    admin = {g.slug for g in guide() if g.solo_admin}
    if _INTENTO_ADMIN_RE.search(prompt or ""):
        return frozenset(admin)
    return frozenset(admin & guide_menzionate(tokens, tokenize))


def slug_da_source(source: str) -> str | None:
    if not source.startswith(SOURCE_PREFIX):
        return None
    return source[len(SOURCE_PREFIX):].split("#", 1)[0] or None


# ── Gate ACL ────────────────────────────────────────────────────────────────


def guide_consentite(request) -> frozenset[str]:
    """Slug delle guide che l'utente potrebbe aprire nel portale (ACL v2 della rotta).

    Fail-closed: request assente → nessuna guida. Superuser o legacy-auth spenta
    (dev/test, il middleware non applica gate) → tutte. Le guide ``solo_admin``
    (parti per amministratori del Centro guide) solo a chi le vede nella pagina.
    """
    if request is None:
        return frozenset()
    elenco = guide()
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return frozenset()
    try:
        from core.legacy_utils import get_legacy_user, legacy_auth_enabled
    except Exception:
        return frozenset()
    try:
        from core.guide_moduli import puo_vedere_admin

        admin = puo_vedere_admin(request)
    except Exception:
        admin = False
    if not admin:
        elenco = [g for g in elenco if not g.solo_admin]
    if getattr(user, "is_superuser", False) or not legacy_auth_enabled():
        return frozenset(g.slug for g in elenco)

    # Stessa politica dell'ACLMiddleware (pagine condivise comprese: /guide/, guida
    # della home e dell'assistente), così una guida arriva a chi la può aprire.
    from core.middleware import acl_allows_path

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    consentite: set[str] = set()
    for guida in elenco:
        try:
            path = guida.url().split("?", 1)[0]
            if acl_allows_path(path, django_user=user, legacy_user=legacy_user, request=request):
                consentite.add(guida.slug)
        except Exception:
            continue
    return frozenset(consentite)
