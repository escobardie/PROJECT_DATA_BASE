from django.urls import path

from . import views

app_name = "notificaciones"

urlpatterns = [
    path("", views.NotificacionesView.as_view(), name="lista"),
    path("<int:pk>/", views.AbrirNotificacionView.as_view(), name="abrir"),
    path("marcar-todas/", views.MarcarTodasView.as_view(), name="marcar_todas"),
]
