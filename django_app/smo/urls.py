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
    path("archivio/", views.archivio, name="archivio"),
    path("archivio/leggi/", views.archivio_leggi, name="archivio_leggi"),
    path("archivio/<int:pk>/file/", views.archivio_file, name="archivio_file"),
    path("archivio/<int:pk>/trascrivi/", views.archivio_trascrivi, name="archivio_trascrivi"),
    path("archivio/leggi-ai/", views.archivio_ai_leggi, name="archivio_ai_leggi"),
    path("api/suggerimenti/", views.api_suggerimenti, name="api_suggerimenti"),
    path("api/pn/", views.api_pn, name="api_pn"),
    path("api/da-anomalia/", views.api_da_anomalia, name="api_da_anomalia"),
    path("timbri/<int:img_id>/", views.mia_immagine, name="mia_immagine"),
    path("firme/<int:firma_id>/<str:tipo>/", views.firma_immagine, name="firma_immagine"),
    path("<int:pk>/", views.dettaglio, name="dettaglio"),
    path("<int:pk>/modifica/", views.modifica, name="modifica"),
    path("<int:pk>/azione/", views.azione, name="azione"),
    path("<int:pk>/pdf/", views.pdf, name="pdf"),
    path("<int:pk>/allegati/", views.allegato_carica, name="allegato_carica"),
    path("<int:pk>/allegati/<int:allegato_id>/", views.allegato_scarica, name="allegato_scarica"),
]
