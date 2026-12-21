"""«Porta nel Registro OFI»: una voce MOD.174 nata da un evento di un altro modulo.

Si apre il modulo di inserimento già compilato: la voce nasce solo quando una persona la salva.
Un evento ha al massimo una voce. Chi non può vedere l'evento nel suo modulo non può leggerne i
dati da qui; nella descrizione non entrano mai i nomi delle persone coinvolte.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from gestione_specifiche.models import RegistroOFI


@dataclass(frozen=True)
class Fonte:
    modello: tuple[str, str]
    modulo: str
    rotta: str
    etichetta: str
    tipo: str = RegistroOFI.TIPO_OFI
    norma: str = "norma_en9100"


FONTI = {
    "nc": Fonte(("anomalie", "anomalianc"), "anomalie", "anomalie_nc_dettaglio", "Non conformità {}", RegistroOFI.TIPO_NC),
    "incidente": Fonte(("rilevazione_incidenti", "rilevazioneincidente"), "rilevazione_incidenti",
                       "rilevazione_incidenti:dettaglio", "Segnalazione di sicurezza #{}", norma="norma_iso45001"),
    "suggerimento": Fonte(("suggestion_corner", "suggestioncorner"), "suggestion_corner",
                          "suggestion_corner:dettaglio", "Suggerimento SC#{}"),
}
PER_MODELLO = {f.modello[1]: k for k, f in FONTI.items()}


def _tipo(chiave: str) -> ContentType:
    return ContentType.objects.get_by_natural_key(*FONTI[chiave].modello)


def url_evento(chiave: str, pk: int) -> str:
    return reverse(FONTI[chiave].rotta, args=[pk])


def etichetta(chiave: str, oggetto) -> str:
    return FONTI[chiave].etichetta.format(oggetto.protocollo if chiave == "nc" else oggetto.pk)


def voce_esistente(chiave: str, pk: int):
    return RegistroOFI.objects.filter(content_type=_tipo(chiave), object_id=pk).order_by("pk").first()


def evento_visibile(request, chiave: str, pk: int):
    """L'evento, solo se chi guarda può aprirlo nel suo modulo; altrimenti None."""
    from core.middleware import acl_allows_path

    if chiave not in FONTI or not acl_allows_path(url_evento(chiave, pk), django_user=request.user, request=request):
        return None
    if chiave == "suggerimento":
        from suggestion_corner.permissions import visible_segnalazioni
        return visible_segnalazioni(request.user).filter(pk=pk).first()
    oggetto = _tipo(chiave).model_class().objects.filter(pk=pk).first()
    if oggetto is None:
        return None
    if chiave == "nc":
        from anomalie.nc_views import _permessi
        return oggetto if _permessi(request, oggetto)["vede"] else None
    from rilevazione_incidenti.views import _get_impostazioni, _nega_se_non_visibile, _use_local

    # Con le rilevazioni su SharePoint l'id della pagina non è quello del database locale.
    if not _use_local(_get_impostazioni()):
        return None
    return oggetto if _nega_se_non_visibile(request, oggetto.as_sp_fields()) is None else None


def iniziali(chiave: str, oggetto) -> dict:
    """Valori proposti nel modulo di inserimento."""
    from sistema_gestione.services.processi_collegati import eventi

    fonte = FONTI[chiave]
    if chiave == "nc":
        testo = f"Dalla non conformità {oggetto.protocollo}, OP {oggetto.op_titolo}" + (
            f", P/N {oggetto.part_number}" if oggetto.part_number else "")
    elif chiave == "incidente":
        testo = f"{oggetto.get_tipo_evento_display()}" + (f", reparto {oggetto.reparto}" if oggetto.reparto else "")
        if oggetto.descrizione_avvenimento.strip():
            testo += f"\n{oggetto.descrizione_avvenimento.strip()}"
    else:
        testo = (oggetto.opportunity or "").strip()
    dati = {"tipo": fonte.tipo, "fonte": "INTERNO", "ref": etichetta(chiave, oggetto)[:100],
            "modulo_origine": fonte.modulo, "opportunita": testo, fonte.norma: True}
    processo = next((e.processo_id for e in eventi([chiave]) if e.pk == oggetto.pk), None)
    if processo:
        dati["processo_sgi"] = processo
    return dati


def collega(voce, chiave: str, oggetto) -> None:
    voce.content_type = _tipo(chiave)
    voce.object_id = oggetto.pk
    voce.modulo_origine = FONTI[chiave].modulo
