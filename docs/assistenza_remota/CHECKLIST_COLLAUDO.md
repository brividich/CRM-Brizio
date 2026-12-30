# Assistenza remota: collaudo

Un PC di prova, il PC di un tecnico, poi lo stesso PC in VPN. «NV» = comportamento che lo sviluppo non ha potuto verificare.

## msra e share

- [ ] **NV** `msra.exe /saveasfile \\SERVER\AssistenzaRemota$\prova.msrcincident Abcd2345Efgh`, da utente normale, crea il file e apre la finestra di attesa.
- [ ] **NV** Lo stesso funziona con i permessi di `prepara-share.ps1`. Se fallisce, controlla con Process Monitor quale accesso è negato e aggiungi solo quello.
- [ ] **NV** `msra.exe /openfile <file> <codice>` dal PC del tecnico si collega senza chiedere la password.
- [ ] **NV** msra accetta un codice di 12 caratteri con lettere e cifre.
- [ ] Un altro dipendente non vede l'elenco della share e non apre il file altrui.
- [ ] **NV** Chiudendo la finestra di attesa l'invito non è più utilizzabile.

## PC del dipendente

- [ ] Dopo il riavvio esistono `C:\Program Files\CNHub\cnassist.ps1` e `HKLM\SOFTWARE\Classes\cnassist`; un utente normale non può modificarli.
- [ ] `cnassist-tech` non esiste sui PC che non sono dei tecnici.
- [ ] Il pulsante apre lo script senza domanda in Edge, da tutti e due gli indirizzi dell'HUB.
- [ ] Non resta visibile nessuna finestra di PowerShell e WatchGuard EPDR non blocca lo script.
- [ ] La finestra passa da «In preparazione» a «In attesa del tecnico» e poi a «Presa in carico».
- [ ] Con `cnassist.ps1` rinominato, dopo 60 secondi compare il messaggio chiaro; «Riprova» funziona.
- [ ] Doppio clic: una sola richiesta.

## Senza login

- [ ] Dalla LAN la pagina di login mostra il pulsante; la richiesta arriva «non verificato (senza login)».
- [ ] **Da internet**, senza VPN, su `https://hub.costruzioninovicrom.it`: il pulsante **non** c'è e `/assistenza-remota/richiesta/stato/` risponde 404. Ripeti per ogni connettore Entra, spegnendo gli altri.
- [ ] Nell'audit l'IP è quello del PC, non quello del server o `127.0.0.1`.

## Tecnici

- [ ] Senza permesso, anche da amministratore, la pagina risponde 403.
- [ ] Arrivano la notifica del portale e il messaggio Teams, con nome, PC, ora e link, senza codice.
- [ ] Con il flusso Teams spento la notifica del portale arriva lo stesso.
- [ ] **NV** I due tecnici premono «Collegati» insieme (prova su SQL Server): uno si collega, l'altro legge chi l'ha presa.
- [ ] Il collegamento parte **solo** dopo il «Sì» del dipendente; con «No» non si vede nulla.
- [ ] **NV** Il controllo del mouse chiede un secondo consenso.

## VPN

- [ ] **NV** PC in VPN, tecnico in ufficio: collegamento riuscito.
- [ ] **NV** Tecnico in VPN, PC in ufficio.
- [ ] Senza VPN il pulsante spiega che serve la VPN e il codice non parte.

## Dopo

- [ ] Entro 5 minuti dalla chiusura il file sparisce dalla share; dopo un'ora spariscono anche quelli non usati.
- [ ] L'audit dell'HUB riporta chi ha chiesto, da quale PC, chi si è collegato e quando.
- [ ] Il codice non compare in log dell'HUB, Teams, BusinessLOG (evento 4688) o console EPDR.
