"""Guida di Contatori IT (pagina «? Guida» della barra del modulo).

Testo semplice, niente HTML: il template lo mostra con l'autoescape. Blocchi di una
sezione: ("p", testo), ("ul", [voci]), ("nota", testo), ("def", [(termine, spiegazione)]).
Le etichette citate sono quelle visibili nelle pagine: se ne cambia una, va
aggiornata anche qui.
"""
from __future__ import annotations

SEZIONI: list[dict] = [
    {
        "id": "scopo",
        "titolo": "A cosa serve",
        "blocchi": [
            ("p", "La riconciliazione confronta, per ogni trimestre, le letture dei contatori stampate "
                  "nella fattura del fornitore con le letture interne delle stesse MFC. Per ogni MFC si usa "
                  "la lettura più vicina alla chiusura del fornitore: la lettura del trimestre oppure la "
                  "lettura mensile SNMP del giorno dopo la chiusura (presa entro il giorno 7); a pari "
                  "distanza vale quella del trimestre. Così un fornitore che chiude a fine novembre viene "
                  "confrontato con la lettura del 1° dicembre, non con una di inizio novembre. La lettura "
                  "interna deve essere maggiore o uguale: se è minore, il fornitore ha fatturato copie che "
                  "la macchina non mostra."),
            ("def", [
                ("Scarto", "interno − fornitore. Negativo = da controllare."),
                ("OK esatto", "interno uguale al fornitore."),
                ("OK (stampe nel ritardo)", "interno maggiore: sono le copie fatte tra la chiusura del "
                                            "fornitore e la lettura interna."),
                ("Da controllare: fornitore > interno", "il fornitore dichiara più copie della macchina."),
                ("lettura interna mancante", "almeno una MFC del contratto non ha né la lettura del trimestre "
                                             "né la mensile del giorno dopo la chiusura."),
            ]),
        ],
    },
    {
        "id": "fattura",
        "titolo": "Caricare la fattura",
        "blocchi": [
            ("p", "Da Riconciliazione → «+ Nuova fattura» carica la fattura elettronica (XML, consigliato) "
                  "o la sua stampa PDF e premi «Leggi la fattura»: la pagina si compila da sola. Controlla "
                  "gli avvisi in giallo, poi «Salva fattura». Il file non viene conservato."),
            ("p", "Sono riconosciuti due tracciati:"),
            ("ul", [
                "BASE: blocchi «N. Contratto: …» con una riga per contatore A4/A3 B/N e colore. Il "
                "contatore si ricava dal prezzo per copia.",
                "Copylab: blocchi «Matricola:… Contratto:…» per ogni macchina, con le righe «COPIE "
                "EFFETTUATE B/N» e «COPIE EFFETTUATE COLORE». La fattura riporta solo i totali: viene "
                "salvata con «Letture in fattura» = «Solo totali B/N e colore».",
            ]),
            ("p", "Per Copylab il contratto della riga viene preso dall'anagrafica stampanti cercando la "
                  "matricola: se la macchina non ha il contratto in anagrafica compare un avviso con il "
                  "valore da impostare."),
            ("nota", "In una fattura «Solo totali» il totale B/N va nella colonna «B/N totale» e il totale "
                     "colore in «Colore totale»; le colonne A3 non si usano."),
            ("p", "Un PDF ristampato (es. con «Microsoft Print to PDF») o scansionato non contiene testo: "
                  "viene letto con il riconoscimento del testo e compare l'avviso giallo «Il PDF non "
                  "conteneva testo». Controlla numero, matricole e letture prima di salvare; se puoi, "
                  "usa l'XML o il PDF originale."),
        ],
    },
    {
        "id": "fatture-multiple",
        "titolo": "Caricare più fatture insieme (trimestri passati)",
        "blocchi": [
            ("ul", [
                "Fatture → «Importa più fatture» (o dalla Riconciliazione / da «+ Nuova fattura» → «Più fatture insieme»).",
                "Scegli tutti i file insieme (XML o PDF, fino a 30 file da 5 MB) e premi «Leggi le fatture».",
                "Nell'anteprima ogni fattura ha un esito: «pronta» (già selezionata), «da verificare» (ci sono "
                "avvisi: leggili, poi selezionala o aprila con «Apri per controllare e salvare»), «già caricata» "
                "(stesso numero nello stesso trimestre, anche ripetuto nell'import) o «non leggibile».",
                "Premi «Salva le fatture selezionate». Ogni fattura passa gli stessi controlli della pagina "
                "singola: se uno non torna (contratto non in anagrafica, chiusura fuori dal trimestre) non viene "
                "salvata e il messaggio dice il motivo.",
            ]),
            ("p", "Il trimestre di ogni fattura è quello della data di chiusura letture del fornitore. Si possono "
                  "caricare fatture di qualunque trimestre passato."),
            ("p", "Fatture → l'archivio elenca tutte le fatture per trimestre con l'esito della riconciliazione "
                  "e segna «fattura mancante» i trimestri con letture interne ma senza fattura."),
            ("nota", "I file non vengono conservati: l'anteprima resta disponibile finché non premi «Svuota "
                     "l'elenco» o carichi altri file."),
        ],
    },
    {
        "id": "pool",
        "titolo": "Più MFC sullo stesso contratto (pool)",
        "blocchi": [
            ("p", "Se più MFC hanno lo stesso valore nel campo «Contratto» dell'anagrafica stampanti, sono "
                  "fatturate in pool: la fattura riporta una lettura unica e la riconciliazione la confronta "
                  "con la somma delle letture interne delle macchine. Il contratto mostra il badge "
                  "«pool · N MFC» e sotto il valore interno la parte di ogni macchina."),
            ("p", "Se manca la lettura anche di una sola macchina del pool il confronto non viene fatto "
                  "(una somma parziale darebbe un falso allarme): l'esito è «lettura interna mancante» e "
                  "accanto alla macchina c'è «+ Lettura»."),
            ("nota", "Il contratto deve essere scritto identico su tutte le MFC del pool. Una MFC dismessa "
                     "(non attiva) conta solo nei trimestri in cui ha una lettura: dopo la sostituzione non "
                     "risulta più «lettura mancante»."),
        ],
    },
    {
        "id": "lettura",
        "titolo": "Leggere la pagina",
        "blocchi": [
            ("ul", [
                "Le schede in alto contano i contratti: «Allineati», «Da controllare» (con il numero di "
                "contatori in cui il fornitore supera l'interno) e «Letture interne mancanti».",
                "«Tutti» / «Da verificare» filtrano i contratti: «Da verificare» mostra solo quelli da "
                "controllare o incompleti.",
                "Ogni contratto ha la sua scheda: fattura, fornitore, data di chiusura e, per ogni MFC, la "
                "data della lettura interna e i giorni dopo la chiusura del fornitore. Una lettura fatta "
                "prima della chiusura viene segnalata: in quel caso uno scarto negativo è atteso.",
                "Nelle fatture «Solo totali» i contatori sono «BN totale» e «COL totale»: l'interno è A4 + A3.",
                "«Esporta .xlsx» scarica il confronto riga per riga.",
            ]),
        ],
    },
    {
        "id": "registro-letture",
        "titolo": "Registro letture, elenco MFC e scheda MFC",
        "blocchi": [
            ("p", "Letture → «Registro letture»: una riga per MFC e una colonna per trimestre (4, 8, 12 o 16). "
                  "Ogni cella mostra il totale letto, le copie rispetto al trimestre prima e la fonte. «+ manca» "
                  "(in giallo) è un trimestre chiuso senza lettura, dalla prima lettura della MFC in poi: un clic "
                  "apre l'inserimento già compilato. In rosso i contatori scesi rispetto alla lettura prima. "
                  "Nella colonna del trimestre «in corso», se la lettura del trimestre non c'è ancora, compare in "
                  "grigio corsivo l'ultima lettura mensile presa nel trimestre (es. «mensile 01/11») con le copie "
                  "rispetto al trimestre prima: è provvisoria, non conta come lettura e non si modifica da lì. "
                  "«+ Nuova lettura» (o «+ manca», «+») con stampante e trimestre scelti precompila i contatori "
                  "dalla lettura mensile SNMP: per un trimestre chiuso quella del primo giorno del trimestre dopo "
                  "(presa entro il giorno 7), per il trimestre in corso l'ultima presa, provvisoria. Cambiando "
                  "stampante o trimestre i valori si ricaricano; senza mensile si inseriscono a mano. "
                  "«Anche le MFC dismesse» mostra le macchine non più attive."),
            ("p", "Stampanti MFC: si cerca per reparto, matricola, contratto, IP, modello o asset e si filtra per "
                  "salute SNMP e per «Lettura»: trimestre in corso mancante o presente, oppure «Mensile mm/aaaa "
                  "mancante» (le MFC con IP senza la lettura mensile del mese, le stesse della voce «letture "
                  "mensili in attesa / saltate» della Centrale). Le MFC dismesse sono nascoste salvo «Anche le "
                  "dismesse». Ogni riga mostra anche il consumabile più basso."),
            ("p", "Letture → «Tutte le MFC di un trimestre»: una riga per MFC attiva con l'ultima lettura "
                  "precedente come riferimento. Compila solo le righe che hai e premi «Salva le letture "
                  "compilate»: le righe vuote si saltano, quelle valide si salvano e quelle con un errore "
                  "(data fuori trimestre, contatore più basso) restano in pagina evidenziate. Per un contatore "
                  "azzerato o una macchina sostituita spunta «Confermo: azzerato o sostituito». Utile per "
                  "caricare lo storico dei trimestri passati."),
            ("ul", [
                "Scheda MFC → letture trimestrali dalla più recente con la colonna «Copie»; un trimestre saltato "
                "compare come «Lettura mancante» con «Inserisci».",
                "Letture mensili con le copie del mese (gli ultimi 24 mesi; con il permesso di gestione "
                "«Tutte (N) in Gestisci letture» apre l'elenco completo della MFC).",
                "«Fatture del contratto»: esito della riconciliazione negli ultimi 6 trimestri fatturati e giorni "
                "tra la chiusura del fornitore e la lettura interna; se ce ne sono di più, «Tutte (N) →» apre "
                "l'archivio fatture. Nelle MFC in pool l'Info elenca le altre macchine dello stesso contratto.",
                "«Esporta storico»: Excel con letture trimestrali (copie, mancanze, cali), mensili e anagrafica.",
                "Scheda asset di una stampante (modulo Asset) → «Letture trimestrali (confronto con la fattura)»: "
                "le ultime 4 con le copie del trimestre e le letture mancanti.",
                "Monitor SNMP: «Cerca» per nome, IP, posizione o asset; la colonna «Risposte 24 h» dice quante "
                "interrogazioni hanno avuto risposta (verde 100%, giallo dal 95%, rosso sotto).",
                "Scheda di un dispositivo SNMP → «Storico interrogazioni»: tutte le interrogazioni dalla più "
                "recente, caricate man mano che si scorre; «Stato» mostra solo quelle Operative, in Attenzione o "
                "in Errore.",
            ]),
        ],
    },
    {
        "id": "gestisci-letture",
        "titolo": "Gestisci letture: correggere ed eliminare",
        "blocchi": [
            ("p", "Letture → «Gestisci letture» (serve «Contatori - Gestione»): tutte le letture in un elenco, "
                  "dalla più recente. In alto si sceglie «Trimestrali» (Q1–Q4, quelle della riconciliazione) "
                  "oppure «Mensili» (le letture automatiche SNMP del giorno 1)."),
            ("ul", [
                "Filtri: «MFC», «Anno» e «Solo letture con un calo». In rosso, con «calo A4 BN…», le letture "
                "con un contatore più basso della lettura prima della stessa MFC: di solito sono quelle sbagliate. "
                "Dalla Centrale, un clic su una riga di «Cali di lettura» apre questo elenco già filtrato sulla MFC.",
                "«Modifica» apre la correzione; dopo il salvataggio si torna all'elenco con gli stessi filtri. "
                "Se un valore resta più basso della lettura prima (o più alto della dopo) il portale chiede "
                "«Confermo i valori: il contatore è stato azzerato o la macchina sostituita».",
                "Per eliminare: spunta le righe (la casella in testata le seleziona tutte) e premi «Elimina "
                "selezionate»; il portale chiede conferma. L'operazione non si annulla e resta nel log.",
                "Una lettura mensile eliminata non si ricrea: solo quella del mese in corso viene riletta "
                "in automatico, se siamo entro il giorno 7.",
            ]),
        ],
    },
    {
        "id": "centrale",
        "titolo": "Barra del modulo e Centrale",
        "blocchi": [
            ("p", "La barra in alto raggruppa le pagine in Operatività (Centrale, Stampanti MFC, Letture, "
                  "Mensili, Consumabili, Fabbisogno, Monitor SNMP), Economico (Riconciliazione, Fatture, Analisi) e Configurazione "
                  "(Profili SNMP, Discovery, Impostazioni). Le procedure guidate «+ Apparato» (stampanti MFC e "
                  "dispositivi SNMP) e «+ Profilo SNMP» sono nel menu «+ Nuovo» (solo con il permesso di "
                  "gestione). «? Guida», a destra, apre questa pagina da qualunque punto del modulo."),
            ("p", "La Centrale sta in una schermata: in alto gli indicatori (letture del trimestre, copie, "
                  "riconciliazione del trimestre precedente, stato flotta SNMP, consumabili sotto soglia, "
                  "letture da confermare, fatture da riconciliare, licenze degli apparati); sotto, il flusso dei dati: a sinistra le "
                  "famiglie di apparati (Stampanti MFC, Videosorveglianza, Rete e sicurezza, Server e storage, UPS e ambiente, "
                  "Lettori), al centro il cerchio con gli apparati operativi sul totale, a destra i risultati (letture del trimestre, "
                  "consumabili, errori SNMP, letture da confermare, fatture). Il colore dice lo stato (verde in regola, giallo da "
                  "guardare, rosso in errore); un clic su un risultato apre la sua pagina, un clic su una famiglia filtra la mappa. "
                  "La mappa della flotta ha un riquadro per apparato, con sigla (MFC, NET, SRV, UPS, CAM, LET), nome e IP, in "
                  "cima chi è in errore: i filtri In errore / Attenzione / Non interrogati / Operativi usano gli stessi numeri di "
                  "«Stato flotta», la casella cerca per nome o IP, un clic apre il pannello laterale (Ctrl+clic la scheda). "
                  "Ancora sotto, tre colonne che scorrono ognuna per "
                  "conto suo: «Da fare», «Parco MFC» e «SNMP». Ogni indicatore e ogni voce aprono la pagina "
                  "dove si interviene, già filtrata (es. «MFC non raggiungibili» apre le Stampanti MFC in errore, "
                  "«letture mensili in attesa» quelle senza la lettura del mese); nel Parco MFC il dettaglio "
                  "A4/A3 compare passando il mouse sul totale. Gli elenchi brevi della colonna SNMP finiscono con "
                  "«e altri N →», che apre la lista completa nel Monitor. In fondo a «Da fare», il blocco «Asset "
                  "e SOC» (vedi la sezione dedicata)."),
            ("p", "Cali di lettura: «Da fare» conta a parte le letture trimestrali e le letture mensili con un "
                  "contatore più basso della lettura prima; l'elenco «Cali di lettura» mostra MFC, contatore e i "
                  "due valori, e il nome della MFC apre «Gestisci letture» filtrato su quella stampante. Se il "
                  "calo è vero (contatore azzerato dal tecnico, macchina sostituita) apri «Azzeramento o "
                  "sostituzione? Segna come spiegato», scrivi il motivo e premi «Segna come spiegato» (serve "
                  "«Contatori - Gestione»): il calo esce da «Da fare» e restano nel log chi, quando e perché. "
                  "Se poi i contatori di quella lettura vengono corretti, la spiegazione si annulla."),
            ("p", "Monitor SNMP: «Interroga tutti ora» (serve «Contatori - Gestione», come «Interroga ora» "
                  "nella scheda di un dispositivo) mette in coda un'interrogazione per ogni dispositivo attivo: "
                  "gli stati si aggiornano entro qualche minuto (il monitor lo fa comunque ogni 5 minuti). I "
                  "filtri Cerca, Categoria e Stato valgono anche per la tabella «Stampanti MFC»; una categoria "
                  "diversa da «Stampante / MFC extra» la svuota. «Stato» ha le stesse voci dei riquadri: "
                  "Operativi, In attenzione, In errore, Non interrogati da oltre 3 giorni. I riquadri Operativi / "
                  "Attenzione / Errori / Non interrogati sono gli stessi numeri di «Stato flotta» della Centrale "
                  "e un clic mostra quegli apparati; «Apparati» conta tutti quelli censiti. Sotto i filtri, il "
                  "filtro rapido «Videosorveglianza»."),
            ("p", "Scheda MFC: «Prova SNMP» (serve «Contatori - Gestione», come il pulsante «Test» nelle Stampanti "
                  "MFC) verifica subito che la stampante risponda e mostra i contatori letti senza salvarli; «Asset …» "
                  "apre la scheda dell'asset collegato. Dopo «Modifica MFC» si torna alla scheda della stampante."),
            ("p", "«Apri ticket» (scheda MFC e pannello laterale, a chi può aprire ticket IT) apre il form «Nuovo "
                  "ticket» già compilato: categoria «Stampante / Scanner», asset collegato se c'è, titolo con il "
                  "problema (l'ultimo avviso critico aperto, altrimenti «non risponde in rete» o i consumabili da "
                  "sostituire) e descrizione con matricola, modello, IP, stato SNMP e ultimo errore, avviso critico, "
                  "consumabili sotto il 15% e link alla scheda. Priorità «Alta» con un avviso critico o la stampante "
                  "non raggiungibile, altrimenti «Media». Il ticket nasce solo quando premi «Invia richiesta»: prima "
                  "controlli e correggi."),
            ("p", "«Scarica Excel» c'è in Consumabili, Fabbisogno, Registro letture, Gestisci letture, Stampanti "
                  "MFC, Monitor SNMP e Archivio fatture: scarica tutte le righe con i filtri della pagina (in "
                  "Gestisci letture anche quelle non ancora caricate scorrendo), con gli stessi permessi della "
                  "pagina."),
        ],
    },
    {
        "id": "mensili",
        "titolo": "Letture mensili automatiche",
        "blocchi": [
            ("p", "Il giorno 1 alle 00:00 il portale legge i contatori di ogni MFC attiva con IP, allineati "
                  "alla chiusura del fornitore. Le MFC spente o in sospensione vengono riprovate ogni 15 minuti "
                  "fino al giorno 7: la lettura arriva entro un quarto d'ora da quando la macchina si riaccende."),
            ("ul", [
                "Nella scheda MFC, «Letture mensili automatiche», il badge giallo (es. «+31 h» o «+3 gg») indica "
                "che la lettura è arrivata dopo la chiusura: i contatori includono le copie fatte nel frattempo.",
                "Dal giorno 2 al 7 la Centrale mostra «N letture mensili in attesa»; dal giorno 8 diventa "
                "«N letture mensili saltate» («1 lettura mensile saltata» se è una sola): la MFC non ha mai "
                "risposto, controlla che sia accesa e in rete.",
                "La prima lettura riuscita del mese non viene più sovrascritta.",
                "Mail di riepilogo: quando tutte le MFC sono lette parte una mail con contatori, copie del mese "
                "(«—» se manca la lettura del mese prima o un contatore è sceso), Excel allegato e link a queste "
                "letture. Il giorno 7 dalle 23:00, se manca ancora qualche MFC, parte con le mancanti e il motivo. "
                "Destinatari in Automazioni → «Pianificati» → «contatori letture mensili» → «Modifica»: "
                "senza destinatari non parte.",
            ]),
        ],
    },
    {
        "id": "letture-mensili",
        "titolo": "Letture mensili per mese",
        "blocchi": [
            ("p", "«Mensili» nella barra del modulo: una riga per MFC, una colonna per mese (gli ultimi 12 mesi, "
                  "oppure i 12 mesi dell'anno scelto in «Periodo»). Ogni cella mostra il totale letto e, sotto, le "
                  "copie rispetto al mese prima («copie n/d» se quella lettura manca, «calo …» se un contatore è "
                  "sceso)."),
            ("ul", [
                "«manca» (in giallo): MFC attiva con IP senza la lettura di quel mese, dal mese della sua prima "
                "lettura mensile; il mese in corso conta sempre, come «letture mensili in attesa» della Centrale.",
                "In fondo, «Copie del mese»: la somma delle copie delle MFC che hanno anche la lettura del mese "
                "prima, quante sono e quante mancano.",
                "«Excel» sotto un mese con letture scarica lo stesso file allegato alla mail delle letture "
                "mensili (letture, copie per contatore e MFC mancanti con il motivo).",
                "Con «Contatori - Gestione» un clic sul totale apre la correzione della lettura.",
            ]),
        ],
    },
    {
        "id": "consumabili",
        "titolo": "Consumabili della flotta",
        "blocchi": [
            ("p", "«Consumabili» mostra l'ultimo livello letto di toner, tamburi e fusore di ogni MFC attiva con "
                  "IP, le più critiche in cima. La lettura gira ogni mattina; «Leggi ora» (serve «Contatori - "
                  "Gestione») aggiorna subito una macchina."),
            ("def", [
                ("Da ordinare", "MFC con almeno un consumabile al 15% o meno, qualunque sia la data "
                                "dell'ultima lettura. Un clic mostra solo quelle."),
                ("Finiscono entro 30 giorni", "MFC con almeno un consumabile che, al ritmo di consumo stimato, si "
                                              "esaurisce entro 30 giorni. Un clic mostra solo quelle; se ce ne "
                                              "sono, la Centrale lo dice in «Da fare»."),
                ("Senza lettura recente", "MFC mai lette o con l'ultima lettura più vecchia di 7 giorni: la "
                                          "stampante non risponde da giorni. Un clic mostra solo quelle; nella "
                                          "colonna «Ultima lettura» la data è in giallo."),
                ("MFC controllate", "MFC attive con indirizzo IP."),
            ]),
            ("p", "La stima dei giorni residui usa solo le letture degli ultimi 60 giorni, dall'ultima "
                  "sostituzione: con una lettura vecchia il livello resta visibile ma la stima no."),
        ],
    },
    {
        "id": "fabbisogno",
        "titolo": "Fabbisogno dei consumabili",
        "blocchi": [
            ("p", "«Fabbisogno» (barra del modulo, o il pulsante in Consumabili): una riga per consumabile, con il "
                  "nome letto dalla stampante (es. il codice del toner), sotto i modelli di MFC che lo usano."),
            ("def", [
                ("MFC che lo usano", "MFC attive con IP che hanno quel consumabile nell'ultima lettura."),
                ("Durata media", "media dei giorni tra due sostituzioni consecutive sulla stessa MFC (i cambi "
                                 "rilevati quando il livello risale); «n/d» finché non ci sono almeno due cambi."),
                ("Pezzi all'anno", "MFC che lo usano × 365 / durata media."),
                ("Entro 30 giorni / Entro 60 giorni", "quanti di quei consumabili finiscono entro 30 o 60 giorni "
                                                      "secondo la stima della pagina Consumabili. Il numero dei 30 "
                                                      "giorni apre Consumabili filtrata."),
            ]),
            ("p", "Riquadro di Consumabili, voce della Centrale e questa pagina usano lo stesso calcolo: il "
                  "riquadro conta le MFC, questa pagina i singoli consumabili."),
        ],
    },
    {
        "id": "controlli",
        "titolo": "Controlli sulle letture SNMP",
        "blocchi": [
            ("p", "Una lettura SNMP viene scartata, e non salvata, quando i numeri non possono essere quelli "
                  "della macchina. Il motivo compare nella salute SNMP della MFC (scheda e Centrale) e nel "
                  "«Test» dell'elenco stampanti."),
            ("ul", [
                "Matricola diversa: all'IP risponde una stampante con un'altra matricola (IP cambiato o "
                "riassegnato). Correggi l'IP nella scheda MFC.",
                "Somma dei quattro contatori oltre le pagine totali dichiarate dalla stampante: il profilo "
                "SNMP conta due volte le stesse pagine. Verifica il profilo.",
                "Solo «Leggi MFC ora»: contatore più basso dell'ultima lettura salvata (trimestrale o mensile). "
                "O la lettura salvata è sbagliata, e va corretta, o la macchina è stata azzerata/sostituita. "
                "In quel caso inserisci la lettura a mano con «Confermo i valori» e segna il calo come "
                "spiegato dalla Centrale.",
                "Contatore negativo o oltre 2.147.483.647: l'OID del profilo non è un contatore di pagine. "
                "Verifica il profilo.",
            ]),
            ("p", "Il «Test» mostra comunque i valori letti e avvisa con «Non verrebbe salvata» se sono più "
                  "bassi dell'ultima lettura: vale per «Leggi MFC ora»."),
            ("p", "La raccolta mensile del giorno 1 applica i controlli su matricola, pagine totali e valori "
                  "non validi, ma salva la lettura anche se un contatore è più basso dell'ultima salvata: è "
                  "la fotografia del giorno 1 e non si può rifare dopo. Il calo compare nei «Cali di lettura» "
                  "della Centrale finché non correggi la lettura sbagliata o lo segni come spiegato."),
            ("p", "«Leggi MFC ora» nei primi 7 giorni di gennaio, aprile, luglio e ottobre salva la lettura di "
                  "chiusura del trimestre appena finito; dal giorno 8 salva quella del trimestre in corso. Una "
                  "lettura manuale salvata mentre la lettura SNMP è in corso non viene sovrascritta."),
            ("p", "Letture da confermare: per un trimestre viene proposta solo la lettura mensile di chiusura, "
                  "cioè quella del mese successivo presa entro il giorno 7. Una lettura più bassa del trimestre "
                  "precedente o più alta del successivo non si conferma: va inserita a mano."),
            ("p", "Lettura a mano: la data deve stare nel trimestre o nei 45 giorni dopo la chiusura, e non "
                  "può essere nel futuro."),
            ("p", "Analisi: le copie di un trimestre sono la differenza tra due trimestri consecutivi. Se a una "
                  "MFC manca una lettura, le sue copie non vengono attribuite a nessuno dei due trimestri e il "
                  "trimestre è segnato «parziale N/M MFC». Il trimestre corrente è «in corso» e la Centrale non "
                  "lo confronta; la variazione percentuale compare solo tra due trimestri completi."),
            ("p", "MFC Kyocera (TASKalfa): ogni contatore è la somma di stampe e copie dello stesso colore e "
                  "formato. In un profilo SNMP una colonna può sommare più OID scrivendoli uniti da + "
                  "(solo modalità GET)."),
        ],
    },
    {
        "id": "stampanti-dati",
        "titolo": "Stampanti (MFC a contratto e Monitor SNMP): avvisi, cassetti e quando finisce il toner",
        "blocchi": [
            ("p", "Le MFC a contratto sono stampanti come le altre: nella scheda MFC e nella scheda di una "
                  "stampante del Monitor SNMP compare lo stesso pannello «La stampante adesso» con lo stesso "
                  "registro avvisi. Il portale legge dalla stampante (solo lettura, standard Printer-MIB): le MFC "
                  "ogni 15 minuti (una MFC spenta si riprova dopo 15 minuti), le altre a ogni interrogazione:"),
            ("def", [
                ("La stampante adesso", "stato («pronta», «in stampa», «in riscaldamento»), il testo del "
                                        "display, le pagine stampate al giorno e l'elenco «Da sistemare»: "
                                        "avvisi aperti, sportelli aperti, cassetti vuoti o in avviso."),
                ("Cassetti carta", "nome, formato della carta, capacità in fogli e livello; «Vuoto» in rosso."),
                ("Sportelli", "aperto (rosso) o chiuso."),
                ("Registro avvisi", "ogni avviso della stampante (carta inceppata, toner in esaurimento, "
                                    "sportello aperto, assistenza richiesta…) con «Dal», «Al» e «Durata»: si apre "
                                    "quando la stampante lo segnala e si chiude quando non lo segnala più. "
                                    "«Chi interviene» è quello indicato dalla stampante. In grigio gli eventi "
                                    "normali (accensione, pronta a stampare). Gli avvisi chiusi da oltre 400 "
                                    "giorni si cancellano."),
                ("Sostituzioni consumabili", "ogni cambio di toner, tamburo, fusore o altro consumabile: "
                                             "quando il livello risale di più di 5 punti fra due letture il "
                                             "portale registra «Rilevato il» (prima lettura con il consumabile "
                                             "nuovo), «Lettura precedente» (il cambio è avvenuto fra le due), "
                                             "«Livello» prima e dopo e «Durata del precedente» (giorni dal cambio "
                                             "precedente dello stesso consumabile). In alto quanti cambi per "
                                             "consumabile negli ultimi 12 mesi. Un cambio visto due volte nei 2 "
                                             "giorni attorno (le MFC lo vedono sia dalla lettura ogni 15 minuti sia "
                                             "da quella giornaliera dei consumabili) si registra una volta sola. Il "
                                             "registro parte dal giorno dell'aggiornamento: i cambi precedenti non "
                                             "ci sono."),
                ("Finisce verso il", "sotto ogni toner: la data in cui si esaurisce al ritmo di consumo "
                                     "dall'ultima sostituzione (letture degli ultimi 60 giorni). Servono almeno 3 "
                                     "giorni di letture e un calo di almeno 2 punti; il contenitore di scarto non "
                                     "si stima. In giallo se mancano 14 giorni o meno."),
            ]),
            ("p", "Un avviso critico o uno sportello aperto mette la stampante in «Errore», gli altri avvisi e "
                  "un cassetto vuoto in «Attenzione». Se una stampante non espone la tabella avvisi, il registro "
                  "usa gli errori che segnala (carta inceppata, sportello aperto, toner esaurito…). Sulle MFC "
                  "la lettura non cambia contatori di fatturazione e letture; la data di fine del toner delle MFC "
                  "resta quella della pagina «Consumabili»."),
            ("p", "Una stampante censita due volte, come MFC a contratto e come dispositivo del Monitor SNMP (stesso "
                  "IP o stesso asset), è una sola: compare e conta una volta, come MFC, e la scheda del dispositivo "
                  "porta alla scheda MFC. Sonde, firmware e storico delle interrogazioni restano raggiungibili dal "
                  "link «Dettagli tecnici SNMP» sotto il pannello della stampante. Non si cancella nulla."),
        ],
    },
    {
        "id": "tvcc",
        "titolo": "Videosorveglianza (NVR e telecamere TVT)",
        "blocchi": [
            ("p", "NVR e telecamere IP si aggiungono con «+ Nuovo» → «+ Apparato» "
                  "con tipo «TVCC - Videoregistratore (NVR)» o «TVCC - Telecamera IP», e si collegano "
                  "all'asset di videosorveglianza già censito. Il portale legge solo dati tecnici via SNMP: "
                  "nessuna immagine e nessun flusso video."),
            ("def", [
                ("Profilo «TVT NVR (videoregistratore)»", "velocità e stato delle due schede di rete (eth0, "
                                                          "eth1): una scheda non attiva mette l'NVR in "
                                                          "«Attenzione». Modello e firmware compaiono nella "
                                                          "scheda del dispositivo. L'NVR non espone via SNMP "
                                                          "MAC, dischi né risorse."),
                ("Profilo «TVT telecamera IP»", "solo controllo di raggiungibilità: «Operativo» se la "
                                                "telecamera risponde, «Errore» se non risponde. Le telecamere "
                                                "non espongono interfacce, MAC né risorse."),
                ("Attivare SNMP", "sulla telecamera va abilitato SNMP (v2c con community di sola lettura, "
                                  "oppure v3) dalla sua pagina web. La community di scrittura non serve: "
                                  "il portale legge e basta."),
            ]),
            ("p", "Nel Monitor SNMP il pulsante «Videosorveglianza» (o la categoria «Videosorveglianza (NVR e "
                  "telecamere)» nel filtro) mostra solo NVR e telecamere, con l'asset collegato."),
            ("p", "In «Configurazione» → «Impostazioni», riquadro «Videosorveglianza» (link «Impostazioni SNMP "
                  "e TVCC» nel Monitor SNMP) si impostano: «TVCC - Intervallo NVR (minuti)» (predefinito 5), «TVCC - "
                  "Intervallo telecamere (minuti)» (predefinito 30) e «TVCC - Storico rilevazioni (giorni)» "
                  "(predefinito 14). Ogni notte le rilevazioni TVCC più vecchie vengono cancellate."),
            ("p", "Nello stesso riquadro «Altri apparati - Storico rilevazioni (giorni)» vale per stampanti, switch, "
                  "server e gli altri apparati non TVCC: di serie è 0 = conserva tutto. Con un numero (minimo 60, "
                  "servono alle stime dei toner) ogni notte le rilevazioni più vecchie vengono cancellate; l'ultima "
                  "di ogni apparato resta sempre. Se lo storico è lungo la pulizia prosegue nelle notti successive."),
            ("p", "Contatori e consumabili di una stampante si salvano solo quando cambiano: nello «Storico contatori "
                  "e consumabili» le interrogazioni uguali alla successiva dello stesso giorno compaiono come "
                  "«Invariati: uguali alla lettura successiva»."),
            ("p", "Nella lista asset un pallino accanto al nome riassume lo stato SNMP dei dispositivi "
                  "collegati: verde «Operativo», giallo «Attenzione», rosso «Errore» (non risponde), grigio "
                  "«Mai interrogato»; con più dispositivi vince il peggiore. Passando il mouse si vede il "
                  "dettaglio. Il pallino si vede solo con accesso al Monitor SNMP."),
            ("p", "Nella scheda dell'asset, tab «Monitoraggio», compaiono stato, ultimo controllo, da quanti "
                  "giorni è acceso (non per le telecamere: il loro dato riguarda il servizio SNMP) e gli "
                  "ultimi valori letti, con lo stesso riquadro degli asset IT e gli stessi permessi del Monitor "
                  "SNMP. Il MAC letto è confrontato con quelli dei punti rete dell'asset: «= punto rete», "
                  "«diverso dal punto rete» oppure «non nei punti rete». Il monitoraggio non modifica mai i dati "
                  "dell'asset da solo."),
        ],
    },
    {
        "id": "licenze",
        "titolo": "Licenze e software degli apparati",
        "blocchi": [
            ("p", "Le licenze stanno nel modulo Asset («Licenze software»): la Centrale e le schede le leggono "
                  "dall'asset collegato all'MFC o al dispositivo SNMP, senza duplicarle."),
            ("ul", [
                "Indicatore «Licenze degli apparati»: licenze scadute e in scadenza (entro 30 giorni) degli asset "
                "collegati ad apparati attivi, più il numero di apparati senza asset. Apre l'elenco licenze filtrato.",
                "Nella scheda MFC e dispositivo, riquadro «Asset collegato»: nome, tipo, seriale e codice "
                "dell'asset, numero di licenze e di software rilevati dall'inventario del SOC, poi ogni licenza "
                "con scadenza, giorni mancanti (o trascorsi) e stato (valida, in scadenza, scaduta, disattiva). "
                "Pulsanti «Gestisci licenze» e «Apri scheda asset». Se negli ultimi 12 mesi sull'asset ci sono "
                "importi registrati (rinnovi licenze, interventi chiusi, adempimenti) compare il totale con il link "
                "«dettaglio» al riquadro «Costi registrati» della scheda asset.",
                "Apparato senza asset: se il portale trova un solo asset con la stessa matricola/seriale o lo stesso "
                "IP lo propone («Asset trovato per seriale», «per indirizzo IP», …) e chi gestisce il modulo lo collega "
                "con «Collega» (registrato nell'audit). Con «Scegli un altro», o se non c'è una proposta univoca, "
                "«Collega un asset esistente» apre la modifica dell'apparato. Se l'apparato non è nel registro, "
                "«Crea l'asset» (vedi «Asset e SOC»).",
                "Una MFC creata da «Modulo completo» viene collegata da sola all'asset con la stessa matricola o "
                "lo stesso IP, se ce n'è uno solo (come i dispositivi SNMP).",
            ]),
        ],
    },
    {
        "id": "asset-soc",
        "titolo": "Asset e SOC: un apparato, tre moduli",
        "blocchi": [
            ("p", "Ogni apparato di Contatori IT è anche un asset dell'inventario e, per il SOC, un host con un "
                  "firmware. Le tre viste restano allineate così:"),
            ("def", [
                ("Crea l'asset", "nella scheda di un apparato senza asset (permesso di gestione Contatori e di "
                                 "creazione asset): crea l'asset con nome, tipo, produttore, modello, matricola e "
                                 "posizione letti dall'apparato, un punto rete «Monitoraggio SNMP» con il suo IP, "
                                 "e lo collega. Chiede conferma ed è registrato nello storico dell'asset. Reparto, "
                                 "data d'acquisto e assegnazione si completano dalla scheda asset."),
                ("Apparato e inventario non dicono la stessa cosa", "riquadro nella scheda dell'apparato, sotto "
                                 "«Asset collegato»: numero di serie, produttore, modello, IP e posizione "
                                 "diversi tra apparato e asset, e lo stato di vita («Asset dismesso» con apparato "
                                 "ancora interrogato). Niente si sovrascrive da solo: «Allinea dalla scheda asset» "
                                 "porta alla tabella «Il monitoraggio ha dati diversi dall'anagrafica», dove "
                                 "«Applica» copia il valore (per l'IP aggiunge un punto rete)."),
                ("Sicurezza", "riquadro nella scheda dell'apparato. Per tutti: «SNMPv1/v2c senza cifratura» "
                              "(community in chiaro sulla rete) e «Community predefinita» (public, private…: "
                              "cambiala). Solo con accesso al SOC: il firmware nell'inventario del SOC, le CVE che "
                              "lo impattano (KEV = sfruttata attivamente) e l'alert aperto se l'apparato non "
                              "risponde. Il valore della community non viene mai mostrato."),
                ("Apparati di rete che cadono", "firewall, switch (Rete), server, storage, UPS e "
                                                "videoregistratori che non rispondono per 2 controlli di fila "
                                                "(circa 10 minuti) aprono un alert nel SOC, uno per apparato; "
                                                "l'alert si chiude da solo alla prima risposta. Stampanti, "
                                                "telecamere, lettori e sensori no. Il numero di controlli e "
                                                "l'interruttore sono nel SOC: «Impostazioni» → «Apparati di "
                                                "rete (Contatori IT)»."),
                ("Firmware sempre coerente", "disattivando, eliminando o cambiando IP a un dispositivo, il suo "
                                             "firmware nell'inventario del SOC diventa «non più rilevato»; "
                                             "collegandolo a un asset, firmware e CVE passano subito su "
                                             "quell'asset."),
                ("Centrale, blocco «Asset e SOC»", "apparati di rete non raggiungibili (alert SOC aperti), "
                                                   "apparati con firmware vulnerabile (solo con accesso al SOC), "
                                                   "apparati su asset dismessi e apparati senza asset (telecamere "
                                                   "escluse), con «Riconcilia» verso la riconciliazione IT del "
                                                   "modulo Asset."),
            ]),
            ("p", "Nel SOC, pagina «Vulnerabilità», «Host più esposti»: un host che è un apparato di Contatori IT "
                  "mostra il nome dell'apparato e apre la sua scheda."),
        ],
    },
    {
        "id": "firmware",
        "titolo": "Firmware dei dispositivi SNMP",
        "blocchi": [
            ("p", "A ogni interrogazione riuscita il portale legge la versione firmware: prima da una sonda di testo "
                  "il cui nome contiene «Firmware» (es. preset Kyocera, HPE iLO), altrimenti dal sysDescr "
                  "(«Version 15.2(4)E10», «Firmware 2.5.1»)."),
            ("ul", [
                "Nella scheda del dispositivo, riga «Firmware» in «Identità SNMP»: versione, fonte e data di lettura; "
                "con più versioni viste, l'elenco «N versioni viste» con le date di inizio e fine.",
                "Il firmware compare anche nel tab «Monitoraggio» della scheda asset collegata.",
                "Se il dispositivo ha produttore e modello, il firmware entra nell'inventario software del SOC "
                "come «<modello> firmware» (fonte «Firmware da monitoraggio SNMP»): il SOC lo confronta con le CVE "
                "come il software dei PC. Una versione nuova sostituisce la precedente.",
                "Le MFC del modulo (letture contatori) non leggono il sysDescr: per il firmware di una stampante "
                "aggiungila anche in Monitor SNMP.",
                "WatchGuard Firebox: il firmware viene dalla sonda «Versione Fireware» (partizione attiva, senza build: "
                "«12.12.5»; il build è scritto nella fonte) ed entra nel SOC come «WatchGuard Fireware».",
            ]),
        ],
    },
    {
        "id": "firebox",
        "titolo": "Firebox WatchGuard",
        "blocchi": [
            ("p", "Un Firebox (sysObjectID 1.3.6.1.4.1.3097) prende da solo il profilo Firebox. La scheda ha il riquadro "
                  "«Firebox WatchGuard», dai dati dell'ultima interrogazione."),
            ("ul", [
                "Fireware attivo e partizione di backup: conta solo l'attivo (quello in esecuzione) per CVE e avvisi PSIRT.",
                "Firme antivirus (GAV) e IPS con la data dell'ultimo aggiornamento, se il Firebox la scrive in un formato riconoscibile; "
                "altrimenti il testo letto, senza avvisi.",
                "LiveSecurity: data di scadenza e giorni mancanti (giallo entro 60, rosso entro 30).",
                "Tunnel IPsec attivi, CPU media 1, 5 e 15 minuti (soglie della sonda «CPU media 5 minuti»: attenzione sopra 80%, "
                "errore sopra 95%).",
                "Avvisi PSIRT che colpiscono il Fireware attivo, con CVSS e versioni colpite (si leggono se nel SOC è acceso "
                "«Leggi gli avvisi PSIRT di WatchGuard ogni mattina»).",
                "Vanno al SOC, una volta all'apertura e una al rientro (che chiude l'alert): firme ferme da più di 3 giorni, "
                "LiveSecurity in scadenza entro 60 giorni (alta entro 30), tunnel IPsec scesi a zero per due controlli, "
                "CPU media 5 minuti sopra la soglia per 3 controlli, riavvio. Soglie in SOC › Impostazioni › «Firebox WatchGuard».",
                "La vecchia sonda «wgSystemCpuUtil» (.6.3.4) è spenta: WatchGuard l'ha deprecata e vale sempre 0.",
                "FireCluster e stato delle porte WAN non sono attivi da soli: si provano con «Verifica OID» e si accendono nel profilo.",
            ]),
        ],
    },
    {
        "id": "porte-switch",
        "titolo": "Chi è collegato alle porte degli switch",
        "blocchi": [
            ("p", "Ogni 15 minuti dalle 6 alle 20 (lunedì-sabato) il portale legge (solo lettura) la tabella MAC degli apparati di categoria «Rete» "
                  "attivi e raggiungibili: su quale porta e VLAN sta ogni MAC."),
            ("ul", [
                "Nella scheda dello switch, riquadro «Chi è collegato alle porte»: porta, VLAN, MAC e l'asset riconosciuto. "
                "Si mostrano solo le porte con al massimo 3 MAC: quelle con più MAC portano ad altri switch o access point.",
                "Nella scheda asset di un PC, la riga «Visto da» ha la voce «Rete» con switch e porta.",
                "Il MAC del PC arriva da Intune, da WatchGuard o dal punto rete dichiarato dell'asset: un MAC sconosciuto resta «non riconosciuto».",
                "Si legge dal Q-BRIDGE-MIB o, se l'apparato non lo espone, dal BRIDGE-MIB. Gli switch Cisco con tabella separata per VLAN "
                "(community@vlan) non sono coperti.",
                "Interruttore nel SOC: «Impostazioni» → «Apparati di rete» → «Leggi la tabella MAC degli switch».",
                "Se una lettura non arriva in fondo (lo switch smette di rispondere) l'esito dice «lettura parziale» e "
                "restano le porte della lettura precedente: niente viene cancellato. Gli switch che non entrano nel "
                "tempo della lettura (90 secondi) sono «rimandati al prossimo giro» e passano per primi la volta dopo.",
            ]),
        ],
    },
    {
        "id": "quadro-per-tipo",
        "titolo": "Il quadro di ogni tipo di apparato",
        "blocchi": [
            ("p", "La scheda di un dispositivo SNMP ha, subito sotto i riquadri in alto, il quadro del suo tipo: gli indicatori "
                  "che contano per quell'apparato e i collegamenti alle pagine che lo riguardano. Usa solo i dati dell'ultima "
                  "interrogazione già salvata: aprire la scheda non interroga l'apparato e non la rallenta."),
            ("ul", [
                "UPS (Alimentazione): carica della batteria (anello), autonomia, stato della batteria, da quanto è su batteria, carico, temperatura; collegamento al Backup.",
                "Firewall (Sicurezza perimetrale): CPU e memoria (anelli), sessioni, tunnel VPN, traffico; collegamenti ad Accessi VPN e Rete (IP) del SOC e al Registro accessi.",
                "Switch e rete: CPU, memoria, temperatura, traffico; collegamenti a Rete (IP) nel SOC e agli indirizzi IP in Asset. Resta il riquadro «Chi è collegato alle porte».",
                "Server: salute generale, CPU, memoria, temperatura, ventole, alimentatori, dischi e controller; collegamenti a «Server e virtualizzazione» del Registro accessi e al Backup.",
                "NAS e storage: stato del sistema, volumi/RAID, dischi, temperature, aggiornamento disponibile; collegamenti al Backup e al suo log.",
                "Videoregistratore e telecamere: dischi, canali, registrazione, temperatura; collegamento a tutta la videosorveglianza. Sensori ambiente: temperatura, umidità, allarme. Lettori: stato.",
                "Per tutti: tempo di risposta, da quanto è acceso e disponibilità nelle ultime 24 ore (anello e «N su M riuscite»).",
                "Il colore segue le soglie della sonda (verde, giallo, rosso). Gli indicatori si riconoscono dal nome della sonda (quelli dei profili: «Carica residua», «Temperatura sistema», «Stato peggiore volumi/RAID»…); una sonda aggiunta a mano con un nome simile compare da sola. Le altre restano nella tabella «Sonde».",
                "I collegamenti compaiono solo se puoi aprire la pagina. Le stampanti hanno il loro pannello; la scheda di una MFC a contratto ha sotto la testata la barra «MFC · vai a» (letture di quella MFC, mensili, consumabili, fabbisogno, fatture, riconciliazione, analisi).",
            ]),
        ],
    },
    {
        "id": "topologia",
        "titolo": "Apparato disegnato, porte e topologia",
        "blocchi": [
            ("p", "Ogni scheda ha in alto l'apparato disegnato con i dati già salvati (aprirla non lo interroga): la MFC con i toner "
                  "a colori e il loro livello (bordo rosso sotto il 15%), i cassetti con la carta, il display e la luce di stato; firewall "
                  "e switch con il pannello frontale e le porte; l'UPS con la batteria e l'autonomia; il NAS con i dischi; il server "
                  "con ventole e spie; la telecamera; il sensore."),
            ("ul", [
                "Porte di firewall e switch: azzurra = collegata, arancione = WAN, rossa = l'apparato collegato è in errore, scura = libera. "
                "Passando sopra una porta si leggono nome, tipo, VLAN e cosa c'è collegato; un clic apre l'apparato collegato. Oltre 12 porte "
                "il pannello va a blocchi da 12 che vanno a capo quando lo schermo è stretto. Sotto il pannello le prime 12 porte "
                "descritte; le altre in «Altre N porte descritte».",
                "«Modifica porte» (solo con la gestione): quante porte ha il pannello e, per ognuna, nome, tipo (LAN, WAN, fibra, PoE, gestione), "
                "VLAN, a cosa è collegata (un apparato del modulo o una MFC) oppure un testo libero come «Internet» o «Access point», e una nota. "
                "Le righe lasciate vuote restano porte libere. Per gli switch con la tabella MAC, accanto alle porte c'è «rilevato: …» "
                "e il pulsante «Usa le proposte della tabella MAC» riempie le righe vuote: si controlla e si salva.",
                "«Topologia» (nella barra del modulo): l'albero della rete costruito dalle porte. Una porta WAN collegata a «Internet» mette "
                "Internet in cima con il firewall sotto; poi switch e apparati, con la porta e la VLAN su ogni ramo. Ogni apparato ha il "
                "colore del suo stato e il numero di apparati che ha sotto; un clic apre il pannello laterale, la freccia apre o chiude il "
                "ramo, «Apri tutto» / «Chiudi tutto» in alto. Sotto un apparato si vedono i primi 12 collegamenti, gli altri in «Altri N collegamenti»; "
                "se l'albero è più largo dello schermo l'area scorre di lato e i nomi lunghi sono accorciati (intero al passaggio "
                "del mouse). In fondo «Non ancora collegati»: gli apparati che non compaiono su nessuna porta.",
                "Un cavo «di ritorno» (lo switch che indica il firewall sulla sua porta di uplink) non ribalta l'albero: chi sta a monte "
                "(firewall, poi switch) resta sopra. «Vedi nella topologia» in ogni scheda porta all'apparato nell'albero.",
            ]),
        ],
    },
    {
        "id": "asset-critici-mappa",
        "titolo": "Mappa degli asset critici: scheda, coni di visuale, collegamenti agli switch",
        "blocchi": [
            ("p", "Dove si apre: voce «Mappa telecamere» nel menu del modulo Contatori IT (accanto ad «Asset critici») e nel menu "
                  "principale accanto al «Semaforo asset critici»; pulsante «Mappa telecamere» in Asset critici e «Mappa» nel "
                  "Semaforo; oppure Ctrl+K scrivendo «mappa» o «telecamere». Serve lo stesso permesso del Semaforo "
                  "(«Contatori - Semaforo asset critici»). Se nessun asset critico è ancora collocato, la pagina lo dice. I punti si "
                  "collocano a mano una volta, come gli altri asset, da Asset › Planimetrie; anche uno switch collocato sulla stessa "
                  "pianta compare come capo delle linee."),
            ("ul", [
                "Clic su un punto: si apre la scheda a lato con stato e da quando, chi se ne occupa, switch, porta e cono. Chi ha "
                "«Contatori - Gestione» vede anche «Me ne occupo», «Fotogramma (resta nel registro)» e «Apri la scheda dell'asset»; "
                "chi ha solo il Semaforo vede nome, luogo e stato, senza porte né IP.",
                "Filtri: «Tutti», «Non funzionano», «Attenzione», «Zone scoperte» e, con più planimetrie, una per piano. «Zone "
                "scoperte» mostra a righe rosse quello che vedeva una telecamera giù e che nessuna telecamera funzionante copre.",
                "Livello «Coni di visuale» (acceso di default): il cono di ogni telecamera, del colore del suo stato; rosso se cade.",
                "Livello «Collegamenti agli switch» (spento di default, si accende da solo quando uno switch è la causa comune): una "
                "linea da ogni asset allo switch che lo legge; tutte rosse e tratteggiate se lo switch è giù, con l'avviso «Switch …: "
                "causa probabile comune» in testa (switch sorvegliato e giù, oppure almeno due suoi asset critici e tutti giù).",
                "«Disegna i coni» (solo gestione): clic su una telecamera, poi sulla pianta nel punto verso cui guarda; la distanza è "
                "la portata. Apertura (30-180°) e «Togli il cono» nella scheda. Ogni modifica resta nell'audit; mentre disegni "
                "l'aggiornamento automatico della pagina è in pausa.",
                "La scelta dei livelli resta per quel browser.",
            ]),
        ],
    },
    {
        "id": "switch-rete",
        "titolo": "Aggiungere uno switch alla rete (SOC › Rete e VPN)",
        "blocchi": [
            ("p", "Uno switch letto via SNMP dice chi è collegato a ogni porta: alimenta SOC › Rete e VPN (In rete adesso, VLAN, "
                  "Spostamenti, Avvisi) e la porta degli asset critici. Si aggiunge con una procedura a passi; serve il permesso "
                  "«Contatori - Gestione»."),
            ("ul", [
                "Da dove: SOC › Rete e VPN › In rete adesso, riquadro «Switch» › «+ Aggiungi uno switch»; oppure, per un apparato "
                "già nel Monitor SNMP, «Usa per la rete» nella sua scheda (apre la stessa procedura già compilata).",
                "1 · Dati: nome, posizione, porte, asset collegato, IP, versione SNMP, porta, timeout e community (o una community "
                "salvata, o le credenziali SNMPv3).",
                "2 · «Prova la lettura»: legge adesso lo switch senza salvare niente e mostra OK/NO per «Risponde a SNMP», «Porte», "
                "«Tabella MAC» (necessarie) e per «Numeri delle VLAN», «Nomi delle VLAN», «Tabella ARP» (facoltative: senza, "
                "mancano solo i nomi delle VLAN o gli IP fissi). Se qualcosa è NO, correggi i dati e «Riprova la lettura».",
                "3 · «Salva lo switch» (o «Salva lo stesso» se la prova non è andata): l'apparato diventa «Rete» e attivo, e il "
                "giro della tabella MAC lo legge ogni 15 minuti in orario di lavoro. Prova e salvataggio restano nell'audit.",
            ]),
            ("nota", "Se il giro della tabella MAC è spento (Impostazioni SOC › Apparati di rete) la procedura lo dice: lo switch "
                     "si salva ma non viene letto finché non lo riaccendi."),
        ],
    },
    {
        "id": "asset-critici",
        "titolo": "Asset critici: avviso se spariscono dalla rete",
        "blocchi": [
            ("p", "«Asset critici» (barra del modulo) sorveglia telecamere, NVR e ogni altro asset che non può spegnersi senza che "
                  "l'IT lo sappia. Ogni 2 minuti ogni asset viene controllato in più modi, indipendenti tra loro:"),
            ("ul", [
                "Ping: risposta vera dall'IP (un «host irraggiungibile» del router non conta). L'IP è quello scritto nella riga "
                "o, se vuoto, il primo IP dei punti rete dell'asset.",
                "Porta TCP del servizio, se indicata: per le telecamere 554 (video RTSP), per una pagina web 80 o 443.",
                "SNMP: lo stato dell'apparato nel Monitor SNMP, se l'asset vi è collegato e letto negli ultimi 15 minuti.",
                "Porta dello switch: lo stato della porta a cui è collegato, letto sullo switch (nome come Gi1/0/12 o come "
                "nell'inventario, A0.1.12). Porta senza collegamento = cavo staccato, alimentazione PoE assente o apparato spento.",
                "Controlli SNMP in più (facoltativi, in «Modifica», quanti ne servono): ognuno è un OID letto sull'apparato con le "
                "credenziali del suo Monitor SNMP e un confronto «uguale a», «almeno» o «al massimo» (es. stato del disco 1 uguale "
                "a 1, giorni di archivio almeno 30, dal manuale MIB del produttore). Fuori soglia = «Attenzione», anche se "
                "l'apparato risponde al ping. «+ riga» aggiunge un controllo; per toglierlo si svuota la riga.",
                "Immagine (facoltativa, telecamere): indirizzo del fotogramma JPEG con utente e password (cifrata). Ogni 10 minuti "
                "(Impostazioni › «Fotogramma delle telecamere ogni») il portale lo scarica e lo confronta col precedente: identico da "
                "60 minuti (Impostazioni › «Immagine ferma dopo») = «immagine ferma», tutto nero (luminosità sotto 8 su 255) = "
                "«immagine nera»; in entrambi i casi «Attenzione». Il fotogramma non si salva: solo l'impronta.",
                "UPS (facoltativo): l'UPS del Monitor SNMP che alimenta l'asset. Se quando l'asset cade l'UPS è a batteria, "
                "l'avviso dice «causa probabile: mancanza corrente».",
            ]),
            ("p", "Esito di ogni giro: «Non raggiungibile» se la porta dello switch è spenta o se falliscono tutti gli altri "
                  "controlli; «Attenzione: risponde solo in parte» se ne falliscono alcuni; «Raggiungibile» se rispondono tutti. "
                  "Uno switch che non risponde non fa cadere l'asset. Lo stato cambia solo dopo 3 giri di fila con lo stesso "
                  "esito (circa 6 minuti, modificabile in «Avvisi» o per singolo asset); il ritorno a «Raggiungibile» è subito."),
            ("ul", [
                "Al cambio di stato parte l'avviso a qualsiasi ora: email ai destinatari (vuoto = destinatari del monitoraggio IT), "
                "notifica nel portale e alert nel SOC con i controlli falliti. Al ripristino l'alert si chiude da solo e la caduta "
                "nello storico prende la durata.",
                "Più asset caduti nello stesso giro (es. manca la corrente) = una sola email, un solo messaggio Telegram e un solo "
                "ticket: «N asset critici NON RAGGIUNGIBILI», con l'elenco e la causa comune se si conosce (stesso switch, UPS a "
                "batteria). Vale anche per il ritorno. Nel SOC resta un alert per asset.",
                "Causa principale: se lo switch dell'asset non risponde, o il suo UPS è a batteria, la riga e l'avviso dicono "
                "«causa probabile: lo switch X non risponde» o «mancanza corrente».",
                "Escalation (Impostazioni › «Secondo livello» e «Avvisa il secondo livello dopo», predefinito 30 minuti): se nessuno "
                "preme «Me ne occupo» entro quel tempo, l'avviso va anche al secondo livello, una volta per caduta (evento «Secondo "
                "livello» nello storico). Senza indirizzi del secondo livello l'escalation non parte.",
                "Teams (Impostazioni › «Messaggio Teams»): scegliendo un flusso Teams di Automazioni, cadute, ripristini ed "
                "escalation arrivano anche in chat a ogni destinatario, oltre all'email.",
                "«Me ne occupo» (sulla riga di un asset non raggiungibile o in attenzione): dice agli altri destinatari chi se ne "
                "occupa e ferma gli avvisi ripetuti. Senza presa in carico l'avviso si ripete ogni 4 ore (Impostazioni › «Ripeti "
                "l'avviso ogni», 0 = mai), in una sola email per tutte le cadute in corso. Al ripristino la presa in carico si azzera.",
                "Ticket: «Apri ticket» nel popup «Modifica» di un asset non raggiungibile apre un ticket IT già compilato (priorità "
                "alta, asset collegato); con Impostazioni › «Apri da solo un ticket IT» si apre a ogni caduta. Quando l'asset torna "
                "raggiungibile il ticket passa da solo a «Risolto» con una nota (resta da chiudere a chi lo gestisce).",
                "Ticket unico: gli asset caduti insieme, o entro 10 minuti, stanno nello stesso ticket, che si risolve quando è "
                "tornato l'ultimo. Se ricadono entro 2 ore si riapre quel ticket invece di farne un altro (basta che almeno metà "
                "degli asset sia la stessa); un ticket risolto da una persona non si riapre.",
                "«Da mettere sotto sorveglianza»: asset in inventario non ancora sorvegliati dei tipi scelti in Impostazioni "
                "(predefinito: Videosorveglianza; si possono aggiungere server, firewall, fonia, stampanti...), con IP, switch e porta "
                "presi dal punto rete o, se manca, dalla tabella MAC degli switch; spunta e «Metti sotto sorveglianza». Per un singolo "
                "asset di altro tipo scrivi il codice asset.",
                "Nuovi asset in automatico (Impostazioni, attivo): un asset dei tipi scelti creato in inventario con un IP entra da "
                "solo sotto sorveglianza e parte un'email. Valgono solo gli asset creati dopo l'attivazione: quelli già in inventario "
                "restano da scegliere a mano.",
                "Switch e porta: quelli scritti in «Modifica» vengono salvati anche nel punto rete della scheda asset. Se il punto rete "
                "dell'asset o la tabella MAC degli switch dicono altro, sotto il nome compare «Dal punto rete…» o «Dal tabella MAC…» "
                "con «Usa». Nell'elenco degli switch ci sono solo quelli del Monitor SNMP.",
                "«Switch non nel Monitor SNMP»: switch dell'inventario a cui sono collegati asset sorvegliati o proposti ma che non "
                "sono nel Monitor, quindi la porta non si può controllare. «Aggiungi al Monitor» lo crea come bozza (community "
                "globale, verificata alla prima lettura SNMP) e collega da solo gli asset sorvegliati attaccati a lui.",
                "«Modifica» (popup): IP, porta TCP, switch e porta, giri prima dell'avviso, controlli SNMP in più, immagine, UPS, "
                "manutenzione ricorrente, ping sì/no, sorveglianza attiva; «Metti in manutenzione» fino a una data con il motivo (i "
                "cambi restano nello storico ma senza avvisi); «Togli» chiede il motivo.",
                "Manutenzione ricorrente: giorni della settimana, dalle-alle e motivo (es. riavvio dell'NVR la domenica dalle 3 alle "
                "4). In quella finestra, ogni settimana, niente avvisi; vale anche a cavallo della mezzanotte (dalle 23 alle 2).",
                "Storico: sotto la disponibilità un trattino per ognuno degli ultimi 30 giorni (verde sempre raggiungibile, giallo giù "
                "meno di un'ora, rosso un'ora o più); in «Modifica» la griglia «Ultimi 30 giorni, ora per ora». Ogni modifica finisce nello storico («Mostra anche le modifiche») e nell'audit.",
                "«Controlla ora» esegue i controlli subito e mostra l'esito; lo stato lo cambiano solo i giri automatici.",
                "«Prova l'allarme» (in alto a destra e in «Impostazioni» sotto i destinatari; serve il permesso «Contatori - Gestione», "
                "senza è grigio) manda un avviso di prova per tutta la catena: email con «[PROVA]» e il pulsante «Ho ricevuto la "
                "prova», notifica, Teams se impostato e alert SOC che si chiude da solo. Chi la riceve preme il pulsante: accanto al "
                "pulsante la pagina mostra chi l'ha confermata; se non arriva conferma, nella messa a punto compare «Rifai la prova». "
                "Usala dopo ogni cambio di destinatari. Le email degli avvisi hanno una fascia colorata (rosso non raggiungibile, giallo "
                "attenzione, verde di nuovo raggiungibile, blu prova), i dati in tabella, i controlli con il bollino OK/NO e il "
                "pulsante «Apri Asset critici». «Avvisi anche su Telegram» (Impostazioni, spento di default) manda anche un "
                "messaggio breve nel gruppo Telegram: solo codice asset, tipo e stato, mai IP o nomi; il bot non legge risposte. "
                "Token e chat stanno nel .env del server (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID); «Prova invio» manda un messaggio "
                "di prova. Serve l'uscita del firewall verso api.telegram.org. «Risposte alle domande nel gruppo» (spento di default): nel "
                "gruppo si scrive /menu e si tocca un pulsante (Asset critici, Checklist, SOC, Backup e server); il bot risponde "
                "entro un minuto, solo in quel gruppo e solo in lettura. Checklist: avanzamento, voci fatte con l'ora, voci da fare con la "
                "scadenza e il ritardo, riaccensioni al rientro. Asset: stato, cadute delle ultime 24 ore con la durata, manutenzioni. "
                "SOC: i 10 alert più gravi con fonte e stato, letture dei dati. Backup: ultimo FULL, LOG, copia fuori sede, prova di "
                "ripristino, dischi, job Veeam per nome, lavori pianificati in ritardo. Mai nomi di persone, IP, email, account o percorsi.",
                "Prova automatica (Impostazioni, attiva): il primo giorno feriale del mese, dalle 9, parte da sola (dal mese dopo la "
                "messa in funzione). Se nessuno conferma entro 24 ore (Impostazioni › «sollecito dopo») parte l'email «Prova "
                "dell'allarme NON confermata» a destinatari e secondo livello: è la prova documentata che gli avvisi arrivano.",
                "Disponibilità: tempo raggiungibile negli ultimi 30 giorni dalle cadute registrate (verde da 99,5%, arancione da 97%).",
                "«Rapporto AAAA-MM»: PDF del mese scorso con disponibilità, cadute, tempo giù, caduta più lunga e tempo medio di "
                "ripristino di ogni asset, più l'elenco delle cadute. Il primo del mese dalle 7 parte da solo ai destinatari "
                "(Impostazioni, si spegne); è anche nel Centro report, pianificabile.",
                "«Semaforo»: pagina di sola lettura per reception e sicurezza (voce di menu «Semaforo asset critici», permesso "
                "«Contatori - Semaforo asset critici»): verde funziona, giallo in parte, rosso non funziona, grigio in manutenzione; "
                "niente IP né dettagli tecnici, si aggiorna da sola ogni minuto. «Modalità monitor» la mostra senza menu per uno "
                "schermo in reception o portineria: «Schermo intero» e «Attiva il suono» (tre bip quando aumentano i rossi; il suono "
                "si attiva con un clic, poi resta attivo perché la pagina si aggiorna senza ricaricarsi).",
                "«Mappa»: gli asset sorvegliati collocati sulle planimetrie degli asset, come punti verdi, gialli, rossi (lampeggianti) "
                "o grigi; stessa modalità monitor. Compare se almeno un asset sorvegliato è su una planimetria attiva. Dettagli nella "
                "sezione «Mappa degli asset critici».",
                "Ricerca e Assistente: gli asset critici si trovano con «Cerca o vai a…» (Ctrl+K) e l'Assistente AI risponde a "
                "domande come «quali telecamere sono giù?» o «quante cadute ha avuto la telecamera del cancello a novembre?» "
                "(stato, motivo, chi se ne occupa, cadute degli ultimi tre mesi).",
                "«Da fare adesso» (in alto): le cose da fare, dalla più urgente, ognuna con il suo pulsante. Sorveglianza ferma; "
                "asset non raggiungibili di cui nessuno si occupa («Cosa controllare»); asset in attenzione («Perché?»); prova "
                "dell'allarme da confermare («Ho ricevuto la prova»); avvisi spenti; asset senza IP né porta dello switch; escalation "
                "senza secondo livello; switch non nel Monitor SNMP. Chi ha solo la consultazione vede le prime voci, senza pulsanti "
                "di gestione. Sotto, «Prossimo passo» e la barra «Messa a punto N di 7»: asset sotto sorveglianza, destinatari, switch "
                "e porta per tutti (si compilano da soli quando due letture di fila della tabella MAC vedono l'asset sulla stessa "
                "porta d'accesso, con una riga «compilati da soli» nello storico; «Usa i suggerimenti» li prende subito in blocco da "
                "punto rete e tabella MAC; chi ha già switch e porta non si tocca), prova confermata, secondo "
                "livello o Teams, fotogramma per le telecamere, guardia di Windows vista negli ultimi 30 minuti.",
                "«Fotogramma» sulla riga (telecamere con l'indirizzo del fotogramma, serve «Contatori - Gestione»): «Mostra il "
                "fotogramma» lo scarica adesso dalla telecamera e lo mostra, senza salvarlo; ogni visione resta nel registro «Chi ha "
                "guardato» (nome e ora), nello storico dell'asset critico e nell'audit. Niente video dal vivo.",
                "Pulsante della riga: «Cosa controllare» (non raggiungibile) o «Perché?» (attenzione) apre una lista di verifiche "
                "presa dai controlli falliti (corrente e UPS, switch muto, porta senza collegamento o disattivata, servizio bloccato, "
                "SNMP, controlli in più, immagine ferma o nera). Si spunta quello che si è controllato, si scrive cosa si è trovato e "
                "si sceglie «Salva e me ne occupo», «Salva e apri il ticket» o «Salva e ricontrolla ora»: tutto finisce nello storico "
                "come «Verifiche sul posto». Negli altri casi: «Termina ora» (manutenzione), «Completa l'IP», «Indica lo switch» "
                "(apre «Modifica» sul campo giusto). Il «?» accanto a colonne e campi spiega con un esempio.",
                "Frase del Semaforo (Impostazioni › «Frase per chi guarda il Semaforo»): compare in evidenza sul Semaforo, per dire "
                "a reception e sicurezza cosa fare quando vedono un rosso.",
                "Sorveglianza ferma: se i giri non partono per 10 minuti la pagina lo dice in rosso e parte l'email «Sorveglianza asset "
                "critici FERMA» (al massimo una l'ora), poi «ripartita». Per un controllo indipendente dal servizio delle attività "
                "pianificate, l'IT pianifica in Windows ogni 10 minuti il comando sorveglianza_guardia.",
            ]),
        ],
    },
    {
        "id": "nuovo-apparato",
        "titolo": "Aggiungere un apparato (MFC o dispositivo SNMP)",
        "blocchi": [
            ("p", "Un solo percorso guidato per stampanti MFC e dispositivi SNMP: «+ Nuovo» → «+ Apparato» "
                  "(anche «+ Nuova MFC» in Stampanti MFC, «+ Apparato» nel Monitor SNMP e «Aggiungi» nei "
                  "risultati del Discovery, che precompilano i dati). Dalla scheda di un asset IT senza "
                  "monitoraggio, il pulsante «Monitora via SNMP» apre il wizard con l'asset già scelto e il "
                  "tipo proposto (stampante → MFC, server, firewall, TVCC). Quattro passi:"),
            ("def", [
                ("1 · Apparato", "«Asset collegato (registro HUB)»: se l'apparato è già nel registro sceglilo, "
                                 "i campi lasciati vuoti prendono nome, matricola, modello, reparto e IP "
                                 "dall'asset. «Tipo di apparato»: «Stampante MFC a contratto (contatori e "
                                 "fattura)» chiede anche contratto e fornitore e la matricola è obbligatoria; "
                                 "gli altri tipi (rete, UPS, TVCC…) vanno nel Monitor SNMP."),
                ("2 · Connessione", "indirizzo, porta, «Versione SNMP» e credenziali nella stessa pagina. "
                                    "Con v1/v2c: una credenziale del catalogo o una nuova community. Con SNMPv3 "
                                    "la community sparisce e compare il riquadro «Credenziali SNMPv3»."),
                ("3 · Verifica", "un solo pulsante «Verifica»: legge identità, riconosce il modello e legge "
                                 "i valori (per le MFC i quattro contatori). «Modello (profilo SNMP)» si può "
                                 "scegliere qui; vuoto = riconosciuto dalla verifica. Una MFC prosegue solo "
                                 "con i quattro contatori letti e numerici. Un profilo specifico (es. "
                                 "Fortinet, APC) imposta anche il tipo di apparato; un profilo generico "
                                 "lascia il tipo scelto al passo 1."),
                ("4 · Riepilogo", "controlla e «Conferma e crea». Se non hai scelto un asset e il registro "
                                  "ne ha uno con la stessa matricola o lo stesso IP, il portale lo propone: "
                                  "«Collega questo asset»."),
            ]),
            ("p", "Un dispositivo (non una MFC) si può salvare come bozza «non verificata» dal passo "
                  "«Connessione» in poi: viene verificato alla prima lettura SNMP riuscita."),
        ],
    },
    {
        "id": "snmpv3",
        "titolo": "SNMPv3 e verifica",
        "blocchi": [
            ("p", "Con «SNMPv3 (utente e chiavi)» al passo «Connessione» si compilano solo "
                  "«SNMPv3 - utente», «SNMPv3 - autenticazione» (SHA o MD5) con la sua chiave e «SNMPv3 - "
                  "cifratura» (AES o DES) con la sua chiave, oppure una credenziale v3 del catalogo. "
                  "La community non serve. Il portale supporta AES-128 e DES, SHA-1 e MD5: "
                  "AES-192/256 e SHA-224/256/384/512 non sono supportati."),
            ("p", "Se la verifica va in timeout con SNMPv3, il portale invia all'apparato una richiesta di "
                  "identificazione senza credenziali e mostra il codice giusto:"),
            ("def", [
                ("SNMP-009 · apparato raggiungibile, credenziali scartate", "la rete funziona: l'apparato "
                 "risponde a SNMPv3 (si vede il suo engine ID) ma ignora la lettura. Quasi sempre è la "
                 "cifratura: protocollo diverso (AES/DES, oppure AES-192/256 sull'apparato) o chiave di "
                 "cifratura errata. Ricontrolla l'utente sull'apparato e reinserisci tutte le chiavi."),
                ("SNMP-010 · nessuna risposta SNMPv3", "l'apparato non risponde nemmeno all'identificazione: "
                 "spento, IP errato, SNMPv3 non attivo, firewall o VLAN che bloccano UDP 161 dal server del "
                 "portale, oppure l'apparato accetta solo gestori autorizzati."),
                ("SNMP-004 · credenziali SNMPv3 rifiutate", "l'apparato risponde con un errore esplicito: "
                 "utente sconosciuto o chiave/protocollo di autenticazione errati."),
            ]),
        ],
    },
    {
        "id": "tabelle",
        "titolo": "Tabelle: anteprima, raggruppa e azioni su più righe",
        "blocchi": [
            ("p", "Un clic su una riga di Stampanti MFC, Monitor SNMP, Consumabili o «Parco MFC» della Centrale apre "
                  "il pannello laterale: stato SNMP, ultima lettura, consumabili con la percentuale, avvisi aperti, "
                  "asset collegato e «Apri la scheda MFC» (o «Apri la scheda del dispositivo»). Le frecce ← → passano "
                  "alla riga prima o dopo, Esc chiude. Ctrl+clic sul nome apre direttamente la scheda."),
            ("p", "«Raggruppa ▾» sopra le tabelle divide le righe per valore di una colonna (stato, contratto, fonte…)."),
            ("ul", [
                "Le caselle a sinistra selezionano le righe; quella in testata le seleziona tutte (solo le visibili), "
                "Maiusc+clic seleziona un intervallo. All'apertura nessuna riga è spuntata; i pulsanti compaiono quando "
                "c'è una selezione, accanto a «N selezionate».",
                "Consumabili: «Leggi ora le selezionate» mette in coda la lettura di quelle MFC (serve «Contatori - "
                "Gestione»); «Prepara richiesta ordine» scarica un CSV con modello, matricola, MFC, consumabile, livello %, "
                "giorni stimati e «Sotto soglia»: per ogni MFC i consumabili al 15% o meno, altrimenti il più basso.",
                "Stampanti MFC: la casella c'è solo sulle MFC senza asset; «Collega gli asset proposti» mostra prima gli "
                "abbinamenti (asset trovato per seriale o IP, «nessuna proposta», «già collegata») e collega solo con "
                "«Conferma i collegamenti», e solo se la proposta non è cambiata nel frattempo.",
                "Letture da confermare: spunta le letture e premi «Conferma le letture selezionate».",
                "Gestisci letture: le righe arrivano a pagine da 100 e si caricano scorrendo; «Elimina selezionate» "
                "chiede conferma.",
                "Discovery: sulle righe «IP diverso» «Correggi gli IP selezionati» scrive su ogni MFC l'IP trovato in rete, "
                "come «Correggi IP» di riga; entrambe restano nel log con l'IP di prima e quello nuovo.",
            ]),
        ],
    },
    {
        "id": "permessi",
        "titolo": "Chi può fare cosa",
        "blocchi": [
            ("def", [
                ("Consultare la riconciliazione", "permesso «Contatori - Consultazione»."),
                ("Caricare, modificare ed eliminare fatture e letture", "permesso «Contatori - Gestione»."),
                ("Impostazioni, profili, discovery, nuovi apparati", "permesso «Contatori - Gestione»."),
                ("Interrogare subito un dispositivo o tutti, «Prova SNMP» e «Test», segnare un calo come spiegato",
                 "permesso «Contatori - Gestione»."),
                ("«Scarica Excel»", "lo stesso permesso della pagina (Gestisci letture: «Contatori - Gestione»)."),
                ("«Apri ticket»", "permesso di aprire ticket IT nel modulo Ticket."),
                ("«Leggi ora le selezionate», «Collega gli asset proposti», «Correggi gli IP selezionati»",
                 "permesso «Contatori - Gestione»; «Prepara richiesta ordine» e il pannello di anteprima con la "
                 "consultazione."),
                ("Creare l'asset da un apparato", "permesso «Contatori - Gestione» e permesso di creazione nel "
                                                  "modulo Asset."),
                ("Vedere CVE, firmware nel SOC e alert", "accesso al Security Center (SOC)."),
            ]),
        ],
    },
]
