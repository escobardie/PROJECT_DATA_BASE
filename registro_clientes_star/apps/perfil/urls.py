"""URLs de Mi perfil, montadas en /app/perfil/ (ver core/urls.py)."""

from django.urls import path

from . import views

app_name = "perfil"

urlpatterns = [
    path("", views.DatosView.as_view(), name="datos"),
    path("vacaciones/", views.VacacionesView.as_view(), name="vacaciones"),
    path(
        "vacaciones/<int:solicitud>/<slug:accion>/",
        views.SolicitudAccionView.as_view(),
        name="solicitud_accion",
    ),
    path("licencias/", views.LicenciasView.as_view(), name="licencias"),
    path("licencias/<int:licencia>/descargar/", views.CertificadoView.as_view(), name="certificado"),
    path("licencias/<int:licencia>/<slug:accion>/", views.LicenciaAccionView.as_view(), name="licencia_accion"),
    path("actividad/", views.ActividadView.as_view(), name="actividad"),
    path("documentos/<int:documento>/", views.DocumentoView.as_view(), name="documento"),
    path("firma/", views.FirmaView.as_view(), name="firma"),
    path("contrasena/", views.ContrasenaView.as_view(), name="contrasena"),
    path("foto.jpg", views.ImagenView.as_view(campo="foto"), name="foto"),
    path("firma.png", views.ImagenView.as_view(campo="firma_imagen"), name="firma_imagen"),
]
