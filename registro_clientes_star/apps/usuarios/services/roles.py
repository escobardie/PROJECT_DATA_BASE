from collections.abc import Collection

from django.contrib.auth.models import AbstractBaseUser


# ======================================================
# NOMBRES DE ROLES
# ======================================================

ROL_SUPERADMIN = "SUPERADMIN"
ROL_GERENCIA = "GERENCIA"
ROL_AUDITORES = "AUDITORES"
ROL_TECNICOS = "TECNICOS"
ROL_USUARIOS_CLIENTE = "USUARIOS_CLIENTE"
ROL_PROVEEDORES = "PROVEEDORES"
ROL_CREADORES_PROYECTO = "CREADORES_PROYECTO"


ROLES_INTERNOS = frozenset(
    {
        ROL_SUPERADMIN,
        ROL_GERENCIA,
        ROL_AUDITORES,
        ROL_TECNICOS,
        ROL_CREADORES_PROYECTO,
    }
)

ROLES_EXTERNOS = frozenset(
    {
        ROL_USUARIOS_CLIENTE,
        ROL_PROVEEDORES,
    }
)

ROLES_DISPONIBLES = frozenset(
    {
        *ROLES_INTERNOS,
        *ROLES_EXTERNOS,
    }
)


# ======================================================
# FUNCIONES INTERNAS
# ======================================================

def _usuario_autenticado(usuario: AbstractBaseUser | None) -> bool:
    """
    Indica si el objeto representa un usuario autenticado.
    """

    return bool(
        usuario
        and usuario.is_authenticated
    )


# Atributo donde se guardan los nombres de grupo ya consultados.
# Vive en la instancia del usuario: en una vista dura lo que dura
# el request (request.user se carga de nuevo en cada uno).
_ATRIBUTO_CACHE_GRUPOS = "_cache_nombres_grupos"


def limpiar_cache_grupos(
    usuario: AbstractBaseUser | None,
) -> None:
    """
    Descarta los grupos guardados en la instancia del usuario.

    Se llama automáticamente cuando cambian sus grupos
    (señal m2m_changed, ver apps/usuarios/signals/usuario.py).
    """

    if usuario is None:
        return

    try:
        delattr(usuario, _ATRIBUTO_CACHE_GRUPOS)
    except AttributeError:
        pass


def obtener_nombres_grupos(
    usuario: AbstractBaseUser | None,
) -> set[str]:
    """
    Devuelve los nombres de los grupos del usuario.

    La primera consulta queda guardada en la instancia del
    usuario, así las comprobaciones de rol siguientes
    (es_tecnico, es_gerencia...) no vuelven a la base.
    """

    if not _usuario_autenticado(usuario):
        return set()

    nombres = getattr(usuario, _ATRIBUTO_CACHE_GRUPOS, None)

    if nombres is None:
        nombres = frozenset(
            usuario.groups.values_list(
                "name",
                flat=True,
            )
        )

        try:
            setattr(usuario, _ATRIBUTO_CACHE_GRUPOS, nombres)
        except AttributeError:
            pass

    return set(nombres)


# ======================================================
# COMPROBACIONES GENERALES
# ======================================================

def pertenece_a_grupo(
    usuario: AbstractBaseUser | None,
    nombre_grupo: str,
) -> bool:
    """
    Indica si el usuario pertenece al grupo indicado.
    """

    if not _usuario_autenticado(usuario):
        return False

    return nombre_grupo in obtener_nombres_grupos(usuario)


def pertenece_a_alguno(
    usuario: AbstractBaseUser | None,
    nombres_grupos: Collection[str],
) -> bool:
    """
    Indica si el usuario pertenece al menos
    a uno de los grupos proporcionados.
    """

    if not _usuario_autenticado(usuario):
        return False

    return not obtener_nombres_grupos(usuario).isdisjoint(
        nombres_grupos
    )


def pertenece_a_todos(
    usuario: AbstractBaseUser | None,
    nombres_grupos: Collection[str],
) -> bool:
    """
    Indica si el usuario pertenece a todos
    los grupos proporcionados.
    """

    if not _usuario_autenticado(usuario):
        return False

    grupos_requeridos = set(nombres_grupos)

    if not grupos_requeridos:
        return True

    grupos_usuario = obtener_nombres_grupos(usuario)

    return grupos_requeridos.issubset(grupos_usuario)


# ======================================================
# ROLES ESPECÍFICOS
# ======================================================

def es_superadmin(
    usuario: AbstractBaseUser | None,
) -> bool:
    """
    Indica si el usuario es superusuario de Django
    o pertenece al grupo SUPERADMIN.
    """

    if not _usuario_autenticado(usuario):
        return False

    return bool(
        usuario.is_superuser
        or pertenece_a_grupo(
            usuario,
            ROL_SUPERADMIN,
        )
    )


def es_gerencia(
    usuario: AbstractBaseUser | None,
) -> bool:
    return pertenece_a_grupo(
        usuario,
        ROL_GERENCIA,
    )


def es_auditor(
    usuario: AbstractBaseUser | None,
) -> bool:
    return pertenece_a_grupo(
        usuario,
        ROL_AUDITORES,
    )


def es_tecnico(
    usuario: AbstractBaseUser | None,
) -> bool:
    return pertenece_a_grupo(
        usuario,
        ROL_TECNICOS,
    )


def es_usuario_cliente(
    usuario: AbstractBaseUser | None,
) -> bool:
    return pertenece_a_grupo(
        usuario,
        ROL_USUARIOS_CLIENTE,
    )


def es_proveedor(
    usuario: AbstractBaseUser | None,
) -> bool:
    return pertenece_a_grupo(
        usuario,
        ROL_PROVEEDORES,
    )


def es_creador_proyecto(
    usuario: AbstractBaseUser | None,
) -> bool:
    return pertenece_a_grupo(
        usuario,
        ROL_CREADORES_PROYECTO,
    )


# ======================================================
# CLASIFICACIÓN GENERAL
# ======================================================

def es_usuario_interno(
    usuario: AbstractBaseUser | None,
) -> bool:
    """
    Indica si el usuario pertenece a algún rol interno.
    """

    if es_superadmin(usuario):
        return True

    return pertenece_a_alguno(
        usuario,
        ROLES_INTERNOS,
    )


def es_usuario_externo(
    usuario: AbstractBaseUser | None,
) -> bool:
    """
    Indica si el usuario pertenece a algún rol externo.
    """

    return pertenece_a_alguno(
        usuario,
        ROLES_EXTERNOS,
    )


def tiene_acceso_global(
    usuario: AbstractBaseUser | None,
) -> bool:
    """
    Indica si el usuario puede trabajar inicialmente
    con información de todas las cuentas.

    La autorización concreta seguirá dependiendo
    de los permisos de Django y de cada operación.
    """

    return bool(
        es_superadmin(usuario)
        or es_gerencia(usuario)
        or es_auditor(usuario)
    )