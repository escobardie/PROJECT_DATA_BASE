"""
Circuito de estados del presupuesto Telecom.

    BORRADOR ──enviar──▶ ENVIADO ──aprobar──▶ APROBADO ──▶ generar OT
        ▲                   │
        │                   └──rechazar──▶ RECHAZADO
        └──volver a borrador (desde ENVIADO o RECHAZADO)

    Cancelar: desde BORRADOR, ENVIADO o APROBADO (sin OT activa).

Cada paso guarda la fecha y el usuario que lo registró. El estado
ya no se elige a mano: solo cambia con estas funciones.

La OT generada hereda el envío y la aprobación del presupuesto,
así no se pide una segunda aceptación del cliente.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.constants import MAX_TITLE_LENGTH
from apps.common.choices import (
    EstadoAceptacionOTChoices,
    EstadoOrdenTrabajoChoices,
    EstadoPresupuestoTelecomChoices as Estado,
    PrioridadOrdenTrabajoChoices,
)
from apps.telecom.models import PresupuestoTelecom


# ======================================================
# AUXILIARES
# ======================================================

def _bloquear(presupuesto: PresupuestoTelecom) -> PresupuestoTelecom:
    if presupuesto is None or not presupuesto.pk:
        raise ValueError("El presupuesto debe estar guardado.")

    return (
        PresupuestoTelecom.objects
        .select_for_update()
        .select_related("sucursal")
        .get(pk=presupuesto.pk)
    )


def _exigir_estado(presupuesto, *estados, mensaje):
    if presupuesto.estado not in estados:
        raise ValidationError({"estado": mensaje})


def _guardar(presupuesto, campos):
    presupuesto.full_clean()
    presupuesto.save(update_fields=(*campos, "updated_at"))

    return presupuesto


def ordenes_activas(presupuesto: PresupuestoTelecom):
    return presupuesto.ordenes_trabajo.exclude(
        estado=EstadoOrdenTrabajoChoices.CANCELADA,
    )


# ======================================================
# QUÉ BOTONES CORRESPONDEN
# ======================================================

def acciones_disponibles(presupuesto: PresupuestoTelecom) -> set[str]:
    """
    Acciones que admite el presupuesto en su estado actual
    (sin mirar permisos del usuario).
    """

    estado = presupuesto.estado
    acciones = set()

    if estado == Estado.BORRADOR:
        acciones |= {"enviar", "cancelar"}
    elif estado == Estado.ENVIADO:
        acciones |= {"aprobar", "rechazar", "volver_a_borrador", "cancelar"}
    elif estado == Estado.RECHAZADO:
        acciones.add("volver_a_borrador")
    elif estado == Estado.APROBADO:
        if ordenes_activas(presupuesto).exists():
            acciones.add("ver_ot")
        else:
            acciones |= {"generar_ot", "cancelar"}

    return acciones


# ======================================================
# TRANSICIONES
# ======================================================

@transaction.atomic
def enviar_presupuesto(*, presupuesto, usuario, fecha=None):
    """BORRADOR → ENVIADO. Exige al menos una línea."""

    objeto = _bloquear(presupuesto)

    _exigir_estado(
        objeto,
        Estado.BORRADOR,
        mensaje=_("Solo se envía un presupuesto en borrador."),
    )

    if not objeto.detalles.exists():
        raise ValidationError(
            {"estado": _("Cargá al menos una línea antes de enviarlo.")}
        )

    objeto.estado = Estado.ENVIADO
    objeto.fecha_envio = fecha or timezone.now()
    objeto.usuario_envio = usuario

    return _guardar(objeto, ("estado", "fecha_envio", "usuario_envio"))


@transaction.atomic
def aprobar_presupuesto(*, presupuesto, usuario, fecha=None):
    """ENVIADO → APROBADO (el cliente lo aceptó)."""

    objeto = _bloquear(presupuesto)

    _exigir_estado(
        objeto,
        Estado.ENVIADO,
        mensaje=_("Solo se aprueba un presupuesto enviado al cliente."),
    )

    objeto.estado = Estado.APROBADO
    objeto.fecha_respuesta = fecha or timezone.now()
    objeto.usuario_respuesta = usuario

    return _guardar(objeto, ("estado", "fecha_respuesta", "usuario_respuesta"))


@transaction.atomic
def rechazar_presupuesto(*, presupuesto, usuario, motivo="", fecha=None):
    """ENVIADO → RECHAZADO (el cliente no lo aceptó)."""

    objeto = _bloquear(presupuesto)

    _exigir_estado(
        objeto,
        Estado.ENVIADO,
        mensaje=_("Solo se rechaza un presupuesto enviado al cliente."),
    )

    objeto.estado = Estado.RECHAZADO
    objeto.fecha_respuesta = fecha or timezone.now()
    objeto.usuario_respuesta = usuario
    objeto.motivo_rechazo = (motivo or "").strip()

    return _guardar(
        objeto,
        ("estado", "fecha_respuesta", "usuario_respuesta", "motivo_rechazo"),
    )


@transaction.atomic
def volver_a_borrador(*, presupuesto, usuario):
    """
    ENVIADO o RECHAZADO → BORRADOR, para corregirlo y volver a
    enviarlo. Se borran el envío y la respuesta; el motivo de un
    rechazo queda anotado en las observaciones.
    """

    objeto = _bloquear(presupuesto)

    _exigir_estado(
        objeto,
        Estado.ENVIADO,
        Estado.RECHAZADO,
        mensaje=_(
            "Solo vuelve a borrador un presupuesto enviado o rechazado."
        ),
    )

    if objeto.estado == Estado.RECHAZADO:
        nota = _("Rechazado el %(fecha)s") % {
            "fecha": timezone.localtime(objeto.fecha_respuesta).strftime("%d/%m/%Y")
            if objeto.fecha_respuesta
            else "-",
        }
        if objeto.motivo_rechazo:
            nota += f": {objeto.motivo_rechazo}"
        objeto.observaciones = "\n".join(
            parte for parte in (objeto.observaciones.strip(), str(nota)) if parte
        )

    objeto.estado = Estado.BORRADOR
    objeto.fecha_envio = None
    objeto.usuario_envio = None
    objeto.fecha_respuesta = None
    objeto.usuario_respuesta = None
    objeto.motivo_rechazo = ""

    return _guardar(
        objeto,
        (
            "estado",
            "fecha_envio",
            "usuario_envio",
            "fecha_respuesta",
            "usuario_respuesta",
            "motivo_rechazo",
            "observaciones",
        ),
    )


@transaction.atomic
def cancelar_presupuesto(*, presupuesto, usuario, motivo):
    """
    BORRADOR, ENVIADO o APROBADO → CANCELADO. Exige motivo y que
    no haya una OT activa generada desde el presupuesto.
    """

    objeto = _bloquear(presupuesto)

    _exigir_estado(
        objeto,
        Estado.BORRADOR,
        Estado.ENVIADO,
        Estado.APROBADO,
        mensaje=_("El presupuesto ya está cerrado."),
    )

    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError(
            {"motivo_cancelacion": _("Indicá el motivo de la cancelación.")}
        )

    if ordenes_activas(objeto).exists():
        raise ValidationError(
            {
                "estado": _(
                    "Tiene una orden de trabajo activa: cancelá "
                    "primero la OT."
                )
            }
        )

    objeto.estado = Estado.CANCELADO
    objeto.fecha_cancelacion = timezone.now()
    objeto.usuario_cancelacion = usuario
    objeto.motivo_cancelacion = motivo

    return _guardar(
        objeto,
        ("estado", "fecha_cancelacion", "usuario_cancelacion", "motivo_cancelacion"),
    )


# ======================================================
# GENERAR OT
# ======================================================

@transaction.atomic
def generar_orden_trabajo(*, presupuesto, usuario):
    """
    Crea la OT de un presupuesto aprobado.

    El tipo de OT es el tipo de trabajo (instalación,
    desinstalación o reinstalación). La OT hereda el envío y la
    aprobación del presupuesto, y su responsable es quien la genera.
    """

    from apps.orden_trabajo.models import OrdenTrabajo

    objeto = _bloquear(presupuesto)

    _exigir_estado(
        objeto,
        Estado.APROBADO,
        mensaje=_("Solo se genera la OT de un presupuesto aprobado."),
    )

    if ordenes_activas(objeto).exists():
        raise ValidationError(
            {"estado": _("El presupuesto ya tiene una orden de trabajo activa.")}
        )

    titulo = f"Telecom {objeto.get_tipo_trabajo_display().lower()}"
    if objeto.codigo_wo:
        titulo += f" - WO {objeto.codigo_wo}"

    descripcion = "\n".join(
        parte
        for parte in (
            f"Presupuesto {objeto.codigo}. Sitio: {objeto.sitio_obra}.",
            objeto.observaciones.strip(),
        )
        if parte
    )

    # Presupuestos aprobados antes de este circuito no tienen
    # envío ni respuesta registrados: se completan con lo que hay.
    fecha_envio = objeto.fecha_envio or objeto.fecha_respuesta or timezone.now()
    usuario_envio = objeto.usuario_envio or usuario
    fecha_aceptacion = objeto.fecha_respuesta or fecha_envio
    usuario_aceptacion = objeto.usuario_respuesta or usuario

    orden = OrdenTrabajo(
        presupuesto_telecom=objeto,
        sucursal=objeto.sucursal,
        titulo=titulo[:MAX_TITLE_LENGTH],
        descripcion=descripcion,
        estado=EstadoOrdenTrabajoChoices.BORRADOR,
        prioridad=PrioridadOrdenTrabajoChoices.MEDIA,
        tipo=objeto.tipo_trabajo,
        responsable=usuario,
        fecha_recepcion_solicitud=fecha_envio,
        usuario_recepcion_solicitud=usuario_envio,
        fecha_envio_cliente=fecha_envio,
        usuario_envio_cliente=usuario_envio,
        estado_aceptacion=EstadoAceptacionOTChoices.ACEPTADA,
        fecha_aceptacion=fecha_aceptacion,
        usuario_aceptacion=usuario_aceptacion,
    )

    orden.full_clean()
    orden.save()

    return orden
