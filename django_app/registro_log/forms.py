from __future__ import annotations

import ipaddress

from django import forms

from . import regole
from .models import (
    AmministratoreSistema,
    ApparatoInfra,
    FonteLog,
    Impostazioni,
    Indagine,
    InvioReport,
    ProvaRipristino,
    VerificaAnnuale,
)


class _Data(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class ImpostazioniForm(forms.ModelForm):
    class Meta:
        model = Impostazioni
        fields = ["attivo", "conservazione_mesi", "conservazione_accessi_mesi", "conservazione_riservati_mesi",
                  "conservazione_apparati_mesi", "conservazione_consultazioni_mesi", "cartella_archivio", "copia_cartella", "copia_sharepoint",
                  "syslog_attivo", "syslog_indirizzo", "syslog_porta", "syslog_tcp", "orario_inizio", "orario_fine",
                  "controlli_lavoratori_ok", "controlli_lavoratori_nota", "account_raccoglitori", "ricevuta_destinatari"]
        labels = {
            "attivo": "Raccolta accesa",
            "account_raccoglitori": "Account dei raccoglitori di log",
            "ricevuta_destinatari": "Ricevuta settimanale dei sigilli a",
            "conservazione_mesi": "Amministratori (mesi)",
            "conservazione_accessi_mesi": "Accessi (mesi)",
            "conservazione_riservati_mesi": "Riservati: file, stampe, USB (mesi)",
            "conservazione_apparati_mesi": "Apparati (mesi)",
            "conservazione_consultazioni_mesi": "Consultazioni del registro (mesi)",
            "cartella_archivio": "Cartella dell'archivio",
            "copia_cartella": "Seconda copia su cartella di rete",
            "copia_sharepoint": "Seconda copia su SharePoint (cartella dell'audit)",
            "syslog_attivo": "Ricevi syslog (ESXi, switch, firewall, NAS)",
            "syslog_indirizzo": "Indirizzo di ascolto",
            "syslog_porta": "Porta",
            "syslog_tcp": "Anche TCP (oltre a UDP)",
            "orario_inizio": "Dalle",
            "orario_fine": "Alle",
            "controlli_lavoratori_ok": "Informativa ai dipendenti e accordi verificati",
            "controlli_lavoratori_nota": "Riferimento (documento, data, chi ha verificato)",
        }
        help_texts = {
            "conservazione_mesi": "Accessi e operazioni degli amministratori di sistema. Minimo 6 mesi (Garante), "
                                  "non riducibile. Consigliati 12: coprono la verifica annuale.",
            "conservazione_accessi_mesi": "Accessi, uscite e tentativi falliti degli altri utenti. Minimo 1 mese.",
            "conservazione_riservati_mesi": "Solo per un'indagine su un furto rilevato. Minimo 1 mese.",
            "conservazione_apparati_mesi": "Syslog degli apparati senza un account riconosciuto. Minimo 1 mese.",
            "conservazione_consultazioni_mesi": "Chi ha consultato, esportato o configurato il registro. Minimo 12 mesi.",
            "cartella_archivio": "Vuota = cartella privata del portale. Su un altro disco del server, non su una share. "
                                 "Cambiandola, il raccoglitore porta lui i file nella cartella nuova (deve poterci scrivere).",
            "copia_cartella": "Es. \\\\nas\\registro-log. L'account del raccoglitore deve poterci scrivere.",
            "orario_fine": "Gli accessi degli amministratori fuori da questo orario (e nel fine settimana) vengono evidenziati.",
            "controlli_lavoratori_ok": "Serve per accendere accessi ai file, stampe e USB sulle fonti: sono controlli "
                                       "sull'attività dei lavoratori (art. 4 L. 300/1970, GDPR). Verificare con il DPO "
                                       "informativa, regolamento informatico ed eventuale accordo sindacale.",
            "controlli_lavoratori_nota": "Es. «Regolamento IT rev. 3 del 10/11/2026, parere DPO».",
            "ricevuta_destinatari": "Ogni lunedì l'elenco dei sigilli della settimana: persone che non amministrano i "
                                    "server (direzione, DPO, RDD), indirizzi separati da virgola. Gli amministratori "
                                    "di sistema vengono rifiutati.",
            "account_raccoglitori": "Es. svc-businesslog, svc-registro (separati da virgola). Sono i programmi che leggono "
                                    "i registri di tutti i server ogni pochi minuti: i loro accessi restano nell'archivio "
                                    "ma non riempiono gli «accessi degli amministratori», e lo svuotamento del registro fatto "
                                    "da loro non è un allarme. L'account con cui gira questo raccoglitore vale già.",
        }
        widgets = {"ricevuta_destinatari": forms.Textarea(attrs={"rows": 2}),
                   "orario_inizio": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "orario_fine": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    CAMPI_FLUSSI_FACOLTATIVI = ("conservazione_accessi_mesi", "conservazione_riservati_mesi",
                                "conservazione_apparati_mesi", "conservazione_consultazioni_mesi")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome in self.CAMPI_FLUSSI_FACOLTATIVI:
            self.fields[nome].required = False  # vuoto = resta il valore salvato

    def _mesi_flusso(self, codice: str) -> int:
        from . import flussi

        f = flussi.FLUSSI[codice]
        mesi = self.cleaned_data.get(f.campo)
        if mesi is None:
            return getattr(self.instance, f.campo, None) or f.predefinito
        if mesi < f.minimo:
            if codice == flussi.ADS:
                raise forms.ValidationError("Il provvedimento del Garante chiede almeno 6 mesi.")
            raise forms.ValidationError(f"Almeno {f.minimo} mes{'e' if f.minimo == 1 else 'i'} per questo flusso.")
        if mesi > flussi.MASSIMO_MESI:
            raise forms.ValidationError(f"Al massimo {flussi.MASSIMO_MESI} mesi.")
        return mesi

    def clean_conservazione_mesi(self):
        return self._mesi_flusso("ads")

    def clean_conservazione_accessi_mesi(self):
        return self._mesi_flusso("accessi")

    def clean_conservazione_riservati_mesi(self):
        return self._mesi_flusso("riservati")

    def clean_conservazione_apparati_mesi(self):
        return self._mesi_flusso("apparati")

    def clean_conservazione_consultazioni_mesi(self):
        return self._mesi_flusso("consultazioni")

    def clean_ricevuta_destinatari(self):
        from .ricevute import indirizzi_di_amministratori, indirizzi_non_validi, leggi_indirizzi

        indirizzi = leggi_indirizzi(self.cleaned_data.get("ricevuta_destinatari") or "")
        errati = indirizzi_non_validi(indirizzi)
        if errati:
            raise forms.ValidationError(f"Indirizzi non validi: {', '.join(errati)}.")
        ads = indirizzi_di_amministratori(indirizzi)
        if ads:
            raise forms.ValidationError(f"{', '.join(ads)}: sono amministratori di sistema e non possono ricevere la "
                                        "ricevuta che controlla il loro operato. Scegliere direzione, DPO o RDD.")
        return ", ".join(indirizzi)

    def clean_syslog_indirizzo(self):
        v = (self.cleaned_data.get("syslog_indirizzo") or "0.0.0.0").strip()
        try:
            ipaddress.ip_address(v)
        except ValueError as exc:
            raise forms.ValidationError("Serve un indirizzo IP del server (0.0.0.0 = tutte le schede di rete).") from exc
        return v

    def clean_syslog_porta(self):
        p = self.cleaned_data["syslog_porta"]
        if not 1 <= p <= 65535:
            raise forms.ValidationError("Porta non valida.")
        return p


class FonteForm(forms.ModelForm):
    class Meta:
        model = FonteLog
        fields = ["nome", "tipo", "ruolo", "host", "ou_pc", "indirizzi_ip", "canali", "eventi", "audit_sql", "audit_kerberos",
                  "silenzio_max_ore", "attiva", "audit_file", "cartelle_file", "audit_stampe", "stampe_nomi", "audit_usb"]
        labels = {
            "nome": "Nome", "tipo": "Come arrivano i log", "ruolo": "Che cos'è", "host": "Server da leggere",
            "ou_pc": "Unità organizzativa dei PC", "indirizzi_ip": "Indirizzi da cui arrivano i messaggi",
            "canali": "Registri da leggere", "eventi": "Cosa leggere", "silenzio_max_ore": "Avvisa se muta per più di (ore)",
            "attiva": "Attiva", "audit_file": "Accessi ai file", "cartelle_file": "Cartelle sorvegliate",
            "audit_stampe": "Stampe", "stampe_nomi": "Registra anche il nome del documento", "audit_usb": "Dispositivi USB",
            "audit_sql": "Server SQL: accessi a SQL Server", "audit_kerberos": "Biglietti Kerberos rifiutati (4769)",
        }
        help_texts = {
            "host": "Solo per «Server Windows»: nome (es. DC01) o indirizzo IP.",
            "ou_pc": "Solo per «Tutti i PC del dominio»: es. OU=Computer,DC=azienda,DC=local. Vuota = tutto il dominio "
                     "(senza i server già aggiunti come fonte a sé).",
            "indirizzi_ip": "Solo per «Syslog»: uno o più IP separati da virgola. Gli altri indirizzi vengono ignorati.",
            "canali": "Server e PC Windows: di solito Security,System.",
            "silenzio_max_ore": "0 = non avvisare. Un controller di dominio non resta mai muto per un'ora; un NAS anche per un giorno.",
            "audit_file": "File server: eventi 4663/4670 delle cartelle che hanno la voce di controllo (la stessa che usa "
                          "BusinessLog). «Anche le letture» registra ogni apertura.",
            "cartelle_file": "Come «Controllo files» di BusinessLog: una cartella per riga, con il percorso sul file server. "
                             "Dopo una barra si può scegliere cosa registrare, es. «D:\\Dati\\Progetti | letture, scritture, "
                             "eliminazioni». Vuoto = tutte le cartelle con la voce di controllo.",
            "audit_stampe": "Registro PrintService/Operational, evento 307: sul server di stampa e, per le stampanti "
                            "collegate direttamente, sui PC.",
            "stampe_nomi": "Spento = il titolo del documento non viene salvato nemmeno nell'archivio.",
            "audit_sql": "Legge anche il registro Application: accessi non riusciti (18456, con il motivo), accessi di sa e "
                         "degli amministratori, SQL Server Audit (33205). Su SQL Server: «Controllo accessi» almeno sugli "
                         "accessi non riusciti.",
            "audit_kerberos": "Solo controller di dominio, solo gli errori. Spento di serie: utile per cercare servizi mal "
                              "configurati o tentativi di attacco ai biglietti, ma rumoroso.",
            "audit_usb": "Chiavette e dischi collegati (6416, Partition/Diagnostic 1006) e file copiati, aperti o "
                         "eliminati sulle unità rimovibili (4663, «Controlla Archivio rimovibile»).",
        }
        widgets = {"cartelle_file": forms.Textarea(attrs={"rows": 3, "placeholder": "D:\\Dati\\Progetti | letture, scritture, eliminazioni"})}

    REGISTRI_NOTI = {"security", "system", "application", "setup", "forwardedevents"}

    def clean_canali(self):
        """Nomi dei registri di Windows: Security, System… o un registro «Fornitore/Operational»."""
        valore = self.cleaned_data.get("canali") or ""
        canali = [c.strip() for c in valore.split(",") if c.strip()]
        sbagliati = [c for c in canali if c.lower() not in self.REGISTRI_NOTI and "/" not in c]
        if sbagliati:
            raise forms.ValidationError(
                f"Registro di Windows non riconosciuto: {', '.join(sbagliati)}. Di solito «Security,System». "
                "Cosa raccogliere dai file si sceglie in «Accessi ai file».")
        return ",".join(canali)

    def clean(self):
        dati = super().clean()
        tipo = dati.get("tipo")
        if tipo in FonteLog.TIPI_VIRTUALI:
            # Microsoft 365 e portale: le righe le porta il portale, niente da leggere né da configurare qui.
            altra = FonteLog.objects.filter(tipo=tipo).exclude(pk=self.instance.pk).first()
            if altra:
                self.add_error("tipo", f"C'è già la fonte «{altra.nome}» di questo tipo: basta una.")
            for campo in ("audit_file", "audit_stampe", "stampe_nomi", "audit_usb", "audit_sql", "audit_kerberos"):
                dati[campo] = "" if campo == "audit_file" else False
            dati["cartelle_file"], dati["host"], dati["indirizzi_ip"] = "", "", ""
            return dati
        riservati = dati.get("audit_file") or dati.get("audit_stampe") or dati.get("audit_usb")
        if riservati and not Impostazioni.corrente().controlli_lavoratori_ok:
            raise forms.ValidationError(
                "Accessi ai file, stampe e USB si accendono solo dopo la conferma «Informativa ai dipendenti e accordi "
                "verificati» nelle Impostazioni (sotto).")
        if tipo == FonteLog.TIPO_WINDOWS and not (dati.get("host") or "").strip():
            self.add_error("host", "Indicare il server da leggere.")
        if tipo == FonteLog.TIPO_DOMINIO:
            from . import ad

            if not ad.configurato():
                self.add_error("tipo", "L'elenco dei PC si legge da Active Directory: serve la connessione LDAP del portale "
                                       "(Setup Wizard › LDAP).")
            ou = (dati.get("ou_pc") or "").strip()
            if ou and "dc=" not in ou.lower():
                self.add_error("ou_pc", "Scrivere il percorso completo, es. OU=Computer,DC=azienda,DC=local.")
        for errore in regole.errori_cartelle(dati.get("cartelle_file") or ""):
            self.add_error("cartelle_file", errore)
        if tipo == FonteLog.TIPO_SYSLOG:
            ips = [x.strip() for x in (dati.get("indirizzi_ip") or "").replace(";", ",").split(",") if x.strip()]
            if not ips:
                self.add_error("indirizzi_ip", "Indicare almeno un indirizzo IP.")
            for ip in ips:
                try:
                    ipaddress.ip_address(ip)
                except ValueError:
                    self.add_error("indirizzi_ip", f"«{ip}» non è un indirizzo IP.")
            dati["indirizzi_ip"] = ", ".join(ips)
        return dati


class AmministratoreForm(forms.ModelForm):
    class Meta:
        model = AmministratoreSistema
        fields = ["nome", "tipo", "societa", "account", "ambito", "nominato_il", "documento_nomina", "prossima_revisione",
                  "revocato_il", "note"]
        labels = {
            "nome": "Nome e cognome", "tipo": "Tipo", "societa": "Società (se esterno)", "account": "Account usati",
            "ambito": "Sistemi che amministra", "nominato_il": "Nominato il", "documento_nomina": "Lettera di nomina (PDF)",
            "prossima_revisione": "Prossima revisione", "revocato_il": "Revocato il", "note": "Note",
        }
        help_texts = {"account": "Es. mrossi, adm-mrossi, root su ESXi. Servono a riconoscere i suoi accessi nel registro."}
        widgets = {"nominato_il": _Data(), "prossima_revisione": _Data(), "revocato_il": _Data(),
                   "ambito": forms.Textarea(attrs={"rows": 2}), "note": forms.Textarea(attrs={"rows": 2})}

    def clean_documento_nomina(self):
        f = self.cleaned_data.get("documento_nomina")
        if f and hasattr(f, "content_type"):
            if not str(f.name).lower().endswith(".pdf"):
                raise forms.ValidationError("Caricare la nomina in PDF.")
            if f.size > 10 * 1024 * 1024:
                raise forms.ValidationError("File troppo grande (massimo 10 MB).")
        return f


class ApparatoForm(forms.ModelForm):
    password = forms.CharField(label="Password", required=False, widget=forms.PasswordInput(render_value=False),
                               help_text="Lasciare vuoto per tenere quella salvata.")

    class Meta:
        model = ApparatoInfra
        fields = ["nome", "tipo", "indirizzo", "porta", "utente", "verifica_certificato", "attivo"]
        labels = {"nome": "Nome", "tipo": "Tipo", "indirizzo": "Indirizzo (nome o IP)", "porta": "Porta",
                  "utente": "Utente in sola lettura", "verifica_certificato": "Verifica il certificato HTTPS", "attivo": "Attivo"}
        help_texts = {"verifica_certificato": "Lasciare spento per i certificati autofirmati di ESXi e iLO."}

    field_order = ["nome", "tipo", "indirizzo", "porta", "utente", "password", "verifica_certificato", "attivo"]


class IndagineForm(forms.ModelForm):
    # Non si salva: guida la compilazione e chiede il dato che serve (una persona, un PC, un file).
    soggetto = forms.ChoiceField(label="Su cosa indaghi", required=False, choices=(
        ("persona", "Una persona"), ("pc", "Un PC o un server"), ("file", "Un file, una cartella, una stampante o una chiavetta"),
        ("tutti", "Tutti, nel periodo")))

    class Meta:
        model = Indagine
        fields = ["motivo", "riferimento", "account", "dal", "al", "filtro_testo"]
        labels = {"motivo": "Motivo", "riferimento": "Riferimento", "account": "Persone (account)", "dal": "Dal",
                  "al": "Al", "filtro_testo": "Cerca nel percorso, stampante o dispositivo"}
        help_texts = {"motivo": "Cosa è stato rilevato e perché serve guardare questi dati (es. sospetto furto di "
                                "disegni del cliente X segnalato il …). Resta nell'audit."}
        widgets = {"dal": _Data(), "al": _Data(), "motivo": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        dati = super().clean()
        if dati.get("dal") and dati.get("al") and dati["al"] < dati["dal"]:
            self.add_error("al", "La fine viene prima dell'inizio.")
        if len((dati.get("motivo") or "").strip()) < 20:
            self.add_error("motivo", "Scrivere il motivo in modo comprensibile (almeno una frase).")
        soggetto = dati.get("soggetto")
        if soggetto == "persona" and not (dati.get("account") or "").strip():
            self.add_error("account", "Indicare almeno un account, oppure scegliere «Tutti, nel periodo».")
        elif soggetto in ("pc", "file") and not (dati.get("filtro_testo") or "").strip():
            self.add_error("filtro_testo", "Indicare il PC o l'indirizzo IP." if soggetto == "pc"
                           else "Indicare il file, la cartella, la stampante o la chiavetta.")
        elif soggetto == "tutti":
            dati["account"] = ""  # il campo è nascosto: un valore rimasto restringerebbe senza dirlo
        return dati


class VerificaForm(forms.ModelForm):
    class Meta:
        model = VerificaAnnuale
        fields = ["eseguita_il", "eseguita_da", "esito", "rilievi", "azioni"]
        labels = {"eseguita_il": "Verifica eseguita il", "eseguita_da": "Da (nome e ruolo)", "esito": "Esito",
                  "rilievi": "Rilievi", "azioni": "Azioni decise"}
        widgets = {"eseguita_il": _Data(), "rilievi": forms.Textarea(attrs={"rows": 3}), "azioni": forms.Textarea(attrs={"rows": 3})}


class ProvaRipristinoForm(forms.ModelForm):
    class Meta:
        model = ProvaRipristino
        fields = ["eseguita_il", "cosa", "esito", "nota"]
        labels = {"eseguita_il": "Eseguita il", "cosa": "Cosa è stato ripristinato", "esito": "Esito",
                  "nota": "Come è andata"}
        widgets = {"eseguita_il": _Data()}
        help_texts = {"nota": "Es. «giorno 14/10 ripristinato dal NAS in una cartella di prova, verifica del sigillo riuscita»."}

    def clean_eseguita_il(self):
        from django.utils import timezone

        valore = self.cleaned_data["eseguita_il"]
        if valore > timezone.localdate():
            raise forms.ValidationError("La data non può essere nel futuro.")
        return valore


class InvioReportForm(forms.ModelForm):
    """Invio programmato di un report: acceso, frequenza, formato, destinatari (Report › Invio programmato)."""

    class Meta:
        model = InvioReport
        fields = ["attivo", "frequenza", "formato", "destinatari"]
        labels = {"attivo": "Acceso", "frequenza": "Frequenza", "formato": "Formato", "destinatari": "Destinatari"}

    def clean_formato(self):
        from . import reportistica

        formato = self.cleaned_data["formato"]
        formati = reportistica.PER_CODICE[self.instance.codice].formati
        return formato if formato in formati else formati[0]

    def clean(self):
        from . import reportistica

        dati = super().clean()
        validi, scartati = reportistica.destinatari_invio(self.instance.codice, dati.get("destinatari", ""))
        if scartati:
            perche = ("non validi o di amministratori di sistema" if reportistica.PER_CODICE[self.instance.codice].controlla_ads
                      else "non validi")
            self.add_error("destinatari", f"Indirizzi {perche}: {', '.join(scartati)}.")
        if dati.get("attivo") and not validi:
            self.add_error("destinatari", "Per accendere l'invio serve almeno un destinatario.")
        return dati
