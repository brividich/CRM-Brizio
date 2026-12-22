"""Indagini su file, stampe e USB: cosa ne fa parte, le prove scelte e il verbale in PDF.

Le prove sono copiate nell'indagine (:attr:`Indagine.prove`) con il giorno, il flusso e la riga dell'archivio: il
catalogo riservato si tiene pochi mesi, il verbale deve potersi rileggere anche dopo e dopo la chiusura.
"""
from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from . import file_ads, regole, schede
from .models import EventoRegistro, Indagine, SigilloGiorno

MASSIMO_PROVE = 200


def _nomi(ind) -> list[str]:
    return [a.split("\\")[-1].split("@")[0] for a in ind.lista_account()]


def eventi(ind):
    """File, stampe e USB che fanno parte dell'indagine: persone, periodo e testo indicati all'apertura."""
    qs = EventoRegistro.objects.filter(categoria__in=regole.CATEGORIE_RISERVATE, quando__date__gte=ind.dal,
                                       quando__date__lte=ind.al)
    nomi = _nomi(ind)
    if nomi:
        filtro = Q()
        for n in nomi:
            filtro |= Q(account__iexact=n) | Q(account__iendswith="\\" + n)
        qs = qs.filter(filtro)
    if ind.filtro_testo:
        t = ind.filtro_testo
        qs = qs.filter(Q(oggetto__icontains=t) | Q(descrizione__icontains=t) | Q(host__icontains=t) | Q(ip_origine=t))
    return qs


def accessi(ind):
    """Gli accessi delle stesse persone nel periodo: da dove è entrato chi ha copiato i file. Vuoto senza persone."""
    if not _nomi(ind):
        return EventoRegistro.objects.none()
    return EventoRegistro.objects.filter(schede.condizione_account(_nomi(ind)),
                                         categoria__in=regole.SEZIONI["accessi"][1] + regole.SEZIONI["falliti"][1],
                                         quando__date__gte=ind.dal, quando__date__lte=ind.al)


def conteggi(ind) -> dict[str, int]:
    qs = eventi(ind)
    return {k: qs.filter(categoria__in=v[1]).count() for k, v in file_ads.GRUPPI_RISERVATI.items()} | {"accessi": accessi(ind).count()}


def aggiungi_prove(ind, ids, utente: str) -> int:
    """Copia nell'indagine gli eventi scelti che ne fanno parte. Ritorna quanti ne ha aggiunti."""
    gia = {p["evento"] for p in ind.prove}
    ids = [i for i in dict.fromkeys(ids) if i not in gia][:max(0, MASSIMO_PROVE - len(ind.prove))]
    scelti = list(eventi(ind).filter(pk__in=ids)) + list(accessi(ind).filter(pk__in=ids))
    adesso = timezone.now().isoformat()
    nuove = [{"evento": e.pk, "quando": e.quando.isoformat(), "account": e.account, "cosa": e.descrizione, "oggetto": e.oggetto,
              "host": e.host or e.fonte_nome, "ip": e.ip_origine, "giorno": e.archivio_giorno.isoformat() if e.archivio_giorno else "",
              "flusso": e.flusso, "riga": e.archivio_riga, "scelta_da": utente, "scelta_il": adesso} for e in scelti]
    if nuove:
        ind.prove = sorted(ind.prove + nuove, key=lambda p: p["quando"])
        Indagine.objects.filter(pk=ind.pk).update(prove=ind.prove)
    return len(nuove)


def togli_prove(ind, ids) -> int:
    restano = [p for p in ind.prove if p["evento"] not in set(ids)]
    tolte, ind.prove = len(ind.prove) - len(restano), restano
    if tolte:
        Indagine.objects.filter(pk=ind.pk).update(prove=restano)
    return tolte


def salva_numeri(ind) -> None:
    """I conteggi alla chiusura: dopo, i dati non si guardano più e col tempo si cancellano."""
    ind.numeri = conteggi(ind)
    Indagine.objects.filter(pk=ind.pk).update(numeri=ind.numeri)


def _quando(iso: str) -> str:
    from django.utils.dateparse import parse_datetime

    d = parse_datetime(iso or "")
    return timezone.localtime(d).strftime("%d/%m/%Y %H:%M:%S") if d else ""


def verbale(ind, utente: str) -> bytes:
    from security.services.soc_pdf import _Doc

    adesso = timezone.localtime()
    numeri = conteggi(ind) if ind.aperta else ind.numeri
    d = _Doc(f"Verbale dell'indagine {ind.pk}", f"Prodotto il {adesso:%d/%m/%Y %H:%M} da {utente}", landscape=bool(ind.prove))
    d.section("Indagine")
    d.facts([("Motivo", ind.motivo), ("Su cosa", ind.soggetto_testo), ("Riferimento", ind.riferimento or "nessuno"),
             ("Periodo esaminato", f"dal {ind.dal:%d/%m/%Y} al {ind.al:%d/%m/%Y}"),
             ("Aperta", f"da {ind.aperta_da} il {timezone.localtime(ind.aperta_il):%d/%m/%Y %H:%M}"),
             ("Chiusa", f"da {ind.chiusa_da} il {timezone.localtime(ind.chiusa_il):%d/%m/%Y %H:%M}" if ind.chiusa_il
              else "ancora aperta: verbale provvisorio")], columns=1)
    d.section("Eventi trovati")
    nomi = [("file", "Operazioni sui file"), ("stampe", "Stampe"), ("usb", "Eventi USB")] + ([("accessi", "Accessi")] if ind.account else [])
    d.facts([(etichetta, str(numeri[k]) if k in numeri else "non registrato") for k, etichetta in nomi])
    d.section(f"Prove scelte: {len(ind.prove)}")
    d.table(["Quando", "Chi", "Cosa", "File o dispositivo", "Sistema", "Da", "Archivio"],
            [[_quando(p["quando"]), p["account"], p["cosa"], p["oggetto"], p["host"], p["ip"],
              f"{p['giorno']} {p['flusso']}, riga {p['riga']}" if p["giorno"] else "non indicato"] for p in ind.prove],
            widths=[1.5, 1.4, 2.6, 3.4, 1.4, 1.3, 1.8], empty="Nessun evento scelto come prova.")
    giorni = sorted({(p["giorno"], p["flusso"]) for p in ind.prove if p["giorno"]})
    if giorni:
        sigilli = {(s.giorno.isoformat(), s.flusso): s for s in SigilloGiorno.objects.filter(giorno__in={g for g, _f in giorni})}
        d.section("Sigilli dei giorni citati")
        d.table(["Giorno", "Flusso", "Sigillo", "Ultima verifica"],
                [[g, f, s.hash_sigillo if s else "giorno non ancora sigillato",
                  "" if s is None or s.verifica_ok is None else "integro" if s.verifica_ok else "NON integro"]
                 for g, f in giorni for s in [sigilli.get((g, f))]], widths=[1, 1, 5, 1.2])
    d.section("Esito")
    d.para(ind.esito or ("Non ancora scritto." if ind.aperta else "Nessun esito scritto."))
    return d.build()
