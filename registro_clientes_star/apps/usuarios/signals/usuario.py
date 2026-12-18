"""
Señales del usuario.

Mantienen al día la caché de grupos que guarda
services.roles.obtener_nombres_grupos en cada instancia.
"""

from django.db.models.signals import m2m_changed
from django.dispatch import receiver

from apps.usuarios.models import Usuario
from apps.usuarios.services.roles import limpiar_cache_grupos


@receiver(
    m2m_changed,
    sender=Usuario.groups.through,
    dispatch_uid="usuarios_limpiar_cache_grupos",
)
def limpiar_cache_al_cambiar_grupos(sender, instance, **kwargs):
    """
    Descarta la caché de grupos cuando se agregan,
    quitan o vacían los grupos de un usuario.

    Si el cambio se hace desde el lado del grupo
    (grupo.user_set.add), ``instance`` es el grupo y
    no hay nada que limpiar en él.
    """

    if isinstance(instance, Usuario):
        limpiar_cache_grupos(instance)
