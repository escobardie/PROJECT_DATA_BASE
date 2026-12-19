"""
Disponibilidad del personal para asignarle trabajo.

Un técnico no está disponible en una fecha si:

- tiene vacaciones asignadas o una licencia aprobada que la incluye, o
- su estado laboral es licencia, suspendido o baja (es el estado
  actual: no tiene fechas, así que vale para cualquier día).

Las vacaciones pedidas y todavía sin respuesta no bloquean.
"""

from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Licencia, Perfil, SolicitudVacaciones

ESTADOS_NO_DISPONIBLES = {
    Perfil.Estado.LICENCIA: "está de licencia",
    Perfil.Estado.SUSPENDIDO: "está suspendido",
    Perfil.Estado.BAJA: "está dado de baja",
}


def inicio_del_dia(dia: date) -> datetime:
    """
    00:00 hora local de ese día. Los filtros por día sobre campos con
    hora se hacen con rangos (no con __date), porque __date depende de
    las tablas de zonas horarias de MySQL y sin ellas devuelve vacío.
    """
    return timezone.make_aware(datetime.combine(dia, time.min))


def _fecha(valor) -> date | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return timezone.localtime(valor).date() if timezone.is_aware(valor) else valor.date()
    return valor


def vacaciones_en(usuario, desde: date, hasta: date | None = None):
    """Vacaciones asignadas que se cruzan con [desde, hasta]."""
    return SolicitudVacaciones.objects.filter(
        usuario=usuario,
        estado=SolicitudVacaciones.Estado.APROBADA,
        fecha_desde__lte=hasta or desde,
        fecha_hasta__gte=desde,
    ).order_by("fecha_desde")


def licencias_en(usuario, desde: date, hasta: date | None = None):
    """Licencias aprobadas que se cruzan con [desde, hasta]."""
    return Licencia.objects.filter(
        usuario=usuario,
        estado=Licencia.Estado.APROBADA,
        fecha_desde__lte=hasta or desde,
        fecha_hasta__gte=desde,
    ).order_by("fecha_desde")


def motivo_no_disponible(usuario, fecha) -> str | None:
    """
    Por qué el usuario no puede trabajar ese día, o None si puede.
    """

    fecha = _fecha(fecha)
    if fecha is None:
        return None

    perfil = Perfil.objects.filter(usuario=usuario).only("estado").first()
    if perfil and perfil.estado in ESTADOS_NO_DISPONIBLES:
        return ESTADOS_NO_DISPONIBLES[perfil.estado]

    vacaciones = vacaciones_en(usuario, fecha).first()
    if vacaciones:
        return (
            f"está de vacaciones del {vacaciones.fecha_desde:%d/%m/%Y} "
            f"al {vacaciones.fecha_hasta:%d/%m/%Y}"
        )

    licencia = licencias_en(usuario, fecha).first()
    if licencia:
        return (
            f"está de licencia ({licencia.get_tipo_display().lower()}) del "
            f"{licencia.fecha_desde:%d/%m/%Y} al {licencia.fecha_hasta:%d/%m/%Y}"
        )

    return None


def validar_disponible(usuario, fecha, campo="tecnico") -> None:
    motivo = motivo_no_disponible(usuario, fecha)
    if motivo:
        nombre = usuario.get_full_name() or usuario.email
        raise ValidationError(
            {campo: f"{nombre} {motivo}: no se le puede asignar trabajo el {_fecha(fecha):%d/%m/%Y}."}
        )


def validar_equipo_disponible(tecnicos, fecha, campo="fecha_programada") -> None:
    """Todos los técnicos deben estar disponibles en la fecha."""

    fecha = _fecha(fecha)
    if fecha is None:
        return

    errores = []
    for tecnico in tecnicos:
        motivo = motivo_no_disponible(tecnico, fecha)
        if motivo:
            errores.append(f"{tecnico.get_full_name() or tecnico.email} {motivo}")

    if errores:
        raise ValidationError(
            {campo: f"No se puede programar para el {fecha:%d/%m/%Y}: " + "; ".join(errores) + "."}
        )


def ordenes_en_vacaciones(usuario, desde: date, hasta: date):
    """
    OT abiertas del técnico programadas entre esas fechas
    (para avisar al asignarle vacaciones).
    """

    from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
    from apps.orden_trabajo.models import OrdenTrabajo

    return (
        OrdenTrabajo.objects.filter(
            tecnicos__tecnico=usuario,
            tecnicos__is_active=True,
            estado__in=(EstadoOT.PENDIENTE, EstadoOT.PROGRAMADA, EstadoOT.PAUSADA),
            fecha_programada__gte=inicio_del_dia(desde),
            fecha_programada__lt=inicio_del_dia(hasta + timedelta(days=1)),
        )
        .distinct()
        .order_by("fecha_programada")
    )


def asignaciones_no_disponibles(desde: date | None = None):
    """
    Asignaciones activas de OT abiertas, programadas desde hoy, cuyo
    técnico no estará disponible ese día (vacaciones asignadas o
    estado laboral que no le permite trabajar).
    """

    from django.db.models import Q

    from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
    from apps.orden_trabajo.models import OrdenTrabajoTecnico

    desde = desde or timezone.localdate()

    # Vacaciones asignadas y licencias aprobadas que todavía no
    # terminaron, por técnico.
    vacaciones = {}
    for v in [
        *SolicitudVacaciones.objects.filter(estado=SolicitudVacaciones.Estado.APROBADA, fecha_hasta__gte=desde),
        *Licencia.objects.filter(estado=Licencia.Estado.APROBADA, fecha_hasta__gte=desde),
    ]:
        vacaciones.setdefault(v.usuario_id, []).append(v)

    candidatas = (
        OrdenTrabajoTecnico.objects.filter(
            is_active=True,
            orden_trabajo__estado__in=(EstadoOT.PENDIENTE, EstadoOT.PROGRAMADA),
            orden_trabajo__fecha_programada__gte=inicio_del_dia(desde),
        )
        .filter(Q(tecnico_id__in=list(vacaciones)) | Q(tecnico__perfil__estado__in=list(ESTADOS_NO_DISPONIBLES)))
        .select_related("tecnico", "tecnico__perfil", "orden_trabajo")
        .order_by("orden_trabajo__fecha_programada")
    )

    resultado = []
    for asignacion in candidatas:
        dia = timezone.localtime(asignacion.orden_trabajo.fecha_programada).date()
        perfil = getattr(asignacion.tecnico, "perfil", None)
        if (perfil and perfil.estado in ESTADOS_NO_DISPONIBLES) or any(
            v.fecha_desde <= dia <= v.fecha_hasta for v in vacaciones.get(asignacion.tecnico_id, [])
        ):
            resultado.append(asignacion)
    return resultado


def aviso_ordenes_en_vacaciones(usuario, desde: date, hasta: date) -> str:
    """Texto de aviso si el técnico tiene OT en esas fechas ("" si no)."""

    ordenes = list(ordenes_en_vacaciones(usuario, desde, hasta)[:20])
    if not ordenes:
        return ""

    codigos = ", ".join(
        f"{ot.codigo} ({timezone.localtime(ot.fecha_programada):%d/%m})" for ot in ordenes
    )
    cantidad = len(ordenes)
    return (
        f"Atención: {usuario.get_full_name() or usuario.email} tiene {cantidad} "
        f"OT programada{'s' if cantidad != 1 else ''} en esas fechas que hay que reasignar o reprogramar: {codigos}."
    )
