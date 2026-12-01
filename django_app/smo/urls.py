"""URL del modulo SMO (namespace ``smo``, montato a /smo/). Binding ACL in ``smo/acl_bootstrap.py``."""
from django.urls import path

from . import views

app_name = "smo"

urlpatterns = [
    path("", views.da_gestire, name="da_gestire"),
    path("elenco/", views.elenco, name="elenco"),
    path("report/", views.report, name="report"),
    path("nuova/", views.nuova, name="nuova"),
    path("impostazioni/", views.impostazioni, name="impostazioni"),
    path("guida/", views.guida, name="guida"),
    path("<int:pk>/", views.dettaglio, name="dettaglio"),
    path("<int:pk>/modifica/", views.modifica, name="modifica"),
    path("<int:pk>/azione/", views.azione, name="azione"),
    path("<int:pk>/pdf/", views.pdf, name="pdf"),
    path("<int:pk>/allegati/", views.allegato_carica, name="allegato_carica"),
    path("<int:pk>/allegati/<int:allegato_id>/", views.allegato_scarica, name="allegato_scarica"),
]
