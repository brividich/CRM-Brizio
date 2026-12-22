"""Explicit provenance of report columns and links to the existing source editors."""
from django.urls import NoReverseMatch, reverse

# In column order. Kept explicit: no introspection of private model fields or arbitrary URLs.
COLUMN_SOURCES = {
    "inventario-it": ["Asset: tag inventario", "Asset: nome", "Asset: tipo dispositivo", "Asset: marca + modello", "Asset: numero di serie", "Asset: reparto assegnazione, altrimenti reparto", "Asset: assegnatario", "Asset: stato"],
    "licenze-software": ["Licenza: prodotto + edizione", "Licenza: fornitore", "Licenza: categoria", "Licenza: assegnatario, altrimenti reparto", "Licenza: posti usati / totali", "Licenza: data rinnovo", "Licenza: scadenza", "Licenza: rinnovo automatico", "Calcolato da scadenza (o rinnovo) e posti utilizzati"],
    "revisione-accessi": ["Utente portale: username", "Utente portale: nome completo", "Profilo: ruolo legacy", "Utente: superuser o staff", "Utente: ultimo login", "Configurazione 2FA: attiva e confermata", "ACL: conteggio dinieghi aperti per utente legacy", "Calcolato da cessazione, ultimo login, privilegi e 2FA"],
    "sicurezza-it": ["Security Center: CVE acquisita", "Vulnerabilita: prodotto", "Vulnerabilita: gravita", "Vulnerabilita: CVSS", "Vulnerabilita: dispositivi esposti", "Vulnerabilita: prima rilevazione", "Giorni dalla prima rilevazione a oggi", "Vulnerabilita: stato"],
    "backup-integrita": ["Esecuzione backup: inizio", "Esecuzione: tipo", "Esecuzione: database", "Esecuzione: esito", "Calcolata da inizio e fine", "Esecuzione: byte scritti", "Esecuzione: esito della verifica", "Esecuzione: set di backup", "Esecuzione: errore o avviso (primi 300 caratteri)"],
    "dichiarazione-applicabilita": ["Controllo ISO 27001: codice", "Controllo: titolo", "Voce SoA approvata: livello", "Voce SoA: azione", "Voce SoA: responsabile", "Voce SoA: scadenza", "Calcolato da azione aperta e scadenza"],
    "registro-nc-ofi": ["Registro OFI: numero", "Registro OFI: tipo", "ISO 9001 + norme selezionate nella voce", "Registro OFI: riferimento norma", "Registro OFI: processo", "Registro OFI: opportunita (testo abbreviato)", "Registro OFI: priorita", "Registro OFI: fase", "Registro OFI: apertura", "Registro OFI: chiusura richiesta", "Registro OFI: chiusura effettiva", "Giorni da apertura a chiusura oppure oggi", "Owner processo, altrimenti proprietario"],
    "albo-fornitori": ["Fornitore: ragione sociale", "Fornitore: categoria", "Ultima valutazione: data", "Ultima valutazione: qualita", "Ultima valutazione: puntualita", "Ultima valutazione: comunicazione", "Media dei tre voti, un decimale", "Numero valutazioni nel periodo", "Numero documenti di tipo certificazione", "Calcolato da media e anzianita della valutazione"],
    "verifiche-periodiche": ["Verifica periodica: nome", "Verifica: fornitore associato", "Verifica: frequenza in mesi", "Verifica: ultima data", "Verifica: prossima data", "Asset collegati: primi 6 tag o nomi", "Calcolato da prossima data e preavviso 30 giorni"],
    "presa-visione": ["Documento: codice", "Documento: titolo", "Revisione corrente: codice", "Data efficacia, altrimenti data revisione", "Assegnazioni non annullate", "Assegnazioni confermate", "Confermate / assegnate", "Assegnazioni oltre scadenza o con stato in ritardo"],
    "manutenzione": ["Categoria asset, altrimenti Senza categoria", "Occorrenze non annullate con scadenza nel periodo", "Occorrenze completate", "Completate entro la scadenza", "Non completate e scadenza passata", "Nei tempi / (eseguite + scadute)", "Minuti fermo delle completate / 60"],
    "audit-interni": ["Audit: numero", "Audit: data inizio", "Audit: tipo", "Audit: processi (testo abbreviato)", "Audit: norme", "Lead auditor: nome", "Audit: stato", "Checklist: conteggio OFI", "Checklist: conteggio NC", "Rapporto: data valutazione RDD"],
    "certificazioni-audit-esterni": ["Audit esterno: data inizio", "Audit esterno: tipo", "Audit esterno: ente", "Audit esterno: norme verificate", "Audit esterno: stato", "Audit esterno: esito", "Registro OFI: voci originate dall'audit", "Registro OFI: voci di tipo NC", "Registro OFI: voci NC non chiuse"],
    "competenze": ["Anagrafica legacy: nominativo", "Anagrafica legacy: reparto", "Scadenzario formazione oppure qualifica", "Corso oppure tipo qualifica", "Requisito formazione o qualifica: scadenza", "Stato formazione oppure calcolato da scadenza qualifica"],
    "processi-speciali": ["Processo qualificato: nome", "Processo: regime", "Processo: cliente", "Processo: scadenza o validita illimitata", "Anagrafica dipendente o nominativo esterno", "Abilitazione: ruoli attivi", "Prima scadenza certificazioni individuali attive", "Calcolato da cessazione, certificazione e scadenza processo"],
    "efficacia-formazione": ["Anagrafica legacy: nominativo", "Anagrafica legacy: reparto", "Record formativo: titolo snapshot o corso", "Record: data completamento", "Efficacia: attesa dal", "Efficacia: valutata il", "Efficacia: esito o Da valutare", "Efficacia: azione (testo abbreviato)"],
    "eventi-sicurezza": ["Segnalazione: data", "Segnalazione: tipo scheda", "Segnalazione: tipo evento", "Segnalazione: reparto", "Segnalazione: causa (testo abbreviato)", "Presenza del primo perche nell'analisi", "Misure tecniche (testo abbreviato) oppure No", "Segnalazione: approvazione RLS", "Data chiusura RSPP oppure Aperta", "Giorni da segnalazione a chiusura"],
    "dpi": ["Richiesta DPI: numero", "Richiesta: nome richiedente", "Richiesta: reparto", "Richiesta: categoria", "Richiesta: tipo DPI", "Consegna: data", "Consegna: firma ricevuta", "Consegna: scadenza stimata", "Calcolato da scadenza e firma"],
    "scadenziario-legale": ["Ambito monitorato", "Riferimento associato all'ambito", "Conteggio scadute o mancanti nel modulo sorgente", "Conteggio scadenze entro 30 giorni", "Conteggio elementi monitorati", "(Totale - scadute) / totale"],
    "suggerimenti": ["Suggestion Corner: numero", "Segnalazione: data", "Segnalazione: area, altrimenti reparto di destinazione", "Segnalazione: opportunita (testo abbreviato)", "Segnalazione: classificazione SMS", "Segnalazione: stato", "Plan: data limite di esecuzione", "Plan: data limite di controllo", "Check: esito", "Storico: passaggio a Chiusa", "Calcolato con i filtri del Suggestion Corner"],
    "sostanze-chimiche": ["Prodotto: nome", "Prodotto: fornitore", "Prodotto: ubicazione", "Prodotto: mansioni di rischio", "Scheda corrente: versione", "Scheda: revisione del fornitore, altrimenti caricamento", "Scheda corrente, altrimenti prodotto: pittogrammi", "Calcolato: scheda corrente e 36 mesi dalla data di riferimento"],
    "rifiuti": ["Movimenti: codice EER", "Movimenti: asterisco o classi di pericolo", "Calcolata: carichi meno scarichi", "Movimenti: unita", "Carico piu vecchio con residuo", "Giorni dal carico piu vecchio a oggi", "Calcolato dalle soglie del deposito temporaneo"],
    "incidenti-informatici": ["Incidente: codice", "Incidente: momento in cui se ne e venuti a conoscenza", "Incidente: categoria", "Incidente: gravita", "Incidente: valutazione di significativita", "Incidente: dati personali coinvolti", "Calcolato dai termini NIS2 e GDPR", "Incidente: causa radice compilata", "Incidente: lezioni apprese compilate", "Incidente: stato", "Giorni fino alla risoluzione oppure a oggi"],
    "registro-accessi": ["Registro accessi: controllo", "Registro accessi: esito del controllo", "Registro accessi: spiegazione"],
    "parita-genere": ["Area di valutazione", "Anagrafica: indicatore", "Conteggio aggregato", "Conteggio aggregato", "Conteggio aggregato: genere non registrato", "Somma, nascosta sotto la soglia di anonimato", "Donne / totale, nascosta sotto la soglia di anonimato"],
}


def record_links(obj):
    model = obj._meta.label_lower
    routes = {
        "sistema_gestione.auditesterno": ("sistema_gestione:esterni_audit", [obj.pk]),
        "assets.asset": ("assets:asset_edit", [obj.pk]),
        "assets.softwarelicense": ("assets:software_license_list", []),
        "assets.periodicverification": ("assets:periodic_verifications", []),
        "assets.periodicchecktype": ("assets:periodic_check_type_detail", [obj.pk]),
        "anagrafica.fornitore": ("fornitori:fornitore_detail", [obj.pk]),
        "gestione_specifiche.registroofi": ("registro_ofi:dettaglio", [obj.pk]),
        "sistema_gestione.audit": ("sistema_gestione:audit_dettaglio", [obj.pk]),
        "suggestion_corner.suggestioncorner": ("suggestion_corner:dettaglio", [obj.pk]),
        "schede_sicurezza.prodottochimico": ("schede_sicurezza:prodotto_detail", [obj.pk]),
        "security.securityincident": ("security:incident_detail", [obj.pk]),
    }
    route = routes.get(model)
    if model == "procedure_refresh.procedurerevision":
        route = ("procedure_refresh:revision_edit", [obj.document_id, obj.pk])
    elif model in {"anagrafica.trainingdeadline", "anagrafica.dipendentequalifica", "anagrafica.trainingefficacia"}:
        route = ("anagrafica:dipendente_detail", [obj.legacy_anagrafica_id])
    elif model == "anagrafica.processoqualificato":
        route = ("anagrafica:mpq_processo_detail", [obj.pk])
    elif model == "anagrafica.abilitazioneprocesso":
        route = ("anagrafica:mpq_processo_detail", [obj.processo_id])
    elif model == "assets.maintenanceoccurrence":
        route = ("assets:maintenance_plan_detail", [obj.plan_id])
    elif model == "dpi.consegnadpi":
        route = ("dpi:gestione_detail", [obj.richiesta_id])
    if model == "sistema_gestione.soavoce":
        route = ("sistema_gestione:soa_revisione", [obj.revisione.numero])
    if not route:
        return []
    try:
        url = reverse(route[0], args=route[1])
        if model in {"assets.softwarelicense", "assets.periodicverification"}:
            url += f"?edit={obj.pk}"
        return [("Apri sorgente", url)]
    except NoReverseMatch:
        return []


def allowed_links(request, items):
    from core.middleware import acl_allows_path

    allowed = []
    for label, url in items:
        try:
            if acl_allows_path(url.split("?", 1)[0], django_user=request.user,
                               legacy_user=getattr(request, "legacy_user", None), request=request):
                allowed.append((label, url))
        except Exception:
            continue
    return allowed
