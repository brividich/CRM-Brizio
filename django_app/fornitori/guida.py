"""Guida in-app del modulo Fornitori (pulsante «? Guida», ``/fornitori/guida/``).

Etichette e soglie prese dal codice: ``fornitori/requisiti.py`` (requisiti, 30 giorni
di preavviso, ditte attese entro 30 giorni), ``fornitori/tasks.py`` (avviso ogni 10 minuti e
ogni mattina feriale a RSPP/ASPP, solo notifica), ``fornitori/ingressi.py`` (da collegare, 30 giorni).
"""
from __future__ import annotations

TITOLO = "Fornitori"
SOTTOTITOLO = ("Anagrafica fornitori, documenti con scadenza, requisiti di sicurezza per chi lavora in sede, "
               "accessi esterni dal GuestPortal e tutto ciò che gli altri moduli sanno della ditta.")

SEZIONI = [
    {
        "id": "cosa",
        "titolo": "A cosa serve",
        "blocchi": [
            ("p", "Raccoglie i fornitori con contatti, ordini, valutazioni, asset in carico e documenti. Per le ditte "
                  "che lavorano nei nostri locali controlla i documenti di sicurezza e li confronta con chi entra "
                  "dal GuestPortal."),
            ("def", [
                ("Elenco fornitori", "ricerca per nome, P.IVA o città; nella colonna «Stato» anche lo stato dei "
                                     "documenti di sicurezza."),
                ("Scheda fornitore", "dati, ordini, documenti, valutazioni, asset, il riquadro «Requisiti per "
                                     "lavorare in sede» e le schede «Manutenzione», «Copie MFC», «Scadenze», "
                                     "«Tecnici» e «Riepilogo annuale»."),
                ("+ Crea fornitore", "in «Accessi esterni», accanto a un'azienda che non è tra i fornitori: crea il "
                                     "fornitore con il nome scritto nel GuestPortal e ci registra la persona tra i "
                                     "tecnici. Gli altri dati si completano dopo con «Modifica»; il tecnico non "
                                     "riceve nessun accesso al portale."),
                ("Accessi esterni", "chi è entrato dal GuestPortal adesso e nei giorni scorsi, con la ditta "
                                    "collegata alla scheda fornitore."),
            ]),
        ],
    },
    {
        "id": "scheda-collegamenti",
        "titolo": "Manutenzione, copie, scadenze, tecnici e riepilogo della ditta",
        "blocchi": [
            ("p", "«Riepilogo annuale» mette insieme un anno con la ditta: interventi chiusi e costo, ordinarie eseguite e in "
                  "ritardo, ticket delegati, verifiche, ingressi e ore in azienda, ordini, fatture copie e medie delle "
                  "valutazioni. Scegli l'anno dal menu (gli ultimi 5). Si guarda solo nel portale, non si esporta, e non "
                  "dà giudizi: la valutazione resta nella scheda «Valutazioni»."),
            ("p", "Nella scheda del fornitore queste schede raccolgono ciò che esiste già negli altri moduli. Sono "
                  "tutte facoltative: non c'è niente da compilare e una scheda vuota lo dice senza errori."),
            ("def", [
                ("Manutenzione", "interventi aperti e chiusi, ticket delegati alla ditta, contratti di "
                                 "assistenza, verifiche impianti, ricambi e rinnovi di licenze. «Interventi chiusi 12 mesi» "
                                 "e «Costo interventi 12 mesi» sono gli stessi numeri di «Scheda manutenzione completa»; "
                                 "la nota sotto dice su quanti interventi il costo è compilato."),
                ("Copie MFC", "macchine e fatture delle copie, con l'esito della Riconciliazione degli ultimi 8 "
                              "trimestri fatturati e i trimestri con letture ma senza fattura della ditta. Gli "
                              "importi in euro non ci sono: il modulo Contatori non li registra."),
                ("Scadenze", "documenti, contratti, verifiche periodiche e attività dello Scadenzario della ditta, "
                             "in ordine di data. «In scadenza» = entro 30 giorni."),
                ("Manutenzione", "tra le altre cose, anche le manutenzioni ordinarie aperte affidate alla ditta, con gli "
                                 "ingressi collegati a ciascuna."),
                ("Tecnici", "il registro dei tecnici della ditta con qualifica, contatti e attestati. Chi ha il permesso "
                            "di «Accessi esterni» vede anche ingressi, ore in azienda, ultimo ingresso, chi è dentro "
                            "ora e gli ingressi degli ultimi 90 giorni."),
            ]),
            ("p", "La scheda «Copie MFC» compare da sola se il fornitore ha lo stesso nome di quello usato in Contatori "
                  "(BASE SPA, Copylab). Altrimenti, nel riquadro «Multifunzioni» a destra, apri «Fattura le copie delle "
                  "multifunzioni?», scegli il fornitore e premi «Collega»; «Togli» annulla il collegamento."),
            ("p", "Un tecnico si registra da solo quando entra dal GuestPortal per una ditta riconosciuta (controllo ogni "
                  "10 minuti) o quando un suo ingresso viene collegato a un intervento. Puoi aggiungerlo con «+ Nuovo "
                  "tecnico» o con «Registra» / «Registra tutti» in «Entrati ma non ancora registrati». Da «Modifica» "
                  "compili qualifica, contatti e «Attestati validi fino al» (facoltativi): la data compare in «Scadenze» "
                  "e nello Scadenzario."),
            ("nota", "Il registro resta nell'HUB anche dopo la pulizia GDPR del GuestPortal: chi non lavora più per la ditta "
                     "si disattiva da «Modifica», oppure si cancella con «Elimina dal registro». Ingressi e ore invece si "
                     "leggono dal GuestPortal a ogni apertura, senza copie. Se non risponde la scheda lo dice e il resto "
                     "della pagina funziona."),
        ],
    },
    {
        "id": "chiosco",
        "titolo": "Chiosco della reception",
        "blocchi": [
            ("p", "Il pulsante «Chiosco» in Accessi esterni apre /chiosco/: il visitatore registra ingresso e uscita senza login, "
                  "e le visite compaiono qui come sempre. Si apre solo dalle postazioni abilitate dall'amministratore. "
                  "Una domanda alla volta: cognome e nome (dalla terza lettera il totem suggerisce cognomi e nomi già presenti); se qualcuno con quel nome è già venuto compare solo la sua azienda da confermare "
                  "(più righe se ci sono omonimi) e referente e motivo dell'ultima volta sono già scelti; poi l'informativa da spuntare. "
                  "«Sono già stato qui» (il cerchio verde accanto a «Tocca per entrare», e anche in «Come ti chiami?») è per i tecnici delle ditte accreditate: si tocca la ditta, poi il proprio nome (cognome e iniziale), "
                  "e si entra senza referente né motivo; ditte e tecnici sono in ordine di ingressi, i più frequenti in alto. L'avviso va all'email della ditta "
                  "(Configurazione → Ditte accreditate) o, se manca, a quella di Configurazione → Impostazioni → «Chiosco «Sono già stato qui»: chi avvisare». "
                  "Dopo 2 minuti senza tocchi il totem torna all'inizio; dopo 3 lo schermo diventa nero con l'ora che cambia posto ogni 20 secondi, per non rovinarlo: un tocco o il lettore di badge lo riaccende (quel tocco non preme nessun pulsante). "
                  "«Esco» mostra i numeri dei cartellini in uso: basta toccare il proprio. Il referente si cerca scrivendo il nome. Il pannello «Reception» (menu di Fornitori) ha quattro voci: Oggi (chi è dentro, gli attesi, "
                  "«+ Registra ingresso», «Importa elenco» per i gruppi da Excel che entrano ed escono con il capogruppo, «Uscita di tutti» per chi è venuto con un invito per più persone), "
                  "Inviti (codici e richieste; «+ Aggiungi una persona» nel modulo d'invito: un codice a testa e al chiosco chi arriva per primo conferma anche gli altri con «Sei insieme a…?»; all'uscita «Escono con te»), Storico "
                  "(nella scheda della visita gli allegati) e Configurazione."),
            ("p", "Avvisi della reception: chi ha chiesto una visita rimasta senza risposta riceve una mail quando la richiesta viene tolta (7 giorni dopo il giorno chiesto); "
                  "se un invito viene cancellato prima della visita l'ospite riceve la mail «Visita annullata»; se la reception decide al posto del referente, il referente lo sa in campanella e per mail."),
            ("p", "Ogni dipendente può annunciare un ospite da «Annuncia una visita» nella barra in alto: l'ospite riceve codice e QR; "
                  "«+ Aggiungi una persona» annuncia più persone insieme (un codice a testa, al chiosco chi arriva per primo conferma anche gli altri); con «Prenota una sala» si prenota anche una sala riunioni (le stesse del KICK-OFF) dal proprio calendario Outlook. "
                  "Gli esterni possono chiedere un appuntamento dal modulo pubblico /richiesta-visita/: dopo la conferma dell'email la richiesta "
                  "arriva alla persona indicata («Richieste per te») e in Reception → Inviti → «Richieste», dove si accetta o si rifiuta."),
            ("p", "Nella stessa pagina «Le tue visite» elenca i tuoi ospiti attesi, presenti e passati negli ultimi 30 giorni. "
                  "Accanto alla sala delle visite attese c'è lo stato della prenotazione in Outlook: «Sala confermata», «In attesa della risposta della sala», «Sala rifiutata: è già occupata», «Prenotazione cancellata in Outlook: la sala è libera» o «Solo nel portale». «Verifica sala» lo chiede subito a Outlook; comunque il portale lo rilegge ogni 2 ore (dalle 7 alle 19, lunedì-venerdì) e, se la sala è stata rifiutata o cancellata, ti manda una mail una volta sola. Sui tuoi ospiti attesi «Cambia o annulla» apre una finestra: «Cambia giorno» (con «Dalle» e «Alle») rimanda la mail con lo stesso codice e a te l'invito in calendario aggiornato; la sala si riprenota per il nuovo giorno se è libera, altrimenti un avviso dice di sceglierne un'altra. «Annulla la visita» manda all'ospite la mail «Visita annullata» e il codice non vale più. Con un invito per più persone «Vale anche per …» (spuntato) cambia o annulla tutto il gruppo; senza spunta vale solo per quell'ospite, che esce dal gruppo. Sulle visite passate «Invita di nuovo» riapre il modulo con le stesse persone (anche gli altri del gruppo) e lo stesso motivo: scegli solo il nuovo giorno. Per gli inviti di gruppo «Arrivati 2 di 4» dice quanti sono già entrati. "
                  "Per le visite di lavoro (motivi accesi in Reception → Configurazione → Impostazioni → «Motivi di visita collegabili a ticket e interventi», "
                  "e le ditte accreditate) «Collega» lega la visita a un ticket IT, a un ticket manutenzione o a un intervento: scegli dall'elenco "
                  "o scrivi il numero (MAN-2026-0012, IT-2026-0003, 342). Il collegamento compare nel riquadro «Presenze in azienda» del ticket o intervento "
                  "e conta nelle ore in azienda; «×» lo toglie. Annunciando un ospite con un motivo di lavoro puoi scegliere subito il ticket o l'intervento: "
                  "si collega quando l'ospite entra con il codice."),
        ],
    },
    {
        "id": "requisiti",
        "titolo": "Requisiti per lavorare in sede",
        "blocchi": [
            ("p", "Nella scheda del fornitore spunta «Lavora nei nostri locali» (Modifica) per le ditte che fanno "
                  "appalti, manutenzioni o servizi in azienda. Per loro servono i documenti dell'art. 26 del "
                  "D.Lgs. 81/2008."),
            ("def", [
                ("Visura camerale", "obbligatoria."),
                ("Idoneità tecnico-professionale", "obbligatoria (autocertificazione)."),
                ("DURC", "obbligatorio; vale 120 giorni."),
                ("DUVRI", "obbligatorio; di solito vale fino alla fine del contratto."),
                ("Polizza RCT/RCO", "consigliata: se manca non rende la ditta «non in regola»."),
            ]),
            ("passi", [
                "Apri la scheda «Documenti» del fornitore e premi «+ Carica documento».",
                "Scegli il tipo (es. «DURC»), indica la scadenza e carica il file.",
                "Quando rinnovi un documento caricane uno nuovo dello stesso tipo: vale quello con la scadenza più "
                "lontana, il vecchio può restare come storico.",
            ]),
            ("def", [
                ("Documenti in regola", "tutti gli obbligatori caricati e validi."),
                ("Documenti in scadenza", "un obbligatorio scade entro 30 giorni."),
                ("Documenti non in regola", "un obbligatorio manca o è scaduto."),
            ]),
            ("nota", "Un documento senza scadenza vale finché non ne carichi uno nuovo. Le scadenze compaiono anche "
                     "nello Scadenzario, alla voce «Fornitori (documenti di sicurezza)»."),
        ],
    },
    {
        "id": "ingressi",
        "titolo": "Ingressi delle ditte non in regola",
        "blocchi": [
            ("p", "Quando una persona entra dal GuestPortal, la sua azienda viene collegata alla scheda fornitore "
                  "(abbinamento ditta in «Ditte GuestPortal», altrimenti stessa ragione sociale). Se la ditta lavora "
                  "in sede e i documenti non sono in regola:"),
            ("ul", [
                "in «Accessi esterni» e nella lista «Presenti in azienda» accanto alla ditta compare l'avviso "
                "rosso con cosa manca (es. «DURC scaduto il …»);",
                "ogni 10 minuti il portale manda una notifica (mai una mail) a chi ricopre oggi i ruoli RSPP o ASPP "
                "nell'organigramma, una sola volta per ingresso, con il link alla scheda del fornitore.",
            ]),
            ("p", "Prima che la ditta entri: se ha una manutenzione aperta entro 30 giorni (anche in ritardo), un intervento o "
                  "un ticket delegato aperti e a quella data i documenti non saranno in regola, ogni mattina dal lunedì "
                  "al venerdì RSPP e ASPP ricevono una notifica. Per la stessa ditta si ripete solo se i problemi cambiano "
                  "o dopo 14 giorni. Lo stesso elenco è in «Ditte attese con i documenti non in regola», nella pagina "
                  "iniziale di Fornitori."),
            ("nota", "Gli avvisi non bloccano l'ingresso: decide chi è in portineria con l'RSPP."),
        ],
    },
    {
        "id": "accessi-it",
        "titolo": "Accessi IT della ditta",
        "blocchi": [
            ("p", "Scheda «Accessi IT» (solo per chi vede il Security Center): gli account della ditta in Active Directory, "
                  "Microsoft 365, VPN, portale e badge dal Registro identità del SOC, il contratto (valido, scaduto o nessuno), "
                  "gli accessi VPN degli ultimi 30 giorni e il software di cui la ditta applica gli aggiornamenti, con le CVE aperte."),
            ("p", "In cima «Controllo degli accessi IT» con il semaforo (Tutto a posto, Da guardare, Da sistemare) e cosa fare: "
                  "domini mancanti, di posta pubblica, doppi su un'altra ditta o senza account; account da confermare o con più "
                  "titolari; account attivi senza contratto valido o contratto entro 30 giorni; alert aperti; VPN ferme da 30 "
                  "giorni; Registro identità non letto da più di 2 giorni."),
            ("def", [
                ("Domini email", "in «Modifica»: gli account con quel dominio diventano della ditta alla lettura delle 05:50."),
                ("Alert", "account usato a contratto scaduto, senza contratto o con la ditta disattivata."),
                ("Chi applica gli aggiornamenti", "si sceglie nel dettaglio del programma, in Asset › Catalogo software."),
                ("Ditta che se ne occupa", "nuovo campo della scadenza di un asset: la scadenza compare nella scheda Scadenze."),
                ("Ditta esterna coinvolta", "nuovo campo della rilevazione incidenti: l'evento compare nel Riepilogo annuale."),
            ]),
        ],
    },
    {
        "id": "permessi",
        "titolo": "Chi vede cosa",
        "blocchi": [
            ("def", [
                ("Fornitori e scheda", "chi ha il modulo Fornitori."),
                ("Manutenzione, Copie MFC", "chi apre anche le manutenzioni delle ditte in Asset, o le fatture in "
                                            "Contatori; i ticket sono quelli che la persona può gestire."),
                ("Collegare un ingresso a manutenzione o scadenza", "manutenzione ordinaria: chi la può registrare; "
                                                                    "scadenza dell'asset: chi apre la modifica della scadenza; "
                                                                    "attività dello Scadenzario: chi gestisce la categoria; "
                                                                    "verifica impianto: chi registra le verifiche periodiche."),
                ("Tecnici", "il registro con la scheda del fornitore; ingressi e ore con il permesso di «Accessi "
                            "esterni»; aggiungere, modificare ed eliminare con il permesso di modifica del fornitore."),
                ("Accessi esterni", "chi ha il permesso del portale esterno (in produzione amministratori)."),
                ("Notifica ingressi non in regola", "chi ricopre i ruoli indicati nella chiave "
                                                     "«fornitori_requisiti_ruoli» (predefinito «RSPP,ASPP»)."),
            ]),
        ],
    },
    {
        "id": "problemi",
        "titolo": "Problemi frequenti",
        "blocchi": [
            ("def", [
                ("La ditta entrata non risulta collegata", "il nome nel GuestPortal è diverso dalla ragione sociale: "
                                                           "abbinala in «Ditte GuestPortal»."),
                ("Un tecnico entrato non è nel registro", "la ditta ha un altro nome nel GuestPortal: abbinala in «Ditte "
                                                          "GuestPortal». Il controllo gira ogni 10 minuti e vede chi è "
                                                          "dentro in quel momento: chi è già uscito si registra da «Entrati "
                                                          "ma non ancora registrati»."),
                ("Non vedo «Copie MFC»", "il nome non coincide con quello di Contatori: collega il fornitore dal "
                                         "riquadro «Multifunzioni» della scheda. Serve anche il permesso delle "
                                         "fatture di Contatori."),
                ("Documento rinnovato ma ancora «scaduto»", "manca la scadenza sul nuovo documento o il tipo è "
                                                             "diverso: correggi caricandolo di nuovo con tipo e scadenza."),
                ("Nessuno riceve la notifica", "nell'organigramma nessuno ricopre oggi RSPP/ASPP, oppure la persona "
                                               "non ha un utente del portale."),
            ]),
        ],
    },
]
