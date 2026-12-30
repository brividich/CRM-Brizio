from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("tabella/", views.tabella, name="tabella"),
    path("<int:pk>/collegati/", views.collegati, name="collegati"),
    path("<int:pk>/chiudi/", views.chiudi, name="chiudi"),
    # Esenti da login (MIDDLEWARE_EXEMPT_PREFIXES): protezioni nelle view.
    path("richiesta/", views.richiedi, name="richiedi"),
    path("richiesta/stato/", views.stato, name="stato"),
    path("richiesta/annulla/", views.annulla, name="annulla"),
    path("client/pronta/", views.client_pronta, name="client_pronta"),
    path("client/tecnico/", views.client_tecnico, name="client_tecnico"),
]
