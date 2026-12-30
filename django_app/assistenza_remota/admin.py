from django.contrib import admin

from .models import RichiestaAssistenza


@admin.register(RichiestaAssistenza)
class RichiestaAssistenzaAdmin(admin.ModelAdmin):
    """Sola lettura, senza segreti: né codice cifrato né impronte dei token."""

    list_display = ("id", "stato", "richiedente_nome", "utente_windows", "nome_pc", "operatore_nome", "creata_il")
    list_filter = ("stato",)
    fields = readonly_fields = (
        "stato", "motivo", "richiedente", "richiedente_nome", "utente_windows", "nome_pc", "ip", "operatore",
        "operatore_nome", "creata_il", "pronta_il", "presa_in_carico_il", "collegata_il", "scade_il", "chiusa_il",
        "file_eliminato_il", "teams_inviata_il")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
