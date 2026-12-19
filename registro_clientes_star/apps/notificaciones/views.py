from django.shortcuts import get_object_or_404, redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import ListView

from apps.portal.mixins import PortalAccesoMixin

from .models import Notificacion
from .servicios import marcar_leida, marcar_todas, sin_leer


class NotificacionesView(PortalAccesoMixin, ListView):
    template_name = "notificaciones/lista.html"
    context_object_name = "notificaciones"
    paginate_by = 30

    def solo_sin_leer(self):
        return self.request.GET.get("ver") == "sin_leer"

    def get_queryset(self):
        consulta = Notificacion.objects.filter(usuario=self.request.user)
        return consulta.filter(leida_en__isnull=True) if self.solo_sin_leer() else consulta

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["solo_sin_leer"] = self.solo_sin_leer()
        contexto["cantidad_sin_leer"] = sin_leer(self.request.user).count()
        return contexto


class AbrirNotificacionView(PortalAccesoMixin, View):
    """La marca como leída y lleva a lo que avisa."""

    def get(self, request, pk):
        notificacion = get_object_or_404(Notificacion, pk=pk, usuario=request.user)
        marcar_leida(notificacion)
        destino = notificacion.url
        if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}):
            return redirect(destino)
        return redirect("notificaciones:lista")


class MarcarTodasView(PortalAccesoMixin, View):
    def post(self, request):
        marcar_todas(request.user)
        return redirect("notificaciones:lista")
