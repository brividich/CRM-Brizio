"""Più programmi per una SMO (n.50, variante A).

Il primo programma resta nei campi della SMO (``programma``, ``revisione_prima``…) e ``SchedaModifica.save`` lo
copia nella riga 0 di ``SmoProgramma``; gli altri programmi con la stessa modifica sono le righe 1, 2, …
Una revisione per riga all'esecuzione, firme di esecutore e CQU uniche per tutta la SMO.
"""
from __future__ import annotations

from django.db.models import Q

from .models import SmoProgramma

MAX_ALTRI = 30
# Nel MOD.003 la riga «Programma» ne tiene al massimo tanti; oltre, «vedi allegato» e l'elenco a pagina 2.
MAX_NEL_MODULO = 3


def altri_da_post(post) -> list[dict]:
    """Gli «Altri programmi» del modulo (campi ripetuti ``altri_programma``…), senza righe vuote."""
    def lista(chiave):
        if hasattr(post, "getlist"):
            return post.getlist(chiave)
        v = post.get(chiave) or []        # dati da un dict (es. «+ Crea SMO» dall'anomalia): di solito niente
        return v if isinstance(v, list) else [v]

    nomi, rev, orig = lista("altri_programma"), lista("altri_revisione_prima"), lista("altri_programma_origine")
    out = []
    for i, nome in enumerate(nomi[:MAX_ALTRI]):
        nome = " ".join(str(nome or "").split())[:120]
        r = " ".join(str(rev[i] if i < len(rev) else "").split())[:20]
        o = " ".join(str(orig[i] if i < len(orig) else "").split())[:120]
        if nome or r or o:
            out.append({"programma": nome, "revisione_prima": r, "programma_origine": o})
    return out


def errori_altri(altri: list[dict], *, mod_programma: bool, primo: str) -> list[str]:
    if not altri:
        return []
    if not mod_programma:
        return ["Altri programmi: spunta «Programma» fra le tipologie."]
    if not (primo or "").strip():
        return ["Altri programmi: scrivi prima il primo programma."]
    if any(not a["programma"] for a in altri):
        return ["Altri programmi: ogni riga ha bisogno del nome del programma."]
    nomi = [primo.strip().upper()] + [a["programma"].upper() for a in altri]
    if len(set(nomi)) < len(nomi):
        return ["Altri programmi: lo stesso programma è scritto due volte."]
    return []


def altri(smo) -> list[SmoProgramma]:
    return [p for p in smo.elenco_programmi if p.ordine > 0]


def salva_altri(smo, righe: list[dict]) -> bool:
    """Sostituisce le righe 1..n con ``righe`` (le revisioni «dopo» già scritte restano se il programma resta).
    Ritorna True se qualcosa è cambiato."""
    prima = {p.programma.upper(): p for p in SmoProgramma.objects.filter(smo=smo, ordine__gt=0)}
    vecchie = [(p.programma, p.revisione_prima, p.programma_origine) for p in sorted(prima.values(), key=lambda p: p.ordine)]
    nuove = [(r["programma"], r["revisione_prima"], r["programma_origine"]) for r in righe]
    if vecchie == nuove:
        return False
    SmoProgramma.objects.filter(smo=smo, ordine__gt=0).delete()
    SmoProgramma.objects.bulk_create([
        SmoProgramma(smo=smo, ordine=i, programma=r["programma"], revisione_prima=r["revisione_prima"],
                     programma_origine=r["programma_origine"],
                     revisione_dopo=getattr(prima.get(r["programma"].upper()), "revisione_dopo", ""))
        for i, r in enumerate(righe, start=1)])
    smo.__dict__.pop("elenco_programmi", None)
    return True


def q_programma(q: str) -> Q:
    """Ricerca: il programma principale o uno qualsiasi degli altri (senza join, niente righe doppie)."""
    return Q(programma__icontains=q) | Q(pk__in=SmoProgramma.objects.filter(programma__icontains=q).values("smo_id"))
