"""Regole di silenzio del catalogo: eventi ripetuti che non serve vedere.

Le regole non cancellano né marcano niente: si applicano al momento della lettura (``escludi``),
quindi togliere o far scadere una regola rimette subito in vista gli eventi, anche quelli passati.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

DURATE = (("", "Sempre"), ("7", "7 giorni"), ("30", "30 giorni"), ("90", "90 giorni"))

# Eventi che nessuno può togliere dalla vista (Garante: inalterabilità; gli amministratori non devono poter
# nascondere le tracce del proprio operato). Una regola vecchia su queste categorie non ha effetto.
NON_SILENZIABILI = frozenset({"registro_cancellato", "registro_svuotato", "audit_modificato", "gruppo_privilegiato",
                              "criteri_dominio"})
# Silenziabili solo se non riguardano un amministratore di sistema (né chi agisce né l'account toccato).
SOLO_SENZA_ADS = frozenset({"account_creato", "account_eliminato"})


class NonSilenziabile(ValueError):
    """Regola di silenzio rifiutata: il messaggio dice perché, in chiaro."""


def _nome(account: str) -> str:
    return (account or "").split("\\")[-1].split("@")[0].strip().lower()


def amministratori() -> set[str]:
    from .raccoglitore import privilegiati

    return privilegiati()


def controlla(categoria: str, account: str = "", ads: set[str] | None = None) -> None:
    """Solleva :class:`NonSilenziabile` se la regola toglierebbe dalla vista un evento critico."""
    from . import regole

    if categoria in NON_SILENZIABILI:
        etichetta = regole.CATEGORIE.get(categoria, (categoria,))[0]
        raise NonSilenziabile(f"«{etichetta}» non si può silenziare: è un evento critico che resta sempre in vista "
                              "(registri cancellati, audit cambiato, gruppi di amministratori, criteri del dominio).")
    if categoria in SOLO_SENZA_ADS:
        if not account:
            raise NonSilenziabile("Account creati o eliminati: si può silenziare solo un account preciso, e non di un "
                                  "amministratore di sistema. Spuntare «solo questo account».")
        ads = amministratori() if ads is None else ads
        if _nome(account) in ads:
            raise NonSilenziabile(f"{account} è un amministratore di sistema: gli account che crea o elimina restano "
                                  "sempre in vista.")


def regole_in_vigore() -> list:
    from .models import RegolaSilenzio

    ora = timezone.now()
    return list(RegolaSilenzio.objects.filter(attiva=True).filter(Q(scade_il__isnull=True) | Q(scade_il__gt=ora)))


def q_regola(r, ads: set[str] | None = None) -> Q:
    if r.categoria in NON_SILENZIABILI:
        return Q(pk__in=[])  # nessun evento
    q = Q(categoria=r.categoria)
    if r.categoria in SOLO_SENZA_ADS:
        q &= Q(privilegiato=False)
        ads = amministratori() if ads is None else ads
        for nome in ads:
            q &= ~(Q(account_target__iexact=nome) | Q(account_target__iendswith="\\" + nome))
    if r.account:
        q &= Q(account__iexact=r.account) | Q(account__iendswith="\\" + r.account)
    if r.host:
        q &= Q(host__iexact=r.host) | Q(host__istartswith=r.host + ".")
    if r.testo:
        q &= Q(descrizione__icontains=r.testo)
    return q


def q_silenziati(regole=None) -> Q | None:
    regole = regole_in_vigore() if regole is None else regole
    if not regole:
        return None
    ads = amministratori() if any(r.categoria in SOLO_SENZA_ADS for r in regole) else set()
    q = Q()
    for r in regole:
        q |= q_regola(r, ads)
    return q


def escludi(qs, regole=None):
    """Il queryset senza gli eventi silenziati."""
    q = q_silenziati(regole)
    return qs.exclude(q) if q is not None else qs


def solo_silenziati(qs, regole=None):
    q = q_silenziati(regole)
    return qs.filter(q) if q is not None else qs.none()


def crea(*, categoria: str, account: str, host: str, testo: str, motivo: str, giorni: str, utente: str):
    """Crea la regola; :class:`NonSilenziabile` se toccherebbe un evento critico."""
    from .models import RegolaSilenzio

    controlla(categoria, account)
    scade = timezone.now() + timedelta(days=int(giorni)) if (giorni or "").isdigit() else None
    return RegolaSilenzio.objects.create(categoria=categoria, account=account[:150], host=host[:255], testo=testo[:200],
                                         motivo=motivo[:500], creata_da=utente[:150], scade_il=scade)


def nome_breve(host: str) -> str:
    """``DC01.esempio.local`` → ``DC01``: la regola vale anche per il nome completo."""
    return (host or "").split(".")[0]


def corrisponde(r, *, categoria: str, account: str, host: str, descrizione: str, privilegiato: bool = False,
                account_target: str = "", ads: set[str] | None = None) -> bool:
    """La stessa regola di :func:`q_regola`, su una riga già letta."""
    if r.categoria != categoria or categoria in NON_SILENZIABILI:
        return False
    if categoria in SOLO_SENZA_ADS:
        if privilegiato:
            return False
        if account_target and _nome(account_target) in (amministratori() if ads is None else ads):
            return False
    if r.account:
        a = (account or "").lower()
        if not (a == r.account.lower() or a.endswith("\\" + r.account.lower())):
            return False
    if r.host:
        h = (host or "").lower()
        if not (h == r.host.lower() or h.startswith(r.host.lower() + ".")):
            return False
    return not r.testo or r.testo.lower() in (descrizione or "").lower()


def silenziato(regole, **campi) -> bool:
    return any(corrisponde(r, **campi) for r in regole)


def righe_pagina() -> list[dict]:
    """Le regole di silenzio con l'etichetta della categoria e quanti eventi hanno nascosto negli ultimi 7 giorni.

    Una sola funzione per la pagina «Regole di silenzio» del registro e per Impostazioni › Soppressioni e silenzi.
    """
    from . import regole
    from .models import EventoRegistro, RegolaSilenzio

    settimana = EventoRegistro.objects.filter(quando__gte=timezone.now() - timedelta(days=7))
    return [{"r": r, "etichetta": regole.CATEGORIE.get(r.categoria, (r.categoria,))[0],
             "nascosti": settimana.filter(q_regola(r)).count()} for r in RegolaSilenzio.objects.all()]
