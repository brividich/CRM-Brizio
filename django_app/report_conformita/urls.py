from __future__ import annotations

from django.urls import path

from . import views

app_name = "report_conformita"

urlpatterns = [
    path("", views.index, name="index"),
    path("riesame/", views.riesame, name="riesame"),
    path("copertura/", views.copertura, name="copertura"),
    path("backup-integrita/export/", views.backup_integrita_export, name="backup_integrita"),
    path("<slug:slug>/dati/", views.dati, name="dati"),
    path("<slug:slug>/", views.report, name="report"),
]
