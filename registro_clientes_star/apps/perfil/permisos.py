"""
Quién gestiona al personal: superadmin y gerencia.
Cada usuario ve lo suyo.
"""

from apps.usuarios.services.roles import es_gerencia, es_superadmin


def puede_gestionar_personal(usuario) -> bool:
    if not (usuario and usuario.is_authenticated and usuario.is_active):
        return False
    return bool(usuario.is_superuser or es_superadmin(usuario) or es_gerencia(usuario))


def personal_queryset():
    """Usuarios internos: los que no pertenecen a una cuenta cliente."""

    from apps.usuarios.models import Usuario

    return Usuario.objects.filter(cuenta_cliente__isnull=True)
