from django.contrib import admin

from .models import SchedaModifica, SmoAllegato, SmoEvento, SmoImpostazioni


class EventoInline(admin.TabularInline):
    model = SmoEvento
    extra = 0
    can_delete = False
    readonly_fields = ("tipo", "testo", "utente", "il")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SchedaModifica)
class SchedaModificaAdmin(admin.ModelAdmin):
    list_display = ("numero", "stato", "pn", "priorita", "origine", "redattore", "esecutore", "scadenza")
    list_filter = ("stato", "origine", "priorita")
    search_fields = ("numero", "pn", "programma", "descrizione")
    readonly_fields = ("numero", "anno", "progressivo", "creata_il", "modificata_il")
    inlines = [EventoInline]

    def has_delete_permission(self, request, obj=None):
        return False   # si annulla dal portale, la cronologia resta


admin.site.register(SmoImpostazioni)
