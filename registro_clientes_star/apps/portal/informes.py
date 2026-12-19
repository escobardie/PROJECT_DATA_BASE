"""
Informes mensuales para gerencia:

- Técnicos: qué hizo cada uno en el mes (OT finalizadas, atrasos,
  duración, seguimientos, conformidades) y cuántos días faltó.
- Ausencias: vacaciones y licencias aprobadas que caen en el mes,
  para pasar a liquidación de sueldos.
"""

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.instalacion.models import Instalacion
from apps.orden_trabajo.models import OrdenTrabajo, OrdenTrabajoSeguimiento, OrdenTrabajoTecnico
from apps.orden_trabajo.services.tramos import horas_de
from apps.perfil.models import Licencia, SolicitudVacaciones
from apps.perfil.permisos import personal_queryset

from .tecnicos import tecnicos as tecnicos_activos

NOMBRES_MESES = (
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
    "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
)


# ======================================================
# MES
# ======================================================

@dataclass(frozen=True)
class Mes:
    anio: int
    numero: int

    @classmethod
    def desde_texto(cls, valor: str, por_defecto: date | None = None) -> "Mes":
        """"2026-11" -> Mes(2026, 11). Si no se entiende, el mes actual."""
        try:
            anio, numero = (int(parte) for parte in (valor or "").split("-"))
            date(anio, numero, 1)
            return cls(anio, numero)
        except (ValueError, TypeError):
            hoy = por_defecto or timezone.localdate()
            return cls(hoy.year, hoy.month)

    @property
    def primero(self) -> date:
        return date(self.anio, self.numero, 1)

    @property
    def ultimo(self) -> date:
        return date(self.anio, self.numero, monthrange(self.anio, self.numero)[1])

    @property
    def desde(self) -> datetime:
        return timezone.make_aware(datetime.combine(self.primero, time.min))

    @property
    def hasta(self) -> datetime:
        """Exclusivo: 00:00 del primer día del mes siguiente."""
        return timezone.make_aware(datetime.combine(self.ultimo + timedelta(days=1), time.min))

    @property
    def clave(self) -> str:
        return f"{self.anio}-{self.numero:02d}"

    @property
    def nombre(self) -> str:
        return f"{NOMBRES_MESES[self.numero - 1]} {self.anio}"

    @property
    def anterior(self) -> "Mes":
        dia = self.primero - timedelta(days=1)
        return Mes(dia.year, dia.month)

    @property
    def siguiente(self) -> "Mes":
        dia = self.ultimo + timedelta(days=1)
        return Mes(dia.year, dia.month)


def dias_en_el_mes(desde: date, hasta: date, mes: Mes) -> int:
    inicio, fin = max(desde, mes.primero), min(hasta, mes.ultimo)
    return max((fin - inicio).days + 1, 0)


# ======================================================
# TÉCNICOS
# ======================================================

@dataclass
class FilaInforme:
    tecnico: object
    finalizadas: int = 0
    con_atraso: int = 0
    dias_de_atraso: int = 0
    horas: float = 0.0          # horas trabajadas (sin pausas) de las OT finalizadas
    con_duracion: int = 0
    estimadas: int = 0          # OT viejas sin tramos: inicio a fin, pausas incluidas
    asignadas: int = 0
    seguimientos: int = 0
    conformidades: int = 0
    dias_vacaciones: int = 0
    dias_licencia: int = 0

    @property
    def nombre(self):
        return self.tecnico.get_full_name() or self.tecnico.email

    @property
    def a_tiempo(self):
        return self.finalizadas - self.con_atraso

    @property
    def porcentaje_a_tiempo(self):
        return round(100 * self.a_tiempo / self.finalizadas) if self.finalizadas else None

    @property
    def atraso_promedio(self):
        return round(self.dias_de_atraso / self.con_atraso, 1) if self.con_atraso else None

    @property
    def duracion_promedio(self):
        """Horas trabajadas promedio por OT (sin pausas)."""
        return round(self.horas / self.con_duracion, 1) if self.con_duracion else None

    @property
    def horas_redondeadas(self):
        return round(self.horas, 1)

    @property
    def dias_ausente(self):
        return self.dias_vacaciones + self.dias_licencia


def _dias_ausente(modelo, estado, usuarios, mes):
    resultado = {}
    for registro in modelo.objects.filter(
        usuario__in=usuarios, estado=estado,
        fecha_desde__lte=mes.ultimo, fecha_hasta__gte=mes.primero,
    ):
        resultado[registro.usuario_id] = (
            resultado.get(registro.usuario_id, 0)
            + dias_en_el_mes(registro.fecha_desde, registro.fecha_hasta, mes)
        )
    return resultado


def informe_tecnicos(mes: Mes) -> list[FilaInforme]:
    equipo = list(tecnicos_activos())
    filas = {t.pk: FilaInforme(t) for t in equipo}

    # OT finalizadas en el mes, por cada técnico activo en ellas.
    asignaciones = (
        OrdenTrabajoTecnico.objects.filter(
            tecnico__in=equipo, is_active=True,
            orden_trabajo__estado=EstadoOT.FINALIZADA,
            orden_trabajo__fecha_finalizacion__gte=mes.desde,
            orden_trabajo__fecha_finalizacion__lt=mes.hasta,
        )
        .select_related("orden_trabajo")
        .prefetch_related("orden_trabajo__tramos")
    )
    for asignacion in asignaciones:
        fila, orden = filas[asignacion.tecnico_id], asignacion.orden_trabajo
        fila.finalizadas += 1
        if orden.fecha_programada and orden.fecha_inicio:
            atraso = (
                timezone.localtime(orden.fecha_inicio).date()
                - timezone.localtime(orden.fecha_programada).date()
            ).days
            if atraso > 0:
                fila.con_atraso += 1
                fila.dias_de_atraso += atraso
        horas = horas_de(orden, list(orden.tramos.all()))
        if horas and horas.segundos > 0:
            fila.horas += horas.segundos / 3600
            fila.con_duracion += 1
            fila.estimadas += horas.estimadas

    for asignacion in OrdenTrabajoTecnico.objects.filter(
        tecnico__in=equipo, fecha_asignacion__gte=mes.desde, fecha_asignacion__lt=mes.hasta,
    ).only("tecnico_id"):
        filas[asignacion.tecnico_id].asignadas += 1

    for seguimiento in OrdenTrabajoSeguimiento.objects.filter(
        usuario__in=equipo, is_active=True,
        fecha_seguimiento__gte=mes.desde, fecha_seguimiento__lt=mes.hasta,
    ).only("usuario_id"):
        filas[seguimiento.usuario_id].seguimientos += 1

    for instalacion in Instalacion.objects.filter(
        usuario_conformidad__in=equipo,
        fecha_conformidad__gte=mes.desde, fecha_conformidad__lt=mes.hasta,
    ).only("usuario_conformidad_id"):
        filas[instalacion.usuario_conformidad_id].conformidades += 1

    for pk, dias in _dias_ausente(SolicitudVacaciones, SolicitudVacaciones.Estado.APROBADA, equipo, mes).items():
        filas[pk].dias_vacaciones = dias
    for pk, dias in _dias_ausente(Licencia, Licencia.Estado.APROBADA, equipo, mes).items():
        filas[pk].dias_licencia = dias

    return sorted(filas.values(), key=lambda f: (-f.finalizadas, f.nombre.lower()))


def totales_tecnicos(filas: list[FilaInforme]) -> FilaInforme:
    total = FilaInforme(tecnico=None)
    for f in filas:
        for campo in (
            "finalizadas", "con_atraso", "dias_de_atraso", "horas", "con_duracion", "estimadas", "asignadas",
            "seguimientos", "conformidades", "dias_vacaciones", "dias_licencia",
        ):
            setattr(total, campo, getattr(total, campo) + getattr(f, campo))
    return total


COLUMNAS_TECNICOS = [
    ("Técnico", lambda f: f.nombre),
    ("OT finalizadas", lambda f: f.finalizadas),
    ("A tiempo", lambda f: f.a_tiempo),
    ("Con atraso", lambda f: f.con_atraso),
    ("% a tiempo", lambda f: f.porcentaje_a_tiempo),
    ("Atraso promedio (días)", lambda f: f.atraso_promedio),
    ("Horas trabajadas", lambda f: f.horas_redondeadas if f.con_duracion else None),
    ("Horas por OT (promedio)", lambda f: f.duracion_promedio),
    ("OT asignadas en el mes", lambda f: f.asignadas),
    ("Seguimientos", lambda f: f.seguimientos),
    ("Conformidades", lambda f: f.conformidades),
    ("Días de vacaciones", lambda f: f.dias_vacaciones),
    ("Días de licencia", lambda f: f.dias_licencia),
]


# ======================================================
# AUSENCIAS (para sueldos)
# ======================================================

@dataclass
class Ausencia:
    empleado: object
    perfil: object
    tipo: str
    desde: date
    hasta: date
    dias_totales: int
    dias_en_el_mes: int
    detalle: str = ""
    certificado: bool | None = None   # None: no corresponde

    @property
    def nombre(self):
        return self.empleado.get_full_name() or self.empleado.email

    @property
    def cuil(self):
        return getattr(self.perfil, "cuil", "") or ""


@dataclass
class ResumenEmpleado:
    nombre: str
    cuil: str
    dias_vacaciones: int = 0
    licencias: dict = field(default_factory=dict)   # tipo -> días

    @property
    def dias_licencia(self):
        return sum(self.licencias.values())


def ausencias_del_mes(mes: Mes) -> list[Ausencia]:
    empleados = personal_queryset()
    resultado = []

    for v in (
        SolicitudVacaciones.objects.filter(
            usuario__in=empleados, estado=SolicitudVacaciones.Estado.APROBADA,
            fecha_desde__lte=mes.ultimo, fecha_hasta__gte=mes.primero,
        ).select_related("usuario", "usuario__perfil", "periodo")
    ):
        resultado.append(Ausencia(
            v.usuario, getattr(v.usuario, "perfil", None), "Vacaciones",
            v.fecha_desde, v.fecha_hasta, v.dias, dias_en_el_mes(v.fecha_desde, v.fecha_hasta, mes),
            f"Período {v.periodo.anio}",
        ))

    for l in (
        Licencia.objects.filter(
            usuario__in=empleados, estado=Licencia.Estado.APROBADA,
            fecha_desde__lte=mes.ultimo, fecha_hasta__gte=mes.primero,
        ).select_related("usuario", "usuario__perfil")
    ):
        resultado.append(Ausencia(
            l.usuario, getattr(l.usuario, "perfil", None), f"Licencia: {l.get_tipo_display()}",
            l.fecha_desde, l.fecha_hasta, l.dias, dias_en_el_mes(l.fecha_desde, l.fecha_hasta, mes),
            l.motivo, bool(l.certificado) if l.requiere_certificado else None,
        ))

    return sorted(resultado, key=lambda a: (a.nombre.lower(), a.desde))


def resumen_por_empleado(ausencias: list[Ausencia]) -> list[ResumenEmpleado]:
    resumen = {}
    for a in ausencias:
        fila = resumen.setdefault(a.empleado.pk, ResumenEmpleado(a.nombre, a.cuil))
        if a.tipo == "Vacaciones":
            fila.dias_vacaciones += a.dias_en_el_mes
        else:
            tipo = a.tipo.removeprefix("Licencia: ")
            fila.licencias[tipo] = fila.licencias.get(tipo, 0) + a.dias_en_el_mes
    return sorted(resumen.values(), key=lambda r: r.nombre.lower())


COLUMNAS_AUSENCIAS = [
    ("Empleado", lambda a: a.nombre),
    ("CUIL", lambda a: a.cuil),
    ("Tipo", lambda a: a.tipo),
    ("Desde", lambda a: a.desde),
    ("Hasta", lambda a: a.hasta),
    ("Días en el mes", lambda a: a.dias_en_el_mes),
    ("Días totales", lambda a: a.dias_totales),
    ("Detalle", lambda a: a.detalle),
    ("Certificado", lambda a: "" if a.certificado is None else a.certificado),
]
