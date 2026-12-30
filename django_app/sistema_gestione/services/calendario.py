"""Calendario unico degli audit: interni (1P), dei clienti (2P), di enti e autorità (3P).

Mette insieme ciò che ha una data, ciò che ha solo il mese e ciò che ci si aspetta (celle del
programma MOD.034 senza audit, ricorrenze, sorveglianze dei certificati). Le voci attese si
calcolano ogni volta: diventano audit solo quando qualcuno preme «Pianifica».
"""
from __future__ import annotations

from datetime import date, timedelta

from django.urls import reverse

from ..models import Audit, AuditEsterno, CellaProgramma, Certificazione, etichetta_periodo
from .programma import _programmi_in_vigore

PARTI = {"1P": "Interni (1P)", "2P": "Clienti (2P)", "3P": "Enti e autorità (3P)"}
# Un audit dello stesso certificato entro questi giorni dalla sorveglianza prevista la copre.
GIORNI_COPERTURA_SORVEGLIANZA = 60


def aggiungi_mesi(giorno: date, mesi: int) -> date:
    """Primo giorno del mese che cade ``mesi`` dopo."""
    indice = giorno.year * 12 + giorno.month - 1 + mesi
    return date(indice // 12, indice % 12 + 1, 1)


def _voce(parte, giorno, titolo, stato, tono, *, url="", periodo="", senza_data=False, pianifica="") -> dict:
    return {"parte": parte, "mese": giorno.month, "data": giorno, "titolo": titolo, "stato": stato, "tono": tono,
            "url": url, "periodo": periodo, "senza_data": senza_data, "pianifica": pianifica}


def _interni(anno: int, oggi: date) -> list[dict]:
    voci = []
    audit = Audit.objects.filter(data_inizio__year=anno).exclude(stato=Audit.STATO_ANNULLATO).order_by("data_inizio")
    for a in audit:
        in_ritardo = a.stato in (Audit.STATO_PIANIFICATO, Audit.STATO_PIANO_APPROVATO) and a.data_inizio < oggi
        tono = "ok" if a.stato == Audit.STATO_CHIUSO else "danger" if in_ritardo else ""
        voci.append(_voce("1P", a.data_inizio, a.numero, "In ritardo" if in_ritardo else a.get_stato_display(), tono,
                          url=reverse("sistema_gestione:audit_dettaglio", args=[a.pk]),
                          periodo=etichetta_periodo(a.data_inizio, False, a.data_fine)))
    celle = CellaProgramma.objects.filter(riga__programma__in=_programmi_in_vigore([anno])[:1], audit__isnull=True)
    for c in celle.select_related("riga").order_by("mese", "riga_id"):
        primo = date(anno, c.mese, 1)
        in_ritardo = aggiungi_mesi(primo, 1) <= oggi
        voci.append(_voce("1P", primo, c.riga.area, "In ritardo" if in_ritardo else c.get_stato_display(),
                          "danger" if in_ritardo else "warn", senza_data=True,
                          pianifica=f"{reverse('sistema_gestione:audit_nuovo')}?cella={c.pk}"))
    return voci


def _ricorrenze(anno: int) -> list[tuple[AuditEsterno, date, bool]]:
    """(ultimo audit della serie, mese atteso, è il primo atteso) per gli audit che si ripetono."""
    attese = []
    serie = AuditEsterno.objects.filter(ricorrenza_mesi__isnull=False, successivi__isnull=True,
                                        data_inizio__year__lte=anno).select_related("certificazione")
    for a in serie.order_by("data_inizio", "pk"):
        numero = 1
        mese = aggiungi_mesi(a.data_inizio, a.ricorrenza_mesi)
        while mese.year <= anno:
            if mese.year == anno:
                attese.append((a, mese, numero == 1))
            numero += 1
            mese = aggiungi_mesi(a.data_inizio, a.ricorrenza_mesi * numero)
    return attese


def _titolo(audit: AuditEsterno) -> str:
    return audit.titolo if audit.is_self else f"{audit.ente} · {audit.get_tipo_display()}"


def _esterni(anno: int, oggi: date) -> list[dict]:
    voci = []
    for a in AuditEsterno.objects.filter(data_inizio__year=anno).order_by("data_inizio", "pk"):
        in_ritardo = a.stato == AuditEsterno.STATO_PIANIFICATO and a.data_limite < oggi
        tono = ("ok" if a.stato == AuditEsterno.STATO_CHIUSO else "danger" if in_ritardo
                else "warn" if a.data_da_definire else "")
        stato = "In ritardo" if in_ritardo else "Data da definire" if a.data_da_definire else a.get_stato_display()
        voci.append(_voce(a.parte, a.data_inizio, _titolo(a), stato, tono,
                          url=reverse("sistema_gestione:esterni_audit", args=[a.pk]),
                          periodo="" if a.data_da_definire else a.periodo, senza_data=a.data_da_definire))
    ricorrenze = _ricorrenze(anno)
    nuovo = reverse("sistema_gestione:esterni_audit_nuovo")
    nuovo_self = reverse("sistema_gestione:self_audit_nuovo")
    for a, mese, primo_atteso in ricorrenze:
        in_ritardo = aggiungi_mesi(mese, 1) <= oggi
        voci.append(_voce(a.parte, mese, _titolo(a),
                          "In ritardo" if in_ritardo else "Previsto", "danger" if in_ritardo else "warn",
                          senza_data=True,
                          # Si pianifica in ordine: il successivo si crea dopo il primo atteso.
                          pianifica=f"{nuovo_self if a.is_self else nuovo}?da_audit={a.pk}&mese={mese:%Y-%m}"
                          if primo_atteso else ""))
    margine = timedelta(days=GIORNI_COPERTURA_SORVEGLIANZA)
    for c in Certificazione.objects.filter(attiva=True, prossima_sorveglianza__year=anno):
        prevista = c.prossima_sorveglianza
        if c.audit.filter(data_inizio__gte=prevista - margine).exists() or any(
                a.certificazione_id == c.pk and abs(mese - prevista) <= margine for a, mese, _p in ricorrenze):
            continue
        in_ritardo = prevista < oggi
        voci.append(_voce("3P", prevista, f"{c.ente} · Sorveglianza {c.nome_breve}",
                          "In ritardo" if in_ritardo else "Previsto", "danger" if in_ritardo else "warn",
                          url=reverse("sistema_gestione:esterni_certificazione_scheda", args=[c.pk]),
                          periodo=f"entro il {prevista:%d/%m/%Y}", senza_data=True,
                          pianifica=f"{nuovo}?certificazione={c.pk}"))
    return voci


def voci_anno(anno: int, oggi: date, parte: str = "") -> list[dict]:
    voci = _interni(anno, oggi) if parte in ("", "1P") else []
    voci += [v for v in _esterni(anno, oggi) if not parte or v["parte"] == parte]
    return sorted(voci, key=lambda v: (v["mese"], v["senza_data"], v["data"], v["parte"], v["titolo"]))


def calendario_anno(anno: int, oggi: date, parte: str = "") -> dict:
    voci = voci_anno(anno, oggi, parte)
    mesi = [{"primo": date(anno, n, 1), "corrente": (anno, n) == (oggi.year, oggi.month),
             "voci": [v for v in voci if v["mese"] == n]} for n in range(1, 13)]
    return {"mesi": mesi, "totale": len(voci), "precedente": anno - 1, "successivo": anno + 1}
