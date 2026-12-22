"""Copertura per punto della norma: quali report e pagine del portale danno evidenza, con che stato.

I titoli dei punti sono brevi descrizioni scritte per il portale, non il testo delle norme.
«Senza evidenza» significa che il portale non la calcola: può esistere fuori dal portale.
"""
from __future__ import annotations

import re

from django.urls import NoReverseMatch, reverse

from .registry import EN_9100, ISO_9001, ISO_27001, ISO_45001, PDR_125
from .stato import ORDINE

# Punti comuni alle norme con la stessa struttura.
_CONTESTO = (("4.1", "Contesto dell'organizzazione"), ("4.2", "Parti interessate e loro requisiti"),
             ("4.3", "Campo di applicazione"), ("4.4", "Sistema di gestione e processi"),
             ("5.1", "Leadership e impegno"), ("5.2", "Politica"), ("5.3", "Ruoli e responsabilità"))
_VALUTAZIONE = (("9.1", "Monitoraggio, misurazione e analisi"), ("9.2", "Audit interni"), ("9.3", "Riesame della direzione"))
_QUALITA = (
    *_CONTESTO, ("6.1", "Rischi e opportunità"), ("6.2", "Obiettivi per la qualità"), ("6.3", "Pianificazione delle modifiche"),
    ("7.1", "Risorse: persone, infrastruttura, ambiente"), ("7.1.5", "Strumenti di misura"), ("7.2", "Competenza"),
    ("7.3", "Consapevolezza"), ("7.4", "Comunicazione"), ("7.5", "Informazioni documentate"),
    ("8.1", "Pianificazione e controllo operativi"), ("8.2", "Requisiti dei prodotti e servizi"),
    ("8.3", "Progettazione e sviluppo"), ("8.4", "Fornitori e processi esterni"), ("8.5", "Produzione ed erogazione"),
    ("8.6", "Rilascio dei prodotti"), ("8.7", "Prodotti non conformi"), *_VALUTAZIONE,
    ("10.1", "Opportunità di miglioramento"), ("10.2", "Non conformità e azioni correttive"), ("10.3", "Miglioramento continuo"),
)
_SOLO_9100 = (("8.1.1", "Rischi operativi"), ("8.1.2", "Gestione della configurazione"), ("8.1.3", "Sicurezza del prodotto"),
              ("8.1.4", "Prevenzione delle parti contraffatte"), ("8.5.1.2", "Processi speciali"))
PUNTI: dict[str, tuple[tuple[str, str], ...]] = {
    ISO_9001: _QUALITA,
    EN_9100: tuple(sorted((*_QUALITA, *_SOLO_9100), key=lambda v: [int(x) for x in v[0].split(".")])),
    ISO_45001: (
        *_CONTESTO, ("5.4", "Consultazione e partecipazione dei lavoratori"), ("6.1.2", "Pericoli e valutazione dei rischi"),
        ("6.1.3", "Requisiti di legge"), ("6.2", "Obiettivi per la sicurezza"), ("7.1", "Risorse"), ("7.2", "Competenza"),
        ("7.3", "Consapevolezza"), ("7.4", "Comunicazione"), ("7.5", "Informazioni documentate"),
        ("8.1.2", "Eliminazione dei pericoli e riduzione dei rischi"), ("8.1.3", "Gestione dei cambiamenti"),
        ("8.1.4", "Approvvigionamento e appaltatori"), ("8.2", "Preparazione alle emergenze"),
        ("9.1.1", "Monitoraggio e misurazione"), ("9.1.2", "Valutazione della conformità"), ("9.2", "Audit interni"),
        ("9.3", "Riesame della direzione"), ("10.2", "Incidenti, non conformità e azioni correttive"),
        ("10.3", "Miglioramento continuo"),
    ),
    ISO_27001: (
        *_CONTESTO, ("6.1.2", "Valutazione del rischio"), ("6.1.3", "Trattamento del rischio e SoA"),
        ("6.2", "Obiettivi per la sicurezza delle informazioni"), ("7.1", "Risorse"), ("7.2", "Competenza"),
        ("7.3", "Consapevolezza"), ("7.4", "Comunicazione"), ("7.5", "Informazioni documentate"),
        ("8.1", "Pianificazione e controllo operativi"), ("8.2", "Valutazione periodica del rischio"),
        ("8.3", "Attuazione del trattamento"), *_VALUTAZIONE, ("10.1", "Miglioramento continuo"),
        ("10.2", "Non conformità e azioni correttive"),
    ),
    PDR_125: (("5.2", "Cultura e strategia"), ("5.3", "Governance"), ("5.4", "Processi HR"), ("5.5", "Opportunità di crescita"),
              ("5.6", "Equità remunerativa"), ("5.7", "Tutela della genitorialità")),
}

# Pagine del portale che danno evidenza senza essere un report. Le route assenti si saltano.
_PAGINE_COMUNI = {
    "4.4": (("Catalogo dei processi", "sistema_gestione:processi_catalogo"),),
    "6.2": (("Obiettivi del riesame", "sistema_gestione:riesame_elenco"),),
    "7.5": (("Libreria documenti SGI", "procedure_refresh:libreria"),),
    "9.1": (("Indicatori di processo", "sistema_gestione:indicatori"),),
    "9.2": (("Audit interni nel SGI", "sistema_gestione:audit_index"),),
    "9.3": (("Verbali di riesame", "sistema_gestione:riesame_elenco"),),
}
_PAGINE_QUALITA = {
    **_PAGINE_COMUNI,
    "8.2": (("Specifiche cliente", "gestione_specifiche:lista"),),
    "8.5": (("Modifiche SMO", "smo:elenco"),),
    "8.7": (("Anomalie di produzione e decisione sul materiale", "gestione_anomalie_page"),),
}
_RISCHI_ISMS = (("Analisi dei rischi", "sistema_gestione:soa_rischi"),)
PAGINE: dict[str, dict[str, tuple[tuple[str, str], ...]]] = {
    ISO_9001: _PAGINE_QUALITA,
    EN_9100: _PAGINE_QUALITA,
    ISO_45001: _PAGINE_COMUNI,
    ISO_27001: {**_PAGINE_COMUNI, "6.1.2": _RISCHI_ISMS, "8.2": _RISCHI_ISMS},
    PDR_125: {},
}

# (spunta sul Registro OFI, codice del filtro del registro, spunta sugli audit, norma del certificato).
# Registro e audit non hanno una spunta ISO 9001: vale quella EN 9100, che la comprende.
COLLEGAMENTI = {
    ISO_9001: ("norma_en9100", "9100", "en9100", "ISO9001"),
    EN_9100: ("norma_en9100", "9100", "en9100", "EN9100"),
    ISO_45001: ("norma_iso45001", "45001", "iso45001", "ISO45001"),
    ISO_27001: ("norma_iso27001", "27001", "iso27001", "ISO27001"),
    PDR_125: ("norma_pdr125", "PdR 125", "pdr125", "PDR125"),
}


def punti(norma: str) -> list[tuple[str, str]]:
    righe = list(PUNTI[norma])
    if norma == ISO_27001:
        from sistema_gestione.catalogo_27002 import CONTROLLI

        righe += [(f"A.{codice}", titolo) for codice, titolo in CONTROLLI]
    return righe


def riga_di(punto: str, codici) -> str:
    """Il punto dell'elenco più specifico che contiene quello citato («7.1.5.2» → «7.1.5»)."""
    parti = punto.split(".")
    while parti:
        if ".".join(parti) in codici:
            return ".".join(parti)
        parti.pop()
    return ""


def punti_citati(testo: str, codici) -> set[str]:
    """Righe citate da una clausola o da un riferimento scritto a mano («§8.5.1 f)», «A.5.19–5.22»)."""
    testo = str(testo or "")
    trovati = set()
    for cap, da, cap_a, a in re.findall(r"A\.?\s*(\d+)\.(\d+)\s*[–-]\s*(?:A\.?\s*)?(\d+)\.(\d+)", testo):
        if cap == cap_a:
            trovati |= {f"A.{cap}.{n}" for n in range(int(da), int(a) + 1)}
    for allegato, numero in re.findall(r"(?<![\w.])(A\.?\s*)?(\d{1,2}(?:\.\d{1,2})+)", testo):
        # Nella 27001 «5.15» senza A può essere solo un controllo: il punto 5.15 non esiste.
        if allegato or (not riga_di(numero, codici) and f"A.{numero}" in codici):
            numero = f"A.{numero}"
        trovati.add(numero)
    return {riga for riga in (riga_di(p, codici) for p in trovati) if riga}


def _pagine(norma: str, punto: str) -> list[tuple[str, str]]:
    out = []
    for etichetta, route in PAGINE[norma].get(punto, ()):
        try:
            out.append((etichetta, reverse(route)))
        except NoReverseMatch:
            continue
    return out


def rilievi_aperti(norma: str, codici) -> dict[str, int]:
    """Voci aperte del Registro OFI per punto della norma, dal testo «Rif. norma»."""
    from gestione_specifiche.models import RegistroOFI

    conta: dict[str, int] = {}
    for testo in (RegistroOFI.objects.filter(RegistroOFI.q_aperte(), **{COLLEGAMENTI[norma][0]: True}).exclude(rif_norma="")
                  .order_by().values_list("rif_norma", flat=True)):
        for punto in punti_citati(testo, codici):
            conta[punto] = conta.get(punto, 0) + 1
    return conta


def _report_per_punto(norma: str, reports, codici) -> dict[str, list]:
    out: dict[str, list] = {p: [] for p in codici}
    for r in reports:
        for clausola in r.clausole:
            if clausola.norma == norma:
                for p in punti_citati(clausola.punto, codici):
                    if r not in out[p]:
                        out[p].append(r)
    if norma == ISO_27001:  # stesse evidenze proposte nella SoA
        from sistema_gestione.evidenze import EVIDENZE

        per_slug = {r.slug: r for r in reports}
        for codice, voci in EVIDENZE.items():
            for _etichetta, _route, slug in voci:
                r = per_slug.get(slug)
                if r and f"A.{codice}" in out and r not in out[f"A.{codice}"]:
                    out[f"A.{codice}"].append(r)
    return out


def quadro(norma: str, reports, stati: dict[str, dict], *, consentiti, con_rilievi: bool) -> list[dict]:
    """Una riga per punto. ``consentiti(links)`` lascia solo le pagine che la persona può aprire."""
    elenco = punti(norma)
    codici = {p for p, _t in elenco}
    per_punto = _report_per_punto(norma, reports, codici)
    rilievi = rilievi_aperti(norma, codici) if con_rilievi else {}
    righe = []
    for punto, titolo in elenco:
        voci = [{"report": r, "stato": stati.get(r.slug)} for r in per_punto[punto]]
        pagine = consentiti(_pagine(norma, punto))
        toni = [v["stato"]["tono"] for v in voci if v["stato"]]
        if voci:
            tono = min(toni, key=lambda t: ORDINE.get(t, 4)) if toni else "attesa"
        else:
            tono = "pagina" if pagine else "vuoto"
        righe.append({"punto": punto, "titolo": titolo, "allegato": punto.startswith("A."), "reports": voci,
                      "pagine": pagine, "tono": tono, "rilievi": rilievi.get(punto, 0)})
    return righe


def situazione(norma: str, oggi) -> dict:
    """Ultimo audit interno chiuso, prossimo previsto e certificato, dal Sistema di gestione."""
    from sistema_gestione.models import Audit, Certificazione

    _ofi, _codice, campo, certificato = COLLEGAMENTI[norma]
    audit = Audit.objects.filter(**{campo: True})
    return {
        "ultimo": audit.filter(stato=Audit.STATO_CHIUSO).order_by("-data_inizio", "-pk").first(),
        "prossimo": (audit.filter(data_inizio__gte=oggi).exclude(stato__in=(Audit.STATO_CHIUSO, Audit.STATO_ANNULLATO))
                     .order_by("data_inizio", "pk").first()),
        "certificato": Certificazione.objects.filter(attiva=True, norma=certificato).order_by("-scade_il").first(),
    }
