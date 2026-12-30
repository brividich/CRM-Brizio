"""Certificazioni e audit esterni (enti di certificazione, clienti, autorità)."""
from __future__ import annotations

import hashlib
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action
from core.excel_export import make_xlsx_response

from .acl_bootstrap import PERM_AUDIT_EDIT, PERM_AUDIT_VIEW
from .esterni_forms import (
    AuditEsternoForm,
    AuditSelfForm,
    CertificatoDocumentoForm,
    CertificazioneForm,
    DocumentoAuditForm,
    RapportoEsternoForm,
    RilievoEsternoForm,
)
from .fascicolo_views import documenti_attivi
from .models import AuditEsterno, Certificazione, CertificazioneDocumento, Processo
from .services import audit_esterni as service
from .services import incarichi
from .services.qualifiche import copertura_qualifiche
from .views import MODULE, _has_perm, _nega


def _deny(request):
    return _nega(request, "Non hai i permessi richiesti per le certificazioni e gli audit esterni.")


# Chi può cosa. Sul Self Audit LPT decidono gli incarichi delle Impostazioni; sugli audit di clienti
# ed enti il permesso «prepara», tranne la trascrizione dei rilievi che ha un incarico suo.

def vede_self(request) -> bool:
    return _has_perm(request, PERM_AUDIT_VIEW) or incarichi.puo_una(request, incarichi.SELF)


def puo_consultare(request, audit) -> bool:
    if _has_perm(request, PERM_AUDIT_VIEW):
        return True
    return incarichi.puo_una(request, incarichi.SELF if audit.is_self else ("RILIEVI_ESTERNI",))


def puo_modificare(request, audit) -> bool:
    return incarichi.puo(request, "SELF_GESTIONE") if audit.is_self else _has_perm(request, PERM_AUDIT_EDIT)


def puo_documenti(request, audit) -> bool:
    return incarichi.puo(request, "SELF_DOCUMENTI") if audit.is_self else _has_perm(request, PERM_AUDIT_EDIT)


def puo_rilievi(request, audit) -> bool:
    return incarichi.puo(request, "SELF_RILIEVI" if audit.is_self else "RILIEVI_ESTERNI")


def puo_chiudere(request, audit) -> bool:
    return incarichi.puo(request, "SELF_CHIUDE") if audit.is_self else _has_perm(request, PERM_AUDIT_EDIT)


@login_required
def elenco(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    audit_list = list(AuditEsterno.objects.exclude(tipo=AuditEsterno.TIPO_SELF).select_related("certificazione"))
    for a in audit_list:
        a.n_rilievi = service.rilievi(a).count()
        a.n_nc_aperte = service.nc_aperte(a)
    scadenze = service.scadenze()
    certificazioni = list(Certificazione.objects.prefetch_related("documenti"))
    # «In vigore» = attivo e non ancora scaduto (lo stato «scaduta» resta attivo finché non lo si
    # ritira: prima veniva contato fra quelli in vigore). Le tessere filtrano la tabella
    # «Certificazioni» con gli stessi insiemi che contano.
    insiemi = {
        "in_vigore": [c for c in certificazioni if c.stato in ("valida", "in_scadenza")],
        "scadenza": [c for c in certificazioni if c.pk in {x.pk for x in scadenze["certificati"]}],
        "sorveglianza": [c for c in certificazioni if c.pk in {x.pk for x in scadenze["sorveglianze"]}],
    }
    filtro = request.GET.get("filtro", "")
    if filtro not in insiemi:
        filtro = ""
    return render(request, "sistema_gestione/pages/esterni_elenco.html", {
        "page_title": "Certificazioni e audit esterni",
        "certificazioni": insiemi[filtro] if filtro else certificazioni,
        "n_certificazioni": len(certificazioni),
        "filtro": filtro,
        "n_in_vigore": len(insiemi["in_vigore"]),
        "audit_list": audit_list,
        "scadenze": scadenze,
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
    })


def _attivita_di_partenza(request):
    """L'attività dello Scadenzario da cui nasce la certificazione, se chi scrive la gestisce."""
    valore = request.GET.get("da_attivita", "")
    if not valore.isdigit():
        return None
    from scadenzario.models import ScadenzaGenerica
    from scadenzario.permessi import puo_gestire_categoria

    attivita = ScadenzaGenerica.objects.filter(pk=int(valore)).first()
    return attivita if attivita and puo_gestire_categoria(request, attivita.categoria_id) else None


@login_required
def certificazione_modifica(request, pk: int | None = None):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    oggetto = get_object_or_404(Certificazione, pk=pk) if pk else None
    # «Crea la certificazione da questa attività» dello Scadenzario: precompila e, al salvataggio, unisce.
    attivita = _attivita_di_partenza(request) if oggetto is None else None
    iniziale = {"descrizione": attivita.titolo[:200], "scade_il": attivita.data_scadenza} if attivita else {}
    form = CertificazioneForm(request.POST or None, instance=oggetto, initial=iniziale)
    if request.method == "POST" and form.is_valid():
        cert = form.save(commit=False)
        cert.aggiornata_da = request.user
        cert.save()
        log_action(request, "certificazione_salvata", MODULE, {"id": cert.pk}, oggetto=cert)
        if attivita:
            from scadenzario.collegamenti import collega

            collega(attivita, "certificazione", cert.pk, unisci=True)
            log_action(request, "scadenza_generica_collegata", "scadenzario",
                       {"id": attivita.pk, "tipo": "certificazione", "oggetto": cert.pk, "unita": True})
        form.save_m2m()
        messages.success(request, f"Certificazione «{cert}» salvata.")
        return redirect("sistema_gestione:esterni_certificazione_scheda", pk=cert.pk)
    return render(request, "sistema_gestione/pages/esterni_certificazione_form.html", {
        "page_title": "Certificazione", "form": form, "oggetto": oggetto})


@login_required
def certificazione_scheda(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    cert = get_object_or_404(Certificazione.objects.prefetch_related("documenti", "qualifiche_richieste"), pk=pk)
    audit_list = list(cert.audit.order_by("-data_inizio", "-pk"))
    for a in audit_list:
        a.n_rilievi = service.rilievi(a).count()
        a.n_nc_aperte = service.nc_aperte(a)
    return render(request, "sistema_gestione/pages/esterni_certificazione_scheda.html", {
        "page_title": str(cert),
        "cert": cert,
        "audit_list": audit_list,
        "documenti": list(cert.documenti.all()),
        "copertura": copertura_qualifiche(cert.qualifiche_richieste.all()),
        "puo_modificare": _has_perm(request, PERM_AUDIT_EDIT),
        "form_documento": CertificatoDocumentoForm(),
    })


@login_required
@require_POST
@transaction.atomic
def certificazione_documento_carica(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    cert = get_object_or_404(Certificazione, pk=pk)
    form = CertificatoDocumentoForm(request.POST, request.FILES)
    if not form.is_valid():
        for e in form.errors.get("file", []):
            messages.error(request, e)
        return redirect("sistema_gestione:esterni_certificazione_scheda", pk=pk)
    caricato = form.cleaned_data["file"]
    digest = hashlib.sha256()
    for blocco in caricato.chunks():
        digest.update(blocco)
    caricato.seek(0)
    documento = CertificazioneDocumento(
        certificazione=cert, nome=caricato.name[:200], sha256=digest.hexdigest(),
        emesso_il=cert.emesso_il, scade_il=cert.scade_il, caricato_da=request.user)
    documento.file.save(caricato.name, caricato, save=True)
    log_action(request, "certificato_caricato", MODULE, {"certificazione": cert.pk, "sha256": documento.sha256},
               oggetto=cert)
    messages.success(request, "Certificato caricato.")
    return redirect("sistema_gestione:esterni_certificazione_scheda", pk=pk)


@login_required
def certificazione_documento(request, pk: int, documento_pk: int):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    documento = get_object_or_404(CertificazioneDocumento, pk=documento_pk, certificazione_id=pk)
    try:
        fh = documento.file.open("rb")
    except FileNotFoundError as exc:
        raise Http404("File non trovato") from exc
    log_action(request, "certificato_scaricato", MODULE, {"certificazione": pk, "documento": documento.pk},
               oggetto=documento.certificazione)
    return FileResponse(fh, as_attachment=True, filename=documento.nome or "certificato.pdf")


@login_required
@transaction.atomic
def audit_modifica(request, pk: int | None = None, self_lpt: bool = False):
    oggetto = get_object_or_404(AuditEsterno, pk=pk) if pk else None
    self_lpt = oggetto.is_self if oggetto else self_lpt
    if not puo_modificare(request, oggetto or AuditEsterno(tipo=AuditEsterno.TIPO_SELF if self_lpt else "CLIENTE")):
        return _deny(request)
    if self_lpt and oggetto and oggetto.stato == AuditEsterno.STATO_CHIUSO:
        messages.error(request, "Il Self Audit è chiuso: non si modifica.")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    iniziale = {}
    # «Pianifica» dal calendario: il prossimo audit della serie, con i dati di quello precedente.
    da_audit = request.GET.get("da_audit", "")
    precedente = (AuditEsterno.objects.filter(pk=int(da_audit)).first()
                  if oggetto is None and da_audit.isdigit() else None)
    if precedente and precedente.is_self != self_lpt:
        precedente = None
    if precedente:
        iniziale = {c: getattr(precedente, c) for c in (
            "tipo", "certificazione", "ente", "ricorrenza_mesi", "en9100", "iso45001", "iso14001", "iso27001",
            "pdr125", "altre_norme", "ambito")}
        iniziale["mese_previsto"] = request.GET.get("mese", "")[:7]
    elif oggetto is None and not self_lpt and request.GET.get("certificazione", "").isdigit():
        cert = Certificazione.objects.filter(pk=int(request.GET["certificazione"])).first()
        if cert:
            iniziale = {"certificazione": cert, "ente": cert.ente, "tipo": "SORVEGLIANZA",
                        "data_inizio": cert.prossima_sorveglianza,
                        **{campo: True for campo, norma in (("en9100", "EN9100"), ("iso45001", "ISO45001"),
                                                            ("iso14001", "ISO14001"), ("iso27001", "ISO27001"),
                                                            ("pdr125", "PDR125")) if cert.norma == norma}}
    classe = AuditSelfForm if self_lpt else AuditEsternoForm
    form = classe(request.POST or None, instance=oggetto, initial=iniziale)
    if request.method == "POST" and form.is_valid():
        audit = form.save(commit=False)
        if audit.pk is None:
            audit.creato_da = request.user
            audit.precedente = precedente
        audit.save()
        if form.spostamento:
            audit.spostamenti.create(utente=request.user, **form.spostamento)
        log_action(request, "audit_esterno_salvato", MODULE, {"id": audit.pk}, oggetto=audit)
        messages.success(request, "Self Audit salvato." if self_lpt else "Audit esterno salvato.")
        return redirect("sistema_gestione:esterni_audit", pk=audit.pk)
    return render(request, "sistema_gestione/pages/esterni_audit_form.html", {
        "page_title": "Self Audit LPT" if self_lpt else "Audit esterno", "form": form, "oggetto": oggetto,
        "self_lpt": self_lpt})


@login_required
def self_elenco(request):
    """Self Audit LPT: pianificati, svolti e chiusi, con i rilievi nel MOD.174."""
    if not vede_self(request):
        return _nega(request, "I Self Audit LPT li apre chi ha un incarico nelle Impostazioni o consulta gli audit.")
    audit_list = list(AuditEsterno.objects.filter(tipo=AuditEsterno.TIPO_SELF))
    for a in audit_list:
        a.n_rilievi = service.rilievi(a).count()
        a.n_nc_aperte = service.nc_aperte(a)
    return render(request, "sistema_gestione/pages/self_elenco.html", {
        "page_title": "Self Audit LPT", "audit_list": audit_list,
        "puo_creare": incarichi.puo(request, "SELF_GESTIONE")})


def _url_controllo(link: str) -> str:
    if not link:
        return ""
    if link.startswith("precedente:"):
        return reverse("sistema_gestione:esterni_audit", args=[int(link.split(":", 1)[1])])
    return reverse(link)


@login_required
def audit_dettaglio(request, pk: int):
    audit = AuditEsterno.objects.select_related("certificazione", "piano_inviato_da").filter(pk=pk).first()
    if audit is None and _has_perm(request, PERM_AUDIT_VIEW):
        raise Http404
    if audit is None or not puo_consultare(request, audit):
        return _deny(request)
    aperto = audit.stato != AuditEsterno.STATO_CHIUSO
    # La preparazione guarda ciò che chiederà l'ente: per il Self Audit LPT non serve.
    controlli = service.preparazione(audit) if audit.stato == AuditEsterno.STATO_PIANIFICATO and not audit.is_self else []
    for c in controlli:
        c["url"] = _url_controllo(c["link"])
    return render(request, "sistema_gestione/pages/esterni_audit_dettaglio.html", {
        "page_title": str(audit), "audit": audit,
        "rilievi": service.rilievi(audit).select_related("responsabile", "car_procedurale"),
        "controlli": controlli, "esito_preparazione": service.esito_preparazione(controlli) if controlli else "",
        "piano_da_inviare": service.piano_da_inviare(audit), "oggi": timezone.localdate(),
        "processi_catalogo": Processo.objects.filter(attivo=True).order_by("codice"),
        "puo_modificare": aperto and puo_modificare(request, audit),
        "puo_documenti": aperto and puo_documenti(request, audit),
        "puo_rilievi": aperto and puo_rilievi(request, audit),
        "puo_chiudere": aperto and puo_chiudere(request, audit),
        "problemi_chiusura": service.problemi_chiusura(audit),
        "rilievo_form": RilievoEsternoForm(initial={"data_richiesta": audit.risposta_entro}, audit=audit),
        "rapporto_form": RapportoEsternoForm(self_lpt=audit.is_self),
        "documenti": documenti_attivi(audit), "documento_form": DocumentoAuditForm(),
        "spostamenti": audit.spostamenti.select_related("utente"),
    })


@login_required
@require_POST
@transaction.atomic
def rilievo_aggiungi(request, pk: int):
    audit = get_object_or_404(AuditEsterno.objects.select_for_update(), pk=pk)
    if not puo_rilievi(request, audit):
        return _deny(request)
    if audit.stato == AuditEsterno.STATO_CHIUSO:
        messages.error(request, "L'audit è chiuso: non si aggiungono rilievi.")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    if audit.data_da_definire:
        messages.error(request, "Prima di registrare i rilievi indica la data dell'audit con «Modifica».")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    form = RilievoEsternoForm(request.POST, audit=audit)
    if not form.is_valid():
        for errori in form.errors.values():
            for e in errori:
                messages.error(request, e)
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    voce = service.crea_rilievo(audit, utente=request.user, **form.cleaned_data)
    log_action(request, "audit_esterno_rilievo", MODULE, {"audit": audit.pk, "ofi": voce.numero}, oggetto=audit)
    messages.success(request, f"Rilievo registrato nel Registro OFI con il n. {voce.numero}."
                     + (" CAR aperta: entro il " + f"{voce.data_richiesta:%d/%m/%Y}." if hasattr(voce, "car_procedurale") else ""))
    return redirect("sistema_gestione:esterni_audit", pk=pk)


@login_required
@require_POST
def rapporto_carica(request, pk: int):
    audit = get_object_or_404(AuditEsterno, pk=pk)
    if not puo_documenti(request, audit):
        return _deny(request)
    if audit.stato == AuditEsterno.STATO_CHIUSO:
        messages.error(request, "L'audit è chiuso: il rapporto non si sostituisce.")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    form = RapportoEsternoForm(request.POST, request.FILES)
    if not form.is_valid():
        for e in form.errors.get("file", []):
            messages.error(request, e)
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    caricato = form.cleaned_data["file"]
    digest = hashlib.sha256()
    for blocco in caricato.chunks():
        digest.update(blocco)
    caricato.seek(0)
    audit.rapporto.save(caricato.name, caricato, save=False)
    audit.rapporto_nome = caricato.name[:200]
    audit.rapporto_sha256 = digest.hexdigest()
    audit.save(update_fields=["rapporto", "rapporto_nome", "rapporto_sha256", "aggiornato_il"])
    log_action(request, "audit_esterno_rapporto", MODULE, {"audit": audit.pk, "sha256": audit.rapporto_sha256},
               oggetto=audit)
    messages.success(request, "Rapporto caricato.")
    return redirect("sistema_gestione:esterni_audit", pk=pk)


@login_required
def rapporto_scarica(request, pk: int):
    audit = get_object_or_404(AuditEsterno, pk=pk)
    if not puo_consultare(request, audit):
        return _deny(request)
    if not audit.rapporto:
        raise Http404("Rapporto non presente")
    try:
        fh = audit.rapporto.open("rb")
    except FileNotFoundError as exc:
        raise Http404("File non trovato") from exc
    log_action(request, "audit_esterno_rapporto_download", MODULE, {"audit": audit.pk}, oggetto=audit)
    return FileResponse(fh, as_attachment=True, filename=audit.rapporto_nome or "rapporto.pdf")


@login_required
@require_POST
@transaction.atomic
def audit_chiudi(request, pk: int):
    audit = get_object_or_404(AuditEsterno.objects.select_for_update(), pk=pk)
    if not puo_chiudere(request, audit):
        return _deny(request)
    if audit.stato == AuditEsterno.STATO_CHIUSO:
        messages.info(request, "L'audit è già chiuso.")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    problemi = service.problemi_chiusura(audit)
    if problemi:
        messages.error(request, " ".join(problemi))
    else:
        audit.stato = AuditEsterno.STATO_CHIUSO
        audit.save(update_fields=["stato", "aggiornato_il"])
        log_action(request, "audit_esterno_chiuso", MODULE, {"audit": audit.pk}, oggetto=audit)
        messages.success(request, "Self Audit chiuso." if audit.is_self else "Audit esterno chiuso.")
    return redirect("sistema_gestione:esterni_audit", pk=pk)


@login_required
def preparazione_export(request, pk: int):
    """Pacchetto di preparazione all'audit dell'ente: i controlli e le voci da sistemare in xlsx."""
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    audit = get_object_or_404(AuditEsterno.objects.select_related("certificazione"), pk=pk)
    controlli = service.preparazione(audit)
    righe = service.righe_preparazione(controlli)
    log_action(request, "audit_esterno_preparazione_export", MODULE, {"audit": audit.pk, "righe": len(righe)},
               oggetto=audit)
    return make_xlsx_response(
        filename=f"preparazione_audit_esterno_{audit.data_inizio:%Y%m%d}.xlsx", columns=service.COLONNE_PREPARAZIONE,
        rows=righe, sheet_title="Preparazione", title=f"Preparazione all'audit: {audit}",
        subtitle=f"Estratto il {timezone.localtime():%d/%m/%Y %H:%M}",
        filters_label=", ".join(audit.norme_sigle) or audit.ente,
    )


@login_required
def piano_export(request, pk: int):
    """Piano azioni da inviare all'ente, dai testi PDCA delle voci MOD.174 dei rilievi."""
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _deny(request)
    audit = get_object_or_404(AuditEsterno, pk=pk)
    righe = service.righe_piano_azioni(audit)
    log_action(request, "audit_esterno_piano_export", MODULE, {"audit": audit.pk, "righe": len(righe)}, oggetto=audit)
    return make_xlsx_response(
        filename=f"piano_azioni_{audit.data_inizio:%Y%m%d}.xlsx", columns=service.COLONNE_PIANO, rows=righe,
        sheet_title="Piano azioni", title=f"Piano azioni: {audit}",
        subtitle=f"Estratto il {timezone.localtime():%d/%m/%Y %H:%M}", filters_label=audit.ente,
    )


@login_required
@require_POST
@transaction.atomic
def piano_inviato(request, pk: int):
    """Registra la data di invio del piano azioni all'ente: ferma il promemoria di risposta."""
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _deny(request)
    audit = get_object_or_404(AuditEsterno.objects.select_for_update(), pk=pk)
    oggi = timezone.localdate()
    try:
        inviato = date.fromisoformat(request.POST.get("inviato_il") or oggi.isoformat())
    except ValueError:
        messages.error(request, "Data di invio non valida.")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    if inviato > oggi or inviato < audit.data_inizio:
        messages.error(request, "La data di invio deve essere tra l'inizio dell'audit e oggi.")
        return redirect("sistema_gestione:esterni_audit", pk=pk)
    audit.piano_inviato_il = inviato
    audit.piano_inviato_da = request.user
    audit.save(update_fields=["piano_inviato_il", "piano_inviato_da", "aggiornato_il"])
    log_action(request, "audit_esterno_piano_inviato", MODULE, {"audit": audit.pk, "il": inviato.isoformat()},
               oggetto=audit)
    messages.success(request, f"Invio del piano azioni registrato al {inviato:%d/%m/%Y}.")
    return redirect("sistema_gestione:esterni_audit", pk=pk)
