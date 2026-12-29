"""Fascicolo per il cliente (PART 145, P11TF12…): stato e prove di un periodo, in PDF.

Diverso dal Dossier, che è interno: niente «Da sistemare», niente nomi di persone (solo
conteggi), ma lo stato vero di ogni macchina, anche se scaduta o sospesa. I rapporti delle
verifiche e delle manutenzioni si accodano numerati, con il richiamo nelle tabelle.
"""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

from django.core.files.base import ContentFile
from django.utils import timezone

from .part145_dossier import _controlli_attrezzi, _d

logger = logging.getLogger(__name__)

# Limite degli allegati accodati: oltre, il PDF non si riesce più a spedire. Il resto resta elencato.
MAX_ALLEGATI = 80
MAX_BYTE = 60 * 1024 * 1024


@dataclass
class Tabella:
    titolo: str
    intestazioni: list
    pesi: list
    righe: list = field(default_factory=list)
    vuoto: str = ""


@dataclass
class Allegato:
    numero: int
    titolo: str
    file: object
    nome: str


def _attrezzature(processi) -> list:
    from ..models import Asset
    from .part145 import attrezzature_processo

    tutte = {}
    for p in processi:
        for a in attrezzature_processo(p).exclude(status=Asset.STATUS_RETIRED):
            tutte.setdefault(a.pk, a)
    return sorted(tutte.values(), key=lambda a: a.asset_tag or "")


def costruisci(processi, *, titolo, dal, al, oggi=None) -> dict:
    from anagrafica.models_mpq import AbilitazioneProcesso, MpqStorico, QualificaMacchina, VerificaMacchina
    from anagrafica.services.mpq_macchine import data_rapporto, stato_visuale
    from anagrafica.services.mpq_persone import contesto_processo, stato_persona

    from anagrafica.services.mpq_rapporto import pdf_verifica

    from ..models import AssetDocument
    from ..models import MaintenanceOccurrence as Occ
    from ..models import WorkOrder
    from .lavori_ticket import ticket_straordinari
    from .part145_dossier import CLASSE_TARATURA, _aperte

    oggi = oggi or timezone.localdate()
    processi = list(processi)
    macchine = _attrezzature(processi)
    ids = [a.pk for a in macchine]
    tag = {a.pk: a.asset_tag for a in macchine}
    allegati: list[Allegato] = []

    def allega(titolo_all, file, nome) -> str:
        allegati.append(Allegato(len(allegati) + 1, titolo_all, file, nome))
        return f"n. {len(allegati)}"

    # ── Stato di oggi ────────────────────────────────────────────────────────
    controlli = _controlli_attrezzi(ids, oggi)
    prossime: dict = {}
    for asset_id, due in _aperte(ids).values_list("asset_id", "due_date"):
        if due and (asset_id not in prossime or due < prossime[asset_id]):
            prossime[asset_id] = due
    qualifiche: dict = {}
    for q in (QualificaMacchina.objects.filter(processo__in=processi, asset_id__in=ids)
              .exclude(stato=QualificaMacchina.STATO_RITIRATA).select_related("processo")):
        qualifiche.setdefault(q.asset_id, []).append(q)
    stato = Tabella(f"Macchine e attrezzature al {_d(oggi)}",
                    ["Codice", "Nome", "Matricola", "Qualifica", "Taratura valida fino al", "Prossima manutenzione"],
                    [0.17, 0.25, 0.14, 0.18, 0.13, 0.13], vuoto="Nessuna macchina collegata.")
    for a in macchine:
        c = controlli[a.pk]
        taratura = "Non prevista"
        if c["classe"] == CLASSE_TARATURA:
            taratura = (_d(c["prossima"]) + (" (scaduta)" if c["scaduta"] else "")) if c["prossima"] else "Senza data"
        due = prossime.get(a.pk)
        stato.righe.append([
            a.asset_tag, a.name, a.serial_number or "", "; ".join(stato_visuale(q, oggi)["label"] for q in qualifiche.get(a.pk, [])) or "Non prevista",
            taratura, (_d(due) + (" (scaduta)" if due < oggi else "")) if due else ""])

    # ── Verifiche di qualifica ───────────────────────────────────────────────
    verifiche = Tabella("Verifiche di qualifica delle macchine",
                        ["Data", "Macchina", "Tipo", "Voce", "Criterio", "Nominale", "Misurato", "Esito", "Rapporto"],
                        [0.09, 0.16, 0.13, 0.17, 0.12, 0.09, 0.09, 0.08, 0.07], vuoto="Nessuna verifica nel periodo.")
    strumenti = Tabella("Strumenti usati nelle verifiche",
                        ["Data", "Macchina", "Strumento", "Certificato", "Taratura valida fino al"],
                        [0.12, 0.24, 0.28, 0.2, 0.16])
    gia_allegati: dict = {}  # manutenzione -> (nome del rapporto firmato, richiamo) della sua verifica
    for v in (VerificaMacchina.objects.filter(qualifica__processo__in=processi, qualifica__asset_id__in=ids, data__range=(dal, al))
              .select_related("qualifica__asset", "qualifica__processo").prefetch_related("misure").order_by("data", "id")):
        macchina = v.qualifica.asset.asset_tag
        if v.documento:
            file_verifica, nome = v.documento, v.documento_nome_originale or v.documento.name
        else:
            contenuto, nome = pdf_verifica(v)
            file_verifica = ContentFile(contenuto, name=nome)
        richiamo = allega(f"Verifica {macchina} del {_d(v.data)}", file_verifica, nome)
        if v.occorrenza_id:
            gia_allegati[v.occorrenza_id] = (nome, richiamo)
        misure = list(v.misure.all())
        for m in misure:
            verifiche.righe.append([_d(v.data), macchina, v.get_tipo_display(), m.nome, m.criterio, m.nominale_txt, m.misurato_txt,
                                    "Conforme" if m.conforme else "Non conforme", richiamo])
        if not misure:
            verifiche.righe.append([_d(v.data), macchina, v.get_tipo_display(), "Vedi rapporto", "", "", "", v.get_esito_display(), richiamo])
        if v.strumento:
            strumenti.righe.append([_d(v.data), macchina, v.strumento, v.strumento_certificato, _d(v.strumento_scadenza)])

    # ── Manutenzioni programmate ─────────────────────────────────────────────
    manutenzioni = Tabella("Manutenzioni programmate eseguite", ["Eseguita il", "Macchina", "Manutenzione", "Scadenza", "Rispetto alla scadenza", "Rapporto"],
                           [0.12, 0.22, 0.28, 0.12, 0.16, 0.1], vuoto="Nessuna manutenzione nel periodo.")
    in_tempo = misurabili = con_rapporto = 0
    fatte = list(Occ.objects.filter(asset_id__in=ids, status=Occ.STATUS_DONE, completed_on__range=(dal, al))
                 .select_related("plan").prefetch_related("attachments").order_by("completed_on", "asset_id", "pk"))
    for o in fatte:
        richiami = []
        file_occ = list(o.attachments.all())
        con_rapporto += bool(file_occ)
        # Il rapporto della verifica di qualifica è già richiamato sopra se firmato: niente copie.
        for f in file_occ:
            nome = f.original_name or f.file.name
            if o.pk in gia_allegati and gia_allegati[o.pk][0] == nome:
                richiami.append(gia_allegati[o.pk][1])
                continue
            richiami.append(allega(f"{o.plan.label} · {tag[o.asset_id]} · {_d(o.completed_on)}", f.file, nome))
        # Importate dal vecchio gestionale: la scadenza originale non c'è, quindi non si dichiara niente.
        if o.source == Occ.SOURCE_SCHEDULER:
            misurabili += 1
            ritardo = (o.completed_on - o.due_date).days
            in_tempo += ritardo <= 0
            scadenza, rispetto = _d(o.due_date), "Entro la scadenza" if ritardo <= 0 else f"{ritardo} giorni dopo"
        else:
            scadenza, rispetto = "", "Non registrata"
        manutenzioni.righe.append([_d(o.completed_on), tag[o.asset_id], o.plan.label, scadenza, rispetto, ", ".join(richiami)])

    # ── Interventi non programmati e valutazioni ─────────────────────────────
    interventi = Tabella("Interventi non programmati", ["Data", "Macchina", "Intervento", "Rapporto"], [0.13, 0.25, 0.52, 0.1], vuoto="Nessun intervento nel periodo.")
    lavori = [(timezone.localtime(w.closed_at).date(), w.asset_id, w.title, None) for w in
              WorkOrder.objects.filter(asset_id__in=ids, status=WorkOrder.STATUS_DONE, closed_at__date__range=(dal, al))
              if w.kind == WorkOrder.KIND_CORRECTIVE or w.origin == WorkOrder.ORIGIN_TICKET]
    lavori += [(timezone.localtime(t.closed_at).date(), t.asset_id, f"{t.numero_ticket} {t.titolo}", None) for t in
               ticket_straordinari().filter(asset_id__in=ids, closed_at__date__range=(dal, al))]
    # I rapporti caricati nei Documenti sono spesso l'unica traccia dell'intervento: senza, il PDF
    # direbbe «nessun intervento» al cliente. Quelli senza data si segnalano prima dell'invio.
    senza_data = 0
    for doc in AssetDocument.objects.filter(asset_id__in=ids, category=AssetDocument.CATEGORY_INTERVENTI).order_by("pk"):
        quando = data_rapporto(doc)
        if quando is None:
            senza_data += 1
        elif dal <= quando <= al:
            lavori.append((quando, doc.asset_id, doc.original_name, doc))
    for giorno, asset_id, testo, doc in sorted(lavori, key=lambda x: (x[0], x[1], x[2])):
        richiamo = allega(f"Intervento {tag[asset_id]} del {_d(giorno)}", doc.file, doc.original_name) if doc else ""
        interventi.righe.append([_d(giorno), tag[asset_id], testo, richiamo])
    valutazioni = Tabella("Cambi di stato della qualifica", ["Data", "Cambio", "Motivo"], [0.13, 0.42, 0.45])
    for s in (MpqStorico.objects.filter(processo__in=processi, evento__startswith="Macchina ", evento__contains="→",
                                        registrato_il__date__range=(dal, al)).order_by("registrato_il", "id")):
        valutazioni.righe.append([_d(timezone.localtime(s.registrato_il).date()), s.evento, s.dettaglio])

    # ── Personale: solo conteggi ─────────────────────────────────────────────
    personale = Tabella(f"Personale abilitato al {_d(oggi)}", ["Processo", "Persone abilitate", "In regola con i requisiti"], [0.6, 0.2, 0.2],
                        vuoto="Nessuna persona abilitata registrata.")
    for p in processi:
        attive = list(p.abilitazioni.filter(stato=AbilitazioneProcesso.STATO_ATTIVA).prefetch_related("ruoli_processo", "certificazioni"))
        if not attive:
            continue
        ctx = contesto_processo(p, attive)
        con_requisiti = p.requisiti_persona.filter(attivo=True).exists()
        personale.righe.append([p.nome, len(attive), sum(1 for a in attive if stato_persona(a, oggi=oggi, contesto=ctx)["operativa"])
                                if con_requisiti else "Requisiti non registrati"])

    riepilogo = [("Macchine e attrezzature", len(macchine)), ("Manutenzioni eseguite", len(fatte)), ("Con rapporto", con_rapporto),
                 ("Entro la scadenza", f"{in_tempo} su {misurabili}" if misurabili else "—"), ("Interventi non programmati", len(lavori))]
    tabelle = [stato, verifiche, *([strumenti] if strumenti.righe else []), manutenzioni, interventi,
               *([valutazioni] if valutazioni.righe else []), personale]
    return {"titolo": titolo, "dal": dal, "al": al, "oggi": oggi, "riepilogo": riepilogo, "tabelle": tabelle, "allegati": allegati,
            "senza_rapporto": len(fatte) - con_rapporto, "interventi_senza_data": senza_data}


def _accoda(corpo: bytes, allegati) -> tuple[bytes, list[Allegato]]:
    """Accoda i rapporti (PDF e immagini) al fascicolo. Ritorna anche quelli non inseribili."""
    import fitz  # PyMuPDF

    fuori, peso = [], 0
    documento = fitz.open(stream=corpo, filetype="pdf")
    try:
        for n, a in enumerate(allegati):
            try:
                a.file.open("rb")
                try:
                    dati = a.file.read()
                finally:
                    a.file.close()
                peso += len(dati)
                if n >= MAX_ALLEGATI or peso > MAX_BYTE:
                    peso -= len(dati)
                    fuori.append(a)
                    continue
                estensione = (a.nome.rsplit(".", 1)[-1] if "." in a.nome else "").lower()
                with fitz.open(stream=dati, filetype=estensione or "pdf") as origine:
                    if origine.is_pdf:
                        if origine.needs_pass:
                            raise ValueError("PDF protetto")
                        prima = len(documento)
                        documento.insert_pdf(origine)
                    else:
                        if estensione not in ("png", "jpg", "jpeg", "bmp", "tif", "tiff", "gif"):
                            raise ValueError("formato non inseribile")
                        with fitz.open("pdf", origine.convert_to_pdf()) as immagine:
                            prima = len(documento)
                            documento.insert_pdf(immagine)
                for pagina in range(prima, len(documento)):
                    documento[pagina].insert_text((18, 14), f"Allegato n. {a.numero}", fontsize=9)
            except Exception:
                logger.warning("Fascicolo cliente: allegato %s non inseribile", a.numero, exc_info=True)
                fuori.append(a)
        return documento.tobytes(garbage=3, deflate=True), fuori
    finally:
        documento.close()


def _corpo(dati, *, con_allegati, fuori=()) -> bytes:
    from reportlab.platypus import Paragraph, Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    buf = io.BytesIO()
    titolo = f"Fascicolo manutenzione e qualifiche — {dati['titolo']}"
    doc = make_document(buf, title=titolo, landscape=True)
    larghezza = doc.pagesize[0] - doc.leftMargin - doc.rightMargin

    def griglia(intestazioni, righe, pesi):
        celle = [[Paragraph(escape(str(h)), styles["table_header"]) for h in intestazioni]]
        celle += [[Paragraph(escape("" if v is None else str(v)), styles["cell"]) for v in r] for r in righe]
        return data_table(celle, theme, col_widths=[larghezza * p for p in pesi], repeat_rows=1,
                          extra_style=[("VALIGN", (0, 0), (-1, -1), "TOP")])

    voci = dati["riepilogo"]
    elementi = [griglia([e for e, _ in voci], [[v for _, v in voci]], [1 / len(voci)] * len(voci))]
    for t in dati["tabelle"]:
        elementi.append(Spacer(1, 10))
        elementi += section_heading(escape(t.titolo), theme, styles)
        elementi.append(griglia(t.intestazioni, t.righe, t.pesi) if t.righe else Paragraph(escape(t.vuoto), styles["body"]))
    if dati["allegati"]:
        non_inseriti = {a.numero for a in fuori}
        elementi.append(Spacer(1, 10))
        elementi += section_heading("Elenco dei rapporti", theme, styles)
        elementi.append(griglia(["N.", "Rapporto", "Nel fascicolo"], [
            [a.numero, a.titolo, "Su richiesta" if not con_allegati or a.numero in non_inseriti else "Allegato"]
            for a in dati["allegati"]], [0.08, 0.72, 0.2]))
    draw = header_footer_callback(theme, title=titolo.upper(),
                                  subtitle=f"Periodo {_d(dati['dal'])} – {_d(dati['al'])} · emesso il {_d(dati['oggi'])}")
    doc.build(elementi, onFirstPage=draw, onLaterPages=draw)
    return buf.getvalue()


def esporta_pdf(dati, *, con_allegati=True) -> tuple[bytes, str]:
    contenuto = _corpo(dati, con_allegati=con_allegati)
    if con_allegati and dati["allegati"]:
        contenuto, fuori = _accoda(contenuto, dati["allegati"])
        if fuori:
            # L'elenco deve dire il vero: si rifà indicando quelli rimasti fuori.
            numeri = {a.numero for a in fuori}
            contenuto, _ = _accoda(_corpo(dati, con_allegati=True, fuori=fuori),
                                   [a for a in dati["allegati"] if a.numero not in numeri])
    base = re.sub(r"[^a-z0-9]+", "-", dati["titolo"].lower()).strip("-")
    return contenuto, f"fascicolo-{base}-{dati['dal']:%Y%m%d}-{dati['al']:%Y%m%d}.pdf"
