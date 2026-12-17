# Modulo WatchGuard

Il modulo WatchGuard elabora i report periodici del firewall/UTM e li trasforma in metriche e alert.

## Input supportati

Report ricorrenti (tipicamente via email) con i dati di sintesi del dispositivo: volumi di traffico, minacce bloccate, tentativi di intrusione, stato dei servizi. Gli esempi sotto sono **sintetici**.

## Metriche prodotte

| Metrica | Significato |
| --- | --- |
| threats_blocked | Minacce bloccate nel periodo |
| intrusion_attempts | Tentativi di intrusione rilevati |
| top_sources | Sorgenti più attive |
| service_health | Stato dei servizi del dispositivo |

## Regole tipiche

- Alert se `intrusion_attempts` supera una soglia rispetto alla baseline.
- Alert se `service_health` segnala un servizio degradato.
- Alert di **sorgente silente** se il report atteso non arriva (heartbeat).

## Riduzione del rumore

I firewall generano molti eventi ripetitivi. Usa:

- **Cooldown** e **deduplica** sulle regole per evitare raffiche.
- **Soppressioni** per eventi noti e benigni (es. scansioni note), con una scadenza.

## Firebox via SNMP e avvisi PSIRT

- I Firebox monitorati in **Contatori IT** mandano al SOC (fonte «Contatori IT · apparati di rete») un evento quando una condizione si apre e uno quando rientra, che chiude l'alert: firme antivirus (GAV) o IPS non aggiornate da più di **3 giorni**, LiveSecurity in scadenza entro **60 giorni** (gravità alta entro **30**), tunnel IPsec scesi a **0** per due controlli (o sotto il «minimo atteso»), CPU media 5 minuti sopra l'**80%** per **3** controlli di fila, riavvio. Il cambio di versione Fireware resta un evento informativo. Soglie in Impostazioni › «Firebox WatchGuard».
- **Avvisi PSIRT**: con «Leggi gli avvisi PSIRT di WatchGuard ogni mattina» acceso (spento di default) il SOC legge psirt.watchguard.com alle 07:05 e apre un alert solo se l'avviso colpisce il Fireware attivo di un Firebox o la versione dell'agente WatchGuard di qualche PC (gravità dal CVSS). Si chiude da solo dopo l'aggiornamento. La partizione di backup del Firebox non conta: non è in esecuzione.

## Limiti

Il modulo lavora sui report di sintesi, non sui log grezzi in tempo reale: è complementare alla console del vendor, non la sostituisce.
