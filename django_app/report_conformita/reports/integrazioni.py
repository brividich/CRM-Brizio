"""Report dai moduli collegati: Suggestion Corner, Schede di sicurezza, RENTRI, incidenti SOC,
Registro accessi e parità di genere.

Le regole (scaduto, da rivedere, notifica in ritardo, deposito oltre soglia) sono quelle dei
moduli di origine, richiamate e non riscritte: i numeri coincidono con le loro pagine.
"""
from __future__ import annotations

import logging
from collections import Counter
from decimal import Decimal

from django.db import DatabaseError
from django.db.models import Prefetch, Q

from ..registry import (
    AREA_IT,
    AREA_PARITA,
    AREA_QUALITA,
    AREA_SICUREZZA,
    EN_9100,
    ISO_9001,
    ISO_27001,
    ISO_45001,
    PDR_125,
    TONE_DANGER,
    TONE_OK,
    TONE_WARN,
    Kpi,
    ReportDef,
    ReportParams,
    ReportResult,
    Tabella,
    c,
    register,
)
from ._common import _as_date, d, days_between, links, pct, short, yes_no

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Suggestion Corner: proposte di miglioramento
# ---------------------------------------------------------------------------


def _suggerimenti(params: ReportParams) -> ReportResult:
    from suggestion_corner.models import SuggestionCorner, SuggestionCornerStorico
    from suggestion_corner.views import _filtri_elenco

    S = SuggestionCorner.Stato
    periodo = (params.date_from, params.date_to)
    filtri = _filtri_elenco(params.today)
    tutte = SuggestionCorner.objects.all()

    chiusura = {}
    for pk, quando in (SuggestionCornerStorico.objects.filter(stato_nuovo=S.CHIUSA)
                       .order_by("timestamp", "id").values_list("segnalazione_id", "timestamp")):
        chiusura[pk] = _as_date(quando)
    chiuse = [(chiusura[pk], dal, esito) for pk, dal, esito in
              tutte.filter(filtri["chiuse"]).values_list("pk", "data_segnalazione", "esito_check")
              if pk in chiusura and params.date_from <= chiusura[pk] <= params.date_to]
    durate = [g for g in (days_between(dal, al) for al, dal, _esito in chiuse) if g is not None]
    con_esito = [esito for _al, _dal, esito in chiuse if esito]
    positivi = con_esito.count(SuggestionCorner.EsitoCheck.POSITIVO)

    do_scaduti = set(tutte.filter(filtri["scaduti_do"]).values_list("pk", flat=True))
    check_scaduti = set(tutte.filter(filtri["scaduti_check"]).values_list("pk", flat=True))
    da_classificare = tutte.filter(filtri["da_gestire"]).count()

    result = ReportResult()
    result.columns = ["N.", "Data", "Destinazione", "Opportunità", "Classificazione", "Stato",
                      "Limite attuazione", "Limite verifica", "Esito verifica", "Chiusura", "Situazione"]
    righe = (tutte.filter(Q(data_segnalazione__range=periodo) | filtri["aperte"])
             .select_related("area_destinazione", "reparto_destinazione").order_by("-data_segnalazione", "-pk"))
    for s in righe:
        if s.pk in do_scaduti or s.pk in check_scaduti:
            situazione, tone = ("Attuazione scaduta" if s.pk in do_scaduti else "Verifica scaduta"), TONE_DANGER
        elif s.stato == S.CHIUSA:
            situazione, tone = "Chiusa", ""
        elif s.stato == S.DA_CLASSIFICARE:
            situazione, tone = "Da classificare", TONE_WARN
        else:
            situazione, tone = "In corso", ""
        destinazione = s.area_destinazione or s.reparto_destinazione
        result.add_row(
            [f"SC#{s.pk}", d(s.data_segnalazione), destinazione.nome if destinazione else "", short(s.opportunity),
             s.get_stato_sms_display(), S(s.stato).label, d(s.data_limite_esecuzione), d(s.data_limite_controllo),
             s.get_esito_check_display() if s.esito_check else "",
             d(chiusura.get(s.pk)) if s.stato == S.CHIUSA else "", situazione],
            tone, source=s)

    scadute = len(do_scaduti | check_scaduti)
    result.kpis = [
        Kpi("Segnalazioni nel periodo", tutte.filter(data_segnalazione__range=periodo).count()),
        Kpi("Segnalazioni aperte", tutte.filter(filtri["aperte"]).count()),
        Kpi("Da classificare", da_classificare, TONE_WARN if da_classificare else TONE_OK),
        Kpi("Fasi scadute", scadute, TONE_DANGER if scadute else TONE_OK, "attuazione o verifica oltre la data limite"),
        Kpi("Chiuse nel periodo", len(chiuse)),
        Kpi("Verifiche con esito positivo", pct(positivi, len(con_esito)), hint="sulle chiuse nel periodo"),
        Kpi("Giorni medi di chiusura", round(sum(durate) / len(durate)) if durate else "n/d"),
    ]
    result.notes = [
        "Righe: tutte le segnalazioni aperte, più quelle inserite nel periodo.",
        "Il nome di chi segnala non è riportato: il dettaglio resta nel Suggestion Corner.",
        "La data di chiusura viene dallo storico del portale: le segnalazioni migrate già chiuse non ce l'hanno "
        "e non entrano in «Chiuse nel periodo».",
    ]
    result.links = links(("Suggestion Corner", "suggestion_corner:home"))
    return result


register(ReportDef(
    slug="suggerimenti",
    title="Suggerimenti e miglioramento continuo",
    area=AREA_QUALITA,
    description="Segnalazioni del Suggestion Corner: classificazione, fasi scadute, esito delle verifiche, tempi.",
    clausole=(c(ISO_9001, "10.3"), c(EN_9100, "10.3"), c(ISO_9001, "7.3"), c(ISO_45001, "5.4"), c(ISO_45001, "10.3")),
    builder=_suggerimenti,
    fonte="Suggestion Corner",
))


# ---------------------------------------------------------------------------
# Sostanze chimiche: schede di sicurezza e presa visione
# ---------------------------------------------------------------------------


def _sostanze(params: ReportParams) -> ReportResult:
    from schede_sicurezza.models import ProdottoChimico, SchedaSicurezza
    from schede_sicurezza.reports import matrice_presa_visione

    result = ReportResult()
    result.columns = ["Prodotto", "Fornitore", "Ubicazione", "Mansioni di rischio", "Versione scheda",
                      "Data di riferimento", "Pittogrammi", "Stato scheda"]
    correnti = SchedaSicurezza.objects.filter(is_corrente=True)
    da_rivedere = set(correnti.filter(SchedaSicurezza.q_da_rivedere()).values_list("pk", flat=True))
    prodotti = list(ProdottoChimico.objects.filter(attivo=True).prefetch_related(
        "mansioni", Prefetch("schede", queryset=correnti.defer("estratto_grezzo"), to_attr="correnti"),
    ).order_by("nome", "pk"))
    conta = Counter()
    for p in prodotti:
        scheda = p.correnti[0] if p.correnti else None
        mansioni = ", ".join(m.nome for m in p.mansioni.all())
        conta["senza_mansioni"] += int(not mansioni)
        if scheda is None:
            stato, tone = "Manca la scheda", TONE_DANGER
            conta["senza_scheda"] += 1
        elif scheda.pk in da_rivedere:
            stato, tone = "Da rivedere (oltre 36 mesi)", TONE_WARN
            conta["da_rivedere"] += 1
        else:
            stato, tone = "In vigore", ""
        pittogrammi = (scheda.pittogrammi if scheda else None) or p.pittogrammi or []
        result.add_row([p.nome, p.fornitore, p.ubicazione, mansioni or "Nessuna", scheda.versione if scheda else "",
                        d(scheda.data_riferimento) if scheda else "", ", ".join(pittogrammi), stato], tone, source=p)

    visione = Tabella("Presa visione per mansione",
                      ["Mansione", "Prodotto", "Versione scheda", "Persone", "Confermate", "Copertura"],
                      empty="Nessuna mansione collegata a un prodotto con la scheda.")
    dovute = confermate = 0
    for gruppo in matrice_presa_visione():
        for r in gruppo.righe:
            dovute += r.totale_dipendenti
            confermate += r.confermati
            visione.add_row([gruppo.mansione_nome, r.prodotto_nome, r.scheda_versione, r.totale_dipendenti, r.confermati,
                             "n/d" if r.percentuale is None else f"{r.percentuale}%"],
                            TONE_WARN if r.confermati < r.totale_dipendenti else "")
    result.tabelle = [visione]
    result.kpis = [
        Kpi("Prodotti chimici in uso", len(prodotti)),
        Kpi("Senza scheda di sicurezza", conta["senza_scheda"], TONE_DANGER if conta["senza_scheda"] else TONE_OK),
        Kpi("Schede da rivedere", conta["da_rivedere"], TONE_WARN if conta["da_rivedere"] else TONE_OK, "oltre 36 mesi"),
        Kpi("Senza mansione di rischio", conta["senza_mansioni"], TONE_WARN if conta["senza_mansioni"] else TONE_OK),
        Kpi("Prese visione confermate", pct(confermate, dovute),
            "" if not dovute else TONE_OK if confermate >= dovute else TONE_WARN,
            f"{confermate} su {dovute}" if dovute else ""),
    ]
    result.notes = [
        "Situazione alla data di oggi, solo prodotti attivi.",
        "I 36 mesi contano dalla revisione del fornitore; senza quella data, dal caricamento della scheda.",
        "Una persona con più mansioni conta una volta per ogni mansione e prodotto.",
    ]
    result.links = links(("Schede di sicurezza", "schede_sicurezza:prodotto_list"),
                         ("Conformità delle schede", "schede_sicurezza:report_compliance"))
    return result


register(ReportDef(
    slug="sostanze-chimiche",
    title="Sostanze chimiche e schede di sicurezza",
    area=AREA_SICUREZZA,
    description="Prodotti in uso, schede mancanti o da rivedere, mansioni esposte e prese visione.",
    clausole=(c(ISO_45001, "8.1.2"), c(ISO_45001, "6.1.2"), c(ISO_45001, "7.3")),
    builder=_sostanze,
    usa_periodo=False,
    fonte="Schede di sicurezza",
))


# ---------------------------------------------------------------------------
# Rifiuti: registro RENTRI
# ---------------------------------------------------------------------------

_TONO_RENTRI = {"danger": TONE_DANGER, "warning": TONE_WARN}
_STATO_DEPOSITO = {"rosso": ("Oltre soglia", TONE_DANGER), "giallo": ("Vicino alla soglia", TONE_WARN),
                   "verde": ("Regolare", "")}


def _rifiuti(params: ReportParams) -> ReportResult:
    from rentri.giacenze import chiave_codice, giacenze_per_cer, soglie_deposito
    from rentri.models import RegistroRifiuti
    from rentri.verifica import verifica_registro

    result = ReportResult(detail_title="Giacenze in deposito")
    attivi = RegistroRifiuti.objects.attivi()
    per_tipo = Counter(attivi.filter(data__range=(params.date_from, params.date_to)).order_by().values_list("tipo", flat=True))
    senza_fir = attivi.filter(tipo__in=["O", "M"], arrivo_fir="").count()
    da_trasmettere = attivi.filter(rentri_si_no=False, salva=True).count()

    soglie = soglie_deposito()
    result.columns = ["Codice EER", "Pericoloso", "Giacenza", "Unità", "Carico più vecchio", "Giorni in deposito", "Stato"]
    oltre = 0
    for g in giacenze_per_cer():
        if not g.aperta:
            continue
        stato, tone = _STATO_DEPOSITO[g.tono(soglie)]
        oltre += int(tone == TONE_DANGER)
        result.add_row([g.codice, yes_no(g.pericoloso), f"{g.giacenza:.3f}".rstrip("0").rstrip(".").replace(".", ","),
                        g.unita or "non dichiarata", d(g.carico_aperto),
                        g.giorni_giacenza if g.giorni_giacenza is not None else "", stato],
                       tone, key=f"eer:{chiave_codice(g.codice)}")

    controlli = Tabella("Controlli del registro", ["Controllo", "Movimenti", "Cosa significa"])
    anomalie = 0
    for sezione in verifica_registro():
        n = len(sezione["righe"])
        tono = _TONO_RENTRI.get(sezione["tone"], "")
        if tono and sezione["key"] != "deposito":  # il deposito oltre soglia ha già la sua tessera
            anomalie += n
        controlli.add_row([sezione["label"], n, sezione["desc"]], tono if n else "")
    result.tabelle = [controlli]
    result.kpis = [
        Kpi("Movimenti nel periodo", sum(per_tipo.values())),
        Kpi("Carichi", per_tipo["C"]),
        Kpi("Scarichi", per_tipo["O"], hint="scarichi originali"),
        Kpi("Codici oltre la soglia di deposito", oltre, TONE_DANGER if oltre else TONE_OK, f"soglia {soglie['giorni_max']} giorni"),
        Kpi("Scarichi senza formulario", senza_fir, TONE_DANGER if senza_fir else TONE_OK),
        Kpi("Da trasmettere al RENTRI", da_trasmettere, TONE_WARN if da_trasmettere else TONE_OK),
        Kpi("Anomalie del registro", anomalie, TONE_WARN if anomalie else TONE_OK, "vedi «Controlli del registro»"),
    ]
    result.notes = [
        "I movimenti sono contati nel periodo; giacenze, formulari e controlli sono la situazione di oggi. Gli annullati non contano.",
        "Le anomalie sommano i controlli da correggere, senza quelli solo informativi e senza il deposito oltre soglia.",
    ]
    result.links = links(("Registro rifiuti", "rentri_elenco"), ("Verifica del registro", "rentri_verifica"),
                         ("Giacenze", "rentri_giacenze"), ("Scadenzario", "rentri_scadenzario"))
    return result


register(ReportDef(
    slug="rifiuti",
    title="Rifiuti e registro RENTRI",
    area=AREA_SICUREZZA,
    description="Movimenti, giacenze e deposito temporaneo, formulari mancanti, controlli di coerenza del registro.",
    clausole=(c(ISO_45001, "6.1.3"), c(ISO_45001, "9.1.2")),
    builder=_rifiuti,
    fonte="Rifiuti (RENTRI)",
))


# ---------------------------------------------------------------------------
# Incidenti informatici
# ---------------------------------------------------------------------------


def _incidenti(params: ReportParams) -> ReportResult:
    from security.models import SecurityIncident
    from security.services.incidents import deadlines

    finiti = (SecurityIncident.STATUS_RESOLVED, SecurityIncident.STATUS_CLOSED)
    incidenti = SecurityIncident.objects.filter(
        Q(detected_at__date__range=(params.date_from, params.date_to)) | ~Q(status__in=finiti)
    ).order_by("-detected_at", "-pk")

    result = ReportResult()
    result.columns = ["Codice", "Rilevato il", "Categoria", "Gravità", "Significativo (NIS2)", "Dati personali",
                      "Notifiche", "Causa individuata", "Lezioni apprese", "Stato", "Giorni"]
    conta = Counter()
    durate = []
    per_categoria: dict[str, Counter] = {}
    for i in incidenti:
        chiuso = i.status in finiti
        scadenze = deadlines(i)
        ritardi = [s for s in scadenze if s["state"] in ("late", "overdue")]
        con_causa = bool(i.root_cause.strip())
        giorni = days_between(i.detected_at, i.resolved_at if chiuso else params.today)
        conta["ritardi"] += len(ritardi)
        conta["aperti"] += int(not chiuso)
        if params.date_from <= _as_date(i.detected_at) <= params.date_to:
            conta["periodo"] += 1
            conta["significativi"] += int(i.is_significant)
            categoria = per_categoria.setdefault(i.get_category_display(), Counter())
            categoria.update(totale=1, aperti=int(not chiuso), significativi=int(i.is_significant))
            if chiuso:
                conta["risolti"] += 1
                conta["con_causa"] += int(con_causa)
                if giorni is not None:
                    durate.append(giorni)
        if not scadenze:
            notifiche = "Non dovute"
        elif ritardi:
            notifiche = f"{len(ritardi)} in ritardo"
        else:
            notifiche = "Nei tempi" if all(s["state"] == "done" for s in scadenze) else "In corso"
        result.add_row([i.code or f"#{i.pk}", d(i.detected_at), i.get_category_display(), i.get_severity_display(),
                        yes_no(i.is_significant), yes_no(i.personal_data_breach), notifiche, yes_no(con_causa),
                        yes_no(bool(i.lessons_learned.strip())), i.get_status_display(),
                        giorni if giorni is not None else ""],
                       TONE_DANGER if ritardi else TONE_WARN if not chiuso else "", source=i)

    categorie = Tabella("Incidenti per categoria", ["Categoria", "Nel periodo", "Ancora aperti", "Significativi"],
                        empty="Nessun incidente nel periodo.")
    for nome, n in sorted(per_categoria.items(), key=lambda kv: (-kv[1]["totale"], kv[0])):
        categorie.add_row([nome, n["totale"], n["aperti"], n["significativi"]])
    result.tabelle = [categorie]
    result.kpis = [
        Kpi("Incidenti nel periodo", conta["periodo"]),
        Kpi("Incidenti aperti", conta["aperti"], TONE_WARN if conta["aperti"] else TONE_OK),
        Kpi("Significativi (NIS2)", conta["significativi"], hint="nel periodo"),
        Kpi("Notifiche di legge in ritardo", conta["ritardi"], TONE_DANGER if conta["ritardi"] else TONE_OK,
            "CSIRT e Garante privacy"),
        Kpi("Risolti con causa individuata", pct(conta["con_causa"], conta["risolti"]),
            "" if not conta["risolti"] else TONE_OK if conta["con_causa"] == conta["risolti"] else TONE_WARN),
        Kpi("Giorni medi di risoluzione", round(sum(durate) / len(durate)) if durate else "n/d"),
    ]
    result.notes = [
        "Righe: incidenti rilevati nel periodo, più quelli ancora aperti.",
        "Termini: pre-notifica 24 ore, notifica 72 ore, relazione finale un mese (incidenti significativi); "
        "Garante privacy 72 ore se ci sono dati personali.",
        "Titolo e descrizione non sono riportati: il dettaglio resta nel registro incidenti del SOC.",
    ]
    result.links = links(("Registro incidenti", "security:incidents"))
    return result


register(ReportDef(
    slug="incidenti-informatici",
    title="Incidenti informatici",
    area=AREA_IT,
    description="Incidenti registrati nel SOC, notifiche di legge, cause individuate e tempi di risoluzione.",
    clausole=(c(ISO_27001, "A.5.24"), c(ISO_27001, "A.5.25"), c(ISO_27001, "A.5.26"), c(ISO_27001, "A.5.27"),
              c(ISO_27001, "A.6.8"), c(ISO_27001, "10.2")),
    builder=_incidenti,
    fonte="Security Center › Incidenti",
))


# ---------------------------------------------------------------------------
# Registro accessi e amministratori di sistema
# ---------------------------------------------------------------------------


def _registro_accessi(params: ReportParams) -> ReportResult:
    result = ReportResult(detail_title="Controlli del registro", columns=["Controllo", "Esito", "Situazione"])
    try:
        _riempi_registro(result, params)
    except DatabaseError:
        # Il registro sta in un database a parte: se non risponde la pagina deve dirlo, non rompersi.
        logger.exception("report conformità: database del registro accessi non leggibile")
        result = ReportResult(detail_title=result.detail_title, columns=result.columns)
        result.kpis = [Kpi("Registro accessi", "Non leggibile", TONE_DANGER, "database del registro non raggiungibile")]
        result.notes = ["Il database del Registro accessi non risponde: riprova più tardi."]
    result.links = links(("Registro accessi", "security:registro_log"),
                         ("Amministratori di sistema", "security:registro_log_ads"),
                         ("Verifica annuale", "security:registro_log_verifica"))
    return result


def _riempi_registro(result: ReportResult, params: ReportParams) -> None:
    from registro_log.models import ProvaRipristino, VerificaAnnuale
    from registro_log.stato import fatti, semaforo

    f = fatti()
    stato = semaforo(f)
    for controllo in stato["controlli"]:
        esito, tone = {True: ("A posto", ""), False: ("Da sistemare", TONE_DANGER)}.get(controllo["ok"], ("Non valutabile", ""))
        result.add_row([controllo["titolo"], esito, controllo["nota"]], tone, key=f"registro:{controllo['codice']}")

    ads = Tabella("Amministratori di sistema",
                  ["Nome", "Tipo", "Ambito", "Nominato il", "Nomina allegata", "Prossima revisione"],
                  empty="Nessun amministratore nominato.")
    for a in f["ads"]:
        scaduta = bool(a.prossima_revisione and a.prossima_revisione < params.today)
        ads.add_row([a.nome, a.get_tipo_display(), short(a.ambito), d(a.nominato_il), yes_no(bool(a.documento_nomina)),
                     d(a.prossima_revisione)], TONE_WARN if scaduta or not a.documento_nomina else "")
    verifiche = Tabella("Verifiche annuali (ultime 5)", ["Anno", "Eseguita il", "Eseguita da", "Esito", "Rilievi"],
                        empty="Nessuna verifica annuale registrata.")
    for v in VerificaAnnuale.objects.all()[:5]:
        verifiche.add_row([v.anno, d(v.eseguita_il), v.eseguita_da, v.get_esito_display(), short(v.rilievi)],
                          {"non_conforme": TONE_DANGER, "rilievi": TONE_WARN}.get(v.esito, ""))
    prove = list(ProvaRipristino.objects.filter(eseguita_il__range=(params.date_from, params.date_to)))
    ripristini = Tabella("Prove di ripristino nel periodo", ["Eseguita il", "Cosa", "Esito", "Nota"],
                         empty="Nessuna prova di ripristino nel periodo.")
    for p in prove:
        ripristini.add_row([d(p.eseguita_il), p.get_cosa_display(), p.get_esito_display(), short(p.nota)],
                           {"ko": TONE_DANGER, "parziale": TONE_WARN}.get(p.esito, ""))
    result.tabelle = [ads, verifiche, ripristini]

    senza_nomina = len(f["senza_nomina"])
    revisioni = len(f["ads_revisione_scaduta"])
    result.kpis = [
        Kpi("Controlli a posto", f"{stato['a_posto']} su {stato['totale']}",
            TONE_DANGER if stato["da_sistemare"] else TONE_OK if stato["a_posto"] else ""),
        Kpi("Fonti che rispondono", f"{f['fonti_ok']} su {f['fonti']}",
            TONE_OK if f["fonti"] and f["fonti_ok"] >= f["fonti"] else TONE_WARN),
        Kpi("Giorni con archivio alterato", f["non_integri"], TONE_DANGER if f["non_integri"] else TONE_OK),
        Kpi("Interruzioni da giustificare", f["da_giustificare"], TONE_WARN if f["da_giustificare"] else TONE_OK, "ultimi 12 mesi"),
        Kpi("Amministratori nominati", len(f["ads"]), "" if f["ads"] else TONE_WARN),
        Kpi("Account privilegiati senza nomina", senza_nomina, TONE_DANGER if senza_nomina else TONE_OK),
        Kpi("Revisioni delle nomine scadute", revisioni, TONE_WARN if revisioni else TONE_OK),
        Kpi("Prove di ripristino", len(prove), TONE_OK if prove else TONE_WARN, "nel periodo"),
    ]
    result.notes = [
        "I controlli sono quelli di «Il registro è a norma?» del Registro accessi, alla data di oggi.",
        "Nessun accesso di singole persone è riportato qui: si consulta solo dal Registro accessi, con i suoi permessi.",
    ]


register(ReportDef(
    slug="registro-accessi",
    title="Registro accessi e amministratori di sistema",
    area=AREA_IT,
    description="Raccolta e integrità dei log, nomine e verifica annuale degli amministratori, prove di ripristino.",
    clausole=(c(ISO_27001, "A.8.15"), c(ISO_27001, "A.8.2"), c(ISO_27001, "A.5.28"), c(ISO_27001, "9.1")),
    builder=_registro_accessi,
    fonte="Security Center › Registro accessi",
))


# ---------------------------------------------------------------------------
# Parità di genere (UNI/PdR 125): solo numeri aggregati
# ---------------------------------------------------------------------------

SOGLIA_ANONIMATO = 3
_POCHI = f"<{SOGLIA_ANONIMATO}"
_NASCOSTO = "nascosto"


def _anonimizza(riga: dict) -> dict:
    """Con un conteggio nascosto, totale e percentuale permetterebbero di ricavarlo: si nascondono anche loro."""
    if any(riga.get(k) == _POCHI for k in ("donne", "uomini", "nd")):
        return {**riga, "totale": _NASCOSTO, "pct_donne": _NASCOSTO}
    return riga


def _anonimizza_kpi(kpi: Kpi) -> Kpi:
    """Le tessere portano «n su totale» nella nota: stessa soglia delle righe, da entrambi i lati."""
    parti = (kpi.hint or "").split()
    if len(parti) >= 3 and parti[1] == "su" and parti[0].isdigit() and parti[2].isdigit():
        n, totale = int(parti[0]), int(parti[2])
        if 0 < n < SOGLIA_ANONIMATO or 0 < totale - n < SOGLIA_ANONIMATO:
            return Kpi(kpi.label, _NASCOSTO, hint="gruppo troppo piccolo")
    return kpi


def _testo(valore):
    if isinstance(valore, Decimal):
        return str(round(valore, 1)).replace(".", ",")
    return "" if valore is None else valore


def _parita(params: ReportParams) -> ReportResult:
    from anagrafica.reportistica.dati import Contesto, Perimetro
    from anagrafica.reportistica.sezioni import _parita_genere

    ctx = Contesto(date_from=params.date_from, date_to=params.date_to, perimetro=Perimetro(), today=params.today)
    dati = _parita_genere(ctx, {"soglia_anonimato": SOGLIA_ANONIMATO, "dimensioni": ("contratto", "livello", "reparto"),
                                "aree": ("governance", "processi_hr", "crescita")})
    result = ReportResult(kpis=[_anonimizza_kpi(k) for k in dati.kpis])
    result.columns = ["Area PdR 125", "Indicatore", "Donne", "Uomini", "Non registrato", "Totale", "% donne"]
    for riga in map(_anonimizza, dati.righe):
        result.add_row([_testo(riga.get(k)) for k in ("area", "indicatore", "donne", "uomini", "nd", "totale", "pct_donne")],
                       key=f"pdr:{riga['area']}:{riga['indicatore']}")
    result.notes = [
        f"Solo numeri aggregati, mai nomi. I conteggi da 1 a {SOGLIA_ANONIMATO - 1} appaiono come «{_POCHI}» "
        "e nascondono anche totale e percentuale della riga.",
        "Equità retributiva e tutela della genitorialità non sono calcolate dal portale.",
        "Responsabili = capi reparto e responsabili di area del catalogo di Anagrafica.",
    ]
    return result


register(ReportDef(
    slug="parita-genere",
    title="Indicatori di parità di genere",
    area=AREA_PARITA,
    description="Organico, responsabili, assunzioni, cessazioni e formazione per genere, senza nominativi.",
    clausole=(c(PDR_125, "5.3"), c(PDR_125, "5.4"), c(PDR_125, "5.5")),
    builder=_parita,
    fonte="Anagrafica",
))
