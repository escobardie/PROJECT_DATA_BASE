"""
Agenda de obras: línea de tiempo con una fila por obra
(proyecto o presupuesto Telecom) y una columna por día, con
los días hábiles que ocupa según sus días estimados y la carga
de cada día.

- Confirmadas: proyecto aprobado o en ejecución, Telecom aprobado.
- Tentativas: proyecto planificado o esperando respuesta,
  Telecom enviado al cliente.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.common.choices import (
    EstadoPresupuestoTelecomChoices,
    EstadoProyectoChoices,
    RespuestaClienteProyectoChoices,
)
from apps.proyecto.models import Proyecto
from apps.telecom.models import PresupuestoTelecom
from apps.usuarios.services.querysets import filtrar_proyectos

from ..mixins import PermisoModuloMixin
from ..reglas import puede_ver_agenda_obras

ESTADOS_PROYECTO = {
    EstadoProyectoChoices.APROBADO: True,
    EstadoProyectoChoices.EN_EJECUCION: True,
    EstadoProyectoChoices.PLANIFICADO: False,
    EstadoProyectoChoices.PENDIENTE_APROBACION: False,
}
ESTADOS_TELECOM = {
    EstadoPresupuestoTelecomChoices.APROBADO: True,
    EstadoPresupuestoTelecomChoices.ENVIADO: False,
}

NOMBRES_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


@dataclass
class Obra:
    tipo: str  # "proyecto" o "telecom"
    codigo: str
    titulo: str
    lugar: str
    estado: str
    confirmada: bool
    dias: list[date]
    url: str | None

    @property
    def inicio(self):
        return self.dias[0]

    @property
    def fin(self):
        return self.dias[-1]


def _cliente(cuenta) -> str:
    """Nombre corto del cliente (sin el código)."""
    if cuenta.razon_social:
        return cuenta.razon_social
    return ", ".join(x for x in (cuenta.apellido, cuenta.nombre) if x) or cuenta.codigo


def _mes(texto: str | None) -> date:
    hoy = timezone.localdate()
    try:
        anio, mes = (int(x) for x in (texto or "").split("-"))
        return date(anio, mes, 1)
    except ValueError:
        return hoy.replace(day=1)


def _sumar_meses(dia: date, meses: int) -> date:
    total = dia.year * 12 + dia.month - 1 + meses
    return date(total // 12, total % 12 + 1, 1)


def obras_visibles(usuario, solo_confirmadas=False, tipo=""):
    """Obras con días estimados y fecha, que el usuario puede ver."""

    obras = []

    if tipo in ("", "proyecto"):
        proyectos = (
            filtrar_proyectos(usuario, Proyecto.objects.all())
            .filter(dias_estimados__isnull=False, estado__in=list(ESTADOS_PROYECTO))
            .exclude(fecha_planificada__isnull=True, fecha_inicio__isnull=True)
            # Un rechazo deja el proyecto pendiente hasta que se
            # recotice o se cancele: no ocupa días en la agenda.
            .exclude(respuesta_cliente=RespuestaClienteProyectoChoices.RECHAZADO)
            .select_related("sucursal", "sucursal__cuenta_cliente")
        )
        for proyecto in proyectos:
            obras.append(Obra(
                tipo="proyecto",
                codigo=proyecto.codigo,
                titulo=proyecto.nombre,
                lugar=f"{_cliente(proyecto.sucursal.cuenta_cliente)} · {proyecto.sucursal.nombre}",
                estado=proyecto.get_estado_display(),
                confirmada=ESTADOS_PROYECTO[proyecto.estado],
                dias=proyecto.dias_obra,
                url=reverse("portal:proyecto_detalle", args=[proyecto.pk]),
            ))

    if tipo in ("", "telecom") and usuario.has_perm("telecom.view_presupuestotelecom"):
        presupuestos = (
            PresupuestoTelecom.objects
            .filter(
                dias_estimados__isnull=False,
                fecha_inicio_prevista__isnull=False,
                estado__in=list(ESTADOS_TELECOM),
            )
            .select_related("sucursal", "sucursal__cuenta_cliente")
        )
        for presupuesto in presupuestos:
            try:
                url = reverse("admin:telecom_presupuestotelecom_change", args=[presupuesto.pk])
            except NoReverseMatch:
                url = None
            lugar = presupuesto.sitio_obra
            if presupuesto.sucursal_id:
                lugar = f"{_cliente(presupuesto.sucursal.cuenta_cliente)} · {lugar}"
            obras.append(Obra(
                tipo="telecom",
                codigo=presupuesto.codigo,
                titulo=f"Telecom {presupuesto.get_tipo_trabajo_display().lower()}"
                + (f" · WO {presupuesto.codigo_wo}" if presupuesto.codigo_wo else ""),
                lugar=lugar,
                estado=presupuesto.get_estado_display(),
                confirmada=ESTADOS_TELECOM[presupuesto.estado],
                dias=presupuesto.dias_obra,
                url=url,
            ))

    if solo_confirmadas:
        obras = [obra for obra in obras if obra.confirmada]

    return [obra for obra in obras if obra.dias]


LETRAS_DIAS = ("L", "M", "M", "J", "V", "S", "D")


def periodo(parametros) -> tuple[date, date, dict]:
    """
    Rango a mostrar: el mes entero o una quincena (1-15 o
    16-fin). Devuelve inicio, fin y lo necesario para navegar.
    """

    mes = _mes(parametros.get("mes"))
    vista = "quincena" if parametros.get("vista") == "quincena" else "mes"
    fin_mes = _sumar_meses(mes, 1) - timedelta(days=1)
    nombre_mes = f"{NOMBRES_MESES[mes.month - 1].capitalize()} {mes.year}"

    if vista == "mes":
        anterior = {"mes": _sumar_meses(mes, -1).strftime("%Y-%m")}
        siguiente = {"mes": _sumar_meses(mes, 1).strftime("%Y-%m")}
        return mes, fin_mes, {
            "vista": vista,
            "titulo": nombre_mes,
            "anterior": anterior,
            "siguiente": siguiente,
            "q": None,
        }

    q = 2 if parametros.get("q") == "2" else 1
    if q == 1:
        inicio, fin = mes, mes.replace(day=15)
        anterior = {"mes": _sumar_meses(mes, -1).strftime("%Y-%m"), "q": "2"}
        siguiente = {"mes": mes.strftime("%Y-%m"), "q": "2"}
    else:
        inicio, fin = mes.replace(day=16), fin_mes
        anterior = {"mes": mes.strftime("%Y-%m"), "q": "1"}
        siguiente = {"mes": _sumar_meses(mes, 1).strftime("%Y-%m"), "q": "1"}

    return inicio, fin, {
        "vista": vista,
        "titulo": f"{inicio.day} al {fin.day} de {nombre_mes.lower()}",
        "anterior": anterior,
        "siguiente": siguiente,
        "q": q,
    }


def armar_linea(inicio: date, fin: date, obras: list[Obra]) -> tuple[list[dict], list[dict]]:
    """
    Columnas (un día cada una) con su carga, y una fila por
    obra con sus tramos: cada tramo es una corrida de días
    hábiles seguidos (el fin de semana corta la barra, porque
    no es día ocupado).
    """

    hoy = timezone.localdate()
    dias = []
    dia = inicio
    while dia <= fin:
        dias.append(dia)
        dia += timedelta(days=1)
    columna = {dia: numero + 2 for numero, dia in enumerate(dias)}

    carga = {dia: 0 for dia in dias}
    filas = []
    for obra in obras:
        visibles = [d for d in obra.dias if inicio <= d <= fin]
        if not visibles:
            continue
        for d in visibles:
            carga[d] += 1

        tramos = []
        corrida = [visibles[0]]
        for d in visibles[1:]:
            if columna[d] == columna[corrida[-1]] + 1:
                corrida.append(d)
            else:
                tramos.append(corrida)
                corrida = [d]
        tramos.append(corrida)

        filas.append({
            "obra": obra,
            "tramos": [
                {
                    "desde": columna[t[0]],
                    "hasta": columna[t[-1]] + 1,
                    "dias": len(t),
                    "primero": numero == 0,
                    "empieza": t[0] == obra.inicio,
                    "termina": t[-1] == obra.fin,
                }
                for numero, t in enumerate(tramos)
            ],
            "sigue_antes": obra.inicio < inicio,
            "sigue_despues": obra.fin > fin,
        })

    columnas = [
        {
            "fecha": d,
            "letra": LETRAS_DIAS[d.weekday()],
            "finde": d.weekday() >= 5,
            "es_hoy": d == hoy,
            "carga": carga[d],
            "nivel": min(carga[d], 3),
            "columna": columna[d],
        }
        for d in dias
    ]
    return columnas, filas


class AgendaObrasView(PermisoModuloMixin, TemplateView):
    template_name = "portal/agenda_obras.html"
    permiso_modulo = staticmethod(puede_ver_agenda_obras)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        parametros = self.request.GET
        inicio, fin, navegacion = periodo(parametros)
        tipo = parametros.get("tipo", "")
        if tipo not in ("proyecto", "telecom"):
            tipo = ""
        solo_confirmadas = bool(parametros.get("confirmadas"))

        obras = sorted(
            (
                obra
                for obra in obras_visibles(self.request.user, solo_confirmadas, tipo)
                if obra.inicio <= fin and obra.fin >= inicio
            ),
            key=lambda o: (o.inicio, not o.confirmada, o.codigo),
        )
        columnas, filas = armar_linea(inicio, fin, obras)
        habiles = [c for c in columnas if not c["finde"]]
        hoy = timezone.localdate()

        contexto.update(
            {
                "titulo_periodo": navegacion["titulo"],
                "vista": navegacion["vista"],
                "q": navegacion["q"],
                "anterior": navegacion["anterior"],
                "siguiente": navegacion["siguiente"],
                "mes": inicio.replace(day=1),
                "incluye_hoy": inicio <= hoy <= fin,
                "columnas": columnas,
                "filas": filas,
                "total_columnas": len(columnas),
                "tipo": tipo,
                "solo_confirmadas": solo_confirmadas,
                "obras": [fila["obra"] for fila in filas],
                "confirmadas": sum(1 for f in filas if f["obra"].confirmada),
                "tentativas": sum(1 for f in filas if not f["obra"].confirmada),
                "dias_ocupados": sum(1 for c in habiles if c["carga"]),
                "dias_libres": sum(1 for c in habiles if not c["carga"]),
                "dias_habiles": len(habiles),
                "max_simultaneas": max((c["carga"] for c in habiles), default=0),
            }
        )
        return contexto
