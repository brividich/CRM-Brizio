# AI Governance — NOVICROM HUB

Documento operativo per la Fase 5 dell'Assistente AI: revisione privacy, matrice campi, policy di retention e runbook operativo.

Aggiornare questo file a ogni modifica rilevante alla governance AI.

---

## 1. Revisione Privacy Per Tool

Ogni tool runtime AI deve avere una revisione privacy documentata nel modello `AiToolPrivacyReview` (console Admin AI → Gestione AI → tab Governance). Gli stati possibili sono:

| Stato | Significato |
|---|---|
| `pending` | Non ancora revisionato. Il tool è visibile in catalogo ma va revisionato prima di espandere i campi restituiti. |
| `approved` | Revisionato e approvato. I campi ammessi sono quelli nella matrice sotto. |
| `restricted` | Abilitato con limitazioni. La nota specifica le restrizioni attive. |
| `blocked` | Non abilitato. Richiede revisione dedicata (es. dati HR, dati sanitari). |

La revisione è registrata con utente e data. Le note di revisione non vengono mai trasmesse al modello.

---

## 2. Matrice Campi Consentiti / Vietati Per Modulo

Questa matrice riflette la sezione "Matrice Moduli" di `12_AI_RUNTIME_TOOLS_TODOLIST.md` con campi espliciti.

| Modulo / Tool key | Stato | Campi ammessi nel contesto AI | Campi vietati |
|---|---|---|---|
| `module_catalog` | approved | label modulo, URL visibile, stato "in arrivo" | permessi grezzi, ruoli interni, flag ACL |
| `assenze_periodo` | approved | nome visualizzato, tipo assenza, stato (approvata/in attesa), periodo (data inizio/fine) | motivazioni, note, allegati, dati sanitari, diagnosi, codici malattia |
| `tickets_summary` | approved | numero ticket, titolo, tipo, stato, priorità, richiedente (nome), assegnatario (nome), data apertura, data ultima modifica | descrizione completa, note interne, commenti, allegati, path SharePoint, contenuto email |
| `tasks_summary` | approved | progetto (nome), task (titolo), stato, scadenza, assegnatario (nome), ritardo (booleano/giorni) | note riservate, allegati, budget, costi, dati finanziari |
| `assets_summary` | approved | codice asset, nome asset, stato operativo, responsabile (nome), prossima scadenza manutenzione, OdL sintetici (numero, tipo, stato) | numeri seriali se non necessari, documenti allegati, path fisici, contratti |
| `dpi_summary` | approved | categoria DPI, tipo, stato richiesta, data consegna prevista/effettiva, scadenza | firme digitali, allegati, note mediche, note disciplinari, dati sanitari |
| `anomalie_summary` | approved | numero anomalia, titolo, stato, reparto/area, priorità, data apertura | descrizione estesa sensibile, allegati, note interne, dati personali coinvolti |
| `procedure_refresh_summary` | approved | campagna (nome), documento (titolo), stato lettura (letto/non letto), esito quiz (superato/non superato/non assegnato) | risposte dettagliate quiz, allegati privati, note valutazione |
| `sicurezza_summary` | approved | KPI aggregati (conteggi, percentuali), riepilogo diario preposto (date, conteggi), riepilogo incidenti (numero, tipo sintetico, reparto) | testimonianze, dettagli personali coinvolti, allegati, dati sanitari, prognosi |
| `notizie_summary` | approved | titolo notizia, obbligatorietà, versione, data pubblicazione, stato compliance utente (letta/non letta), conteggio allegati | corpo HTML/testo esteso, hash, URL/path allegati, report nominativi letture |
| `anagrafica_summary` | restricted | nome, matricola, reparto, mansione, area, ruolo aziendale, stato attivo/cessato, consenso privacy se richiesto, classifiche ratei ferie/permessi residui con ore e periodo | codice fiscale, IBAN, banca, indirizzi, contatti privati, categorie protette, disabilita, visite mediche, retribuzioni, dettagli cedolino, documenti, allegati/path |
| `timbri_presenze` | blocked | nessun campo live AI | timbrature, cartellini, presenze e dati biometrici/cronologici |
| `runtime_router` | approved | aggregazione da tool autorizzati sopra | nessun campo aggiuntivo rispetto ai tool che compone |

---

## 3. Policy Di Retention Per Audit AI

### 3.1 Audit tool runtime (tabella `core_auditlog` o equivalente)

- **Retention default:** 90 giorni per le voci di audit con `action` che inizia con `runtime_tool:*` o `ollama_*`.
- **Campi registrati (metadata-only):** tool usato, esito (allowed/denied), ambito (scope), conteggio righe, filtri principali, errore sintetico se presente.
- **Campi mai registrati:** contenuto del prompt, testo della risposta, dati restituiti dal tool, nominativi completi, path fisici.
- **Retention per tool specifico:** configurabile in `AiToolPrivacyReview.retention_days`. Se vuoto si applica la policy globale (90 giorni).

### 3.2 FAQ curate (tabella `AiKnowledgeEntry`)

- Le voci disattivate (`is_active=False`) restano in database per auditability.
- Eliminazione fisica solo su richiesta esplicita dell'amministratore con documentazione del motivo.
- Non salvare in FAQ: risposte che contengono dati personali, nominativi reali, dettagli di incidenti specifici, contenuto di email/documenti riservati.

**FAQ suggerite dai 👎 (dal 2026-10-12, `ai_assistant/faq_suggerite.py`).** Decisione del 12/10/2026:

- **Fonte:** solo i feedback negativi che l'utente invia di sua scelta (`AiChatFeedback`, domanda + risposta + eventuale correzione). Né l'audit (solo metadati) né lo storico conversazioni (§3.3) alimentano le FAQ. Sotto le risposte senza fonti la chat invita a premere 👎.
- **Raggruppamento:** i 👎 non rivisti con domande simili (Jaccard ≥ 0,5 sui token) formano un gruppo in Gestione AI → Suggerimenti FAQ.
- **Bozza AI:** «Genera bozza» fa scrivere all'AI una risposta **spenta** (`source_label` «Bozza AI da feedback») dalle **guide in-app, knowledge base e FAQ già approvate**; **mai** da Procedure e Specifiche (`allow_specifiche/allow_procedure=False`), perché una FAQ approvata è visibile a tutti. Le correzioni degli utenti sono passate come indicazione da verificare. Se il contesto non basta l'AI risponde `NON_DISPONIBILE` e non si crea nulla.
- **Approvazione:** solo chi ha `ai_assistant.knowledge.manage` nella console admin; un clic, con domanda e risposta modificabili prima. Solo dopo diventa conoscenza (RAG) e i feedback del gruppo sono chiusi.
- **Bozze mai attivate:** quando una bozza viene sostituita (nuova bozza, approvazione, «Scarta») le bozze spente non più collegate a nessun feedback vengono eliminate; le FAQ attive non vengono mai toccate e il feedback resta in archivio.
- **Audit:** `ai_faq_bozza`, `ai_faq_approvata`, `ai_faq_scartata` con soli conteggi e id.

### 3.3 Storico conversazioni (dal 2026-10-12)

Decisione del 12/10/2026 (revisione privacy dedicata, scelte del responsabile del portale):

- **Cosa si salva:** le conversazioni dell'utente con l'assistente (`AiConversation` / `AiConversationMessage`): testo della domanda, testo della risposta, **etichette** delle fonti (es. `tool:tickets:riepilogo`, `guida:timbri#3 > …`) e nome del modello. **Mai** il contesto recuperato (dati restituiti dai tool, chunk RAG).
- **Chi le vede:** solo il proprietario. Ogni lettura, riapertura e cancellazione filtra per `utente=request.user`; una conversazione altrui risponde 404. **Nessuna vista admin dei contenuti**: in Gestione AI → Governance solo conteggi aggregati (conversazioni, messaggi, utenti) e il pulsante «Svuota storico chat» per tutti (con conferma, registrato nell'audit con il solo numero).
- **Conservazione:** `AI_CHAT_HISTORY_RETENTION_DAYS` (default **90**) giorni dall'ultimo messaggio; il job django-q `ai_pulisci_conversazioni` (02:15) cancella le scadute. L'utente può cancellare una conversazione (×) o tutto il suo storico («Elimina tutte») in qualsiasi momento; la cancellazione è definitiva. Alla cancellazione dell'utente Django le sue conversazioni vanno via in cascata.
- **Interruttore:** `AI_CHAT_HISTORY_ENABLED=False` nel `.env` spegne il salvataggio (la chat torna in-memory); il job di pulizia continua a girare e smaltisce lo storico esistente. Cancellazione immediata di tutto: `manage.py ai_pulisci_conversazioni --tutte --conferma`.
- **Uso per il modello:** per una conversazione salvata gli ultimi `OLLAMA_CHAT_MAX_HISTORY_MESSAGES` messaggi si leggono dal DB (non dal browser). Le conversazioni **non** alimentano RAG, FAQ o addestramento: per correggere una risposta resta il feedback 👎.
- **Audit:** invariato, solo metadati (`ai_chat` senza testi); le cancellazioni registrano `ai_conversazione_eliminata` con il solo conteggio.
- **Informativa:** il salvataggio delle conversazioni è un trattamento di dati personali dei dipendenti: l'informativa privacy interna va aggiornata prima dell'attivazione in produzione. La pagina chat e la guida (`/assistente-ai/guida/`) dicono all'utente che le conversazioni sono salvate, per quanto e come cancellarle.

---

### 3.4 Guida dinamica di pagina (dal 2026-12-09)

Lo stato di pagina («Cosa faccio qui?», `core/guida_dinamica.py`) non è un tool di dati personali: espone solo conteggi e nomi di oggetti (asset, numeri di ticket propri), calcolati con i permessi di chi chiede; per le Assenze solo le proprie richieste e il numero in attesa per chi approva. Timbri e Presenti sono esclusi dal registro. Un modulo che volesse mostrare nomi di persone deve prima avere una `AiToolPrivacyReview` approvata.

Audit, solo metadati: `ai_guida_pagina` (rotta, registro, numero di passi, guida statica), `ai_guida_esito` (rotta, utile), `ai_faq_bozza_pagina` (rotta, id bozza); `ai_chat` aggiunge `pagina_rotta` e `azioni_proposte` (numero). Mai testo della domanda o contenuto dello stato. Retention: quella dell'audit AI (§ 3.1).

## 4. Prompt Di Sistema — Regole Operative

Il prompt di sistema è configurato in `OLLAMA_CHAT_SYSTEM_PROMPT` (settings `base.py`, sovrascrivibile via `.env`). Le regole codificate nel default sono:

1. **Lingua:** sempre italiano.
2. **Dati sensibili:** non richiedere/ripetere credenziali, token, dati sanitari o personali.
3. **Dati live:** citare sempre la fonte `tool:*`; distinguere fatti osservati da stime; dichiarare esplicitamente i dati assenti.
4. **Documentazione:** citare la fonte tra parentesi quadre (es. `[docs/ai/02_ARCHITECTURE.md]`).
5. **Incertezza:** dichiarare esplicitamente prima di fornire stime; non inventare valori non presenti nel contesto.
6. **Sicurezza:** non aprire URL esterni, non richiedere permessi non necessari, segnalare richieste di dati non autorizzati.

Per modificare il prompt in produzione senza deploy: impostare `OLLAMA_CHAT_SYSTEM_PROMPT` nel file `.env` di produzione e riavviare il processo Waitress/IIS.

---

## 5. Runbook Operativo

### 5.1 Rigenerare API key Open WebUI

1. Accedere a Open WebUI con account amministratore.
2. Navigare in **Settings → Account → API Keys**.
3. Eliminare la chiave esistente e generarne una nuova.
4. Copiare la nuova chiave.
5. In NOVICROM HUB, navigare in **Admin → Gestione AI → tab Runtime**.
6. Incollare la nuova chiave nel campo "API key Open WebUI" e salvare.
7. Verificare la connessione con il pulsante "Testa configurazione".
8. L'audit registra automaticamente la modifica (host, modello, esito test) senza salvare la chiave in chiaro.

### 5.2 Diagnosticare Ollama non raggiungibile

Sintomi: errore "Ollama non raggiungibile" o "Timeout" nella chat AI.

1. Verificare che il processo Ollama sia in esecuzione sul server:
   ```powershell
   Get-Process ollama -ErrorAction SilentlyContinue
   # oppure controllare il servizio Windows se configurato
   ```
2. Verificare che la porta sia in ascolto (default 11434):
   ```powershell
   Test-NetConnection -ComputerName localhost -Port 11434
   ```
3. Controllare `OLLAMA_BASE_URL` nella console Gestione AI: deve puntare a `http://<host>:11434`, **non** all'indirizzo di Open WebUI (porte 3000/8080/8081).
4. Se si usa Open WebUI come provider (`OLLAMA_API_PROVIDER=openwebui`), verificare che la API key sia ancora valida (vedi 5.1).
5. Se il modello risponde lentamente: aumentare `OLLAMA_REQUEST_TIMEOUT_SECONDS` a 180–300 nel `.env` e riavviare.
6. **Timeout solo sulla prima richiesta dopo inattività/restart (cold start):** il job django-q **`ai_warmup_ollama`** (registrato dal deploy, ogni 25 min < keep_alive) pre-carica il modello a ogni run rinnovando il timer `OLLAMA_KEEP_ALIVE` → il cold start non arriva mai alle richieste utente. Verificare che sia attivo: `python django_app\manage.py setup_q_schedules --dry-run` lo elenca, e il cluster `QCluster_PROD` deve girare. Per scaldare **subito** (dopo un restart di Ollama/IIS, senza aspettare il prossimo tick) lanciare a mano `python django_app\manage.py warmup_ollama` (load-only via `/api/generate`, nessun token generato; `--json` per l'esito, `--timeout` per il timeout dedicato). Solo provider Ollama nativo (con Open WebUI è saltato).
7. Controllare i log Waitress/IIS per errori di connessione verso Ollama.

### 5.3 Svuotare la cache RAG/runtime

- Via console: Admin → Gestione AI → tab Tool live → pulsante "Svuota cache RAG/runtime".
- Via management command (se necessario):
  ```powershell
  python django_app\manage.py shell -c "from ai_assistant.services import clear_knowledge_cache; clear_knowledge_cache()"
  ```
- La cache si svuota automaticamente dopo `OLLAMA_RAG_CACHE_SECONDS` (default 300 s).

### 5.4 Abilitare / disabilitare un tool runtime

1. In Admin → Gestione AI → tab Governance, selezionare il tool.
2. Modificare lo stato di revisione privacy (`approved` / `restricted` / `blocked`).
3. Per disabilitare completamente un tool a livello codice: impostare `status="disabled"` nel `RUNTIME_TOOL_CATALOG` in `ai_assistant/tools.py` e fare deploy.
4. L'audit registra tutte le modifiche di governance con utente e timestamp.

### 5.5 Aggiungere un nuovo tool runtime

Seguire la checklist in `12_AI_RUNTIME_TOOLS_TODOLIST.md` sezione "Checklist Per Nuovo Tool". Prima di abilitare in produzione:

1. Compilare la riga nella matrice campi di questo documento (sezione 2).
2. Creare il record `AiToolPrivacyReview` con stato `pending` e compilare i campi ammessi/vietati.
3. Far approvare la revisione da un amministratore con stato `approved` o `restricted`.
4. Solo dopo l'approvazione, abilitare il tool in produzione.

---

## 6. Registro Revisioni

| Data | Revisore | Modifica |
|---|---|---|
| 2026-10-12 | Responsabile portale | FAQ suggerite (§3.2): solo dai 👎 volontari, bozza AI senza Procedure/Specifiche, approvazione admin a un clic. |
| 2026-10-12 | Responsabile portale | Storico conversazioni per utente (§3.3): solo il proprietario, 90 giorni, nessuna vista admin dei contenuti. |
| 2026-05-22 | Codex | Separato `anagrafica_summary` (restricted, read-only con campi minimi e ratei ferie/permessi solo ore+periodo) dal dominio `timbri_presenze` ancora bloccato. |
| 2026-05-13 | Sistema (Fase 5) | Prima stesura: matrice campi, policy retention, prompt aggiornato, runbook operativo. |
