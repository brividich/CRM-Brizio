"""Report scaricabili della Copertura formativa, stessi numeri della pagina.

- ``direzione``: riepilogo PDF (indicatori, reparti dal più indietro, griglia corso × reparto);
- ``reparti``: una scheda PDF per reparto con chi manca, chi è in regola e la firma del responsabile;
- ``corso``: PDF di un corso, reparto per reparto, con data e attestato;
- ``excel``: cartella con riepilogo, griglia, chi manca e chi è in regola.
"""
from __future__ import annotations

from collections import defaultdict
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone

from . import copertura_reparti as cr

TIPI = {"direzione": "pdf", "reparti": "pdf", "corso": "pdf", "excel": "xlsx"}
#: Corsi al massimo nella griglia del riepilogo: oltre, il resto è nell'Excel (e il PDF lo dice).
MAX_CORSI_RIEPILOGO = 30
ETICHETTE = {"VALIDO": "In regola", "UNA_TANTUM": "In regola", "IN_SCADENZA_90": "Scade entro 90 giorni",
             "IN_SCADENZA_30": "Scade entro 30 giorni", "SCADUTO": "Scaduto", "MAI_FREQUENTATO": "Da fare"}


def _d(valore) -> str:
    return f"{valore:%d/%m/%Y}" if valore else "—"


def _nome(reparto: str) -> str:
    return "Senza reparto" if reparto == cr.SENZA_REPARTO else reparto


def raccogli(*, vista: str, reparto: str = "", corso: str = "", visibili=None) -> dict:
    """Voci, persone e griglia con i filtri della pagina."""
    from .training_eligibility import righe_gap_formativo

    info: dict = {}
    righe_gap_formativo(vista=vista, info=info, visibili=visibili)
    persone, voci = info["persone"], info["voci"]
    if corso.isdigit():
        voci = [v for v in voci if str(v.corso.pk) == corso]
    if reparto:
        voci = [v for v in voci if v.persona in persone
                and cr.reparto_di(persone[v.persona]).casefold() == reparto.casefold()]
    griglia = cr.griglia(voci, persone)
    if vista == "iscritti":
        griglia = cr.solo_da_completare(griglia, corso)
    return {"vista": vista, "reparto": reparto, "corso": corso, "voci": voci, "persone": persone, "griglia": griglia}


def filtri_testo(dati: dict) -> str:
    parti = [f"Corsi: {dict(cr.VISTE)[dati['vista']]}"]
    if dati["reparto"]:
        parti.append(f"Reparto: {dati['reparto']}")
    if dati["corso"] and dati["voci"]:
        parti.append(f"Corso: {dati['voci'][0].corso.titolo}")
    return " · ".join(parti)


def _ordinate(dati: dict) -> list:
    """``[(reparto, persona, voce)]`` per reparto, nome e corso."""
    out = [(cr.reparto_di(p), p, v) for v in dati["voci"]
           if (p := dati["persone"].get(v.persona)) is not None and v.stato in cr.SEGMENTI]
    return sorted(out, key=lambda t: (t[0].casefold(), t[1].nominativo.casefold(), (t[2].corso.titolo or "").casefold()))


def _per_reparto(dati: dict) -> tuple[list, dict]:
    """``[(reparto, [(persona, voce)])]`` in ordine alfabetico e i conteggi di ogni reparto."""
    gruppi: dict[str, list] = defaultdict(list)
    for reparto, persona, voce in _ordinate(dati):
        gruppi[reparto].append((persona, voce))
    return (sorted(gruppi.items(), key=lambda t: t[0].casefold()),
            {r["nome"]: r["cella"] for r in dati["griglia"]["reparti"]})


# ── PDF ──────────────────────────────────────────────────────────────────────

class _Foglio:
    """Tema, stili e pezzi comuni ai tre PDF."""

    def __init__(self, titolo: str, sottotitolo: str, **doc):
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle

        from core.pdf import PdfTheme, build_styles, make_document

        self.colors, self.titolo, self.sottotitolo = colors, titolo, sottotitolo
        self.theme = PdfTheme.from_branding()
        self.st = build_styles(self.theme)
        self.centro = ParagraphStyle("crC", parent=self.st["cell"], alignment=1)
        self.numero = ParagraphStyle("crN", parent=self.st["cell"], fontName="Helvetica-Bold", fontSize=17, leading=20,
                                     textColor=self.theme.c_primary())
        self.piccolo = ParagraphStyle("crP", parent=self.st["cell"], fontSize=7.5, leading=10,
                                      textColor=self.theme.c_muted())
        self.testa_c = ParagraphStyle("crT", parent=self.st["table_header"], alignment=1, fontSize=5.8, leading=7.5)
        self.buf = BytesIO()
        self.doc = make_document(self.buf, title=titolo, **doc)

    def p(self, testo, stile="cell"):
        from reportlab.platypus import Paragraph
        return Paragraph(escape(str(testo)), self.st[stile] if isinstance(stile, str) else stile)

    def spazio(self, mm_: float):
        from reportlab.lib.units import mm
        from reportlab.platypus import Spacer
        return Spacer(1, mm_ * mm)

    def sezione(self, testo):
        from core.pdf import section_heading
        return section_heading(escape(testo), self.theme, self.st)

    def tabella(self, righe, larghezze, extra=None):
        from core.pdf import data_table
        return data_table(righe, self.theme, col_widths=larghezze, repeat_rows=1, extra_style=extra)

    def testate(self, *nomi):
        return [self.p(n, "table_header") for n in nomi]

    def fondo(self, pct: int):
        """Colore di una percentuale: verde 100, giallo da 80, arancio da 50, rosso sotto."""
        return self.colors.HexColor("#dcfce7" if pct >= 100 else "#fef9c3" if pct >= 80
                                    else "#ffedd5" if pct >= 50 else "#fee2e2")

    def riquadri(self, c: dict):
        from reportlab.platypus import Table, TableStyle

        valori = [(f"{c['pct']}%", f"In regola: {c['ok']} su {c['totale']}"), (c["ko"], "Scaduti"),
                  (c["mai"], "Da fare"), (c["s30"] + c["s90"], "In scadenza entro 90 giorni")]
        t = Table([[self.p(v, self.numero) for v, _ in valori], [self.p(e, self.piccolo) for _, e in valori]],
                  colWidths=[self.doc.width / len(valori)] * len(valori))
        t.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.6, self.theme.c_border()),
            ("LINEAFTER", (0, 0), (-2, -1), 0.6, self.theme.c_border()),
            ("LINEABOVE", (0, 0), (-1, 0), 2.2, self.theme.c_primary()),
            ("BACKGROUND", (0, 0), (-1, -1), self.colors.HexColor("#f8fafc")),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 6), ("TOPPADDING", (0, 0), (-1, 0), 6),
        ]))
        return t

    def chiudi(self, storia) -> bytes:
        from core.pdf import header_footer_callback

        disegna = header_footer_callback(self.theme, title=self.titolo, subtitle=self.sottotitolo)
        self.doc.build(storia, onFirstPage=disegna, onLaterPages=disegna)
        return self.buf.getvalue()


def pdf_direzione(dati: dict) -> bytes:
    g = dati["griglia"]
    f = _Foglio("COPERTURA FORMATIVA", "Riepilogo per la direzione", landscape=True)
    storia = [f.p(f"Situazione al {_d(timezone.localdate())} · {filtri_testo(dati)}", "subtitle")]
    if g["totale"] is None:
        return f.chiudi(storia + [f.p("Nessun corso richiesto con questi filtri.", "body")])

    storia += [f.riquadri(g["totale"]), f.spazio(5)] + f.sezione("Reparti, dal più indietro")
    righe, extra = [f.testate("Reparto", "In regola", "Persone × corsi", "Scaduti", "Da fare", "Entro 90 giorni")], []
    for i, r in enumerate(g["reparti"], start=1):
        c = r["cella"]
        righe.append([f.p(_nome(r["nome"]))] + [f.p(x, f.centro) for x in (
            f"{c['pct']}%", f"{c['ok']} / {c['totale']}", c["ko"] or "—", c["mai"] or "—", (c["s30"] + c["s90"]) or "—")])
        extra.append(("BACKGROUND", (1, i), (1, i), f.fondo(c["pct"])))
    storia += [f.tabella(righe, [None, 80, 100, 70, 70, 90], extra), f.spazio(5)]

    storia += f.sezione("Corsi per reparto")
    mostrate = g["righe"][:MAX_CORSI_RIEPILOGO]
    if not mostrate:
        return f.chiudi(storia + [f.p("Tutti i corsi sono completi.", "body")])
    righe = [f.testate("Corso") + [f.p(n, f.testa_c) for n in ["Azienda"] + [_nome(r["nome"]) for r in g["reparti"]]]]
    extra = []
    for i, r in enumerate(mostrate, start=1):
        celle = [r["totale"]] + [x["cella"] for x in r["celle"]]
        righe.append([f.p(r["corso"].titolo)] + [
            f.p(f"{c['pct']}% ({c['ok']}/{c['totale']})" if c else "", f.centro) for c in celle])
        extra += [("BACKGROUND", (j, i), (j, i), f.fondo(c["pct"])) for j, c in enumerate(celle, start=1) if c]
    n = len(g["reparti"]) + 1
    largo = min(90, (f.doc.width - 170) / n)
    storia.append(f.tabella(righe, [f.doc.width - largo * n] + [largo] * n, extra))
    note = ["Tra parentesi le persone in regola su quelle tenute al corso. Verde 100%, giallo da 80%, arancio da 50%, "
            "rosso sotto."]
    if dati["vista"] == "iscritti" and not dati["corso"]:
        note.append(f"Solo i corsi con qualcuno da completare: {len(g['righe'])} su {g['n_corsi']}.")
    if len(g["righe"]) > len(mostrate):
        note.append(f"Qui i {len(mostrate)} corsi con più mancanze su {len(g['righe'])}: gli altri sono nell'Excel completo.")
    return f.chiudi(storia + [f.spazio(2), f.p(" ".join(note), f.piccolo)])


def pdf_reparti(dati: dict) -> bytes:
    from reportlab.platypus import KeepTogether, PageBreak

    f = _Foglio("SCHEDA FORMAZIONE DI REPARTO", filtri_testo(dati))
    gruppi, celle = _per_reparto(dati)
    storia = []
    for reparto, voci in gruppi:
        if storia:
            storia.append(PageBreak())
        storia += f.sezione(f"Reparto {_nome(reparto)}")
        storia += [f.p(f"Situazione al {_d(timezone.localdate())}", "subtitle"), f.riquadri(celle[reparto]), f.spazio(4)]
        manca = [(p, v) for p, v in voci if v.stato in cr.STATI_MANCA]
        storia += f.sezione(f"Da fare o da rinnovare ({len(manca)})")
        if manca:
            storia.append(f.tabella([f.testate("Persona", "Corso", "Stato", "Fatto il", "Scadenza")] + [
                [f.p(p.nominativo), f.p(v.corso.titolo), f.p(ETICHETTE[v.stato]), f.p(_d(v.completato), f.centro),
                 f.p(_d(v.scadenza), f.centro)] for p, v in manca], [120, None, 88, 58, 58]))
        else:
            storia.append(f.p("Nessuna mancanza.", "body"))
        fatti: dict[int, tuple[str, list[str]]] = {}
        for p, v in voci:
            if v.stato in cr.STATI_REGOLA:
                fatti.setdefault(v.persona, (p.nominativo, []))[1].append(
                    v.corso.titolo + (f" ({_d(v.completato)})" if v.completato else ""))
        storia.append(f.spazio(4))
        storia += f.sezione(f"In regola ({sum(len(corsi) for _n, corsi in fatti.values())})")
        if fatti:
            # Una riga ogni 12 corsi: la riga di una tabella non si spezza fra due pagine.
            storia.append(f.tabella([f.testate("Persona", "Corsi fatti")] + [
                [f.p(nome if i == 0 else ""), f.p("; ".join(corsi[i:i + 12]))]
                for nome, corsi in fatti.values() for i in range(0, len(corsi), 12)], [120, None]))
        else:
            storia.append(f.p("Nessun corso completato.", "body"))
        firma = f.tabella([f.testate("Responsabile del reparto", "Data", "Firma"), ["", "", ""]], [None, 90, 190],
                          [("BOTTOMPADDING", (0, 1), (-1, 1), 26)])
        storia += [f.spazio(6), KeepTogether([firma])]
    return f.chiudi(storia or [f.p("Nessuna persona con questi filtri.", "body")])


def _con_attestato(corso_pk: int) -> set[int]:
    """Persone con l'attestato archiviato per il corso (o per un corso della stessa famiglia di rinnovo)."""
    from ..models_formazione import TrainingCertificate
    from . import requisiti
    from .corsi_famiglia import membri

    famiglia = set(next(iter(membri([corso_pk]).values()), [])) | {corso_pk}
    ctx = requisiti.ambito(timezone.localdate())
    return {ctx.canonico(lid) for lid in TrainingCertificate.objects
            .filter(record__corso_id__in=famiglia, record__annullato_il__isnull=True, file_attestato__isnull=False)
            .values_list("record__legacy_anagrafica_id", flat=True)}


def pdf_corso(dati: dict) -> bytes:
    corso = dati["voci"][0].corso if dati["voci"] else None
    f = _Foglio("COPERTURA DEL CORSO", f"{corso.codice} · {corso.titolo}"[:90] if corso else "")
    if corso is None or dati["griglia"]["totale"] is None:
        return f.chiudi([f.p("Nessuna persona per questo corso con i filtri scelti.", "body")])
    attestati = _con_attestato(corso.pk)
    storia = [f.p(f"Situazione al {_d(timezone.localdate())} · {cr.SPIEGA_VISTE[dati['vista']]}", "subtitle"),
              f.riquadri(dati["griglia"]["totale"]), f.spazio(4)]
    gruppi, celle = _per_reparto(dati)
    for reparto, voci in gruppi:
        c = celle[reparto]
        storia += f.sezione(f"{_nome(reparto)} · {c['ok']} su {c['totale']} in regola")
        righe, extra = [f.testate("Persona", "Stato", "Fatto il", "Scadenza", "Attestato")], []
        for i, (p, v) in enumerate(sorted(voci, key=lambda t: t[1].stato in cr.STATI_REGOLA), start=1):
            righe.append([f.p(p.nominativo), f.p(ETICHETTE[v.stato])] + [f.p(x, f.centro) for x in (
                _d(v.completato), _d(v.scadenza),
                "—" if not v.completato else "Sì" if v.persona in attestati else "Manca")])
            if v.stato in ("SCADUTO", "MAI_FREQUENTATO"):
                extra.append(("BACKGROUND", (1, i), (1, i), f.fondo(0)))
        storia += [f.tabella(righe, [None, 110, 64, 64, 60], extra), f.spazio(4)]
    return f.chiudi(storia)


# ── Excel ────────────────────────────────────────────────────────────────────

def _foglio_excel(wb, nome, colonne, righe, larghezze, percentuali=range(0)) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from core.excel_export import write_row

    ws = wb.create_sheet(nome)
    for cella in write_row(ws, 1, colonne):
        cella.fill, cella.font = PatternFill("solid", fgColor="0C2545"), Font(bold=True, color="FFFFFF")
        cella.alignment = Alignment(vertical="center", wrap_text=True)
    for i, riga in enumerate(righe, start=2):
        for j, cella in enumerate(write_row(ws, i, riga), start=1):
            if j in percentuali:
                cella.number_format = "0%"
            elif hasattr(cella.value, "year"):
                cella.number_format = "dd/mm/yyyy"
    for j in range(1, len(colonne) + 1):
        ws.column_dimensions[get_column_letter(j)].width = larghezze[min(j, len(larghezze)) - 1]
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(colonne))}{len(righe) + 1}"


def excel(dati: dict) -> bytes:
    from openpyxl import Workbook

    def quota(c):
        return c["ok"] / c["totale"] if c else None

    wb = Workbook()
    wb.remove(wb.active)
    # Nell'Excel ci sono tutti i corsi, anche nella vista che a video ne tiene una parte.
    g = cr.griglia(dati["voci"], dati["persone"])
    _foglio_excel(
        wb, "Riepilogo",
        ["Reparto", "In regola %", "In regola", "Totale", "Scaduti", "Da fare", "Entro 30 giorni", "Entro 90 giorni"],
        [[n, quota(c), c["ok"], c["totale"], c["ko"], c["mai"], c["s30"], c["s90"]] for n, c in
         ([("Azienda", g["totale"])] if g["totale"] else []) + [(_nome(r["nome"]), r["cella"]) for r in g["reparti"]]],
        [26, 13], range(2, 3))
    _foglio_excel(
        wb, "Corso per reparto", ["Codice", "Corso", "Azienda"] + [_nome(r["nome"]) for r in g["reparti"]],
        [[r["corso"].codice, r["corso"].titolo, quota(r["totale"])] + [quota(x["cella"]) for x in r["celle"]]
         for r in g["righe"]], [12, 50, 13], range(3, len(g["reparti"]) + 4))
    righe = _ordinate(dati)
    for nome, stati in (("Chi manca", cr.STATI_MANCA), ("Chi è in regola", cr.STATI_REGOLA)):
        _foglio_excel(
            wb, nome, ["Reparto", "Persona", "Mansione", "Codice", "Corso", "Stato", "Fatto il", "Scadenza", "Perché"],
            [[_nome(rep), p.nominativo, (p.mansione or "").strip(), v.corso.codice, v.corso.titolo, ETICHETTE[v.stato],
              v.completato, v.scadenza, ", ".join(v.origini[:3])] for rep, p, v in righe if v.stato in stati],
            [18, 28, 26, 12, 50, 22, 12, 12, 40])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


COSTRUISCI = {"direzione": pdf_direzione, "reparti": pdf_reparti, "corso": pdf_corso, "excel": excel}
