# Assistenza remota: preparare share, PC e Teams

Ordine: share → script → criteri di gruppo → Teams → `.env` → permessi → [collaudo](CHECKLIST_COLLAUDO.md) su un PC di prova → tutti i PC. I nomi `ESEMPIO\…` sono segnaposto.

## 1. Gruppi e share

1. Crea il gruppo AD `GG-Assistenza-Tecnici` con i soli due tecnici.
2. Trova l'account con cui gira il servizio django-q dell'HUB (Utilità di pianificazione o Servizi): è lui che pulisce la share. Se è un account di sistema, usa l'account computer del server, `ESEMPIO\SERVERHUB$`.
3. Sul file server, da PowerShell come amministratore:

   ```powershell
   .\prepara-share.ps1 -Percorso D:\Condivise\AssistenzaRemota -Dipendenti 'ESEMPIO\Domain Users' `
       -Tecnici 'ESEMPIO\GG-Assistenza-Tecnici' -AccountHub 'ESEMPIO\SERVERHUB$' -WhatIf
   ```

   Se l'elenco è giusto, ripeti senza `-WhatIf`.

| Chi | Sulla cartella | Sui file |
|---|---|---|
| Dipendenti | creano file, non vedono l'elenco | modificano ed eliminano solo i propri |
| Tecnici | vedono l'elenco | leggono ed eliminano |
| Account HUB | vede l'elenco | elimina, non legge il contenuto |

Escludi la cartella dai backup: gli inviti durano un'ora.

## 2. Script

1. In `cnassist.ps1` e `cnassist-tech.ps1` scrivi il percorso vero in `$SHARE` (`\\SERVER\AssistenzaRemota$`). L'installazione si rifiuta finché resta `DA-CONFIGURARE`.
2. Copia i file di `client/assistenza-remota/` in una cartella di SYSVOL o in una share che **solo gli amministratori** possono modificare: girano come SYSTEM su tutti i PC.
3. GPO per tutti i PC: Configurazione computer › Criteri › Impostazioni di Windows › Script › Avvio › scheda «Script di PowerShell» › `registra-protocolli.ps1`.
4. GPO separata, filtrata sui PC dei due tecnici: stesso script, parametro `-Tecnico`. Escludi quei PC dalla prima GPO: senza `-Tecnico` lo script toglie `cnassist-tech`.
5. Per disinstallare: parametro `-Rimuovi`.

Risultato: script in `C:\Program Files\CNHub`, che gli utenti leggono ma non modificano, e protocolli in `HKLM\SOFTWARE\Classes`.

Se una GPO impone `AllSigned` a PowerShell, gli script vanno firmati: `-ExecutionPolicy` non la scavalca.

## 3. Edge: aprire lo script senza domanda

Configurazione computer › Modelli amministrativi › Microsoft Edge › «Definisci un elenco di protocolli che possono avviare un'applicazione esterna dalle origini elencate senza chiedere conferma» (`AutoLaunchProtocolsFromOrigins`):

```json
[{"protocol":"cnassist","allowed_origins":["https://hub.costruzioninovicrom.it","https://hub.cnovicrom.local"]}]
```

Per i PC dei tecnici aggiungi la voce per `cnassist-tech`:

```json
[{"protocol":"cnassist","allowed_origins":["https://hub.costruzioninovicrom.it","https://hub.cnovicrom.local"]},
 {"protocol":"cnassist-tech","allowed_origins":["https://hub.costruzioninovicrom.it","https://hub.cnovicrom.local"]}]
```

Gli script parlano sempre con `https://hub.costruzioninovicrom.it`: dai PC il suo certificato deve essere valido e il nome deve portare al server interno. Chrome ha un criterio con lo stesso nome.

## 4. Assistenza remota di Windows

Configurazione computer › Modelli amministrativi › Sistema › Assistenza remota:

| Criterio | Valore |
|---|---|
| Configura Assistenza remota su richiesta | Attivata; controllo remoto del computer consentito; durata massima del ticket **1 ora** |
| Configura Offerta di Assistenza remota | **Disattivata** |
| Consenti solo connessioni da computer con Windows Vista o versioni successive | Attivata: cifra di più l'invito |

Se sul PC compare la richiesta UAC, il tecnico vede lo schermo nero finché il dipendente non risponde. Per cambiarlo esiste un criterio di sicurezza («Controllo dell'account utente: consenti alle applicazioni con accesso all'interfaccia utente di richiedere l'elevazione…»), che però riduce la protezione: decidilo tu, qui non è previsto.

## 5. Firewall

Configurazione computer › Impostazioni di Windows › Impostazioni sicurezza › Windows Defender Firewall con sicurezza avanzata › Regole connessioni in entrata › Nuova regola › **Predefinita: Assistenza remota**. Tieni solo il profilo **Dominio**.

Per la VPN servono anche il passaggio del traffico tra tecnici e PC sul firewall aziendale e il profilo Dominio attivo sulla scheda VPN.

## 6. Teams

1. Crea una chat di gruppo con i soli due tecnici.
2. Nella chat: ⋯ › **Workflows** (Flussi di lavoro) › modello «Invia avvisi webhook a una chat» («Post to a chat when a webhook request is received»). Non usare «Connettori» di Office 365: sono in dismissione.
3. Scegli la chat, salva e copia l'indirizzo.
4. Mettilo in `ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL` nel `.env` del server. È un segreto: chi lo ha può scrivere nella chat. Se esce, ricrea il flusso.
5. Aggiungi l'altro tecnico come comproprietario del flusso in Power Automate: se il proprietario viene disattivato, il flusso si ferma.

Il server deve poter uscire in HTTPS verso l'indirizzo del flusso.

## 7. HUB

1. `.env`: `ASSISTENZA_REMOTA_RETI`, `ASSISTENZA_REMOTA_PROXY_IPS`, `ASSISTENZA_REMOTA_SHARE`, webhook. In `PROXY_IPS` vanno **tutti** i server con il connettore Entra (portale Entra › Application Proxy › Connettori) e il server del portale.
2. Amministrazione › ACL canonico › «User Override»: ALLOW su «Collegarsi ai PC» alle due persone.
3. Per ultimo `ASSISTENZA_REMOTA_ATTIVA=1` e riavvio.

4. In `web.config`, dentro `<rewrite><rules>` e subito dopo la regola `IpClientReale`, aggiungi la regola che ammette gli script solo in HTTPS:

   ```xml
   <rule name="AssistenzaRemotaSoloHttps" stopProcessing="true">
     <match url="^assistenza-remota/client/" />
     <conditions><add input="{HTTPS}" pattern="^off$" /></conditions>
     <action type="CustomResponse" statusCode="403" statusReason="HTTPS richiesto" statusDescription="HTTPS richiesto" />
   </rule>
   ```

   Django dietro IIS non distingue HTTP da HTTPS, quindi il controllo sta qui. Gli script usano comunque sempre HTTPS.

## 8. Evento 4688: il codice sulla riga di comando

`msra.exe` riceve il codice sulla riga di comando e `powershell.exe` il token. Se è attivo «Includi riga di comando negli eventi di creazione dei processi», finiscono nell'evento 4688 e, se raccolto, in BusinessLOG.

Verifica su un PC:

```powershell
auditpol /get /subcategory:"{0CCE922B-69AE-11D9-BED3-505054503030}"
Get-ItemProperty HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Audit -EA 0 | Select ProcessCreationIncludeCmdLine_Enabled
```

Se la riga di comando è registrata, in ordine di preferenza:

1. in BusinessLOG maschera la riga di comando per `msra.exe` e per `cnassist*.ps1`, tenendo l'evento;
2. se non si può, escludi dalla raccolta i 4688 di `msra.exe` con `/saveasfile` o `/openfile`: chi si è collegato, a quale PC e quando resta nell'audit dell'HUB;
3. limita la lettura del registro Sicurezza agli amministratori (è già così di serie).

Rischio residuo: il codice vale al massimo un'ora, serve anche il file sulla share, leggibile solo dai tecnici, e il «Sì» del dipendente. Il token vale una volta e 5 minuti. Controlla anche che WatchGuard EPDR non conservi le righe di comando in chiaro.
