"""Caricamento in blocco degli attestati da una cartella di rete.

Una cartella storica (per esempio ``\\\\novisrv\\privman\\_CORSI_ NOMINE``) contiene centinaia di
attestati organizzati per corso: il portale la legge, propone per ogni file dipendente, corso e
data, e collega il file al completamento della formazione (o lo crea). Una persona controlla
l'anteprima e conferma il caricamento.

- :class:`AttestatiCartellaRegola`: quale corso del catalogo corrisponde a una sottocartella.
- :class:`AttestatiCartellaLotto`: una lettura della cartella (stato e avanzamento).
- :class:`AttestatiCartellaRiga`: un file letto, con la proposta e l'esito.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models


class AttestatiCartellaRegola(models.Model):
    """«I file sotto questa sottocartella sono attestati di questo corso»."""

    testo = models.CharField(
        max_length=200, unique=True,
        help_text="Parte del percorso che identifica la sottocartella (es. «_Antincendio» o "
                  "«2_Corso Aggiornamento»). Non conta maiuscole e minuscole; vince il testo più lungo.",
    )
    corso = models.ForeignKey(
        "anagrafica.TrainingCourse", on_delete=models.CASCADE, related_name="regole_attestati_cartella",
    )
    is_active = models.BooleanField(default=True)
    aggiornato_il = models.DateTimeField(auto_now=True)
    aggiornato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        verbose_name = "Regola cartella attestati"
        verbose_name_plural = "Regole cartella attestati"
        ordering = ["testo"]

    def __str__(self) -> str:
        return f"{self.testo} → {self.corso_id}"


class AttestatiCartellaLotto(models.Model):
    IN_CODA = "IN_CODA"
    IN_LETTURA = "IN_LETTURA"
    DA_VERIFICARE = "DA_VERIFICARE"
    IN_CARICAMENTO = "IN_CARICAMENTO"
    CARICATO = "CARICATO"
    ERRORE = "ERRORE"
    STATI = [
        (IN_CODA, "In coda"),
        (IN_LETTURA, "Lettura in corso"),
        (DA_VERIFICARE, "Da verificare"),
        (IN_CARICAMENTO, "Caricamento in corso"),
        (CARICATO, "Caricato"),
        (ERRORE, "Non riuscito"),
    ]

    cartella = models.CharField(max_length=500)
    stato = models.CharField(max_length=20, choices=STATI, default=IN_CODA, db_index=True)
    totale_file = models.PositiveIntegerField(default=0)
    file_letti = models.PositiveIntegerField(default=0)
    file_caricati = models.PositiveIntegerField(default=0)
    solo_nuovi = models.BooleanField(
        default=False, help_text="Rilettura: si saltano i file già letti in una lettura precedente della stessa "
                                 "cartella con lo stesso percorso, dimensione e data.")
    file_saltati = models.PositiveIntegerField(default=0, help_text="File saltati perché già letti e non cambiati.")
    errore = models.TextField(blank=True)
    creato_il = models.DateTimeField(auto_now_add=True)
    aggiornato_il = models.DateTimeField(auto_now=True)
    creato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    caricato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    caricato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Lettura cartella attestati"
        verbose_name_plural = "Letture cartella attestati"
        ordering = ["-creato_il"]

    def __str__(self) -> str:
        return f"{self.cartella} ({self.get_stato_display()})"

    @property
    def in_lavorazione(self) -> bool:
        return self.stato in (self.IN_CODA, self.IN_LETTURA, self.IN_CARICAMENTO)

    @property
    def percentuale(self) -> int:
        if self.stato == self.IN_CARICAMENTO:
            da_fare = self.righe.filter(esito__in=AttestatiCartellaRiga.ESITI_DA_CARICARE).count()
            fatti = self.file_caricati
            tot = fatti + da_fare
            return int(fatti * 100 / tot) if tot else 100
        return int(self.file_letti * 100 / self.totale_file) if self.totale_file else 0


class AttestatiCartellaRiga(models.Model):
    # Tipo di documento, dal percorso
    ATTESTATO = "ATTESTATO"
    REGISTRO = "REGISTRO"
    NOMINA = "NOMINA"
    ALTRO = "ALTRO"
    TIPI = [(ATTESTATO, "Attestato"), (REGISTRO, "Registro o test"), (NOMINA, "Nomina"), (ALTRO, "Altro")]

    # Esito della proposta
    COLLEGA = "COLLEGA"
    CREA = "CREA"
    INCERTO = "INCERTO"
    GIA_PRESENTE = "GIA_PRESENTE"
    ESCLUSO = "ESCLUSO"
    CARICATO = "CARICATO"
    ERRORE = "ERRORE"
    ESITI = [
        (COLLEGA, "Si collega a un completamento"),
        (CREA, "Crea il completamento"),
        (INCERTO, "Da completare"),
        (GIA_PRESENTE, "Già nel portale"),
        (ESCLUSO, "Escluso"),
        (CARICATO, "Caricato"),
        (ERRORE, "Non riuscito"),
    ]
    ESITI_DA_CARICARE = (COLLEGA, CREA)

    lotto = models.ForeignKey(AttestatiCartellaLotto, on_delete=models.CASCADE, related_name="righe")
    percorso = models.CharField(max_length=500, help_text="Percorso relativo alla cartella del lotto.")
    sha256 = models.CharField(max_length=64, db_index=True)
    dimensione = models.PositiveIntegerField(default=0)
    data_file = models.DateField(null=True, blank=True)
    tipo_documento = models.CharField(max_length=12, choices=TIPI, default=ALTRO, db_index=True)
    storico = models.BooleanField(default=False, help_text="Sotto una cartella «EX», «Superato» o «Old».")
    sottocartella = models.CharField(max_length=200, blank=True, help_text="Prima cartella del percorso.")

    legacy_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    persona_nome = models.CharField(max_length=200, blank=True)
    motivo_persona = models.CharField(max_length=120, blank=True)
    corso = models.ForeignKey(
        "anagrafica.TrainingCourse", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    motivo_corso = models.CharField(max_length=120, blank=True)
    data_completamento = models.DateField(null=True, blank=True)
    motivo_data = models.CharField(max_length=120, blank=True)
    anno = models.PositiveSmallIntegerField(null=True, blank=True)
    ore = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    ente = models.CharField(max_length=200, blank=True)
    numero = models.CharField(max_length=100, blank=True)
    testo_leggibile = models.BooleanField(default=False)
    ocr = models.BooleanField(default=False)
    testo_letto = models.BooleanField(
        default=False, help_text="Il file è stato aperto per leggerne il testo (anche se non leggibile).")
    tipo_dal_testo = models.BooleanField(
        default=False, help_text="Era «Altro» dal percorso: è diventato attestato per quello che c'è scritto.")

    esito = models.CharField(max_length=14, choices=ESITI, default=INCERTO, db_index=True)
    nota = models.CharField(max_length=300, blank=True)
    modificata_a_mano = models.BooleanField(default=False)
    record = models.ForeignKey(
        "anagrafica.TrainingEmployeeRecord", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    documento = models.ForeignKey(
        "anagrafica.DocumentoDipendente", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        verbose_name = "File della cartella attestati"
        verbose_name_plural = "File della cartella attestati"
        ordering = ["percorso"]
        indexes = [models.Index(fields=["lotto", "esito"])]

    def __str__(self) -> str:
        return self.percorso

    @property
    def nome_file(self) -> str:
        return self.percorso.replace("\\", "/").rsplit("/", 1)[-1]

    @property
    def cartella_relativa(self) -> str:
        p = self.percorso.replace("\\", "/")
        return p.rsplit("/", 1)[0] if "/" in p else ""


class AttestatiCartellaNomina(models.Model):
    """Nomina letta da un file «Nomina» della cartella (n.55/62, 10/12/2026): persona, incarico, data.

    Una riga per persona trovata nel file. «Pronta» solo con dati certi (persona dal nome del file o dal
    codice fiscale, un solo incarico dalla cartella, data nel nome del file); il resto è «Da controllare»
    finché qualcuno non conferma. «Registra» crea l'incarico (``DipendenteRuoloOperativo``) e ne tiene
    l'id in ``assegnazione``: «Annulla le registrate» lo toglie (foto ripristinabile).
    """

    PRONTA = "PRONTA"
    DA_CONTROLLARE = "DA_CONTROLLARE"
    GIA_PRESENTE = "GIA_PRESENTE"
    REGISTRATA = "REGISTRATA"
    ESITI = [
        (PRONTA, "Pronta"),
        (DA_CONTROLLARE, "Da controllare"),
        (GIA_PRESENTE, "Già nel portale"),
        (REGISTRATA, "Registrata"),
    ]

    riga = models.ForeignKey(AttestatiCartellaRiga, on_delete=models.CASCADE, related_name="nomine")
    legacy_anagrafica_id = models.IntegerField(null=True, blank=True, db_index=True)
    persona_nome = models.CharField(max_length=200, blank=True)
    motivo_persona = models.CharField(max_length=120, blank=True)
    ruolo = models.ForeignKey(
        "anagrafica.RuoloOperativo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    motivo_ruolo = models.CharField(max_length=160, blank=True)
    data_nomina = models.DateField(null=True, blank=True)
    motivo_data = models.CharField(max_length=120, blank=True)
    esito = models.CharField(max_length=16, choices=ESITI, default=DA_CONTROLLARE, db_index=True)
    nota = models.CharField(max_length=300, blank=True)
    confermata_a_mano = models.BooleanField(default=False)
    assegnazione = models.ForeignKey(
        "anagrafica.DipendenteRuoloOperativo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    registrata_il = models.DateTimeField(null=True, blank=True)
    registrata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    class Meta:
        verbose_name = "Nomina da cartella"
        verbose_name_plural = "Nomine da cartella"
        ordering = ["riga_id", "pk"]
