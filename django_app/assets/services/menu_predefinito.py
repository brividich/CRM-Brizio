"""Menu laterale predefinito della parte Manutenzione, Configurazione e IT.

Si costruisce da ``maintenance_nav``: «Reimposta» in Impostazioni › Sidebar ricreava a mano un
menu vecchio (tre voci per la stessa pagina, Calendario e Verifiche assenti) e la produzione
era rimasta con quello.
"""
from __future__ import annotations

from ..maintenance_nav import GROUP_IT, MAINTENANCE_NAV

PRIMA_PAGINA = {"maintenance_hub": "maintenance_responsabile", "maintenance_configurazione": "maintenance_setup"}


def righe() -> list[dict]:
    out: list[dict] = []

    def voce(code, label, route, section, sort_order, parent=""):
        out.append({
            "code": code, "section": section, "label": label, "target_url": f"django:assets:{route}",
            "active_match": "", "is_subitem": bool(parent), "parent_code": parent,
            "sort_order": sort_order, "is_visible": True,
        })

    for indice, gruppo in enumerate(MAINTENANCE_NAV, start=1):
        section = "IT" if gruppo.key == GROUP_IT else "OPERATIONS"
        if gruppo.sidebar_code:
            voce(gruppo.sidebar_code, gruppo.label, PRIMA_PAGINA[gruppo.sidebar_code], section, indice * 10)
        for n, item in enumerate(gruppo.items, start=1):
            voce(item.sidebar_code, item.label, item.route, section, n * 10, gruppo.sidebar_code)
    voce("mappa_officina", "Mappa officina", "plant_layout_map", "OPERATIONS", 30)
    voce("part_145_list", "PART 145", "part_145_list", "OPERATIONS", 40)
    voce("da_sistemare", "Da sistemare", "da_sistemare", "MAIN", 41)
    voce("dalle_fonti", "Dalle fonti", "dalle_fonti", "MAIN", 42)
    voce("report_asset", "Report asset", "reports", "OPERATIONS", 50)
    return out
