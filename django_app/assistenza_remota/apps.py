from django.apps import AppConfig


class AssistenzaRemotaConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "assistenza_remota"
    verbose_name = "Assistenza remota"

    def ready(self):
        try:
            from .acl_bootstrap import bootstrap_assistenza_remota_acl

            bootstrap_assistenza_remota_acl()
        except Exception:
            return
