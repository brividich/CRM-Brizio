# Modulo Microsoft Defender

Il modulo Defender elabora le email di notifica sulle vulnerabilità e le trasforma in finding CVE, evidenze e ticket di remediation.

## Flusso

```
email vulnerabilità -> parser -> finding CVE -> evidenze -> ticket di remediation
```

## Cosa produce

| Elemento | Significato |
| --- | --- |
| Finding CVE | CVE, prodotto interessato, CVSS, dispositivi esposti |
| Evidenza | Prove a supporto (report, dettagli) |
| Ticket | Unità di remediation che aggrega le CVE correlate |

## Deduplica e ricorrenze

- I finding sono deduplicati per `(sorgente, dedup_hash)`: la stessa CVE sullo stesso prodotto non genera doppioni.
- Se una vulnerabilità già chiusa **si ripresenta**, il ticket può riaprirsi (configurabile in Ticketing).
- L'**aggregazione per prodotto** raggruppa più CVE dello stesso prodotto in un unico ticket, così la remediation è per prodotto e non per singola CVE.

## Priorità

Usa il **CVSS** e il numero di **dispositivi esposti** per stabilire la priorità di lavorazione: i ticket con CVSS alto e ampia esposizione vanno per primi. Gli SLA per severità (sezione Ticketing) guidano gli avvisi di scadenza.

## Quali PC: la lettura «CVE viste da Defender»

La mail di notifica dice solo **quanti** dispositivi sono esposti, e il numero cambia da una mail all'altra: la scheda dell'alert mostra quello dell'ultima mail e, tra parentesi, quelli delle mail precedenti. I **nomi dei PC** arrivano dalla lettura **CVE viste da Defender** (ogni mattina alle 06:25): la scheda li elenca sotto «Perché è stato generato», e **Riverifica** chiude l'alert quando Defender non vede più la CVE su nessun PC (lo fa anche da sola, una volta l'ora).

Se la scheda dice «I PC non si vedono: la lettura non riesce (403…)», all'app del portale in Microsoft Entra mancano i permessi dell'API **WindowsDefenderATP**. Da [entra.microsoft.com](https://entra.microsoft.com) › Applicazioni › Registrazioni app › l'app del portale › **Autorizzazioni API** › Aggiungi un'autorizzazione › **API usate dall'organizzazione** › cerca «WindowsDefenderATP» › **Autorizzazioni dell'applicazione** › spunta `Vulnerability.Read.All` e `Machine.Read.All` › Aggiungi › **Concedi consenso amministratore**. Poi in Letture automatiche «CVE viste da Defender» › **Esegui ora**.

## Collegamento agli asset

I finding possono essere collegati agli asset del registro HUB tramite `collega_asset_security`, così una vulnerabilità è ricondotta al dispositivo reale.
