"""Registra cada inicio de sesión para la actividad del usuario."""

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver


@receiver(user_logged_in, dispatch_uid="perfil_registrar_ingreso")
def registrar_ingreso(sender, request, user, **kwargs):
    from .models import RegistroIngreso

    ip = None
    navegador = ""
    if request is not None:
        # Detrás de un proxy, REMOTE_ADDR es el del proxy: no se
        # confía en X-Forwarded-For porque lo puede enviar el cliente.
        ip = request.META.get("REMOTE_ADDR") or None
        navegador = (request.META.get("HTTP_USER_AGENT") or "")[:255]

    RegistroIngreso.objects.create(usuario=user, ip=ip, navegador=navegador)
