"""
Servicios relacionados con el ciclo comercial
y operativo de los proyectos.

Centraliza:

- recepción de solicitudes;
- planificación;
- envío al cliente;
- aceptación;
- rechazo y recotización;
- inicio de ejecución (lo dispara la primera OT que arranca);
- finalización;
- cancelación.

Las fechas pueden cargarse previamente desde el Admin.
Si ya existe una fecha, el service la conserva.
Si no existe, utiliza la fecha/hora actual cuando
corresponde.
"""

from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.choices import (
    EstadoOrdenTrabajoChoices,
    EstadoProyectoChoices,
    RespuestaClienteProyectoChoices,
)

from apps.proyecto.models import Proyecto
from apps.usuarios.models import Usuario


# ======================================================
# FUNCIONES PRIVADAS
# ======================================================

def _validar_proyecto_guardado(
    proyecto: Proyecto | None,
) -> None:
    """
    Valida que exista un proyecto persistido.
    """

    if proyecto is None:
        raise ValueError(
            "Debe proporcionar un proyecto válido."
        )

    if not proyecto.pk:
        raise ValueError(
            "El proyecto debe estar guardado antes "
            "de ejecutar esta operación."
        )


def _validar_usuario(
    usuario: Usuario | None,
) -> None:
    """
    Valida el usuario responsable de registrar
    una operación.
    """

    if usuario is None:
        raise ValueError(
            "Debe proporcionar el usuario que "
            "registra la operación."
        )

    if not usuario.pk:
        raise ValueError(
            "El usuario debe estar guardado."
        )


def _bloquear_proyecto(
    proyecto: Proyecto,
) -> Proyecto:
    """
    Recupera y bloquea el proyecto durante
    la transacción actual.
    """

    _validar_proyecto_guardado(
        proyecto
    )

    return (
        Proyecto.objects
        .select_for_update()
        .select_related(
            "sucursal",
            "responsable",
            "usuario_recepcion_solicitud",
            "usuario_envio_cliente",
            "usuario_respuesta_cliente",
        )
        .get(
            pk=proyecto.pk,
        )
    )


def _resolver_fecha_hora(
    *,
    nueva: datetime | None,
    existente: datetime | None,
) -> datetime:
    """
    Prioridad:

    1. fecha indicada al service;
    2. fecha previamente cargada;
    3. fecha/hora actual.
    """

    return (
        nueva
        or existente
        or timezone.now()
    )


def _resolver_fecha_planificada(
    *,
    nueva: date | None,
    existente: date | None,
) -> date:
    """
    Prioridad:

    1. fecha indicada al service;
    2. fecha previamente cargada;
    3. fecha actual.
    """

    return (
        nueva
        or existente
        or timezone.localdate()
    )

def _validar_y_guardar(
    proyecto: Proyecto,
    *,
    campos: tuple[str, ...],
) -> Proyecto:
    """
    Ejecuta las validaciones del modelo antes
    de persistir los cambios.
    """

    proyecto.full_clean()

    proyecto.save(
        update_fields=campos,
    )

    return proyecto


# ======================================================
# RECEPCIÓN
# ======================================================

@transaction.atomic
def registrar_recepcion_proyecto(
    *,
    proyecto: Proyecto,
    usuario: Usuario,
    fecha: datetime | None = None,
) -> Proyecto:
    """
    Registra la recepción de la solicitud
    que dio origen al proyecto.

    Esta operación no cambia todavía el estado.
    El proyecto permanece BORRADOR hasta ser planificado.
    """

    _validar_usuario(
        usuario
    )

    objeto = _bloquear_proyecto(
        proyecto
    )

    if objeto.usuario_recepcion_solicitud_id:
        raise ValidationError(
            {
                "usuario_recepcion_solicitud": _(
                    "La recepción de la solicitud "
                    "ya fue registrada."
                )
            }
        )

    if (
        objeto.estado
        != EstadoProyectoChoices.BORRADOR
    ):
        raise ValidationError(
            {
                "estado": _(
                    "La recepción solo puede registrarse "
                    "mientras el proyecto está en borrador."
                )
            }
        )

    objeto.fecha_recepcion_solicitud = (
        _resolver_fecha_hora(
            nueva=fecha,
            existente=(
                objeto.fecha_recepcion_solicitud
            ),
        )
    )

    objeto.usuario_recepcion_solicitud = usuario

    return _validar_y_guardar(
        objeto,
        campos=(
            "fecha_recepcion_solicitud",
            "usuario_recepcion_solicitud",
        ),
    )


# ======================================================
# PLANIFICACIÓN
# ======================================================

@transaction.atomic
def planificar_proyecto(
    *,
    proyecto: Proyecto,
    fecha_planificada: date | None = None,
) -> Proyecto:
    """
    Registra la planificación del proyecto
    y cambia su estado a PLANIFICADO.
    """

    objeto = _bloquear_proyecto(
        proyecto
    )

    if not objeto.fecha_recepcion_solicitud:
        raise ValidationError(
            {
                "fecha_recepcion_solicitud": _(
                    "Debe registrar primero la recepción "
                    "de la solicitud."
                )
            }
        )

    if (
        objeto.estado
        != EstadoProyectoChoices.BORRADOR
    ):
        raise ValidationError(
            {
                "estado": _(
                    "Solo un proyecto en borrador "
                    "puede planificarse."
                )
            }
        )

    objeto.fecha_planificada = (
        _resolver_fecha_planificada(
            nueva=fecha_planificada,
            existente=objeto.fecha_planificada,
        )
    )

    objeto.estado = (
        EstadoProyectoChoices.PLANIFICADO
    )

    return _validar_y_guardar(
        objeto,
        campos=(
            "fecha_planificada",
            "estado",
        ),
    )


# ======================================================
# ENVÍO AL CLIENTE
# ======================================================

@transaction.atomic
def registrar_envio_proyecto(
    *,
    proyecto: Proyecto,
    usuario: Usuario,
    fecha: datetime | None = None,
) -> Proyecto:
    """
    Registra el envío del proyecto al cliente.

    Después del envío el proyecto queda
    PENDIENTE_APROBACION.
    """

    _validar_usuario(
        usuario
    )

    objeto = _bloquear_proyecto(
        proyecto
    )


    if objeto.usuario_envio_cliente_id:
        raise ValidationError(
            {
                "usuario_envio_cliente": _(
                    "El envío del proyecto al cliente "
                    "ya fue registrado."
                )
            }
        )
    if not objeto.fecha_recepcion_solicitud:
        raise ValidationError(
            {
                "fecha_envio_cliente": _(
                    "Debe registrar primero la recepción "
                    "de la solicitud."
                )
            }
        )

    if (
        objeto.estado
        != EstadoProyectoChoices.PLANIFICADO
    ):
        raise ValidationError(
            {
                "estado": _(
                    "El proyecto debe estar planificado "
                    "antes de enviarlo al cliente."
                )
            }
        )

    objeto.fecha_envio_cliente = (
        _resolver_fecha_hora(
            nueva=fecha,
            existente=objeto.fecha_envio_cliente,
        )
    )

    objeto.usuario_envio_cliente = usuario

    objeto.respuesta_cliente = (
        RespuestaClienteProyectoChoices.PENDIENTE
    )

    objeto.estado = (
        EstadoProyectoChoices.PENDIENTE_APROBACION
    )

    return _validar_y_guardar(
        objeto,
        campos=(
            "fecha_envio_cliente",
            "usuario_envio_cliente",
            "respuesta_cliente",
            "estado",
        ),
    )


# ======================================================
# ACEPTACIÓN
# ======================================================

@transaction.atomic
def registrar_aceptacion_proyecto(
    *,
    proyecto: Proyecto,
    usuario: Usuario,
    fecha: datetime | None = None,
) -> Proyecto:
    """
    Registra la aceptación del proyecto
    por parte del cliente.

    El proyecto pasa automáticamente a APROBADO.
    """

    _validar_usuario(
        usuario
    )

    objeto = _bloquear_proyecto(
        proyecto
    )

    if not objeto.fecha_envio_cliente:
        raise ValidationError(
            {
                "fecha_respuesta_cliente": _(
                    "Debe registrar el envío del proyecto "
                    "antes de registrar la aceptación."
                )
            }
        )

    if (
        objeto.estado
        != EstadoProyectoChoices.PENDIENTE_APROBACION
    ):
        raise ValidationError(
            {
                "estado": _(
                    "El proyecto debe estar pendiente "
                    "de aprobación."
                )
            }
        )

    if (
        objeto.respuesta_cliente
        != RespuestaClienteProyectoChoices.PENDIENTE
    ):
        raise ValidationError(
            {
                "respuesta_cliente": _(
                    "La respuesta del cliente "
                    "ya fue registrada."
                )
            }
        )

    objeto.respuesta_cliente = (
        RespuestaClienteProyectoChoices.ACEPTADO
    )

    objeto.fecha_respuesta_cliente = (
        _resolver_fecha_hora(
            nueva=fecha,
            existente=objeto.fecha_respuesta_cliente,
        )
    )

    objeto.usuario_respuesta_cliente = usuario

    objeto.estado = (
        EstadoProyectoChoices.APROBADO
    )

    return _validar_y_guardar(
        objeto,
        campos=(
            "respuesta_cliente",
            "fecha_respuesta_cliente",
            "usuario_respuesta_cliente",
            "estado",
        ),
    )


# ======================================================
# RECHAZO
# ======================================================

@transaction.atomic
def registrar_rechazo_proyecto(
    *,
    proyecto: Proyecto,
    usuario: Usuario,
    fecha: datetime | None = None,
) -> Proyecto:
    """
    Registra el rechazo del proyecto.

    El proyecto no se cancela automáticamente.
    Permanece PENDIENTE_APROBACION para conservar
    la trazabilidad y permitir una revisión posterior.
    """

    _validar_usuario(
        usuario
    )

    objeto = _bloquear_proyecto(
        proyecto
    )

    if not objeto.fecha_envio_cliente:
        raise ValidationError(
            {
                "fecha_respuesta_cliente": _(
                    "Debe registrar el envío del proyecto "
                    "antes de registrar el rechazo."
                )
            }
        )

    if (
        objeto.estado
        != EstadoProyectoChoices.PENDIENTE_APROBACION
    ):
        raise ValidationError(
            {
                "estado": _(
                    "El proyecto debe estar pendiente "
                    "de aprobación."
                )
            }
        )

    if (
        objeto.respuesta_cliente
        != RespuestaClienteProyectoChoices.PENDIENTE
    ):
        raise ValidationError(
            {
                "respuesta_cliente": _(
                    "La respuesta del cliente "
                    "ya fue registrada."
                )
            }
        )

    objeto.respuesta_cliente = (
        RespuestaClienteProyectoChoices.RECHAZADO
    )

    objeto.fecha_respuesta_cliente = (
        _resolver_fecha_hora(
            nueva=fecha,
            existente=objeto.fecha_respuesta_cliente,
        )
    )

    objeto.usuario_respuesta_cliente = usuario

    return _validar_y_guardar(
        objeto,
        campos=(
            "respuesta_cliente",
            "fecha_respuesta_cliente",
            "usuario_respuesta_cliente",
        ),
    )

# ======================================================
# FINALIZACIÓN DEL PROYECTO
# ======================================================

@transaction.atomic
def finalizar_proyecto(
    *,
    proyecto: Proyecto,
    fecha_finalizacion: date | None = None,
) -> Proyecto:
    """
    Finaliza formalmente un Proyecto.

    Reglas:

    - el Proyecto debe estar guardado;
    - debe estar APROBADO o EN_EJECUCION;
    - debe tener al menos una OrdenTrabajo;
    - todas sus OT deben estar FINALIZADA o CANCELADA;
    - toda OT FINALIZADA debe poseer fecha_finalizacion;
    - el Proyecto debe tener fecha_inicio;
    - la fecha_finalizacion del Proyecto no puede ser
      anterior a la última OT finalizada.

    Finalizar una OT NO finaliza automáticamente
    el Proyecto. Esta operación representa un hito
    independiente.
    """

    # ==================================================
    # BLOQUEAR PROYECTO
    # ==================================================

    objeto = _bloquear_proyecto(
        proyecto
    )

    # ==================================================
    # VALIDAR ESTADO DEL PROYECTO
    # ==================================================

    estados_permitidos = {
        EstadoProyectoChoices.APROBADO,
        EstadoProyectoChoices.EN_EJECUCION,
    }

    if objeto.estado not in estados_permitidos:
        raise ValidationError(
            {
                "estado": _(
                    "El proyecto debe estar aprobado "
                    "o en ejecución para poder finalizarlo."
                )
            }
        )

    # ==================================================
    # VALIDAR FECHA DE INICIO
    # ==================================================

    if not objeto.fecha_inicio:
        raise ValidationError(
            {
                "fecha_inicio": _(
                    "Debe registrar la fecha de inicio "
                    "del proyecto antes de finalizarlo."
                )
            }
        )

    # ==================================================
    # BLOQUEAR ÓRDENES DE TRABAJO
    # ==================================================

    ordenes = list(
        objeto.ordenes_trabajo
        .select_for_update()
        .only(
            "id",
            "codigo",
            "estado",
            "fecha_inicio",
            "fecha_finalizacion",
        )
        .order_by(
            "id"
        )
    )

    # ==================================================
    # VALIDAR EXISTENCIA DE OT
    # ==================================================

    if not ordenes:
        raise ValidationError(
            {
                "estado": _(
                    "No se puede finalizar el proyecto "
                    "porque todavía no tiene órdenes "
                    "de trabajo."
                )
            }
        )

    # ==================================================
    # VALIDAR QUE TODAS LAS OT ESTÉN CERRADAS
    # ==================================================

    estados_ot_cerrada = {
        EstadoOrdenTrabajoChoices.FINALIZADA,
        EstadoOrdenTrabajoChoices.CANCELADA,
    }

    ordenes_abiertas = [
        orden
        for orden in ordenes
        if orden.estado not in estados_ot_cerrada
    ]

    if ordenes_abiertas:
        codigos = ", ".join(
            orden.codigo
            for orden in ordenes_abiertas
        )

        raise ValidationError(
            {
                "estado": _(
                    "No se puede finalizar el proyecto "
                    "porque existen órdenes de trabajo "
                    "que todavía no están cerradas: %(ordenes)s."
                )
                % {
                    "ordenes": codigos,
                }
            }
        )

    # ==================================================
    # VALIDAR FECHAS DE OT FINALIZADAS
    # ==================================================

    ordenes_finalizadas_sin_fecha = [
        orden
        for orden in ordenes
        if (
            orden.estado
            == EstadoOrdenTrabajoChoices.FINALIZADA
            and not orden.fecha_finalizacion
        )
    ]

    if ordenes_finalizadas_sin_fecha:
        codigos = ", ".join(
            orden.codigo
            for orden in ordenes_finalizadas_sin_fecha
        )

        raise ValidationError(
            {
                "fecha_finalizacion": _(
                    "Existen órdenes finalizadas sin fecha "
                    "de finalización: %(ordenes)s."
                )
                % {
                    "ordenes": codigos,
                }
            }
        )

    # ==================================================
    # OBTENER ÚLTIMA FECHA DE FINALIZACIÓN DE OT
    # ==================================================

    fechas_ot_finalizadas = [
        timezone.localdate(orden.fecha_finalizacion)
        for orden in ordenes
        if (
            orden.estado
            == EstadoOrdenTrabajoChoices.FINALIZADA
            and orden.fecha_finalizacion
        )
    ]

    ultima_fecha_ot = (
        max(fechas_ot_finalizadas)
        if fechas_ot_finalizadas
        else None
    )

    # ==================================================
    # RESOLVER FECHA DE FINALIZACIÓN DEL PROYECTO
    # ==================================================

    fecha_resuelta = (
        fecha_finalizacion
        or objeto.fecha_finalizacion
        or timezone.localdate()
    )

    # ==================================================
    # VALIDAR CRONOLOGÍA
    # ==================================================

    if (
        ultima_fecha_ot
        and fecha_resuelta < ultima_fecha_ot
    ):
        raise ValidationError(
            {
                "fecha_finalizacion": _(
                    "La fecha de finalización del proyecto "
                    "no puede ser anterior a la última orden "
                    "de trabajo finalizada (%(fecha)s)."
                )
                % {
                    "fecha": ultima_fecha_ot.strftime(
                        "%d/%m/%Y"
                    ),
                }
            }
        )

    # ==================================================
    # FINALIZAR PROYECTO
    # ==================================================

    objeto.fecha_finalizacion = (
        fecha_resuelta
    )

    objeto.estado = (
        EstadoProyectoChoices.FINALIZADO
    )

    # ==================================================
    # VALIDAR Y GUARDAR
    # ==================================================

    return _validar_y_guardar(
        objeto,
        campos=(
            "fecha_finalizacion",
            "estado",
        ),
    )

# ======================================================
# RECOTIZACIÓN (después de un rechazo)
# ======================================================

@transaction.atomic
def recotizar_proyecto(
    *,
    proyecto: Proyecto,
    usuario: Usuario,
) -> Proyecto:
    """
    Reabre un proyecto rechazado para corregir el presupuesto
    y volver a enviarlo.

    Vuelve a PLANIFICADO y limpia el envío y la respuesta, que
    se vuelven a registrar con el nuevo envío. El rechazo queda
    asentado en las observaciones para no perder el historial.
    """

    _validar_usuario(
        usuario
    )

    objeto = _bloquear_proyecto(
        proyecto
    )

    if not (
        objeto.estado == EstadoProyectoChoices.PENDIENTE_APROBACION
        and objeto.respuesta_cliente == RespuestaClienteProyectoChoices.RECHAZADO
    ):
        raise ValidationError(
            {
                "estado": _(
                    "Solo se puede recotizar un proyecto "
                    "que el cliente rechazó."
                )
            }
        )

    def _texto(momento):
        return timezone.localtime(momento).strftime("%d/%m/%Y %H:%M") if momento else "sin fecha"

    nombre = usuario.get_full_name() or usuario.get_username()
    registro = (
        f"[{_texto(timezone.now())}] Recotizado por {nombre}. "
        f"Envío anterior: {_texto(objeto.fecha_envio_cliente)}; "
        f"rechazo del cliente: {_texto(objeto.fecha_respuesta_cliente)}."
    )
    objeto.observaciones = "\n".join(
        parte for parte in (objeto.observaciones.strip(), registro) if parte
    )

    objeto.estado = EstadoProyectoChoices.PLANIFICADO
    objeto.fecha_envio_cliente = None
    objeto.usuario_envio_cliente = None
    objeto.respuesta_cliente = RespuestaClienteProyectoChoices.PENDIENTE
    objeto.fecha_respuesta_cliente = None
    objeto.usuario_respuesta_cliente = None

    return _validar_y_guardar(
        objeto,
        campos=(
            "observaciones",
            "estado",
            "fecha_envio_cliente",
            "usuario_envio_cliente",
            "respuesta_cliente",
            "fecha_respuesta_cliente",
            "usuario_respuesta_cliente",
        ),
    )


# ======================================================
# INICIO DE EJECUCIÓN
# ======================================================

@transaction.atomic
def registrar_inicio_ejecucion_proyecto(
    *,
    proyecto: Proyecto,
    fecha: date | None = None,
) -> Proyecto:
    """
    Lo llama el inicio de una OT del proyecto.

    - APROBADO pasa a EN_EJECUCION (las siguientes OT no
      cambian nada);
    - si el proyecto no tiene fecha de inicio, toma la de la
      OT, salvo que sea anterior a la creación o a la
      aceptación del cliente (en ese caso queda para cargarla
      a mano y la OT arranca igual).
    """

    objeto = _bloquear_proyecto(
        proyecto
    )

    campos = []

    if objeto.estado == EstadoProyectoChoices.APROBADO:
        objeto.estado = EstadoProyectoChoices.EN_EJECUCION
        campos.append("estado")

    fecha = fecha or timezone.localdate()
    limites = [objeto.fecha_creacion]
    if objeto.fecha_respuesta_cliente:
        limites.append(timezone.localdate(objeto.fecha_respuesta_cliente))

    if (
        not objeto.fecha_inicio
        and objeto.estado == EstadoProyectoChoices.EN_EJECUCION
        and fecha >= max(limites)
    ):
        objeto.fecha_inicio = fecha
        campos.append("fecha_inicio")

    if not campos:
        return objeto

    return _validar_y_guardar(
        objeto,
        campos=tuple(campos),
    )


# ======================================================
# CANCELACIÓN
# ======================================================

ESTADOS_OT_SIN_EMPEZAR = (
    EstadoOrdenTrabajoChoices.BORRADOR,
    EstadoOrdenTrabajoChoices.PENDIENTE,
    EstadoOrdenTrabajoChoices.PROGRAMADA,
)

ESTADOS_OT_EN_CURSO = (
    EstadoOrdenTrabajoChoices.EN_PROCESO,
    EstadoOrdenTrabajoChoices.PAUSADA,
)


@transaction.atomic
def cancelar_proyecto(
    *,
    proyecto: Proyecto,
    usuario: Usuario,
    motivo: str,
    fecha: datetime | None = None,
) -> Proyecto:
    """
    Cancela un proyecto en cualquier estado salvo
    FINALIZADO o CANCELADO.

    - El motivo es obligatorio.
    - Si alguna OT está en curso (en proceso o pausada), no
      se cancela: primero hay que finalizarla o cancelarla.
    - Las OT que todavía no empezaron se cancelan con el
      proyecto (y sus instalaciones abiertas, con ellas).
    - Las OT finalizadas o canceladas quedan como están.
    """

    from apps.orden_trabajo.services.estado import cancelar_orden_trabajo

    _validar_usuario(
        usuario
    )

    objeto = _bloquear_proyecto(
        proyecto
    )

    if objeto.estado in (
        EstadoProyectoChoices.FINALIZADO,
        EstadoProyectoChoices.CANCELADO,
    ):
        raise ValidationError(
            {
                "estado": _(
                    "Un proyecto finalizado o cancelado "
                    "no se puede cancelar."
                )
            }
        )

    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError(
            {
                "motivo_cancelacion": _(
                    "Indicá el motivo de la cancelación."
                )
            }
        )

    ordenes = list(
        objeto.ordenes_trabajo
        .select_for_update()
        .order_by("id")
    )

    en_curso = [
        orden.codigo
        for orden in ordenes
        if orden.estado in ESTADOS_OT_EN_CURSO
    ]
    if en_curso:
        raise ValidationError(
            {
                "estado": _(
                    "No se puede cancelar el proyecto porque hay "
                    "órdenes de trabajo en curso: %(ordenes)s. "
                    "Finalizalas o cancelalas primero."
                )
                % {"ordenes": ", ".join(en_curso)}
            }
        )

    for orden in ordenes:
        if orden.estado in ESTADOS_OT_SIN_EMPEZAR:
            cancelar_orden_trabajo(
                orden_trabajo=orden,
                usuario=usuario,
                motivo=_("Se canceló el proyecto %(codigo)s: %(motivo)s")
                % {"codigo": objeto.codigo, "motivo": motivo},
            )

    objeto.estado = EstadoProyectoChoices.CANCELADO
    objeto.fecha_cancelacion = fecha or timezone.now()
    objeto.usuario_cancelacion = usuario
    objeto.motivo_cancelacion = motivo

    return _validar_y_guardar(
        objeto,
        campos=(
            "estado",
            "fecha_cancelacion",
            "usuario_cancelacion",
            "motivo_cancelacion",
        ),
    )


__all__ = (
    "registrar_recepcion_proyecto",
    "planificar_proyecto",
    "registrar_envio_proyecto",
    "registrar_aceptacion_proyecto",
    "registrar_rechazo_proyecto",
    "finalizar_proyecto",
    "recotizar_proyecto",
    "registrar_inicio_ejecucion_proyecto",
    "cancelar_proyecto",
)