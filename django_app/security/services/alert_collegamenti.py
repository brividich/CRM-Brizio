"""A chi e a cosa si riferisce un alert: PC, asset del registro, persona, fornitore, incidenti.

Si legge solo quello che c'è già: il dispositivo dell'evento (``SecurityEventRecord.asset``) o il nome del
computer nel payload, l'account nel payload risolto con il Registro identità (``services.identita``), e in
mancanza l'utente principale del PC secondo Intune. Nessuna chiamata esterna.
"""
from __future__ import annotations

CHIAVI_PC = ("computer", "hostname", "host", "device", "device_name", "dispositivo", "pc", "nome_pc", "computer_name")
CHIAVI_ACCOUNT = ("username", "user", "account", "upn", "utente", "account_name", "user_name", "target_user", "autore")


def _primo(payload: dict, chiavi) -> str:
    for k in chiavi:
        v = payload.get(k)
        if isinstance(v, list):
            v = v[0] if v else ""
        v = str(v or "").strip()
        if v and v not in ("-", "n/d", "None"):
            return v
    return ""


def collegati(alert) -> dict:
    from assets.models import DispositivoIntune
    from security.models import IdentitaAccount
    from security.services import identita

    event = alert.event if alert.event_id else None
    payload = (event.payload or {}) if event else {}
    sec_asset = event.asset if event and event.asset_id else None
    pc = (sec_asset.hostname if sec_asset else "") or _primo(payload, CHIAVI_PC)
    asset = sec_asset.hub_asset if sec_asset and sec_asset.hub_asset_id else None
    intune = None
    if pc:
        intune = DispositivoIntune.objects.filter(nome__iexact=pc, presente=True).select_related("asset").first()
        if asset is None and intune is not None and intune.asset_id:
            asset = intune.asset
    riga = None
    if payload.get("identita_id"):
        riga = IdentitaAccount.objects.filter(pk=payload["identita_id"]).select_related("fornitore", "tecnico").first()
    account = _primo(payload, CHIAVI_ACCOUNT)
    if riga is None and account:
        riga = identita.titolare_da_nome(account)
    persona_id = persona_nome = None
    origine_persona = ""
    if riga is not None and riga.titolare == IdentitaAccount.TITOLARE_PERSONA:
        persona_id, persona_nome, origine_persona = riga.anagrafica_id, riga.titolare_testo, f"account {riga.chiave}"
    elif payload.get("anagrafica_id"):
        persona_id, persona_nome, origine_persona = payload["anagrafica_id"], payload.get("titolare") or payload.get("persona", ""), "segnalazione"
    elif riga is not None and riga.titolare == IdentitaAccount.TITOLARE_FORNITORE:
        # Account di una ditta: la persona è il suo tecnico, non chi usa di solito il PC.
        persona_nome = riga.tecnico.nome if riga.tecnico_id else ""
        origine_persona = f"tecnico della ditta, account {riga.chiave}" if persona_nome else ""
    elif intune is not None and intune.utente_upn:
        r = identita.titolare_di(IdentitaAccount.TIPO_M365, intune.utente_upn)
        if r is not None and r.titolare == IdentitaAccount.TITOLARE_PERSONA:
            persona_id, persona_nome = r.anagrafica_id, r.titolare_testo
        else:
            persona_nome = intune.utente_nome or intune.utente_upn
        origine_persona = f"utente principale del PC {pc} (Intune)"
    fornitore = riga.fornitore if riga is not None and riga.titolare == IdentitaAccount.TITOLARE_FORNITORE else None
    if fornitore is None and payload.get("fornitore_id"):
        from anagrafica.models import Fornitore

        fornitore = Fornitore.objects.filter(pk=payload["fornitore_id"]).first()
    return {
        "pc": pc, "asset": asset, "intune": intune, "account": account or (riga.chiave if riga else ""), "identita": riga,
        "persona_id": persona_id, "persona_nome": persona_nome, "origine_persona": origine_persona,
        "fornitore": fornitore, "incidenti": list(alert.incidents.order_by("-detected_at")[:5]),
        "upn": intune.utente_upn if intune is not None else "",
    }
