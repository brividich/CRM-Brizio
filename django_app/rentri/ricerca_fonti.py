"""Fonti di «Cerca o vai a…» e dell'Assistente per il Registro rifiuti (RENTRI).

- ``eer``: il catalogo europeo dei rifiuti (codice, pericolosità, descrizione ufficiale) con quanti
  movimenti validi lo usano. L'assistente legge ogni voce intera.
- ``rifiuto``: i movimenti del registro (carichi, scarichi, rettifiche). L'assistente legge ogni
  movimento valido con tutti i dati di registro e i collegamenti; mai chi l'ha inserito,
  consolidato o annullato (nomi di persone) né l'allegato (formulario privato).

Permessi: la stessa decisione dell'``ACLMiddleware`` sulle pagine che i link aprono
(``/rentri/elenco/`` e ``/rentri/<id>/``). Fail-closed.
"""
from __future__ import annotations

import logging
import re

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, parole, riga

logger = logging.getLogger(__name__)


def _acl(request, path: str) -> bool:
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    try:
        from core.middleware import acl_allows_path

        return bool(acl_allows_path(path, django_user=user, legacy_user=getattr(request, "legacy_user", None),
                                    request=request))
    except Exception:
        logger.warning("ricerca_fonti rentri: ACL di %s non valutata", path, exc_info=True)
        return False


def _cifre(testo: str) -> str:
    """Le cifre di un codice EER scritto in qualunque forma («15 01 06*», «150106»)."""
    return re.sub(r"\D", "", testo or "")[:6]


def _url_elenco(codice_sei: str) -> str:
    return f"{reverse('rentri_elenco')}?q={codice_sei}"


class FonteEER(Fonte):
    chiave = "eer"
    tipo = "rifiuto"
    etichetta = "Codice EER (catalogo rifiuti)"
    limite = 5
    modello_firma = ("rentri.CatalogoEER", "")

    def puo_vedere(self, request) -> bool:
        return _acl(request, reverse("rentri_elenco"))

    def firma(self) -> tuple:
        from .models import RegistroRifiuti

        from django.db.models import Max

        dati = RegistroRifiuti.objects.aggregate(u=Max("updated_at"))
        return super().firma() + (RegistroRifiuti.objects.count(), str(dati["u"] or ""))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import CatalogoEER

        cifre = _cifre(q)
        if len(cifre) >= 2 and re.fullmatch(r"[\d\s.\-*]+", q.strip()):
            qs = CatalogoEER.objects.filter(codice__startswith=cifre)
        else:
            filtro = Q()
            for parola in parole(q):
                filtro &= Q(descrizione__icontains=parola)
            qs = CatalogoEER.objects.filter(filtro)
        return [{
            "label": f"EER {v.codice_esteso}",
            "sub": "pericoloso" if v.pericoloso else "non pericoloso",
            "preview": v.descrizione[:160],
            "url": _url_elenco(v.codice),
        } for v in qs.order_by("codice")[: self.limite]]

    def brani(self):
        from .models import CatalogoEER, RegistroRifiuti

        uso: dict[str, list] = {}
        for codice, data in RegistroRifiuti.objects.attivi().values_list("codice", "data"):
            sei = _cifre(codice)
            if len(sei) == 6:
                voce = uso.setdefault(sei, [0, None])
                voce[0] += 1
                if data and (voce[1] is None or data > voce[1]):
                    voce[1] = data
        for v in CatalogoEER.objects.order_by("codice"):
            n, ultimo = uso.get(v.codice, (0, None))
            yield Brano(
                chiave=f"eer:{v.pk}",
                titolo=f"EER {v.codice_esteso} – {v.descrizione[:120]}",
                url=_url_elenco(v.codice),
                contesto="RENTRI · catalogo europeo dei rifiuti",
                righe=[
                    riga("Codice EER", v.codice_esteso),
                    riga("Pericoloso", v.pericoloso),
                    riga("Descrizione ufficiale", v.descrizione),
                    f"Movimenti validi a registro con questo codice: {n}",
                    riga("Ultimo movimento", ultimo),
                ],
            )


class FonteMovimenti(Fonte):
    chiave = "rifiuto"
    tipo = "rifiuto"
    etichetta = "Movimento del registro rifiuti"
    limite = 5
    modello_firma = ("rentri.RegistroRifiuti", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _acl(request, reverse("rentri_dettaglio", args=[0]))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import RegistroRifiuti

        filtro = Q()
        for parola in parole(q):
            alt = (Q(id_registrazione__icontains=parola) | Q(codice__icontains=parola)
                   | Q(arrivo_fir__icontains=parola) | Q(rif_op__icontains=parola)
                   | Q(note_rentri__icontains=parola))
            cifre = _cifre(parola)
            if len(cifre) == 6 and re.fullmatch(r"[\d\s.\-*]+", parola):
                esteso = f"{cifre[0:2]} {cifre[2:4]} {cifre[4:6]}"
                alt |= Q(codice__icontains=esteso)
            filtro &= alt
        righe = []
        for m in RegistroRifiuti.objects.filter(filtro).order_by("-data", "-id")[: self.limite]:
            sub = [m.get_tipo_display(), m.data.strftime("%d/%m/%Y") if m.data else "", m.codice]
            if m.quantita is not None:
                sub.append(f"{m.quantita.normalize():f} {m.unita or ''}".strip())
            if m.annullato:
                sub.append("annullato")
            righe.append({
                "label": f"Movimento {m.id_registrazione or m.pk}",
                "sub": " · ".join(s for s in sub if s),
                "preview": (m.note_rentri or "")[:160],
                "url": reverse("rentri_dettaglio", args=[m.pk]),
            })
        return righe

    def brani(self):
        from .models import RegistroRifiuti

        for m in RegistroRifiuti.objects.attivi().order_by("-data", "-id").iterator(chunk_size=500):
            quantita = f"{m.quantita.normalize():f} {m.unita or ''}".strip() if m.quantita is not None else ""
            rettifica = f"{m.rettifica_scarico.normalize():f}" if m.rettifica_scarico is not None else ""
            yield Brano(
                chiave=f"rifiuto:{m.pk}",
                titolo=f"Movimento rifiuti {m.id_registrazione or m.pk} – {m.get_tipo_display()} {m.codice}".strip(),
                url=reverse("rentri_dettaglio", args=[m.pk]),
                contesto="RENTRI · registro cronologico di carico e scarico",
                righe=[
                    riga("Numero di registrazione", m.id_registrazione),
                    riga("Tipo", m.get_tipo_display()),
                    riga("Data", m.data),
                    riga("Codice EER", m.codice),
                    riga("Quantità", quantita),
                    riga("Pericolosità", m.pericolosita),
                    riga("Classi di pericolo", m.classi_hp if m.pericolosita else ""),
                    riga("Riferimento ad altre operazioni", m.rif_op),
                    riga("Rettifica dello scarico", rettifica),
                    riga("Arrivo FIR", m.arrivo_fir),
                    riga("Trasmesso al RENTRI", m.rentri_si_no),
                    riga("Consolidato", bool(m.salva or m.consolidato_il)),
                    riga("Consolidato il", m.consolidato_il),
                    riga("Note", m.note_rentri),
                    riga("Origine del dato", m.get_origine_display()),
                ],
            )


FONTI = [FonteEER(), FonteMovimenti()]
