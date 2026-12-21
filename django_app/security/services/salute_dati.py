"""Impostazioni › «Fonti dei dati»: una riga per fonte (la pagina le raggruppa per sistema: ``fonti.py``), da dove arrivano i dati del SOC e se arrivano.

Unisce in una riga per fonte quello che prima stava su quattro pagine, senza ricalcolare niente:

- **letture automatiche e lavori pianificati**, la coda dei lavori e il raccoglitore: ``battito.stato()``;
- **caselle mail**: ``source_heartbeat.source_status_rows()`` (stessa regola delle «sorgenti in ritardo»);
- **carica report**: i file caricati a mano (``SecuritySourceFile``) in coda o in errore;
- **fonti del Registro accessi**: ``registro_log.letture.righe()`` (risponde, calo, ritardo, registro del server) e la
  lettura di file, stampe e USB (``registro_log.file_ads.salute()``, solo numeri), solo per chi può consultare il registro;
- **server dell'assistente AI**: ``ai_raggiungibile()``, una prova HTTP di pochi secondi tenuta 5 minuti in cache.

Ogni riga ha un esito su quattro livelli (``ko``, ``attenzione``, ``ok``, ``spenta``) e il link alla pagina
con il dettaglio. I numeri dei chip vengono da :func:`conteggi` sulle stesse righe.
"""
from __future__ import annotations

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

KO, ATTENZIONE, OK, SPENTA = "ko", "attenzione", "ok", "spenta"
ESITI = {KO: "Da sistemare", ATTENZIONE: "Da guardare", OK: "Regolare", SPENTA: "Spenta"}
BADGE = {KO: "critical", ATTENZIONE: "warning", OK: "ok", SPENTA: ""}
ORDINE = {KO: 0, ATTENZIONE: 1, OK: 2, SPENTA: 3}
# toni del Battito → esito della tabella
_DA_BATTITO = {"ko": KO, "ritardo": KO, "warn": ATTENZIONE, "mai": ATTENZIONE, "ok": OK, "run": OK, "idle": OK, "spenta": SPENTA}
GIORNI_CARICA = 7
FILTRI = (("", "Tutte"), ("da_guardare", "Da sistemare o guardare"), (SPENTA, "Spente"))


def _riga(tipo, nome, esito, frase, *, ultimo=None, prossimo=None, url="", gruppo="", codice=""):
    return {"tipo": tipo, "nome": nome, "esito": esito, "esito_label": ESITI[esito], "badge": BADGE[esito], "frase": frase,
            "ultimo": ultimo, "prossimo": prossimo, "url": url, "gruppo": gruppo, "codice": codice}


def _da_battito() -> list[dict]:
    from security.services import battito

    stato = battito.stato()
    url_battito = reverse("security:salute_dati") + "?scheda=battito"
    url_letture = reverse("security:salute_dati")
    righe = [_riga("Processo", "Coda dei lavori (qcluster)", _DA_BATTITO.get(stato["coda"]["tono"], ATTENZIONE), stato["coda"]["frase"],
                   ultimo=stato["coda"].get("ultimo"), url=url_battito)]
    if stato["raccoglitore"]:
        r = stato["raccoglitore"]
        righe.append(_riga("Processo", "Raccoglitore del Registro accessi", _DA_BATTITO.get(r["tono"], ATTENZIONE), r["frase"],
                           ultimo=r["at"], url=url_battito + "#bt-raccoglitore"))
    for gruppo in stato["gruppi"]:
        for c in gruppo["componenti"]:
            lettura = c["tipo"] == "lettura"
            ultimo = c["ultimo"].avviata_il if c.get("ultimo") else c.get("ultimo_quando")
            righe.append(_riga("Lettura automatica" if lettura else "Lavoro pianificato", c["nome"], _DA_BATTITO.get(c["tono"], ATTENZIONE),
                               c["frase"], ultimo=ultimo, prossimo=c.get("prossimo"), gruppo=gruppo["nome"], codice=c["codice"] if lettura else "",
                               url=f"{url_letture}#lettura-{c['codice']}" if lettura else f"{url_battito}#bt-{c['codice']}"))
    return righe


def _caselle() -> list[dict]:
    from security.models import SecurityMailboxSource
    from security.services.source_heartbeat import source_status_rows

    esiti = {"ok": OK, "high": KO, "warning": ATTENZIONE}
    codici = dict(SecurityMailboxSource.objects.values_list("pk", "code"))
    righe = []
    for r in source_status_rows():
        frase = r["label"] + (f" (attesa ogni {r['expected_every_hours']} ore)" if r["expected_every_hours"] else " (nessuna attesa impostata)")
        righe.append(_riga("Casella mail", r["name"], esiti.get(r["state"], ATTENZIONE), frase + ".",
                           ultimo=r["last_report_at"] or r["last_run_at"],
                           url=reverse("security:admin_mailbox_source_detail", args=[codici[r["id"]]])))
    for nome, codice in SecurityMailboxSource.objects.filter(enabled=False).order_by("name").values_list("name", "code"):
        righe.append(_riga("Casella mail", nome, SPENTA, "Disattivata: non viene letta.",
                           url=reverse("security:admin_mailbox_source_detail", args=[codice])))
    return righe


def _carica_report(ora) -> dict:
    from security.models import ParseStatus, SecuritySourceFile

    recenti = SecuritySourceFile.objects.filter(uploaded_at__gte=ora - timedelta(days=GIORNI_CARICA))
    in_coda = SecuritySourceFile.objects.filter(parse_status=ParseStatus.PENDING).count()
    errori = recenti.filter(parse_status=ParseStatus.FAILED).count()
    ultimo = SecuritySourceFile.objects.order_by("-uploaded_at").values_list("uploaded_at", flat=True).first()
    if errori:
        esito, frase = ATTENZIONE, f"{errori} file non letti negli ultimi {GIORNI_CARICA} giorni."
    elif in_coda:
        esito, frase = ATTENZIONE, f"{in_coda} file in attesa di lettura."
    elif ultimo is None:
        esito, frase = SPENTA, "Nessun file caricato a mano."
    else:
        esito, frase = OK, "Tutti i file caricati sono stati letti."
    url = reverse("security:inbox") + (f"?stato={ParseStatus.FAILED}" if errori else f"?stato={ParseStatus.PENDING}" if in_coda else "")
    return _riga("Carica report", "Report caricati a mano", esito, frase, ultimo=ultimo, url=url)


def _registro() -> list[dict]:
    from registro_log import file_ads, letture

    righe = []
    esiti = {"ok": OK, "attenzione": ATTENZIONE, "ko": KO}
    for r in letture.righe():
        url = reverse("security:registro_log_fonti") + ("#letture" if r["avvisi"] else f"?modifica={r['fonte'].pk}#fonti")
        frase = " ".join(r["avvisi"]) if r["avvisi"] else r["frase"]
        righe.append(_riga("Fonte del registro", f"{r['nome']} · {r['tipo']}", esiti[r["esito"]], frase,
                           ultimo=r["ultimo_evento"] or r["ultima_lettura"], url=url))
    url_ads = reverse("security:registro_log_file_ads") + "#salute"
    for r in file_ads.salute():
        esito = OK if r["stato"] == "ok" else (ATTENZIONE if r["stato"] == "mai" else KO)
        righe.append(_riga("File, stampe e USB", f"{r['nome']} · {', '.join(r['accesi'])}", esito,
                           f"{r['frase']} {r['n24']} righe nelle ultime 24 ore.", ultimo=r["ultimo_evento"], url=url_ads))
    return righe


AI_CACHE = "salute_dati.ai"
AI_SECONDI = 3


def ai_raggiungibile() -> dict | None:
    """Il server dell'assistente AI risponde? ``{"ok", "frase", "url"}``, None se l'assistente non è configurato.

    Una GET a ``/api/tags`` (Ollama) o ``/v1/models`` (API compatibile OpenAI) di ``AI_SECONDI`` secondi, in cache 5 minuti.
    """
    from django.conf import settings
    from django.core.cache import cache

    base = str(getattr(settings, "OLLAMA_BASE_URL", "") or "").strip().rstrip("/")
    if not base:
        return None
    esito = cache.get(AI_CACHE)
    if esito is None:
        import requests

        provider = str(getattr(settings, "OLLAMA_API_PROVIDER", "ollama") or "ollama").strip().lower()
        percorso = "/api/tags" if provider == "ollama" else "/v1/models"
        try:
            r = requests.get(base + percorso, timeout=AI_SECONDI)
            esito = {"ok": r.status_code < 400, "frase": "Risponde." if r.status_code < 400 else f"Ha risposto {r.status_code}."}
        except requests.RequestException as exc:
            esito = {"ok": False, "frase": f"Non risponde entro {AI_SECONDI} secondi ({type(exc).__name__}): "
                                           "l'assistente e la ricerca nei documenti non funzionano."}
        esito["quando"] = timezone.now()
        cache.set(AI_CACHE, esito, 300)
    return esito


def _server_ai() -> list[dict]:
    esito = ai_raggiungibile()
    if esito is None:
        return []
    return [_riga("Processo", "Server dell'assistente AI", OK if esito["ok"] else KO, esito["frase"], ultimo=esito.get("quando"))]


def righe(*, con_registro: bool = False, ora=None) -> list[dict]:
    """Tutte le fonti del SOC, una riga ciascuna: prima quelle da sistemare, poi da guardare, regolari, spente."""
    ora = ora or timezone.now()
    out = _da_battito() + _caselle() + [_carica_report(ora)]
    try:
        out += _server_ai()
    except Exception:  # noqa: BLE001 - una riga in meno, mai la pagina
        pass
    if con_registro:
        out += _registro()
    out.sort(key=lambda r: ORDINE[r["esito"]])  # sort stabile: dentro lo stesso esito resta l'ordine delle fonti
    return out


def filtra(elenco: list[dict], filtro: str = "") -> list[dict]:
    if filtro == "da_guardare":
        return [r for r in elenco if r["esito"] in (KO, ATTENZIONE)]
    if filtro == SPENTA:
        return [r for r in elenco if r["esito"] == SPENTA]
    return list(elenco)


def conteggi(elenco: list[dict]) -> dict:
    """Numeri dei chip e del riepilogo: ognuno conta le righe che il filtro mostra."""
    out = {codice: len(filtra(elenco, codice)) for codice, _l in FILTRI}
    out.update({esito: sum(1 for r in elenco if r["esito"] == esito) for esito in ESITI})
    out["totale"] = len(elenco)
    return out
