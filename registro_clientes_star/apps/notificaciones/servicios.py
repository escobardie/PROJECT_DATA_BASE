"""
Crear notificaciones y, si está activado, mandarlas por mail.

    NOTIFICACIONES_POR_MAIL=True   (más la configuración EMAIL_* del .env)

El mail se manda al confirmarse la transacción, así un error que
deshace la operación no deja avisos enviados de algo que no pasó.
"""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import Notificacion

logger = logging.getLogger(__name__)


def _enlace_absoluto(url):
    base = getattr(settings, "SITE_URL", "").rstrip("/")
    return f"{base}{url}" if base and url.startswith("/") else url


def _enviar_mail(pk):
    notificacion = Notificacion.objects.select_related("usuario").filter(pk=pk).first()
    if notificacion is None or not notificacion.usuario.email:
        return

    cuerpo = [notificacion.titulo]
    if notificacion.texto:
        cuerpo += ["", notificacion.texto]
    if notificacion.url:
        cuerpo += ["", f"Ver en el portal: {_enlace_absoluto(notificacion.url)}"]

    try:
        send_mail(
            subject=f"[Star] {notificacion.titulo}",
            message="\n".join(cuerpo),
            from_email=None,
            recipient_list=[notificacion.usuario.email],
        )
    except Exception:   # un mail caído no debe romper la operación
        logger.exception("No se pudo enviar la notificación %s por mail", pk)
        return

    Notificacion.objects.filter(pk=pk).update(enviada_por_mail=True)


def notificar(usuarios, tipo, titulo, texto="", url="", clave="", excluir=None):
    """
    Crea un aviso para cada usuario activo (menos ``excluir``, que
    suele ser quien hizo la acción). Con ``clave``, no se repite para
    el mismo usuario. Devuelve las notificaciones creadas.
    """

    if not hasattr(usuarios, "__iter__"):
        usuarios = [usuarios]

    excluir_pk = getattr(excluir, "pk", None)
    creadas = []

    for usuario in usuarios:
        if usuario is None or not usuario.is_active or usuario.pk == excluir_pk:
            continue
        if clave and Notificacion.objects.filter(usuario=usuario, clave=clave).exists():
            continue

        notificacion = Notificacion.objects.create(
            usuario=usuario, tipo=tipo, titulo=titulo[:200], texto=texto,
            url=url, clave=clave[:120],
        )
        creadas.append(notificacion)

        if getattr(settings, "NOTIFICACIONES_POR_MAIL", False) and usuario.email:
            transaction.on_commit(lambda pk=notificacion.pk: _enviar_mail(pk))

    return creadas


def sin_leer(usuario):
    return Notificacion.objects.filter(usuario=usuario, leida_en__isnull=True)


def marcar_leida(notificacion):
    if notificacion.leida_en is None:
        notificacion.leida_en = timezone.now()
        notificacion.save(update_fields=["leida_en"])


def marcar_todas(usuario):
    return sin_leer(usuario).update(leida_en=timezone.now())


def gestores():
    """Quienes gestionan al personal (gerencia, superadmin)."""

    from apps.perfil.permisos import personal_queryset, puede_gestionar_personal

    return [u for u in personal_queryset().filter(is_active=True) if puede_gestionar_personal(u)]
