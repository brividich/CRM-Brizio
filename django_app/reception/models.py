"""Visitatori della reception su SQL Server: prendono il posto del database MySQL del GuestPortal.

Gli id di ``Visita`` e ``DittaAccreditata`` restano quelli del GuestPortal: ci puntano
``fornitori.IngressoIntervento.visita_gp_id`` e ``fornitori.DittaGuestPortal.ditta_gp_id``.
Si usano solo con ``RECEPTION_NATIVA=1``: prima di allora le tabelle restano vuote.
"""
from __future__ import annotations

from django.db import models


class Ospite(models.Model):
    nome = models.CharField(max_length=100)
    cognome = models.CharField(max_length=100)
    email = models.CharField(max_length=255, blank=True, db_index=True)
    telefono = models.CharField(max_length=50, blank=True)
    azienda = models.CharField(max_length=255, blank=True)
    informativa_letta_il = models.DateTimeField(null=True, blank=True)
    informativa_ip = models.CharField(max_length=45, blank=True)
    # Versione dell'informativa accettata (reception.informativa.versione): uguale = non si rilegge al chiosco.
    informativa_versione = models.CharField(max_length=16, blank=True)
    anonimizzato = models.BooleanField(default=False)
    creato_il = models.DateTimeField(auto_now_add=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Ospite"
        verbose_name_plural = "Ospiti"

    def __str__(self) -> str:
        return self.nome_completo

    @property
    def nome_completo(self) -> str:
        return "Ospite anonimizzato" if self.anonimizzato else f"{self.nome} {self.cognome}".strip()


class Referente(models.Model):
    """Dipendente che riceve i visitatori: elenco scelto al chiosco, preso di norma dall'anagrafica Novicrom."""

    nome = models.CharField(max_length=100)
    cognome = models.CharField(max_length=100)
    email = models.CharField(max_length=255, unique=True)
    reparto = models.CharField(max_length=100, blank=True)
    telefono = models.CharField(max_length=50, blank=True)
    attivo = models.BooleanField(default=True)
    # Dipendente dell'anagrafica Novicrom da cui è stato preso (anagrafica_dipendenti.id): «Aggiorna
    # dall'anagrafica» riprende nome, email di notifica, reparto e telefono aziendale.
    dipendente_id = models.IntegerField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["cognome", "nome"]
        verbose_name = "Referente"
        verbose_name_plural = "Referenti"

    def __str__(self) -> str:
        return self.nome_elenco

    @property
    def nome_elenco(self) -> str:
        return f"{self.cognome} {self.nome}".strip()


class SalaInviti(models.Model):
    """Sala riunioni (le stesse del KICK-OFF, ``tasks.MeetingRoom``) proposta negli inviti e nelle visite.

    Una riga = la sala compare in «Prenota una sala». Si sceglie in Reception → Configurazione → Sale.
    """

    sala = models.OneToOneField("tasks.MeetingRoom", on_delete=models.CASCADE, related_name="+")

    class Meta:
        verbose_name = "Sala per gli inviti"
        verbose_name_plural = "Sale per gli inviti"

    def __str__(self) -> str:
        return str(self.sala)


class CategoriaVisita(models.Model):
    nome = models.CharField(max_length=100)
    icona = models.CharField(max_length=10, blank=True)
    ordine = models.IntegerField(default=0)
    attiva = models.BooleanField(default=True)
    # Visite di lavoro (manutenzione, assistenza): il referente le collega a un ticket IT/MAN o a un OdL.
    collega_interventi = models.BooleanField(default=False)

    class Meta:
        ordering = ["ordine", "nome"]
        verbose_name = "Motivo di visita"
        verbose_name_plural = "Motivi di visita"

    def __str__(self) -> str:
        return self.nome


class Cartellino(models.Model):
    numero = models.CharField(max_length=20, unique=True)
    disponibile = models.BooleanField(default=True)
    ultima_assegnazione = models.DateTimeField(null=True, blank=True)
    ultima_restituzione = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["numero"]
        verbose_name = "Cartellino"
        verbose_name_plural = "Cartellini"

    def __str__(self) -> str:
        return self.numero


class DittaAccreditata(models.Model):
    nome = models.CharField(max_length=200, unique=True)
    note = models.CharField(max_length=500, blank=True)
    attiva = models.BooleanField(default=True)
    # Chi avvisare quando un tecnico entra con «Registrato» al chiosco. Vuoto = quella di
    # Reception → Impostazioni.
    referente_email = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "Ditta accreditata"
        verbose_name_plural = "Ditte accreditate"

    def __str__(self) -> str:
        return self.nome


class ContattoDitta(models.Model):
    ditta = models.ForeignKey(DittaAccreditata, on_delete=models.CASCADE, related_name="contatti")
    nome = models.CharField(max_length=100)
    cognome = models.CharField(max_length=100)
    attivo = models.BooleanField(default=True)

    class Meta:
        ordering = ["cognome", "nome"]
        verbose_name = "Nominativo della ditta"
        verbose_name_plural = "Nominativi delle ditte"

    def __str__(self) -> str:
        return f"{self.cognome} {self.nome}".strip()


class Visita(models.Model):
    DENTRO = "CHECKEDIN"
    USCITO = "CHECKEDOUT"
    PREREGISTRATO = "PREREGISTERED"
    NON_PRESENTATO = "NOSHOW"
    STATI = [(DENTRO, "Presente"), (USCITO, "Uscito"), (PREREGISTRATO, "Preregistrato"), (NON_PRESENTATO, "Non presentato")]

    NORMALE = "NORMAL"
    PREREG = "PREREG"
    FORNITORE = "SUPPLIER"
    TIPI = [(NORMALE, "Visitatore"), (PREREG, "Preregistrato"), (FORNITORE, "Fornitore / consulente")]

    MAIL_DA_INVIARE = 0
    MAIL_INVIATA = 1
    MAIL_FALLITA = 2
    MAIL_IN_CORSO = 3

    SENZA_CARTELLINO = "N/A"

    ospite = models.ForeignKey(Ospite, on_delete=models.PROTECT, related_name="visite")
    cartellino = models.CharField(max_length=20, default=SENZA_CARTELLINO, db_index=True)
    referente_nome = models.CharField(max_length=255)
    referente_email = models.CharField(max_length=255, blank=True)
    motivo = models.CharField(max_length=500, blank=True)
    ingresso = models.DateTimeField(null=True, blank=True, db_index=True)
    uscita = models.DateTimeField(null=True, blank=True)
    stato = models.CharField(max_length=20, choices=STATI, default=DENTRO, db_index=True)
    tipo = models.CharField(max_length=10, choices=TIPI, default=NORMALE)
    ditta = models.ForeignKey(DittaAccreditata, null=True, blank=True, on_delete=models.SET_NULL, related_name="visite")
    contatto = models.ForeignKey(ContattoDitta, null=True, blank=True, on_delete=models.SET_NULL, related_name="visite")
    creata_da = models.CharField(max_length=50, default="CHIOSCO")
    mail_stato = models.PositiveSmallIntegerField(default=MAIL_DA_INVIARE, db_index=True)
    note = models.CharField(max_length=1000, blank=True)
    creata_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ingresso", "-pk"]
        verbose_name = "Visita"
        verbose_name_plural = "Visite"

    def __str__(self) -> str:
        return f"Visita {self.pk}"


class Preregistrazione(models.Model):
    codice = models.CharField(max_length=8, unique=True)
    ospite_nome = models.CharField(max_length=200)
    ospite_email = models.CharField(max_length=255, blank=True)
    ospite_azienda = models.CharField(max_length=200, blank=True)
    referente_nome = models.CharField(max_length=255)
    referente_email = models.CharField(max_length=255, blank=True)
    motivo = models.CharField(max_length=500, blank=True)
    creata_da = models.CharField(max_length=100, blank=True)
    creata_il = models.DateTimeField(auto_now_add=True)
    scade_il = models.DateTimeField(db_index=True)
    usata_il = models.DateTimeField(null=True, blank=True)
    visita = models.ForeignKey(Visita, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    data_visita = models.DateField(null=True, blank=True)
    ora_inizio = models.TimeField(null=True, blank=True)
    ora_fine = models.TimeField(null=True, blank=True)
    # Sala riunioni prenotata per la visita (le stesse sale del KICK-OFF). Con la casella Microsoft 365
    # della sala l'evento nasce nel calendario del referente con la sala invitata come risorsa.
    sala = models.ForeignKey("tasks.MeetingRoom", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    outlook_event_id = models.CharField(max_length=255, blank=True)
    outlook_organizer_email = models.CharField(max_length=255, blank=True)
    # Risposta della sala all'evento Outlook (come ``KickoffMeeting.sala_risposta``, più ``cancellata``),
    # riletta da «Verifica» e dal controllo periodico ``tasks.services.sale_controllo``. Null = mai letta.
    sala_risposta = models.CharField(max_length=24, null=True, blank=True)
    sala_risposta_at = models.DateTimeField(null=True, blank=True)
    # Ticket o OdL scelto annunciando l'ospite: all'ingresso diventa un collegamento della visita
    # (``fornitori.IngressoIntervento``, vedi ``reception.interventi``).
    ticket = models.ForeignKey("tickets.Ticket", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    ordine_lavoro = models.ForeignKey("assets.WorkOrder", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Invito multiplo: gli inviti creati insieme (un codice a testa) hanno lo stesso valore. Chi entra per
    # primo al chiosco conferma anche gli altri ed esce con loro (``reception.invito_multiplo``).
    gruppo = models.CharField(max_length=12, blank=True, db_index=True)

    class Meta:
        ordering = ["-creata_il"]
        verbose_name = "Pre-registrazione"
        verbose_name_plural = "Pre-registrazioni"

    @property
    def stato_sala(self) -> tuple[str, str]:
        """(etichetta, classe) della prenotazione della sala in Outlook (``reception.sale.stato_sala``)."""
        from .sale import stato_sala

        return stato_sala(self)

    def __str__(self) -> str:
        return self.codice


class PartecipanteGruppo(models.Model):
    """Una persona di un gruppo (classe, delegazione, evento) che entra ed esce con il capogruppo.

    Si aggancia a un invito (entra quando il capogruppo usa il codice o si registra al chiosco con lo stesso
    nome o email) oppure direttamente alla visita aperta del capogruppo. All'ingresso diventa una visita
    sua (``visita``), di base senza cartellino; all'uscita del capogruppo esce anche lui."""

    preregistrazione = models.ForeignKey(Preregistrazione, null=True, blank=True, on_delete=models.CASCADE,
                                         related_name="partecipanti")
    visita_capo = models.ForeignKey(Visita, null=True, blank=True, on_delete=models.SET_NULL, related_name="partecipanti_gruppo")
    visita = models.ForeignKey(Visita, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cognome = models.CharField(max_length=100)
    nome = models.CharField(max_length=100)
    azienda = models.CharField(max_length=255, blank=True)
    email = models.CharField(max_length=255, blank=True)
    telefono = models.CharField(max_length=50, blank=True)
    con_cartellino = models.BooleanField(default=False)
    creato_da = models.CharField(max_length=150, blank=True)
    creato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["cognome", "nome", "pk"]
        verbose_name = "Partecipante di un gruppo"
        verbose_name_plural = "Partecipanti dei gruppi"

    def __str__(self) -> str:
        return f"{self.cognome} {self.nome}"


def _allegato_upload_to(instance, filename: str) -> str:
    import uuid
    from pathlib import PurePath

    nome = PurePath(filename or "allegato").name[-80:]
    return f"reception/visite/{instance.visita_id}/{uuid.uuid4().hex[:12]}_{nome}"


def _storage_privato():
    from anagrafica.storage import PrivateAnagraficaStorage

    return PrivateAnagraficaStorage()


class AllegatoVisita(models.Model):
    """File legato a una visita, per esempio l'elenco degli studenti di una classe in gita.

    Storage privato cifrato fuori dalla webroot (come i documenti dell'anagrafica): si scarica solo dalla
    view ``reception:visita_allegato``. Sparisce con la visita alla scadenza della conservazione."""

    visita = models.ForeignKey(Visita, on_delete=models.CASCADE, related_name="allegati")
    file = models.FileField(upload_to=_allegato_upload_to, storage=_storage_privato, max_length=255)
    nome = models.CharField(max_length=255)
    dimensione = models.PositiveIntegerField(default=0)
    caricato_da = models.CharField(max_length=150, blank=True)
    caricato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["caricato_il", "pk"]
        verbose_name = "Allegato di una visita"
        verbose_name_plural = "Allegati delle visite"

    def __str__(self) -> str:
        return self.nome


class EventoVisita(models.Model):
    """Correzioni a una visita: chi ha fatto cosa. Sparisce con la visita alla scadenza."""

    visita_id_rif = models.IntegerField(db_index=True)
    azione = models.CharField(max_length=50)
    autore = models.CharField(max_length=255, blank=True)
    ip = models.CharField(max_length=45, blank=True)
    dettaglio = models.TextField(blank=True)
    quando = models.DateTimeField()

    class Meta:
        ordering = ["-quando", "-pk"]
        verbose_name = "Correzione di una visita"
        verbose_name_plural = "Correzioni delle visite"

    def __str__(self) -> str:
        return f"{self.visita_id_rif}: {self.azione}"


class RichiestaAppuntamento(models.Model):
    """Richiesta di visita fatta da un esterno dal modulo pubblico (``/richiesta-visita/``).

    Prima l'esterno conferma l'email, poi referente o reception approvano o rifiutano.
    Approvata diventa una ``Preregistrazione`` con codice e QR. Si cancella dopo
    ``servizi.GIORNI_CONSERVAZIONE_RICHIESTE`` dalla decisione; non confermata, dopo 48 ore.
    """

    DA_CONFERMARE = "DA_CONFERMARE"
    IN_ATTESA = "IN_ATTESA"
    APPROVATA = "APPROVATA"
    RIFIUTATA = "RIFIUTATA"
    STATI = [(DA_CONFERMARE, "Email da confermare"), (IN_ATTESA, "Da decidere"), (APPROVATA, "Approvata"), (RIFIUTATA, "Rifiutata")]

    stato = models.CharField(max_length=20, choices=STATI, default=DA_CONFERMARE, db_index=True)
    nome = models.CharField(max_length=100)
    cognome = models.CharField(max_length=100)
    azienda = models.CharField(max_length=200, blank=True)
    email = models.CharField(max_length=255, db_index=True)
    telefono = models.CharField(max_length=50, blank=True)
    data_visita = models.DateField()
    ora_inizio = models.TimeField(null=True, blank=True)
    motivo = models.CharField(max_length=200, blank=True)
    messaggio = models.CharField(max_length=1000, blank=True)
    referente_indicato = models.CharField(max_length=200, help_text="Come l'esterno ha scritto la persona da incontrare.")
    referente = models.ForeignKey(Referente, null=True, blank=True, on_delete=models.SET_NULL, related_name="richieste")
    token = models.CharField(max_length=64, unique=True)
    ip = models.CharField(max_length=45, blank=True)
    informativa_letta_il = models.DateTimeField(null=True, blank=True)
    creata_il = models.DateTimeField(auto_now_add=True, db_index=True)
    confermata_il = models.DateTimeField(null=True, blank=True)
    decisa_il = models.DateTimeField(null=True, blank=True, db_index=True)
    decisa_da = models.CharField(max_length=150, blank=True)
    nota_decisione = models.CharField(max_length=500, blank=True)
    preregistrazione = models.ForeignKey(Preregistrazione, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-creata_il"]
        verbose_name = "Richiesta di appuntamento"
        verbose_name_plural = "Richieste di appuntamento"

    def __str__(self) -> str:
        return f"Richiesta {self.pk}"

    @property
    def nome_completo(self) -> str:
        return f"{self.nome} {self.cognome}".strip()
