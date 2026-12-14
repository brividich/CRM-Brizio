"""Recruiting MOD. 05-01 — Valutazione Selezione Risorse (strato additivo).

Modulo *additivo* dentro l'app ``anagrafica``: digitalizza il Mod. 05-01 usato da
HR per tracciare i colloqui di selezione, riusando l'Onboarding strutturato già
presente (``services/onboarding.py``) per la transizione di fine iter.

Scelte strutturali che rispondono alla certificazione UNI/PdR 125 (parità di
genere), che richiede processi di selezione oggettivi e tracciabili:

- i criteri di valutazione sono **righe di tabella** (:class:`RecruitingCriterio`),
  non campi del modello: pesi, rubriche e disattivazione sono decisioni HR
  eseguibili dall'interfaccia, senza migrazione;
- un punteggio può esistere **solo** in relazione a un criterio
  (:class:`CandidatoPunteggio`): età e cittadinanza sono campi scalari di
  :class:`Candidato` e non hanno alcun percorso, nemmeno indiretto, verso il
  calcolo del ponderato;
- ogni cambio di punteggio o di giudizio finale è registrato in
  :class:`CandidatoLog` con autore, istante e valore precedente.

Convenzioni del progetto rispettate (come ``models_mpq``):
- dipendente agganciato via ``legacy_anagrafica_id`` (IntegerField), **nessuna FK**
  al modello dipendente legacy;
- compatibilità SQL Server (mssql-django): nessun indice parziale, nessun
  ``UniqueConstraint`` con ``condition``, nessun campo ``unique`` nullable;
- FK verso gli altri modelli via *string reference* per evitare import ciclici.

Importato in ``anagrafica/models.py`` con ``from .models_recruiting import *``.
"""
from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from core import naming

from .storage import PrivateAnagraficaStorage

__all__ = [
    "RecruitingCriterio",
    "PosizioneAperta",
    "Candidato",
    "CandidatoPunteggio",
    "CandidatoLog",
    "RecruitingPermission",
    "ObbligoL68Anno",
    "RecruitingAllegato",
    "RecruitingEvento",
]


# Criteri e pesi del Mod. 05-01 originale. Servono solo a *seedare* la tabella
# alla prima migrazione: da lì in poi la fonte di verità è il DB.
CRITERI_SEED = [
    {
        "codice": "sintonia",
        "label": "Sintonia",
        "peso_percentuale": Decimal("20.00"),
        "ordine": 10,
        "descrizione": "Allineamento con il contesto e lo stile di lavoro dell'azienda.",
    },
    {
        "codice": "vicinanza",
        "label": "Vicinanza",
        "peso_percentuale": Decimal("15.00"),
        "ordine": 20,
        "descrizione": "Prossimità logistica alla sede di lavoro.",
    },
    {
        "codice": "esperienze_pregresse",
        "label": "Esperienze pregresse (altro settore)",
        "peso_percentuale": Decimal("25.00"),
        "ordine": 30,
        "descrizione": "Esperienze professionali maturate, anche in settori diversi.",
    },
    {
        "codice": "capacita_relazionali",
        "label": "Capacità relazionali",
        "peso_percentuale": Decimal("20.00"),
        "ordine": 40,
        "descrizione": "Capacità di relazione e collaborazione in squadra.",
    },
    {
        "codice": "competenze_tecniche",
        "label": "Competenze tecniche (da CV)",
        "peso_percentuale": Decimal("20.00"),
        "ordine": 50,
        "descrizione": "Competenze tecniche documentate nel curriculum.",
    },
]


class RecruitingCriterio(models.Model):
    """Criterio di valutazione pesato del colloquio.

    Il peso è configurabile perché la policy HR può cambiare senza che serva una
    migrazione, e perché la disattivazione di un criterio discutibile (es.
    "Vicinanza", possibile proxy indiretto di caratteristiche protette) deve
    essere una scelta HR reversibile, non una modifica di codice.
    """

    codice = models.SlugField(max_length=60, unique=True)
    label = models.CharField(max_length=160)
    descrizione = models.TextField(blank=True, default="")
    rubrica = models.TextField(
        blank=True,
        default="",
        help_text=(
            "Definizione operativa dei livelli 1-5 con esempi. Una rubrica esplicita "
            "rende il criterio difendibile in un audit UNI/PdR 125."
        ),
    )
    peso_percentuale = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    ordine = models.PositiveIntegerField(default=100)
    is_active = models.BooleanField(default=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "label"]
        verbose_name = "Criterio di valutazione (Recruiting)"
        verbose_name_plural = "Criteri di valutazione (Recruiting)"

    def __str__(self) -> str:
        return f"{self.label} ({self.peso_percentuale}%)"


class PosizioneAperta(models.Model):
    """Richiesta di personale da coprire: il «perché» di una selezione.

    I candidati si legano alla posizione; quando gli assunti raggiungono i posti
    richiesti la posizione passa da sola a «Coperta» (``services.recruiting``).
    I giorni di copertura (richiesta → chiusura) sono il KPI principale del
    processo di selezione.
    """

    STATO_APERTA = "APERTA"
    STATO_SOSPESA = "SOSPESA"
    STATO_COPERTA = "COPERTA"
    STATO_ANNULLATA = "ANNULLATA"
    STATO_CHOICES = [
        (STATO_APERTA, "Aperta"),
        (STATO_SOSPESA, "Sospesa"),
        (STATO_COPERTA, "Coperta"),
        (STATO_ANNULLATA, "Annullata"),
    ]
    STATI_ATTIVI = (STATO_APERTA, STATO_SOSPESA)

    MOTIVO_SOSTITUZIONE = "SOSTITUZIONE"
    MOTIVO_INCREMENTO = "INCREMENTO"
    MOTIVO_NUOVO_RUOLO = "NUOVO_RUOLO"
    MOTIVO_STAGIONALE = "STAGIONALE"
    MOTIVO_ALTRO = "ALTRO"
    MOTIVO_CHOICES = [
        (MOTIVO_SOSTITUZIONE, "Sostituzione"),
        (MOTIVO_INCREMENTO, "Incremento organico"),
        (MOTIVO_NUOVO_RUOLO, "Nuovo ruolo"),
        (MOTIVO_STAGIONALE, "Picco / stagionale"),
        (MOTIVO_ALTRO, "Altro"),
    ]

    titolo = models.CharField(max_length=160)
    mansione = models.CharField(max_length=160, blank=True, default="", db_index=True)
    reparto = models.CharField(max_length=200, blank=True, default="")
    posti = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    motivo = models.CharField(max_length=20, choices=MOTIVO_CHOICES, default=MOTIVO_SOSTITUZIONE)
    richiesta_da = models.CharField(
        max_length=160, blank=True, default="",
        help_text="Chi ha chiesto la risorsa (es. responsabile di reparto).",
    )
    data_richiesta = models.DateField(db_index=True)
    entro_il = models.DateField(null=True, blank=True, help_text="Data entro cui la risorsa serve in reparto.")
    stato = models.CharField(max_length=12, choices=STATO_CHOICES, default=STATO_APERTA, db_index=True)
    chiusa_il = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="posizioni_recruiting_create",
    )

    class Meta:
        ordering = ["stato", "entro_il", "-data_richiesta"]
        verbose_name = "Posizione aperta (Recruiting)"
        verbose_name_plural = "Posizioni aperte (Recruiting)"

    def __str__(self) -> str:
        return self.titolo

    @property
    def is_attiva(self) -> bool:
        return self.stato in self.STATI_ATTIVI

    @property
    def giorni_copertura(self) -> int | None:
        if self.stato != self.STATO_COPERTA or not self.chiusa_il:
            return None
        return (self.chiusa_il - self.data_richiesta).days


def anno_da_riferimento(codice: str) -> int | None:
    """Anno del foglio del Registro L.68/99 importato (riferimento ``L68-2024-7``)."""
    parti = (codice or "").split("-")
    if len(parti) >= 3 and parti[0] == "L68" and parti[1].isdigit() and len(parti[1]) == 4:
        return int(parti[1])
    return None


class Candidato(models.Model):
    """Scheda candidato: anagrafica, esito CV, colloquio 1, colloquio 2, esito.

    Una sola entità per l'intero iter: il secondo colloquio vive sulla stessa
    riga del primo, come nel foglio Excel di partenza.
    """

    # --- Stato dell'iter ---------------------------------------------------
    STATO_NUOVO = "NUOVO"
    STATO_CV_VALUTATO = "CV_VALUTATO"
    STATO_COLLOQUIO_1 = "COLLOQUIO_1"
    STATO_COLLOQUIO_2 = "COLLOQUIO_2"
    STATO_OFFERTA = "OFFERTA"
    STATO_ASSUNTO = "ASSUNTO"
    STATO_IN_DATABASE = "IN_DATABASE"
    STATO_SCARTATO = "SCARTATO"
    STATO_RINUNCIA = "RINUNCIA"
    STATO_ANNULLATO = "ANNULLATO"

    STATO_CHOICES = [
        (STATO_NUOVO, "Nuovo (CV ricevuto)"),
        (STATO_CV_VALUTATO, "CV valutato"),
        (STATO_COLLOQUIO_1, "Primo colloquio effettuato"),
        (STATO_COLLOQUIO_2, "Secondo colloquio effettuato"),
        (STATO_OFFERTA, "Offerta inviata"),
        (STATO_ASSUNTO, "Assunto"),
        (STATO_IN_DATABASE, "In database per future opportunità"),
        (STATO_SCARTATO, "Non idoneo"),
        (STATO_RINUNCIA, "Rinuncia del candidato"),
        (STATO_ANNULLATO, "Annullato / archiviato"),
    ]
    # Stati che chiudono l'iter: nessuna valutazione ulteriore attesa.
    STATI_CHIUSI = (
        STATO_ASSUNTO, STATO_IN_DATABASE, STATO_SCARTATO, STATO_RINUNCIA, STATO_ANNULLATO,
    )
    # Stati "archiviati": tolti dalle liste operative di default (la scheda resta
    # a DB coi suoi log, ma non inquina il lavoro corrente). ANNULLATO è distinto
    # dagli esiti reali del processo (assunto/non idoneo/rinuncia): serve per le
    # schede inserite per errore o ritirate amministrativamente.
    STATI_ARCHIVIATI = (STATO_ANNULLATO,)
    # Colonne della pipeline, nell'ordine dell'iter. L'Offerta è facoltativa:
    # dal secondo colloquio si può passare direttamente ad Assunto.
    STATI_PIPELINE = (
        STATO_NUOVO, STATO_CV_VALUTATO, STATO_COLLOQUIO_1, STATO_COLLOQUIO_2, STATO_OFFERTA, STATO_ASSUNTO,
    )

    OFFERTA_IN_ATTESA = ""
    OFFERTA_ACCETTATA = "ACCETTATA"
    OFFERTA_RIFIUTATA = "RIFIUTATA"
    OFFERTA_ESITO_CHOICES = [
        (OFFERTA_IN_ATTESA, "In attesa di risposta"),
        (OFFERTA_ACCETTATA, "Accettata"),
        (OFFERTA_RIFIUTATA, "Rifiutata"),
    ]

    # --- Canale di provenienza del CV --------------------------------------
    CANALE_AUTOCANDIDATURA = "AUTOCANDIDATURA"
    CANALE_AGENZIA = "AGENZIA"
    CANALE_COLLOCAMENTO_MIRATO = "COLLOCAMENTO_MIRATO"
    CANALE_SEGNALAZIONE = "SEGNALAZIONE"
    CANALE_ANNUNCIO = "ANNUNCIO"
    CANALE_SCUOLA = "SCUOLA"
    CANALE_ALTRO = "ALTRO"

    CANALE_CHOICES = [
        (CANALE_AUTOCANDIDATURA, "Autocandidatura"),
        (CANALE_AGENZIA, "Agenzia interinale"),
        (CANALE_COLLOCAMENTO_MIRATO, "Collocamento mirato"),
        (CANALE_SEGNALAZIONE, "Segnalazione"),
        (CANALE_ANNUNCIO, "Annuncio / portale online"),
        (CANALE_SCUOLA, "Scuola / università"),
        (CANALE_ALTRO, "Altro"),
    ]

    CV_OK = "OK"
    CV_KO = "KO"
    CV_CHOICES = [(CV_OK, "OK"), (CV_KO, "Non idoneo")]

    GIUDIZIO_POSITIVO = "POSITIVO"
    GIUDIZIO_NEGATIVO = "NEGATIVO"
    GIUDIZIO_CHOICES = [
        (GIUDIZIO_POSITIVO, "Positivo"),
        (GIUDIZIO_NEGATIVO, "Negativo"),
    ]

    COMUNICAZIONE_SI = "SI"
    COMUNICAZIONE_NO = "NO"
    COMUNICAZIONE_ACADEMY = "ACADEMY"
    COMUNICAZIONE_RINUNCIA = "RINUNCIA"
    COMUNICAZIONE_CHOICES = [
        (COMUNICAZIONE_SI, "Esito comunicato"),
        (COMUNICAZIONE_NO, "Non comunicato"),
        (COMUNICAZIONE_ACADEMY, "Indirizzato ad academy"),
        (COMUNICAZIONE_RINUNCIA, "Rinuncia del candidato"),
    ]

    # --- Anagrafica e provenienza ------------------------------------------
    # Nome e cognome sono opzionali di proposito: il Mod. 05-01 di HR arriva
    # spesso **senza nominativi** (rimossi alla fonte per privacy) e viene
    # importato "anonimo", con l'anagrafica completata a mano dal portale in un
    # secondo momento. Una scheda senza nominativo è riconoscibile (badge «Da
    # completare») e non può essere assunta finché resta tale.
    cognome = models.CharField(max_length=120, blank=True, default="", db_index=True)
    nome = models.CharField(max_length=120, blank=True, default="", db_index=True)
    # Riferimento alla riga di origine (progressivo del foglio HR o numero riga
    # all'import): permette di riconciliare una scheda anonima con la fonte
    # cartacea quando poi si inseriscono i nominativi, e di deduplicare al
    # reimport quando manca il nome.
    codice_riferimento = models.CharField(max_length=60, blank=True, default="", db_index=True)
    cellulare = models.CharField(max_length=40, blank=True, default="")
    email = models.EmailField(max_length=254, blank=True, default="")
    localita = models.CharField(max_length=120, blank=True, default="")
    provincia = models.CharField(max_length=4, blank=True, default="")

    canale_provenienza = models.CharField(
        max_length=32, choices=CANALE_CHOICES, default=CANALE_AUTOCANDIDATURA, db_index=True,
    )
    canale_dettaglio = models.CharField(
        max_length=160, blank=True, default="",
        verbose_name="Società / ente che invia il candidato",
        help_text="Campo libero: agenzia, collocamento mirato, associazione, portale o segnalatore.",
    )
    data_valutazione_cv = models.DateField(
        null=True, blank=True, db_index=True, verbose_name="CV ricevuto / valutato il",
        help_text="Colonna «Valutazione» del registro: da qui l'anno del Registro L.68/99.",
    )

    # --- Categorie protette L. 68/99 (tutto facoltativo) --------------------
    # Dati particolari (GDPR art. 9): li vede e modifica solo chi ha il permesso
    # canonico ``anagrafica.recruiting.l68``; per gli altri la sezione non esiste.
    CAT_NESSUNA = ""
    CAT_L68 = "L68"
    CAT_ART1 = "ART1"
    CAT_ART18 = "ART18"
    CATEGORIA_PROTETTA_CHOICES = [
        (CAT_NESSUNA, "No / non indicata"),
        (CAT_L68, "Iscritto L.68/99 (articolo da indicare)"),
        (CAT_ART1, "Art. 1 · persona con disabilità"),
        (CAT_ART18, "Art. 18 · altre categorie protette"),
    ]
    categoria_protetta = models.CharField(
        max_length=8, choices=CATEGORIA_PROTETTA_CHOICES, blank=True, default="", db_index=True,
        verbose_name="Categoria protetta L.68/99",
    )
    invalidita_percentuale = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(100)],
        verbose_name="Percentuale di invalidità",
    )
    limitazioni_l68 = models.TextField(
        blank=True, default="", verbose_name="Limitazioni / indicazioni per la mansione",
        help_text="Es. niente sollevamento pesi, niente turni notturni. Serve a scegliere la mansione.",
    )
    l68_offerta_rif = models.CharField(
        max_length=60, blank=True, default="", db_index=True,
        verbose_name="Rif. offerta collocamento mirato", help_text="Es. PI-275457.",
    )
    l68_nulla_osta_richiesto_il = models.DateField(
        null=True, blank=True, verbose_name="Nulla osta richiesto il (PEC)",
    )
    l68_nulla_osta_rilasciato_il = models.DateField(
        null=True, blank=True, verbose_name="Nulla osta rilasciato il",
    )

    mansione_cercata = models.CharField(max_length=160, blank=True, default="", db_index=True)
    azienda_attuale = models.CharField(max_length=160, blank=True, default="")
    mansione_attuale = models.CharField(max_length=160, blank=True, default="")
    livello_contratto_attuale = models.CharField(max_length=120, blank=True, default="")
    occupato_attualmente = models.BooleanField(null=True, blank=True)

    # --- Dati informativi: MAI usati nel calcolo del punteggio -------------
    # Restano in scheda perché HR ne ha bisogno (fasce di tutela, permessi di
    # soggiorno, requisiti di titolo), ma non esiste alcun percorso da questi
    # campi al punteggio ponderato: quello legge solo CandidatoPunteggio.
    eta = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Dato informativo. Non concorre in alcun modo al punteggio.",
    )
    titolo_studio = models.CharField(max_length=160, blank=True, default="")
    cittadinanza = models.CharField(
        max_length=120, blank=True, default="",
        help_text="Dato informativo. Non concorre in alcun modo al punteggio.",
    )

    # --- Esito CV e primo colloquio ----------------------------------------
    data_primo_colloquio = models.DateField(null=True, blank=True, db_index=True)
    cv_esito = models.CharField(max_length=4, choices=CV_CHOICES, blank=True, default="")
    colloquio_effettuato = models.BooleanField(default=False)

    punteggio_ponderato = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True,
        help_text="Media pesata dei criteri attivi. Calcolata dal server, non modificabile a mano.",
    )
    punteggio_aggiornato_il = models.DateTimeField(null=True, blank=True)

    lingua_inglese_livello = models.CharField(max_length=60, blank=True, default="")
    idoneita_tirocinio = models.BooleanField(null=True, blank=True)
    idoneita_apprendistato = models.BooleanField(null=True, blank=True)
    disponibilita = models.CharField(max_length=200, blank=True, default="")
    motivo_cambio_lavoro = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    rischio_abbandono = models.PositiveSmallIntegerField(
        null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text="Scala 1-10.",
    )
    giudizio_finale = models.CharField(
        max_length=10, choices=GIUDIZIO_CHOICES, blank=True, default="", db_index=True,
    )

    # --- Secondo colloquio --------------------------------------------------
    data_secondo_colloquio = models.DateField(null=True, blank=True)
    note_secondo_colloquio = models.TextField(blank=True, default="")
    comunicazione_esito = models.CharField(
        max_length=12, choices=COMUNICAZIONE_CHOICES, blank=True, default="",
    )
    data_assunzione = models.DateField(
        null=True, blank=True, verbose_name="Data di ingresso",
        help_text="Primo giorno di lavoro: da qui partono le scadenze dell'onboarding.",
    )

    # --- Posizione e offerta -------------------------------------------------
    posizione = models.ForeignKey(
        PosizioneAperta, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="candidati", verbose_name="Posizione aperta",
    )
    offerta_inviata_il = models.DateField(null=True, blank=True)
    offerta_esito = models.CharField(max_length=10, choices=OFFERTA_ESITO_CHOICES, blank=True, default="")
    offerta_esito_il = models.DateField(null=True, blank=True)
    offerta_note = models.CharField(max_length=300, blank=True, default="")

    # --- Esito dell'iter ----------------------------------------------------
    stato = models.CharField(
        max_length=16, choices=STATO_CHOICES, default=STATO_NUOVO, db_index=True,
    )
    legacy_anagrafica_id = models.IntegerField(
        null=True, blank=True, db_index=True,
        help_text="Id del dipendente creato in anagrafica quando il candidato viene assunto.",
    )
    onboarding_pratica = models.ForeignKey(
        "anagrafica.OnboardingPratica",
        null=True, blank=True, on_delete=models.SET_NULL,
        related_name="candidati_recruiting",
    )

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="candidati_creati",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="candidati_aggiornati",
    )

    class Meta:
        ordering = ["-created_at", "cognome", "nome"]
        verbose_name = "Candidato (Recruiting)"
        verbose_name_plural = "Candidati (Recruiting)"
        indexes = [
            models.Index(fields=["stato", "-created_at"], name="recr_cand_stato_idx"),
            models.Index(fields=["cognome", "nome"], name="recr_cand_nome_idx"),
        ]

    def __str__(self) -> str:
        return self.nominativo or (
            f"Candidato {self.codice_riferimento}" if self.codice_riferimento
            else f"Candidato #{self.pk}"
        )

    @property
    def nominativo(self) -> str:
        return naming.nome_completo(self.nome, self.cognome)

    @property
    def anagrafica_da_completare(self) -> bool:
        """True se manca il nominativo (scheda importata anonima da completare)."""
        return not self.cognome.strip() and not self.nome.strip()

    @property
    def etichetta(self) -> str:
        """Nome mostrabile in lista/scheda, con fallback per le schede anonime."""
        if self.nominativo:
            return self.nominativo
        if self.codice_riferimento:
            return f"Da completare · rif. {self.codice_riferimento}"
        return "Da completare"

    @property
    def iter_chiuso(self) -> bool:
        return self.stato in self.STATI_CHIUSI

    @property
    def is_annullato(self) -> bool:
        return self.stato == self.STATO_ANNULLATO

    @property
    def is_categoria_protetta(self) -> bool:
        return bool(self.categoria_protetta)

    @property
    def anno_registro(self) -> int:
        """Anno del Registro L.68/99: valutazione CV, poi 1° colloquio, poi il foglio
        d'origine dell'import (riferimento ``L68-<anno>-…``), poi l'inserimento."""
        data = self.data_valutazione_cv or self.data_primo_colloquio
        if data:
            return data.year
        anno = anno_da_riferimento(self.codice_riferimento)
        return anno or self.created_at.year

    @property
    def giorni_tra_colloqui(self) -> int | None:
        """Giorni tra primo e secondo colloquio (None se manca una delle due date)."""
        if not self.data_primo_colloquio or not self.data_secondo_colloquio:
            return None
        return (self.data_secondo_colloquio - self.data_primo_colloquio).days


class CandidatoPunteggio(models.Model):
    """Voto 1-5 di un candidato su un criterio.

    Unica sorgente possibile del punteggio ponderato: nessun campo anagrafico
    del candidato può entrare nel calcolo perché il calcolo legge solo qui.
    """

    candidato = models.ForeignKey(
        Candidato, on_delete=models.CASCADE, related_name="punteggi",
    )
    criterio = models.ForeignKey(
        RecruitingCriterio, on_delete=models.PROTECT, related_name="punteggi",
    )
    valore = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    # Peso al momento della valutazione: se HR ripesa i criteri in seguito, le
    # schede già chiuse restano leggibili con i pesi con cui furono decise.
    peso_snapshot = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["criterio__ordine", "criterio__label"]
        verbose_name = "Punteggio criterio (Recruiting)"
        verbose_name_plural = "Punteggi criteri (Recruiting)"
        constraints = [
            models.UniqueConstraint(
                fields=["candidato", "criterio"], name="recr_punteggio_unico_per_criterio",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.candidato} — {self.criterio.label}: {self.valore}"


class CandidatoLog(models.Model):
    """Traccia di ogni cambio di punteggio o giudizio: chi, quando, valore prima.

    È l'evidenza di tracciabilità delle decisioni richiesta in audit UNI/PdR 125.
    Affianca ``core.audit.log_action``, che resta il registro di sicurezza del
    portale: questo è invece visibile in scheda all'utente HR.
    """

    TIPO_PUNTEGGIO = "PUNTEGGIO"
    TIPO_GIUDIZIO = "GIUDIZIO"
    TIPO_STATO = "STATO"
    TIPO_CHOICES = [
        (TIPO_PUNTEGGIO, "Punteggio criterio"),
        (TIPO_GIUDIZIO, "Giudizio finale"),
        (TIPO_STATO, "Stato dell'iter"),
    ]

    candidato = models.ForeignKey(
        Candidato, on_delete=models.CASCADE, related_name="log_modifiche",
    )
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES, db_index=True)
    campo = models.CharField(max_length=120)
    valore_prima = models.CharField(max_length=255, blank=True, default="")
    valore_dopo = models.CharField(max_length=255, blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    user_display = models.CharField(max_length=160, blank=True, default="")
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-at", "-id"]
        verbose_name = "Modifica tracciata (Recruiting)"
        verbose_name_plural = "Modifiche tracciate (Recruiting)"

    def __str__(self) -> str:
        return f"{self.at:%Y-%m-%d %H:%M} — {self.campo}: {self.valore_prima} → {self.valore_dopo}"


class RecruitingPermission(models.Model):
    """Singleton: chi può vedere/gestire le schede candidato.

    Stesso schema di ``AnagraficaVisiteMedichePermission`` e stesso default
    restrittivo: le schede contengono età, cittadinanza e note libere che
    possono riportare situazioni familiari o di salute. Non è una sezione da
    lasciare aperta a tutto il gestionale.
    """

    ACCESSO_TUTTI = "TUTTI"
    ACCESSO_ADMIN = "ADMIN"
    ACCESSO_RUOLI = "RUOLI"

    ACCESSO_CHOICES = [
        (ACCESSO_TUTTI, "Tutti gli utenti autenticati"),
        (ACCESSO_ADMIN, "Solo amministratori"),
        (ACCESSO_RUOLI, "Ruoli ACL specifici"),
    ]

    accesso = models.CharField(max_length=20, choices=ACCESSO_CHOICES, default=ACCESSO_ADMIN)
    ruolo_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Lista ruolo_id ACL legacy abilitati (usato solo se accesso=RUOLI)",
    )

    class Meta:
        verbose_name = "Permessi Recruiting"
        verbose_name_plural = "Permessi Recruiting"

    def __str__(self) -> str:
        return f"Permessi Recruiting ({self.get_accesso_display()})"

    @classmethod
    def get_instance(cls) -> "RecruitingPermission":
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"accesso": cls.ACCESSO_ADMIN})
        return obj


def _quota_art1(base: int) -> int:
    """Posti per persone con disabilità (art. 3 L.68/99): 15-35 → 1, 36-50 → 2, oltre 7%.

    Le frazioni oltre lo 0,50 contano come unità (art. 3 c. 1 DPR 333/2000).
    """
    if base < 15:
        return 0
    if base <= 35:
        return 1
    if base <= 50:
        return 2
    return _arrotonda_quota(Decimal(base) * Decimal("0.07"))


def _quota_art18(base: int) -> int:
    """Posti art. 18 c. 2: oltre 50 dipendenti l'1%, da 51 a 150 una unità."""
    if base <= 50:
        return 0
    if base <= 150:
        return 1
    return _arrotonda_quota(Decimal(base) * Decimal("0.01"))


def _arrotonda_quota(valore: Decimal) -> int:
    intero = int(valore)
    return intero + 1 if valore - intero > Decimal("0.5") else intero


class ObbligoL68Anno(models.Model):
    """Quadro dell'obbligo di assunzione L.68/99 dell'azienda per un anno.

    I posti dovuti si calcolano dalla base di computo (art. 3 e art. 18); si
    possono sovrascrivere a mano con i numeri del prospetto informativo, che
    restano la fonte di verità. Tutti i campi sono facoltativi.
    """

    anno = models.PositiveSmallIntegerField(unique=True)
    base_computo = models.PositiveIntegerField(
        null=True, blank=True, verbose_name="Base di computo (dipendenti computabili)",
    )
    dovuti_art1_manuale = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="Posti dovuti art. 1 (dal prospetto)",
        help_text="Vuoto = calcolato dalla base di computo.",
    )
    dovuti_art18_manuale = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="Posti dovuti art. 18 (dal prospetto)",
        help_text="Vuoto = calcolato dalla base di computo.",
    )
    coperti_art1 = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Coperti art. 1")
    coperti_art18 = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Coperti art. 18")
    esonero_posti = models.PositiveSmallIntegerField(
        null=True, blank=True, verbose_name="Posti in esonero parziale",
    )
    esonero_note = models.CharField(max_length=255, blank=True, default="", verbose_name="Esonero: estremi")
    convenzione = models.CharField(
        max_length=255, blank=True, default="", verbose_name="Convenzione / programma",
        help_text="Es. convenzione art. 11, programma PIA, scadenze concordate.",
    )
    prospetto_inviato_il = models.DateField(
        null=True, blank=True, verbose_name="Prospetto informativo inviato il",
    )
    note = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        ordering = ["-anno"]
        verbose_name = "Obbligo L.68/99 (anno)"
        verbose_name_plural = "Obblighi L.68/99 (per anno)"

    def __str__(self) -> str:
        return f"Obbligo L.68/99 {self.anno}"

    @property
    def dovuti_art1(self) -> int | None:
        if self.dovuti_art1_manuale is not None:
            return self.dovuti_art1_manuale
        return _quota_art1(self.base_computo) if self.base_computo is not None else None

    @property
    def dovuti_art18(self) -> int | None:
        if self.dovuti_art18_manuale is not None:
            return self.dovuti_art18_manuale
        return _quota_art18(self.base_computo) if self.base_computo is not None else None

    @property
    def scoperti_art1(self) -> int | None:
        if self.dovuti_art1 is None or self.coperti_art1 is None:
            return None
        return max(0, self.dovuti_art1 - self.coperti_art1 - (self.esonero_posti or 0))

    @property
    def scoperti_art18(self) -> int | None:
        if self.dovuti_art18 is None or self.coperti_art18 is None:
            return None
        return max(0, self.dovuti_art18 - self.coperti_art18)


def _allegato_recruiting_upload_to(instance, filename: str) -> str:
    from core.upload_mime import safe_filename

    cartella = f"candidato_{instance.candidato_id}" if instance.candidato_id else f"obbligo_{instance.obbligo_id}"
    return f"recruiting/{cartella}/{safe_filename(filename)}"


class RecruitingAllegato(models.Model):
    """Documento o mail del recruiting: di un candidato o del quadro d'obbligo di un anno.

    Le mail (.msg/.eml) trascinate da Outlook conservano oggetto, mittente,
    destinatari e data letti dal file. Il file vive nello storage privato e si
    scarica solo dalla view protetta (permessi + audit).
    """

    TIPO_CV = "CV"
    TIPO_MAIL = "MAIL"
    TIPO_PEC = "PEC"
    TIPO_DOCUMENTO = "DOCUMENTO"
    TIPO_CHOICES = [
        (TIPO_MAIL, "Mail"),
        (TIPO_PEC, "PEC"),
        (TIPO_CV, "Curriculum"),
        (TIPO_DOCUMENTO, "Documento"),
    ]

    candidato = models.ForeignKey(
        Candidato, null=True, blank=True, on_delete=models.CASCADE, related_name="allegati",
    )
    obbligo = models.ForeignKey(
        ObbligoL68Anno, null=True, blank=True, on_delete=models.CASCADE, related_name="allegati",
    )
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES, default=TIPO_DOCUMENTO, db_index=True)
    file = models.FileField(upload_to=_allegato_recruiting_upload_to, storage=PrivateAnagraficaStorage())
    nome_originale = models.CharField(max_length=255, blank=True, default="")
    tipo_mime = models.CharField(max_length=100, blank=True, default="")
    dimensione_bytes = models.PositiveIntegerField(default=0)
    descrizione = models.CharField(max_length=300, blank=True, default="")

    mail_oggetto = models.CharField(max_length=300, blank=True, default="")
    mail_mittente = models.CharField(max_length=300, blank=True, default="")
    mail_destinatari = models.CharField(max_length=600, blank=True, default="")
    mail_data = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_by_display = models.CharField(max_length=160, blank=True, default="")

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Allegato (Recruiting)"
        verbose_name_plural = "Allegati (Recruiting)"

    def __str__(self) -> str:
        return self.mail_oggetto or self.descrizione or self.nome_originale or f"Allegato #{self.pk}"

    @property
    def titolo(self) -> str:
        return self.mail_oggetto or self.descrizione or self.nome_originale


class RecruitingEvento(models.Model):
    """Voce datata del diario: richiesta colloquio, PEC, telefonata, rinuncia…

    È la colonna «Feedback» del registro L.68/99 resa a voci. Una mail caricata
    crea da sola la sua voce, collegata all'allegato.
    """

    TIPO_NOTA = "NOTA"
    TIPO_MAIL = "MAIL"
    TIPO_PEC = "PEC"
    TIPO_TELEFONATA = "TELEFONATA"
    TIPO_COLLOQUIO = "COLLOQUIO"
    TIPO_CHOICES = [
        (TIPO_NOTA, "Nota"),
        (TIPO_MAIL, "Mail"),
        (TIPO_PEC, "PEC"),
        (TIPO_TELEFONATA, "Telefonata"),
        (TIPO_COLLOQUIO, "Colloquio"),
    ]

    candidato = models.ForeignKey(
        Candidato, null=True, blank=True, on_delete=models.CASCADE, related_name="eventi",
    )
    obbligo = models.ForeignKey(
        ObbligoL68Anno, null=True, blank=True, on_delete=models.CASCADE, related_name="eventi",
    )
    data = models.DateField(db_index=True)
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES, default=TIPO_NOTA)
    testo = models.TextField()
    allegato = models.ForeignKey(
        RecruitingAllegato, null=True, blank=True, on_delete=models.SET_NULL, related_name="eventi",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_by_display = models.CharField(max_length=160, blank=True, default="")

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "Voce di diario (Recruiting)"
        verbose_name_plural = "Diario (Recruiting)"

    def __str__(self) -> str:
        return f"{self.data:%d-%m-%Y} {self.get_tipo_display()}"
