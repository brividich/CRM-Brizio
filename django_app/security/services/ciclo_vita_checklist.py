"""SOC › Dispositivi › Ciclo di vita, vista «una riga per PC» (n.13-14, variante B scelta il 10/12/2026).

Nessuna regola nuova: prende gli elenchi già calcolati da :func:`ciclo_vita_pc.quadro` (le sezioni di prima) e li
rimette per dispositivo. Ogni voce dice in quale colonna sta, il tono, il testo e la sezione con le azioni di gruppo.
Colonne: Consegna, Dotazione, Intune, Visto, Garanzia, Uscita. Tono di una colonna = il peggiore delle sue voci.
"""
from __future__ import annotations

from .ciclo_vita_pc import norm

COLONNE = (
    ("consegna", "Consegna", "Verbale di consegna firmato da chi usa il PC (ISO 27001 A.5.10)"),
    ("dotazione", "Dotazione", "Dotazione minima: BitLocker, Windows, antivirus, profili, admin locali (IDOR CN 02 §5)"),
    ("intune", "Intune", "Gestito, conforme e in sincronizzazione in Intune"),
    ("visto", "Visto", "Visto di recente da almeno una fonte (Intune, WatchGuard, Entra, AD)"),
    ("garanzia", "Garanzia", "Vita utile, garanzia, date di acquisto"),
    ("uscita", "Uscita", "Restituzioni, smarriti, dismissioni, assegnatario"),
)
PESO = {"pericolo": 3, "avviso": 2, "ok": 1, "spento": 0}
# Voce verde per colonna, quando non c'è niente da fare (solo per i PC in cui la colonna vale).
VERDI = {
    "consegna": "Verbale di consegna firmato",
    "dotazione": "Dotazione minima completa",
    "intune": "Conforme e in sincronizzazione in Intune",
    "visto": "Visto di recente",
    "garanzia": "In vita utile, date complete",
    "uscita": "Nessuna uscita in corso",
}
VISTE = (("", "Da fare"), ("tutti", "Tutti"), ("uscita", "In uscita"), ("fine_vita", "Fine vita"))


def _nome_asset(a) -> str:
    return f"#{a.asset_tag} {a.name}" if getattr(a, "asset_tag", "") else (a.name or "")


def righe(q: dict) -> list[dict]:
    """Una riga per PC con ``voci`` (colonna, tono, testo, ancora), ``colonne`` {codice: tono} e ``prossimo``."""
    per: dict[str, dict] = {}
    per_nome: dict[str, str] = {}

    def riga_asset(a, r=None):
        chiave = f"a{a.pk}"
        if chiave not in per:
            per[chiave] = {"chiave": chiave, "asset": a, "intune": (r or {}).get("intune"), "nome": a.name or "",
                           "assegnato": (a.assignment_to or "").strip(), "voci": [], "mobile": False}
            per_nome.setdefault(norm(a.name), chiave)
        return per[chiave]

    def riga_nome(nome, intune=None):
        k = norm(nome)
        chiave = per_nome.get(k) or f"n{k}"
        if chiave not in per:
            per[chiave] = {"chiave": chiave, "asset": None, "intune": intune, "nome": nome, "assegnato": getattr(intune, "utente_nome", "") or "",
                           "voci": [], "mobile": False}
            per_nome[k] = chiave
        if intune is not None and per[chiave]["intune"] is None:
            per[chiave]["intune"] = intune
        return per[chiave]

    def riga_disp(d):
        """Dispositivo Intune: la riga del suo asset se collegato, altrimenti per nome."""
        return riga_asset(d.asset) if getattr(d, "asset_id", None) and d.asset is not None else riga_nome(d.nome, d)

    def voce(riga, colonna, tono, testo, ancora=""):
        riga["voci"].append({"colonna": colonna, "tono": tono, "testo": testo, "ancora": ancora})

    # Universo: i PC visti dalle fonti (stesse righe della dotazione) e gli asset PC in uso.
    from .ciclo_vita_pc import _tipi_pc, categoria

    tipi = _tipi_pc()
    for r in q.get("righe_pc") or []:
        if r["asset"] is not None and r["asset"].asset_type in tipi:
            riga = riga_asset(r["asset"], r)
        elif r["intune"] is not None:
            riga = riga_nome(r["intune"].nome or r["nome"], r["intune"])
            per_nome.setdefault(r.get("key") or norm(r["nome"]), riga["chiave"])
        else:
            continue
        riga["mobile"] = categoria(r) == "mobile"
        if r.get("key"):
            per_nome.setdefault(r["key"], riga["chiave"])

    # Consegna
    for a in q.get("consegne_mancanti") or []:
        voce(riga_asset(a), "consegna", "avviso", f"Manca il verbale di consegna a {a.assignment_to}", "consegne")
    for c in q.get("verbali_da_firmare") or []:
        if c.asset is not None:
            voce(riga_asset(c.asset), "consegna", "avviso", f"Verbale consegnato il {c.consegnato_il:%d/%m/%Y} da far firmare e caricare", "da-firmare")
    # Dotazione
    for x in q.get("dotazione") or []:
        r = x["r"]
        riga = riga_asset(r["asset"], r) if r["asset"] is not None else riga_nome(getattr(r["intune"], "nome", "") or r["nome"], r["intune"])
        for v in x["ko"]:
            if v["codice"] == "intune":
                continue  # sta nella colonna Intune
            testo = v["etichetta"] + (f": {v['testo']}" if v.get("testo") else "")
            voce(riga, "dotazione", "avviso", testo, "privilegi" if v["codice"] == "admin" else "dotazione")
    # Intune
    for d in q.get("non_conformi") or []:
        voce(riga_disp(d), "intune", "pericolo", f"Non conforme in Intune dal {d.non_conforme_dal:%d/%m/%Y}", "non-conformi")
    for d in q.get("intune_fermi") or []:
        quando = f" dal {d.ultima_sync:%d/%m/%Y}" if d.ultima_sync else ""
        voce(riga_disp(d), "intune", "avviso", f"Fermo in Intune{quando}: da ritirare se il PC non c'è più", "intune-fermi")
    for d in (q.get("senza_asset") or {}).get("intune", []):
        voce(riga_disp(d), "intune", "avviso", "In Intune ma senza asset nel registro", "senza-asset")
    # Visto
    for a in q.get("fantasmi") or []:
        voce(riga_asset(a), "visto", "pericolo", "In uso nel registro ma nessuna fonte lo vede", "fantasmi")
    for x in q.get("pc_fermi") or []:
        voce(riga_asset(x["asset"]), "visto", "avviso", f"Fermo da {x['giorni']} giorni ({x['fonti']})", "fermi")
    for c in q.get("ad_inattivi") or []:
        quando = f" dal {c.ultimo_accesso:%d/%m/%Y}" if c.ultimo_accesso else ""
        voce(riga_nome(c.nome_display or c.nome), "visto", "avviso", f"Account computer AD abilitato ma inattivo{quando}", "ad")
    for e in q.get("entra_inattivi") or []:
        quando = f" dal {e.ultimo_accesso:%d/%m/%Y}" if e.ultimo_accesso else ""
        voce(riga_nome(e.nome), "visto", "avviso", f"Dispositivo Entra abilitato ma inattivo{quando}", "entra")
    # Garanzia
    for x in q.get("fine_vita") or []:
        motivi = ", ".join(x.get("motivi") or []) or "fine vita"
        voce(riga_asset(x["asset"]), "garanzia", "pericolo" if x.get("oltre") else "avviso", motivi[:1].upper() + motivi[1:], "fine-vita")
    for a in q.get("date_mancanti") or []:
        voce(riga_asset(a), "garanzia", "avviso", "Data di acquisto o fine garanzia da completare", "date")
    # Uscita
    for x in q.get("restituzioni") or []:
        riga = riga_asset(x["asset"]) if x.get("asset") is not None else riga_disp(x["intune"])
        riga["restituzione"] = x
        voce(riga, "uscita", "pericolo", f"{x['persona']} ha lasciato l'azienda il {x['cessato_il']:%d/%m/%Y}: ritirare il PC", "restituzioni")
    for p in q.get("persi") or []:
        if p.asset is not None:
            voce(riga_asset(p.asset), "uscita", "pericolo", f"{p.get_tipo_display()} il {p.avvenuto_il:%d/%m/%Y}: pratica aperta", "persi")
    for d in q.get("destini") or []:
        if d.asset is not None:
            voce(riga_asset(d.asset), "uscita", "avviso", f"Dismissione aperta: {d.get_stato_display()}", "dismissioni")
    for s in q.get("da_reinizializzare") or []:
        if s.asset_nuovo is not None:
            voce(riga_asset(s.asset_nuovo), "uscita", "avviso", "Riassegnato: registrare la reinizializzazione", "reinizializzare")
    for x in q.get("assegna") or []:
        voce(riga_asset(x["asset"]), "uscita", "avviso", f"Senza assegnatario: Intune indica {x['persona']}", "assegnatari")
    for nome, dispositivi in q.get("piu_pc") or []:
        for d in dispositivi:
            voce(riga_disp(d), "uscita", "avviso", f"{nome} ha {len(dispositivi)} PC attivi: il vecchio va ritirato?", "piu-pc")

    out = []
    for riga in per.values():
        if riga["mobile"] and not riga["voci"]:
            continue  # telefoni e tablet: solo se hanno qualcosa da fare
        colonne = {}
        for codice, _e, _t in COLONNE:
            toni = [v["tono"] for v in riga["voci"] if v["colonna"] == codice]
            if toni:
                colonne[codice] = max(toni, key=PESO.get)
            elif codice == "consegna" and not riga["assegnato"]:
                colonne[codice] = "spento"
            elif codice == "intune" and riga["intune"] is None:
                colonne[codice] = "spento"
            elif codice == "garanzia" and riga["asset"] is None:
                colonne[codice] = "spento"
            else:
                colonne[codice] = "ok"
        riga["colonne"] = colonne
        riga["celle"] = [(codice, etichetta, colonne[codice]) for codice, etichetta, _t in COLONNE]
        riga["voci"].sort(key=lambda v: -PESO[v["tono"]])
        riga["tono"] = riga["voci"][0]["tono"] if riga["voci"] else "ok"
        riga["prossimo"] = riga["voci"][0]["testo"] if riga["voci"] else ""
        riga["checklist"] = [
            {"colonna": codice, "etichetta": etichetta,
             "voci": [v for v in riga["voci"] if v["colonna"] == codice]
             or ([{"tono": colonne[codice], "testo": VERDI[codice] if colonne[codice] == "ok" else "Non si applica a questo dispositivo", "ancora": ""}])}
            for codice, etichetta, _t in COLONNE]
        out.append(riga)
    out.sort(key=lambda r: (-PESO[r["tono"]], -len(r["voci"]), (r["nome"] or "").casefold()))
    return out


def filtra(elenco: list[dict], vista: str, q: str = "") -> list[dict]:
    if vista == "tutti":
        sel = elenco
    elif vista == "uscita":
        sel = [r for r in elenco if r["colonne"]["uscita"] in ("avviso", "pericolo")]
    elif vista == "fine_vita":
        sel = [r for r in elenco if any(v["ancora"] == "fine-vita" for v in r["voci"])]
    else:
        sel = [r for r in elenco if r["voci"]]
    q = (q or "").strip().casefold()
    if q:
        sel = [r for r in sel if q in (r["nome"] or "").casefold() or q in (r["assegnato"] or "").casefold()
               or (r["asset"] is not None and q in (r["asset"].asset_tag or "").casefold())]
    return sel


def conteggi(elenco: list[dict]) -> dict:
    return {"da_fare": sum(1 for r in elenco if r["voci"]), "in_regola": sum(1 for r in elenco if not r["voci"]),
            "tutti": len(elenco), "uscita": sum(1 for r in elenco if r["colonne"]["uscita"] in ("avviso", "pericolo")),
            "fine_vita": sum(1 for r in elenco if any(v["ancora"] == "fine-vita" for v in r["voci"]))}
