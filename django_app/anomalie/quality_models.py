"""Qualita' delle anomalie: classificazione per S/N.

La sezione «Non conformita'» per OP e' stata tolta il 22/12/2026 (non usata): i modelli
``AnomaliaNC*`` e i campi ``nc`` restano solo per conservare i dati gia' scritti, nessun
codice li aggiorna. Si eliminano, con un export, in un rilascio successivo.

La segnalazione resta una riga della tabella legacy ``anomalie`` (con il suo trigger
SQL delle automazioni): tutto quello che segue vive in tabelle Django agganciate per
id, senza toccare lo schema legacy.

- ``AnomaliaTipoDifetto``: catalogo configurabile dei tipi di difetto (Pareto).
- ``AnomaliaSchedaQualita``: classificazione della singola anomalia (S/N): origine,
  difetto, gravita', reparto, quantita', decisione sul materiale (EN 9100 §8.7).
- ``AnomaliaNC``: la non conformita' dell'OP, una per OP finche' e' aperta. Raccoglie
  le anomalie dell'OP e ne gestisce il ciclo: contenimento, analisi delle cause,
  azioni correttive, verifica di efficacia, chiusura. Tutte le sezioni sono
  facoltative; lo stato e' calcolato da quello che e' compilato.
- ``AnomaliaNCAzione`` / ``AnomaliaNCEvento`` / ``AnomaliaNCAllegato``: azioni,
  storico e allegati della NC.
- ``AnomaliaEsito``: risposta del cliente e azione effettuata (rilavorazione,
  scarto...) sulla singola anomalia, con i file allegati; le date degli eventi che
  servono ai tempi di risposta e risoluzione stanno nella scheda qualita'.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone


class AnomaliaTipoDifetto(models.Model):
    codice = models.SlugField(max_length=40, unique=True)
    nome = models.CharField(max_length=120, unique=True)
    famiglia = models.CharField(max_length=80, blank=True, default="")
    attivo = models.BooleanField(default=True, db_index=True)
    ordine = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "Tipo difetto anomalie"
        verbose_name_plural = "Catalogo tipi difetto anomalie"

    def __str__(self) -> str:
        return self.nome


class AnomaliaNC(models.Model):
    class Stato(models.TextChoices):
        APERTA = "APERTA", "Aperta"
        CONTENIMENTO = "CONTENIMENTO", "Contenimento"
        ANALISI = "ANALISI", "Analisi cause"
        AZIONI = "AZIONI", "Azioni in corso"
        VERIFICA = "VERIFICA", "In verifica"
        CHIUSA = "CHIUSA", "Chiusa"

    class MetodoAnalisi(models.TextChoices):
        CINQUE_PERCHE = "CINQUE_PERCHE", "5 perché"
        ISHIKAWA = "ISHIKAWA", "Ishikawa (6M)"
        ESTERNA = "ESTERNA", "Documento esterno"

    class Esito(models.TextChoices):
        EFFICACE = "EFFICACE", "Efficace"
        NON_EFFICACE = "NON_EFFICACE", "Non efficace"

    protocollo = models.CharField(max_length=20, unique=True)
    op_titolo = models.CharField(max_length=100, db_index=True)
    part_number = models.CharField(max_length=120, blank=True, default="", db_index=True)
    # MT CN 70 §6.13: NC su un componente lavorato per l'organizzazione di manutenzione (Part 145).
    part145 = models.BooleanField(default=False, verbose_name="Componente Part 145")
    # Istantanee dei nominativi dall'OP (ordini_produzione), riallineate a ogni sync.
    capocommessa = models.CharField(max_length=200, blank=True, default="")
    car = models.CharField(max_length=200, blank=True, default="")
    precedente = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="ricadute",
    )
    stato = models.CharField(max_length=14, choices=Stato.choices, default=Stato.APERTA, db_index=True)

    # 1. Contenimento immediato (§10.2.1 a)
    contenimento = models.TextField(blank=True, default="")
    contenimento_data = models.DateField(null=True, blank=True)
    contenimento_da = models.CharField(max_length=150, blank=True, default="")

    # 2. Analisi delle cause (§10.2.1 b)
    analisi_metodo = models.CharField(max_length=14, choices=MetodoAnalisi.choices, blank=True, default="")
    analisi_perche = models.JSONField(default=list, blank=True)       # [str x 5]
    analisi_ishikawa = models.JSONField(default=dict, blank=True)     # {categoria: str}
    analisi_riferimento = models.CharField(max_length=300, blank=True, default="")
    causa_radice = models.TextField(blank=True, default="")
    analisi_data = models.DateField(null=True, blank=True)
    analisi_da = models.CharField(max_length=150, blank=True, default="")

    # 4. Verifica di efficacia (§10.2.1 d)
    verifica_prevista = models.DateField(null=True, blank=True)
    verifica_data = models.DateField(null=True, blank=True)
    verifica_esito = models.CharField(max_length=14, choices=Esito.choices, blank=True, default="")
    verifica_note = models.TextField(blank=True, default="")
    verifica_da = models.CharField(max_length=150, blank=True, default="")

    chiusa_il = models.DateTimeField(null=True, blank=True)
    chiusa_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    note_chiusura = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["-id"]
        verbose_name = "Non conformità (per OP)"
        verbose_name_plural = "Non conformità (per OP)"
        indexes = [models.Index(fields=["op_titolo", "stato"], name="anomalie_nc_op_stato")]

    def __str__(self) -> str:
        return self.protocollo

    @property
    def is_chiusa(self) -> bool:
        return self.stato == self.Stato.CHIUSA


class AnomaliaSchedaQualita(models.Model):
    class Origine(models.TextChoices):
        PRODUZIONE = "PRODUZIONE", "Interna - produzione"
        CONTROLLO = "CONTROLLO", "Interna - controllo qualità"
        FORNITORE = "FORNITORE", "Fornitore / lavorazione esterna"
        CLIENTE = "CLIENTE", "Cliente"
        AUDIT = "AUDIT", "Audit"

    class Gravita(models.TextChoices):
        MINORE = "MINORE", "Minore"
        MAGGIORE = "MAGGIORE", "Maggiore"
        CRITICA = "CRITICA", "Critica"

    class Disposizione(models.TextChoices):
        DA_DEFINIRE = "DA_DEFINIRE", "Da definire"
        USO_TALE = "USO_TALE", "Uso così com'è"
        RILAVORAZIONE = "RILAVORAZIONE", "Rilavorazione"
        RIPARAZIONE = "RIPARAZIONE", "Riparazione"
        DEROGA = "DEROGA", "Concessione / deroga cliente"
        SCARTO = "SCARTO", "Scarto"
        RESO_FORNITORE = "RESO_FORNITORE", "Reso al fornitore"

    # Id della riga legacy ``anomalie`` (niente FK: tabella non gestita da Django).
    anomalia_id = models.IntegerField(unique=True, db_index=True)
    nc = models.ForeignKey(AnomaliaNC, on_delete=models.SET_NULL, null=True, blank=True, related_name="schede")

    # Istantanea dell'OP al momento della registrazione (il P/N di un OP non cambia):
    # serve a Pareto e ricorrenze senza rileggere ogni volta ordini_produzione.
    op_titolo = models.CharField(max_length=100, blank=True, default="", db_index=True)
    part_number = models.CharField(max_length=120, blank=True, default="", db_index=True)

    origine = models.CharField(max_length=12, choices=Origine.choices, blank=True, default="")
    tipo_difetto = models.ForeignKey(
        AnomaliaTipoDifetto, on_delete=models.PROTECT, null=True, blank=True,
        related_name="schede",
    )
    gravita = models.CharField(max_length=10, choices=Gravita.choices, blank=True, default="")
    reparto = models.ForeignKey(
        "anagrafica.Reparto", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+",
    )
    quantita_nc = models.PositiveIntegerField(null=True, blank=True)
    quantita_scartata = models.PositiveIntegerField(null=True, blank=True)
    disposizione = models.CharField(
        max_length=16, choices=Disposizione.choices, default=Disposizione.DA_DEFINIRE,
    )
    # True finche' la disposizione e' quella dedotta dal sistema dai flag
    # dell'anomalia; diventa False appena un utente la sceglie a mano.
    disposizione_auto = models.BooleanField(default=True)

    # Date degli eventi per i tempi (anomalie/tempi_service.py): le scrive il
    # salvataggio dell'anomalia, mai a mano. ``primo_avanzamento`` e' lo stato della
    # prima decisione: con «Azione di recupero» la chiusura chiede l'azione effettuata.
    prima_decisione_il = models.DateTimeField(null=True, blank=True)
    primo_avanzamento = models.CharField(max_length=100, blank=True, default="")
    attesa_cliente_dal = models.DateTimeField(null=True, blank=True)
    risposta_cliente_il = models.DateTimeField(null=True, blank=True)
    azione_effettuata_il = models.DateTimeField(null=True, blank=True)
    chiusa_il = models.DateTimeField(null=True, blank=True)

    # Decisione del capocommessa (Gestione anomalie): dove si trovano fisicamente i
    # pezzi e se la non conformità va segnalata al terzista. Stanno qui e non nella
    # tabella legacy ``anomalie`` (non gestita da Django).
    dove_pezzi = models.CharField(max_length=200, blank=True, default="")
    segnala_terzista = models.BooleanField(default=False)
    # «Segnala a CAR»: i capi reparto scelti dal capocommessa (nominativi separati da
    # «; ») ricevono una mail dedicata; ``car_segnalati_il`` = ultimo invio.
    segnala_car = models.BooleanField(default=False)
    car_segnalati = models.CharField(max_length=500, blank=True, default="")
    car_segnalati_il = models.DateTimeField(null=True, blank=True)
    # «Poi passa a» della decisione del capocommessa (anomalie/passa_a.py): a chi
    # tocca l'anomalia dopo la sua scelta, nel formato di regole_carico
    # («ruolo:car_op», «persona:42»). Vale finché l'avanzamento resta
    # ``passa_a_avanzamento``; cambiato l'avanzamento, decide di nuovo la tabella.
    passa_a = models.CharField(max_length=40, blank=True, default="")
    passa_a_nome = models.CharField(max_length=200, blank=True, default="")
    passa_a_avanzamento = models.CharField(max_length=100, blank=True, default="")
    passa_a_il = models.DateTimeField(null=True, blank=True)
    passa_a_da = models.CharField(max_length=200, blank=True, default="")
    # «Segnalato»: il capocommessa registra di aver già avvisato cliente / terzista
    # (a mano, fuori dal portale). Solo registro: nessuna mail di aggiornamento.
    segnalato_cliente_il = models.DateTimeField(null=True, blank=True)
    segnalato_cliente_da = models.CharField(max_length=200, blank=True, default="")
    segnalato_terzista_il = models.DateTimeField(null=True, blank=True)
    segnalato_terzista_da = models.CharField(max_length=200, blank=True, default="")
    # Chi ha fatto la segnalazione: «cc» (capocommessa) o «qualita». In attesa della
    # risposta l'anomalia è in carico a lui, che ne registra la risposta.
    # Entro quando ci si aspetta la risposta (la indica chi segnala); passata la data
    # chi ha segnalato riceve un promemoria.
    risposta_cliente_entro = models.DateField(null=True, blank=True)
    risposta_terzista_entro = models.DateField(null=True, blank=True)
    promemoria_risposta_il = models.DateTimeField(null=True, blank=True)
    segnalato_cliente_ruolo = models.CharField(max_length=16, blank=True, default="")
    segnalato_terzista_ruolo = models.CharField(max_length=16, blank=True, default="")
    # Decisione qualità (dopo quella del capocommessa): avanzamento dalla lista
    # configurabile «Avanzamento qualità» (vuoto = nessuno stato), note, chi e quando.
    # Il numero RDC resta nella colonna legacy ``anomalie.numero_rdc``.
    avanzamento_qualita = models.CharField(max_length=100, blank=True, default="")
    note_qualita = models.TextField(blank=True, default="")
    qualita_il = models.DateTimeField(null=True, blank=True)
    qualita_da = models.CharField(max_length=200, blank=True, default="")
    # Dati strutturati scritti dal controllore (misure, difetto, documenti, riferimento):
    # vedi anomalie/dettaglio_controllo.py. Facoltativi: la descrizione libera resta.
    dettaglio_controllo = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+",
    )

    class Meta:
        ordering = ["-id"]
        verbose_name = "Scheda qualità anomalia"
        verbose_name_plural = "Schede qualità anomalie"
        indexes = [
            models.Index(fields=["part_number", "tipo_difetto"], name="anomalie_sq_pn_difetto"),
        ]

    def __str__(self) -> str:
        return f"anomalia {self.anomalia_id}"


class AnomaliaControllo(models.Model):
    """Sessione di controllo di un OP: l'operatore registra blocchi di seriali e,
    per ciascun blocco, una o più anomalie (una riga legacy ``anomalie`` ciascuna).

    Serve a raggruppare le anomalie nate insieme e a decidere quando parte la mail
    al capocommessa: a ogni salvataggio di blocco (con il debounce) oppure una sola
    volta a fine controllo.
    """

    class MailMode(models.TextChoices):
        SUBITO = "subito", "A ogni salvataggio"
        FINE = "fine", "Unica mail a fine controllo"

    op_id = models.CharField(max_length=100, db_index=True)
    op_item_id = models.CharField(max_length=100, blank=True, default="")
    fase = models.CharField(max_length=100)
    # Caporeparto di questa fase (utenti.id e nome), se diverso dal CAR dell'OP: vale solo
    # per le anomalie del controllo (anomalie/fasi.py). Vuoti = CAR dell'OP.
    car_legacy_id = models.IntegerField(null=True, blank=True, db_index=True)
    car_nome = models.CharField(max_length=200, blank=True, default="")
    # Dal 16/10/2026 i nuovi controlli sono sempre «fine»: «subito» resta per quelli già aperti.
    mail_mode = models.CharField(max_length=10, choices=MailMode.choices, default=MailMode.FINE)
    operatore = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    operatore_display = models.CharField(max_length=200, blank=True, default="")
    terminato_at = models.DateTimeField(null=True, blank=True)
    ultimo_salvataggio_at = models.DateTimeField(null=True, blank=True, db_index=True)
    # Id delle righe legacy salvate e non ancora comunicate al capocommessa.
    da_notificare = models.JSONField(default=list, blank=True)
    ultima_mail_at = models.DateTimeField(null=True, blank=True)
    mail_tentativi = models.PositiveSmallIntegerField(default=0)
    mail_errore = models.TextField(blank=True, default="")
    # Persone aggiunte dall'operatore in copia alla mail ([{"email", "nome"}]),
    # oltre a capocommessa e CAR risolti dall'OP. Solo indirizzi di persone in anagrafica.
    destinatari_extra = models.JSONField(default=list, blank=True)
    # Promemoria al controllore quando la mail «a fine controllo» non è ancora partita;
    # torna vuoto a ogni nuovo salvataggio, così il promemoria riparte dopo la pausa successiva.
    promemoria_at = models.DateTimeField(null=True, blank=True)
    # Salvataggio automatico del blocco che il controllore sta scrivendo e non ha
    # ancora salvato (seriali, stato superficie, testi; non gli allegati). Si svuota
    # quando il blocco viene salvato; «Riprendi» la rimette nell'editor.
    bozza = models.JSONField(default=dict, blank=True)
    bozza_at = models.DateTimeField(null=True, blank=True)
    # Promemoria al controllore per una bozza ferma senza blocchi da inviare: uno per
    # pausa (si rimanda quando la bozza cambia dopo l'ultimo promemoria).
    promemoria_bozza_at = models.DateTimeField(null=True, blank=True)
    # OP nuovo non ancora creato (dati del modulo «+ Nuovo OP»): l'OP si crea al primo
    # «Salva blocco» e il campo torna vuoto. Finché è pieno, ``op_id`` è il titolo previsto.
    op_nuovo = models.JSONField(default=dict, blank=True)
    # Passaggi di mano fra colleghi del gruppo qualità («Prendi in carico»):
    # [{"da": nome, "a": nome, "at": iso}] — chi ha iniziato resta tracciato.
    passaggi = models.JSONField(default=list, blank=True)
    # Ultima volta che chi ha aperto il controllo aveva la pagina aperta (controllo condiviso).
    operatore_visto_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "Controllo OP"
        verbose_name_plural = "Controlli OP"

    def __str__(self) -> str:
        return f"Controllo OP {self.op_id} · {self.fase}"


class AnomaliaBlocco(models.Model):
    """Gruppo di seriali (singoli, liste, range) con le anomalie riscontrate su di essi."""

    controllo = models.ForeignKey(AnomaliaControllo, on_delete=models.CASCADE, related_name="blocchi")
    ordine = models.PositiveIntegerField(default=0)
    fase = models.CharField(max_length=100)
    # Voci come digitate: "LCN00001", "LCN00005-LCN00010".
    seriali = models.JSONField(default=list, blank=True)
    seriale_label = models.CharField(max_length=200, blank=True, default="")
    stato_superficie = models.JSONField(default=list, blank=True)
    # Chi ha salvato il blocco: nel controllo condiviso i blocchi sono di persone diverse.
    creato_da_display = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "id"]
        verbose_name = "Blocco seriali controllo"
        verbose_name_plural = "Blocchi seriali controllo"

    def __str__(self) -> str:
        return f"Blocco {self.ordine} · {self.seriale_label}"


class AnomaliaControlloPartecipante(models.Model):
    """Persona che lavora su un controllo insieme a chi l'ha aperto («Partecipa»).

    Più persone sullo stesso OP scrivono nello stesso controllo senza toglierlo agli
    altri: ognuno ha il suo blocco in scrittura (``bozza``), i blocchi salvati sono di
    tutti. Chi ha aperto il controllo resta ``AnomaliaControllo.operatore`` e usa la
    bozza del controllo; qui ci sono solo gli altri.
    """

    controllo = models.ForeignKey(AnomaliaControllo, on_delete=models.CASCADE, related_name="partecipanti")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(max_length=200, blank=True, default="")
    bozza = models.JSONField(default=dict, blank=True)
    bozza_at = models.DateTimeField(null=True, blank=True)
    # Ultima volta che la pagina del controllo era aperta (aggiornamento dal vivo).
    visto_at = models.DateTimeField(null=True, blank=True)
    entrato_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entrato_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["controllo", "user"], name="anomalie_controllo_partecipante_unico"),
        ]
        verbose_name = "Partecipante al controllo OP"
        verbose_name_plural = "Partecipanti ai controlli OP"

    def __str__(self) -> str:
        return f"{self.nome} · controllo {self.controllo_id}"


class AnomaliaSegnalazioneMeta(models.Model):
    """Dati di collegamento della segnalazione alla NC dell'OP e alla fase."""

    # Chiave della riga legacy ``anomalie``; la tabella legacy non è gestita da Django.
    anomalia_id = models.IntegerField(unique=True, db_index=True)
    nc = models.ForeignKey(
        AnomaliaNC, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="segnalazioni_fase",
    )
    controllo = models.ForeignKey(
        AnomaliaControllo, on_delete=models.SET_NULL, null=True, blank=True, related_name="segnalazioni",
    )
    blocco = models.ForeignKey(
        AnomaliaBlocco, on_delete=models.SET_NULL, null=True, blank=True, related_name="segnalazioni",
    )
    ordine_nel_blocco = models.PositiveIntegerField(default=0)
    fase = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "Fase segnalazione anomalia"
        verbose_name_plural = "Fasi segnalazioni anomalie"

    def __str__(self) -> str:
        return f"Anomalia {self.anomalia_id} · fase {self.fase}"


class AnomaliaDescrizione(models.Model):
    """Descrizione autonoma, associata a uno o più seriali della segnalazione."""

    segnalazione = models.ForeignKey(
        AnomaliaSegnalazioneMeta, on_delete=models.CASCADE, related_name="descrizioni",
    )
    ordine = models.PositiveIntegerField(default=0)
    seriali = models.JSONField(default=list, blank=True)
    testo = models.TextField()
    risposta_capocommessa = models.TextField(blank=True, default="")
    risposta_da = models.CharField(max_length=200, blank=True, default="")
    risposta_il = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "id"]
        verbose_name = "Descrizione segnalazione anomalia"
        verbose_name_plural = "Descrizioni segnalazioni anomalie"


class AnomaliaDescrizioneAllegato(models.Model):
    """Allegato privato legato a una singola descrizione dell'anomalia."""

    descrizione = models.ForeignKey(
        AnomaliaDescrizione, on_delete=models.CASCADE, related_name="allegati",
    )
    nome = models.CharField(max_length=255)
    file_rel = models.CharField(max_length=400)
    size = models.PositiveIntegerField(default=0)
    mime = models.CharField(max_length=100, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Allegato descrizione anomalia"
        verbose_name_plural = "Allegati descrizioni anomalia"


class AnomaliaNCAzione(models.Model):
    class Tipo(models.TextChoices):
        CORRETTIVA = "CORRETTIVA", "Correttiva"
        PREVENTIVA = "PREVENTIVA", "Preventiva"

    class Stato(models.TextChoices):
        DA_FARE = "DA_FARE", "Da fare"
        IN_CORSO = "IN_CORSO", "In corso"
        FATTA = "FATTA", "Fatta"
        ANNULLATA = "ANNULLATA", "Annullata"

    nc = models.ForeignKey(AnomaliaNC, on_delete=models.CASCADE, related_name="azioni")
    descrizione = models.TextField()
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.CORRETTIVA)
    # Responsabile = utente legacy (le notifiche in-app sono per legacy_user_id).
    responsabile_legacy_id = models.IntegerField(null=True, blank=True, db_index=True)
    responsabile_nome = models.CharField(max_length=200, blank=True, default="")
    scadenza = models.DateField(null=True, blank=True, db_index=True)
    stato = models.CharField(max_length=10, choices=Stato.choices, default=Stato.DA_FARE, db_index=True)
    completata_il = models.DateField(null=True, blank=True)
    esito = models.TextField(blank=True, default="")
    promemoria_il = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["scadenza", "id"]
        verbose_name = "Azione NC"
        verbose_name_plural = "Azioni NC"

    def __str__(self) -> str:
        return f"{self.nc_id}: {self.descrizione[:40]}"

    @property
    def aperta(self) -> bool:
        return self.stato in (self.Stato.DA_FARE, self.Stato.IN_CORSO)


class AnomaliaNCEvento(models.Model):
    nc = models.ForeignKey(AnomaliaNC, on_delete=models.CASCADE, related_name="eventi")
    tipo = models.CharField(max_length=40)
    testo = models.CharField(max_length=500)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    user_nome = models.CharField(max_length=150, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Evento NC"
        verbose_name_plural = "Eventi NC"


class AnomaliaNCAllegato(models.Model):
    class Sezione(models.TextChoices):
        CONTENIMENTO = "CONTENIMENTO", "Contenimento"
        ANALISI = "ANALISI", "Analisi cause"
        AZIONI = "AZIONI", "Azioni"
        VERIFICA = "VERIFICA", "Verifica"
        ALTRO = "ALTRO", "Altro"

    nc = models.ForeignKey(AnomaliaNC, on_delete=models.CASCADE, related_name="allegati")
    sezione = models.CharField(max_length=12, choices=Sezione.choices, default=Sezione.ALTRO)
    nome = models.CharField(max_length=255)
    # Percorso relativo alla cartella allegati anomalie (fuori dalla webroot).
    file_rel = models.CharField(max_length=400)
    size = models.PositiveIntegerField(default=0)
    mime = models.CharField(max_length=100, blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "Allegato NC"
        verbose_name_plural = "Allegati NC"


class AnomaliaEsito(models.Model):
    """Risposta del cliente o del terzista, o azione effettuata su un'anomalia, con i suoi allegati.

    I file stanno nella cartella allegati dell'anomalia (stessa validazione e stesso
    download degli altri allegati): qui si tiene solo l'elenco dei ``file_id``.
    """

    class Tipo(models.TextChoices):
        RISPOSTA_CLIENTE = "RISPOSTA_CLIENTE", "Risposta del cliente"
        RISPOSTA_TERZISTA = "RISP_TERZISTA", "Risposta del terzista"
        AZIONE = "AZIONE", "Azione effettuata"

    anomalia_id = models.IntegerField(db_index=True)
    tipo = models.CharField(max_length=16, choices=Tipo.choices)
    azione = models.CharField(max_length=100, blank=True, default="")
    testo = models.TextField(blank=True, default="")
    riverificato = models.BooleanField(default=False)
    chiusa = models.BooleanField(default=False)
    allegati = models.JSONField(default=list, blank=True)
    utente = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    utente_display = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Esito anomalia"
        verbose_name_plural = "Esiti anomalie"

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} anomalia {self.anomalia_id}"


class AnomaliaRichiestaInfo(models.Model):
    """«Richiedi info aggiuntive»: la qualità chiede chiarimenti sulla segnalazione al
    capocommessa e/o al controllore; finché non rispondono l'anomalia è in carico a loro."""

    DESTINATARI = (("cc", "Capocommessa"), ("controllore", "Controllore"), ("qualita", "Qualità"))

    anomalia_id = models.IntegerField(db_index=True)
    destinatari = models.JSONField(default=list, blank=True)
    messaggio = models.TextField()
    richiesta_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    richiesta_da_display = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    risposta = models.TextField(blank=True, default="")
    risposta_da_display = models.CharField(max_length=200, blank=True, default="")
    risposta_ruolo = models.CharField(max_length=16, blank=True, default="")
    risposta_il = models.DateTimeField(null=True, blank=True)
    # Chi chiede: «qualita» (di serie), «cc» o «controllore». Le richieste vanno nei due sensi.
    mittente_ruolo = models.CharField(max_length=16, blank=True, default="qualita", db_default="qualita")
    # Entro quando serve la risposta (dal 22/12/2026 nessun sollecito automatico).
    scadenza = models.DateField(null=True, blank=True)
    sollecito_il = models.DateTimeField(null=True, blank=True)
    solleciti = models.PositiveSmallIntegerField(default=0, db_default=0)
    # Mail ai destinatari: parte una sola per persona e OP, quando passano
    # ``incaricati.MINUTI_ATTESA_MAIL`` minuti senza nuove domande sullo stesso OP
    # (``qualita_mail.invia_richieste_in_attesa``). Vuoto = ancora da mandare.
    mail_il = models.DateTimeField(null=True, blank=True, db_index=True)
    mail_tentativi = models.PositiveSmallIntegerField(default=0, db_default=0)
    # Chi ha chiesto ha visto la risposta: fino ad allora l'anomalia torna in carico a lui.
    vista_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Richiesta informazioni anomalia"
        verbose_name_plural = "Richieste informazioni anomalie"

    @property
    def aperta(self) -> bool:
        return self.risposta_il is None

    def __str__(self) -> str:
        return f"Richiesta info anomalia {self.anomalia_id}"


class AnomaliaCompito(models.Model):
    """«Chi fa cosa»: passo affidato a una persona, dopo la risposta del cliente o del terzista
    oppure da un messaggio della conversazione (``messaggio_id``).

    Chi registra la risposta sceglie l'esito e affida il passo successivo a una
    persona, con una scadenza: finché il compito è aperto l'anomalia è in carico a
    lei; fatto il compito torna a chi l'ha affidato, che chiude o ne affida un altro.
    """

    class Origine(models.TextChoices):
        CLIENTE = "cliente", "Risposta del cliente"
        TERZISTA = "terzista", "Risposta del terzista"
        MESSAGGIO = "messaggio", "Messaggio della conversazione"

    class Esito(models.TextChoices):
        ACCETTA = "accetta", "Accetta così com'è"
        RILAVORA = "rilavora", "Chiede una rilavorazione"
        SCARTO = "scarto", "Non accetta: scarto"
        INFO = "info", "Chiede altre informazioni"
        ALTRO = "altro", "Altro"

    anomalia_id = models.IntegerField(db_index=True)
    origine = models.CharField(max_length=10, choices=Origine.choices, default=Origine.CLIENTE)
    esito = models.CharField(max_length=10, choices=Esito.choices, default=Esito.ALTRO)
    cosa = models.TextField()
    messaggio_id = models.IntegerField(null=True, blank=True)
    assegnato_legacy_id = models.IntegerField(db_index=True)
    assegnato_nome = models.CharField(max_length=200, blank=True, default="")
    scadenza = models.DateField(null=True, blank=True)
    creato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    creato_da_display = models.CharField(max_length=200, blank=True, default="")
    creato_da_legacy_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    fatto_il = models.DateTimeField(null=True, blank=True)
    fatto_da_display = models.CharField(max_length=200, blank=True, default="")
    fatto_nota = models.TextField(blank=True, default="")
    # Chi ha affidato il compito ha visto che è stato fatto (o ne ha affidato un altro).
    verificato_il = models.DateTimeField(null=True, blank=True)
    sollecito_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Compito"
        verbose_name_plural = "Compiti"

    @property
    def aperto(self) -> bool:
        return self.fatto_il is None

    def __str__(self) -> str:
        return f"Compito anomalia {self.anomalia_id}"


class AnomaliaIncaricato(models.Model):
    """Ruolo di un'anomalia affidato a una persona al posto di chi lo ha di serie
    (capocommessa dell'OP, qualità, controllore, CAR segnalati): vedi ``incaricati.py``."""

    anomalia_id = models.IntegerField(db_index=True)
    ruolo = models.CharField(max_length=16)
    legacy_user_id = models.IntegerField(db_index=True)
    nome = models.CharField(max_length=200, blank=True, default="")
    assegnato_da = models.CharField(max_length=200, blank=True, default="")
    assegnato_il = models.DateTimeField(auto_now=True)
    nota = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        verbose_name = "Incaricato dell'anomalia"
        verbose_name_plural = "Incaricati delle anomalie"
        constraints = [models.UniqueConstraint(fields=["anomalia_id", "ruolo"], name="anomalia_incaricato_ruolo_unico")]

    def __str__(self) -> str:
        return f"#{self.anomalia_id} {self.ruolo}: {self.nome}"


class AnomaliaOpIncaricato(models.Model):
    """Ruolo affidato a una persona su tutto un OP (oggi solo il capocommessa, ``cc``):
    vale per tutte le anomalie dell'OP, anche quelle che si apriranno, e per le mail
    dell'OP. Una scelta sulla singola anomalia (``AnomaliaIncaricato``) prevale."""

    op_key = models.CharField(max_length=200, db_index=True)
    op_id = models.CharField(max_length=200, blank=True, default="")
    ruolo = models.CharField(max_length=16)
    legacy_user_id = models.IntegerField(db_index=True)
    nome = models.CharField(max_length=200, blank=True, default="")
    assegnato_da = models.CharField(max_length=200, blank=True, default="")
    assegnato_il = models.DateTimeField(auto_now=True)
    nota = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        verbose_name = "Incaricato dell'OP"
        verbose_name_plural = "Incaricati degli OP"
        constraints = [models.UniqueConstraint(fields=["op_key", "ruolo"], name="anomalia_op_incaricato_ruolo_unico")]

    def __str__(self) -> str:
        return f"OP {self.op_id} {self.ruolo}: {self.nome}"


class AnomaliaAffidataInAttesa(models.Model):
    """Mail «anomalia affidata a te» in attesa: una riga per anomalia affidata.

    Le anomalie affidate alla stessa persona sullo stesso OP partono in una mail
    sola quando passano ``incaricati.MINUTI_ATTESA_MAIL`` minuti senza nuove
    affidate (vedi ``incaricati.invia_affidate_in_attesa``). La notifica nel
    portale resta immediata. Nella stessa mail finiscono i messaggi della conversazione
    (righe con ``messaggio_id``, scritte da ``conversazione_avvisi``)."""

    legacy_user_id = models.IntegerField(db_index=True)
    op_key = models.CharField(max_length=200, db_index=True)
    op_id = models.CharField(max_length=200, blank=True, default="")
    # Vuoto: messaggio della conversazione generale dell'OP.
    anomalia_id = models.IntegerField(null=True, blank=True)
    messaggio_id = models.IntegerField(null=True, blank=True)
    ruolo = models.CharField(max_length=16, blank=True, default="")
    seriale = models.CharField(max_length=200, blank=True, default="")
    descrizione = models.CharField(max_length=500, blank=True, default="")
    nota = models.CharField(max_length=500, blank=True, default="")
    da = models.CharField(max_length=200, blank=True, default="")
    # «Cambia incaricato»: prima dell'invio si controlla che sia ancora sua.
    # «Passa a» non registra un incaricato: lì non si controlla.
    verifica_incarico = models.BooleanField(default=True)
    creato_il = models.DateTimeField(default=timezone.now, db_index=True)
    inviato_il = models.DateTimeField(null=True, blank=True, db_index=True)
    tentativi = models.PositiveSmallIntegerField(default=0)
    errore = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        verbose_name = "Mail di anomalia affidata in attesa"
        verbose_name_plural = "Mail di anomalie affidate in attesa"
        ordering = ["creato_il", "id"]

    def __str__(self) -> str:
        return f"OP {self.op_id} #{self.anomalia_id} → {self.legacy_user_id}"
