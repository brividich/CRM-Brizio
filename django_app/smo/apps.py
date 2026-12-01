from django.apps import AppConfig


class SmoConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "smo"
    verbose_name = "SMO - Schede modifica lavorazione"

    def ready(self):
        try:
            from .acl_bootstrap import bootstrap_smo_acl

            bootstrap_smo_acl()
        except Exception:
            return
