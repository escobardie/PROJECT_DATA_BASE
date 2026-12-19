"""URLs de Personal (gerencia y superadmin), montadas en /app/personal/."""

from django.urls import path

from . import views

app_name = "personal"

G = {"modo": "gestion"}

urlpatterns = [
    path("", views.PersonalListaView.as_view(), name="lista"),
    path("abrir-periodo/", views.AbrirPeriodoTodosView.as_view(), name="abrir_periodo_todos"),
    path("<int:pk>/", views.PersonaDatosView.as_view(), name="datos"),
    path("<int:pk>/foto.jpg", views.ImagenView.as_view(campo="foto", **G), name="foto"),
    path("<int:pk>/documentos/", views.DocumentoSubirView.as_view(), name="documento_subir"),
    path("<int:pk>/documentos/<int:documento>/", views.DocumentoView.as_view(**G), name="documento"),
    path(
        "<int:pk>/documentos/<int:documento>/retirar/",
        views.DocumentoRetirarView.as_view(),
        name="documento_retirar",
    ),
    path("<int:pk>/vacaciones/", views.VacacionesView.as_view(**G), name="vacaciones"),
    path("<int:pk>/vacaciones/abrir/", views.AbrirPeriodoPersonaView.as_view(), name="abrir_periodo"),
    path(
        "<int:pk>/vacaciones/periodo/<int:periodo>/",
        views.PeriodoEditarView.as_view(),
        name="periodo_editar",
    ),
    path(
        "<int:pk>/vacaciones/<int:solicitud>/<slug:accion>/",
        views.SolicitudAccionView.as_view(**G),
        name="solicitud_accion",
    ),
    path("<int:pk>/licencias/", views.LicenciasView.as_view(**G), name="licencias"),
    path(
        "<int:pk>/licencias/<int:licencia>/descargar/",
        views.CertificadoView.as_view(**G),
        name="certificado",
    ),
    path(
        "<int:pk>/licencias/<int:licencia>/<slug:accion>/",
        views.LicenciaAccionView.as_view(**G),
        name="licencia_accion",
    ),
    path("<int:pk>/actividad/", views.ActividadView.as_view(**G), name="actividad"),
]
