"""
Datos de prueba propios de los tests de órdenes de trabajo.

Complementan los constructores compartidos de
apps.common.testing.
"""

from datetime import timedelta

from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoInstalacionChoices,
    TipoOrdenTrabajoChoices,
)


def crear_servicio_contratado(sucursal=None):
    """
    Servicio contratado mínimo (con su servicio y categoría).
    """

    from apps.servicio.models import (
        CategoriaServicio,
        Servicio,
        ServicioContratado,
    )

    n = t._n()
    categoria = CategoriaServicio.objects.create(nombre=f"Categoría servicio {n}")
    servicio = Servicio.objects.create(categoria=categoria, nombre=f"Servicio {n}")

    return ServicioContratado.objects.create(
        sucursal=sucursal or t.crear_sucursal(),
        servicio=servicio,
        fecha_alta=timezone.localdate(),
    )


def crear_ot_servicio(tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO, **datos):
    """
    OT originada en un servicio contratado (no requiere
    aceptación del cliente).
    """

    datos.setdefault("servicio_contratado", crear_servicio_contratado())

    return t.crear_orden_trabajo(tipo=tipo, **datos)


def crear_ot_proyecto(tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO, **datos):
    """
    OT originada en un proyecto (requiere envío
    y aceptación del cliente).
    """

    datos.setdefault("proyecto", t.crear_proyecto())

    return t.crear_orden_trabajo(tipo=tipo, **datos)


def crear_tecnico(**datos):
    return t.crear_usuario(rol=t.ROL_TECNICOS, **datos)


def crear_instalacion(orden_trabajo, **datos):
    """
    Instalación creada directamente (sin pasar por el service),
    útil para preparar escenarios puntuales.
    """

    from apps.instalacion.models import Instalacion

    datos.setdefault(
        "fecha_programada",
        timezone.localdate() - timedelta(days=1),
    )
    datos.setdefault("estado", EstadoInstalacionChoices.PENDIENTE)

    return Instalacion.objects.create(orden_trabajo=orden_trabajo, **datos)
