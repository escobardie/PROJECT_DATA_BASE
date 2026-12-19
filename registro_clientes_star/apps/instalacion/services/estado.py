"""
Servicios relacionados con el ciclo de vida
de las instalaciones.

Centraliza:

- programación;
- inicio;
- finalización;
- cancelación;
- conformidad del cliente.

Las operaciones se ejecutan dentro de transacciones
atómicas y respetan las validaciones del modelo.

Regla general para fechas:

1. fecha proporcionada explícitamente;
2. fecha previamente cargada;
3. fecha actual del sistema.

Para DateTimeField se utiliza timezone.now().
Para DateField se utiliza timezone.localdate().

La fecha representa cuándo ocurrió el evento.

Cuando existe un campo usuario_*,
ese campo representa quién registró formalmente
el hito dentro del sistema.
"""

from datetime import date, datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.choices import (
    EstadoDispositivoInstaladoChoices,
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices,
)

from apps.instalacion.models import Instalacion
from apps.usuarios.models import Usuario


# ======================================================
# TRANSICIONES
# ======================================================

TRANSICIONES_ESTADO = {
    EstadoInstalacionChoices.PENDIENTE: {
        EstadoInstalacionChoices.PROGRAMADA,
        EstadoInstalacionChoices.EN_PROCESO,
        EstadoInstalacionChoices.CANCELADA,
    },

    EstadoInstalacionChoices.PROGRAMADA: {
        EstadoInstalacionChoices.EN_PROCESO,
        EstadoInstalacionChoices.CANCELADA,
    },

    EstadoInstalacionChoices.EN_PROCESO: {
        EstadoInstalacionChoices.FINALIZADA,
        EstadoInstalacionChoices.CANCELADA,
    },

    EstadoInstalacionChoices.FINALIZADA: set(),

    EstadoInstalacionChoices.CANCELADA: set(),
}


# ======================================================
# FUNCIONES PRIVADAS
# ======================================================

def _validar_instalacion_guardada(
    instalacion: Instalacion | None,
) -> None:
    """
    Valida que exista una instalación persistida.
    """

    if instalacion is None:
        raise ValueError(
            "Debe proporcionar una instalación válida."
        )

    if not instalacion.pk:
        raise ValueError(
            "La instalación debe estar guardada antes "
            "de ejecutar esta operación."
        )


def _validar_usuario(
    usuario: Usuario | None,
) -> None:
    """
    Valida el usuario que registra formalmente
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


def _bloquear_instalacion(
    instalacion: Instalacion,
) -> Instalacion:
    """
    Recupera y bloquea la instalación durante
    la transacción actual.
    """

    _validar_instalacion_guardada(
        instalacion
    )

    return (
        Instalacion.objects
        .select_for_update()
        .select_related(
            "orden_trabajo",
            "usuario_conformidad",
        )
        .get(
            pk=instalacion.pk,
        )
    )


def _validar_transicion(
    *,
    estado_actual: str,
    nuevo_estado: str,
) -> None:
    """
    Valida una transición del ciclo de vida.
    """

    if estado_actual == nuevo_estado:
        return

    estados_permitidos = (
        TRANSICIONES_ESTADO.get(
            estado_actual,
            set(),
        )
    )

    if nuevo_estado not in estados_permitidos:
        raise ValidationError(
            {
                "estado": _(
                    "No se puede cambiar la instalación de "
                    "%(actual)s a %(nuevo)s."
                )
                % {
                    "actual": estado_actual,
                    "nuevo": nuevo_estado,
                }
            }
        )


# ======================================================
# RESOLUCIÓN DE FECHAS
# ======================================================

def _resolver_fecha(
    *,
    fecha_nueva: date | None,
    fecha_existente: date | None,
) -> date:
    """
    Resuelve un DateField.

    Prioridad:

    1. fecha proporcionada explícitamente;
    2. fecha previamente cargada;
    3. fecha actual en la zona horaria activa.
    """

    return (
        fecha_nueva
        or fecha_existente
        or timezone.localdate()
    )


def _resolver_fecha_hora(
    *,
    fecha_nueva: datetime | None,
    fecha_existente: datetime | None,
) -> datetime:
    """
    Resuelve un DateTimeField.

    Prioridad:

    1. fecha proporcionada explícitamente;
    2. fecha previamente cargada;
    3. fecha/hora actual.
    """

    return (
        fecha_nueva
        or fecha_existente
        or timezone.now()
    )


# ======================================================
# GUARDADO
# ======================================================

def _validar_ot_en_proceso(instalacion: Instalacion) -> None:
    """
    La instalación es parte de la ejecución de su OT: solo se
    inicia o finaliza mientras la OT está en proceso (pausada,
    hay que reanudarla; cancelada o finalizada, no corresponde).
    """

    orden = instalacion.orden_trabajo

    if orden.estado != EstadoOrdenTrabajoChoices.EN_PROCESO:
        raise ValidationError(
            {
                "estado": _(
                    "La orden %(codigo)s está %(estado)s: la instalación "
                    "solo avanza con la orden en proceso."
                )
                % {
                    "codigo": orden.codigo,
                    "estado": orden.get_estado_display().lower(),
                }
            }
        )


def _validar_y_guardar(
    instalacion: Instalacion,
    *,
    campos: tuple[str, ...],
) -> Instalacion:
    """
    Ejecuta full_clean() y guarda únicamente
    los campos modificados.
    """

    instalacion.full_clean()

    instalacion.save(
        update_fields=campos,
    )

    return instalacion


# ======================================================
# VALIDACIÓN DE DISPOSITIVOS
# ======================================================

def _validar_dispositivos_para_finalizacion(
    instalacion: Instalacion,
) -> None:
    """
    Valida que los dispositivos físicos asociados
    estén correctamente registrados antes de finalizar
    la instalación.

    Reglas:

    - debe existir al menos un dispositivo;
    - todos deben tener ubicación;
    - todos deben tener un estado técnico definido.

    Los estados válidos son los definidos por
    EstadoDispositivoInstaladoChoices.
    """

    dispositivos = list(
        instalacion.dispositivos.all()
    )

    # ==================================================
    # EXISTENCIA
    # ==================================================

    if not dispositivos:
        raise ValidationError(
            {
                "dispositivos": _(
                    "La instalación debe tener al menos "
                    "un dispositivo registrado antes "
                    "de poder finalizarse."
                )
            }
        )

    # ==================================================
    # UBICACIÓN
    # ==================================================

    sin_ubicacion = [
        dispositivo
        for dispositivo in dispositivos
        if not (
            dispositivo.ubicacion
            or ""
        ).strip()
    ]

    if sin_ubicacion:
        codigos = ", ".join(
            dispositivo.codigo
            for dispositivo in sin_ubicacion
        )

        raise ValidationError(
            {
                "dispositivos": _(
                    "Todos los dispositivos deben tener "
                    "una ubicación antes de finalizar "
                    "la instalación. "
                    "Dispositivos pendientes: %(codigos)s."
                )
                % {
                    "codigos": codigos,
                }
            }
        )

    # ==================================================
    # ESTADOS
    # ==================================================

    estados_validos = {
        choice.value
        for choice
        in EstadoDispositivoInstaladoChoices
    }

    estado_invalido = [
        dispositivo
        for dispositivo in dispositivos
        if dispositivo.estado not in estados_validos
    ]

    if estado_invalido:
        codigos = ", ".join(
            dispositivo.codigo
            for dispositivo in estado_invalido
        )

        raise ValidationError(
            {
                "dispositivos": _(
                    "Existen dispositivos con un estado "
                    "técnico inválido. "
                    "Dispositivos: %(codigos)s."
                )
                % {
                    "codigos": codigos,
                }
            }
        )


# ======================================================
# VALIDACIÓN DE TÉCNICOS
# ======================================================

def _validar_tecnicos_para_finalizacion(
    instalacion: Instalacion,
) -> None:
    """
    Valida la asignación técnica antes de finalizar
    una instalación.

    Reglas:

    - debe existir al menos un técnico asignado;
    - debe existir exactamente un responsable principal.

    Los técnicos se toman de la orden de trabajo.
    """

    tecnicos = instalacion.tecnicos_asignados

    if not tecnicos.exists():
        raise ValidationError(
            {
                "tecnicos": _(
                    "La instalación debe tener al menos "
                    "un técnico asignado antes de finalizarse."
                )
            }
        )

    cantidad_responsables = (
        tecnicos
        .filter(
            es_principal=True,
        )
        .count()
    )

    if cantidad_responsables == 0:
        raise ValidationError(
            {
                "tecnicos": _(
                    "Debe asignar un técnico responsable "
                    "antes de finalizar la instalación."
                )
            }
        )

    if cantidad_responsables > 1:
        raise ValidationError(
            {
                "tecnicos": _(
                    "La instalación no puede tener más "
                    "de un técnico responsable."
                )
            }
        )


# ======================================================
# PROGRAMACIÓN
# ======================================================

@transaction.atomic
def programar_instalacion(
    *,
    instalacion: Instalacion,
    fecha_programada: date | None = None,
    duracion_estimada: timedelta | None = None,
) -> Instalacion:
    """
    Programa una instalación existente.

    Prioridad de fecha:

    1. fecha indicada;
    2. fecha previamente guardada;
    3. fecha actual.
    """

    # ==================================================
    # BLOQUEAR INSTALACIÓN
    # ==================================================

    objeto = _bloquear_instalacion(
        instalacion
    )

    # ==================================================
    # VALIDAR TRANSICIÓN
    # ==================================================

    _validar_transicion(
        estado_actual=objeto.estado,
        nuevo_estado=(
            EstadoInstalacionChoices.PROGRAMADA
        ),
    )

    # ==================================================
    # RESOLVER FECHA
    # ==================================================

    objeto.fecha_programada = (
        _resolver_fecha(
            fecha_nueva=fecha_programada,
            fecha_existente=(
                objeto.fecha_programada
            ),
        )
    )

    # ==================================================
    # CAMPOS MODIFICADOS
    # ==================================================

    campos = [
        "fecha_programada",
        "estado",
    ]

    # ==================================================
    # DURACIÓN
    # ==================================================

    if duracion_estimada is not None:
        objeto.duracion_estimada = (
            duracion_estimada
        )

        campos.append(
            "duracion_estimada"
        )

    # ==================================================
    # ESTADO
    # ==================================================

    objeto.estado = (
        EstadoInstalacionChoices.PROGRAMADA
    )

    # ==================================================
    # VALIDAR Y GUARDAR
    # ==================================================

    return _validar_y_guardar(
        objeto,
        campos=tuple(
            campos
        ),
    )


# ======================================================
# INICIO
# ======================================================

@transaction.atomic
def iniciar_instalacion(
    *,
    instalacion: Instalacion,
    fecha: datetime | None = None,
) -> Instalacion:
    """
    Registra el inicio real de una instalación.

    Prioridad:

    1. fecha indicada;
    2. fecha previamente guardada;
    3. fecha/hora actual.
    """

    # ==================================================
    # BLOQUEAR INSTALACIÓN
    # ==================================================

    objeto = _bloquear_instalacion(
        instalacion
    )

    # ==================================================
    # VALIDAR TRANSICIÓN
    # ==================================================

    _validar_ot_en_proceso(
        objeto
    )

    _validar_transicion(
        estado_actual=objeto.estado,
        nuevo_estado=(
            EstadoInstalacionChoices.EN_PROCESO
        ),
    )

    # ==================================================
    # RESOLVER FECHA
    # ==================================================

    objeto.fecha_inicio = (
        _resolver_fecha_hora(
            fecha_nueva=fecha,
            fecha_existente=(
                objeto.fecha_inicio
            ),
        )
    )

    # ==================================================
    # ESTADO
    # ==================================================

    objeto.estado = (
        EstadoInstalacionChoices.EN_PROCESO
    )

    # ==================================================
    # VALIDAR Y GUARDAR
    # ==================================================

    return _validar_y_guardar(
        objeto,
        campos=(
            "fecha_inicio",
            "estado",
        ),
    )


# ======================================================
# FINALIZACIÓN
# ======================================================

@transaction.atomic
def finalizar_instalacion(
    *,
    instalacion: Instalacion,
    fecha: datetime | None = None,
) -> Instalacion:
    """
    Finaliza una instalación en ejecución.

    Prioridad:

    1. fecha indicada;
    2. fecha previamente guardada;
    3. fecha/hora actual.

    Antes de finalizar:

    - debe existir al menos un dispositivo;
    - cada dispositivo debe tener ubicación;
    - cada dispositivo debe tener un estado válido;
    - debe existir al menos un técnico;
    - debe existir exactamente un responsable.
    """

    # ==================================================
    # BLOQUEAR INSTALACIÓN
    # ==================================================

    objeto = _bloquear_instalacion(
        instalacion
    )

    # ==================================================
    # VALIDAR TRANSICIÓN
    # ==================================================

    _validar_ot_en_proceso(
        objeto
    )

    _validar_transicion(
        estado_actual=objeto.estado,
        nuevo_estado=(
            EstadoInstalacionChoices.FINALIZADA
        ),
    )

    # ==================================================
    # VALIDACIONES TÉCNICAS
    # ==================================================

    _validar_dispositivos_para_finalizacion(
        objeto
    )

    _validar_tecnicos_para_finalizacion(
        objeto
    )

    # ==================================================
    # RESOLVER FECHA
    # ==================================================

    objeto.fecha_finalizacion = (
        _resolver_fecha_hora(
            fecha_nueva=fecha,
            fecha_existente=(
                objeto.fecha_finalizacion
            ),
        )
    )

    # ==================================================
    # ESTADO
    # ==================================================

    objeto.estado = (
        EstadoInstalacionChoices.FINALIZADA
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
# CANCELACIÓN
# ======================================================

@transaction.atomic
def cancelar_instalacion(
    *,
    instalacion: Instalacion,
) -> Instalacion:
    """
    Cancela una instalación que todavía
    no fue finalizada.

    Actualmente no existe una fecha específica
    de cancelación, por lo que esta operación
    únicamente modifica el estado.
    """

    # ==================================================
    # BLOQUEAR INSTALACIÓN
    # ==================================================

    objeto = _bloquear_instalacion(
        instalacion
    )

    # ==================================================
    # VALIDAR TRANSICIÓN
    # ==================================================

    _validar_transicion(
        estado_actual=objeto.estado,
        nuevo_estado=(
            EstadoInstalacionChoices.CANCELADA
        ),
    )

    # ==================================================
    # ESTADO
    # ==================================================

    objeto.estado = (
        EstadoInstalacionChoices.CANCELADA
    )

    # ==================================================
    # VALIDAR Y GUARDAR
    # ==================================================

    return _validar_y_guardar(
        objeto,
        campos=(
            "estado",
        ),
    )


# ======================================================
# CONFORMIDAD
# ======================================================

@transaction.atomic
def registrar_conformidad_instalacion(
    *,
    instalacion: Instalacion,
    usuario: Usuario,
    recibido_por: str,
    fecha: datetime | None = None,
    observaciones: str = "",
    firma=None,
) -> Instalacion:
    """
    Registra formalmente la conformidad del cliente.

    ``firma``: imagen PNG opcional (archivo de Django) con la firma
    de quien recibe, hecha en la pantalla del celular.

    La instalación debe estar finalizada.

    Prioridad de fecha:

    1. fecha indicada;
    2. fecha previamente guardada;
    3. fecha/hora actual.

    fecha_conformidad indica cuándo ocurrió.

    usuario_conformidad indica quién registró
    formalmente el hito.

    La conformidad continúa siendo un hito posterior
    y no condiciona la finalización de la instalación.
    """

    # ==================================================
    # VALIDAR USUARIO
    # ==================================================

    _validar_usuario(
        usuario
    )

    # ==================================================
    # BLOQUEAR INSTALACIÓN
    # ==================================================

    objeto = _bloquear_instalacion(
        instalacion
    )

    # ==================================================
    # VALIDAR FINALIZACIÓN
    # ==================================================

    if not objeto.finalizada:
        raise ValidationError(
            {
                "fecha_conformidad": _(
                    "Debe finalizar la instalación antes "
                    "de registrar la conformidad."
                )
            }
        )

    # ==================================================
    # VALIDAR HITO PREVIO
    # ==================================================

    if objeto.usuario_conformidad_id:
        raise ValidationError(
            {
                "usuario_conformidad": _(
                    "La conformidad de esta instalación "
                    "ya fue registrada."
                )
            }
        )

    # ==================================================
    # VALIDAR RECIBIDO POR
    # ==================================================

    nombre = (
        recibido_por
        or ""
    ).strip()

    if not nombre:
        raise ValidationError(
            {
                "recibido_por": _(
                    "Debe indicar quién recibió "
                    "la instalación."
                )
            }
        )

    # ==================================================
    # REGISTRAR PERSONA
    # ==================================================

    objeto.recibido_por = (
        nombre
    )

    # ==================================================
    # RESOLVER FECHA
    # ==================================================

    objeto.fecha_conformidad = (
        _resolver_fecha_hora(
            fecha_nueva=fecha,
            fecha_existente=(
                objeto.fecha_conformidad
            ),
        )
    )

    # ==================================================
    # REGISTRAR USUARIO
    # ==================================================

    objeto.usuario_conformidad = (
        usuario
    )

    # ==================================================
    # OBSERVACIONES
    # ==================================================

    objeto.observaciones_conformidad = (
        observaciones
        or ""
    ).strip()

    # ==================================================
    # FIRMA
    # ==================================================

    campos = [
        "recibido_por",
        "fecha_conformidad",
        "usuario_conformidad",
        "observaciones_conformidad",
    ]
    if firma:
        objeto.firma_conformidad.save(
            f"firma-{objeto.codigo or objeto.pk}.png", firma, save=False,
        )
        campos.append("firma_conformidad")

    # ==================================================
    # VALIDAR Y GUARDAR
    # ==================================================

    return _validar_y_guardar(
        objeto,
        campos=tuple(campos),
    )


# ======================================================
# EXPORTACIONES
# ======================================================

__all__ = (
    "programar_instalacion",
    "iniciar_instalacion",
    "finalizar_instalacion",
    "cancelar_instalacion",
    "registrar_conformidad_instalacion",
)