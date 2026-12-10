"""Registro identità per persona (n.22): una riga per titolare, con i suoi account sotto, sistema per sistema.

Le regole del semaforo sono quelle della scheda dipendente «Account e accessi»
(``anagrafica.services.account_accessi``: :func:`fasi` e :func:`valuta`), più i controlli del registro
(``services.identita.controlli``: ex dipendente che usa ancora un account, fornitore senza contratto,
VPN senza titolare). Nessuna seconda logica: qui si raggruppa e si legge.

Raggruppamento: dipendente (id anagrafica), tecnico o ditta del fornitore, e per gli account senza
titolare o di servizio il nome dell'account senza dominio (``mrossi`` in AD, VPN e portale = una riga).

I numeri dei controlli (chip in testa alla pagina) restano in cache due minuti: si ricalcolano a ogni
scelta fatta nella pagina (:func:`dimentica`) e dopo ogni lettura del registro.
"""
from __future__ import annotations

from django.core.cache import cache

from security.services import identita as svc

PER_PAGINA = 100
CACHE_CHIAVE = "soc:identita:stato_controlli:v1"
CACHE_SECONDI = 120
SISTEMI = (("ad", "AD"), ("m365", "Microsoft 365"), ("vpn", "VPN"), ("portale", "Portale"), ("badge", "Badge"))
PESO = {"pericolo": 3, "avviso": 2, "ok": 1, "spento": 0}
TONO_CONTROLLO = {"critical": "pericolo", "warning": "avviso", "info": "avviso"}
# Controlli che colorano la riga della persona; «portale_inattivi» e «proposte» restano solo nei chip.
CONTROLLI_SEMAFORO = {"cessati", "fornitori", "vpn_senza", "conflitti", "senza_titolare"}
FILTRI = [
    ("", "Tutti"),
    ("guardare", "Da guardare"),
    ("persona", "Dipendenti"),
    ("fornitore", "Fornitori"),
    ("servizio", "Servizi e caselle"),
    ("senza", "Senza titolare"),
]
# Etichette brevi dei controlli per i KPI della testa (quella intera resta nel «title»).
BREVI = {
    "cessati": "Ex dipendenti attivi",
    "fornitori": "Fornitori senza contratto",
    "vpn_senza": "VPN senza titolare",
    "conflitti": "Più titolari",
    "proposte": "Da confermare",
    "portale_inattivi": "Portale senza accessi",
    "senza_titolare": "Senza titolare",
}
# Cosa significa ogni controllo e cosa fare (n.24-25): una riga ciascuno, in testa alla pagina del controllo.
GUIDA = {
    "cessati": ("Account di un ex dipendente usato (o ancora attivo nel portale) dopo la data di cessazione.",
                "Disattiva l'account nel sistema indicato. Se è giusto così (es. consulente dopo l'uscita), «Non segnalare più» con motivo e scadenza."),
    "fornitori": ("Una ditta ha usato i suoi account negli ultimi giorni senza un contratto valido registrato nel portale.",
                  "Carica il contratto nella scheda fornitore, oppure blocca gli accessi. Un alert e un «Non segnalare più» valgono per tutta la ditta."),
    "vpn_senza": ("Qualcuno è entrato in VPN con un utente che il portale non sa a chi appartiene.",
                  "Assegna il titolare (persona, fornitore o servizio) dal pannello. Gli ospiti dell'hotspot Wi-Fi e i login «Firewall» sono già esclusi: non vanno sistemati."),
    "conflitti": ("Per questi account ci sono più persone possibili (es. stesso nome).", "Apri il pannello e scegli la persona giusta."),
    "proposte": ("Il portale ha trovato un titolare probabile, ma solo da un indizio (scritto sotto lo stato): niente è stato deciso.",
                 "Se il titolare proposto è giusto, «Conferma»; se è sbagliato, «Scegli un altro» e indica quello vero. Puoi selezionarne tanti e confermarli insieme."),
    "portale_inattivi": ("Utenti del portale abilitati che non entrano da tempo (o mai).", "Disattiva quelli che non servono più dalla gestione utenti del portale."),
    "senza_titolare": ("Account attivi (AD, Microsoft 365, portale, badge) senza un titolare.",
                       "Se è una casella o un account tecnico: «È un servizio». Se è di una persona: «Scegli il titolare». Se va chiuso: chiudilo nel sistema."),
}
TIPI_GRUPPO = {"persona": "Dipendente", "fornitore": "Fornitore", "servizio": "Servizio o casella", "senza": "Senza titolare"}


def stato_controlli(controlli: dict | None = None) -> dict:
    """{"conti": {codice: n}, "per_riga": {pk: [(codice, tono, dettaglio)]}, "n_silenziati": n} in cache.

    ``controlli``: già calcolati (es. dopo una scelta nella pagina): rimette la cache con quelli."""
    if controlli is None:
        dati = cache.get(CACHE_CHIAVE)
        if dati is not None:
            return dati
        controlli = svc.controlli()
    toni = {c: t for c, _l, t in svc.CONTROLLI}
    per_riga: dict[int, list] = {}
    for codice, voci in controlli.items():
        for v in voci:
            per_riga.setdefault(v["riga"].pk, []).append((codice, toni.get(codice, "info"), v["dettaglio"]))
    dati = {"conti": svc.conteggi_controlli(controlli), "per_riga": per_riga, "n_silenziati": len(svc.silenzi_attivi())}
    cache.set(CACHE_CHIAVE, dati, CACHE_SECONDI)
    return dati


def dimentica() -> None:
    cache.delete(CACHE_CHIAVE)


def _base(r) -> str:
    """Nome dell'account senza dominio, per unire gli account senza titolare con lo stesso nome."""
    v = (r.nome if r.tipo == r.TIPO_PORTALE and r.nome else r.chiave or "").strip().lower()
    v = v.rsplit("\\", 1)[-1]
    return v.split("@", 1)[0] or v


def _chiave_gruppo(r) -> tuple:
    if r.titolare == r.TITOLARE_PERSONA and r.anagrafica_id:
        return ("persona", r.anagrafica_id)
    if r.titolare == r.TITOLARE_FORNITORE and r.fornitore_id:
        return ("fornitore", r.fornitore_id, r.tecnico_id or 0)
    if r.titolare == r.TITOLARE_SERVIZIO:
        return ("servizio", _base(r))
    return ("senza", _base(r))


def _nome_gruppo(chiave: tuple, r) -> str:
    if chiave[0] == "persona":
        return r.anagrafica_nome or f"anagrafica {r.anagrafica_id}"
    if chiave[0] == "fornitore":
        ditta = str(r.fornitore) if r.fornitore_id else "fornitore"
        return f"{r.tecnico.nome} · {ditta}" if r.tecnico_id else ditta
    return chiave[1] or r.nome or r.chiave


def _valuta_non_persona(r, gruppo: str) -> tuple[str, str]:
    """Account senza dipendente (fornitore, servizio, nessuno): stessi testi di ``valuta`` dove valgono."""
    from anagrafica.services.account_accessi import valuta

    if not r.presente:
        return "spento", "Non più nel sistema"
    if r.abilitato is False:
        return "ok", "Disabilitato"
    if r.stato in (r.STATO_PROPOSTO, r.STATO_CONFLITTO):
        return "avviso", "Titolare da confermare nel Registro identità"
    if gruppo == "senza":
        return "avviso", "Attivo, senza titolare"
    return valuta({"codice": "in_forza", "data": None}, ultimo_accesso=r.ultimo_accesso)


def gruppi(righe, stato: dict | None = None, *, mfa: dict | None = None) -> list[dict]:
    """Le righe del registro raggruppate per titolare, con semaforo per account e per persona.

    ``mfa``: {upn minuscolo: True/False/None} dai dati di SOC › Persone (account Microsoft 365).
    """
    from anagrafica.services.account_accessi import fasi, valuta

    stato = stato or {"per_riga": {}}
    mfa = mfa or {}
    per: dict[tuple, dict] = {}
    for r in righe:
        k = _chiave_gruppo(r)
        g = per.get(k)
        if g is None:
            g = per[k] = {"chiave": k, "tipo": k[0], "tipo_testo": TIPI_GRUPPO[k[0]], "nome": _nome_gruppo(k, r),
                          "anagrafica_id": r.anagrafica_id if k[0] == "persona" else None,
                          "fornitore_id": r.fornitore_id if k[0] == "fornitore" else None,
                          "prima_riga": r.pk, "righe": []}
        g["righe"].append(r)
    fase_di = fasi([g["anagrafica_id"] for g in per.values() if g["anagrafica_id"]])
    out = []
    for g in per.values():
        g["fase"] = fase_di.get(g["anagrafica_id"]) if g["anagrafica_id"] else None
        sistemi = {c: [] for c, _n in SISTEMI}
        controlli_g = []
        for r in g["righe"]:
            if g["fase"]:
                tono, testo = valuta(g["fase"], presente=r.presente, abilitato=r.abilitato, ultimo_accesso=r.ultimo_accesso,
                                     mfa=mfa.get(r.chiave) if r.tipo == r.TIPO_M365 else None,
                                     da_confermare=r.stato in (r.STATO_PROPOSTO, r.STATO_CONFLITTO))
            else:
                tono, testo = _valuta_non_persona(r, g["tipo"])
            for codice, tono_c, dettaglio in stato["per_riga"].get(r.pk, []):
                if codice not in CONTROLLI_SEMAFORO:
                    continue
                controlli_g.append(dettaglio)
                t = TONO_CONTROLLO.get(tono_c, "avviso")
                if PESO[t] > PESO[tono]:
                    tono, testo = t, dettaglio[:1].upper() + dettaglio[1:]
            sistemi.setdefault(r.tipo, []).append({"riga": r, "tono": tono, "testo": testo})
        g["sistemi"] = [{"codice": c, "nome": n, "account": sistemi.get(c, [])} for c, n in SISTEMI]
        toni = [a["tono"] for s in g["sistemi"] for a in s["account"]] or ["spento"]
        g["tono"] = max(toni, key=lambda t: PESO[t])
        g["da_guardare"] = sum(1 for t in toni if t in ("pericolo", "avviso"))
        g["n_account"] = len(g["righe"])
        g["cerca"] = " ".join([g["nome"], *(f"{r.chiave} {r.nome} {r.fornitore or ''}" for r in g["righe"])]).casefold()
        out.append(g)
    out.sort(key=lambda g: (-PESO[g["tono"]], g["nome"].casefold()))
    return out


def filtra(elenco: list[dict], *, filtro: str = "", q: str = "") -> list[dict]:
    q = (q or "").strip().casefold()
    out = []
    for g in elenco:
        if filtro == "guardare" and g["tono"] not in ("pericolo", "avviso"):
            continue
        if filtro in TIPI_GRUPPO and g["tipo"] != filtro:
            continue
        if q and not all(p in g["cerca"] for p in q.split()):
            continue
        out.append(g)
    return out


def conteggi(elenco: list[dict]) -> dict:
    conti = {c: 0 for c, _l in FILTRI}
    for g in elenco:
        conti[""] += 1
        conti[g["tipo"]] = conti.get(g["tipo"], 0) + 1
        if g["tono"] in ("pericolo", "avviso"):
            conti["guardare"] += 1
    return conti


def mfa_m365() -> dict:
    """{upn minuscolo: mfa_registrato} di SOC › Persone, per il semaforo «senza MFA» degli account Microsoft 365."""
    from security.models import UtenteM365

    return {(upn or "").strip().lower(): m for upn, m in UtenteM365.objects.filter(presente=True).values_list("upn", "mfa_registrato") if upn}
