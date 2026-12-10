"""MOD.177 «E-mail gruppi e liste distribuzione»: il foglio a schede generato dai dati di SOC › Persone.

Chi configura il SOC sceglie in ``/soc/persone/mod177/`` quali gruppi, quali caselle (con chi le usa,
scelto a mano: i permessi delle caselle condivise non sono esposti da Graph) e quali alias compaiono.
Dopo ogni lettura ``persone_m365`` (ogni mattina alle 06:35 e con «Aggiorna ora»)
:func:`aggiorna_se_cambiato` confronta l'impronta del contenuto con l'ultima pubblicazione e, se è
cambiata, rigenera il PDF e **sovrascrive** il file nella cartella SharePoint scelta. La revisione non
avanza da sola: cambia solo quando cambia il modello del foglio e si imposta a mano nella pagina.

Ogni pubblicazione (automatica o manuale, riuscita o no) resta in ``PubblicazioneMod177``.
"""
from __future__ import annotations

import hashlib
import json
import logging
from io import BytesIO

from django.utils import timezone

logger = logging.getLogger(__name__)

# Versione del modello grafico: entra nell'impronta, così un cambio di impaginazione ripubblica il file.
MODELLO = "A-1"
NOME_FILE_DEFAULT = "Email gruppi e liste distribuzione rev.{rev}.pdf"
AZIENDA_DEFAULT = "Costruzioni Novicrom srl"
CODICE = "MOD.177"
TITOLO = "E-mail gruppi e liste distribuzione"

TIPI_FOGLIO = {
    "lista": ("Lista di distribuzione", "#002b5c"),
    "condivisa": ("Casella condivisa", "#0f766e"),
    "m365": ("Gruppo Microsoft 365", "#7c3aed"),
    "sicurezza": ("Gruppo di sicurezza con mail", "#475569"),
}
DEFINIZIONI = [
    ("Lista di distribuzione", "un indirizzo che inoltra la mail a tutti i membri, senza doverli scrivere uno per uno."),
    ("Casella condivisa", "una casella a cui accedono più persone senza condividere la password; con i log di audit "
                          "attivi le attività di ciascuno restano tracciate."),
    ("Gruppo Microsoft 365", "un gruppo con casella, calendario e file in comune (Teams, SharePoint); la mail arriva a tutti i membri."),
    ("Alias", "un indirizzo in più di una casella o di un gruppo: la mail arriva all'indirizzo principale."),
]

K_ATTIVO = "persone.mod177.attivo"
K_REV = "persone.mod177.rev"
K_DATA_REV = "persone.mod177.data_rev"
K_AZIENDA = "persone.mod177.azienda"
K_DRIVE = "persone.mod177.drive_id"
K_CARTELLA = "persone.mod177.cartella"
K_CARTELLA_URL = "persone.mod177.cartella_url"
K_NOME_FILE = "persone.mod177.nome_file"
K_MANUALI = "persone.mod177.voci_manuali"
MANUALI_MAX = 80
TIPI_MANUALI = [("lista", "Lista di distribuzione"), ("condivisa", "Casella condivisa"), ("m365", "Gruppo Microsoft 365"),
                ("sicurezza", "Gruppo di sicurezza con mail"), ("alias", "Alias (arriva a…)")]


# --- Impostazioni -------------------------------------------------------------------------------

def impostazioni() -> dict:
    from security.services.configuration import get_setting

    try:
        rev = max(0, int(get_setting(K_REV, 1)))
    except (TypeError, ValueError):
        rev = 1
    return {
        "attivo": bool(get_setting(K_ATTIVO, False)),
        "rev": rev,
        "data_rev": str(get_setting(K_DATA_REV, "") or ""),
        "azienda": str(get_setting(K_AZIENDA, "") or "") or AZIENDA_DEFAULT,
        "drive_id": str(get_setting(K_DRIVE, "") or ""),
        "cartella": str(get_setting(K_CARTELLA, "") or ""),
        "cartella_url": str(get_setting(K_CARTELLA_URL, "") or ""),
        "nome_file_modello": str(get_setting(K_NOME_FILE, "") or "") or NOME_FILE_DEFAULT,
    }


def salva_impostazione(chiave: str, valore, actor=None) -> None:
    from security.services.configuration import set_setting

    set_setting(chiave, valore, actor=actor, category="avvisi")


def nome_file(imp: dict | None = None) -> str:
    imp = imp or impostazioni()
    modello = imp["nome_file_modello"]
    try:
        nome = modello.format(rev=imp["rev"])
    except (KeyError, IndexError, ValueError):
        nome = NOME_FILE_DEFAULT.format(rev=imp["rev"])
    nome = nome.replace("/", "-").replace("\\", "-").replace("..", ".").strip()
    return nome if nome.lower().endswith(".pdf") else f"{nome}.pdf"


def destinazione_impostata(imp: dict | None = None) -> bool:
    imp = imp or impostazioni()
    return bool(imp["drive_id"])


# --- Contenuto ----------------------------------------------------------------------------------

def _tipo_gruppo(g) -> str:
    from security.models import GruppoM365

    return {GruppoM365.TIPO_DISTRIBUZIONE: "lista", GruppoM365.TIPO_M365: "m365"}.get(g.tipo, "sicurezza")


def _nome_membro(m) -> str:
    nome = (m.utente.nome if m.utente_id and m.utente else "") or m.nome or m.email or "?"
    if m.tipo_membro == "group":
        nome += " (gruppo)"
    elif m.esterno:
        nome += " (esterno)"
    return nome


def dati() -> dict:
    """Il contenuto del foglio: ``voci`` (indirizzo, tipo, membri) e ``alias`` (alias, indirizzo principale)."""
    from security.models import GruppoM365, UtenteM365

    voci, alias = [], []
    for g in GruppoM365.objects.filter(nel_mod177=True, presente=True).prefetch_related("membri__utente"):
        indirizzo = (g.email or g.nome or "").lower() if g.email else (g.nome or "")
        membri = sorted({_nome_membro(m) for m in g.membri.all()}, key=str.casefold)
        voci.append({"indirizzo": indirizzo, "nome": g.nome, "tipo": _tipo_gruppo(g), "membri": membri})
        alias += [(a, indirizzo) for a in g.mod177_alias or [] if a in (g.alias_mail or [])]
    for u in UtenteM365.objects.filter(nel_mod177=True, presente=True).prefetch_related("mod177_usata_da"):
        indirizzo = (u.email or u.upn or "").lower()
        membri = sorted({x.nome or x.upn for x in u.mod177_usata_da.all()}, key=str.casefold)
        voci.append({"indirizzo": indirizzo, "nome": u.nome, "tipo": "condivisa", "membri": membri})
    for u in UtenteM365.objects.filter(presente=True).exclude(mod177_alias=[]).only("email", "upn", "alias_mail", "mod177_alias"):
        principale = (u.email or u.upn or "").lower()
        alias += [(a, principale) for a in u.mod177_alias or [] if a in (u.alias_mail or [])]
    # Voci scritte a mano (n.21): indirizzi che Microsoft 365 non espone bene, es. «sgi@… comprende TUTTI gli indirizzi».
    gia = {v["indirizzo"] for v in voci}
    for m in voci_manuali():
        if m["tipo"] == "alias":
            alias.append((m["indirizzo"], m["testo"].strip().lower()))
        elif m["indirizzo"] not in gia:
            membri = [x.strip() for x in m["testo"].splitlines() if x.strip()]
            voci.append({"indirizzo": m["indirizzo"], "nome": "", "tipo": m["tipo"], "membri": membri, "a_mano": True})
    voci.sort(key=lambda v: v["indirizzo"])
    return {"voci": voci, "alias": sorted(set(alias))}


def impronta(contenuto: dict, imp: dict) -> str:
    base = {"dati": contenuto, "rev": imp["rev"], "data_rev": imp["data_rev"], "azienda": imp["azienda"], "modello": MODELLO}
    return hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# --- PDF (modello A: schede su A3 orizzontale) --------------------------------------------------

def genera_pdf(contenuto: dict, imp: dict, quando=None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    quando = timezone.localtime(quando or timezone.now())
    navy, arancio = colors.HexColor("#002b5c"), colors.HexColor("#ff6b00")
    testo, muted, bordo, alt = (colors.HexColor(c) for c in ("#1e293b", "#64748b", "#e2e8f0", "#f8fafc"))

    def st(font="Helvetica", size=8, leading=10.2, color=testo, **k):
        return ParagraphStyle("s", fontName=font, fontSize=size, leading=leading, textColor=color, **k)

    s_ind, s_tipo, s_mem = st("Helvetica-Bold", 8.6, 10.5, colors.white), st(size=6.4, leading=8, color=colors.white), st()
    s_small, s_h2, s_cell = st(size=7.4, leading=9.4, color=muted), st("Helvetica-Bold", 11, 14, navy, spaceBefore=4, spaceAfter=4), st(size=8.4, leading=10.6)
    rev_testo = f"Rev. {imp['rev']}"
    voci = contenuto["voci"]
    piede_sx = f"Aggiornato dal SOC il {quando:%d/%m/%Y} alle {quando:%H:%M} · {len(voci)} indirizz{'o' if len(voci) == 1 else 'i'}"
    piede_dx = f"{CODICE} {rev_testo}" + (f" del {imp['data_rev']}" if imp["data_rev"] else "")
    size = landscape(A3)
    w, h = size
    m = 12 * mm

    def testata(c, _doc):
        y = h - m - 14 * mm
        celle = [(m, 52 * mm, imp["azienda"], 10), (m + 52 * mm, 26 * mm, CODICE, 11),
                 (m + 78 * mm, w - 2 * m - 78 * mm - 26 * mm, TITOLO, 12), (w - m - 26 * mm, 26 * mm, rev_testo, 10)]
        c.saveState()
        c.setStrokeColor(navy)
        c.setLineWidth(0.8)
        for x, cw, t, fs in celle:
            c.rect(x, y, cw, 14 * mm, stroke=1, fill=0)
            c.setFont("Helvetica-Bold", fs)
            c.setFillColor(navy)
            c.drawCentredString(x + cw / 2, y + 5.2 * mm, t)
        c.setFillColor(arancio)
        c.rect(m, y - 1.2 * mm, w - 2 * m, 0.9 * mm, stroke=0, fill=1)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(muted)
        c.drawString(m, 7 * mm, piede_sx)
        c.drawRightString(w - m, 7 * mm, f"{piede_dx} · pagina {c.getPageNumber()}")
        c.restoreState()

    buf = BytesIO()
    doc = BaseDocTemplate(buf, pagesize=size, leftMargin=m, rightMargin=m, topMargin=34 * mm, bottomMargin=14 * mm,
                          title=f"{CODICE} {TITOLO}", author=imp["azienda"])
    doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(m, 14 * mm, w - 2 * m, h - 48 * mm, id="f", leftPadding=0, rightPadding=0)],
                                       onPage=testata)])

    tipi_presenti = [t for t in TIPI_FOGLIO if any(v["tipo"] == t for v in voci)] or ["lista"]

    def legenda():
        celle = []
        for t in tipi_presenti:
            etich, col = TIPI_FOGLIO[t]
            celle += [Table([[""]], colWidths=4 * mm, rowHeights=4 * mm, style=[("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(col))]),
                      Paragraph(escape(etich), s_small)]
        return Table([celle], colWidths=[5 * mm, 44 * mm] * len(tipi_presenti), hAlign="LEFT",
                     style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])

    ncol, gap = 6, 5 * mm
    larg = (doc.width - gap * (ncol - 1)) / ncol

    def scheda(v):
        etich, col = TIPI_FOGLIO[v["tipo"]]
        colore = colors.HexColor(col)
        righe = [[Paragraph(escape(v["indirizzo"]), s_ind)], [Paragraph(escape(etich.upper()), s_tipo)]]
        righe += [[Paragraph(escape(n), s_mem)] for n in v["membri"]] or [[Paragraph("<i>nessun membro</i>", s_small)]]
        t = Table(righe, colWidths=[larg])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 1), colore), ("BOX", (0, 0), (-1, -1), 0.6, colore),
                               ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
                               ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, alt]), ("LEFTPADDING", (0, 0), (-1, -1), 5)]))
        return t

    # Schede in colonne, dall'alto in basso e da sinistra a destra (ordine alfabetico), su più pagine se serve.
    leg = legenda()
    _lw, leg_h = leg.wrap(doc.width, doc.height)
    limite = doc.height - leg_h - 6 * mm
    schede = []
    for v in voci:
        t = scheda(v)
        _sw, sh = t.wrap(larg, limite)
        schede.append((t, min(sh, limite)))
    spazio = 4 * mm

    def impagina(obiettivo):
        pagine, colonne, alt_col = [], [[]], 0.0
        for t, sh in schede:
            if colonne[-1] and alt_col + sh > obiettivo:
                if len(colonne) == ncol:
                    pagine.append(colonne)
                    colonne = []
                colonne.append([])
                alt_col = 0.0
            colonne[-1] += [t, Spacer(1, spazio)]
            alt_col += sh + spazio
        pagine.append(colonne)
        return pagine

    # Colonne il più possibile pari: si alza l'altezza obiettivo finché tutto sta nel minor numero di pagine.
    totale = sum(sh + spazio for _t, sh in schede)
    obiettivo = min(limite, max(totale / ncol, max((sh + spazio for _t, sh in schede), default=0)))
    pagine = impagina(obiettivo)
    minimo_pagine = max(1, -(-int(totale) // int(ncol * limite)))
    while len(pagine) > minimo_pagine and obiettivo < limite:
        obiettivo = min(limite, obiettivo * 1.04 + 1)
        pagine = impagina(obiettivo)

    storia = []
    for i, cols in enumerate(pagine):
        if i:
            storia.append(PageBreak())
        storia += [leg, Spacer(1, 4 * mm)]
        cols = cols + [[] for _ in range(ncol - len(cols))]
        storia.append(Table([cols], colWidths=[larg + gap] * (ncol - 1) + [larg],
                            style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]))

    alias = contenuto["alias"]
    defs = [Paragraph(f"<b>{escape(t)}</b>: {escape(s)}", s_small) for t, s in DEFINIZIONI]
    blocco_def = [Paragraph("Che cosa sono", s_h2), *defs]
    if alias:
        meta = (len(alias) + 1) // 2
        righe = []
        for i in range(meta):
            riga = []
            for a, p in (alias[i], alias[i + meta] if i + meta < len(alias) else ("", "")):
                riga += [Paragraph(f"<b>{escape(a)}</b>", s_cell), Paragraph(f"→ {escape(p)}" if p else "", s_cell)]
            righe.append(riga)
        tab_alias = Table(righe, colWidths=[doc.width * 0.15, doc.width * 0.15] * 2, hAlign="LEFT",
                          style=[("LINEBELOW", (0, 0), (-1, -1), 0.3, bordo), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 0)])
        storia += [Spacer(1, 4 * mm), Paragraph("ALIAS", s_h2), tab_alias]
    storia += [Spacer(1, 4 * mm), *blocco_def]
    doc.build(storia)
    return buf.getvalue()


# --- Pubblicazione ------------------------------------------------------------------------------

def ultima_pubblicazione():
    from security.models import PubblicazioneMod177

    return PubblicazioneMod177.objects.filter(esito=PubblicazioneMod177.PUBBLICATO).first()


def aggiorna_se_cambiato(*, forza: bool = False, manuale: bool = False, utente: str = "") -> dict:
    """Ripubblica il MOD.177 se il contenuto (o rev, modello, nome file) è cambiato dall'ultima pubblicazione.

    Automatico (dopo la lettura): solo con l'aggiornamento acceso e la cartella impostata, altrimenti
    ``skipped``. Manuale («Pubblica ora»): ``forza`` ripubblica anche senza modifiche.
    """
    from core import sharepoint_upload as sp
    from security.models import PubblicazioneMod177

    imp = impostazioni()
    if not manuale and not imp["attivo"]:
        return {"skipped": "aggiornamento automatico del MOD.177 spento"}
    if not destinazione_impostata(imp):
        return {"skipped": "cartella SharePoint del MOD.177 non impostata"} if not manuale else \
            {"errore": "Imposta prima la cartella SharePoint in cui pubblicare il file."}
    contenuto = dati()
    if not contenuto["voci"]:
        return {"skipped": "nessun indirizzo scelto per il MOD.177"} if not manuale else \
            {"errore": "Nessun indirizzo scelto: spunta almeno un gruppo o una casella."}
    nome = nome_file(imp)
    imp_hash = impronta(contenuto, imp)
    ultima = ultima_pubblicazione()
    if not forza and ultima and ultima.impronta == imp_hash and ultima.nome_file == nome:
        if manuale:
            PubblicazioneMod177.objects.create(esito=PubblicazioneMod177.INVARIATO, rev=imp["rev"], impronta=imp_hash,
                                               indirizzi=len(contenuto["voci"]), nome_file=nome, manuale=True, utente=utente[:150],
                                               web_url=ultima.web_url, messaggio="Nessuna modifica dall'ultima pubblicazione.")
        return {"invariato": True, "web_url": ultima.web_url}
    base = {"rev": imp["rev"], "impronta": imp_hash, "indirizzi": len(contenuto["voci"]), "nome_file": nome,
            "manuale": manuale, "utente": utente[:150]}
    try:
        pdf = genera_pdf(contenuto, imp)
        web_url = sp.carica(nome, pdf, drive_id=imp["drive_id"], cartella=imp["cartella"], sovrascrivi=True, radice=True)
    except Exception as exc:  # noqa: BLE001 - errore di SharePoint/Graph o del PDF: resta nello storico
        testo = str(exc)[:500] or type(exc).__name__
        if not isinstance(exc, sp.SharePointUploadError):
            logger.exception("MOD.177 non pubblicato")
        PubblicazioneMod177.objects.create(esito=PubblicazioneMod177.ERRORE, messaggio=testo, **base)
        return {"errore": testo}
    web_url = web_url if str(web_url).startswith("https://") else ""
    PubblicazioneMod177.objects.create(esito=PubblicazioneMod177.PUBBLICATO, web_url=web_url,
                                       messaggio=_motivo(ultima, contenuto), **base)
    return {"pubblicato": True, "indirizzi": len(contenuto["voci"]), "web_url": web_url}


def _motivo(ultima, contenuto) -> str:
    if ultima is None:
        return "Prima pubblicazione."
    return f"Contenuto cambiato dall'ultima pubblicazione del {timezone.localtime(ultima.quando):%d/%m/%Y %H:%M}."


# --- Voci scritte a mano -------------------------------------------------------------------------

def voci_manuali() -> list[dict]:
    """[{"indirizzo", "tipo", "testo"}]: per gli alias ``testo`` è l'indirizzo a cui arriva, per gli altri i membri (uno per riga)."""
    from security.services.configuration import get_setting

    out = []
    for v in get_setting(K_MANUALI, []) or []:
        if isinstance(v, dict) and str(v.get("indirizzo") or "").strip() and v.get("tipo") in dict(TIPI_MANUALI):
            out.append({"indirizzo": str(v["indirizzo"]).strip().lower()[:255], "tipo": v["tipo"], "testo": str(v.get("testo") or "")[:1000]})
    return out


def salva_manuali(post, actor=None) -> tuple[int, list[str]]:
    """Righe ``man_indirizzo``/``man_tipo``/``man_testo`` della pagina (vuote = tolte). Ritorna (quante, errori)."""
    indirizzi, tipi, testi = post.getlist("man_indirizzo"), post.getlist("man_tipo"), post.getlist("man_testo")
    voci, errori, visti = [], [], set()
    for i, indirizzo in enumerate(indirizzi):
        indirizzo = (indirizzo or "").strip().lower()
        if not indirizzo:
            continue
        tipo = tipi[i] if i < len(tipi) and tipi[i] in dict(TIPI_MANUALI) else "lista"
        testo = (testi[i] if i < len(testi) else "").strip()[:1000]
        if "@" not in indirizzo or " " in indirizzo:
            errori.append(f"«{indirizzo}» non è un indirizzo mail")
            continue
        if tipo == "alias" and "@" not in testo:
            errori.append(f"Alias «{indirizzo}»: scrivi in «Comprende» l'indirizzo a cui arriva")
            continue
        if (indirizzo, tipo) in visti:
            continue
        visti.add((indirizzo, tipo))
        voci.append({"indirizzo": indirizzo[:255], "tipo": tipo, "testo": testo})
    salva_impostazione(K_MANUALI, voci[:MANUALI_MAX], actor)
    return len(voci[:MANUALI_MAX]), errori


# --- Scelte per la pagina -----------------------------------------------------------------------

def _dominio_interno(indirizzo: str) -> bool:
    return bool(indirizzo) and "@" in indirizzo and not indirizzo.lower().endswith(".onmicrosoft.com")


def candidati(*, tutte_le_caselle: bool = False) -> dict:
    """Gruppi con indirizzo, caselle che non sono di una persona (con o senza licenza) e alias, per le scelte della pagina.

    ``tutte_le_caselle``: anche le caselle delle persone (es. una casella «sgi@» classificata come persona).
    """
    from security.models import GruppoM365, UtenteM365

    gruppi = list(GruppoM365.objects.filter(presente=True).exclude(email="").order_by("email"))
    caselle = [u for u in UtenteM365.objects.filter(presente=True, ospite=False).exclude(email="").prefetch_related("mod177_usata_da").order_by("email")
               if tutte_le_caselle or u.nel_mod177 or u.tipo != UtenteM365.TIPO_PERSONA or u.mod177_alias]
    persone = list(UtenteM365.objects.filter(presente=True, ospite=False, tipo=UtenteM365.TIPO_PERSONA).order_by("nome").only("pk", "nome", "upn"))
    alias = []
    for g in gruppi:
        alias += [{"alias": a, "principale": g.email.lower(), "chiave": f"g{g.pk}:{a}", "scelto": a in (g.mod177_alias or [])}
                  for a in g.alias_mail or [] if _dominio_interno(a)]
    for u in UtenteM365.objects.filter(presente=True, ospite=False).exclude(alias_mail=[]).order_by("email"):
        alias += [{"alias": a, "principale": (u.email or u.upn).lower(), "chiave": f"u{u.pk}:{a}", "scelto": a in (u.mod177_alias or [])}
                  for a in u.alias_mail or [] if _dominio_interno(a)]
    alias.sort(key=lambda x: x["alias"])
    return {"gruppi": gruppi, "caselle": caselle, "persone": persone, "alias": alias}


def salva_scelte(post) -> int:
    """Applica le spunte della pagina. Ritorna quante voci sono cambiate."""
    from django.db import transaction

    from security.models import GruppoM365, UtenteM365

    gruppi_si = {int(x) for x in post.getlist("gruppo") if str(x).isdigit()}
    caselle_si = {int(x) for x in post.getlist("casella") if str(x).isdigit()}
    alias_si: dict[str, set] = {}
    for chiave in post.getlist("alias"):
        if ":" in chiave and chiave[:1] in ("g", "u") and chiave[1:].split(":", 1)[0].isdigit():
            owner, a = chiave.split(":", 1)
            alias_si.setdefault(owner, set()).add(a.lower())
    cambiati = 0
    with transaction.atomic():
        for g in GruppoM365.objects.filter(presente=True):
            nuovo_alias = sorted(alias_si.get(f"g{g.pk}", set()) & set(g.alias_mail or []))
            nel = g.pk in gruppi_si
            if (g.nel_mod177, sorted(g.mod177_alias or [])) != (nel, nuovo_alias):
                g.nel_mod177, g.mod177_alias = nel, nuovo_alias
                g.save(update_fields=["nel_mod177", "mod177_alias", "aggiornato_il"])
                cambiati += 1
        candidati_caselle = {int(x) for x in post.getlist("casella_vista") if str(x).isdigit()}
        for u in UtenteM365.objects.filter(presente=True).filter(pk__in=candidati_caselle | caselle_si | {
                int(k[1:]) for k in alias_si if k.startswith("u")} | set(UtenteM365.objects.filter(nel_mod177=True).values_list("pk", flat=True))
                | set(UtenteM365.objects.exclude(mod177_alias=[]).values_list("pk", flat=True))):
            nel = u.pk in caselle_si
            nuovo_alias = sorted(alias_si.get(f"u{u.pk}", set()) & set(u.alias_mail or []))
            usata = {int(x) for x in post.getlist(f"usata_da_{u.pk}") if str(x).isdigit()}
            prima_usata = set(u.mod177_usata_da.values_list("pk", flat=True))
            cambia_usata = f"usata_da_vista_{u.pk}" in post and usata != prima_usata
            if (u.nel_mod177, sorted(u.mod177_alias or [])) != (nel, nuovo_alias) or cambia_usata:
                u.nel_mod177, u.mod177_alias = nel, nuovo_alias
                u.save(update_fields=["nel_mod177", "mod177_alias", "aggiornato_il"])
                if cambia_usata:
                    u.mod177_usata_da.set(UtenteM365.objects.filter(pk__in=usata))
                cambiati += 1
    return cambiati
