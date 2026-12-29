"""Fonti di «Cerca o vai a…» e dell'Assistente AI per Specifiche e Registro OFI/NC.

- Specifiche: solo ricerca. Il testo lo legge già l'assistente da ``_load_sgi_specifiche_chunks``
  (``ai_assistant/services.py``, fonte ``spec:``): stesse regole, cioè solo specifiche «S3 · In validità»
  e fuori dalla deny-list roster (``OLLAMA_RAG_SGI_EXCLUDE``).
- Registro OFI/NC (MOD.174): ricerca e scheda completa per l'assistente. Visibilità per riga come la
  scheda ``registro_ofi:dettaglio``: chi consulta il registro vede tutte le voci, gli altri solo quelle di
  cui sono responsabili.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, parole, q_parole, riga

logger = logging.getLogger(__name__)


def _puo_aprire(request, path: str) -> bool:
    """Stessa decisione dell'``ACLMiddleware`` sulla pagina che il link apre. Fail-closed."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    try:
        from core.ricerca_contenuti import acl_consente

        return acl_consente(request, path)
    except Exception:
        logger.warning("ricerca_fonti gestione_specifiche: ACL di %s non valutata", path, exc_info=True)
        return False


# ── Specifiche (solo ricerca) ────────────────────────────────────────────────


class FonteSpecifiche(Fonte):
    chiave = "specifica_k"
    tipo = "specifica"
    etichetta = "Specifiche cliente"

    def puo_vedere(self, request) -> bool:
        # La scheda è ``@login_required`` + ACLMiddleware (binding di ``gestione_specifiche:dettaglio``).
        return _puo_aprire(request, reverse("gestione_specifiche:dettaglio", args=[0]))

    def cerca(self, request, q: str) -> list[dict]:
        from ai_assistant.services import _sgi_excluded_by_keyword

        from . import constants as C
        from .models import Specifica

        qs = (Specifica.objects.filter(stato=C.STATO_IN_VALIDITA)
              .filter(q_parole(q, ("codice", "titolo", "cliente", "revisione")))
              .only("id", "codice", "revisione", "titolo", "cliente", "tag", "data_verifica")
              .order_by("codice", "-updated_at"))
        righe = []
        for s in qs[: self.limite * 3]:
            if _sgi_excluded_by_keyword(s.codice, s.titolo):
                continue
            righe.append({
                "label": f"{s.codice} rev. {s.revisione}" if s.revisione else s.codice,
                "sub": " · ".join(x for x in (s.titolo, s.cliente, "In validità") if x),
                "url": reverse("gestione_specifiche:dettaglio", args=[s.pk]),
            })
            if len(righe) >= self.limite:
                break
        return righe


# ── Registro OFI / NC (MOD.174) ──────────────────────────────────────────────

_CAMPI_TESTO_OFI = (
    "ref", "tipo", "fonte", "processo", "rif_norma", "opportunita", "plan", "do", "verifica", "act",
    "note", "proprietario", "owner_processo", "modulo_origine",
)


def _vede_registro(request) -> bool:
    """Chi consulta il registro completo (``registro_ofi.views._puo_vedere``, prima metà)."""
    try:
        from core.acl_v2 import request_has_permission_code
        from registro_ofi.acl_bootstrap import PERM_OFI_VIEW

        return bool(request_has_permission_code(request, PERM_OFI_VIEW))
    except Exception:
        logger.warning("ricerca_fonti: permesso del registro OFI non valutato", exc_info=True)
        return False


def _voci_visibili(request):
    """Le voci che la scheda farebbe aprire: tutte a chi consulta il registro, altrimenti le proprie e quelle del reparto."""
    from .models import RegistroOFI
    from .registro_ofi import q_visibili

    if _vede_registro(request):
        return RegistroOFI.objects.all()
    return RegistroOFI.objects.filter(q_visibili(request.user))


def _nome_utente(u) -> str:
    if u is None:
        return ""
    return (u.get_full_name() or u.get_username() or "").strip()


class FonteRegistroOFI(Fonte):
    chiave = "ofi"
    tipo = "audit"
    etichetta = "Registro OFI/NC"
    per_riga = True
    modello_firma = ("gestione_specifiche.RegistroOFI", "updated_at")

    def puo_vedere(self, request) -> bool:
        # ``registro_ofi:dettaglio`` è legato a ``registro_ofi.mie.view``; la vista ripete il controllo per riga.
        return _puo_aprire(request, reverse("registro_ofi:dettaglio", args=[0]))

    def chiavi_consentite(self, request) -> set[str]:
        if not self.puo_vedere(request):
            return set()
        if _vede_registro(request):
            return {f"{self.prefisso}*"}
        return {f"{self.prefisso}{pk}" for pk in _voci_visibili(request).values_list("pk", flat=True)}

    def cerca(self, request, q: str) -> list[dict]:
        from .models import AttivitaOFI

        filtro = Q()
        for parola in parole(q):
            alternativa = q_parole(parola, _CAMPI_TESTO_OFI) | Q(
                pk__in=AttivitaOFI.objects.filter(q_parole(parola, ("descrizione", "esito"))).values("voce_id"))
            numero = parola.lstrip("#")
            if numero.isdigit():
                alternativa |= Q(numero=int(numero))
            filtro &= alternativa
        qs = _voci_visibili(request).filter(filtro).order_by("-numero")
        righe = []
        for v in qs[: self.limite]:
            sub = [v.get_fase_display(), v.processo]
            if v.data_richiesta and not v.is_chiuso:
                sub.append(f"scadenza {v.data_richiesta:%d/%m/%Y}")
            righe.append({
                "label": f"{v.tipo} {v.numero}" + (f" · {v.ref}" if v.ref else ""),
                "sub": " · ".join(x for x in sub if x),
                "preview": (v.opportunita or "")[:160],
                "url": reverse("registro_ofi:dettaglio", args=[v.pk]),
            })
        return righe

    def brani(self):
        from .models import RegistroOFI

        voci = (RegistroOFI.objects.select_related("responsabile", "processo_sgi", "content_type")
                .prefetch_related("azioni", "allegati", "eventi", "attivita__responsabile").order_by("-numero"))
        for v in voci:
            try:
                yield self._brano(v)
            except Exception:
                logger.warning("ricerca_fonti: voce OFI %s non letta", v.pk, exc_info=True)

    def _brano(self, v) -> Brano:
        from gestione_specifiche.registro_ofi import car_collegata

        tipo = dict(v.TIPO_CHOICES).get(v.tipo, v.tipo)
        stato = "Chiusa" if v.is_chiuso else ("Aperta, scaduta" if v.is_scaduto else "Aperta")
        processo = v.processo
        if v.processo_sgi_id:
            p = v.processo_sgi
            catalogo = f"{p.codice} {p.nome}".strip()
            processo = catalogo if not v.processo or v.processo in catalogo else f"{catalogo} · {v.processo}"
        try:
            from registro_ofi.collegamenti import origine as origine_di

            origine = origine_di(v)
        except Exception:
            origine = None
        car = car_collegata(v)
        stato_car = "nessuna" if car is None else ("chiusa" if car.chiusa_il else "aperta")

        righe = [
            riga("Numero", v.numero),
            riga("Tipo", f"{v.tipo} ({tipo})"),
            riga("REF", v.ref),
            riga("Stato", stato),
            riga("Fase PDCA", v.get_fase_display()),
            riga("Priorità", v.get_priorita_display()),
            riga("Data apertura", v.data_apertura),
            riga("Data richiesta chiusura (scadenza)", v.data_richiesta),
            riga("Data chiusura", v.data_chiusura),
            riga("Giorni aperta", v.giorni_aperta),
            riga("Modulo d'origine", v.modulo_display if v.modulo_origine else ""),
            riga("Origine", origine["etichetta"] if origine else "Inserita a mano"),
            riga("Fonte del rilievo", v.fonte),
            riga("Normative", v.norme_sigle),
            riga("Rif. norma/paragrafo", v.rif_norma),
            riga("Processo/area", processo),
            riga("Responsabile", _nome_utente(v.responsabile)),
            riga("Owner di processo", v.owner_processo),
            riga("Proprietario", v.proprietario),
            riga("Opportunità / descrizione", v.opportunita),
            riga("PLAN (pianificazione, analisi e causa)", v.plan),
            riga("DO (attuazione)", v.do),
            riga("CHECK (verifica ed esito)", v.verifica),
            riga("ACT (consolidamento)", v.act),
            riga("Azione correttiva (CAR)", stato_car),
            riga("Allegato/link", v.allegato_link if v.allegato_link_sicuro else ""),
            riga("Note", v.note),
        ]
        attivita = list(v.attivita.all())
        if attivita:
            righe.append(f"Attività ({len(attivita)}):")
            for a in attivita:
                parti = [a.descrizione, _nome_utente(a.responsabile), "fatta" if a.fatta_il else "da fare"]
                if a.scadenza:
                    parti.append(f"scadenza {a.scadenza:%d/%m/%Y}")
                if a.esito:
                    parti.append(a.esito)
                righe.append("- " + " · ".join(p for p in parti if p))
        azioni = list(v.azioni.all())
        if azioni:
            righe.append(f"Azioni collegate ({len(azioni)}):")
            for az in azioni:
                parti = [az.documento_cn or "Azione", az.get_stato_display()]
                if az.tipo_azione:
                    parti.append(az.tipo_azione)
                if az.data_approvazione:
                    parti.append(f"approvata il {az.data_approvazione:%d/%m/%Y}")
                righe.append("- " + " · ".join(parti))
        allegati = list(v.allegati.all())
        if allegati:
            righe.append("Evidenze allegate: " + ", ".join(
                a.nome + (f" ({a.descrizione})" if a.descrizione else "") for a in allegati))
        eventi = list(v.eventi.all())
        if eventi:
            righe.append(f"Cronologia ({len(eventi)} eventi, dal più recente):")
            for ev in eventi[:30]:
                parti = [f"{ev.quando:%d/%m/%Y}", ev.get_tipo_display()]
                if ev.da or ev.a:
                    parti.append(f"{ev.da or '—'} → {ev.a or '—'}")
                if ev.nota:
                    parti.append(ev.nota)
                righe.append("- " + " · ".join(parti))
        return Brano(
            chiave=f"{self.prefisso}{v.pk}",
            titolo=f"{v.tipo} n. {v.numero}" + (f" — {v.processo}" if v.processo else ""),
            url=reverse("registro_ofi:dettaglio", args=[v.pk]),
            righe=righe,
            contesto=f"Registro OFI/NC (MOD.174) · {tipo}",
        )

    def firma(self) -> tuple:
        from django.db.models import Count, Max

        from .models import AzioneOFI, RegistroOFIEvento

        base = super().firma()
        az = AzioneOFI.objects.filter(registro__isnull=False).aggregate(n=Count("pk"), u=Max("updated_at"))
        ev = RegistroOFIEvento.objects.aggregate(n=Count("pk"), u=Max("quando"))
        return base + tuple(str(x) for x in (az["n"], az["u"], ev["n"], ev["u"]))


FONTI = [FonteSpecifiche(), FonteRegistroOFI()]
