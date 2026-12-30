# `assistenza_remota` — assistenza remota con un clic

Area **IT** · URL `/assistenza-remota/` · codice [`django_app/assistenza_remota/`](../../django_app/assistenza_remota/)

[← Catalogo moduli nel README](../../README.md#-catalogo-moduli)

## Sintesi

Il dipendente preme «Richiedi assistenza»; un tecnico autorizzato preme «Collegati» e lavora sul suo PC con l'Assistenza remota di Windows (`msra.exe`). Nessun codice da dettare e nessun ticket.

## Flusso

1. Il pulsante crea la richiesta e apre `cnassist:<token>`.
2. `cnassist.ps1` genera il codice, salva l'invito sulla share e comunica all'HUB codice, nome del PC, nome del file e utente Windows.
3. La richiesta diventa «In attesa del tecnico»: solo ora partono la notifica nel portale e il messaggio Teams.
4. «Collegati» prende in carico e apre `cnassist-tech:<token>`; `cnassist-tech.ps1` ritira il codice, una volta sola, e apre l'invito.
5. Il dipendente conferma nella finestra di Windows. Il tecnico preme «Chiudi».

Scadenze: token 5 minuti, invito e codice 1 ora, richiesta presa in carico e mai chiusa 8 ore.

## Regole

- Una sola richiesta aperta per persona (o sessione, senza login) e per PC. Chi ha fatto il login prevale su una richiesta senza login dallo stesso PC.
- Senza login nome e PC sono «non verificati (senza login)» nel portale e su Teams.
- Limiti senza login: 5 ogni 10 minuti per IP, 30 all'ora in tutto.
- Collegarsi richiede il permesso `assistenza_remota.gestione` dato alla persona. Le stesse persone ricevono le notifiche.
- Rete ammessa: vedi [05_SECURITY_BOUNDARIES.md](../ai/05_SECURITY_BOUNDARIES.md).

## Impostazioni (`.env`)

| Variabile | Valore |
|---|---|
| `ASSISTENZA_REMOTA_ATTIVA` | `1` accende il servizio; di serie è spento |
| `ASSISTENZA_REMOTA_RETI` | reti dei PC e della VPN in CIDR, separate da virgola |
| `ASSISTENZA_REMOTA_PROXY_IPS` | IP di tutti i connettori Entra Application Proxy e del server del portale |
| `ASSISTENZA_REMOTA_SHARE` | cartella condivisa degli inviti, la stessa scritta negli script |
| `ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL` | indirizzo del flusso Teams: segreto |
| `DOCUMENT_ENCRYPTION_KEY` | già usata dal portale; senza, le richieste sono rifiutate |

## Attivazione

`migrate`, `collectstatic`, `setup_q_schedules`, poi [GUIDA_GPO.md](../assistenza_remota/GUIDA_GPO.md) e [CHECKLIST_COLLAUDO.md](../assistenza_remota/CHECKLIST_COLLAUDO.md).
