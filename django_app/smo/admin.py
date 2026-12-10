from django.contrib import admin

from .models import SchedaModifica, SmoAllegato, SmoEvento, SmoImpostazioni, SmoProgramma


class EventoInline(admin.TabularInline):
    model = SmoEvento
    extra = 0
    can_delete = False
    readonly_fields = ("tipo", "testo", "utente", "il")

    def has_add_permission(self, request, obj=None):
        return False


class ProgrammaInline(admin.TabularInline):
    model = SmoProgramma
    extra = 0
    fields = ("ordine", "programma", "revisione_prima", "revisione_dopo", "programma_origine")
    readonly_fields = fields   # si cambiano dal portale (la riga 0 segue i campi della SMO)

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SchedaModifica)
class SchedaModificaAdmin(admin.ModelAdmin):
    list_display = ("numero", "stato", "pn", "priorita", "origine", "redattore", "esecutore", "scadenza")
    list_filter = ("stato", "origine", "priorita")
    search_fields = ("numero", "pn", "programma", "programmi__programma", "descrizione")
    readonly_fields = ("numero", "anno", "progressivo", "creata_il", "modificata_il")
    inlines = [ProgrammaInline, EventoInline]

    def has_delete_permission(self, request, obj=None):
        return False   # si annulla dal portale, la cronologia resta


admin.site.register(SmoImpostazioni)
