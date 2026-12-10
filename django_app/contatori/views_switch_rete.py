"""«Aggiungi uno switch alla rete»: procedura a passi (dati → «Prova la lettura» con OK/NO → salva).

Dal Monitor SNMP, «Usa per la rete» apre la stessa procedura già compilata con l'apparato (``?dispositivo=<id>``).
Salvato come apparato «Rete» attivo, lo switch entra nel giro della tabella MAC (SOC › Rete e VPN). La prova non
salva niente; prova e salvataggio restano nell'audit.
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from core.audit import log_action

from . import tabella_mac
from .forms import SwitchReteForm
from .models import DispositivoSNMP
from .permessi import richiede_gestione


def _giro_attivo() -> bool:
    try:
        from security.services import soc_settings

        return bool(soc_settings.value("apparati.tabella_mac.attivo"))
    except Exception:  # noqa: BLE001 - SOC non installato: il giro legge comunque
        return True


@richiede_gestione
def switch_rete_procedura(request):
    pk = request.POST.get("dispositivo") or request.GET.get("dispositivo") or ""
    dispositivo = get_object_or_404(DispositivoSNMP, pk=int(pk)) if str(pk).isdigit() else None
    esito = None
    if request.method == "POST":
        form = SwitchReteForm(request.POST, instance=dispositivo)
        azione = request.POST.get("azione")
        if form.is_valid():
            if azione == "salva":
                nuovo = dispositivo is None
                d = form.save(commit=False)
                d.categoria = DispositivoSNMP.Categoria.RETE
                d.attivo = True
                if nuovo:
                    d.verificato = False
                d.save()
                form.save_m2m()
                log_action(request, "switch_rete_salvato", "contatori", {"host": d.host, "nuovo": nuovo}, oggetto=d)
                testo = (f"Switch «{d.nome}» salvato per la rete: lo legge il giro della tabella MAC (ogni 15 minuti in orario "
                         "di lavoro) e compare in SOC › Rete e VPN › In rete adesso.")
                messages.success(request, testo)
                if not _giro_attivo():
                    messages.warning(request, "Il giro della tabella MAC è spento: accendilo in Impostazioni SOC › Apparati di rete.")
                return redirect("contatori:snmp_dispositivo", pk=d.pk)
            # «Prova la lettura»: niente si salva, nemmeno le credenziali v3 scritte nel modulo.
            esito = tabella_mac.prova_lettura(form.instance, segreto=getattr(form, "_segreto_v3_inline", "") or None)
            log_action(request, "switch_rete_prova", "contatori", {"host": form.instance.host, "ok": esito["ok"]})
    else:
        form = SwitchReteForm(instance=dispositivo)
    return render(request, "contatori/switch_rete_procedura.html", {
        "form": form, "dispositivo": dispositivo, "esito": esito, "passo": 1 if esito is None else 2,
        "giro_attivo": _giro_attivo(),
    })
