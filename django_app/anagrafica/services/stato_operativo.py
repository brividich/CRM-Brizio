"""Stato operativo del dipendente: può operare nella mansione, oppure no?

Due cause rendono una persona **non idonea a operare**:

1. **Visita del cambio mansione mancante** (D.Lgs. 81/2008 art. 41 c. 2
   lett. d): la decorrenza dello spostamento è arrivata e l'adempimento VISITA
   obbligatorio è ancora aperto. Cosa ne segue lo decide
   ``ConfigSicurezzaOperativa.modalita_visita_mancante``:

   - ``SOLO_AVVISO`` (default): avviso visibile, nessun blocco;
   - ``DEROGA_AMMESSA``: non idoneo a operare, salvo deroga motivata e a
     termine (``DerogaOperativaVisita``);
   - ``BLOCCO``: non idoneo a operare, le deroghe non valgono.

2. **Giudizio di non idoneità** (temporanea o definitiva) sull'ultima visita
   corrente: blocca sempre, in qualunque modalità.

Con ``con_formazione=True`` (pagine della persona e organigramma del rischio, 14/12/2026) entra anche
la **formazione**: un corso obbligatorio scaduto o mai fatto, o una qualifica richiesta mancante,
scaduta, sospesa o revocata, dà **Avviso** (mai blocco). Non è un dato sanitario: il motivo si vede
anche senza il permesso visite. Le mail del cambio mansione e i contatori restano sulla sola visita.

Lo stato è **calcolato**, non salvato: non può restare indietro rispetto ai
dati. **Privacy:** ``etichetta`` e ``codice`` sono mostrabili a chi gestisce il
personale (preposti compresi); il *perché* (``motivi``) è un dato derivato da
quello sanitario e va mostrato solo a chi ha il permesso visite
(:meth:`StatoOperativo.motivi_visibili`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Iterable

from django.utils import timezone

OK = "OK"
AVVISO = "AVVISO"
DEROGA = "DEROGA"
NON_IDONEO = "NON_IDONEO_OPERARE"

MOTIVO_VISITA_MANCANTE = "VISITA_MANCANTE"
MOTIVO_GIUDIZIO = "GIUDIZIO_NON_IDONEITA"
MOTIVO_FORMAZIONE = "FORMAZIONE"
MOTIVI_SANITARI = (MOTIVO_VISITA_MANCANTE, MOTIVO_GIUDIZIO)

ESITI_NON_IDONEI = ("NON_IDONEO_TEMP", "NON_IDONEO_DEF")

# Etichette per chi non ha il permesso visite, e per mail e monitoring: non
# distinguono la causa.
ETICHETTA_NEUTRA_BLOCCO = "Non può operare: verificare con HR/RSPP"
ETICHETTA_NEUTRA_AVVISO = "Stato operativo da verificare"


@dataclass
class StatoOperativo:
    legacy_id: int
    codice: str = OK
    etichetta: str = ""
    motivi: list[str] = field(default_factory=list)
    adempimenti_ids: list[int] = field(default_factory=list)
    deroga: object | None = None
    formazione: list[str] = field(default_factory=list)  # «Corso X scaduto», «Qualifica Y mancante»

    @property
    def bloccante(self) -> bool:
        return self.codice == NON_IDONEO

    @property
    def colore(self) -> str:
        return {NON_IDONEO: "#b91c1c", AVVISO: "#b45309", DEROGA: "#b45309"}.get(self.codice, "#15803d")

    def etichetta_visibile(self, can_view_visite: bool) -> str:
        """Etichetta per chi guarda. Senza permesso visite è **neutra**: la
        differenza fra «giudizio di non idoneità», «visita mancante» e deroga è
        un dato derivato da quello sanitario (GDPR art. 9)."""
        if self.codice == OK:
            return ""
        if can_view_visite or not any(m in MOTIVI_SANITARI for m in self.motivi):
            return self.etichetta
        return ETICHETTA_NEUTRA_BLOCCO if self.bloccante else ETICHETTA_NEUTRA_AVVISO

    def motivi_visibili(self, can_view_visite: bool) -> list[str]:
        testi = {
            MOTIVO_VISITA_MANCANTE: "Visita al cambio mansione non ancora registrata alla decorrenza",
            MOTIVO_GIUDIZIO: "Giudizio di non idoneità sull'ultima visita",
        }
        out = [testi.get(m, m) for m in self.motivi if m in MOTIVI_SANITARI] if can_view_visite else []
        return out + list(self.formazione)  # la formazione non è un dato sanitario


def _formazione_da_fare(ids: list[int] | None, giorno: date) -> dict[int, list[str]]:
    """``{persona: [testi]}``: corsi obbligatori scaduti o mai fatti (cache ``TrainingDeadline``, la stessa
    dello scadenzario) e qualifiche richieste mancanti o non valide (scaduta, sospesa, revocata)."""
    from ..models import DipendenteQualifica
    from ..models_formazione import TrainingDeadline
    from .in_forza import mai_candidati_ids
    from .requisiti import qualifiche_richieste

    cessati = mai_candidati_ids(giorno)
    out: dict[int, list[str]] = {}
    qs = (TrainingDeadline.objects.filter(is_required=True, corso__is_active=True)
          .exclude(corso__stato="ARCHIVIATO").select_related("corso"))
    if ids is not None:
        qs = qs.filter(legacy_anagrafica_id__in=ids)
    for d in qs:
        if d.legacy_anagrafica_id in cessati:
            continue
        if d.stato_scadenza == "MAI_FREQUENTATO" and d.data_ultimo_completamento is None:
            out.setdefault(d.legacy_anagrafica_id, []).append(f"Corso obbligatorio da fare: {d.corso.titolo}")
        elif d.data_scadenza and d.data_scadenza < giorno:
            out.setdefault(d.legacy_anagrafica_id, []).append(
                f"Corso obbligatorio scaduto il {d.data_scadenza:%d/%m/%Y}: {d.corso.titolo}")
    persone = ids if ids is not None else sorted(
        set(DipendenteQualifica.objects.values_list("legacy_anagrafica_id", flat=True)) | set(out))
    richieste = qualifiche_richieste([p for p in persone if p not in cessati], oggi=giorno)
    if richieste:
        correnti: dict[tuple[int, int], DipendenteQualifica] = {}
        for q in (DipendenteQualifica.objects.filter(legacy_anagrafica_id__in=list(richieste))
                  .select_related("tipo").order_by("data_conseguimento", "pk")):
            correnti[(q.legacy_anagrafica_id, q.tipo_id)] = q  # l'ultima conseguita vince
        from ..models import TipoQualifica
        nomi = dict(TipoQualifica.objects.filter(
            pk__in={t for v in richieste.values() for t in v}).values_list("pk", "nome"))
        for lid, tipi in richieste.items():
            for tipo_id in tipi:
                q = correnti.get((lid, tipo_id))
                if q is None:
                    out.setdefault(lid, []).append(f"Qualifica richiesta mancante: {nomi.get(tipo_id, tipo_id)}")
                elif (su := q.scadenza_utile(giorno)) is not None and su < giorno:
                    b = q.blocco(giorno)
                    stato = {"REVOCATA": "revocata", "SOSPESA": "sospesa"}.get(b[0], "") if b else "scaduta"
                    out.setdefault(lid, []).append(f"Qualifica {stato}: {q.tipo.nome}")
    return out


def calcola(legacy_ids: Iterable[int] | None = None, *, giorno: date | None = None,
            con_formazione: bool = False) -> dict[int, StatoOperativo]:
    """Stato operativo delle persone con qualcosa da segnalare (le altre sono OK).

    ``legacy_ids`` None = tutti. Query costanti: adempimenti aperti scaduti,
    deroghe valide, visite correnti con giudizio di non idoneità.
    """
    from ..models import AdempimentoCambioMansione as A, VisitaMedica
    from ..models_mansioni_rischio import ConfigSicurezzaOperativa, DerogaOperativaVisita
    from .visite import ultime_visite_correnti_ids

    giorno = giorno or timezone.localdate()
    ids = None if legacy_ids is None else [int(i) for i in legacy_ids]
    modalita = ConfigSicurezzaOperativa.load().modalita_visita_mancante

    mancanti = A.objects.filter(
        tipo=A.TIPO_VISITA, obbligatorio=True, stato=A.STATO_APERTO, attivo=True,
        assegnazione__isnull=False, entro_il__lte=giorno,
    )
    if ids is not None:
        mancanti = mancanti.filter(legacy_anagrafica_id__in=ids)
    per_persona: dict[int, list[int]] = {}
    for pk, lid in mancanti.values_list("pk", "legacy_anagrafica_id"):
        per_persona.setdefault(lid, []).append(pk)

    deroghe: dict[int, object] = {}
    if per_persona and modalita == ConfigSicurezzaOperativa.MODALITA_DEROGA:
        for deroga in DerogaOperativaVisita.objects.filter(
            legacy_anagrafica_id__in=list(per_persona), attivo=True, valida_fino__gte=giorno,
        ).order_by("-valida_fino"):
            deroghe.setdefault(deroga.legacy_anagrafica_id, deroga)

    correnti = ultime_visite_correnti_ids(ids) if ids is None or ids else set()
    non_idonei = set(
        VisitaMedica.objects.filter(pk__in=list(correnti), esito__in=ESITI_NON_IDONEI)
        .values_list("legacy_anagrafica_id", flat=True)
    ) if correnti else set()

    formazione = _formazione_da_fare(ids, giorno) if con_formazione else {}

    out: dict[int, StatoOperativo] = {}
    for lid in set(per_persona) | non_idonei | set(formazione):
        if lid not in per_persona and lid not in non_idonei:
            out[lid] = StatoOperativo(legacy_id=lid, codice=AVVISO, etichetta="Formazione obbligatoria da completare",
                                      motivi=[MOTIVO_FORMAZIONE], formazione=formazione[lid])
            continue
        stato = StatoOperativo(legacy_id=lid, adempimenti_ids=per_persona.get(lid, []))
        if lid in per_persona:
            stato.motivi.append(MOTIVO_VISITA_MANCANTE)
        if lid in non_idonei:
            stato.motivi.append(MOTIVO_GIUDIZIO)
            stato.codice, stato.etichetta = NON_IDONEO, "Non idoneo a operare"
        elif modalita == ConfigSicurezzaOperativa.MODALITA_SOLO_AVVISO:
            stato.codice, stato.etichetta = AVVISO, "Visita del cambio mansione mancante"
        elif lid in deroghe:
            stato.deroga = deroghe[lid]
            stato.codice = DEROGA
            stato.etichetta = f"In deroga fino al {deroghe[lid].valida_fino:%d/%m/%Y}"
        else:
            stato.codice, stato.etichetta = NON_IDONEO, "Non idoneo a operare: visita mancante"
        if lid in formazione:
            stato.motivi.append(MOTIVO_FORMAZIONE)
            stato.formazione = formazione[lid]
        out[lid] = stato
    return out


def stato_persona(legacy_ids: Iterable[int], *, giorno: date | None = None,
                  con_formazione: bool = False) -> StatoOperativo:
    """Stato di una persona (tutti i suoi id legacy): il più grave fra gli id."""
    ids = [int(i) for i in legacy_ids]
    stati = list(calcola(ids, giorno=giorno, con_formazione=con_formazione).values())
    if not stati:
        return StatoOperativo(legacy_id=ids[0] if ids else 0)
    ordine = {NON_IDONEO: 0, DEROGA: 1, AVVISO: 2, OK: 3}
    stati.sort(key=lambda s: ordine.get(s.codice, 9))
    peggiore = stati[0]
    for altro in stati[1:]:
        for motivo in altro.motivi:
            if motivo not in peggiore.motivi:
                peggiore.motivi.append(motivo)
        peggiore.adempimenti_ids.extend(altro.adempimenti_ids)
        peggiore.formazione.extend(t for t in altro.formazione if t not in peggiore.formazione)
    return peggiore


def concedi_deroga(legacy_id: int, *, motivo: str, valida_fino: date, user, adempimento=None, request=None):
    """Concede una deroga motivata e a termine (solo in modalità DEROGA_AMMESSA)."""
    from django.core.exceptions import ValidationError
    from ..models_mansioni_rischio import ConfigSicurezzaOperativa, DerogaOperativaVisita
    from . import eventi_sicurezza

    config = ConfigSicurezzaOperativa.load()
    if config.modalita_visita_mancante != ConfigSicurezzaOperativa.MODALITA_DEROGA:
        raise ValidationError("Le deroghe sono ammesse solo nella modalità «salvo deroga motivata».")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError("Il motivo della deroga è obbligatorio.")
    oggi = timezone.localdate()
    if valida_fino < oggi:
        raise ValidationError("La deroga non può scadere nel passato.")
    if (valida_fino - oggi).days > config.deroga_max_giorni:
        raise ValidationError(f"La deroga non può superare {config.deroga_max_giorni} giorni.")

    # Rinnovo: ammesso solo con una motivazione nuova. Una deroga non si
    # proroga ripetendo lo stesso motivo: ogni rinnovo deve dire cosa è cambiato.
    precedenti = list(DerogaOperativaVisita.objects.filter(legacy_anagrafica_id=int(legacy_id)))
    if any(_normalizza(d.motivo) == _normalizza(motivo) for d in precedenti):
        raise ValidationError("Il rinnovo della deroga richiede una motivazione nuova, diversa dalle precedenti.")
    in_corso = [d for d in precedenti if d.attivo and d.valida_fino >= oggi]
    for vecchia in in_corso:
        vecchia.attivo = False
        vecchia.revocata_il = timezone.now()
        vecchia.revocata_da = user if getattr(user, "is_authenticated", False) else None
        vecchia.revoca_motivo = "Sostituita da un rinnovo con nuova motivazione"
        vecchia.save(update_fields=["attivo", "revocata_il", "revocata_da", "revoca_motivo"])
    deroga = DerogaOperativaVisita.objects.create(
        legacy_anagrafica_id=int(legacy_id), adempimento=adempimento, motivo=motivo[:500],
        autorizzato_da=user if getattr(user, "is_authenticated", False) else None, valida_fino=valida_fino,
    )
    rinnovo = bool(precedenti)
    eventi_sicurezza.registra(
        legacy_id, "DEROGA_CONCESSA",
        f"Deroga operativa {'rinnovata' if rinnovo else 'concessa'} fino al {valida_fino:%d/%m/%Y}",
        user=user, request=request, oggetto=deroga,
        payload={"deroga_id": deroga.pk, "valida_fino": valida_fino.isoformat(), "motivo": motivo[:300],
                 "rinnovo": rinnovo, "sostituisce": [d.pk for d in in_corso]},
    )
    return deroga


def _normalizza(testo: str) -> str:
    return " ".join((testo or "").casefold().split())


def revoca_deroga(deroga, *, motivo: str, user, request=None):
    from . import eventi_sicurezza

    deroga.attivo = False
    deroga.revocata_il = timezone.now()
    deroga.revocata_da = user if getattr(user, "is_authenticated", False) else None
    deroga.revoca_motivo = (motivo or "").strip()[:300]
    deroga.save(update_fields=["attivo", "revocata_il", "revocata_da", "revoca_motivo"])
    eventi_sicurezza.registra(
        deroga.legacy_anagrafica_id, "DEROGA_REVOCATA", "Deroga operativa revocata",
        user=user, request=request, oggetto=deroga,
        payload={"deroga_id": deroga.pk, "motivo": deroga.revoca_motivo},
    )
    return deroga
