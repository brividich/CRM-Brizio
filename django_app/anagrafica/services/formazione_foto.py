"""Foto dei dati formazione e ripristino: qualsiasi foto, anche solo una parte di un giro.

Una correzione in blocco (corsi doppi, qualifiche doppie) salva una foto **per ogni
pezzo** che tocca (una coppia di corsi, un gruppo di qualifiche) subito prima di
toccarlo; le foto dello stesso lancio hanno lo stesso ``giro``. Ogni foto conosce le
righe che contiene (``chiavi`` = ``app.modello:pk``).

Ripristinare una foto riscrive quelle righe com'erano. Se una foto **più recente**, non
ancora ripristinata, contiene alcune delle stesse righe, va ripristinata prima anche lei
(altrimenti resterebbe applicata a metà): :func:`chiusura` le trova, la pagina le mostra e
chiede conferma, :func:`ripristina` le riscrive dalla più recente alla più vecchia.
"""
from __future__ import annotations

import logging
import uuid

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def nuovo_giro() -> str:
    return uuid.uuid4().hex


def _chiave(o) -> str:
    return f"{o._meta.label_lower}:{o.pk}"


def crea_foto(tipo: str, oggetti, *, user=None, giro: str = "", etichetta: str = "", descrizione: str = "",
              persone=(), corso_doppio_id: int | None = None, scelta: str = ""):
    """Salva la foto delle righe ``oggetti`` (istanze di modello) prima di modificarle."""
    from django.core import serializers

    from anagrafica.models_formazione import TrainingSnapshot

    oggetti = list(oggetti)
    return TrainingSnapshot.objects.create(
        tipo=tipo, giro=giro, etichetta=etichetta[:255], descrizione=(descrizione or etichetta)[:255],
        dati=serializers.serialize("json", oggetti), n_righe=len(oggetti),
        chiavi="\n".join(sorted({_chiave(o) for o in oggetti})),
        persone=",".join(str(p) for p in sorted({p for p in persone if p})),
        corso_doppio_id=corso_doppio_id, scelta=scelta,
        creato_da=user if getattr(user, "pk", None) else None,
    )


def _chiavi(foto) -> set[str]:
    return set(filter(None, (foto.chiavi or "").split("\n")))


def chiusura(ids) -> list:
    """Le foto da ripristinare per riportare indietro ``ids`` senza lasciare niente a metà:
    quelle scelte più ogni foto successiva, non ripristinata, che tocca le stesse righe
    (a catena). In ordine di ripristino: dalla più recente."""
    from anagrafica.models_formazione import TrainingSnapshot

    scelte = list(TrainingSnapshot.objects.filter(pk__in=list(ids), ripristinato_il__isnull=True).defer("dati"))
    if not scelte:
        return []
    tipi = {f.tipo for f in scelte}
    dopo = list(TrainingSnapshot.objects.filter(tipo__in=tipi, ripristinato_il__isnull=True,
                                               pk__gt=min(f.pk for f in scelte)).defer("dati").order_by("pk"))
    dentro = {f.pk: f for f in scelte}
    chiavi = {f.pk: _chiavi(f) for f in scelte}
    cambiato = True
    while cambiato:
        cambiato = False
        for f in dopo:
            if f.pk in dentro:
                continue
            kf = _chiavi(f)
            if any(f.pk > p and kf & chiavi[p] for p in dentro):
                dentro[f.pk] = f
                chiavi[f.pk] = kf
                cambiato = True
    return sorted(dentro.values(), key=lambda f: -f.pk)


def _annulla_nuovi(foto, user) -> None:
    """Righe nate dall'operazione della foto (``nuovo:app.modello:pk`` nelle chiavi): i
    completamenti si annullano con il motivo, così il ripristino non lascia doppioni."""
    from anagrafica.models_formazione import TrainingEmployeeRecord

    from .formazione_integrita import annulla_record

    from anagrafica.models_formazione import TrainingEnrollment, TrainingSession

    for k in (foto.chiavi or "").split("\n"):
        pk = k.rsplit(":", 1)[-1]
        if not pk.isdigit():
            continue
        if k.startswith("nuovo:anagrafica.trainingemployeerecord:"):
            r = TrainingEmployeeRecord.objects.filter(pk=int(pk)).first()
            if r is not None:
                annulla_record(r, user, "Ripristino della foto: completamento creato dall'operazione, annullato.")
        elif k.startswith("nuovo:anagrafica.trainingenrollment:"):
            # Iscrizioni ed edizioni nate dall'operazione (Fase 3 HR TOOLS): si ritirano/annullano, non si cancellano.
            TrainingEnrollment.objects.filter(pk=int(pk)).update(stato="RITIRATO")
        elif k.startswith("nuovo:anagrafica.trainingsession:"):
            TrainingSession.objects.filter(pk=int(pk)).update(stato="ANNULLATA")


def ripristina(ids, user=None) -> dict:
    """Ripristina le foto ``ids`` e quelle che servono (vedi :func:`chiusura`), in una transazione.

    Le righe tornano com'erano (anche quelle cancellate dopo, con lo stesso id); le decisioni
    sui corsi doppi delle coppie ripristinate tornano «da eseguire»; si ricalcolano le scadenze."""
    from django.core import serializers

    from anagrafica.models_formazione import TrainingAccorpaDecisione

    foto = chiusura(ids)
    if not foto:
        raise ValueError("Niente da ripristinare: le foto scelte sono già state ripristinate.")
    righe = 0
    persone: set[int] = set()
    adesso = timezone.now()
    with transaction.atomic():
        for f in foto:  # dalla più recente alla più vecchia
            f.refresh_from_db()
            _annulla_nuovi(f, user)
            for d in serializers.deserialize("json", f.dati):
                d.save()
                righe += 1
            f.ripristinato_il = adesso
            f.ripristinato_da = user if getattr(user, "pk", None) else None
            f.save(update_fields=["ripristinato_il", "ripristinato_da"])
            persone.update(int(x) for x in (f.persone or "").split(",") if x.strip().isdigit())
            if f.corso_doppio_id:
                TrainingAccorpaDecisione.objects.filter(corso_doppio_id=f.corso_doppio_id).update(eseguita_il=None)
    from .training_deadline_service import refresh_deadlines

    for lid in sorted(persone):
        try:
            refresh_deadlines(legacy_id=lid)
        except Exception:
            logger.exception("Ricalcolo scadenze dopo ripristino fallito per %s", lid)
    return {"foto": len(foto), "righe": righe, "persone": len(persone), "ids": [f.pk for f in foto]}


def giri(tipo: str, limite: int = 30) -> list[dict]:
    """Le ultime correzioni in blocco di un tipo, raggruppate per lancio, con le loro foto."""
    from anagrafica.models_formazione import TrainingSnapshot

    tipi = [tipo] if isinstance(tipo, str) else list(tipo)
    foto = list(TrainingSnapshot.objects.filter(tipo__in=tipi).defer("dati")
                .select_related("creato_da", "ripristinato_da").order_by("-pk")[:2000])
    gruppi: dict[str, dict] = {}
    for f in foto:
        g = gruppi.setdefault(f.giro or f"foto-{f.pk}", {"giro": f.giro or f"foto-{f.pk}", "foto": [],
                                                        "creato_il": f.creato_il, "creato_da": f.creato_da})
        g["foto"].append(f)
    out = []
    for g in list(gruppi.values())[:limite]:
        g["foto"].sort(key=lambda f: f.pk)
        g["n"] = len(g["foto"])
        g["ripristinate"] = sum(1 for f in g["foto"] if f.ripristinato_il)
        g["righe"] = sum(f.n_righe for f in g["foto"])
        out.append(g)
    return out
