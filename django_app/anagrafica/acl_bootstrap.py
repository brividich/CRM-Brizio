from __future__ import annotations

import logging

from django.db import transaction

from core.acl_bootstrap_base import run_bootstrap

logger = logging.getLogger(__name__)

# Bump alla v3: aggiunge i permessi canonici Skill Matrix MOD.187.
# Bump alla v4: aggiunge il binding route della pagina Impostazioni Skill Matrix
# (anagrafica:skm_impostazioni → manage), così si ri-registra negli ambienti già a v3.
# Bump alla v5: aggiunge i permessi/binding canonici MOD.128 MPQ (processi qualificati).
# Bump alla v6: aggiunge i binding delle route di gestione (CRUD) MOD.128 → manage.
# Bump alla v7: due filoni paralleli avevano entrambi scelto la v7 —
#   (a) binding route dello Scadenzario abilitazioni (F10, anagrafica:skm_scadenzario → manage);
#   (b) permesso/binding canonico dell'endpoint unico di export (anagrafica:export → anagrafica.export.use).
# Bump alla v8: unione dei due. La chiave DEVE essere NUOVA: un ambiente gia' arrivato
#   a "v7" con uno solo dei due filoni non ri-registrerebbe i binding dell'altro, e in
#   ACL_STRICT_CANONICAL una route non mappata viene NEGATA a tutti i non-superuser (403).
# Bump alla v9: permessi/binding canonici del Recruiting MOD. 05-01.
# Bump alla v10: binding delle azioni per riga sui criteri Recruiting
#   (toggle/elimina/sposta). Chiave NUOVA: un ambiente già a v9 non
#   ri-registrerebbe i binding nuovi e in ACL_STRICT_CANONICAL le tre route
#   verrebbero negate a tutti i non-superuser.
# Bump alla v11: binding delle azioni ciclo di vita scheda (annulla/riapri).
# Bump alla v12: permessi canonici delle SEZIONI riservate (HR, visite, formazione,
#   sezioni admin della scheda) + permesso statistiche della scheda dipendente.
#   Vedi _SEZIONI_CANONICAL: sono permessi "solo definizione", senza
#   RoutePermissionBinding, per non cambiare l'enforcement del middleware su route
#   oggi raggiungibili. Chiave NUOVA: un ambiente già a v11 non registrerebbe i
#   nuovi permessi/grant delle sezioni.
# Bump alla v13: permesso canonico dei documenti nelle cartelle riservate
#   (PERM_DOCUMENTI_RISERVATI). La cache vive nel DB e sopravvive ai deploy: senza
#   chiave nuova un ambiente già a v12 non registrerebbe il permesso.
# Bump alla v14: permesso e binding della rimozione motivata visite mediche.
# Bump alla v15: permessi e binding della Reportistica componibile.
# Bump alla v16: binding Recruiting di pipeline, offerta e posizioni aperte.
# Bump alla v19: binding della pagina P11TF12 in Qualifiche (anagrafica:mpq_p11tf12 → view).
# Bump alla v20: sezioni dedicate dei processi qualificati (anagrafica:mpq_sezione, mpq_sezione_export).
# Bump alla v21: guida PDF, MOD.176 in officina ed export del processo (mpq_guida_pdf, mpq_officina,
#   mpq_processo_export → view; registrare in officina resta «gestisci», controllato nella view).
# Bump alla v22: registro SGI nei riferimenti MOD.128 (mpq_riferimento_verificato → gestisci,
#   mpq_sgi_cerca → view).
# Bump alla v23: scheda e azioni della Skill Matrix (skm_scheda → view, skm_azione → gestisci).
# Bump alla v24: emissioni MOD.187 (elenco, firma, PDF → view; emetti → gestisci).
# Bump alla v25: categorie protette L.68/99 nel Recruiting (permesso anagrafica.recruiting.l68,
#   registro e quadro d'obbligo → l68; diario e allegati del candidato → view/gestisci).
# Bump alla v26: rapporto PDF della verifica macchina (mpq_verifica_rapporto → view) e configurazione
# proposta del processo (mpq_completa → gestisci).
_BOOTSTRAP_CACHE_KEY = "anagrafica_acl_bootstrap_v26"

# ── ACL v2 canonico — Skill Matrix MOD.187 ─────────────────────────────────────
# Rende le route Skill Matrix governabili da /admin-portale/acl-canonico/ (e
# applicabili dal middleware in ACL_STRICT_CANONICAL). Senza questi binding, in
# strict-mode le route sarebbero raggiungibili solo dal superuser.
MODULE = "anagrafica"
PERM_SKM_VIEW = "anagrafica.skillmatrix.view"
PERM_SKM_MANAGE = "anagrafica.skillmatrix.manage"

_SKM_CANONICAL = {
    PERM_SKM_VIEW: {
        "label": "Skill Matrix - Visualizza",
        "description": "Matrice persone×macchine (abilitazioni MOD.187), sola lettura.",
    },
    PERM_SKM_MANAGE: {
        "label": "Skill Matrix - Gestisci",
        "description": "Validazione match asset, refresh semestrale CAR, import baseline.",
    },
}

_SKM_ROUTE_BINDINGS = {
    "anagrafica:skill_matrix_macchina": PERM_SKM_VIEW,
    "anagrafica:skm_copertura": PERM_SKM_VIEW,
    "anagrafica:skm_scheda": PERM_SKM_VIEW,
    "anagrafica:skm_azione": PERM_SKM_MANAGE,
    "anagrafica:skm_emissioni": PERM_SKM_VIEW,
    "anagrafica:skm_emissione": PERM_SKM_VIEW,
    "anagrafica:skm_emissione_pdf": PERM_SKM_VIEW,
    "anagrafica:skm_emissione_immagine": PERM_SKM_VIEW,
    "anagrafica:skm_mia_immagine": PERM_SKM_VIEW,
    "anagrafica:skm_emetti": PERM_SKM_MANAGE,
    "anagrafica:skm_match_validazione": PERM_SKM_MANAGE,
    "anagrafica:skm_refresh": PERM_SKM_MANAGE,
    "anagrafica:skm_scadenzario": PERM_SKM_MANAGE,
    # Pagina Impostazioni: permesso delle impostazioni del modulo (core/permessi/impostazioni.py).
    "anagrafica:skm_impostazioni": "anagrafica.impostazioni.manage",
}

# Grant di default (CREATE-ONLY: non sovrascrive le scelte fatte in ACL canonico).
_SKM_ROLE_GRANTS = {
    "admin": {PERM_SKM_VIEW, PERM_SKM_MANAGE},
    "amministrazione": {PERM_SKM_VIEW, PERM_SKM_MANAGE},
    "qualita": {PERM_SKM_VIEW, PERM_SKM_MANAGE},
    "caporeparto": {PERM_SKM_VIEW, PERM_SKM_MANAGE},
}


# ── ACL v2 canonico — MOD.128 MPQ (processi qualificati) ───────────────────────
# Rende governabili da /admin-portale/acl-canonico/ (ed enforce-abili dal
# middleware in ACL_STRICT_CANONICAL) le route della vista MOD.128. Le pagine
# sono di sola lettura → binding su VIEW; MANAGE è definito e pronto per i futuri
# endpoint di data-entry (F5), oggi il data-entry passa da Django admin.
PERM_MPQ_VIEW = "anagrafica.mpq.view"
PERM_MPQ_MANAGE = "anagrafica.mpq.manage"

_MPQ_CANONICAL = {
    PERM_MPQ_VIEW: {
        "label": "Processi qualificati MOD.128 - Visualizza",
        "description": "Cruscotto/vista/dettaglio dei processi qualificati (MPQ), sola lettura.",
    },
    PERM_MPQ_MANAGE: {
        "label": "Processi qualificati MOD.128 - Gestisci",
        "description": "Gestione processi/abilitazioni/certificazioni MPQ (data-entry, F5).",
    },
}

_MPQ_ROUTE_BINDINGS = {
    "anagrafica:mpq_cruscotto": PERM_MPQ_VIEW,
    "anagrafica:mpq_vista": PERM_MPQ_VIEW,
    "anagrafica:mpq_p11tf12": PERM_MPQ_VIEW,
    "anagrafica:mpq_sezione": PERM_MPQ_VIEW,
    "anagrafica:mpq_sezione_export": PERM_MPQ_VIEW,
    "anagrafica:mpq_guida_pdf": PERM_MPQ_VIEW,
    "anagrafica:mpq_officina": PERM_MPQ_VIEW,
    "anagrafica:mpq_processo_export": PERM_MPQ_VIEW,
    "anagrafica:mpq_processo_detail": PERM_MPQ_VIEW,
    # Gestione (CRUD) → manage
    "anagrafica:mpq_processo_create": PERM_MPQ_MANAGE,
    "anagrafica:mpq_processo_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_processo_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_cliente_list": PERM_MPQ_MANAGE,
    "anagrafica:mpq_cliente_create": PERM_MPQ_MANAGE,
    "anagrafica:mpq_cliente_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_abilitazione_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_abilitazione_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_abilitazione_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_certificazione_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_certificazione_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_riferimento_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_riferimento_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_riferimento_verificato": PERM_MPQ_MANAGE,
    "anagrafica:mpq_sgi_cerca": PERM_MPQ_VIEW,
    "anagrafica:mpq_requisito_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_sposta": PERM_MPQ_MANAGE,
    "anagrafica:mpq_matrice": PERM_MPQ_VIEW,
    "anagrafica:mpq_utensili": PERM_MPQ_VIEW,
    "anagrafica:mpq_tp": PERM_MPQ_VIEW,
    "anagrafica:mpq_registro": PERM_MPQ_VIEW,
    "anagrafica:mpq_utensile_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_utensile_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_tp_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_tp_revisione": PERM_MPQ_MANAGE,
    "anagrafica:mpq_tp_passo_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_tp_approva": PERM_MPQ_MANAGE,
    "anagrafica:mpq_tp_passo_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_registro_apri": PERM_MPQ_MANAGE,
    "anagrafica:mpq_attivita": PERM_MPQ_MANAGE,
    "anagrafica:mpq_ruolo_mansione": PERM_MPQ_MANAGE,
    "anagrafica:mpq_aggiorna_mansioni": PERM_MPQ_MANAGE,
    "anagrafica:mpq_attrezzatura_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_attrezzatura_remove": PERM_MPQ_MANAGE,
    # Persone qualificate e macchine qualificate (13/11/2026)
    "anagrafica:mpq_qualifica_macchina": PERM_MPQ_VIEW,
    "anagrafica:mpq_documento": PERM_MPQ_VIEW,
    "anagrafica:mpq_verifica_rapporto": PERM_MPQ_VIEW,
    "anagrafica:mpq_completa": PERM_MPQ_MANAGE,
    "anagrafica:mpq_elenco": PERM_MPQ_VIEW,
    "anagrafica:mpq_ruolo_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_ruolo_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_persona_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_persona_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_persona_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_evidenza_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_macchina_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_macchina_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_requisito_macchina_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_parametro_add": PERM_MPQ_MANAGE,
    "anagrafica:mpq_parametro_delete": PERM_MPQ_MANAGE,
    "anagrafica:mpq_qualifica_macchina_crea": PERM_MPQ_MANAGE,
    "anagrafica:mpq_qualifica_macchina_edit": PERM_MPQ_MANAGE,
    "anagrafica:mpq_qualifica_macchina_stato": PERM_MPQ_MANAGE,
    "anagrafica:mpq_verifica_add": PERM_MPQ_MANAGE,
}

# Grant di default (CREATE-ONLY: non sovrascrive le scelte fatte in ACL canonico).
_MPQ_ROLE_GRANTS = {
    "admin": {PERM_MPQ_VIEW, PERM_MPQ_MANAGE},
    "amministrazione": {PERM_MPQ_VIEW, PERM_MPQ_MANAGE},
    "qualita": {PERM_MPQ_VIEW, PERM_MPQ_MANAGE},
    "caporeparto": {PERM_MPQ_VIEW},
}


# ── ACL v2 canonico — Recruiting MOD. 05-01 (selezione risorse) ───────────────
# Le schede candidato contengono età, cittadinanza e note libere che possono
# riportare situazioni familiari o di salute: il grant di default è ristretto
# (nessun ruolo oltre admin/amministrazione), e in view si somma il singleton
# `RecruitingPermission` (default ADMIN), come per le visite mediche.
PERM_RECR_VIEW = "anagrafica.recruiting.view"
PERM_RECR_MANAGE = "anagrafica.recruiting.manage"
# Categorie protette L.68/99: categoria, invalidità, limitazioni, registro e quadro
# d'obbligo sono dati particolari (GDPR art. 9). Permesso a parte, sommato al
# Recruiting: chi non lo ha non vede né la sezione né le schede L.68/99 a diario.
PERM_RECR_L68 = "anagrafica.recruiting.l68"

_RECR_CANONICAL = {
    PERM_RECR_VIEW: {
        "label": "Recruiting MOD. 05-01 - Visualizza",
        "description": "Schede candidato, valutazioni di selezione e cruscotto KPI, sola lettura.",
    },
    PERM_RECR_MANAGE: {
        "label": "Recruiting MOD. 05-01 - Gestisci",
        "description": "Data-entry schede/valutazioni, secondo colloquio, transizione a onboarding, criteri.",
    },
    PERM_RECR_L68: {
        "label": "Recruiting - Categorie protette L.68/99",
        "description": (
            "Categoria protetta, invalidità e limitazioni del candidato, Registro L.68/99 e quadro "
            "dell'obbligo; diario e allegati delle schede L.68/99. Si somma a Visualizza/Gestisci."
        ),
    },
}

_RECR_ROUTE_BINDINGS = {
    "anagrafica:recruiting_list": PERM_RECR_VIEW,
    "anagrafica:recruiting_detail": PERM_RECR_VIEW,
    "anagrafica:recruiting_dashboard": PERM_RECR_VIEW,
    # Data-entry e decisioni → manage
    "anagrafica:recruiting_create": PERM_RECR_MANAGE,
    "anagrafica:recruiting_edit": PERM_RECR_MANAGE,
    "anagrafica:recruiting_step2": PERM_RECR_MANAGE,
    "anagrafica:recruiting_assumi": PERM_RECR_MANAGE,
    "anagrafica:recruiting_archivia": PERM_RECR_MANAGE,
    "anagrafica:recruiting_annulla": PERM_RECR_MANAGE,
    "anagrafica:recruiting_riapri": PERM_RECR_MANAGE,
    "anagrafica:recruiting_criteri": PERM_RECR_MANAGE,
    "anagrafica:recruiting_criterio_toggle": PERM_RECR_MANAGE,
    "anagrafica:recruiting_criterio_delete": PERM_RECR_MANAGE,
    "anagrafica:recruiting_criterio_move": PERM_RECR_MANAGE,
    # Pipeline, offerta e posizioni aperte (v16)
    "anagrafica:recruiting_pipeline": PERM_RECR_VIEW,
    "anagrafica:recruiting_posizioni": PERM_RECR_VIEW,
    "anagrafica:recruiting_posizione_detail": PERM_RECR_VIEW,
    "anagrafica:recruiting_sposta": PERM_RECR_MANAGE,
    "anagrafica:recruiting_offerta": PERM_RECR_MANAGE,
    "anagrafica:recruiting_offerta_esito": PERM_RECR_MANAGE,
    "anagrafica:recruiting_posizione_create": PERM_RECR_MANAGE,
    "anagrafica:recruiting_posizione_edit": PERM_RECR_MANAGE,
    # Diario e allegati (v25): il controllo L.68/99 sulle schede protette è nella view.
    "anagrafica:recruiting_allegato_carica": PERM_RECR_MANAGE,
    "anagrafica:recruiting_allegato_scarica": PERM_RECR_VIEW,
    "anagrafica:recruiting_allegato_elimina": PERM_RECR_MANAGE,
    "anagrafica:recruiting_evento_aggiungi": PERM_RECR_MANAGE,
    "anagrafica:recruiting_evento_elimina": PERM_RECR_MANAGE,
    # Registro L.68/99 e quadro d'obbligo (v25)
    "anagrafica:recruiting_l68": PERM_RECR_L68,
    "anagrafica:recruiting_l68_obbligo": PERM_RECR_L68,
    "anagrafica:recruiting_l68_allegato_carica": PERM_RECR_L68,
    "anagrafica:recruiting_l68_evento_aggiungi": PERM_RECR_L68,
}

# Grant di default (CREATE-ONLY: non sovrascrive le scelte fatte in ACL canonico).
_RECR_ROLE_GRANTS = {
    "admin": {PERM_RECR_VIEW, PERM_RECR_MANAGE, PERM_RECR_L68},
    "amministrazione": {PERM_RECR_VIEW, PERM_RECR_MANAGE, PERM_RECR_L68},
}


# ── ACL v2 canonico — Reportistica componibile (modelli, generazione, archivio) ──
# Documenti per clienti ed enti di certificazione con dati nominativi del
# personale: grant di default solo ai ruoli che li producono. Le sezioni con dati
# particolari (visite mediche) chiedono in view il loro permesso di sezione.
PERM_REP_VIEW = "anagrafica.reportistica.view"
PERM_REP_MANAGE = "anagrafica.reportistica.manage"

_REP_CANONICAL = {
    PERM_REP_VIEW: {
        "label": "Anagrafica - Reportistica (genera e consulta)",
        "description": (
            "Generazione dei report da modello (PDF/Excel) e consultazione dell'archivio dei "
            "documenti consegnati. Contiene dati nominativi del personale."
        ),
    },
    PERM_REP_MANAGE: {
        "label": "Anagrafica - Reportistica (gestisci modelli)",
        "description": "Creazione, modifica, duplicazione ed eliminazione dei modelli di report e dell'archivio.",
    },
}

_REP_ROUTE_BINDINGS = {
    "anagrafica:reportistica_index": PERM_REP_VIEW,
    "anagrafica:reportistica_genera": PERM_REP_VIEW,
    "anagrafica:reportistica_archivio_download": PERM_REP_VIEW,
    "anagrafica:reportistica_archivio_rigenera": PERM_REP_VIEW,
    "anagrafica:reportistica_chat": PERM_REP_VIEW,
    "anagrafica:reportistica_chat_scarica": PERM_REP_VIEW,
    "anagrafica:reportistica_chat_salva": PERM_REP_MANAGE,
    "anagrafica:reportistica_modello_create": PERM_REP_MANAGE,
    "anagrafica:reportistica_modello_edit": PERM_REP_MANAGE,
    "anagrafica:reportistica_modello_duplica": PERM_REP_MANAGE,
    "anagrafica:reportistica_modello_elimina": PERM_REP_MANAGE,
    "anagrafica:reportistica_predefiniti": PERM_REP_MANAGE,
    "anagrafica:reportistica_archivio_elimina": PERM_REP_MANAGE,
}

# Grant di default (CREATE-ONLY: non sovrascrive le scelte fatte in ACL canonico).
_REP_ROLE_GRANTS = {
    "admin": {PERM_REP_VIEW, PERM_REP_MANAGE},
    "hr": {PERM_REP_VIEW, PERM_REP_MANAGE},
    "qualita": {PERM_REP_VIEW, PERM_REP_MANAGE},
}


# ── ACL v2 canonico — endpoint unico di export liste (PDF/Excel) ──────────────
# `anagrafica:export` (/anagrafica/esporta/<key>/) è una rotta trasversale: senza
# RoutePermissionBinding canonico, con ACL_STRICT_CANONICAL=True il middleware la
# nega a TUTTI i non-superuser (deny del fallback legacy). Le liste di anagrafica
# non hanno permessi canonici in codice (i loro binding vivono in DB), quindi qui
# si registra un permesso dedicato "uso dell'export", abilitato di default a tutti
# i ruoli: il gate FINE resta la lista di origine, verificato dentro la view via
# `exports.acl_gate("/anagrafica/<lista>/")`. Chi non vede la lista non la esporta.
PERM_EXPORT = "anagrafica.export.use"

_EXPORT_CANONICAL = {
    PERM_EXPORT: {
        "label": "Anagrafica - Export liste (PDF/Excel)",
        "description": (
            "Uso dell'endpoint unico di export delle liste di anagrafica. "
            "Il contenuto esportabile resta limitato alle liste che l'utente può già vedere."
        ),
    },
}

_EXPORT_ROUTE_BINDINGS = {
    "anagrafica:export": PERM_EXPORT,
}


# ── ACL v2 canonico — sezioni riservate della scheda dipendente ───────────────
# I cancelli di queste sezioni (dati HR riservati, visite mediche, formazione,
# blocchi "admin" della scheda) storicamente guardavano solo `is_superuser` o
# `is_legacy_admin()`. Quest'ultimo e' vero soltanto per i ruoli il cui NOME e' in
# PORTAL_ADMIN_ROLE_NAMES (default {"admin"}, mai valorizzato): un ruolo come
# DIREZIONE non poteva essere abilitato in alcun modo, perche' /admin-portale/
# non governava affatto queste sezioni. Qui si registrano i permessi canonici che
# rendono quelle sezioni concedibili da /admin-portale/acl-canonico/.
#
# NOTA DELIBERATA — nessun RoutePermissionBinding per i permessi di sezione:
# questi permessi affiancano i cancelli in-view, non spostano l'enforcement sul
# middleware. Un binding di route, con ACL_STRICT_CANONICAL=True, farebbe NEGARE
# le route a tutti i ruoli senza grant esplicito: una regressione di accesso.
# Il gate resta dentro la view (vedi anagrafica/views.py) e resta ADDITIVO.
# La sola azione di eliminazione ha un binding dedicato e un gate in-view.
PERM_HR_VIEW = "anagrafica.hr.view"
PERM_VISITE_VIEW = "anagrafica.visite.view"
PERM_VISITE_DELETE = "anagrafica.visite.delete"
PERM_VISITE_EDIT = "anagrafica.visite.edit"
PERM_FORMAZIONE_VIEW = "anagrafica.formazione.view"
PERM_FORMAZIONE_MANAGE = "anagrafica.formazione.manage"
# Approvazione formale del MOD.040 Registro Corsi (MSM, o MSO quale delegato).
PERM_FORMAZIONE_APPROVE = "anagrafica.formazione.approve"
PERM_SCHEDA_MANAGE = "anagrafica.scheda.manage"
PERM_STATISTICHE_VIEW = "anagrafica.statistiche.view"
PERM_DOCUMENTI_RISERVATI = "anagrafica.documenti_riservati.view"

_SEZIONI_CANONICAL = {
    PERM_HR_VIEW: {
        "label": "Anagrafica - Dati HR riservati",
        "description": (
            "Dati personali riservati del dipendente (IBAN, codice fiscale, "
            "disabilita', contratti, retribuzioni). Dato personale: concedere "
            "solo ai ruoli con necessita' effettiva."
        ),
    },
    PERM_VISITE_VIEW: {
        "label": "Anagrafica - Visite mediche",
        "description": (
            "Visite mediche e idoneita' (dato sanitario). Concedere solo ai ruoli "
            "autorizzati al trattamento dei dati sanitari."
        ),
    },
    PERM_VISITE_EDIT: {
        "label": "Anagrafica - Modifica visite mediche",
        "description": (
            "Registrazione, modifica e superamento di visite mediche e giornate visite. "
            "Conta solo se in Permessi visite mediche e' attivo «richiedi permesso di "
            "modifica»: altrimenti chi vede le visite puo' anche registrarle."
        ),
    },
    PERM_VISITE_DELETE: {
        "label": "Anagrafica - Elimina visite mediche",
        "description": "Rimozione motivata di visite mediche errate, con audit obbligatorio.",
    },
    PERM_FORMAZIONE_VIEW: {
        "label": "Anagrafica - Formazione (visualizza)",
        "description": "Libretto formativo, attestati, piani e scadenzario formazione, sola lettura.",
    },
    PERM_FORMAZIONE_MANAGE: {
        "label": "Anagrafica - Formazione (gestisci)",
        "description": "Modifica catalogo formazione: piani, corsi, sessioni, istruttori, attestati.",
    },
    PERM_FORMAZIONE_APPROVE: {
        "label": "Anagrafica - Formazione (approva MOD.040)",
        "description": (
            "Approvazione formale del MOD.040 Registro Corsi delle edizioni completate "
            "(MT CN 06 §9.3: MSM o MSO quale delegato) e riapertura di un'edizione approvata."
        ),
    },
    PERM_SCHEDA_MANAGE: {
        "label": "Anagrafica - Gestione schede e cataloghi",
        "description": (
            "Sezioni di gestione della scheda dipendente (anagrafica civile e "
            "aziendale, reparto, username, qualifiche) e cataloghi anagrafica."
        ),
    },
    PERM_STATISTICHE_VIEW: {
        "label": "Anagrafica - Statistiche scheda dipendente",
        "description": (
            "Widget statistiche della scheda dipendente (ticket, anomalie, "
            "assenze, DPI): conteggi aggregati sull'attivita' della persona."
        ),
    },
    PERM_DOCUMENTI_RISERVATI: {
        "label": "Anagrafica - Documenti in cartelle riservate",
        "description": (
            "Documenti delle cartelle marcate come riservate (es. richiami, "
            "infortuni): scheda dipendente, download, archivio documenti ed export. "
            "Concedere solo ai ruoli che li trattano (HR, amministrazione)."
        ),
    },
}

# Grant di default (CREATE-ONLY: non sovrascrive le scelte fatte in ACL canonico).
# Solo "admin", che passerebbe comunque dal bypass legacy: gli altri ruoli nascono
# a `enabled=False` e si accendono da /admin-portale/acl-canonico/. Dati personali
# e sanitari non si concedono per default.
_SEZIONI_ROLE_GRANTS = {
    "admin": {
        PERM_HR_VIEW, PERM_VISITE_VIEW, PERM_VISITE_EDIT, PERM_VISITE_DELETE, PERM_FORMAZIONE_VIEW,
        PERM_FORMAZIONE_MANAGE, PERM_FORMAZIONE_APPROVE, PERM_SCHEDA_MANAGE, PERM_STATISTICHE_VIEW,
        PERM_DOCUMENTI_RISERVATI,
    },
}


def _norm(value: str) -> str:
    return str(value or "").strip().lower()


def _bootstrap_sezioni_canonical() -> bool:
    """Registra i permessi canonici delle sezioni riservate + grant di default."""
    from core.legacy_models import Ruolo
    from core.models import PermissionDefinition, RolePermissionGrant, RoutePermissionBinding

    changed = False
    with transaction.atomic():
        for code, payload in _SEZIONI_CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        _, created = RoutePermissionBinding.objects.get_or_create(
            route_name="anagrafica:visita_medica_elimina", path_pattern="",
            defaults={
                "match_strategy": RoutePermissionBinding.MATCH_EXACT,
                "permission_id": PERM_VISITE_DELETE, "source_app": MODULE,
                "note": "[VISITE_BOOTSTRAP] rimozione motivata visita",
                "priority": 80, "is_active": True,
            },
        )
        changed = changed or created

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, rname in roles.items():
            grants = _SEZIONI_ROLE_GRANTS.get(rname, set())
            for code in _SEZIONI_CANONICAL:
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": code in grants, "note": "[SEZIONI_BOOTSTRAP] default"},
                )
                changed = changed or created
    return changed


def _bootstrap_export_canonical() -> bool:
    """Registra permesso canonico + binding route dell'endpoint di export.

    Grant di default: abilitato per tutti i ruoli legacy (CREATE-ONLY, non
    sovrascrive le scelte fatte in /admin-portale/acl-canonico/).
    """
    from core.legacy_models import Ruolo
    from core.models import (
        PermissionDefinition, RolePermissionGrant, RoutePermissionBinding,
    )

    changed = False
    with transaction.atomic():
        for code, payload in _EXPORT_CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        for route_name, code in _EXPORT_ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[EXPORT_BOOTSTRAP] binding endpoint unico export liste",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active):
                binding.permission_id = code
                binding.is_active = True
                binding.save(update_fields=["permission", "is_active", "updated_at"])
                changed = True

        for rid in Ruolo.objects.values_list("id", flat=True):
            _, created = RolePermissionGrant.objects.get_or_create(
                legacy_role_id=int(rid), permission_id=PERM_EXPORT,
                defaults={"enabled": True, "note": "[EXPORT_BOOTSTRAP] default"},
            )
            changed = changed or created
    return changed


def _bootstrap_skillmatrix_canonical() -> bool:
    """Registra permessi canonici + binding route→permesso + grant di default."""
    from core.legacy_models import Ruolo
    from core.models import (
        PermissionDefinition, RolePermissionGrant, RoutePermissionBinding,
    )

    changed = False
    with transaction.atomic():
        for code, payload in _SKM_CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        from core.permessi.impostazioni import assicura_permesso_impostazioni

        assicura_permesso_impostazioni("anagrafica")
        for route_name, code in _SKM_ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[SKM_BOOTSTRAP] binding Skill Matrix MOD.187",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active):
                binding.permission_id = code
                binding.is_active = True
                binding.save(update_fields=["permission", "is_active", "updated_at"])
                changed = True

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, rname in roles.items():
            grants = _SKM_ROLE_GRANTS.get(rname, set())
            for code in (PERM_SKM_VIEW, PERM_SKM_MANAGE):
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": code in grants, "note": "[SKM_BOOTSTRAP] default"},
                )
                changed = changed or created
    return changed


def _bootstrap_mpq_canonical() -> bool:
    """Registra permessi canonici MOD.128 MPQ + binding route + grant di default.

    Struttura identica al bootstrap Skill Matrix (stesso pattern conservativo:
    definizioni get_or_create, binding create-only con riattivazione, grant
    create-only che non sovrascrive le scelte fatte in ACL canonico).
    """
    from core.legacy_models import Ruolo
    from core.models import (
        PermissionDefinition, RolePermissionGrant, RoutePermissionBinding,
    )

    changed = False
    with transaction.atomic():
        for code, payload in _MPQ_CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        for route_name, code in _MPQ_ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[MPQ_BOOTSTRAP] binding MOD.128 processi qualificati",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active):
                binding.permission_id = code
                binding.is_active = True
                binding.save(update_fields=["permission", "is_active", "updated_at"])
                changed = True

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, rname in roles.items():
            grants = _MPQ_ROLE_GRANTS.get(rname, set())
            for code in (PERM_MPQ_VIEW, PERM_MPQ_MANAGE):
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": code in grants, "note": "[MPQ_BOOTSTRAP] default"},
                )
                changed = changed or created
    return changed


def _bootstrap_recruiting_canonical() -> bool:
    """Registra permessi canonici Recruiting MOD. 05-01 + binding route + grant.

    Stesso pattern conservativo di Skill Matrix/MPQ. I binding sono obbligatori:
    con ``ACL_STRICT_CANONICAL`` una route non mappata viene NEGATA a tutti i
    non-superuser.
    """
    from core.legacy_models import Ruolo
    from core.models import (
        PermissionDefinition, RolePermissionGrant, RoutePermissionBinding,
    )

    changed = False
    with transaction.atomic():
        for code, payload in _RECR_CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        for route_name, code in _RECR_ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[RECR_BOOTSTRAP] binding Recruiting MOD. 05-01",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active):
                binding.permission_id = code
                binding.is_active = True
                binding.save(update_fields=["permission", "is_active", "updated_at"])
                changed = True

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, rname in roles.items():
            grants = _RECR_ROLE_GRANTS.get(rname, set())
            for code in (PERM_RECR_VIEW, PERM_RECR_MANAGE, PERM_RECR_L68):
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": code in grants, "note": "[RECR_BOOTSTRAP] default"},
                )
                changed = changed or created
    return changed


def _bootstrap_reportistica_canonical() -> bool:
    """Permessi canonici Reportistica + binding route + grant di default (stesso pattern di Recruiting)."""
    from core.legacy_models import Ruolo
    from core.models import (
        PermissionDefinition, RolePermissionGrant, RoutePermissionBinding,
    )

    changed = False
    with transaction.atomic():
        for code, payload in _REP_CANONICAL.items():
            _, created = PermissionDefinition.objects.get_or_create(
                code=code,
                defaults={"module": MODULE, "label": payload["label"],
                          "description": payload["description"], "is_active": True},
            )
            changed = changed or created

        for route_name, code in _REP_ROUTE_BINDINGS.items():
            binding, created = RoutePermissionBinding.objects.get_or_create(
                route_name=route_name, path_pattern="",
                defaults={"match_strategy": RoutePermissionBinding.MATCH_EXACT,
                          "permission_id": code, "source_app": MODULE,
                          "note": "[REP_BOOTSTRAP] binding Reportistica",
                          "priority": 80, "is_active": True},
            )
            changed = changed or created
            if not created and (binding.permission_id != code or not binding.is_active):
                binding.permission_id = code
                binding.is_active = True
                binding.save(update_fields=["permission", "is_active", "updated_at"])
                changed = True

        roles = {int(r.id): _norm(r.nome) for r in Ruolo.objects.all()}
        for rid, rname in roles.items():
            grants = _REP_ROLE_GRANTS.get(rname, set())
            for code in (PERM_REP_VIEW, PERM_REP_MANAGE):
                _, created = RolePermissionGrant.objects.get_or_create(
                    legacy_role_id=rid, permission_id=code,
                    defaults={"enabled": code in grants, "note": "[REP_BOOTSTRAP] default"},
                )
                changed = changed or created
    return changed


def _bootstrap_anagrafica_canonical() -> bool:
    """Bootstrap canonico delle aree anagrafica governate da ACL v2 (SKM + MPQ + Recruiting + Reportistica + export + sezioni)."""
    changed_skm = _bootstrap_skillmatrix_canonical()
    changed_mpq = _bootstrap_mpq_canonical()
    changed_recr = _bootstrap_recruiting_canonical()
    changed_rep = _bootstrap_reportistica_canonical()
    changed_export = _bootstrap_export_canonical()
    changed_sezioni = _bootstrap_sezioni_canonical()
    return bool(changed_skm or changed_mpq or changed_recr or changed_rep or changed_export or changed_sezioni)

_PULSANTI_DEFINITIONS = [
    {"modulo": "anagrafica", "codice": "anagrafica_index", "label": "Anagrafica - Dashboard", "url": "/anagrafica/", "hide": False},
    {"modulo": "anagrafica", "codice": "anagrafica_dipendenti", "label": "Anagrafica - Lista dipendenti", "url": "/anagrafica/dipendenti/", "hide": False},
    # NOTE: i pulsanti "Fornitori" sono ora gestiti dal modulo `fornitori`
    # (vedere fornitori/acl_bootstrap.py se creato in seguito).
    {"modulo": "anagrafica", "codice": "anagrafica_ruoli_operativi", "label": "Anagrafica - Ruoli operativi", "url": "/anagrafica/ruoli-operativi/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_mansioni", "label": "Anagrafica - Mansioni catalogo", "url": "/anagrafica/mansioni/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_qualifiche", "label": "Anagrafica - Qualifiche catalogo", "url": "/anagrafica/qualifiche/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_widget_layout", "label": "Anagrafica - API widget layout", "url": "/anagrafica/api/widget-layout/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_impostazioni_widget", "label": "Anagrafica - Impostazioni permessi widget", "url": "/anagrafica/impostazioni-widget/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_civile_save", "label": "Anagrafica - Salva anagrafica civile dipendente", "url": "/anagrafica/dipendenti/0/anagrafica-civile/salva/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_aziendale_save", "label": "Anagrafica - Salva anagrafica aziendale dipendente", "url": "/anagrafica/dipendenti/0/anagrafica-aziendale/salva/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_dipendenti_report", "label": "Anagrafica - Report/export dipendenti", "url": "/anagrafica/dipendenti/report/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_aree", "label": "Anagrafica - Reparti catalogo", "url": "/anagrafica/aree/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_ruoli_aziendali", "label": "Anagrafica - Ruoli aziendali catalogo", "url": "/anagrafica/ruoli-aziendali/", "hide": True},
    # ── Formazione HR (PATCH-01 stub — URL definitivi in PATCH-02/03) ──────
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_dashboard", "label": "Formazione - Dashboard", "url": "/anagrafica/formazione/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_piani", "label": "Formazione - Piani formativi", "url": "/anagrafica/formazione/piani/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_corsi", "label": "Formazione - Corsi", "url": "/anagrafica/formazione/corsi/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_sessioni", "label": "Formazione - Sessioni", "url": "/anagrafica/formazione/sessioni/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_istruttori", "label": "Formazione - Istruttori", "url": "/anagrafica/formazione/istruttori/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_aziende_formative", "label": "Formazione - Aziende formative", "url": "/anagrafica/formazione/aziende-formative/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_scadenzario", "label": "Formazione - Scadenzario", "url": "/anagrafica/formazione/scadenzario/", "hide": True},
    {"modulo": "anagrafica", "codice": "anagrafica_formazione_export", "label": "Formazione - Export Excel", "url": "/anagrafica/formazione/export/", "hide": True},
]


def bootstrap_anagrafica_acl_endpoints(force: bool = False) -> None:
    run_bootstrap(
        _PULSANTI_DEFINITIONS,
        _BOOTSTRAP_CACHE_KEY,
        "anagrafica",
        icona="users",
        section="anagrafica_api",
        force=force,
        bootstrap_nav_fn=_bootstrap_anagrafica_canonical,
    )
