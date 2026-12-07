"""Fonte di «Cerca o vai a…» e dell'Assistente AI per gli asset critici sorvegliati (Contatori IT › Asset critici).

Si vede con lo stesso controllo della pagina (decisione ACL del percorso). L'assistente legge per ogni asset lo
stato attuale, il motivo, chi se ne occupa e le cadute degli ultimi tre mesi mese per mese: così risponde a
«quali telecamere sono giù?» o «quante cadute ha avuto la telecamera del cancello a novembre?».
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core.ricerca_contenuti import Brano, Fonte, q_parole, riga

logger = logging.getLogger(__name__)
MESI_STORICO = 3


def _path_ok(request, path: str) -> bool:
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("contatori: ACL del percorso %s non valutata", path, exc_info=True)
        return False


class FonteAssetCritico(Fonte):
    chiave = "assetcritico"
    tipo = "assetcritico"
    etichetta = "Asset critici"

    def puo_vedere(self, request) -> bool:
        user = getattr(request, "user", None)
        return bool(getattr(user, "is_authenticated", False)) and _path_ok(request, reverse("contatori:sorveglianza"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import SorveglianzaAsset

        stati = dict(SorveglianzaAsset.Stato.choices)
        qs = SorveglianzaAsset.objects.select_related("asset").filter(
            q_parole(q, ("asset__name", "asset__asset_tag", "asset__assignment_location", "asset__reparto", "note")))
        url = reverse("contatori:sorveglianza")
        return [{
            "label": s.asset.name,
            "sub": " · ".join(x for x in (
                "In manutenzione" if s.in_manutenzione else stati.get(s.stato, s.stato),
                s.asset.assignment_location or s.asset.reparto or "",
                (s.ultimo_esito or {}).get("motivo", "") if s.stato in (SorveglianzaAsset.Stato.GIU, SorveglianzaAsset.Stato.ATTENZIONE) else "",
                "" if s.attivo else "sospeso",
            ) if x)[:200],
            "url": url,
        } for s in qs.order_by("asset__name")[: self.limite]]

    def firma(self) -> tuple:
        from django.db.models import Count, Max

        from .models import EventoSorveglianza, SorveglianzaAsset

        a = SorveglianzaAsset.objects.aggregate(n=Count("pk"), ultimo=Max("aggiornato_il"), stato=Max("stato_dal"))
        e = EventoSorveglianza.objects.aggregate(ultimo=Max("inizio"), fine=Max("fine"))
        return tuple(str(v or "") for v in (a["n"], a["ultimo"], a["stato"], e["ultimo"], e["fine"]))

    def brani(self):
        from . import sorveglianza as sv
        from .models import EventoSorveglianza, SorveglianzaAsset

        stati = dict(SorveglianzaAsset.Stato.choices)
        ora = timezone.now()
        url = reverse("contatori:sorveglianza")
        mesi = []
        inizio = timezone.localtime(ora).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        for _ in range(MESI_STORICO):
            fine = (inizio + timedelta(days=32)).replace(day=1)
            mesi.append((inizio, min(fine, ora)))
            inizio = (inizio - timedelta(days=1)).replace(day=1)
        for s in SorveglianzaAsset.objects.select_related("asset", "switch", "ticket").order_by("asset__name"):
            a = s.asset
            esito = s.ultimo_esito or {}
            righe = [
                riga("Stato", "in manutenzione" if s.in_manutenzione else stati.get(s.stato, s.stato)),
                riga("Sorveglianza attiva", s.attivo),
                riga("Motivo", esito.get("motivo", "")),
                riga("Nello stato attuale dal", timezone.localtime(s.stato_dal).strftime("%d/%m/%Y %H:%M") if s.stato_dal else ""),
                riga("Se ne occupa", s.preso_in_carico_da),
                riga("Ticket", s.ticket.numero_ticket if s.ticket_id and s.ticket else ""),
                riga("Tipo", a.get_asset_type_display()),
                riga("Codice asset", a.asset_tag),
                riga("Dove", a.assignment_location or a.reparto),
                riga("Switch", f"{s.switch.nome} porta {s.porta_switch}" if s.switch_id else ""),
                riga("Controlli", [f"{nome}: {e.get('testo', '')}" for nome, e in sv.controlli_di(esito)]),
                riga("Manutenzione ricorrente", s.manut_motivo_ricorrente if s.giorni_manutenzione() else ""),
                riga("Disponibilità ultimi 30 giorni", f"{sv.disponibilita(s, 30, ora)} %" if sv.disponibilita(s, 30, ora) is not None else ""),
            ]
            for da, a_ in mesi:
                if a_ <= s.creato_il:
                    continue
                d = sv.disponibilita_periodo(s, da, a_)
                righe.append(f"{sv.MESI[da.month - 1]} {da.year}: {d['cadute']} cadut{'a' if d['cadute'] == 1 else 'e'}, "
                             f"{d['minuti_giu']} minuti non raggiungibile"
                             + (f", disponibilità {d['percentuale']} %" if d["percentuale"] is not None else ""))
            ultime = EventoSorveglianza.objects.filter(sorveglianza=s, tipo=EventoSorveglianza.Tipo.GIU).order_by("-inizio")[:5]
            for e in ultime:
                righe.append(f"Caduta del {timezone.localtime(e.inizio):%d/%m/%Y %H:%M}: "
                             + (f"durata {sv._durata(e.inizio, e.fine)}" if e.fine else "ancora in corso")
                             + (f" · {e.testo}" if e.testo else ""))
            yield Brano(chiave=f"{self.chiave}:{s.pk}", titolo=f"Asset critico {a.name}", url=url,
                        contesto="Contatori IT · asset critici sorvegliati", righe=[r for r in righe if r])


FONTI = [FonteAssetCritico()]
