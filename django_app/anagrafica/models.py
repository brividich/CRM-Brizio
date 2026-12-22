from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.campi_cifrati import CampoCifrato
from django.utils import timezone

from .storage import PrivateAnagraficaStorage


def _add_months(d: date, months: int) -> date:
    """Aggiunge ``months`` mesi calendariali a ``d``, mantenendo il giorno
    quando possibile (lo clampa al fine mese se il mese di destinazione è
    più corto). Indipendente da python-dateutil.
    """
    if months <= 0:
        return d
    month_index = (d.month - 1) + int(months)
    year = d.year + (month_index // 12)
    month = (month_index % 12) + 1
    last_day_of_month = calendar.monthrange(year, month)[1]
    day = min(d.day, last_day_of_month)
    return date(year, month, day)


# ---------------------------------------------------------------------------
# Fornitori
# ---------------------------------------------------------------------------

class Fornitore(models.Model):
    CATEGORIA_MATERIALI = "MATERIALI"
    CATEGORIA_SERVIZI = "SERVIZI"
    CATEGORIA_ATTREZZATURE = "ATTREZZATURE"
    CATEGORIA_LOGISTICA = "LOGISTICA"
    CATEGORIA_IT = "IT"
    CATEGORIA_MANUTENZIONE = "MANUTENZIONE"
    CATEGORIA_ALTRO = "ALTRO"

    CATEGORIA_CHOICES = [
        (CATEGORIA_MATERIALI, "Materiali"),
        (CATEGORIA_SERVIZI, "Servizi"),
        (CATEGORIA_ATTREZZATURE, "Attrezzature"),
        (CATEGORIA_LOGISTICA, "Logistica"),
        (CATEGORIA_IT, "IT / Informatica"),
        (CATEGORIA_MANUTENZIONE, "Manutenzione"),
        (CATEGORIA_ALTRO, "Altro"),
    ]

    ragione_sociale = models.CharField(max_length=200)
    piva = models.CharField(max_length=11, blank=True, default="", verbose_name="P.IVA")
    codice_fiscale = models.CharField(max_length=16, blank=True, default="")
    indirizzo = models.CharField(max_length=255, blank=True, default="")
    citta = models.CharField(max_length=100, blank=True, default="", verbose_name="Citta")
    cap = models.CharField(max_length=5, blank=True, default="", verbose_name="CAP")
    provincia = models.CharField(max_length=2, blank=True, default="")
    telefono = models.CharField(max_length=30, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    pec = models.EmailField(blank=True, default="", verbose_name="PEC")
    website = models.URLField(blank=True, default="")
    categoria = models.CharField(
        max_length=20,
        choices=CATEGORIA_CHOICES,
        blank=True,
        default="",
    )
    is_active = models.BooleanField(default=True, verbose_name="Attivo")
    accede_in_sede = models.BooleanField(
        default=False, verbose_name="Lavora nei nostri locali",
        help_text="Appalti, manutenzioni e servizi svolti in azienda: servono i documenti di sicurezza "
                  "(art. 26 D.Lgs. 81/2008) e l'ingresso viene controllato.",
    )
    domini_email = models.CharField(
        max_length=500, blank=True, default="", verbose_name="Domini email",
        help_text="Domini della ditta separati da virgola (es. ditta.it, ditta-service.com): il SOC riconosce "
                  "così i suoi account ospite di Microsoft 365, gli utenti VPN e gli inoltri della posta.",
    )
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def domini_lista(self) -> list[str]:
        out = []
        for d in (self.domini_email or "").replace(";", ",").split(","):
            d = d.strip().lower().lstrip("@")
            if d and "." in d and d not in out:
                out.append(d)
        return out

    class Meta:
        ordering = ["ragione_sociale", "id"]
        verbose_name = "Fornitore"
        verbose_name_plural = "Fornitori"

    def __str__(self) -> str:
        return self.ragione_sociale

    @property
    def punteggio_medio(self) -> float | None:
        vals = list(
            self.valutazioni.values_list("qualita", "puntualita", "comunicazione")
        )
        if not vals:
            return None
        total = sum((q + p + c) / 3 for q, p, c in vals)
        return round(total / len(vals), 1)

    @property
    def spesa_totale(self) -> Decimal:
        from django.db.models import Sum
        result = self.ordini.aggregate(t=Sum("importo"))["t"]
        return result or Decimal("0")


# ---------------------------------------------------------------------------
# Documenti allegati al fornitore
# ---------------------------------------------------------------------------

def _fornitore_documento_upload_to(instance, filename: str) -> str:
    fornitore_id = instance.fornitore_id or "tmp"
    suffix = Path(filename or "").suffix.lower()[:20]
    stem = Path(filename or "").stem[:80] or "documento"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    return f"anagrafica/fornitori/{fornitore_id}/{stamp}_{stem}{suffix}"


def _dipendente_foto_upload_to(instance, filename: str) -> str:
    legacy_id = instance.legacy_anagrafica_id or "tmp"
    suffix = Path(filename or "").suffix.lower()[:12] or ".jpg"
    stamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    return f"anagrafica/dipendenti/{legacy_id}/foto/{stamp}{suffix}"


class FornitoreDocumento(models.Model):
    TIPO_CONTRATTO = "CONTRATTO"
    TIPO_OFFERTA = "OFFERTA"
    TIPO_CERTIFICAZIONE = "CERTIFICAZIONE"
    TIPO_VISURA = "VISURA"
    TIPO_DURC = "DURC"
    TIPO_IDONEITA = "IDONEITA"
    TIPO_DUVRI = "DUVRI"
    TIPO_RCT = "RCT"
    TIPO_POS = "POS"
    TIPO_FORMAZIONE = "FORMAZIONE"
    TIPO_ALTRO = "ALTRO"

    TIPO_CHOICES = [
        (TIPO_CONTRATTO, "Contratto"),
        (TIPO_OFFERTA, "Offerta"),
        (TIPO_CERTIFICAZIONE, "Certificazione"),
        (TIPO_VISURA, "Visura camerale"),
        (TIPO_DURC, "DURC"),
        (TIPO_IDONEITA, "Idoneità tecnico-professionale"),
        (TIPO_DUVRI, "DUVRI"),
        (TIPO_RCT, "Polizza RCT/RCO"),
        (TIPO_POS, "POS (piano operativo di sicurezza)"),
        (TIPO_FORMAZIONE, "Formazione e idoneità dei lavoratori"),
        (TIPO_ALTRO, "Altro"),
    ]

    fornitore = models.ForeignKey(Fornitore, on_delete=models.CASCADE, related_name="documenti")
    nome = models.CharField(max_length=200)
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default=TIPO_ALTRO)
    # SEC: storage PRIVATO fuori webroot + cifratura at-rest. I documenti fornitori
    # (contratti, visure, certificazioni) NON sono più serviti da /media pubblico:
    # l'accesso passa dalla view protetta fornitori:fornitore_documento_download.
    file = models.FileField(
        upload_to=_fornitore_documento_upload_to,
        storage=PrivateAnagraficaStorage(),
    )
    note = models.CharField(max_length=255, blank=True, default="")
    data_scadenza = models.DateField(
        null=True, blank=True, verbose_name="Scadenza",
        help_text="Fino a quando vale (es. DURC 120 giorni, visura 6 mesi, polizza, fine contratto per il DUVRI).",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fornitore_documenti_caricati",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at", "-id"]
        verbose_name = "Documento fornitore"
        verbose_name_plural = "Documenti fornitore"

    def __str__(self) -> str:
        return f"{self.nome} ({self.get_tipo_display()})"

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name and storage.exists(file_name):
            storage.delete(file_name)


# ---------------------------------------------------------------------------
# Ordini / acquisti collegati al fornitore
# ---------------------------------------------------------------------------

class FornitoreOrdine(models.Model):
    STATO_BOZZA = "BOZZA"
    STATO_INVIATO = "INVIATO"
    STATO_CONFERMATO = "CONFERMATO"
    STATO_CONSEGNATO = "CONSEGNATO"
    STATO_ANNULLATO = "ANNULLATO"

    STATO_CHOICES = [
        (STATO_BOZZA, "Bozza"),
        (STATO_INVIATO, "Inviato"),
        (STATO_CONFERMATO, "Confermato"),
        (STATO_CONSEGNATO, "Consegnato"),
        (STATO_ANNULLATO, "Annullato"),
    ]

    fornitore = models.ForeignKey(Fornitore, on_delete=models.CASCADE, related_name="ordini")
    numero_ordine = models.CharField(max_length=50, blank=True, default="")
    data_ordine = models.DateField()
    importo = models.DecimalField(max_digits=12, decimal_places=2)
    descrizione = models.TextField(blank=True, default="")
    stato = models.CharField(max_length=20, choices=STATO_CHOICES, default=STATO_BOZZA)
    note = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fornitore_ordini_creati",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_ordine", "-id"]
        verbose_name = "Ordine fornitore"
        verbose_name_plural = "Ordini fornitore"

    def __str__(self) -> str:
        num = self.numero_ordine or f"#{self.pk}"
        return f"Ordine {num} — {self.fornitore}"


# ---------------------------------------------------------------------------
# Valutazioni fornitore
# ---------------------------------------------------------------------------

class FornitoreValutazione(models.Model):
    fornitore = models.ForeignKey(Fornitore, on_delete=models.CASCADE, related_name="valutazioni")
    data = models.DateField(default=timezone.now)
    qualita = models.IntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name="Qualita",
    )
    puntualita = models.IntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        verbose_name="Puntualita",
    )
    comunicazione = models.IntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    note = models.TextField(blank=True, default="")
    valutato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fornitore_valutazioni",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "Valutazione fornitore"
        verbose_name_plural = "Valutazioni fornitore"

    def __str__(self) -> str:
        return f"Valutazione {self.fornitore} — {self.data}"

    @property
    def media(self) -> float:
        return round((self.qualita + self.puntualita + self.comunicazione) / 3, 1)


# ---------------------------------------------------------------------------
# Asset assegnati al fornitore (per manutenzione/assistenza)
# ---------------------------------------------------------------------------

class FornitoreAsset(models.Model):
    TIPO_MANUTENZIONE = "MANUTENZIONE"
    TIPO_ASSISTENZA = "ASSISTENZA"
    TIPO_NOLEGGIO = "NOLEGGIO"
    TIPO_FORNITURA = "FORNITURA"

    TIPO_CHOICES = [
        (TIPO_MANUTENZIONE, "Manutenzione"),
        (TIPO_ASSISTENZA, "Assistenza tecnica"),
        (TIPO_NOLEGGIO, "Noleggio"),
        (TIPO_FORNITURA, "Fornitura"),
    ]

    fornitore = models.ForeignKey(Fornitore, on_delete=models.CASCADE, related_name="asset_assegnati")
    asset = models.ForeignKey(
        "assets.Asset",
        on_delete=models.CASCADE,
        related_name="fornitori_manutenzione",
    )
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default=TIPO_MANUTENZIONE)
    data_inizio = models.DateField(default=timezone.now)
    data_fine = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fornitore_asset_assegnati",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data_inizio", "-id"]
        verbose_name = "Asset fornitore"
        verbose_name_plural = "Asset fornitore"
        constraints = [
            models.UniqueConstraint(fields=["fornitore", "asset", "tipo"], name="uniq_fornitore_asset_tipo"),
        ]

    def __str__(self) -> str:
        return f"{self.asset} → {self.fornitore} ({self.get_tipo_display()})"

    @property
    def is_attivo(self) -> bool:
        if self.data_fine is None:
            return True
        return self.data_fine >= timezone.localdate()


# ---------------------------------------------------------------------------
# Ruoli operativi aziendali (preposto, RSPP, squadra antincendio, ecc.)
# ---------------------------------------------------------------------------

class AmbitoRuolo(models.Model):
    """Ambito di un ruolo: produttivo, esecutivo, SGSL 45001, SGSI 27001…

    Un ruolo non vive in un solo organigramma. La stessa persona è insieme
    *Operatore CNC* nell'assetto produttivo, *Preposto* nell'organigramma della
    sicurezza (ISO 45001) e magari *Referente sicurezza delle informazioni* in
    quello ISO 27001: sono ruoli che **si sovrappongono**, non che si
    sostituiscono. L'ambito è la dimensione che li tiene distinti — così ogni
    norma può avere il suo organigramma senza che l'ultimo ruolo assegnato
    cancelli il precedente dalla scheda.

    Uno solo degli ambiti porta ``alimenta_scheda``: è quello il cui ruolo
    finisce nel campo «Ruolo aziendale» della scheda dipendente (il *ruolo
    principale*, vedi ``services/ruoli_sync.py``). I ruoli degli altri ambiti
    restano assegnazioni e non toccano quel campo. Un ruolo **senza ambito**
    vale come appartenente all'ambito della scheda: è lo stato di tutti i ruoli
    nati prima di questa classificazione, e il loro comportamento non cambia.
    """
    nome = models.CharField(max_length=100, unique=True)
    descrizione = models.TextField(blank=True, default="")
    colore = models.CharField(max_length=7, default="#64748b", help_text="Colore esadecimale es. #1d4ed8")
    icona = models.CharField(max_length=10, blank=True, default="", help_text="Emoji o testo breve")
    ordine = models.IntegerField(default=100, help_text="Ordine di presentazione (crescente).")
    alimenta_scheda = models.BooleanField(
        default=False,
        verbose_name="Alimenta il «Ruolo aziendale» della scheda",
        help_text=(
            "Solo un ambito può alimentarlo: è quello dell'assetto organizzativo "
            "vero e proprio. I ruoli degli altri ambiti si sovrappongono senza "
            "sostituire il ruolo principale."
        ),
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "Ambito del ruolo"
        verbose_name_plural = "Ambiti dei ruoli"

    def __str__(self) -> str:
        return self.nome

    def save(self, *args, **kwargs):
        """L'ambito che alimenta la scheda è **uno solo**: gli altri si spengono.

        Il campo «Ruolo aziendale» è singolo per costruzione; se due ambiti lo
        alimentassero tornerebbe l'alternanza che questa classificazione serve
        proprio a togliere di mezzo.
        """
        super().save(*args, **kwargs)
        if self.alimenta_scheda:
            AmbitoRuolo.objects.filter(alimenta_scheda=True).exclude(pk=self.pk).update(
                alimenta_scheda=False
            )


class RuoloOperativo(models.Model):
    """Catalogo unico dei ruoli aziendali/operativi (Fase 2: unificazione).

    Assorbe i vecchi «Ruoli aziendali»: è la fonte unica dei ruoli, con la
    gerarchia interna (``riporta_a``) e la certificazione di competenza
    opzionale. NON è una primitiva ACL — resta un ruolo funzionale.

    ``ambito`` dice *in quale organigramma* il ruolo vive (produttivo, SGSL
    45001, SGSI 27001…): ruoli di ambiti diversi convivono sulla stessa persona
    senza scalzarsi. Vuoto = ambito della scheda, come prima della
    classificazione.
    """
    CLASSE_DIRETTO = "DIRETTO"
    CLASSE_INDIRETTO = "INDIRETTO"
    CLASSE_CHOICES = [
        (CLASSE_DIRETTO, "Diretto"),
        (CLASSE_INDIRETTO, "Indiretto"),
    ]

    nome = models.CharField(max_length=100, unique=True)
    # Sigla della struttura della Qualità (MEGA SKILL MATRIX: ACO, IN1, MSM, CAR…).
    # Facoltativa: gli operatori nel file della Qualità hanno solo il nome. Vuota
    # = NULL, così l'unicità vale solo fra le sigle scritte.
    sigla = models.CharField(
        max_length=20, null=True, blank=True, verbose_name="Sigla",
        help_text="Sigla del ruolo nella struttura della Qualità (es. ACO, IN1, MSM). Unica.",
    )
    classe = models.CharField(
        max_length=10, choices=CLASSE_CHOICES, blank=True, default="",
        verbose_name="Diretto / indiretto",
        help_text="Manodopera diretta (operatori, caporeparto) o indiretta (impiegati, responsabili).",
    )
    nomi_precedenti = models.TextField(
        blank=True, default="",
        help_text="Nomi che il ruolo ha avuto prima e ruoli accorpati in questo (uno per riga).",
    )
    ambito = models.ForeignKey(
        AmbitoRuolo,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ruoli",
        verbose_name="Ambito",
        help_text="Organigramma di appartenenza. Vuoto = assetto organizzativo principale.",
    )
    descrizione = models.TextField(blank=True, default="")
    colore = models.CharField(max_length=7, default="#64748b", help_text="Colore esadecimale es. #1d4ed8")
    icona = models.CharField(max_length=10, blank=True, default="", help_text="Emoji o testo breve")
    certificazione_competenza = models.CharField(
        max_length=200,
        blank=True,
        default="",
        verbose_name="Certificazione di competenza",
        help_text="Certificazione/qualifica associata al ruolo (opzionale).",
    )
    riporta_a = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="riporti",
        verbose_name="Riporta a",
        help_text="Ruolo sovraordinato nella gerarchia (es. i capireparto riportano al coordinamento). Relazione tra RUOLI, non tra persone.",
    )
    # Dove lavora davvero chi ricopre il ruolo: può differire dalla posizione
    # funzionale (FAIM/FAIO riportano alla Qualità ma stanno nel Controllo).
    # Chi ha il ruolo come principale riceve quest'area nella scheda
    # (services.ruolo_reparto_fisico); le liste per reparto leggono la scheda.
    area_fisica = models.ForeignKey(
        "anagrafica.AreaAziendale",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ruoli_fisici",
        verbose_name="Reparto fisico",
        help_text="Area/reparto dove lavora chi ricopre il ruolo. Vuoto = nessun allineamento automatico.",
    )
    # Ruoli del portale che chi ricopre questo ruolo riceve in automatico
    # (core.permessi.organigramma). Mai un ruolo amministratore: quello si
    # assegna solo a mano. Si modifica dalla pagina «Ruoli e permessi».
    profili_permessi = models.ManyToManyField(
        "core.AccessGroup",
        blank=True,
        related_name="ruoli_organigramma",
        verbose_name="Ruoli del portale collegati",
        help_text="Chi ricopre questo ruolo riceve questi ruoli del portale finché lo ricopre.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Ruolo"
        verbose_name_plural = "Ruoli"
        constraints = [
            models.UniqueConstraint(
                fields=["sigla"], condition=models.Q(sigla__isnull=False), name="anag_ruolo_sigla_unica",
            ),
        ]

    def __str__(self) -> str:
        return self.nome

    def save(self, *args, **kwargs):
        # Sigla vuota = NULL (l'indice unico filtrato ignora i NULL) e sempre maiuscola.
        self.sigla = (self.sigla or "").strip().upper() or None
        super().save(*args, **kwargs)

    @property
    def etichetta(self) -> str:
        """«ACO · Accounting Officer» se c'è la sigla, altrimenti il solo nome."""
        if self.sigla and self.sigla.casefold() != (self.nome or "").casefold():
            return f"{self.sigla} · {self.nome}"
        return self.nome

    @property
    def alimenta_ruolo_principale(self) -> bool:
        """Il ruolo concorre al «Ruolo aziendale» della scheda dipendente.

        Vero per i ruoli senza ambito (comportamento storico) e per quelli
        dell'unico ambito marcato ``alimenta_scheda``. Falso per gli altri: un
        ruolo dell'organigramma 45001 si aggiunge, non sostituisce.
        """
        return self.ambito is None or bool(self.ambito.alimenta_scheda)

    @property
    def ambito_label(self) -> str:
        return self.ambito.nome if self.ambito_id else "Non classificato"


class DipendenteRuoloOperativo(models.Model):
    """Assegnazione di un ruolo operativo a un dipendente (via ID legacy anagrafica).

    Una persona può ricoprire più ruoli insieme. Fra questi, quello indicato
    come **principale** è anche il «Ruolo aziendale» della scheda
    (``DipendenteAnagraficaAziendale.ruolo_aziendale``, campo testuale singolo);
    ``tipologia`` conserva la distinzione che il gestionale già faceva —
    principale, secondario, ad interim — che il solo campo testuale non
    saprebbe rappresentare.

    ``data_inizio``/``data_fine`` datano l'assegnazione: da quando la persona
    ricopre il ruolo, e fino a quando se è conclusa. Un'assegnazione senza date
    è semplicemente in essere, come tutte quelle create prima dell'import.
    """
    TIPOLOGIA_PRINCIPALE = "PRINCIPALE"
    TIPOLOGIA_SECONDARIO = "SECONDARIO"
    TIPOLOGIA_AD_INTERIM = "AD_INTERIM"
    TIPOLOGIA_CHOICES = [
        (TIPOLOGIA_PRINCIPALE, "Principale"),
        (TIPOLOGIA_SECONDARIO, "Secondario"),
        (TIPOLOGIA_AD_INTERIM, "Ad interim"),
    ]

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    ruolo = models.ForeignKey(RuoloOperativo, on_delete=models.CASCADE, related_name="assegnazioni")
    tipologia = models.CharField(
        max_length=20, choices=TIPOLOGIA_CHOICES, blank=True, default="",
        verbose_name="Tipologia associazione",
        help_text="Principale = è anche il «Ruolo aziendale» della scheda.",
    )
    data_inizio = models.DateField(
        null=True, blank=True, verbose_name="Da",
        help_text="Data di decorrenza del ruolo. Vuota = non nota.",
    )
    data_fine = models.DateField(
        null=True, blank=True, verbose_name="A",
        help_text="Data di fine. Vuota = ruolo in essere.",
    )
    assegnato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ruoli_operativi_assegnati",
    )
    assegnato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("legacy_anagrafica_id", "ruolo")]
        verbose_name = "Ruolo operativo dipendente"
        verbose_name_plural = "Ruoli operativi dipendenti"

    @property
    def is_conclusa(self) -> bool:
        """Il ruolo è finito. Una data futura non conclude nulla: si guarda oggi."""
        from django.utils import timezone

        return bool(self.data_fine and self.data_fine < timezone.localdate())

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] → {self.ruolo.nome}"


# ---------------------------------------------------------------------------
# Layout widget statistiche scheda dipendente (personalizzabile per utente)
# ---------------------------------------------------------------------------

class DipendenteStatLayout(models.Model):
    """Layout e visibilità widget statistiche nella scheda dipendente, per utente loggato."""
    viewer_user_id = models.IntegerField(unique=True, db_index=True)
    hidden = models.JSONField(default=list, blank=True, help_text="Lista widget_id nascosti")
    order = models.JSONField(default=list, blank=True, help_text="Ordine dei widget_id")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Layout widget statistiche dipendente"
        verbose_name_plural = "Layout widget statistiche dipendente"


# ---------------------------------------------------------------------------
# Impostazioni permessi sezione statistiche anagrafica (singleton)
# ---------------------------------------------------------------------------

class AnagraficaStatPermission(models.Model):
    """Singleton: chi può vedere la sezione statistiche nella scheda dipendente."""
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
    utente_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Lista UtenteLegacy.id sempre abilitati (concessione additiva a admin/ruoli)",
    )

    class Meta:
        verbose_name = "Permessi statistiche anagrafica"
        verbose_name_plural = "Permessi statistiche anagrafica"

    def __str__(self) -> str:
        return f"Permessi statistiche ({self.get_accesso_display()})"

    @classmethod
    def get_instance(cls) -> "AnagraficaStatPermission":
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"accesso": cls.ACCESSO_ADMIN})
        return obj


# ---------------------------------------------------------------------------
# Mansioni aziendali (catalogo job title — sincronizza con campo legacy)
# ---------------------------------------------------------------------------

class Mansione(models.Model):
    CAT_OPERAIO = "OPERAIO"
    CAT_IMPIEGATO = "IMPIEGATO"
    CAT_QUADRO = "QUADRO"
    CAT_DIRIGENTE = "DIRIGENTE"
    CAT_ALTRO = "ALTRO"

    CATEGORIA_CHOICES = [
        (CAT_OPERAIO, "Operaio"),
        (CAT_IMPIEGATO, "Impiegato"),
        (CAT_QUADRO, "Quadro"),
        (CAT_DIRIGENTE, "Dirigente"),
        (CAT_ALTRO, "Altro"),
    ]

    # Livello di rischio (Accordo Stato-Regioni): determina le ore della
    # formazione generale/specifica lavoratori e il rinnovo quinquennale.
    RISCHIO_BASSO = "B"
    RISCHIO_MEDIO = "M"
    RISCHIO_ALTO  = "A"
    LIVELLO_RISCHIO_CHOICES = [
        (RISCHIO_BASSO, "Basso (8h)"),
        (RISCHIO_MEDIO, "Medio (12h)"),
        (RISCHIO_ALTO,  "Alto (16h)"),
    ]
    ORE_PER_LIVELLO = {RISCHIO_BASSO: 8, RISCHIO_MEDIO: 12, RISCHIO_ALTO: 16}
    RINNOVO_FORMAZIONE_MESI = 60  # ASR: aggiornamento ogni 5 anni

    nome = models.CharField(max_length=100, unique=True)
    # Le persone sono legate alla mansione di rischio per NOME (testo «mansione»
    # dell'anagrafica): dopo una rinomina il vecchio nome resta qui e le ricerche
    # (services/mansionario.mansione_per_nome) lo riconoscono ancora.
    nomi_precedenti = models.TextField(
        blank=True, default="",
        help_text="Nomi che la mansione ha avuto prima (uno per riga).",
    )
    categoria = models.CharField(
        max_length=20, choices=CATEGORIA_CHOICES, blank=True, default=""
    )
    descrizione = models.TextField(blank=True, default="")
    colore = models.CharField(max_length=7, default="#64748b", help_text="Colore esadecimale es. #1d4ed8")
    livello_rischio = models.CharField(
        max_length=1, choices=LIVELLO_RISCHIO_CHOICES, blank=True, default="",
        help_text="Livello di rischio mansione (ASR): B=basso 8h, M=medio 12h, A=alto 16h.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Riferimento al DVR che definisce questa mansione di rischio (Mansionario,
    # decisione 15/10/2026: questo catalogo È quello delle mansioni di rischio).
    dvr_revisione = models.CharField(max_length=30, blank=True, default="", verbose_name="Revisione DVR")
    dvr_data = models.DateField(null=True, blank=True, verbose_name="Data revisione DVR")

    # ── Profilo della mansione di rischio ─────────────────────────────────
    # Questo catalogo è quello delle mansioni di rischio del DVR e del medico
    # competente (decisione 15/10/2026, docs/superpowers/specs/2026-10-15-
    # mansionario-...). DPI e visite qui sotto sono il profilo; si uniscono a
    # quelli ereditati dai FattoreRischio (EsposizioneRischio). La formazione
    # obbligatoria resta su TrainingRequirementRule(mansione=...). Vedi
    # services/mansionario.py. Il vecchio catalogo separato ``MansioneRischio``
    # è stato assorbito qui (Mansionario fase 6).
    dpi_richiesti = models.ManyToManyField(
        "dpi.CategoriaDPI", blank=True, related_name="mansioni_richiedenti",
        help_text="DPI richiesti a chi ha questa mansione di rischio.",
    )
    visite_richieste = models.ManyToManyField(
        "anagrafica.TipoVisitaMedica", blank=True, related_name="mansioni_richiedenti",
        help_text="Protocollo sanitario: tipi di visita dovuti. La periodicità la decide il medico competente.",
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "Mansione di rischio"
        verbose_name_plural = "Mansioni di rischio"

    def __str__(self) -> str:
        return self.nome

    @property
    def ore_formazione_generale(self) -> int | None:
        """Ore di formazione generale/specifica lavoratori in base al rischio."""
        return self.ORE_PER_LIVELLO.get(self.livello_rischio)


# ---------------------------------------------------------------------------
# Qualifiche professionali (catalogo tipi + assegnazioni per dipendente)
# ---------------------------------------------------------------------------

class TipoQualifica(models.Model):
    CAT_SICUREZZA = "SICUREZZA"
    CAT_PROFESSIONALE = "PROFESSIONALE"
    CAT_GESTIONALE = "GESTIONALE"
    CAT_ALTRO = "ALTRO"

    CATEGORIA_CHOICES = [
        (CAT_SICUREZZA, "Sicurezza"),
        (CAT_PROFESSIONALE, "Professionale"),
        (CAT_GESTIONALE, "Gestionale"),
        (CAT_ALTRO, "Altro"),
    ]

    nome = models.CharField(max_length=150, unique=True)
    categoria = models.CharField(
        max_length=20, choices=CATEGORIA_CHOICES, default=CAT_ALTRO
    )
    durata_mesi = models.PositiveSmallIntegerField(
        default=0, help_text="Durata validità in mesi. 0 = nessuna scadenza automatica."
    )
    descrizione = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # ── «Serve a»: chi deve avere questa abilitazione ─────────────────────
    # Tre fonti, tutte scelte dalla pagina dell'abilitazione: il ruolo
    # (``RuoloQualifica``), la mansione di rischio e il mezzo (categoria asset).
    # Il calcolo è uno solo: ``services/abilitazioni.py``.
    mansioni_rischio = models.ManyToManyField(
        "anagrafica.Mansione", blank=True, related_name="abilitazioni_richieste",
        help_text="Mansioni di rischio che richiedono questa abilitazione (es. CARRELLISTA).",
    )
    categorie_asset = models.ManyToManyField(
        "assets.AssetCategory", blank=True, related_name="abilitazioni_richieste",
        help_text="Categorie di mezzi che si possono usare solo con questa abilitazione (es. Carrelli elevatori).",
    )
    mostra_in_presenti = models.BooleanField(
        default=False,
        help_text="Chi ha l'abilitazione valida porta il bollino in «Presenti in azienda» (es. BLS-D).",
    )
    colore = models.CharField(max_length=7, blank=True, default="", help_text="Colore del bollino (esadecimale).")

    class Meta:
        ordering = ["categoria", "nome"]
        verbose_name = "Tipo qualifica"
        verbose_name_plural = "Tipi qualifica"

    def __str__(self) -> str:
        return self.nome


class RuoloQualifica(models.Model):
    """Qualifica attesa da un ruolo del catalogo (associazione modificabile a mano).

    Il gestionale storico associava skill e livello a ciascun ruolo; l'export
    di quella matrice è arrivato vuoto, quindi l'associazione si costruisce e
    si corregge **dal portale**, dalla card del ruolo. Resta una dichiarazione
    di *cosa serve* per ricoprire il ruolo: non certifica nessuno — chi ha
    davvero la qualifica lo dicono le `DipendenteQualifica`.
    """
    ruolo = models.ForeignKey(
        RuoloOperativo, on_delete=models.CASCADE, related_name="qualifiche_richieste",
    )
    qualifica = models.ForeignKey(
        "TipoQualifica", on_delete=models.CASCADE, related_name="ruoli_che_la_richiedono",
    )
    livello = models.CharField(
        max_length=50, blank=True, default="",
        help_text="Livello atteso, se il ruolo lo distingue (es. «Base», «2», «Esperto»).",
    )
    obbligatoria = models.BooleanField(
        default=True,
        help_text="Se attiva, la qualifica è un requisito; altrimenti è preferenziale.",
    )
    note = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("ruolo", "qualifica")]
        ordering = ["qualifica__nome"]
        verbose_name = "Qualifica richiesta dal ruolo"
        verbose_name_plural = "Qualifiche richieste dai ruoli"

    def __str__(self) -> str:
        return f"{self.ruolo.nome} → {self.qualifica.nome}"



def _dipendente_qualifica_evidenza_upload_to(instance, filename: str) -> str:
    legacy_id = instance.legacy_anagrafica_id or "tmp"
    suffix = Path(filename or "").suffix.lower()[:20] or ".bin"
    stem = Path(filename or "").stem[:80] or "certificato"
    now = timezone.now()
    return (
        f"anagrafica/dipendenti/{legacy_id}/qualifiche/"
        f"{now.strftime('%Y%m')}/{now.strftime('%Y%m%d_%H%M%S')}_{stem}{suffix}"
    )


def blocco_qualifica(sospesa_dal, sospesa_fino_al, revocata_il, oggi=None):
    """Revoca o sospensione in corso a ``oggi``: ``(codice, dal)`` o None (vedi ``DipendenteQualifica``)."""
    oggi = oggi or timezone.localdate()
    if revocata_il and revocata_il <= oggi:
        return ("REVOCATA", revocata_il)
    if sospesa_dal and sospesa_dal <= oggi and (sospesa_fino_al is None or sospesa_fino_al >= oggi):
        return ("SOSPESA", sospesa_dal)
    return None


def scadenza_utile_qualifica(data_scadenza, sospesa_dal, sospesa_fino_al, revocata_il, oggi=None):
    """Scadenza effettiva: con revoca o sospensione in corso la qualifica conta come scaduta dal giorno
    prima del blocco (stessa regola per gli elenchi letti con ``values_list``)."""
    from datetime import timedelta

    b = blocco_qualifica(sospesa_dal, sospesa_fino_al, revocata_il, oggi)
    if b is None:
        return data_scadenza
    fine = b[1] - timedelta(days=1)
    return min(data_scadenza, fine) if data_scadenza else fine


class DipendenteQualifica(models.Model):
    """Qualifica/certificazione assegnata a un dipendente (via ID legacy anagrafica)."""
    legacy_anagrafica_id = models.IntegerField(db_index=True)
    tipo = models.ForeignKey(
        TipoQualifica, on_delete=models.CASCADE, related_name="assegnazioni"
    )
    data_conseguimento = models.DateField(null=True, blank=True)
    data_scadenza = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")
    assegnato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qualifiche_assegnate",
    )
    # Sessione di rilascio/rinnovo collettivo (opzionale): traccia in quale
    # evento la qualifica è stata conseguita/rinnovata, come per i corsi.
    sessione = models.ForeignKey(
        "QualificaSessione",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qualifiche",
    )
    # Evidenza formativa (competency management): il completamento del corso da
    # cui deriva questa qualifica posseduta. Collega lo stato "competenza" alla
    # sua prova; le date possono esserne derivate. Null = inserita a mano/import.
    record_formazione = models.ForeignKey(
        "anagrafica.TrainingEmployeeRecord",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qualifiche_collegate",
    )
    # ── Fase 2: estremi del certificato/abilitazione (competency management) ──
    numero = models.CharField(
        max_length=100, blank=True, default="",
        help_text="Numero del certificato/patentino.",
    )
    livello = models.CharField(
        max_length=80, blank=True, default="",
        help_text="Livello/categoria (es. antincendio liv. 2).",
    )
    ente = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Ente/organismo che ha rilasciato l'abilitazione.",
    )
    # Evidenza documentale: storage privato fuori webroot, servita da view protetta.
    documento = models.FileField(
        upload_to=_dipendente_qualifica_evidenza_upload_to,
        storage=PrivateAnagraficaStorage(),
        null=True, blank=True,
        help_text="Scansione/PDF del certificato (evidenza).",
    )
    documento_nome_originale = models.CharField(max_length=255, blank=True, default="")
    # Verifica HR dell'evidenza caricata.
    verificata = models.BooleanField(default=False)
    verificata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="qualifiche_verificate",
    )
    verificata_il = models.DateTimeField(null=True, blank=True)
    # «Non più da rinnovare» (14/12/2026): la persona non deve più mantenere questa qualifica
    # (es. RLS non rinnovato). Resta nello storico, ma niente scadenze, promemoria né «mancante».
    non_rinnovare_dal = models.DateField(null=True, blank=True, verbose_name="Non più da rinnovare dal")
    non_rinnovare_motivo = models.CharField(max_length=255, blank=True, default="")
    non_rinnovare_da = models.CharField(max_length=200, blank=True, default="")
    # Sospesa (14/12/2026): non vale da ``sospesa_dal`` fino a ``sospesa_fino_al`` compreso (vuoto =
    # fino a «Riattiva»), poi torna valida senza rifare il corso (es. limitazione medica, mancato esercizio).
    sospesa_dal = models.DateField(null=True, blank=True)
    sospesa_fino_al = models.DateField(null=True, blank=True)
    sospensione_motivo = models.CharField(max_length=255, blank=True, default="")
    sospensione_da = models.CharField(max_length=200, blank=True, default="")
    # Revocata: non vale più da ``revocata_il``, definitivo; per riaverla serve un nuovo conseguimento
    # (che diventa la registrazione corrente).
    revocata_il = models.DateField(null=True, blank=True)
    revoca_motivo = models.CharField(max_length=255, blank=True, default="")
    revoca_da = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["data_scadenza", "tipo__nome"]
        verbose_name = "Qualifica dipendente"
        verbose_name_plural = "Qualifiche dipendente"

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.tipo.nome}"

    def blocco(self, oggi=None):
        """``("REVOCATA"|"SOSPESA", dal)`` se oggi la qualifica non vale per revoca o sospensione, altrimenti None."""
        return blocco_qualifica(self.sospesa_dal, self.sospesa_fino_al, self.revocata_il, oggi)

    def scadenza_utile(self, oggi=None):
        """Scadenza da usare negli stati (valida / in scadenza / scaduta): revocata o sospesa = scaduta
        dal giorno prima del blocco. Regola unica per conformità, abilitazioni, Skill Matrix, MOD.128."""
        return scadenza_utile_qualifica(self.data_scadenza, self.sospesa_dal, self.sospesa_fino_al,
                                        self.revocata_il, oggi)

    @property
    def is_scaduta(self) -> bool:
        scadenza = self.scadenza_utile()
        if scadenza is None:
            return False
        return scadenza < timezone.localdate()

    @property
    def in_scadenza(self) -> bool:
        """Scade entro la soglia «in scadenza» (scadenze_soglie, 90 giorni) e non è ancora scaduta."""
        scadenza = self.scadenza_utile()
        if scadenza is None:
            return False
        from datetime import timedelta

        from .scadenze_soglie import GIORNI_PREAVVISO
        oggi = timezone.localdate()
        return oggi <= scadenza <= oggi + timedelta(days=GIORNI_PREAVVISO)


class QualificaSessione(models.Model):
    """Sessione di rilascio/rinnovo collettivo di una qualifica/abilitazione.

    Raggruppa il conferimento di una stessa ``TipoQualifica`` a più dipendenti
    nella stessa data (es. corso carrellisti svolto il 14/06 da un ente). Ogni
    partecipante genera/aggiorna una ``DipendenteQualifica`` collegata via FK.
    Pattern speculare a ``TrainingSession`` (corsi) ma leggero: niente lezioni.
    """
    tipo = models.ForeignKey(TipoQualifica, on_delete=models.PROTECT, related_name="sessioni")
    data_conseguimento = models.DateField()
    data_scadenza = models.DateField(
        null=True, blank=True,
        help_text="Scadenza comune; se vuota è calcolata da durata_mesi del tipo.",
    )
    ente = models.CharField(
        max_length=200, blank=True, default="",
        help_text="Ente/provider che ha erogato o rilasciato l'abilitazione.",
    )
    # Se la sessione coincide con una sessione corso (un solo evento, non due),
    # il legame le tiene collegate: la sessione di rinnovo qualifica È l'edizione
    # del corso che la rilascia. Null = sessione qualifica autonoma.
    training_session = models.ForeignKey(
        "anagrafica.TrainingSession",
        on_delete=models.SET_NULL,
        null=True, blank=True, related_name="sessioni_qualifica",
    )
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_conseguimento", "-id"]
        verbose_name = "Sessione qualifica"
        verbose_name_plural = "Sessioni qualifica"

    def __str__(self) -> str:
        return f"{self.tipo.nome} — {self.data_conseguimento}"

    @property
    def scadenza_effettiva(self):
        """Scadenza esplicita oppure calcolata dal ``durata_mesi`` del tipo."""
        if self.data_scadenza:
            return self.data_scadenza
        if self.tipo_id and self.tipo.durata_mesi:
            return _add_months(self.data_conseguimento, self.tipo.durata_mesi)
        return None


def _dipendente_qualifica_storico_upload_to(instance, filename: str) -> str:
    legacy_id = getattr(getattr(instance, "qualifica", None), "legacy_anagrafica_id", None) or "tmp"
    suffix = Path(filename or "").suffix.lower()[:20] or ".bin"
    stem = Path(filename or "").stem[:80] or "certificato"
    now = timezone.now()
    return (
        f"anagrafica/dipendenti/{legacy_id}/qualifiche/storico/"
        f"{now.strftime('%Y%m')}/{now.strftime('%Y%m%d_%H%M%S')}_{stem}{suffix}"
    )


class DipendenteQualificaStorico(models.Model):
    """Storico append-only dei rilasci/rinnovi di una qualifica (Fase 2c).

    Non sostituisce la fonte: la ``DipendenteQualifica`` resta lo stato corrente
    (letta da matrice/conformità). Qui si accumula la cronologia (snapshot),
    scritta dall'upsert a ogni rilascio/rinnovo, per audit e timeline.

    Conserva anche l'**evidenza documentale** di quel momento: alla riga viene
    associato il file corrente (stesso path, nessuna copia fisica); così quando
    il record corrente viene sovrascritto da un rinnovo successivo, il file
    precedente resta referenziato qui e non si perde.
    """

    class Origine(models.TextChoices):
        MANUALE = "MANUALE", "Manuale"
        SESSIONE = "SESSIONE", "Sessione di rinnovo"
        IMPORT = "IMPORT", "Import"

    qualifica = models.ForeignKey(
        DipendenteQualifica, on_delete=models.CASCADE, related_name="storico",
    )
    data_conseguimento = models.DateField(null=True, blank=True)
    data_scadenza = models.DateField(null=True, blank=True)
    numero = models.CharField(max_length=100, blank=True, default="")
    livello = models.CharField(max_length=80, blank=True, default="")
    ente = models.CharField(max_length=200, blank=True, default="")
    documento = models.FileField(
        upload_to=_dipendente_qualifica_storico_upload_to,
        storage=PrivateAnagraficaStorage(),
        null=True, blank=True,
        help_text="Evidenza documentale di questo rilascio/rinnovo (storicizzata).",
    )
    documento_nome_originale = models.CharField(max_length=255, blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")
    origine = models.CharField(max_length=12, choices=Origine.choices, default=Origine.MANUALE)
    registrato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )
    registrato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data_conseguimento", "-id"]
        verbose_name = "Storico qualifica dipendente"
        verbose_name_plural = "Storico qualifiche dipendente"

    def __str__(self) -> str:
        return f"[{self.qualifica_id}] {self.data_conseguimento}"


# ---------------------------------------------------------------------------
# Reparti (contenitore di primo livello: es. "UT" - Ufficio Tecnico)
# La tabella DB mantiene il nome storico ``anagrafica_areaaziendale`` per
# compatibilità con migrazioni esistenti.
# ---------------------------------------------------------------------------

class Reparto(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    descrizione = models.TextField(blank=True, default="")
    colore = models.CharField(max_length=7, default="#64748b", help_text="Colore esadecimale es. #1d4ed8")
    caporeparto_legacy_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Caporeparto",
        help_text="ID legacy del dipendente assegnato come caporeparto.",
    )
    # Co-capi: con il caporeparto sopra, copia di chi ha la «Responsabilità del
    # reparto» (services.capi_mansione, sempre collegati). Digest,
    # RepartoCapoMapping e automazioni restano guidati da ``caporeparto_legacy_id``.
    responsabili = models.ManyToManyField(
        "core.AnagraficaDipendente",
        blank=True,
        related_name="reparti_responsabile",
        verbose_name="Responsabili",
        help_text="Responsabili aggiuntivi del reparto. Se ne possono indicare più di uno.",
    )
    # Struttura della Qualità: QUALE ruolo è responsabile del reparto (CAR, LOG,
    # ACM…): genera la mansione «Responsabilità del reparto»
    # (``CompetenzaSkm.responsabilita_reparto``); chi la ha è il capo, copiato in
    # ``caporeparto_legacy_id`` (services.capi_mansione).
    ruolo_responsabile = models.ForeignKey(
        "anagrafica.RuoloOperativo", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="reparti_responsabilita", verbose_name="Ruolo responsabile",
        help_text="Ruolo della struttura che ha la responsabilità del reparto (es. CAR).",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "anagrafica_areaaziendale"
        ordering = ["nome"]
        verbose_name = "Reparto"
        verbose_name_plural = "Reparti"

    def __str__(self) -> str:
        return self.nome


# ---------------------------------------------------------------------------
# Centri di costo: raggruppano più reparti dell'elenco dell'azienda, cioè più
# aree del portale. Un'area sta in un solo centro (FK sull'area), non il
# contrario. Elenco iniziale in ``centri_costo_dati.py``.
# ---------------------------------------------------------------------------

class CentroDiCosto(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    descrizione = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Centro di costo"
        verbose_name_plural = "Centri di costo"

    def __str__(self) -> str:
        return self.nome


# ---------------------------------------------------------------------------
# Aree aziendali (sotto-articolazione di un reparto, es. "IN1", "IN2", "IT",
# "DM"). Un reparto può avere più aree aziendali; un'area aziendale
# appartiene a un solo reparto. Il "responsabile" è opzionale e distinto dal
# caporeparto: copre casi come UT, dove aree diverse (es. qualità vs
# produzione) possono avere un dirigente diverso — solo metadato in questa
# fase, non alimenta RepartoCapoMapping/automazioni.
# ---------------------------------------------------------------------------

class AreaAziendale(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    descrizione = models.TextField(blank=True, default="")
    reparto = models.ForeignKey(
        Reparto,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="aree_aziendali",
        verbose_name="Reparto",
    )
    responsabile_legacy_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Responsabile",
        help_text="ID legacy del dipendente responsabile di quest'area (opzionale, es. dirigente qualità/produzione).",
    )
    # Co-responsabili opzionali, in aggiunta al responsabile sopra: dato
    # anagrafico/UI, non alimenta automazioni.
    responsabili = models.ManyToManyField(
        "core.AnagraficaDipendente",
        blank=True,
        related_name="aree_responsabile",
        verbose_name="Responsabili",
        help_text="Responsabili aggiuntivi dell'area. Se ne possono indicare più di uno.",
    )
    # Ruolo responsabile dell'area nella struttura della Qualità (es. l'area
    # QUALITA di UT → MSM): genera la sua «Responsabilità dell'area», e chi ha
    # quella mansione è il responsabile (27/10/2026, come i 31 reparti del file
    # MEGA SKILL MATRIX v8). Vuoto = l'area segue il capo del reparto.
    ruolo_responsabile = models.ForeignKey(
        "anagrafica.RuoloOperativo", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="aree_responsabilita", verbose_name="Ruolo responsabile",
        help_text="Ruolo della struttura responsabile dell'area. Vuoto = quello del reparto.",
    )
    centro_di_costo = models.ForeignKey(
        CentroDiCosto, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="aree", verbose_name="Centro di costo",
    )
    ruoli_reparto = models.ManyToManyField(
        "anagrafica.RuoloOperativo", blank=True, related_name="aree_reparto",
        verbose_name="Ruoli del reparto",
        help_text="Ruoli presenti in questo reparto, dall'elenco dell'azienda.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "anagrafica_area_aziendale"
        ordering = ["nome"]
        verbose_name = "Area aziendale"
        verbose_name_plural = "Aree aziendali"

    def __str__(self) -> str:
        return self.nome


# ---------------------------------------------------------------------------
# Catalogo ruoli aziendali (dropdown per DipendenteAnagraficaAziendale.ruolo_aziendale)
# ---------------------------------------------------------------------------

class RuoloAziendale(models.Model):
    nome = models.CharField(max_length=200, unique=True)
    descrizione = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Ruolo aziendale"
        verbose_name_plural = "Ruoli aziendali"

    def __str__(self) -> str:
        return self.nome


# ---------------------------------------------------------------------------
# Anagrafica civile dipendente (dati personali/privati)
# ---------------------------------------------------------------------------

class DipendenteAnagraficaCivile(models.Model):
    GENERE_M = "M"
    GENERE_F = "F"
    GENERE_A = "A"
    GENERE_CHOICES = [
        (GENERE_M, "Maschile"),
        (GENERE_F, "Femminile"),
        (GENERE_A, "Non specificato"),
    ]

    # Livelli del titolo di studio, dal più basso al più alto: l'ordine vale per
    # elenchi, report e ordinamenti. Il titolo specifico (es. «Perito meccanico»)
    # sta in ``titolo_studio_dettaglio``; il catalogo è in services/titoli_studio.py.
    TITOLO_PRIMO_GRADO = "PRIMO_GRADO"
    TITOLO_QUALIFICA = "QUALIFICA"
    TITOLO_SECONDO_GRADO = "SECONDO_GRADO"
    TITOLO_LAUREA = "LAUREA"
    TITOLO_LAUREA_TRIENNALE = "LAUREA_TRIENNALE"
    TITOLO_LAUREA_MAGISTRALE = "LAUREA_MAGISTRALE"
    TITOLO_LAUREA_CICLO_UNICO = "LAUREA_CICLO_UNICO"
    TITOLO_CHOICES = [
        (TITOLO_PRIMO_GRADO, "Licenza media"),
        (TITOLO_QUALIFICA, "Qualifica professionale (3 anni)"),
        (TITOLO_SECONDO_GRADO, "Diploma di scuola superiore (5 anni)"),
        (TITOLO_LAUREA, "Laurea (tipo da precisare)"),
        (TITOLO_LAUREA_TRIENNALE, "Laurea triennale"),
        (TITOLO_LAUREA_MAGISTRALE, "Laurea magistrale / specialistica"),
        (TITOLO_LAUREA_CICLO_UNICO, "Laurea magistrale a ciclo unico"),
    ]

    legacy_anagrafica_id = models.IntegerField(unique=True, db_index=True)
    foto = models.ImageField(
        upload_to=_dipendente_foto_upload_to,
        storage=PrivateAnagraficaStorage(),
        blank=True,
        default="",
        verbose_name="Foto dipendente",
        help_text=(
            "Dato personale: salvata in ANAGRAFICA_PRIVATE_ROOT (fuori webroot). "
            "Servita solo dalla view protetta anagrafica:foto_dipendente."
        ),
    )

    data_nascita = models.DateField(null=True, blank=True)
    luogo_nascita = models.CharField(max_length=200, blank=True, default="")
    provincia_nascita = models.CharField(
        max_length=50, blank=True, default="",
        help_text="Provincia di nascita: accetta sia sigla (2 lettere) sia nome esteso.",
    )
    nazionalita = models.CharField(max_length=100, blank=True, default="", verbose_name="Nazionalità")
    genere = models.CharField(max_length=1, choices=GENERE_CHOICES, blank=True, default="")

    indirizzo_residenza = models.CharField(max_length=300, blank=True, default="")
    citta_residenza = models.CharField(max_length=100, blank=True, default="", verbose_name="Città residenza")
    provincia_residenza = models.CharField(max_length=5, blank=True, default="")
    nazione_residenza = models.CharField(max_length=100, blank=True, default="Italia")
    cap_residenza = models.CharField(max_length=10, blank=True, default="", verbose_name="CAP residenza")

    indirizzo_domicilio = models.CharField(max_length=300, blank=True, default="")
    citta_domicilio = models.CharField(max_length=100, blank=True, default="", verbose_name="Città domicilio")
    nazione_domicilio = models.CharField(max_length=100, blank=True, default="")
    cap_domicilio = models.CharField(max_length=10, blank=True, default="", verbose_name="CAP domicilio")

    codice_fiscale = models.CharField(max_length=16, blank=True, default="")
    titolo_studio = models.CharField(max_length=20, choices=TITOLO_CHOICES, blank=True, default="",
                                     verbose_name="Titolo di studio (livello)")
    titolo_studio_dettaglio = models.CharField(
        max_length=150, blank=True, default="", verbose_name="Titolo di studio (indirizzo)",
        help_text="Indirizzo o corso di studi, es. Perito meccanico, Liceo scientifico, Ingegneria meccanica.",
    )
    # Elenco unico dei titoli (10/12/2026): la voce scelta decide livello e indirizzo qui sopra,
    # che restano per report, elenchi e import. Un titolo per persona: il più alto.
    titolo_studio_voce = models.ForeignKey(
        "TitoloStudio", on_delete=models.PROTECT, null=True, blank=True, related_name="persone",
        verbose_name="Titolo di studio",
        help_text="Scegli dall'elenco unico dei titoli (Impostazioni › Titoli di studio). Il titolo più alto.",
    )

    email_privata = models.EmailField(blank=True, default="")
    telefono_privato = models.CharField(max_length=30, blank=True, default="")
    patente_auto = models.BooleanField(
        null=True, blank=True, default=None, verbose_name="Patente auto",
        help_text="Sì / No / vuoto = non indicato (conta tra i dati incompleti).",
    )
    figli_a_carico = models.BooleanField(
        default=False,
        verbose_name="Figli a carico",
        help_text="Indica se il dipendente ha figli a carico. La quantità è data dai figli registrati.",
    )

    # Dati sensibili — accesso limitato a ruolo HR
    nome_banca = models.CharField(max_length=200, blank=True, default="")
    iban = CampoCifrato(max_length=34, blank=True, default="", verbose_name="IBAN", riga_singola=True)
    intestatario_conto = models.CharField(max_length=200, blank=True, default="")
    categoria_protetta = models.BooleanField(default=False)
    categoria_disabili = models.BooleanField(default=False)
    percentuale_disabilita = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        verbose_name="Percentuale disabilità",
    )

    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="anagrafica_civile_aggiornate",
    )

    class Meta:
        verbose_name = "Anagrafica civile dipendente"
        verbose_name_plural = "Anagrafiche civili dipendenti"

    def __str__(self) -> str:
        return f"Anagrafica civile [{self.legacy_anagrafica_id}]"

    def save(self, *args, **kwargs):
        # Livello e indirizzo seguono la voce dell'elenco; senza voce, si collega quella con
        # livello e indirizzo uguali (solo abbinamento esatto: i dubbi restano da sistemare).
        if kwargs.get("update_fields") is None:
            try:
                from .services.titoli_studio_catalogo import allinea

                allinea(self)
            except Exception:  # pragma: no cover - tabella del catalogo non ancora migrata
                pass
        super().save(*args, **kwargs)

    @property
    def titolo_studio_completo(self) -> str:
        """Livello e indirizzo in una riga: «Diploma di scuola superiore (5 anni) · Perito meccanico»."""
        parti = [self.get_titolo_studio_display() if self.titolo_studio else "", self.titolo_studio_dettaglio]
        return " · ".join(p for p in parti if p)

    @property
    def iban_mascherato(self) -> str:
        """Restituisce IBAN con la parte centrale mascherata per il display."""
        v = self.iban.replace(" ", "")
        if len(v) < 8:
            return v
        return f"{v[:4]} **** **** **** {v[-4:]}"

    @property
    def numero_figli(self) -> int:
        """Quantità di figli a carico, derivata dai record registrati."""
        return self.figli.count()


class TitoloStudio(models.Model):
    """Voce dell'elenco unico dei titoli di studio: livello + indirizzo, senza doppioni.

    Si sceglie per ogni persona (``DipendenteAnagraficaCivile.titolo_studio_voce``); i testi
    liberi del passato si abbinano da Impostazioni › Titoli di studio (prova a secco, solo
    abbinamenti esatti, i dubbi in una lista da sistemare a mano).
    """
    livello = models.CharField(max_length=20, choices=DipendenteAnagraficaCivile.TITOLO_CHOICES)
    indirizzo = models.CharField(
        max_length=150, blank=True, default="",
        help_text="Vuoto = indirizzo non indicato (es. «Licenza media»).",
    )
    sinonimi = models.TextField(
        blank=True, default="",
        help_text="Altri modi di scriverlo, uno per riga: servono solo ad abbinare i testi del passato.",
    )
    attivo = models.BooleanField(default=True)
    creato_il = models.DateTimeField(auto_now_add=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Titolo di studio (elenco)"
        verbose_name_plural = "Titoli di studio (elenco)"
        constraints = [models.UniqueConstraint(fields=["livello", "indirizzo"], name="anag_titolostudio_unico")]

    def __str__(self) -> str:
        livello = self.get_livello_display()
        return f"{self.indirizzo} — {livello}" if self.indirizzo else f"{livello} (indirizzo non indicato)"


class TitoliStudioFoto(models.Model):
    """Foto dei titoli prima di un abbinamento in blocco: si ripristina con un clic."""
    creata_il = models.DateTimeField(auto_now_add=True)
    creata_da = models.CharField(max_length=150, blank=True, default="")
    descrizione = models.CharField(max_length=255, blank=True, default="")
    # [{"id": civile_id, "voce": voce_id|None, "livello": "...", "dettaglio": "..."}]
    righe = models.JSONField(default=list)
    ripristinata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creata_il", "-id"]


def _calcola_eta(data_nascita: date | None, riferimento: date | None = None) -> int | None:
    """Calcola l'età in anni compiuti alla data di riferimento (default: oggi)."""
    if not data_nascita:
        return None
    rif = riferimento or timezone.localdate()
    eta = rif.year - data_nascita.year - (
        (rif.month, rif.day) < (data_nascita.month, data_nascita.day)
    )
    return max(eta, 0)


class FiglioACarico(models.Model):
    """Figlio a carico di un dipendente. L'età è derivata dalla data di nascita."""

    anagrafica = models.ForeignKey(
        DipendenteAnagraficaCivile,
        on_delete=models.CASCADE,
        related_name="figli",
        verbose_name="Anagrafica civile",
    )
    nome = models.CharField(max_length=120, blank=True, default="", verbose_name="Nome")
    data_nascita = models.DateField(verbose_name="Data di nascita")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Figlio a carico"
        verbose_name_plural = "Figli a carico"
        ordering = ["data_nascita"]

    def __str__(self) -> str:
        return self.nome or f"Figlio nato il {self.data_nascita:%d-%m-%Y}"

    @property
    def eta(self) -> int | None:
        """Età del figlio in anni compiuti."""
        return _calcola_eta(self.data_nascita)


# ---------------------------------------------------------------------------
# Anagrafica aziendale dipendente (dati contrattuali/organizzativi)
# ---------------------------------------------------------------------------

class DipendenteAnagraficaAziendale(models.Model):
    CONTRATTO_INDETERMINATO = "INDETERMINATO"
    CONTRATTO_DETERMINATO = "DETERMINATO"
    CONTRATTO_APPRENDISTATO = "APPRENDISTATO"
    CONTRATTO_SOMMINISTRAZIONE = "SOMMINISTRAZIONE"
    CONTRATTO_COLLABORAZIONE = "COLLABORAZIONE"
    CONTRATTO_STAGE = "STAGE"
    CONTRATTO_ALTRO = "ALTRO"
    CONTRATTO_CHOICES = [
        (CONTRATTO_INDETERMINATO, "Tempo indeterminato"),
        (CONTRATTO_DETERMINATO, "Tempo determinato"),
        (CONTRATTO_APPRENDISTATO, "Apprendistato"),
        (CONTRATTO_SOMMINISTRAZIONE, "Somministrazione"),
        (CONTRATTO_COLLABORAZIONE, "Collaborazione"),
        (CONTRATTO_STAGE, "Stage / Tirocinio"),
        (CONTRATTO_ALTRO, "Altro"),
    ]

    TAGLIA_XS = "XS"
    TAGLIA_S = "S"
    TAGLIA_M = "M"
    TAGLIA_L = "L"
    TAGLIA_XL = "XL"
    TAGLIA_XXL = "XXL"
    TAGLIA_XXXL = "XXXL"
    TAGLIA_MAGLIA_CHOICES = [
        (TAGLIA_XS, "XS"),
        (TAGLIA_S, "S"),
        (TAGLIA_M, "M"),
        (TAGLIA_L, "L"),
        (TAGLIA_XL, "XL"),
        (TAGLIA_XXL, "XXL"),
        (TAGLIA_XXXL, "XXXL"),
    ]

    legacy_anagrafica_id = models.IntegerField(unique=True, db_index=True)

    badge = models.CharField(max_length=30, blank=True, default="", db_index=True, verbose_name="Badge")

    area = models.CharField(max_length=100, blank=True, default="", verbose_name="Reparto")
    area_aziendale = models.ForeignKey(
        AreaAziendale,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="dipendenti_assegnati",
        verbose_name="Area aziendale",
    )
    caporeparto_legacy_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Caporeparto",
        help_text="ID legacy del caporeparto, compilato automaticamente dal reparto assegnato.",
    )
    # Caso particolare: la persona risponde a qualcuno che reparto, area e
    # organigramma non indicherebbero (distacco, interim, ...). Vince su tutto
    # nella regola di services.capo_team; si gestisce da «Coerenza capi».
    capo_eccezione_legacy_id = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Capo (eccezione)",
        help_text="ID legacy del capo indicato a mano per questa persona: vince su area, reparto e organigramma.",
    )
    capo_eccezione_motivo = models.CharField(
        max_length=200, blank=True, default="", verbose_name="Motivo dell'eccezione",
    )
    ruolo_aziendale = models.CharField(max_length=200, blank=True, default="", verbose_name="Ruolo aziendale")
    # Persone da tenere in anagrafica (CEO, RSPP esterno, consulenti...) ma da non
    # contare nell'organico: KPI persone in forza, turnover, organico per reparto,
    # indici infortuni. Restano in elenchi, scadenze, formazione e visite.
    escluso_dai_conteggi = models.BooleanField(
        default=False,
        verbose_name="Escludi dai conteggi dell'organico",
        help_text="La persona resta in anagrafica ma non entra in persone in forza, turnover e indici.",
    )
    motivo_esclusione_conteggi = models.CharField(
        max_length=120, blank=True, default="", verbose_name="Motivo dell'esclusione",
        help_text="Es. amministratore, RSPP esterno, consulente.",
    )
    # La persona ha chiesto di non ricevere mail dal portale: ``core.mail_esclusioni``
    # le ferma all'invio, da qualunque modulo. Campanella e notifiche nel portale
    # restano; ogni mail fermata resta in «Mail inviate» con esito «Non inviata».
    no_mail_portale = models.BooleanField(
        default=False,
        verbose_name="Non inviare mail del portale",
        help_text="Nessuna mail del portale parte verso gli indirizzi della persona. Le notifiche nel portale restano.",
    )
    motivo_no_mail = models.CharField(
        max_length=120, blank=True, default="", verbose_name="Motivo",
        help_text="Es. richiesta della persona del 10-12-2026.",
    )

    taglia_scarpe = models.CharField(max_length=10, blank=True, default="")
    taglia_pantalone = models.CharField(max_length=20, blank=True, default="")
    taglia_maglia = models.CharField(max_length=10, choices=TAGLIA_MAGLIA_CHOICES, blank=True, default="")

    consenso_privacy = models.BooleanField(default=False)
    data_consenso_privacy = models.DateField(null=True, blank=True)

    data_prima_assunzione = models.DateField(null=True, blank=True)
    data_assunzione_ultima = models.DateField(
        null=True, blank=True,
        verbose_name="Data assunzione corrente",
        help_text="Inizio del rapporto di lavoro corrente (se diversa dalla prima assunzione)",
    )
    data_cessazione = models.DateField(
        null=True, blank=True,
        verbose_name="Data cessazione",
        help_text="Data di fine rapporto. Se valorizzata, il dipendente è considerato cessato.",
    )
    utente_id_pre_offboarding = models.IntegerField(
        null=True,
        blank=True,
        db_index=True,
        verbose_name="Account portale pre-offboarding",
        help_text="ID legacy dell'account portale da ricollegare se il dipendente viene rimesso in forza.",
    )
    prova_data_inizio = models.DateField(null=True, blank=True, verbose_name="Inizio periodo di prova")
    prova_data_fine = models.DateField(null=True, blank=True, verbose_name="Fine periodo di prova")
    tipologia_contratto = models.CharField(
        max_length=20, choices=CONTRATTO_CHOICES, blank=True, default=""
    )
    livello_inquadramento = models.CharField(max_length=50, blank=True, default="")

    email_aziendale = models.EmailField(blank=True, default="")
    telefono_aziendale = models.CharField(max_length=30, blank=True, default="")

    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="anagrafica_aziendale_aggiornate",
    )

    class Meta:
        verbose_name = "Anagrafica aziendale dipendente"
        verbose_name_plural = "Anagrafiche aziendali dipendenti"

    def __str__(self) -> str:
        return f"Anagrafica aziendale [{self.legacy_anagrafica_id}]"


class OffboardingPratica(models.Model):
    """Pratica operativa di uscita dipendente.

    La pratica raccoglie i task di restituzione/chiusura prima della cessazione
    effettiva del rapporto nel record aziendale e legacy.
    """
    STATO_IN_CORSO = "IN_CORSO"
    STATO_CHIUSA = "CHIUSA"
    STATO_CHIUSA_CON_ECCEZIONI = "CHIUSA_CON_ECCEZIONI"
    STATO_ANNULLATA = "ANNULLATA"
    STATO_CHOICES = [
        (STATO_IN_CORSO, "In corso"),
        (STATO_CHIUSA, "Chiusa"),
        (STATO_CHIUSA_CON_ECCEZIONI, "Chiusa con eccezioni"),
        (STATO_ANNULLATA, "Annullata"),
    ]
    STATI_APERTI = (STATO_IN_CORSO,)

    MOTIVO_LICENZIAMENTO = "licenziamento"
    MOTIVO_DIMISSIONI = "dimissioni"
    MOTIVO_FINE_CONTRATTO = "fine_contratto"
    MOTIVO_PENSIONAMENTO = "pensionamento"
    MOTIVO_ALTRO = "altro"
    MOTIVO_CHOICES = [
        (MOTIVO_LICENZIAMENTO, "Licenziamento"),
        (MOTIVO_DIMISSIONI, "Dimissioni"),
        (MOTIVO_FINE_CONTRATTO, "Fine contratto"),
        (MOTIVO_PENSIONAMENTO, "Pensionamento"),
        (MOTIVO_ALTRO, "Altro"),
    ]

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    dipendente_nome = models.CharField(max_length=250, blank=True, default="")
    reparto = models.CharField(max_length=200, blank=True, default="")
    mansione = models.CharField(max_length=200, blank=True, default="")
    motivo = models.CharField(max_length=30, choices=MOTIVO_CHOICES, default=MOTIVO_LICENZIAMENTO)
    data_cessazione_prevista = models.DateField()
    ultimo_giorno_operativo = models.DateField(null=True, blank=True)
    note_hr = models.TextField(blank=True, default="")
    stato = models.CharField(max_length=30, choices=STATO_CHOICES, default=STATO_IN_CORSO, db_index=True)
    utente_id_pre_offboarding = models.IntegerField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="offboarding_pratiche_create",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="offboarding_pratiche_aggiornate",
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="offboarding_pratiche_chiuse",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "stato", "-created_at"]),
        ]
        verbose_name = "Pratica offboarding"
        verbose_name_plural = "Pratiche offboarding"

    def __str__(self) -> str:
        nome = self.dipendente_nome or f"#{self.legacy_anagrafica_id}"
        return f"Offboarding {nome} - {self.get_stato_display()}"

    @property
    def is_aperta(self) -> bool:
        return self.stato in self.STATI_APERTI


class OffboardingTask(models.Model):
    CATEGORIA_HR = "HR"
    CATEGORIA_IT = "IT"
    CATEGORIA_RESPONSABILE = "RESPONSABILE"
    CATEGORIA_DPI = "DPI"
    CATEGORIA_AMMINISTRAZIONE = "AMMINISTRAZIONE"
    CATEGORIA_ALTRO = "ALTRO"
    CATEGORIA_CHOICES = [
        (CATEGORIA_HR, "HR"),
        (CATEGORIA_IT, "IT / Sistemi informatici"),
        (CATEGORIA_RESPONSABILE, "Responsabile reparto"),
        (CATEGORIA_DPI, "DPI / Sicurezza"),
        (CATEGORIA_AMMINISTRAZIONE, "Amministrazione"),
        (CATEGORIA_ALTRO, "Altro"),
    ]

    STATO_DA_FARE = "DA_FARE"
    STATO_COMPLETATO = "COMPLETATO"
    STATO_ECCEZIONE = "ECCEZIONE"
    STATO_CHOICES = [
        (STATO_DA_FARE, "Da fare"),
        (STATO_COMPLETATO, "Completato"),
        (STATO_ECCEZIONE, "Eccezione"),
    ]

    pratica = models.ForeignKey(OffboardingPratica, on_delete=models.CASCADE, related_name="tasks")
    codice = models.CharField(max_length=60)
    categoria = models.CharField(max_length=30, choices=CATEGORIA_CHOICES, default=CATEGORIA_HR, db_index=True)
    titolo = models.CharField(max_length=200)
    descrizione = models.TextField(blank=True, default="")
    stato = models.CharField(max_length=20, choices=STATO_CHOICES, default=STATO_DA_FARE, db_index=True)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="offboarding_task_completati",
    )

    class Meta:
        ordering = ["categoria", "id"]
        unique_together = [("pratica", "codice")]
        indexes = [
            models.Index(fields=["pratica", "stato"]),
            models.Index(fields=["categoria", "stato"]),
        ]
        verbose_name = "Task offboarding"
        verbose_name_plural = "Task offboarding"

    def __str__(self) -> str:
        return f"{self.titolo} ({self.get_stato_display()})"


class OnboardingPratica(models.Model):
    """Pratica operativa di inserimento dipendente (onboarding).

    Speculare a ``OffboardingPratica``: raccoglie la checklist di attivazione
    (account, badge, DPI da mansionario, corsi obbligatori, visita preassuntiva)
    generata da ``services.onboarding``. A differenza dell'offboarding la
    chiusura NON ha effetti sul record legacy/aziendale: serve solo a tracciare
    il completamento della presa in carico del nuovo assunto.
    """
    STATO_IN_CORSO = "IN_CORSO"
    STATO_CHIUSA = "CHIUSA"
    STATO_CHIUSA_CON_ECCEZIONI = "CHIUSA_CON_ECCEZIONI"
    STATO_ANNULLATA = "ANNULLATA"
    STATO_CHOICES = [
        (STATO_IN_CORSO, "In corso"),
        (STATO_CHIUSA, "Chiusa"),
        (STATO_CHIUSA_CON_ECCEZIONI, "Chiusa con eccezioni"),
        (STATO_ANNULLATA, "Annullata"),
    ]
    STATI_APERTI = (STATO_IN_CORSO,)

    # Vuoto nel pre-ingresso: la pratica nasce all'offerta accettata, prima che
    # il dipendente esista in anagrafica; si collega all'assunzione.
    legacy_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    dipendente_nome = models.CharField(max_length=250, blank=True, default="")
    reparto = models.CharField(max_length=200, blank=True, default="")
    mansione = models.CharField(max_length=200, blank=True, default="")
    data_assunzione = models.DateField(null=True, blank=True, verbose_name="Data di ingresso")
    fine_prova = models.DateField(null=True, blank=True, verbose_name="Fine periodo di prova")
    note_hr = models.TextField(blank=True, default="")
    stato = models.CharField(max_length=30, choices=STATO_CHOICES, default=STATO_IN_CORSO, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarding_pratiche_create",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarding_pratiche_aggiornate",
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarding_pratiche_chiuse",
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "stato", "-created_at"]),
        ]
        verbose_name = "Pratica onboarding"
        verbose_name_plural = "Pratiche onboarding"

    def __str__(self) -> str:
        nome = self.dipendente_nome or f"#{self.legacy_anagrafica_id}"
        return f"Onboarding {nome} - {self.get_stato_display()}"

    @property
    def is_aperta(self) -> bool:
        return self.stato in self.STATI_APERTI

    @property
    def in_pre_ingresso(self) -> bool:
        """Pratica aperta da un'offerta accettata, dipendente non ancora in anagrafica."""
        return not self.legacy_anagrafica_id


class OnboardingTask(models.Model):
    # Fasi del percorso di inserimento, nell'ordine; la scadenza di ogni voce
    # si calcola dalla data di ingresso (``services.onboarding.FASI``).
    FASE_PRE = "PRE"
    FASE_GIORNO1 = "GIORNO1"
    FASE_SETTIMANA1 = "SETTIMANA1"
    FASE_60GG = "60GG"
    FASE_PROVA = "PROVA"
    FASE_CHOICES = [
        (FASE_PRE, "Prima dell'ingresso"),
        (FASE_GIORNO1, "Primo giorno"),
        (FASE_SETTIMANA1, "Prima settimana"),
        (FASE_60GG, "Primi 60 giorni"),
        (FASE_PROVA, "Fine periodo di prova"),
    ]

    # Voci che il portale sa verificare da solo (stesse del piano cambio mansione)
    # più l'account; MANUALE si chiude solo a mano.
    TIPO_MANUALE = "MANUALE"
    TIPO_VISITA = "VISITA"
    TIPO_FORMAZIONE = "FORMAZIONE"
    TIPO_DPI = "DPI"
    TIPO_SDS = "SDS"
    TIPO_ACCOUNT = "ACCOUNT"
    @property
    def automatica(self) -> bool:
        """Il portale la chiude da solo quando il dato c'è."""
        from .services.onboarding import VOCI_STRUTTURA

        return self.tipo != self.TIPO_MANUALE or self.codice in VOCI_STRUTTURA

    TIPO_CHOICES = [
        (TIPO_MANUALE, "Manuale"),
        (TIPO_VISITA, "Visita medica"),
        (TIPO_FORMAZIONE, "Formazione"),
        (TIPO_DPI, "DPI"),
        (TIPO_SDS, "Schede di sicurezza"),
        (TIPO_ACCOUNT, "Account portale"),
    ]

    CATEGORIA_HR = "HR"
    CATEGORIA_IT = "IT"
    CATEGORIA_RESPONSABILE = "RESPONSABILE"
    CATEGORIA_DPI = "DPI"
    CATEGORIA_AMMINISTRAZIONE = "AMMINISTRAZIONE"
    CATEGORIA_ALTRO = "ALTRO"
    CATEGORIA_CHOICES = [
        (CATEGORIA_HR, "HR"),
        (CATEGORIA_IT, "IT / Sistemi informatici"),
        (CATEGORIA_RESPONSABILE, "Responsabile reparto"),
        (CATEGORIA_DPI, "DPI / Sicurezza"),
        (CATEGORIA_AMMINISTRAZIONE, "Amministrazione"),
        (CATEGORIA_ALTRO, "Altro"),
    ]

    STATO_DA_FARE = "DA_FARE"
    STATO_COMPLETATO = "COMPLETATO"
    STATO_ECCEZIONE = "ECCEZIONE"
    STATO_CHOICES = [
        (STATO_DA_FARE, "Da fare"),
        (STATO_COMPLETATO, "Completato"),
        (STATO_ECCEZIONE, "Eccezione"),
    ]

    pratica = models.ForeignKey(OnboardingPratica, on_delete=models.CASCADE, related_name="tasks")
    codice = models.CharField(max_length=60)
    categoria = models.CharField(max_length=30, choices=CATEGORIA_CHOICES, default=CATEGORIA_HR, db_index=True)
    titolo = models.CharField(max_length=200)
    descrizione = models.TextField(blank=True, default="")
    stato = models.CharField(max_length=20, choices=STATO_CHOICES, default=STATO_DA_FARE, db_index=True)
    note = models.TextField(blank=True, default="")
    fase = models.CharField(max_length=12, choices=FASE_CHOICES, default=FASE_PRE, db_index=True)
    ordine = models.PositiveSmallIntegerField(default=100)
    scadenza = models.DateField(null=True, blank=True, db_index=True)
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES, default=TIPO_MANUALE)
    riferimento_id = models.IntegerField(null=True, blank=True)
    chiusura_automatica = models.BooleanField(default=False)
    chiusura_nota = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="onboarding_task_completati",
    )

    @property
    def is_aperto(self) -> bool:
        return self.stato == self.STATO_DA_FARE

    @property
    def in_ritardo(self) -> bool:
        from django.utils import timezone
        return self.is_aperto and self.scadenza is not None and self.scadenza < timezone.localdate()

    class Meta:
        ordering = ["ordine", "id"]
        unique_together = [("pratica", "codice")]
        indexes = [
            models.Index(fields=["pratica", "stato"]),
            models.Index(fields=["categoria", "stato"]),
        ]
        verbose_name = "Task onboarding"
        verbose_name_plural = "Task onboarding"

    def __str__(self) -> str:
        return f"{self.titolo} ({self.get_stato_display()})"


class OnboardingOffboardingCampo(models.Model):
    """Associazione configurabile tra campi del form nuovo dipendente e workflow."""

    FASE_ONBOARDING = "ONBOARDING"
    FASE_OFFBOARDING = "OFFBOARDING"
    FASE_CHOICES = [
        (FASE_ONBOARDING, "Onboarding"),
        (FASE_OFFBOARDING, "Offboarding"),
    ]

    CATEGORIA_HR = "HR"
    CATEGORIA_IT = "IT"
    CATEGORIA_RESPONSABILE = "RESPONSABILE"
    CATEGORIA_DPI = "DPI"
    CATEGORIA_AMMINISTRAZIONE = "AMMINISTRAZIONE"
    CATEGORIA_ALTRO = "ALTRO"
    CATEGORIA_CHOICES = [
        (CATEGORIA_HR, "HR"),
        (CATEGORIA_IT, "IT / Sistemi informatici"),
        (CATEGORIA_RESPONSABILE, "Responsabile reparto"),
        (CATEGORIA_DPI, "DPI / Sicurezza"),
        (CATEGORIA_AMMINISTRAZIONE, "Amministrazione"),
        (CATEGORIA_ALTRO, "Altro"),
    ]

    fase = models.CharField(max_length=20, choices=FASE_CHOICES, db_index=True)
    campo_key = models.CharField(max_length=120)
    campo_label = models.CharField(max_length=160)
    sezione = models.CharField(max_length=120, blank=True, default="")
    categoria = models.CharField(max_length=30, choices=CATEGORIA_CHOICES, default=CATEGORIA_HR, db_index=True)
    obbligatorio = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    ordine = models.PositiveIntegerField(default=50)
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="anagrafica_workflow_campi_aggiornati",
    )

    class Meta:
        ordering = ["fase", "ordine", "campo_label"]
        unique_together = [("fase", "campo_key")]
        indexes = [
            models.Index(fields=["fase", "is_active", "ordine"]),
        ]
        verbose_name = "Campo onboarding/offboarding"
        verbose_name_plural = "Campi onboarding/offboarding"

    def __str__(self) -> str:
        return f"{self.get_fase_display()} - {self.campo_label}"


# ---------------------------------------------------------------------------
# Voci retributive — importazione mensile da studio paghe (CSV)
# ---------------------------------------------------------------------------

def _classify_pay_item(key: str) -> str:
    """Classifica una voce retributiva nelle tre macro-sezioni."""
    k = key.strip().lower()
    FISSI = (
        "retribuzione base", "scatti di anzianit", "terzo elemento",
        "cottimo", "premio professionale", "superminimo individuale",
        "scatti congelati", "acconto scatti futuri", "acconto futuri aumenti",
        "ad personam", "premio categoria",
    )
    VARIABILI = (
        "premio produzione operai", "premio produzione impiegati",
        "premio di anzianita", "indennita' di funzione", "indennita di funzione",
        "trasferta italia",
    )
    TOTALI = ("retribuzione di fatto", "totale elementi variabili", "rml", "ral")
    for prefix in FISSI:
        if k.startswith(prefix):
            return "fisso"
    for prefix in VARIABILI:
        if k.startswith(prefix):
            return "variabile"
    for prefix in TOTALI:
        if k == prefix:
            return "totale"
    return "altro"


class ImportazioneRetributiva(models.Model):
    """Traccia ogni importazione mensile CSV dallo studio paghe."""
    ORIGINE_CSV = "CSV"
    ORIGINE_MANUALE = "MANUALE"
    ORIGINE_CHOICES = [
        (ORIGINE_CSV, "Import CSV studio paghe"),
        (ORIGINE_MANUALE, "Inserimento manuale HR"),
    ]

    data_importazione = models.DateTimeField(auto_now_add=True)
    data_competenza = models.DateField(
        help_text="Primo giorno del mese di competenza (es. 2026-04-01)"
    )
    origine = models.CharField(
        max_length=10, choices=ORIGINE_CHOICES, default=ORIGINE_CSV, db_index=True
    )
    importato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="importazioni_retributive",
    )
    file_nome = models.CharField(max_length=255, blank=True, default="")
    righe_totali = models.IntegerField(default=0)
    righe_ok = models.IntegerField(default=0)
    righe_errore = models.IntegerField(default=0)
    note = models.TextField(blank=True, default="")
    scarti = models.JSONField(blank=True, default=list, help_text="Righe scartate: [{riga, chiave, motivo}]")

    class Meta:
        ordering = ["-data_competenza", "-data_importazione"]
        verbose_name = "Importazione retributiva"
        verbose_name_plural = "Importazioni retributive"

    def __str__(self) -> str:
        mese = self.data_competenza.strftime("%B %Y") if self.data_competenza else "?"
        return f"Importazione {mese} ({self.righe_ok} voci)"


class VoceRetributiva(models.Model):
    """Singola voce retributiva di un dipendente per un periodo di competenza."""
    CAT_FISSO = "fisso"
    CAT_VARIABILE = "variabile"
    CAT_TOTALE = "totale"
    CAT_ALTRO = "altro"

    CATEGORIA_CHOICES = [
        (CAT_FISSO, "Elementi Fissi"),
        (CAT_VARIABILE, "Elementi Variabili"),
        (CAT_TOTALE, "Totali Elementi"),
        (CAT_ALTRO, "Altro"),
    ]

    importazione = models.ForeignKey(
        ImportazioneRetributiva, on_delete=models.CASCADE, related_name="voci"
    )
    tax_code = models.CharField(max_length=16, db_index=True)
    legacy_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    data_competenza = models.DateField()
    pay_item = models.CharField(max_length=150)
    pay_item_key = models.CharField(max_length=150, db_index=True)
    categoria = models.CharField(max_length=20, choices=CATEGORIA_CHOICES, default=CAT_ALTRO)
    importo = models.DecimalField(max_digits=12, decimal_places=2)
    is_changed = models.BooleanField(default=False)
    importo_precedente = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    manuale = models.BooleanField(
        default=False,
        db_index=True,
        help_text="True se voce inserita manualmente da utente HR (override delle voci CSV con stesso pay_item_key)",
    )
    note = models.CharField(max_length=300, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="voci_retributive_modificate",
    )

    class Meta:
        ordering = ["-data_competenza", "tax_code", "categoria", "pay_item_key"]
        indexes = [
            models.Index(fields=["tax_code", "pay_item_key", "-data_competenza"]),
            models.Index(fields=["legacy_anagrafica_id", "-data_competenza"]),
        ]
        verbose_name = "Voce retributiva"
        verbose_name_plural = "Voci retributive"

    def __str__(self) -> str:
        return f"{self.tax_code} — {self.pay_item} ({self.data_competenza})"


class CostoOrarioMensile(models.Model):
    """Costo orario di un dipendente per mese (ottobre 2026).

    RML del mese (voce retributiva «RML», la correzione manuale vince) diviso i
    giorni e le ore del mese convenzionale (26 e 6,66, nelle Impostazioni). Si
    ricalcola a ogni import dei cedolini: ``services.costo_orario``. Dato
    retributivo: lo vede solo chi ha il permesso HR riservato.
    """

    tax_code = models.CharField(max_length=16, db_index=True)
    legacy_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    mese = models.DateField(help_text="Primo giorno del mese di competenza")
    rml = models.DecimalField(max_digits=12, decimal_places=2)
    divisore_giorni = models.DecimalField(max_digits=6, decimal_places=2)
    divisore_ore = models.DecimalField(max_digits=6, decimal_places=2)
    costo_orario = models.DecimalField(max_digits=10, decimal_places=4)
    rml_manuale = models.BooleanField(default=False)
    calcolato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-mese", "tax_code"]
        constraints = [
            models.UniqueConstraint(fields=["tax_code", "mese"], name="anag_costo_orario_cf_mese"),
        ]
        indexes = [models.Index(fields=["legacy_anagrafica_id", "-mese"])]
        verbose_name = "Costo orario mensile"
        verbose_name_plural = "Costi orari mensili"

    def __str__(self) -> str:
        return f"{self.tax_code} {self.mese:%m/%Y} = {self.costo_orario}"


# ---------------------------------------------------------------------------
# Permessi accesso dati HR riservati (singleton)
# ---------------------------------------------------------------------------

class AnagraficaHRPermission(models.Model):
    """Singleton: chi può vedere i dati HR riservati (IBAN, codice fiscale, disabilità)."""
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
    utente_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Lista UtenteLegacy.id sempre abilitati (concessione additiva a admin/ruoli)",
    )

    class Meta:
        verbose_name = "Permessi dati HR riservati"
        verbose_name_plural = "Permessi dati HR riservati"

    def __str__(self) -> str:
        return f"Permessi HR ({self.get_accesso_display()})"

    @classmethod
    def get_instance(cls) -> "AnagraficaHRPermission":
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"accesso": cls.ACCESSO_ADMIN})
        return obj


# ---------------------------------------------------------------------------
# Storico contrattuale — evoluzione contratto, livello e qualifica professionale
# ---------------------------------------------------------------------------

class TipologiaContratto(models.Model):
    """Catalogo tipologie di contratto — sostituisce CONTRATTO_CHOICES hardcoded."""
    codice = models.CharField(max_length=20, unique=True)
    nome = models.CharField(max_length=100)
    ordine = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["ordine", "codice"]
        verbose_name = "Tipologia contratto"
        verbose_name_plural = "Tipologie contratto"

    def __str__(self) -> str:
        return self.nome


class LivelloContrattuale(models.Model):
    """Catalogo livelli contrattuali (A1, B3 … DIR) con descrizione testuale."""
    codice = models.CharField(max_length=10, unique=True)
    descrizione = models.CharField(max_length=200, blank=True, default="")
    ordine = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["ordine", "codice"]
        verbose_name = "Livello contrattuale"
        verbose_name_plural = "Livelli contrattuali"

    def __str__(self) -> str:
        return f"{self.codice} — {self.descrizione}" if self.descrizione else self.codice


class DipendenteCambiamentoOrganizzativo(models.Model):
    """Storico cambiamenti organizzativi interni (mansione, reparto, area
    aziendale, ruolo aziendale) come **periodi di assegnazione**.

    Ogni riga rappresenta l'intervallo in cui ``valore_nuovo`` è stato in
    vigore per quel ``tipo``: inizia il ``data_effetto`` e finisce il
    ``data_fine`` (``NULL`` = assegnazione ancora in corso). Quando viene
    registrato un nuovo cambiamento dello stesso tipo, il periodo aperto
    precedente viene chiuso al giorno prima della nuova decorrenza — vedi
    ``chiudi_periodo_aperto``.

    Generato automaticamente dagli hook delle view di modifica. Lo storico
    contrattuale CCNL (tipologia contratto, livello, qualifica) vive invece in
    StoricoContratto.
    """
    TIPO_MANSIONE = "MANSIONE"
    TIPO_REPARTO = "REPARTO"
    TIPO_AREA = "AREA"
    TIPO_AREA_AZIENDALE = "AREA_AZIENDALE"
    TIPO_RUOLO_AZIENDALE = "RUOLO_AZIENDALE"
    TIPO_MATRICOLA = "MATRICOLA"

    TIPO_CHOICES = [
        (TIPO_MANSIONE, "Mansione"),
        (TIPO_REPARTO, "Reparto (legacy)"),
        (TIPO_AREA, "Reparto"),
        (TIPO_AREA_AZIENDALE, "Area aziendale"),
        (TIPO_RUOLO_AZIENDALE, "Ruolo aziendale"),
        (TIPO_MATRICOLA, "Matricola"),
    ]

    TIPO_COLORI = {
        TIPO_MANSIONE: "#1d4ed8",
        TIPO_REPARTO: "#0891b2",
        TIPO_AREA: "#7c3aed",
        TIPO_AREA_AZIENDALE: "#0d9488",
        TIPO_RUOLO_AZIENDALE: "#db2777",
        TIPO_MATRICOLA: "#ea580c",
    }

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    tipo = models.CharField(max_length=30, choices=TIPO_CHOICES, db_index=True)
    valore_precedente = models.CharField(max_length=300, blank=True, default="")
    valore_nuovo = models.CharField(max_length=300, blank=True, default="")
    data_effetto = models.DateField(
        verbose_name="Data inizio",
        help_text="Data da cui vale il nuovo valore (default: oggi)",
    )
    data_fine = models.DateField(
        null=True, blank=True,
        verbose_name="Data fine",
        help_text="Ultimo giorno in cui il valore è stato in vigore. Vuoto = assegnazione in corso.",
    )
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="cambiamenti_organizzativi_registrati",
    )

    class Meta:
        ordering = ["-data_effetto", "-created_at"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "tipo", "-data_effetto"]),
        ]
        verbose_name = "Cambiamento organizzativo"
        verbose_name_plural = "Storico cambiamenti organizzativi"

    def __str__(self) -> str:
        prev = self.valore_precedente or "(vuoto)"
        new = self.valore_nuovo or "(vuoto)"
        return f"[{self.legacy_anagrafica_id}] {self.get_tipo_display()}: {prev} → {new}"

    @property
    def colore(self) -> str:
        return self.TIPO_COLORI.get(self.tipo, "#64748b")

    @property
    def is_programmato(self) -> bool:
        """True se la decorrenza è nel futuro: il valore non è ancora in vigore."""
        from django.utils import timezone as _tz
        return self.data_effetto > _tz.localdate()

    @property
    def is_in_corso(self) -> bool:
        """True se il periodo è aperto **ed è già decorso**.

        Un periodo con decorrenza futura non è "in corso": è programmato, e va
        distinto in UI perché il valore vecchio è ancora quello valido oggi.
        """
        from django.utils import timezone as _tz
        return self.data_fine is None and self.data_effetto <= _tz.localdate()

    @classmethod
    def chiudi_periodo_aperto(cls, legacy_anagrafica_id: int, tipo: str, data_inizio_nuovo):
        """Chiude il periodo aperto di quel tipo al giorno prima della nuova decorrenza.

        Se la nuova decorrenza è anteriore (o uguale) all'inizio del periodo aperto —
        registrazione retroattiva fuori ordine — il periodo viene chiuso alla propria
        data di inizio, così da non generare intervalli con fine < inizio.
        Restituisce il numero di righe chiuse (0 o 1).
        """
        import datetime as _dt

        aperto = (
            cls.objects
            .filter(legacy_anagrafica_id=legacy_anagrafica_id, tipo=tipo, data_fine__isnull=True)
            .order_by("-data_effetto", "-created_at")
            .first()
        )
        if aperto is None:
            return 0
        data_fine = data_inizio_nuovo - _dt.timedelta(days=1)
        if data_fine < aperto.data_effetto:
            data_fine = aperto.data_effetto
        aperto.data_fine = data_fine
        aperto.save(update_fields=["data_fine"])
        return 1


class DipendenteAssegnazione(models.Model):
    """Spostamento organizzativo del dipendente come **unità**: reparto, area
    aziendale, mansione e ruolo aziendale valgono insieme per lo stesso periodo.

    Nasce dal fatto che uno spostamento reale è un atto solo ("passa ai TORNI
    come tornitore, capoturno"): tenerne traccia come quattro cambi di campo
    scollegati perde il nesso. ``DipendenteCambiamentoOrganizzativo`` resta il
    log per-campo (audit trail, scritto al momento dell'attivazione); questo è
    l'oggetto HR con cui si lavora.

    **Attivazione differita.** Un'assegnazione con ``data_inizio`` futura è
    *programmata*: i campi vivi del dipendente (reparto/mansione legacy, area e
    ruolo su ``DipendenteAnagraficaAziendale``) NON vengono toccati finché non
    arriva la data. Li scrive ``services.assegnazioni.attiva_assegnazione``,
    chiamata subito se la decorrenza è già passata, altrimenti dal task
    ``run_attiva_assegnazioni_programmate``. ``attivata_il`` è la prova che il
    passaggio è avvenuto.
    """
    STATO_PROGRAMMATA = "PROGRAMMATA"
    STATO_IN_CORSO = "IN_CORSO"
    STATO_CONCLUSA = "CONCLUSA"

    STATO_LABEL = {
        STATO_PROGRAMMATA: "Programmata",
        STATO_IN_CORSO: "In corso",
        STATO_CONCLUSA: "Conclusa",
    }
    STATO_COLORI = {
        STATO_PROGRAMMATA: "#b45309",
        STATO_IN_CORSO: "#15803d",
        STATO_CONCLUSA: "#64748b",
    }

    # Esiti della verifica di idoneità, allineati a services.conformita.
    IDONEITA_OK = "ok"
    IDONEITA_WARN = "warn"
    IDONEITA_KO = "ko"
    IDONEITA_NA = "na"

    IDONEITA_LABEL = {
        IDONEITA_OK: "Abilitato",
        IDONEITA_WARN: "Abilitazione parziale",
        IDONEITA_KO: "Non abilitato",
        IDONEITA_NA: "Nessun requisito",
    }
    IDONEITA_COLORI = {
        IDONEITA_OK: "#15803d",
        IDONEITA_WARN: "#b45309",
        IDONEITA_KO: "#b91c1c",
        IDONEITA_NA: "#64748b",
    }

    legacy_anagrafica_id = models.IntegerField(db_index=True)

    data_inizio = models.DateField(verbose_name="Data inizio")
    data_fine = models.DateField(
        null=True, blank=True,
        verbose_name="Data fine",
        help_text="Vuoto = assegnazione senza termine (chiusa dallo spostamento successivo).",
    )

    reparto = models.CharField(max_length=200, blank=True, default="", verbose_name="Reparto")
    area_aziendale = models.ForeignKey(
        AreaAziendale,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="assegnazioni",
        verbose_name="Area aziendale",
    )
    mansione = models.CharField(max_length=200, blank=True, default="", verbose_name="Mansione")
    ruolo_aziendale = models.CharField(
        max_length=200, blank=True, default="", verbose_name="Ruolo aziendale",
    )
    ruolo_parallelo = models.BooleanField(
        default=False,
        verbose_name="Ruolo in parallelo",
        help_text=(
            "Il ruolo si aggiunge a quello in essere invece di sostituirlo: "
            "serve quando i due incarichi convivono pur essendo dello stesso ambito."
        ),
    )

    attivata_il = models.DateTimeField(
        null=True, blank=True,
        help_text="Momento in cui i campi vivi del dipendente sono stati allineati.",
    )

    idoneita_esito = models.CharField(
        max_length=10, blank=True, default="",
        help_text="Esito della verifica competenze/DPI/visite al momento della registrazione.",
    )
    idoneita_mancanti = models.JSONField(default=list, blank=True)
    idoneita_scaduti = models.JSONField(default=list, blank=True)
    idoneita_verificata_il = models.DateTimeField(null=True, blank=True)

    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="assegnazioni_registrate",
    )
    modificata_il = models.DateTimeField(
        null=True, blank=True,
        help_text="Ultima correzione della card, anche su uno spostamento già attivo o concluso.",
    )
    modificata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="assegnazioni_modificate",
    )

    class Meta:
        ordering = ["-data_inizio", "-created_at"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "-data_inizio"]),
            models.Index(fields=["attivata_il", "data_inizio"]),
        ]
        verbose_name = "Assegnazione organizzativa"
        verbose_name_plural = "Assegnazioni organizzative"

    def __str__(self) -> str:
        pezzi = [p for p in (self.reparto, self.mansione) if p] or ["(nessun dato)"]
        return f"[{self.legacy_anagrafica_id}] {' · '.join(pezzi)} dal {self.data_inizio:%d-%m-%Y}"

    # ── Stato temporale ────────────────────────────────────────────────────
    @property
    def stato(self) -> str:
        from django.utils import timezone as _tz
        oggi = _tz.localdate()
        if self.data_inizio > oggi:
            return self.STATO_PROGRAMMATA
        if self.data_fine is not None and self.data_fine < oggi:
            return self.STATO_CONCLUSA
        return self.STATO_IN_CORSO

    @property
    def stato_label(self) -> str:
        return self.STATO_LABEL.get(self.stato, self.stato)

    @property
    def stato_colore(self) -> str:
        return self.STATO_COLORI.get(self.stato, "#64748b")

    @property
    def is_programmata(self) -> bool:
        return self.stato == self.STATO_PROGRAMMATA

    @property
    def is_in_corso(self) -> bool:
        return self.stato == self.STATO_IN_CORSO

    # ── Verifica di idoneità ───────────────────────────────────────────────
    @property
    def idoneita_label(self) -> str:
        return self.IDONEITA_LABEL.get(self.idoneita_esito, "Da verificare")

    @property
    def idoneita_colore(self) -> str:
        return self.IDONEITA_COLORI.get(self.idoneita_esito, "#64748b")

    @property
    def idoneita_gap(self) -> list[str]:
        """Requisiti scaduti + mancanti, gli scaduti per primi (più gravi)."""
        return list(self.idoneita_scaduti or []) + list(self.idoneita_mancanti or [])

    @classmethod
    def chiudi_aperta(cls, legacy_anagrafica_id: int, data_inizio_nuova):
        """Chiude l'assegnazione aperta al giorno prima della nuova decorrenza.

        Stessa regola dello storico per-campo: una registrazione retroattiva fuori
        ordine chiude alla propria data di inizio invece di produrre fine < inizio.
        Restituisce il numero di righe chiuse (0 o 1).
        """
        import datetime as _dt

        aperta = (
            cls.objects
            .filter(legacy_anagrafica_id=legacy_anagrafica_id, data_fine__isnull=True)
            .order_by("-data_inizio", "-created_at")
            .first()
        )
        if aperta is None:
            return 0
        fine = data_inizio_nuova - _dt.timedelta(days=1)
        if fine < aperta.data_inizio:
            fine = aperta.data_inizio
        aperta.data_fine = fine
        aperta.save(update_fields=["data_fine"])
        return 1


class AdempimentoCambioMansione(models.Model):
    """Una cosa da fare perché la persona cambia mansione: il «piano di adeguamento».

    Nasce dal confronto fra i requisiti della mansione attuale e di quella di
    destinazione (``services.cambio_mansione``) quando lo spostamento viene
    registrato — anche se programmato, così HR prepara visita, formazione e DPI
    prima della decorrenza. D.Lgs. 81/2008: visita medica in occasione del cambio
    della mansione (art. 41 c. 2 lett. d), formazione al cambiamento di mansioni
    (art. 37 c. 4 lett. b), DPI adeguati ai rischi (art. 77).

    Si chiude **da solo** quando il requisito risulta soddisfatto (visita
    registrata, corso completato, DPI consegnato, SDS lette: lo verifica il motore
    dei requisiti, ogni notte e alla consultazione), oppure a mano come «non
    necessario» con un motivo (es. il medico competente non ritiene la visita).
    """

    TIPO_VISITA = "VISITA"
    TIPO_FORMAZIONE = "FORMAZIONE"
    TIPO_DPI = "DPI"
    TIPO_SDS = "SDS"
    TIPO_CHOICES = [
        (TIPO_VISITA, "Visita medica"),
        (TIPO_FORMAZIONE, "Formazione"),
        (TIPO_DPI, "DPI"),
        (TIPO_SDS, "Schede di sicurezza"),
    ]
    STATO_APERTO = "APERTO"
    STATO_COMPLETATO = "COMPLETATO"
    STATO_NON_NECESSARIO = "NON_NECESSARIO"
    STATO_NON_PIU_DOVUTO = "NON_PIU_DOVUTO"
    STATO_ANNULLATO = "ANNULLATO"
    STATO_CHOICES = [
        (STATO_APERTO, "Da fare"),
        (STATO_COMPLETATO, "Fatto"),
        (STATO_NON_NECESSARIO, "Non necessario"),
        (STATO_NON_PIU_DOVUTO, "Non più dovuto"),
        (STATO_ANNULLATO, "Annullato"),
    ]
    ORIGINE_CHOICES = [
        ("MANSIONE_RISCHIO", "Mansione di rischio"),
        ("OVERRIDE", "Override individuale"),
        ("MANSIONE", "Mansione lavorativa"),
        ("AREA", "Area aziendale"),
        ("DIRETTA", "Esposizione diretta"),
        ("ALTRO", "Altro"),
    ]

    # SET_NULL, non CASCADE: annullare uno spostamento programmato annulla i suoi
    # adempimenti con un motivo, non li cancella (restano nella storia).
    assegnazione = models.ForeignKey(
        DipendenteAssegnazione, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="adempimenti",
    )
    legacy_anagrafica_id = models.IntegerField(db_index=True)
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES)
    # Oggetto del requisito: tipo visita, corso o categoria DPI (secondo ``tipo``).
    # Null = adempimento generico (es. visita al cambio mansione senza un tipo preciso).
    riferimento_id = models.IntegerField(null=True, blank=True)
    descrizione = models.CharField(max_length=300)
    motivo = models.CharField(max_length=300, blank=True, default="",
                              help_text="Perché è dovuto (nuovo rischio, mansione, regola…).")
    obbligatorio = models.BooleanField(default=True)
    entro_il = models.DateField(help_text="Di norma la decorrenza dello spostamento.")
    stato = models.CharField(max_length=15, choices=STATO_CHOICES, default=STATO_APERTO, db_index=True)
    chiuso_il = models.DateTimeField(null=True, blank=True)
    chiuso_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    chiusura_automatica = models.BooleanField(default=False)
    chiusura_nota = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    # Chiave stabile del requisito («TIPO:riferimento»): rende idempotente la
    # rigenerazione del piano (aggiorna invece di cancellare e ricreare).
    chiave = models.CharField(max_length=120, blank=True, default="", db_index=True)
    # False quando ANNULLATO / NON_PIU_DOVUTO: l'indice unique filtrato vale
    # solo sulle righe vive (condizione positiva, vincolo di SQL Server).
    attivo = models.BooleanField(default=True)
    origine_tipo = models.CharField(max_length=20, choices=ORIGINE_CHOICES, blank=True, default="")
    origine_mansione_rischio = models.ForeignKey(
        "anagrafica.Mansione", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    origine_override = models.ForeignKey(
        "anagrafica.DipendenteMansioneRischioOverride", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    annullato_il = models.DateTimeField(null=True, blank=True)
    annullato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    annullato_motivo = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["stato", "entro_il", "tipo", "descrizione"]
        verbose_name = "Adempimento cambio mansione"
        verbose_name_plural = "Adempimenti cambio mansione"
        indexes = [models.Index(fields=["stato", "entro_il"])]
        constraints = [
            models.UniqueConstraint(
                # assegnazione IS NOT NULL: su SQL Server i NULL dell'indice
                # filtrato collidono (adempimenti di spostamenti annullati).
                fields=["assegnazione", "chiave"], condition=models.Q(attivo=True, assegnazione__isnull=False),
                name="uniq_adempimento_cm_chiave_attivo",
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.get_tipo_display()}: {self.descrizione}"

    @property
    def aperto(self) -> bool:
        return self.stato == self.STATO_APERTO

    @property
    def in_ritardo(self) -> bool:
        return self.aperto and self.entro_il < timezone.localdate()


class StoricoContratto(models.Model):
    legacy_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    tax_code = models.CharField(max_length=16, blank=True, default="", db_index=True)

    data_inizio = models.DateField()
    data_fine = models.DateField(null=True, blank=True)

    tipologia_contratto = models.CharField(max_length=20, blank=True, default="")
    qualifica_nome = models.CharField(max_length=150, blank=True, default="")
    codice_livello = models.CharField(max_length=10, blank=True, default="")
    ccnl = models.CharField(max_length=100, blank=True, default="")
    descrizione_livello = models.CharField(max_length=200, blank=True, default="")

    importato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="contratti_importati",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data_inizio", "-created_at"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "data_inizio"]),
            models.Index(fields=["tax_code", "data_inizio"]),
        ]
        verbose_name = "Storico contrattuale"
        verbose_name_plural = "Storico contrattuale"

    def __str__(self) -> str:
        fine = self.data_fine.strftime("%d-%m-%Y") if self.data_fine else "in corso"
        return f"{self.tax_code} {self.data_inizio.strftime('%d-%m-%Y')} – {fine}"

    @property
    def is_programmato(self) -> bool:
        """True se il contratto decorre nel futuro: oggi non è ancora in vigore."""
        from django.utils import timezone as _tz
        return self.data_inizio > _tz.localdate()

    @property
    def is_in_corso(self) -> bool:
        """True se il periodo contiene la data odierna.

        Non basta ``data_fine`` vuota: un rinnovo inserito in anticipo è aperto
        ma programmato, mentre quello valido oggi è il contratto precedente,
        che ha già la sua data di fine.
        """
        from django.utils import timezone as _tz
        oggi = _tz.localdate()
        return self.data_inizio <= oggi and (self.data_fine is None or self.data_fine >= oggi)


# ---------------------------------------------------------------------------
# Ratei ferie/ROL/ex-festività — importazione mensile da cedolini paga (XLSX)
# ---------------------------------------------------------------------------

class ImportazioneCedolini(models.Model):
    """Batch di importazione mensile saldi ore da file cedolini (XLSX)."""
    ORIGINE_XLSX = "XLSX"
    ORIGINE_SQL = "SQL"
    ORIGINE_CHOICES = [
        (ORIGINE_XLSX, "Import XLSX cedolini"),
        (ORIGINE_SQL, "Import diretto SQL"),
    ]

    data_importazione = models.DateTimeField(auto_now_add=True)
    data_competenza = models.DateField(
        help_text="Ultimo giorno del mese di competenza (es. 2026-05-31)"
    )
    origine = models.CharField(
        max_length=10, choices=ORIGINE_CHOICES, default=ORIGINE_XLSX, db_index=True
    )
    importato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="importazioni_cedolini",
    )
    file_nome = models.CharField(max_length=255, blank=True, default="")
    righe_totali = models.IntegerField(default=0)
    righe_ok = models.IntegerField(default=0)
    righe_errore = models.IntegerField(default=0)
    righe_non_trovate = models.IntegerField(default=0)
    note = models.TextField(blank=True, default="")
    scarti = models.JSONField(blank=True, default=list, help_text="Righe scartate o non abbinate: [{riga, chiave, motivo}]")

    class Meta:
        ordering = ["-data_competenza", "-data_importazione"]
        verbose_name = "Importazione cedolini"
        verbose_name_plural = "Importazioni cedolini"

    def __str__(self) -> str:
        mese = self.data_competenza.strftime("%B %Y") if self.data_competenza else "?"
        return f"Cedolini {mese} ({self.righe_ok} righe)"


class SaldoCedolino(models.Model):
    """Saldi ore mensili per dipendente estratti dal cedolino paga.

    Chiave logica: (tax_code, data_competenza) — unica per dipendente×mese.
    Usato per visualizzare l'evoluzione di ferie/ROL/ex-festività nella scheda
    dipendente e nella vista aggregata Anagrafica > Ratei Ferie/Permessi.
    """
    importazione = models.ForeignKey(
        ImportazioneCedolini,
        on_delete=models.CASCADE,
        related_name="saldi",
        null=True, blank=True,
    )
    tax_code = models.CharField(max_length=16, db_index=True, verbose_name="Codice fiscale")
    legacy_anagrafica_id = models.IntegerField(
        null=True, blank=True, db_index=True,
        help_text="Risolto al momento dell'import da DipendenteAnagraficaCivile.codice_fiscale",
    )
    data_competenza = models.DateField(
        db_index=True,
        help_text="Ultimo giorno del mese di competenza (es. 2026-05-31)",
    )

    anzianita_anni = models.SmallIntegerField(null=True, blank=True, verbose_name="Anzianità (anni)")
    anzianita_mesi = models.SmallIntegerField(null=True, blank=True, verbose_name="Anzianità (mesi aggiuntivi)")

    # FERIE (ore con 2 decimali)
    ferie_anni_prec = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ferie anni prec.")
    ferie_maturati  = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ferie maturate")
    ferie_goduti    = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ferie godute")
    ferie_residui   = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ferie residue")

    # ROL
    rol_anni_prec = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="ROL anni prec.")
    rol_maturati  = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="ROL maturati")
    rol_goduti    = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="ROL goduti")
    rol_residui   = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="ROL residui")

    # EX FESTIVITÀ
    ex_fest_anni_prec = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ex-fest. anni prec.")
    ex_fest_maturati  = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ex-fest. maturate")
    ex_fest_goduti    = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ex-fest. godute")
    ex_fest_residui   = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Ex-fest. residue")

    # PERMESSI (inclusi per completezza, attualmente 0 nei cedolini)
    permessi_anni_prec = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Permessi anni prec.")
    permessi_maturati  = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Permessi maturati")
    permessi_goduti    = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Permessi goduti")
    permessi_residui   = models.DecimalField(max_digits=8, decimal_places=2, default=0, verbose_name="Permessi residui")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_competenza", "tax_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["tax_code", "data_competenza"],
                name="anagrafica_saldo_cedolino_tax_competenza_uniq",
            )
        ]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "-data_competenza"]),
            models.Index(fields=["data_competenza"]),
        ]
        verbose_name = "Saldo cedolino"
        verbose_name_plural = "Saldi cedolini"

    def __str__(self) -> str:
        mese = self.data_competenza.strftime("%m-%Y") if self.data_competenza else "?"
        return f"{self.tax_code} — {mese}"


# ---------------------------------------------------------------------------
# Navigazione subnav anagrafica — categorie e link configurabili
# ---------------------------------------------------------------------------

class SubnavCategoriaAnagrafica(models.Model):
    """Categoria (dropdown) nella subnav del modulo anagrafica.

    I link senza categoria appaiono come voci dirette nel menu orizzontale.
    Le categorie con almeno un link attivo generano un dropdown.
    """

    nome = models.CharField(max_length=80)
    icona = models.CharField(max_length=20, blank=True, default="", help_text="Emoji o testo breve mostrato prima del nome.")
    ordine = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    # Destinazione del «pilastro»: se valorizzata, cliccando il testo della
    # categoria si naviga a questa pagina (di norma la dashboard del sotto-modulo),
    # mentre il caret/hover apre comunque il dropdown con gli altri collegamenti.
    # Vuoto = categoria solo-dropdown (comportamento storico).
    landing_url_type = models.CharField(
        max_length=10,
        choices=[("named", "URL Django (nome view)"), ("raw", "URL diretto (path o esterno)")],
        default="named",
    )
    landing_url_value = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Nome view Django o path/URL della dashboard del sotto-modulo. "
                  "Vuoto = la categoria è solo un dropdown senza pagina propria.",
    )

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "Categoria subnav anagrafica"
        verbose_name_plural = "Categorie subnav anagrafica"

    def __str__(self) -> str:
        return self.nome


class SubnavLinkAnagrafica(models.Model):
    """Voce di navigazione nella subnav del modulo anagrafica.

    Un link può essere:
    - Diretto nella barra (``categoria=None``)
    - Dentro un dropdown (``categoria`` impostata)

    I link di sistema (``is_sistema=True``) non possono essere eliminati ma
    possono essere nascosti, rinominati o riordinati.
    """

    class UrlType(models.TextChoices):
        NAMED = "named", "URL Django (nome view)"
        RAW = "raw", "URL diretto (path o esterno)"

    categoria = models.ForeignKey(
        SubnavCategoriaAnagrafica,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="links",
    )
    etichetta = models.CharField(max_length=80)
    icona = models.CharField(max_length=20, blank=True, default="")
    gruppo = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="Intestazione di sezione dentro il dropdown (facoltativa). "
                  "Link con lo stesso gruppo vengono raggruppati in colonna nel mega-menu.",
    )
    url_type = models.CharField(max_length=10, choices=UrlType.choices, default=UrlType.NAMED)
    url_value = models.CharField(
        max_length=255,
        help_text="Nome view Django (es. 'anagrafica:dipendenti_list') oppure path/URL assoluto.",
    )
    active_view_names = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="Nomi view che rendono il link attivo (comma-separated). Solo per url_type=named.",
    )
    ordine = models.PositiveSmallIntegerField(default=0)
    apri_nuova_tab = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_sistema = models.BooleanField(
        default=False,
        help_text="Se True il link è di sistema: non eliminabile, solo nascondibile/rinominabile.",
    )

    class Meta:
        ordering = ["ordine", "etichetta"]
        verbose_name = "Link subnav anagrafica"
        verbose_name_plural = "Link subnav anagrafica"

    def __str__(self) -> str:
        return self.etichetta


# ---------------------------------------------------------------------------
# Cartelle documenti dipendente (catalogo "scheletro" uguale per tutti)
# ---------------------------------------------------------------------------

class CartellaDocumentoDipendente(models.Model):
    """Cartella virtuale che definisce lo scheletro documentale uguale per tutti i dipendenti.

    Gestita da Impostazioni → tab Documenti. I documenti caricati manualmente
    vengono assegnati a una cartella; i documenti di sistema (DPI, visite) ne
    sono esclusi (``cartella=None``).
    """

    nome = models.CharField(max_length=100)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="figlie",
        help_text="Cartella superiore. Vuoto = cartella di primo livello.",
    )
    descrizione = models.CharField(max_length=300, blank=True, default="")
    ordine = models.PositiveSmallIntegerField(default=0, help_text="Ordinamento nella lista.")
    attiva = models.BooleanField(default=True, help_text="Se False non appare nel form di upload.")
    retention_anni = models.PositiveSmallIntegerField(
        default=10,
        help_text="Anni di conservazione GDPR per i documenti manuali di questa cartella "
                  "(impostazione del container; default 10). Applicata ai nuovi documenti.",
    )
    solo_admin = models.BooleanField(
        default=False,
        help_text="Cartella riservata: nell'archivio i suoi documenti sono visibili solo ai "
                  "super-amministratori (nascosti agli altri ruoli HR).",
    )
    # Targeting (visibilità mirata): se valorizzato, la cartella fa parte dello scheletro
    # documentale SOLO per i dipendenti che corrispondono. Vuoto = universale.
    reparti = models.ManyToManyField(
        "Reparto", blank=True, related_name="cartelle_documenti",
        help_text="Reparti a cui si applica la cartella. Vuoto = tutti i reparti.",
    )
    ruoli_operativi = models.ManyToManyField(
        "RuoloOperativo", blank=True, related_name="cartelle_documenti",
        help_text="Ruoli operativi a cui si applica la cartella. Vuoto = tutti i ruoli.",
    )

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "Cartella documenti dipendente"
        verbose_name_plural = "Cartelle documenti dipendente"
        unique_together = [("parent", "nome")]

    def __str__(self) -> str:
        if self.parent_id:
            return f"{self.parent.nome} / {self.nome}"
        return self.nome

    def si_applica(self, area_nome: str, ruoli_ids: set) -> bool:
        """True se la cartella è applicabile a un dipendente con quel reparto (testo) e
        quei ruoli operativi. Senza targeting = universale. Richiede ``reparti`` e
        ``ruoli_operativi`` prefetchati dal chiamante per evitare query N+1."""
        reparti = list(self.reparti.all())
        ruoli = list(self.ruoli_operativi.all())
        if not reparti and not ruoli:
            return True
        if reparti and area_nome and any((r.nome or "").strip().lower() == area_nome.strip().lower() for r in reparti):
            return True
        if ruoli and ruoli_ids and any(r.id in ruoli_ids for r in ruoli):
            return True
        return False


# ---------------------------------------------------------------------------
# Documenti dipendente (spazio documenti privato: consegne DPI, referti visite, ecc.)
# ---------------------------------------------------------------------------

def _documento_dipendente_upload_to(instance, filename: str) -> str:
    legacy_id = instance.legacy_anagrafica_id or "tmp"
    suffix = Path(filename or "").suffix.lower()[:20] or ".bin"
    stem = Path(filename or "").stem[:80] or "documento"
    now = timezone.now()
    return (
        f"anagrafica/dipendenti/{legacy_id}/documenti/"
        f"{now.strftime('%Y%m')}/{now.strftime('%Y%m%d_%H%M%S')}_{stem}{suffix}"
    )


class DocumentoDipendente(models.Model):
    """Documento archiviato nello spazio privato del dipendente.

    Storage: ``PrivateAnagraficaStorage`` → file fuori webroot. Accesso solo
    via view protetta ``anagrafica:documento_download`` con ACL e audit.
    Il campo ``oggetto_riferimento_*`` consente di puntare a una entity di
    origine (es. ``dpi.consegna`` con id) senza ricorrere a GenericForeignKey.
    """

    class Tipo(models.TextChoices):
        DPI_CONSEGNA = "DPI_CONSEGNA", "Modulo consegna DPI"
        VISITA_MEDICA_REFERTO = "VISITA_MEDICA_REFERTO", "Referto visita medica"
        CERTIFICATO_FORMAZIONE = "CERTIFICATO_FORMAZIONE", "Attestato formazione"
        MANUALE = "MANUALE", "Documento manuale"
        ALTRO = "ALTRO", "Altro"

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    tipo = models.CharField(
        max_length=30, choices=Tipo.choices, default=Tipo.MANUALE, db_index=True
    )
    cartella = models.ForeignKey(
        CartellaDocumentoDipendente,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documenti",
        help_text="Cartella virtuale di appartenenza. Null per documenti di sistema (DPI, referti).",
    )
    file = models.FileField(
        upload_to=_documento_dipendente_upload_to,
        storage=PrivateAnagraficaStorage(),
    )
    nome_originale = models.CharField(max_length=255, blank=True, default="")
    tipo_mime = models.CharField(max_length=100, blank=True, default="")
    dimensione_bytes = models.PositiveIntegerField(default=0)
    descrizione = models.CharField(max_length=300, blank=True, default="")

    oggetto_riferimento_tipo = models.CharField(
        max_length=50, blank=True, default="",
        help_text="Riferimento sintetico all'entity di origine (es. 'dpi.consegna').",
    )
    oggetto_riferimento_id = models.IntegerField(null=True, blank=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documenti_dipendente_caricati",
    )
    created_by_display = models.CharField(max_length=200, blank=True, default="")

    # GDPR – data limite di conservazione (calcolata automaticamente al salvataggio).
    # Null = non ancora calcolata (documenti pre-migrazione). Il management command
    # `cleanup_expired_documents` elimina solo i doc scaduti di dipendenti cessati.
    retention_until = models.DateField(
        null=True, blank=True, db_index=True,
        verbose_name="Conservare fino al",
        help_text="Data limite GDPR. Calcolata automaticamente; modificabile manualmente.",
    )

    # Anni di conservazione per tipo documento (riferimento normativo italiano).
    # Referti/DPI/Formazione: D.Lgs. 81/2008 – almeno 10 anni post-cessazione.
    # Contratti/Cedolini: Art. 2220 c.c. + D.P.R. 445/2000 – 10 anni.
    _RETENTION_ANNI = {
        Tipo.VISITA_MEDICA_REFERTO: 10,
        Tipo.DPI_CONSEGNA: 10,
        Tipo.CERTIFICATO_FORMAZIONE: 10,
        Tipo.MANUALE: 10,
        Tipo.ALTRO: 10,
    }

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "tipo"]),
            models.Index(fields=["oggetto_riferimento_tipo", "oggetto_riferimento_id"]),
            models.Index(fields=["retention_until"]),
        ]
        verbose_name = "Documento dipendente"
        verbose_name_plural = "Documenti dipendente"

    def __str__(self) -> str:
        nome = self.nome_originale or Path(self.file.name or "").name or "documento"
        return f"[{self.legacy_anagrafica_id}] {self.get_tipo_display()} — {nome}"

    def save(self, *args, **kwargs):
        if self.retention_until is None and self.tipo:
            anni = self._RETENTION_ANNI.get(self.tipo, 10)
            # Override per-cartella (container manager): i documenti manuali ereditano
            # la retention configurata sulla cartella, se valorizzata.
            if self.tipo == self.Tipo.MANUALE and self.cartella_id:
                try:
                    if self.cartella and self.cartella.retention_anni:
                        anni = self.cartella.retention_anni
                except Exception:
                    pass
            # Per record già esistenti usa created_at; per i nuovi (pk non ancora
            # assegnato) created_at non è ancora scritto → usa la data di oggi.
            base = self.created_at.date() if self.pk and self.created_at else timezone.localdate()
            self.retention_until = _add_months(base, anni * 12)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        storage = self.file.storage if self.file else None
        file_name = self.file.name if self.file else ""
        super().delete(*args, **kwargs)
        if storage and file_name:
            try:
                if storage.exists(file_name):
                    storage.delete(file_name)
            except Exception:
                # storage.exists/delete possono fallire per file mancanti: ignora
                pass


# ---------------------------------------------------------------------------
# Visite mediche (catalogo tipi + registrazioni per dipendente)
# ---------------------------------------------------------------------------

# Periodicità massima di un tipo di visita: oltre i 10 anni è un errore di battitura.
DURATA_VISITA_MAX_MESI = 120


class TipoVisitaMedica(models.Model):
    """Catalogo tipologie di visita medica configurabili dall'utente.

    Ogni tipologia ha una periodicità fissa in mesi e può essere associata
    a uno o più ruoli operativi: i dipendenti con almeno uno dei ruoli
    collegati devono effettuare quella visita con la cadenza indicata.
    """

    nome = models.CharField(max_length=150, unique=True)
    descrizione = models.TextField(blank=True, default="")
    categoria = models.CharField(
        max_length=100, blank=True, default="",
        help_text="Famiglia dello stesso esame con periodicità diverse (es. \"Visita medica\" "
                  "per annuale, biennale e quinquennale): la visita più recente della "
                  "famiglia supera le precedenti nello scadenziario. Serve anche a "
                  "selezionarle insieme nei requisiti di mansione o ruolo.",
    )
    durata_mesi = models.PositiveSmallIntegerField(
        default=12,
        validators=[MaxValueValidator(DURATA_VISITA_MAX_MESI)],
        help_text="Periodicità in mesi: la scadenza parte dalla data dell'ultima visita "
                  "(0 = nessuna scadenza, massimo 120).",
    )
    ruoli_operativi = models.ManyToManyField(
        RuoloOperativo,
        blank=True,
        related_name="tipi_visita_medica",
        help_text="Ruoli operativi per cui questa visita è obbligatoria.",
    )
    obbligatoria = models.BooleanField(default=True)
    # Fascia d'età in cui il tipo vale, estremi compresi (es. oculistica
    # videoterminalisti: quinquennale «fino a 49», biennale «da 50»). Nella stessa
    # famiglia (categoria) il motore dei requisiti sceglie il tipo valido per l'età
    # attuale; il protocollo del certificato, deciso dal medico, prevale sempre.
    eta_minima = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(120)],
        help_text="Età da cui vale questo tipo (compresa). Vuoto = nessun limite.",
    )
    eta_massima = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(120)],
        help_text="Età fino a cui vale questo tipo (compresa). Vuoto = nessun limite.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Tipo visita medica"
        verbose_name_plural = "Tipi visita medica"

    def __str__(self) -> str:
        return self.nome

    @property
    def ha_fascia_eta(self) -> bool:
        return self.eta_minima is not None or self.eta_massima is not None

    def vale_per_eta(self, eta: int | None) -> bool:
        """Il tipo vale a questa età? Età sconosciuta: si considera valido."""
        if eta is None:
            return True
        if self.eta_minima is not None and eta < self.eta_minima:
            return False
        if self.eta_massima is not None and eta > self.eta_massima:
            return False
        return True

    @property
    def fascia_eta_label(self) -> str:
        if self.eta_minima is not None and self.eta_massima is not None:
            return f"da {self.eta_minima} a {self.eta_massima} anni"
        if self.eta_minima is not None:
            return f"dai {self.eta_minima} anni"
        if self.eta_massima is not None:
            return f"fino a {self.eta_massima} anni"
        return ""


class DipendenteVisitaFacoltativa(models.Model):
    """Visita medica aggiuntiva assegnata volontariamente a un singolo dipendente.

    Non è un requisito derivato da mansione o esposizione a rischio (quelli
    restano in ``Mansione.visite_richieste`` / ``EsposizioneRischio``, risolti da
    ``services/mansionario.py``): è una scelta ad-hoc di HR/lavoratore, tenuta
    separata per non inquinare l'audit "requisito normativo vs scelta
    facoltativa" e per non alterare il semaforo di conformità.
    """

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    tipo_visita = models.ForeignKey(
        "anagrafica.TipoVisitaMedica", on_delete=models.CASCADE,
        related_name="assegnazioni_facoltative",
    )
    note = models.CharField(max_length=255, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Visita facoltativa dipendente"
        verbose_name_plural = "Visite facoltative dipendente"
        indexes = [models.Index(fields=["legacy_anagrafica_id", "is_active"])]
        constraints = [
            models.UniqueConstraint(
                fields=["legacy_anagrafica_id", "tipo_visita"],
                condition=models.Q(is_active=True),
                name="uniq_dipendente_visita_facoltativa_attiva",
            )
        ]

    def __str__(self) -> str:
        return f"dip #{self.legacy_anagrafica_id} → {self.tipo_visita} (facoltativa)"


class VisitaSessione(models.Model):
    """Giornata di visite del medico competente: data + medico + un elenco di
    visite (di tipi anche diversi) registrate insieme. Le ``VisitaMedica`` vi si
    collegano via FK ``sessione`` (nullable): eliminare la sessione NON elimina
    le visite (SET_NULL), lo storico clinico resta."""

    data_svolgimento = models.DateField()
    medico_competente = models.CharField(max_length=200, blank=True, default="")
    luogo = models.CharField(max_length=200, blank=True, default="")
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="visite_sessioni_create",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_svolgimento", "-id"]
        verbose_name = "Sessione visite mediche"
        verbose_name_plural = "Sessioni visite mediche"

    def __str__(self) -> str:
        return f"Giornata {self.data_svolgimento} — {self.medico_competente or '—'}"


NOTA_SCADENZA_MEDICO = "Scadenza indicata dal medico competente."


class VisitaMedica(models.Model):
    """Registrazione di una visita medica effettuata da un dipendente."""

    class Esito(models.TextChoices):
        IDONEO                    = "IDONEO",            "Idoneo"
        IDONEO_MANSIONE           = "IDONEO_MANS",       "Idoneo mansione specifica"
        IDONEO_CON_PRESCRIZIONI   = "IDONEO_PRESCR",     "Idoneo con prescrizioni"
        IDONEO_CON_LIMITAZIONI    = "IDONEO_LIM",        "Idoneo con limitazioni"
        IDONEO_LIM_PRESCR         = "IDONEO_LIM_PRESCR", "Idoneo con limitazioni e prescrizioni"
        NON_IDONEO_TEMPORANEO     = "NON_IDONEO_TEMP",   "Non idoneo (temporaneo)"
        NON_IDONEO_DEFINITIVO     = "NON_IDONEO_DEF",    "Non idoneo (definitivo)"
        # Accertamento senza giudizio di idoneità (es. esami ematici di laboratorio):
        # neutro per i semafori, non è né idoneo né non idoneo.
        ESEGUITO                  = "ESEGUITO",          "Eseguito (accertamento senza giudizio)"

    legacy_anagrafica_id = models.IntegerField(db_index=True)
    tipo = models.ForeignKey(
        TipoVisitaMedica,
        on_delete=models.PROTECT,
        related_name="visite",
    )
    data_svolgimento = models.DateField()
    # Scadenza EFFETTIVA: quella del tipo, anticipata se la mansione richiede una
    # periodicità più stretta (vedi scadenza_nota, services.scadenze.ricalcola_visite).
    data_scadenza = models.DateField(
        null=True, blank=True,
        help_text="Calcolata automaticamente: data_svolgimento + durata_mesi del tipo.",
    )
    # Perché la scadenza è anticipata rispetto al tipo della visita fatta (ricalcolo
    # prudente, services.scadenze.ricalcola_visite). Vuoto = scadenza del tipo.
    scadenza_nota = models.CharField(max_length=300, blank=True, default="")
    # Richiamo scritto dal medico competente sul giudizio (art. 41 c.2 b D.Lgs. 81/08):
    # quando c'e' prevale sulla durata del tipo e sul ricalcolo dai requisiti.
    scadenza_medico = models.DateField(
        null=True, blank=True,
        help_text="Data di richiamo indicata dal medico. Vuoto = scadenza calcolata dal tipo.",
    )
    esito = models.CharField(
        max_length=20, choices=Esito.choices, default=Esito.IDONEO
    )
    # Visita a richiesta (del lavoratore o fuori periodicità): non è un rinnovo.
    # Non ha scadenza e non prende il posto della visita periodica della famiglia
    # (services.visite.ultime_visite_correnti_ids la salta).
    a_richiesta = models.BooleanField(
        default=False,
        help_text="Visita chiesta dal lavoratore o fuori periodicità: non ha scadenza "
                  "e non sostituisce la visita periodica.",
    )
    # GDPR (E4): dati sanitari cifrati nel database (core/campi_cifrati.py).
    prescrizioni = CampoCifrato(blank=True, default="")
    medico_competente = models.CharField(max_length=200, blank=True, default="")
    note = CampoCifrato(blank=True, default="")
    referto_documento = models.ForeignKey(
        DocumentoDipendente,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="DocumentoDipendente di tipo VISITA_MEDICA_REFERTO collegato.",
    )
    referto_documento_secondario = models.ForeignKey(
        DocumentoDipendente,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="Secondo referto della stessa visita (es. certificato oculistico "
                  "scansionato su 2 fogli separati): non è una seconda visita.",
    )
    sessione = models.ForeignKey(
        VisitaSessione,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="visite",
        help_text="Giornata visite in cui è stata registrata (opzionale).",
    )
    # Visita superata a mano: resta nello storico e nel libretto, ma esce dallo
    # scadenziario (es. sostituita da una visita di altro tipo non in famiglia).
    superata_il = models.DateTimeField(null=True, blank=True)
    superata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="+",
    )
    superata_motivo = models.CharField(max_length=500, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="visite_mediche_create",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="visite_mediche_modificate",
    )

    class Meta:
        ordering = ["-data_svolgimento", "-id"]
        indexes = [
            models.Index(fields=["legacy_anagrafica_id", "data_scadenza"]),
            models.Index(fields=["tipo", "data_scadenza"]),
        ]
        constraints = [
            # Una sola visita attiva per persona, tipo e giorno. Le superate restano
            # fuori (filtro IS NULL, ammesso negli indici filtrati di SQL Server):
            # la migrazione 0166 vi ha parcheggiato i doppioni storici senza cancellarli.
            models.UniqueConstraint(
                fields=["legacy_anagrafica_id", "tipo", "data_svolgimento"],
                condition=models.Q(superata_il__isnull=True),
                name="uniq_visita_medica_persona_tipo_data",
            ),
        ]
        verbose_name = "Visita medica"
        verbose_name_plural = "Visite mediche"

    def __str__(self) -> str:
        return f"[{self.legacy_anagrafica_id}] {self.tipo.nome} — {self.data_svolgimento}"

    # Campi il cui salvataggio non tocca né la scadenza né la visita corrente.
    _CAMPI_SENZA_RICALCOLO = frozenset({
        "referto_documento", "referto_documento_secondario", "updated_at", "updated_by",
        "note", "prescrizioni", "medico_competente",
    })

    def scadenza_naturale(self):
        """Richiamo del medico se indicato, altrimenti data_svolgimento + durata del tipo.
        Una visita a richiesta non scade mai."""
        if self.a_richiesta:
            return None
        if self.scadenza_medico:
            return self.scadenza_medico
        durata = self.tipo.durata_mesi or 0
        return _add_months(self.data_svolgimento, durata) if durata > 0 else None

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        campi = set(update_fields) if update_fields is not None else None
        # Con update_fields la scadenza si ricalcola solo se cambiano data o tipo:
        # azzerare in memoria scadenza_nota senza salvarla lascerebbe l'oggetto incoerente.
        if (campi is None or campi & {"data_svolgimento", "tipo", "data_scadenza", "scadenza_medico", "a_richiesta"})                 and self.data_svolgimento and self.tipo_id:
            self.data_scadenza = self.scadenza_naturale()
            self.scadenza_nota = NOTA_SCADENZA_MEDICO if self.scadenza_medico and not self.a_richiesta else ""
            if campi is not None:
                kwargs["update_fields"] = list(campi | {"data_scadenza", "scadenza_nota"})
        super().save(*args, **kwargs)
        if campi is not None and campi <= self._CAMPI_SENZA_RICALCOLO:
            return
        # La scadenza del tipo va confrontata con la periodicità richiesta dalla mansione
        # (ricalcolo prudente): lo fa il motore dei requisiti a transazione conclusa.
        if self.legacy_anagrafica_id:
            from .services.scadenze import ricalcola_dopo_commit

            ricalcola_dopo_commit([self.legacy_anagrafica_id])

    @property
    def is_scaduta(self) -> bool:
        if self.data_scadenza is None:
            return False
        return self.data_scadenza < timezone.localdate()

    @property
    def in_scadenza(self) -> bool:
        """Scade entro 60 giorni e non è ancora scaduta."""
        if self.data_scadenza is None:
            return False
        oggi = timezone.localdate()
        return oggi <= self.data_scadenza <= oggi + timedelta(days=60)


# ---------------------------------------------------------------------------
# Permessi accesso visite mediche (singleton — dato sanitario sensibile)
# ---------------------------------------------------------------------------

class AnagraficaVisiteMedichePermission(models.Model):
    """Singleton: chi può vedere/registrare le visite mediche.

    Il default è ADMIN: i dati di idoneità lavorativa sono sanitari e vanno
    trattati con la massima riservatezza (RSPP / medico competente / HR sanitario).
    """

    ACCESSO_TUTTI = "TUTTI"
    ACCESSO_ADMIN = "ADMIN"
    ACCESSO_RUOLI = "RUOLI"

    ACCESSO_CHOICES = [
        (ACCESSO_TUTTI, "Tutti gli utenti autenticati"),
        (ACCESSO_ADMIN, "Solo amministratori"),
        (ACCESSO_RUOLI, "Ruoli ACL specifici"),
    ]
    # «Tutti» resta solo per leggere valori storici: non si offre più nei form
    # (dato sanitario) e validate_deployment lo segnala.
    ACCESSO_CHOICES_SELEZIONABILI = [(ACCESSO_ADMIN, "Solo amministratori"), (ACCESSO_RUOLI, "Ruoli ACL specifici")]

    accesso = models.CharField(max_length=20, choices=ACCESSO_CHOICES, default=ACCESSO_ADMIN)
    ruolo_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Lista ruolo_id ACL legacy abilitati (usato solo se accesso=RUOLI)",
    )
    utente_ids = models.JSONField(
        default=list,
        blank=True,
        help_text="Lista UtenteLegacy.id sempre abilitati (concessione additiva a admin/ruoli)",
    )
    richiedi_permesso_modifica = models.BooleanField(
        default=False,
        help_text="Se attivo, registrare, modificare o superare una visita richiede il "
                  "permesso canonico «Anagrafica - Modifica visite mediche»; chi ha solo "
                  "l'accesso alle visite le consulta in sola lettura. Spento = chi vede "
                  "le visite può anche registrarle (comportamento storico).",
    )

    class Meta:
        verbose_name = "Permessi visite mediche"
        verbose_name_plural = "Permessi visite mediche"

    def __str__(self) -> str:
        return f"Permessi visite mediche ({self.get_accesso_display()})"

    @classmethod
    def get_instance(cls) -> "AnagraficaVisiteMedichePermission":
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"accesso": cls.ACCESSO_ADMIN})
        return obj


# ---------------------------------------------------------------------------
# Modelli safety (FattoreRischio / CategoriaCorso / EsposizioneRischio) e
# Modelli formazione HR (file separati — non modificare l'ordine).
# `models_rischi` viene PRIMA di `models_formazione` perché `TrainingCourse`
# referenzia `CategoriaCorso`.
# ---------------------------------------------------------------------------

from .models_rischi import *      # noqa: E402, F401, F403
from .models_mansioni_rischio import *  # noqa: E402, F401, F403
from .models_formazione import *  # noqa: E402, F401, F403
from .models_elearning import *  # noqa: E402, F401, F403
from .models_sessione_online import *  # noqa: E402, F401, F403
from .models_solleciti import *  # noqa: E402, F401, F403
# Skill Matrix MOD.187 — strato abilitazione macchina (bridge additivo).
from .models_skillmatrix import *  # noqa: E402, F401, F403
# MOD.128 MPQ — Mansionario Processi Qualificati (strato additivo).
from .models_mpq import *  # noqa: E402, F401, F403
# Recruiting MOD. 05-01 — Valutazione Selezione Risorse (strato additivo).
from .models_recruiting import *  # noqa: E402, F401, F403
# Acquisizione referti di sorveglianza sanitaria (strato additivo: non tocca
# TipoVisitaMedica/VisitaMedica, descrive solo il tragitto della scansione).
from .models_sorveglianza import *  # noqa: E402, F401, F403
from .models_reportistica import *  # noqa: E402, F401, F403
from .models_elenco import *  # noqa: E402, F401, F403
# Richieste di rettifica dei propri dati (GDPR art. 16).
from .models_gdpr import *  # noqa: E402, F401, F403
# Revisioni emesse della struttura organizzativa (documento controllato).
from .models_struttura import *  # noqa: E402, F401, F403
# Richieste su mansioni e competenze (RAM, RAC): chi chiede, chi approva.
from .models_richieste import *  # noqa: E402, F401, F403
# Sessioni formative: la richiesta approvata diventa formazione, competenza per competenza.
from .models_sessioni import *  # noqa: E402, F401, F403
# Percorsi formativi di alcuni mesi: tutor, ore rendicontate alla fine, MOD.040.
from .models_percorsi import *  # noqa: E402, F401, F403
# Organigrammi ufficiali disegnati a mano, con revisioni (non toccano ruoli e assegnazioni).
from .models_organigramma import *  # noqa: E402, F401, F403
# Caricamento in blocco degli attestati da una cartella di rete (anteprima + conferma).
from .models_attestati_cartella import *  # noqa: E402, F401, F403
# Anzianità di servizio: regole per tipo di contratto e correzioni per persona.
from .models_anzianita import *  # noqa: E402, F401, F403

from .models_uscite import *  # noqa: E402, F401, F403
