"""SMO - Scheda Modifica Lavorazione (MOD.003).

Una scheda chiede e traccia una modifica ad attrezzatura/utensili, programma macchina o ciclo di un P/N
(MT CN 02 §6.1.5, MTSI CN 08 §5.7). Flusso a tre firme come il modulo cartaceo:

    Bozza → Da eseguire (firma del redattore) → Da verificare (firma dell'esecutore) → Chiusa (firma del CQU)

Il CQU può respingere: la scheda torna «Da eseguire» con il motivo. Ogni passaggio scrive un ``SmoEvento``,
che non si modifica.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.functional import cached_property

from core.naming import nome_completo


def nome_utente(user) -> str:
    """Nominativo COGNOME NOME di un utente Django; lo username se mancano nome e cognome."""
    if user is None:
        return ""
    return nome_completo(user.first_name, user.last_name) or user.get_username()


def _allegati_storage():
    from core.private_attachments import PrivateAttachmentStorage

    return PrivateAttachmentStorage(download_hint="Allegato SMO: si scarica solo dalla scheda nel portale.")


def upload_to_smo(instance, filename: str) -> str:
    from django.utils.text import get_valid_filename

    return f"smo/{instance.smo_id}/{get_valid_filename(filename)}"


class SchedaModifica(models.Model):
    class Stato(models.TextChoices):
        BOZZA = "BOZZA", "Bozza"
        DA_ESEGUIRE = "DA_ESEGUIRE", "Da eseguire"
        DA_VERIFICARE = "DA_VERIFICARE", "Da verificare"
        CHIUSA = "CHIUSA", "Chiusa"
        ANNULLATA = "ANNULLATA", "Annullata"

    class Origine(models.TextChoices):
        ANOMALIA = "ANOMALIA", "Anomalia / NC"
        CMM = "CMM", "Controllo dimensionale (CMM)"
        CLIENTE = "CLIENTE", "Richiesta del cliente"
        NUOVO_PN = "NUOVO_PN", "Nuovo P/N da programma esistente"
        MIGLIORIA = "MIGLIORIA", "Miglioria di processo"
        ALTRO = "ALTRO", "Altro"

    class Priorita(models.TextChoices):
        NORMALE = "NORMALE", "Normale"
        URGENTE = "URGENTE", "Urgente"

    class Esito(models.TextChoices):
        CONFORME = "CONFORME", "Conforme"
        NON_CONFORME = "NON_CONFORME", "Non conforme"

    STATI_APERTI = (Stato.BOZZA, Stato.DA_ESEGUIRE, Stato.DA_VERIFICARE)

    numero = models.CharField(max_length=20, unique=True)
    anno = models.PositiveSmallIntegerField()
    progressivo = models.PositiveIntegerField()
    stato = models.CharField(max_length=14, choices=Stato.choices, default=Stato.BOZZA, db_index=True)
    priorita = models.CharField(max_length=8, choices=Priorita.choices, default=Priorita.NORMALE)
    origine = models.CharField(max_length=10, choices=Origine.choices, default=Origine.ALTRO, db_index=True)

    # Articolo (intestazione del MOD.003)
    pn = models.CharField("Articolo (P/N)", max_length=100, db_index=True)
    denominazione = models.CharField(max_length=200, blank=True, default="")
    esponente = models.CharField("ESP", max_length=20, blank=True, default="")
    op_titolo = models.CharField("OP", max_length=100, blank=True, default="")
    macchina = models.CharField(max_length=100, blank=True, default="")

    # Tipologia modifica (una o più)
    mod_attrezzatura = models.BooleanField("Attrezzatura / Utensili", default=False)
    mod_programma = models.BooleanField("Programma", default=False)
    mod_ciclo = models.BooleanField("Ciclo – n° fasi", default=False)
    attrezzatura = models.ForeignKey(
        "attrezzature.Attrezzatura", on_delete=models.SET_NULL, null=True, blank=True, related_name="smo",
    )
    utensili = models.CharField("Attrezzatura / utensili", max_length=300, blank=True, default="")
    # Disponibilità dell'attrezzatura prima dell'emissione: alla chiusura (o all'annullo) torna questa (smo/attrezzatura.py).
    attrezzatura_disp_prima = models.CharField(max_length=40, blank=True, default="", editable=False)
    programma = models.CharField("Programma", max_length=120, blank=True, default="")
    programma_origine = models.CharField("Programma di origine", max_length=120, blank=True, default="",
                                         help_text="Solo se il programma nasce dalla copia di un altro (MT CN 02 §6.1.5).")
    revisione_prima = models.CharField("Revisione prima", max_length=20, blank=True, default="")
    revisione_dopo = models.CharField("Revisione dopo", max_length=20, blank=True, default="")
    ciclo_fasi = models.CharField("Ciclo – n° fasi", max_length=200, blank=True, default="")

    motivazione = models.TextField("Motivazione modifica")
    descrizione = models.TextField("Descrizione modifica")
    metodo_controllo = models.TextField("Metodo di controllo", blank=True, default="")
    note = models.TextField(blank=True, default="")

    # Collegamenti con Gestione anomalie e Controllo dimensionale
    # ``nc`` e ``nc_azione``: sezione NC tolta il 22/12/2026, colonne tenute fino alla rimozione delle tabelle.
    nc = models.ForeignKey("anomalie.AnomaliaNC", on_delete=models.SET_NULL, null=True, blank=True, related_name="smo")
    nc_azione = models.ForeignKey("anomalie.AnomaliaNCAzione", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="smo")
    cmm_programma = models.CharField("Programma CMM", max_length=200, blank=True, default="")
    cmm_quota = models.CharField("Quota CMM", max_length=230, blank=True, default="",
                                 help_text="chiave|nominale, come le note sulle quote.")

    # Firme e tempi
    redattore = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    # Nominativi fissati al momento della firma: restano anche se l'utente cambia nome o viene tolto.
    redattore_nome = models.CharField(max_length=200, blank=True, default="")
    creata_il = models.DateTimeField(auto_now_add=True)
    emessa_il = models.DateTimeField(null=True, blank=True)
    scadenza = models.DateField(null=True, blank=True, db_index=True)
    esecutore = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="+", help_text="Chi deve eseguire (es. CAM specialist).")
    presa_il = models.DateTimeField(null=True, blank=True)
    eseguita_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    eseguita_il = models.DateTimeField(null=True, blank=True)
    eseguita_da_nome = models.CharField(max_length=200, blank=True, default="")
    esito_esecuzione = models.TextField("Cosa è stato fatto", blank=True, default="")
    verificata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="+")
    verificata_il = models.DateTimeField(null=True, blank=True)
    verificata_da_nome = models.CharField(max_length=200, blank=True, default="")
    esito_verifica = models.CharField(max_length=14, choices=Esito.choices, blank=True, default="")
    note_verifica = models.TextField(blank=True, default="")
    n_respinte = models.PositiveSmallIntegerField(default=0)
    annullata_motivo = models.TextField(blank=True, default="")
    modificata_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-anno", "-progressivo"]
        constraints = [models.UniqueConstraint(fields=["anno", "progressivo"], name="smo_anno_progressivo_unico")]
        indexes = [models.Index(fields=["stato", "scadenza"]), models.Index(fields=["pn", "stato"])]
        verbose_name = "Scheda modifica lavorazione (SMO)"
        verbose_name_plural = "Schede modifica lavorazione (SMO)"

    def __str__(self) -> str:
        return self.numero

    @property
    def tipologie(self) -> list[str]:
        out = []
        if self.mod_attrezzatura:
            out.append("Attrezzatura")
        if self.mod_programma:
            out.append("Programma")
        if self.mod_ciclo:
            out.append("Ciclo")
        return out

    @property
    def aperta(self) -> bool:
        return self.stato in self.STATI_APERTI

    @property
    def scaduta(self) -> bool:
        return bool(self.scadenza and self.stato in (self.Stato.DA_ESEGUIRE, self.Stato.DA_VERIFICARE)
                    and self.scadenza < timezone.localdate())

    @property
    def urgente(self) -> bool:
        return self.priorita == self.Priorita.URGENTE

    @property
    def nome_redattore(self) -> str:
        return self.redattore_nome or nome_utente(self.redattore)

    @property
    def nome_esecutore(self) -> str:
        return nome_utente(self.esecutore)

    @property
    def nome_eseguita_da(self) -> str:
        return self.eseguita_da_nome or nome_utente(self.eseguita_da)

    @property
    def nome_verificata_da(self) -> str:
        return self.verificata_da_nome or nome_utente(self.verificata_da)

    # ── Più programmi per una SMO (n.50): ``SmoProgramma``; la riga 0 è la copia dei campi qui sopra ──

    _CAMPI_PROGRAMMA = ("programma", "programma_origine", "revisione_prima", "revisione_dopo")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        campi = kwargs.get("update_fields")
        if campi is None or set(campi) & set(self._CAMPI_PROGRAMMA):
            self.allinea_primo_programma()

    def allinea_primo_programma(self) -> None:
        """La riga 0 di ``programmi`` segue i campi programma/revisione della SMO (chi legge solo quelli resta giusto)."""
        valori = {c: getattr(self, c) or "" for c in self._CAMPI_PROGRAMMA}
        if valori["programma"] or valori["revisione_prima"] or valori["revisione_dopo"] or valori["programma_origine"]:
            SmoProgramma.objects.update_or_create(smo=self, ordine=0, defaults=valori)
        else:
            SmoProgramma.objects.filter(smo=self, ordine=0).delete()
        self.__dict__.pop("elenco_programmi", None)

    @cached_property
    def elenco_programmi(self) -> list:
        """Tutti i programmi della SMO, il primo per primo (usa il prefetch di ``programmi`` se c'è)."""
        return sorted(self.programmi.all(), key=lambda p: p.ordine)

    @property
    def programmi_testo(self) -> str:
        """«PRG-A R0 → R1 · PRG-B R2» per elenchi, export e ricerca AI."""
        return " · ".join(p.testo for p in self.elenco_programmi) or self.programma


class SmoProgramma(models.Model):
    """Un programma modificato dalla SMO. Riga 0 = ``SchedaModifica.programma`` & c. (sincronizzata al salvataggio);
    dalla 1 in poi gli altri programmi con la stessa modifica. Una revisione per riga, firme uniche della SMO."""

    smo = models.ForeignKey(SchedaModifica, on_delete=models.CASCADE, related_name="programmi")
    ordine = models.PositiveSmallIntegerField(default=0)
    programma = models.CharField("Programma", max_length=120, blank=True, default="")
    programma_origine = models.CharField("Programma di origine", max_length=120, blank=True, default="")
    revisione_prima = models.CharField("Revisione prima", max_length=20, blank=True, default="")
    revisione_dopo = models.CharField("Revisione dopo", max_length=20, blank=True, default="")

    class Meta:
        ordering = ("smo", "ordine")
        verbose_name = "Programma della SMO"
        verbose_name_plural = "Programmi della SMO"
        constraints = [models.UniqueConstraint(fields=("smo", "ordine"), name="smo_programma_ordine_unico")]
        indexes = [models.Index(fields=("programma",), name="smo_programma_nome_idx")]

    def __str__(self) -> str:
        return self.programma

    @property
    def testo(self) -> str:
        rev = ""
        if self.revisione_prima or self.revisione_dopo:
            rev = f" {self.revisione_prima or '?'}" + (f" → {self.revisione_dopo}" if self.revisione_dopo else "")
        return f"{self.programma}{rev}" + (f" (da {self.programma_origine})" if self.programma_origine else "")


class SmoEvento(models.Model):
    class Tipo(models.TextChoices):
        CREATA = "CREATA", "Creata"
        MODIFICATA = "MODIFICATA", "Modificata"
        EMESSA = "EMESSA", "Emessa"
        ASSEGNATA = "ASSEGNATA", "Assegnata"
        PRESA = "PRESA", "Presa in carico"
        ESEGUITA = "ESEGUITA", "Eseguita"
        VERIFICATA = "VERIFICATA", "Verificata e chiusa"
        RESPINTA = "RESPINTA", "Respinta dal controllo"
        ANNULLATA = "ANNULLATA", "Annullata"
        ALLEGATO = "ALLEGATO", "Allegato"

    # PROTECT: una SMO con la sua cronologia non si cancella (né dall'admin): si annulla.
    smo = models.ForeignKey(SchedaModifica, on_delete=models.PROTECT, related_name="eventi")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    testo = models.TextField(blank=True, default="")
    utente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    utente_nome = models.CharField(max_length=200, blank=True, default="")
    il = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-il", "-id"]
        verbose_name = "Evento SMO"
        verbose_name_plural = "Eventi SMO"

    def __str__(self) -> str:
        return f"{self.smo_id} {self.tipo}"

    @property
    def nome_utente(self) -> str:
        return self.utente_nome or nome_utente(self.utente)


class SmoAllegato(models.Model):
    smo = models.ForeignKey(SchedaModifica, on_delete=models.CASCADE, related_name="allegati")
    file = models.FileField(upload_to=upload_to_smo, storage=_allegati_storage, max_length=400)
    nome = models.CharField(max_length=255)
    size = models.PositiveIntegerField(default=0)
    mime = models.CharField(max_length=100, blank=True, default="")
    caricato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    caricato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-caricato_il", "-id"]
        verbose_name = "Allegato SMO"
        verbose_name_plural = "Allegati SMO"

    def __str__(self) -> str:
        return self.nome


class SmoImpostazioni(models.Model):
    """Una sola riga: ruoli che firmano le tre caselle, scadenze proposte, email."""

    giorni_scadenza = models.PositiveSmallIntegerField(
        "Giorni per eseguire (priorità normale)", default=7,
        help_text="Scadenza proposta all'emissione, in giorni di calendario.")
    giorni_scadenza_urgente = models.PositiveSmallIntegerField("Giorni per eseguire (urgente)", default=2)
    # Chi firma ogni casella del MOD.003: chi ricopre oggi uno dei ruoli del catalogo dell'anagrafica.
    ruoli_redattore = models.ManyToManyField(
        "anagrafica.RuoloOperativo", blank=True, related_name="+", verbose_name="Redattore",
        help_text="Chi scrive ed emette la SMO (es. IN1, capocommessa).")
    ruoli_esecutore = models.ManyToManyField(
        "anagrafica.RuoloOperativo", blank=True, related_name="+", verbose_name="Esecutore",
        help_text="Chi esegue la modifica (es. IN2, Tooling Specialist, CAM).")
    ruoli_verificatore = models.ManyToManyField(
        "anagrafica.RuoloOperativo", blank=True, related_name="+", verbose_name="CQU",
        help_text="Chi verifica e chiude, o respinge (controllo qualità).")
    avvisi_email = models.BooleanField("Manda anche l'email oltre alla notifica nel portale", default=True)
    # Ultima lettura dell'archivio cartaceo (``smo/archivio.py``).
    archivio_letto_il = models.DateTimeField(null=True, blank=True, editable=False)
    archivio_esito = models.TextField(blank=True, default="", editable=False)
    # Ultima lettura con l'AI delle schede cartacee (``smo/lettura_ai.py``).
    ai_letto_il = models.DateTimeField(null=True, blank=True, editable=False)
    ai_esito = models.TextField(blank=True, default="", editable=False)
    # Acceso da «Leggi con l'AI», spento quando non restano schede: la ripresa ogni 15 minuti (``smo.tasks.riprendi_ai``)
    # fa ripartire un giro interrotto.
    ai_continua = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name = "Impostazioni SMO"

    def __str__(self) -> str:
        return "Impostazioni SMO"

    @classmethod
    def attuali(cls) -> "SmoImpostazioni":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


def upload_to_firma(instance, filename: str) -> str:
    return f"smo_firme/{instance.smo_id}/{instance.casella.lower()}_{timezone.now():%Y%m%d%H%M%S}.png"


def _firme_storage():
    from timbri.storage import PrivateTimbriStorage

    return PrivateTimbriStorage()


class SmoFirma(models.Model):
    """Una firma apposta su una casella del MOD.003 con un'immagine del Registro timbri di chi firma.

    Le immagini sono copiate qui: la firma resta anche se poi il timbro viene ritirato. Dopo un
    respingimento del CQU la firma dell'esecutore resta nello storico (``giro`` 1, 2, …) e la nuova
    esecuzione ne aggiunge un'altra.
    """

    class Casella(models.TextChoices):
        REDATTORE = "REDATTORE", "Redattore"
        ESECUTORE = "ESECUTORE", "Esecutore"
        CQU = "CQU", "CQU"

    smo = models.ForeignKey(SchedaModifica, on_delete=models.PROTECT, related_name="firme")
    casella = models.CharField(max_length=10, choices=Casella.choices)
    giro = models.PositiveSmallIntegerField(default=1)
    firmata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    nome_firmatario = models.CharField(max_length=200)
    ruolo = models.ForeignKey("anagrafica.RuoloOperativo", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="+")
    ruolo_etichetta = models.CharField(max_length=120, blank=True, default="")
    registro = models.ForeignKey("timbri.RegistroTimbro", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="+")
    codice_timbro = models.CharField(max_length=120, blank=True, default="")
    variante = models.CharField(max_length=14, blank=True, default="")
    immagine_firma = models.FileField(upload_to=upload_to_firma, storage=_firme_storage, blank=True)
    immagine_timbro = models.FileField(upload_to=upload_to_firma, storage=_firme_storage, blank=True)
    conferma = models.CharField(max_length=10, blank=True, default="")
    ip = models.GenericIPAddressField(null=True, blank=True)
    firmata_il = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["firmata_il", "id"]
        verbose_name = "Firma SMO"
        verbose_name_plural = "Firme SMO"

    def __str__(self) -> str:
        return f"{self.smo_id} {self.casella} {self.nome_firmatario}"


class SmoCartacea(models.Model):
    """Una SMO cartacea scansionata nell'archivio dei disegni (``settings.SMO_ARCHIVIO_CARTACEO_ROOT``).

    Solo dati certi, ricavati dal percorso e dal file: P/N = nome della cartella, programma = nome del file
    quando segue lo schema dei programmi (es. ``DM3-0112-R0-2``), data e dimensione del file sulla share.
    Quello che non si ricava con certezza va in ``problemi`` (elenco «Da controllare»), mai in un campo. Il
    contenuto scritto a mano lo propone l'AI (``proposta``) e lo conferma una persona trascrivendo la scheda.
    """

    class Tipo(models.TextChoices):
        CARTELLA_SMO = "smo", "Cartella SMO del P/N (PDF)"
        STORICA = "storica", "Scheda storica <P/N>_SMO"

    percorso = models.CharField(max_length=440, unique=True, help_text="Relativo alla radice dell'archivio.")
    pn = models.CharField("P/N (cartella)", max_length=100, db_index=True)
    nome_file = models.CharField(max_length=255)
    tipo = models.CharField(max_length=8, choices=Tipo.choices, default=Tipo.CARTELLA_SMO)
    programma = models.CharField("Programma (dal nome del file)", max_length=120, blank=True, default="",
                                 db_index=True)
    dimensione = models.BigIntegerField(default=0)
    data_file = models.DateTimeField("Data del file sulla share", null=True, blank=True)
    pagine = models.PositiveSmallIntegerField(null=True, blank=True)
    # Lettura OCR dell'intestazione stampata «Scheda modifica lavorazioni»: None = non provata.
    intestazione_letta = models.BooleanField(null=True, blank=True)
    problemi = models.TextField(blank=True, default="", help_text="Un motivo per riga: va controllato a mano.")
    presente = models.BooleanField(default=True, help_text="False se all'ultima lettura il file non c'era più.")
    trovata_il = models.DateTimeField(auto_now_add=True)
    controllata_il = models.DateTimeField(null=True, blank=True)

    # Lettura con l'AI (modello di visione interno): solo una PROPOSTA, mai un dato. Diventa una SMO del
    # portale (``scheda``) quando una persona l'ha confrontata con la scansione e salvata («Trascrivi»).
    proposta = models.JSONField("Proposta dell'AI", default=dict, blank=True)
    proposta_modello = models.CharField(max_length=80, blank=True, default="")
    proposta_il = models.DateTimeField(null=True, blank=True)
    proposta_errore = models.TextField(blank=True, default="")
    aperta_carta = models.BooleanField(
        "Aperta sulla carta", default=False,
        help_text="Dalla proposta dell'AI: modulo Rev. 3 senza firma del CQU. In «Da trascrivere» vengono prima.")
    testo_ai = models.TextField("Testo letto dall'AI (non controllato)", blank=True, default="",
                                help_text="I campi della proposta in una riga, per la ricerca nell'archivio.")
    scheda = models.OneToOneField(SchedaModifica, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="cartacea", help_text="La SMO del portale trascritta da questa scansione.")
    trascritta_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="+")
    trascritta_il = models.DateTimeField(null=True, blank=True)
    scartata_motivo = models.CharField("Non da trascrivere", max_length=300, blank=True, default="",
                                       help_text="Es. non è una SMO, scansione illeggibile, doppione.")

    class Meta:
        ordering = ["pn", "nome_file"]
        verbose_name = "SMO cartacea"
        verbose_name_plural = "SMO cartacee"

    def __str__(self) -> str:
        return self.percorso

    @property
    def elenco_problemi(self) -> list[str]:
        return [r for r in self.problemi.splitlines() if r.strip()]

class SmoAnomalia(models.Model):
    """Anomalia (riga legacy ``anomalie``, niente FK: tabella non gestita da Django) da cui nasce la SMO.

    Una SMO può valere per più anomalie dello stesso OP (stesso difetto su più S/N). OP e S/N sono fissati
    alla creazione: restano anche se l'anomalia viene poi spostata o tagliata.
    """

    smo = models.ForeignKey(SchedaModifica, on_delete=models.CASCADE, related_name="anomalie")
    anomalia_id = models.IntegerField(db_index=True)
    op_titolo = models.CharField(max_length=100, blank=True, default="")
    seriale = models.CharField(max_length=200, blank=True, default="")
    collegata_il = models.DateTimeField(auto_now_add=True)
    collegata_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    # Quando, alla chiusura conforme, è stata registrata nell'anomalia l'azione effettuata e avvisato il capocommessa.
    chiusura_registrata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["anomalia_id"]
        constraints = [models.UniqueConstraint(fields=["smo", "anomalia_id"], name="smo_anomalia_unica")]
        verbose_name = "Anomalia della SMO"
        verbose_name_plural = "Anomalie delle SMO"

    def __str__(self) -> str:
        return f"{self.smo_id} ← anomalia {self.anomalia_id}"
