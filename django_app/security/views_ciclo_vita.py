"""SOC › Dispositivi › Ciclo di vita: dismissioni con prova, dotazione minima, anomalie d'inventario
(``services.ciclo_vita_pc``, IDOR CN 02 «Dismissione e acquisizione nuovo Hardware»).

Lettura per chi vede il Security Center; le azioni per chi configura il SOC e, quando toccano un asset del
registro, può modificarlo. Ogni azione resta nell'audit del portale (azioni ``soc_ciclo_vita_*``).
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .permissions import can_view_security_center
from .services import ciclo_vita_pc as svc
from .services.configuration import can_manage_security_config

logger = logging.getLogger(__name__)


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


def _audit(request, azione: str, dettagli: dict, oggetto=None) -> None:
    from core.audit import log_action

    try:
        log_action(request, azione, "security", dettagli, oggetto=oggetto)
    except Exception:  # noqa: BLE001 - l'azione è fatta, l'audit non la annulla
        logger.exception("Audit %s non scritto", azione)


def _asset(request, campo="asset_id"):
    from assets.models import Asset

    v = str(request.POST.get(campo, ""))
    return Asset.objects.filter(pk=int(v)).first() if v.isdigit() else None


def _data_opzionale(valore: str):
    valore = (valore or "").strip()
    if not valore:
        return None
    v = date.fromisoformat(valore)
    return v


def _post(request):
    from core.legacy_models import AnagraficaDipendente

    from .models import DestinoPc, PcFuoriRete, SostituzionePc
    from .services.sostituzione_pc import assegna_a_persona
    from .views_work import _puo_assegnare_asset

    azione = request.POST.get("azione", "")
    utente = request.user.get_username()
    if azione == "allega":
        _allega(request, utente)
    elif azione == "consegna_firmata":
        _carica_firmato(request, utente)
    elif azione in ("restituzione", "consegna", "perso", "perso_spunta", "perso_chiudi", "riesame"):
        _post_iso(request, azione, utente)
    elif azione.startswith("destino_"):
        d = DestinoPc.objects.filter(pk=request.POST.get("id") or 0).select_related("asset", "sostituzione").first() \
            if str(request.POST.get("id", "")).isdigit() else None
        if d is None:
            messages.error(request, "Dismissione non trovata.")
            return
        if d.asset is not None and not _puo_assegnare_asset(request, d.asset):
            messages.error(request, f"Per registrare la dismissione dell'asset #{d.asset.asset_tag} serve il permesso di modificarlo.")
            return
        try:
            msg = svc.registra(d, azione.removeprefix("destino_"), request.POST, utente)
        except ValueError as exc:
            messages.error(request, str(exc))
            return
        _audit(request, "soc_ciclo_vita_dismissione", {"dismissione": d.descrizione, "azione": azione, "stato": d.stato,
                                                       "metodo": d.metodo, "formulario": d.raee_formulario,
                                                       "chiusa": bool(d.chiuso_il)}, oggetto=d)
        messages.success(request, f"{d.descrizione}: {msg}")
    elif azione == "apri_destino":
        a = _asset(request)
        if not _puo_assegnare_asset(request, a):
            messages.error(request, "Asset non trovato o senza il permesso di modificarlo.")
            return
        try:
            d = svc.apri_a_mano(a, stato=request.POST.get("stato", DestinoPc.IN_ATTESA), utente=utente)
        except ValueError as exc:
            messages.error(request, str(exc))
            return
        _audit(request, "soc_ciclo_vita_dismissione", {"dismissione": d.descrizione, "azione": "aperta"}, oggetto=d)
        messages.success(request, f"Dismissione aperta per #{a.asset_tag}.")
    elif azione == "assegna":
        # Solo gli asset che il quadro propone, con la persona che Intune indica: il modulo non sceglie assegnatari.
        scelti = {int(x) for x in request.POST.getlist("asset") if str(x).isdigit()}
        fatti, saltati = [], 0
        for v in svc.quadro()["assegna"]:
            a = v["asset"]
            if a.pk not in scelti:
                continue
            persona = AnagraficaDipendente.objects.filter(pk=v["persona_id"]).first()
            if persona is None or not _puo_assegnare_asset(request, a):
                saltati += 1
                continue
            assegna_a_persona(a, persona)
            fatti.append(f"#{a.asset_tag} → {a.assignment_to}")
        if fatti:
            _audit(request, "soc_ciclo_vita_assegnatari", {"assegnati": fatti})
            messages.success(request, f"{len(fatti)} asset assegnat{'o' if len(fatti) == 1 else 'i'} come in Intune.")
        if saltati or len(scelti) > len(fatti) + saltati:
            messages.warning(request, f"{len(scelti) - len(fatti)} dei selezionati lasciati com'erano (permesso mancante o proposta cambiata).")
    elif azione in ("fuori_rete", "togli_fuori_rete"):
        a = _asset(request)
        if not _puo_assegnare_asset(request, a):
            messages.error(request, "Asset non trovato o senza il permesso di modificarlo.")
            return
        if azione == "togli_fuori_rete":
            PcFuoriRete.objects.filter(asset=a).delete()
            messages.success(request, f"#{a.asset_tag}: torna tra gli asset da verificare.")
        else:
            motivo = request.POST.get("motivo", "").strip()[:255]
            if not motivo:
                messages.error(request, "Scrivi perché nessuna fonte lo vede (es. macchina OT isolata).")
                return
            PcFuoriRete.objects.update_or_create(asset=a, defaults={"motivo": motivo, "segnato_da": utente[:150], "segnato_il": timezone.now()})
            messages.success(request, f"#{a.asset_tag}: segnato fuori rete per scelta.")
        _audit(request, "soc_ciclo_vita_fuori_rete", {"asset": a.asset_tag, "azione": azione, "motivo": request.POST.get("motivo", "")[:255]}, oggetto=a)
    elif azione == "reinizializzato":
        s = SostituzionePc.objects.filter(pk=request.POST.get("id") or 0, stato=SostituzionePc.CONFERMATA).select_related("asset_nuovo").first() \
            if str(request.POST.get("id", "")).isdigit() else None
        if s is None or not (s.asset_nuovo is None and can_manage_security_config(request.user) or _puo_assegnare_asset(request, s.asset_nuovo)):
            messages.error(request, "Sostituzione non trovata o senza il permesso.")
            return
        try:
            quando = _data_opzionale(request.POST.get("data"))
        except ValueError:
            quando = None
        if quando is None or quando > timezone.localdate():
            messages.error(request, "Indica la data della reinizializzazione (non nel futuro).")
            return
        s.reinizializzato_il, s.reinizializzazione_registrata_da = quando, utente[:150]
        s.save(update_fields=["reinizializzato_il", "reinizializzazione_registrata_da"])
        _audit(request, "soc_ciclo_vita_reinizializzato", {"pc": s.host, "data": str(quando)}, oggetto=s)
        messages.success(request, f"«{s.host_display or s.host}»: reinizializzazione del {quando:%d/%m/%Y} registrata.")
    elif azione == "date":
        a = _asset(request)
        if not _puo_assegnare_asset(request, a):
            messages.error(request, "Asset non trovato o senza il permesso di modificarlo.")
            return
        try:
            acquisto = _data_opzionale(request.POST.get("purchase_date"))
            garanzia = _data_opzionale(request.POST.get("warranty_end"))
        except ValueError:
            messages.error(request, "Data non valida.")
            return
        if acquisto and acquisto > timezone.localdate():
            messages.error(request, "La data di acquisto non può essere nel futuro.")
            return
        if acquisto and garanzia and garanzia < acquisto:
            messages.error(request, "La fine della garanzia è prima dell'acquisto.")
            return
        campi, prima = [], {"acquisto": str(a.purchase_date or ""), "garanzia": str(a.warranty_end or "")}
        if acquisto and acquisto != a.purchase_date:
            a.purchase_date = acquisto
            campi.append("purchase_date")
        if garanzia and garanzia != a.warranty_end:
            a.warranty_end = garanzia
            campi.append("warranty_end")
        if not campi:
            messages.info(request, "Nessuna data cambiata.")
            return
        a.save(update_fields=[*campi, "updated_at"])
        _audit(request, "soc_ciclo_vita_date", {"asset": a.asset_tag, "prima": prima,
                                                "dopo": {"acquisto": str(a.purchase_date or ""), "garanzia": str(a.warranty_end or "")}}, oggetto=a)
        messages.success(request, f"#{a.asset_tag}: date salvate.")
    else:
        messages.error(request, "Azione non valida.")


def _post_iso(request, azione: str, utente: str) -> None:
    """Restituzioni, smarriti/rubati e riesame dell'inventario (``services.ciclo_vita_iso``)."""
    from .models import PcPerso
    from .services import ciclo_vita_iso as iso
    from .views_work import _puo_assegnare_asset

    try:
        if azione == "restituzione":
            a = _asset(request)
            if not _puo_assegnare_asset(request, a):
                raise ValueError("Asset non trovato o senza il permesso di modificarlo.")
            voce = next((x for x in iso.da_restituire() if x["asset"] is not None and x["asset"].pk == a.pk), None)
            quando = _data_opzionale(request.POST.get("data")) or timezone.localdate()
            r = iso.registra_restituzione(
                a, persona_id=voce["persona_id"] if voce else None, persona=voce["persona"] if voce else (a.assignment_to or "—"),
                cessato_il=voce["cessato_il"] if voce else None, restituito_il=quando, ricevuto_da=request.POST.get("ricevuto_da", ""),
                condizioni=request.POST.get("condizioni", ""), poi=request.POST.get("poi", ""), utente=utente)
            _audit(request, "soc_ciclo_vita_restituzione", {"asset": a.asset_tag, "persona": r.persona, "data": str(quando), "poi": r.poi}, oggetto=r)
            messages.success(request, f"#{a.asset_tag}: riconsegna registrata. Scarica il verbale da firmare dalla sezione Restituzioni.")
        elif azione == "consegna":
            from core.legacy_models import AnagraficaDipendente

            a = _asset(request)
            if not _puo_assegnare_asset(request, a):
                raise ValueError("Asset non trovato o senza il permesso di modificarlo.")
            pid = str(request.POST.get("persona_id", ""))
            persona = AnagraficaDipendente.objects.filter(pk=int(pid)).first() if pid.isdigit() else None
            quando = _data_opzionale(request.POST.get("data")) or timezone.localdate()
            c = iso.registra_consegna(a, persona=persona, consegnato_il=quando, consegnato_da=request.POST.get("consegnato_da", ""),
                                      accessori=request.POST.get("accessori", ""), presa_visione=request.POST.get("presa_visione") == "1",
                                      utente=utente)
            _audit(request, "soc_ciclo_vita_consegna", {"asset": a.asset_tag, "persona": c.persona, "data": str(quando),
                                                        "regolamento": c.regolamento}, oggetto=c)
            messages.success(request, f"#{a.asset_tag}: consegna a {c.persona} registrata. Scarica il verbale da firmare dalla sezione Consegne.")
        elif azione == "perso":
            a = _asset(request)
            if not _puo_assegnare_asset(request, a):
                raise ValueError("Asset non trovato o senza il permesso di modificarlo.")
            quando = _data_opzionale(request.POST.get("data")) or timezone.localdate()
            p = iso.segnala_perso(a, tipo=request.POST.get("tipo", ""), avvenuto_il=quando, dove=request.POST.get("dove", "").strip(),
                                  note=request.POST.get("note", "").strip()[:2000], user=request.user, utente=utente)
            _audit(request, "soc_ciclo_vita_perso", {"asset": a.asset_tag, "tipo": p.tipo, "incidente": p.incidente_id,
                                                     "cifrato": p.cifrato, "chiave_in_entra": p.chiave_in_entra}, oggetto=p)
            messages.success(request, f"#{a.asset_tag}: segnalato come {p.get_tipo_display().lower()}, aperto l'incidente "
                                      f"{p.incidente.code or p.incidente_id}. Segui la checklist di contenimento.")
        elif azione in ("perso_spunta", "perso_chiudi"):
            pid = str(request.POST.get("id", ""))
            p = PcPerso.objects.filter(pk=int(pid)).select_related("asset", "incidente").first() if pid.isdigit() else None
            if p is None or (p.asset is not None and not _puo_assegnare_asset(request, p.asset)):
                raise ValueError("Segnalazione non trovata o senza il permesso.")
            if azione == "perso_spunta":
                msg = iso.spunta_perso(p, request.POST.get("voce", ""), request.POST.get("nota", ""), utente)
            else:
                ritrovato = request.POST.get("esito") == "ritrovato"
                msg = iso.chiudi_perso(p, ritrovato=ritrovato, quando=_data_opzionale(request.POST.get("data")), utente=utente, user=request.user)
            _audit(request, "soc_ciclo_vita_perso", {"descrizione": p.descrizione, "azione": azione, "voce": request.POST.get("voce", ""),
                                                     "esito": request.POST.get("esito", "")}, oggetto=p)
            messages.success(request, f"{p.descrizione}: {msg}")
        else:
            r = iso.esegui_riesame(svc.quadro(), esito=request.POST.get("esito", ""), utente=utente)
            _audit(request, "soc_ciclo_vita_riesame", {"conteggi": r.conteggi, "sha256": r.sha256}, oggetto=r)
            messages.success(request, f"Riesame dell'inventario registrato (SHA-256 {r.sha256[:16]}…). Scarica il verbale da firmare.")
    except ValueError as exc:
        messages.error(request, str(exc) if "isoformat" not in str(exc) else "Data non valida.")


def _verbale(request):
    """PDF del verbale di riconsegna (``?verbale=restituzione&id=``), di consegna (``consegna``) o del riesame (``riesame``);
    ``consegna_firmata`` scarica la scansione firmata caricata."""
    from django.http import Http404, HttpResponse

    from .models import ConsegnaPc, RestituzionePc, RiesameInventario
    from .services import ciclo_vita_iso as iso

    tipo, pk = request.GET.get("verbale"), str(request.GET.get("id", ""))
    if not pk.isdigit():
        raise Http404
    if tipo == "consegna_firmata":
        from django.http import FileResponse

        c = ConsegnaPc.objects.filter(pk=int(pk)).first()
        if c is None or not c.firmato:
            raise Http404
        _audit(request, "soc_ciclo_vita_verbale_firmato_scaricato", {"consegna": c.descrizione, "sha256": c.firmato_sha256}, oggetto=c)
        return FileResponse(c.firmato.open("rb"), as_attachment=True, filename=c.firmato_nome or f"verbale_firmato_{c.pk}")
    if tipo == "restituzione":
        r = RestituzionePc.objects.select_related("asset").filter(pk=int(pk)).first()
        contenuto = iso.verbale_restituzione_pdf(r) if r else None
        nome = f"verbale_riconsegna_{r.restituito_il:%Y%m%d}_{r.pk}" if r else ""
    elif tipo == "consegna":
        r = ConsegnaPc.objects.select_related("asset").filter(pk=int(pk)).first()
        contenuto = iso.verbale_consegna_pdf(r) if r else None
        nome = f"verbale_consegna_{r.consegnato_il:%Y%m%d}_{r.pk}" if r else ""
    elif tipo == "riesame":
        r = RiesameInventario.objects.filter(pk=int(pk)).first()
        contenuto = iso.verbale_riesame_pdf(r) if r else None
        nome = f"riesame_inventario_{timezone.localtime(r.eseguito_il):%Y%m%d}" if r else ""
    else:
        contenuto = None
    if contenuto is None:
        raise Http404
    _audit(request, "soc_ciclo_vita_verbale", {"tipo": tipo, "id": int(pk)}, oggetto=r)
    risposta = HttpResponse(contenuto, content_type="application/pdf")
    risposta["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
    return risposta


def _allega(request, utente: str) -> None:
    from core.upload_mime import UploadMimeValidationError, valida_per_estensione

    from .models import DestinoPc
    from .views_work import _puo_assegnare_asset

    d = DestinoPc.objects.filter(pk=int(request.POST["id"])).select_related("asset").first()         if str(request.POST.get("id", "")).isdigit() else None
    if d is None:
        messages.error(request, "Dismissione non trovata.")
        return
    if d.asset is not None and not _puo_assegnare_asset(request, d.asset):
        messages.error(request, f"Per allegare prove alla dismissione dell'asset #{d.asset.asset_tag} serve il permesso di modificarlo.")
        return
    file = request.FILES.get("file")
    if file is None:
        messages.error(request, "Scegli il file da allegare.")
        return
    try:
        valida_per_estensione(file, svc.ALLEGATO_ESTENSIONI, max_bytes=svc.ALLEGATO_MAX_BYTES, label="Allegato")
        a = svc.allega(d, file, request.POST.get("tipo", ""), utente)
    except UploadMimeValidationError as exc:
        messages.error(request, f"{exc} Ammessi: PDF o foto PNG/JPG, fino a 15 MB.")
        return
    except ValueError as exc:
        messages.error(request, str(exc))
        return
    _audit(request, "soc_ciclo_vita_allegato", {"dismissione": d.descrizione, "tipo": a.tipo, "file": a.nome_originale,
                                                "sha256": a.sha256, "byte": a.dimensione}, oggetto=d)
    messages.success(request, f"{d.descrizione}: allegato «{a.nome_originale}» (SHA-256 {a.sha256[:16]}…).")


def _carica_firmato(request, utente: str) -> None:
    """Scansione del verbale di consegna firmato (PDF o foto), con l'impronta SHA-256."""
    from core.upload_mime import UploadMimeValidationError, valida_per_estensione

    from .models import ConsegnaPc
    from .services import ciclo_vita_iso as iso
    from .views_work import _puo_assegnare_asset

    pk = str(request.POST.get("id", ""))
    c = ConsegnaPc.objects.select_related("asset").filter(pk=int(pk)).first() if pk.isdigit() else None
    if c is None or (c.asset is not None and not _puo_assegnare_asset(request, c.asset)):
        messages.error(request, "Consegna non trovata o senza il permesso di modificare l'asset.")
        return
    file = request.FILES.get("file")
    if file is None:
        messages.error(request, "Scegli la scansione del verbale firmato.")
        return
    try:
        valida_per_estensione(file, svc.VERBALE_FIRMATO_ESTENSIONI, max_bytes=svc.ALLEGATO_MAX_BYTES, label="Verbale firmato")
        iso.carica_verbale_firmato(c, file, utente)
    except UploadMimeValidationError as exc:
        messages.error(request, f"{exc} Ammessi: PDF o foto PNG/JPG, fino a 15 MB.")
        return
    except ValueError as exc:
        messages.error(request, str(exc))
        return
    _audit(request, "soc_ciclo_vita_verbale_firmato", {"consegna": c.descrizione, "persona": c.persona, "file": c.firmato_nome,
                                                       "sha256": c.firmato_sha256}, oggetto=c)
    messages.success(request, f"{c.descrizione}: verbale firmato caricato (SHA-256 {c.firmato_sha256[:16]}…).")


def pc_ciclo_vita_allegato(request, pk: int):
    """Scarica una prova allegata a una dismissione (storage privato). Il download resta nell'audit."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.http import FileResponse, Http404
    from django.shortcuts import get_object_or_404

    from .models import AllegatoDestino

    a = get_object_or_404(AllegatoDestino.objects.select_related("destino"), pk=pk)
    if not a.file:
        raise Http404
    _audit(request, "soc_ciclo_vita_allegato_scaricato", {"dismissione": a.destino.descrizione, "file": a.nome_originale,
                                                          "sha256": a.sha256}, oggetto=a.destino)
    return FileResponse(a.file.open("rb"), as_attachment=True, filename=a.nome_originale)


def _registro(request):
    from core.excel_export import make_xlsx_response

    try:
        dal = _data_opzionale(request.GET.get("dal"))
        al = _data_opzionale(request.GET.get("al"))
    except ValueError:
        dal = al = None
    righe = [[(c.strftime("%d/%m/%Y") if isinstance(c, date) else (c or "")) for c in r] for r in svc.registro(dal, al)]
    periodo = " · ".join(x for x in (f"dal {dal:%d/%m/%Y}" if dal else "", f"al {al:%d/%m/%Y}" if al else "") if x) or "tutto lo storico"
    _audit(request, "soc_ciclo_vita_registro", {"formato": request.GET.get("formato"), "periodo": periodo, "righe": len(righe)})
    nome = f"registro_sostituzioni_dismissioni_pc_{timezone.localdate():%Y%m%d}"
    titolo = "Registro sostituzioni e dismissioni dei PC"
    sotto = f"IDOR CN 02 · integra MOD.167 Asset Inventory · {periodo}"
    if request.GET.get("formato") == "pdf":
        from django.http import HttpResponse

        from core.table_pdf import render_table_pdf

        risposta = HttpResponse(render_table_pdf(title=titolo, headers=svc.REGISTRO_COLONNE, rows=righe, subtitle=sotto),
                                content_type="application/pdf")
        risposta["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
        return risposta
    return make_xlsx_response(filename=f"{nome}.xlsx", columns=svc.REGISTRO_COLONNE, rows=righe,
                              sheet_title="Registro", title=titolo, subtitle=sotto)


def _contesto_consegne(q: dict, can_manage: bool) -> dict:
    """Persone e dispositivi per la finestra «Consegna» (solo a chi può registrare)."""
    if not can_manage:
        return {"persone": [], "asset_consegnabili": [], "regolamento": ""}
    from assets.models import Asset
    from core.legacy_models import AnagraficaDipendente

    from .services import ciclo_vita_iso as iso

    usciti = set(iso.cessati())
    persone, per_nome = [], {}
    for p in AnagraficaDipendente.objects.exclude(pk__in=usciti).only("id", "nome", "cognome"):
        nome, cognome = (p.nome or "").strip().title(), (p.cognome or "").strip().title()
        if not (nome or cognome):
            continue
        persone.append((p.pk, f"{cognome} {nome}".strip()))
        for chiave in {iso._norm_nome(f"{nome} {cognome}"), iso._norm_nome(f"{cognome} {nome}")}:
            per_nome.setdefault(chiave, []).append(p.pk)
    persone.sort(key=lambda x: x[1].casefold())
    for a in q.get("consegne_mancanti", []):
        trovati = per_nome.get(iso._norm_nome(a.assignment_to), [])
        a.persona_id = trovati[0] if len(set(trovati)) == 1 else ""
    return {"persone": persone, "regolamento": iso.regolamento(),
            "asset_consegnabili": list(Asset.objects.filter(status__in=(Asset.STATUS_IN_USE, Asset.STATUS_IN_STOCK),
                                                            asset_type__in=svc._tipi_pc()).order_by("name").only("id", "asset_tag", "name"))}


def pc_ciclo_vita(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        if not can_manage:
            messages.error(request, "Serve il permesso di configurazione del Security Center.")
        else:
            _post(request)
        from django.utils.http import url_has_allowed_host_and_scheme

        torna = request.POST.get("torna", "")
        if not url_has_allowed_host_and_scheme(torna, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            torna = reverse("security:pc_ciclo_vita")
        return redirect(torna)
    if request.GET.get("formato") in ("xlsx", "pdf"):
        return _registro(request)
    if request.GET.get("verbale"):
        return _verbale(request)
    from assets.models import Asset

    from .models import AllegatoDestino, DestinoPc, PcPerso, RestituzionePc, RiesameInventario
    from .services import ciclo_vita_iso as iso

    from .services import soc_settings

    q = svc.quadro()
    conteggi = iso.fotografia(q)[0]
    giorni_nc = int(soc_settings.value("ciclo_vita.non_conforme_giorni") or 7)
    contesto = {
        **q, "can_manage": can_manage, "n_senza_asset": len(q["senza_asset"]["intune"]) + len(q["senza_asset"]["watchguard"]) + len(q["senza_asset"]["soc"]), "metodi": DestinoPc.METODI, "oggi": timezone.localdate(),
        "intune_fermo_giorni": 30, "intune_fermo_lungo": svc.INTUNE_FERMO_LUNGO_GIORNI, "ad_inattivo_giorni": svc.AD_INATTIVO_GIORNI, "entra_inattivo_giorni": svc.INATTIVO_ENTRA_GIORNI,
        "tipi_allegato": AllegatoDestino.TIPI, "poi_restituzione": RestituzionePc.POI, "tipi_perso": PcPerso.TIPI,
        "voci_perso": PcPerso.CHECKLIST, "fornitori": iso.fornitori_attivi(), "sezioni_riesame": iso.SEZIONI_RIESAME,
        "riesami": list(RiesameInventario.objects.all()[:5]),
        "riesame_ora": [(c, e, conteggi.get(c, 0)) for c, e in iso.SEZIONI_RIESAME] if can_manage else [],
        "asset_in_uso": list(Asset.objects.filter(status=Asset.STATUS_IN_USE, asset_type__in=svc._tipi_pc())
                             .exclude(pk__in=PcPerso.objects.filter(chiuso_il__isnull=True).exclude(asset_id=None).values("asset_id"))
                             .order_by("name").only("id", "asset_tag", "name")),
        **_contesto_consegne(q, can_manage),
        "non_conforme_giorni": giorni_nc, "soglia_non_conforme": timezone.now() - timedelta(days=giorni_nc), "now_dt": timezone.now(),
        "verbale_firmato_giorni": iso.VERBALE_FIRMATO_GIORNI,
        "stati_apertura": [(DestinoPc.IN_ATTESA, "In CED in attesa di cancellazione"), (DestinoPc.RIUSO, "Da riassegnare previa reinizializzazione")],
    }
    contesto["indice"] = _indice_sezioni(contesto)
    # Una riga per PC con la checklist (n.13-14, variante B): stessi elenchi delle sezioni, rimessi per dispositivo.
    from .services import ciclo_vita_checklist as cvc

    elenco = cvc.righe(contesto)
    vista = request.GET.get("vista", "")
    vista = vista if vista in dict(cvc.VISTE) else ""
    cv_q = request.GET.get("q", "").strip()[:80]
    n = cvc.conteggi(elenco)
    contesto.update({
        "cv_righe": cvc.filtra(elenco, vista, cv_q), "cv_vista": vista, "cv_q": cv_q, "cv_conti": n, "cv_colonne": cvc.COLONNE,
        "cv_viste": [(v, e, n["da_fare"] if v == "" else n[v]) for v, e in cvc.VISTE],
    })
    return render(request, "security/pc_ciclo_vita.html", contesto)


def _indice_sezioni(c: dict) -> dict:
    """Indice in cima alla pagina (regole grafiche comuni): in vista solo le sezioni con qualcosa da fare.

    Ritorna ``{"aperte": [...], "in_regola": [...]}``; ogni voce è ``(ancora, etichetta, numero)``.
    Stessi conteggi delle sezioni della pagina, nello stesso ordine.
    """
    def n(chiave):
        return len(c.get(chiave) or [])

    usb_violazione = bool((c.get("usb") or {}).get("violazione"))
    voci = [
        ("restituzioni", "Restituzioni da fare", n("restituzioni")),
        ("consegne", "Senza verbale di consegna", n("consegne_mancanti")),
        ("da-firmare", "Verbali da firmare", n("verbali_da_firmare")),
        ("persi", "Smarriti o rubati", n("persi")),
        ("dismissioni", "Dismissioni aperte", n("destini")),
        ("reinizializzare", "Da reinizializzare", n("da_reinizializzare")),
        ("dotazione", "Senza dotazione minima", n("dotazione")),
        ("non-conformi", "Non conformi in Intune", n("non_conformi")),
        ("privilegi", "Admin locali e chiavette", n("admin_extra")),
        ("assegnatari", "Senza assegnatario", n("assegna")),
        ("piu-pc", "Persone con più PC", n("piu_pc")),
        ("intune-fermi", "Intune fermi", n("intune_fermi")),
        ("senza-asset", "Senza asset", c.get("n_senza_asset") or 0),
        ("fantasmi", "In uso ma invisibili", n("fantasmi")),
        ("fermi", f"Fermi da {c.get('pc_fermo_giorni') or 30} giorni", n("pc_fermi")),
        ("ad", "Account computer inattivi", n("ad_inattivi")),
        ("entra", "Dispositivi Entra inattivi", n("entra_inattivi")),
        ("fine-vita", "Fine vita e garanzia", n("fine_vita")),
        ("date", "Acquisto/garanzia da completare", n("date_mancanti")),
    ]

    def aperta(voce):
        return bool(voce[2]) or (voce[0] == "privilegi" and usb_violazione)

    return {"aperte": [v for v in voci if aperta(v)], "in_regola": [v for v in voci if not aperta(v)]}
