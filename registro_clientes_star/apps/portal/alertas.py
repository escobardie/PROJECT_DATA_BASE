"""
Alertas operativas del portal.

Cada alerta es un filtro sobre las OT que el usuario ya puede
ver (``filtrar_ordenes_trabajo``). El inicio muestra cuántas hay
y el listado de OT las aplica con ``?alerta=<clave>``.
"""

from dataclasses import dataclass
from datetime import datetime, time
from collections.abc import Callable

from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from apps.common.choices import (
    EstadoAceptacionOTChoices,
    EstadoOrdenTrabajoChoices as EstadoOT,
    RespuestaClienteProyectoChoices,
    EstadoProyectoChoices,
)
from apps.orden_trabajo.models import (
    OrdenTrabajo,
    OrdenTrabajoSeguimiento,
    OrdenTrabajoTecnico,
)
from apps.proyecto.models import Proyecto
from apps.usuarios.services.permisos import (
    puede_ver_ordenes_trabajo,
    puede_ver_proyectos,
)
from apps.usuarios.services.querysets import (
    filtrar_ordenes_trabajo,
    filtrar_proyectos,
)
from apps.usuarios.services.roles import es_tecnico, tiene_acceso_global


ABIERTAS = (
    EstadoOT.PENDIENTE,
    EstadoOT.PROGRAMADA,
    EstadoOT.EN_PROCESO,
    EstadoOT.PAUSADA,
)


def _tecnicos_activos(principal=None):
    filtro = OrdenTrabajoTecnico.objects.filter(
        orden_trabajo=OuterRef("pk"),
        is_active=True,
    )
    if principal is not None:
        filtro = filtro.filter(es_principal=principal)
    return Exists(filtro)


def _con_seguimiento():
    return Exists(
        OrdenTrabajoSeguimiento.objects.filter(
            orden_trabajo=OuterRef("pk"),
            is_active=True,
        )
    )


def _sin_tecnico(queryset):
    return queryset.filter(estado__in=ABIERTAS).filter(~_tecnicos_activos())


def _sin_principal(queryset):
    return (
        queryset
        .filter(estado__in=ABIERTAS)
        .filter(_tecnicos_activos())
        .filter(~_tecnicos_activos(principal=True))
    )


def _sin_seguimiento(queryset):
    return (
        queryset
        .filter(estado__in=(EstadoOT.EN_PROCESO, EstadoOT.PAUSADA))
        .filter(~_con_seguimiento())
    )


def _atrasadas(queryset):
    return queryset.filter(
        estado__in=(EstadoOT.PENDIENTE, EstadoOT.PROGRAMADA),
        # Rango y no __date: __date necesita las zonas horarias de MySQL.
        fecha_programada__lt=timezone.make_aware(
            datetime.combine(timezone.localdate(), time.min)
        ),
    )


# Facturada / cobrada = el hito quedó registrado (usuario), igual
# que en las reglas que muestran los botones: una fecha cargada a
# mano en el admin, sin registrar el hito, no cuenta.

def _sin_facturar(queryset):
    return queryset.filter(
        estado=EstadoOT.FINALIZADA,
        usuario_facturacion__isnull=True,
    )


def _sin_cobrar(queryset):
    return queryset.filter(
        usuario_facturacion__isnull=False,
        usuario_cobro__isnull=True,
    )


def _esperando_respuesta(queryset):
    return (
        queryset.filter(
            fecha_envio_cliente__isnull=False,
            estado_aceptacion=EstadoAceptacionOTChoices.PENDIENTE,
        )
        .exclude(estado=EstadoOT.CANCELADA)
    )


@dataclass(frozen=True)
class AlertaOT:
    clave: str
    titulo: str
    filtro: Callable
    # Solo para quien tiene acceso global (gerencia, auditoría).
    solo_global: bool = False
    # False: sirve de filtro del listado pero no se cuenta en el inicio
    # (lo muestra el resumen del equipo técnico).
    en_inicio: bool = True


ALERTAS_OT = {
    alerta.clave: alerta
    for alerta in (
        AlertaOT("sin_tecnico", "OT abiertas sin técnico", _sin_tecnico),
        AlertaOT("sin_principal", "OT sin técnico principal", _sin_principal),
        AlertaOT("sin_seguimiento", "OT en curso sin seguimiento", _sin_seguimiento),
        AlertaOT("atrasadas", "OT atrasadas", _atrasadas),
        AlertaOT("sin_facturar", "OT finalizadas sin facturar", _sin_facturar, solo_global=True),
        AlertaOT("sin_cobrar", "OT facturadas sin cobrar", _sin_cobrar, solo_global=True),
        AlertaOT(
            "esperando_respuesta", "OT esperando respuesta del cliente", _esperando_respuesta,
            solo_global=True, en_inicio=False,
        ),
    )
}


def alertas_visibles(usuario) -> list[AlertaOT]:
    if not puede_ver_ordenes_trabajo(usuario):
        return []

    global_ = tiene_acceso_global(usuario)

    return [
        alerta
        for alerta in ALERTAS_OT.values()
        if global_ or not alerta.solo_global
    ]


def aplicar_alerta(usuario, queryset, clave):
    """
    Filtra el listado por una alerta. Devuelve (queryset, alerta)
    o (queryset, None) si la clave no existe o no es visible.
    """

    alerta = ALERTAS_OT.get(clave)

    if alerta is None or alerta not in alertas_visibles(usuario):
        return queryset, None

    return alerta.filtro(queryset), alerta


def proyectos_esperando_respuesta(usuario):
    """
    Proyectos enviados al cliente que todavía no respondió.
    """

    return (
        filtrar_proyectos(usuario, Proyecto.objects.all())
        .filter(
            fecha_envio_cliente__isnull=False,
            respuesta_cliente=RespuestaClienteProyectoChoices.PENDIENTE,
        )
        .exclude(estado=EstadoProyectoChoices.CANCELADO)
    )


def resumen_alertas(usuario) -> list[dict]:
    """
    Alertas del inicio, con su cantidad y adónde llevan.
    El técnico no las ve: su inicio es "Para hoy".
    Solo se devuelven las que tienen al menos un caso.
    """

    if es_tecnico(usuario) and not tiene_acceso_global(usuario):
        return []

    resultado = []
    base = filtrar_ordenes_trabajo(usuario, OrdenTrabajo.objects.all())
    url_lista = reverse("portal:ot_lista")

    for alerta in alertas_visibles(usuario):
        if not alerta.en_inicio:
            continue
        cantidad = alerta.filtro(base).count()
        if cantidad:
            resultado.append(
                {
                    "titulo": alerta.titulo,
                    "cantidad": cantidad,
                    "url": f"{url_lista}?alerta={alerta.clave}",
                }
            )

    if puede_ver_proyectos(usuario):
        cantidad = proyectos_esperando_respuesta(usuario).count()
        if cantidad:
            url = reverse("portal:proyecto_lista") + "?alerta=esperando_respuesta"
            resultado.append(
                {
                    "titulo": "Proyectos esperando respuesta del cliente",
                    "cantidad": cantidad,
                    "url": url,
                }
            )

    return resultado
