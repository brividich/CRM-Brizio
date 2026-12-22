"""SOC › Persone: account Microsoft 365 (elenco e scheda utente), gruppi di Exchange/Microsoft 365, modifiche ai gruppi.

Lettura per chi vede il Security Center; tipo, responsabile, etichette, note e abbinamento all'anagrafica
solo per chi configura il SOC. Ogni modifica e ogni export restano nell'audit del portale.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import GruppoM365, ModificaGruppoM365, UtenteM365
from .permissions import can_view_security_center
from .services import esporta_csv, persone as svc
from .services.configuration import can_manage_security_config

logger = logging.getLogger(__name__)

FORMATI = ("csv", "xlsx", "pdf")
MODIFICHE_GIORNI = (7, 30, 90, 365)


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


def _audit(request, azione, dettagli, oggetto=None):
    from core.audit import log_action

    try:
        log_action(request, azione, "security", dettagli, oggetto=oggetto)
    except Exception:  # noqa: BLE001 - l'audit non blocca la pagina
        logger.exception("Audit %s non registrato", azione)


def _esporta(request, formato, *, nome, titolo, intestazioni, righe, azione, filtri=None):
    """CSV, Excel o PDF con le stesse colonne della pagina e una riga di audit."""
    righe = [["" if v is None else v for v in r] for r in righe]
    if formato == "csv":
        return esporta_csv.risposta(request, nome, intestazioni, righe, azione=azione, filtri=filtri)
    filtri_testo = " · ".join(f"{k}: {v}" for k, v in (filtri or {}).items() if v) or "nessun filtro"
    file = f"{nome}-{timezone.localdate():%Y%m%d}"
    if formato == "xlsx":
        from core.excel_export import make_xlsx_response

        resp = make_xlsx_response(filename=f"{file}.xlsx", columns=intestazioni, rows=righe, sheet_title=titolo[:31],
                                  title=titolo, subtitle=f"Security Center · {timezone.localtime():%d/%m/%Y %H:%M}",
                                  filters_label=filtri_testo)
    else:
        from core.table_pdf import render_table_pdf

        resp = HttpResponse(render_table_pdf(title=titolo, headers=intestazioni, rows=righe,
                                             subtitle=f"{len(righe)} righe · {filtri_testo} · {timezone.localtime():%d/%m/%Y %H:%M}"),
                            content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{file}.pdf"'
    _audit(request, azione, {"righe": len(righe), "formato": formato, **{k: v for k, v in (filtri or {}).items() if v}})
    return resp


def _formato(request):
    f = request.GET.get("formato", "")
    return f if f in FORMATI else ""


def _ultima(request):
    lettura = svc.ultima_lettura()
    return {"lettura": lettura, "can_manage": can_manage_security_config(request.user)}


# --- Elenco degli account -----------------------------------------------------------------------

def _applica_gestione(request, utenti, dati) -> int:
    """Tipo, responsabile ed etichette su uno o più account (elenco e scheda). Ritorna quanti cambiati."""
    cambiati = 0
    for u in utenti:
        prima = (u.tipo, u.tipo_manuale, u.responsabile, u.etichette)
        if dati.get("tipo") in dict(UtenteM365.TIPI):
            u.tipo, u.tipo_manuale = dati["tipo"], True
        elif dati.get("tipo") == "auto":
            from .services.persone_m365 import tipo_automatico

            u.tipo_manuale = False
            u.tipo = tipo_automatico(u)
        if "responsabile" in dati:
            u.responsabile = dati["responsabile"].strip()[:255]
        etichette = u.etichette_lista
        for e in dati.get("aggiungi", []):
            if e and e not in etichette:
                etichette.append(e)
        etichette = [e for e in etichette if e not in dati.get("togli", [])]
        if "etichette" in dati:
            etichette = dati["etichette"]
        u.etichette = ", ".join(etichette)[:255]
        if (u.tipo, u.tipo_manuale, u.responsabile, u.etichette) != prima:
            u.save()
            cambiati += 1
    return cambiati


def _etichette(testo: str) -> list[str]:
    return [e.strip()[:40] for e in (testo or "").replace(";", ",").split(",") if e.strip()][:10]


def _ticket_account(request, utenti, titolo=""):
    from .models import SecurityEventRecord, SecuritySource
    from .services.cases import open_manual_case

    last = SecurityEventRecord.objects.select_related("source").order_by("-id").first()
    source = last.source if last else SecuritySource.objects.order_by("id").first()
    if source is None:
        messages.error(request, "Il SOC non ha ancora nessuna sorgente dati a cui collegare il ticket.")
        return None
    nomi = [u.nome or u.upn for u in utenti][:100]
    titolo = (titolo or "").strip() or (f"Account da verificare: {nomi[0]}" if len(nomi) == 1 else f"{len(nomi)} account Microsoft 365 da verificare")
    descrizione = "Account selezionati in SOC › Persone:\n" + "\n".join(f"- {u.nome} <{u.upn}>" for u in utenti[:100])
    caso = open_manual_case(source=source, title=titolo, user=request.user, assignee=request.user, description=descrizione,
                            tasks=[f"Verificare l'account {u.upn or u.nome}" for u in utenti[:100]],
                            soggetti=[("account", u.upn) for u in utenti[:100] if u.upn])
    _audit(request, "soc_persone_ticket", {"ticket": caso.pk, "account": [u.upn for u in utenti[:100]]})
    return caso


def _data_post(request, campo="scadenza"):
    from datetime import datetime

    try:
        return datetime.strptime(request.POST.get(campo, "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _accetta_rischio(request, utenti) -> bool:
    """Accettazione del rischio di un problema su uno o più account (n.19). Messaggi e audit qui."""
    codice = request.POST.get("problema", "")
    try:
        create = svc.accetta_rischio(utenti, codice, motivo=request.POST.get("motivo", ""), scadenza=_data_post(request),
                                     user=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
        return False
    for regola in create:
        _audit(request, "soc_persone_rischio_accettato", {"account": (regola.match_payload or {}).get("upn", ""),
                                                          "problema": svc.ACCETTABILI.get(codice, codice), "motivo": regola.reason,
                                                          "scadenza": f"{timezone.localtime(regola.expires_at):%d/%m/%Y}", "regola_id": regola.pk},
               oggetto=regola)
    n = len(create)
    messages.success(request, f"Rischio accettato su {n} account: «{svc.ACCETTABILI[codice]}» non conta più fino alla scadenza. "
                              "Lo trovi nel filtro «Rischio accettato» e in Soppressioni." if n else "Già accettato su tutti gli account scelti.")
    return True


def _revoca_rischio(request, u) -> None:
    from .models import SecurityAlertSuppressionRule
    from .services.learned_suppression import revoke_rule

    motivo = request.POST.get("motivo", "").strip()[:500]
    regola = SecurityAlertSuppressionRule.objects.filter(pk=request.POST.get("regola") or 0, event_type=svc.EVENT_RISCHIO).first() \
        if str(request.POST.get("regola", "")).isdigit() else None
    if regola is None or (regola.match_payload or {}).get("utente_id") != u.pk:
        messages.error(request, "Accettazione non trovata.")
        return
    if not motivo:
        messages.error(request, "Scrivi il motivo della revoca.")
        return
    if revoke_rule(regola, user=request.user, reason=f"Revocata da {request.user.get_username()} nella scheda persona: {motivo}"):
        _audit(request, "soc_persone_rischio_revocato", {"account": u.upn, "regola_id": regola.pk, "motivo": motivo}, oggetto=regola)
        messages.success(request, "Accettazione revocata: il problema, se c'è ancora, torna a contare.")


def persone_utenti(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        scelti = list(UtenteM365.objects.filter(pk__in=[int(x) for x in request.POST.getlist("utenti") if x.isdigit()][:1000]))
        azione = request.POST.get("action", "")
        if not scelti:
            messages.error(request, "Nessun account selezionato.")
        elif azione == "ticket":
            caso = _ticket_account(request, scelti, request.POST.get("title", ""))
            if caso:
                messages.success(request, f"Ticket #{caso.pk} aperto con {len(scelti)} account e assegnato a te.")
                return redirect("security:case_detail", pk=caso.pk)
        elif not can_manage:
            messages.error(request, "Serve il permesso di configurazione del Security Center.")
        elif azione == "accetta":
            _accetta_rischio(request, scelti)
        else:
            dati = {}
            if azione == "tipo":
                dati["tipo"] = request.POST.get("tipo", "")
            elif azione == "responsabile":
                dati["responsabile"] = request.POST.get("responsabile", "")
            elif azione == "etichetta_aggiungi":
                dati["aggiungi"] = _etichette(request.POST.get("etichetta", ""))
            elif azione == "etichetta_togli":
                dati["togli"] = _etichette(request.POST.get("etichetta", ""))
            n = _applica_gestione(request, scelti, dati) if dati else 0
            _audit(request, "soc_persone_modifica_blocco", {"azione": azione, "account": len(scelti), "cambiati": n,
                                                             **{k: v for k, v in dati.items()}})
            messages.success(request, f"{n} account aggiornat{'o' if n == 1 else 'i'}.")
        return redirect(request.POST.get("next") or request.get_full_path())

    righe = svc.righe_utenti()
    codice = request.GET.get("f", "tutti")
    codice = codice if codice in dict(svc.FILTRI) else "tutti"
    q = request.GET.get("q", "").strip()[:100]
    reparto = request.GET.get("reparto", "")[:200]
    licenza = request.GET.get("licenza", "")[:200]
    tipo = request.GET.get("tipo", "")
    tipo = tipo if tipo in dict(UtenteM365.TIPI) else ""
    etichetta = request.GET.get("etichetta", "")[:40]
    gruppo = None
    if request.GET.get("gruppo", "").isdigit():
        gruppo = GruppoM365.objects.filter(pk=int(request.GET["gruppo"])).first()
    visibili = svc.filtra(righe, codice, q=q, reparto=reparto, licenza=licenza, tipo=tipo, etichetta=etichetta, gruppo=gruppo)
    filtri = {"filtro": dict(svc.FILTRI)[codice], "cerca": q, "reparto": reparto, "licenza": licenza,
              "tipo": dict(UtenteM365.TIPI).get(tipo, ""), "etichetta": etichetta, "gruppo": gruppo.nome if gruppo else ""}
    formato = _formato(request)
    if formato:
        return _esporta(
            request, formato, nome="account-m365", titolo="Account Microsoft 365", azione="soc_persone_export", filtri=filtri,
            intestazioni=["Nome", "Account (UPN)", "Email", "Tipo", "Persona in anagrafica", "Reparto", "Qualifica", "Abilitato",
                          "Licenze", "Ultimo accesso", "MFA", "Amministratore", "Da AD", "PC Intune", "Gruppi", "Casella (MB)",
                          "Casella piena (%)", "OneDrive (MB)", "Inoltri verso l'esterno", "Cessato il", "Uscita (voci aperte)",
                          "Responsabile", "Etichette", "Da controllare"],
            righe=([r["u"].nome, r["u"].upn, r["u"].email, r["u"].get_tipo_display(), r["u"].anagrafica_nome, r["reparto"], r["mansione"],
                    esporta_csv.si_no(r["u"].abilitato), ", ".join(r["u"].licenze or []), esporta_csv.data_ora(r["u"].ultimo_accesso),
                    "" if r["u"].mfa_registrato is None else esporta_csv.si_no(r["u"].mfa_registrato),
                    "" if r["u"].amministratore is None else esporta_csv.si_no(r["u"].amministratore), esporta_csv.si_no(r["u"].da_ad),
                    ", ".join(d.nome for d in r["pc"]), r["gruppi"], r["u"].casella_mb, r["u"].casella_percento, r["u"].onedrive_mb,
                    "; ".join(", ".join(i["a"]) for i in r["u"].inoltri_esterni or []), esporta_csv.data(r["u"].cessato_il),
                    r["uscita"]["aperte"] if r["uscita"] else "", r["u"].responsabile, r["u"].etichette,
                    " · ".join(t for _, t in r["problemi"])] for r in visibili),
        )
    conti = svc.conteggi(righe)
    ctx = {
        "rows": visibili, "totale": conti["tutti"], "spariti": conti["non_presenti"], "codice": codice, "q": q,
        "reparto": reparto, "licenza": licenza, "tipo": tipo, "etichetta": etichetta, "gruppo": gruppo,
        "filtri": [{"code": c, "label": lab, "count": conti[c], "active": c == codice} for c, lab in svc.FILTRI],
        "opzioni": svc.opzioni(righe), "tipi": UtenteM365.TIPI, "inattivo_giorni": svc.INATTIVO_GIORNI,
        "filtri_attivi": any((q, reparto, licenza, tipo, etichetta, gruppo)), "accettabili": svc.ACCETTABILI,
        "querystring": request.GET.urlencode(),
    }
    ctx.update(_ultima(request))
    return render(request, "security/persone/utenti.html", ctx)


# --- Scheda utente ------------------------------------------------------------------------------

def _persone_anagrafica():
    from core.legacy_models import AnagraficaDipendente
    from core.naming import nome_completo

    return sorted(((p.id, nome_completo(p.nome, p.cognome) or p.aliasusername or f"#{p.id}")
                   for p in AnagraficaDipendente.objects.only("id", "nome", "cognome", "aliasusername")), key=lambda x: x[1].casefold())


def persona_utente(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    u = get_object_or_404(UtenteM365, pk=pk)
    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        if request.POST.get("action") == "ticket":
            caso = _ticket_account(request, [u], request.POST.get("title", ""))
            if caso:
                messages.success(request, f"Ticket #{caso.pk} aperto e assegnato a te.")
                return redirect("security:case_detail", pk=caso.pk)
            return redirect("security:persona_utente", pk=u.pk)
        if not can_manage:
            messages.error(request, "Serve il permesso di configurazione del Security Center.")
            return redirect("security:persona_utente", pk=u.pk)
        if request.POST.get("action") in ("accetta", "revoca_rischio"):
            if request.POST["action"] == "accetta":
                _accetta_rischio(request, [u])
            else:
                _revoca_rischio(request, u)
            return redirect(reverse("security:persona_utente", args=[u.pk]) + "#pu-controlli")
        if request.POST.get("action") == "uscita":
            codice, stato = request.POST.get("voce", ""), request.POST.get("stato", "")
            if codice in dict(svc.USCITA_VOCI):
                conferme = dict(u.uscita_conferme or {})
                if stato in svc.USCITA_STATI_MANUALI:
                    nome = request.user.get_full_name() or request.user.get_username()
                    conferme[codice] = {"stato": stato, "da": nome[:120], "il": f"{timezone.localdate():%d/%m/%Y}"}
                else:
                    conferme.pop(codice, None)
                u.uscita_conferme = conferme
                u.save(update_fields=["uscita_conferme", "aggiornato_il"])
                _audit(request, "soc_persona_uscita", {"account": u.upn, "voce": dict(svc.USCITA_VOCI)[codice],
                                                       "stato": stato or "riaperta"}, oggetto=u)
            return redirect(reverse("security:persona_utente", args=[u.pk]) + "#uscita")
        if request.POST.get("action") == "gestione":
            _applica_gestione(request, [u], {"tipo": request.POST.get("tipo", ""), "responsabile": request.POST.get("responsabile", ""),
                                             "etichette": _etichette(request.POST.get("etichette", ""))})
            u.nota = (request.POST.get("nota") or "").strip()[:4000]
            scelta = request.POST.get("anagrafica", "")
            if scelta == "auto":
                u.abbinamento_manuale = False  # la prossima lettura rifà l'abbinamento automatico
            elif scelta == "nessuna":
                u.abbinamento_manuale, u.anagrafica_id, u.anagrafica_nome, u.cessato_il = True, None, "", None
            elif scelta.isdigit() and int(scelta) != u.anagrafica_id:
                nomi = dict(_persone_anagrafica())
                if int(scelta) in nomi:
                    u.abbinamento_manuale, u.anagrafica_id, u.anagrafica_nome = True, int(scelta), nomi[int(scelta)][:255]
                    from .services.persone_m365 import aggiorna_cessazioni

                    u.save()
                    aggiorna_cessazioni()
                    u.refresh_from_db()
            if not u.tipo_manuale:
                from .services.persone_m365 import tipo_automatico

                u.tipo = tipo_automatico(u)
            u.save()
            _audit(request, "soc_persona_modifica", {"account": u.upn, "tipo": u.tipo, "responsabile": u.responsabile,
                                                     "etichette": u.etichette, "anagrafica": u.anagrafica_nome}, oggetto=u)
            messages.success(request, "Scheda aggiornata.")
        return redirect(reverse("security:persona_utente", args=[u.pk]) + "#gestione")

    from .permissions import can_view_registro_accessi

    vede_registro = can_view_registro_accessi(request)
    parte = request.GET.get("parte", "")
    if parte in ("accessi", "segnalazioni"):
        return _parte_scheda(request, u, parte, vede_registro)
    formato = _formato(request)
    dati = svc.scheda(u, vede_registro=vede_registro, leggera=formato not in ("pdf", "xlsx"))
    if formato in ("pdf", "xlsx"):
        if vede_registro:
            from registro_log import schede

            schede.registra_consultazione(request, "persona_export", u.upn)
        return _esporta(request, formato, nome=f"scheda-{(u.upn or str(u.pk)).split('@')[0]}", titolo=f"Scheda utente · {u.nome}",
                        intestazioni=["Sezione", "Voce", "Valore"], righe=_righe_scheda(dati), azione="soc_persona_export",
                        filtri={"account": u.upn})
    _audit(request, "soc_persona_vista", {"account": u.upn}, oggetto=u)
    ctx = {"s": dati, "u": u, "can_manage": can_manage, "tipi": UtenteM365.TIPI}
    if can_manage:
        ctx["persone_anagrafica"] = _persone_anagrafica()
    return render(request, "security/persone/utente.html", ctx)


def _parte_scheda(request, u, parte, vede_registro):
    """Parti lente della scheda persona, caricate dopo la pagina: «Accessi» (Registro accessi e Microsoft 365) e «Segnalazioni»."""
    if parte == "segnalazioni":
        from .services import segnalazioni_collegate

        nomi = svc.account_persona(u, svc._account_ad(u))
        g = segnalazioni_collegate.per_account(nomi, riservati=vede_registro)
        return render(request, "security/persone/_utente_segnalazioni.html", {"s": {"segnalazioni": g}, "u": u})
    registro, m365 = None, None
    if vede_registro:
        from registro_log import schede
        from registro_log.permessi import puo_configurare

        registro = schede.per_account(svc.account_persona(u, svc._account_ad(u)))
        if registro and puo_configurare(request.user):
            registro["url"]["indagine"] = schede.url_indagine(account=registro["account"])
        m365 = svc.accessi_m365(u)
        # Anche gli accessi a Microsoft 365 sono dati del registro: chi li vede finisce nelle consultazioni.
        schede.registra_consultazione(request, "persona", u.upn)
    return render(request, "security/persone/_utente_accessi.html",
                  {"s": {"accessi_m365": m365, "inattivo_giorni": svc.INATTIVO_GIORNI}, "u": u, "registro": registro})


def _righe_scheda(s) -> list[list]:
    u, d = s["u"], esporta_csv.data_ora
    righe = [
        ["Account", "Nome", u.nome], ["Account", "UPN", u.upn], ["Account", "Email", u.email],
        ["Account", "Alias", ", ".join(u.alias_mail or [])], ["Account", "Tipo", u.get_tipo_display()],
        ["Account", "Abilitato", esporta_csv.si_no(u.abilitato)], ["Account", "Da Active Directory", esporta_csv.si_no(u.da_ad)],
        ["Account", "Account AD", u.ad_sam], ["Account", "Creato il", d(u.creato_il)], ["Account", "Ultimo accesso", d(u.ultimo_accesso)],
        ["Account", "Password cambiata il", d(u.password_cambiata_il)],
        ["Account", "MFA", "" if u.mfa_registrato is None else (", ".join(u.mfa_metodi) or "registrata") if u.mfa_registrato else "non registrata"],
        ["Account", "Amministratore", "" if u.amministratore is None else esporta_csv.si_no(u.amministratore)],
        ["Account", "Licenze", ", ".join(u.licenze or [])],
        ["Spazio", "Casella di posta", u.casella_testo], ["Spazio", "OneDrive", u.onedrive_testo],
        ["Contatti", "Reparto", u.reparto], ["Contatti", "Qualifica", u.qualifica], ["Contatti", "Sede", u.sede],
        ["Contatti", "Telefono", u.telefono], ["Contatti", "Cellulare", u.cellulare],
        ["Gestione SOC", "Persona in anagrafica", u.anagrafica_nome], ["Gestione SOC", "Responsabile", u.responsabile],
        ["Gestione SOC", "Etichette", u.etichette], ["Gestione SOC", "Note", u.nota],
    ]
    righe += [["Da controllare", "", t] for _, t in s["problemi"]]
    if s["uscita"]:
        stati = {"ok": "ok", "aperta": "DA FARE", "fatto": "fatto (segnato a mano)", "non_serve": "non serve"}
        righe += [["Uscita", v["etichetta"], f"{stati[v['stato']]} · {v['dettaglio']}" + (f" · {v['da']} {v['il']}" if v["da"] else "")]
                  for v in s["uscita"]["voci"]]
    righe += [["Gruppi", m.gruppo.get_tipo_display(), f"{m.gruppo.nome} {m.gruppo.email}".strip()] for m in s["gruppi"]["diretti"]]
    righe += [["Gruppi (ereditati)", e["gruppo"].get_tipo_display(), f"{e['gruppo'].nome} · tramite {e['tramite'].nome}"]
              for e in s["gruppi"]["ereditati"]]
    righe += [["Proprietario di", g.get_tipo_display(), g.nome] for g in s["gruppi"]["proprietario"]]
    righe += [["PC Intune", p.nome, f"{p.produttore} {p.modello} · {'conforme' if p.conformita == 'compliant' else p.conformita or 'n.d.'}"
               f" · ultima sync {d(p.ultima_sync)}"] for p in s["pc"]]
    righe += [["Asset assegnati", a.asset_tag, a.name] for a in s["asset"]]
    righe += [["Licenze software", lic.product_name, lic.license_reference] for lic in s["licenze_sw"]]
    if s["account_ad"]:
        a = s["account_ad"]
        righe.append(["Active Directory", a.sam, f"{'abilitato' if a.abilitato else 'disabilitato'} · ultimo accesso {d(a.ultimo_accesso)}"])
    righe.append(["Accessi VPN", f"ultimi {s['vpn_giorni']} giorni", f"{s['vpn_totale']} accessi, {s['vpn_negati']} negati"])
    m = s["accessi_m365"]
    if m is not None:
        righe.append(["Accessi a Microsoft 365", f"ultimi {m['giorni']} giorni",
                      f"{m['conti']['totale']} accessi, {m['conti']['falliti']} non riusciti, {m['conti']['paesi']} Paesi"])
    g = s["segnalazioni"]
    righe.append(["Segnalazioni", f"alert degli ultimi {g['giorni']} giorni e collegati",
                  f"{g['alert_n']} alert, {g['ticket_n']} ticket, {g['incidenti_n']} incidenti"])
    return righe


def persona_da_upn(request):
    """Ingresso dagli altri moduli (scheda PC, Dispositivi, Registro accessi, anagrafica): ?upn=… o ?anagrafica=…"""
    if not can_view_security_center(request.user):
        return _denied(request)
    upn = request.GET.get("upn", "").strip()[:255]
    u = svc.utente_da_upn(upn)
    if u is None and request.GET.get("anagrafica", "").isdigit():
        u = UtenteM365.objects.filter(anagrafica_id=int(request.GET["anagrafica"])).order_by("-presente", "-abilitato").first()
    sam = request.GET.get("sam", "").strip()[:150].split("\\")[-1]  # anche «DOMINIO\utente»
    if u is None and sam:
        u = (UtenteM365.objects.filter(ad_sam__iexact=sam).first()
             or UtenteM365.objects.filter(upn__istartswith=f"{sam}@").order_by("-presente").first())
    if u is None:
        messages.info(request, "Nessun account Microsoft 365 corrisponde: cerca per nome qui sotto.")
        return redirect(reverse("security:persone_utenti") + (f"?q={upn.split('@')[0]}" if upn else ""))
    return redirect("security:persona_utente", pk=u.pk)


@require_POST
def persone_aggiorna(request):
    """«Aggiorna ora»: mette in coda la lettura da Microsoft 365."""
    if not can_manage_security_config(request.user):
        return _denied(request)
    from .services import letture

    ok, testo = letture.accoda("persone_m365", request.user)
    (messages.success if ok else messages.warning)(request, testo if not ok else "Lettura da Microsoft 365 in coda: tra qualche minuto i dati sono aggiornati.")
    return redirect(request.POST.get("next") or reverse("security:persone_utenti"))


# --- Gruppi -------------------------------------------------------------------------------------

def persone_gruppi(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    codice = request.GET.get("f", "tutti")
    codice = codice if codice in dict(svc.FILTRI_GRUPPI) else "tutti"
    q = request.GET.get("q", "").strip()[:100]
    elenco, conti, _totale = svc.gruppi(codice, q)
    formato = _formato(request)
    if formato:
        return _esporta(
            request, formato, nome="gruppi-m365", titolo="Gruppi Microsoft 365 ed Exchange", azione="soc_gruppi_export",
            filtri={"filtro": dict(svc.FILTRI_GRUPPI)[codice], "cerca": q},
            intestazioni=["Gruppo", "Indirizzo mail", "Tipo", "Team", "Dinamico", "Da AD", "Membri", "Esterni", "Proprietari", "Creato il", "Descrizione"],
            righe=([g.nome, g.email, g.get_tipo_display(), esporta_csv.si_no(g.team), esporta_csv.si_no(g.dinamico), esporta_csv.si_no(g.da_ad),
                    g.membri_n, g.esterni_n, ", ".join(p.get("nome", "") for p in g.proprietari or []), esporta_csv.data(g.creato_il),
                    g.descrizione] for g in elenco),
        )
    ctx = {"gruppi": elenco, "codice": codice, "q": q, "totale": conti["tutti"],
           "filtri": [{"code": c, "label": lab, "count": conti[c], "active": c == codice} for c, lab in svc.FILTRI_GRUPPI]}
    ctx.update(_ultima(request))
    return render(request, "security/persone/gruppi.html", ctx)


def persone_gruppi_membri(request):
    """Excel/CSV di tutti i membri di tutti i gruppi del filtro: una riga per gruppo e membro (il «report dei gruppi»)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    codice = request.GET.get("f", "tutti")
    codice = codice if codice in dict(svc.FILTRI_GRUPPI) else "tutti"
    q = request.GET.get("q", "").strip()[:100]
    elenco, _c, _t = svc.gruppi(codice, q)
    righe = svc.righe_membri(elenco)
    formato = _formato(request) or "xlsx"
    return _esporta(request, formato, nome="membri-gruppi-m365", titolo="Membri dei gruppi Microsoft 365", azione="soc_gruppi_membri_export",
                    filtri={"filtro": dict(svc.FILTRI_GRUPPI)[codice], "cerca": q},
                    intestazioni=svc.INTESTAZIONI_MEMBRI, righe=righe)


def persona_gruppo(request, pk):
    if not can_view_security_center(request.user):
        return _denied(request)
    g = get_object_or_404(GruppoM365, pk=pk)
    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        if not can_manage:
            messages.error(request, "Serve il permesso di configurazione del Security Center.")
        else:
            g.nota = (request.POST.get("nota") or "").strip()[:4000]
            g.save()
            _audit(request, "soc_gruppo_nota", {"gruppo": g.nome}, oggetto=g)
            messages.success(request, "Nota salvata.")
        return redirect("security:persona_gruppo", pk=g.pk)
    membri = list(g.membri.select_related("utente").order_by("nome"))
    formato = _formato(request)
    if formato:
        return _esporta(request, formato, nome=f"gruppo-{(g.email or g.nome or str(g.pk)).split('@')[0]}"[:60], titolo=f"Membri di {g.nome}",
                        azione="soc_gruppo_export", filtri={"gruppo": g.nome},
                        intestazioni=["Membro", "Email", "Tipo", "Esterno", "Account abilitato", "Visto dal"],
                        righe=([m.nome, m.email, m.tipo_membro, esporta_csv.si_no(m.esterno),
                                esporta_csv.si_no(m.utente.abilitato) if m.utente else "", esporta_csv.data(m.visto_dal)] for m in membri))
    # Gruppi che contengono questo gruppo (annidamento).
    dentro = list(GruppoM365.objects.filter(membri__membro_id=g.entra_id, membri__tipo_membro="group").distinct())
    utenti_ids = {p.get("id") for p in g.proprietari or []}
    proprietari = {u.entra_id: u for u in UtenteM365.objects.filter(entra_id__in=list(utenti_ids)[:500])}
    return render(request, "security/persone/gruppo.html", {
        "g": g, "membri": membri, "dentro": dentro, "can_manage": can_manage,
        "proprietari": [{"p": p, "u": proprietari.get(p.get("id"))} for p in g.proprietari or []],
        "modifiche": list(g.modifiche.all()[:100]),
        "cessati": [m for m in membri if m.utente and svc.cessato_attivo(m.utente)],
        "disabilitati": sum(1 for m in membri if m.utente and not m.utente.abilitato),
    })


def persone_modifiche(request):
    """Chi è entrato e uscito dai gruppi, letto confrontando le letture giornaliere."""
    if not can_view_security_center(request.user):
        return _denied(request)
    giorni = int(request.GET.get("giorni")) if request.GET.get("giorni", "").isdigit() and int(request.GET["giorni"]) in MODIFICHE_GIORNI else 30
    azione = request.GET.get("azione", "")
    azione = azione if azione in dict(ModificaGruppoM365.AZIONI) else ""
    q = request.GET.get("q", "").strip()[:100]
    qs = ModificaGruppoM365.objects.filter(quando__gte=timezone.now() - timedelta(days=giorni)).select_related("gruppo")
    if azione:
        qs = qs.filter(azione=azione)
    if q:
        from django.db.models import Q

        qs = qs.filter(Q(nome__icontains=q) | Q(email__icontains=q) | Q(gruppo__nome__icontains=q) | Q(gruppo__email__icontains=q))
    formato = _formato(request)
    if formato:
        return _esporta(request, formato, nome="modifiche-gruppi-m365", titolo="Modifiche ai gruppi Microsoft 365", azione="soc_gruppi_modifiche_export",
                        filtri={"giorni": giorni, "azione": dict(ModificaGruppoM365.AZIONI).get(azione, ""), "cerca": q},
                        intestazioni=["Quando", "Gruppo", "Indirizzo del gruppo", "Membro", "Email", "Cosa"],
                        righe=([esporta_csv.data_ora(m.quando), m.gruppo.nome, m.gruppo.email, m.nome, m.email, m.get_azione_display()] for m in qs))
    totale = qs.count()
    limite = 500
    utenti = dict(UtenteM365.objects.values_list("entra_id", "pk"))
    righe = [{"m": m, "utente_pk": utenti.get(m.membro_id)} for m in qs[:limite]]
    ctx = {"righe": righe, "totale": totale, "limite": limite, "giorni": giorni, "giorni_scelte": MODIFICHE_GIORNI,
           "azione": azione, "q": q, "azioni": ModificaGruppoM365.AZIONI}
    ctx.update(_ultima(request))
    return render(request, "security/persone/modifiche.html", ctx)


def persona_anteprima(request, pk):
    """Pannello laterale dall'elenco: i dati principali senza lasciare la pagina."""
    if not can_view_security_center(request.user):
        return _denied(request)
    u = get_object_or_404(UtenteM365, pk=pk)
    pcs = svc.pc_per_upn().get((u.upn or "").lower(), [])
    g = svc.gruppi_utente(u)
    return render(request, "security/persone/_anteprima.html", {"u": u, "pc": pcs, "gruppi": g, "problemi": svc.problemi(u, pcs)})


# --- MOD.177 «E-mail gruppi e liste distribuzione» ---------------------------------------------

def persone_mod177(request):
    """Scelta di gruppi, caselle e alias del MOD.177, cartella SharePoint, revisione e storico delle pubblicazioni."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .models import PubblicazioneMod177
    from .services import mod177

    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        if not can_manage:
            messages.error(request, "Serve il permesso di configurazione del Security Center.")
            return redirect("security:persone_mod177")
        azione = request.POST.get("azione", "")
        if azione == "scelte":
            n = mod177.salva_scelte(request.POST)
            _audit(request, "soc_mod177_scelte", {"cambiati": n})
            if "man_indirizzo" in request.POST:
                quante, errori = mod177.salva_manuali(request.POST, request.user)
                _audit(request, "soc_mod177_voci_a_mano", {"voci": quante, "scartate": errori})
                for e in errori:
                    messages.warning(request, f"Voce a mano non salvata: {e}.")
            messages.success(request, f"Scelta salvata ({n} voc{'e' if n == 1 else 'i'} cambiat{'a' if n == 1 else 'e'}). "
                                      "Il file si aggiorna alla prossima lettura o con «Pubblica ora».")
        elif azione == "destinazione":
            from core import sharepoint_upload as sp

            try:
                dest = sp.risolvi_destinazione(request.POST.get("link", ""))
            except sp.SharePointUploadError as exc:
                messages.error(request, f"Cartella non impostata: {exc}")
            else:
                mod177.salva_impostazione(mod177.K_DRIVE, dest["drive_id"], request.user)
                mod177.salva_impostazione(mod177.K_CARTELLA, dest["cartella"], request.user)
                mod177.salva_impostazione(mod177.K_CARTELLA_URL, dest["web_url"], request.user)
                _audit(request, "soc_mod177_cartella", {"cartella": dest["cartella"] or "(radice della raccolta)", "url": dest["web_url"]})
                messages.success(request, f"Cartella impostata: {dest['cartella'] or 'radice della raccolta'}.")
        elif azione == "impostazioni":
            imp = mod177.impostazioni()
            try:
                rev = max(0, min(999, int(request.POST.get("rev", imp["rev"]))))
            except (TypeError, ValueError):
                rev = imp["rev"]
            nome_modello = (request.POST.get("nome_file") or "").strip()[:200] or mod177.NOME_FILE_DEFAULT
            azienda = (request.POST.get("azienda") or "").strip()[:120] or mod177.AZIENDA_DEFAULT
            attivo = request.POST.get("attivo") == "1"
            mod177.salva_impostazione(mod177.K_ATTIVO, attivo, request.user)
            mod177.salva_impostazione(mod177.K_NOME_FILE, nome_modello, request.user)
            mod177.salva_impostazione(mod177.K_AZIENDA, azienda, request.user)
            if rev != imp["rev"]:
                mod177.salva_impostazione(mod177.K_REV, rev, request.user)
                mod177.salva_impostazione(mod177.K_DATA_REV, timezone.localdate().strftime("%d/%m/%Y"), request.user)
            _audit(request, "soc_mod177_impostazioni", {"attivo": attivo, "rev": rev, "nome_file": nome_modello, "azienda": azienda})
            messages.success(request, "Impostazioni del MOD.177 salvate.")
        elif azione == "pubblica":
            esito = mod177.aggiorna_se_cambiato(forza=request.POST.get("forza") == "1", manuale=True,
                                                utente=request.user.get_username())
            _audit(request, "soc_mod177_pubblica", {k: v for k, v in esito.items() if k != "web_url"})
            if esito.get("errore"):
                messages.error(request, f"MOD.177 non pubblicato: {esito['errore']}")
            elif esito.get("invariato"):
                messages.info(request, "Nessuna modifica dall'ultima pubblicazione: file lasciato com'era. "
                                       "Usa «Ripubblica comunque» per sovrascriverlo lo stesso.")
            else:
                messages.success(request, f"MOD.177 pubblicato su SharePoint ({esito.get('indirizzi', 0)} indirizzi).")
        return redirect("security:persone_mod177")

    imp = mod177.impostazioni()
    ctx = {
        "imp": imp, "nome_file": mod177.nome_file(imp), "can_manage": can_manage,
        "storico": list(PubblicazioneMod177.objects.all()[:20]), "ultima": mod177.ultima_pubblicazione(),
        "tipi_gruppo": {"distribuzione": "Lista di distribuzione", "m365": "Gruppo Microsoft 365"},
    }
    tutte = request.GET.get("caselle") == "tutte"
    ctx.update(mod177.candidati(tutte_le_caselle=tutte))
    manuali = mod177.voci_manuali()
    ctx.update({"tutte_le_caselle": tutte, "manuali": manuali + [{"indirizzo": "", "tipo": "lista", "testo": ""}] * 3,
                "tipi_manuali": mod177.TIPI_MANUALI, "n_manuali": len(manuali)})
    ctx["n_scelti"] = sum(1 for g in ctx["gruppi"] if g.nel_mod177) + sum(1 for u in ctx["caselle"] if u.nel_mod177)
    ctx["n_alias_scelti"] = sum(1 for a in ctx["alias"] if a["scelto"])
    ctx.update(_ultima(request))
    return render(request, "security/persone/mod177.html", ctx)


def persone_mod177_pdf(request):
    """Anteprima del MOD.177 con la scelta attuale (non pubblica niente)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import mod177

    imp = mod177.impostazioni()
    contenuto = mod177.dati()
    pdf = mod177.genera_pdf(contenuto, imp)
    _audit(request, "soc_mod177_anteprima", {"indirizzi": len(contenuto["voci"])})
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="anteprima-{mod177.nome_file(imp)}"'
    return resp
