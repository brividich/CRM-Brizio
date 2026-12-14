# Persone: utenti e gruppi di Microsoft 365

La voce **Persone e accessi** del SOC raccoglie in una scheda tutto quello che il portale sa di un account: Microsoft 365, anagrafica, PC, accessi, gruppi mail, segnalazioni. Le pagine sono **Utenti**, **Gruppi mail** (con le **Modifiche ai gruppi**), **Account AD** (vedi [Registro accessi](/soc/docs/18-registro-accessi/#account-ad)) e la scorciatoia **Accessi VPN**.

## Da dove arrivano i dati

La lettura automatica **«Utenti e gruppi Microsoft 365»** gira ogni mattina alle **06:35** (Impostazioni › Salute dei dati › Letture automatiche, dove c'è anche «Esegui ora»). Chi configura il SOC ha il pulsante **«Aggiorna ora da Microsoft 365»** in cima a Utenti e Gruppi mail.

Legge da Microsoft Graph, in sola lettura:

- gli **account** di Entra ID, dipendenti e ospiti: nome, account, mail e altri indirizzi, reparto, qualifica, sede, telefoni, licenze, data di creazione, ultimo cambio password, se arrivano da Active Directory;
- l'**ultimo accesso** (serve il permesso `AuditLog.Read.All`);
- la **MFA registrata** e se l'account ha un ruolo di **amministratore** (stesso permesso, con Entra ID P1);
- i **gruppi**: liste di distribuzione, gruppi Microsoft 365 (Teams, SharePoint), gruppi di sicurezza con e senza mail, con **membri diretti** e **proprietari** (permesso `GroupMember.Read.All`);
- lo **spazio usato** da casella di posta e OneDrive, dai report di utilizzo di Microsoft 365 (permesso `Reports.Read.All`). Se nell'interfaccia di amministrazione è attivo «Mostra nomi utente nascosti nei report» i report arrivano anonimi: la lettura lo scrive nell'esito;
- le **regole della posta in arrivo che inoltrano fuori dall'azienda** (inoltro, reindirizzamento, inoltro come allegato verso un dominio che non è dell'azienda), solo per gli account abilitati con licenza (permesso `MailboxSettings.Read`). L'inoltro impostato dall'amministratore sulla casella non è esposto da Graph.

Se manca un permesso facoltativo la lettura va avanti senza quel dato e lo scrive nell'esito. Le **liste di distribuzione dinamiche di Exchange** non sono esposte da Graph e non compaiono.

Ogni account si collega da solo alla persona dell'anagrafica per mail aziendale, mail di notifica o nome di accesso (le stesse regole del riesame degli accessi). Gli altri si classificano da soli: ospite → *Esterno*; disabilitato senza licenza ma con mail → *Casella condivisa o sala*; il resto → *Da classificare*.

## Utenti

Una riga per account. In cima chi ha problemi gravi.

- **Filtri rapidi**: Dipendenti, Da classificare, Esterni, **Ex dipendenti attivi** (cessati in anagrafica con l'account ancora abilitato), **Uscite da completare** (ex dipendenti con almeno un controllo dell'uscita da fare), **Inoltri verso l'esterno**, **Inattivi da 90 giorni** (abilitati con licenza senza accessi), **Senza MFA**, **Amministratori**, Disabilitati, Abilitati senza licenza, **Licenze sprecate** (licenze su account disabilitati, di ex dipendenti o senza accessi da oltre 90 giorni), **Casella piena oltre il 90%** (del limite oltre cui la casella non invia più), **PC con problemi** (non cifrato, non conforme o che non si sincronizza con Intune), Non più in Microsoft 365. «Tutti» esclude gli account eliminati da Microsoft 365.
- **Menu**: reparto, licenza, tipo, etichetta; la ricerca trova nome, account, mail, alias, telefono, responsabile, etichette, nome del PC.
- **Esporta**: Excel, PDF o CSV delle righe del filtro, con le colonne della pagina più spazio di casella e OneDrive, inoltri, data di cessazione e voci dell'uscita ancora aperte.
- Nella colonna «Da controllare» degli ex dipendenti c'è **Uscita 5/9**: quanti controlli dell'uscita sono fatti; il clic apre la sezione Uscita della scheda.
- **Clic sulla riga**: anteprima a lato. **Clic sul nome**: scheda completa.
- **Azioni in blocco** (caselle a sinistra): apri un ticket con un'attività per account; chi configura il SOC imposta anche tipo, responsabile, aggiunge o toglie un'etichetta.

**Rischio accettato** (dal 10/12/2026): per «Nessun metodo MFA registrato», «Amministratore senza MFA», inoltri verso l'esterno, nessun accesso, licenze, casella piena, password vecchia e account da classificare chi configura il SOC può accettare il rischio: dalla scheda («Accetta il rischio…» sotto «Cosa controllare») o in blocco dall'elenco (seleziona gli account, «Accetta il rischio…»). Servono il **problema**, il **motivo** (almeno 10 caratteri) e la **scadenza** (entro un anno). Il problema non conta più nei filtri e nella scheda fino alla scadenza; chi, quando, motivo e scadenza restano visibili nella scheda, nel filtro **Rischio accettato** e in SOC › Soppressioni (con il promemoria prima della scadenza); **Revoca** con motivo dalla scheda. Ex dipendenti attivi e problemi dei PC non si accettano. Tabella più snella: reparto e qualifica sotto il nome, licenze e gruppi nella colonna del tipo, «Modifica in blocco…» (tipo, responsabile, etichette) in una finestra.

## Scheda utente

Le sezioni **Accessi** (Registro accessi e accessi a Microsoft 365) e **Segnalazioni** si caricano subito dopo la pagina, così la scheda si apre senza aspettarle. In testata chi è e come sta l'account: stato, MFA con i metodi registrati, amministratore, esterno, cessazione, inoltro all'esterno, etichette, account, telefoni, sede, responsabile; i pulsanti **Scheda anagrafica**, **Scarica PDF**, **Scarica Excel**, **Apri un ticket**. Il riquadro **Da controllare** conta i problemi trovati. Sotto, gli indicatori (ultimo accesso, licenze, gruppi, PC, VPN, Active Directory) aprono la sezione che li spiega. Ogni dato compare una volta sola: quello già in testata non si ripete nelle sezioni.

Le sezioni:

- **Panoramica**: cosa controllare (ex dipendente attivo, posta inoltrata fuori dall'azienda, amministratore senza MFA, senza MFA, nessun accesso da oltre 90 giorni, account disabilitato con licenze da liberare, casella piena oltre il 90%, password solo cloud ferma da oltre un anno, account da classificare, problemi Intune dei suoi PC); dettagli dell'account (altri indirizzi, creazione, password); licenze, con l'avviso «da liberare» se sono sprecate; **Posta e spazio** (casella e OneDrive con la barra di riempimento, regole di inoltro all'esterno); persona dell'anagrafica, con «diverso da Microsoft 365» quando reparto o telefono non coincidono.
- **Uscita** (solo per gli ex dipendenti): i nove controlli dell'uscita, ognuno con la situazione letta dai dati: account Microsoft 365 disabilitato, nessun accesso dopo la cessazione, licenze liberate, tolto dai gruppi, nessun inoltro all'esterno, account di Active Directory disabilitato, nessun accesso VPN dopo la cessazione, PC restituiti (nessun PC Intune a suo nome), asset restituiti. «Fatto» si accende da solo; chi configura il SOC può segnare **Fatto** o **Non serve** per quello che i dati non vedono (per esempio una casella lasciata attiva per il responsabile) e **Riapri**. In Panoramica un avviso dice quanti controlli mancano.
- **Gruppi**: gruppi di cui è membro diretto, gruppi **ereditati** tramite un gruppo annidato, gruppi di cui è **proprietario**, entrate e uscite dai gruppi.
- **Dispositivi e dotazioni**: PC di Intune di cui è utente principale (conformità, BitLocker, ultima sincronizzazione), asset assegnati alla persona, licenze software assegnate per nome.
- **Accessi**:
  - **Dove è entrato** (dal Registro accessi, ultimi 7 giorni): riquadri **Accessi**, **Con privilegi**, **Fuori orario**, **Non riusciti** e le prime 10 righe per sistema (contati fino a 500), «Apri nel registro». Si cercano tutti gli account della persona: UPN, nome prima della @, mail, alias interi, account AD (i nomi cercati sono scritti sopra i riquadri).
  - **Accessi a Microsoft 365** (ultimi 30 giorni): **Ultimo accesso** con la data della lettura, **Accessi**, **Non riusciti**, **Paesi**, e l'elenco dei singoli accessi (quando, app, da dove, IP, esito). Gli accessi si salvano solo con **«Segnala gli accessi sospetti a Microsoft 365»** acceso in Impostazioni (serve AuditLog.Read.All) e si tengono 30 giorni.
  - Account di Active Directory (stato, ultimo accesso al dominio, password, gruppi privilegiati) e accessi VPN degli ultimi 30 giorni.
- **Segnalazioni**: **Segnalazioni che lo riguardano**, collegate per account o UPN (non più cercate nel testo): riquadri **Alert** (ultimi 180 giorni), **Ticket** e **Incidenti**, i 10 più recenti per tipo (si contano fino a 200 per tipo).
- **Storico**: chi ha aperto o cambiato la scheda (audit del portale).
- **Gestione** (chi configura il SOC): tipo di account, persona dell'anagrafica (automatica, nessuna o scelta a mano), responsabile, etichette, note. La lettura da Microsoft non le cambia mai.

Le modifiche all'account in Microsoft 365 (disabilitarlo, cambiare licenze o gruppi) si fanno dall'interfaccia di amministrazione Microsoft: il SOC le legge al giro successivo.

**Si arriva alla scheda anche da**: il nome dell'utente nella scheda PC e nella colonna Utente di Dispositivi, il pannello di un utente negli Accessi VPN, Registro accessi › Consulta («Scheda utente» nella giornata di un account), la scheda del dipendente in Anagrafica (riquadro «Account Microsoft 365»), la ricerca del SOC e «Cerca o vai a…» (Ctrl+K).

## Gruppi mail

Il **report dei gruppi** si aggiorna da solo ogni mattina. Filtri: liste di distribuzione, gruppi Microsoft 365, sicurezza con mail, sicurezza, **con esterni** (ospiti e contatti fuori dall'azienda), **senza proprietario** (liste e gruppi Microsoft 365 non gestiti da AD), vuoti, dinamici, non più in Microsoft 365.

- **Excel / PDF / CSV**: un gruppo per riga.
- **Report membri (Excel)**: una riga per gruppo e membro, per tutti i gruppi del filtro.
- **Scheda del gruppo**: proprietari, membri diretti con stato dell'account (disabilitato, cessato), gruppi che lo contengono, regola dei membri dinamici, nota del SOC, storico di entrate e uscite, export dei membri.

- **Report mensile per mail**: in Impostazioni › «Report mensile dei gruppi mail» si accende e si scelgono i canali. Il giorno 1 del mese, dalle 7, parte una volta sola l'Excel dei membri di tutti i gruppi con il riassunto: numero di gruppi per tipo, membri, gruppi con esterni e senza proprietario, entrate e uscite del mese prima.

## MOD.177 «E-mail gruppi e liste distribuzione»

Persone › Gruppi mail › scheda **MOD.177 su SharePoint**: il foglio a schede con un riquadro per indirizzo (lista di distribuzione, casella condivisa, gruppo Microsoft 365) e i suoi membri, la sezione ALIAS e le definizioni. Lo genera il portale dai dati letti ogni mattina e lo pubblica come PDF in una cartella SharePoint.

- **Scelta**: spunta i gruppi, le caselle condivise e gli alias da mettere nel foglio, poi «Salva la scelta». Chi può aprire una casella condivisa non è esposto da Microsoft Graph: in «Chi la usa» scegli tu le persone.
- **Cartella**: «Cartella, revisione e aggiornamento automatico» › incolla il link della cartella, della raccolta o del file attuale e premi «Imposta cartella».
- **Aggiornamento automatico** (spento di base): dopo ogni lettura, se in un indirizzo scelto è cambiato qualcosa (membri, nomi, alias, scelta), il portale rigenera il PDF e **sovrascrive** lo stesso file. Se non è cambiato niente il file resta com'era.
- **Pubblica ora** pubblica subito se qualcosa è cambiato; **Ripubblica comunque** sovrascrive anche senza modifiche. **Anteprima PDF** mostra il foglio senza pubblicarlo.
- **Revisione**: non avanza da sola. Si cambia a mano solo quando cambia il modello del foglio; la data della revisione si aggiorna con lei. Nel nome del file `{rev}` diventa il numero di revisione: con una revisione nuova nasce un file nuovo e il vecchio resta nella cartella.
- **Storico**: ogni pubblicazione (automatica o a mano, riuscita, senza modifiche o non riuscita) con file, autore e motivo. Un errore di SharePoint compare anche nell'esito della lettura «Persone».

Serve il permesso Graph `Sites.ReadWrite.All` (o `Sites.Selected` con scrittura sul sito) sull'app del portale.

**Caselle e voci a mano** (dal 10/12/2026): l'elenco delle caselle mostra quelle che non sono di una persona, con o senza licenza; «Non trovi una casella? Mostra anche quelle delle persone» le elenca tutte. **Voci scritte a mano**: indirizzo, tipo (lista, casella condivisa, gruppo Microsoft 365, gruppo di sicurezza, alias) e «Comprende» (i membri, uno per riga, anche una frase come «TUTTI gli indirizzi aziendali»; per un alias l'indirizzo a cui arriva). Servono per gli indirizzi che Microsoft 365 non espone o mostra male, es. *sgi@…*. Riga vuota = voce tolta; finiscono nel foglio come le altre.

## Modifiche ai gruppi

Chi è entrato o uscito da un gruppo, visto confrontando una lettura con la precedente: chi entra ed esce tra due letture non compare, e la prima lettura non registra «entrate». Periodo 7, 30, 90 o 365 giorni, filtro entrate/uscite, ricerca, export. A video le 500 più recenti, l'export le contiene tutte. Lo storico si tiene due anni.

## Account e titolari

**Persone e accessi › Account e titolari** è il registro di tutti gli account dell'azienda: Active Directory, Microsoft 365, VPN (chi è entrato almeno una volta nell'ultimo anno, esclusi i login «Firewall» e l'hotspot Wi-Fi ospiti), portale e badge (timbrature negli ultimi 120 giorni). La lettura **«Registro identità»** gira ogni notte alle **05:50** («Aggiorna ora» per chi configura il SOC) e per ogni account trova il titolare: dipendente, fornitore, servizio o nessuno.

- **Per persona** (vista di partenza, dal 10/12/2026): una riga per persona con i suoi account sotto, colonna per colonna (AD, Microsoft 365, VPN, Portale, Badge): sono account diversi della stessa persona, non doppioni. Fornitori raggruppati per tecnico (o ditta), account senza titolare o di servizio per nome (lo stesso nome in AD, VPN e portale = una riga). Semaforo con le regole della scheda dipendente «Account e accessi»: **rosso** account usato o attivo dopo la cessazione, fornitore senza contratto valido; **giallo** da disattivare all'uscita, disabilitato con la persona in forza, Microsoft 365 senza MFA, fermo da più di 60 giorni, titolare da confermare, attivo senza titolare; **verde** a posto; grigio non più nel sistema. In cima chi ha qualcosa da guardare. Filtri **Da guardare**, Dipendenti, Fornitori, Servizi e caselle, Senza titolare; ricerca su persona, account e ditta; 100 righe per pagina; Esporta (Excel, PDF, CSV: una riga per account con titolare e semaforo). **Per account** è la vista di prima, con le azioni in blocco.
- **Pannello della persona** (clic sulla riga): fase (in forza, in ingresso, in uscita, cessato), account per sistema con il semaforo, **Da fare**, **Conferma le N proposte di questa persona** e, caricati subito dopo, gli **Accessi**: VPN degli ultimi 90 giorni (ultimi 10, negati) e «Dove è entrato» dal Registro accessi (ultimi 7 giorni, per sistema; solo con il permesso «Consultare il registro accessi», la consultazione resta registrata). Per un fornitore gli stessi accessi di tutti gli account della ditta.
- **Abbinato in automatico**: chiave certa (stesso indirizzo, login, email del tecnico, dominio della ditta impostato nel fornitore, codice fiscale del badge). **Proposta da confermare**: solo un indizio, con il motivo scritto: nome e cognome nel login o nel nome visualizzato, account amministrativo («adm.» + nome), account di sistema di Exchange/Entra Connect, password che non scade senza un dipendente con quel nome, casella Microsoft 365 senza licenza, nome da ufficio (info, acquisti, sala…), dominio dell'ospite simile al nome di una ditta, nome del tecnico di una ditta. Filtro **Proposte da confermare**, selezioni e **Conferma il titolare proposto**; quelle sbagliate si correggono dal pannello. **Conflitto**: la chiave porta a più persone.
- **Controlli** in cima: ex dipendenti con account attivi o usati, account di fornitori a contratto scaduto o senza contratto, utenti VPN senza titolare, conflitti, proposte, utenti del portale senza accessi (attivi, nessun accesso da 90 giorni o mai entrati, esclusi i creati da meno), senza titolare. I primi tre aprono un alert (Impostazioni › Registro identità; la finestra degli accessi recenti è di 30 giorni, modificabile): uno per account, **uno per ditta** per i fornitori, con l'elenco dei suoi account. Utenti VPN senza titolare e fornitori senza contratto aprono l'alert solo se la condizione dura da **almeno 40 ore**: chi viene sistemato prima (titolare assegnato, contratto caricato) non apre niente.
- **Gestione degli alert**: dentro un controllo la colonna **Alert** porta all'alert di ogni voce. Una scelta a mano (conferma, titolare, servizio, nessun titolare, torna automatico) chiude subito gli alert che non valgono più, con il motivo «Sistemato a mano nel Registro identità da …». Un alert chiuso a mano (risolto, non rilevante, rischio accettato, falso positivo) non si riapre finché il problema resta lo stesso; se sparisce e poi torna, nasce un alert nuovo.
- **Dentro ogni controllo**: in testa **Cosa significa** e **Cosa fare**; sotto il nome di ogni account le azioni della riga: **Conferma** (per le proposte), **Scegli il titolare** / **Scegli un altro** (apre il pannello), **È un servizio**, **Non segnalare più…** (finestra con motivo e scadenza, solo per quella voce).
- **Non segnalare più** in blocco: dentro un controllo, seleziona le righe, scrivi il **motivo** (obbligatorio) e, se serve, **Fino al**. La voce esce dal controllo, non apre più alert e l'alert aperto passa a «Rischio accettato». Per i fornitori vale per tutta la ditta. Le voci stanno nel chip **Non segnalati** (motivo, chi, quando, scadenza, cosa coprirebbero oggi) e in Soppressioni, con il promemoria prima della scadenza; **Segnala di nuovo** (con motivo) le riattiva. Ogni scelta resta nell'audit del portale.
- **Clic sulla riga**: pannello a lato con titolare, altri account della stessa persona o ditta e la scelta del titolare. La scelta su AD o Microsoft 365 vale anche in Utenti e Account AD; **Torna automatico** la annulla. Azioni in blocco: conferma, servizio, nessun titolare, torna automatico. Excel, PDF e CSV.
- Lo stesso pannello si apre dal nome nella cronologia VPN, nel Registro accessi, nella scheda del dipendente (**Account e accessi**), nella scheda del fornitore (**Accessi IT**) e da Ctrl+K.

**Collegamenti nel resto del SOC**

- **Alert**: riquadro **Collegato a** con PC, asset, persona (dall'account o dall'utente principale del PC in Intune) e fornitore; **Apri incidente** registra l'incidente con gli asset coinvolti.
- **Scheda PC**: **Utente e asset secondo le fonti** confronta l'utente principale di Intune con l'assegnatario dell'asset; se non coincidono compare **Fonti in disaccordo** e, a chi configura il SOC e può modificare l'asset, **Assegna l'asset a … (come in Intune)**. Sotto, i ticket dell'asset dal modulo Ticket.
- **Ticket SOC**: **Apri il ticket per la ditta** crea il ticket nel modulo Ticket delegato al fornitore scelto (proposto il «Fornitore IT di supporto» delle Impostazioni ISO), con il PC coinvolto; i due ticket restano collegati.

## Permessi

Vede le pagine chi vede il Security Center. Il riquadro **Dove è entrato**, l'elenco dei singoli **accessi a Microsoft 365** e gli alert su file e chiavette USB della persona si vedono solo con l'azione **«Consultare il registro accessi»**; ogni volta che qualcuno li vede resta tra le consultazioni del Registro accessi (Attività della raccolta › Consultazioni, «Riquadro del registro visto nella scheda PC o persona») e nel flusso sigillato «Consultazioni». Tipo, responsabile, etichette, note e abbinamento all'anagrafica solo chi ha il permesso di configurazione del SOC. Ogni apertura della scheda, modifica ed export resta nell'audit del portale.
