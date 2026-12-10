from __future__ import annotations

import datetime

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class ChecklistTaskTemplate(models.Model):
    """Mansione riutilizzabile del template di chiusura (configurazione)."""

    ordine = models.PositiveIntegerField(default=100)
    descrizione = models.TextField()
    # Reparto preso dal catalogo di anagrafica e non più testo libero: le
    # etichette scritte a mano non sono agganciabili a nulla (stesso reparto
    # scritto in tre modi = tre reparti diversi per chi legge la checklist).
    reparto = models.ForeignKey(
        "anagrafica.Reparto",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checklist_task_templates",
        verbose_name="Reparto",
    )
    responsabile = models.ForeignKey(
        "core.AnagraficaDipendente",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checklist_task_templates",
        help_text="Dipendente che dovrà eseguire e confermare la mansione a ogni chiusura.",
    )
    vice_responsabili = models.ManyToManyField(
        "core.AnagraficaDipendente",
        blank=True,
        related_name="checklist_task_templates_vice",
        verbose_name="Vice responsabili",
        help_text=(
            "Sostituti che possono eseguire e confermare la mansione quando il "
            "responsabile è assente. Se ne possono indicare più di uno."
        ),
    )
    attivo = models.BooleanField(default=True)
    note = models.TextField(blank=True, default="")
    creato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    creato_il = models.DateTimeField(auto_now_add=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "id"]
        verbose_name = "Mansione checklist chiusura"
        verbose_name_plural = "Mansioni checklist chiusura"

    def __str__(self) -> str:
        return f"[{self.ordine}] {self.descrizione[:60]}"


class ChiusuraEvento(models.Model):
    """Occorrenza storicizzata di una chiusura aziendale (es. ferie estive 2026)."""

    STATO_APERTA = "aperta"
    STATO_CHIUSA = "chiusa"
    STATO_CHOICES = [
        (STATO_APERTA, "Aperta"),
        (STATO_CHIUSA, "Chiusa / archiviata"),
    ]

    nome = models.CharField(max_length=200)
    data_inizio = models.DateField()
    data_fine = models.DateField(null=True, blank=True)
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_APERTA, db_index=True)
    note = models.TextField(blank=True, default="")
    creato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    creato_il = models.DateTimeField(auto_now_add=True)
    # Quando l'ultima voce viene confermata l'evento si archivia da solo e parte la
    # mail di completamento (con il PDF) ai destinatari scelti qui.
    avvisa_creatore = models.BooleanField(
        "Avvisa chi ha creato la chiusura", default=True,
    )
    avvisa_coinvolti = models.BooleanField(
        "Avvisa tutti i responsabili e i vice", default=True,
    )
    completata_il = models.DateTimeField(null=True, blank=True)
    # Chi altro riceve la mail di completamento: persone dell'anagrafica (direzione,
    # HSE…) e indirizzi liberi (caselle condivise), oltre alle due caselle sopra.
    avvisa_altri = models.ManyToManyField(
        "core.AnagraficaDipendente", blank=True, related_name="checklist_eventi_avvisati",
        verbose_name="Altre persone da avvisare a checklist completa",
    )
    avvisa_indirizzi = models.TextField(
        "Altri indirizzi email", blank=True, default="",
        help_text="Caselle condivise o esterne, una per riga o separate da virgola.",
    )
    # Promemoria automatici prima dell'inizio: prima le soglie erano fisse nel codice.
    promemoria_attivi = models.BooleanField("Promemoria automatici", default=True)
    promemoria_giorni = models.CharField(
        "Giorni prima dell'inizio", max_length=40, default="7,3,1,0",
        help_text="Numeri separati da virgola: 0 = il giorno stesso.",
    )
    promemoria_ai_vice = models.BooleanField(
        "Mandali anche ai vice", default=False,
        help_text="Di norma il promemoria va solo al responsabile.",
    )

    class Meta:
        ordering = ["-data_inizio", "-id"]
        verbose_name = "Evento chiusura aziendale"
        verbose_name_plural = "Eventi chiusura aziendale"
        constraints = [
            models.CheckConstraint(
                condition=Q(data_fine__isnull=True) | Q(data_fine__gte=F("data_inizio")),
                name="co_evento_data_fine_gte_data_inizio",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.nome} ({self.data_inizio:%d/%m/%Y})"

    @property
    def is_chiusa(self) -> bool:
        return self.stato == self.STATO_CHIUSA

    # Le tre proprietà sotto leggono l'annotazione preparata da
    # ``services.eventi_con_progresso`` quando c'è (liste: una query in tutto) e
    # ricadono sul conteggio puntuale quando non c'è (dettaglio, chiamanti terzi).

    @property
    def giorni_promemoria(self) -> list[int]:
        """Le soglie del promemoria come numeri, dalla più lontana; le voci non valide si scartano."""
        giorni = set()
        for pezzo in (self.promemoria_giorni or "").replace(";", ",").split(","):
            pezzo = pezzo.strip()
            if pezzo.isdigit() and int(pezzo) <= 60:
                giorni.add(int(pezzo))
        return sorted(giorni, reverse=True)

    @property
    def indirizzi_extra(self) -> list[str]:
        import re
        return [i for i in re.split(r"[\s,;]+", self.avvisa_indirizzi or "") if "@" in i]

    @property
    def voci_totali(self) -> int:
        annotato = getattr(self, "n_voci_totali", None)
        return annotato if annotato is not None else self.voci.count()

    @property
    def voci_confermate(self) -> int:
        annotato = getattr(self, "n_voci_confermate", None)
        return annotato if annotato is not None else self.voci.filter(confermato=True).count()

    @property
    def percentuale_completamento(self) -> int:
        totali = self.voci_totali
        if not totali:
            return 0
        return round(self.voci_confermate * 100 / totali)


class ChiusuraVoce(models.Model):
    """Istanza di una mansione per un evento di chiusura specifico (snapshot editabile)."""

    # Come si è chiusa la voce. ``confermato`` resta il solo segnale di «voce chiusa»
    # (conteggi, promemoria, archiviazione automatica); l'esito dice in che modo.
    ESITO_FATTA = "fatta"
    ESITO_AL_POSTO = "al_posto"
    ESITO_NON_SERVE = "non_serve"
    ESITO_CHOICES = [
        (ESITO_FATTA, "Fatta"),
        (ESITO_AL_POSTO, "Fatta da un collega"),
        (ESITO_NON_SERVE, "Non serve questa volta"),
    ]

    evento = models.ForeignKey(ChiusuraEvento, on_delete=models.CASCADE, related_name="voci")
    template = models.ForeignKey(
        ChecklistTaskTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="voci_generate",
    )
    ordine = models.PositiveIntegerField(default=100)
    descrizione = models.TextField()
    responsabile = models.ForeignKey(
        "core.AnagraficaDipendente",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checklist_voci_assegnate",
    )
    # Copiati dal template alla generazione, poi editabili sull'evento: come per
    # ``descrizione`` e ``responsabile``, la voce è uno snapshot: cambiare i vice
    # in configurazione non deve riscrivere le chiusure già in corso.
    vice_responsabili = models.ManyToManyField(
        "core.AnagraficaDipendente",
        blank=True,
        related_name="checklist_voci_vice",
        verbose_name="Vice responsabili",
        help_text="Chi può confermare al posto del responsabile se è assente.",
    )
    confermato = models.BooleanField(default=False)
    confermato_da = models.ForeignKey(
        "core.AnagraficaDipendente", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    confermato_il = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    esito = models.CharField(
        "Esito", max_length=12, choices=ESITO_CHOICES, default=ESITO_FATTA,
        help_text="Fatta dal responsabile o dal vice, fatta da un collega al suo posto, oppure non necessaria per questa chiusura.",
    )
    # «Da fare il:» (n.80-81, il cancello rimasto chiuso il sabato mattina): giorno e ora entro cui la voce va
    # fatta. Promemoria la mattina, sollecito e ALLARME se non è confermata dopo l'orario (ChecklistImpostazioni).
    da_fare_il = models.DateField("Da fare il", null=True, blank=True)
    entro_le = models.TimeField(
        "Entro le", null=True, blank=True,
        help_text="Facoltativo: senza ora vale l'ora indicata nelle impostazioni della checklist.",
    )
    promemoria_il = models.DateTimeField(null=True, blank=True, editable=False)
    sollecito_il = models.DateTimeField(null=True, blank=True, editable=False)
    allarme_il = models.DateTimeField("Ultimo allarme", null=True, blank=True, editable=False)
    allarmi_n = models.PositiveSmallIntegerField("Allarmi mandati", default=0, editable=False)

    class Meta:
        ordering = ["ordine", "id"]
        verbose_name = "Voce checklist chiusura"
        verbose_name_plural = "Voci checklist chiusura"
        constraints = [
            # Una mansione del template compare una volta sola per evento: se la
            # generazione parte due volte (doppio click, richieste concorrenti) il
            # database rifiuta il doppione invece di sdoppiare la checklist. Le voci
            # aggiunte a mano hanno ``template`` NULL e restano fuori dal vincolo —
            # da cui l'indice filtrato, necessario anche perché su SQL Server un
            # indice unique considera uguali fra loro tutti i NULL.
            models.UniqueConstraint(
                fields=["evento", "template"],
                condition=Q(template__isnull=False),
                name="co_voce_unica_per_evento_e_template",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.evento.nome} - [{self.ordine}] {self.descrizione[:60]}"

    def puo_confermare(self, dipendente) -> bool:
        """Chi può spuntare la voce: il responsabile o uno dei suoi vice.

        Il vice vede e conferma sempre, senza che il portale debba stabilire se
        il responsabile sia davvero assente: l'assenza qui è un fatto operativo
        (ferie, malattia, turno) e la tracciabilità resta comunque piena, perché
        ``confermato_da`` registra chi ha agito davvero.
        """
        if dipendente is None:
            return False
        if self.responsabile_id and self.responsabile_id == dipendente.pk:
            return True
        return self.vice_responsabili.filter(pk=dipendente.pk).exists()

    @property
    def non_serve(self) -> bool:
        return self.confermato and self.esito == self.ESITO_NON_SERVE

    @property
    def descrizione_esito(self) -> str:
        """Riga «chi e quando» di una voce chiusa, uguale in tutte le pagine (nota esclusa)."""
        if not self.confermato:
            return ""
        chi = str(self.confermato_da) if self.confermato_da_id else "—"
        quando = timezone.localtime(self.confermato_il).strftime("%d/%m/%Y %H:%M") if self.confermato_il else "—"
        if self.esito == self.ESITO_NON_SERVE:
            return f"Non serve questa volta · segnata da {chi} il {quando}"
        if self.esito == self.ESITO_AL_POSTO:
            return f"Fatta da {chi} al posto di {self.responsabile or 'nessun responsabile'} il {quando}"
        return f"Confermata da {chi} il {quando}"

    def conferma(self, dipendente, note: str = "", esito: str = ESITO_FATTA) -> None:
        self.confermato = True
        self.confermato_da = dipendente
        self.confermato_il = timezone.now()
        self.esito = esito
        if note:
            self.note = note
        self.save(update_fields=["confermato", "confermato_da", "confermato_il", "note", "esito"])

    def scadenza(self, cfg=None):
        """Momento entro cui va fatta (data + ora, o l'ora di riserva delle impostazioni) oppure None."""
        if not self.da_fare_il:
            return None
        import datetime as _dt

        cfg = cfg or ChecklistImpostazioni.carica()
        ora = self.entro_le or cfg.ora_se_manca
        return timezone.make_aware(_dt.datetime.combine(self.da_fare_il, ora), timezone.get_current_timezone())

    def in_ritardo(self, adesso=None, cfg=None) -> bool:
        if self.confermato:
            return False
        limite = self.scadenza(cfg)
        return bool(limite and (adesso or timezone.now()) > limite)

    def azzera_avvisi_scadenza(self) -> None:
        """Data o ora cambiate: promemoria, sollecito e allarme ripartono dalla nuova scadenza."""
        self.promemoria_il = self.sollecito_il = self.allarme_il = None
        self.allarmi_n = 0

    def annulla_conferma(self) -> None:
        self.confermato = False
        self.confermato_da = None
        self.confermato_il = None
        self.esito = self.ESITO_FATTA
        self.save(update_fields=["confermato", "confermato_da", "confermato_il", "esito"])


class ChiusuraProposta(models.Model):
    """Proposta di aggiunta di una voce alla checklist, inviata da un responsabile."""

    STATO_IN_ATTESA = "in_attesa"
    STATO_APPROVATA = "approvata"
    STATO_RIFIUTATA = "rifiutata"
    STATO_CHOICES = [
        (STATO_IN_ATTESA, "In attesa"),
        (STATO_APPROVATA, "Approvata"),
        (STATO_RIFIUTATA, "Rifiutata"),
    ]

    evento = models.ForeignKey(
        ChiusuraEvento, on_delete=models.SET_NULL, null=True, blank=True, related_name="proposte",
    )
    descrizione = models.TextField()
    responsabile_suggerito = models.ForeignKey(
        "core.AnagraficaDipendente", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    proposto_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="checklist_proposte",
    )
    proposto_il = models.DateTimeField(auto_now_add=True)
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_IN_ATTESA, db_index=True)
    note_admin = models.TextField(blank=True, default="")
    aggiungi_al_template = models.BooleanField(
        default=False, help_text="Se approvata, crea anche una mansione permanente in configurazione.",
    )
    gestito_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    gestito_il = models.DateTimeField(null=True, blank=True)
    voce_generata = models.ForeignKey(
        ChiusuraVoce, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    template_generato = models.ForeignKey(
        ChecklistTaskTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-proposto_il"]
        verbose_name = "Proposta voce checklist chiusura"
        verbose_name_plural = "Proposte voci checklist chiusura"

    def __str__(self) -> str:
        return f"Proposta #{self.pk} ({self.stato}): {self.descrizione[:60]}"


class ChecklistImpostazioni(models.Model):
    """Impostazioni della checklist (una sola riga): promemoria, sollecito e ALLARME delle voci con «Da fare il»."""

    scadenze_attive = models.BooleanField(
        "Avvisi delle voci con una data", default=True,
        help_text="Promemoria la mattina, sollecito e allarme dopo l'orario per le voci con «Da fare il».",
    )
    ora_promemoria = models.TimeField("Promemoria del giorno alle", default=datetime.time(7, 0))
    ora_se_manca = models.TimeField(
        "Ora da usare se la voce ha solo il giorno", default=datetime.time(12, 0),
        help_text="Sollecito e allarme si contano da quest'ora quando «Entro le» è vuoto.",
    )
    sollecito_dopo_min = models.PositiveIntegerField(
        "Sollecito dopo (minuti dall'orario)", default=60,
        help_text="Voce non confermata: sollecito a responsabile e vice.",
    )
    allarme_dopo_min = models.PositiveIntegerField(
        "ALLARME dopo (minuti dall'orario)", default=240,
        help_text="Voce ancora non confermata: ALLARME (mail con fascia rossa, notifica, avviso rosso in tutte le pagine, Teams).",
    )
    allarme_ripeti_min = models.PositiveIntegerField(
        "Ripeti l'allarme ogni (minuti)", default=30, help_text="0 = una volta sola.",
    )
    allarme_max = models.PositiveSmallIntegerField(
        "Allarmi al massimo per voce", default=8,
        help_text="Poi l'allarme resta solo nell'avviso rosso del portale fino alla conferma.",
    )
    allarme_al_creatore = models.BooleanField("ALLARME anche a chi ha creato la chiusura", default=True)
    allarme_altri = models.ManyToManyField(
        "core.AnagraficaDipendente", blank=True, related_name="+",
        verbose_name="ALLARME anche a queste persone",
    )
    allarme_indirizzi = models.TextField(
        "ALLARME anche a questi indirizzi", blank=True, default="",
        help_text="Caselle condivise o esterne, una per riga o separate da virgola.",
    )
    teams_endpoint = models.ForeignKey(
        "automazioni.AutomationDeliveryEndpoint", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="Flusso Teams per l'allarme", help_text="Flusso di Automazioni: un messaggio a ogni destinatario dell'allarme.",
    )
    telegram_attivo = models.BooleanField(
        "ALLARME anche su Telegram", default=False,
        help_text="Solo invio, nel gruppo del .env (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID). Il testo esce dall'azienda: "
                  "solo la voce e l'orario, mai nomi di persone.",
    )
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Impostazioni checklist"
        verbose_name_plural = "Impostazioni checklist"

    def __str__(self) -> str:
        return "Impostazioni checklist"

    @classmethod
    def carica(cls) -> "ChecklistImpostazioni":
        obj = cls.objects.order_by("pk").first()
        return obj or cls.objects.create()


class ChiusuraInvio(models.Model):
    """Registro delle mail partite per una chiusura: chi, quando, perché, com'è andata.

    Prima l'esito restava solo nel messaggio a video di chi premeva il pulsante
    (e i promemoria automatici non lasciavano traccia visibile): qui chi gestisce
    vede a chi è arrivato cosa e chi non ha un indirizzo.
    """

    TIPO_INVITO = "invito"
    TIPO_SOLLECITO = "sollecito"
    TIPO_PROMEMORIA = "promemoria"
    TIPO_COMPLETAMENTO = "completamento"
    TIPO_VOCE_PROMEMORIA = "voce_prom"
    TIPO_VOCE_SOLLECITO = "voce_soll"
    TIPO_ALLARME = "allarme"
    TIPO_CHOICES = [
        (TIPO_INVITO, "Invito con il link"),
        (TIPO_SOLLECITO, "Sollecito a mano"),
        (TIPO_PROMEMORIA, "Promemoria automatico"),
        (TIPO_COMPLETAMENTO, "Checklist completata"),
        (TIPO_VOCE_PROMEMORIA, "Promemoria del giorno (voce con data)"),
        (TIPO_VOCE_SOLLECITO, "Sollecito dopo l'orario"),
        (TIPO_ALLARME, "ALLARME: voce non confermata"),
    ]
    ESITO_INVIATA = "inviata"
    ESITO_SENZA_INDIRIZZO = "senza_indirizzo"
    ESITO_ERRORE = "errore"
    ESITO_CHOICES = [
        (ESITO_INVIATA, "Inviata"),
        (ESITO_SENZA_INDIRIZZO, "Senza indirizzo: solo campanella"),
        (ESITO_ERRORE, "Non partita (errore del server di posta)"),
    ]

    evento = models.ForeignKey(ChiusuraEvento, on_delete=models.CASCADE, related_name="invii")
    tipo = models.CharField(max_length=14, choices=TIPO_CHOICES)
    destinatario = models.CharField(max_length=200, blank=True, default="")
    indirizzo = models.CharField(max_length=254, blank=True, default="")
    esito = models.CharField(max_length=16, choices=ESITO_CHOICES, default=ESITO_INVIATA)
    n_voci = models.PositiveIntegerField(default=0)
    inviata_il = models.DateTimeField(default=timezone.now, db_index=True)
    inviata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-inviata_il", "-id"]
        verbose_name = "Mail inviata (checklist chiusura)"
        verbose_name_plural = "Mail inviate (checklist chiusura)"

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} → {self.destinatario or self.indirizzo} ({self.esito})"
