"""Fonte di «Cerca o vai a…» e dell'Assistente AI per le Attrezzature.

La scheda ``attrezzature:detail`` è ``@login_required`` + ACLMiddleware (``attrezzature.attrezzature.view``),
senza filtri per riga: chi apre la pagina vede ogni attrezzatura. Il brano riporta quello che mostra la
scheda (stato, disponibilità, P/N, KICK-OFF collegati, storico avanzamento, task, note operative) più le
note di consegna (le note tecniche no: la scheda non le mostra). Le SMO dell'attrezzatura restano fuori: in pagina si vedono solo con il
permesso del modulo SMO.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, parole, riga

logger = logging.getLogger(__name__)


def _puo_aprire(request, path: str) -> bool:
    """Stessa decisione dell'``ACLMiddleware`` sulla pagina che il link apre. Fail-closed."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    try:
        from core.middleware import acl_allows_path

        return bool(acl_allows_path(path, django_user=user, legacy_user=getattr(request, "legacy_user", None),
                                    request=request))
    except Exception:
        logger.warning("ricerca_fonti attrezzature: ACL di %s non valutata", path, exc_info=True)
        return False


def _filtro(q: str) -> Q:
    """Ogni parola nel codice, descrizione, P/N (anche quelli collegati) o cliente/nome dei KICK-OFF collegati."""
    from .models import AttrezzaturaKickoffLink, AttrezzaturaPartNumber

    filtro = Q()
    for parola in parole(q):
        pn = AttrezzaturaPartNumber.objects.filter(part_number__icontains=parola).values("attrezzatura_id")
        kickoff = AttrezzaturaKickoffLink.objects.filter(
            Q(project__client_name__icontains=parola) | Q(project__name__icontains=parola)
            | Q(part_number_snapshot__icontains=parola)).values("attrezzatura_id")
        filtro &= (Q(codice__icontains=parola) | Q(descrizione__icontains=parola) | Q(part_number__icontains=parola)
                   | Q(pk__in=pn) | Q(pk__in=kickoff))
    return filtro


class FonteAttrezzature(Fonte):
    chiave = "attrezzatura"
    tipo = "attrezzatura"
    etichetta = "Attrezzature"
    modello_firma = ("attrezzature.Attrezzatura", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _puo_aprire(request, reverse("attrezzature:detail", args=[0]))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Attrezzatura

        qs = Attrezzatura.objects.filter(_filtro(q)).order_by("codice", "part_number", "id")
        righe = []
        for a in qs[: self.limite]:
            sub = [f"P/N {a.part_number}" if a.part_number else "", a.get_stato_display(),
                   a.get_disponibilita_stato_display()]
            if a.avanzamento_percentuale is not None:
                sub.append(f"{a.avanzamento_percentuale}%")
            if a.is_in_ritardo:
                sub.append("in ritardo")
            righe.append({
                "label": a.codice or "Attrezzatura senza codice",
                "sub": " · ".join(x for x in sub if x),
                "preview": a.descrizione[:160],
                "url": reverse("attrezzature:detail", args=[a.pk]),
            })
        return righe

    def brani(self):
        from .models import Attrezzatura

        qs = (Attrezzatura.objects
              .prefetch_related("part_numbers", "avanzamenti", "tasks", "note",
                                "kickoff_links__project", "kickoff_links__task", "kickoff_links__attrezzatura_task")
              .order_by("codice", "part_number", "id"))
        for a in qs:
            try:
                yield self._brano(a)
            except Exception:
                logger.warning("ricerca_fonti: attrezzatura %s non letta", a.pk, exc_info=True)

    def _brano(self, a) -> Brano:
        from .models import AttrezzaturaStato

        pn_collegati = [p.part_number for p in a.part_numbers.all() if p.part_number and p.part_number != a.part_number]
        clienti = sorted({l.project.client_name for l in a.kickoff_links.all() if l.project and l.project.client_name})
        righe = [
            riga("Codice", a.codice),
            riga("Descrizione", a.descrizione),
            riga("P/N principale", a.part_number),
            riga("Altri P/N associati", pn_collegati),
            riga("Cliente (dai KICK-OFF collegati)", clienti),
            riga("Numero pezzi", a.numero_pezzi),
            riga("Stato", a.get_stato_display()),
            riga("Disponibilità", a.get_disponibilita_stato_display()),
            riga("Avanzamento", f"{a.avanzamento_percentuale}%" if a.avanzamento_percentuale is not None else ""),
            riga("Consegna prevista", a.data_consegna_prevista),
            riga("In ritardo", "sì" if a.is_in_ritardo else ""),
            riga("Pronta per la produzione dal", a.pronta_produzione_at),
            riga("Motivo blocco", a.blocked_reason),
            riga("Note di consegna", a.note_consegna),
            riga("Origine import", a.origine_import),
        ]
        links = list(a.kickoff_links.all())
        if links:
            righe.append(f"KICK-OFF collegati ({len(links)}):")
            for l in links:
                parti = [l.get_relationship_type_display()]
                if l.project:
                    parti.append(f"KICK-OFF «{l.project.name}»" + (f" ({l.project.client_name})" if l.project.client_name else ""))
                if l.task:
                    parti.append(f"attività «{l.task.title}»")
                if l.attrezzatura_task:
                    parti.append(f"task «{l.attrezzatura_task.titolo}»")
                if l.part_number_snapshot:
                    parti.append(f"P/N {l.part_number_snapshot}")
                if l.notes:
                    parti.append(l.notes)
                righe.append("- " + " · ".join(parti))
        tasks = list(a.tasks.all())
        aperti = [t for t in tasks if t.is_open]
        chiusi = len(tasks) - len(aperti)
        if aperti:
            righe.append(f"Task aperti ({len(aperti)}):")
            for t in aperti:
                parti = [t.titolo, t.get_tipo_display(), t.get_stato_display(), f"priorità {t.get_priorita_display().lower()}"]
                if t.scadenza:
                    parti.append(f"scadenza {t.scadenza:%d/%m/%Y}" + (" (scaduto)" if t.is_overdue else ""))
                if t.blocked_reason:
                    parti.append(f"bloccato: {t.blocked_reason}")
                if t.descrizione:
                    parti.append(t.descrizione)
                righe.append("- " + " · ".join(parti))
        if chiusi:
            righe.append(riga("Task completati o annullati", chiusi))
        avanzamenti = list(a.avanzamenti.all())
        stati = dict(AttrezzaturaStato.choices)
        if avanzamenti:
            righe.append(f"Storico avanzamento ({len(avanzamenti)} voci, dal più recente):")
            for av in sorted(avanzamenti, key=lambda x: x.created_at, reverse=True)[:20]:
                parti = [f"{av.created_at:%d/%m/%Y}"]
                if av.stato_precedente or av.stato_nuovo:
                    parti.append(f"stato {stati.get(av.stato_precedente, av.stato_precedente) or '—'}"
                                 f" → {stati.get(av.stato_nuovo, av.stato_nuovo) or '—'}")
                if av.avanzamento_precedente is not None or av.avanzamento_nuovo is not None:
                    parti.append(f"avanzamento {av.avanzamento_precedente if av.avanzamento_precedente is not None else '—'}"
                                 f" → {av.avanzamento_nuovo if av.avanzamento_nuovo is not None else '—'}%")
                if av.nota:
                    parti.append(av.nota)
                righe.append("- " + " · ".join(parti))
        note = list(a.note.all())
        if note:
            righe.append(f"Note operative ({len(note)}):")
            for n in sorted(note, key=lambda x: x.created_at, reverse=True)[:20]:
                righe.append(f"- {n.created_at:%d/%m/%Y} · {n.testo}")
        titolo = a.codice or "Attrezzatura senza codice"
        if a.descrizione:
            titolo += f" — {a.descrizione}"
        return Brano(
            chiave=f"{self.prefisso}{a.pk}",
            titolo=titolo,
            url=reverse("attrezzature:detail", args=[a.pk]),
            righe=righe,
            contesto="Attrezzature" + (f" · P/N {a.part_number}" if a.part_number else ""),
        )

    def firma(self) -> tuple:
        from django.db.models import Count, Max

        from .models import AttrezzaturaKickoffLink, AttrezzaturaNota, AttrezzaturaTask

        t = AttrezzaturaTask.objects.aggregate(n=Count("pk"), u=Max("updated_at"))
        n = AttrezzaturaNota.objects.aggregate(n=Count("pk"), u=Max("created_at"))
        k = AttrezzaturaKickoffLink.objects.aggregate(n=Count("pk"), u=Max("updated_at"))
        return super().firma() + tuple(str(x) for x in (t["n"], t["u"], n["n"], n["u"], k["n"], k["u"]))


FONTI = [FonteAttrezzature()]
