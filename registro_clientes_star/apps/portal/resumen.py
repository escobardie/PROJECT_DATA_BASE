"""
Resumen de la pantalla de inicio.

Cuenta los registros abiertos que el usuario puede ver,
agrupados por estado. El alcance sale de las mismas
funciones ``filtrar_*`` que usa el admin, así un técnico
ve solo sus OT e instalaciones y gerencia ve todo.
"""

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices,
    EstadoProyectoChoices,
)
from apps.instalacion.models import Instalacion
from apps.orden_trabajo.models import OrdenTrabajo
from apps.proyecto.models import Proyecto
from apps.usuarios.services.permisos import (
    puede_ver_instalaciones,
    puede_ver_ordenes_trabajo,
    puede_ver_proyectos,
)
from apps.usuarios.services.querysets import (
    filtrar_instalaciones,
    filtrar_ordenes_trabajo,
    filtrar_proyectos,
)
from apps.usuarios.services.roles import es_tecnico


@dataclass
class TarjetaResumen:
    titulo: str
    total: int
    # (etiqueta del estado, cantidad), en el orden del ciclo de vida.
    por_estado: list[tuple[str, int]] = field(default_factory=list)


def _contar_por_estado(queryset, modelo, estados) -> TarjetaResumen:
    """
    Cuenta por estado los registros del queryset autorizado.

    Se cuenta sobre ``pk__in`` porque los filtros de alcance
    usan joins y ``distinct()``: así cada registro se cuenta
    una sola vez.
    """

    conteo = dict(
        modelo.objects
        .filter(pk__in=queryset.values("pk"), estado__in=estados)
        .values_list("estado")
        .annotate(cantidad=Count("pk"))
        .order_by()
    )

    por_estado = [
        (estado.label, conteo.get(estado.value, 0))
        for estado in estados
    ]

    return TarjetaResumen(
        titulo="",
        total=sum(cantidad for _, cantidad in por_estado),
        por_estado=por_estado,
    )


ESTADOS_OT_ABIERTOS = (
    EstadoOrdenTrabajoChoices.PENDIENTE,
    EstadoOrdenTrabajoChoices.PROGRAMADA,
    EstadoOrdenTrabajoChoices.EN_PROCESO,
    EstadoOrdenTrabajoChoices.PAUSADA,
)

ESTADOS_INSTALACION_ABIERTOS = (
    EstadoInstalacionChoices.PENDIENTE,
    EstadoInstalacionChoices.PROGRAMADA,
    EstadoInstalacionChoices.EN_PROCESO,
)

ESTADOS_PROYECTO_ABIERTOS = (
    EstadoProyectoChoices.BORRADOR,
    EstadoProyectoChoices.PENDIENTE_APROBACION,
    EstadoProyectoChoices.APROBADO,
    EstadoProyectoChoices.PLANIFICADO,
    EstadoProyectoChoices.EN_EJECUCION,
)


def resumen_inicio(usuario) -> list[TarjetaResumen]:
    """
    Tarjetas de la pantalla de inicio para el usuario.
    Solo incluye los módulos a los que tiene permiso.
    """

    propias = es_tecnico(usuario)
    tarjetas = []

    if puede_ver_ordenes_trabajo(usuario):
        tarjeta = _contar_por_estado(
            filtrar_ordenes_trabajo(usuario, OrdenTrabajo.objects.all()),
            OrdenTrabajo,
            ESTADOS_OT_ABIERTOS,
        )
        tarjeta.titulo = (
            "Mis órdenes de trabajo abiertas"
            if propias
            else "Órdenes de trabajo abiertas"
        )
        tarjetas.append(tarjeta)

    if puede_ver_instalaciones(usuario):
        tarjeta = _contar_por_estado(
            filtrar_instalaciones(usuario, Instalacion.objects.all()),
            Instalacion,
            ESTADOS_INSTALACION_ABIERTOS,
        )
        tarjeta.titulo = (
            "Mis instalaciones pendientes"
            if propias
            else "Instalaciones pendientes"
        )
        tarjetas.append(tarjeta)

    # El técnico ve los proyectos de sus OT, pero un contador
    # de proyectos no le aporta: se muestra al resto.
    if puede_ver_proyectos(usuario) and not propias:
        tarjeta = _contar_por_estado(
            filtrar_proyectos(usuario, Proyecto.objects.all()),
            Proyecto,
            ESTADOS_PROYECTO_ABIERTOS,
        )
        tarjeta.titulo = "Proyectos en curso"
        tarjetas.append(tarjeta)

    return tarjetas


def ordenes_para_hoy(usuario, limite=10):
    """
    "Mi día": OT en curso o programadas hasta hoy (incluidas
    las atrasadas), de la más vieja a la más nueva.
    Devuelve None si el usuario no puede ver OT.
    """

    if not puede_ver_ordenes_trabajo(usuario):
        return None

    fin_de_hoy = timezone.make_aware(
        datetime.combine(timezone.localdate() + timedelta(days=1), time.min)
    )

    return list(
        filtrar_ordenes_trabajo(usuario, OrdenTrabajo.objects.all())
        .filter(
            Q(estado=EstadoOrdenTrabajoChoices.EN_PROCESO)
            | Q(
                estado__in=(
                    EstadoOrdenTrabajoChoices.PENDIENTE,
                    EstadoOrdenTrabajoChoices.PROGRAMADA,
                    EstadoOrdenTrabajoChoices.PAUSADA,
                ),
                fecha_programada__lt=fin_de_hoy,
            )
        )
        .select_related("sucursal", "sucursal__cuenta_cliente")
        .order_by("fecha_programada", "codigo")[:limite]
    )
