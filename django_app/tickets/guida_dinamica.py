"""Guida dinamica dei Ticket: «I miei ticket», «Ticket» e «Gestione ticket».

Conteggi e numeri di ticket con le stesse regole delle viste (``q_ticket_propri``, ``kpi_ticket_propri``,
``_can_manage_tickets``, ``_etichetta_scadenza``): mai titoli, descrizioni o nomi di persone.
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "Ticket"
MAX_NUMERI = 5          # numeri di ticket propri scritti per esteso
MAX_APERTI_SLA = 500    # ticket aperti letti per contare le scadenze (la bacheca li legge tutti)
CHI_GESTISCE = "chi gestisce i ticket (permesso «gestire» su Ticket IT o Ticket manutenzione)"


def _gestisce(request) -> bool:
    from .views import _can_manage_tickets

    return bool(_can_manage_tickets(request))


def _apre_it(request) -> bool:
    from .models import TipoTicket
    from .views import _can_open_tickets

    return bool(_can_open_tickets(request, TipoTicket.IT))


def _apre_man(request) -> bool:
    from .models import TipoTicket
    from .views import _can_open_tickets

    return bool(_can_open_tickets(request, TipoTicket.MAN))


def _impostazioni(request) -> bool:
    from .views import _can_manage_settings

    return bool(_can_manage_settings(request))


def _e_admin(request) -> bool:
    from core.legacy_utils import get_legacy_user, is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    return bool(legacy_user and is_legacy_admin(legacy_user))


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def _spiegazioni_stati() -> list[Spiegazione]:
    from .models import PrioritaTicket, StatoTicket as S

    return [
        Spiegazione(S.APERTA.label, "Ticket inviato: nessun tecnico l'ha ancora preso in carico. Finché è in "
                    "questo stato chi l'ha aperto può ancora annullarlo."),
        Spiegazione(S.IN_CARICO.label, "Un tecnico (o una ditta esterna) se ne sta occupando."),
        Spiegazione(S.IN_ATTESA.label, "Il lavoro è sospeso in attesa di qualcosa (un ricambio, un fornitore, una "
                    "risposta): finché resta così in bacheca non ha una scadenza attiva."),
        Spiegazione(S.RISOLTO.label, "Il tecnico ha finito e aspetta la conferma di chi ha aperto il ticket: "
                    "«✓ Sì, funziona: chiudi» lo chiude, «No, c'è ancora il problema» lo riapre."),
        Spiegazione(S.CHIUSO.label, "Chi ha aperto il ticket ha confermato che il problema è risolto."),
        Spiegazione(S.ANNULLATO.label, "Richiesta ritirata: non serve più o era un doppione."),
        Spiegazione(PrioritaTicket.URGENTE.label, "La priorità più alta. Un ticket che incide sulla sicurezza è "
                    "sempre Urgente e la priorità non si può abbassare."),
    ]


class PaginaMieiTicket(Pagina):
    rotte = ("tickets:dashboard",)
    modulo = MODULO
    titolo = "I miei ticket"

    def _propri(self, request):
        from . import views
        from .models import Ticket

        _name, email, legacy_id = views._legacy_identity(request)
        return Ticket.objects.filter(views.q_ticket_propri(request.user, legacy_id, email))

    def _da_confermare(self, qs) -> list[str]:
        from .models import StatoTicket

        return list(qs.filter(stato=StatoTicket.RISOLTO).order_by("-updated_at")
                    .values_list("numero_ticket", flat=True)[:MAX_NUMERI])

    def stato(self, request, kwargs):
        from . import views
        from .models import StatoTicket as S
        from .services import vista

        qs = self._propri(request)
        k = views.kpi_ticket_propri(qs)
        conclusi = qs.filter(stato__in=vista.STATI_CONCLUSI).count()
        in_corso = k["aperte"] + k["in_carico"] + k["in_attesa"]
        if not (in_corso or k["da_confermare"] or conclusi):
            return ["Non hai ancora aperto ticket."]
        righe = [
            f"I tuoi ticket in corso: {in_corso} ({S.APERTA.label}: {k['aperte']}, {S.IN_CARICO.label}: "
            f"{k['in_carico']}, {S.IN_ATTESA.label}: {k['in_attesa']}).",
        ]
        if k["da_confermare"]:
            numeri = ", ".join(self._da_confermare(qs))
            righe.append(f"Risolti da confermare: {k['da_confermare']} ({numeri}).")
        if k["urgenti"]:
            righe.append(f"Urgenti ancora aperti: {k['urgenti']}.")
        righe.append(f"Conclusi: {conclusi}.")
        return righe

    def passi(self, request, kwargs):
        from .models import StatoTicket

        qs = self._propri(request)
        n = qs.filter(stato=StatoTicket.RISOLTO).count()
        if not n:
            return []
        numeri = ", ".join(self._da_confermare(qs))
        return [Passo(
            testo=f"Tocca a te: {_plurale(n, 'ticket risolto', 'ticket risolti')} da confermare ({numeri}).",
            aiuto="Se il problema è sparito premi «✓ Sì, funziona: chiudi»; se c'è ancora premi "
                  "«No, c'è ancora il problema» e scrivi cosa non va.",
            livello="warn", pulsante="✓ Sì, funziona: chiudi", azione="ancora", bersaglio="tk2-tocca",
        )]

    def spiegazioni(self, request, kwargs):
        from . import views

        return [
            *_spiegazioni_stati(),
            Spiegazione("Tocca a te", "I tuoi ticket che il tecnico ha segnato come risolti: aspettano la tua "
                        "conferma o la riapertura."),
            Spiegazione("Conclusi", "Ticket chiusi o annullati. La pagina mostra gli ultimi; «Mostra tutti →» "
                        "apre l'elenco intero.", f"gli ultimi {views.MIEI_CONCLUSI_DEFAULT}"),
        ]


class PaginaElencoTicket(Pagina):
    rotte = ("tickets:elenco",)
    modulo = MODULO
    titolo = "Ticket"

    def puo_vedere(self, request, kwargs):
        from .views import puo_vedere_altri_ticket

        return bool(puo_vedere_altri_ticket(request))

    def stato(self, request, kwargs):
        from core.permessi import sistema_ruoli_attivo

        from . import views
        from .models import Ticket
        from .services import vista

        # Stesso perimetro di ``ticket_dashboard(sezione="tutti")``.
        qs = Ticket.objects.all()
        is_admin = _e_admin(request)
        if sistema_ruoli_attivo() and not is_admin:
            qs = qs.filter(views.filtro_ticket_visibili(request))
        elif not (is_admin or _gestisce(request) or request.user.is_superuser):
            _name, email, legacy_id = views._legacy_identity(request)
            qs = qs.filter(views.q_ticket_propri(request.user, legacy_id, email))
        conclusi = qs.filter(stato__in=vista.STATI_CONCLUSI).count()
        aperti = qs.exclude(stato__in=vista.STATI_CONCLUSI).count()
        return [
            f"Ticket che il tuo ruolo vede: {aperti} aperti, {conclusi} conclusi.",
            "Su quelli aperti da altri hai la sola lettura.",
        ]

    def spiegazioni(self, request, kwargs):
        from . import views

        return [
            *_spiegazioni_stati(),
            Spiegazione("Aperti", "Tutti i ticket non ancora chiusi né annullati, compresi i risolti in attesa di "
                        "conferma. L'elenco è a pagine.", f"{views.ELENCO_PER_PAGINA} righe per pagina"),
        ]


class PaginaGestioneTicket(Pagina):
    rotte = ("tickets:gestione_list",)
    modulo = MODULO
    titolo = "Gestione ticket"

    def puo_vedere(self, request, kwargs):
        return _gestisce(request)

    def _dati(self, request) -> dict:
        from django.db.models import Q
        from django.utils import timezone

        from . import views
        from .models import PrioritaTicket, StatoTicket as S, StatoValidazioneAllegato, Ticket, TicketAllegato
        from .models import TipoTicket
        from .services.stato import STATI_APERTI

        # Solo i tipi che la persona gestisce, come nella vista.
        is_admin = _e_admin(request)
        tipi = [t for t in (TipoTicket.IT, TipoTicket.MAN) if is_admin or views._can_manage_tickets(request, t)]
        qs = Ticket.objects.filter(tipo__in=tipi)
        nome, email, _legacy = views._legacy_identity(request)
        adesso = timezone.now()
        # Stessa etichetta di scadenza della bacheca: «r» = scaduta o entro SCADENZA_ROSSA_ORE.
        da_guardare = qs.filter(stato__in=(S.APERTA, S.IN_CARICO)).only(
            "stato", "assegnato_a", "delegato_fornitore", "categoria", "created_at",
        )[:MAX_APERTI_SLA]
        return {
            "tipi": tipi,
            "aperte": qs.filter(stato=S.APERTA).count(),
            "in_carico": qs.filter(stato=S.IN_CARICO).count(),
            "in_attesa": qs.filter(stato=S.IN_ATTESA).count(),
            "risolti": qs.filter(stato=S.RISOLTO).count(),
            "urgenti": qs.filter(priorita=PrioritaTicket.URGENTE, stato__in=views.STATI_ATTIVI_KPI).count(),
            "liberi": qs.filter(Q(stato__in=STATI_APERTI, assegnato_a="", delegato_fornitore__isnull=True)).count(),
            "miei": qs.filter(Q(stato__in=STATI_APERTI) & views._q_miei(nome, email)).count(),
            "critici": sum(1 for t in da_guardare if views._etichetta_scadenza(t, adesso)[1] == "r"),
            "allegati": TicketAllegato.objects.filter(
                stato_validazione=StatoValidazioneAllegato.DA_VALIDARE, ticket__tipo__in=tipi,
            ).values("ticket_id").distinct().count(),
        }

    def stato(self, request, kwargs):
        from . import views
        from .models import StatoTicket as S

        d = self._dati(request)
        if not d["tipi"]:
            return []
        righe = [
            f"Tipi che gestisci: {', '.join(d['tipi'])}.",
            f"{S.APERTA.label}: {d['aperte']}. {S.IN_CARICO.label}: {d['in_carico']}. {S.IN_ATTESA.label}: "
            f"{d['in_attesa']}. Risolti da confermare: {d['risolti']}.",
            f"Non assegnati: {d['liberi']}. Assegnati a te e ancora aperti: {d['miei']}. Urgenti aperti: "
            f"{d['urgenti']}.",
            f"Scaduti o in scadenza (meno di {views.SCADENZA_ROSSA_ORE} h): {d['critici']}.",
        ]
        if d["allegati"]:
            righe.append(f"Ticket con allegati da validare: {d['allegati']}.")
        return righe

    def passi(self, request, kwargs):
        from . import views

        d = self._dati(request)
        if not d["tipi"]:
            return []
        base = reverse("tickets:gestione_list")
        passi = []
        if d["critici"]:
            passi.append(Passo(
                testo=f"{_plurale(d['critici'], 'ticket ha', 'ticket hanno')} la scadenza superata o a meno di "
                      f"{views.SCADENZA_ROSSA_ORE} ore.",
                aiuto="In bacheca ogni colonna è ordinata per scadenza: in alto quello che scade prima.",
                livello="danger", pulsante="▦ Bacheca", azione="url", bersaglio=f"{base}?mostra=bacheca&tipo=TUTTI",
            ))
        if d["liberi"]:
            passi.append(Passo(
                testo=f"{_plurale(d['liberi'], 'ticket aspetta', 'ticket aspettano')} un tecnico.",
                aiuto="«Prendo io» sulla riga lo assegna a te e avvisa chi l'ha aperto.",
                livello="warn", pulsante="Prendo io", azione="url", bersaglio=f"{base}?tipo=TUTTI&vista=liberi",
            ))
        if d["allegati"]:
            passi.append(Passo(
                testo=f"{_plurale(d['allegati'], 'ticket ha', 'ticket hanno')} allegati da validare.",
                aiuto="Apri il ticket e valida o rifiuta ogni allegato.",
                livello="info", pulsante="Ticket con allegati da validare", azione="url",
                bersaglio=f"{base}?tipo=TUTTI&allegati=da_validare",
            ))
        if d["miei"]:
            passi.append(Passo(
                testo=f"Hai {_plurale(d['miei'], 'ticket assegnato', 'ticket assegnati')} ancora da chiudere.",
                aiuto="«Risolvi» apre la scheda per registrare l'intervento; la chiusura la conferma poi chi ha "
                      "aperto il ticket.",
                livello="info", pulsante="Risolvi", azione="url", bersaglio=f"{base}?tipo=TUTTI&vista=miei",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from . import sla, views
        from .escalation_config import get_escalation_config

        inizio, fine = sla.orario_sla()
        esc = get_escalation_config()
        return [
            *_spiegazioni_stati(),
            Spiegazione("Scadenza SLA", "Ogni categoria ha le sue ore per la presa in carico e per la risoluzione "
                        "(Impostazioni ticket). Le ore contano solo in orario di lavoro, da lunedì a venerdì, "
                        "festivi e chiusure esclusi.", f"orario di lavoro {inizio}-{fine}"),
            Spiegazione("Scadute o in scadenza", "Ticket con la scadenza già superata o vicina: etichetta rossa. "
                        "Arancione quando manca poco di più.",
                        f"rossa sotto {views.SCADENZA_ROSSA_ORE} ore, arancione sotto "
                        f"{views.SCADENZA_ARANCIO_ORE} ore"),
            Spiegazione("Da prendere", "Ticket aperti senza un tecnico né una ditta esterna: la scadenza che conta "
                        "è quella di presa in carico."),
            Spiegazione("Non assegnati", "La vista dell'elenco con i ticket ancora aperti senza tecnico né ditta "
                        "esterna: su ogni riga c'è «Prendo io»."),
            Spiegazione("Da confermare", "Ticket risolti dal tecnico che aspettano la conferma di chi li ha aperti: "
                        "non c'è più niente da fare per il team."),
            Spiegazione("Promemoria SLA scaduto", "Quando una scadenza passa parte un promemoria, poi un richiamo "
                        "finché il ticket resta aperto.", f"un richiamo ogni {sla.RICHIAMO_GIORNI} giorni"),
            Spiegazione("Urgenti non assegnati", "Resoconto via mail dei ticket urgenti (o che incidono sulla "
                        "sicurezza) ancora aperti e senza tecnico da troppe ore.",
                        f"oltre {esc['soglia_ore']} ore; resoconto {'acceso' if esc['attivo'] else 'spento'}, "
                        f"alle {esc['ora_invio']}:00, {esc['cadenza_label'].lower()}"),
            Spiegazione("Tempo medio di presa in carico", "Quanto passa in media dall'apertura a quando un tecnico "
                        "prende il ticket.", f"calcolato sugli ultimi {views.PRESA_MEDIA_GIORNI} giorni"),
        ]


def _scenario_risolto_da_confermare(request) -> dict:
    """Un ticket IT di chi guarda, risolto dal tecnico: aspetta la sua conferma."""
    from .models import StatoTicket, Ticket, TipoTicket

    Ticket.objects.create(
        numero_ticket="IT-PROVA-0001", tipo=TipoTicket.IT, titolo="Prova guida dinamica",
        descrizione="Ticket di prova", categoria="", stato=StatoTicket.RISOLTO,
        richiedente_nome="Utente di prova", richiedente_email="guida.eval@example.com",
        richiedente_user=request.user,
    )
    return {}


def _scenario_in_corso(request) -> dict:
    """Un ticket IT di chi guarda ancora aperto: non c'è niente da fare, si aspetta il tecnico."""
    from .models import StatoTicket, Ticket, TipoTicket

    Ticket.objects.create(
        numero_ticket="IT-PROVA-0002", tipo=TipoTicket.IT, titolo="Prova guida dinamica",
        descrizione="Ticket di prova", categoria="", stato=StatoTicket.APERTA,
        richiedente_nome="Utente di prova", richiedente_email="guida.eval@example.com",
        richiedente_user=request.user,
    )
    return {}


# Scenari sintetici per ``ai_eval --guida``: righe di prova dentro una transazione che viene annullata.
SCENARI = {"risolto_da_confermare": _scenario_risolto_da_confermare, "in_corso": _scenario_in_corso}

PAGINE = [PaginaMieiTicket(), PaginaElencoTicket(), PaginaGestioneTicket()]

COMANDI = [
    Comando("ticket aprire apro apri nuovo computer stampante rete posta programma informatica assistenza",
            "+ Ticket IT", "Ticket › I miei ticket", "tickets:nuovo", query="?tipo=IT", permesso=_apre_it),
    Comando("ticket aprire apro apri nuovo manutenzione guasto guasti macchina macchinario rotto rotta riparare "
            "riparazione fermo", "+ Ticket Manutenzione", "Ticket › I miei ticket", "tickets:nuovo",
            query="?tipo=MAN", permesso=_apre_man),
    Comando("ticket confermare confermo conferma risolto risolti funziona sistemato chiudere chiudo",
            "✓ Sì, funziona: chiudi", "Ticket › I miei ticket › Tocca a te", "tickets:dashboard"),
    Comando("ticket riaprire riapro problema ancora risolto tornato", "No, c'è ancora il problema",
            "Ticket › I miei ticket › Tocca a te", "tickets:dashboard"),
    Comando("ticket prendere prendo carico assegnare assegnarmi libero liberi assegnati", "Prendo io",
            "Ticket › Gestione ticket › Non assegnati", "tickets:gestione_list", query="?vista=liberi",
            permesso=_gestisce, chi=CHI_GESTISCE),
    Comando("ticket risolvere risolvo intervento registrare lavorazione tecnico", "Risolvi",
            "Ticket › Gestione ticket › I miei", "tickets:gestione_list", query="?vista=miei",
            permesso=_gestisce, chi=CHI_GESTISCE),
    Comando("ticket bacheca scadenza scadenze scaduti sla vedere colonne", "▦ Bacheca", "Ticket › Gestione ticket",
            "tickets:gestione_list", query="?mostra=bacheca", permesso=_gestisce, chi=CHI_GESTISCE),
    Comando("ticket impostazioni categorie categoria sla orario configurare", "Impostazioni",
            "Ticket › Impostazioni", "tickets:impostazioni", permesso=_impostazioni),
]
