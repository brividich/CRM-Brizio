"""API dell'inserimento anomalie a blocchi («controllo OP»).

Flusso della pagina «Nuova segnalazione»:
1. ``apri``: l'operatore sceglie OP, fase e modalità mail → nasce il controllo;
2. ``blocco``: per ogni gruppo di seriali salva le anomalie (una riga legacy
   ciascuna, stesso percorso di ``api_salva``); il blocco si «congela» e si
   può riaprire finché il capocommessa non ha deciso;
3. ``termina``: chiude il controllo e manda subito le mail ancora in coda.
"""
from __future__ import annotations

import json
import logging

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.audit import log_action

from . import controllo_service as cs
from . import fasi
from .quality_models import AnomaliaBlocco, AnomaliaControllo, AnomaliaSegnalazioneMeta
from .seriali import comprimi_seriali, espandi_voce, etichetta_blocco, normalizza_voci

logger = logging.getLogger(__name__)

MAX_ANOMALIE_PER_BLOCCO = 50


def _err(msg: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"success": False, "error": msg}, status=status)


def _body(request) -> dict:
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _txt(value, max_len: int) -> str:
    return str(value or "").strip()[:max_len]


def _mail_mode(value) -> str:
    """Dal 16/10/2026 la mail parte solo a fine controllo, qualunque cosa chieda la pagina."""
    return AnomaliaControllo.MailMode.FINE


def _get_controllo(request, pk: int, *, lettura: bool = False):
    """Il controllo lo modificano chi l'ha aperto e chi ci partecipa (o un superuser).

    In lettura (``lettura=True``) lo vede anche chi può aprire segnalazioni sull'OP, che
    poi si unisce con «Partecipa» (``api_controllo_prendi``): controllo condiviso.
    """
    controllo = AnomaliaControllo.objects.select_related("operatore").filter(pk=pk).first()
    if controllo is None:
        return None, _err("Controllo non trovato", 404)
    if request.user.is_superuser or cs.e_partecipante(controllo, request.user):
        return controllo, None
    if lettura and cs.colleghi_del_gruppo(request.user, controllo):
        return controllo, None
    if lettura:
        # Chi può aprire segnalazioni sull'OP vede (e può prendere in carico) i controlli
        # non terminati di altri sullo stesso OP: evita controlli doppi.
        from .views import _can_create_anomalie_for_op

        # Anche quelli terminati con anomalie ancora aperte: si riaprono per aggiungere
        # i seriali rimasti (turno successivo).
        if (controllo.terminato_at is None or cs.riapribile(controllo)) and _can_create_anomalie_for_op(
            request, controllo.op_id
        ):
            return controllo, None
    chi = controllo.operatore_display or "un altro operatore"
    return None, _err(f"Il controllo è di {chi}: per scriverci premi «Partecipa».", 403)


def _op_esiste(op_id: str) -> bool:
    from .views import _fetch_all_dict, _has_table

    if not op_id or not _has_table("ordini_produzione"):
        return False
    return bool(_fetch_all_dict("SELECT COUNT(*) AS n FROM ordini_produzione WHERE title = %s", [op_id])[0]["n"])


def _op_ancora_da_creare(op_id: str) -> bool:
    try:
        return not _op_esiste(op_id)
    except Exception:
        return False


def _apri_su_op_nuovo(request, dati) -> tuple[str, dict, JsonResponse | None]:
    """Controllo su un OP nuovo non ancora creato: ``(titolo, dati puliti, errore)``.
    Stesse regole di «+ Nuovo OP»; l'OP vero nasce al primo «Salva blocco»."""
    from .views import _can_create_anomalie_for_op, _op_role_codes_da_persone, titolo_nuovo_op

    if not isinstance(dati, dict):
        return "", {}, _err("Dati del nuovo OP non validi")
    campi = ("causale_doc", "anno", "numero", "fase", "pn", "capocommessa", "car", "note", "collaudo_benestare")
    pulito = {k: dati.get(k) for k in campi if k in dati}
    for k, label in (("pn", "P/N"), ("anno", "anno"), ("numero", "numero"), ("capocommessa", "Capocommessa"),
                     ("car", "CAR")):
        if not str(pulito.get(k) or "").strip():
            return "", {}, _err(f"{label} obbligatorio")
    titolo = titolo_nuovo_op(pulito)
    if _op_esiste(titolo):
        return "", {}, _err(f"L'OP {titolo} esiste già: sceglilo dall'elenco.", 409)
    puo = _can_create_anomalie_for_op(request, titolo) or bool(
        _op_role_codes_da_persone(request, pulito.get("capocommessa"), pulito.get("car")))
    if not puo:
        return "", {}, _err("Permesso negato: non autorizzato ad aprire segnalazioni su questo OP", 403)
    return titolo, pulito, None


def crea_op_del_controllo(request, controllo) -> tuple[dict | None, str]:
    """Primo «Salva blocco» su un OP nuovo: crea l'OP (o aggancia quello con lo stesso
    titolo, se nel frattempo l'ha creato qualcun altro) e svuota ``op_nuovo``."""
    from .views import _fetch_all_dict, crea_op_da_dati

    if not controllo.op_nuovo:
        return None, ""
    if _op_esiste(controllo.op_id):
        rows = _fetch_all_dict(
            "SELECT sharepoint_item_id, title, part_number, capocomessa, incaricato, stato "
            "FROM ordini_produzione WHERE title = %s", [controllo.op_id])
        r = rows[0] if rows else {}
        op = {"item_id": str(r.get("sharepoint_item_id") or ""), "id": r.get("title") or controllo.op_id,
              "pn": r.get("part_number") or "—", "capo": r.get("capocomessa") or "—",
              "car": r.get("incaricato") or "—", "stato": r.get("stato") or "Aperto"}
    else:
        esito = crea_op_da_dati(request, controllo.op_nuovo)
        if not esito["success"] or not esito.get("op"):
            return None, esito.get("error") or "Creazione OP non riuscita"
        op = esito["op"]
    controllo.op_id = str(op.get("id") or controllo.op_id)[:100]
    controllo.op_item_id = str(op.get("item_id") or "")[:100]
    controllo.op_nuovo = {}
    controllo.save(update_fields=["op_id", "op_item_id", "op_nuovo", "updated_at"])
    log_action(request, "anomalie_controllo_op_creato", "anomalie",
               {"controllo_id": controllo.pk, "op_id": controllo.op_id})
    return op, ""


def _chiave_fase(testo) -> str:
    return " ".join(str(testo or "").split()).casefold()


def fasi_suggerite(op_id: str) -> list[str]:
    """Fasi proposte in «Fase del controllo»: prima quelle già usate sull'OP, poi
    l'elenco di Configurazione («Fasi del controllo»), poi le più usate negli ultimi
    controlli. Doppioni tolti senza badare a maiuscole e spazi (vince la grafia più recente)."""
    from collections import Counter

    from .views import _load_anomalie_lists

    sull_op = list(AnomaliaControllo.objects.filter(op_id__iexact=op_id)
                   .order_by("-id").values_list("fase", flat=True)[:30])
    try:
        configurate = list(_load_anomalie_lists().get("fasi_controllo") or [])
    except Exception:
        logger.exception("[anomalie] fasi_controllo non leggibili")
        configurate = []
    recenti = AnomaliaControllo.objects.order_by("-id").values_list("fase", flat=True)[:300]
    conta, grafia = Counter(), {}
    for f in recenti:
        k = _chiave_fase(f)
        if k:
            conta[k] += 1
            grafia.setdefault(k, " ".join(str(f).split()))
    piu_usate = [grafia[k] for k, n in conta.most_common(15) if n >= 2]
    fasi, viste = [], set()
    for f in [*sull_op, *configurate, *piu_usate]:
        k = _chiave_fase(f)
        if k and k not in viste:
            viste.add(k)
            fasi.append(" ".join(str(f).split()))
    return fasi[:40]


@login_required
@require_GET
def api_controlli(request):
    """Controlli ancora aperti dell'utente sull'OP (per riprenderli) e fasi già usate."""
    from .views import _can_create_anomalie_for_op

    op_id = _txt(request.GET.get("op_id"), 100)
    if not op_id:
        return _err("op_id obbligatorio")
    if not _can_create_anomalie_for_op(request, op_id) and not _op_ancora_da_creare(op_id):
        return _err("Permesso negato: non autorizzato ad aprire segnalazioni su questo OP", 403)
    # Nessun limite di giorni: un controllo a metà si riprende anche settimane dopo.
    aperti = list(AnomaliaControllo.objects.filter(
        op_id__iexact=op_id, terminato_at__isnull=True,
    ).select_related("operatore").order_by("-id")[:10])
    # Aperti da me o a cui partecipo: «Riprendi». Degli altri: «Partecipa» (stesso
    # controllo, insieme) invece di aprirne uno doppio.
    propri = [c for c in aperti if cs.e_partecipante(c, request.user)][:5]
    colleghi = [c for c in aperti if c not in propri][:5]
    # Terminati con anomalie ancora aperte (di chiunque, anche propri): si riaprono per
    # aggiungere i seriali rimasti invece di aprire una segnalazione nuova.
    terminati = list(AnomaliaControllo.objects.filter(
        op_id__iexact=op_id, terminato_at__isnull=False,
    ).order_by("-id")[:30])
    aperte = cs.anomalie_aperte_per_controllo(terminati)
    riaprire = [c for c in terminati if aperte.get(c.pk)][:5]
    # Fasi già finite (tutte le anomalie chiuse): solo da vedere, non si riaprono.
    con_blocchi = set(AnomaliaBlocco.objects.filter(controllo__in=terminati).values_list("controllo_id", flat=True))
    finite = [c for c in terminati if c not in riaprire and c.pk in con_blocchi][:10]
    proposte = fasi_suggerite(op_id)
    controlli = []
    for c in propri + colleghi + riaprire:
        dati = cs.serializza_per(c, request.user, con_allegati=False)
        dati["mio"] = cs.e_partecipante(c, request.user)
        dati["anomalie_aperte"] = aperte.get(c.pk, 0)
        controlli.append(dati)
    return JsonResponse({"success": True, "controlli": controlli, "fasi": proposte, "finite": [
        {"id": c.pk, "fase": c.fase, "operatore": c.operatore_display, "car": c.car_nome,
         "created_at": c.created_at.isoformat() if c.created_at else ""} for c in finite]})


@login_required
@require_GET
def api_controlli_sospesi(request):
    """«Controlli da riprendere» su tutti gli OP, in «Nuova segnalazione» prima di
    scegliere l'OP: aperti (anche già salvati) e terminati da meno di 7 giorni con
    anomalie aperte, di chiunque, sugli OP dove la persona può aprire segnalazioni."""
    return JsonResponse({"success": True, "controlli": cs.controlli_da_riprendere(request)})


@login_required
@require_POST
def api_controllo_prendi(request, pk: int):
    """«Partecipa»: la persona si unisce al controllo senza toglierlo a chi c'è già
    (ognuno scrive il suo blocco). «Riapri»: un controllo terminato con anomalie ancora
    aperte torna in corso e chi lo riapre partecipa. Tracciato nel controllo e nell'audit."""
    from .views import _current_user_identity

    controllo, error = _get_controllo(request, pk, lettura=True)
    if error:
        return error
    riapre = controllo.terminato_at is not None
    if riapre and not cs.riapribile(controllo):
        return _err("Il controllo è terminato e tutte le sue anomalie sono chiuse: apri un controllo nuovo", 409)
    if not riapre and cs.e_partecipante(controllo, request.user):
        cs.segna_visto(controllo, request.user)
        return JsonResponse({"success": True, "controllo": cs.serializza_per(controllo, request.user)})
    identity = _current_user_identity(request)
    nome = _txt(identity.get("name") or request.user.get_full_name() or request.user.username, 200)
    passaggio = cs.partecipa(controllo, request.user, nome)
    cs.segna_visto(controllo, request.user)
    log_action(request, "anomalie_controllo_riaperto" if riapre else "anomalie_controllo_partecipa", "anomalie", {
        "controllo_id": controllo.pk, "op_id": controllo.op_id, "aperto_da": controllo.operatore_display,
        "partecipa": nome, "at": passaggio["at"],
    })
    return JsonResponse({
        "success": True,
        "controllo": cs.serializza_per(controllo, request.user),
        "destinatari": cs.destinatari_display(controllo.op_id, controllo.destinatari_extra, cs.car_di(controllo)),
    })


@login_required
@require_GET
def api_controllo_dettaglio(request, pk: int):
    """Dettaglio del controllo; la pagina lo rilegge ogni pochi secondi (``?vivo=1``) per
    mostrare i blocchi salvati dagli altri partecipanti e chi sta scrivendo."""
    controllo, error = _get_controllo(request, pk, lettura=True)
    if error:
        return error
    partecipo = cs.e_partecipante(controllo, request.user)
    if partecipo:
        cs.segna_visto(controllo, request.user)
    return JsonResponse({
        "success": True,
        "mio": partecipo or request.user.is_superuser,
        "controllo": cs.serializza_per(controllo, request.user),
        "destinatari": cs.destinatari_display(controllo.op_id, controllo.destinatari_extra, cs.car_di(controllo)),
    })


@login_required
@require_GET
def api_destinatari_op(request):
    """Chi riceverà la mail del controllo su un OP: serve alla pagina prima ancora
    che il controllo esista, per mostrare i destinatari già in fase di avvio."""
    from .views import _can_create_anomalie_for_op

    op_id = _txt(request.GET.get("op_id"), 100)
    if not op_id:
        return _err("op_id obbligatorio")
    if not _can_create_anomalie_for_op(request, op_id):
        return _err("Permesso negato: non autorizzato ad aprire segnalazioni su questo OP", 403)
    car_id, car_nome, errore = fasi.risolvi_car(_txt(request.GET.get("car"), 200), op_id)
    if errore:
        return _err(errore)
    return JsonResponse({"success": True, "destinatari": cs.destinatari_display(
        op_id, car={"id": car_id, "nome": car_nome} if car_id else None)})


@login_required
@require_GET
def api_persone(request):
    """Ricerca persone (anagrafica con email di notifica) da aggiungere in copia;
    con ``ruolo=capocommessa`` l'elenco dei capicommessa configurati."""
    if request.GET.get("ruolo") == "capocommessa":
        return JsonResponse({"success": True, "results": cs.capi_commessa_persone()})
    return JsonResponse({"success": True, "results": cs.cerca_persone(request.GET.get("q"))})


@login_required
@require_POST
def api_controllo_apri(request):
    from .views import _can_create_anomalie_for_op, _current_user_identity

    data = _body(request)
    op_id = _txt(data.get("op_id"), 100)
    fase = _txt(data.get("fase"), 100)
    op_nuovo = {}
    if data.get("op_nuovo"):
        if not fase:
            return _err("Indica la fase del controllo")
        op_id, op_nuovo, errore = _apri_su_op_nuovo(request, data.get("op_nuovo"))
        if errore:
            return errore
    if not op_id:
        return _err("op_id obbligatorio")
    if not fase:
        return _err("Indica la fase del controllo")
    if not op_nuovo and not _can_create_anomalie_for_op(request, op_id):
        return _err("Permesso negato: non autorizzato ad aprire segnalazioni su questo OP", 403)
    extra, rifiutati = cs.normalizza_destinatari_extra(data.get("destinatari_extra"))
    if rifiutati:
        return _err("Indirizzi non collegati a nessuna persona in anagrafica: " + ", ".join(rifiutati))
    car_id, car_nome, errore_car = fasi.risolvi_car(
        _txt(data.get("car"), 200), op_id, car_op=str(op_nuovo.get("car") or "") if op_nuovo else None)
    if errore_car:
        return _err(errore_car)
    identity = _current_user_identity(request)
    controllo = AnomaliaControllo.objects.create(
        op_id=op_id,
        op_item_id="" if op_nuovo else _txt(data.get("op_item_id"), 100),
        op_nuovo=op_nuovo,
        fase=fase,
        car_legacy_id=car_id,
        car_nome=car_nome,
        mail_mode=_mail_mode(data.get("mail_mode")),
        destinatari_extra=extra,
        operatore=request.user,
        operatore_display=_txt(identity.get("name") or request.user.get_full_name() or request.user.username, 200),
    )
    log_action(request, "anomalie_controllo_aperto", "anomalie", {
        "controllo_id": controllo.pk, "op_id": op_id, "fase": fase, "mail_mode": controllo.mail_mode, "car": car_nome,
        "destinatari_extra": [d["email"] for d in extra],
    })
    cs.segna_visto(controllo, request.user)
    return JsonResponse({"success": True, "controllo": cs.serializza_per(controllo, request.user)})


@login_required
@require_POST
def api_controllo_impostazioni(request, pk: int):
    """Cambio fase, modalità mail o destinatari aggiuntivi: vale per le mail da qui in avanti."""
    controllo, error = _get_controllo(request, pk)
    if error:
        return error
    if controllo.terminato_at:
        return _err("Il controllo è già terminato", 409)
    data = _body(request)
    fields = ["updated_at"]
    if "fase" in data:
        fase = _txt(data.get("fase"), 100)
        if not fase:
            return _err("Indica la fase del controllo")
        controllo.fase = fase
        fields.append("fase")
    if "car" in data:
        car_id, car_nome, errore_car = fasi.risolvi_car(
            _txt(data.get("car"), 200), controllo.op_id,
            car_op=str((controllo.op_nuovo or {}).get("car") or "") if controllo.op_nuovo else None)
        if errore_car:
            return _err(errore_car)
        if car_id != controllo.car_legacy_id:
            log_action(request, "anomalie_controllo_car", "anomalie", {
                "controllo_id": controllo.pk, "op_id": controllo.op_id, "fase": controllo.fase,
                "da": controllo.car_nome or "CAR dell'OP", "a": car_nome or "CAR dell'OP",
            })
        controllo.car_legacy_id, controllo.car_nome = car_id, car_nome
        fields += ["car_legacy_id", "car_nome"]
    if "mail_mode" in data:
        controllo.mail_mode = _mail_mode(data.get("mail_mode"))
        fields.append("mail_mode")
    if "destinatari_extra" in data:
        extra, rifiutati = cs.normalizza_destinatari_extra(data.get("destinatari_extra"))
        if rifiutati:
            return _err("Indirizzi non collegati a nessuna persona in anagrafica: " + ", ".join(rifiutati))
        controllo.destinatari_extra = extra
        fields.append("destinatari_extra")
        log_action(request, "anomalie_controllo_destinatari", "anomalie", {
            "controllo_id": controllo.pk, "op_id": controllo.op_id,
            "destinatari_extra": [d["email"] for d in extra],
        })
    controllo.save(update_fields=fields)
    return JsonResponse({"success": True, "controllo": cs.serializza_controllo(controllo, con_allegati=False),
                         "destinatari": None if controllo.op_nuovo else cs.destinatari_display(
                             controllo.op_id, controllo.destinatari_extra, cs.car_di(controllo))})


@login_required
@require_POST
def api_controllo_blocco(request, pk: int):
    """Salva (nuovo o riaperto) un blocco di seriali con le sue anomalie."""
    from .views import _salva_riga_anomalia

    controllo, error = _get_controllo(request, pk)
    if error:
        return error
    if controllo.terminato_at:
        return _err("Il controllo è già terminato", 409)
    data = _body(request)

    voci = normalizza_voci(data.get("seriali") if isinstance(data.get("seriali"), list) else [])
    if not voci:
        return _err("Inserisci almeno un seriale")
    label = etichetta_blocco(voci)
    stati = [s for s in (_txt(v, 60) for v in (data.get("stato_superficie") or [])) if s][:10]
    # «Dove sono i pezzi?»: vale per tutto il blocco (stessi pezzi), finisce nella scheda di ogni anomalia.
    dove_pezzi = _txt(data.get("dove_pezzi"), 200) if "dove_pezzi" in data else None
    anomalie_in = data.get("anomalie") if isinstance(data.get("anomalie"), list) else []
    anomalie = []
    for item in anomalie_in[:MAX_ANOMALIE_PER_BLOCCO]:
        if not isinstance(item, dict):
            continue
        testo = _txt(item.get("testo"), 4000)
        local_id = item.get("local_id")
        local_id = int(local_id) if str(local_id or "").isdigit() else None
        if testo or local_id:
            # Flag «su tutti i seriali del blocco» (default sì); se spento, i S/N scelti.
            tutti = item.get("tutti", True) is not False
            scelti = item.get("seriali") if isinstance(item.get("seriali"), list) else []
            clonata_da = item.get("clonata_da")
            anomalie.append({"local_id": local_id, "testo": testo, "tutti": tutti, "seriali": scelti,
                             "dettaglio": item.get("dettaglio"), "tipo_difetto_id": item.get("tipo_difetto_id"),
                             # Copiata da Gestione anomalie («Clona»): per il registro attività.
                             "clonata_da": int(clonata_da) if str(clonata_da or "").isdigit() and not local_id else None})
    if not any(a["testo"] for a in anomalie):
        return _err("Descrivi almeno un'anomalia")
    if any(not a["testo"] for a in anomalie):
        return _err("Ogni anomalia deve avere una descrizione")

    # Seriali di ciascuna anomalia: tutti quelli del blocco oppure solo una parte.
    chiavi_blocco: dict[str, str] = {}
    for voce in voci:
        for t in espandi_voce(voce):
            chiavi_blocco.setdefault(t.lower(), t)
    token_blocco = list(chiavi_blocco.values())
    for n, a in enumerate(anomalie, start=1):
        a["sn"] = label
        a["copertura"] = None
        if a["tutti"]:
            continue
        scelti_lower = {t.lower() for v in normalizza_voci(a["seriali"]) for t in espandi_voce(v)}
        subset = [t for t in token_blocco if t.lower() in scelti_lower]
        if not subset:
            return _err(f"Anomalia {n}: scegli su quali seriali è presente (o riattiva «Su tutti i seriali del blocco»)")
        if len(subset) < len(chiavi_blocco):
            a["sn"] = etichetta_blocco(comprimi_seriali(subset))
            a["copertura"] = subset

    blocco = None
    esistenti: dict[int, dict] = {}
    gestite: set[int] = set()
    if data.get("blocco_id"):
        blocco = AnomaliaBlocco.objects.filter(pk=data.get("blocco_id"), controllo=controllo).first()
        if blocco is None:
            return _err("Blocco non trovato", 404)
        ids_blocco = list(
            AnomaliaSegnalazioneMeta.objects.filter(blocco=blocco).values_list("anomalia_id", flat=True)
        )
        esistenti = cs.carica_righe(ids_blocco)
        gestite = {i for i, row in esistenti.items() if cs.riga_gestita(row)}
        stati_prima = blocco.stato_superficie if isinstance(blocco.stato_superficie, list) else []
        if gestite and (label != blocco.seriale_label or stati != stati_prima):
            return _err(
                "Il capocommessa ha già deciso su almeno un'anomalia del blocco: seriali e stato superficie non si possono più cambiare.",
                409,
            )
        for a in anomalie:
            if a["local_id"] and a["local_id"] not in esistenti:
                return _err("Anomalia non appartenente al blocco", 400)
            if a["local_id"] in gestite:
                _stati, testo_prima = cs.separa_descrizione(esistenti[a["local_id"]].get("descrizione"))
                if a["testo"] != testo_prima:
                    return _err(f"L'anomalia #{a['local_id']} è già stata gestita dal capocommessa e non si può modificare.", 409)
    elif any(a["local_id"] for a in anomalie):
        return _err("Anomalia non appartenente al blocco", 400)

    # Stato superficie obbligatorio per blocco (se la configurazione ne prevede).
    # Un blocco già deciso dal capocommessa resta com'era: non si può più cambiare.
    bloccato = bool(blocco is not None and gestite)
    if not stati and not bloccato and cs.stati_superficie_configurati():
        return _err("Indica lo stato superficie del blocco", 400)

    # Stesso S/N in più blocchi: ammesso (es. due fasi o due stati superficie diversi)
    # ma solo dopo che l'operatore l'ha confermato esplicitamente.
    ripetuti = cs.seriali_ripetuti(controllo, voci, escludi_blocco_id=blocco.pk if blocco else None)
    if ripetuti and not data.get("conferma_seriali_ripetuti"):
        return JsonResponse({
            "success": False,
            "code": "seriali_ripetuti",
            "error": "Alcuni seriali sono già in un altro blocco di questo controllo.",
            "seriali_ripetuti": [{"seriale": t, "blocco": n} for t, n in ripetuti.items()],
        }, status=409)

    # Ogni S/N del blocco dovrebbe avere almeno un'anomalia: se no, avviso da confermare
    # (di solito è un seriale da togliere dal blocco o una selezione dimenticata).
    scoperti = cs.seriali_senza_anomalia(voci, [a["copertura"] for a in anomalie])
    if scoperti and not data.get("conferma_seriali_scoperti"):
        return JsonResponse({
            "success": False,
            "code": "seriali_scoperti",
            "error": "Alcuni seriali del blocco non hanno nessuna anomalia.",
            "seriali_scoperti": scoperti,
        }, status=409)

    op_creato = None
    if controllo.op_nuovo:
        op_creato, errore_op = crea_op_del_controllo(request, controllo)
        if errore_op:
            return _err(f"OP non creato: {errore_op}", 400)

    with transaction.atomic():
        if blocco is None:
            ultimo = controllo.blocchi.order_by("-ordine").values_list("ordine", flat=True).first()
            from .views import _current_user_identity

            identita = _current_user_identity(request)
            blocco = AnomaliaBlocco.objects.create(
                controllo=controllo,
                ordine=(ultimo or 0) + 1,
                fase=controllo.fase,
                seriali=voci,
                seriale_label=label,
                stato_superficie=stati,
                creato_da_display=_txt(identita.get("name") or request.user.get_full_name() or request.user.username, 200),
            )
        else:
            blocco.seriali = voci
            blocco.seriale_label = label
            blocco.stato_superficie = stati
            blocco.save(update_fields=["seriali", "seriale_label", "stato_superficie", "updated_at"])

    risultati = []
    da_notificare = []
    for ordine, a in enumerate(anomalie, start=1):
        descrizione = cs.componi_descrizione(a["testo"], stati)
        prima = esistenti.get(a["local_id"]) if a["local_id"] else None
        if prima is not None:
            if cs.riga_gestita(prima) or (
                str(prima.get("descrizione") or "").strip() == descrizione and str(prima.get("seriale") or "") == a["sn"]
            ):
                AnomaliaSegnalazioneMeta.objects.filter(anomalia_id=a["local_id"]).update(ordine_nel_blocco=ordine)
                if not cs.riga_gestita(prima):
                    salva_dettaglio(a["local_id"], a["dettaglio"], a["tipo_difetto_id"], a["testo"], dove_pezzi)
                risultati.append({"local_id": a["local_id"], "ok": True, "invariata": True})
                continue
        esito = _salva_riga_anomalia(request, {
            "item_id": f"local:{a['local_id']}" if a["local_id"] else "",
            "op_id": controllo.op_id,
            "op_item_id": controllo.op_item_id,
            "sn": a["sn"],
            "desc": descrizione,
            "note": "",
            "avanzamento": "In attesa",
            "pezzi_prec": False,
            "aprire_rdc": False,
            "segnalare": False,
            "chiudere": False,
            **({"clonata_da": a["clonata_da"]} if a.get("clonata_da") else {}),
        }, notifica_debounce=False, da_controllo=True)
        if not esito.get("success"):
            risultati.append({"local_id": a["local_id"], "ok": False, "error": esito.get("error", "")})
            continue
        local_id = esito.get("local_id")
        if not local_id:
            # La riga potrebbe essere stata scritta senza che il DB ne restituisse l'id:
            # meglio un errore leggibile che un 500 (e nessun collegamento a caso).
            risultati.append({"local_id": None, "ok": False, "error": "Il database non ha restituito il numero dell'anomalia salvata"})
            continue
        AnomaliaSegnalazioneMeta.objects.update_or_create(
            anomalia_id=local_id,
            defaults={
                "controllo": controllo,
                "blocco": blocco,
                "ordine_nel_blocco": ordine,
                "fase": blocco.fase,
            },
        )
        _sync_scheda(local_id)
        salva_dettaglio(local_id, a["dettaglio"], a["tipo_difetto_id"], a["testo"], dove_pezzi)
        da_notificare.append(local_id)
        risultati.append({"local_id": local_id, "ok": True, "creata": bool(esito.get("created"))})

    if da_notificare:
        cs.accoda_notifica(controllo, da_notificare)
    errori = [r["error"] for r in risultati if not r["ok"]]
    if not errori:
        # Si svuota il blocco in scrittura di chi ha salvato (gli altri tengono il loro).
        bozza_mia, _at = cs.bozza_di(controllo, request.user)
        if bozza_mia:
            cs.salva_bozza_di(controllo, request.user, {})
    log_action(request, "anomalie_controllo_blocco", "anomalie", {
        "controllo_id": controllo.pk, "blocco_id": blocco.pk, "op_id": controllo.op_id,
        "seriali": label, "anomalie": [r.get("local_id") for r in risultati], "errori": len(errori),
        "stato_superficie": stati, "seriali_ripetuti": sorted(ripetuti),
        "seriali_scoperti": scoperti,
    })
    controllo.refresh_from_db()
    return JsonResponse({
        "success": not errori,
        "error": "; ".join(errori),
        "blocco_id": blocco.pk,
        "risultati": risultati,
        "controllo": cs.serializza_per(controllo, request.user),
        "op_creato": op_creato,
    }, status=200 if not errori else 207)


@login_required
@require_POST
def api_controllo_bozza(request, pk: int):
    """Salvataggio automatico del blocco in scrittura (``{"bozza": {...}}``; vuoto = cancella)."""
    controllo, error = _get_controllo(request, pk)
    if error:
        return error
    if controllo.terminato_at:
        return _err("Il controllo è già terminato", 409)
    ok, bozza_at = cs.salva_bozza_di(controllo, request.user, _body(request).get("bozza"))
    if not ok:
        return _err("Bozza troppo grande", 413)
    return JsonResponse({"success": True, "bozza_at": bozza_at.isoformat() if bozza_at else ""})


@login_required
@require_POST
def api_report_cmm_leggi(request):
    """Screenshot di righe di un protocollo ZEISS, o il report completo in PDF (campo ``pdf``),
    -> misure proposte. Né l'immagine né il PDF si salvano."""
    from .report_cmm import MAX_PDF_BYTES, ErroreReport, leggi_pdf, leggi_screenshot
    from .views import _can_create_anomalie_for_op

    op_id = _txt(request.POST.get("op_id"), 100)
    if not op_id:
        return _err("op_id obbligatorio")
    if not _can_create_anomalie_for_op(request, op_id) and not _op_ancora_da_creare(op_id):
        return _err("Permesso negato: non autorizzato ad aprire segnalazioni su questo OP", 403)
    report_id = str(request.POST.get("report_cmm") or "")
    if report_id.isdigit():
        return _report_cmm_da_archivio(request, op_id, int(report_id))
    pdf = request.FILES.get("pdf")
    if pdf is not None:
        if (pdf.size or 0) > MAX_PDF_BYTES:
            return _err("Il PDF è troppo grande (massimo 25 MB).", 413)
        try:
            esito = leggi_pdf(pdf.read())
        except ErroreReport as exc:
            return _err(str(exc), 422)
        log_action(request, "anomalie_report_cmm_pdf_letto", "anomalie", {
            "op_id": op_id, "file": (pdf.name or "")[:120], "pagine": esito["pagine"], "metodo": esito["metodo"],
            "righe": len(esito["righe"]), "fuori": sum(1 for r in esito["righe"] if r["fuori"]),
        })
        return JsonResponse({"success": True, "file": (pdf.name or "")[:120], **esito})
    immagine = request.FILES.get("immagine")
    if immagine is None:
        return _err("Nessuna immagine ricevuta")
    if (immagine.size or 0) > 8 * 1024 * 1024:
        return _err("L'immagine è troppo grande: cattura solo le righe che servono.", 413)
    try:
        esito = leggi_screenshot(immagine.read())
    except ErroreReport as exc:
        return _err(str(exc), 422)
    log_action(request, "anomalie_report_cmm_letto", "anomalie", {
        "op_id": op_id, "righe": len(esito["righe"]), "fuori": sum(1 for r in esito["righe"] if r["fuori"]),
    })
    return JsonResponse({"success": True, **esito})


@login_required
@require_GET
def api_report_cmm_archivio(request):
    """Report CMM dell'OP già letti dalla share (Controllo dimensionale), per sceglierli senza caricare il PDF."""
    from core.acl_v2 import request_has_permission_code
    from produzione.acl_bootstrap import PERM_VIEW
    from produzione.models import ReportCMM

    op_id = _txt(request.GET.get("op_id"), 100)
    if not op_id:
        return _err("op_id obbligatorio")
    if not request_has_permission_code(request, PERM_VIEW):
        return JsonResponse({"success": True, "disponibile": False, "report": []})
    report = [
        {"id": r.pk, "seriale": r.seriale or r.file, "file": r.file, "data": r.data.strftime("%d/%m/%Y") if r.data else "",
         "programma": r.programma, "righe": r.righe, "fuori": r.fuori}
        for r in ReportCMM.objects.filter(op__iexact=op_id, righe__gt=0).order_by("-data", "-id")[:60]
    ]
    return JsonResponse({"success": True, "disponibile": True, "report": report})


def _report_cmm_da_archivio(request, op_id: str, report_id: int):
    """Report CMM già indicizzato da Controllo dimensionale: il PDF si rilegge dalla share."""
    from core.acl_v2 import request_has_permission_code
    from produzione.acl_bootstrap import PERM_VIEW
    from produzione.models import ReportCMM
    from produzione.report_cmm_indice import percorso_sicuro

    from .report_cmm import ErroreReport, leggi_pdf

    if not request_has_permission_code(request, PERM_VIEW):
        return _err("Permesso negato: serve «Controllo dimensionale - Elenco e scheda OP»", 403)
    report = ReportCMM.objects.filter(pk=report_id).first()
    percorso = percorso_sicuro(report.percorso) if report else ""
    if not percorso:
        return _err("Il report non è più nella cartella dei report CMM.", 404)
    try:
        with open(percorso, "rb") as fh:
            esito = leggi_pdf(fh.read(), ocr=False)
    except ErroreReport as exc:
        return _err(str(exc), 422)
    except OSError:
        return _err("Il PDF non si riesce a leggere dalla cartella dei report.", 422)
    from produzione.report_cmm_indice import chiave_quota, id_quota

    for riga in esito["righe"]:      # stesso lettore e stesso ordine dell'indice: la riga è la misura salvata
        try:
            riga["cmm"] = {"r": report.pk, "q": id_quota(chiave_quota(riga.get("caratteristica")) or "?", float(riga["nominale"]))}
        except (KeyError, TypeError, ValueError):
            pass
    esito["report_cmm"] = report.pk
    log_action(request, "anomalie_report_cmm_pdf_letto", "anomalie", {
        "op_id": op_id, "file": report.file[:120], "report_cmm": report.pk, "pagine": esito["pagine"],
        "metodo": esito["metodo"], "righe": len(esito["righe"]), "fuori": sum(1 for r in esito["righe"] if r["fuori"]),
    })
    return JsonResponse({"success": True, "file": report.file[:120], **esito})


def salva_dettaglio(local_id, dettaglio, tipo_difetto_id, testo, dove_pezzi=None) -> None:
    """Dati strutturati del controllore e «Dove sono i pezzi?» nella scheda qualità (mai bloccante)."""
    from .dettaglio_controllo import salva_su_scheda

    salva_su_scheda(int(local_id), dettaglio, tipo_difetto_id, testo, dove_pezzi=dove_pezzi)


def _sync_scheda(local_id: int) -> None:
    """Scheda qualità / NC dell'OP: stesso aggancio di ``api_salva``, mai bloccante."""
    try:
        from .qualita_service import sync_da_anomalia

        with transaction.atomic():
            scheda = sync_da_anomalia(local_id)
            if scheda and scheda.nc_id:
                AnomaliaSegnalazioneMeta.objects.filter(anomalia_id=local_id).update(nc_id=scheda.nc_id)
    except Exception:
        logger.warning("controllo: scheda qualita' non aggiornata id=%s", local_id, exc_info=True)


@login_required
@require_POST
def api_controllo_cambia_op(request, pk: int):
    """Cambia l'OP del controllo in corso (dati inseriti sull'OP sbagliato).

    Le anomalie già salvate passano all'OP scelto, purché nessuna abbia avanzamenti;
    quelle già comunicate al capocommessa vanno nel riepilogo modifiche del nuovo OP.
    """
    from .elimina_sposta import cambia_op_controllo
    from .views import _can_create_anomalie_for_op, _client_ip, _current_user_identity, _dove_pezzi_di, get_legacy_user

    controllo, error = _get_controllo(request, pk)
    if error:
        return error
    if controllo.terminato_at:
        return _err("Il controllo è già terminato: sposta le singole anomalie con «Taglia» da Gestione anomalie", 409)
    data = _body(request)
    op_dest = _txt(data.get("op_id"), 100)
    if not op_dest:
        return _err("Scegli l'OP")
    if op_dest.lower() == str(controllo.op_id or "").lower():
        return _err("Il controllo è già su questo OP")
    if not _op_esiste(op_dest):
        return _err(f"OP «{op_dest}» non trovato", 404)
    if not _can_create_anomalie_for_op(request, op_dest):
        return _err(f"Non puoi inserire anomalie sull'OP «{op_dest}»", 403)
    try:
        esito = cambia_op_controllo(controllo, op_dest=op_dest, op_dest_item_id=data.get("op_item_id"))
    except ValueError as exc:
        return _err(str(exc), 409)
    chi = _current_user_identity(request).get("name") or request.user.username
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    nota = f"Controllo spostato dall'OP {esito['op_da']} all'OP {op_dest}"
    try:
        from .mail_action_service import log_anomalia_portal_action, register_pending_update

        for local_id in esito["ids"]:
            log_anomalia_portal_action(
                anomalia_id=local_id, op_id=op_dest, action="spostata", user=request.user,
                legacy_user_id=int(legacy_user.id) if legacy_user else None, user_display=chi, note=nota,
                ip_address=_client_ip(request), user_agent=request.META.get("HTTP_USER_AGENT", ""),
            )
        for local_id in esito["gia_comunicate"]:
            row = esito["righe"].get(local_id) or {}
            register_pending_update(op_id=op_dest, op_nominativo=op_dest, modified_by=chi, update_row={
                "id": local_id, "seriale": str(row.get("seriale") or ""), "avanzamento": str(row.get("avanzamento") or ""),
                "descrizione": str(row.get("descrizione") or ""), "dove_pezzi": _dove_pezzi_di(local_id),
                "note": nota, "aprire_rdc": False, "segnalare": False, "chiudere": False,
                "modified_by": chi, "modified_by_legacy_id": int(legacy_user.id) if legacy_user else None,
            })
    except Exception:
        logger.warning("cambio OP controllo %s: cronologia/riepilogo non scritti", controllo.pk, exc_info=True)
    log_action(request, "anomalie_controllo_cambia_op", "anomalie", {
        "controllo_id": controllo.pk, "da": esito["op_da"], "a": op_dest, "anomalie": esito["ids"],
    })
    controllo.refresh_from_db()
    return JsonResponse({"success": True, "controllo": cs.serializza_per(controllo, request.user), "spostate": len(esito["ids"]),
                         "nota": nota})


@login_required
@require_POST
def api_controllo_termina(request, pk: int):
    from .views import _current_user_identity

    controllo, error = _get_controllo(request, pk)
    if error:
        return error
    if controllo.terminato_at is None:
        controllo.terminato_at = timezone.now()
        controllo.save(update_fields=["terminato_at", "updated_at"])
        # Lo termina chiunque partecipi: gli altri ricevono l'avviso (bozze non salvate restano).
        nome = _txt(_current_user_identity(request).get("name") or request.user.get_full_name() or request.user.username, 200)
        cs.avvisa_terminato(controllo, request.user, nome)
    esito = {"sent": False, "reason": "nessuna_anomalia"}
    if controllo.da_notificare:
        esito = cs.invia_mail_controllo(controllo)
    log_action(request, "anomalie_controllo_terminato", "anomalie", {
        "controllo_id": controllo.pk, "op_id": controllo.op_id, "mail": esito,
    })
    controllo.refresh_from_db()
    return JsonResponse({
        "success": True,
        "mail": esito,
        "controllo": cs.serializza_per(controllo, request.user, con_allegati=False),
    })


MAX_CLONA = 200


@login_required
@require_GET
def api_clona_dati(request):
    """Dati per clonare un OP: OP di origine e blocchi con le anomalie scelte.

    Le anomalie dello stesso blocco di seriali restano insieme (stessi S/N e stato
    superficie, ognuna con i suoi S/N se non vale per tutti); quelle nate fuori da
    un controllo diventano un blocco ciascuna. La fase proposta è la più usata.
    """
    from collections import Counter

    from .seriali import espandi_seriale_composito
    from .views import _can_view_anomalie_for_op, _fetch_all_dict, _list_attachments_for_local, _row_capocommessa

    op_id = _txt(request.GET.get("op_id"), 100)
    try:
        ids = [int(x) for x in str(request.GET.get("anomalie") or "").split(",") if x.strip()][:MAX_CLONA]
    except ValueError:
        return _err("Elenco anomalie non valido")
    if not op_id or not ids:
        return _err("OP e anomalie da copiare obbligatori")
    if not _can_view_anomalie_for_op(request, op_id):
        return _err("Permesso negato: non puoi consultare le anomalie di questo OP", 403)

    righe = {
        i: r for i, r in cs.carica_righe(ids).items()
        if str(r.get("ex_op_nominativo") or "").strip().lower() == op_id.lower()
    }
    metas = {
        m.anomalia_id: m
        for m in AnomaliaSegnalazioneMeta.objects.filter(anomalia_id__in=list(righe)).select_related("blocco")
    }
    # Dati strutturati del controllore (misure, difetto, documenti, riferimento): si copiano
    # con l'anomalia. «Dove sono i pezzi?» no: i pezzi del nuovo OP sono altri.
    from .quality_models import AnomaliaSchedaQualita

    schede = {s["anomalia_id"]: s for s in AnomaliaSchedaQualita.objects.filter(anomalia_id__in=list(righe)).values(
        "anomalia_id", "dettaglio_controllo", "tipo_difetto_id")}
    blocchi: list[dict] = []
    per_chiave: dict[str, dict] = {}
    fasi: Counter = Counter()
    for i in dict.fromkeys(ids):
        row = righe.get(i)
        if row is None:
            continue
        meta = metas.get(i)
        stati, testo = cs.separa_descrizione(row.get("descrizione"))
        if meta and meta.fase:
            fasi[meta.fase] += 1
        if meta and meta.blocco_id:
            chiave = f"b{meta.blocco_id}"
            info = cs.seriali_anomalia(row.get("seriale"), meta.blocco)
            voci = list(meta.blocco.seriali) if isinstance(meta.blocco.seriali, list) else []
            stati_blocco = list(meta.blocco.stato_superficie) if isinstance(meta.blocco.stato_superficie, list) else []
            copertura = {"tutti": info["tutti"], "seriali": [] if info["tutti"] else info["seriali"]}
        else:
            chiave = f"r{i}"
            voci = comprimi_seriali(espandi_seriale_composito(row.get("seriale")))
            stati_blocco = stati
            copertura = {"tutti": True, "seriali": []}
        blocco = per_chiave.get(chiave)
        if blocco is None:
            blocco = {"seriali": voci, "stato_superficie": stati_blocco, "anomalie": []}
            per_chiave[chiave] = blocco
            blocchi.append(blocco)
        blocco["anomalie"].append({
            "origine_id": i,
            "testo": testo,
            "dettaglio": (schede.get(i) or {}).get("dettaglio_controllo") or {},
            "tipo_difetto_id": (schede.get(i) or {}).get("tipo_difetto_id"),
            **copertura,
            "allegati": len(_list_attachments_for_local(i)),
        })

    op_info = {"id": op_id, "pn": "", "capo": "", "car": "", "stato": ""}
    try:
        rows = _fetch_all_dict("SELECT TOP 1 * FROM ordini_produzione WHERE title = %s", [op_id])
    except Exception:
        rows = []
    if rows:
        r = rows[0]
        op_info.update({
            "pn": str(r.get("part_number") or "").strip(),
            "capo": str(_row_capocommessa(r) or "").strip(),
            "car": str(r.get("incaricato") or "").strip(),
            "stato": str(r.get("stato") or "").strip(),
        })
    return JsonResponse({
        "success": True,
        "op": op_info,
        "fase": fasi.most_common(1)[0][0] if fasi else "",
        "fasi": list(fasi),
        "blocchi": blocchi,
    })
