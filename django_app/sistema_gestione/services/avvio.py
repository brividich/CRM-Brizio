"""Avvio guidato: cosa manca perché il Sistema di gestione lavori davvero.

I moduli aziendali (MOD.035B, MOD.165) si leggono dalla revisione in vigore della libreria
CN-SGI: niente caricamenti e niente comandi. Ogni passo si considera fatto guardando i dati,
non una spunta.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Auditor,
    Certificazione,
    ChecklistModello,
    ControlloIso27002,
    IndicatoreSGI,
    Processo,
    ProgrammaAudit,
    Riesame,
    SoaRevisione,
)
from .importazione import confronta_residui, scrivi_checklist_en9100, scrivi_rischi, scrivi_soa
from .mod035b_import import Mod035BFormatoNonRiconosciuto, leggi_folder_b
from .mod165_import import Mod165FormatoNonRiconosciuto, leggi_control_matrix
from .mod165_rischi_import import leggi_analisi_rischio
from .soa import assicura_catalogo, revisione_di_lavoro

MODULI = {"checklist": "MOD.035B", "soa": "MOD.165"}


class AvvioNonPossibile(ValueError):
    pass


@dataclass
class Documento:
    codice: str
    revisione: int
    nome_file: str
    percorso: Path | None


@dataclass
class Lettura:
    """Contenuto letto dal PDF in vigore e cosa succede confermando."""

    tipo: str
    documento: Documento
    impronta: str
    righe: list[tuple[str, str]] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    blocco: str = ""
    dati: object = None
    rischi: object = None


def documento_in_vigore(codice: str) -> Documento | None:
    """Revisione corrente della libreria CN-SGI; ``percorso`` None se il file non è raggiungibile."""
    from procedure_refresh.models import ProcedureRevision
    from procedure_refresh.views import _safe_sgi_pdf

    rev = (ProcedureRevision.objects.filter(document__code=codice, document__is_active=True, is_current=True)
           .exclude(source_path="").first())
    if rev is None or not str(rev.revision_code).strip().isdigit():
        return None
    return Documento(codice, int(rev.revision_code), rev.file_name, _safe_sgi_pdf(rev.source_path))


def leggi(tipo: str) -> Lettura:
    documento = documento_in_vigore(MODULI[tipo])
    if documento is None:
        raise AvvioNonPossibile(f"Il {MODULI[tipo]} non è nella libreria CN-SGI con una revisione in vigore.")
    if documento.percorso is None:
        raise AvvioNonPossibile(f"Il file del {MODULI[tipo]} non è raggiungibile dal server.")
    try:
        contenuto = documento.percorso.read_bytes()
    except OSError as exc:
        raise AvvioNonPossibile(f"Il file del {MODULI[tipo]} non è leggibile in questo momento.") from exc
    lettura = Lettura(tipo, documento, hashlib.sha256(contenuto).hexdigest())
    try:
        (_leggi_checklist if tipo == "checklist" else _leggi_soa)(lettura, contenuto)
    except (Mod035BFormatoNonRiconosciuto, Mod165FormatoNonRiconosciuto) as exc:
        raise AvvioNonPossibile(str(exc)) from exc
    except RuntimeError as exc:  # PDF danneggiato o non apribile
        raise AvvioNonPossibile(f"Il PDF del {MODULI[tipo]} non si apre.") from exc
    return lettura


def _leggi_checklist(lettura: Lettura, contenuto: bytes) -> None:
    lettura.dati = leggi_folder_b(contenuto)
    lettura.righe = [(f"{s.codice} {s.titolo}", f"{len(s.domande)} domande") for s in lettura.dati]
    if ChecklistModello.objects.filter(codice=ChecklistModello.CODICE_EN9100_FOLDER_B,
                                       revisione=lettura.documento.revisione).exists():
        lettura.blocco = f"La Rev.{lettura.documento.revisione} è già nel portale."


def _leggi_soa(lettura: Lettura, contenuto: bytes) -> None:
    lettura.dati = righe = leggi_control_matrix(contenuto)
    lettura.rischi = analisi = leggi_analisi_rischio(contenuto)
    assicura_catalogo()
    catalogo = set(ControlloIso27002.objects.values_list("codice", flat=True))
    letti = {r.codice for r in righe}
    livelli = {n: sum(1 for r in righe if r.livello == n) for n in range(5)}
    lettura.righe = [
        ("Controlli letti", f"{len(letti & catalogo)} su {len(catalogo)}"),
        ("Applicati del tutto (livello 4)", str(livelli[4])),
        ("Applicati in parte (livelli 1-3)", str(livelli[1] + livelli[2] + livelli[3])),
        ("Esclusi (livello 0)", str(livelli[0])),
        ("Minacce dell'analisi del rischio", str(len(analisi.minacce))),
        ("Scenari del piano di trattamento OT", str(len(analisi.scenari_ot))),
    ]
    mancanti = sorted(catalogo - letti, key=lambda c: [int(x) for x in c.split(".")])
    if mancanti:
        lettura.avvisi.append("Controlli assenti nel PDF, restano vuoti: " + ", ".join(mancanti))
    senza_livello = [r.codice for r in righe if r.livello is None]
    if senza_livello:
        lettura.avvisi.append("Livello non leggibile, entra come 0 da correggere: " + ", ".join(senza_livello))
    if SoaRevisione.objects.filter(numero=lettura.documento.revisione).exists():
        lettura.blocco = f"La Rev.{lettura.documento.revisione} è già nel portale."
    elif revisione_di_lavoro() is not None:
        lettura.blocco = "C'è già una revisione della SoA in bozza o proposta: va completata prima."


def importa(tipo: str, impronta: str, utente) -> tuple[object, list[str]]:
    """Rilegge il file e lo carica solo se è identico a quello mostrato nell'anteprima."""
    lettura = leggi(tipo)
    if lettura.impronta != impronta:
        raise AvvioNonPossibile("Il file è cambiato dopo l'anteprima: ricontrolla e conferma di nuovo.")
    if lettura.blocco:
        raise AvvioNonPossibile(lettura.blocco)
    origine = f"CN-SGI: {lettura.documento.nome_file}"
    if tipo == "checklist":
        return scrivi_checklist_en9100(lettura.dati, lettura.documento.revisione, origine=origine), []
    with transaction.atomic():
        revisione, _ = scrivi_soa(lettura.dati, numero=lettura.documento.revisione, origine=origine, utente=utente)
        scrivi_rischi(lettura.rischi, revisione, origine=origine)
    _, _, diversi = confronta_residui(lettura.rischi, revisione)
    avvisi = [f"{diversi} rischi residui del PDF non coincidono con quelli ricalcolati: controllali "
              "nell'analisi del rischio."] if diversi else []
    return revisione, avvisi


# --- Passi --------------------------------------------------------------------------

def _passo(titolo, fatto, stato, url, azione, *, nota="") -> dict:
    return {"titolo": titolo, "fatto": bool(fatto), "stato": stato, "url": url, "azione": azione, "nota": nota}


def _passo_modulo(tipo: str, titolo: str, attuale: int | None, url_attuale: str) -> dict:
    """Fatto quando nel portale c'è la revisione in vigore; una revisione più recente riapre il passo."""
    documento = documento_in_vigore(MODULI[tipo])
    url = reverse("sistema_gestione:avvio_modulo", args=[tipo])
    if attuale is None:
        if documento is None:
            return _passo(titolo, False, f"{MODULI[tipo]} non trovato nella libreria CN-SGI", "", "")
        return _passo(titolo, False, f"{MODULI[tipo]} Rev.{documento.revisione} pronto da caricare", url, "Controlla e carica")
    if documento is not None and documento.revisione > attuale:
        return _passo(titolo, False, f"Nel portale c'è la Rev.{attuale}, in vigore la Rev.{documento.revisione}", url,
                      "Controlla e carica")
    return _passo(titolo, True, f"Rev.{attuale}", url_attuale, "Apri")


def passi(*, audit: bool, soa: bool, riesame: bool) -> list[dict]:
    from gestione_specifiche.models import RegistroOFI

    oggi = timezone.localdate()
    out = []
    if audit:
        senza = Processo.objects.filter(attivo=True, responsabile__isnull=True).count()
        totale = Processo.objects.filter(attivo=True).count()
        out.append(_passo("Responsabili dei processi", totale and not senza,
                          f"{totale - senza} su {totale} con responsabile", reverse("sistema_gestione:processi_catalogo"), "Apri"))
        en = (ChecklistModello.objects.filter(codice=ChecklistModello.CODICE_EN9100_FOLDER_B)
              .order_by("-revisione").values_list("revisione", flat=True).first())
        out.append(_passo_modulo("checklist", "Checklist EN 9100", en, reverse("sistema_gestione:checklist_norme")))
        attive = set(ChecklistModello.objects.filter(attivo=True).values_list("codice", flat=True))
        altre = {ChecklistModello.CODICE_ISO45001: "ISO 45001", ChecklistModello.CODICE_PDR125: "UNI/PdR 125"}
        mancano = [n for c, n in altre.items() if c not in attive]
        out.append(_passo("Checklist ISO 45001 e UNI/PdR 125", not mancano,
                          "Da attivare: " + ", ".join(mancano) if mancano else "Attive",
                          reverse("sistema_gestione:checklist_norme"), "Apri"))
        auditor = list(Auditor.objects.filter(attivo=True))
        qualificati = sum(1 for a in auditor if a.qualificato)
        out.append(_passo("Auditor qualificati", qualificati, f"{qualificati} su {len(auditor)}",
                          reverse("sistema_gestione:auditor_elenco"), "Apri"))
        programma = ProgrammaAudit.objects.filter(anno=oggi.year, stato=ProgrammaAudit.STATO_APPROVATO).exists()
        out.append(_passo(f"Programma di audit {oggi.year}", programma, "Approvato" if programma else "Non approvato",
                          reverse("sistema_gestione:audit_index"), "Apri"))
        certificati = list(Certificazione.objects.filter(attiva=True))
        scaduti = [c.nome_breve for c in certificati if c.stato == "scaduta"]
        out.append(_passo("Certificati aggiornati", certificati and not scaduti,
                          "Scaduti: " + ", ".join(scaduti) if scaduti else f"{len(certificati)} in vigore",
                          reverse("sistema_gestione:esterni_elenco"), "Apri"))
        from .processi_collegati import da_collegare

        dubbi = da_collegare(oggi)
        n_eventi = sum(1 for e in dubbi["tutti"] if not e.come)
        n_ofi = RegistroOFI.objects.filter(processo_sgi__isnull=True).count()
        out.append(_passo("Eventi e voci OFI collegati ai processi", not (n_eventi or n_ofi),
                          f"Da collegare: {n_eventi} eventi, {n_ofi} voci OFI" if n_eventi or n_ofi else "Tutti collegati",
                          reverse("sistema_gestione:collegamenti"), "Collega"))
        con_target = IndicatoreSGI.objects.filter(attivo=True, target__isnull=False).count()
        out.append(_passo("Target degli indicatori", con_target, f"{con_target} indicatori con target",
                          reverse("sistema_gestione:indicatori"), "Apri"))
    if soa:
        ultima = SoaRevisione.objects.order_by("-numero").first()
        out.append(_passo_modulo("soa", "SoA ISO/IEC 27001 e analisi del rischio", ultima.numero if ultima else None,
                                 reverse("sistema_gestione:soa")))
    if riesame:
        fatto = Riesame.objects.filter(stato=Riesame.STATO_APPROVATO).exists()
        out.append(_passo("Primo riesame della direzione", fatto, "Approvato" if fatto else "Nessun verbale approvato",
                          reverse("sistema_gestione:riesame_elenco"), "Apri"))
    return out
