# Persone: utenti e gruppi di Microsoft 365

La voce **Persone** del SOC raccoglie in una scheda tutto quello che il portale sa di un account: Microsoft 365, anagrafica, PC, accessi, gruppi mail, ticket. Le pagine sono tre: **Utenti**, **Gruppi mail**, **Modifiche ai gruppi**.

## Da dove arrivano i dati

La lettura automatica **«Utenti e gruppi Microsoft 365»** gira ogni mattina alle **06:35** (Impostazioni › Letture automatiche, dove c'è anche «Esegui ora»). Chi configura il SOC ha il pulsante **«Aggiorna ora da Microsoft 365»** in cima a Utenti e Gruppi mail.

Legge da Microsoft Graph, in sola lettura:

- gli **account** di Entra ID, dipendenti e ospiti: nome, account, mail e altri indirizzi, reparto, qualifica, sede, telefoni, licenze, data di creazione, ultimo cambio password, se arrivano da Active Directory;
- l'**ultimo accesso** (serve il permesso `AuditLog.Read.All`);
- la **MFA registrata** e se l'account ha un ruolo di **amministratore** (stesso permesso, con Entra ID P1);
- i **gruppi**: liste di distribuzione, gruppi Microsoft 365 (Teams, SharePoint), gruppi di sicurezza con e senza mail, con **membri diretti** e **proprietari** (permesso `GroupMember.Read.All`).

Se manca un permesso facoltativo la lettura va avanti senza quel dato e lo scrive nell'esito. Le **liste di distribuzione dinamiche di Exchange** non sono esposte da Graph e non compaiono.

Ogni account si collega da solo alla persona dell'anagrafica per mail aziendale, mail di notifica o nome di accesso (le stesse regole del riesame degli accessi). Gli altri si classificano da soli: ospite → *Esterno*; disabilitato senza licenza ma con mail → *Casella condivisa o sala*; il resto → *Da classificare*.

## Utenti

Una riga per account. In cima chi ha problemi gravi.

- **Filtri rapidi**: Dipendenti, Da classificare, Esterni, **Ex dipendenti attivi** (cessati in anagrafica con l'account ancora abilitato), **Inattivi da 90 giorni** (abilitati con licenza senza accessi), **Senza MFA**, **Amministratori**, Disabilitati, Abilitati senza licenza, **PC con problemi** (non cifrato, non conforme o che non si sincronizza con Intune), Non più in Microsoft 365. «Tutti» esclude gli account eliminati da Microsoft 365.
- **Menu**: reparto, licenza, tipo, etichetta; la ricerca trova nome, account, mail, alias, telefono, responsabile, etichette, nome del PC.
- **Esporta**: Excel, PDF o CSV delle righe del filtro, con le colonne della pagina.
- **Clic sulla riga**: anteprima a lato. **Clic sul nome**: scheda completa.
- **Azioni in blocco** (caselle a sinistra): apri un ticket con un'attività per account; chi configura il SOC imposta anche tipo, responsabile, aggiunge o toglie un'etichetta.

## Scheda utente

In testata stato dell'account, MFA, amministratore, esterno, cessazione, etichette, contatti, e i pulsanti verso **Scheda anagrafica**, **Registro accessi**, **Accessi VPN**, **Scarica PDF**, **Scarica Excel**, **Apri un ticket**. Il riquadro **Da controllare** conta i problemi trovati.

Le sezioni:

- **Panoramica**: cosa controllare (ex dipendente attivo, amministratore senza MFA, senza MFA, nessun accesso da oltre 90 giorni, password solo cloud ferma da oltre un anno, account da classificare, problemi Intune dei suoi PC), dati di Entra ID, licenze, persona dell'anagrafica.
- **Gruppi**: gruppi di cui è membro diretto, gruppi **ereditati** tramite un gruppo annidato, gruppi di cui è **proprietario**, entrate e uscite dai gruppi.
- **Dispositivi e dotazioni**: PC di Intune di cui è utente principale (conformità, BitLocker, ultima sincronizzazione), asset assegnati alla persona, licenze software assegnate per nome.
- **Accessi**: ultimo accesso a Microsoft 365, account di Active Directory (stato, ultimo accesso al dominio, password, gruppi privilegiati), accessi VPN degli ultimi 30 giorni.
- **Ticket**: ticket del SOC che citano l'account o il nome.
- **Storico**: chi ha aperto o cambiato la scheda (audit del portale).
- **Gestione** (chi configura il SOC): tipo di account, persona dell'anagrafica (automatica, nessuna o scelta a mano), responsabile, etichette, note. La lettura da Microsoft non le cambia mai.

Le modifiche all'account in Microsoft 365 (disabilitarlo, cambiare licenze o gruppi) si fanno dall'interfaccia di amministrazione Microsoft: il SOC le legge al giro successivo.

**Si arriva alla scheda anche da**: il nome dell'utente nella scheda PC e nella colonna Utente di Dispositivi, il pannello di un utente negli Accessi VPN, Registro accessi › Persona o PC («Scheda utente»), la scheda del dipendente in Anagrafica (riquadro «Account Microsoft 365»), la ricerca del SOC e «Cerca o vai a…» (Ctrl+K).

## Gruppi mail

Il **report dei gruppi** si aggiorna da solo ogni mattina. Filtri: liste di distribuzione, gruppi Microsoft 365, sicurezza con mail, sicurezza, **con esterni** (ospiti e contatti fuori dall'azienda), **senza proprietario** (liste e gruppi Microsoft 365 non gestiti da AD), vuoti, dinamici, non più in Microsoft 365.

- **Excel / PDF / CSV**: un gruppo per riga.
- **Report membri (Excel)**: una riga per gruppo e membro, per tutti i gruppi del filtro.
- **Scheda del gruppo**: proprietari, membri diretti con stato dell'account (disabilitato, cessato), gruppi che lo contengono, regola dei membri dinamici, nota del SOC, storico di entrate e uscite, export dei membri.

## Modifiche ai gruppi

Chi è entrato o uscito da un gruppo, visto confrontando una lettura con la precedente: chi entra ed esce tra due letture non compare, e la prima lettura non registra «entrate». Periodo 7, 30, 90 o 365 giorni, filtro entrate/uscite, ricerca, export. A video le 500 più recenti, l'export le contiene tutte. Lo storico si tiene due anni.

## Permessi

Vede le pagine chi vede il Security Center. Tipo, responsabile, etichette, note e abbinamento all'anagrafica solo chi ha il permesso di configurazione del SOC. Ogni apertura della scheda, modifica ed export resta nell'audit del portale.
