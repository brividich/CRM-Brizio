from __future__ import annotations

from django import forms
from django.db.models import Q
from django.utils import timezone

from core import naming

from .models import (
    DipendenteAnagraficaAziendale,
    DipendenteAnagraficaCivile,
    FiglioACarico,
    SkillMatrixConfig,
    SogliaCopertura,
    TipoVisitaMedica,
    VisitaMedica,
)
from .models_formazione import (
    AttestatoFormazioneConfig,
    ElearningConfig,
    TrainingAttachment,
    TrainingCourse,
    TrainingCompletionRule,
    TrainingCourseVersion,
    TrainingEnrollment,
    TrainingInstructor,
    TrainingLesson,
    TrainingLessonAttendance,
    TrainingPlan,
    TrainingProvider,
    TrainingProviderDocument,
    TrainingScanIntakeConfig,
    TrainingRequirementRule,
    TrainingSession,
    TrainingSlide,
    TrainingQuizQuestion,
    TrainingQuizOption,
)
from .models_sorveglianza import (
    AliasEsameProtocollo,
    AliasEsitoIdoneita,
    RefertoIntakeConfig,
)


# NOTE: i form Fornitore* sono stati spostati nel modulo `fornitori.forms`
# insieme alle view dei fornitori. Vedere `fornitori/forms.py`.


def _docenti_in_forza(tieni=None):
    """Docenti attivi per le tendine, esclusi gli interni non più in forza.

    ``tieni``: docente già salvato sulla sessione/lezione, che resta scelto anche
    se nel frattempo è cessato.
    """
    from core.persone_tendine import cessati_anagrafica_subquery

    qs = TrainingInstructor.objects.filter(is_active=True).exclude(
        tipo="INTERNO", legacy_anagrafica_id__in=cessati_anagrafica_subquery()
    )
    tieni = getattr(tieni, "pk", tieni)
    if str(tieni or "").isdigit():
        qs = qs | TrainingInstructor.objects.filter(pk=int(tieni))
    return qs.order_by("nome")


class PrivateClearableFileInput(forms.ClearableFileInput):
    """ClearableFileInput per file su storage privato (senza URL pubblico).

    Il widget standard, in rendering, chiama ``value.url`` per costruire il link
    "Attualmente: ...". Con ``PrivateAnagraficaStorage`` quell'accesso solleva
    ``NotImplementedError`` (i file non sono esposti su /media/). Qui sopprimiamo
    il link: mostriamo solo lo stato "file presente" + checkbox di rimozione,
    senza mai accedere a ``.url``.
    """

    template_name = "anagrafica/widgets/private_clearable_file_input.html"

    def is_initial(self, value):
        # Lo standard fa `bool(value and getattr(value, "url", False))`, che
        # innesca l'accesso a .url. Qui basta che esista un file salvato.
        return bool(value and getattr(value, "name", None))

    def format_value(self, value):
        # Non restituiamo un oggetto con .url: evita che il template provi a
        # leggerlo. Il nome file basta per mostrare "file presente".
        if self.is_initial(value):
            return getattr(value, "name", "")
        return None


class DipendenteLegacyForm(forms.Form):
    nome = forms.CharField(max_length=200, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Nome"}))
    cognome = forms.CharField(max_length=200, required=False, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Cognome"}))
    aliasusername = forms.CharField(max_length=200, required=False, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Alias login"}))
    matricola = forms.CharField(max_length=100, required=False, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Matricola"}))
    reparto = forms.CharField(max_length=200, required=False, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Reparto"}))
    mansione = forms.CharField(max_length=200, required=False, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Mansione"}))
    ruolo = forms.CharField(max_length=200, required=False, widget=forms.TextInput(attrs={"class": "ana-input", "placeholder": "Ruolo"}))
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={"class": "ana-input", "placeholder": "login@dominio"}))
    email_notifica = forms.EmailField(required=False, widget=forms.EmailInput(attrs={"class": "ana-input", "placeholder": "nome@example.com"}))
    attivo = forms.BooleanField(required=False, initial=True)

    # Nome e cognome entrano nel portale anche a mano: senza normalizzazione
    # convivono "BOVA" (import massivo) e "Bova" (inserimento manuale).
    def clean_nome(self):
        return naming.normalizza_parte(self.cleaned_data.get("nome"))

    def clean_cognome(self):
        return naming.normalizza_parte(self.cleaned_data.get("cognome"))


class _InputConSuggerimenti(forms.TextInput):
    """Campo di testo con elenco di suggerimenti (``<datalist>``): si sceglie o si scrive."""

    def __init__(self, suggerimenti, attrs=None):
        super().__init__(attrs)
        self.suggerimenti = suggerimenti

    def render(self, name, value, attrs=None, renderer=None):
        from django.utils.html import format_html, format_html_join

        lista_id = f"{(attrs or {}).get('id') or name}-suggerimenti"
        attrs = {**(attrs or {}), "list": lista_id, "autocomplete": "off"}
        opzioni = format_html_join("", '<option value="{}"></option>', ((v,) for v in self.suggerimenti()))
        return format_html('{}<datalist id="{}">{}</datalist>', super().render(name, value, attrs, renderer),
                           lista_id, opzioni)


def _indirizzi_titolo_studio():
    from .services.titoli_studio import indirizzi_a_catalogo

    visti = []
    for _livello, nomi in indirizzi_a_catalogo():
        visti.extend(n for n in nomi if n not in visti)
    return sorted(visti)

class PatenteSelect(forms.NullBooleanSelect):
    """Sì / No / Non indicato: il vuoto non vale «No» (vedi services.dati_mancanti)."""

    def __init__(self, attrs=None):
        super().__init__(attrs)
        self.choices = (("unknown", "Non indicato"), ("true", "Sì"), ("false", "No"))


class AnagraficaCivileForm(forms.ModelForm):
    class Meta:
        model = DipendenteAnagraficaCivile
        exclude = ["legacy_anagrafica_id", "updated_by", "updated_at"]
        widgets = {
            "foto": PrivateClearableFileInput(attrs={"class": "dp-input", "accept": "image/*"}),
            # format="%Y-%m-%d": input HTML5 type="date" richiede ISO per precompilarsi,
            # altrimenti Django renderizza in formato locale (gg/mm/aaaa) e il browser
            # mostra il campo vuoto pur con il dato presente.
            "data_nascita": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "luogo_nascita": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Comune di nascita"}),
            "provincia_nascita": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Es. PI oppure PISA", "style": "text-transform:uppercase"}),
            "nazionalita": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Es. Italiana"}),
            "genere": forms.Select(attrs={"class": "dp-input"}),
            "indirizzo_residenza": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Via/Piazza..."}),
            "citta_residenza": forms.TextInput(attrs={"class": "dp-input"}),
            "provincia_residenza": forms.TextInput(attrs={"class": "dp-input", "maxlength": 5, "style": "text-transform:uppercase"}),
            "nazione_residenza": forms.TextInput(attrs={"class": "dp-input"}),
            "cap_residenza": forms.TextInput(attrs={"class": "dp-input", "maxlength": 10}),
            "indirizzo_domicilio": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Se diverso dalla residenza"}),
            "citta_domicilio": forms.TextInput(attrs={"class": "dp-input"}),
            "nazione_domicilio": forms.TextInput(attrs={"class": "dp-input"}),
            "cap_domicilio": forms.TextInput(attrs={"class": "dp-input", "maxlength": 10}),
            "codice_fiscale": forms.TextInput(attrs={"class": "dp-input", "maxlength": 16, "style": "text-transform:uppercase"}),
            "titolo_studio": forms.Select(attrs={"class": "dp-input"}),
            "titolo_studio_dettaglio": _InputConSuggerimenti(_indirizzi_titolo_studio, attrs={
                "class": "dp-input", "placeholder": "Es. Perito meccanico, Ingegneria meccanica"}),
            "email_privata": forms.EmailInput(attrs={"class": "dp-input"}),
            "telefono_privato": forms.TextInput(attrs={"class": "dp-input", "placeholder": "+39 ..."}),
            "patente_auto": PatenteSelect(attrs={"class": "dp-input"}),
            "nome_banca": forms.TextInput(attrs={"class": "dp-input"}),
            "iban": forms.TextInput(attrs={"class": "dp-input", "maxlength": 34, "style": "text-transform:uppercase", "placeholder": "IT..."}),
            "intestatario_conto": forms.TextInput(attrs={"class": "dp-input"}),
            "percentuale_disabilita": forms.NumberInput(attrs={"class": "dp-input", "step": "0.01", "min": "0", "max": "100", "placeholder": "es. 46.00"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Titolo di studio dall'elenco unico (10/12/2026): livello e indirizzo seguono la voce
        # (``DipendenteAnagraficaCivile.save``), niente più testo libero né doppioni.
        for nome in ("titolo_studio", "titolo_studio_dettaglio"):
            self.fields.pop(nome, None)
        campo = self.fields.get("titolo_studio_voce")
        if campo is None:
            return
        from django.db.models import Q

        from .models import TitoloStudio
        from .services.titoli_studio_catalogo import testo_di, voci_raggruppate

        attuale_id = self.instance.titolo_studio_voce_id if self.instance.pk else None
        campo.queryset = TitoloStudio.objects.filter(Q(attivo=True) | Q(pk=attuale_id or 0))
        scelte = [("", "— Non indicato —")]
        for etichetta, voci in voci_raggruppate():
            scelte.append((etichetta, [(v.pk, v.indirizzo or f"{etichetta} (indirizzo non indicato)") for v in voci]))
        if attuale_id and not self.instance.titolo_studio_voce.attivo:
            scelte.append(("Non più in elenco", [(attuale_id, str(self.instance.titolo_studio_voce))]))
        campo.choices = scelte
        campo.widget.attrs["class"] = "dp-input"
        if self.instance.pk and not attuale_id and (self.instance.titolo_studio or self.instance.titolo_studio_dettaglio):
            campo.label = f"Titolo di studio (oggi scritto: «{testo_di(self.instance)}», scegli la voce)"

    def save(self, commit=True):
        if "titolo_studio_voce" in self.changed_data and not self.cleaned_data.get("titolo_studio_voce"):
            # Voce tolta di proposito: via anche livello e indirizzo, altrimenti si ricollegherebbe.
            self.instance.titolo_studio = ""
            self.instance.titolo_studio_dettaglio = ""
        return super().save(commit=commit)

    def clean_codice_fiscale(self):
        return self.cleaned_data.get("codice_fiscale", "").upper().strip()

    def clean_iban(self):
        return self.cleaned_data.get("iban", "").replace(" ", "").upper()


class FiglioACaricoForm(forms.ModelForm):
    class Meta:
        model = FiglioACarico
        fields = ["nome", "data_nascita"]
        widgets = {
            "nome": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Nome (facoltativo)"}),
            # type="date" richiede il valore in formato ISO (YYYY-MM-DD), altrimenti
            # il browser non precompila il campo con la data già salvata.
            "data_nascita": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
        }


FiglioACaricoFormSet = forms.inlineformset_factory(
    DipendenteAnagraficaCivile,
    FiglioACarico,
    form=FiglioACaricoForm,
    extra=1,
    can_delete=True,
)


class AnagraficaAziendaleForm(forms.ModelForm):
    class Meta:
        model = DipendenteAnagraficaAziendale
        exclude = [
            "legacy_anagrafica_id", "updated_by", "updated_at",
            "tipologia_contratto", "livello_inquadramento",
            "caporeparto_legacy_id",
            # Reparto, area aziendale e ruolo aziendale non si modificano più da
            # qui: sono governati dagli spostamenti organizzativi
            # (DipendenteAssegnazione), che li assegnano insieme con una sola
            # decorrenza e la verifica di idoneità. Lasciarli editabili anche di
            # qui creerebbe un secondo scrittore capace di desincronizzare
            # l'assetto reale dall'assegnazione in corso.
            "area", "area_aziendale", "ruolo_aziendale",
            # Il capo indicato a mano si gestisce da «Coerenza capi» (con la
            # ricerca della persona, non con un ID); l'account pre-offboarding e
            # la data di cessazione li scrivono uscita e rientro del dipendente.
            "capo_eccezione_legacy_id", "capo_eccezione_motivo",
            "utente_id_pre_offboarding", "data_cessazione",
        ]
        widgets = {
            "badge": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Codice badge fisico"}),
            "taglia_scarpe": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Es. 42"}),
            "taglia_pantalone": forms.TextInput(attrs={"class": "dp-input", "placeholder": "Es. 48 oppure 50/34"}),
            "taglia_maglia": forms.Select(attrs={"class": "dp-input"}),
            # format="%Y-%m-%d": vedi nota in AnagraficaCivileForm — senza ISO esplicito
            # l'input type="date" appare vuoto anche con il valore presente.
            "data_consenso_privacy": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "data_prima_assunzione": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "data_assunzione_ultima": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "data_cessazione": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "prova_data_inizio": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "prova_data_fine": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "email_aziendale": forms.EmailInput(attrs={"class": "dp-input"}),
            "telefono_aziendale": forms.TextInput(attrs={"class": "dp-input", "placeholder": "+39 ..."}),
            "motivo_esclusione_conteggi": forms.TextInput(
                attrs={"class": "dp-input", "placeholder": "Es. amministratore, RSPP esterno"}
            ),
            "motivo_no_mail": forms.TextInput(
                attrs={"class": "dp-input", "placeholder": "Es. richiesta della persona del 10-12-2026"}
            ),
        }

    def clean(self):
        cleaned = super().clean()
        if "escluso_dai_conteggi" in self.fields and not cleaned.get("escluso_dai_conteggi"):
            cleaned["motivo_esclusione_conteggi"] = ""
        if "no_mail_portale" in self.fields and not cleaned.get("no_mail_portale"):
            cleaned["motivo_no_mail"] = ""
        return cleaned

    def clean_badge(self):
        val = self.cleaned_data.get("badge", "").strip()
        if val:
            stripped = val.lstrip("0")
            return stripped if stripped else "0"
        return val


# Schede del pannello «Modifica» della card «Anagrafica aziendale» (scheda
# dipendente): solo il raggruppamento a video, il form resta uno.
AZIENDALE_SCHEDE = {
    "contatti": ("Badge e contatti", ["badge", "email_aziendale", "telefono_aziendale"]),
    "rapporto": ("Rapporto di lavoro", [
        "data_prima_assunzione", "data_assunzione_ultima", "prova_data_inizio", "prova_data_fine",
    ]),
    "organico": ("Organico e privacy", [
        "escluso_dai_conteggi", "motivo_esclusione_conteggi", "consenso_privacy", "data_consenso_privacy",
    ]),
    "mail": ("Mail", ["no_mail_portale", "motivo_no_mail"]),
    "taglie": ("Taglie", ["taglia_scarpe", "taglia_pantalone", "taglia_maglia"]),
}


# ---------------------------------------------------------------------------
# Visite mediche
# ---------------------------------------------------------------------------

class VisitaMedicaForm(forms.ModelForm):
    """Form di registrazione/modifica visita medica.

    Il referto è gestito come FileField separato: la view crea un
    ``DocumentoDipendente`` di tipo VISITA_MEDICA_REFERTO e lo aggancia
    a ``visita.referto_documento``.
    """

    referto_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "dp-input", "accept": ".pdf,image/*"}),
        help_text="Referto/documento allegato (opzionale). Storage privato.",
    )

    class Meta:
        model = VisitaMedica
        fields = [
            "tipo", "data_svolgimento", "esito", "a_richiesta", "scadenza_medico",
            "prescrizioni", "medico_competente", "note",
        ]
        labels = {"scadenza_medico": "Richiamo indicato dal medico",
                  "a_richiesta": "A richiesta (non è un rinnovo)"}
        widgets = {
            "tipo": forms.Select(attrs={"class": "dp-input"}),
            "data_svolgimento": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "esito": forms.Select(attrs={"class": "dp-input"}),
            "a_richiesta": forms.CheckboxInput(),
            "scadenza_medico": forms.DateInput(attrs={"class": "dp-input", "type": "date"}, format="%Y-%m-%d"),
            "prescrizioni": forms.Textarea(attrs={"class": "dp-input", "rows": 3}),
            "medico_competente": forms.TextInput(attrs={"class": "dp-input"}),
            "note": forms.Textarea(attrs={"class": "dp-input", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        tipi = TipoVisitaMedica.objects.filter(is_active=True)
        if self.instance.pk and self.instance.tipo_id:
            tipi = TipoVisitaMedica.objects.filter(
                Q(is_active=True) | Q(pk=self.instance.tipo_id)
            )
        self.fields["tipo"].queryset = tipi.order_by("nome")

    def clean_data_svolgimento(self):
        data = self.cleaned_data.get("data_svolgimento")
        if data and data > timezone.localdate():
            raise forms.ValidationError("La data di svolgimento non può essere nel futuro.")
        return data

    def clean_scadenza_medico(self):
        richiamo = self.cleaned_data.get("scadenza_medico")
        svolta = self.cleaned_data.get("data_svolgimento")
        if richiamo and svolta and richiamo <= svolta:
            raise forms.ValidationError("Il richiamo deve essere successivo alla data della visita.")
        return richiamo

    def clean_referto_file(self):
        """SEC (audit A8): solo PDF/PNG/JPEG, verificati dal contenuto."""
        f = self.cleaned_data.get("referto_file")
        if f:
            from .services.referti_file import UploadMimeValidationError, valida_referto
            try:
                valida_referto(f)
            except UploadMimeValidationError as exc:
                raise forms.ValidationError(str(exc))
        return f

    def clean(self):
        from .services.visite import errore_esito_note

        cleaned = super().clean()
        errore = errore_esito_note(cleaned.get("esito"), cleaned.get("note"))
        if errore:
            self.add_error("note", errore)
        if cleaned.get("a_richiesta") and cleaned.get("scadenza_medico"):
            self.add_error("scadenza_medico", "Una visita a richiesta non ha scadenza: togli il richiamo "
                                              "o la spunta «A richiesta».")
        return cleaned


# ---------------------------------------------------------------------------
# Formazione HR (PATCH-03)
# ---------------------------------------------------------------------------

_FM = {"class": "fm-input"}
_FM_SELECT = {"class": "fm-input fm-select"}
_FM_TEXTAREA = {"class": "fm-input", "rows": 3}
_FM_DATE = {"class": "fm-input js-datepicker", "type": "date"}
_FM_NUMBER = {"class": "fm-input"}
_FM_CHECK = {"class": "fm-check"}


class TrainingScanIntakeConfigForm(forms.ModelForm):
    """Cartella di acquisizione delle scansioni e regole di conferma (singleton).

    La conferma automatica è l'unico campo di questa pagina che cambia il
    significato di un dato: acceso, una presenza può finire registrata senza
    che nessuno l'abbia guardata. Per questo il default resta spento e i due
    freni (celle dubbie, iscritti non tutti firmati) restano visibili accanto.
    """

    class Meta:
        model = TrainingScanIntakeConfig
        fields = [
            "attiva", "cartella", "sposta_elaborati", "max_file_per_giro",
            "conferma_automatica", "auto_solo_senza_dubbie", "auto_solo_se_tutti_firmati",
        ]
        widgets = {
            "cartella": forms.TextInput(attrs={
                "placeholder": r"\\server\condivisione\cartella",
                "style": "font-family:ui-monospace,Consolas,monospace;",
            }),
            "max_file_per_giro": forms.NumberInput(attrs={"min": 1, "max": 500}),
        }

    def clean_cartella(self):
        return (self.cleaned_data.get("cartella") or "").strip()

    def clean(self):
        dati = super().clean()
        if dati.get("attiva") and not (dati.get("cartella") or "").strip():
            self.add_error("cartella", "Serve una cartella per attivare l'acquisizione.")
        return dati


class AttestatoFormazioneConfigForm(forms.ModelForm):
    """Testi/opzioni del template attestato di formazione (singleton),
    modificabili da Impostazioni Anagrafica HR."""

    class Meta:
        model = AttestatoFormazioneConfig
        fields = [
            "intestazione_eyebrow", "sezione_label",
            "titolo_partecipazione", "titolo_frequenza", "titolo_qualifica",
            "formula_attestazione",
            "firma_responsabile_label", "firma_dipendente_label",
            "responsabile_default", "mostra_dati_personali",
            "nota_legale", "logo_url", "pie_organizzazione",
            "auto_salva_attestato", "cartella_attestati", "rigenera_se_esiste",
        ]
        widgets = {
            "intestazione_eyebrow":     forms.TextInput(attrs=_FM),
            "sezione_label":            forms.TextInput(attrs=_FM),
            "titolo_partecipazione":    forms.TextInput(attrs=_FM),
            "titolo_frequenza":         forms.TextInput(attrs=_FM),
            "titolo_qualifica":         forms.TextInput(attrs=_FM),
            "formula_attestazione":     forms.TextInput(attrs=_FM),
            "firma_responsabile_label": forms.TextInput(attrs=_FM),
            "firma_dipendente_label":   forms.TextInput(attrs=_FM),
            "responsabile_default":     forms.TextInput(attrs={**_FM, "placeholder": "Es. Ing. Mario Rossi (RSPP)"}),
            "mostra_dati_personali":    forms.CheckboxInput(attrs=_FM_CHECK),
            "nota_legale":              forms.Textarea(attrs={**_FM_TEXTAREA, "rows": 3}),
            "logo_url":                 forms.URLInput(attrs={**_FM, "placeholder": "https://… (vuoto = logo predefinito)"}),
            "pie_organizzazione":       forms.TextInput(attrs=_FM),
            "auto_salva_attestato":     forms.CheckboxInput(attrs=_FM_CHECK),
            "cartella_attestati":       forms.Select(attrs=_FM_SELECT),
            "rigenera_se_esiste":       forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo cartelle attive; etichetta vuota = cartella predefinita on-demand.
        from .models import CartellaDocumentoDipendente
        self.fields["cartella_attestati"].queryset = (
            CartellaDocumentoDipendente.objects.filter(attiva=True).order_by("ordine", "nome")
        )
        self.fields["cartella_attestati"].required = False
        self.fields["cartella_attestati"].empty_label = "Predefinita («Attestati formazione»)"


class TrainingPlanForm(forms.ModelForm):
    class Meta:
        model = TrainingPlan
        fields = [
            "codice", "nome", "categoria", "stato",
            "descrizione", "note",
            "ore_totali_stimate", "costo_stimato",
            "provider_esterno", "is_active",
        ]
        widgets = {
            "codice":             forms.TextInput(attrs=_FM),
            "nome":               forms.TextInput(attrs=_FM),
            "categoria":          forms.Select(attrs=_FM_SELECT),
            "stato":              forms.Select(attrs=_FM_SELECT),
            "descrizione":        forms.Textarea(attrs=_FM_TEXTAREA),
            "note":               forms.Textarea(attrs=_FM_TEXTAREA),
            "ore_totali_stimate": forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.5", "min": "0"}),
            "costo_stimato":      forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.01", "min": "0"}),
            "provider_esterno":   forms.CheckboxInput(attrs=_FM_CHECK),
            "is_active":          forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def clean_codice(self):
        return (self.cleaned_data.get("codice") or "").strip().upper()


class TrainingCourseForm(forms.ModelForm):
    class Meta:
        model = TrainingCourse
        fields = [
            "piano", "tipo", "categoria", "qualifica", "qualifica_effetto", "rinnova", "titolo", "descrizione",
            "ente_formativo",
            "durata_ore_teorica", "validita_mesi",
            "obbligatorio", "obbligatoria_ccnl", "costo_unitario",
            "fonte_obbligo", "riferimento_fonte", "articolo_fonte",
            "is_elearning", "quiz_punteggio_minimo",
            "stato", "note", "is_active", "riepilogo_amministrazione",
        ]
        widgets = {
            "piano":              forms.Select(attrs=_FM_SELECT),
            "tipo":               forms.Select(attrs=_FM_SELECT),
            "categoria":          forms.Select(attrs=_FM_SELECT),
            "qualifica":          forms.Select(attrs=_FM_SELECT),
            "qualifica_effetto":  forms.Select(attrs=_FM_SELECT),
            "rinnova":            forms.Select(attrs=_FM_SELECT),
            "ente_formativo":     forms.Select(attrs=_FM_SELECT),
            "fonte_obbligo":      forms.Select(attrs=_FM_SELECT),
            "riferimento_fonte":  forms.TextInput(attrs={**_FM, "placeholder": "es. Accordo Stato-Regioni 21/12/2011"}),
            "articolo_fonte":     forms.TextInput(attrs={**_FM, "placeholder": "es. art. 37 c. 2"}),
            "titolo":             forms.TextInput(attrs=_FM),
            "descrizione":        forms.Textarea(attrs=_FM_TEXTAREA),
            "durata_ore_teorica": forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.5", "min": "0.5"}),
            "validita_mesi":      forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
            "obbligatorio":       forms.CheckboxInput(attrs=_FM_CHECK),
            "obbligatoria_ccnl":  forms.CheckboxInput(attrs=_FM_CHECK),
            "costo_unitario":     forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.01", "min": "0"}),
            "is_elearning":       forms.CheckboxInput(attrs=_FM_CHECK),
            "quiz_punteggio_minimo": forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0", "max": "100"}),
            "stato":              forms.Select(attrs=_FM_SELECT),
            "note":               forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active":          forms.CheckboxInput(attrs=_FM_CHECK),
            "riepilogo_amministrazione": forms.CheckboxInput(attrs=_FM_CHECK),
        }
        labels = {"riepilogo_amministrazione": "Presenze in aula nel riepilogo per l'amministrazione"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["piano"].queryset = TrainingPlan.objects.filter(is_active=True).order_by("nome")
        from .models_formazione import TrainingCourseType
        self.fields["tipo"].queryset = TrainingCourseType.objects.filter(is_active=True).order_by("ordine", "nome")
        self.fields["tipo"].empty_label = "— Nessun tipo —"
        self.fields["tipo"].help_text = "Raggruppa i corsi nei filtri (Sicurezza, Normativo…). I tipi si gestiscono in «Tipi di corso»."
        # Categoria di rischio (deriva i fattori → pertinenza) e qualifica àncora
        # (competency management): entrambe opzionali, settabili in creazione/modifica.
        from .models import TipoQualifica
        from .models_rischi import CategoriaCorso
        self.fields["categoria"].queryset = CategoriaCorso.objects.filter(is_active=True).order_by("nome")
        self.fields["categoria"].required = False
        self.fields["categoria"].empty_label = "— Nessuna (nessuna derivazione rischio) —"
        self.fields["qualifica"].queryset = TipoQualifica.objects.filter(is_active=True).order_by("categoria", "nome")
        self.fields["qualifica"].required = False
        self.fields["qualifica"].empty_label = "— Nessuna (corso non legato a qualifica) —"
        # Base o aggiornamento: se il modulo non lo manda resta quello che il corso ha gia'.
        self.fields["qualifica_effetto"].required = False
        # Corso base di cui questo è l'aggiornamento: mai sé stesso né un suo aggiornamento.
        qs_base = TrainingCourse.objects.filter(is_active=True, rinnova__isnull=True).order_by("titolo")
        if self.instance and self.instance.pk:
            qs_base = qs_base.exclude(pk=self.instance.pk)
        self.fields["rinnova"].queryset = qs_base
        self.fields["rinnova"].required = False
        self.fields["rinnova"].empty_label = "— Nessuno (corso a sé) —"

        self.fields["ente_formativo"].queryset = TrainingProvider.objects.filter(is_active=True).order_by("nome")
        self.fields["ente_formativo"].required = False
        self.fields["ente_formativo"].empty_label = "— Nessuno —"

        # Etichette in italiano dove il modello le lascia in inglese.
        self.fields["is_elearning"].label = "Corso e-learning"
        self.fields["is_active"].label = "Corso attivo"
        # La spunta è una fonte di obbligo del motore dei requisiti: vale per tutti.
        self.fields["obbligatorio"].label = "Obbligatorio per tutti i dipendenti"
        self.fields["obbligatorio"].help_text = (
            "Il corso diventa richiesto a ogni persona in forza (origine «Corso obbligatorio per tutti»): "
            "compare in copertura, scadenzario e cruscotto. Per chiederlo solo ad alcune mansioni, "
            "reparti o ruoli lascia la spunta vuota e usa le regole d'obbligo o il Mansionario."
        )
        # Origine dell'obbligo: mai bloccante, i corsi storici non la compilano.
        self.fields["fonte_obbligo"].required = False
        self.fields["fonte_obbligo"].widget.choices = (
            [("", "— Non specificata —")] + list(TrainingCourse.FONTE_OBBLIGO_CHOICES)
        )

        # Dropdown qualifica raggruppato per tipologia (optgroups per categoria).
        from itertools import groupby
        _cat_labels = dict(TipoQualifica.CATEGORIA_CHOICES)
        _grouped = [("", self.fields["qualifica"].empty_label)]
        for _cat, _items in groupby(self.fields["qualifica"].queryset, key=lambda q: q.categoria):
            _grouped.append((_cat_labels.get(_cat, _cat), [(q.pk, q.nome) for q in _items]))
        self.fields["qualifica"].widget.choices = _grouped

        # Processi qualificati (MOD.128) che chiedono questo corso a tutte le persone
        # abilitate: righe di «Cosa serve a una persona» (tipo corso, tutti i ruoli),
        # gestibili anche dal lato corso. Quelle per ruolo si vedono qui ma si
        # modificano nel processo.
        try:
            from .models_mpq import ProcessoQualificato
            self.fields["processi_richiedenti"] = forms.ModelMultipleChoiceField(
                queryset=ProcessoQualificato.objects.select_related("cliente").order_by("cliente__nome", "nome"),
                required=False,
                label="Processi qualificati che lo richiedono (MOD.128)",
                help_text="Chi è abilitato a questi processi sarà tenuto a questo corso. Per limitarlo a "
                          "un ruolo o dargli una frequenza propria usa «Cosa serve a una persona» nel processo.",
                widget=forms.SelectMultiple(attrs={
                    "class": "fm-input fm-select", "size": "5",
                    "data-picker": "", "data-picker-placeholder": "Cerca processo qualificato…"}),
            )
            self.fields["processi_richiedenti"].label_from_instance = (
                lambda p: f"{p.nome} ({p.cliente.nome})")
            if self.instance and self.instance.pk:
                from .models_mpq import RequisitoPersona
                self.fields["processi_richiedenti"].initial = list(
                    RequisitoPersona.objects.filter(tipo=RequisitoPersona.TIPO_CORSO, corso=self.instance,
                                                    attivo=True)
                    .values_list("processo_id", flat=True).distinct())
        except Exception:
            pass
        self._aggiungi_campi_destinatari()

    # Destinatari: (campo del form, campo della regola, obbligatorio?)
    _DESTINATARI = (
        ("mansioni_obbligatorie", "competenza", True),
        ("mansioni_consigliate", "competenza", False),
        ("ruoli_obbligatori", "ruolo_operativo", True),
        ("rischio_obbligatorie", "mansione", True),
    )
    _ALTRI_TARGET = ("mansione", "area", "ruolo_operativo", "competenza", "legacy_anagrafica_id")

    def _aggiungi_campi_destinatari(self) -> None:
        """«A chi serve»: mansioni lavorative (obbligatorio o consigliato), ruoli e
        mansioni di rischio. Sono regole di obbligatorietà con un solo destinatario,
        le stesse della scheda corso e della scheda mansione."""
        from .models import Mansione, RuoloOperativo
        from .models_skillmatrix import CompetenzaSkm
        from .services.mansionario_struttura import TIPI_MANSIONE

        def picker(queryset, label, help_text, placeholder, etichetta=None):
            campo = forms.ModelMultipleChoiceField(
                queryset=queryset, required=False, label=label, help_text=help_text,
                widget=forms.SelectMultiple(attrs={
                    "class": "fm-input fm-select", "size": "6",
                    "data-picker": "", "data-picker-placeholder": placeholder}),
            )
            if etichetta:
                campo.label_from_instance = etichetta
            return campo

        mansioni = CompetenzaSkm.objects.filter(tipo__in=TIPI_MANSIONE, attiva=True).order_by("display")
        nome_mansione = lambda c: c.display or c.competenza_key  # noqa: E731
        self.fields["mansioni_obbligatorie"] = picker(
            mansioni, "Obbligatorio per le mansioni",
            "Entra in scadenzario, copertura e onboarding di chi è in lista sulla mansione, anche in addestramento.",
            "Cerca mansione…", nome_mansione)
        self.fields["mansioni_consigliate"] = picker(
            mansioni, "Consigliato per le mansioni",
            "Proposto a chi fa la mansione, senza scadenze.", "Cerca mansione…", nome_mansione)
        self.fields["ruoli_obbligatori"] = picker(
            RuoloOperativo.objects.filter(is_active=True).order_by("nome"), "Obbligatorio per i ruoli",
            "Per chi ricopre il ruolo.", "Cerca ruolo…")
        self.fields["rischio_obbligatorie"] = picker(
            Mansione.objects.filter(is_active=True).order_by("nome"), "Obbligatorio per le mansioni di rischio",
            "Per chi ha la mansione di rischio (DVR), anche ricavata dalla mansione lavorativa.",
            "Cerca mansione di rischio…")
        if self.instance and self.instance.pk:
            from .models_formazione import TrainingRequirementRule

            for nome, target, obbl in self._DESTINATARI:
                self.fields[nome].initial = list(
                    TrainingRequirementRule.objects.filter(
                        corso=self.instance, is_active=True, is_mandatory=obbl, **{f"{target}__isnull": False})
                    .values_list(f"{target}_id", flat=True))

    def clean_rinnova(self):
        base = self.cleaned_data.get("rinnova")
        if base is not None and self.instance and self.instance.pk:
            if base.pk == self.instance.pk:
                raise forms.ValidationError("Un corso non può essere l'aggiornamento di sé stesso.")
            if self.instance.aggiornamenti.exists():
                raise forms.ValidationError("Questo corso ha già degli aggiornamenti: è un corso base.")
        return base

    def clean_qualifica_effetto(self):
        return (self.cleaned_data.get("qualifica_effetto") or getattr(self.instance, "qualifica_effetto", "")
                or TrainingCourse.EFFETTO_BASE)

    def clean(self):
        cd = super().clean()
        doppie = set(cd.get("mansioni_obbligatorie") or []) & set(cd.get("mansioni_consigliate") or [])
        if doppie:
            nomi = ", ".join(sorted((m.display or m.competenza_key) for m in doppie))
            self.add_error("mansioni_consigliate", f"Già indicate come obbligatorie: {nomi}. Scegli una delle due.")
        return cd

    def salva_destinatari(self, corso, user=None) -> int:
        """Allinea le regole «a chi serve» del corso a quanto scelto. Tocca solo le
        regole con quel solo destinatario: quelle per area o persona, o con più
        destinatari, si gestiscono dalla scheda corso e restano com'erano."""
        from .models_formazione import TrainingRequirementRule

        if "mansioni_obbligatorie" not in self.fields:
            return 0
        cambi = 0
        for target in ("competenza", "ruolo_operativo", "mansione"):
            voluti: dict[int, bool] = {}
            for nome, t, obbl in self._DESTINATARI:
                if t != target:
                    continue
                for obj in self.cleaned_data.get(nome) or []:
                    voluti[obj.pk] = voluti.get(obj.pk, False) or obbl
            altri_vuoti = {f"{a}__isnull": True for a in self._ALTRI_TARGET if a != target}
            esistenti = {
                getattr(r, f"{target}_id"): r
                for r in TrainingRequirementRule.objects.filter(
                    corso=corso, piano__isnull=True, **{f"{target}__isnull": False}, **altri_vuoti)
            }
            for pk, obbl in voluti.items():
                r = esistenti.get(pk)
                if r is None:
                    TrainingRequirementRule.objects.create(
                        corso=corso, is_mandatory=obbl, is_active=True, created_by=user, **{f"{target}_id": pk})
                    cambi += 1
                elif r.is_mandatory != obbl or not r.is_active:
                    r.is_mandatory, r.is_active = obbl, True
                    r.save(update_fields=["is_mandatory", "is_active"])
                    cambi += 1
            for pk, r in esistenti.items():
                if pk not in voluti and r.is_active:
                    r.delete()
                    cambi += 1
        return cambi

    def salva_processi(self, corso) -> None:
        """Allinea i processi che chiedono il corso («Cosa serve a una persona», tipo corso).

        Processo spuntato senza requisito → nasce un requisito per tutti i ruoli, bloccante,
        che segue la validità del corso. Processo tolto → si tolgono solo i requisiti per
        tutti i ruoli nati così semplici (senza ruoli né frequenza propria); quelli per
        ruolo o con frequenza si gestiscono nel processo. Va chiamato dalla view dopo il
        salvataggio del corso (il create usa ``save(commit=False)`` senza ``save_m2m``)."""
        if "processi_richiedenti" not in self.fields:
            return
        from .models_mpq import RequisitoPersona

        scelti = {p.pk for p in (self.cleaned_data.get("processi_richiedenti") or [])}
        esistenti = list(RequisitoPersona.objects.filter(tipo=RequisitoPersona.TIPO_CORSO, corso=corso)
                         .prefetch_related("ruoli"))
        presenti = {r.processo_id for r in esistenti if r.attivo}
        for pid in scelti - presenti:
            RequisitoPersona.objects.create(processo_id=pid, tipo=RequisitoPersona.TIPO_CORSO, corso=corso,
                                            ricorrenza=RequisitoPersona.RICORRENZA_RICORRENTE,
                                            frequenza_mesi=None, bloccante=True)
        for r in esistenti:
            if (r.processo_id not in scelti and r.attivo and not r.ruoli.all()
                    and not r.frequenza_mesi and r.ricorrenza == RequisitoPersona.RICORRENZA_RICORRENTE):
                r.delete()

    def save(self, commit=True):
        """Alloca il codice ``YYNNN`` alla nascita del corso.

        Il codice non e' piu' un campo del form: si assegna qui, una volta sola,
        e non cambia piu' per tutta la vita del corso (attestati emessi, export e
        MOD.128 lo citano). I corsi storici conservano il loro codice: se
        l'istanza ne ha gia' uno non viene toccato.
        """
        corso = super().save(commit=False)
        if not (corso.codice or "").strip():
            from .services.formazione_numerazione import alloca_codice_corso
            corso.codice = alloca_codice_corso()
        if commit:
            corso.save()
            self.save_m2m()
        return corso


class TrainingProviderForm(forms.ModelForm):
    class Meta:
        model = TrainingProvider
        fields = [
            "nome", "partita_iva", "email", "telefono",
            "sito_web", "indirizzo", "accreditamento",
            "note", "is_active",
        ]
        widgets = {
            "nome":           forms.TextInput(attrs=_FM),
            "partita_iva":    forms.TextInput(attrs=_FM),
            "email":          forms.EmailInput(attrs=_FM),
            "telefono":       forms.TextInput(attrs=_FM),
            "sito_web":       forms.TextInput(attrs=_FM),
            "indirizzo":      forms.TextInput(attrs=_FM),
            "accreditamento": forms.TextInput(attrs=_FM),
            "note":           forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active":      forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def clean_nome(self):
        """Spazi collassati: due grafie della stessa società non devono convivere."""
        return " ".join((self.cleaned_data.get("nome") or "").split())


class TrainingProviderDocumentForm(forms.ModelForm):
    """Carica il documento di un ente o di un docente.

    Il proprietario (`azienda`/`docente`) non è nel form: lo fissa la view dalla
    pagina in cui ci si trova, così non è manipolabile dal POST.
    """

    class Meta:
        model = TrainingProviderDocument
        fields = ["tipo", "descrizione", "data_scadenza", "file"]
        widgets = {
            "tipo":          forms.Select(attrs=_FM_SELECT),
            "descrizione":   forms.TextInput(attrs=_FM),
            "data_scadenza": forms.DateInput(attrs=_FM_DATE, format="%Y-%m-%d"),
            "file":          forms.ClearableFileInput(attrs={"class": "fm-input"}),
        }


class TrainingInstructorForm(forms.ModelForm):
    class Meta:
        model = TrainingInstructor
        fields = [
            "tipo", "nome", "azienda", "ragione_sociale",
            "email", "telefono",
            "legacy_anagrafica_id",
            "qualification_notes", "is_active",
        ]
        widgets = {
            "tipo":                  forms.Select(attrs=_FM_SELECT),
            "nome":                  forms.TextInput(attrs=_FM),
            "azienda":               forms.Select(attrs=_FM_SELECT),
            "ragione_sociale":       forms.TextInput(attrs=_FM),
            "email":                 forms.EmailInput(attrs=_FM),
            "telefono":              forms.TextInput(attrs=_FM),
            "legacy_anagrafica_id":  forms.NumberInput(attrs={**_FM_NUMBER, "min": "1"}),
            "qualification_notes":   forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active":             forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        qs = TrainingProvider.objects.filter(is_active=True)
        if self.instance.pk and self.instance.azienda_id:
            # L'ente disattivato resta selezionabile sul docente che ce l'ha già,
            # altrimenti il primo salvataggio glielo toglierebbe di nascosto.
            qs = TrainingProvider.objects.filter(
                Q(is_active=True) | Q(pk=self.instance.azienda_id)
            )
        self.fields["azienda"].queryset = qs.order_by("nome")
        self.fields["azienda"].empty_label = "— Nessuna azienda formativa —"


class TrainingRequirementRuleForm(forms.ModelForm):
    class Meta:
        model = TrainingRequirementRule
        fields = [
            "corso", "piano",
            "mansione", "area", "ruolo_operativo", "competenza", "legacy_anagrafica_id",
            # `override_frequenza_mesi` non è nel form: il calcolo delle scadenze usa
            # la validità del corso e il campo non veniva applicato. Le regole che
            # l'hanno valorizzato compaiono in «Integrità dati».
            "is_mandatory",
            "data_inizio_validita", "data_fine_validita",
            "priority", "note", "is_active",
        ]
        widgets = {
            "corso":                   forms.Select(attrs=_FM_SELECT),
            "piano":                   forms.Select(attrs=_FM_SELECT),
            "mansione":                forms.Select(attrs=_FM_SELECT),
            "area":                    forms.Select(attrs=_FM_SELECT),
            "ruolo_operativo":         forms.Select(attrs=_FM_SELECT),
            "competenza":              forms.Select(attrs=_FM_SELECT),
            "legacy_anagrafica_id":    forms.NumberInput(attrs={**_FM_NUMBER, "min": "1"}),
            "is_mandatory":            forms.CheckboxInput(attrs=_FM_CHECK),
            "data_inizio_validita":    forms.DateInput(attrs=_FM_DATE),
            "data_fine_validita":      forms.DateInput(attrs=_FM_DATE),
            "priority":                forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
            "note":                    forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active":               forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models_skillmatrix import CompetenzaSkm
        from .services.mansionario_struttura import TIPI_MANSIONE

        campo = self.fields["competenza"]
        campo.queryset = CompetenzaSkm.objects.filter(tipo__in=TIPI_MANSIONE, attiva=True).order_by("display")
        campo.label_from_instance = lambda c: c.display or c.competenza_key
        campo.help_text = "Vale per chi è in lista sulla mansione nella skill matrix, anche in addestramento."
        # La persona si sceglie per nome (tendina ricercabile), non digitando l'id
        # legacy: il valore salvato resta l'intero del modello.
        self.fields["is_mandatory"].label = "Obbligatoria"
        self.fields["is_active"].label = "Regola attiva"
        self.fields["note"].widget.attrs["rows"] = 2
        persona = self.fields["legacy_anagrafica_id"]
        persona.label = "Persona"
        persona.help_text = ""
        try:
            from .views._helpers import _dipendenti_picker_rows
            scelte = [(r["id"], r["label"]) for r in _dipendenti_picker_rows()]
        except Exception:  # pragma: no cover - anagrafica legacy non raggiungibile
            scelte = []
        attuale = self.initial.get("legacy_anagrafica_id") or getattr(self.instance, "legacy_anagrafica_id", None)
        if attuale and attuale not in {v for v, _ in scelte}:
            scelte.append((attuale, f"#{attuale}"))
        persona.widget = forms.Select(choices=[("", "— Scegli la persona —")] + scelte, attrs=_FM_SELECT)

    def clean(self):
        cd = super().clean()
        targets = [
            cd.get("mansione"),
            cd.get("area"),
            cd.get("ruolo_operativo"),
            cd.get("competenza"),
            cd.get("legacy_anagrafica_id"),
        ]
        if not any(targets):
            raise forms.ValidationError(
                "Almeno uno dei target (mansione di rischio, area, ruolo operativo, mansione lavorativa, dipendente) "
                "deve essere valorizzato."
            )
        if cd.get("corso") and cd.get("piano"):
            raise forms.ValidationError("La regola può riguardare un corso oppure un piano, non entrambi.")
        if not cd.get("corso") and not cd.get("piano"):
            raise forms.ValidationError("Specificare il corso oppure il piano a cui si applica la regola.")
        return cd


class TrainingCompletionRuleForm(forms.ModelForm):
    class Meta:
        model = TrainingCompletionRule
        fields = [
            "ore_minime_percentuale", "presenza_minima_percentuale",
            "richiede_esame_finale", "richiede_firma_presenza",
            "richiede_attestato", "richiede_validazione_hr",
            "valid_from", "valid_to", "note", "is_active",
        ]
        widgets = {
            "ore_minime_percentuale":      forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0", "max": "100"}),
            "presenza_minima_percentuale": forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0", "max": "100"}),
            "richiede_esame_finale":       forms.CheckboxInput(attrs=_FM_CHECK),
            "richiede_firma_presenza":     forms.CheckboxInput(attrs=_FM_CHECK),
            "richiede_attestato":          forms.CheckboxInput(attrs=_FM_CHECK),
            "richiede_validazione_hr":     forms.CheckboxInput(attrs=_FM_CHECK),
            "valid_from":                  forms.DateInput(attrs=_FM_DATE),
            "valid_to":                    forms.DateInput(attrs=_FM_DATE),
            "note":                        forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active":                   forms.CheckboxInput(attrs=_FM_CHECK),
        }


# ── E-learning: slide e quiz dei micro-corsi ───────────────────────────────

class TrainingSlideForm(forms.ModelForm):
    def __init__(self, *args, corso=None, **kwargs):
        super().__init__(*args, **kwargs)
        from .models_elearning import TrainingElearningModulo
        self.fields["modulo"].required = False
        self.fields["modulo"].empty_label = "— nessun modulo —"
        self.fields["modulo"].queryset = (TrainingElearningModulo.objects.filter(corso=corso)
                                          if corso is not None else TrainingElearningModulo.objects.none())

    class Meta:
        model = TrainingSlide
        fields = ["titolo", "ordine", "modulo", "contenuto", "is_active"]
        widgets = {
            "modulo":    forms.Select(attrs=_FM),
            "titolo":    forms.TextInput(attrs=_FM),
            "ordine":    forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "1"}),
            "contenuto": forms.Textarea(attrs={**_FM_TEXTAREA, "rows": 10}),
            "is_active": forms.CheckboxInput(attrs=_FM_CHECK),
        }
        help_texts = {
            "contenuto": "Markdown: # titolo, **grassetto**, *corsivo*, liste con - , link [testo](https://…).",
        }


class TrainingQuizQuestionForm(forms.ModelForm):
    # Solo per il vero/falso: le opzioni «Vero» e «Falso» le crea il portale.
    vf_vera = forms.TypedChoiceField(
        required=False, label="L'affermazione è", coerce=lambda v: v == "1",
        choices=[("1", "Vera"), ("0", "Falsa")], widget=forms.Select(attrs=_FM),
    )

    class Meta:
        model = TrainingQuizQuestion
        fields = ["testo", "tipo", "ordine", "is_active"]
        widgets = {
            "tipo":      forms.Select(attrs=_FM),
            "testo":     forms.Textarea(attrs={**_FM_TEXTAREA, "rows": 2}),
            "ordine":    forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "1"}),
            "is_active": forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].required = False  # non inviato = risposta singola

    def clean_tipo(self):
        return self.cleaned_data.get("tipo") or TrainingQuizQuestion.TIPO_SINGOLA


class TrainingQuizOptionForm(forms.ModelForm):
    class Meta:
        model = TrainingQuizOption
        fields = ["testo", "ordine", "corretta"]
        widgets = {
            "testo":    forms.TextInput(attrs=_FM),
            "ordine":   forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "1"}),
            "corretta": forms.CheckboxInput(attrs=_FM_CHECK),
        }


class ElearningConfigForm(forms.ModelForm):
    # Chi può confermare le regole FAD (RSPP): username separati da virgola,
    # salvati come id utente (utenti.id) in ``conferma_fad_utente_ids``.
    conferma_fad_utenti = forms.CharField(
        required=False, label="Chi conferma le regole FAD (RSPP)",
        help_text="Username del portale separati da virgola. Il superuser può sempre confermare.",
        widget=forms.TextInput(attrs=_FM),
    )

    class Meta:
        model = ElearningConfig
        fields = ["quiz_punteggio_minimo_default", "validita_mesi_default", "max_tentativi_quiz", "libreoffice_path",
                  "finestra_rinnovo_giorni", "giorni_entro_default", "video_max_mb",
                  "promemoria_giorni_prima", "solleciti_giorni_dopo", "digest_responsabile_giorno",
                  "gradimento_attivo", "gradimento_domande"]
        widgets = {
            "gradimento_attivo":  forms.CheckboxInput(attrs=_FM_CHECK),
            "gradimento_domande": forms.Textarea(attrs={**_FM_TEXTAREA, "rows": 5}),
            "promemoria_giorni_prima": forms.TextInput(attrs={**_FM, "placeholder": "14,7,1"}),
            "solleciti_giorni_dopo":   forms.TextInput(attrs={**_FM, "placeholder": "1,7,14"}),
            "digest_responsabile_giorno": forms.Select(attrs=_FM),
            "finestra_rinnovo_giorni": forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
            "giorni_entro_default":    forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "1"}),
            "video_max_mb":            forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "1"}),
            "quiz_punteggio_minimo_default": forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0", "max": "100"}),
            "validita_mesi_default":         forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
            "max_tentativi_quiz":            forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
            "libreoffice_path":              forms.TextInput(attrs=_FM),
        }

    _CON_DEFAULT = ("finestra_rinnovo_giorni", "giorni_entro_default", "video_max_mb")
    # Scaletta promemoria: vuoto è una scelta (nessun avviso); non inviato = invariato.
    _SE_INVIATI = ("promemoria_giorni_prima", "solleciti_giorni_dopo", "digest_responsabile_giorno",
                   "gradimento_domande")

    def __init__(self, *args, puo_rspp: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        for nome in self._CON_DEFAULT + self._SE_INVIATI:  # non inviati = si tiene il valore attuale
            self.fields[nome].required = False
        # Separazione dei ruoli: chi conferma le regole FAD lo decide solo il
        # superuser, non chi le scrive (un editor non si nomina RSPP da solo).
        self.puo_rspp = puo_rspp
        if not puo_rspp:
            self.fields["conferma_fad_utenti"].disabled = True
            self.fields["conferma_fad_utenti"].help_text = "Modificabile solo dall'amministratore del portale."
        ids = [int(i) for i in (self.instance.conferma_fad_utente_ids or []) if str(i).isdigit()]
        if ids:
            from core.models import Profile
            nomi = Profile.objects.filter(legacy_user_id__in=ids).select_related("user").values_list("user__username", flat=True)
            self.fields["conferma_fad_utenti"].initial = ", ".join(sorted(nomi))

    def clean_conferma_fad_utenti(self):
        from core.models import Profile
        if not self.puo_rspp:
            return list(self.instance.conferma_fad_utente_ids or [])
        nomi = [n.strip() for n in (self.cleaned_data.get("conferma_fad_utenti") or "").split(",") if n.strip()]
        trovati = dict(Profile.objects.filter(user__username__in=nomi).values_list("user__username", "legacy_user_id"))
        mancanti = [n for n in nomi if n not in trovati]
        if mancanti:
            raise forms.ValidationError("Utenti non trovati: " + ", ".join(mancanti))
        return sorted(set(trovati.values()))

    def _clean_soglie(self, nome):
        from .services.elearning_promemoria import soglie
        testo = (self.cleaned_data.get(nome) or "").strip()
        valori = soglie(testo)
        pezzi = [p.strip() for p in testo.replace(";", ",").split(",") if p.strip()]
        if len(valori) != len(set(pezzi)):
            raise forms.ValidationError("Scrivi numeri di giorni fra 1 e 365 separati da virgola (es. 14,7,1).")
        return ",".join(str(v) for v in valori)

    def clean_promemoria_giorni_prima(self):
        return self._clean_soglie("promemoria_giorni_prima")

    def clean_solleciti_giorni_dopo(self):
        return self._clean_soglie("solleciti_giorni_dopo")

    def clean(self):
        dati = super().clean()
        for nome in self._CON_DEFAULT:
            if dati.get(nome) in (None, ""):
                dati[nome] = getattr(self.instance, nome)
        for nome in self._SE_INVIATI:
            if self.data is not None and nome not in self.data:
                dati[nome] = getattr(self.instance, nome)
        return dati

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.conferma_fad_utente_ids = self.cleaned_data.get("conferma_fad_utenti") or []
        if commit:
            obj.save()
        return obj


class TrainingCourseVersionForm(forms.ModelForm):
    class Meta:
        model = TrainingCourseVersion
        fields = [
            "version_label", "titolo_snapshot",
            "durata_ore_snapshot", "validita_mesi_snapshot",
            "data_inizio_validita", "data_fine_validita",
            "note", "is_active",
        ]
        widgets = {
            "version_label":          forms.TextInput(attrs=_FM),
            "titolo_snapshot":        forms.TextInput(attrs=_FM),
            "durata_ore_snapshot":    forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.5", "min": "0"}),
            "validita_mesi_snapshot": forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
            "data_inizio_validita":   forms.DateInput(attrs=_FM_DATE),
            "data_fine_validita":     forms.DateInput(attrs=_FM_DATE),
            "note":                   forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active":              forms.CheckboxInput(attrs=_FM_CHECK),
        }


class TrainingCourseDependencyForm(forms.Form):
    prerequisito_id = forms.IntegerField(
        label="Corso prerequisito",
        widget=forms.Select(attrs=_FM_SELECT),
    )
    obbligatorio = forms.BooleanField(
        required=False, initial=True,
        widget=forms.CheckboxInput(attrs=_FM_CHECK),
    )

    def __init__(self, *args, corso_principale=None, **kwargs):
        super().__init__(*args, **kwargs)
        qs = TrainingCourse.objects.filter(is_active=True).order_by("titolo")
        if corso_principale:
            qs = qs.exclude(pk=corso_principale.pk)
        choices = [(c.pk, f"[{c.codice}] {c.titolo}") for c in qs]
        self.fields["prerequisito_id"].widget.choices = [("", "— Seleziona corso —")] + choices


class TrainingSessionForm(forms.ModelForm):
    class Meta:
        model = TrainingSession
        fields = [
            # Lo stato non si sceglie a mano: nasce «Pianificata», diventa «In corso» da sé
            # (formazione_aula.aggiorna_stati), «Completata»/«Annullata» solo da
            # «Chiudi l'edizione» / «Annulla» e si torna indietro con «Riapri».
            "corso", "modalita",
            "data_inizio", "data_fine", "sede",
            "docente", "docente_ente", "docente_nome", "note",
        ]
        widgets = {
            "corso":           forms.Select(attrs=_FM_SELECT),
            "modalita":        forms.Select(attrs=_FM_SELECT),
            "data_inizio":     forms.DateInput(attrs=_FM_DATE),
            "data_fine":       forms.DateInput(attrs=_FM_DATE),
            "sede":            forms.TextInput(attrs=_FM),
            "docente":         forms.Select(attrs=_FM_SELECT),
            "docente_ente":    forms.Select(attrs=_FM_SELECT),
            "docente_nome":    forms.TextInput(attrs=_FM),
            "note":            forms.Textarea(attrs=_FM_TEXTAREA),
        }
        labels = {"docente_ente": "Ente come docente"}
        help_texts = {
            "docente_ente": "Da usare quando il docente nominativo non è noto (es. webinar erogato dall'ente): "
                            "alternativo al docente, non insieme.",
        }

    # ── Materiale e note ereditati dal corso ─────────────────────────
    # Un\'edizione nasce quasi sempre "come la precedente": dispense, programma e
    # avvertenze del corso si ripropongono qui pre-spuntati, e si deselezionano
    # quelli non pertinenti. Copia e non collegamento — vedi
    # ``services.formazione_pianificazione.copia_allegati_dal_corso``.
    allegati_dal_corso = forms.ModelMultipleChoiceField(
        queryset=TrainingAttachment.objects.none(),
        required=False,
        label="Materiale del corso da riportare su questa edizione",
        widget=forms.CheckboxSelectMultiple(attrs={"class": "fm-check"}),
    )
    copia_note_corso = forms.BooleanField(
        required=False, initial=False,
        label="Riporta le note del corso",
        help_text="Aggiunge le note del corso in coda a quelle dell\'edizione.",
        widget=forms.CheckboxInput(attrs=_FM_CHECK),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["corso"].queryset = (
            TrainingCourse.objects.filter(is_active=True).order_by("piano__nome", "titolo")
        )
        self.fields["docente"].queryset = _docenti_in_forza(getattr(getattr(self, "instance", None), "docente_id", None) or self.initial.get("docente"))
        self.fields["docente"].required = False
        self.fields["docente_ente"].queryset = TrainingProvider.objects.filter(is_active=True).order_by("nome")
        self.fields["docente_ente"].required = False
        self.fields["docente_ente"].empty_label = "— Nessuno —"
        # La data di fine e\' ricavabile: vuota = sessione di un solo giorno.
        self.fields["data_fine"].required = False
        self.fields["data_fine"].help_text = "Vuoto = sessione di un solo giorno."

        # Il materiale proponibile dipende dal corso: in modifica e\' quello del
        # corso dell\'edizione, in creazione quello del corso scelto (POST) o
        # preselezionato (initial).
        from .services.formazione_pianificazione import allegati_proponibili
        corso = None
        if self.instance and self.instance.pk:
            corso = self.instance.corso
        else:
            corso_id = (
                (self.data.get(self.add_prefix("corso")) if self.data else None)
                or self.initial.get("corso")
            )
            if corso_id:
                corso = TrainingCourse.objects.filter(pk=getattr(corso_id, "pk", corso_id)).first()
        if corso is not None:
            qs = allegati_proponibili(corso, self.instance if self.instance.pk else None)
            self.fields["allegati_dal_corso"].queryset = qs
            if not self.is_bound:
                self.fields["allegati_dal_corso"].initial = list(qs.values_list("pk", flat=True))
                self.fields["copia_note_corso"].initial = bool((corso.note or "").strip())
            self.fields["allegati_dal_corso"].label_from_instance = (
                lambda a: f"{a.nome_originale or a.file.name} — {a.get_tipo_display()}"
            )
        if not self.fields["allegati_dal_corso"].queryset.exists():
            self.fields["allegati_dal_corso"].widget = forms.MultipleHiddenInput()

    def clean(self):
        cd = super().clean()
        d_inizio = cd.get("data_inizio")
        d_fine   = cd.get("data_fine")
        if d_inizio and not d_fine:
            cd["data_fine"] = d_fine = d_inizio
        if d_inizio and d_fine and d_fine < d_inizio:
            raise forms.ValidationError("La data di fine non può essere precedente alla data di inizio.")
        # Il codice edizione non si digita: <codice corso>-<YY>E<N>, dove YY e\'
        # l\'anno in cui l\'edizione parte e N riparte a ogni anno solare.
        if not (self.instance.codice_sessione or "").strip() and cd.get("corso"):
            from .services.formazione_pianificazione import genera_codice_sessione
            self.instance.codice_sessione = genera_codice_sessione(
                cd["corso"], (d_inizio.year if d_inizio else None)
            )
        # Docente nominativo ed ente-come-docente sono alternativi: il primo
        # sostituisce il secondo, non lo affianca.
        docente = cd.get("docente")
        docente_ente = cd.get("docente_ente")
        if docente and docente_ente:
            raise forms.ValidationError("Scegli un docente nominativo o un ente come docente, non entrambi.")
        # Snapshot nome docente dal FK se non compilato manualmente
        if not cd.get("docente_nome"):
            if docente:
                cd["docente_nome"] = docente.nome
            elif docente_ente:
                cd["docente_nome"] = docente_ente.nome
        return cd

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not instance.docente_nome:
            if instance.docente:
                instance.docente_nome = instance.docente.nome
            elif instance.docente_ente:
                instance.docente_nome = instance.docente_ente.nome
        if self.cleaned_data.get("copia_note_corso") and instance.corso_id:
            note_corso = (instance.corso.note or "").strip()
            if note_corso and note_corso not in (instance.note or ""):
                instance.note = (
                    f"{instance.note.rstrip()}\n\n{note_corso}" if (instance.note or "").strip()
                    else note_corso
                )
        if commit:
            instance.save()
        return instance

    def copia_allegati(self, user=None) -> int:
        """Copia sull\'edizione il materiale di corso spuntato nel form.

        Va chiamata dalla view **dopo** il salvataggio (l\'allegato ha bisogno di
        una sessione con pk). Ritorna quanti file ha copiato.
        """
        from .services.formazione_pianificazione import copia_allegati_dal_corso

        scelti = list(self.cleaned_data.get("allegati_dal_corso") or [])
        if not scelti or not self.instance.pk:
            return 0
        return copia_allegati_dal_corso(self.instance, scelti, user=user)


class _TrainingOrarioMixin(forms.Form):
    """Orario-tipo di una giornata d'aula: inizio, fine e pausa non formativa.

    Le ore **formative** sono al netto della pausa (08:00–17:00 con 60′ = 8 ore):
    la stessa regola di ``TrainingLesson.durata_ore``, applicata qui prima ancora
    che la lezione esista."""

    ora_inizio = forms.TimeField(
        label="Ora inizio", required=False, initial="08:00",
        widget=forms.TimeInput(attrs={**_FM, "type": "time"}, format="%H:%M"),
    )
    ora_fine = forms.TimeField(
        label="Ora fine", required=False, initial="17:00",
        widget=forms.TimeInput(attrs={**_FM, "type": "time"}, format="%H:%M"),
    )
    pausa_minuti = forms.IntegerField(
        label="Pausa (minuti)", required=False, initial=60, min_value=0, max_value=480,
        help_text="Interruzione non formativa (pausa pranzo): viene scalata dalle ore del corso.",
        widget=forms.NumberInput(attrs={**_FM_NUMBER, "step": "15", "min": "0", "max": "480"}),
    )

    def _valida_orario(self, cd: dict) -> None:
        """Coerenza inizio/fine/pausa. Non impone la presenza degli orari: chi
        estende decide se sono obbligatori."""
        t_i, t_f = cd.get("ora_inizio"), cd.get("ora_fine")
        pausa = cd.get("pausa_minuti") or 0
        if t_i and t_f and t_f <= t_i:
            self.add_error("ora_fine", "L'ora di fine deve essere successiva all'ora di inizio.")
            return
        if t_i and t_f and pausa:
            minuti_aula = (t_f.hour * 60 + t_f.minute) - (t_i.hour * 60 + t_i.minute)
            if pausa >= minuti_aula:
                self.add_error(
                    "pausa_minuti",
                    f"La pausa ({pausa}′) non può coprire tutta la giornata ({minuti_aula}′ in aula).",
                )


GIORNI_SETTIMANA_CHOICES = [
    ("0", "Lun"), ("1", "Mar"), ("2", "Mer"), ("3", "Gio"),
    ("4", "Ven"), ("5", "Sab"), ("6", "Dom"),
]
_GIORNI_FERIALI = ["0", "1", "2", "3", "4"]

# Tetto alle date puntuali: dal calendario non ne escono mai tante, ma il campo
# e' un textarea e una POST costruita a mano genererebbe una lezione per riga.
MAX_DATE_PUNTUALI = 200


def _parse_date_puntuali(testo: str) -> list:
    """Converte «una data per riga» (gg/mm/aaaa, aaaa-mm-gg o gg-mm-aaaa) in date.

    Righe vuote ignorate. Solleva ``ValueError`` col testo della riga incriminata,
    così il chiamante può segnalare quale riga non si capisce.
    """
    import datetime as _dt

    date_lista = []
    for riga in (testo or "").splitlines():
        riga = riga.strip()
        if not riga:
            continue
        parsed = None
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
            try:
                parsed = _dt.datetime.strptime(riga, fmt).date()
                break
            except ValueError:
                continue
        if parsed is None:
            raise ValueError(riga)
        date_lista.append(parsed)
    return sorted(set(date_lista))


class TrainingSessioneUnicaForm(_TrainingOrarioMixin):
    """Blocco «Programmazione» del wizard nuovo corso: la sessione unica.

    Opzionale per costruzione — se ``pianifica`` è spento il corso nasce senza
    edizioni (corso a catalogo, o corso esterno di cui si registrerà solo il
    completamento). Se acceso, corso + sessione + giornate nascono insieme.
    Usare con ``prefix='sess'`` per non collidere coi campi del corso."""

    pianifica = forms.BooleanField(
        label="Pianifica subito la sessione unica", required=False,
        help_text="Crea insieme al corso la sua unica edizione, con le giornate già a calendario.",
        widget=forms.CheckboxInput(attrs=_FM_CHECK),
    )
    data_inizio = forms.DateField(
        label="Data", required=False,
        widget=forms.DateInput(attrs=_FM_DATE),
    )
    data_fine = forms.DateField(
        label="Data fine", required=False,
        help_text="Vuoto = corso di un solo giorno.",
        widget=forms.DateInput(attrs=_FM_DATE),
    )
    modalita = forms.ChoiceField(
        label="Modalità", required=False, initial="IN_SEDE",
        choices=TrainingSession.MODALITA_CHOICES,
        widget=forms.Select(attrs=_FM_SELECT),
    )
    sede = forms.CharField(
        label="Sede", required=False, max_length=200,
        help_text="Aula, indirizzo o link remoto.",
        widget=forms.TextInput(attrs=_FM),
    )
    docente = forms.ModelChoiceField(
        label="Docente", required=False, queryset=TrainingInstructor.objects.none(),
        widget=forms.Select(attrs=_FM_SELECT),
    )
    giorni_settimana = forms.MultipleChoiceField(
        label="Giorni della settimana", required=False, choices=GIORNI_SETTIMANA_CHOICES,
        initial=_GIORNI_FERIALI,
        help_text="Solo questi giorni, dentro l'intervallo sopra, generano una lezione — utile "
                  "per un corso settimanale (es. solo Mar e Gio). Ignorato se compili «Date puntuali».",
        widget=forms.CheckboxSelectMultiple,
    )
    date_puntuali = forms.CharField(
        label="Date puntuali (facoltativo)", required=False,
        help_text="Clicca le giornate sul calendario (selezione multipla), per lezioni non "
                  "consecutive: sostituisce l'intervallo e i giorni della settimana sopra.",
        widget=forms.Textarea(attrs={
            **_FM, "class": _FM["class"] + " js-datepicker-multi", "rows": 2,
            "placeholder": "06/06/2026\n13/06/2026\n02/07/2026",
        }),
    )
    n_gruppi = forms.IntegerField(
        label="Numero di gruppi", required=False, initial=1, min_value=1, max_value=10,
        help_text="Più di 1 = il corso nasce già diviso in gruppi paralleli (stesso programma, "
                  "iscritti separati) — utile quando l'aula non li contiene tutti insieme. "
                  "Le date dei gruppi successivi si aggiustano dal dettaglio sessione.",
        widget=forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "1", "max": "10"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["docente"].queryset = _docenti_in_forza(getattr(getattr(self, "instance", None), "docente_id", None) or self.initial.get("docente"))
        self.fields["docente"].empty_label = "— Nessuno —"

    def clean(self):
        cd = super().clean()
        if not cd.get("pianifica"):
            return cd
        try:
            cd["date_puntuali_lista"] = _parse_date_puntuali(cd.get("date_puntuali") or "")
        except ValueError as exc:
            self.add_error("date_puntuali", f"Data non valida: «{exc}». Usa il formato gg/mm/aaaa.")
            cd["date_puntuali_lista"] = []
        if len(cd["date_puntuali_lista"]) > MAX_DATE_PUNTUALI:
            self.add_error(
                "date_puntuali",
                f"Troppe date puntuali ({len(cd['date_puntuali_lista'])}): il massimo è "
                f"{MAX_DATE_PUNTUALI}. Usa l'intervallo con i giorni della settimana.",
            )
        usa_date_puntuali = bool(cd["date_puntuali_lista"])
        if not usa_date_puntuali and not cd.get("data_inizio"):
            self.add_error(
                "data_inizio",
                "Indica la data della sessione, elenca le date puntuali, o togli la spunta «Pianifica subito».",
            )
        if not cd.get("ora_inizio") or not cd.get("ora_fine"):
            self.add_error("ora_fine", "Indica l'orario della giornata (o togli la spunta «Pianifica subito»).")
        d_i, d_f = cd.get("data_inizio"), cd.get("data_fine")
        if not usa_date_puntuali:
            if d_i and not d_f:
                cd["data_fine"] = d_f = d_i
            if d_i and d_f and d_f < d_i:
                self.add_error("data_fine", "La data di fine non può essere precedente alla data di inizio.")
            if not cd.get("giorni_settimana"):
                self.add_error(
                    "giorni_settimana",
                    "Seleziona almeno un giorno della settimana, o elenca le date puntuali.",
                )
        self._valida_orario(cd)
        return cd

    @property
    def ore_giornata(self) -> float:
        """Ore formative di una giornata secondo i dati validati (0 se incompleti)."""
        cd = getattr(self, "cleaned_data", None) or {}
        if not cd.get("ora_inizio") or not cd.get("ora_fine"):
            return 0.0
        from .services.formazione_pianificazione import ore_nette
        return ore_nette(cd["ora_inizio"], cd["ora_fine"], cd.get("pausa_minuti") or 0)


class TrainingLezioniGeneraForm(_TrainingOrarioMixin):
    """Generatore di giornate su una sessione già esistente.

    Sforna una lezione per giorno dell'intervallo della sessione con lo stesso
    orario-tipo: sostituisce l'inserimento a mano di dieci giornate identiche."""

    argomento = forms.CharField(
        label="Argomento", required=False, max_length=500,
        help_text="Vuoto = titolo del corso.",
        widget=forms.TextInput(attrs=_FM),
    )
    docente = forms.ModelChoiceField(
        label="Docente", required=False, queryset=TrainingInstructor.objects.none(),
        widget=forms.Select(attrs=_FM_SELECT),
    )
    giorni_settimana = forms.MultipleChoiceField(
        label="Giorni della settimana", required=False, choices=GIORNI_SETTIMANA_CHOICES,
        initial=_GIORNI_FERIALI,
        help_text="Solo questi giorni, dentro l'intervallo già impostato sulla sessione, generano "
                  "una lezione. Ignorato se compili «Date puntuali».",
        widget=forms.CheckboxSelectMultiple,
    )
    date_puntuali = forms.CharField(
        label="Date puntuali (facoltativo)", required=False,
        help_text="Clicca le giornate sul calendario: aggiunge solo quelle, anche fuori "
                  "dall'intervallo attuale della sessione (che si allarga di conseguenza).",
        widget=forms.Textarea(attrs={
            **_FM, "class": _FM["class"] + " js-datepicker-multi", "rows": 2,
            "placeholder": "06/06/2026\n13/06/2026",
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["docente"].queryset = _docenti_in_forza(getattr(getattr(self, "instance", None), "docente_id", None) or self.initial.get("docente"))
        self.fields["docente"].empty_label = "— Come la sessione —"

    def clean(self):
        cd = super().clean()
        if not cd.get("ora_inizio") or not cd.get("ora_fine"):
            raise forms.ValidationError("Indica l'orario di inizio e di fine della giornata-tipo.")
        try:
            cd["date_puntuali_lista"] = _parse_date_puntuali(cd.get("date_puntuali") or "")
        except ValueError as exc:
            self.add_error("date_puntuali", f"Data non valida: «{exc}». Usa il formato gg/mm/aaaa.")
            cd["date_puntuali_lista"] = []
        if len(cd["date_puntuali_lista"]) > MAX_DATE_PUNTUALI:
            self.add_error(
                "date_puntuali",
                f"Troppe date puntuali ({len(cd['date_puntuali_lista'])}): il massimo è "
                f"{MAX_DATE_PUNTUALI}. Usa l'intervallo con i giorni della settimana.",
            )
        if not cd["date_puntuali_lista"] and not cd.get("giorni_settimana"):
            self.add_error(
                "giorni_settimana",
                "Seleziona almeno un giorno della settimana, o elenca le date puntuali.",
            )
        self._valida_orario(cd)
        return cd


class TrainingDividiGruppiForm(forms.Form):
    """Divide gli iscritti già presenti in una sessione fra più gruppi logistici.

    Il caso che risolve: un corso apre con 10 iscritti su un'unica sessione, ma
    l'aula (o il turno di lavoro) non li contiene tutti insieme — servono 2 gruppi
    da 5, ciascuno con il proprio calendario. Vedi
    ``services.formazione_pianificazione.dividi_in_gruppi``."""

    n_gruppi = forms.IntegerField(
        label="Numero di gruppi", min_value=2, max_value=10, initial=2,
        widget=forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "2", "max": "10"}),
    )
    edizione = forms.CharField(
        label="Edizione", required=False, max_length=80,
        help_text="Etichetta che collega i gruppi (es. «2026 · 1° semestre»). Vuota = generata automaticamente.",
        widget=forms.TextInput(attrs=_FM),
    )
    giorni_tra_gruppi = forms.IntegerField(
        label="Sfasamento fra un gruppo e il successivo (giorni)", required=False, initial=0,
        min_value=0, max_value=365,
        help_text="0 = stesse date per tutti i gruppi (cambia solo aula/turno). "
                  "Un valore > 0 sposta ogni gruppo successivo di quel numero di giorni "
                  "rispetto al precedente, lezioni comprese.",
        widget=forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0"}),
    )

    def clean_edizione(self):
        return (self.cleaned_data.get("edizione") or "").strip()


class TrainingCompletamentoDirettoForm(forms.Form):
    """Completamento registrato **senza sessione** (corso già frequentato altrove).

    Non tutti i corsi passano dall'aula interna: un attestato preso presso un ente
    esterno, o un corso storico, va a libretto senza inventare una sessione e un
    registro presenze fittizi. ``TrainingEmployeeRecord.sessione`` è nullable
    proprio per questo. I dipendenti arrivano dal POST (``dipendenti_selezionati``)
    come nel resto della sezione."""

    data_completamento = forms.DateField(
        label="Data completamento",
        widget=forms.DateInput(attrs=_FM_DATE),
    )
    ore_frequentate = forms.DecimalField(
        label="Ore frequentate", required=False, min_value=0, max_digits=7, decimal_places=2,
        help_text="Vuoto = durata teorica del corso.",
        widget=forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.5", "min": "0"}),
    )
    erogato_da = forms.CharField(
        label="Ente / docente erogatore", required=False, max_length=200,
        help_text="Chi ha erogato il corso (resta a storico sull'attestato).",
        widget=forms.TextInput(attrs=_FM),
    )
    idoneo = forms.BooleanField(
        label="Esito positivo (idoneo)", required=False, initial=True,
        widget=forms.CheckboxInput(attrs=_FM_CHECK),
    )
    note = forms.CharField(
        label="Note", required=False,
        widget=forms.Textarea(attrs={**_FM_TEXTAREA, "rows": 2}),
    )

    def clean_data_completamento(self):
        from django.utils import timezone as _tz
        data = self.cleaned_data["data_completamento"]
        if data > _tz.localdate():
            raise forms.ValidationError("La data di completamento non può essere nel futuro.")
        return data


def _valida_0_100(valore):
    if valore is not None and not (0 <= valore <= 100):
        raise forms.ValidationError("Il valore deve essere compreso fra 0 e 100.")


class TrainingEnrollmentEditForm(forms.ModelForm):
    """Modifica stato iscrizione e dati di completamento."""

    class Meta:
        model = TrainingEnrollment
        fields = [
            "stato", "ore_frequentate",
            "percentuale_presenza", "idoneo",
            "modalita_verifica", "punteggio", "punteggio_minimo",
            "verifica_superata", "data_verifica",
            "esito_esame", "data_completamento", "note",
        ]
        widgets = {
            "stato":                forms.Select(attrs=_FM_SELECT),
            "ore_frequentate":      forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.5", "min": "0"}),
            "percentuale_presenza": forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.01", "min": "0", "max": "100"}),
            "idoneo":               forms.CheckboxInput(attrs=_FM_CHECK),
            "modalita_verifica":    forms.Select(attrs=_FM_SELECT),
            "punteggio":            forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.01", "min": "0", "max": "100"}),
            "punteggio_minimo":     forms.NumberInput(attrs={**_FM_NUMBER, "step": "1", "min": "0", "max": "100"}),
            "verifica_superata":    forms.CheckboxInput(attrs=_FM_CHECK),
            "data_verifica":        forms.DateInput(attrs=_FM_DATE),
            "esito_esame":          forms.TextInput(attrs=_FM),
            "data_completamento":   forms.DateInput(attrs=_FM_DATE),
            "note":                 forms.Textarea(attrs=_FM_TEXTAREA),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["modalita_verifica"].required = False
        self.fields["modalita_verifica"].widget.choices = (
            [("", "— Non registrata —")] + list(TrainingEnrollment.MODALITA_VERIFICA_CHOICES)
        )
        # La soglia del corso è il default sensato: si compila da sola, e resta
        # scritta sull'iscrizione così l'esito è rileggibile anni dopo con il
        # criterio di allora e non con quello vigente al momento della lettura.
        # È la soglia della verifica (punteggio), non la percentuale di ore.
        sessione = self.instance.sessione if (self.instance and self.instance.sessione_id) else None
        if self.instance and self.instance.pk and self.instance.punteggio_minimo is None and sessione:
            self.fields["punteggio_minimo"].initial = sessione.corso.quiz_punteggio_minimo
        # Con un calendario di giornate, ore e percentuale si calcolano dalle
        # presenze: scriverle a mano aggirerebbe il minimo di frequenza.
        self.frequenza_calcolata = bool(sessione and sessione.lezioni.exists())
        if self.frequenza_calcolata:
            for nome in ("ore_frequentate", "percentuale_presenza"):
                self.fields[nome].disabled = True
                self.fields[nome].help_text = "Calcolato dalle presenze registrate."
        self.fields["percentuale_presenza"].validators.append(_valida_0_100)
        self.fields["punteggio"].validators.append(_valida_0_100)

    def clean(self):
        from django.utils import timezone as _tz

        dati = super().clean()
        oggi = _tz.localdate()
        sessione = self.instance.sessione if self.instance.sessione_id else None
        for campo, etichetta in (("data_completamento", "completamento"), ("data_verifica", "verifica")):
            valore = dati.get(campo)
            if not valore:
                continue
            if valore > oggi:
                self.add_error(campo, f"La data di {etichetta} non può essere nel futuro.")
            elif sessione and sessione.data_inizio and valore < sessione.data_inizio:
                self.add_error(campo, f"La data di {etichetta} non può precedere l'inizio dell'edizione "
                                      f"({sessione.data_inizio:%d/%m/%Y}).")
        ore = dati.get("ore_frequentate")
        if ore is not None and ore < 0:
            self.add_error("ore_frequentate", "Le ore non possono essere negative.")
        punteggio = dati.get("punteggio")
        soglia = dati.get("punteggio_minimo")
        # Se ci sono punteggio e soglia, l'esito lo deduce il sistema: lasciarlo
        # a mano significa ritrovarsi "verifica superata" con 40 su 60.
        if punteggio is not None and soglia is not None:
            dati["verifica_superata"] = punteggio >= soglia
        return dati


class TrainingLessonAttendanceForm(forms.ModelForm):
    class Meta:
        model = TrainingLessonAttendance
        fields = ["stato_presenza", "ore_effettive", "firma_ingresso", "firma_uscita", "note"]
        widgets = {
            "stato_presenza": forms.Select(attrs=_FM_SELECT),
            "ore_effettive":  forms.NumberInput(attrs={**_FM_NUMBER, "step": "0.25", "min": "0"}),
            "firma_ingresso": forms.CheckboxInput(attrs=_FM_CHECK),
            "firma_uscita":   forms.CheckboxInput(attrs=_FM_CHECK),
            "note":           forms.Textarea(attrs=_FM_TEXTAREA),
        }

    def clean(self):
        dati = super().clean()
        stato = dati.get("stato_presenza") or ""
        ore = dati.get("ore_effettive")
        if stato.startswith("ASSENTE"):
            # Un'assenza non ha ore: lasciarle scritte confonde il registro.
            dati["ore_effettive"] = None
            return dati
        if stato == "PARZIALE" and not ore and "ore_effettive" not in self.errors:
            self.add_error("ore_effettive", "Presenza parziale: scrivi le ore di presenza (se non c'era, segna «Assente»).")
        if ore is not None:
            if ore < 0:
                self.add_error("ore_effettive", "Le ore non possono essere negative.")
            lezione = self.instance.lezione if self.instance.lezione_id else None
            durata = lezione.durata_ore if lezione else 0
            if durata > 0 and float(ore) > durata + 0.001:
                self.add_error("ore_effettive",
                               f"Le ore effettive ({ore:g}) superano la durata formativa della giornata ({durata:g}).")
        return dati


class TrainingLessonForm(forms.ModelForm):
    class Meta:
        model = TrainingLesson
        fields = [
            "data", "ora_inizio", "ora_fine", "pausa_minuti",
            "argomento", "docente", "docente_ente", "docente_nome", "note",
        ]
        widgets = {
            "data":        forms.DateInput(attrs=_FM_DATE),
            "ora_inizio":  forms.TimeInput(attrs={**_FM, "type": "time"}),
            "ora_fine":    forms.TimeInput(attrs={**_FM, "type": "time"}),
            "pausa_minuti": forms.NumberInput(attrs={**_FM_NUMBER, "step": "15", "min": "0", "max": "480"}),
            "argomento":   forms.TextInput(attrs=_FM),
            "docente":     forms.Select(attrs=_FM_SELECT),
            "docente_ente": forms.Select(attrs=_FM_SELECT),
            "docente_nome": forms.TextInput(attrs=_FM),
            "note":        forms.Textarea(attrs=_FM_TEXTAREA),
        }
        labels = {"pausa_minuti": "Pausa (minuti)", "docente_ente": "Ente come docente"}
        help_texts = {
            "docente_ente": "Da usare quando il docente nominativo non è noto (es. webinar erogato dall'ente): "
                            "alternativo al docente, non insieme.",
        }

    def __init__(self, *args, sessione=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.sessione = sessione
        self.fields["docente"].queryset = _docenti_in_forza(getattr(getattr(self, "instance", None), "docente_id", None) or self.initial.get("docente"))
        self.fields["docente"].required = False
        self.fields["docente_ente"].queryset = TrainingProvider.objects.filter(is_active=True).order_by("nome")
        self.fields["docente_ente"].required = False
        self.fields["docente_ente"].empty_label = "— Nessuno —"

    def clean(self):
        cd = super().clean()
        t_inizio = cd.get("ora_inizio")
        t_fine   = cd.get("ora_fine")
        if t_inizio and t_fine and t_fine <= t_inizio:
            self.add_error("ora_fine", "L'ora di fine deve essere successiva all'ora di inizio.")
        # La pausa non può divorare l'intera lezione (durata formativa nulla).
        pausa = cd.get("pausa_minuti") or 0
        if t_inizio and t_fine and t_fine > t_inizio and pausa:
            minuti_aula = (t_fine.hour * 60 + t_fine.minute) - (t_inizio.hour * 60 + t_inizio.minute)
            if pausa >= minuti_aula:
                self.add_error(
                    "pausa_minuti",
                    f"La pausa ({pausa}′) non può coprire tutta la lezione ({minuti_aula}′ in aula).",
                )
        # Verifica che la data ricada nell'intervallo della sessione
        if self.sessione and cd.get("data"):
            if cd["data"] < self.sessione.data_inizio or cd["data"] > self.sessione.data_fine:
                self.add_error(
                    "data",
                    f"La data della lezione deve essere compresa tra "
                    f"{self.sessione.data_inizio.strftime('%d-%m-%Y')} e "
                    f"{self.sessione.data_fine.strftime('%d-%m-%Y')}.",
                )
        # Docente nominativo ed ente-come-docente sono alternativi.
        docente = cd.get("docente")
        docente_ente = cd.get("docente_ente")
        if docente and docente_ente:
            raise forms.ValidationError("Scegli un docente nominativo o un ente come docente, non entrambi.")
        # Snapshot nome docente
        if not cd.get("docente_nome"):
            if docente:
                cd["docente_nome"] = docente.nome
            elif docente_ente:
                cd["docente_nome"] = docente_ente.nome
        return cd

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not instance.docente_nome:
            if instance.docente:
                instance.docente_nome = instance.docente.nome
            elif instance.docente_ente:
                instance.docente_nome = instance.docente_ente.nome
        # Il numero della lezione non si digita: e' il primo posto libero
        # nell'edizione. Si assegna solo alla nascita, cosi' modificare una
        # giornata gia' stampata sul registro firme non la rinumera.
        if not instance.pk:
            from .services.formazione_numerazione import prossimo_numero_lezione
            sess = instance.sessione if instance.sessione_id else self.sessione
            instance.numero = prossimo_numero_lezione(sess)
        if commit:
            instance.save()
        return instance


# ─────────────────────────────────────────────────────────────────────────────
# Safety / Rischi (PATCH-RISK-02)
# ─────────────────────────────────────────────────────────────────────────────

from .models_rischi import CategoriaCorso, EsposizioneRischio, FattoreRischio  # noqa: E402


class FattoreRischioForm(forms.ModelForm):
    class Meta:
        model = FattoreRischio
        fields = [
            "codice", "nome", "categoria", "descrizione",
            "periodicita_formazione_mesi", "periodicita_sorveglianza_mesi",
            "richiede_formazione", "richiede_visita_medica", "richiede_dpi",
            "tipi_visita", "categorie_dpi",
            "is_active", "note",
        ]
        widgets = {
            "codice":      forms.TextInput(attrs={**_FM, "maxlength": 20, "placeholder": "es. R-RUMORE"}),
            "nome":        forms.TextInput(attrs={**_FM, "maxlength": 200, "placeholder": "es. Rumore"}),
            "categoria":   forms.Select(attrs=_FM_SELECT),
            "descrizione": forms.Textarea(attrs=_FM_TEXTAREA),
            "periodicita_formazione_mesi":   forms.NumberInput(attrs={**_FM_NUMBER, "min": "0", "step": "1"}),
            "periodicita_sorveglianza_mesi": forms.NumberInput(attrs={**_FM_NUMBER, "min": "0", "step": "1"}),
            "richiede_formazione":    forms.CheckboxInput(attrs=_FM_CHECK),
            "richiede_visita_medica": forms.CheckboxInput(attrs=_FM_CHECK),
            "richiede_dpi":           forms.CheckboxInput(attrs=_FM_CHECK),
            "tipi_visita":   forms.SelectMultiple(attrs={**_FM_SELECT, "size": "5"}),
            "categorie_dpi": forms.SelectMultiple(attrs={**_FM_SELECT, "size": "5"}),
            "is_active":              forms.CheckboxInput(attrs=_FM_CHECK),
            "note":        forms.Textarea(attrs=_FM_TEXTAREA),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo tipologie/categorie attive nel selettore; il modulo dpi è
        # sempre installato ma restiamo difensivi sul queryset.
        self.fields["tipi_visita"].queryset = (
            self.fields["tipi_visita"].queryset.filter(is_active=True).order_by("nome")
        )
        try:
            self.fields["categorie_dpi"].queryset = (
                self.fields["categorie_dpi"].queryset.filter(is_active=True)
                .order_by("order_index", "nome")
            )
        except Exception:
            pass


class CategoriaCorsoForm(forms.ModelForm):
    class Meta:
        model = CategoriaCorso
        fields = ["codice", "nome", "descrizione", "fattori_rischio", "is_active"]
        widgets = {
            "codice":      forms.TextInput(attrs={**_FM, "maxlength": 20, "placeholder": "es. CAT-SIC"}),
            "nome":        forms.TextInput(attrs={**_FM, "maxlength": 200, "placeholder": "es. Sicurezza generale"}),
            "descrizione": forms.Textarea(attrs=_FM_TEXTAREA),
            "fattori_rischio": forms.SelectMultiple(attrs={**_FM_SELECT, "size": "6"}),
            "is_active":   forms.CheckboxInput(attrs=_FM_CHECK),
        }


class EsposizioneRischioForm(forms.ModelForm):
    class Meta:
        model = EsposizioneRischio
        fields = ["fattore", "mansione", "area", "note", "is_active"]
        widgets = {
            "fattore":   forms.Select(attrs=_FM_SELECT),
            "mansione":  forms.Select(attrs=_FM_SELECT),
            "area":      forms.Select(attrs=_FM_SELECT),
            "note":      forms.Textarea(attrs=_FM_TEXTAREA),
            "is_active": forms.CheckboxInput(attrs=_FM_CHECK),
        }

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("mansione") and not cleaned.get("area"):
            raise forms.ValidationError("Specificare almeno Mansione o Area come target dell'esposizione.")
        return cleaned


# ── Skill Matrix MOD.187 — configurazione (singleton) ──────────────────────────
class SkillMatrixConfigForm(forms.ModelForm):
    """Form di gestione del singleton ``SkillMatrixConfig``.

    Espone i parametri che governano "operativo" (soglia livello, CAR come
    riserva), il rischio uomo-solo, le cadenze di continuità/refresh e le
    etichette della scala. Gated in view da ``anagrafica.skillmatrix.manage``.
    """

    class Meta:
        model = SkillMatrixConfig
        fields = [
            "soglia_operativa", "includi_car_come_riserva", "regola_multivoce",
            "soglia_uomo_solo", "soglia_concentrazione", "soglia_mansioni_persona",
            "finestra_continuita_mesi", "preavviso_continuita_mesi",
            "periodicita_refresh_mesi", "preavviso_refresh_giorni", "sessione_ferma_giorni",
            "etichetta_i", "etichetta_l", "etichetta_u", "etichetta_o",
        ]
        widgets = {
            "soglia_operativa": forms.Select(attrs={"class": "ana-input"}),
            "regola_multivoce": forms.Select(attrs={"class": "ana-input"}),
            "includi_car_come_riserva": forms.CheckboxInput(attrs={"class": "ana-check"}),
            "soglia_uomo_solo": forms.NumberInput(attrs={"class": "ana-input", "min": 1}),
            "soglia_concentrazione": forms.NumberInput(attrs={"class": "ana-input", "min": 1, "max": 100}),
            "soglia_mansioni_persona": forms.NumberInput(attrs={"class": "ana-input", "min": 1, "max": 100}),
            "finestra_continuita_mesi": forms.NumberInput(attrs={"class": "ana-input", "min": 0}),
            "preavviso_continuita_mesi": forms.NumberInput(attrs={"class": "ana-input", "min": 0}),
            "periodicita_refresh_mesi": forms.NumberInput(attrs={"class": "ana-input", "min": 0}),
            "preavviso_refresh_giorni": forms.NumberInput(attrs={"class": "ana-input", "min": 0}),
            "sessione_ferma_giorni": forms.NumberInput(attrs={"class": "ana-input", "min": 0, "max": 365}),
            "etichetta_i": forms.TextInput(attrs={"class": "ana-input"}),
            "etichetta_l": forms.TextInput(attrs={"class": "ana-input"}),
            "etichetta_u": forms.TextInput(attrs={"class": "ana-input"}),
            "etichetta_o": forms.TextInput(attrs={"class": "ana-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Campo arrivato dopo: una pagina o un invio che non lo porta lascia il valore com'è.
        self.fields["sessione_ferma_giorni"].required = False

    def clean_sessione_ferma_giorni(self):
        v = self.cleaned_data.get("sessione_ferma_giorni")
        if v is None:
            return self.instance.sessione_ferma_giorni if self.instance.pk else 30
        if v > 365:
            raise forms.ValidationError("Al massimo 365 giorni; 0 spegne il promemoria.")
        return v

    def clean_soglia_uomo_solo(self):
        v = self.cleaned_data.get("soglia_uomo_solo")
        if v is not None and v < 1:
            raise forms.ValidationError("La soglia uomo-solo deve essere almeno 1.")
        return v


# ─────────────────────────────────────────────────────────────
# Acquisizione dei referti di sorveglianza sanitaria
# ─────────────────────────────────────────────────────────────

class RefertoIntakeConfigForm(forms.ModelForm):
    """Cartella dei referti, parametri di lettura e soglie di riconoscimento.

    I parametri dell'OCR sono in pagina e non nel codice per una ragione precisa:
    la taratura iniziale viene da un solo certificato di un solo medico. Funziona,
    ma il primo lotto reale può spostarla, e spostarla deve costare una modifica
    qui, non un rilascio.

    La conferma automatica è l'unico campo che cambia il significato di un dato:
    accesa, un giudizio di idoneità può finire nella cartella sanitaria di una
    persona senza che nessuno l'abbia guardato. Resta spenta di default.
    """

    class Meta:
        model = RefertoIntakeConfig
        fields = [
            "attiva", "cartella", "sposta_elaborati", "max_file_per_giro",
            "ocr_dpi", "ocr_psm", "ocr_lingua", "ocr_timeout_secondi",
            "soglia_con_data_nascita", "soglia_senza_data_nascita",
            "conferma_automatica", "giorni_tolleranza_associazione",
        ]
        widgets = {
            "cartella": forms.TextInput(attrs={
                "placeholder": r"\server\condivisione\cartella",
                "style": "font-family:ui-monospace,Consolas,monospace;",
            }),
            "max_file_per_giro": forms.NumberInput(attrs={"min": 1, "max": 500}),
            "ocr_dpi": forms.NumberInput(attrs={"min": 100, "max": 600, "step": 50}),
            "ocr_psm": forms.NumberInput(attrs={"min": 0, "max": 13}),
            "ocr_timeout_secondi": forms.NumberInput(attrs={"min": 5, "max": 300}),
            "soglia_con_data_nascita": forms.NumberInput(attrs={"min": 0, "max": 100}),
            "soglia_senza_data_nascita": forms.NumberInput(attrs={"min": 0, "max": 100}),
            "giorni_tolleranza_associazione": forms.NumberInput(attrs={"min": 0, "max": 60}),
        }

    def clean_cartella(self):
        return (self.cleaned_data.get("cartella") or "").strip()

    def clean_ocr_lingua(self):
        return (self.cleaned_data.get("ocr_lingua") or "ita").strip() or "ita"

    def clean(self):
        dati = super().clean()
        if dati.get("attiva") and not (dati.get("cartella") or "").strip():
            self.add_error("cartella", "Serve una cartella per attivare l'acquisizione.")

        bassa = dati.get("soglia_con_data_nascita")
        alta = dati.get("soglia_senza_data_nascita")
        if bassa is not None and alta is not None and bassa > alta:
            # Non è un capriccio formale: la soglia "senza data di nascita" deve
            # essere la più severa delle due, perché è quella che decide da sola.
            self.add_error(
                "soglia_senza_data_nascita",
                "Senza data di nascita la soglia deve essere almeno pari a quella con "
                "la data: è il caso in cui il nome decide da solo.",
            )
        return dati


class AliasEsameProtocolloForm(forms.ModelForm):
    """Come il medico chiama un esame ↔ quale tipo di visita è per noi."""

    class Meta:
        model = AliasEsameProtocollo
        fields = ["testo", "periodicita", "tipo", "attivo"]
        widgets = {
            "testo": forms.TextInput(attrs={"placeholder": "Es. Visita medica periodica"}),
        }

    def clean_testo(self):
        return (self.cleaned_data.get("testo") or "").strip()


class AliasEsitoIdoneitaForm(forms.ModelForm):
    """Come è scritto il giudizio ↔ quale esito in codice."""

    class Meta:
        model = AliasEsitoIdoneita
        fields = ["testo", "esito", "attivo"]
        widgets = {
            "testo": forms.TextInput(attrs={"placeholder": "Es. IDONEO MANSIONE SPECIFICA"}),
        }

    def clean_testo(self):
        return (self.cleaned_data.get("testo") or "").strip()


class SogliaCoperturaForm(forms.ModelForm):
    """Soglia di copertura minima (Skill Matrix, AS/EN 9100) gestita dal portale.

    Target: una macchina della skill matrix, un processo qualificato o un ambito
    libero (``SogliaCopertura.clean`` ne esige uno). Gated in view da
    ``anagrafica.skillmatrix.manage``.
    """

    class Meta:
        model = SogliaCopertura
        fields = [
            "nome", "asset", "processo", "descrizione_ambito", "livello_minimo",
            "minimo_abilitati", "certificazione", "rif_normativo", "note",
        ]
        widgets = {
            "nome": forms.TextInput(attrs={"class": "fm-input"}),
            "asset": forms.Select(attrs={"class": "fm-input fm-select"}),
            "processo": forms.Select(attrs={"class": "fm-input fm-select"}),
            "descrizione_ambito": forms.TextInput(attrs={"class": "fm-input"}),
            "livello_minimo": forms.Select(attrs={"class": "fm-input fm-select"}),
            "minimo_abilitati": forms.NumberInput(attrs={"class": "fm-input", "min": "1", "step": "1"}),
            "certificazione": forms.TextInput(attrs={"class": "fm-input", "placeholder": "es. AS/EN 9100"}),
            "rif_normativo": forms.TextInput(attrs={"class": "fm-input"}),
            "note": forms.Textarea(attrs={"class": "fm-input", "rows": 2}),
        }
        labels = {
            "nome": "Nome della soglia",
            "asset": "Macchina",
            "processo": "Processo qualificato",
            "descrizione_ambito": "Oppure ambito libero",
            "livello_minimo": "Livello minimo (solo macchine)",
            "minimo_abilitati": "Persone abilitate richieste",
            "certificazione": "Certificazione",
            "rif_normativo": "Riferimento normativo",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import CompetenzaSkm, ProcessoQualificato

        # Solo le macchine della skill matrix: le altre non hanno abilitati da contare.
        asset_ids = CompetenzaSkm.objects.filter(asset__isnull=False).values_list("asset_id", flat=True)
        asset_field = self.fields["asset"]
        asset_field.queryset = asset_field.queryset.filter(pk__in=asset_ids).order_by("pk")
        asset_field.required = False
        asset_field.empty_label = "— Nessuna —"
        self.fields["processo"].queryset = ProcessoQualificato.objects.order_by("nome")
        self.fields["processo"].required = False
        self.fields["processo"].empty_label = "— Nessuno —"
