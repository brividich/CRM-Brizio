"""«Controllo organigramma» (n.56, 10/12/2026): cose da sistemare, «com'era al…», registro delle modifiche.

Solo lettura, riservata agli amministratori dell'anagrafica (come «Capo di ogni persona»).
Le foto le salva il task notturno ``anagrafica.tasks.run_organigramma_foto``. Niente PDF.
"""
from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

CAMPI = {
    "capo": "Capo", "reparto": "Reparto", "area": "Area", "ruoli": "Ruoli", "entrata": "Entra nell'organigramma",
    "uscita": "Esce dall'organigramma", "resp": "Responsabili", "nome": "Nome", "riporta_a": "Riporta a",
    "nuovo": "Nuovo", "tolto": "Tolto",
}
TIPI = {"persona": "Persona", "reparto": "Reparto", "area": "Area", "ruolo": "Ruolo"}


def _nomi_persone() -> dict[int, str]:
    from core.legacy_anagrafica import fetch_anagrafica_rows

    from .views_coerenza_capi import _nomi

    return _nomi(fetch_anagrafica_rows(deduplicate=True))


class _Leggibile:
    """Traduce id in nomi usando lo stato di oggi e, se serve, quello della foto."""

    def __init__(self, persone: dict[int, str], *stati: dict):
        self.persone = persone
        self.nomi = {"reparti": {}, "aree": {}, "ruoli": {}}
        for st in reversed(stati):  # quello di oggi vince
            for sezione in self.nomi:
                for k, v in (st or {}).get(sezione, {}).items():
                    self.nomi[sezione][int(k)] = v.get("nome", k)

    def persona(self, lid) -> str:
        return self.persone.get(int(lid), f"#{lid}") if lid else "—"

    def elenco(self, ids, sezione=None) -> str:
        if not ids:
            return "—"
        if sezione is None:
            return ", ".join(self.persona(i) for i in ids)
        return ", ".join(self.nomi[sezione].get(int(i), f"#{i}") for i in ids)

    def valore(self, tipo: str, campo: str, v) -> str:
        if v is None or v == []:
            return "—"
        if campo in ("capo",):
            return self.persona(v)
        if campo == "resp":
            return self.elenco(v)
        if campo == "reparto":
            return self.nomi["reparti"].get(int(v), f"#{v}")
        if campo == "area":
            return self.nomi["aree"].get(int(v), f"#{v}")
        if campo == "ruoli":
            return self.elenco(v, "ruoli")
        if campo == "riporta_a":
            return self.nomi["ruoli"].get(int(v), f"#{v}")
        if isinstance(v, dict):
            return v.get("nome", "") or "—"
        return str(v)

    def soggetto(self, voce: dict) -> str:
        sezione = {"reparto": "reparti", "area": "aree", "ruolo": "ruoli"}.get(voce["tipo"])
        if sezione is None:
            return self.persona(voce["id"])
        return self.nomi[sezione].get(voce["id"], f"#{voce['id']}")

    def voce(self, v: dict) -> dict:
        return {**v, "tipo_testo": TIPI.get(v["tipo"], v["tipo"]), "campo_testo": CAMPI.get(v["campo"], v["campo"]),
                "soggetto": self.soggetto(v), "prima_testo": self.valore(v["tipo"], v["campo"], v["prima"]),
                "dopo_testo": self.valore(v["tipo"], v["campo"], v["dopo"])}


@login_required
def organigramma_controllo(request):
    from .services import organigramma_controllo as oc
    from .views import _is_anagrafica_admin

    if not _is_anagrafica_admin(request):
        messages.error(request, "Accesso riservato agli amministratori dell'anagrafica.")
        return redirect("anagrafica:organigramma")
    oggi = timezone.localdate()
    st = oc.stato(oggi)
    ctrl = oc.controlli(st, oggi)
    nomi = _nomi_persone()

    mesi = oc.mesi_disponibili(oggi)
    al = None
    try:
        al = date.fromisoformat(request.GET.get("al") or "")
    except ValueError:
        al = None
    foto = oc.com_era(al) if al else None
    lg = _Leggibile(nomi, st, foto.dati if foto else {})

    com_era = []
    if foto is not None:
        reparto_filtro = request.GET.get("reparto") or ""
        for k, p in sorted(foto.dati.get("persone", {}).items(), key=lambda kv: lg.persona(kv[0]).casefold()):
            if reparto_filtro and str(p.get("reparto") or "") != reparto_filtro:
                continue
            ora = st["persone"].get(k)
            com_era.append({
                "id": int(k), "nome": lg.persona(k), "reparto": lg.valore("persona", "reparto", p.get("reparto")),
                "area": lg.valore("persona", "area", p.get("area")), "capo": lg.persona(p.get("capo")),
                "ruoli": lg.elenco(p.get("ruoli"), "ruoli"),
                "cambiato": ("uscito" if ora is None else
                             ", ".join(CAMPI[c].lower() for c in ("capo", "reparto", "area", "ruoli") if ora.get(c) != p.get(c))),
            })
        reparti_foto = [{"nome": r["nome"], "resp": lg.elenco(r["resp"]),
                         "n": sum(1 for p in foto.dati.get("persone", {}).values() if str(p.get("reparto")) == k), "id": k}
                        for k, r in sorted(foto.dati.get("reparti", {}).items(), key=lambda kv: kv[1]["nome"].casefold())]
    else:
        reparti_foto = []

    registro = [{"dal": g["dal"], "al": g["al"], "voci": [lg.voce(v) for v in g["voci"]]}
                for g in oc.registro(st, limite_foto=int(request.GET.get("foto") or 12))]
    return render(request, "anagrafica/pages/organigramma_controllo.html", {
        "ctrl": ctrl, "lg": lg, "nomi": nomi,
        "n_senza_resp": len(ctrl["reparti_senza"]) + len(ctrl["aree_senza"]),
        "n_cicli": len(ctrl["cicli_ruoli"]) + len(ctrl["cicli_capi"]),
        "senza_capo": [{"id": i, "nome": lg.persona(i)} for i in ctrl["senza_capo"]],
        "cicli_capi": [" → ".join(lg.persona(i) for i in c + c[:1]) for c in ctrl["cicli_capi"]],
        "cicli_ruoli": [" → ".join(c + c[:1]) for c in ctrl["cicli_ruoli"]],
        "responsabili_fuori": [{**r, "nome": lg.persona(r["id"])} for r in ctrl["responsabili_fuori"]],
        "piu_reparti": [{**r, "nome": lg.persona(r["id"])} for r in ctrl["piu_reparti"]],
        "mesi": mesi, "al": al, "foto": foto, "com_era": com_era, "reparti_foto": reparti_foto,
        "reparto_filtro": request.GET.get("reparto") or "",
        "registro": registro, "n_foto": len(mesi),
        "oggi": oggi,
    })
