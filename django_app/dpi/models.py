from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from core.campi_cifrati import CampoCifrato

from .storage import PrivateDpiDocumentStorage


# ---------------------------------------------------------------------------
# Categorie DPI (configurabili con immagine)
# ---------------------------------------------------------------------------

# Icone SVG selezionabili per categoria (chiave salvata in icona_emoji, resa da
# dpi_extras.dpi_icon_key + dpi/components/_dpi_icons.html). Valori legacy
# (emoji libere inserite prima di questa scelta) restano supportati in lettura.
ICONE_DPI_DISPONIBILI = [
    ("helmet", "Casco"),
    ("gloves", "Guanti"),
    ("glasses", "Occhiali protettivi"),
    ("mask", "Mascherina / respiratore"),
    ("earmuffs", "Protezione udito"),
    ("vest", "Gilet alta visibilita"),
    ("boots", "Calzature"),
    ("harness", "Imbracatura anticaduta"),
    ("coverall", "Tuta protettiva"),
    ("apron", "Grembiule"),
    ("shield", "Generico"),
]
_CHIAVI_ICONE_DPI = {chiave for chiave, _ in ICONE_DPI_DISPONIBILI}

# Emoji storiche (testo libero inserito prima dell'introduzione delle icone
# SVG) mappate sulla chiave dell'icona equivalente, per restare retrocompatibili.
_EMOJI_DPI_LEGACY = {
    "🦺": "vest",
    "🧤": "gloves",
    "🥽": "glasses",
    "👓": "glasses",
    "😷": "mask",
    "🎧": "earmuffs",
    "👂": "earmuffs",
    "👢": "boots",
    "🥾": "boots",
    "👞": "boots",
    "🪖": "helmet",
    "⛑️": "helmet",
    "⛑": "helmet",
    "🧷": "harness",
    "🧵": "coverall",
    "🛡️": "shield",
    "🛡": "shield",
}


def normalizza_icona_dpi(valore: str) -> str:
    """Normalizza icona_emoji (chiave nuova o emoji legacy) su una chiave valida."""
    valore = (valore or "").strip()
    if valore in _CHIAVI_ICONE_DPI:
        return valore
    return _EMOJI_DPI_LEGACY.get(valore, "shield")


class CategoriaDPI(models.Model):
    nome = models.CharField(max_length=100)
    descrizione = models.TextField(blank=True, default="")
    immagine = models.ImageField(upload_to="dpi/categorie/", null=True, blank=True)
    icona_emoji = models.CharField(max_length=10, blank=True, default="vest")
    vita_utile_giorni = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Vita utile stimata in giorni (per calcolo scadenza automatica alla consegna)",
    )
    obbligatoria_mansionario = models.BooleanField(
        default=False,
        help_text="Categoria richiesta dal mansionario per il report conformita DPI",
    )
    qualifica_addestramento = models.ForeignKey(
        "anagrafica.TipoQualifica", null=True, blank=True, on_delete=models.SET_NULL, related_name="categorie_dpi",
        verbose_name="Addestramento richiesto",
        help_text="DPI di III categoria o otoprotettori: addestramento obbligatorio (D.Lgs. 81/2008 art. 77 c. 5). "
                  "Chi ha in uso un DPI di questa categoria deve avere questa qualifica valida: entra nella "
                  "scheda, nello scadenzario e nei promemoria; alla consegna compare un avviso se manca.",
    )
    unita_misura = models.CharField(max_length=30, blank=True, default="pz")
    scorta_minima = models.PositiveIntegerField(default=0, help_text="Soglia minima in magazzino per segnalazione")
    avvisa_amministrazione_consegna = models.BooleanField(
        default=True,
        help_text="Alla consegna manda il report con il PDF anche all'Amministrazione",
    )
    consegna_magazzino = models.BooleanField(
        default=True,
        help_text="La consegna la fa il magazzino: compare nel «Banco consegne» e la mail «Da consegnare» va al "
                  "Magazzino. Senza spunta (es. scarpe) la mail va ai referenti DPI.",
    )
    si_ordina_al_negozio = models.BooleanField(
        default=False,
        help_text="Si ordina al negozio (scarpe): chi chiede sceglie convenzione, con riepilogo periodico e ritiro in "
                  "ufficio, o fuori convenzione, con ritiro al negozio e chiusura con la fattura.",
    )
    consegna_diretta = models.BooleanField(
        default=False,
        help_text="Il magazzino la può consegnare al banco senza una richiesta approvata (consumabili: guanti, "
                  "tappi, mascherine…). Il report di consegna va comunque al responsabile.",
    )
    is_active = models.BooleanField(default=True)
    order_index = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order_index", "nome"]
        verbose_name = "Categoria DPI"
        verbose_name_plural = "Categorie DPI"

    def __str__(self) -> str:
        return self.nome

    @property
    def immagine_url(self) -> str:
        if self.immagine:
            return self.immagine.url
        return ""


# ---------------------------------------------------------------------------
# Tipo DPI
# ---------------------------------------------------------------------------

class TipoDPI(models.Model):
    categoria = models.ForeignKey(
        CategoriaDPI,
        on_delete=models.CASCADE,
        related_name="tipi",
    )
    nome = models.CharField(max_length=100)
    descrizione = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    ordine = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["categoria__order_index", "categoria__nome", "ordine", "nome"]
        verbose_name = "Tipo DPI"
        verbose_name_plural = "Tipi DPI"
        constraints = [
            models.UniqueConstraint(
                fields=["categoria", "nome"],
                name="uniq_tipo_dpi_categoria_nome",
            )
        ]

    def __str__(self) -> str:
        return f"{self.categoria.nome} - {self.nome}"


# ---------------------------------------------------------------------------
# Modello DPI
# ---------------------------------------------------------------------------

class ModelloDPI(models.Model):
    tipo = models.ForeignKey(
        TipoDPI,
        on_delete=models.CASCADE,
        related_name="modelli",
    )
    codice = models.CharField(max_length=50, unique=True)
    nome = models.CharField(max_length=150)
    produttore = models.CharField(max_length=150, blank=True, default="")
    descrizione = models.TextField(blank=True, default="")
    immagine = models.ImageField(upload_to="dpi/modelli/", null=True, blank=True)
    vita_utile_giorni = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Override della vita utile della categoria (se vuoto usa quella della categoria)",
    )
    scorta_minima = models.PositiveIntegerField(
        default=0, help_text="Sotto questa giacenza il magazzino segnala «da riordinare» (0 = nessuna soglia)."
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tipo__categoria__order_index", "tipo__ordine", "codice", "nome"]
        verbose_name = "Modello DPI"
        verbose_name_plural = "Modelli DPI"

    def __str__(self) -> str:
        return f"{self.codice} - {self.nome}"

    @property
    def immagine_url(self) -> str:
        if self.immagine:
            return self.immagine.url
        return ""

    @property
    def effective_vita_utile_giorni(self) -> int | None:
        return self.vita_utile_giorni or self.tipo.categoria.vita_utile_giorni


# ---------------------------------------------------------------------------
# Taglia DPI
# ---------------------------------------------------------------------------

class TagliaDPI(models.Model):
    modello = models.ForeignKey(
        ModelloDPI,
        on_delete=models.CASCADE,
        related_name="taglie",
    )
    valore = models.CharField(max_length=50)
    ordine = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["modello__tipo__categoria__order_index", "modello__tipo__ordine", "ordine", "valore"]
        verbose_name = "Taglia DPI"
        verbose_name_plural = "Taglie DPI"
        constraints = [
            models.UniqueConstraint(
                fields=["modello", "valore"],
                name="uniq_taglia_dpi_modello_valore",
            )
        ]

    def __str__(self) -> str:
        return f"{self.modello.codice} - {self.valore}"


# ---------------------------------------------------------------------------
# Impostazioni modulo (singleton)
# ---------------------------------------------------------------------------

class DPIImpostazioni(models.Model):
    responsabile_nome = models.CharField(max_length=200, blank=True, default="")
    responsabile_email = models.EmailField(blank=True, default="")
    responsabili = models.JSONField(blank=True, default=list)
    note_generali = models.TextField(blank=True, default="")
    notifica_nuova_richiesta = models.BooleanField(
        default=False, help_text="Invia email al responsabile per ogni nuova richiesta"
    )
    notifica_email_extra = models.TextField(
        blank=True, default="",
        help_text="Indirizzi email aggiuntivi per notifiche, uno per riga",
    )
    negozio_nome = models.CharField(max_length=120, default="PROTEGGI", help_text="Negozio delle scarpe")
    negozio_email = models.CharField(max_length=254, blank=True, default="", help_text="Mail del negozio per l'ordine in convenzione")
    negozio_operatore_emails = models.TextField(
        blank=True, default="",
        help_text="Operatore incaricato degli ordini di scarpe, uno per riga (vuoto: referenti DPI)",
    )
    negozio_giorni_riepilogo = models.PositiveSmallIntegerField(default=15, help_text="Ogni quanti giorni si manda il riepilogo")
    negozio_promemoria_il = models.DateField(null=True, blank=True, editable=False)
    magazzino_emails = models.TextField(
        blank=True, default="",
        help_text="Avviso di consegna alla approvazione della richiesta, uno per riga",
    )
    amministrazione_emails = models.TextField(
        blank=True, default="",
        help_text="Report di consegna (per le categorie con l'avviso all'Amministrazione), uno per riga",
    )
    domini_email_aziendali = models.CharField(
        max_length=300, blank=True, default="",
        help_text="Domini della mail aziendale (es. azienda.it), separati da virgola: la conferma di ricevuta va al "
                  "dipendente solo se la sua mail di notifica e' di questi domini, altrimenti al caporeparto. "
                  "Vuoto = qualunque mail di notifica.",
    )
    avviso_ritiro_all_approvazione = models.BooleanField(
        default=False,
        help_text="Avvisa il dipendente di ritirare il DPI subito all'approvazione, "
                  "senza aspettare «Pronto per il ritiro» del magazzino",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Impostazioni DPI"
        verbose_name_plural = "Impostazioni DPI"
        constraints = [
            models.CheckConstraint(check=models.Q(pk=1), name="dpiimpostazioni_singleton"),
        ]

    def __str__(self) -> str:
        return "Impostazioni DPI"

    @classmethod
    def get_singleton(cls) -> "DPIImpostazioni":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


# ---------------------------------------------------------------------------
# Richiesta DPI
# ---------------------------------------------------------------------------

class ModalitaNegozio(models.TextChoices):
    CONVENZIONE = "CONVENZIONE", "In convenzione"
    FUORI = "FUORI", "Fuori convenzione"


class StatoRichiesta(models.TextChoices):
    INVIATA = "INVIATA", "Inviata"
    APPROVATA = "APPROVATA", "Approvata"
    CONSEGNATA = "CONSEGNATA", "Consegnata"
    RIFIUTATA = "RIFIUTATA", "Rifiutata"
    ANNULLATA = "ANNULLATA", "Annullata"


def _next_numero_dpi(year: int | None = None) -> str:
    if year is None:
        year = datetime.now(dt_timezone.utc).year
    from core.numeratori import prossimo_progressivo

    return prossimo_progressivo(RichiestaDPI.objects.all(), "numero", f"DPI-{year}-")


class RichiestaDPI(models.Model):
    numero = models.CharField(max_length=30, unique=True, editable=False)
    categoria = models.ForeignKey(
        CategoriaDPI,
        on_delete=models.PROTECT,
        related_name="richieste",
    )
    tipo_dpi = models.ForeignKey(
        TipoDPI,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="richieste",
        help_text="Tipo DPI (opzionale, per selezione più specifica)",
    )
    modello_dpi = models.ForeignKey(
        ModelloDPI,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="richieste",
        help_text="Modello DPI (opzionale, per selezione più specifica)",
    )
    taglia_dpi = models.ForeignKey(
        TagliaDPI,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="richieste",
        help_text="Taglia DPI (opzionale, per selezione più specifica)",
    )
    quantita = models.PositiveIntegerField(default=1)
    motivazione = models.TextField(blank=True, default="")
    stato = models.CharField(
        max_length=15,
        choices=StatoRichiesta.choices,
        default=StatoRichiesta.INVIATA,
        db_index=True,
    )

    # Richiedente (denormalizzato per robustezza)
    richiedente_legacy_id = models.IntegerField(null=True, blank=True, db_index=True)
    richiedente_nome = models.CharField(max_length=200)
    richiedente_email = models.CharField(max_length=200, blank=True, default="")
    richiedente_reparto = models.CharField(max_length=100, blank=True, default="")
    # Preposto scelto nella richiesta per l'approvazione (id legacy anagrafica): riceve la
    # mail «da approvare» e puo' approvarla anche fuori dalla sua area. Vuoto = regola di sempre.
    preposto_legacy_id = models.IntegerField(null=True, blank=True, db_index=True)

    note_gestione = models.TextField(blank=True, default="")

    # Scarpe al negozio (vuoto per tutti gli altri DPI, che seguono il flusso del magazzino).
    modalita_negozio = models.CharField(max_length=12, choices=ModalitaNegozio.choices, blank=True, default="", db_index=True)
    ordine_negozio = models.ForeignKey(
        "OrdineNegozioDPI", null=True, blank=True, on_delete=models.SET_NULL, related_name="richieste",
    )
    fattura_negozio = models.ForeignKey(
        "FatturaNegozioDPI", null=True, blank=True, on_delete=models.SET_NULL, related_name="richieste",
    )

    # Il magazzino ha preparato il DPI e ha avvisato il dipendente di ritirarlo
    # (lo stato resta APPROVATA fino alla consegna).
    pronta_ritiro_il = models.DateTimeField(null=True, blank=True)
    pronta_ritiro_da_nome = models.CharField(max_length=200, blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dpi_richieste_create",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Richiesta DPI"
        verbose_name_plural = "Richieste DPI"

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        max_attempts = 5
        for attempt in range(max_attempts):
            self.numero = _next_numero_dpi()
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                self.numero = ""
                if not self._state.adding or attempt == max_attempts - 1:
                    raise

    def __str__(self) -> str:
        return f"[{self.numero}] {self.richiedente_nome} — {self.categoria}"

    @property
    def label_stato(self) -> str:
        if self.is_pronta_ritiro:
            return "Pronta al ritiro"
        if self.stato == StatoRichiesta.APPROVATA and self.ordine_negozio_id:
            return "Ordinata"
        return dict(StatoRichiesta.choices).get(self.stato, self.stato)

    @property
    def da_gestire_in_negozio(self) -> bool:
        """La consegna non passa dal banco: fuori convenzione, o convenzione non ancora ordinata."""
        if self.modalita_negozio == ModalitaNegozio.FUORI:
            return True
        return self.modalita_negozio == ModalitaNegozio.CONVENZIONE and not self.ordine_negozio_id

    @property
    def is_pronta_ritiro(self) -> bool:
        return self.stato == StatoRichiesta.APPROVATA and self.pronta_ritiro_il is not None

    @property
    def is_aperta(self) -> bool:
        return self.stato in (StatoRichiesta.INVIATA, StatoRichiesta.APPROVATA)

    @property
    def is_chiusa(self) -> bool:
        return self.stato in (StatoRichiesta.CONSEGNATA, StatoRichiesta.RIFIUTATA, StatoRichiesta.ANNULLATA)

    @property
    def is_scaduta(self) -> bool:
        """True se la consegna è scaduta (vita utile superata)."""
        try:
            if self.stato == StatoRichiesta.CONSEGNATA and hasattr(self, "consegna"):
                sc = self.consegna.data_scadenza_stimata
                if sc:
                    return sc < timezone.localdate()
        except Exception:
            pass
        return False


# ---------------------------------------------------------------------------
# Consegna DPI (registrata al momento della consegna)
# ---------------------------------------------------------------------------

class ConsegnaDPI(models.Model):
    richiesta = models.OneToOneField(
        RichiestaDPI,
        on_delete=models.CASCADE,
        related_name="consegna",
    )
    data_consegna = models.DateField()
    consegnato_da_nome = models.CharField(max_length=200, blank=True, default="")
    note_consegna = models.TextField(blank=True, default="")
    firmato_ricevuta = models.BooleanField(default=False)
    data_scadenza_stimata = models.DateField(
        null=True, blank=True,
        help_text="Scadenza stimata per rinnovo (calcolata automaticamente da vita utile categoria)",
    )
    # GDPR (E4): firma del ricevente cifrata nel database (core/campi_cifrati.py).
    firma_immagine = CampoCifrato(
        blank=True, default="",
        help_text="Firma digitale del ricevente (PNG base64, data URI)",
    )
    sostituita_da = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sostituisce",
        help_text="Consegna successiva dello stesso tipo DPI che ha rimpiazzato questa (storico, mai cancellata).",
    )
    data_sostituzione = models.DateField(null=True, blank=True)
    conferma = models.ForeignKey(
        "ConfermaConsegnaDPI",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="consegne",
        help_text="Conferma di ricevuta via mail (al posto della firma al banco).",
    )
    confermata_badge_il = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Il dipendente ha confermato la ricevuta passando il proprio badge al banco. Il codice non si conserva.",
    )
    avvisi_in_sospeso_dal = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Consegna dal banco gia' registrata, con mail e PDF ancora da fare: finche' e' valorizzato si puo' annullare.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Consegna DPI"
        verbose_name_plural = "Consegne DPI"

    @property
    def is_attiva(self) -> bool:
        return self.sostituita_da_id is None

    def __str__(self) -> str:
        return f"Consegna {self.richiesta.numero} — {self.data_consegna}"

    @property
    def scadenza_calcolata(self):
        """Alias leggibile per data_scadenza_stimata (D1)."""
        return self.data_scadenza_stimata

    @property
    def semaforo_scadenza(self) -> str:
        """Restituisce 'rosso', 'arancione', 'verde' o '' in base alla scadenza."""
        sc = self.data_scadenza_stimata
        if not sc:
            return ""
        oggi = timezone.localdate()
        if sc < oggi:
            return "rosso"
        if sc <= oggi + timedelta(days=30):
            return "arancione"
        return "verde"


# ---------------------------------------------------------------------------
# Conferma di ricevuta via mail (al posto della firma al banco)
# ---------------------------------------------------------------------------

class ConfermaConsegnaDPI(models.Model):
    """Ricevuta di una consegna fatta senza badge, firma o ricevuta su carta: si conferma
    da sola dopo 24 ore (``conferme.autoconferma``). Fino al 17/11/2026 la confermava chi
    riceveva la mail con il link personale. Una conferma copre le consegne fatte insieme
    alla stessa persona."""

    class Stato(models.TextChoices):
        IN_ATTESA = "IN_ATTESA", "Da confermare"
        CONFERMATA = "CONFERMATA", "Confermata"
        CONTESTATA = "CONTESTATA", "Contestata"

    class Destinatario(models.TextChoices):
        DIPENDENTE = "DIPENDENTE", "Dipendente"
        RESPONSABILE = "RESPONSABILE", "Caporeparto / responsabile"

    richiedente_legacy_id = models.IntegerField(null=True, blank=True, db_index=True)
    richiedente_nome = models.CharField(max_length=200)
    destinatario_tipo = models.CharField(max_length=15, choices=Destinatario.choices)
    stato = models.CharField(max_length=12, choices=Stato.choices, default=Stato.IN_ATTESA, db_index=True)
    decisa_il = models.DateTimeField(null=True, blank=True)
    decisa_da_email = models.CharField(max_length=200, blank=True, default="")
    nota = models.CharField(max_length=500, blank=True, default="")
    creata_da_nome = models.CharField(max_length=200, blank=True, default="")
    sollecitata_il = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Conferma consegna DPI"
        verbose_name_plural = "Conferme consegna DPI"

    def __str__(self) -> str:
        return f"Conferma {self.richiedente_nome} - {self.get_stato_display()}"

    @property
    def autoconferma_il(self):
        """Quando la ricevuta senza badge si conferma da sola."""
        from datetime import timedelta

        from .conferme import ORE_AUTOCONFERMA

        return self.created_at + timedelta(hours=ORE_AUTOCONFERMA) if self.created_at else None


class LinkConfermaDPI(models.Model):
    """Link personale della mail di conferma: a DB solo l'hash del segreto."""

    conferma = models.ForeignKey(ConfermaConsegnaDPI, on_delete=models.CASCADE, related_name="link")
    email = models.CharField(max_length=200)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Link conferma DPI"
        verbose_name_plural = "Link conferma DPI"


# ---------------------------------------------------------------------------
# Commenti / note sulla richiesta
# ---------------------------------------------------------------------------

class RichiestaDPICommento(models.Model):
    richiesta = models.ForeignKey(
        RichiestaDPI,
        on_delete=models.CASCADE,
        related_name="commenti",
    )
    autore_nome = models.CharField(max_length=200)
    testo = models.TextField()
    is_interno = models.BooleanField(default=False, help_text="Nota interna (non visibile al richiedente)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Commento richiesta DPI"
        verbose_name_plural = "Commenti richieste DPI"

    def __str__(self) -> str:
        return f"Commento su {self.richiesta.numero}"


# ---------------------------------------------------------------------------
# Raccoglitore documenti (certificati, attestati, manuali d'uso)
# ---------------------------------------------------------------------------

def _documento_dpi_upload_to(instance, filename: str) -> str:
    import uuid
    from pathlib import Path

    from django.utils.text import slugify

    suffix = Path(filename or "").suffix.lower()[:10]
    stem = slugify(Path(filename or "").stem)[:80] or "documento"
    return f"dpi_documenti/{timezone.now():%Y%m}/{uuid.uuid4().hex[:8]}_{stem}{suffix}"


class DocumentoDPI(models.Model):
    """Certificato, attestato o manuale d'uso di un DPI del catalogo (raccoglitore unico, senza categorie di documento)."""

    modello = models.ForeignKey(
        ModelloDPI,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="documenti",
        help_text="DPI a cui si riferisce il documento (obbligatorio al caricamento).",
    )
    titolo = models.CharField(max_length=200)
    descrizione = models.CharField(max_length=500, blank=True, default="")
    file = models.FileField(upload_to=_documento_dpi_upload_to, storage=PrivateDpiDocumentStorage(), max_length=400)
    nome_originale = models.CharField(max_length=255, blank=True, default="")
    dimensione_bytes = models.PositiveBigIntegerField(default=0)
    caricato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documenti_dpi_caricati",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Documento DPI"
        verbose_name_plural = "Documenti DPI"

    def __str__(self) -> str:
        return self.titolo

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


# ---------------------------------------------------------------------------
# Magazzino DPI: giacenza come somma dei movimenti
# ---------------------------------------------------------------------------

def _fattura_negozio_upload_to(instance, filename: str) -> str:
    import uuid
    from pathlib import Path

    return f"dpi/fatture/{uuid.uuid4().hex}{Path(filename or '').suffix.lower()[:10]}"


class OrdineNegozioDPI(models.Model):
    """Riepilogo mandato al negozio: raggruppa le richieste in convenzione."""

    negozio_nome = models.CharField(max_length=120, blank=True, default="")
    inviato_a = models.CharField(max_length=400, blank=True, default="", help_text="Vuoto: l'operatore ha scritto al negozio per conto suo.")
    creato_da_nome = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Ordine scarpe al negozio"
        verbose_name_plural = "Ordini scarpe al negozio"

    def __str__(self) -> str:
        return f"Ordine {self.pk} a {self.negozio_nome}"


class FatturaNegozioDPI(models.Model):
    """Fattura del negozio: chiude le richieste fuori convenzione che copre."""

    numero = models.CharField(max_length=60)
    data = models.DateField()
    negozio_nome = models.CharField(max_length=120, blank=True, default="")
    file = models.FileField(upload_to=_fattura_negozio_upload_to, storage=PrivateDpiDocumentStorage(), max_length=400)
    nome_originale = models.CharField(max_length=255, blank=True, default="")
    dimensione_bytes = models.PositiveBigIntegerField(default=0)
    caricata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="fatture_negozio_dpi",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "Fattura scarpe del negozio"
        verbose_name_plural = "Fatture scarpe del negozio"

    def __str__(self) -> str:
        return f"Fattura {self.numero}"


class MovimentoMagazzinoDPI(models.Model):
    """Movimento di magazzino di un modello DPI.

    La giacenza non e' un campo da ritoccare: e' la somma dei movimenti, cosi' ogni
    variazione resta tracciata (chi, quando, da quale DDT o consegna). ``quantita`` e'
    con segno: positiva per carichi (DDT di acquisto) e rettifiche in aumento,
    negativa per scarichi (consegne) e rettifiche in diminuzione."""

    class Tipo(models.TextChoices):
        CARICO = "CARICO", "Carico da DDT"
        SCARICO = "SCARICO", "Consegna"
        RETTIFICA = "RETTIFICA", "Rettifica inventario"

    modello = models.ForeignKey(ModelloDPI, on_delete=models.PROTECT, related_name="movimenti")
    tipo = models.CharField(max_length=10, choices=Tipo.choices, db_index=True)
    quantita = models.IntegerField(help_text="Con segno: + carico, - scarico.")
    data = models.DateField(default=timezone.localdate, db_index=True)
    ddt_numero = models.CharField(max_length=60, blank=True, default="")
    fornitore = models.CharField(max_length=150, blank=True, default="")
    note = models.CharField(max_length=300, blank=True, default="")
    richiesta = models.ForeignKey(
        "RichiestaDPI", on_delete=models.SET_NULL, null=True, blank=True, related_name="movimenti_magazzino"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "Movimento magazzino DPI"
        verbose_name_plural = "Movimenti magazzino DPI"
        indexes = [models.Index(fields=["modello", "-data"])]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} {self.quantita:+d} - {self.modello}"
