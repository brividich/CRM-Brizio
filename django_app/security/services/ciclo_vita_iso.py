"""Ciclo di vita dei dispositivi verso ISO/IEC 27001:2022 (si appoggia a ``ciclo_vita_pc``).

* **Restituzione** (A.5.11): chi ha lasciato l'azienda (data di cessazione nell'anagrafica aziendale) e ha ancora un
  dispositivo assegnato nel registro, o un dispositivo Intune attivo a suo nome. Si registra la riconsegna con il
  verbale da firmare; il dispositivo va in magazzino, da riassegnare previa reinizializzazione o in dismissione.
* **Smarrito o rubato** (A.8.1, A.5.24-26): un incidente del SOC (categoria «evento fisico») e la checklist di
  contenimento che si spunta dalle fonti (Entra, AD, Intune) o a mano; si annota se il disco era cifrato e se la
  chiave BitLocker era in Entra (per valutare la violazione di dati personali).
* **Riesame periodico dell'inventario** (A.5.9): fotografia delle anomalie del Ciclo di vita con l'esito scritto da chi
  lo fa e l'impronta SHA-256; scade dopo ``RIESAME_GIORNI``.
* **RENTRI**: il formulario RAEE di una dismissione cercato nel registro dei rifiuti (carichi/scarichi non annullati).
* **Fornitori**: chi cancella i dati o smaltisce per conto dell'azienda deve avere un contratto valido (A.5.19-22).
* **Consegna** (A.5.10, A.6.2): verbale con la presa visione del regolamento sull'uso degli strumenti informatici;
  la scansione del verbale firmato si carica con l'impronta SHA-256 e finché manca la consegna è «da firmare».
* **Amministratori locali** (A.8.2): chi è stato aggiunto al gruppo Administrators di un PC (eventi 4732/4733 del
  Registro accessi) fuori dall'elenco degli ammessi.
* **Supporti rimovibili** (A.7.10): criterio dichiarato, chiavette cifrate in Entra, numero dei PC con chiavette
  (mai quali: gli eventi USB sono dati riservati del Registro accessi).
* **OneDrive** (A.8.13): i dati dell'utente principale del PC sono su OneDrive (report di utilizzo di Microsoft 365).
* **Fine vita** (A.7.13, riesame): PC oltre la vita utile (``ciclo_vita.vita_utile_anni`` dalla data di acquisto), con
  la garanzia scaduta e quanti arrivano a fine vita anno per anno, per pianificare sostituzioni e budget.
* **Conservazione**: le registrazioni chiuse si eliminano dopo ``ciclo_vita.conservazione_mesi`` (12 di serie).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

RIESAME_GIORNI = 92  # un trimestre
RESTITUZIONE_TOLLERANZA_GIORNI = 7  # dopo la cessazione: oltre, il controllo ISO A.5.11 è non conforme


def _norm_nome(testo: str) -> str:
    return " ".join(str(testo or "").casefold().split())


def _tipi_dispositivo():
    from assets.models import Asset

    return (Asset.TYPE_PC, Asset.TYPE_NOTEBOOK)


# --- Restituzione (A.5.11) ------------------------------------------------------------------------

def cessati(oggi: date | None = None) -> dict[int, dict]:
    """{id anagrafica: {"nome", "cessato_il", "utente_id"}} delle persone con la data di cessazione passata."""
    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_models import AnagraficaDipendente

    oggi = oggi or timezone.localdate()
    date_cess = dict(DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=False, data_cessazione__lte=oggi)
                     .values_list("legacy_anagrafica_id", "data_cessazione"))
    out = {}
    for a in AnagraficaDipendente.objects.filter(pk__in=list(date_cess)):
        nome = f"{(a.nome or '').strip().title()} {(a.cognome or '').strip().title()}".strip() or str(a)
        out[a.pk] = {"nome": nome, "cessato_il": date_cess[a.pk], "utente_id": getattr(a, "utente_id", None)}
    return out


def da_restituire(oggi: date | None = None) -> list[dict]:
    """Dispositivi ancora assegnati a chi ha lasciato l'azienda: dall'assegnatario dell'asset (utente o nome) o dall'utente
    principale di un dispositivo Intune attivo. Non contano quelli con una restituzione registrata dopo la cessazione."""
    from assets.models import Asset, DispositivoIntune
    from security.models import IdentitaAccount as I
    from security.models import RestituzionePc

    from .identita import titolare_di
    from .sostituzione_pc import intune_attivo

    oggi = oggi or timezone.localdate()
    persone = cessati(oggi)
    if not persone:
        return []
    per_utente = {p["utente_id"]: pid for pid, p in persone.items() if p["utente_id"]}
    per_nome: dict[str, list[int]] = {}
    for pid, p in persone.items():
        per_nome.setdefault(_norm_nome(p["nome"]), []).append(pid)
    restituiti = {}
    for r in RestituzionePc.objects.exclude(asset_id=None).values("asset_id", "restituito_il"):
        restituiti[r["asset_id"]] = max(restituiti.get(r["asset_id"], r["restituito_il"]), r["restituito_il"])

    out, visti = [], set()

    def aggiungi(asset, pid, fonte, intune=None):
        p = persone[pid]
        if asset is not None:
            if asset.pk in visti or restituiti.get(asset.pk, date.min) >= p["cessato_il"]:
                return
            visti.add(asset.pk)
        out.append({"chiave": f"asset{asset.pk}" if asset is not None else f"intune{intune.pk}", "asset": asset, "intune": intune,
                    "persona_id": pid, "persona": p["nome"], "cessato_il": p["cessato_il"], "fonte": fonte,
                    "giorni": (oggi - p["cessato_il"]).days})

    for a in Asset.objects.filter(status=Asset.STATUS_IN_USE).exclude(asset_type__in=("PRODOTTO_CHIMICO",)).order_by("name"):
        pid = per_utente.get(a.assigned_legacy_user_id) if a.assigned_legacy_user_id else None
        fonte = "assegnatario dell'asset"
        if pid is None and (a.assignment_to or "").strip():
            trovati = per_nome.get(_norm_nome(a.assignment_to), [])
            pid = trovati[0] if len(trovati) == 1 else None
        if pid is not None:
            aggiungi(a, pid, fonte)
    for d in DispositivoIntune.objects.filter(presente=True).exclude(utente_upn="").select_related("asset"):
        if not intune_attivo(d) or (d.asset_id and d.asset_id in visti):
            continue
        r = titolare_di(I.TIPO_M365, d.utente_upn)
        if r is not None and r.titolare == I.TITOLARE_PERSONA and r.anagrafica_id in persone:
            aggiungi(d.asset, r.anagrafica_id, f"utente principale in Intune di «{d.nome}»", intune=d)
    out.sort(key=lambda x: (-x["giorni"], x["persona"]))
    return out


def registra_restituzione(asset, *, persona_id: int | None, persona: str, cessato_il, restituito_il: date, ricevuto_da: str,
                          condizioni: str = "", poi: str, utente: str = ""):
    """Riconsegna di un dispositivo: verbale, asset senza assegnatario e, a scelta, in magazzino, da riassegnare o in
    dismissione (si apre il ``DestinoPc``)."""
    from assets.models import Asset
    from security.models import DestinoPc
    from security.models import RestituzionePc as R

    from . import ciclo_vita_pc as cv

    if poi not in dict(R.POI):
        raise ValueError("Scegli dove va il dispositivo riconsegnato.")
    if not (ricevuto_da or "").strip():
        raise ValueError("Scrivi chi ha ricevuto il dispositivo.")
    if restituito_il > timezone.localdate():
        raise ValueError("La data della riconsegna non può essere nel futuro.")
    descr = f"#{asset.asset_tag} {asset.name}" if asset is not None else "Dispositivo senza asset"
    rest = R(asset=asset, descrizione=descr[:255], persona_id=persona_id, persona=(persona or "")[:200], cessato_il=cessato_il,
             restituito_il=restituito_il, ricevuto_da=ricevuto_da.strip()[:150], condizioni=(condizioni or "").strip()[:2000],
             poi=poi, registrato_da=(utente or "")[:150])
    if asset is not None:
        asset.assignment_to = ""
        asset.assigned_legacy_user_id = None
        asset.status = Asset.STATUS_IN_STOCK
        asset.notes = f"{(asset.notes or '').rstrip()}\n{restituito_il:%d/%m/%Y}: riconsegnato da {persona} a {ricevuto_da}.".strip()
        asset.save(update_fields=["assignment_to", "assigned_legacy_user_id", "status", "notes", "updated_at"])
        if poi in (R.POI_RIUSO, R.POI_CANCELLAZIONE) and not DestinoPc.objects.filter(asset=asset, chiuso_il__isnull=True, solo_disco=False).exists():
            rest.destino = cv.apri_a_mano(asset, stato=DestinoPc.RIUSO if poi == R.POI_RIUSO else DestinoPc.IN_ATTESA, utente=utente)
    rest.save()
    return rest


def verbale_restituzione_pdf(rest) -> bytes:
    from core.table_pdf import render_table_pdf

    a = rest.asset
    righe = [
        ["Dispositivo", rest.descrizione],
        ["Seriale", (a.serial_number or "—") if a else "—"],
        ["Modello", " ".join(x for x in ((a.manufacturer or ""), (a.model or "")) if x) or "—" if a else "—"],
        ["Riconsegnato da", rest.persona + (f" (cessato il {rest.cessato_il:%d/%m/%Y})" if rest.cessato_il else "")],
        ["Ricevuto da", rest.ricevuto_da],
        ["Data della riconsegna", f"{rest.restituito_il:%d/%m/%Y}"],
        ["Stato e accessori", rest.condizioni or "—"],
        ["Destinazione", rest.get_poi_display()],
        ["Registrato nel portale", f"{timezone.localtime(rest.registrato_il):%d/%m/%Y %H:%M} da {rest.registrato_da or '—'}"],
        ["Firma di chi riconsegna", "\n\n______________________________"],
        ["Firma di chi riceve", "\n\n______________________________"],
    ]
    return render_table_pdf(title="Verbale di riconsegna di un dispositivo aziendale", headers=["Voce", "Valore"], rows=righe,
                            subtitle="ISO/IEC 27001:2022 A.5.11 · IDOR CN 02 · NOVICROM HUB",
                            landscape=False)  # verbale da firmare: sempre A4 verticale (n.16)


# --- Smarrito o rubato (A.8.1, A.5.24-26) ---------------------------------------------------------

def _intune_di(asset):
    from assets.models import DispositivoIntune

    if asset is None:
        return None
    return DispositivoIntune.objects.filter(asset=asset, presente=True).order_by("-ultima_sync").first()


def segnala_perso(asset, *, tipo: str, avvenuto_il: date, dove: str = "", note: str = "", user=None, utente: str = ""):
    """Apre l'incidente del SOC e la scheda di contenimento. Il disco cifrato e la chiave in Entra si fotografano subito:
    dicono se i dati sul dispositivo sono leggibili da chi lo trova (violazione di dati personali da valutare)."""
    from security.models import PcPerso as P
    from security.models import Severity

    from . import ciclo_vita_pc as cv
    from .incidents import create_incident

    if tipo not in dict(P.TIPI):
        raise ValueError("Indica se è smarrito o rubato.")
    if avvenuto_il > timezone.localdate():
        raise ValueError("La data non può essere nel futuro.")
    if P.objects.filter(asset=asset, chiuso_il__isnull=True).exists():
        raise ValueError(f"Per l'asset #{asset.asset_tag} c'è già una segnalazione aperta.")
    d = _intune_di(asset)
    cifrato = d.cifrato if d is not None else None
    chiavi = cv.chiavi_bitlocker()
    chiave = (d.entra_device_id in chiavi) if (d is not None and d.entra_device_id and chiavi is not None) else None
    leggibile = cifrato is not True
    etichetta = dict(P.TIPI)[tipo]
    descr = f"#{asset.asset_tag} {asset.name}"
    testo = [f"{etichetta} il {avvenuto_il:%d/%m/%Y}" + (f" ({dove})" if dove else "") + f": {descr}, assegnato a {asset.assignment_to or '—'}."]
    testo.append({True: "Disco cifrato secondo Intune.", False: "Disco NON cifrato secondo Intune: i dati sono leggibili.",
                  None: "Cifratura del disco non nota."}[cifrato])
    if cifrato is True:
        testo.append({True: "Chiave BitLocker salvata in Entra.", False: "Chiave BitLocker NON in Entra.", None: "Chiave BitLocker: elenco non letto."}[chiave])
    if leggibile:
        testo.append("Valutare la violazione di dati personali (GDPR art. 33) e la significatività.")
    if note:
        testo.append(note)
    inc = create_incident(user, assets=[asset], title=f"Dispositivo {etichetta.lower()}: {asset.name}"[:255], category="physical",
                          severity=Severity.HIGH if leggibile else Severity.WARNING, description="\n".join(testo),
                          occurred_at=timezone.make_aware(timezone.datetime.combine(avvenuto_il, timezone.datetime.min.time())))
    p = P.objects.create(asset=asset, descrizione=descr[:255], tipo=tipo, avvenuto_il=avvenuto_il, dove=(dove or "")[:255], note=note or "",
                         cifrato=cifrato, chiave_in_entra=chiave, incidente=inc, segnalato_da=(utente or "")[:150])
    aggiorna_perso(p)
    return p


def aggiorna_perso(p, ora=None) -> bool:
    """Checklist di contenimento dalle fonti: Entra (dispositivo disabilitato o rimosso), AD (account computer
    disabilitato), Intune (dispositivo non più attivo: ritirato o cancellato). «Password cambiata» è solo a mano."""
    from security.models import ComputerAD, DispositivoEntra

    from . import ciclo_vita_pc as cv
    from .entra_dispositivi import dispositivi_letti
    from .sostituzione_pc import intune_attivo

    if p.chiuso_il is not None:
        return False
    prima = dict(p.checklist or {})
    c = dict(p.checklist or {})
    nomi = {cv.norm(p.asset.name)} - {""} if p.asset is not None else set()
    d = _intune_di(p.asset)

    def auto(voce, fatto, nota):
        attuale = c.get(voce) or {}
        if attuale.get("fatto") and not attuale.get("auto"):
            return
        c[voce] = cv._spunta(fatto, auto=True, nota=nota)

    if dispositivi_letti():
        ids = {d.entra_device_id} - {""} if d is not None else set()
        attivi = [e for e in DispositivoEntra.objects.filter(abilitato=True, sparito_il__isnull=True) if e.device_id in ids or cv.norm(e.nome) in nomi]
        auto("entra", not attivi, "ancora abilitato in Entra" if attivi else "disabilitato o rimosso in Entra")
    if ComputerAD.objects.exists():
        abil = ComputerAD.objects.filter(nome__in=nomi, abilitato=True, sparito_il__isnull=True).exists()
        auto("ad", not abil, "account computer ancora abilitato" if abil else "nessun account computer abilitato")
    if d is not None and not intune_attivo(d, ora):
        auto("intune", True, "non più attivo in Intune")
    p.checklist = c
    if c != prima and p.pk:
        p.save(update_fields=["checklist"])
        return True
    return False


def mancanti_perso(p) -> list[str]:
    from security.models import PcPerso as P

    from .entra_dispositivi import dispositivi_letti

    out = []
    for k, etichetta in P.CHECKLIST:
        v = (p.checklist or {}).get(k) or {}
        if k == "entra" and not dispositivi_letti() and not v.get("fatto"):
            continue
        if not v.get("fatto"):
            out.append(etichetta)
    return out


def spunta_perso(p, voce: str, nota: str, utente: str) -> str:
    from security.models import PcPerso as P

    from . import ciclo_vita_pc as cv

    if p.chiuso_il is not None:
        raise ValueError("Questa segnalazione è già chiusa.")
    if voce not in dict(P.CHECKLIST):
        raise ValueError("Voce non valida.")
    c = dict(p.checklist or {})
    c[voce] = cv._spunta(True, auto=False, da=utente, nota=(nota or "").strip()[:300] or "fatto a mano")
    p.checklist = c
    p.save(update_fields=["checklist"])
    return f"«{dict(P.CHECKLIST)[voce]}» segnato come fatto."


def chiudi_perso(p, *, ritrovato: bool, quando: date | None, utente: str, user=None) -> str:
    """Ritrovato: l'asset torna com'era. Non ritrovato (checklist completa): asset dismesso. Annotato nell'incidente."""
    from assets.models import Asset

    from .incidents import log as log_incidente

    if p.chiuso_il is not None:
        raise ValueError("Questa segnalazione è già chiusa.")
    if not ritrovato and mancanti_perso(p):
        raise ValueError("Prima completa il contenimento: " + ", ".join(mancanti_perso(p)).lower() + ".")
    p.ritrovato_il = (quando or timezone.localdate()) if ritrovato else None
    p.chiuso_il = timezone.now()
    p.save(update_fields=["ritrovato_il", "chiuso_il"])
    a = p.asset
    if a is not None and not ritrovato and a.status != Asset.STATUS_RETIRED:
        a.status = Asset.STATUS_RETIRED
        a.notes = f"{(a.notes or '').rstrip()}\n{timezone.localdate():%d/%m/%Y}: {p.get_tipo_display().lower()}, non ritrovato: dismesso.".strip()
        a.save(update_fields=["status", "notes", "updated_at"])
    testo = (f"Dispositivo ritrovato il {p.ritrovato_il:%d/%m/%Y}." if ritrovato
             else "Contenimento completato, dispositivo non ritrovato: asset dismesso.")
    if p.incidente_id:
        try:
            log_incidente(p.incidente, "note", utente, testo)
        except Exception:  # noqa: BLE001 - la chiusura vale anche se la nota nell'incidente non si scrive
            logger.exception("Nota nell'incidente %s non scritta", p.incidente_id)
    return testo


def aggiorna_persi(ora=None) -> dict:
    from security.models import PcPerso

    n = sum(int(aggiorna_perso(p, ora)) for p in PcPerso.objects.filter(chiuso_il__isnull=True).select_related("asset"))
    return {"persi_aggiornati": n}


# --- Riesame periodico dell'inventario (A.5.9) ----------------------------------------------------

SEZIONI_RIESAME = [
    ("destini", "Dismissioni aperte"),
    ("restituzioni", "Restituzioni da fare"),
    ("consegne_mancanti", "Dispositivi assegnati senza verbale di consegna"),
    ("persi", "Smarriti o rubati aperti"),
    ("da_reinizializzare", "PC riassegnati da reinizializzare"),
    ("dotazione", "Dispositivi senza dotazione minima"),
    ("non_conformi", "Dispositivi non conformi in Intune"),
    ("assegna", "Asset senza assegnatario"),
    ("piu_pc", "Persone con più PC"),
    ("intune_fermi", "Dispositivi Intune fermi"),
    ("senza_asset", "Dispositivi senza asset"),
    ("fantasmi", "PC in uso che nessuna fonte vede"),
    ("ad_inattivi", "Account computer AD inattivi"),
    ("entra_inattivi", "Dispositivi Entra inattivi"),
    ("date_mancanti", "Acquisto e garanzia da completare"),
    ("verbali_da_firmare", "Consegne con il verbale firmato da caricare"),
    ("pc_fermi", "PC assegnati che nessuna fonte vede da giorni"),
    ("fine_vita", "PC oltre la vita utile o con la garanzia scaduta"),
]


def _nomi_sezione(codice: str, valore) -> list[str]:
    if codice == "senza_asset":
        return ([d.nome for d in valore["intune"]] + [w.host_display or w.host for w in valore["watchguard"]]
                + [r["nome"] for r in valore["soc"]])
    out = []
    for x in valore or []:
        if isinstance(x, dict):
            out.append(str((x.get("r") or {}).get("nome") or x.get("persona") or getattr(x.get("asset"), "name", "") or ""))
        elif isinstance(x, (list, tuple)):
            out.append(str(x[0]))
        else:
            out.append(str(getattr(x, "descrizione", "") or getattr(x, "nome_display", "") or getattr(x, "nome", "")
                           or getattr(x, "host_display", "") or getattr(x, "name", "") or x))
    return sorted(n for n in out if n)


def fotografia(q: dict) -> tuple[dict, dict]:
    """(conteggi, nomi) per sezione dal quadro del Ciclo di vita."""
    conteggi, voci = {}, {}
    for codice, _etichetta in SEZIONI_RIESAME:
        nomi = _nomi_sezione(codice, q.get(codice) or ([] if codice != "senza_asset" else {"intune": [], "watchguard": [], "soc": []}))
        conteggi[codice], voci[codice] = len(nomi), nomi
    return conteggi, voci


def stato_riesame(oggi: date | None = None) -> dict:
    from security.models import RiesameInventario

    oggi = oggi or timezone.localdate()
    ultimo = RiesameInventario.objects.first()
    entro = (timezone.localtime(ultimo.eseguito_il).date() + timedelta(days=RIESAME_GIORNI)) if ultimo else None
    return {"ultimo": ultimo, "entro": entro, "scaduto": entro is None or entro < oggi,
            "giorni": (entro - oggi).days if entro else None, "ogni_giorni": RIESAME_GIORNI}


def esegui_riesame(q: dict, *, esito: str, utente: str):
    from security.models import RiesameInventario

    esito = (esito or "").strip()
    if len(esito) < 20:
        raise ValueError("Scrivi l'esito del riesame: cosa hai verificato e le azioni decise (almeno una frase).")
    conteggi, voci = fotografia(q)
    ora = timezone.now()
    contenuto = json.dumps({"eseguito_il": ora.isoformat(), "eseguito_da": utente, "conteggi": conteggi, "voci": voci, "esito": esito},
                           ensure_ascii=False, sort_keys=True)
    return RiesameInventario.objects.create(eseguito_il=ora, eseguito_da=(utente or "")[:150], conteggi=conteggi, voci=voci,
                                            esito=esito, sha256=hashlib.sha256(contenuto.encode("utf-8")).hexdigest())


def verbale_riesame_pdf(r) -> bytes:
    from core.table_pdf import render_table_pdf

    etichette = dict(SEZIONI_RIESAME)
    righe = [[etichette.get(k, k), str(n), ", ".join((r.voci or {}).get(k, [])[:15]) + (" …" if len((r.voci or {}).get(k, [])) > 15 else "")]
             for k, n in (r.conteggi or {}).items()]
    righe.append(["Esito e azioni decise", "", r.esito])
    righe.append(["Impronta SHA-256 della fotografia", "", r.sha256])
    righe.append(["Firma", "", "\n\n______________________________"])
    return render_table_pdf(title="Riesame dell'inventario dei dispositivi", headers=["Sezione", "Numero", "Elementi"], rows=righe,
                            subtitle=f"ISO/IEC 27001:2022 A.5.9 · {timezone.localtime(r.eseguito_il):%d/%m/%Y %H:%M} · {r.eseguito_da}",
                            landscape=False)  # verbale da firmare: sempre A4 verticale (n.16)


# --- RENTRI e fornitori ---------------------------------------------------------------------------

def rentri_formulario(numero: str) -> list:
    """Registrazioni RENTRI (non annullate) che citano il formulario: FIR di arrivo o riferimento dell'operazione."""
    from django.db.models import Q

    numero = (numero or "").strip()
    if len(numero) < 4:
        return []
    try:
        from rentri.models import RegistroRifiuti
    except Exception:  # noqa: BLE001 - modulo RENTRI assente
        return []
    return list(RegistroRifiuti.objects.filter(annullato=False).filter(Q(arrivo_fir__icontains=numero) | Q(rif_op__icontains=numero)
                                                                         | Q(id_registrazione__iexact=numero)).order_by("-data")[:5])


def fornitore_valido(fornitore) -> dict:
    """{"ok", "testo"}: il fornitore ha un contratto valido oggi?"""
    from .identita import contratto_fornitore

    c = contratto_fornitore(fornitore)
    if c["stato"] == "valido":
        return {"ok": True, "testo": f"contratto valido{' fino al ' + c['scadenza'].strftime('%d/%m/%Y') if c['scadenza'] else ''}"}
    return {"ok": False, "testo": "contratto scaduto" if c["stato"] == "scaduto" else "nessun contratto registrato"}


def fornitori_attivi():
    from anagrafica.models import Fornitore

    return list(Fornitore.objects.filter(is_active=True).order_by("ragione_sociale").only("id", "ragione_sociale"))


# --- Consegna con presa visione del regolamento (A.5.10, A.6.2) -----------------------------------

REGOLAMENTO_PREDEFINITO = "Regolamento per l'uso degli strumenti informatici aziendali"
IMPEGNI_CONSEGNA = [
    "uso il dispositivo per lavoro, secondo il regolamento che ho letto e accettato;",
    "non installo programmi non autorizzati e non disattivo antivirus, cifratura o aggiornamenti;",
    "custodisco il dispositivo e non comunico a nessuno le mie credenziali;",
    "segnalo subito all'IT smarrimento, furto o sospetto di compromissione;",
    "riconsegno il dispositivo e gli accessori quando lascio l'azienda o cambio ruolo.",
]


def regolamento() -> str:
    from . import soc_settings

    return str(soc_settings.value("ciclo_vita.regolamento") or "").strip() or REGOLAMENTO_PREDEFINITO


def _consegnato_a(asset, consegne: dict) -> bool:
    """Vero se l'ultima consegna dell'asset è all'assegnatario di oggi e nessuna riconsegna la segue."""
    c = consegne.get(asset.pk)
    return c is not None and _norm_nome(c["persona"]) == _norm_nome(asset.assignment_to)


def senza_consegna() -> list:
    """PC e portatili in uso con un assegnatario ma senza il verbale di consegna a quella persona (dopo l'ultima riconsegna).
    Non quelli di chi ha lasciato l'azienda: sono nelle restituzioni da fare."""
    from assets.models import Asset
    from security.models import ConsegnaPc, RestituzionePc

    consegne: dict[int, dict] = {}
    for c in ConsegnaPc.objects.exclude(asset_id=None).order_by("consegnato_il", "id").values("asset_id", "persona", "consegnato_il"):
        consegne[c["asset_id"]] = c
    for r in RestituzionePc.objects.exclude(asset_id=None).values("asset_id", "restituito_il"):
        c = consegne.get(r["asset_id"])
        if c is not None and r["restituito_il"] > c["consegnato_il"]:
            consegne.pop(r["asset_id"])
    usciti = {x["asset"].pk for x in da_restituire() if x["asset"] is not None}
    out = []
    for a in Asset.objects.filter(status=Asset.STATUS_IN_USE, asset_type__in=_tipi_dispositivo()).exclude(assignment_to="").order_by("name"):
        if (a.assignment_to or "").strip() and a.pk not in usciti and not _consegnato_a(a, consegne):
            out.append(a)
    return out


def registra_consegna(asset, *, persona, consegnato_il: date, consegnato_da: str, accessori: str = "", presa_visione: bool,
                      utente: str = ""):
    """Consegna di un dispositivo a una persona dell'anagrafica: verbale, assegnatario dell'asset, stato «in uso»."""
    from assets.models import Asset
    from security.models import ConsegnaPc

    from .sostituzione_pc import assegna_a_persona

    if asset is None:
        raise ValueError("Scegli il dispositivo.")
    if persona is None:
        raise ValueError("Scegli la persona che riceve il dispositivo.")
    if not presa_visione:
        raise ValueError("Conferma che la persona ha letto e accettato il regolamento.")
    if not (consegnato_da or "").strip():
        raise ValueError("Scrivi chi consegna il dispositivo.")
    if consegnato_il > timezone.localdate():
        raise ValueError("La data della consegna non può essere nel futuro.")
    nome = assegna_a_persona(asset, persona)
    if asset.status != Asset.STATUS_IN_USE:
        asset.status = Asset.STATUS_IN_USE
        asset.save(update_fields=["status", "updated_at"])
    return ConsegnaPc.objects.create(
        asset=asset, descrizione=f"#{asset.asset_tag} {asset.name}"[:255], persona_id=persona.pk, persona=nome[:200],
        consegnato_il=consegnato_il, consegnato_da=consegnato_da.strip()[:150], regolamento=regolamento()[:255],
        accessori=(accessori or "").strip()[:2000], registrato_da=(utente or "")[:150])


VERBALE_FIRMATO_GIORNI = 14  # oltre, l'alert «verbale da firmare» (se acceso)


def consegne_correnti() -> dict:
    """{asset_id: ConsegnaPc}: l'ultima consegna di ogni asset ancora valida (nessuna riconsegna dopo, asset non dismesso)."""
    from assets.models import Asset
    from security.models import ConsegnaPc, RestituzionePc

    correnti: dict = {}
    for c in ConsegnaPc.objects.exclude(asset_id=None).select_related("asset").order_by("consegnato_il", "id"):
        correnti[c.asset_id] = c
    for r in RestituzionePc.objects.exclude(asset_id=None).values("asset_id", "restituito_il"):
        c = correnti.get(r["asset_id"])
        if c is not None and r["restituito_il"] >= c.consegnato_il:
            correnti.pop(r["asset_id"])
    return {k: c for k, c in correnti.items() if c.asset.status != Asset.STATUS_RETIRED}


def verbali_da_firmare() -> list:
    """Consegne valide senza la scansione del verbale firmato, dalla più vecchia."""
    return sorted((c for c in consegne_correnti().values() if not c.firmato), key=lambda c: (c.consegnato_il, c.pk))


def carica_verbale_firmato(c, file, utente: str = ""):
    """Scansione del verbale di consegna firmato, con l'impronta SHA-256. Non si sostituisce: il primo caricato fa fede.
    Il file va già validato (estensione, tipo vero, dimensione) da chi lo riceve."""
    import os

    from django.core.files.base import ContentFile

    if c.firmato:
        raise ValueError(f"Il verbale firmato della consegna «{c.descrizione}» è già caricato (SHA-256 {c.firmato_sha256[:16]}…).")
    file.seek(0)
    contenuto = file.read()
    if not contenuto:
        raise ValueError("Il file è vuoto.")
    sha = hashlib.sha256(contenuto).hexdigest()
    originale = os.path.basename(str(getattr(file, "name", "") or "verbale"))[:255]
    estensione = os.path.splitext(originale)[1].lower()
    c.firmato.save(f"consegna{c.pk}_{sha[:16]}{estensione}", ContentFile(contenuto), save=False)
    c.firmato_nome, c.firmato_sha256 = originale, sha
    c.firmato_il, c.firmato_da = timezone.now(), (utente or "")[:150]
    c.save(update_fields=["firmato", "firmato_nome", "firmato_sha256", "firmato_il", "firmato_da"])
    return c


def verbale_consegna_pdf(c) -> bytes:
    from core.table_pdf import render_table_pdf

    a = c.asset
    righe = [
        ["Dispositivo", c.descrizione],
        ["Seriale", (a.serial_number or "—") if a else "—"],
        ["Modello", (" ".join(x for x in ((a.manufacturer or ""), (a.model or "")) if x) or "—") if a else "—"],
        ["Consegnato a", c.persona],
        ["Consegnato da", c.consegnato_da],
        ["Data della consegna", f"{c.consegnato_il:%d/%m/%Y}"],
        ["Stato e accessori", c.accessori or "—"],
        ["Regolamento letto e accettato", c.regolamento],
        ["Mi impegno a", "\n".join(f"• {x}" for x in IMPEGNI_CONSEGNA)],
        ["Registrato nel portale", f"{timezone.localtime(c.registrato_il):%d/%m/%Y %H:%M} da {c.registrato_da or '—'}"],
        ["Firma di chi riceve", "\n\n______________________________"],
        ["Firma di chi consegna", "\n\n______________________________"],
    ]
    return render_table_pdf(title="Verbale di consegna di un dispositivo aziendale", headers=["Voce", "Valore"], rows=righe,
                            subtitle="ISO/IEC 27001:2022 A.5.10 · A.6.2 · IDOR CN 02 · NOVICROM HUB",
                            landscape=False)  # verbale da firmare: sempre A4 verticale (n.16)


# --- Amministratori locali dei PC (A.8.2) ---------------------------------------------------------

GRUPPI_ADMIN_LOCALI = {"administrators", "amministratori", "administratoren", "administrateurs", "administradores"}
ADMIN_LOCALI_GIORNI = 365
_GRUPPO = re.compile(r"gruppo «([^»]+)»")


def _ammessi() -> set[str]:
    from . import soc_settings

    testo = str(soc_settings.value("ciclo_vita.admin_locali_ammessi") or "")
    return {x.strip().casefold() for x in re.split(r"[,;\n]", testo) if x.strip()}


def _ammesso(membro: str, ammessi: set[str]) -> bool:
    m = membro.strip().casefold()
    return m in ammessi or m.rsplit("\\", 1)[-1] in ammessi


def admin_locali(host_client: set[str] | None = None, ora=None) -> dict[str, list[dict]]:
    """{nome PC: [{"membro", "aggiunto_il", "da"}]}: chi è stato aggiunto al gruppo Administrators locale di un PC
    (evento 4732 del Registro accessi) e non ne è stato tolto dopo (4733), escluse le voci ammesse nelle impostazioni.
    Vede solo i cambi raccolti dalla fonte «Tutti i PC del dominio», non chi era già nel gruppo prima.
    ``host_client``: solo questi PC (nomi normalizzati), così i controller di dominio restano fuori."""
    try:
        from registro_log.models import EventoRegistro
    except Exception:  # noqa: BLE001 - modulo Registro accessi assente
        return {}
    from . import ciclo_vita_pc as cv

    ora = ora or timezone.now()
    ammessi = _ammessi()
    stato: dict[tuple[str, str], dict | None] = {}
    eventi = (EventoRegistro.objects.filter(event_id__in=(4732, 4733), quando__gte=ora - timedelta(days=ADMIN_LOCALI_GIORNI))
              .order_by("quando", "id").values("host", "event_id", "descrizione", "account_target", "account", "quando"))
    for e in eventi.iterator():
        g = _GRUPPO.search(e["descrizione"] or "")
        host = cv.norm(e["host"])
        if not g or g.group(1).strip().casefold() not in GRUPPI_ADMIN_LOCALI or not host:
            continue
        if host_client is not None and host not in host_client:
            continue
        membro = (e["account_target"] or "").strip()
        if not membro or _ammesso(membro, ammessi):
            continue
        chiave = (host, membro.casefold())
        stato[chiave] = {"membro": membro, "aggiunto_il": e["quando"], "da": e["account"]} if e["event_id"] == 4732 else None
    out: dict[str, list[dict]] = {}
    for (host, _m), v in stato.items():
        if v is not None:
            out.setdefault(host, []).append(v)
    return out


# --- Supporti rimovibili (A.7.10) -----------------------------------------------------------------

CRITERI_USB = (("non_deciso", "Non ancora deciso"), ("bloccate", "Chiavette e dischi esterni bloccati"),
               ("solo_cifrate", "Ammessi solo se cifrati (BitLocker To Go)"), ("libere", "Ammessi senza vincoli"))
USB_GIORNI = 30


def supporti_rimovibili(ora=None) -> dict:
    """Criterio dichiarato, chiavi BitLocker To Go salvate in Entra, blocchi di WatchGuard Endpoint Security (la prova
    che il blocco funziona) e quanti PC hanno visto una chiavetta negli ultimi
    ``USB_GIORNI`` giorni. Gli eventi USB sono dati riservati del Registro accessi (art. 4 L. 300/1970): qui solo il
    numero dei PC, mai chi né quale PC; il dettaglio resta nelle indagini del Registro."""
    from security.models import ChiaveBitLocker

    from . import soc_settings

    ora = ora or timezone.now()
    criterio = str(soc_settings.value("ciclo_vita.usb_criterio") or "non_deciso")
    pc_usb = None
    try:
        from registro_log.models import EventoRegistro

        pc_usb = (EventoRegistro.objects.filter(categoria="usb_collegato", quando__gte=ora - timedelta(days=USB_GIORNI))
                  .exclude(host="").values("host").distinct().count())
    except Exception:  # noqa: BLE001 - Registro accessi assente
        pass
    cifrate = ChiaveBitLocker.objects.filter(sparita_il__isnull=True, volume="removableDataVolume").count()
    try:
        from .alert_doppioni import dispositivi_bloccati_per_pc

        bloccati = dispositivi_bloccati_per_pc(USB_GIORNI)
    except Exception:  # noqa: BLE001
        logger.exception("Dispositivi bloccati da Endpoint Security non letti")
        bloccati = []
    return {"criterio": criterio, "criterio_testo": dict(CRITERI_USB).get(criterio, criterio), "pc_con_usb": pc_usb,
            "chiavette_cifrate": cifrate, "giorni": USB_GIORNI,
            "pc_con_blocchi": len(bloccati), "blocchi": sum(r["blocchi"] for r in bloccati),
            "violazione": criterio == "bloccate" and bool(pc_usb)}


# --- Copia dei dati dell'utente su OneDrive (A.8.13) ----------------------------------------------

ONEDRIVE_GIORNI = 14


def onedrive_per_upn() -> dict[str, object] | None:
    """{upn: UtenteM365} con il report di OneDrive letto; None se il report non è mai stato letto."""
    from security.models import UtenteM365

    utenti = {(u.upn or "").lower(): u for u in UtenteM365.objects.filter(presente=True, spazio_letto_il__isnull=False)
              .only("upn", "onedrive_file", "onedrive_attivita_il", "spazio_letto_il")}
    return utenti or None


# --- Conservazione delle prove (12 mesi di serie) -------------------------------------------------

def mesi_conservazione() -> int:
    from . import soc_settings

    return max(12, int(soc_settings.value("ciclo_vita.conservazione_mesi") or 12))


def limite_conservazione(oggi: date | None = None) -> date:
    oggi = oggi or timezone.localdate()
    mesi = mesi_conservazione()
    anno, mese = divmod(oggi.month - 1 - mesi, 12)
    anno, mese = oggi.year + anno, mese + 1
    import calendar

    return date(anno, mese, min(oggi.day, calendar.monthrange(anno, mese)[1]))


def da_eliminare(oggi: date | None = None) -> dict:
    """Registrazioni chiuse da oltre i mesi di conservazione: {sezione: queryset}. Non si toccano le pratiche aperte,
    l'ultimo riesame né i pacchetti ISO mensili già emessi (che conservano la loro fotografia)."""
    from datetime import datetime, time

    from assets.models import Asset
    from security.models import ConsegnaPc, DestinoPc, PcPerso, RestituzionePc, RiesameInventario

    limite = limite_conservazione(oggi)
    istante = timezone.make_aware(datetime.combine(limite, time.min))
    ultimo = RiesameInventario.objects.order_by("-eseguito_il").values_list("pk", flat=True).first()
    consegne = ConsegnaPc.objects.filter(consegnato_il__lt=limite)
    superate = [c.pk for c in consegne.select_related("asset")
                if c.asset is None or c.asset.status == Asset.STATUS_RETIRED
                or ConsegnaPc.objects.filter(asset_id=c.asset_id, consegnato_il__gt=c.consegnato_il).exists()
                or RestituzionePc.objects.filter(asset_id=c.asset_id, restituito_il__gte=c.consegnato_il).exists()]
    return {
        "dismissioni": DestinoPc.objects.filter(chiuso_il__lt=istante),
        "restituzioni": RestituzionePc.objects.filter(restituito_il__lt=limite),
        "consegne": ConsegnaPc.objects.filter(pk__in=superate),
        "persi": PcPerso.objects.filter(chiuso_il__lt=istante),
        "riesami": RiesameInventario.objects.filter(eseguito_il__lt=istante).exclude(pk=ultimo),
    }


ETICHETTE_CONSERVAZIONE = {"dismissioni": ("dismissione chiusa", "dismissioni chiuse"), "restituzioni": ("restituzione", "restituzioni"),
                           "consegne": ("consegna superata", "consegne superate"),
                           "persi": ("smarrito o rubato chiuso", "smarriti o rubati chiusi"), "riesami": ("riesame vecchio", "riesami vecchi")}


def stato_conservazione(oggi: date | None = None) -> dict:
    conteggi = {k: q.count() for k, q in da_eliminare(oggi).items()}
    return {"mesi": mesi_conservazione(), "limite": limite_conservazione(oggi), "conteggi": conteggi,
            "totale": sum(conteggi.values()),
            "testo": ", ".join(f"{n} {ETICHETTE_CONSERVAZIONE[k][n != 1]}" for k, n in conteggi.items() if n)}


def pulizia(ora=None) -> dict:
    """Elimina le registrazioni oltre la conservazione, con i file allegati alle dismissioni e i verbali firmati. Ogni cancellazione resta
    nell'audit del portale (classe A). Un file che non si cancella non ferma il resto."""
    from security.models import AllegatoDestino

    oggi = timezone.localtime(ora).date() if ora else None
    gruppi = da_eliminare(oggi)
    out = {}
    for a in AllegatoDestino.objects.filter(destino__in=gruppi["dismissioni"]):
        try:
            if a.file:
                a.file.delete(save=False)
        except Exception:  # noqa: BLE001
            logger.exception("Allegato %s non cancellato dallo storage", a.pk)
    for c in gruppi["consegne"]:
        try:
            if c.firmato:
                c.firmato.delete(save=False)
        except Exception:  # noqa: BLE001
            logger.exception("Verbale firmato della consegna %s non cancellato dallo storage", c.pk)
    for k, q in gruppi.items():
        n = q.count()
        if n:
            for x in q:
                x.delete()  # uno per uno: l'audit registra ogni cancellazione
        out[f"eliminati_{k}"] = n
    return {k: v for k, v in out.items() if v}


# --- Fine vita dell'hardware (A.7.13, riesame) ----------------------------------------------------

VITA_UTILE_PREDEFINITA = 5


def vita_utile_anni() -> int:
    from . import soc_settings

    try:
        return max(1, int(soc_settings.value("ciclo_vita.vita_utile_anni") or VITA_UTILE_PREDEFINITA))
    except (TypeError, ValueError):
        return VITA_UTILE_PREDEFINITA


def _piu_anni(d: date, anni: int) -> date:
    try:
        return d.replace(year=d.year + anni)
    except ValueError:  # 29 febbraio
        return d.replace(year=d.year + anni, day=28)


def fine_vita(oggi: date | None = None) -> dict:
    """PC e portatili in uso: chi ha superato la vita utile (dalla data di acquisto), chi la supera nei prossimi 12 mesi,
    chi ha la garanzia scaduta, e quanti arrivano a fine vita anno per anno. Solo date certe dell'asset, mai stime."""
    from assets.models import Asset

    oggi = oggi or timezone.localdate()
    anni = vita_utile_anni()
    tra_un_anno = _piu_anni(oggi, 1)
    righe, per_anno, senza_data = [], {}, 0
    oltre = entro = garanzia = 0
    for a in Asset.objects.filter(status=Asset.STATUS_IN_USE, asset_type__in=_tipi_dispositivo()).order_by("purchase_date", "name"):
        motivi = []
        fine = _piu_anni(a.purchase_date, anni) if a.purchase_date else None
        if fine is None:
            senza_data += 1
        else:
            per_anno[max(fine.year, oggi.year)] = per_anno.get(max(fine.year, oggi.year), 0) + 1
            if fine <= oggi:
                motivi.append(f"oltre i {anni} anni di vita utile dal {fine:%d/%m/%Y}")
                oltre += 1
            elif fine <= tra_un_anno:
                motivi.append(f"arriva a {anni} anni il {fine:%d/%m/%Y}")
                entro += 1
        if a.warranty_end and a.warranty_end < oggi:
            motivi.append(f"garanzia scaduta il {a.warranty_end:%d/%m/%Y}")
            garanzia += 1
        if motivi:
            eta = (oggi - a.purchase_date).days // 365 if a.purchase_date else None
            righe.append({"asset": a, "fine": fine, "eta": eta, "motivi": motivi, "oltre": bool(fine and fine <= oggi)})
    righe.sort(key=lambda x: (not x["oltre"], x["fine"] or date.max, x["asset"].name.casefold()))
    return {"anni": anni, "righe": righe, "oltre": oltre, "entro_12_mesi": entro, "garanzia_scaduta": garanzia,
            "senza_data": senza_data, "per_anno": sorted(per_anno.items())[:4], "oggi_anno": oggi.year}
