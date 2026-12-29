from __future__ import annotations

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import (
    Audit,
    AuditAgenda,
    AuditEsito,
    AuditIsms,
    AuditIsmsControllo,
    AuditIsmsRequisito,
    AuditPersona,
    Auditor,
    ChecklistSezione,
    ProgrammaAudit,
    Processo,
    RigaProgramma,
)
from .services.audit import conflitti_imparzialita
from core.persone_tendine import tendina_utenti_form as _tendina_utenti

_DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
_DATETIME = forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


class AuditorForm(forms.ModelForm):
    norme = forms.MultipleChoiceField(
        choices=Auditor.NORME, required=False, widget=forms.CheckboxSelectMultiple,
        label="Norme per cui è abilitato", help_text="Nessuna selezione = abilitato per tutte le norme.",
    )

    class Meta:
        model = Auditor
        fields = [
            "interno", "user", "nome_esterno", "ente_esterno",
            "req_diploma", "req_norme", "req_tecniche_audit", "req_settore", "req_esperienza_2_anni",
            "requisiti_verificati_il", "qualifica_scadenza", "audit_svolti_pregressi", "formazione_processi_il", "attivo",
        ]
        widgets = {"requisiti_verificati_il": _DATE, "formazione_processi_il": _DATE, "qualifica_scadenza": _DATE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["norme"].initial = sorted(self.instance.norme_abilitate_set)
        _tendina_utenti(self, "user")

    def save(self, commit=True):
        self.instance.norme_abilitate = ",".join(self.cleaned_data.get("norme") or [])
        return super().save(commit=commit)


class ProgrammaAuditForm(forms.ModelForm):
    class Meta:
        model = ProgrammaAudit
        fields = ["anno", "rif_riesame", "periodi", "esclusioni_27002"]
        widgets = {
            "anno": forms.NumberInput(attrs={"min": 2020, "max": 2100}),
            "periodi": forms.Textarea(attrs={"rows": 3}),
            "esclusioni_27002": forms.Textarea(attrs={"rows": 3}),
        }


class RigaProgrammaForm(forms.ModelForm):
    class Meta:
        model = RigaProgramma
        fields = [
            "processo", "ordine", "area", "enti", "punti_9100", "punti_45001", "punti_14001",
            "punti_27001", "punti_pdr125", "altre_normative", "note",
        ]
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["processo"].required = True
        self.fields["processo"].queryset = Processo.objects.filter(Q(attivo=True) | Q(pk=self.instance.processo_id))
        for nome in ("area", "enti", "punti_9100", "punti_45001", "punti_14001", "punti_27001", "punti_pdr125", "altre_normative"):
            self.fields[nome].required = False
            self.fields[nome].widget = forms.HiddenInput()

    def clean(self):
        dati = super().clean()
        processo = dati.get("processo")
        if processo:
            dati.update(area=f"{processo} (Rev.{processo.revisione})"[:255], enti=processo.enti, altre_normative=processo.procedure[:500])
            for nome in ("punti_9100", "punti_45001", "punti_14001", "punti_27001", "punti_pdr125"):
                dati[nome] = getattr(processo, nome)
        return dati


class AuditForm(forms.ModelForm):
    aggiorna_schede = forms.BooleanField(required=False, label="Adotta le revisioni attuali del catalogo",
        help_text="Solo in bozza: aggiorna schede e domande non compilate. Riesamina i criteri personalizzati del piano.")
    class Meta:
        model = Audit
        fields = [
            "numero", "programma", "righe", "tipo", "modulo", "en9100", "iso45001", "iso14001", "iso27001", "pdr125", "part145",
            "checklist_norme", "checklist_argomenti", "ripresa_da",
            "lead_auditor", "auditor", "processi_catalogo", "processi", "punti_norma", "procedure_criteri", "esclusioni",
            "data_inizio", "data_fine", "durata_stimata", "sede",
            "metodo_intervista", "metodo_esame_documenti", "metodo_osservazione_diretta",
            "metodo_verifica_evidenze", "imparzialita_deroga_motivo",
        ]
        widgets = {
            "data_inizio": _DATE,
            "data_fine": _DATE,
            "processi": forms.Textarea(attrs={"rows": 3}),
            "punti_norma": forms.Textarea(attrs={"rows": 3}),
            "procedure_criteri": forms.Textarea(attrs={"rows": 3}),
            "esclusioni": forms.Textarea(attrs={"rows": 2}),
            "imparzialita_deroga_motivo": forms.Textarea(attrs={"rows": 2}),
            "auditor": forms.CheckboxSelectMultiple(),
            "righe": forms.CheckboxSelectMultiple(),
            "checklist_argomenti": forms.CheckboxSelectMultiple(),
        }
        help_texts = {
            "numero": "Lascia vuoto per la numerazione automatica RAIS-AAAA-NN.",
            "imparzialita_deroga_motivo": "I conflitti di indipendenza richiedono un diverso auditor (MT CN 12). Se le impostazioni ammettono la deroga, motivala qui: la approva l'RDD.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["numero"].required = False
        from .models import ChecklistModello
        from .services.checklist_norme import argomenti_attivi

        scelte = list(self.instance.checklist_argomenti.values_list("pk", flat=True)) if self.instance.pk else []
        self.fields["checklist_argomenti"].queryset = ChecklistModello.objects.filter(
            Q(pk__in=argomenti_attivi().values("pk")) | Q(pk__in=scelte)).order_by("titolo", "revisione")
        self.fields["ripresa_da"].queryset = Audit.objects.exclude(stato=Audit.STATO_ANNULLATO).exclude(
            pk=self.instance.pk).order_by("-data_inizio", "-numero")
        self.fields["ripresa_da"].label_from_instance = lambda a: f"{a.numero} · {a.data_inizio:%d/%m/%Y}"
        self.fields["ripresa_da"].empty_label = "Nessuno"
        self.fields["modulo"].required = False
        for nome, label in {"en9100": "EN 9100", "iso45001": "ISO 45001", "iso14001": "ISO 14001", "iso27001": "ISO/IEC 27001", "pdr125": "UNI/PdR 125", "righe": "Righe del programma (facoltativo)"}.items():
            self.fields[nome].label = label
        self.fields["processi"].required = False
        self.fields["processi"].widget = forms.HiddenInput()
        self.fields["processi_catalogo"].required = True
        selezionati = self.instance.processi_catalogo.values_list("pk", flat=True) if self.instance.pk else []
        self.fields["processi_catalogo"].queryset = Processo.objects.filter(Q(attivo=True) | Q(pk__in=selezionati))
        self.fields["processi_catalogo"].label = "Processi da verificare"
        self.fields["processi_catalogo"].help_text = "Seleziona dal catalogo. Codici e revisioni vengono conservati nel piano; criteri vuoti vengono compilati dalle schede."
        self.fields["processi_catalogo"].widget = forms.CheckboxSelectMultiple(choices=self.fields["processi_catalogo"].choices)
        self.fields["lead_auditor"].queryset = Auditor.objects.filter(attivo=True)
        self.fields["auditor"].queryset = Auditor.objects.filter(attivo=True)
        programma = self.data.get("programma") if self.is_bound else self.initial.get("programma", self.instance.programma_id)
        programma = getattr(programma, "pk", programma)
        try:
            programma = int(programma) if programma else None
        except (TypeError, ValueError):
            programma = None
        self.fields["righe"].queryset = RigaProgramma.objects.filter(programma_id=programma).order_by("ordine", "id")

    def clean_modulo(self):
        return self.cleaned_data.get("modulo") or self.instance.modulo or Audit.MODULO_SGI

    def clean(self):
        dati = super().clean()
        if dati.get("modulo") == Audit.MODULO_ISMS:
            # MT CN 276: l'audit ISMS verifica sempre ISO/IEC 27001 e 27002:2022.
            dati["iso27001"] = True
        processi = list(dati.get("processi_catalogo") or [])
        precedenti = {} if dati.get("aggiorna_schede") else {p["id"]: p for p in (self.instance.processi_snapshot or [])}
        schede = [precedenti.get(p.pk, p.snapshot()) for p in processi]
        if processi:
            dati["processi"] = "\n".join(f'{p["codice"]} - {p["nome"]} (Rev.{p["revisione"]})' for p in schede)
            if not dati.get("procedure_criteri"):
                dati["procedure_criteri"] = "\n".join(f'{p["codice"]}: {p["procedure"]}' for p in schede if p["procedure"])
            if not dati.get("punti_norma"):
                dati["punti_norma"] = "\n".join(
                    f'{p["codice"]} - {label}: {p.get(campo, "")}' for p in schede
                    for flag, campo, label in [("en9100", "punti_9100", "EN 9100"), ("iso45001", "punti_45001", "ISO 45001"), ("iso14001", "punti_14001", "ISO 14001"),
                                               ("iso27001", "punti_27001", "ISO 27001"), ("pdr125", "punti_pdr125", "PdR 125")]
                    if dati.get(flag) and p.get(campo))
        self.instance.processi_snapshot = schede
        inizio, fine = dati.get("data_inizio"), dati.get("data_fine")
        if inizio and fine and fine < inizio:
            self.add_error("data_fine", "La data finale non può precedere quella iniziale.")
        if not any(dati.get(campo) for campo in ("en9100", "iso45001", "iso14001", "iso27001", "pdr125")):
            raise ValidationError("Seleziona almeno una norma di riferimento.")
        conflitti = conflitti_imparzialita(
            processi=dati.get("processi") or "",
            lead=dati.get("lead_auditor"),
            auditor=dati.get("auditor") or [],
        )
        utenti_team = {a.user_id for a in [dati.get("lead_auditor"), *list(dati.get("auditor") or [])] if a and a.user_id}
        conflitti.extend(str(p) for p in processi if p.responsabile_id in utenti_team)
        if conflitti:
            from .services.programma import deroga_imparzialita_ammessa

            if not deroga_imparzialita_ammessa():
                self.add_error(
                    "imparzialita_deroga_motivo",
                    "Possibile conflitto di imparzialità per: " + ", ".join(conflitti) + ". Assegna un auditor indipendente: una nota non supera il requisito MT CN 12.",
                )
            elif not (dati.get("imparzialita_deroga_motivo") or "").strip():
                self.add_error(
                    "imparzialita_deroga_motivo",
                    "Conflitto di imparzialità per: " + ", ".join(conflitti) + ". Assegna un auditor indipendente oppure motiva la deroga: dovrà approvarla l'RDD.",
                )
        return dati

    @property
    def sezioni(self):
        gruppi = [
            ("1. Campo di audit", "Scegli i processi dal catalogo e le norme applicabili.",
             "numero programma righe tipo processi_catalogo aggiorna_schede en9100 iso45001 iso14001 iso27001 pdr125 part145"),
            ("2. Checklist", "Le norme spuntate e i processi caricano le loro domande; qui aggiungi quelle per argomento o cliente.",
             "checklist_norme checklist_argomenti ripresa_da"),
            ("3. Criteri e limiti", "Lascia i criteri vuoti per usare quelli delle schede processo. Precisa le esclusioni.",
             "punti_norma procedure_criteri esclusioni"),
            ("4. Team e indipendenza", "Assegna il Lead Auditor e il team; motiva eventuali conflitti.",
             "lead_auditor auditor imparzialita_deroga_motivo"),
            ("5. Date e metodo", "Salva il piano, poi completa persone e agenda dalla scheda audit.",
             "data_inizio data_fine durata_stimata sede metodo_intervista metodo_esame_documenti metodo_osservazione_diretta metodo_verifica_evidenze"),
        ]
        return [{"titolo": titolo, "aiuto": aiuto, "campi": [self[n] for n in nomi.split()]} for titolo, aiuto, nomi in gruppi]


class ProcessoForm(forms.ModelForm):
    motivo = forms.CharField(max_length=500, label="Motivo della revisione", help_text="Descrivi cosa cambia. Per una nuova scheda: prima emissione.")
    versione = forms.IntegerField(widget=forms.HiddenInput(), required=False)

    class Meta:
        model = Processo
        fields = ["codice", "nome", "categoria", "tipo", "ruolo_owner", "responsabile", "enti", "scopo", "input", "output",
                  "rischi", "indicatori", "procedure", "fonte_documentale", "punti_9100", "punti_45001", "punti_14001", "punti_27001",
                  "punti_pdr125", "criticita", "frequenza_mesi", "requisiti_cliente", "attivo"]
        widgets = {nome: forms.Textarea(attrs={"rows": 3}) for nome in
                   ("scopo", "input", "output", "rischi", "indicatori", "procedure")}
        labels = {"input": "Ingressi", "output": "Risultati attesi", "indicatori": "Indicatori, obiettivi e frequenza di misura",
                  "procedure": "Procedure e documenti di riferimento (codice e revisione)", "frequenza_mesi": "Frequenza audit (mesi)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["versione"] = self.instance.revisione if self.instance.pk else 0
        from anagrafica.models import RuoloOperativo

        owner = self.fields["ruolo_owner"]
        owner.queryset = RuoloOperativo.objects.filter(is_active=True).order_by("nome")
        owner.label_from_instance = lambda r: r.etichetta
        _tendina_utenti(self, "responsabile")
        for nome in ("responsabile", "scopo", "input", "output", "rischi", "indicatori", "procedure"):
            self.fields[nome].required = True
        self.fields["criticita"].required = False
        self.fields["frequenza_mesi"].min_value = 1
        self.fields["frequenza_mesi"].max_value = 12

    def clean_criticita(self):
        return self.cleaned_data.get("criticita") or 2

    def clean_frequenza_mesi(self):
        valore = self.cleaned_data["frequenza_mesi"]
        if not 1 <= valore <= 12:
            raise ValidationError("MT CN 12: indica una frequenza fra 1 e 12 mesi.")
        return valore

    def clean_codice(self):
        codice = self.cleaned_data["codice"].strip().upper()
        if Processo.objects.filter(codice__iexact=codice).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Codice processo già utilizzato.")
        return codice

    def clean(self):
        dati = super().clean()
        if self.instance.pk and dati.get("versione") != self.instance.revisione:
            raise ValidationError("La scheda è stata aggiornata da un altro utente. Ricarica prima di salvare.")
        return dati


class AuditPersonaForm(forms.ModelForm):
    class Meta:
        model = AuditPersona
        fields = ["nome", "funzione_ente", "email", "ruolo", "data_intervista", "intervistato"]
        widgets = {"data_intervista": _DATE}


class AuditAgendaForm(forms.ModelForm):
    class Meta:
        model = AuditAgenda
        fields = ["quando", "processo", "processo_area", "attivita", "auditor", "ordine"]
        widgets = {"quando": _DATETIME, "attivita": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, audit=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.audit = audit
        self.fields["processo"].queryset = audit.processi_catalogo.all() if audit else Processo.objects.none()
        self.fields["processo"].required = True
        self.fields["processo_area"].required = False
        self.fields["processo_area"].widget = forms.HiddenInput()
        self.fields["attivita"].required = True
        self.fields["attivita"].help_text = "Cosa verificherai, su quale campione e con quale metodo."

    def clean(self):
        dati = super().clean()
        processo = dati.get("processo")
        if processo:
            scheda = next((p for p in self.audit.processi_snapshot if p["id"] == processo.pk), None)
            dati["processo_area"] = (f'{scheda["codice"]} - {scheda["nome"]}' if scheda else str(processo))[:255]
        quando = dati.get("quando")
        if quando and self.audit:
            from django.utils import timezone
            giorno = timezone.localtime(quando).date()
            if not self.audit.data_inizio <= giorno <= (self.audit.data_fine or self.audit.data_inizio):
                self.add_error("quando", "L'attività deve ricadere nelle date del piano.")
        return dati


class ComunicazioneAuditForm(forms.Form):
    metodo = forms.ChoiceField(choices=Audit.COM_CHOICES)
    deroga_motivo = forms.CharField(
        required=False, widget=forms.Textarea(attrs={"rows": 2}),
        label="Note sulla comunicazione (non modificano il preavviso minimo)",
    )


class AuditRapportoForm(forms.ModelForm):
    class Meta:
        model = Audit
        fields = ["giudizio", "punti_forza"]
        widgets = {
            "giudizio": forms.Textarea(attrs={"rows": 4}),
            "punti_forza": forms.Textarea(attrs={"rows": 4}),
        }


class AuditEsitoForm(forms.ModelForm):
    versione = forms.IntegerField(required=False, widget=forms.HiddenInput())
    class Meta:
        model = AuditEsito
        fields = ["esito", "gravita", "clausola", "documento", "revisione_documento", "campione", "data_verifica", "evidenze", "requisito_atteso", "scostamento", "responsabile_azione", "scadenza_azione"]
        widgets = {nome: forms.Textarea(attrs={"rows": 3}) for nome in ["campione", "evidenze", "requisito_atteso", "scostamento"]}
        widgets.update(data_verifica=_DATE, scadenza_azione=_DATE)
        labels = {"documento": "Documento o registrazione verificata", "revisione_documento": "Revisione / versione",
                  "campione": "Campione: identificativi e quantita", "evidenze": "Risultato osservato / motivazione N/A",
                  "scostamento": "Scostamento dal requisito / opportunita di miglioramento"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["versione"] = self.instance.versione
        _tendina_utenti(self, "responsabile_azione")
        if self.instance.ofi_id:
            for nome in self.Meta.fields:
                self.fields[nome].disabled = True


    def clean(self):
        dati = super().clean()
        if self.instance.pk and dati.get("versione", 0) not in (self.instance.versione, None if self.instance.versione == 0 else -1):
            raise ValidationError("Questa verifica e stata aggiornata altrove. Ricarica prima di salvare: il tuo testo resta nel modulo.")
        from django.utils import timezone
        if dati.get("data_verifica") and dati["data_verifica"] > timezone.localdate():
            self.add_error("data_verifica", "La verifica non puo avere una data futura.")
        if dati.get("data_verifica") and dati.get("scadenza_azione") and dati["scadenza_azione"] < dati["data_verifica"]:
            self.add_error("scadenza_azione", "La scadenza non puo precedere la verifica.")
        if not self.instance.strutturato and dati.get("esito") in AuditEsito.ESITI_RILIEVO and not (
            dati.get("evidenze") or ""
        ).strip():
            self.add_error("evidenze", "Descrivi l'evidenza che genera il rilievo.")
        if dati.get("esito") != AuditEsito.ESITO_NC:
            dati["gravita"] = ""
        return dati


class AuditDomandaAggiuntivaForm(forms.ModelForm):
    sezione = forms.ModelChoiceField(queryset=ChecklistSezione.objects.none(), required=False)

    class Meta:
        model = AuditEsito
        fields = ["processo", "sezione", "punti_aggiuntivi", "testo_aggiuntivo", "esito", "evidenze"]
        widgets = {
            "testo_aggiuntivo": forms.Textarea(attrs={"rows": 3}),
            "evidenze": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, audit=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["processo"].queryset = audit.processi_catalogo.all() if audit else Processo.objects.none()
        modello_ids = audit.esiti.filter(domanda__isnull=False).values_list(
            "domanda__sezione__modello_id", flat=True,
        ) if audit else []
        self.fields["sezione"].queryset = ChecklistSezione.objects.filter(
            modello_id__in=set(modello_ids),
        ).order_by("ordine")

    def clean(self):
        dati = super().clean()
        if not dati.get("processo") and not dati.get("sezione"):
            raise ValidationError("Collega la domanda a un processo del piano o a una sezione della checklist.")
        return dati


class ValutazioneRddForm(forms.ModelForm):
    class Meta:
        model = Audit
        fields = ["valutazione_rdd", "car_autorizzate"]
        widgets = {
            "valutazione_rdd": forms.Textarea(attrs={"rows": 4}),
            "car_autorizzate": forms.Textarea(attrs={"rows": 2}),
        }


# ---------------------------------------------------------------------------
# Audit ISMS: MOD.171 (siti) e MOD.168 (testata, modifiche, valutazioni, righe)
# ---------------------------------------------------------------------------

class AuditIsmsPianoForm(forms.ModelForm):
    class Meta:
        model = AuditIsms
        fields = ["sito_id", "sito_campo", "sito_remoto", "sito_funzioni"]
        widgets = {
            "sito_campo": forms.Textarea(attrs={"rows": 2}),
            "sito_funzioni": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {"sito_campo": "Campo d'applicazione / indirizzo del sito", "sito_remoto": "Attività da remoto (S/N)"}


class AuditIsmsRapportoForm(forms.ModelForm):
    class Meta:
        model = AuditIsms
        fields = [
            "remoto_percentuale", "remoto_date", "remoto_ore", "campo_date", "campo_ore",
            "sito_indirizzo", "campo_applicazione", "numero_addetti", "turni",
            "modifiche_sistema", "modifiche_sistema_note", "modifiche_campo", "modifiche_campo_note",
            "modifiche_addetti", "modifiche_addetti_note", "modifiche_altro",
            "efficacia_ncmi", "report_precedenti", "commenti_precedenti",
        ]
        widgets = {
            "sito_indirizzo": forms.Textarea(attrs={"rows": 2}),
            "campo_applicazione": forms.Textarea(attrs={"rows": 3}),
            "modifiche_sistema_note": forms.Textarea(attrs={"rows": 2}),
            "modifiche_campo_note": forms.Textarea(attrs={"rows": 2}),
            "modifiche_addetti_note": forms.Textarea(attrs={"rows": 2}),
            "modifiche_altro": forms.Textarea(attrs={"rows": 2}),
        }
        help_texts = {
            "numero_addetti": "Gli addetti comprendono titolari, soci e personale dipendente di tutti i turni.",
            "efficacia_ncmi": "Se non efficaci, rilascia una NC maggiore.",
        }

    def clean_remoto_percentuale(self):
        valore = self.cleaned_data.get("remoto_percentuale")
        if valore is not None and valore > 100:
            raise ValidationError("La percentuale va da 0 a 100.")
        return valore


class _RigaIsmsForm(forms.ModelForm):
    def clean(self):
        dati = super().clean()
        if dati.get("rilievo") == "NC" and not dati.get("gravita"):
            self.add_error("gravita", "Indica se la NC è maggiore o minore.")
        if dati.get("rilievo") and not (dati.get("evidenze") or "").strip():
            self.add_error("evidenze", "Descrivi l'evidenza del rilievo.")
        return dati


class AuditIsmsRequisitoForm(_RigaIsmsForm):
    class Meta:
        model = AuditIsmsRequisito
        fields = ["evidenze", "rilievo", "gravita"]
        widgets = {"evidenze": forms.Textarea(attrs={"rows": 2})}


class AuditIsmsControlloForm(_RigaIsmsForm):
    class Meta:
        model = AuditIsmsControllo
        fields = ["livello", "evidenze", "rilievo", "gravita"]
        widgets = {"evidenze": forms.Textarea(attrs={"rows": 2})}
        labels = {"evidenze": "Commento / note"}

    def clean(self):
        dati = super().clean()
        istanza = self.instance
        livello = dati.get("livello")
        if livello is not None and istanza.livello_soa is not None and livello != istanza.livello_soa \
                and not (dati.get("evidenze") or "").strip():
            self.add_error("evidenze", f"Il livello differisce dalla SoA ({istanza.livello_soa}): motiva nel commento.")
        return dati
