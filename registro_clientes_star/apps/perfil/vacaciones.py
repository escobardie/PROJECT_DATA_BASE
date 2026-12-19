"""
Vacaciones: cálculo según la antigüedad y operaciones sobre
períodos y solicitudes.

Ciclo: el período del año N se asigna el 1 de octubre de N y cubre
las vacaciones que empiezan entre el 1/10/N y el 30/9/N+1. El primer
período es el del año de ingreso a la empresa.

Días (art. 150 LCT, corridos, antigüedad al 31/12 del año N):
    hasta 5 años ............ 14 días
    más de 5 y hasta 10 ..... 21 días
    más de 10 y hasta 20 .... 28 días
    más de 20 ............... 35 días
Quien ingresó después del 30 de junio no llega a trabajar la mitad
del año: le corresponde un día por cada 20 días hábiles trabajados
(art. 153 LCT).

Los períodos forman una cadena: lo que queda sin tomar (descontando
lo pedido) pasa como "no gozado" al siguiente. Cada cambio vuelve a
calcular la cadena completa, así se puede cargar la historia desde
el ingreso en cualquier orden.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.common.dias_habiles import es_habil

from .models import Perfil, PeriodoVacaciones, SolicitudVacaciones

MES_INICIO = 10   # octubre

ESCALA = (       # (años de antigüedad que hay que superar, días)
    (20, 35),
    (10, 28),
    (5, 21),
)


# ======================================================
# CÁLCULO
# ======================================================

def sumar_anios(fecha: date, anios: int) -> date:
    try:
        return fecha.replace(year=fecha.year + anios)
    except ValueError:   # 29 de febrero
        return fecha.replace(year=fecha.year + anios, day=28)


def fecha_inicio_periodo(anio: int) -> date:
    return date(anio, MES_INICIO, 1)


def fecha_fin_periodo(anio: int) -> date:
    return date(anio + 1, MES_INICIO, 1) - timedelta(days=1)


def anio_de_fecha(fecha: date) -> int:
    """Período al que se imputa una vacación que empieza en ``fecha``."""
    return fecha.year if fecha.month >= MES_INICIO else fecha.year - 1


def anio_vigente(hoy: date | None = None) -> int:
    """El último período que ya se asignó (desde octubre)."""
    return anio_de_fecha(hoy or timezone.localdate())


def primer_anio(fecha_ingreso: date) -> int:
    return fecha_ingreso.year


def antiguedad_anios(fecha_ingreso: date, al: date) -> int:
    if not fecha_ingreso or fecha_ingreso > al:
        return 0
    anios = al.year - fecha_ingreso.year
    if (al.month, al.day) < (fecha_ingreso.month, fecha_ingreso.day):
        anios -= 1
    return anios


def dias_por_antiguedad(fecha_ingreso: date, anio: int) -> int:
    """Días corridos que corresponden en el período ``anio``."""

    corte = date(anio, 12, 31)

    if not fecha_ingreso or fecha_ingreso > corte:
        return 0

    if fecha_ingreso > date(anio, 6, 30):
        habiles = sum(
            1 for n in range((corte - fecha_ingreso).days + 1)
            if es_habil(fecha_ingreso + timedelta(days=n))
        )
        return habiles // 20

    for supera, dias in ESCALA:
        # "Más de N años": hay que pasar los N años cumplidos al 31/12.
        if sumar_anios(fecha_ingreso, supera) < corte:
            return dias

    return 14


def semanas_y_dias(dias: int) -> str:
    """14 → "2 semanas"; 10 → "1 semana y 3 días"."""

    if dias <= 0:
        return "0 días"

    semanas, resto = divmod(dias, 7)
    partes = []
    if semanas:
        partes.append(f"{semanas} semana{'s' if semanas != 1 else ''}")
    if resto:
        partes.append(f"{resto} día{'s' if resto != 1 else ''}")
    return " y ".join(partes)


def _fecha_ingreso(usuario):
    perfil = Perfil.objects.filter(usuario=usuario).first()
    return perfil.fecha_ingreso if perfil else None


# ======================================================
# CADENA DE PERÍODOS
# ======================================================

def recalcular(usuario):
    """
    Recalcula, en orden, los días de cada período (según la
    antigüedad), lo no gozado que arrastra del anterior y cuál
    está vigente (el último).
    """

    ingreso = _fecha_ingreso(usuario)
    periodos = list(PeriodoVacaciones.objects.filter(usuario=usuario).order_by("anio"))
    arrastre = 0

    for indice, periodo in enumerate(periodos):
        if ingreso:
            periodo.antiguedad_anios = antiguedad_anios(ingreso, date(periodo.anio, 12, 31))
        # Los valores cargados a mano (admin) mandan sobre el cálculo.
        if periodo.dias_corresponden_manual is not None:
            periodo.dias_corresponden = periodo.dias_corresponden_manual
        elif ingreso:
            periodo.dias_corresponden = dias_por_antiguedad(ingreso, periodo.anio)
        periodo.dias_no_gozados = (
            periodo.dias_no_gozados_manual if periodo.dias_no_gozados_manual is not None else arrastre
        )
        periodo.cerrado = indice < len(periodos) - 1
        periodo.save(update_fields=[
            "dias_corresponden", "antiguedad_anios", "dias_no_gozados", "cerrado", "updated_at",
        ])
        arrastre = max(periodo.dias_disponibles(), 0)

    return periodos


def validar_saldos(usuario):
    """Ningún período puede quedar con más días tomados o pedidos que los que tiene."""

    for periodo in PeriodoVacaciones.objects.filter(usuario=usuario).order_by("anio"):
        if periodo.dias_disponibles() < 0:
            raise ValidationError(
                f"No alcanzan los días: el período {periodo.anio} quedaría con "
                f"{periodo.dias_disponibles()} días."
            )


def faltantes(usuario) -> list[int]:
    """Años desde el ingreso hasta el vigente que todavía no tienen período."""

    ingreso = _fecha_ingreso(usuario)
    if not ingreso:
        return []

    existentes = set(PeriodoVacaciones.objects.filter(usuario=usuario).values_list("anio", flat=True))
    return [a for a in range(primer_anio(ingreso), anio_vigente() + 1) if a not in existentes]


@transaction.atomic
def generar_periodos(usuario, hasta: int, por) -> list[PeriodoVacaciones]:
    """
    Crea los períodos que falten desde el año de ingreso hasta
    ``hasta`` (incluido) y recalcula la cadena. Devuelve los creados.
    """

    ingreso = _fecha_ingreso(usuario)

    if not ingreso:
        raise ValidationError("Falta la fecha de alta en la empresa.")

    if hasta > anio_vigente():
        raise ValidationError(
            f"El período {hasta} se asigna a partir del {fecha_inicio_periodo(hasta):%d/%m/%Y}."
        )

    if hasta < primer_anio(ingreso):
        raise ValidationError(f"Ingresó en {ingreso.year}: no tiene período {hasta}.")

    # Bloquea al usuario mientras se arma su cadena.
    list(PeriodoVacaciones.objects.select_for_update().filter(usuario=usuario))
    existentes = set(PeriodoVacaciones.objects.filter(usuario=usuario).values_list("anio", flat=True))

    creados = [
        PeriodoVacaciones.objects.create(
            usuario=usuario,
            anio=anio,
            fecha_inicio=fecha_inicio_periodo(anio),
            dias_corresponden=dias_por_antiguedad(ingreso, anio),
            creado_por=por,
        )
        for anio in range(primer_anio(ingreso), hasta + 1)
        if anio not in existentes
    ]

    recalcular(usuario)
    return creados


def abrir_periodo(usuario, anio: int, por) -> PeriodoVacaciones:
    """Abre el período ``anio`` (y los anteriores que falten desde el ingreso)."""

    if PeriodoVacaciones.objects.filter(usuario=usuario, anio=anio).exists():
        raise ValidationError(f"El período {anio} ya está abierto.")

    generar_periodos(usuario, anio, por)
    return PeriodoVacaciones.objects.get(usuario=usuario, anio=anio)


def abrir_periodo_para_todos(usuarios, anio: int, por) -> dict:
    """Abre ``anio`` para cada usuario que se pueda; devuelve lo ocurrido."""

    resultado = {"abiertos": 0, "ya_tenian": 0, "sin_fecha_ingreso": 0, "otros": []}

    for usuario in usuarios:
        try:
            periodo = abrir_periodo(usuario, anio, por)
            resultado["abiertos"] += 1

            from apps.notificaciones import eventos

            eventos.periodo_abierto(periodo)
        except ValidationError as error:
            mensaje = " ".join(error.messages)
            if "ya está abierto" in mensaje:
                resultado["ya_tenian"] += 1
            elif "fecha de alta" in mensaje:
                resultado["sin_fecha_ingreso"] += 1
            else:
                resultado["otros"].append(f"{usuario.get_full_name() or usuario.email}: {mensaje}")

    return resultado


@transaction.atomic
def ajustar_periodo(periodo, dias_ajuste, observaciones):
    """Suma o resta días a mano (por ejemplo, días otorgados de más o un acuerdo)."""

    periodo.dias_ajuste = dias_ajuste
    periodo.observaciones = observaciones
    periodo.save(update_fields=["dias_ajuste", "observaciones", "updated_at"])

    recalcular(periodo.usuario)
    validar_saldos(periodo.usuario)


def periodo_vigente(usuario) -> PeriodoVacaciones | None:
    return PeriodoVacaciones.objects.filter(usuario=usuario).order_by("-anio").first()


# Nombre anterior.
periodo_abierto = periodo_vigente


# ======================================================
# CONSULTAS
# ======================================================

@dataclass
class Resumen:
    periodo: PeriodoVacaciones | None
    corresponden: int = 0
    no_gozados: int = 0
    ajuste: int = 0
    totales: int = 0
    tomados: int = 0
    pedidos: int = 0
    restantes: int = 0
    disponibles: int = 0

    @property
    def semanas_corresponden(self):
        return semanas_y_dias(self.corresponden)

    @property
    def semanas_restantes(self):
        return semanas_y_dias(self.restantes)

    @property
    def semanas_totales(self):
        return semanas_y_dias(self.totales)


def resumen(usuario) -> Resumen:
    periodo = periodo_vigente(usuario)
    if periodo is None:
        return Resumen(periodo=None)

    tomados = periodo.dias_tomados()
    pedidos = periodo.dias_pedidos()
    return Resumen(
        periodo=periodo,
        corresponden=periodo.dias_corresponden,
        no_gozados=periodo.dias_no_gozados,
        ajuste=periodo.dias_ajuste,
        totales=periodo.dias_totales,
        tomados=tomados,
        pedidos=pedidos,
        restantes=periodo.dias_totales - tomados,
        disponibles=periodo.dias_totales - tomados - pedidos,
    )


def de_vacaciones_hoy(usuario, hoy: date | None = None) -> SolicitudVacaciones | None:
    hoy = hoy or timezone.localdate()
    return SolicitudVacaciones.objects.filter(
        usuario=usuario,
        estado=SolicitudVacaciones.Estado.APROBADA,
        fecha_desde__lte=hoy,
        fecha_hasta__gte=hoy,
    ).first()


# ======================================================
# SOLICITUDES
# ======================================================

def _superpuestas(usuario, desde, hasta, excluir=None):
    consulta = SolicitudVacaciones.objects.filter(
        usuario=usuario,
        estado__in=(SolicitudVacaciones.Estado.PENDIENTE, SolicitudVacaciones.Estado.APROBADA),
        fecha_desde__lte=hasta,
        fecha_hasta__gte=desde,
    )
    if excluir is not None:
        consulta = consulta.exclude(pk=excluir.pk)
    return consulta.exists()


@transaction.atomic
def solicitar(usuario, desde, hasta, comentario, por, asignar=False) -> SolicitudVacaciones:
    """
    El empleado pide vacaciones (quedan pendientes). Con ``asignar``,
    quien gestiona al personal las carga ya asignadas, también con
    fechas pasadas para completar la historia.

    Se imputan al período del día en que empiezan.
    """

    if hasta < desde:
        raise ValidationError("La fecha hasta no puede ser anterior a la fecha desde.")

    if not asignar and desde < timezone.localdate():
        raise ValidationError("No se pueden pedir vacaciones con fecha pasada.")

    anio = anio_de_fecha(desde)
    periodo = (
        PeriodoVacaciones.objects.select_for_update()
        .filter(usuario=usuario, anio=anio)
        .first()
    )
    if periodo is None:
        ingreso = _fecha_ingreso(usuario)
        if ingreso and anio < primer_anio(ingreso):
            raise ValidationError(f"Esas fechas son anteriores a su ingreso ({ingreso:%d/%m/%Y}).")
        raise ValidationError(
            f"Esas fechas corresponden al período {anio} "
            f"({fecha_inicio_periodo(anio):%d/%m/%Y} al {fecha_fin_periodo(anio):%d/%m/%Y}), "
            "que todavía no está abierto."
        )

    if _superpuestas(usuario, desde, hasta):
        raise ValidationError("Ya hay vacaciones pedidas o asignadas en esas fechas.")

    from .licencias import superpuestas as licencias_superpuestas

    if licencias_superpuestas(usuario, desde, hasta).exists():
        raise ValidationError("Esas fechas se cruzan con una licencia pedida o aprobada.")

    dias = (hasta - desde).days + 1
    disponibles = periodo.dias_disponibles()
    if dias > disponibles:
        raise ValidationError(
            f"Son {dias} días y en el período {periodo.anio} quedan {disponibles} disponibles."
        )

    ahora = timezone.now()
    solicitud = SolicitudVacaciones.objects.create(
        usuario=usuario,
        periodo=periodo,
        fecha_desde=desde,
        fecha_hasta=hasta,
        dias=dias,
        comentario=comentario,
        solicitada_por=por,
        estado=SolicitudVacaciones.Estado.APROBADA if asignar else SolicitudVacaciones.Estado.PENDIENTE,
        respondida_por=por if asignar else None,
        fecha_respuesta=ahora if asignar else None,
    )

    recalcular(usuario)
    validar_saldos(usuario)

    from apps.notificaciones import eventos

    if asignar:
        eventos.vacaciones_respondidas(solicitud, por=por)
    else:
        eventos.vacaciones_pedidas(solicitud)
    return solicitud


def _responder(solicitud, estado, por, respuesta=""):
    solicitud.estado = estado
    solicitud.respondida_por = por
    solicitud.fecha_respuesta = timezone.now()
    solicitud.respuesta = respuesta
    solicitud.save()
    recalcular(solicitud.usuario)


@transaction.atomic
def aprobar(solicitud, por, respuesta=""):
    solicitud = SolicitudVacaciones.objects.select_for_update().get(pk=solicitud.pk)

    if solicitud.estado != SolicitudVacaciones.Estado.PENDIENTE:
        raise ValidationError("Sólo se pueden asignar solicitudes pendientes.")

    _responder(solicitud, SolicitudVacaciones.Estado.APROBADA, por, respuesta)
    validar_saldos(solicitud.usuario)

    from apps.notificaciones import eventos

    eventos.vacaciones_respondidas(solicitud, por=por)
    return solicitud


@transaction.atomic
def rechazar(solicitud, por, respuesta):
    solicitud = SolicitudVacaciones.objects.select_for_update().get(pk=solicitud.pk)

    if solicitud.estado != SolicitudVacaciones.Estado.PENDIENTE:
        raise ValidationError("Sólo se pueden rechazar solicitudes pendientes.")

    if not (respuesta or "").strip():
        raise ValidationError("Indicá el motivo del rechazo.")

    _responder(solicitud, SolicitudVacaciones.Estado.RECHAZADA, por, respuesta.strip())

    from apps.notificaciones import eventos

    eventos.vacaciones_respondidas(solicitud, por=por)
    return solicitud


@transaction.atomic
def cancelar(solicitud, por, gestiona=False):
    """
    El empleado cancela lo que pidió (si sigue pendiente); quien
    gestiona puede cancelar también una asignada, y los días vuelven
    a su período (y a los siguientes por la cadena).
    """

    solicitud = SolicitudVacaciones.objects.select_for_update().get(pk=solicitud.pk)

    permitidos = [SolicitudVacaciones.Estado.PENDIENTE]
    if gestiona:
        permitidos.append(SolicitudVacaciones.Estado.APROBADA)

    if solicitud.estado not in permitidos:
        raise ValidationError("Esta solicitud ya no se puede cancelar.")

    if not gestiona and solicitud.usuario_id != por.pk:
        raise ValidationError("Sólo podés cancelar tus propias solicitudes.")

    _responder(solicitud, SolicitudVacaciones.Estado.CANCELADA, por, solicitud.respuesta)
    return solicitud


# ======================================================
# SIMULACIÓN (validar un cambio antes de guardarlo)
# ======================================================

class _Deshacer(Exception):
    pass


def simular(funcion) -> ValidationError | None:
    """
    Ejecuta ``funcion`` dentro de una transacción que siempre se
    deshace. Devuelve el ValidationError que haya levantado, o None
    si el cambio deja todos los saldos en orden.
    """

    try:
        with transaction.atomic():
            funcion()
            raise _Deshacer
    except _Deshacer:
        return None
    except ValidationError as error:
        return error
