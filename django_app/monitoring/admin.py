from django.contrib import admin

from .models import BackupRun, DbIntegrityCheck, RestoreDrill


class _SolaLetturaAdmin(admin.ModelAdmin):
    """Esiti scritti dal motore di backup: in admin si consultano, non si modificano."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BackupRun)
class BackupRunAdmin(_SolaLetturaAdmin):
    list_display = ("started_at", "env", "kind", "status", "database", "set_id", "bytes", "verify_status")
    list_filter = ("env", "kind", "status")
    search_fields = ("set_id", "database", "error")
    date_hierarchy = "started_at"


@admin.register(RestoreDrill)
class RestoreDrillAdmin(_SolaLetturaAdmin):
    list_display = ("started_at", "env", "status", "full_set_id", "rto_seconds")
    list_filter = ("env", "status")
    search_fields = ("full_set_id", "error")
    date_hierarchy = "started_at"


@admin.register(DbIntegrityCheck)
class DbIntegrityCheckAdmin(_SolaLetturaAdmin):
    list_display = ("checked_at", "env", "database", "source", "mode", "status", "duration_s", "full_set_id")
    list_filter = ("env", "source", "mode", "status")
    search_fields = ("database", "full_set_id", "error")
    date_hierarchy = "checked_at"
