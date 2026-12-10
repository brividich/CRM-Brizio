"""Report PDF ed Excel delle pagine SOC › Rete e VPN (In rete adesso, Macchine e IoT, VLAN).

Stessi numeri delle pagine: i dati vengono da ``rete_presenze.pagina_*`` (una funzione per metrica), filtrati
come la barra «Cerca» della pagina (``q`` = parole, ``stato`` = gettone di ``data-stato``). Il report si genera
al momento del download (sempre aggiornato) e non interroga mai gli switch: legge solo i dati salvati.
Valori Excel scritti come testo (``core.excel_export.write_cell``), testo PDF sempre escapato.
"""
from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone

from . import rete_presenze as rp

PAGINE = {"adesso": "In rete adesso", "macchine": "Macchine e IoT", "vlan": "VLAN"}
FORMATI = ("pdf", "xlsx")
STATI = {"in_rete": "In rete", "nuovo": "Nuovi oggi", "sconosciuto": "Sconosciuti", "cambio": "Hanno cambiato porta",
         "doppio": "Stesso MAC su due porte", "sparito": "Spariti", "fuori": "Nella VLAN sbagliata",
         "non_censita": "Non censite"}
# Colori per tipo (stessi della pagina, rete_grafici.SLOT_TIPO) per i grafici di PDF ed Excel.
COLORI_CLASSE = {"g-s1": "257DE0", "g-s2": "F47230", "g-s3": "00B894", "g-s4": "F2A600", "g-s5": "EE7FAC",
                 "g-s6": "008A17", "g-s7": "6A4CE2", "g-altro": "94A3B8", "g-ignoto": "DC3C3D"}
COLORI_STATO = {"ok": "0AAC23", "warn": "FBB315", "bad": "DC3C3D", "mu": "94A3B8"}


# --- Filtro (stessa regola di soc-rete-tech.js) ---------------------------------------------------

GIORNI_BREVI = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre")


def _passa(d: dict, parole: list[str], stato: str) -> bool:
    cerca = d.get("cerca") or ""
    flag = f" {d.get('flag') or ''} "
    return all(p in cerca for p in parole) and (not stato or f" {stato} " in flag)


def descrivi_filtro(q: str, stato: str, extra: str = "") -> str:
    parti = []
    if q:
        parti.append(f"cerca «{q}»")
    if stato in STATI:
        parti.append(f"solo {STATI[stato].lower()}")
    if extra:
        parti.append(extra)
    return "Filtro: " + " · ".join(parti) if parti else "Tutti i dispositivi (nessun filtro)"


# --- Dati comuni -----------------------------------------------------------------------------------

def _data(v, fmt="%d/%m/%Y %H:%M") -> str:
    return timezone.localtime(v).strftime(fmt) if v else ""


def _vlan(v) -> str:
    return "" if v is None else str(v)


def _flag_testo(d: dict) -> str:
    voci = [STATI[f] for f in (d.get("flag") or "").split() if f in STATI and f != "in_rete"]
    return ", ".join(dict.fromkeys(voci))


def _riga_dispositivo(d: dict) -> list:
    asset = d.get("asset")
    return [d.get("nome_breve") or d["mac"], d.get("etichetta", ""), d.get("ip_testo") or "", d["mac"],
            (d.get("produttore") or "")[:40], d.get("switch") or "", d.get("porta") or "", _vlan(d.get("vlan")),
            _flag_testo(d), asset.asset_tag if asset else "non censito", d.get("fonte_nome") or "", _data(d.get("visto"))]


COLONNE_DISPOSITIVO = ["Nome", "Che cos'è", "IP", "MAC", "Produttore", "Switch", "Porta", "VLAN", "Da guardare",
                       "Asset", "Nome da", "Ultima volta"]


def dati_report(pagina: str, *, q: str = "", stato: str = "", f: str = "tutte", ora=None) -> dict:
    """Tutto quello che va nel report di una pagina: riepilogo, grafici e tabelle (sezioni)."""
    if pagina not in PAGINE:
        raise ValueError(pagina)
    q = " ".join((q or "").split())[:80]
    stato = stato if stato in STATI else ""
    parole = q.lower().split()
    ora = ora or timezone.now()
    cop = rp.copertura()
    out = {"pagina": pagina, "titolo": f"Rete e VPN · {PAGINE[pagina]}", "generato": ora, "copertura": cop,
           "ultima": rp.ultima_lettura(), "cadenza": rp._cadenza(), "sezioni": [], "riepilogo": [],
           "grafici": {}, "filtrato": bool(parole or stato)}
    if pagina == "adesso":
        p = rp.pagina_adesso(ora)
        disp = [d for d in p["dispositivi"] if _passa(d, parole, stato)]
        eventi = [e for e in p["eventi"] if _passa(e["d"], parole, stato)]
        out["riepilogo"] = [(k["label"], k["n"]) for k in p["kpi"]]
        out["grafici"] = {"serie": p["serie"], "per_tipo": p["per_tipo"]}
        out["filtro"] = descrivi_filtro(q, stato)
        out["sezioni"] = [
            {"titolo": "Dispositivi collegati", "foglio": "Collegati", "colonne": COLONNE_DISPOSITIVO,
             "righe": [_riga_dispositivo(d) for d in disp], "larghezze": [2.8, 2.2, 1.8, 2.9, 2.6, 3, 1.5, 1.1, 2.5, 2, 1.4, 1.9]},
            {"titolo": "Cosa è cambiato oggi", "foglio": "Cambiamenti", "colonne": ["Ora", "Cosa", "Dispositivo", "Che cos'è", "MAC", "Dove"],
             "righe": [[_data(e["ora"], "%H:%M"), e["cosa"], e["d"].get("nome_breve") or e["d"]["mac"], e["d"].get("etichetta", ""),
                        e["d"]["mac"], e["dove"]] for e in eventi], "larghezze": [1, 2.4, 3, 2.4, 2.6, 6]},
            {"titolo": "Switch", "foglio": "Switch", "colonne": ["Switch", "Letto", "Porte occupate", "Porte totali", "VLAN", "Sconosciuti"],
             "righe": [[s["disp"].nome, _data(s["letto"]) or "tabella MAC non letta", s["porte"], s["totali"] or "",
                        ", ".join(str(v) for v in s["vlan"]), s["sconosciuti"]] for s in p["switch"]],
             "larghezze": [4, 3, 2, 2, 4, 2]},
        ]
        if p["eventi_tot"] > p["max_eventi"]:
            out["sezioni"][1]["nota"] = f"Le {p['max_eventi']} più recenti su {p['eventi_tot']}."
        lungo = rp.storico_lungo(ora)
        out["grafici"]["giorni"] = lungo["giorni"]
        nota = "Conteggi di tutta la rete: il filtro non si applica." if out["filtrato"] else ""
        out["sezioni"] += [
            {"titolo": "Ultimi 30 giorni", "foglio": "30 giorni", "nota": nota, "grafico": ("Collegati al giorno (massimo e media)", 2, 3),
             "colonne": ["Giorno", "Collegati (max)", "Collegati (media)", "Sconosciuti (max)", "Dispositivi diversi",
                         "Spostamenti", "Letture", "Switch letti"],
             "righe": [[f"{GIORNI_BREVI[g.giorno.weekday()]} {g.giorno:%d/%m/%Y}", g.collegati_max, g.collegati_medi,
                        g.sconosciuti_max, g.dispositivi, g.spostamenti, g.letture,
                        f"{g.switch_letti_min} su {g.switch_totali}" if g.switch_totali else ""] for g in lungo["giorni"]],
             "larghezze": [2.6, 2, 2, 2, 2, 1.8, 1.4, 1.8]},
            {"titolo": "Ultimi 12 mesi", "foglio": "12 mesi", "nota": nota or "Il riassunto giornaliero è tenuto 13 mesi.",
             "grafico": ("Collegati al mese (massimo e media)", 3, 4),
             "colonne": ["Mese", "Giorni con letture", "Collegati (max)", "Collegati (media)", "Sconosciuti (max)",
                         "Dispositivi diversi (max al giorno)", "Spostamenti"],
             "righe": [[f"{MESI[m['mese'] - 1]} {m['anno']}", m["giorni"], m["collegati_max"], m["collegati_medi"],
                        m["sconosciuti_max"], m["dispositivi_max"], m["spostamenti"]] for m in lungo["mesi"]],
             "larghezze": [2.6, 2, 2, 2, 2, 3, 1.8]},
        ]
    elif pagina == "macchine":
        p = rp.pagina_macchine(f, ora)
        righe = [d for d in p["righe"] if _passa(d, parole, stato)]
        out["riepilogo"] = [(k["label"], k["n"]) for k in p["kpi"]]
        out["grafici"] = {"per_tipo": p["per_tipo"], "stati": p["barra_stati"]}
        filtro_tipo = next((x["label"] for x in p["filtri"] if x["active"] and x["code"] != "tutte"), "")
        out["filtro"] = descrivi_filtro(q, stato, f"elenco «{filtro_tipo}»" if filtro_tipo else "")
        out["sezioni"] = [
            {"titolo": "Macchine e dispositivi", "foglio": "Macchine",
             "colonne": ["Macchina", "Che cos'è", "Stato", "IP", "VLAN", "Switch", "Porta", "Ultima volta", "Asset", "MAC", "Produttore"],
             "righe": [[d.get("nome_breve") or d["mac"], d.get("etichetta", ""), d["stato"], d.get("ip_testo") or "", _vlan(d.get("vlan")),
                        d.get("switch") or "", d.get("porta") or "", _data(d.get("visto")) or "mai",
                        d["asset"].asset_tag if d.get("asset") else "non censita", d["mac"], (d.get("produttore") or "")[:60]]
                       for d in righe], "larghezze": [2.8, 2.4, 3, 2, 1.1, 3, 1.5, 2, 2, 2.9, 2.6]},
        ]
    else:
        p = rp.pagina_vlan(ora)
        vl = p["vlan"]
        out["riepilogo"] = [("VLAN viste", sum(1 for v in vl if v["numero"] is not None)),
                            ("Dispositivi collegati", sum(v["n"] for v in vl)),
                            ("Fuori posto", sum(len(v["fuori"]) for v in vl)),
                            ("Tipi con VLAN prevista", len(p["regole"]["tipi"]))]
        out["grafici"] = {"vlan": [{"etichetta": f"VLAN {v['numero']}" + (f" · {v['nome']}" if v["nome"] else "") if v["numero"] is not None else "VLAN non letta",
                                    "segmenti": v["segmenti"], "n": v["n"]} for v in vl]}
        out["filtro"] = descrivi_filtro(q, stato)
        tutti = [(v, d) for v in vl for d in v["dispositivi"] if _passa(d, parole, stato)]
        out["sezioni"] = [
            {"titolo": "VLAN", "foglio": "VLAN", "colonne": ["VLAN", "Nome", "Collegati", "Composizione", "Fuori posto"],
             "righe": [[_vlan(v["numero"]) or "non letta", v["nome"], v["n"], ", ".join(f"{e} {n}" for e, n in v["composizione"]),
                        len(v["fuori"])] for v in vl], "larghezze": [1.2, 3, 1.6, 9, 1.6]},
            {"titolo": "Fuori posto", "foglio": "Fuori posto", "colonne": ["Dispositivo", "Che cos'è", "VLAN ora", "VLAN prevista", "Switch", "Porta", "MAC"],
             "righe": [[d.get("nome_breve") or d["mac"], d.get("etichetta", ""), _vlan(d.get("vlan")), ", ".join(str(x) for x in d["vlan_previste"]),
                        d.get("switch") or "", d.get("porta") or "", d["mac"]] for v, d in tutti if d.get("fuori_posto")],
             "larghezze": [3, 2.6, 1.4, 1.8, 3, 1.6, 2.6]},
            {"titolo": "Dove deve stare ogni tipo", "foglio": "Regole", "colonne": ["Tipo di dispositivo", "VLAN prevista", "Ora fuori posto"],
             "righe": [[t["etichetta"], ", ".join(str(x) for x in t["vlan"]) or "nessun controllo", t["fuori"] if t["vlan"] else ""]
                       for t in p["tabella"]], "larghezze": [4, 4, 2]},
            {"titolo": "Dispositivi per VLAN", "foglio": "Dispositivi", "colonne": ["VLAN"] + COLONNE_DISPOSITIVO,
             "righe": [[_vlan(v["numero"])] + _riga_dispositivo(d) for v, d in tutti],
             "larghezze": [1.1, 2.8, 2.2, 1.8, 2.9, 2.6, 3, 1.5, 1.1, 2.5, 2, 1.4, 1.9]},
        ]
    out["sottotitolo"] = _sottotitolo(out)
    return out


def dati_spostamenti(*, giorni: int = 30, q: str = "", tipo: str = "", ora=None) -> dict:
    """Report del registro degli spostamenti (SOC › Rete e VPN › Spostamenti), con i filtri della pagina."""
    ora = ora or timezone.now()
    reg = rp.registro_spostamenti(giorni, q, tipo, ora)
    tipi = {"spostato": "solo spostati", "ricomparso": "solo ricomparsi", "vlan": "solo cambi di VLAN"}
    filtro = ", ".join(x for x in (f"ultimi {reg['giorni']} giorni", tipi.get(reg["tipo"], ""), f"cerca «{reg['q']}»" if reg["q"] else "") if x)
    out = {"pagina": "spostamenti", "titolo": "Rete e VPN · Spostamenti", "generato": ora, "copertura": {"mancanti": []},
           "ultima": rp.ultima_lettura(), "cadenza": rp._cadenza(), "grafici": {}, "filtrato": bool(reg["q"] or reg["tipo"]),
           "filtro": filtro,
           "riepilogo": [("Spostamenti nel periodo", reg["tot_periodo"]), ("Cambi di porta", reg["conta"]["spostato"]),
                         ("Ricomparsi altrove", reg["conta"]["ricomparso"]), ("Con cambio di VLAN", reg["conta"]["vlan"])],
           "sezioni": [{"titolo": "Spostamenti", "foglio": "Spostamenti",
                        "colonne": ["Confermato", "Dispositivo", "MAC", "Asset", "Da", "A", "VLAN", "Cosa"],
                        "righe": [[_data(r["s"].confermato_il), r["nome"], r["s"].mac, r["s"].asset.asset_tag if r["s"].asset_id else "non censito",
                                   r["s"].da or "—", r["s"].a or "—",
                                   (f"{_vlan(r['s'].vlan_da) or '?'} → {_vlan(r['s'].vlan_a) or '?'}" if r["vlan_cambiata"] else _vlan(r["s"].vlan_a)),
                                   r["s"].get_tipo_display()] for r in reg["righe"]],
                        "larghezze": [2, 3.2, 2.6, 1.8, 3.4, 3.4, 1.4, 1.8]}]}
    if reg["trovati"] > reg["limite"]:
        out["sezioni"][0]["nota"] = f"I {reg['limite']} più recenti su {reg['trovati']}: restringi periodo o ricerca."
    out["sottotitolo"] = f"spostamenti confermati da due letture degli switch, tenuti {reg['conservati'] // 365} anni · generato {_data(ora)}"
    return out


def _sottotitolo(r: dict) -> str:
    lettura = f"ultima lettura degli switch {_data(r['ultima'])}" if r["ultima"] else "tabella MAC non ancora letta"
    return f"{lettura} · letture {r['cadenza']} · generato {_data(r['generato'])}"


def avviso_parziale(r: dict) -> str:
    cop = r["copertura"]
    if not cop["mancanti"]:
        return ""
    nomi = ", ".join(m["disp"].nome for m in cop["mancanti"])
    return f"Dati parziali: {cop['letti']} switch letti su {cop['totali']}. Non letti: {nomi}. I dispositivi collegati lì non compaiono."


# --- Excel ---------------------------------------------------------------------------------------

def excel(r: dict) -> bytes:
    """Un foglio «Riepilogo» (numeri, grafici, note) e un foglio per ogni tabella, con intestazione del portale."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.chart.series import SeriesLabel
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from core.excel_export import _brand_header, write_cell

    navy, grigio = "0C2545", "5B6B7C"
    wb = Workbook()
    ws = wb.active
    ws.title = "Riepilogo"
    riga = _brand_header(ws, title=r["titolo"], subtitle=r["sottotitolo"], filters_label=r["filtro"], logo=True)
    parziale = avviso_parziale(r)
    if parziale:
        write_cell(ws, riga - 1, 1, parziale).font = Font(bold=True, color="B45309")
        riga += 1
    write_cell(ws, riga, 1, "Numeri").font = Font(bold=True, size=12, color=navy)
    for i, (etichetta, n) in enumerate(r["riepilogo"], start=riga + 1):
        write_cell(ws, i, 1, etichetta)
        c = ws.cell(row=i, column=2, value=int(n))
        c.font = Font(bold=True, size=12)
    riga += len(r["riepilogo"]) + 2

    def tabella_grafico(titolo, coppie, colonna_n="Quanti"):
        nonlocal riga
        write_cell(ws, riga, 1, titolo).font = Font(bold=True, size=12, color=navy)
        write_cell(ws, riga + 1, 1, "Voce").font = Font(bold=True, color=grigio)
        write_cell(ws, riga + 1, 2, colonna_n).font = Font(bold=True, color=grigio)
        inizio = riga + 2
        for j, (etichetta, n, colore) in enumerate(coppie):
            write_cell(ws, inizio + j, 1, etichetta)
            ws.cell(row=inizio + j, column=2, value=int(n))
            if colore:
                ws.cell(row=inizio + j, column=3).fill = PatternFill("solid", fgColor=colore)
        fine = inizio + len(coppie) - 1
        if coppie:
            from openpyxl.chart.label import DataLabelList

            ch = BarChart()
            ch.type = "bar"
            ch.title = titolo
            ch.legend = None
            ch.gapWidth = 60
            ch.x_axis.delete = False
            ch.y_axis.delete = False
            ch.x_axis.scaling.orientation = "maxMin"  # prima voce in alto, come nella tabella
            ch.y_axis.majorGridlines = None
            ch.dataLabels = DataLabelList()
            ch.dataLabels.showVal = True
            ch.dataLabels.showSerName = ch.dataLabels.showCatName = ch.dataLabels.showLegendKey = False
            ch.height = max(4, 0.7 * len(coppie) + 2)
            ch.width = 14
            ch.add_data(Reference(ws, min_col=2, min_row=inizio - 1, max_row=fine), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=1, min_row=inizio, max_row=fine))
            serie = ch.series[0]
            from openpyxl.chart.shapes import GraphicalProperties
            from openpyxl.chart.marker import DataPoint

            serie.graphicalProperties = GraphicalProperties(solidFill="2563EB")
            for j, (_e, _n, colore) in enumerate(coppie):
                if colore:
                    pt = DataPoint(idx=j)
                    pt.graphicalProperties = GraphicalProperties(solidFill=colore)
                    serie.dPt.append(pt)
            ws.add_chart(ch, f"E{riga}")
        riga = max(fine + 2, riga + int(max(4, 0.7 * len(coppie) + 2) * 2) + 2)

    g = r["grafici"]
    if g.get("per_tipo"):
        tabella_grafico("Per tipo", [(s["etichetta"], s["n"], COLORI_CLASSE.get(s["classe"])) for s in g["per_tipo"]])
    if g.get("stati"):
        tabella_grafico("Come stanno", [(s["etichetta"], s["n"], COLORI_STATO.get(s["chiave"])) for s in g["stati"]])
    if g.get("vlan"):
        tabella_grafico("Collegati per VLAN", [(v["etichetta"], v["n"], None) for v in g["vlan"]], "Collegati")
    for b in g.get("barre", []):  # report di altre pagine (VPN, Indirizzi IP): {"titolo", "voci": [(etichetta, n, colore)]}
        tabella_grafico(b["titolo"], b["voci"], b.get("colonna", "Quanti"))
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 3

    if g.get("serie"):
        wa = wb.create_sheet("Andamento 24 ore")
        write_cell(wa, 1, 1, "Lettura").font = Font(bold=True)
        write_cell(wa, 1, 2, "Collegati").font = Font(bold=True)
        write_cell(wa, 1, 3, "Sconosciuti").font = Font(bold=True)
        for i, s in enumerate(g["serie"], start=2):
            write_cell(wa, i, 1, _data(s["quando"], "%d/%m %H:%M"))
            wa.cell(row=i, column=2, value=int(s["collegati"]))
            wa.cell(row=i, column=3, value=int(s["sconosciuti"]))
        n = len(g["serie"]) + 1
        lc = LineChart()
        lc.title = "Collegati a ogni lettura delle ultime 24 ore"
        lc.height, lc.width = 8, 22
        lc.y_axis.title = "dispositivi"
        lc.x_axis.delete = False
        lc.y_axis.delete = False
        lc.x_axis.tickLblSkip = 8
        lc.add_data(Reference(wa, min_col=2, max_col=3, min_row=1, max_row=n), titles_from_data=True)
        lc.set_categories(Reference(wa, min_col=1, min_row=2, max_row=n))
        lc.series[0].graphicalProperties.line.solidFill = "0891B2"
        lc.series[0].graphicalProperties.line.width = 22000
        lc.series[1].graphicalProperties.line.solidFill = "DC3C3D"
        lc.series[1].tx = SeriesLabel(v="Sconosciuti")
        for serie_l in lc.series:
            serie_l.smooth = False
            serie_l.marker.symbol = "none"
        wa.add_chart(lc, "E2")
        wa.page_setup.orientation = "landscape"
        wa.page_setup.fitToWidth = 1
        wa.page_setup.fitToHeight = 0
        wa.sheet_properties.pageSetUpPr.fitToPage = True
        wa.column_dimensions["A"].width = 14
        wa.freeze_panes = "A2"

    for sez in r["sezioni"]:
        wsx = wb.create_sheet(sez["foglio"][:31])
        hr = _brand_header(wsx, title=f"{r['titolo']} · {sez['titolo']}", subtitle=r["sottotitolo"], filters_label=r["filtro"], logo=True)
        for c, col in enumerate(sez["colonne"], start=1):
            cell = write_cell(wsx, hr, c, col)
            cell.fill = PatternFill("solid", fgColor=navy)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.alignment = Alignment(vertical="center")
        for i, row in enumerate(sez["righe"], start=hr + 1):
            for c, val in enumerate(row, start=1):
                write_cell(wsx, i, c, val)
        if not sez["righe"]:
            write_cell(wsx, hr + 1, 1, "Nessuna riga con questo filtro.").font = Font(italic=True, color=grigio)
        for c, col in enumerate(sez["colonne"], start=1):
            lungo = max([len(str(col))] + [len(str(row[c - 1])) for row in sez["righe"] if c - 1 < len(row)])
            wsx.column_dimensions[get_column_letter(c)].width = min(48, max(9, lungo + 2))
        wsx.freeze_panes = wsx.cell(row=hr + 1, column=1)
        if sez["righe"]:
            wsx.auto_filter.ref = f"A{hr}:{get_column_letter(len(sez['colonne']))}{hr + len(sez['righe'])}"
        wsx.print_title_rows = f"{hr}:{hr}"
        wsx.page_setup.orientation = "landscape"
        wsx.page_setup.fitToWidth = 1
        wsx.page_setup.fitToHeight = 0
        wsx.sheet_properties.pageSetUpPr.fitToPage = True
        if sez.get("nota"):
            write_cell(wsx, hr + len(sez["righe"]) + 2, 1, sez["nota"]).font = Font(italic=True, color=grigio)
        grafico = sez.get("grafico")  # (titolo, prima colonna, ultima colonna): linee sulle righe del foglio
        if grafico and len(sez["righe"]) >= 2:
            lc = LineChart()
            lc.title = grafico[0]
            lc.height, lc.width = 8, 20
            lc.y_axis.title = "dispositivi"
            lc.x_axis.delete = False
            lc.y_axis.delete = False
            ultima_riga = hr + len(sez["righe"])
            lc.add_data(Reference(wsx, min_col=grafico[1], max_col=grafico[2], min_row=hr, max_row=ultima_riga), titles_from_data=True)
            lc.set_categories(Reference(wsx, min_col=1, min_row=hr + 1, max_row=ultima_riga))
            for serie_l, colore in zip(lc.series, sez.get("colori_grafico") or ("0891B2", "94A3B8")):
                serie_l.graphicalProperties.line.solidFill = colore
                serie_l.graphicalProperties.line.width = 22000
                serie_l.smooth = False
                serie_l.marker.symbol = "none"
            wsx.add_chart(lc, f"{get_column_letter(len(sez['colonne']) + 2)}{hr}")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --- PDF -----------------------------------------------------------------------------------------

def _p(testo, stile):
    from reportlab.platypus import Paragraph

    return Paragraph(escape(str(testo if testo is not None else "")), stile)


def _riquadri(r: dict, theme, styles):
    """I numeri della pagina come riquadri affiancati."""
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table, TableStyle

    num = ParagraphStyle("rn", parent=styles["value"], fontSize=20, leading=23, fontName="Helvetica-Bold", textColor=theme.c_primary())
    lab = ParagraphStyle("rl", parent=styles["label"], fontSize=8, leading=10)
    celle = [[Paragraph(str(int(n)), num), Paragraph(escape(e), lab)] for e, n in r["riepilogo"]]
    riga = [Table([[c[0]], [c[1]]], colWidths=None) for c in celle]
    t = Table([riga], colWidths=["*"] * len(riga))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, theme.c_border()), ("INNERGRID", (0, 0), (-1, -1), 0.6, theme.c_border()),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BACKGROUND", (0, 0), (-1, -1), colors.white)]))
    return t


def _barra(segmenti, larghezza, colori, altezza=12, chiave="classe"):
    """Barra composta con legenda (nome e numero accanto a ogni colore)."""
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors

    tot = sum(s["n"] for s in segmenti) or 1
    righe_legenda = max(1, (len(segmenti) + 3) // 4)
    d = Drawing(larghezza, altezza + 6 + righe_legenda * 13)
    y0 = righe_legenda * 13 + 4
    x = 0
    for s in segmenti:
        w = max(2, s["n"] / tot * larghezza - 1.5)
        d.add(Rect(x, y0, w, altezza, fillColor=colors.HexColor("#" + colori.get(s[chiave], "94A3B8")), strokeColor=None, rx=2, ry=2))
        x += s["n"] / tot * larghezza
    passo = larghezza / 4
    for i, s in enumerate(segmenti):
        cx, cy = (i % 4) * passo, y0 - 13 - (i // 4) * 13
        d.add(Rect(cx, cy + 1, 7, 7, fillColor=colors.HexColor("#" + colori.get(s[chiave], "94A3B8")), strokeColor=None, rx=1.5, ry=1.5))
        d.add(String(cx + 11, cy + 1.5, f"{s['etichetta']} {s['n']}"[:42], fontName="Helvetica", fontSize=7.5, fillColor=colors.HexColor("#334155")))
    return d


def _barre_orizzontali(voci, larghezza, passo=14):
    """Classifica: etichetta a sinistra, barra proporzionale e numero (prima voce in alto)."""
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors

    massimo = max(n for _e, n, _c in voci) or 1
    colonna = min(170, larghezza * 0.3)
    d = Drawing(larghezza, passo * len(voci) + 2)
    for i, (etichetta, n, colore) in enumerate(voci):
        y = passo * (len(voci) - 1 - i) + 2
        d.add(String(0, y + 2, str(etichetta)[:34], fontName="Helvetica", fontSize=7.5, fillColor=colors.HexColor("#334155")))
        w = max(2, n / massimo * (larghezza - colonna - 40))
        d.add(Rect(colonna, y, w, passo - 5, fillColor=colors.HexColor("#" + (colore or "2563EB")), strokeColor=None, rx=2, ry=2))
        d.add(String(colonna + w + 4, y + 2, str(n), fontName="Helvetica-Bold", fontSize=7.5, fillColor=colors.HexColor("#334155")))
    return d


def _linea(serie, larghezza, altezza=90):
    """Andamento dei collegati: linea interrotta dove mancano letture per più di un'ora (come nella pagina)."""
    from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
    from reportlab.lib import colors

    from .rete_grafici import grafico_linea

    gr = grafico_linea(serie, larghezza=int(larghezza) - 24, altezza=altezza)
    d = Drawing(larghezza, altezza + 22)
    if not gr:
        d.add(String(0, altezza / 2, "L'andamento compare dopo due letture degli switch.", fontName="Helvetica", fontSize=8, fillColor=colors.grey))
        return d
    ox, oy = 22, 14
    for z in gr["pause"]:
        d.add(Rect(ox + z["x"], oy, z["w"], altezza, fillColor=colors.HexColor("#EEF2F7"), strokeColor=None))
    d.add(Line(ox, oy, ox + gr["larghezza"], oy, strokeColor=colors.HexColor("#CBD5E1"), strokeWidth=0.6))
    d.add(String(0, oy + altezza - 6, str(gr["massimo"]), fontName="Helvetica", fontSize=7, fillColor=colors.HexColor("#64748B")))
    d.add(String(0, oy, "0", fontName="Helvetica", fontSize=7, fillColor=colors.HexColor("#64748B")))
    tratto = []
    punti = gr["punti"]
    for i, p in enumerate(punti):
        if i and any(abs(z["x"] - punti[i - 1]["x"]) < 0.01 for z in gr["pause"]):
            if len(tratto) >= 4:
                d.add(PolyLine(tratto, strokeColor=colors.HexColor("#0891B2"), strokeWidth=1.6))
            tratto = []
        tratto += [ox + p["x"], oy + altezza - p["y"]]
        if p["sc"]:
            d.add(Rect(ox + p["x"], oy + altezza - 3, 2, 3, fillColor=colors.HexColor("#DC3C3D"), strokeColor=None))
    if len(tratto) >= 4:
        d.add(PolyLine(tratto, strokeColor=colors.HexColor("#0891B2"), strokeWidth=1.6))
    for t in gr["tacche"]:
        d.add(String(ox + t["x"] - 5, 2, t["testo"], fontName="Helvetica", fontSize=7, fillColor=colors.HexColor("#64748B")))
    return d


def pdf(r: dict) -> bytes:
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    theme = PdfTheme.from_branding()
    styles = build_styles(theme)
    buf = BytesIO()
    doc = make_document(buf, title=r["titolo"], landscape="auto")
    larghezza = doc.width
    storia = [_p(r["sottotitolo"], styles["body"])]
    parziale = avviso_parziale(r)
    if parziale:
        from reportlab.lib.styles import ParagraphStyle

        storia.append(Paragraph(f"<b>{escape(parziale)}</b>", ParagraphStyle("pz", parent=styles["body"], textColor="#B45309")))
    storia += [Spacer(1, 4 * mm), _riquadri(r, theme, styles), Spacer(1, 5 * mm)]
    g = r["grafici"]
    if "serie" in g:
        storia.append(KeepTogether(section_heading("Collegati nelle ultime 24 ore", theme, styles) + [_linea(g["serie"], larghezza - 8),
                                   _p("Una lettura ogni 15 minuti · fascia grigia = niente letture (fuori orario) · tacca rossa in alto = c'erano sconosciuti.", styles["body"])]))
    if g.get("per_tipo"):
        storia.append(KeepTogether(section_heading("Che cosa è collegato" if r["pagina"] == "adesso" else "Che cosa sono", theme, styles)
                                   + [_barra(g["per_tipo"], larghezza - 8, COLORI_CLASSE)]))
    if g.get("stati"):
        storia.append(KeepTogether(section_heading("Come stanno", theme, styles) + [_barra(g["stati"], larghezza - 8, COLORI_STATO, chiave="chiave")]))
    for b in g.get("barre", []):
        voci = [(e, n, c) for e, n, c in b["voci"] if n]
        if not voci:
            continue
        if all(c for _e, _n, c in voci):  # parti di un tutto (es. consentiti/negati): una barra composta
            segmenti = [{"etichetta": e, "n": n, "classe": c} for e, n, c in voci]
            grafico = _barra(segmenti, larghezza - 8, {c: c for _e, _n, c in voci})
        else:  # classifica: una barra per voce
            grafico = _barre_orizzontali(voci, larghezza - 8)
        storia.append(KeepTogether(section_heading(b["titolo"], theme, styles) + [grafico]))
    for v in g.get("vlan", []):
        storia.append(KeepTogether([_p(f"{v['etichetta']} · {v['n']} collegati", styles["label"]), _barra(v["segmenti"], larghezza - 8, COLORI_CLASSE, altezza=10), Spacer(1, 2 * mm)]))
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import CondPageBreak

    cella = ParagraphStyle("rc", parent=styles["cell"], fontSize=7.5, leading=9)
    testa = ParagraphStyle("rh", parent=styles["table_header"], fontSize=7.5, leading=9)
    for sez in r["sezioni"]:
        storia += [CondPageBreak(45 * mm), Spacer(1, 4 * mm)] + section_heading(f"{sez['titolo']} ({len(sez['righe'])})", theme, styles)
        if not sez["righe"]:
            storia.append(_p("Nessuna riga con questo filtro.", styles["body"]))
            continue
        pesi = sez.get("larghezze") or [1] * len(sez["colonne"])
        larg = [larghezza * w / sum(pesi) for w in pesi]
        righe = [[_p(c, testa) for c in sez["colonne"]]] + [[_p(v, cella) for v in row] for row in sez["righe"]]
        storia.append(data_table(righe, theme, col_widths=larg, repeat_rows=1))
        if sez.get("nota"):
            storia.append(_p(sez["nota"], styles["body"]))
    cb = header_footer_callback(theme, title=r["titolo"], subtitle=r["filtro"])
    doc.build(storia, onFirstPage=cb, onLaterPages=cb)
    return buf.getvalue()


def nome_file(r: dict, formato: str) -> str:
    return f"{r.get('prefisso_file', 'rete')}-{r['pagina']}-{timezone.localtime(r['generato']).strftime('%Y%m%d-%H%M')}.{formato}"


# --- Rete nella scheda asset (PDF ed Excel della scheda) ------------------------------------------

MAX_MAC_ASSET = 5


def rete_di_asset(asset, ora=None) -> dict:
    """Dove sta l'asset in rete secondo gli switch: una riga per MAC, presenza degli ultimi 7 giorni e fatti.

    MAC dell'asset = punto rete dichiarato, Intune, DHCP collegato, WatchGuard (``tabella_mac.mac_di_asset``).
    """
    from contatori.tabella_mac import mac_di_asset

    macs = sorted(mac_di_asset(asset))[:MAX_MAC_ASSET]
    righe, presenza, fatti = [], [], []
    for mac in macs:
        s = rp.scheda_dispositivo(mac, ora)
        if s is None:
            continue
        d = s["d"]
        stato = "in rete" if d["in_rete"] else ("non visto da più di 2 ore" if d["sparito"] else "non in rete")
        righe.append([mac, d.get("ip_testo") or "", d.get("switch") or "", d.get("porta") or "", _vlan(d.get("vlan")),
                      ", ".join(str(v) for v in d.get("vlan_previste") or []), stato, _flag_testo(d), _data(d.get("visto")) or "mai"])
        for g in s["storico"]["giorni"]:
            presenza.append([mac, f"{GIORNI_BREVI[g['giorno'].weekday()]} {g['giorno']:%d/%m}", f"{g['n_ore']} h" if g["presente"] else "—",
                             ", ".join(g["porte"]), ", ".join(str(v) for v in g["vlan"]), " · ".join(g["cambi"])])
        fatti += [[mac, _data(quando), testo] for testo, quando in s["fatti"]]
    fatti.sort(key=lambda r: r[1], reverse=True)
    return {"righe": righe, "presenza": presenza, "fatti": fatti,
            "colonne": ["MAC", "IP", "Switch", "Porta", "VLAN", "VLAN prevista", "Stato", "Da guardare", "Ultima volta"],
            "colonne_presenza": ["MAC", "Giorno", "Ore in rete (6-21)", "Porte", "VLAN", "Cambiato"],
            "colonne_fatti": ["MAC", "Quando", "Cosa"]}
