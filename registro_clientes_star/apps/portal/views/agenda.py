"""
Agenda: OT e instalaciones programadas en una línea de tiempo,
con una fila por técnico y una columna por día (una semana o
dos). Cada usuario ve lo que su rol le permite (el técnico,
solo lo suyo).
"""

from calendar import monthrange
from datetime import date, datetime, time, timedelta

from django.db.models import Prefetch
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices,
)
from apps.instalacion.models import Instalacion
from apps.orden_trabajo.models import OrdenTrabajo, OrdenTrabajoTecnico
from apps.usuarios.services.permisos import (
    puede_ver_instalaciones,
    puede_ver_ordenes_trabajo,
)
from apps.usuarios.services.querysets import (
    filtrar_instalaciones,
    filtrar_ordenes_trabajo,
)
from apps.usuarios.services.roles import es_tecnico, tiene_acceso_global

from ..forms import usuarios_tecnicos
from ..mixins import PermisoModuloMixin


NOMBRES_DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
LETRAS_DIAS = ("L", "M", "M", "J", "V", "S", "D")
NOMBRES_MESES = (
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
    "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
)
SIN_TECNICO = "sin-tecnico"


def _codigo_corto(codigo: str) -> str:
    """OT-000038 -> OT-38, para la vista de dos semanas."""
    prefijo, _, numero = codigo.rpartition("-")
    return f"{prefijo}-{numero.lstrip('0') or '0'}" if prefijo and numero.isdigit() else codigo


def _nivel(carga: int) -> int:
    """Intensidad de la carga del día (0 a 3) para el mapa de calor."""
    if carga == 0:
        return 0
    if carga <= 2:
        return 1
    if carga <= 4:
        return 2
    return 3


def _lunes(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


def _prefetch_tecnicos(prefijo=""):
    return Prefetch(
        f"{prefijo}tecnicos",
        queryset=(
            OrdenTrabajoTecnico.objects
            .filter(is_active=True)
            .select_related("tecnico")
            .order_by("-es_principal", "tecnico__first_name")
        ),
        to_attr="tecnicos_activos",
    )


class AgendaView(PermisoModuloMixin, TemplateView):
    template_name = "portal/agenda.html"
    permiso_modulo = staticmethod(puede_ver_ordenes_trabajo)

    def fecha_base(self) -> date:
        valor = self.request.GET.get("semana", "")
        try:
            return date.fromisoformat(valor)
        except ValueError:
            return timezone.localdate()

    def semana(self) -> date:
        return _lunes(self.fecha_base())

    def vista(self) -> str:
        valor = self.request.GET.get("vista")
        return valor if valor in ("quincena", "mes") else "semana"

    def periodo(self, vista: str) -> tuple[date, int, date, date]:
        """Inicio, cantidad de días, inicio anterior e inicio siguiente."""
        if vista == "mes":
            inicio = self.fecha_base().replace(day=1)
            dias = monthrange(inicio.year, inicio.month)[1]
            anterior = (inicio - timedelta(days=1)).replace(day=1)
            return inicio, dias, anterior, inicio + timedelta(days=dias)

        inicio = self.semana()
        dias = 14 if vista == "quincena" else 7
        salto = timedelta(days=dias)
        return inicio, dias, inicio - salto, inicio + salto

    def solo_propio(self) -> bool:
        usuario = self.request.user
        return es_tecnico(usuario) and not tiene_acceso_global(usuario)

    def filtro_tecnico(self):
        usuario = self.request.user

        if es_tecnico(usuario) and not tiene_acceso_global(usuario):
            return None

        valor = self.request.GET.get("tecnico", "")
        return int(valor) if valor.isdigit() else None

    def _ordenes(self, lunes, tecnico, dias=7):
        usuario = self.request.user
        desde = timezone.make_aware(datetime.combine(lunes, time.min))
        hasta = desde + timedelta(days=dias)

        queryset = (
            filtrar_ordenes_trabajo(usuario, OrdenTrabajo.objects.all())
            .filter(fecha_programada__gte=desde, fecha_programada__lt=hasta)
            .exclude(estado=EstadoOrdenTrabajoChoices.CANCELADA)
        )

        if tecnico:
            queryset = queryset.filter(
                tecnicos__tecnico_id=tecnico, tecnicos__is_active=True,
            ).distinct()

        for orden in (
            queryset
            .select_related("sucursal", "sucursal__cuenta_cliente")
            .prefetch_related(_prefetch_tecnicos())
        ):
            momento = timezone.localtime(orden.fecha_programada)
            yield {
                "dia": momento.date(),
                "orden": (0, momento.time()),
                "tipo": "OT",
                "codigo": orden.codigo,
                "codigo_corto": _codigo_corto(orden.codigo),
                "titulo": orden.titulo,
                "hora": momento.strftime("%H:%M"),
                "estado": orden.estado,
                "estado_texto": orden.get_estado_display(),
                "sucursal": orden.sucursal,
                "tecnicos": orden.tecnicos_activos,
                "url": reverse("portal:ot_detalle", args=[orden.pk]),
            }

    def _instalaciones(self, lunes, tecnico, dias=7):
        usuario = self.request.user

        if not puede_ver_instalaciones(usuario):
            return

        queryset = (
            filtrar_instalaciones(usuario, Instalacion.objects.all())
            .filter(fecha_programada__gte=lunes, fecha_programada__lt=lunes + timedelta(days=dias))
            .exclude(estado=EstadoInstalacionChoices.CANCELADA)
        )

        if tecnico:
            queryset = queryset.filter(
                orden_trabajo__tecnicos__tecnico_id=tecnico,
                orden_trabajo__tecnicos__is_active=True,
            ).distinct()

        for instalacion in (
            queryset
            .select_related(
                "orden_trabajo",
                "orden_trabajo__sucursal",
                "orden_trabajo__sucursal__cuenta_cliente",
            )
            .prefetch_related(_prefetch_tecnicos("orden_trabajo__"))
        ):
            orden = instalacion.orden_trabajo
            yield {
                "dia": instalacion.fecha_programada,
                # Sin hora: van primero en el día.
                "orden": (-1, time.min),
                "tipo": "Instalación",
                "codigo": instalacion.codigo,
                "codigo_corto": _codigo_corto(instalacion.codigo),
                "titulo": orden.titulo,
                "hora": "",
                "estado": instalacion.estado,
                "estado_texto": instalacion.get_estado_display(),
                "sucursal": orden.sucursal,
                "tecnicos": orden.tecnicos_activos,
                "url": reverse("portal:instalacion_detalle", args=[instalacion.pk]),
            }

    def _filas(self, items, columnas, tecnico):
        """
        Una fila por técnico con sus trabajos de cada día. Un
        trabajo con varios técnicos aparece en la fila de cada uno;
        los que no tienen técnico van a una fila propia al final.
        """

        solo = self.request.user.pk if self.solo_propio() else tecnico
        filas = {}

        for item in items:
            asignados = [a.tecnico for a in item["tecnicos"]]
            if solo:
                asignados = [u for u in asignados if u.pk == solo]
            claves = [(u.pk, u) for u in asignados] or [(SIN_TECNICO, None)]
            for clave, usuario in claves:
                fila = filas.setdefault(clave, {"usuario": usuario, "items": []})
                fila["items"].append(item)

        resultado = []
        for clave, fila in filas.items():
            por_dia = {}
            for item in fila["items"]:
                por_dia.setdefault(item["dia"], []).append(item)
            usuario = fila["usuario"]
            resultado.append(
                {
                    "usuario": usuario,
                    "sin_tecnico": clave == SIN_TECNICO,
                    "nombre": (usuario.get_full_name() or usuario.email) if usuario else "Sin técnico",
                    "total": len(fila["items"]),
                    "celdas": [
                        {
                            **columna,
                            "items": sorted(
                                por_dia.get(columna["fecha"], []),
                                key=lambda item: (item["orden"], item["codigo"]),
                            ),
                        }
                        for columna in columnas
                    ],
                }
            )

        resultado.sort(key=lambda f: (f["sin_tecnico"], f["nombre"].lower()))
        return resultado

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        vista = self.vista()
        lunes, cantidad_dias, anterior, siguiente = self.periodo(vista)
        tecnico = self.filtro_tecnico()
        hoy = timezone.localdate()

        items = [
            *self._ordenes(lunes, tecnico, cantidad_dias),
            *self._instalaciones(lunes, tecnico, cantidad_dias),
        ]

        dias = []
        columnas = []
        for numero in range(cantidad_dias):
            dia = lunes + timedelta(days=numero)
            del_dia = sorted(
                (item for item in items if item["dia"] == dia),
                key=lambda item: (item["orden"], item["codigo"]),
            )
            dias.append(
                {
                    "fecha": dia,
                    "nombre": NOMBRES_DIAS[dia.weekday()],
                    "es_hoy": dia == hoy,
                    "items": del_dia,
                }
            )
            columnas.append(
                {
                    "fecha": dia,
                    "letra": LETRAS_DIAS[dia.weekday()],
                    "nombre": NOMBRES_DIAS[dia.weekday()],
                    "finde": dia.weekday() >= 5,
                    "es_hoy": dia == hoy,
                    "carga": len(del_dia),
                    "nivel": _nivel(len(del_dia)),
                    "columna": numero + 2,
                }
            )

        filas = self._filas(items, columnas, tecnico)
        mas_cargado = max(columnas, key=lambda c: c["carga"])

        contexto.update(
            {
                "vista": vista,
                "dias": dias,
                "columnas": columnas,
                "filas": filas,
                "total_columnas": cantidad_dias,
                "lunes": lunes,
                "domingo": lunes + timedelta(days=cantidad_dias - 1),
                "titulo_mes": f"{NOMBRES_MESES[lunes.month - 1]} {lunes.year}",
                "semana_anterior": anterior.isoformat(),
                "semana_siguiente": siguiente.isoformat(),
                "es_semana_actual": lunes <= hoy < siguiente,
                "total": len(items),
                "total_ot": sum(1 for item in items if item["tipo"] == "OT"),
                "total_instalaciones": sum(1 for item in items if item["tipo"] != "OT"),
                "sin_tecnico": sum(1 for item in items if not item["tecnicos"]),
                "tecnicos_ocupados": sum(1 for fila in filas if not fila["sin_tecnico"]),
                "dia_mas_cargado": mas_cargado if mas_cargado["carga"] else None,
                "tecnico": tecnico,
            }
        )

        if not self.solo_propio():
            contexto["tecnicos"] = usuarios_tecnicos()

        return contexto
