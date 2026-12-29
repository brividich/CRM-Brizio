"""Operazioni di dominio della checklist chiusure — NOVICROM HUB.

Qui vivono **solo** le operazioni che scrivono su più righe o che cambiano lo
stato di un evento/voce/proposta. Le view restano responsabili di request,
form, messaggi, redirect e autorizzazioni: nessun service layer generico, solo
funzioni concrete con la transazione circoscritta a ciò che serve.

Due invarianti guidano il modulo:

1. **un evento chiuso è archiviato**: non riceve voci nuove, le sue voci non si
   confermano né si sconfermano più (la chiusura è il punto in cui il registro
   diventa storico, e riaprirlo di fatto dalla pagina Gestione lo falserebbe);
2. **una proposta si decide una volta sola**: il secondo POST — doppio click,
   refresh, due amministratori sulla stessa pagina — non deve creare un secondo
   template né una seconda voce. Da qui il ``select_for_update`` + ricontrollo
   dello stato dentro la transazione, invece del solo controllo lato UI.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from .models import ChecklistTaskTemplate, ChiusuraEvento, ChiusuraInvio, ChiusuraProposta, ChiusuraVoce


def dipendente_di(request):
    """Scheda anagrafica di chi guarda: ``AnagraficaDipendente.utente`` punta a ``utenti.id`` (legacy).

    Cercarla con l'id Django non trovava il responsabile quando i due id non coincidono:
    le sue voci non comparivano né in Gestione né in «Le mie attività». L'id Django vale
    solo senza login legacy (sviluppo e test): altrimenti è l'id di un'altra persona, e chi non ha
    una scheda agirebbe a suo nome.
    """
    from django.conf import settings

    from core.legacy_models import AnagraficaDipendente
    from core.legacy_utils import get_legacy_user

    legacy = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy is not None:
        return AnagraficaDipendente.objects.filter(utente_id=legacy.id).first()
    if getattr(settings, "LEGACY_AUTH_ENABLED", True):
        return None
    return AnagraficaDipendente.objects.filter(utente_id=request.user.id).first()


def legacy_id_di(user) -> int | None:
    """Id a cui mandare la campanella: le notifiche usano l'utente legacy, mai l'id Django.

    Senza utente legacy collegato torna None: l'id Django indicherebbe un'altra persona.
    """
    from core.legacy_utils import get_legacy_user

    if user is None:
        return None
    legacy = get_legacy_user(user)
    return legacy.id if legacy is not None else None


def voci_da_confermare(dipendente):
    """Voci non confermate di cui la persona è responsabile o vice, negli eventi aperti."""
    if dipendente is None:
        return ChiusuraVoce.objects.none()
    return (ChiusuraVoce.objects.filter(Q(responsabile=dipendente) | Q(vice_responsabili=dipendente),
                                        confermato=False, evento__stato=ChiusuraEvento.STATO_APERTA)
            .select_related("evento").distinct())

def voci_per_mie_attivita(request, limite: int = 20) -> list[dict]:
    """Righe di «Le mie attività»: le voci da confermare, con il pulsante «Confermo» sulla riga.

    ``done_url`` è la stessa vista della pagina Gestione: risponde JSON quando la
    chiamata arriva da «Le mie attività» (``Accept: application/json``).
    """
    from django.urls import reverse

    from .riapertura import righe_mie_attivita

    dipendente = dipendente_di(request)
    if dipendente is None:
        return []
    # Prima il rientro: ha un orario, e chi è in ritardo riparte a freddo.
    righe = righe_mie_attivita(request, limite)
    voci = (voci_da_confermare(dipendente).select_related("responsabile", "riaccensione")
            .order_by("evento__data_inizio", "ordine", "id")[:limite])
    for voce in voci:
        come_vice = voce.responsabile_id != dipendente.pk
        meta = f"{voce.evento.nome} · inizia il {voce.evento.data_inizio:%d/%m/%Y}"
        if come_vice:
            meta += f" · come vice di {voce.responsabile or 'nessun titolare'}"
        # Le voci da riaccendere chiedono chi se ne occupa al rientro: si confermano dalla pagina.
        va_riaccesa = getattr(voce, "riaccensione", None) is not None
        righe.append({
            "code": "Vice" if come_vice else "",
            "title": voce.descrizione[:140],
            "meta": meta,
            "status": "Da confermare",
            "due": voce.evento.data_inizio,
            "url": reverse("checklist_operativa:gestione") + f"?evento={voce.evento_id}",
            **({} if va_riaccesa else {
                "done_url": reverse("checklist_operativa:conferma", args=[voce.pk]), "done_label": "Confermo",
            }),
        })
    return righe


def voci_evento_per_responsabile(evento, voci) -> list[dict]:
    """Voci di un evento raggruppate per responsabile, chi ha più voci mancanti in testa.

    Serve alla scheda evento di chi gestisce: si vede subito chi è indietro e lo
    si sollecita dalla sua riga.
    """
    gruppi: dict = {}
    for voce in voci:
        chiave = voce.responsabile_id or 0
        gruppo = gruppi.setdefault(chiave, {
            "responsabile": voce.responsabile, "voci": [], "mancanti": 0, "fatte": 0,
        })
        gruppo["voci"].append(voce)
        if voce.confermato:
            gruppo["fatte"] += 1
        else:
            gruppo["mancanti"] += 1
    elenco = list(gruppi.values())
    for gruppo in elenco:
        totale = len(gruppo["voci"])
        gruppo["totale"] = totale
        gruppo["percentuale"] = round(gruppo["fatte"] * 100 / totale) if totale else 0
    elenco.sort(key=lambda g: (
        g["responsabile"] is None, -g["mancanti"],
        str(g["responsabile"] or "").lower(),
    ))
    return elenco


__all__ = [
    "ChecklistStatoError",
    "voci_per_mie_attivita",
    "voci_evento_per_responsabile",
    "sollecita",
    "eventi_con_progresso",
    "crea_evento_con_voci",
    "genera_voci_da_template",
    "salva_voce",
    "conferma_voce",
    "segna_eccezione",
    "annulla_conferma_voce",
    "chiudi_evento",
    "riapri_evento",
    "decidi_proposta",
]


class ChecklistStatoError(Exception):
    """Operazione rifiutata perché incompatibile con lo stato corrente.

    Il messaggio è già scritto per l'utente finale (italiano, senza gergo): le
    view lo passano a ``messages.error`` così com'è.
    """


# ---------------------------------------------------------------------------
# Lettura
# ---------------------------------------------------------------------------

def eventi_con_progresso(queryset=None):
    """Eventi con voci totali/confermate già annotate, per le liste.

    Senza questo, ogni riga della pagina di riepilogo costa quattro query
    (``voci_totali``, ``voci_confermate`` e le due che ``percentuale_completamento``
    richiama a sua volta). Le proprietà del modello leggono l'annotazione quando
    c'è e restano valide per chi non la usa.
    """
    qs = ChiusuraEvento.objects.all() if queryset is None else queryset
    return qs.annotate(
        n_voci_totali=Count("voci", distinct=True),
        n_voci_confermate=Count("voci", filter=Q(voci__confermato=True), distinct=True),
    )


# ---------------------------------------------------------------------------
# Eventi e voci
# ---------------------------------------------------------------------------

def _evento_bloccato(evento_id: int) -> ChiusuraEvento:
    """Rilegge l'evento con lock di riga: chi arriva dopo aspetta e vede lo stato vero."""
    return ChiusuraEvento.objects.select_for_update().get(pk=evento_id)


def _assert_aperta(evento: ChiusuraEvento) -> None:
    if evento.stato == ChiusuraEvento.STATO_CHIUSA:
        raise ChecklistStatoError(
            f"La chiusura «{evento.nome}» è archiviata: non è più modificabile."
        )


@transaction.atomic
def crea_evento_con_voci(evento: ChiusuraEvento, user=None) -> tuple[ChiusuraEvento, int]:
    """Salva l'evento e genera in blocco le voci dai template attivi.

    Le due scritture stanno o cadono insieme: un evento senza le sue mansioni
    sarebbe una checklist vuota che nessuno si accorge di dover ripopolare.
    """
    from .riapertura import giorno_riapertura

    evento.creato_da = user
    if evento.riapertura_il is None:
        evento.riapertura_il = giorno_riapertura(evento.data_fine)
    evento.save()
    return evento, genera_voci_da_template(evento)


@transaction.atomic
def genera_voci_da_template(evento: ChiusuraEvento) -> int:
    """Crea una voce per ogni template attivo non ancora presente nell'evento.

    Idempotente per costruzione (salta i template già istanziati) e serializzata
    dal lock sull'evento: due richieste in parallelo non generano il doppio delle
    voci — la seconda trova il lavoro già fatto e ne crea zero.
    """
    evento_bloccato = _evento_bloccato(evento.pk)
    _assert_aperta(evento_bloccato)

    gia_presenti = set(
        ChiusuraVoce.objects.filter(evento=evento_bloccato, template__isnull=False)
        .values_list("template_id", flat=True)
    )
    da_istanziare = [
        template
        for template in ChecklistTaskTemplate.objects.filter(attivo=True)
        .prefetch_related("vice_responsabili")
        .order_by("ordine", "id")
        if template.pk not in gia_presenti
    ]
    nuove = [
        ChiusuraVoce(
            evento=evento_bloccato,
            template=template,
            ordine=template.ordine,
            descrizione=template.descrizione,
            responsabile=template.responsabile,
        )
        for template in da_istanziare
    ]
    if nuove:
        ChiusuraVoce.objects.bulk_create(nuove)
        _copia_vice_dai_template(evento_bloccato, da_istanziare)
        from .riapertura import crea_riaccensioni

        crea_riaccensioni(evento_bloccato, da_istanziare)
    return len(nuove)


def _copia_vice_dai_template(evento: ChiusuraEvento, templates: list) -> None:
    """Riporta i vice del template sulle voci appena create.

    Separato dal ``bulk_create`` perché un M2M non si popola in bulk insieme
    alle righe: le voci vengono rilette per ``template_id`` invece di fidarsi
    delle chiavi restituite da ``bulk_create``, che su SQL Server non sono
    garantite.
    """
    vice_per_template = {
        template.pk: [vice.pk for vice in template.vice_responsabili.all()]
        for template in templates
    }
    vice_per_template = {tpl: vice for tpl, vice in vice_per_template.items() if vice}
    if not vice_per_template:
        return

    voci = ChiusuraVoce.objects.filter(evento=evento, template_id__in=vice_per_template)
    for voce in voci:
        voce.vice_responsabili.set(vice_per_template[voce.template_id])


@transaction.atomic
def salva_voce(evento: ChiusuraEvento, voce: ChiusuraVoce) -> ChiusuraVoce:
    """Aggiunge o aggiorna una voce dell'evento, rifiutando gli eventi archiviati."""
    evento_bloccato = _evento_bloccato(evento.pk)
    _assert_aperta(evento_bloccato)
    voce.evento = evento_bloccato
    voce.save()
    return voce


@transaction.atomic
def conferma_voce(voce_id: int, dipendente, note: str = "", esito: str = ChiusuraVoce.ESITO_FATTA) -> ChiusuraVoce:
    """Chiude la voce: fatta (default), fatta da un collega o non necessaria questa volta."""
    voce = ChiusuraVoce.objects.select_for_update().get(pk=voce_id)
    _assert_aperta(ChiusuraEvento.objects.get(pk=voce.evento_id))
    voce.conferma(dipendente, note=note, esito=esito)
    voce.chiusura_completata = _completa_se_finita(voce.evento_id)
    return voce


@transaction.atomic
def conferma_con_riaccensione(voce_id: int, dipendente, *, note: str = "", scelta: str = "", delegato=None,
                              nota_riaccensione: str = "", entro=None) -> tuple[ChiusuraVoce, str]:
    """Conferma del responsabile (o vice). Se la voce va riaccesa, insieme si decide chi: o passano entrambe o nessuna."""
    from .riapertura import riaccensione_di, scegli_chi_riaccende

    voce = conferma_voce(voce_id, dipendente, note=note)
    if riaccensione_di(voce) is None:
        return voce, ""
    return voce, scegli_chi_riaccende(voce, dipendente, scelta, delegato=delegato, nota=nota_riaccensione, entro=entro)


@transaction.atomic
def rimanda_voce(voce_id: int, dipendente, giorno, ora, motivo: str) -> ChiusuraVoce:
    """«Rimanda a…»: la voce resta da fare, con un giorno. Da lì valgono promemoria, sollecito e ALLARME.

    Al ponte di dicembre 2026 il cancello era stato chiuso con «Non serve» e la nota «verrà eseguita
    sabato»: la voce risultava a posto e nessuno l'ha più controllata.
    """
    motivo = (motivo or "").strip()
    voce = ChiusuraVoce.objects.select_for_update().get(pk=voce_id)
    _assert_aperta(ChiusuraEvento.objects.get(pk=voce.evento_id))
    if voce.confermato:
        raise ChecklistStatoError("La voce è già stata chiusa: ricarica la pagina.")
    if giorno is None:
        raise ChecklistStatoError("Scegli il giorno in cui la voce verrà fatta: è obbligatorio.")
    if not motivo:
        raise ChecklistStatoError("Scrivi il motivo: è obbligatorio.")
    voce.da_fare_il, voce.entro_le = giorno, ora
    if voce.scadenza() <= timezone.now():
        raise ChecklistStatoError("Il giorno e l'ora scelti sono già passati.")
    voce.azzera_avvisi_scadenza()
    voce.note = f"Rimandata da {dipendente}: {motivo}"
    voce.save()
    transaction.on_commit(lambda: _notifica_rimando(voce, dipendente, motivo))
    return voce


def _notifica_rimando(voce: ChiusuraVoce, dipendente, motivo: str) -> None:
    import logging

    from core.notifiche import invia_notifica

    evento = ChiusuraEvento.objects.select_related("creato_da").get(pk=voce.evento_id)
    try:
        if evento.creato_da_id:
            limite = timezone.localtime(voce.scadenza())
            invia_notifica(
                legacy_id_di(evento.creato_da), "checklist",
                f"Chiusura '{evento.nome}': {dipendente} ha rimandato «{voce.descrizione[:80]}» "
                f"al {limite:%d/%m} entro le {limite:%H:%M}. Motivo: {motivo[:120]}",
                f"/checklist-operativa/?evento={evento.pk}",
            )
    except Exception:
        logging.getLogger(__name__).exception("Checklist: notifica del rimando non inviata (voce %s)", voce.pk)


def segna_eccezione(voce_id: int, dipendente, nota: str, esito: str) -> ChiusuraVoce:
    """«L'ho fatta io» al posto del responsabile, oppure «Non serve questa volta».

    La nota è obbligatoria (spiega cosa è successo) e la voce deve essere ancora da
    fare: due colleghi sulla stessa voce non si sovrascrivono. A conferma riuscita
    parte la notifica: al responsabile per «l'ho fatta io», a chi ha creato la
    chiusura per «non serve».
    """
    nota = (nota or "").strip()
    if not nota:
        raise ChecklistStatoError(
            "Scrivi il motivo: è obbligatorio." if esito == ChiusuraVoce.ESITO_NON_SERVE
            else "Scrivi una nota su cosa hai fatto: è obbligatoria."
        )
    with transaction.atomic():
        if ChiusuraVoce.objects.select_for_update().filter(pk=voce_id, confermato=True).exists():
            raise ChecklistStatoError("La voce è già stata chiusa da qualcun altro: ricarica la pagina.")
        voce = conferma_voce(voce_id, dipendente, note=nota, esito=esito)
    _notifica_eccezione(voce, dipendente, nota)
    return voce


def _notifica_eccezione(voce: ChiusuraVoce, dipendente, nota: str) -> None:
    import logging

    from core.notifiche import invia_notifica

    evento = ChiusuraEvento.objects.select_related("creato_da").get(pk=voce.evento_id)
    path = f"/checklist-operativa/?evento={evento.pk}"
    descr = voce.descrizione[:80]
    try:
        if voce.esito == ChiusuraVoce.ESITO_AL_POSTO:
            responsabile = voce.responsabile
            if responsabile is not None and responsabile.utente_id:
                invia_notifica(
                    responsabile.utente_id, "checklist",
                    f"Chiusura '{evento.nome}': la tua voce «{descr}» l'ha fatta {dipendente}. Nota: {nota[:120]}",
                    path,
                )
        elif voce.esito == ChiusuraVoce.ESITO_NON_SERVE and evento.creato_da_id:
            invia_notifica(
                legacy_id_di(evento.creato_da), "checklist",
                f"Chiusura '{evento.nome}': {dipendente} ha segnato «{descr}» come non necessaria. Motivo: {nota[:120]}",
                path,
            )
    except Exception:
        logging.getLogger(__name__).exception("Checklist: notifica dell'eccezione non inviata (voce %s)", voce.pk)


def _completa_se_finita(evento_id: int) -> bool:
    """Ultima voce confermata: archivia l'evento e, a transazione chiusa, manda la mail.

    Il lock sull'evento mette in fila due conferme contemporanee delle ultime due
    voci: una sola vede «zero da fare» con l'evento ancora aperto, quindi una sola mail.
    """
    evento = _evento_bloccato(evento_id)
    if evento.stato != ChiusuraEvento.STATO_APERTA:
        return False
    voci = ChiusuraVoce.objects.filter(evento_id=evento_id)
    if not voci.exists() or voci.filter(confermato=False).exists():
        return False
    evento.stato = ChiusuraEvento.STATO_CHIUSA
    evento.completata_il = timezone.now()
    evento.save(update_fields=["stato", "completata_il"])
    transaction.on_commit(lambda: invia_mail_completamento(evento_id))
    return True


@transaction.atomic
def annulla_conferma_voce(voce_id: int) -> ChiusuraVoce:
    """Riporta la voce «da fare». Il lock di riga la mette in fila con la conferma."""
    voce = ChiusuraVoce.objects.select_for_update().get(pk=voce_id)
    _assert_aperta(ChiusuraEvento.objects.get(pk=voce.evento_id))
    voce.annulla_conferma()
    return voce


@transaction.atomic
def chiudi_evento(evento_id: int) -> bool:
    """Archivia l'evento. Ritorna ``False`` se era già chiuso (nessuna scrittura)."""
    evento = _evento_bloccato(evento_id)
    if evento.stato == ChiusuraEvento.STATO_CHIUSA:
        return False
    evento.stato = ChiusuraEvento.STATO_CHIUSA
    evento.save(update_fields=["stato"])
    return True


@transaction.atomic
def riapri_evento(evento_id: int) -> bool:
    """Riporta l'evento «aperta». Ritorna ``False`` se era già aperto.

    Contropartita necessaria dell'archiviazione: chiudere è irreversibile dalla
    UI, e senza questa azione un evento chiuso per sbaglio si recupererebbe solo
    dall'admin Django. Le conferme già registrate **non** vengono toccate: si
    riapre il registro, non lo si azzera.
    """
    evento = _evento_bloccato(evento_id)
    if evento.stato == ChiusuraEvento.STATO_APERTA:
        return False
    evento.stato = ChiusuraEvento.STATO_APERTA
    evento.completata_il = None
    evento.save(update_fields=["stato", "completata_il"])
    return True


# ---------------------------------------------------------------------------
# Proposte
# ---------------------------------------------------------------------------

@transaction.atomic
def decidi_proposta(
    proposta_id: int,
    *,
    approva: bool,
    note_admin: str = "",
    aggiungi_al_template: bool = False,
    user=None,
) -> ChiusuraProposta:
    """Approva o rifiuta una proposta, una volta sola.

    L'approvazione può toccare tre tabelle (proposta, template, voce): o passano
    tutte o non passa nessuna. Il ricontrollo dello stato **dentro** la
    transazione, dopo il lock, è ciò che rende la seconda richiesta un errore di
    stato pulito invece di un secondo template e di una seconda voce.
    """
    proposta = ChiusuraProposta.objects.select_for_update().get(pk=proposta_id)
    if proposta.stato != ChiusuraProposta.STATO_IN_ATTESA:
        raise ChecklistStatoError(
            f"La proposta #{proposta.pk} è già stata gestita "
            f"({proposta.get_stato_display().lower()}): nessuna modifica applicata."
        )

    proposta.note_admin = note_admin
    proposta.gestito_da = user
    proposta.gestito_il = timezone.now()

    if not approva:
        proposta.stato = ChiusuraProposta.STATO_RIFIUTATA
        proposta.save()
        return proposta

    evento = None
    if proposta.evento_id:
        evento = _evento_bloccato(proposta.evento_id)
        if evento.stato == ChiusuraEvento.STATO_CHIUSA:
            raise ChecklistStatoError(
                f"La chiusura «{evento.nome}» è archiviata: la proposta non può più "
                "generare una voce. Rifiutala, oppure aggiungi la mansione al template "
                "dalla configurazione."
            )

    proposta.stato = ChiusuraProposta.STATO_APPROVATA
    proposta.aggiungi_al_template = aggiungi_al_template

    if aggiungi_al_template:
        proposta.template_generato = ChecklistTaskTemplate.objects.create(
            descrizione=proposta.descrizione,
            responsabile=proposta.responsabile_suggerito,
            creato_da=user,
            note=f"Da proposta #{proposta.pk} di {proposta.proposto_da}",
        )

    if evento is not None:
        proposta.voce_generata = ChiusuraVoce.objects.create(
            evento=evento,
            template=proposta.template_generato,
            descrizione=proposta.descrizione,
            responsabile=proposta.responsabile_suggerito,
        )

    proposta.save()
    return proposta


def avvisa_nuova_proposta(proposta: ChiusuraProposta) -> int:
    """Notifica e mail a chi gestisce la chiusura: prima una proposta restava in coda senza che nessuno lo sapesse.

    Va a chi ha creato la chiusura della proposta (o l'ultima, se la proposta non ne ha una).
    """
    import logging

    from core.accounts.portal_links import portal_link
    from core.email_utils import email_cta, text_to_html
    from core.legacy_models import AnagraficaDipendente
    from core.notifiche import invia_notifica

    evento = proposta.evento or ChiusuraEvento.objects.filter(creato_da__isnull=False).order_by("-creato_il").first()
    gestore = evento.creato_da if evento is not None else None
    if gestore is None:
        return 0
    path = "/checklist-operativa/configurazione/proposte/"
    testo = f"Nuova proposta per la checklist di chiusura: «{proposta.descrizione[:200]}» (da {proposta.proposto_da.get_full_name() or proposta.proposto_da})."
    try:
        legacy_id = legacy_id_di(gestore)
        invia_notifica(legacy_id, "checklist", testo[:500], path)
        scheda = AnagraficaDipendente.objects.filter(utente_id=legacy_id).first() if legacy_id else None
        indirizzo = _indirizzo(scheda) or (gestore.email or "").strip()
        if indirizzo:
            fragment, link = text_to_html(testo), portal_link(path)
            if link:
                fragment += email_cta("Valuta la proposta", link)
            esito = _manda("Checklist chiusura: nuova proposta da valutare", testo, [indirizzo],
                           "Checklist chiusura aziendale", fragment)
            _registra_invio(evento, ChiusuraInvio.TIPO_PROPOSTA, scheda, indirizzo, esito, 1)
    except Exception:
        logging.getLogger(__name__).exception("Checklist: avviso della proposta %s non inviato", proposta.pk)
        return 0
    return 1


# ---------------------------------------------------------------------------
# Solleciti
# ---------------------------------------------------------------------------

def _testo_quando(giorni: int) -> str:
    if giorni < 0:
        return "è cominciata il"
    if giorni == 0:
        return "comincia oggi,"
    if giorni == 1:
        return "comincia domani,"
    return f"comincia fra {giorni} giorni,"


def _registra_invio(evento, tipo: str, dipendente=None, indirizzo: str = "", esito: str = "",
                    n_voci: int = 0, user=None) -> None:
    """Una riga nel registro mail dell'evento. Non deve mai far fallire l'invio."""
    import logging
    try:
        ChiusuraInvio.objects.create(
            evento=evento, tipo=tipo, destinatario=str(dipendente or "")[:200], indirizzo=(indirizzo or "")[:254],
            esito=esito or ChiusuraInvio.ESITO_INVIATA, n_voci=n_voci,
            inviata_da=user if getattr(user, "is_authenticated", False) else None,
        )
    except Exception:
        logging.getLogger(__name__).exception("Checklist: registro mail non scritto (evento %s)", evento.pk)


def _indirizzo(dipendente) -> str:
    """In ``anagrafica_dipendenti`` il campo ``email`` è il login legacy, non un recapito."""
    return (getattr(dipendente, "email_notifica", "") or "").strip()


def _manda(subject: str, body: str, destinatari: list[str], section_label: str, fragment: str,
           attachments=None) -> str:
    """Invia e ritorna l'esito per il registro (inviata / errore)."""
    import logging

    from core.email_utils import send_hub_mail
    try:
        send_hub_mail(
            subject, body, destinatari,
            email_type="Checklist Operativa",
            section_label=section_label,
            body_html_fragment=fragment,
            attachments=attachments or None,
            fail_silently=False,
        )
    except Exception:
        # Canale in più: se salta, la notifica in-app è già partita.
        logging.getLogger(__name__).exception("Checklist: invio email a %s fallito", ", ".join(destinatari))
        return ChiusuraInvio.ESITO_ERRORE
    return ChiusuraInvio.ESITO_INVIATA


def persone_senza_indirizzo(evento: ChiusuraEvento) -> list:
    """Responsabili e vice con voci ancora da fare che non hanno un indirizzo per le mail.

    Ricevono solo la campanella del portale: chi gestisce li vede prima di mandare,
    non dopo nel messaggio a video.
    """
    return [p["dipendente"] for p in persone_da_invitare(evento) if not _indirizzo(p["dipendente"])]


def sollecita(evento: ChiusuraEvento, responsabile_id: int | None = None, user=None) -> dict:
    """Notifica in-app (una per voce) + una sola email per responsabile con le voci mancanti.

    Stessi canali del promemoria automatico, lanciati a mano da chi gestisce.
    Con ``responsabile_id`` sollecita una persona sola. Ritorna i conteggi per il
    messaggio a video: persone raggiunte, notifiche, email, persone senza recapito.
    """
    from collections import defaultdict

    from core.notifiche import invia_notifica

    _assert_aperta(evento)
    voci = (ChiusuraVoce.objects.filter(evento=evento, confermato=False, responsabile__isnull=False)
            .select_related("responsabile").order_by("ordine", "id"))
    if responsabile_id:
        voci = voci.filter(responsabile_id=responsabile_id)
    per_responsabile: dict[int, list] = defaultdict(list)
    esito = {"persone": 0, "notifiche": 0, "email": 0, "senza_email": []}
    for voce in voci:
        per_responsabile[voce.responsabile_id].append(voce)
        if voce.responsabile.utente_id:
            invia_notifica(
                voce.responsabile.utente_id, "checklist",
                f"Checklist chiusura '{evento.nome}' ({evento.data_inizio:%d/%m/%Y}): "
                f"manca la conferma per '{voce.descrizione[:80]}'.",
                f"/checklist-operativa/?evento={evento.pk}",
            )
            esito["notifiche"] += 1
    giorni = (evento.data_inizio - timezone.localdate()).days
    for elenco in per_responsabile.values():
        esito["persone"] += 1
        if invia_email_promemoria(evento, elenco, giorni, tipo=ChiusuraInvio.TIPO_SOLLECITO, user=user):
            esito["email"] += 1
        else:
            esito["senza_email"].append(str(elenco[0].responsabile))
    return esito


def invia_email_promemoria(evento: ChiusuraEvento, voci: list, giorni_residui: int,
                           tipo: str = ChiusuraInvio.TIPO_SOLLECITO, user=None, persona=None) -> bool:
    """Una email a una persona con tutte le sue voci mancanti. True se partita.

    ``persona`` è il destinatario (di norma il responsabile della prima voce; un
    vice quando l'evento manda il promemoria anche a loro). Ogni tentativo resta
    nel registro mail dell'evento, anche quando manca l'indirizzo.
    """
    persona = persona or voci[0].responsabile
    indirizzo = _indirizzo(persona)
    if not indirizzo:
        _registra_invio(evento, tipo, persona, "", ChiusuraInvio.ESITO_SENZA_INDIRIZZO, len(voci), user)
        return False
    quando = _testo_quando(giorni_residui)
    elenco = "\n".join(f"- {voce.descrizione}" for voce in voci)
    subject = f"Checklist chiusura «{evento.nome}»: {len(voci)} da confermare"
    body = (
        f"La chiusura «{evento.nome}» {quando} {evento.data_inizio:%d/%m/%Y}.\n\n"
        f"Risultano ancora da confermare:\n{elenco}\n\n"
        "Si confermano da «Le mie attività» o dalla pagina Checklist chiusura del portale."
    )
    from core.accounts.portal_links import portal_link
    from core.email_utils import email_cta, text_to_html

    fragment = text_to_html(body)
    link = portal_link(f"/checklist-operativa/?evento={evento.pk}")
    if link:
        fragment += email_cta("Apri la checklist", link)
    esito = _manda(subject, body, [indirizzo], "Promemoria chiusura aziendale", fragment)
    _registra_invio(evento, tipo, persona, indirizzo, esito, len(voci), user)
    return esito == ChiusuraInvio.ESITO_INVIATA


def promemoria_gia_partito(evento: ChiusuraEvento, giorno) -> bool:
    """Il promemoria automatico di quel giorno è già nel registro: non si rimanda."""
    return evento.invii.filter(tipo=ChiusuraInvio.TIPO_PROMEMORIA, inviata_il__date=giorno).exists()


RECUPERO_DOPO_ORE = 3   # chiusura creata a giro del mattino già passato: quanto si aspetta prima del promemoria
SETTIMANE_DOPO = 4      # solleciti settimanali dopo il rientro, poi basta


def giorni_dopo_inizio(evento: ChiusuraEvento) -> list:
    """I giorni in cui si ricorda ancora a chiusura iniziata: l'indomani, il rientro, poi ogni settimana."""
    from datetime import timedelta

    if not evento.solleciti_dopo_inizio:
        return []
    rientro = evento.riapertura_il or (evento.data_fine or evento.data_inizio) + timedelta(days=1)
    giorni = {evento.data_inizio + timedelta(days=1), rientro}
    giorni |= {rientro + timedelta(days=7 * n) for n in range(1, SETTIMANE_DOPO + 1)}
    return sorted(g for g in giorni if g > evento.data_inizio)


def _tocca_oggi(evento: ChiusuraEvento, oggi) -> bool:
    giorni = (evento.data_inizio - oggi).days
    return giorni in evento.giorni_promemoria if giorni >= 0 else oggi in giorni_dopo_inizio(evento)


def recupera_promemoria(adesso=None) -> dict:
    """Chiusura creata il giorno stesso, dopo il giro delle 7:15: il promemoria parte comunque, qualche ora dopo.

    A Natale 2026 la chiusura è nata alle 12:20 del primo giorno e nessun promemoria è mai partito.
    """
    from datetime import timedelta

    adesso = adesso or timezone.now()
    oggi = timezone.localdate(adesso)
    creati = [
        e.pk for e in ChiusuraEvento.objects.filter(
            stato=ChiusuraEvento.STATO_APERTA, promemoria_attivi=True, creato_il__lte=adesso - timedelta(hours=RECUPERO_DOPO_ORE),
            creato_il__gte=adesso - timedelta(hours=24))
        if timezone.localdate(e.creato_il) == oggi
    ]
    if not creati:
        return {"notifiche": 0, "email": 0, "eventi": 0}
    return invia_promemoria_automatici(oggi=oggi, solo_eventi=creati)


def invia_promemoria_automatici(oggi=None, dry_run: bool = False, solo_notifiche: bool = False, log=None,
                                solo_eventi=None) -> dict:
    """Promemoria del giorno per tutte le chiusure aperte in arrivo, con le regole di ognuna.

    Soglie, on/off e «anche ai vice» stanno sull'evento (scheda evento › Mail e
    avvisi). Una notifica in-app per voce, una mail per persona con le sue voci.
    Il registro mail fa da chiave: se il task gira due volte nello stesso giorno
    il secondo giro non rimanda niente.
    """
    from collections import defaultdict

    from core.notifiche import invia_notifica

    log = log or (lambda _t: None)
    oggi = oggi or timezone.localdate()
    esito = {"notifiche": 0, "email": 0, "eventi": 0}
    eventi = ChiusuraEvento.objects.filter(
        stato=ChiusuraEvento.STATO_APERTA, promemoria_attivi=True,
    )
    if solo_eventi is not None:
        eventi = eventi.filter(pk__in=solo_eventi)
    for evento in eventi:
        giorni = (evento.data_inizio - oggi).days
        if not _tocca_oggi(evento, oggi):
            continue
        if not dry_run and promemoria_gia_partito(evento, oggi):
            log(f"{evento}: promemoria di oggi già partito")
            continue
        esito["eventi"] += 1
        voci = (ChiusuraVoce.objects.filter(evento=evento, confermato=False, responsabile__isnull=False)
                .select_related("responsabile").prefetch_related("vice_responsabili").order_by("ordine", "id"))
        per_persona: dict[int, dict] = defaultdict(lambda: {"persona": None, "voci": []})
        for voce in voci:
            destinatari = [voce.responsabile]
            if evento.promemoria_ai_vice:
                destinatari += [v for v in voce.vice_responsabili.all() if v.pk != voce.responsabile_id]
            for persona in destinatari:
                riga = per_persona[persona.pk]
                riga["persona"] = persona
                riga["voci"].append(voce)
                log(f"[{'DRY-RUN ' if dry_run else ''}gg={giorni}] {persona} -> {voce.descrizione[:80]}")
                if not dry_run and persona.utente_id:
                    invia_notifica(
                        persona.utente_id, "checklist",
                        f"Checklist chiusura '{evento.nome}' ({evento.data_inizio:%d/%m/%Y}): "
                        f"manca la conferma per '{voce.descrizione[:80]}'.",
                        f"/checklist-operativa/?evento={evento.pk}",
                    )
                    esito["notifiche"] += 1
        if solo_notifiche or dry_run:
            continue
        for riga in per_persona.values():
            if invia_email_promemoria(evento, riga["voci"], giorni, tipo=ChiusuraInvio.TIPO_PROMEMORIA,
                                      persona=riga["persona"]):
                esito["email"] += 1
    return esito


def prossimo_promemoria(evento: ChiusuraEvento, oggi=None):
    """La data del prossimo promemoria automatico, o None (spenti, passati, evento chiuso)."""
    from datetime import timedelta

    if evento.is_chiusa or not evento.promemoria_attivi:
        return None
    oggi = oggi or timezone.localdate()
    date = sorted([evento.data_inizio - timedelta(days=g) for g in evento.giorni_promemoria] + giorni_dopo_inizio(evento))
    for giorno in date:
        if giorno > oggi or (giorno == oggi and not promemoria_gia_partito(evento, oggi)):
            return giorno
    return None


# ---------------------------------------------------------------------------
# Invito: la mail con il link alla propria checklist
# ---------------------------------------------------------------------------

NOTA_ACCESSO = (
    "Dai PC aziendali entri in automatico con l'utente Windows; dal telefono si apre "
    "il login e poi arrivi direttamente alla tua checklist."
)


def persone_da_invitare(evento: ChiusuraEvento) -> list[dict]:
    """Chi ha almeno una voce da confermare, come titolare o come vice.

    Una riga per persona: ``{"dipendente", "proprie", "vice"}``, voci in ordine di
    checklist. Le voci già confermate non contano: un nuovo invio a evento in corso
    raggiunge solo chi ha ancora qualcosa da fare.
    """
    voci = (ChiusuraVoce.objects.filter(evento=evento, confermato=False)
            .select_related("responsabile").prefetch_related("vice_responsabili")
            .order_by("ordine", "id"))
    persone: dict[int, dict] = {}

    def _riga(dipendente):
        return persone.setdefault(dipendente.pk, {"dipendente": dipendente, "proprie": [], "vice": []})

    for voce in voci:
        if voce.responsabile_id:
            _riga(voce.responsabile)["proprie"].append(voce)
        for vice in voce.vice_responsabili.all():
            if vice.pk != voce.responsabile_id:
                _riga(vice)["vice"].append(voce)
    return sorted(persone.values(), key=lambda p: str(p["dipendente"]).lower())


def invia_inviti(evento: ChiusuraEvento, user=None) -> dict:
    """Mail con il link alla propria checklist + notifica nel portale, una per persona.

    Va a titolari e vice delle voci ancora da confermare. Ritorna i conteggi per il
    messaggio a video, come ``sollecita``.
    """
    from core.notifiche import invia_notifica

    _assert_aperta(evento)
    path = f"/checklist-operativa/?evento={evento.pk}"
    esito = {"persone": 0, "notifiche": 0, "email": 0, "senza_email": []}
    for persona in persone_da_invitare(evento):
        dipendente = persona["dipendente"]
        esito["persone"] += 1
        if dipendente.utente_id:
            n = len(persona["proprie"])
            invia_notifica(
                dipendente.utente_id, "checklist",
                f"Checklist chiusura '{evento.nome}' ({evento.data_inizio:%d/%m/%Y}): "
                + (f"hai {n} voc{'e' if n == 1 else 'i'} da confermare." if n else "sei vice di alcune voci."),
                path,
            )
            esito["notifiche"] += 1
        if _invia_email_invito(evento, persona, path, user):
            esito["email"] += 1
        else:
            esito["senza_email"].append(str(dipendente))
    return esito


def _invia_email_invito(evento: ChiusuraEvento, persona: dict, path: str, user=None) -> bool:
    from core.accounts.portal_links import portal_link
    from core.email_utils import email_cta, text_to_html

    indirizzo = _indirizzo(persona["dipendente"])
    n_voci = len(persona["proprie"]) + len(persona["vice"])
    if not indirizzo:
        _registra_invio(evento, ChiusuraInvio.TIPO_INVITO, persona["dipendente"], "",
                        ChiusuraInvio.ESITO_SENZA_INDIRIZZO, n_voci, user)
        return False
    proprie, vice = persona["proprie"], persona["vice"]
    periodo = f"dal {evento.data_inizio:%d/%m/%Y}" + (f" al {evento.data_fine:%d/%m/%Y}" if evento.data_fine else "")
    righe = [f"Per la chiusura «{evento.nome}» ({periodo}) c'è la checklist da completare."]
    if proprie:
        righe.append("\nLe tue voci:\n" + "\n".join(f"- {v.descrizione}" for v in proprie))
    if vice:
        righe.append("\nCome vice, da confermare tu se il titolare è assente:\n"
                     + "\n".join(f"- {v.descrizione} (titolare: {v.responsabile or 'nessuno'})" for v in vice))
    righe.append("\nQuando hai fatto, apri il link e tocca «Confermo» sulla voce. "
                 "Le trovi anche in «Le mie attività».")
    body = "\n".join(righe)
    link = portal_link(path)
    fragment = text_to_html(body)
    if link:
        fragment += email_cta("Apri la mia checklist", link) + (
            '<p style="margin:14px 0 0;font-size:12px;color:#94a3b8;line-height:1.5;">'
            f"{NOTA_ACCESSO}</p>"
        )
        body += f"\n\nApri la tua checklist: {link}\n{NOTA_ACCESSO}"
    totale = len(proprie) or len(vice)
    subject = f"Chiusura «{evento.nome}»: la tua checklist ({totale} voc{'e' if totale == 1 else 'i'})"
    esito = _manda(subject, body, [indirizzo], "Checklist chiusura aziendale", fragment)
    _registra_invio(evento, ChiusuraInvio.TIPO_INVITO, persona["dipendente"], indirizzo, esito, n_voci, user)
    return esito == ChiusuraInvio.ESITO_INVIATA


# ---------------------------------------------------------------------------
# Completamento: riepilogo PDF e mail
# ---------------------------------------------------------------------------

def riepilogo_pdf(evento: ChiusuraEvento) -> tuple[str, bytes]:
    """Il riepilogo della chiusura in PDF: ``(nome_file, contenuto)``.

    Unica fonte per il download dalla pagina e per l'allegato della mail di completamento.
    """
    from django.utils.text import get_valid_filename

    from core.table_pdf import render_table_pdf

    # Le voci «non serve questa volta» vanno in fondo: si leggono separate da quelle fatte.
    voci = sorted(
        evento.voci.select_related("responsabile", "confermato_da").order_by("ordine", "id"),
        key=lambda v: v.non_serve,
    )

    def _stato(voce):
        if not voce.confermato:
            return "Da fare"
        if voce.esito == ChiusuraVoce.ESITO_AL_POSTO:
            return f"Fatta al posto di {voce.responsabile or 'nessuno'}"
        return voce.get_esito_display()

    righe = [
        [
            voce.ordine,
            voce.descrizione,
            str(voce.responsabile) if voce.responsabile_id else "—",
            _stato(voce),
            str(voce.confermato_da) if voce.confermato_da_id else "—",
            timezone.localtime(voce.confermato_il).strftime("%d/%m/%Y %H:%M") if voce.confermato_il else "—",
            voce.note or "",
        ]
        for voce in voci
    ]
    confermate = sum(1 for v in voci if v.confermato)
    non_servono = sum(1 for v in voci if v.non_serve)
    totali = len(voci)
    periodo = f"{evento.data_inizio:%d/%m/%Y}"
    if evento.data_fine:
        periodo += f" → {evento.data_fine:%d/%m/%Y}"
    sottotitolo = (
        f"{periodo} · {evento.get_stato_display()} · completamento {confermate}/{totali} "
        f"({round(confermate * 100 / totali) if totali else 0}%)"
    )
    if non_servono:
        sottotitolo += f" · di cui {non_servono} non necessari{'a' if non_servono == 1 else 'e'} questa volta"
    pdf = render_table_pdf(
        title=f"Checklist chiusura — {evento.nome}",
        subtitle=sottotitolo,
        headers=["Ord.", "Mansione", "Responsabile", "Esito", "Chiusa da", "Quando", "Note"],
        rows=righe,
    )
    nome = get_valid_filename(f"checklist_{evento.nome}_{evento.data_inizio:%Y%m%d}") or "checklist"
    return f"{nome}.pdf", pdf


def destinatari_completamento(evento: ChiusuraEvento) -> list[str]:
    """Indirizzi della mail di completamento: le due caselle, le altre persone e gli indirizzi liberi."""
    from core.legacy_models import AnagraficaDipendente

    indirizzi: list[str] = []

    def _aggiungi(indirizzo):
        indirizzo = (indirizzo or "").strip()
        if indirizzo and indirizzo.lower() not in {i.lower() for i in indirizzi}:
            indirizzi.append(indirizzo)

    if evento.avvisa_creatore and evento.creato_da_id:
        legacy_id = legacy_id_di(evento.creato_da)
        scheda = AnagraficaDipendente.objects.filter(utente_id=legacy_id).first() if legacy_id else None
        _aggiungi(getattr(scheda, "email_notifica", "") or getattr(evento.creato_da, "email", ""))
    if evento.avvisa_coinvolti:
        persone = AnagraficaDipendente.objects.filter(
            Q(checklist_voci_assegnate__evento=evento) | Q(checklist_voci_vice__evento=evento)
        ).distinct()
        for persona in persone:
            _aggiungi(persona.email_notifica)
    for persona in evento.avvisa_altri.all():
        _aggiungi(persona.email_notifica)
    for indirizzo in evento.indirizzi_extra:
        _aggiungi(indirizzo)
    return indirizzi


def invia_mail_completamento(evento_id: int) -> int:
    """Mail «checklist completata» con il PDF allegato. Ritorna il numero di destinatari."""
    import logging

    from core.accounts.portal_links import portal_link
    from core.email_utils import email_cta, text_to_html

    log = logging.getLogger(__name__)
    evento = ChiusuraEvento.objects.select_related("creato_da").get(pk=evento_id)
    destinatari = destinatari_completamento(evento)
    if evento.avvisa_creatore and evento.creato_da_id:
        try:
            from core.notifiche import invia_notifica
            invia_notifica(
                legacy_id_di(evento.creato_da), "checklist",
                f"Checklist chiusura '{evento.nome}' completata e archiviata.",
                f"/checklist-operativa/?evento={evento.pk}",
            )
        except Exception:
            log.exception("Checklist: notifica di completamento non inviata")
    if not destinatari:
        return 0
    totali = evento.voci.count()
    body = (
        f"Tutte le {totali} voci della checklist «{evento.nome}» "
        f"(dal {evento.data_inizio:%d/%m/%Y}"
        + (f" al {evento.data_fine:%d/%m/%Y}" if evento.data_fine else "")
        + ") sono confermate.\n\n"
        "La chiusura è stata archiviata in automatico. In allegato il riepilogo in PDF "
        "con chi ha confermato ogni voce e quando.\n\nGrazie a tutti!"
    )
    fragment = text_to_html(body)
    link = portal_link(f"/checklist-operativa/?evento={evento.pk}")
    if link:
        fragment += email_cta("Apri la checklist", link)
    nome_file, pdf = riepilogo_pdf(evento)
    esito = _manda(
        f"Checklist chiusura «{evento.nome}» completata", body, destinatari,
        "Checklist chiusura completata", fragment, attachments=[(nome_file, pdf, "application/pdf")],
    )
    for indirizzo in destinatari:
        _registra_invio(evento, ChiusuraInvio.TIPO_COMPLETAMENTO, "", indirizzo, esito, totali)
    return len(destinatari) if esito == ChiusuraInvio.ESITO_INVIATA else 0


# ---------------------------------------------------------------------------
# In diretta: avanzamento della chiusura per chi segue senza incarichi
# ---------------------------------------------------------------------------

AGGIORNA_DIRETTA = 15  # secondi fra un aggiornamento e l'altro della pagina «In diretta»
ULTIME_DIRETTA = 8     # righe del riquadro «Ultime conferme»


def stato_diretta(evento: ChiusuraEvento) -> dict:
    """Fotografia dell'avanzamento per la pagina «In diretta» (sola lettura).

    Come l'appello di evacuazione: chi è indietro in cima, numeri grandi, le ultime
    conferme con chi e quando. Stessi conteggi della scheda evento (stessa query
    delle voci, ``confermato`` come solo segnale di voce chiusa).
    """
    voci = list(
        evento.voci.select_related("responsabile", "confermato_da")
        .prefetch_related("vice_responsabili").order_by("ordine", "id")
    )
    from .scadenze import annota

    annota(voci)
    chiuse = [v for v in voci if v.confermato]
    ultime = sorted((v for v in chiuse if v.confermato_il), key=lambda v: v.confermato_il, reverse=True)
    totale = len(voci)
    return {
        "evento": evento,
        # Dentro ogni persona le voci da fare vengono prima (ordinamento stabile: resta l'ordine di checklist).
        "gruppi": voci_evento_per_responsabile(evento, sorted(voci, key=lambda v: v.confermato)),
        "n_totale": totale,
        "n_chiuse": len(chiuse),
        "n_da_fare": totale - len(chiuse),
        "n_non_serve": sum(1 for v in chiuse if v.non_serve),
        "n_persone_indietro": len({v.responsabile_id for v in voci if not v.confermato and v.responsabile_id}),
        "n_allarme": sum(1 for v in voci if v.stato_scadenza == "allarme"),
        "n_ritardo": sum(1 for v in voci if v.stato_scadenza in ("ritardo", "sollecito", "allarme")),
        "percentuale": round(len(chiuse) * 100 / totale) if totale else 0,
        "ultime": ultime[:ULTIME_DIRETTA],
        "ultime_limite": ULTIME_DIRETTA,
        "aggiornato_il": timezone.localtime(),
        "aggiorna_ogni": AGGIORNA_DIRETTA,
    }
