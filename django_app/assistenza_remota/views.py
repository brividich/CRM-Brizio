"""Pagine ed endpoint dell'assistenza remota.

- ``richiesta/…``: il pulsante. Esente da login (sta anche nella pagina di login) ma con CSRF, solo da LAN/VPN,
  solo la propria richiesta (nessun id nell'indirizzo).
- ``client/…``: i due script. Solo POST (HTTPS imposto da IIS), autenticati dal token monouso, stessa risposta per ogni errore.
- il resto: tecnici con permesso nominativo.
"""
from __future__ import annotations

import logging
from functools import wraps

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from core.audit import log_action
from core.net import client_ip

from . import limiti, segreti, servizio
from .models import RichiestaAssistenza
from .permessi import e_tecnico
from .rete import rete_ammessa

logger = logging.getLogger(__name__)
MODULO = "assistenza_remota"
Stato = RichiestaAssistenza.Stato

FUORI_RETE = "L'assistenza remota funziona solo dalla rete aziendale o dalla VPN. Collega la VPN e riprova."
NON_DISPONIBILE = "L'assistenza remota non è disponibile. Chiama l'ufficio IT."
IN_RITARDO = (
    "Il programma di assistenza non ha risposto. Se il browser ha chiesto di aprire «CNHub Assistenza», premi "
    "«Apri». Se non è comparso niente, premi «Riprova»; se succede ancora, chiama l'ufficio IT."
)


def attiva() -> bool:
    return bool(getattr(settings, "ASSISTENZA_REMOTA_ATTIVA", False))


def _errore(testo: str, status: int) -> JsonResponse:
    return JsonResponse({"ok": False, "errore": testo}, status=status)


def _audit(request, azione: str, richiesta, **altro) -> None:
    dettaglio = {
        "richiedente": richiesta.richiedente_nome or "non verificato (senza login)",
        "utente_windows": richiesta.utente_windows, "pc": richiesta.nome_pc, "ip": client_ip(request) or "", **altro,
    }
    log_action(request, azione, MODULO, dettaglio, oggetto=richiesta)


# ── pulsante ──────────────────────────────────────────────────────────────────

def _superficie_pubblica(view):
    """Interruttore e rete, prima di toccare database e sessione. Da anonimi fuori rete la pagina non esiste."""

    @never_cache
    @csrf_protect
    @wraps(view)
    def involucro(request, *args, **kwargs):
        if not attiva():
            return _errore(NON_DISPONIBILE, 404)
        if not rete_ammessa(request):
            if request.user.is_authenticated:
                return _errore(FUORI_RETE, 403)
            return _errore(NON_DISPONIBILE, 404)
        if getattr(request, "impersonation_active", False):
            return _errore("Stai vedendo il portale come un'altra persona: esci e riprova.", 403)
        return view(request, *args, **kwargs)

    return involucro


def _stato_json(request, richiesta, **altro) -> dict:
    if richiesta is None:
        return {"ok": True, "aperta": False, "stato": "", "titolo": "", "testo": "", **altro}
    titolo, testo = richiesta.get_stato_display(), ""
    in_ritardo = False
    if richiesta.stato == Stato.IN_ATTESA_CLIENT:
        in_ritardo = timezone.now() - richiesta.creata_il >= servizio.RITARDO_SCRIPT
        testo = IN_RITARDO if in_ritardo else "Sto preparando il collegamento su questo PC."
    elif richiesta.stato == Stato.PRONTA:
        testo = "L'ufficio IT è stato avvisato. Lascia aperta la finestra «Assistenza remota di Windows»."
    elif richiesta.stato == Stato.PRESA_IN_CARICO:
        chi = richiesta.operatore_nome if request.user.is_authenticated else ""
        titolo = f"Presa in carico da {chi}" if chi else "Presa in carico da un tecnico"
        testo = "Quando Windows chiede se consentire il collegamento, premi «Sì»."
    else:
        testo = richiesta.motivo
    return {
        "ok": True, "aperta": richiesta.aperta, "stato": richiesta.stato, "titolo": titolo, "testo": testo,
        "in_ritardo": in_ritardo, "annullabile": richiesta.stato in (Stato.IN_ATTESA_CLIENT, Stato.PRONTA), **altro,
    }


@_superficie_pubblica
@require_POST
@sensitive_variables("token")
def richiedi(request):
    if not segreti.cifratura_pronta():
        logger.error("Assistenza remota: DOCUMENT_ENCRYPTION_KEY mancante o non valida, richieste rifiutate")
        return _errore(NON_DISPONIBILE, 503)
    ip = client_ip(request)
    attuale = servizio.richiesta_corrente(request)
    if attuale is not None and attuale.aperta:
        return JsonResponse(_stato_json(request, attuale))
    utente = request.user if request.user.is_authenticated else None
    if limiti.troppe_richieste(utente=utente, ip=ip):
        return _errore("Troppe richieste in poco tempo. Aspetta qualche minuto o chiama l'ufficio IT.", 429)
    richiesta, token = servizio.crea(request, ip=ip)
    if not token:
        return JsonResponse(_stato_json(request, richiesta))
    _audit(request, "assistenza_richiesta", richiesta)
    return JsonResponse(_stato_json(request, richiesta, apri=f"cnassist:{token}"))


@_superficie_pubblica
@require_GET
def stato(request):
    return JsonResponse(_stato_json(request, servizio.richiesta_corrente(request)))


@_superficie_pubblica
@require_POST
def annulla(request):
    richiesta = servizio.richiesta_corrente(request)
    if richiesta is not None and servizio.annulla(richiesta):
        _audit(request, "assistenza_annullata", richiesta)
        richiesta.refresh_from_db()
    return JsonResponse(_stato_json(request, richiesta))


# ── script ────────────────────────────────────────────────────────────────────

def _rifiuto() -> JsonResponse:
    return _errore("Richiesta non valida o scaduta.", 403)


def _endpoint_script(view):
    # CSRF non serve: nessuna sessione, autentica il token monouso nel corpo della richiesta.
    @csrf_exempt
    @never_cache
    @sensitive_post_parameters()
    @sensitive_variables()
    @wraps(view)
    def involucro(request, *args, **kwargs):
        if request.method != "POST":
            return _errore("Metodo non ammesso.", 405)
        # HTTPS lo impone IIS (regola «AssistenzaRemotaSoloHttps»): dietro Waitress ``request.is_secure()`` è
        # sempre falso, quindi qui il controllo rifiuterebbe tutti.
        if not attiva() or not rete_ammessa(request):
            logger.warning("Assistenza remota: %s rifiutata (servizio spento o rete non ammessa)", view.__name__)
            return _rifiuto()
        if limiti.troppe_chiamate_script(client_ip(request)):
            return _errore("Troppe chiamate.", 429)
        try:
            return view(request, *args, **kwargs)
        except servizio.RichiestaNonValida as exc:
            # Il motivo resta nel log, senza valori: allo script si risponde sempre nello stesso modo.
            logger.warning("Assistenza remota: %s rifiutata (%s)", view.__name__, exc or "token errato, usato o scaduto")
            return _rifiuto()
        except Exception as exc:
            # Niente traceback: fra le variabili ci sono token e codice.
            logger.error("Assistenza remota: errore in %s (%s)", view.__name__, type(exc).__name__)
            return _errore("Errore del portale.", 500)

    return involucro


@_endpoint_script
def client_pronta(request):
    dati = request.POST
    try:
        richiesta = servizio.completa_invito(
            token=dati.get("token", ""), codice=dati.get("codice", ""), nome_pc=dati.get("nome_pc", ""),
            nome_file=dati.get("nome_file", ""), utente=dati.get("utente", ""))
    except servizio.PcGiaInUso:
        return _errore(servizio.DOPPIA, 409)
    _audit(request, "assistenza_pronta", richiesta)
    return JsonResponse({"ok": True})


@_endpoint_script
def client_tecnico(request):
    richiesta, codice = servizio.ritira_codice(request.POST.get("token", ""))
    _audit(request, "assistenza_collegamento", richiesta, operatore=richiesta.operatore_nome)
    return JsonResponse({"ok": True, "nome_file": richiesta.nome_file, "codice": codice})


# ── tecnici ───────────────────────────────────────────────────────────────────

def _solo_tecnici(view):
    @never_cache
    @wraps(view)
    def involucro(request, *args, **kwargs):
        if not e_tecnico(request):
            if request.method == "GET" and not request.headers.get("HX-Request"):
                return render(request, "assistenza_remota/pages/negato.html", status=403)
            return _errore("Permessi insufficienti.", 403)
        return view(request, *args, **kwargs)

    return involucro


def _elenco(request) -> dict:
    servizio.scadi_passate()
    tutte = RichiestaAssistenza.objects.select_related("operatore")
    try:
        evidenzia = int(request.GET.get("richiesta", ""))
    except ValueError:
        evidenzia = 0
    return {
        "aperte": tutte.filter(stato__in=(Stato.PRONTA, Stato.PRESA_IN_CARICO)).order_by("creata_il"),
        "concluse": tutte.exclude(stato__in=RichiestaAssistenza.STATI_APERTI).order_by("-chiusa_il")[:10],
        "evidenzia": evidenzia,
    }


@_solo_tecnici
@require_GET
def lista(request):
    return render(request, "assistenza_remota/pages/lista.html", {
        **_elenco(request), "attiva": attiva(), "in_rete": rete_ammessa(request)})


@_solo_tecnici
@require_GET
def tabella(request):
    return render(request, "assistenza_remota/components/tabella.html", _elenco(request))


@_solo_tecnici
@require_POST
@sensitive_variables("token")
def collegati(request, pk: int):
    if not attiva():
        return _errore(NON_DISPONIBILE, 404)
    if not rete_ammessa(request):
        return _errore(FUORI_RETE, 403)
    try:
        richiesta, token = servizio.prendi_in_carico(pk, request.user)
    except servizio.NonDisponibile as exc:
        return _errore(str(exc), 409)
    _audit(request, "assistenza_presa_in_carico", richiesta, operatore=richiesta.operatore_nome)
    return JsonResponse({"ok": True, "apri": f"cnassist-tech:{token}"})


@_solo_tecnici
@require_POST
def chiudi(request, pk: int):
    if not servizio.chiudi(pk, request.user):
        return _errore("Può chiuderla solo chi l'ha presa in carico.", 409)
    richiesta = RichiestaAssistenza.objects.get(pk=pk)
    _audit(request, "assistenza_chiusa", richiesta, operatore=richiesta.operatore_nome)
    return JsonResponse({"ok": True})
