from __future__ import annotations

from django.contrib import admin

from .models import ChecklistTaskTemplate, ChiusuraEvento, ChiusuraProposta, ChiusuraVoce, Riaccensione


@admin.register(ChecklistTaskTemplate)
class ChecklistTaskTemplateAdmin(admin.ModelAdmin):
    list_display = ("ordine", "descrizione", "responsabile", "reparto", "attivo")
    list_filter = ("attivo", "reparto")
    search_fields = ("descrizione", "reparto__nome")
    filter_horizontal = ("vice_responsabili",)


class ChiusuraVoceInline(admin.TabularInline):
    model = ChiusuraVoce
    extra = 0
    fields = ("ordine", "descrizione", "responsabile", "confermato", "confermato_da", "confermato_il")
    # ``vice_responsabili`` è un M2M: fuori dall'inline, si gestisce dalla voce.
    readonly_fields = ("confermato_da", "confermato_il")


@admin.register(ChiusuraEvento)
class ChiusuraEventoAdmin(admin.ModelAdmin):
    list_display = ("nome", "data_inizio", "data_fine", "stato", "percentuale_completamento")
    list_filter = ("stato",)
    inlines = [ChiusuraVoceInline]


@admin.register(ChiusuraProposta)
class ChiusuraPropostaAdmin(admin.ModelAdmin):
    list_display = ("descrizione", "evento", "proposto_da", "stato", "proposto_il")
    list_filter = ("stato",)


@admin.register(Riaccensione)
class RiaccensioneAdmin(admin.ModelAdmin):
    list_display = ("titolo", "voce", "responsabile", "delega_a", "fatta", "fatta_il")
    list_filter = ("fatta", "voce__evento")
    raw_id_fields = ("voce",)
