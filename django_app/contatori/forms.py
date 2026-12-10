from datetime import timedelta
import re
import uuid

from django import forms
from django.db import models

from .models import (
    ColonnaProfiloSNMP,
    CommunitySNMP,
    DispositivoSNMP,
    Fattura,
    ImpostazioniSNMP,
    LetturaContatori,
    LetturaMensileContatori,
    Macchina,
    ProfiloSNMP,
    RigaFattura,
    SondaSNMP,
)


_PASSWORD = {"autocomplete": "new-password"}
CAMPI_V3 = ("v3_utente", "v3_auth", "v3_auth_key", "v3_priv", "v3_priv_key")


# Etichette leggibili per campi il cui verbose_name e' tecnico o senza accenti.
_ETICHETTE = {
    "oid": "OID", "modalita": "Modalità", "unita": "Unità", "profilo_snmp": "Profilo SNMP",
    "port": "Porta", "version": "Versione", "timeout": "Timeout (secondi)",
    "a4_bn": "A4 BN", "a3_bn": "A3 BN", "a4_col": "A4 COL", "a3_col": "A3 COL",
    "sys_object_id_prefix": "Prefisso sysObjectID", "sys_descr_pattern": "Pattern sysDescr",
    "oid_riconoscimento": "OID di riconoscimento", "contatore_mfc": "Contatore MFC",
    "soglia_warning_min": "Avviso - minimo", "soglia_warning_max": "Avviso - massimo",
    "soglia_critica_min": "Critica - minimo", "soglia_critica_max": "Critica - massimo",
}


class SezioniFormMixin:
    """Raggruppa i campi in sezioni per `_form_sezioni.html`.

    `sezioni_def`: tuple (titolo, descrizione, campi). I campi v3 finiscono nel
    riquadro dedicato della loro sezione; quelli non elencati nell'ultima.
    """
    sezioni_def = ()
    campi_full = frozenset({"note", "asset"})

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
        for nome, etichetta in _ETICHETTE.items():
            if nome in self.fields:
                self.fields[nome].label = etichetta

    def sezioni(self):
        usati, out = set(), []
        for titolo, descrizione, campi in self.sezioni_def:
            nomi = [n for n in campi if n in self.fields]
            usati.update(nomi)
            out.append({"titolo": titolo, "descrizione": descrizione,
                        "campi": [self[n] for n in nomi if n not in CAMPI_V3],
                        "v3": [self[n] for n in nomi if n in CAMPI_V3]})
        resto = [self[n] for n in self.fields if n not in usati]
        if not out:
            out.append({"titolo": "", "descrizione": "", "campi": [], "v3": []})
        out[-1]["campi"] += resto
        return out


class CredenzialiV3Form(forms.Form):
    """Campi SNMPv3 comuni ai form; il JS `snmp_v3.js` li mostra solo con versione v3.

    `campo_versione` indica il campo che seleziona la versione SNMP.
    """
    campo_versione = "versione"
    testo_v3 = "Le chiavi sono salvate cifrate e non vengono mai mostrate."

    v3_utente = forms.CharField(label="SNMPv3 - utente", max_length=64, required=False)
    v3_auth = forms.ChoiceField(label="SNMPv3 - autenticazione", required=False,
                                choices=[("", "Nessuna"), ("sha1", "SHA"), ("md5", "MD5")])
    v3_auth_key = forms.CharField(label="SNMPv3 - chiave di autenticazione", max_length=128,
                                  required=False, strip=False,
                                  widget=forms.PasswordInput(attrs=_PASSWORD))
    v3_priv = forms.ChoiceField(label="SNMPv3 - cifratura", required=False,
                                choices=[("", "Nessuna"), ("aes", "AES"), ("des", "DES")])
    v3_priv_key = forms.CharField(label="SNMPv3 - chiave di cifratura", max_length=128,
                                  required=False, strip=False,
                                  widget=forms.PasswordInput(attrs=_PASSWORD),
                                  help_text="Per sostituire le credenziali reinseriscile tutte: "
                                            "il segreto viene riscritto per intero.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields[self.campo_versione].widget.attrs["data-snmp-versione"] = ""
        for nome in CAMPI_V3:
            self.fields[nome].widget.attrs["data-snmp-v3"] = ""
        # Campi v3 subito dopo il selettore di versione.
        ordine = [n for n in self.fields if n not in CAMPI_V3]
        pos = ordine.index(self.campo_versione) + 1
        self.order_fields(ordine[:pos] + list(CAMPI_V3) + ordine[pos:])

    def _v3_richiesta(self):
        return self.cleaned_data.get(self.campo_versione) == "v3"

    def _v3_compilata(self):
        return any(self.cleaned_data.get(k) for k in ("v3_utente", "v3_auth_key", "v3_priv_key"))

    def _segreto_v3(self):
        """Segreto serializzato oppure "" con errore sul form."""
        from .snmp import SNMPError, segreto_v3
        try:
            return segreto_v3(*(self.cleaned_data.get(k, "") for k in CAMPI_V3))
        except SNMPError as e:
            self.add_error("v3_utente", str(e))
            return ""


class CommunitySNMPForm(SezioniFormMixin, CredenzialiV3Form, forms.ModelForm):
    sezioni_def = (
        ("Credenziale", "Il valore resta cifrato e non viene mai mostrato.",
         ("nome", "versione", "valore", "porta", "ordine", "attiva", *CAMPI_V3)),
    )

    valore = forms.CharField(label="Community read-only", max_length=60, required=False,
                             strip=False, widget=forms.PasswordInput(attrs=_PASSWORD),
                             help_text="In modifica lascia vuoto per mantenere il valore salvato. "
                                       "Non usata con SNMPv3.")

    class Meta:
        model = CommunitySNMP
        fields = ["nome", "valore", "versione", "porta", "ordine", "attiva"]

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("auto_id", "community_%s")
        super().__init__(*args, **kwargs)
        self.fields["valore"].widget.attrs["data-snmp-non-v3"] = ""

    def clean_porta(self):
        value = self.cleaned_data.get("porta")
        if value is not None and not 1 <= value <= 65535:
            raise forms.ValidationError("La porta deve essere compresa tra 1 e 65535.")
        return value

    def clean(self):
        data = super().clean()
        self._segreto = ""
        era_v3 = self.instance.pk and self.instance.versione == "v3"
        if self._v3_richiesta():
            # In modifica di una credenziale già v3 i campi vuoti la lasciano invariata.
            if self._v3_compilata() or not era_v3:
                self._segreto = self._segreto_v3()
        elif data.get("valore"):
            self._segreto = data["valore"]
        elif not self.instance.pk or era_v3:
            self.add_error("valore", "Inserisci la community.")
        return data

    def save(self, commit=True):
        from .credential_crypto import cifra
        instance = super().save(commit=False)
        if self._segreto:
            instance.segreto_cifrato = cifra(self._segreto)
        if commit:
            instance.save()
        return instance


_DESCR_SNMP = ("Indirizzo e parametri di lettura. I campi vuoti usano il profilo "
               "o la configurazione globale.")


class CredenzialeV3InlineMixin(CredenzialiV3Form):
    """Credenziali v3 inserite sull'apparato: salvate cifrate nel catalogo community.

    I campi compilati prevalgono sulla credenziale selezionata; se non compilati
    serve una credenziale salvata.
    """

    campo_community = "community"
    testo_v3 = ("Salvate cifrate nel catalogo community. Lascia vuoto se hai "
                "selezionato una community salvata v3.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields[self.campo_community].widget.attrs["data-snmp-non-v3"] = ""

    def nome_credenziale_v3(self, instance):
        raise NotImplementedError

    def clean(self):
        data = super().clean()
        self._segreto_v3_inline = ""
        if self._v3_richiesta():
            if self._v3_compilata():
                self._segreto_v3_inline = self._segreto_v3()
            elif not data.get("community_salvata"):
                self.add_error("v3_utente", "SNMPv3: inserisci le credenziali "
                                            "o seleziona una community salvata.")
        return data

    def save(self, commit=True):
        from .credential_crypto import cifra
        instance = super().save(commit=False)
        if self._segreto_v3_inline:
            community, _ = CommunitySNMP.objects.update_or_create(
                nome=self.nome_credenziale_v3(instance)[:80],
                defaults={"versione": "v3", "segreto_cifrato": cifra(self._segreto_v3_inline)})
            instance.community_salvata = community
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class DiscoveryBackgroundForm(forms.Form):
    richiesta = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    rete = forms.CharField(max_length=64, initial="10.0.0.0/24", label="Rete CIDR")
    communities = forms.MultipleChoiceField(label="Community da provare", initial=["0"],
                                            widget=forms.CheckboxSelectMultiple)
    versione = forms.ChoiceField(choices=ImpostazioniSNMP.Versione.choices)
    timeout = forms.IntegerField(min_value=1, max_value=10, initial=2,
                                 label="Attesa per richiesta (secondi)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["communities"].choices = [("0", "Globale")] + [
            (str(c.pk), c.nome) for c in CommunitySNMP.objects.filter(attiva=True)]

    def clean_rete(self):
        from .snmp import SNMPError, hosts_rete
        try:
            self.hosts = hosts_rete(self.cleaned_data["rete"])
        except SNMPError as e:
            raise forms.ValidationError(str(e)) from e
        return self.cleaned_data["rete"]

    def clean_communities(self):
        values = self.cleaned_data["communities"]
        if len(values) > 8:
            raise forms.ValidationError("Seleziona al massimo otto community.")
        # Ordine stabile del catalogo; non dipende dall'ordine delle checkbox nel POST.
        return [int(key) for key, _ in self.fields["communities"].choices if key in values]


# Lettura di chiusura del trimestre: ammessa fino a 45 giorni dopo la fine.
GIORNI_DATA_DOPO_CHIUSURA = 45


class LetturaForm(SezioniFormMixin, forms.ModelForm):
    sezioni_def = (
        ("Rilevazione", "", ("macchina", "trimestre", "data", "fonte")),
        ("Contatori", "Valori cumulativi letti sul display o sul report della macchina.",
         ("a4_bn", "a3_bn", "a4_col", "a3_col", "conferma_calo")),
        ("Note", "", ("note",)),
    )
    campi_full = frozenset({"note", "conferma_calo"})
    conferma_calo = forms.BooleanField(
        required=False, widget=forms.HiddenInput,
        label="Confermo i valori: il contatore è stato azzerato o la macchina sostituita")

    class Meta:
        model = LetturaContatori
        fields = [
            "macchina", "trimestre", "data", "a4_bn", "a3_bn",
            "a4_col", "a3_col", "fonte", "note",
        ]
        widgets = {"data": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trimestre"] = campo_trimestre(*_trimestri_del_form(self))
        macchine = Macchina.objects.filter(attiva=True)
        if self.instance.macchina_id:
            macchine = Macchina.objects.filter(
                models.Q(attiva=True) | models.Q(pk=self.instance.macchina_id))
        self.fields["macchina"].queryset = macchine.order_by("reparto", "matricola")
        self.fields["macchina"].empty_label = "— scegli la stampante —"

    def _vicine(self, macchina, trimestre):
        """Letture della stessa macchina subito prima e subito dopo il trimestre."""
        altre = LetturaContatori.objects.filter(macchina=macchina).exclude(pk=self.instance.pk)
        prima = altre.filter(trimestre__lt=trimestre).order_by("-trimestre").first()
        dopo = altre.filter(trimestre__gt=trimestre).order_by("trimestre").first()
        return prima, dopo

    def clean(self):
        from .models import CONTATORI
        data = super().clean()
        macchina, trimestre = data.get("macchina"), data.get("trimestre")
        if not macchina or not trimestre:
            return data
        doppia = LetturaContatori.objects.filter(macchina=macchina, trimestre=trimestre)             .exclude(pk=self.instance.pk).first()
        if doppia:
            self.add_error("trimestre", f"Esiste già una lettura di {macchina.reparto} per il "
                                        f"{trimestre} (del {doppia.data:%d/%m/%Y}): modifica quella.")
            return data
        quando = data.get("data")
        if quando:
            from datetime import timedelta
            from django.utils import timezone
            from .services import limiti_trimestre
            inizio, chiusura = limiti_trimestre(trimestre)
            if quando > timezone.localdate():
                self.add_error("data", "La data della rilevazione è nel futuro.")
            elif not inizio <= quando < chiusura + timedelta(days=GIORNI_DATA_DOPO_CHIUSURA):
                self.add_error("data", f"La data non è del {trimestre}: va dal {inizio:%d/%m/%Y} al "
                                       f"{chiusura + timedelta(days=GIORNI_DATA_DOPO_CHIUSURA - 1):%d/%m/%Y} "
                                       "(la lettura di chiusura si può fare nei giorni dopo il trimestre).")
        prima, dopo = self._vicine(macchina, trimestre)
        incoerenze = {}
        for campo, _ in CONTATORI:
            valore = data.get(campo)
            if valore is None:
                continue
            if prima and valore < getattr(prima, campo):
                incoerenze[campo] = f"Più basso del {prima.trimestre} ({getattr(prima, campo)})."
            elif dopo and valore > getattr(dopo, campo):
                incoerenze[campo] = f"Più alto del {dopo.trimestre} ({getattr(dopo, campo)})."
        # Un contatore non scende: si blocca, salvo conferma esplicita (reset/sostituzione).
        if incoerenze and not data.get("conferma_calo"):
            self.fields["conferma_calo"].widget = forms.CheckboxInput()
            for campo, messaggio in incoerenze.items():
                self.add_error(campo, messaggio)
        return data


class LetturaMensileForm(SezioniFormMixin, forms.ModelForm):
    """Correzione di una lettura mensile: solo i 4 contatori, stesso controllo dei cali."""
    sezioni_def = (
        ("Contatori", "Valori cumulativi della MFC alla data della lettura.",
         ("a4_bn", "a3_bn", "a4_col", "a3_col", "conferma_calo")),
    )
    campi_full = frozenset({"conferma_calo"})
    conferma_calo = forms.BooleanField(
        required=False, widget=forms.HiddenInput,
        label="Confermo i valori: il contatore è stato azzerato o la macchina sostituita")

    class Meta:
        model = LetturaMensileContatori
        fields = ["a4_bn", "a3_bn", "a4_col", "a3_col"]

    def clean(self):
        from .models import CONTATORI
        data = super().clean()
        l = self.instance
        altre = type(l).objects.filter(macchina_id=l.macchina_id).exclude(pk=l.pk)
        prima = altre.filter(mese__lt=l.mese).order_by("-mese").first()
        dopo = altre.filter(mese__gt=l.mese).order_by("mese").first()
        incoerenze = {}
        for campo, _ in CONTATORI:
            valore = data.get(campo)
            if valore is None:
                continue
            if prima and valore < getattr(prima, campo):
                incoerenze[campo] = f"Più basso di {prima.mese:%m/%Y} ({getattr(prima, campo)})."
            elif dopo and valore > getattr(dopo, campo):
                incoerenze[campo] = f"Più alto di {dopo.mese:%m/%Y} ({getattr(dopo, campo)})."
        if incoerenze and not data.get("conferma_calo"):
            self.fields["conferma_calo"].widget = forms.CheckboxInput()
            for campo, messaggio in incoerenze.items():
                self.add_error(campo, messaggio)
        return data


def _imposta_campo_asset(field):
    field.required = False
    field.empty_label = "— nessun asset collegato —"
    try:
        from assets.models import Asset
        field.queryset = Asset.objects.order_by("asset_tag", "name")
    except Exception:  # pragma: no cover
        pass


class MacchinaForm(SezioniFormMixin, CredenzialeV3InlineMixin, forms.ModelForm):
    campo_versione = "snmp_versione"
    campo_community = "snmp_community"
    sezioni_def = (
        ("Macchina", "Dati di contratto e fatturazione.",
         ("reparto", "matricola", "modello", "contratto", "fornitore")),
        ("Connessione SNMP", _DESCR_SNMP,
         ("host", "profilo_snmp", "snmp_versione", "snmp_porta", "snmp_timeout",
          "community_salvata", "snmp_community", *CAMPI_V3)),
        ("Collegamenti", "", ("asset", "attiva")),
    )

    class Meta:
        model = Macchina
        fields = [
            "reparto", "matricola", "modello", "contratto", "fornitore",
            "host", "profilo_snmp", "community_salvata", "snmp_community", "snmp_porta", "snmp_versione",
            "snmp_timeout", "asset", "attiva",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["asset"].label = "Asset collegato (registro HUB)"
        _imposta_campo_asset(self.fields["asset"])

    def nome_credenziale_v3(self, instance):
        return f"SNMPv3 stampante {instance.matricola}"

    def clean(self):
        cleaned = super().clean()
        modello = (cleaned.get("modello") or "").strip()
        if modello and modello not in Macchina.Modello.values and not cleaned.get("profilo_snmp"):
            self.add_error(
                "modello",
                "Per un modello non Canon seleziona un profilo SNMP dal catalogo.",
            )
        return cleaned


class ImpostazioniSNMPForm(SezioniFormMixin, forms.ModelForm):
    class Meta:
        model = ImpostazioniSNMP
        fields = [
            "community", "port", "timeout", "version",
            "tvcc_intervallo_nvr", "tvcc_intervallo_telecamere", "tvcc_retention_giorni",
        ]
        labels = {
            "tvcc_intervallo_nvr": "TVCC - Intervallo NVR (minuti)",
            "tvcc_intervallo_telecamere": "TVCC - Intervallo telecamere (minuti)",
            "tvcc_retention_giorni": "TVCC - Storico rilevazioni (giorni)",
        }

    storico_snmp_giorni = forms.IntegerField(
        label="Altri apparati - Storico rilevazioni (giorni)", required=False, min_value=0, max_value=3650,
        help_text="Giorni di storico delle rilevazioni SNMP di stampanti, switch, server e degli altri "
                  "apparati non TVCC: le più vecchie vengono cancellate ogni notte, l'ultima di ogni "
                  "apparato resta. 0 = conserva tutto (di serie). Minimo 60 giorni.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .tasks import storico_snmp_giorni

        self.fields["storico_snmp_giorni"].initial = storico_snmp_giorni()

    def clean_storico_snmp_giorni(self):
        from .tasks import STORICO_SNMP_MINIMO_GIORNI

        giorni = self.cleaned_data.get("storico_snmp_giorni") or 0
        if 0 < giorni < STORICO_SNMP_MINIMO_GIORNI:
            raise forms.ValidationError(
                f"Minimo {STORICO_SNMP_MINIMO_GIORNI} giorni (servono alle stime dei toner), oppure 0 per conservare tutto.")
        return giorni

    def save(self, commit=True):
        from core.models import SiteConfig

        from .tasks import CHIAVE_STORICO_SNMP

        obj = super().save(commit=commit)
        if commit:
            # update_or_create e non SiteConfig.set: il controllo «niente SNMP SET» dei test scarta ogni .set().
            SiteConfig.objects.update_or_create(chiave=CHIAVE_STORICO_SNMP, defaults={
                "valore": str(self.cleaned_data.get("storico_snmp_giorni") or 0),
                "descrizione": "Contatori: giorni di storico delle rilevazioni SNMP non TVCC (0 = tutto)."})
        return obj


class DispositivoSNMPForm(SezioniFormMixin, CredenzialeV3InlineMixin, forms.ModelForm):
    sezioni_def = (
        ("Identità", "Come riconoscere l'apparato nella centrale.",
         ("nome", "categoria", "posizione", "produttore", "modello", "matricola")),
        ("Connessione SNMP", _DESCR_SNMP,
         ("host", "profilo_snmp", "versione", "porta", "timeout",
          "community_salvata", "community", *CAMPI_V3)),
        ("Collegamenti e note", "", ("asset", "note", "attivo")),
    )

    class Meta:
        model = DispositivoSNMP
        fields = [
            "nome", "categoria", "host", "profilo_snmp", "community_salvata", "community", "porta", "versione",
            "timeout", "posizione", "produttore", "modello", "matricola",
            "asset", "note", "attivo",
        ]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _imposta_campo_asset(self.fields["asset"])

    def nome_credenziale_v3(self, instance):
        return f"SNMPv3 dispositivo {instance.host}"

    def clean_porta(self):
        porta = self.cleaned_data.get("porta")
        if porta is not None and porta > 65535:
            raise forms.ValidationError("La porta deve essere compresa tra 1 e 65535.")
        return porta


def _verifica_somma_oid(form, cleaned):
    """Un OID "A+B" si somma solo in GET: in WALK non avrebbe senso."""
    if "+" in (cleaned.get("oid") or "") and cleaned.get("modalita") == "WALK":
        form.add_error("oid", "Piu' OID uniti da + si possono sommare solo in modalità GET.")


class SwitchReteForm(DispositivoSNMPForm):
    """Procedura «Aggiungi uno switch alla rete»: solo i dati che servono alla lettura della tabella MAC."""
    sezioni_def = (
        ("Switch", "Nome e posizione come li riconosci nell'armadio di rete.", ("nome", "posizione", "porte_totali", "asset")),
        ("Connessione SNMP", _DESCR_SNMP, ("host", "versione", "porta", "timeout", "community_salvata", "community", *CAMPI_V3)),
    )

    class Meta(DispositivoSNMPForm.Meta):
        fields = ["nome", "host", "community_salvata", "community", "porta", "versione", "timeout", "posizione",
                  "porte_totali", "asset"]


class SondaSNMPForm(SezioniFormMixin, forms.ModelForm):
    campi_full = frozenset({"oid", "etichette"})
    sezioni_def = (
        ("Valore da leggere", "Solo OID numerici puntati, letti con SNMP GET. "
         "Più OID uniti da + vengono sommati (es. stampa + copia).",
         ("nome", "oid", "tipo_valore", "modalita", "aggregazione", "unita", "fattore")),
        ("Soglie", "Lascia vuoto per non segnalare. La massima deve essere maggiore o uguale alla minima.",
         ("soglia_warning_min", "soglia_warning_max", "soglia_critica_min", "soglia_critica_max")),
        ("Visualizzazione", "", ("etichette", "ordine", "attiva")),
    )
    class Meta:
        model = SondaSNMP
        fields = [
            "nome", "oid", "tipo_valore", "modalita", "aggregazione",
            "unita", "fattore", "soglia_warning_min", "soglia_warning_max",
            "soglia_critica_min", "soglia_critica_max", "etichette", "ordine", "attiva",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["modalita"].required = False
        self.fields["aggregazione"].required = False

    def clean(self):
        cleaned = super().clean()
        cleaned["modalita"] = cleaned.get("modalita") or SondaSNMP.Modalita.GET
        cleaned["aggregazione"] = (
            cleaned.get("aggregazione") or SondaSNMP.Aggregazione.PRIMO
        )
        _verifica_somma_oid(self, cleaned)
        oid = cleaned.get("oid")
        if oid and self.instance.dispositivo_id:
            duplicati = SondaSNMP.objects.filter(
                dispositivo_id=self.instance.dispositivo_id, oid=oid,
            ).exclude(pk=self.instance.pk)
            if duplicati.exists():
                self.add_error("oid", "Questo OID è già configurato per il dispositivo.")
        for campo_min, campo_max, etichetta in (
            ("soglia_warning_min", "soglia_warning_max", "warning"),
            ("soglia_critica_min", "soglia_critica_max", "critica"),
        ):
            minimo, massimo = cleaned.get(campo_min), cleaned.get(campo_max)
            if minimo is not None and massimo is not None and minimo > massimo:
                self.add_error(
                    campo_max,
                    f"La soglia massima {etichetta} deve essere ≥ della minima.",
                )
        return cleaned


class ProfiloSNMPForm(SezioniFormMixin, forms.ModelForm):
    campi_full = frozenset({"descrizione", "note"})
    sezioni_def = (
        ("Profilo", "", ("nome", "slug", "produttore", "categoria", "famiglia_modelli", "descrizione")),
        ("Riconoscimento automatico", "Come il portale associa il profilo a un apparato trovato in rete.",
         ("sys_object_id_prefix", "sys_descr_pattern", "oid_riconoscimento")),
        ("Parametri SNMP", "Vuoti = configurazione globale.", ("versione", "porta", "timeout")),
        ("Stato e note", "", ("attivo", "note")),
    )
    class Meta:
        model = ProfiloSNMP
        fields = [
            "slug", "nome", "produttore", "categoria", "famiglia_modelli",
            "descrizione", "sys_object_id_prefix", "sys_descr_pattern", "oid_riconoscimento",
            "versione", "porta", "timeout", "attivo", "note",
        ]
        widgets = {
            "descrizione": forms.Textarea(attrs={"rows": 3}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_sys_descr_pattern(self):
        pattern = self.cleaned_data.get("sys_descr_pattern", "")
        if pattern:
            try:
                re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                raise forms.ValidationError(f"Espressione regolare non valida: {exc}")
        return pattern


class ColonnaProfiloSNMPForm(SezioniFormMixin, forms.ModelForm):
    campi_full = frozenset({"oid", "etichette", "fonte"})
    sezioni_def = (
        ("Colonna", "Copiata come lettore OID sui dispositivi che usano il profilo.",
         ("nome", "oid", "tipo_valore", "modalita", "aggregazione", "unita", "fattore", "contatore_mfc")),
        ("Soglie", "Lascia vuoto per non segnalare. La massima deve essere maggiore o uguale alla minima.",
         ("soglia_warning_min", "soglia_warning_max", "soglia_critica_min", "soglia_critica_max")),
        ("Verifica e visualizzazione", "", ("verificata", "fonte", "etichette", "ordine", "attiva")),
    )
    class Meta:
        model = ColonnaProfiloSNMP
        fields = [
            "nome", "oid", "tipo_valore", "modalita", "aggregazione",
            "unita", "fattore", "contatore_mfc", "soglia_warning_min", "soglia_warning_max",
            "soglia_critica_min", "soglia_critica_max", "etichette", "verificata", "fonte", "ordine", "attiva",
        ]

    def clean(self):
        cleaned = super().clean()
        _verifica_somma_oid(self, cleaned)
        return cleaned


_DATA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def campo_trimestre(valore_attuale="", *altri):
    from .services import opzioni_trimestri
    extra = [v for v in (valore_attuale, *altri) if v]
    return forms.ChoiceField(label="Trimestre", choices=[
        (t, t) for t in opzioni_trimestri(extra=extra)])


def _trimestri_del_form(form):
    """Trimestre dell'istanza, dei dati inviati e dei valori iniziali.

    Le scelte coprono gli ultimi 2 anni e i trimestri gia' a DB: senza questi valori
    una fattura o una lettura di un trimestre piu' vecchio non si potrebbe salvare.
    `opzioni_trimestri` scarta i valori non validi.
    """
    inviato = form.data.get(form.add_prefix("trimestre")) if form.is_bound else ""
    return (form.instance.trimestre, inviato or "", form.initial.get("trimestre") or "")


# Chiusura letture del fornitore: nel trimestre o al massimo pochi giorni dopo.
GIORNI_CHIUSURA_FATTURA_DOPO = 15


class FatturaForm(SezioniFormMixin, forms.ModelForm):
    sezioni_def = (
        ("Fattura", "", ("numero", "data", "fornitore", "dettaglio")),
        ("Periodo fatturato", "Le letture del fornitore si riferiscono alla data di chiusura.",
         ("trimestre", "periodo_dal", "periodo_al")),
    )

    class Meta:
        model = Fattura
        fields = ["numero", "data", "fornitore", "dettaglio", "trimestre", "periodo_dal", "periodo_al"]
        labels = {"numero": "Numero fattura", "data": "Data fattura",
                  "periodo_dal": "Periodo dal", "periodo_al": "Chiusura letture fornitore"}
        help_texts = {"periodo_al": "", "trimestre": ""}
        widgets = {"data": _DATA, "periodo_dal": _DATA, "periodo_al": _DATA}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trimestre"] = campo_trimestre(*_trimestri_del_form(self))
        self.fields["fornitore"] = forms.ChoiceField(label="Fornitore",
                                                     choices=Macchina.Fornitore.choices)
        self.fields["dettaglio"].required = False

    def clean_dettaglio(self):
        return self.cleaned_data.get("dettaglio") or Fattura.Dettaglio.FORMATO

    def clean(self):
        data = super().clean()
        dal, al = data.get("periodo_dal"), data.get("periodo_al")
        if dal and al and dal > al:
            self.add_error("periodo_al", "La chiusura deve essere successiva all'inizio del periodo.")
        trimestre = data.get("trimestre")
        if al and trimestre and {"trimestre", "periodo_al"} & set(self.changed_data):
            from .services import limiti_trimestre
            inizio, fine = limiti_trimestre(trimestre)
            # Chiusura del fornitore nel trimestre (qualche giorno di tolleranza dopo la fine).
            if not inizio <= al < fine + timedelta(days=GIORNI_CHIUSURA_FATTURA_DOPO):
                self.add_error("periodo_al", f"La chiusura del {al:%d/%m/%Y} non è nel {trimestre}: "
                                             "controlla il trimestre o la data.")
        return data


class RigaFatturaForm(forms.ModelForm):
    class Meta:
        model = RigaFattura
        fields = ["contratto", "descrizione", "a4_bn", "a3_bn", "a4_col", "a3_col"]

    def has_changed(self):
        # Una riga nuova con tutti i contatori a zero e' una riga non compilata:
        # il formset la salta (niente validazione, niente salvataggio).
        if self.instance.pk is None:
            try:
                if not any(int(self[c].value() or 0) for c in ("a4_bn", "a3_bn", "a4_col", "a3_col")):
                    return False
            except (TypeError, ValueError):
                pass
        return super().has_changed()

    def clean_contratto(self):
        contratto = (self.cleaned_data.get("contratto") or "").strip()
        if contratto and not Macchina.objects.filter(contratto=contratto).exists():
            raise forms.ValidationError("Nessuna MFC con questo contratto: controlla il numero "
                                        "o aggiornalo nell'anagrafica stampanti.")
        return contratto


RigheFatturaFormSet = forms.inlineformset_factory(
    Fattura, RigaFattura, form=RigaFatturaForm, extra=0, can_delete=True,
)
