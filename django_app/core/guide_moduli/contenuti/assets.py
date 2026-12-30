GUIDA = {
    "slug": "assets",
    "titolo": "Asset e manutenzione",
    "area": "Produzione e operations",
    "sintesi": "Inventario di macchine, impianti e dispositivi IT, interventi, manutenzioni e verifiche periodiche.",
    "parole": "asset macchina macchine inventario manutenzione odl ordine lavoro verifica periodica qr pc stampante",
    "url": "assets:asset_dashboard",
    "prefissi": ("/assets/",),
    "dettaglio": [("Guida completa Asset e manutenzione", "assets:guida")],
    "uso": [
        {
            "id": "trovare",
            "titolo": "Trovare una macchina o un PC",
            "blocchi": [
                ("passi", [
                    "Apri Asset: si apre il cruscotto.",
                    "Clicca «Inventario completo» (area «Inventario» del menu a sinistra) oppure una categoria in «Inventario per categoria».",
                    "Cerca per nome, acronimo (la sigla di riconoscimento, es. DM11, AGV1, MK2: campo «Acronimo» "
                    "della scheda), numero interno, seriale o IP e apri la scheda. Non serve scrivere il nome esatto: "
                    "«dixi 80» trova anche «DIXI80» e «Dixi-80» (spazi, trattini e punti non contano) e le parole "
                    "valgono in qualunque ordine («80 dixi»). Vale per la ricerca in testa al modulo, per gli elenchi "
                    "e per la ricerca rapida delle tabelle. Mentre scrivi nel campo in testa, un gruppo con più di 5 risultati "
                    "mostra «5+»: il numero esatto è in «Tutti i risultati».",
                ]),
                ("p", "Il menu a sinistra è diviso per area: Inventario, Manutenzione e officina, IT e rete (licenze, software, "
                      "indirizzi IP, rack), Inventario per categoria; in fondo «Guida del modulo»."),
                ("p", "Acronimi in blocco: nell'Inventario il chip «Senza acronimo (N)» apre «Proponi acronimi» (serve il permesso di "
                      "modificare gli asset). La pagina propone la sigla già scritta nel nome o nel tag («DM7 - DMG Mori» → DM7); "
                      "sono spuntate solo le proposte sicure, le altre hanno un avviso («Più sigle possibili», «Stessa sigla su N asset», "
                      "«Già usato da un altro asset», «Dispositivo IT: controlla»). Se nome e tag non bastano, la pagina ripete le regole "
                      "degli acronimi già salvati (numero interno, fine del codice asset, nome, prefisso + numero): con almeno 2 esempi "
                      "nella stessa categoria la riga è spuntata, una regola presa da altre categorie ha l'avviso «Regola di altre "
                      "categorie: controlla»; sotto il campo c'è da dove viene la proposta. In «Senza proposta» scrivi la sigla a mano: "
                      "dopo due asset della stessa categoria scritti con la stessa regola, gli altri passano in «Con proposta». "
                      "«Salva gli acronimi spuntati» scrive solo le righe spuntate e non sovrascrive mai un acronimo già inserito."),
                ("p", "Se l'acronimo che scrivi è già di un altro asset attivo compare l'avviso «Acronimo già usato da…»: puoi "
                      "salvare lo stesso. La sigla compare accanto al nome negli interventi e Ctrl+K la trova."),
                ("p", "«Da sistemare» (menu a sinistra, per chi può modificare gli asset) conta gli asset con un difetto: senza "
                      "acronimo, senza reparto, reparto fuori elenco, senza categoria, tipo diverso dalla categoria, macchina senza "
                      "scheda macchina, possibili doppioni (anche nomi di computer scritti diversi: «197397_navigato» e «197397_NAVIGATOR»; l'amministratore degli asset li unisce con «Unisci in «…»»: tutto passa all'asset giusto e il doppione viene eliminato). Un clic sul riquadro li elenca. Da lì: «Correggi N asset» per i reparti "
                      "fuori elenco, «Allinea N asset alla categoria» per il tipo, «Proponi acronimi», «Uniforma nomi» (propone "
                      "«Tipo Marca Modello», salva solo le righe spuntate) e «Aggiorna da Excel» (scarica l'anagrafica, correggi, "
                      "«Carica e confronta», poi «Salva N asset»: aggiorna solo asset esistenti riconosciuti dalla colonna Id)."),
                ("p", "Sotto la scheda dell'asset «Da sistemare» ha altri quattro gruppi. «Confronto con le fonti»: seriale diverso da "
                      "Intune («Usa …»), nome diverso dalle fonti («Chiama «…»»), dismesso ma ancora acceso (visto negli ultimi 15 "
                      "giorni), più dispositivi Intune, dispositivi senza asset («Collega a «…»» se un asset ha lo stesso seriale o "
                      "nome; WatchGuard si ricollega da solo per nome). «Rete»: stesso IP o MAC su più asset, IP che il registro dà a "
                      "un altro asset, VLAN diversa dalla rete /24, PC in uso senza IP. «Assegnazioni»: persona cessata, fermo ma "
                      "assegnato («Togli l'assegnatario»), persona con più PC, reparti diversi. «Coerenza dei dati»: tag e tipo "
                      "diversi («Metti tipo …»), piano di manutenzione fuori posto («Togli da «…»»), senza seriale o seriale finto, "
                      "dati tecnici mancanti, date impossibili, produttore scritto diverso («… → … su tutti»). Ogni correzione resta "
                      "nello storico; «Va bene così» toglie un caso voluto da quel controllo, «Segnala di nuovo» lo rimette."),
                ("p", "«Dalle fonti» (menu a sinistra, accanto a «Da sistemare»): Intune, WatchGuard, Active Directory e SNMP propongono "
                      "i cambi degli asset collegati: nome, seriale, produttore, modello, assegnatario (utente principale di Intune), stato "
                      "(«In uso» non visto da 60 giorni → «In magazzino», tolto da Intune → «Dismesso», in magazzino ma acceso → «In uso») e "
                      "PC da registrare. «Conferma selezionate» o «Scarta selezionate»; nella scheda asset il riquadro «Le fonti dicono». "
                      "Un valore che va in un campo vuoto si applica da solo ed è in «Applicate da sole» e nello storico. "
                      "Anche i dati tecnici: sistema operativo (versione di Windows), RAM (oltre il 10%), disco (solo se Intune vede più spazio: misura la partizione C:), IP nella stessa sottorete, "
                      "dall'agente WatchGuard (solo sottoreti aziendali) e MAC Ethernet di Intune. «Scarta e non chiedere più» toglie "
                      "quel campo di quell'asset dalle proposte; l'amministratore degli asset può dire «Applica sempre» un campo da una "
                      "fonte (suggerito dopo 5 conferme senza scarti; mai per «PC da registrare» e «Stato»). Le regole sono in fondo "
                      "alla pagina, con «Togli»."),
                ("p", "Dal telefono basta inquadrare il QR sulla macchina: si apre la scheda con manutenzioni e documenti."),
                ("nota", "Con il link pubblico attivo, chi non ha login vede solo le cartelle scelte nel pannello QR («Cosa si vede senza login», "
                         "di base solo «Manuali») e carica file sui ticket solo se lì è spuntato."),
                ("p", "Responsabile: un asset non IT (macchina, impianto, carroponte, compressore...) senza una persona assegnata ha come "
                      "responsabile il caporeparto del reparto in cui è installato (Persone → «Reparti, aree e capi»), mostrato con "
                      "«Caporeparto <reparto>»; i co-capi del reparto (gli «Altri responsabili») le vedono come il capo. Una persona "
                      "assegnata a mano vince; gli asset IT si assegnano al dipendente. Per gli asset non IT il campo «Reparto» è "
                      "obbligatorio: il chip «Senza reparto» della lista asset elenca quelli da completare, «Reparti da collegare» "
                      "quelli scritti con un codice o un nome che non è un reparto o un'area (si collegano in Impostazioni → «Reparti e capi»)."),
                ("p", "Chi vede cosa (ruoli attivi): in Ruoli e permessi gli asset sono sei moduli: «Assets · Inventario», "
                      "«Assets · Manutenzione» (piani, da fare, scadenze, panoramica, calendario), «Assets · Interventi», "
                      "«Assets · Verifiche e scadenze», «Assets · Fornitori e contratti», ognuno con il suo ambito sull'azione «vedere», "
                      "e «Assets · IT e rete» (indirizzi IP, rack, catalogo software, licenze, riconciliazione), che si concede o no: "
                      "sono pagine di tutta l'azienda e l'ambito non le restringe. «Tutti» vede tutto; «Propri» i beni "
                      "assegnati a te e gli asset dei reparti che guidi; «Propri e del team» anche quelli delle persone che ti riportano. "
                      "Un piano su più reparti (es. tutti i compressori) si vede se tocca almeno un tuo asset, con le sole scadenze tue. "
                      "Gli interventi assegnati a te si vedono sempre. Sulla mappa officina le altre macchine sono punti grigi. "
                      "Anche i numeri della dashboard Asset (totali, interventi aperti, urgenti, in ritardo, miei, scadenze e verifiche) "
                      "e della dashboard Macchine di lavoro contano solo ciò che vedi, come le liste a cui portano; le "
                      "segnalazioni di manutenzione compaiono solo a chi gestisce i ticket di manutenzione."),
                ("p", "Sotto il cruscotto della scheda, «Lo stesso apparato in» porta alla stampante in Contatori e al dispositivo nel SOC; "
                      "lì trovi la stessa testata dell'asset, con il link «Scheda asset» per tornare."),
            ],
        },
        {
            "id": "registra-insieme",
            "titolo": "Registrare o rinnovare la stessa cosa su più asset in un colpo",
            "blocchi": [
                ("passi", [
                    "Apri la voce da chiudere o rinnovare (Registra della manutenzione o della scadenza, Rinnova della licenza "
                    "o del contratto, oppure Nuova scadenza da un asset).",
                    "Nel riquadro delle voci gemelle scegli il periodo con «scadute o entro» (di partenza 30 giorni) e spunta "
                    "quelle fatte insieme, o «Spunta tutti».",
                    "Salva: il pulsante dice su quante voci parte.",
                ]),
                ("p", "Dove compare: manutenzione → «Stesso piano su altre macchine» (non le manutenzioni a contatore); "
                      "Chiudi intervento → «Stesso intervento su altri asset» (stesso lotto, regola, piano di verifica o "
                      "stesso titolo e tipo; non chi ha checklist obbligatoria o manutenzioni da registrare); "
                      "Scadenze amministrative → «Stessa scadenza su altri asset»; Licenze software → «Rinnova anche» (stesso "
                      "prodotto e produttore); Contratti assistenza → «Rinnova» e «Rinnova anche» (stesso fornitore); Nuova "
                      "scadenza → «Crea anche su…» (stessa categoria, salta chi ce l'ha già)."),
                ("p", "Le gemelle prendono data, note, allegati e nuova scadenza; costi, durate, posti e fermo macchina restano "
                      "solo sulla voce aperta, per non contarli due volte."),
            ],
        },
        {
            "id": "avvisi-asset",
            "titolo": "Vedere tutti gli avvisi di un asset",
            "blocchi": [
                ("passi", [
                    "Apri la scheda dell'asset, tab «Avvisi».",
                    "In cima ci sono gli avvisi aperti, sotto «Chiusi negli ultimi 7 giorni».",
                    "«Apri» porta all'alert del SOC, agli Asset critici o alla scheda lavoro della manutenzione.",
                ]),
                ("p", "Fonti: Manutenzione (scadenze aperte già passate), Rete (asset critico spostato, dismesso di nuovo in rete, "
                      "VLAN o porta diverse dal dichiarato, sparito in orario), SOC (alert sui PC collegati), Sorveglianza (non "
                      "raggiungibile o attenzione). Rete e SOC li vede solo chi ha accesso al SOC; la Sorveglianza chi apre Asset critici. "
                      "Gli avvisi di rete delle ultime 24 ore arrivano anche nella mail del mattino «[Monitoraggio IT]» delle 7:15."),
            ],
        },
        {
            "id": "rete",
            "titolo": "Correggere IP, switch e porta di un PC; vedere chi è collegato a uno switch",
            "blocchi": [
                ("passi", [
                    "Apri la scheda dell'asset, tab «Tecnica e rete».",
                    "Premi «Modifica rete» (o «+ Aggiungi interfaccia» se non ce n'è nessuna).",
                    "Compila IP, MAC, VLAN, Switch (matricola dello switch), Porta SW e Porta patch panel; premi «Salva rete».",
                ]),
                ("p", "Nella scheda dello switch, «Mappa porte dello switch» mostra le porte occupate colorate per VLAN. "
                      "Per collegarlo alle sue porte scegli il «Rack», scrivi il «Membro dello stack» (2 per le porte A0.2.x; vuoto se "
                      "nel rack c'è un solo switch) e premi «Salva collocazione»: le porte senza switch indicato, anche quelle censite dopo, "
                      "vanno allo switch giusto. Il «Prefisso porte proprio» serve solo se diverso da quello del rack."),
                ("p", "Il riquadro «In rete» mostra cosa vedono gli switch: stato, porta adesso, «Di solito» (porta della sorveglianza "
                      "o la più vista in 2 settimane), VLAN vista e dichiarata, presenza 7 giorni per macchine e telecamere (per PC e "
                      "portatili solo a chi vede il SOC) e gli spostamenti confermati da due letture (tenuti 2 anni, anche nello storico). "
                      "«Collega MAC» compare quando la tabella ARP degli switch vede l'IP di un punto rete senza MAC."),
                ("p", "Porta del punto rete (es. A0.2.37) confrontata con quella vista: «Collegato dove dichiarato», «Non è dove "
                      "dichiarato» con «Aggiorna con la porta vista», oppure «Spostamento annunciato» se l'hai cambiata a mano negli "
                      "ultimi 3 giorni (per spostare: prima «Modifica rete», poi l'avviso diventa verde all'arrivo)."),
            ],
        },
        {
            "id": "planimetria",
            "titolo": "Vedere dove si trova una macchina; collocarla sulla planimetria",
            "blocchi": [
                ("p", "Nella scheda della macchina il riquadro «Posizione in officina» mostra la zona ingrandita e il reparto; "
                      "«Pianta intera» apre tutta la planimetria, «Vedi sulla mappa» la mappa officina con lo stato delle macchine."),
                ("passi", [
                    "Dalla scheda premi «Posiziona ora» (o «Sposta»): si apre l'editor con la macchina già scelta.",
                    "Clicca sulla pianta il punto in cui si trova la macchina; usa la rotellina per ingrandire.",
                    "Premi «Salva».",
                ]),
                ("ul", [
                    "Nell'inventario filtrato per categoria la pianta è sopra l'elenco, con i segnaposti numerati come le righe: "
                    "clicca il numero nella riga per trovare l'asset, «Nascondi mappa» per chiuderla.",
                    "La mappa officina si aggiorna da sola ogni minuto: va bene anche su un monitor in reparto.",
                    "Colori dal più grave: allarme CNC, ticket, verifica o scadenza di legge superata, manutenzione scaduta "
                    "da oltre 30 giorni (rosso) o da poco (arancione), intervento aperto, in scadenza, in riparazione.",
                    "La ricerca trova la macchina anche sulle altre piante («Su altre piante» → apre quella pianta).",
                    "«Stampa A3»: la pianta con le macchine numerate e la legenda per reparto, da appendere.",
                    "Sulla mappa ci sono solo macchine collocate e in servizio; il riquadro sopra la pianta conta quelle da collocare.",
                ]),
            ],
        },
        {
            "id": "report",
            "titolo": "Estrarre un report (rete, licenze, costi, schede incomplete)",
            "blocchi": [
                ("passi", [
                    "Apri il «Catalogo report» (icona dei grafici nell'elenco asset, o la scheda «Catalogo report» "
                    "in cima alle pagine dei report) e cerca il report per nome.",
                    "Imposta i filtri; con «Cerca nelle righe» tieni solo le righe che contengono le parole scritte.",
                    "Clicca un'intestazione per ordinare; in «Colonne» scegli cosa vedere; premi «Aggiorna».",
                    "«Scarica Excel» o «Scarica PDF» producono esattamente quello che vedi; «Salva report» lo "
                    "conserva (anche condiviso o inviato via email).",
                ]),
                ("p", "Report disponibili: Inventario per stato e reparto, Qualità dei dati, Parco IT e rete, "
                      "Licenze software, Modifiche di rete e assegnazioni, Scadenze, Costi e ore di manutenzione, "
                      "MFC. In testa a ogni report ci sono riquadri di riepilogo e un grafico."),
            ],
        },
        {
            "id": "guasto",
            "titolo": "Segnalare un guasto",
            "blocchi": [
                ("p", "Per un guasto apri un ticket di manutenzione (modulo Ticket, «+ Ticket MAN») scegliendo la macchina, "
                      "oppure dal QR della macchina."),
                ("p", "Dal QR, «Segnala guasto ora» apre una pagina per il telefono: la macchina è già indicata, "
                      "scegli quanto è urgente e allega fino a 3 foto. La categoria è facoltativa."),
                ("p", "Quando il manutentore crea l'intervento la segnalazione passa a «In carico»; chiudendo l'intervento "
                      "con esito «Risolto» si chiude anche lei."),
            ],
        },
        {
            "id": "manutentori",
            "titolo": "Per i manutentori",
            "blocchi": [
                ("ul", [
                    "«Manutenzione» mostra lo scadenzario unico, dal più urgente.",
                    "In «Da fare», «✓ Fatta oggi» registra con un tap le manutenzioni semplici (interne, senza documento "
                    "obbligatorio): hai 5 secondi per annullare. Con più righe selezionate: scegli «Fatte il» e premi "
                    "«Segna come fatte», oppure «Registra tutte» per aggiungere note e un rapporto unico (vale anche per quelle "
                    "con documento obbligatorio e le esterne). La data può essere anche futura, fino a un anno: vale anche per verifiche periodiche e scadenze amministrative.",
                    "In home, la prima sezione di «Le mie attività» è «Manutenzione»: urgenti, scadute ed entro 7 giorni, da "
                    "registrare lì (serve il permesso «Esegui manutenzioni»).",
                    "«Il mio turno» è la scheda «Il mio lavoro» di Da fare; i KPI sono nella Panoramica, sotto "
                    "«Dettaglio indicatori».",
                    "Ricambi: in un intervento, riquadro «Ricambi usati» → cerca, quantità, «Aggiungi» (la giacenza "
                    "scende subito). La pagina Ricambi si apre da Configurazione → Imposta, in fondo: «Sotto scorta» mostra "
                    "cosa sta finendo. Lì ci sono anche Componenti, Contratti assistenza e Gruppi asset, fuori dal menu "
                    "perché non usati.",
                    "Contatori (ore, km, cicli): si aggiornano dalla scheda asset o dal QR; l'etichetta dice quanto è "
                    "fresca la lettura. Un valore non può scendere: per un azzeramento serve la nota. I piani «a "
                    "contatore» chiedono il valore letto quando si registra la manutenzione.",
                    "Un intervento si registra e si chiude dalla sua scheda; si possono chiudere più interventi insieme.",
                    "Manutenzione straordinaria: «+ Straordinaria» sulla scheda asset apre un ticket con l'asset già scelto "
                    "(ticket IT su PC e server). Ore, costi, fermo e ditta si scrivono nel ticket e, quando è risolto, entrano "
                    "nei costi dell'asset, nei report e nella scheda della ditta come gli interventi.",
                    "La straordinaria è un ticket. I vecchi interventi rimasti aperti: «Panoramica → "
                    "Sistemali», una scelta per riga (trasforma in ticket, rimanda allo Scadenzario, annulla, chiudi). Quelli "
                    "conclusi sono in «Storico», in sola lettura.",
                    "Interventi già presenti: «Chi lo esegue» Interno (già scelto: «Assegnato a» propone la "
                    "squadra manutenzione e il manutentore predefinito) o Esterno («Ditta esterna» obbligatoria: scrivi per "
                    "cercare fra i fornitori; se non c'è, «＋ Nuova ditta» la crea in anagrafica al salvataggio). La "
                    "risoluzione si scrive solo in «Chiudi intervento». Le foto scelte in «Allegati» si vedono subito in anteprima. Ogni intervento, anche già chiuso, si corregge "
                    "con «✎ Modifica» (in testa e nel riquadro Panoramica; su un chiuso anche «Cosa è stato fatto»); "
                    "stato ed esito non cambiano e ogni modifica finisce nel registro dell'intervento.",
                    "Ditte esterne: nell'intervento, anche chiuso, e in «Chiudi intervento» il riquadro «Presenze in azienda della ditta» propone gli "
                    "ingressi della ditta registrati al chiosco della reception; «Collega» li lega all'intervento come prova "
                    "dell'intervento e «Usa nel rapportino» riempie «Tempo impiegato» e chiusura con le ore in azienda. Se l'intervento aperto era Interno e la ditta si riconosce, passa a Esterno con quella ditta "
                    "(guida Fornitori, «Collegare l'ingresso della ditta»).",
                    "«Scheda di lavoro» stampa macchina, dati dell'intervento, note, checklist dell'intervento e, se chiuso, "
                    "esito e «Cosa è stato fatto». Nello Scadenzario la colonna Asset mostra in grande il nome della macchina.",
                    "«Chiudi intervento» è uguale per asset IT e di produzione: «Com'è andata?» (Risolto già scelto, "
                    "Risolto temporaneamente, Non risolto, Non eseguito - annulla), poi Esecuzione (data e ora, "
                    "eseguito da, tempo impiegato, fermo macchina, «Cosa è stato fatto» obbligatorio) e rapportino. "
                    "In cima le foto dell'intervento e della segnalazione (frecce o miniature se sono più di una). "
                    "Il pulsante «Chiudi definitivamente» è in fondo alla pagina, dopo i ricambi. Nelle straordinarie "
                    "non ci sono «Rapporto / documento» e «Altri dettagli»: assegnatario, codici, costi e contratto "
                    "restano quelli già sull'intervento. "
                    "Negli altri interventi giorni di lavoro, codici guasto, costi, contratto e nota sono in «Altri dettagli». Se lo stesso "
                    "intervento è aperto su altri asset, «Stesso intervento su altri asset» li chiude insieme (stesso "
                    "esito, data, esecutore e descrizione; tempo, fermo, costi e allegati solo su quello aperto).",
                    "Chiudendo un intervento nato da una segnalazione, con esito «Risolto» si chiude anche la "
                    "segnalazione (per chi gestisce i ticket di manutenzione, se non c'è un altro intervento aperto); "
                    "con «Risolto temporaneamente» o «Non risolto» la segnalazione non cambia. Il fermo parte da quello "
                    "indicato nella segnalazione.",
                    "Una manutenzione che non si riesce a fare in tempo si rinvia («Rinvia» nella pagina «Registra», "
                    "o trascinandola nel Calendario): la scadenza originale resta e, eseguita, la successiva riparte "
                    "dalla data di esecuzione.",
                    "Dalle verifiche periodiche i rilievi si segnalano senza creare interventi.",
                    "Dalla scheda asset, menu «Altro»: «Dismetti» toglie la macchina dagli elenchi senza perdere lo "
                    "storico (si annulla con «Riattiva»); «Elimina» cancella solo un asset creato per errore, senza storico.",
                    "Le attrezzature PART 145 si marcano con «Rientra in PART 145» nel form dell'asset. La voce "
                    "«PART 145» del menu apre il Dossier PART 145 (processi, contratti, attrezzature, personale, "
                    "scadenze, situazioni aperte, documenti SGI) con export Excel e PDF; se un'attrezzatura cambia stato "
                    "Qualità riceve una mail.",
                    "Scheda di una macchina, scheda «Operatori»: chi è abilitato dalla skill matrix, quanti operativi, "
                    "in addestramento e sospesi, «Uomo solo» con un solo operativo e le soglie di copertura AS/EN 9100. "
                    "Nomi e livelli solo per chi ha accesso alla skill matrix o ai dati HR.",
                    "Nel Dossier la colonna «Controllo» dice come si tiene sotto controllo l'attrezzo (MOE §2.4): "
                    "«Taratura» se ha un piano di taratura, «Manutenzione periodica» se ha altri piani, «A vista» se "
                    "non ne ha. Una taratura scaduta compare tra le situazioni aperte: l'attrezzo va segregato.",
                    "Nel Dossier la sezione «Da sistemare» è in cima con la priorità (Alta / Media); i riquadri in "
                    "testa sono rossi, ambra o verdi e portano alla sezione; una sola ricerca filtra tutte le sezioni. "
                    "Il menu «↓ Scarica» ha Dossier PDF ed Excel, «Strumenti tarati» (Excel, da comunicare "
                    "all'organizzazione di manutenzione) e «Controllo semestrale» (PDF per reparto da firmare, MT CN 17).",
                    "«Pronti per l'audit», nel Dossier PART 145 e nelle sezioni dei processi con macchine qualificate: "
                    "ogni requisito della procedura con la prova trovata nel portale e l'esito Pronto, Da completare "
                    "o Manca.",
                    "«↓ Scarica» › «Fascicolo per il cliente» (permesso MOD.128): PDF di un periodo con stato delle "
                    "macchine, verifiche con misure, manutenzioni, interventi e rapporti allegati; personale solo in "
                    "numeri. Prima di inviarlo rileggi titoli degli interventi, motivi e allegati: escono come scritti.",
                    "Una manutenzione che è la verifica di qualifica di una macchina (MOD.161) si chiude solo con "
                    "misure e strumento: il portale crea il rapporto, lo allega e aggiorna la qualifica.",
                    "Il Dossier mostra anche, a chi ha il permesso del modulo, la formazione richiesta dai processi "
                    "(MOD.128) e gli audit interni Part 145 (Sistema di gestione).",
                    "Nel Catalogo report, area «Qualità e PART 145»: tarature delle attrezzature, da sistemare, scadenze.",
                    "Scheda del mezzo, riquadro «Chi può usarlo»: le persone con l'abilitazione chiesta dalla categoria "
                    "(es. Carrelli elevatori → carrellista), con la scadenza; chi l'ha scaduta è segnato. La categoria si "
                    "collega all'abilitazione in Anagrafica › Qualifiche, riquadro «Serve a».",
                    "Le voci accanto a «PART 145» (es. «P11TF12») sono le sezioni dedicate dei processi qualificati: "
                    "nascono dalla spunta «Crea sezione dedicata» nella modifica del processo (MOD.128). Pagina "
                    "impaginata come il Dossier PART 145, con solo le parti che il processo usa: da sistemare, "
                    "scadenze, macchine qualificate con ultima verifica MOD.161, utensili critici, Technical Plan, "
                    "utensili in uso (MOD.176) e, con il permesso MOD.128, persone e formazione. «↓ Scarica» la dà "
                    "in PDF o in Excel; con una ricerca in corso anche solo le righe trovate. Nelle scadenze, rosso "
                    "= già scaduta, giallo = entro 30 giorni.",
                    "In testata della scheda asset ogni processo qualificato MOD.128 mostra lo stato della qualifica "
                    "della macchina (verde qualificata, ambra in scadenza, rosso sospesa, da valutare o scaduta) e "
                    "porta alla sua scheda nel processo. Chiudendo un intervento correttivo o da ticket su una macchina "
                    "qualificata compare l'avviso: alla chiusura passa a «Da valutare» e Qualità decide se riqualificarla.",
                    "Nei Documenti della scheda si caricano anche intere cartelle con sottocartelle e video .avi: "
                    "i file non ammessi vengono scartati ed elencati, gli altri entrano.",
                    "Alla chiusura di un ticket collegato all'asset i suoi allegati validati arrivano da soli in "
                    "«Interventi» › «Ticket <numero>» (sono copie: si spostano o eliminano come gli altri documenti).",
                    "Per eliminare più file insieme (chi gestisce le cartelle documento): spunta i file nella prima colonna "
                    "(o «Seleziona tutti i file di «…»») e premi «Elimina N file» nella barra di «Sposta»; il portale chiede conferma. "
                    "Nella scheda, Manutenzione › «Interventi straordinari» elenca solo straordinarie e ticket: le manutenzioni "
                    "programmate stanno nei piani e si registrano da «Scadenze».",
                    "«+ Aggiungi cartella» nei Documenti crea di base una cartella «Solo questo asset» (segnata «solo qui»); "
                    "gli amministratori asset possono scegliere «Tutta la categoria». "
                    "In Impostazioni → Cartelle documento «Per chi vale» → «Solo <asset>» crea la cartella per un solo asset; "
                    "la tabella «Cartelle di un solo asset» della categoria le elenca con Rinomina e Disattiva/Riattiva.",
                    "In testata della scheda asset «Registra ▾» elenca cosa si può registrare su quella macchina: manutenzioni, "
                    "scadenze amministrative, verifiche degli impianti collegati all'asset e nuovo intervento straordinario. "
                    "Anche le righe di «Scadenze di questo asset» hanno «Registra».",
                    "Verifiche periodiche: l'elenco è per scadenza. «Registra» apre una finestra (rapportino, data, esito; ditta e "
                    "tecnico dell'ultima volta). «Registra più PDF»: trascini i rapportini e il portale propone verifica e data dal "
                    "nome del file. «Stampa» fa il foglio per il tecnico, anche di più verifiche spuntate in un PDF solo. Una "
                    "checklist senza voci elenca gli asset (es. tutte le scale).",
                    "Verifiche periodiche → «Registra»: la «Visita della ditta» propone gli ingressi del "
                    "fornitore dal GuestPortal (da tre giorni prima a un giorno dopo la verifica; quelli del giorno già spuntati) "
                    "e alla registrazione li collega alla verifica. Dalla verifica registrata si collegano anche dopo.",
                    "Una verifica può adempiere una scadenza amministrativa (es. verifica SAT): campo «Scadenza amministrativa "
                    "che adempie» nella verifica. Registrando la verifica la scadenza si rinnova da sola, con la stessa data e i "
                    "documenti; nei calendari e negli scadenzari compare una volta sola, con «Registra» che apre la verifica.",
                    "Scadenze amministrative → «Sposta nei piani» (chi configura i piani): le scadenze diventano piani di "
                    "manutenzione di tipo «Scadenza amministrativa» (un piano per titolo, un'applicazione per asset, ogni N "
                    "mesi dalla scadenza teorica). Anteprima con «Doppione di un piano» (stesso titolo: fa fede il piano), «Forse "
                    "doppione» (stessa sigla: scegli tu), «Senza periodicità» (mesi oppure «una volta sola»), «La tiene la "
                    "verifica impianto» e «Resta nel registro». Niente si cancella.",
                    "Le scadenze amministrative nuove nascono nei piani e si registrano come le altre manutenzioni, con "
                    "documento obbligatorio, costo, durata, numero e data del documento. Scadono anche a macchina ferma. "
                    "Registrando una verifica impianto si chiudono insieme con «Adempimenti nei piani da registrare insieme».",
                    "Verifiche periodiche → «Impianti»: ogni impianto ha la sua scheda con stato, verifiche, rilievi aperti, "
                    "fascicolo documenti con scadenza, asset collegati, ditte, storico e costi. Verifiche e documenti in "
                    "scadenza arrivano nella mail promemoria; nella scheda asset c'è «Impianti e verifiche».",
                    "Categoria, asset e impianto con lo stesso nome (es. «Impianto elettrico») sono una voce sola nel menu: "
                    "apre la scheda dell'asset, con le verifiche nella linguetta «Verifiche». In «Modifica impianto» la «Categoria di asset» "
                    "porta nell'impianto tutti i suoi asset.",
                    "Registrando una verifica, il campo «Scadenze amministrative da chiudere e rinnovare» chiude e "
                    "rinnova anche altre scadenze (es. certificati dello stesso asset): ognuna prende la data e i documenti "
                    "della verifica e passa alla prossima data (sua periodicità, altrimenti quella della verifica).",
                    "Scadenzario della manutenzione: scheda «Verifiche impianti» e «Registra» su ogni scadenza amministrativa e "
                    "verifica. In «Da fare» il blocco «Scadenze amministrative e verifiche impianti» mostra quelle scadute o "
                    "entro 30 giorni.",
                ]),
            ],
        },
        {
            "id": "mtconnect",
            "titolo": "Stato reale delle CNC (collector OPC UA, MTConnect) sulla mappa officina",
            "blocchi": [
                ("passi", [
                    "Apri la mappa officina: le CNC collegate hanno il pin quadrato con l'anello dello stato "
                    "(verde in lavoro e gira, giallo ferma, rosso in allarme); in alto «CNC collegate» conta quante sono in lavoro.",
                    "Clicca la macchina: il pannello CNC mostra torretta luminosa, stato e da quanto, programma, modo, esecuzione, pezzi, "
                    "ore in lavoro e utilizzo di oggi, la linea del giorno (00–24 colorata per stato) e gli allarmi del controllo.",
                    "Nella colonna a destra il «Quadro CNC» riassume tutte le CNC della pianta: un clic apre la macchina.",
                    "Elenco di tutte le macchine collegate, con stato e contatori: Configurazione → «Macchine collegate».",
                    "Scheda della macchina, scheda Panoramica: riquadro «Stato della CNC» con stato e da quando, ore in lavoro di oggi, "
                    "programma, pezzi, avvisi e allarmi e gli ultimi 10 cambi di stato con la durata.",
                ]),
                ("p", "Le DMG MORI arrivano dal collector OPC UA dell'officina (a ogni cambio di stato e almeno ogni minuto); "
                      "le macchine con un agent MTConnect si leggono ogni 2 minuti. «Dato non aggiornato» = nessuna lettura negli "
                      "ultimi 15 minuti (collector o agent fermo): in quel caso la macchina non conta come in allarme."),
                ("p", "«Non leggibile» = la macchina risponde ma non dà lo stato: per esempio un controllo Heidenhain senza "
                      "l'opzione software #18 (DNC) o la libreria Fanuc Fwlib mancante sul PC del collector. Il motivo è scritto "
                      "in «Macchine collegate»; nel report di utilizzo conta come ore offline."),
                ("p", "Se il portale resta fermo, il collector tiene i cambi di stato in coda e li manda in ordine appena il "
                      "portale torna raggiungibile: i periodi di stato non hanno buchi e un reinvio non li duplica."),
            ],
        },
        {
            "id": "rete-rack",
            "titolo": "Dividere la rete per rack e vedere gli switch di ogni armadio",
            "blocchi": [
                ("passi", [
                    "Apri Asset → «Rack e switch» e premi «+ Nuovo rack»: Codice, Nome, «Prefisso porte switch» (es. A0) "
                    "e «Prefisso patch panel» (es. Q0); premi «Crea rack».",
                    "Apri il rack e premi «+ Aggiungi apparato»: scegli un asset già censito oppure compila «Nuovo, non ancora censito». "
                    "Indica il tipo (solo uno Switch prende le porte del rack; firewall, SAN/NAS e server no) e, se diverso da quello "
                    "dedotto, il numero di porte. Il «Membro dello stack» (1, 2, 3… = porte A0.1.x, A0.2.x…) serve solo agli stack.",
                    "Per correggere usa «Modifica» sotto l'apparato; «Togli dal rack» lo lascia censito.",
                    "Torna su «Rack e switch»: ogni rack elenca i suoi switch con le porte servite (A0.1, A0.2…) e i dispositivi collegati; "
                    "un clic sul rack mostra il frontale di ogni switch.",
                ]),
                ("p", "In cima il riepilogo: i riquadri gialli «Punti rete senza switch» e «Apparati senza rack» portano agli elenchi da sistemare "
                      "(accanto a ogni apparato scegli il rack e premi «Colloca»). «Su uno switch sbagliato» raccoglie i dispositivi rimasti su uno switch "
                      "dismesso o scritto a mano: scegli quello giusto e premi «Sposta i selezionati». Nella pagina del rack la colonna «Cosa manca» spiega perché un punto rete non arriva a uno switch. "
                      "Nella scheda di un PC il percorso è Rack → Switch → Porta SW → Porta patch panel."),
                ("p", "PC o notebook con cavo e Wi-Fi: nella sua scheda, tab «Tecnica e rete», «Modifica rete», una riga per ogni "
                      "collegamento («Cavo (LAN)» o «Wi-Fi») con IP e MAC propri. Il Wi-Fi non occupa porte dello switch."),
            ],
        },
        {
            "id": "rete-indirizzi",
            "titolo": "Indirizzi IP e dispositivi non censiti (DHCP e DNS)",
            "blocchi": [
                ("passi", [
                    "Apri Asset → «Indirizzi IP» (o Security Center → Dispositivi → «Rete (IP)»): una riga per indirizzo, letta ogni ora "
                    "dal DHCP e dal DNS di Windows Server e incrociata con switch, WatchGuard e Intune.",
                    "I riquadri in testa contano Indirizzi attivi, Non censiti, Da collegare, Senza antivirus e DNS da pulire: un clic = quel filtro.",
                    "Gli ambiti DHCP hanno un anello con l'occupazione: rosso «Quasi pieno» dal 90%; «Disattivato» = non assegna indirizzi.",
                    "«Non censiti»: nessun asset riconosce MAC, IP o nome; contano anche gli IP fissi presenti solo nel DNS. "
                    "Premi «Crea asset»: il modulo arriva già compilato (nome, IP, MAC, switch e porta) e l'indirizzo resta collegato.",
                    "«Da collegare»: il portale propone l'asset (con il motivo); premi «Conferma» sulla riga. «Scollega» lo stacca.",
                    "«Senza antivirus»: WatchGuard lo vede senza agente, o è un PC del registro assente da WatchGuard e Defender.",
                    "La colonna «Switch» dice switch, porta e VLAN dove si vede il MAC: serve a trovare fisicamente un dispositivo.",
                    "La colonna «Che cos'è» dice il tipo probabile (PC, stampante, macchina, telecamera, telefono…) e da dove viene: "
                    "categoria dell'asset, Intune o WatchGuard, produttore del MAC (elenco IEEE nel portale) o MAC privato. "
                    "I pulsanti «Che cos'è» sotto la ricerca filtrano per tipo; il riquadro «Tipo da riconoscere» conta quelli senza indizi. "
                    "«Correggi» cambia il tipo a mano per quel MAC (chi modifica gli asset o configura il SOC); «automatico» lo riporta al calcolo.",
                ]),
                ("p", "Il riconoscimento usa il MAC del punto rete dell'asset, i MAC di Intune e WatchGuard, l'IP e il nome (anche se lo "
                      "stesso nome è già collegato in Intune, WatchGuard o nel SOC). Un indirizzo collegato compare nella riga «Visto da» "
                      "della scheda asset come fonte «Rete» e fa trovare la porta dello switch. I pulsanti «Excel» e «PDF» scaricano le righe mostrate; il PDF ha in cima i numeri e in fondo gli ambiti DHCP."),
            ],
        },
    ],
    "admin": [
        {
            "id": "archivio-documenti",
            "titolo": "Archivio documenti: peso, foto, copie doppie, file orfani",
            "blocchi": [
                ("ul", [
                    "Impostazioni asset → «Archivio documenti»: numero di documenti, peso reale, spazio su disco, sovrappeso "
                    "della vecchia cifratura e foto JPEG oltre 800 KB.",
                    "«Avvia ottimizzazione» gira in background a lotti brevi, un documento alla volta: riscrive i file nel "
                    "formato cifrato nuovo (a blocchi, senza il 33% in più e senza caricare il file intero in memoria), li "
                    "sposta nella cartella dell'asset su disco, salva peso e impronta. Con «Riduci anche le foto già caricate» "
                    "riduce le foto come al caricamento: l'originale non si conserva. Ogni copia nuova viene riletta dal disco e confrontata con l'originale: il vecchio file si cancella solo se coincidono, altrimenti resta e il documento compare tra gli errori. «Ferma» lo interrompe; il fatto resta.",
                    "«Copie doppie»: stesso file sullo stesso asset; resta il primo caricato. Si vedono solo i documenti con "
                    "l'impronta (dopo l'ottimizzazione tutti).",
                    "«File orfani»: file su disco senza documento, più vecchi di un'ora. Da ora eliminare un documento o un "
                    "asset toglie anche i file.",
                ]),
            ],
        },
        {
            "id": "permessi",
            "titolo": "Chi vede cosa: i moduli Assets nei ruoli",
            "blocchi": [
                ("ul", [
                    "In Ruoli e permessi → «Matrice dei ruoli» gli asset sono sei righe, ognuna con le sue azioni e il suo "
                    "ambito: «Assets · Inventario», «Assets · Manutenzione», «Assets · Interventi», «Assets · Verifiche e scadenze», "
                    "«Assets · Fornitori e contratti» (fornitori della manutenzione e contratti di assistenza, con i costi), "
                    "«Assets · IT e rete» (indirizzi IP, rack e switch, catalogo software, licenze, riconciliazione dei dispositivi).",
                    "«IT e rete» sono pagine di tutta l'azienda: l'ambito non le restringe, chi ha la riga le vede intere. A un "
                    "caporeparto si lascia vuota. Al primo aggiornamento la ricevono solo i ruoli con l'Inventario su «Tutti»; "
                    "«Fornitori e contratti» parte uguale alla Manutenzione di ogni ruolo.",
                    "L'ambito si sceglie sull'azione «vedere»: «Propri» = beni assegnati alla persona e asset dei reparti che guida; "
                    "«Propri e del team» = in più quelli delle persone che le riportano nell'organigramma; «Tutti» = tutto.",
                    "Esempio caporeparto: Inventario, Manutenzione, Interventi e Verifiche «Propri» (beni, piani, scadenze e "
                    "interventi solo delle sue macchine), Fornitori e contratti e IT e rete vuoti. Si salva con «Salva matrice».",
                    "Un piano su più reparti (es. tutti i compressori) lo vede chi ha almeno una delle sue macchine, con le sole scadenze sue. "
                    "Gli interventi assegnati a una persona li vede sempre, anche fuori ambito.",
                    "L'ambito vale anche per allegati delle manutenzioni e degli interventi, documenti e componenti degli asset, "
                    "Storico, Panoramica (tessere, «Prossime scadenze», sintesi per la direzione) e adempimenti in «Da fare»: "
                    "un link a un record di un asset fuori ambito risponde «accesso negato». «Togli dall'intervento» e "
                    "«Distribuisci sul giorno» valgono solo per gli asset del proprio perimetro, come «Aggiungi all'intervento».",
                    "Al primo aggiornamento ogni ruolo ha sui tre moduli nuovi le stesse impostazioni che aveva su «Assets e manutenzione»: "
                    "niente cambia finché non modifichi la matrice. Le Impostazioni del modulo restano sulla riga Inventario.",
                    "Il perimetro di un caporeparto viene dal campo «Reparto» degli asset non IT: per questo è obbligatorio. "
                    "In lista asset il chip «Senza reparto» elenca quelli da completare.",
                    "Il reparto scritto sull'asset deve essere il nome di un reparto o di un'area (Persone → «Reparti, aree e capi»). "
                    "Codici e nomi storici («LOG», «TNC», «rettifiche», «mag 2») si collegano una volta in Impostazioni asset → "
                    "«Reparti e capi»: il testo dell'asset resta com'è (è anche il luogo), il collegamento dice a quale unità appartiene. "
                    "La scheda mostra per ogni testo quanti asset ha, lo stato («Da collegare», «Unità senza capo», «Collegato a…», "
                    "«Nome del portale») e il capo che ne risponde; per alcuni propone l'unità, da confermare con «Salva».",
                    "Capo e co-capi: le macchine di un reparto le vedono con «Propri» il capo e gli «Altri responsabili» del reparto "
                    "(o dell'area). Un'area senza responsabile proprio segue capo e co-capi del suo reparto.",
                ]),
            ],
        },
        {
            "id": "planimetrie",
            "titolo": "Preparare la planimetria dell'officina",
            "blocchi": [
                ("ul", [
                    "Editor planimetrie (mappa officina → «Apri editor mappa»): carica la pianta in PNG, JPG o PDF (prima pagina).",
                    "«Ruota» raddrizza una pianta di traverso; «Ritaglia» e «Margini automatici» tolgono i bordi inutili. "
                    "Reparti e macchine seguono la pianta; le macchine fuori dal ritaglio tornano «da collocare».",
                    "Disegna i reparti e scrivi il codice reparto uguale al campo reparto delle macchine.",
                    "Reparto a «L» o di forma irregolare: «Reparto a punti», poi clicca i vertici uno dopo l'altro e chiudi cliccando "
                    "il primo punto (verde), con Invio o con «Chiudi reparto» (Backspace toglie l'ultimo punto, Esc annulla). "
                    "Un reparto selezionato mostra i punti bianchi da trascinare e un quadratino a metà di ogni lato per aggiungere un punto; "
                    "un punto selezionato si toglie con Canc o «Togli il punto selezionato». «Forma libera» trasforma un rettangolo in punti, "
                    "«Torna rettangolo» fa il contrario.",
                    "Una sola planimetria per categoria è «Attiva»: le altre restano bozze finché non le pubblichi.",
                    "Nuova versione della stessa pianta: «+ Nuova planimetria» con la stessa categoria e la casella "
                    "«Copia reparti e macchine da …» per non ricollocare tutto.",
                    "L'elenco macchine distingue «Da posizionare» (su nessuna pianta) da «Su altre piante»; "
                    "«Togli i segnaposti» elimina quelli creati in automatico e mai collocati.",
                    "Scheda «Reparti» → «Proponi i reparti»: un riquadro attorno alle macchine collocate di ogni reparto che non ne ha uno; "
                    "controlla e salva. I reparti servono anche alla mappa di calore degli incidenti.",
                    "«Togli dalla mappa» toglie una pianta doppia o non usata dalla mappa officina senza cancellarla (resta bozza).",
                    "Ogni collocazione o spostamento finisce nella timeline della macchina (etichetta PLANIMETRIA) con data e autore.",
                    "«Leggi planimetria» (in alto nell'editor): legge le sigle scritte sulla pianta e propone dove collocare gli asset. "
                    "Abbina numero interno («-233-» = «Int.233»), tag, matricola e la sigla nel nome («DM7»); i nomi dei reparti "
                    "(«CN5») non contano. Meglio caricare il PDF stampato dal disegno (anche dal DWG): testi veri e posizioni esatte. "
                    "Senza PDF legge l'immagine con il riconoscimento del testo.",
                    "Nelle proposte: «Da collocare», «Sposta (ora altrove)», «Già qui» (entro il 3%). Sono spuntate solo quelle sicure; "
                    "quelle dell'«AI locale», le sigle lette in più punti e gli spostamenti molto lunghi vanno controllati. "
                    "«Colloca i selezionati» scrive le posizioni; «Usa questa pagina come immagine della planimetria» crea invece una "
                    "nuova versione non attiva (reparti e macchine copiati) da pubblicare con «Pubblica come attiva».",
                    "Le sigle lette ma non abbinate sono elencate in fondo: se una è il numero interno di un asset, scrivilo nella sua scheda e rileggi.",
                    "Legenda: il riquadro con «LEGENDA», il cartiglio e gli elenchi «sigla descrizione» non contano come posizioni. "
                    "Dalla legenda la lettura prende il tipo dal colore del simbolo («rosso = bruciatori»), il costruttore delle sigle "
                    "(colonna «Costruttore») e la descrizione («T1 Piazzale uffici»): se il costruttore o il tipo non corrispondono alla "
                    "scheda la proposta ha un avviso rosso e non è spuntata. Funziona anche sui PDF senza testo (scritte convertite in linee) "
                    "e sulle pagine ruotate.",
                    "La lettura cerca solo le categorie della pianta: quelle scelte in «Livello e scala», altrimenti quelle dei tipi in legenda, "
                    "altrimenti quelle delle macchine già collocate. Così il «10» di un differenziale non diventa la macchina Int.10.",
                    "«Sulla pianta ma non in anagrafica»: le sigle senza asset si possono creare da qui (n. interno «Int.» + sigla, nome e "
                    "categoria modificabili, costruttore e descrizione dalla legenda), già collocate in quel punto. "
                    "«Reparti scritti sulla pianta»: i nomi di reparto letti diventano riquadri da rifinire; sono spuntati solo quelli con un "
                    "contorno disegnato tutto loro. «Applica le scelte» fa tutto insieme.",
                    "«Sistema le piante» (dalla mappa o dall'editor): riunisce le vecchie piante sulla principale, conferma insieme "
                    "le posizioni lette dai PDF, collega le aree ai reparti e porta le verifiche impianti sulla mappa. Lo fa il "
                    "portale ogni notte, o subito con «Sistema da solo»: alle persone restano i casi dubbi.",
                    "«Importa planimetrie» (in alto nell'editor): scegli la pianta base e carica insieme tutti i PDF "
                    "delle piante di servizio. Ogni PDF diventa una pianta, livello della base, allineata da sola sui muri "
                    "(verde = combacia, giallo = da controllare, rosso = da allineare a mano in «Livello e scala»), con le "
                    "categorie lette dalla legenda. Poi «Valida asset» rilegge il PDF salvato e mostra gli asset riconosciuti: "
                    "togli la spunta a quelli sbagliati e premi «Valida e colloca». Ricaricare lo stesso file aggiorna la "
                    "pianta che ne era nata; «Scarta» cancella una pianta importata non ancora validata.",
                    "«Da associare a mano»: le sigle lette ma non abbinate da sole («?» arancione sulla pianta) dicono perché "
                    "(più asset con la stessa sigla, asset di un'altra categoria, nessun asset). Scegli l'asset dall'elenco o "
                    "cercalo per nome, n. interno, tag o matricola: la riga si spunta da sola. Per un asset che sulla pianta non è "
                    "scritto premi «Aggiungi un asset a mano» e clicca nel suo punto. Tutto si applica con «Valida e colloca».",
                    "Sulle piante di servizio la lettura propone da creare solo le sigle con il simbolo colorato o citate "
                    "in legenda: i nomi di reparto («CN5») e i numeri delle macchine del disegno di fondo («-233-») no. "
                    "Su un livello non propone reparti: si disegnano sulla pianta base.",
                    "«Livello e scala» (in alto nell'editor): una pianta di servizio (condizionatori, differenziali, telecamere...) diventa un "
                    "livello di una pianta base. Scegli la pianta base, poi clicca lo stesso punto sulle due piante e un secondo punto lontano "
                    "(punto 1 sul livello, 1 sulla base, 2 sul livello, 2 sulla base): anche piante ruotate o in scala diversa tornano allineate. "
                    "L'anteprima sovrappone il livello trasparente alla base.",
                    "Sulla mappa della pianta base i livelli sono pulsanti colorati sotto «Livelli»: si accendono e spengono, la scelta resta "
                    "sul tuo browser; «Stampa A3» stampa i livelli accesi con la legenda (con «&solo=1» nel link solo il servizio). "
                    "Una nuova versione della pianta base si porta dietro i livelli con l'avviso «allineamento da verificare».",
                    "Scala reale (sempre in «Livello e scala»): clicca i due estremi di una quota nota e scrivi i metri. Sulla mappa compare "
                    "«Misura» (due clic = distanza) e la scheda del reparto mostra i metri quadri.",
                    "Copertura: con le categorie scelte, «Livello e scala» mostra quanti asset in servizio di quelle categorie sono collocati "
                    "e l'elenco dei mancanti.",
                    "Verifiche di legge sulla mappa: collega le macchine (es. i carroponti) al piano in Manutenzione → Verifiche periodiche, "
                    "campo «Asset coinvolti»; senza collegamento la mappa non le vede.",
                ]),
            ],
        },
        {
            "id": "config",
            "titolo": "Configurazione",
            "blocchi": [
                ("ul", [
                    "Asset → «Impostazioni»: categorie, menu laterale, piani di manutenzione.",
                    "Impostazioni → Configurazione → «Squadra manutenzione»: il ruolo del portale con i manutentori "
                    "interni (di serie «Manutenzione»; persone messe a mano nel ruolo o ricevute dall'organigramma) e il "
                    "manutentore predefinito degli interventi «Interno». Con «Nessuno», «Assegnato a» elenca tutti gli utenti attivi.",
                    "Impostazioni → «Codici guasto»: problema, causa e rimedio per la chiusura degli interventi "
                    "(senza categoria = validi per tutti). Un codice usato non si elimina: si disattiva.",
                    "Impostazioni → «Studio inventario»: campi personalizzati, valori delle liste, pulsanti della scheda, "
                    "dati del dettaglio asset e strumenti della lista (prima nello «Studio amministratore» della lista).",
                    "Impostazioni → categorie → «Famiglia tecnica»: decide il tipo degli asset della categoria (es. «Macchina di "
                    "lavoro» per farli comparire tra le Macchine di lavoro). Cambiandola e salvando, cambiano tipo anche gli asset "
                    "già nella categoria (il messaggio dice quanti); non quelli delle sottocategorie, che hanno la loro famiglia, "
                    "né i prodotti chimici.",
                    "Da sistemare → «Riordina categorie» (solo amministratori): per ogni categoria famiglia tecnica, asset con un "
                    "altro tipo e categorie dal nome simile. «Cambia» imposta la famiglia, «Allinea» porta gli asset al tipo della "
                    "categoria, «Unisci» sposta asset e sottocategorie in un'altra categoria e disattiva quella vuota. Il primo "
                    "clic mostra cosa succede, il secondo conferma.",
                    "Inventario → «Modifica in blocco»: «Seleziona tutti i N risultati» estende la selezione a tutto il filtro "
                    "(fino a 5.000 asset); «Anteprima» mostra il «prima → dopo», poi «Applica a N asset». Il tipo non si cambia a "
                    "mano: segue la categoria.",
                    "Dopo aver cambiato le categorie, rigenera il menu laterale con il comando sync_sidebar_categories.",
                    "Il numero interno si assegna solo a mano («Assegna progressivo»).",
                    "Le scadenze amministrative (revisioni, verifiche di legge, certificati, garanzie) sono separate dai "
                    "piani di manutenzione. Con «Si ripete ogni (mesi)» basta una voce: «Registra» la rinnova da sola, "
                    "dalla scadenza teorica (una scadenza al 31/12 resta al 31/12 anche se registrata prima o dopo; "
                    "con molto ritardo salta alla prima data non ancora passata), come i piani amministrativi. "
                    "Se la stessa scadenza (stesso titolo e tipo) è aperta su altri asset, la finestra "
                    "«Registra» li propone (filtro «scadute o entro», da 7 giorni a un anno, di partenza 30): spuntati, si registrano insieme con la stessa data, note, prossima scadenza "
                    "e allegati (costo e durata solo sulla voce aperta). "
                    "Le esecuzioni registrate si ritrovano in Manutenzione → «Storico» (o «Svolte →» nelle pagine Scadenze). "
                    "Le manutenzioni finite nel registro si spostano nei piani con il comando "
                    "riordina_scadenze_amministrative (prima in prova, poi con --apply; --mesi \"Titolo=12\" per i "
                    "titoli senza serie).",
                    "«Dismetti / riattiva asset» ed «Elimina asset (senza storico)» sono già concessi ai ruoli della "
                    "manutenzione; ad altri ruoli si danno da Amministrazione → Accessi.",
                    "Un piano va applicato ai singoli asset che lo fanno davvero, non a un'intera categoria. Per allineare "
                    "i piani allo scadenziario X-MINE c'è il comando riallinea_manutenzioni_xmine (prima in prova, "
                    "poi con --applica).",
                    "Piani → apri il piano → «Elimina piano»: la pagina elenca tutto ciò che è collegato (applicazioni, "
                    "scadenze aperte, manutenzioni eseguite, documenti, rinvii, interventi, visite ditta, regole del vecchio motore, "
                    "personalizzazioni, requisiti MPQ, checklist) e cosa succede a ognuno. «Sposta tutto su un altro piano» "
                    "passa applicazioni, scadenze e storico al piano scelto (se c'è già la stessa applicazione o la stessa "
                    "scadenza aperta usa quella; si ferma se una manutenzione eseguita o annullata ha stesso asset e data di "
                    "una del piano scelto). «Cancella tutto» toglie piano e storico; gli interventi restano. Per confermare si "
                    "scrive il nome del piano.",
                ]),
                ("p", "Tutti i dettagli sono nella guida completa (collegamento in cima)."),
            ],
        },
        {
            "id": "licenze-m365",
            "titolo": "Abbonamenti Microsoft 365 nelle licenze",
            "blocchi": [
                ("p", "Ogni mattina alle 06:40 il portale legge gli abbonamenti Microsoft 365 e tiene una licenza per abbonamento in "
                      "«Licenze software» (categoria Office, riferimento m365:…): posti acquistati, posti usati, stato e, se Microsoft la "
                      "fornisce, la scadenza. Nome, assegnatario e note restano quelli scritti nel portale; le licenze inserite a mano non "
                      "vengono toccate. Permessi Graph Organization.Read.All e, per le date, LicenseAssignment.Read.All. "
                      "Prova dal terminale: m365_licenze --prova."),
            ],
        },
        {
            "id": "rischio_asset",
            "titolo": "Capire il rischio di un PC o server",
            "blocchi": [
                ("p", "La Panoramica dell'asset, per chi vede il SOC, ha il riquadro «Rischio»: alto per CVE gravi o sfruttate e sistema fuori supporto; "
                      "medio per altre CVE, supporto in scadenza entro 90 giorni, backup fallito o vecchio, server senza backup. "
                      "«Nessun problema noto» non vuol dire al sicuro: sotto dice quanti programmi non sono controllati."),
                ("p", "Il riquadro segnala anche i programmi della dotazione attesa che mancano (Catalogo software › Dotazione attesa), gli "
                      "accessi di account amministratore negli ultimi 30 giorni letti dal Registro log (alto se l'account è di una persona "
                      "cessata) e l'hardware da sostituire o da pianificare (età, garanzia, RAM, disco, ticket: scheda «Hardware a fine vita» "
                      "in Inventario software; età da Data acquisto, garanzia dal campo Fine garanzia della scheda asset). Hardware e "
                      "account amministratori sono due tessere nella griglia del riquadro; i motivi sotto hanno un'icona per livello "
                      "(triangolo rosso, cerchio giallo, cerchio vuoto per le note). In «Hardware a fine vita» i quattro contatori in cima "
                      "filtrano la tabella e la colonna Età è una barra con i segni a 5 e 6 anni; nel Catalogo software ogni regola della "
                      "dotazione ha la barra di copertura e i PC mancanti come etichette cliccabili."),
                ("p", "Nel Catalogo software l'etichetta «nuovo dal gg/mm» e il filtro «Nuovi» segnano i programmi comparsi per la prima "
                      "volta negli ultimi 14 giorni e ancora senza decisione: il SOC apre un alert per programma, che si chiude quando lo "
                      "classifichi. In Dispositivi del SOC «Apri il piano di aggiornamento» crea un caso con un'attività per ogni PC con "
                      "Windows fuori supporto o in scadenza; le attività si spuntano da sole quando il PC passa a una release supportata."),
            ],
        },
        {
            "id": "riconciliazione_inventario",
            "titolo": "Trovare i PC senza asset e gli asset senza inventario",
            "blocchi": [
                ("passi", [
                    "IT e rete › Licenze software o scheda asset › Riconciliazione dispositivi IT: i PC dell'inventario software senza asset stanno con gli altri dispositivi, col modulo «Inventario software». Spunta la proposta e premi «Collega selezionati».",
                    "Scheda «PC e server senza inventario»: PC, notebook e server in uso senza programmi rilevati. Scegli il motivo e premi «Segna»; «Togli» lo rimette in lista.",
                    "Chi resta senza motivo è un PC da controllare: di solito manca l'agente WatchGuard.",
                ]),
            ],
        },
        {
            "id": "licenze_inventario",
            "titolo": "Collegare le licenze all'inventario e contare i posti",
            "blocchi": [
                ("passi", [
                    "Licenze software, riquadro «Da sistemare»: «Collega le N con il nome uguale» conferma quelle identiche; «Collega a …» le altre proposte, una per una; il resto con «Modifica». Gli abbonamenti per persona come Microsoft 365 non vanno collegati: si contano sulle persone, non sui PC.",
                    "Una licenza collegata vale per tutto il programma, anche dopo un aggiornamento.",
                    "Report › Licenze software: le colonne «PC con il software» e «Posti meno PC» dicono dove i PC superano i posti.",
                ]),
            ],
        },
        {
            "id": "catalogo_programmi",
            "titolo": "Trovare un programma nel Catalogo software",
            "blocchi": [
                ("p", "Ogni programma è una riga sola: versioni, anno, architettura e lingua nel nome non lo dividono "
                      "(«7-Zip 25.01 (x64)» e «7-Zip 26.05 (x64 edition)» sono «7-Zip», MUD 2024 e 2025 sono «MUD»), e nemmeno "
                      "un produttore scritto diversamente dalle fonti. Il numero che fa parte del nome resta: Windows 10 e 11 "
                      "sono righe separate, e anche Visual C++ 2013 e 2015."),
                ("passi", [
                    "Nella casella Cerca sopra la tabella scrivi programma, produttore o versione: filtra mentre scrivi e spazi e trattini non contano («7zip» trova 7-Zip).",
                    "Apri il programma: la sezione «Nomi raggruppati in questo programma» dice come lo riportano le fonti.",
                    "La decisione (classificazione, licenza, versione minima) vale per tutto il programma e resta dopo un aggiornamento.",
                    "Per decidere su molti programmi: spunta le righe, scegli la classificazione e premi «Applica». «Regole per produttore › Consenti tutto» consente ogni programma ancora da classificare di quel produttore, anche i nuovi.",
                    "Raggruppamento sbagliato? Gli amministratori del modulo premono «Separa» accanto a un nome, oppure scelgono un programma in «Unisci a un altro programma». Si annulla dalla stessa sezione.",
                ]),
            ],
        },
        {
            "id": "cve",
            "titolo": "Vedere le CVE di un programma o di un PC",
            "blocchi": [
                ("passi", [
                    "Catalogo software: nella colonna CVE premi il bottone «N CVE» (lo vede solo chi ha accesso al Security Center). «non controllato» vuol dire che il programma non è collegato a un CPE: il SOC non sa se ha CVE; il filtro «CVE non controllate» li raccoglie.",
                    "Si apre un pannello a destra con le CVE in ordine di pericolo: prima le sfruttate attivamente, poi per punteggio CVSS.",
                    "Premi una CVE: vedi «Cosa fare» (la versione da installare, se nota) e i PC colpiti. «Torna all'elenco» per tornare, Esc per chiudere.",
                    "Scheda di un PC: il riquadro «Vulnerabilità» mostra le cinque CVE più pericolose; «Vedi tutte le CVE» apre il pannello per software.",
                ]),
                ("p", "Nella scheda del programma la tabella «Versioni presenti» dice quante CVE colpiscono ogni versione: "
                      "quelle con «nessuna nota» sono le versioni a cui aggiornare."),
                ("p", "Quando un PC viene aggiornato (a mano o dal patch management) non si chiude niente a mano: al primo inventario "
                      "con la versione nuova la CVE esce dal PC e finisce in «Risolte negli ultimi 90 giorni», con versione prima e dopo. "
                      "Il riquadro «Vulnerabilità» del PC conta le «risolte (90 gg)»."),
            ],
        },
        {
            "id": "intune",
            "titolo": "PC gestiti da Microsoft Intune",
            "blocchi": [
                ("p", "Ogni mattina alle 06:45 il portale legge da Microsoft Intune i PC gestiti: nome, seriale, produttore, modello, "
                      "Windows e versione, conformità ai criteri, cifratura del disco (BitLocker), ultima sincronizzazione, utente principale, "
                      "RAM, disco (totale e libero) e MAC Wi-Fi/Ethernet. La RAM Intune la dà un PC alla volta: arriva nei primi giorni "
                      "(50 PC per giro). Il processore Intune non lo espone."),
                ("ul", [
                    "Collegamento all'asset: Asset → «Riconciliazione dispositivi», righe «Intune». La proposta viene dal numero di serie, poi dal nome; "
                    "si conferma con il permesso di modificare quell'asset.",
                    "Sull'asset collegato compare il riquadro «Microsoft Intune» (scheda Panoramica). Produttore, modello, seriale, sistema operativo, "
                    "RAM e disco vuoti vengono completati da Intune; quelli già scritti non si toccano.",
                    "In cima alla Panoramica di un PC la riga «Visto da» dice quali fonti lo vedono (Intune, WatchGuard, Defender, Security Center, SNMP) "
                    "e quando: pallino verde = visto di recente, arancione = non di recente, rosso = problema; tratteggiata = la fonte non lo vede. "
                    "Con l'API WatchGuard accesa dice anche lo stato della protezione e le patch mancanti; con la tabella MAC degli switch "
                    "la voce «Rete» dice a quale switch e porta è collegato il PC.",
                    "Il riquadro Intune ha «Aggiornamenti Windows»: «Indietro» se altri PC con la stessa versione di Windows hanno già "
                    "una cumulativa più recente (il riferimento è il PC più aggiornato in azienda).",
                    "Gli avvisi IT del mattino (07:15) riportano i PC non cifrati, non conformi o che non si sincronizzano da oltre 30 giorni; "
                    "la notifica in app arriva solo per i problemi nuovi.",
                    "Serve il permesso Graph «DeviceManagementManagedDevices.Read.All» (applicazione, consenso amministratore). "
                    "Prova dal terminale: intune_sync --prova; sincronizza subito: intune_sync.",
                ]),
            ],
        },
        {
            "id": "collector-server",
            "titolo": "Far girare il collector delle CNC sul server del portale",
            "blocchi": [
                ("passi", [
                    "Dal server del portale verifica che le macchine rispondano sulla porta OPC UA: Test-NetConnection <IP macchina> -Port 4840.",
                    "Sul server apri il Setup Wizard come amministratore → Server Dashboard → riquadro «Collector CNC» → «Installa task» "
                    "(stesso account del qcluster; se l'account ha una password il wizard la chiede e non la salva).",
                    "Configurazione → «Macchine collegate» → «Dove gira il collector» → «Sul server del portale» → «Salva».",
                    "Entro un minuto il riquadro dice «Attivo» con il numero di macchine in lettura; niente token né PC dedicato.",
                ]),
                ("p", "Le due modalità si escludono: con il collector sul server, quello di un PC non riceve più macchine da leggere. "
                      "Se il servizio si ferma, il riquadro dice «Fermo» e il controllo «collector_cnc» della Centrale di comando avvisa. "
                      "Dopo un aggiornamento del portale il collector riparte da solo col codice nuovo: non serve nessun passo. "
                      "Senza wizard: deployment/scripts/install-collector-cnc-task.ps1. Prova senza leggere: manage.py collector_cnc --prova."),
            ],
        },
        {
            "id": "collector-collega",
            "titolo": "Collegare le CNC al collector OPC UA (tutto dal portale)",
            "blocchi": [
                ("passi", [
                    "Configurazione → «Macchine collegate» → «Collega una macchina» → «Collector OPC UA»: scegli la macchina, scrivi "
                    "l'indirizzo OPC UA (IP), la porta (4840), il codice breve (es. DM6) e, se serve, utente e password OPC UA. «Salva». "
                    "Nel menu ci sono le macchine di lavoro e le CNC, anche quelle mai salvate dalla loro scheda.",
                    "Dalla scheda della macchina («Modifica macchina di lavoro»): riquadro «Stato reale della macchina (collector)» → "
                    "«Collega al collector» apre questo form con la macchina già scelta; se è già collegata mostra stato e ultima "
                    "lettura e porta a «Modifica il collegamento».",
                    "Riquadro «Collector» (amministratori del modulo Asset): «Crea il collector e il token» con l'IP del PC del collector. "
                    "Copia il token: si vede una volta sola.",
                    "Sul PC del collector imposta PORTALE_URL (lo mostra la pagina) e PORTALE_TOKEN e avvia il collector: scarica da solo "
                    "l'elenco delle macchine e lo rilegge ogni 5 minuti.",
                    "Token perso o compromesso: «Nuovo token» (il vecchio smette subito di funzionare). Collector dismesso: «Disattiva».",
                ]),
                ("p", "Più veloce: riquadro «Cerca le macchine in rete» (amministratori), vedi la voce qui sotto."),
            ],
        },
        {
            "id": "collector-cerca",
            "titolo": "Trovare le CNC in rete e collegarle in un colpo",
            "blocchi": [
                ("passi", [
                    "Configurazione → «Macchine collegate» → «Cerca le macchine in rete»: scrivi la rete (es. 192.168.23.0/24, al massimo "
                    "256 indirizzi, solo reti interne) e la porta (4840) → «Cerca».",
                    "Il server del portale prova ogni indirizzo e, dove risponde una DMG MORI, legge matricola e modello dati (umati o "
                    "BasicDataSet), senza scrivere sulle macchine: prima senza credenziali, poi con quelle già salvate.",
                    "Controlla la colonna Esito: «Da collegare» (asset trovato per numero di serie), «Collegata con un altro indirizzo» (IP "
                    "cambiato), «Nessun asset con questa matricola» (scegli tu la macchina), «Già collegata».",
                    "Spunta, correggi il codice breve se serve → «Collega le macchine spuntate»: crea anche i contatori Ore e Cicli.",
                ]),
                ("p", "Nessun risultato con le macchine accese: il server del portale non raggiunge quella rete (firewall o VLAN)."),
            ],
        },
        {
            "id": "collector-ore",
            "titolo": "Ore della CNC e avviso a ore",
            "blocchi": [
                ("passi", [
                    "Configurazione → «Macchine collegate», colonna Contatori: confronta «Ore» con il contaore sul display della CNC. "
                    "Sotto c'è il valore «dalla CNC» con l'unità usata (umati in ore, BasicDataSet in secondi).",
                    "Se non tornano: «Modifica» → «Le ore lette dalla CNC sono in» (ore, minuti, secondi) → «Salva». Il contatore Ore "
                    "si ricalcola subito, con una nota nello storico delle letture.",
                    "Avviso a ore: «Modifica» → «Ogni» (es. 500), «Cosa fare» (es. Controllo mandrino), «Ultima volta fatto a» (vuoto = "
                    "le ore attuali) → «Salva». Fatto il lavoro: «Fatto» nell'elenco.",
                ]),
                ("p", "L'avviso è solo un'indicazione nell'elenco e nella scheda della macchina (giallo quando mancano meno di un decimo "
                      "dell'intervallo, rosso quando è superato): non crea scadenze né interventi e non blocca niente."),
            ],
        },
        {
            "id": "utilizzo-cnc",
            "titolo": "Report «Utilizzo delle CNC»",
            "blocchi": [
                ("passi", [
                    "Report → Catalogo → area «Officina» → «Utilizzo delle CNC».",
                    "Scegli il periodo e «Raggruppa per»: macchina, oppure macchina e giorno, settimana o mese.",
                    "Excel e PDF dai pulsanti del report; «Salva» per riaprirlo con gli stessi filtri o pianificarne l'invio.",
                ]),
                ("p", "Ore per stato (in lavoro, MDI/manuale, ferma, interrotta, allarme/emergenza, offline, senza dati) dai cambi di stato "
                      "delle macchine collegate. «Utilizzo %» = ore in lavoro sulle ore con la macchina accesa. «Senza dati» = collector "
                      "spento o macchina non ancora collegata."),
            ],
        },
        {
            "id": "mtconnect-collega",
            "titolo": "Collegare una CNC con MTConnect",
            "blocchi": [
                ("passi", [
                    "Serve un agent MTConnect raggiungibile dal server del portale (sul PC della macchina o su un gateway dell'officina).",
                    "Configurazione → «Macchine collegate»: scegli la macchina, scrivi l'indirizzo dell'agent (es. http://10.0.5.21:5000) e premi «Prova».",
                    "Se la prova legge ore e pezzi, lascia spuntati «Aggiorna i contatori» e «Crea i contatori Ore e Cicli se mancano».",
                    "Premi «Salva»: lo stato arriva sulla mappa entro 2 minuti (schedule mtconnect_poll).",
                ]),
                ("p", "Solo indirizzi della rete interna; il portale legge e basta. Collegare, sospendere o togliere una macchina "
                      "richiede il permesso di modificarla. I contatori avanzano per differenza, al massimo una volta all'ora."),
            ],
        },
        {
            "id": "rete-windows",
            "titolo": "Collegare il DHCP e il DNS di Windows Server",
            "blocchi": [
                ("passi", [
                    "Sul server del portale installa gli strumenti RSAT: Install-WindowsFeature RSAT-DHCP, RSAT-DNS-Server.",
                    "Metti l'utente che fa girare il qcluster nel gruppo «DHCP Users» del server DHCP (sola lettura).",
                    "Apri Asset → «Indirizzi IP», riquadro «Server DHCP e DNS» (solo amministratori del modulo Asset): scrivi i server DHCP "
                    "(separati da virgole), il server DNS e le zone (es. dominio.local) e premi «Salva».",
                    "Premi «Leggi adesso»: la lettura va in coda e l'esito compare in cima alla pagina (e in SOC › Fonti dei dati). "
                    "Poi si ripete da sola ogni ora (schedule rete_windows_sync).",
                ]),
                ("p", "Il portale lancia in locale due script PowerShell fissi che leggono soltanto: nessuna modifica a DHCP e DNS. "
                      "Gli errori di un server (permessi, RSAT mancanti, server non raggiungibile) compaiono in cima alla pagina Indirizzi IP."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Un PC dismesso compare in «Dismesso ma ancora acceso» (Da sistemare)",
            "perche": "Intune o WatchGuard l'hanno visto negli ultimi 15 giorni: la macchina è accesa.",
            "fare": [
                "Se è stata riassegnata o è in CED in attesa, mettila «In magazzino».",
                "Se è spenta per sempre, toglila da Intune e da WatchGuard.",
            ],
        },
        {
            "sintomo": "In «Dispositivi senza asset» manca il pulsante «Collega a «…»»",
            "perche": "seriale e nome portano ad asset diversi, oppure nessun asset corrisponde.",
            "fare": [
                "Controlla l'etichetta della macchina e correggi seriale o nome dell'asset giusto.",
                "Se l'asset non c'è, registralo da «Dalle fonti».",
            ],
        },
        {
            "sintomo": "Un numero del cruscotto asset non coincideva con lo Scadenzario o con Gestione ticket",
            "perche": "cruscotto ed elenchi ora usano le stesse regole: lo Scadenzario mostra solo gli asset che il tuo ruolo vede e comprende i piani periodici non ancora convertiti («Piano periodico da convertire»).",
            "fare": [
                "Clicca il numero: si apre l'elenco con esattamente quelle righe.",
                "Le etichette sono «Scadenze entro 90 gg» e «In ritardo»; l'antincendio comprende le sottocategorie.",
                "In Gestione ticket la riga «Elenco filtrato: … ✕ Togli» dice quale filtro è arrivato dal cruscotto.",
            ],
        },
        {
            "sintomo": "Cartella scansioni delle verifiche periodiche: «Leggi la cartella ora» dice «Lettura avviata» ma l'esito non cambia subito",
            "perche": "la lettura gira in background (stesso lock del giro automatico), non nella pagina.",
            "fare": [
                "Ricarica la pagina dopo qualche secondo: l'esito compare in «Esito».",
                "«rimandati al prossimo giro»: il giro si ferma dopo un minuto e mezzo e riprende dalle pagine mancanti; "
                "un foglio già letto non si rilegge.",
                "Se l'esito non cambia mai, controlla che il servizio django-q (qcluster) sia attivo.",
            ],
        },
        {
            "sintomo": "Nel nuovo intervento «Assegnato a» non elenca il manutentore che cerco, o non propone nessuno",
            "fare": [
                "Con l'intervento «Interno» l'elenco è la squadra manutenzione: la persona deve stare nel ruolo scelto in "
                "Impostazioni › Configurazione › «Squadra manutenzione» (a mano o dall'organigramma) e avere un utente attivo.",
                "Il manutentore predefinito si propone solo se fa parte della squadra; con «Esterno» non si propone nessuno.",
            ],
        },
        {
            "sintomo": "Nel riquadro delle voci gemelle («Stesso piano su altre macchine», «Rinnova anche», «Crea anche su…») manca un asset",
            "fare": [
                "Allarga il filtro «scadute o entro»: di partenza mostra 30 giorni; oltre un anno non si propone nulla.",
                "Le gemelle devono avere lo stesso titolo e tipo (scadenze), lo stesso piano (manutenzioni, non a contatore), "
                "lo stesso prodotto e produttore (licenze), lo stesso fornitore (contratti), la stessa categoria e stato «In uso» "
                "(nuova scadenza), essere attive e tra gli asset che il tuo ruolo vede.",
            ],
        },
        {
            "sintomo": "Un intervento conta come «aperto da troppo» su una pagina e non su un'altra",
            "fare": [
                'Ora la regola è una sola ovunque (dashboard, Centro manutenzione, Macchine di lavoro, Report, Inventario): conta un intervento aperto da più dei giorni di soglia (21 se non impostati) o con la scadenza superata, se ne ha una.',
                "Report, chip della lista, conformità e indicatori IT contano solo gli asset dell'ambito del ruolo.",
            ],
        },
        {
            "sintomo": "Un caporeparto non vede una macchina, un piano o una scadenza del suo reparto (o vede quelli di altri)",
            "fare": [
                "Controlla in Ruoli e permessi l'ambito del suo ruolo sulla riga giusta: Inventario, Manutenzione, Interventi "
                "o Verifiche e scadenze sono separati.",
                "Controlla il campo «Reparto» dell'asset: deve essere il reparto (o l'area) di cui è capo in Persone → "
                "«Reparti, aree e capi», oppure un testo collegato in Impostazioni asset → «Reparti e capi» (chip «Reparti da "
                "collegare» in lista asset). Senza reparto l'asset lo vede solo chi ha «Tutti».",
                "Se è un co-capo, controlla che sia fra gli «Altri responsabili» del reparto o dell'area.",
                "Se l'asset è assegnato a una persona vince la persona: il caporeparto lo vede solo con «Propri e del team» se quella persona gli riporta.",
                "«Cosa vede questa persona» in Ruoli e permessi mostra l'ambito che decide per ogni modulo.",
            ],
        },
        {
            "sintomo": "Chi ha solo «Vedere» vede l'elenco ma la scheda asset, le Scadenze, il Quadro o le Verifiche restano chiuse",
            "fare": [
                "In Ruoli e permessi apri «↳ Pagina per pagina» del modulo: «Dettaglio asset», «Scadenze», «Quadro», "
                "«Verifiche periodiche» e «Scadenze amministrative» devono dire «Vedere» nella colonna «La apre la colonna».",
                "Se dicono «Chiudere / gestire» il portale non è aggiornato; se dicono «Vedere» ma sono «chiusa», "
                "premi «Salva matrice» sul ruolo per riallineare i permessi di pagina.",
            ],
        },
        {
            "sintomo": "Una scadenza amministrativa compare due volte nello Scadenzario o «Registra» crea un doppione",
            "fare": [
                "Se la stessa verifica ha anche un piano di manutenzione sull'asset, registrala solo dal piano e "
                "disattiva la voce amministrativa (lo fa anche riordina_scadenze_amministrative).",
                "Le serie inserite una riga per data si sostituiscono con una sola voce e «Si ripete ogni (mesi)».",
            ],
        },
        {
            "sintomo": "Una macchina collegata risulta «Non raggiungibile», «Offline» o «Dato non aggiornato»",
            "fare": [
                "Fonte «Collector OPC UA»: «Offline» = il collector non raggiunge il controllo della macchina; «Dato non aggiornato» = "
                "il collector non invia da oltre 15 minuti: controlla che giri sul suo PC e il suo log (token, rete ammessa).",
                "«Agent non raggiungibile»: l'agent è spento o la rete non passa. Dal server del portale apri l'indirizzo dell'agent seguito da /current: deve rispondere un XML.",
                "«Dato non aggiornato»: nessuna lettura da oltre 15 minuti; controlla che il qcluster giri (Centrale di comando, schedule mtconnect_poll).",
                "«Dispositivo non trovato»: l'agent serve più macchine; scrivi nel collegamento il nome giusto (la «Prova» elenca i dispositivi dell'agent).",
            ],
        },
        {
            "sintomo": "«Dove gira il collector» dice «Fermo» o «Mai partito»",
            "fare": [
                "Sul server il task CollectorCnc non gira: Setup Wizard → riquadro «Collector CNC» → «Avvia collector», o «Installa task» se dice «Non installato».",
                "Log: <ambiente>\\logs\\collector_cnc.log. «Manca la libreria asyncua»: pip install -r requirements.txt nel venv del portale.",
                "Macchine «Offline» con il servizio «Attivo»: il server non raggiunge la macchina sulla porta 4840 (firewall o rete d'officina).",
            ],
        },
        {
            "sintomo": "Il contatore Ore o Cicli di una macchina collegata non avanza",
            "fare": [
                "La «Prova» del collegamento dice se l'agent espone ore e pezzi: se scrive «non le espone», il controllo non pubblica quel dato.",
                "Il collegamento deve avere la spunta del contatore e l'asset deve avere un contatore «Ore» o «Cicli» (creato dalla scheda); poi salva di nuovo il collegamento.",
                "Il contatore avanza al massimo una volta all'ora e la prima lettura fa solo da base.",
            ],
        },
        {
            "sintomo": "La pagina Indirizzi IP dice «Accesso negato» o «Mancano i moduli PowerShell»",
            "fare": [
                "«Mancano i moduli»: sul server del portale installa RSAT-DHCP e RSAT-DNS-Server (Install-WindowsFeature).",
                "«Accesso negato»: l'utente che fa girare il qcluster deve stare nel gruppo «DHCP Users» del server DHCP; dopo l'aggiunta va riavviato il qcluster.",
                "«Server non raggiungibile»: controlla i nomi nel riquadro «Server DHCP e DNS» della pagina e il firewall (RPC) tra i due server.",
                "Prova dal terminale con manage.py rete_windows --prova: dice quanti ambiti, indirizzi e record legge.",
            ],
        },
        {
            "sintomo": "Un dispositivo risulta «non censito» ma l'asset c'è",
            "fare": [
                "L'abbinamento usa MAC, IP e nome: scrivi il MAC nel punto rete dell'asset (scheda › Rete) o dai all'asset lo stesso nome del PC.",
                "Se due asset hanno lo stesso MAC, IP o nome la proposta resta vuota (ambigua): correggi il doppione.",
                "Le proposte si ricalcolano a ogni lettura (ogni ora).",
            ],
        },
        {
            "sintomo": "Un PC risulta «Senza antivirus» ma l'antivirus c'è",
            "fare": [
                "Il PC deve comparire in WatchGuard con l'agente o nell'inventario WatchGuard/Defender del SOC, collegato allo stesso asset.",
                "Controlla in Security Center → Dispositivi che il PC abbia l'asset collegato: senza collegamento il portale non può incrociare.",
                "«WatchGuard lo vede in rete senza agente»: l'agente non è installato o non comunica; si verifica dalla console WatchGuard.",
            ],
        },
        {
            "sintomo": "Il SOC non segnala un dispositivo nuovo in rete (o ne segnala troppi)",
            "fare": [
                "La prima lettura in assoluto non segnala niente; poi un evento per MAC mai visto, senza asset né proposta, al massimo 10 per lettura.",
                "I MAC «privati» dei telefoni (seconda cifra 2, 6, A o E) non si segnalano: cambiano da soli.",
                "L'alert si accende o spegne in Security Center → Impostazioni → Avvisi e automatismi («Dispositivo sconosciuto nuovo in rete»).",
            ],
        },
        {
            "sintomo": "Nella scheda della macchina compare «Posizione da definire» o la planimetria sbagliata",
            "fare": [
                "«Posizione da definire»: la macchina è sulla pianta ma nessuno l'ha collocata. Premi «Posiziona ora» e clicca il punto giusto.",
                "Se il reparto della macchina ha una planimetria dedicata (categoria uguale al reparto o reparto disegnato con quel codice) "
                "la scheda usa quella: controlla il campo reparto della macchina e il codice dei reparti disegnati.",
                "Se la pianta è di traverso o con grandi margini bianchi, raddrizzala e ritagliala nell'editor.",
                "Una macchina già collocata a mano su una pianta resta lì: la scheda mostra sempre quella posizione, "
                "anche se la macchina compare «da posizionare» su altre planimetrie.",
                "Una pianta piena di macchine «da collocare» che stanno già altrove: nell'editor premi «Togli i segnaposti» e «Salva».",
            ],
        },
        {
            "sintomo": "La mappa officina dice «Non aggiornata: ricarica la pagina»",
            "fare": [
                "La pagina non riesce a rileggere lo stato da oltre 3 minuti: di solito è scaduta la sessione o è caduta la rete. Ricarica la pagina.",
                "Una CNC con «Dato non aggiornato» invece è un problema del collegamento: Configurazione → «Macchine collegate» → «Prova».",
            ],
        },
        {
            "sintomo": "Un carroponte risulta «In ordine» sulla mappa anche se la verifica è scaduta",
            "fare": [
                "La mappa legge solo le verifiche periodiche collegate alla macchina: apri il piano in Manutenzione → Verifiche periodiche "
                "e aggiungi la macchina in «Asset coinvolti».",
            ],
        },
        {
            "sintomo": "Un PC di Intune non viene proposto per nessun asset",
            "fare": [
                "La proposta usa il numero di serie dell'asset, poi il nome: controlla che l'asset abbia il seriale giusto (o lo stesso nome del PC).",
                "Seriali di comodo come «To be filled by O.E.M.» non vengono usati: in quel caso conta solo il nome.",
                "Se due asset hanno lo stesso seriale o nome, la riga resta «ambigua»: correggi il doppione.",
            ],
        },
        {
            "sintomo": "La mappa porte dello switch è vuota",
            "fare": [
                "I dispositivi devono indicare lo switch: in «Modifica rete» scrivi la matricola dello switch nel campo Switch.",
                "Nella scheda dello switch indica il «Prefisso porte di questo switch» (es. A0) e premi «Salva prefisso».",
                "Se il prefisso è già su un altro switch (es. un doppione), toglilo da lì lasciando il campo vuoto.",
            ],
        },
        {
            "sintomo": "Un report del catalogo risponde «Serve anche l'accesso alla pagina da cui vengono i dati»",
            "fare": [
                "MFC, Licenze software e Costi e ore di manutenzione mostrano dati di altre pagine: servono anche "
                "Consumabili (Contatori IT), Licenze oppure Interventi.",
                "Chiedi il permesso da Amministrazione → Accessi.",
            ],
        },
        {
            "sintomo": "Una categoria nuova non compare nel menu a sinistra",
            "fare": ["Lancia sync_sidebar_categories dal terminale del Setup Wizard.", "Ricarica la pagina."],
        },
        {
            "sintomo": "«Elimina piano» non elimina: «manutenzioni in conflitto» o «ancora usato da»",
            "fare": [
                "Conflitto: alcune manutenzioni già eseguite o annullate hanno stesso asset e data di una scadenza del "
                "piano scelto. Annulla o sistema quella del piano scelto, oppure scegli un altro piano o «Cancella tutto».",
                "«Ancora usato da»: un altro modulo usa il piano in un modo che la pagina non sa spostare; chiedi all'IT.",
            ],
        },
        {
            "sintomo": "Da fare, Panoramica o Storico dicono «numeri parziali» o «le più recenti su N»",
            "fare": [
                "Le pagine caricano al massimo 1000 manutenzioni (Da fare), 3000 aperte e 1000 eseguite negli ultimi "
                "120 giorni (Panoramica), 500 righe nell'elenco dello Storico: oltre, lo dichiarano. Restringi con i filtri.",
                "Un preavviso di 0 giorni vale 0: la scadenza diventa «in scadenza» solo il giorno stesso.",
                "Le scadenze di un asset dismesso non compaiono più in Scadenzario, Panoramica e cruscotti.",
                "«Scadute» conta tutte le manutenzioni con la data passata, anche quelle già in un intervento aperto: "
                "in Da fare stanno nel blocco «Scadute» (non in «Programmate») con il riferimento «Intervento n.». "
                "Stesso numero dello Scadenzario.",
            ],
        },
        {
            "sintomo": "Nella scheda asset non c'è più «Genera rapporto» per una manutenzione periodica",
            "fare": [
                "La manutenzione è già nei piani: si registra o si mette in un intervento da «Da fare» o dalla scheda del piano. "
                "«Prossima manutenzione» della macchina ora viene dalle scadenze dei piani.",
                "«Ingloba nei piani ordinari» (Verifiche periodiche) porta subito la verifica nei piani con le sue scadenze.",
            ],
        },
        {
            "sintomo": "Una categoria non si elimina: «ancora usata da…»",
            "fare": [
                "La categoria ha sottocategorie, applicazioni di piani, regole, contratti, budget, codici guasto o report "
                "pianificati: spostali o toglili, poi riprova. Campi personalizzati e cartelle documenti si eliminano insieme.",
            ],
        },
        {
            "sintomo": "Applicando un piano: «Il piano è già applicato qui»",
            "fare": [
                "Esiste già un'applicazione dello stesso piano su quell'asset, gruppo o categoria (anche disattivata): "
                "modificala o riattivala dall'elenco «Assegnazioni» del piano.",
            ],
        },
        {
            "sintomo": "Registrata una manutenzione, la successiva non compare",
            "fare": [
                "La successiva nasce solo se il piano vale ancora per quell'asset: piano attivo, asset non dismesso, "
                "asset ancora nel gruppo o nella categoria dell'applicazione, nessuna esclusione e nessun conflitto "
                "fra applicazioni dello stesso livello (per i piani a contatore conta anche contatore e intervallo).",
                "Se l'asset ha una periodicità personalizzata, la successiva segue quella.",
                "Se la data calcolata è già occupata da una scadenza annullata o eseguita, la successiva slitta di un periodo.",
            ],
        },
        {
            "sintomo": "Chiuso un intervento, le manutenzioni non registrate sono sparite dall'intervento",
            "fare": [
                "È voluto: chiudendo o annullando l'intervento le manutenzioni non registrate si sganciano, restano aperte "
                "e tornano «da pianificare» in Da fare, pronte per un altro intervento. La nota dell'intervento le conta.",
            ],
        },
        {
            "sintomo": "Una macchina ha manutenzioni che non le spettano",
            "fare": [
                "Il piano è applicato a tutta la categoria: in «Piani» applicalo ai singoli asset, oppure escludi l'asset.",
                "Per le macchine presenti in X-MINE chiedi all'amministratore il riallineamento "
                "(riallinea_manutenzioni_xmine), che annulla anche le scadenze aperte non dovute.",
            ],
        },
        {
            "sintomo": "«Elimina» è grigio: «non disponibile: ha storico»",
            "fare": [
                "L'asset ha già interventi, scadenze, documenti o altri collegamenti: il suggerimento li elenca.",
                "Usa «Dismetti»: l'asset esce dagli elenchi e lo storico resta.",
            ],
        },
        {
            "sintomo": "Devo spostare, scaricare o far scadere dei documenti dell'asset",
            "fare": [
                "Spunta i file (anche un'intera sottocartella con «Seleziona tutti i file di «…»») e nella barra «Sposta» scegli Cartella, Sottocartella (stessa, nessuna, oppure «scegli o crea…») e Asset (questo, un altro della categoria o il codice di un altro asset), poi «Sposta N file».",
                "«Rinomina sottocartella» nel riquadro della sottocartella; con un nome già usato le due sottocartelle si uniscono.",
                "Dalla cartella di arrivo (anche vuota, es. una cartella «solo qui» appena creata) usa «Porta qui file da altre cartelle»: spunta i file delle altre cartelle e clicca «Porta in «…»».",
                "«Scarica ZIP (N)» scarica tutta la cartella in un file solo (fino a 1 GB; oltre, scarica sottocartelle o file).",
                "Nella colonna «Scadenza» scegli la data: da 30 giorni prima compare «In scadenza» e il documento entra nello Scadenzario (scheda «Documenti»).",
                "Per creare un asset simile: «Altro» → «+ Nuovo asset come questo» (categoria, reparto, marca, modello e cartelle, senza i file).",
            ],
        },
        {
            "sintomo": "Un file non si carica: «è già presente come …»",
            "fare": [
                "Lo stesso file (stessa impronta) è già sull'asset: il messaggio dice in quale cartella e sottocartella.",
                "Se serve anche in un'altra cartella spostalo con la barra «Sposta» invece di ricaricarlo.",
            ],
        },
        {
            "sintomo": "Le foto caricate pesano meno dell'originale",
            "fare": [
                "Le foto JPEG oltre 800 KB si riducono al caricamento a 2560 px di lato lungo, qualità 85, senza posizione GPS: restano leggibili per targhette e particolari.",
                "Serve l'originale a piena risoluzione? Caricalo come PDF o in uno ZIP.",
            ],
        },
        {
            "sintomo": "Un asset ha cartelle della categoria che non gli servono",
            "fare": [
                "Nei Documenti dell'asset apri la cartella e clicca «Togli da questo asset» (solo se è vuota): gli altri asset della categoria la tengono.",
                "Se non servono quasi mai, in Modifica asset togli «Usa le cartelle documento della categoria», oppure (amministratori) rendi la cartella «facoltativa» in Impostazioni → categorie.",
                "Per rimetterla: «Cartelle della categoria non usate qui» → «Aggiungi a questo asset».",
            ],
        },
        {
            "sintomo": "Ho cambiato categoria all'asset e non trovo più alcuni documenti",
            "fare": [
                "Nei Documenti della scheda cerca le cartelle segnate «categoria precedente»: i file sono lì, con il nome della vecchia cartella.",
                "Puoi continuare a caricarci file; le cartelle della nuova categoria compaiono accanto.",
            ],
        },
        {
            "sintomo": "Caricando una cartella alcuni file non entrano",
            "fare": [
                "Leggi l'elenco sotto il riquadro: formato non ammesso, file oltre il limite o vuoto.",
                "Converti i file (es. video in .avi o documenti in PDF) e caricali di nuovo.",
            ],
        },
        {
            "sintomo": "«Il contatore non può scendere» aggiornando ore o km",
            "fare": [
                "Controlla il valore: deve essere uguale o maggiore dell'ultimo letto.",
                "Se il contatore è stato azzerato o sostituito, apri «Contatore azzerato o sostituito?» e scrivi una nota.",
            ],
        },
        {
            "sintomo": "Una CNC non compare nel menu di «Collega una macchina»",
            "fare": [
                "Il menu mostra solo le macchine di lavoro: la CNC è finita in una categoria che non è di macchine (es. la categoria padre «CNC», tipo «Altro»). "
                "La pagina la elenca nel riquadro «CNC da sistemare».",
                "Apri la scheda dell'asset → «Modifica» → Categoria asset: scegli quella delle altre CNC (es. «Macchine CNC») → «Salva».",
                "Si apre il form della macchina di lavoro: controlla i dati e premi «Salva». Ora la CNC è nel menu.",
            ],
        },
        {
            "sintomo": "Il collector delle CNC non aggiorna le ore",
            "fare": [
                "Asset › Configurazione › «Macchine collegate» › Collector: il collector deve essere attivo e avere un «ultimo contatto» recente.",
                "Negli «IP o reti ammessi» del collector ci deve essere l'IP del suo PC; sulla macchina devono esistere i contatori Ore e Cicli («Crea contatori»).",
                "Una rete va scritta con la maschera (192.168.23.0/24): «192.168.23.0» da solo ammette solo quell'indirizzo, e la pagina lo segnala in rosso.",
            ],
        },
        {
            "sintomo": "Le ore della CNC non tornano con il display della macchina",
            "fare": [
                "Macchine collegate → colonna Contatori: guarda il valore «dalla CNC» e l'unità usata per convertirlo.",
                "«Modifica» → «Le ore lette dalla CNC sono in» → scegli l'unità giusta (di solito: umati ore, BasicDataSet secondi) → «Salva».",
                "Il contatore Ore si ricalcola subito; i piani a contatore e l'avviso a ore usano il valore nuovo.",
            ],
        },
        {
            "sintomo": "«Cerca le macchine in rete» non trova niente",
            "fare": [
                "La ricerca parte dal server del portale: il server deve raggiungere la rete delle CNC sulla porta OPC UA (firewall, VLAN).",
                "Rete al massimo /24 e solo interna (es. 192.168.23.0/24); le macchine devono essere accese.",
                "«Chiede utente e password»: collega quella macchina a mano da «Collega una macchina» con le credenziali OPC UA.",
            ],
        },
        {
            "sintomo": "«Giacenza insufficiente» scaricando un ricambio",
            "fare": [
                "A magazzino ce n'è meno della quantità indicata: controlla il numero.",
                "Se il magazzino reale è diverso, chiedi a un amministratore una rettifica di inventario dalla scheda del ricambio.",
            ],
        },
        {
            "sintomo": "In «Da fare» una manutenzione non ha «✓ Fatta oggi»",
            "fare": [
                "Richiede il documento allegato, è affidata a un fornitore oppure è a contatore: usa «Registra».",
                "Il pulsante compare solo a chi può registrare le manutenzioni.",
            ],
        },
        {
            "sintomo": "Ho chiuso l'intervento ma la segnalazione è rimasta aperta",
            "fare": [
                "Si chiude da sola solo con esito «Risolto», se chi chiude gestisce i ticket di manutenzione e non c'è un altro intervento aperto sulla stessa segnalazione.",
                "Altrimenti chiudi gli altri interventi, o chiedi a un gestore di chiuderla dal modulo Ticket con «Risolvi».",
            ],
        },
        {
            "sintomo": "Chiudendo un intervento compare «risulta già chiuso: nessuna modifica registrata»",
            "fare": [
                "Il modulo era stato inviato due volte: la prima chiusura è valida, la seconda è stata ignorata.",
                "Apri l'intervento per controllare esito e storico.",
            ],
        },
        {
            "sintomo": "Il QR della macchina apre una pagina di errore",
            "fare": [
                "Controlla che l'asset esista ancora e non sia stato eliminato.",
                "Ristampa l'etichetta QR dalla scheda dell'asset.",
            ],
        },
    ],
}
