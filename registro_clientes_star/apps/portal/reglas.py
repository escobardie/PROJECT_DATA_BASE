"""
Reglas propias del portal.

Solo combinan reglas y permisos existentes de
apps.usuarios; no definen criterios nuevos de acceso.
"""

from apps.common.choices import EstadoInstalacionChoices, EstadoProyectoChoices
from apps.usuarios.permissions import (
    puede_editar_instalacion,
    puede_editar_proyecto,
    puede_modificar_items_proyecto,
)
from apps.usuarios.services.permisos import (
    puede_gestionar_dispositivos_instalados,
    puede_ver_clientes,
    puede_ver_sucursales,
)
from apps.usuarios.services.roles import es_tecnico, es_usuario_interno, tiene_acceso_global


def puede_editar_dispositivos_instalacion(usuario, instalacion) -> bool:
    """
    Alta y edición de los equipos de una instalación.

    Igual que el admin: permiso sobre los dispositivos instalados
    y sobre la instalación concreta (el técnico, solo si está
    asignado a la OT). Una instalación cancelada no se toca.
    """

    return bool(
        puede_gestionar_dispositivos_instalados(usuario)
        and puede_editar_instalacion(usuario, instalacion)
        and instalacion.estado != EstadoInstalacionChoices.CANCELADA
    )


def puede_cargar_dispositivos_proyecto(usuario, instalacion) -> bool:
    """
    Precarga de equipos desde el proyecto: mismas condiciones
    que el botón del admin (instalación de un proyecto, sin
    equipos todavía), y que no esté cerrada.
    """

    return bool(
        puede_editar_dispositivos_instalacion(usuario, instalacion)
        and instalacion.estado != EstadoInstalacionChoices.FINALIZADA
        and instalacion.orden_trabajo.proyecto_id
        and not instalacion.dispositivos.exists()
    )


def faltantes_para_instalacion(orden_trabajo) -> list[str]:
    """
    Qué le falta a una OT de instalación para poder generar
    su instalación. Repite, para avisar antes, los requisitos
    que valida el servicio crear_instalacion_desde_ot.

    Devuelve una lista vacía si no corresponde avisar (no es de
    instalación, ya la tiene o está cerrada).
    """

    from apps.common.choices import (
        EstadoOrdenTrabajoChoices,
        TipoOrdenTrabajoChoices,
    )

    if (
        orden_trabajo.tipo != TipoOrdenTrabajoChoices.INSTALACION
        or orden_trabajo.tiene_instalacion
        or orden_trabajo.estado in {
            EstadoOrdenTrabajoChoices.FINALIZADA,
            EstadoOrdenTrabajoChoices.CANCELADA,
        }
    ):
        return []

    faltantes = []
    tecnicos = orden_trabajo.tecnicos.filter(is_active=True)

    if not tecnicos.exists():
        faltantes.append("asignar al menos un técnico")
    elif tecnicos.filter(es_principal=True).count() != 1:
        faltantes.append("indicar un único técnico principal")

    if not orden_trabajo.seguimientos.filter(is_active=True).exists():
        faltantes.append("registrar al menos una novedad de seguimiento")

    return faltantes


# ======================================================
# PROYECTOS
# ======================================================

ESTADOS_PROYECTO_CERRADOS = (
    EstadoProyectoChoices.FINALIZADO,
    EstadoProyectoChoices.CANCELADO,
)


def puede_editar_datos_proyecto(usuario, proyecto) -> bool:
    """Datos generales: regla del proyecto y que no esté cerrado."""

    return bool(
        puede_editar_proyecto(usuario, proyecto)
        and proyecto.estado not in ESTADOS_PROYECTO_CERRADOS
    )


def puede_editar_items_proyecto(usuario, proyecto) -> bool:
    """Ítems del presupuesto: misma regla que el admin y los services."""

    return puede_modificar_items_proyecto(usuario, proyecto)


# ======================================================
# SUCURSALES
# ======================================================

def puede_consultar_sucursales(usuario) -> bool:
    """
    Sucursal 360 en el portal.

    El creador de proyectos tiene el permiso de ver sucursales
    (para elegirlas en un proyecto), pero filtrar_sucursales no
    le devuelve ninguna: tienen alcance el acceso global y el
    técnico (solo consulta). Se exigen las dos cosas para no
    mostrar una pantalla siempre vacía.
    """

    return bool(
        puede_ver_sucursales(usuario)
        and (tiene_acceso_global(usuario) or es_tecnico(usuario))
    )


def puede_consultar_clientes(usuario) -> bool:
    """
    Listado y ficha de clientes en el portal. Como en sucursales,
    filtrar_cuentas_cliente solo da alcance al acceso global (el
    creador de proyectos tiene el permiso de lectura, pero ninguna
    cuenta visible).
    """

    return bool(puede_ver_clientes(usuario) and tiene_acceso_global(usuario))


def solo_consulta_sucursales(usuario) -> bool:
    """
    El técnico ve las sucursales pero no da altas desde ellas
    (ni OT, ni proyectos, ni servicios, ni equipos).
    """

    return not tiene_acceso_global(usuario)


# ======================================================
# ALTAS DE DATOS MAESTROS (clientes, sucursales, catálogo)
# ======================================================
# Los permisos del modelo que asigna crear_roles: hoy
# gerencia (y superadmin) gestionan; el resto solo lee.

def puede_crear_clientes(usuario) -> bool:
    return bool(usuario.has_perm("cuenta_cliente.add_cuentacliente"))


def puede_editar_clientes(usuario) -> bool:
    return bool(usuario.has_perm("cuenta_cliente.change_cuentacliente"))


def puede_crear_sucursales(usuario) -> bool:
    return bool(usuario.has_perm("cuenta_cliente.add_sucursal"))


def puede_editar_sucursales(usuario) -> bool:
    return bool(usuario.has_perm("cuenta_cliente.change_sucursal"))


def puede_consultar_catalogo(usuario) -> bool:
    """Catálogo en el portal: personal interno con permiso de lectura."""
    return bool(
        usuario.has_perm("catalogo.view_itemcatalogo")
        and es_usuario_interno(usuario)
    )


def puede_gestionar_catalogo(usuario) -> bool:
    return bool(
        usuario.has_perm("catalogo.add_itemcatalogo")
        and usuario.has_perm("catalogo.change_itemcatalogo")
    )


def puede_crear_categorias_catalogo(usuario) -> bool:
    return bool(usuario.has_perm("catalogo.add_categoriacatalogo"))


# ======================================================
# AGENDA DE OBRAS
# ======================================================

def puede_ver_agenda_obras(usuario) -> bool:
    """Gerencia, auditores y superadmin (acceso global)."""
    return bool(tiene_acceso_global(usuario))


# ======================================================
# TELECOM (presupuestos)
# ======================================================
# Mismos permisos que el admin (crear_roles): gerencia gestiona,
# auditoría consulta, superadmin todo. Como el resto del portal
# de consulta, requiere acceso global.

ESTADOS_TELECOM_DATOS_EDITABLES = ("BORRADOR", "ENVIADO", "APROBADO")


def puede_consultar_telecom(usuario) -> bool:
    return bool(
        usuario.has_perm("telecom.view_presupuestotelecom")
        and tiene_acceso_global(usuario)
    )


def puede_crear_presupuesto_telecom(usuario) -> bool:
    return bool(
        puede_consultar_telecom(usuario)
        and usuario.has_perm("telecom.add_presupuestotelecom")
    )


def puede_gestionar_telecom(usuario) -> bool:
    return bool(
        puede_consultar_telecom(usuario)
        and usuario.has_perm("telecom.change_presupuestotelecom")
    )


def puede_editar_datos_telecom(usuario, presupuesto) -> bool:
    """Datos generales: mientras el presupuesto sigue vivo."""

    return (
        puede_gestionar_telecom(usuario)
        and presupuesto.estado in ESTADOS_TELECOM_DATOS_EDITABLES
    )


def puede_editar_lineas_telecom(usuario, presupuesto) -> bool:
    """Líneas: solo en borrador (lo exige también el modelo)."""

    return puede_gestionar_telecom(usuario) and presupuesto.estado == "BORRADOR"


def puede_accion_telecom(clave):
    """
    Regla de un botón del circuito: el permiso de gestión y que
    el estado admita la acción (telecom/services/estado.py).
    Generar OT pide además poder crear órdenes, como en el admin.
    """

    def regla(usuario, presupuesto) -> bool:
        from apps.telecom.services.estado import acciones_disponibles

        if not puede_gestionar_telecom(usuario):
            return False
        if clave == "generar_ot" and not usuario.has_perm("orden_trabajo.add_ordentrabajo"):
            return False
        return clave in acciones_disponibles(presupuesto)

    return regla


# ======================================================
# REMITOS
# ======================================================
# Mismos permisos que el admin: gerencia gestiona y auditoría
# consulta. El estado lo exigen además el modelo y los servicios.

def puede_consultar_remitos(usuario) -> bool:
    return bool(usuario.has_perm("remito.view_remito") and tiene_acceso_global(usuario))


def puede_crear_remitos(usuario) -> bool:
    from apps.remito.habilitacion import app_habilitada

    return bool(
        app_habilitada()
        and puede_consultar_remitos(usuario)
        and usuario.has_perm("remito.add_remito")
    )


def puede_gestionar_remitos(usuario) -> bool:
    return bool(puede_consultar_remitos(usuario) and usuario.has_perm("remito.change_remito"))


def puede_editar_remito(usuario, remito) -> bool:
    """Datos e ítems: solo en borrador."""

    return puede_gestionar_remitos(usuario) and remito.es_borrador


def puede_modificar_pdf_remito(usuario, remito) -> bool:
    """Textos y opciones del PDF: se guardan en el presupuesto Telecom."""

    return bool(
        remito.generado_por_telecom
        and puede_gestionar_remitos(usuario)
        and usuario.has_perm("telecom.change_presupuestotelecom")
    )


def puede_registrar_seguimiento_remito(usuario, remito) -> bool:
    from apps.remito.services.seguimiento import admite_seguimiento

    return puede_gestionar_remitos(usuario) and admite_seguimiento(remito)


def puede_accion_remito(clave):
    def regla(usuario, remito) -> bool:
        from apps.remito.services.estado import acciones_disponibles

        return puede_gestionar_remitos(usuario) and clave in acciones_disponibles(remito)

    return regla
