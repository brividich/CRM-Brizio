"""Firme del MOD.003 con il Registro timbri: chi firma lo decide il ruolo dell'anagrafica.

- Redattore, Esecutore e CQU sono i ruoli scelti nelle Impostazioni SMO (catalogo ruoli dell'anagrafica):
  firma una casella chi ricopre oggi uno di quei ruoli. I permessi SMO servono solo a vedere le pagine.
- Si firma solo con le proprie immagini del Registro timbri (timbri attivi, non sospesi, non ritirati):
  chi ha più timbri li vede tutti e sceglie. Conferma con il codice dell'app 2FA o con la password,
  come le firme dell'organigramma (``timbri.firme``).
- Le immagini usate sono copiate in ``SmoFirma``.
"""
from __future__ import annotations

from django.core.files.base import ContentFile
from django.utils import timezone

from timbri import firme as motore

from .models import SmoFirma, SmoImpostazioni

C = SmoFirma.Casella
_CAMPO_RUOLI = {C.REDATTORE: "ruoli_redattore", C.ESECUTORE: "ruoli_esecutore", C.CQU: "ruoli_verificatore"}

# Ruoli proposti alla prima installazione (sigla o nome nel catalogo); poi si cambiano nelle Impostazioni.
RUOLI_DI_SERIE = {
    C.REDATTORE: ["IN1", "Capocommessa"],
    C.ESECUTORE: ["IN2", "AIN", "CAMM"],
    C.CQU: ["Operatore Controllo Qualità", "CQU", "CQF"],
}


class FirmaNegata(Exception):
    """Errore da mostrare all'utente così com'è."""


def ruoli(casella: str) -> list:
    return list(getattr(SmoImpostazioni.attuali(), _CAMPO_RUOLI[casella]).filter(is_active=True).order_by("sigla", "nome"))


def utenti(casella: str) -> list:
    """Chi ricopre oggi uno dei ruoli della casella (utenti attivi del portale), in ordine di nome."""
    visti, out = set(), []
    for r in ruoli(casella):
        for u in motore.utenti_del_ruolo(r):
            if u.pk not in visti and u.is_active:
                visti.add(u.pk)
                out.append(u)
    return sorted(out, key=lambda u: ((u.last_name or "").upper(), (u.first_name or "").upper(), u.username))


def ruolo_di(user, casella: str):
    """Il primo ruolo della casella ricoperto dall'utente, oppure None."""
    if not getattr(user, "is_authenticated", False):
        return None
    for r in ruoli(casella):
        if any(u.pk == user.pk for u in motore.utenti_del_ruolo(r)):
            return r
    return None


def caselle_di(user) -> set[str]:
    return {c for c in C.values if ruolo_di(user, c) is not None}


def opzioni(user) -> list[dict]:
    """Cosa può mettere l'utente in una casella: per ogni suo timbro valido Timbro + firma, Firma, Timbro, Sigla."""
    return motore.opzioni_per_timbro(user)


def _copia(img, campo, nome: str) -> None:
    if img is None:
        return
    with img.image.open("rb") as fh:
        campo.save(nome, ContentFile(fh.read()), save=False)


def firma(request, smo, casella: str, *, user, scelta: str, segreto: str, dichiarazione: bool) -> SmoFirma:
    """Appone la firma di ``user`` sulla casella. Da chiamare dentro la transazione del passaggio di stato."""
    ruolo = ruolo_di(user, casella)
    if ruolo is None:
        nomi = ", ".join((r.sigla or r.nome) for r in ruoli(casella)) or "nessun ruolo impostato"
        raise FirmaNegata(f"La casella {C(casella).label} la firma chi ricopre uno di questi ruoli: {nomi}.")
    opz = next((o for o in opzioni(user) if o["chiave"] == scelta), None)
    if opz is None:
        if not opzioni(user):
            raise FirmaNegata("Nel Registro timbri non hai timbri o firme validi: chiedi a chi lo gestisce.")
        raise FirmaNegata("Scegli uno dei tuoi timbri del Registro timbri.")
    if not dichiarazione:
        raise FirmaNegata("Spunta la dichiarazione prima di firmare.")
    try:
        metodo = motore.conferma_identita(request, user, segreto)
    except motore.FirmaNegata as exc:
        raise FirmaNegata(str(exc)) from exc
    per_variante = {i.variante: i for i in opz["immagini"]}
    giro = SmoFirma.objects.filter(smo=smo, casella=casella).count() + 1
    reg = opz["registro"]
    f = SmoFirma(
        smo=smo, casella=casella, giro=giro, firmata_da=user,
        nome_firmatario=(reg.operatore.full_name or motore.nome_utente(user))[:200],
        ruolo=ruolo, ruolo_etichetta=(f"{ruolo.sigla} · {ruolo.nome}" if ruolo.sigla and ruolo.sigla != ruolo.nome else ruolo.nome)[:120],
        registro=reg, codice_timbro=(opz["codice"] or "")[:120], variante=opz["variante"], conferma=metodo,
        firmata_il=timezone.now(),
    )
    try:
        from twofa.utils import get_client_ip

        f.ip = get_client_ip(request) or None
    except Exception:
        f.ip = None
    _copia(per_variante.get("FIRMA") or per_variante.get("SIGLA"), f.immagine_firma, "firma.png")
    _copia(per_variante.get("TIMBRO"), f.immagine_timbro, "timbro.png")
    f.save()
    return f


def ultime(smo) -> dict[str, SmoFirma]:
    """L'ultima firma valida di ogni casella (quella dell'esecutore solo se la SMO non è stata respinta dopo)."""
    out: dict[str, SmoFirma] = {}
    for f in smo.firme.all().order_by("firmata_il", "id"):
        out[f.casella] = f
    es = out.get(C.ESECUTORE)
    if es is not None and smo.eseguita_il is None:
        out.pop(C.ESECUTORE)  # respinta dal CQU: la firma resta nello storico, la casella torna vuota
    return out


def immagine_propria(user, pk: int):
    """L'immagine ``pk`` del Registro timbri se è dell'utente e utilizzabile, altrimenti None."""
    for t in motore.timbri_propri(user):
        for img in t["immagini"].values():
            if img.pk == pk:
                return img
    return None
