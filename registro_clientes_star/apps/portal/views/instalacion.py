"""
Instalaciones en el portal: listado, detalle, acciones de
estado y carga de los equipos instalados.
"""

from django.contrib import messages
from django.db.models import F, Q
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.views.generic import DetailView, ListView

from apps.common.choices import EstadoInstalacionChoices
from apps.instalacion.models import Instalacion, InstalacionDispositivo
from apps.usuarios.permissions import (
    puede_ver_credenciales_instalacion,
    puede_ver_instalacion,
    puede_ver_orden_trabajo,
)
from apps.usuarios.services.permisos import puede_ver_instalaciones
from apps.usuarios.services.querysets import filtrar_instalaciones

from ..acciones import ACCIONES_INSTALACION, acciones_disponibles
from ..forms import DispositivoInstaladoForm
from ..mixins import AlcanceQuerysetMixin, ObjetoAutorizadoMixin
from ..reglas import puede_editar_dispositivos_instalacion
from ..exportar import columnas_instalacion
from .base import AccionView, ExportarCsvMixin, momento_programado


ESTADOS_ABIERTOS = (
    EstadoInstalacionChoices.PENDIENTE,
    EstadoInstalacionChoices.PROGRAMADA,
    EstadoInstalacionChoices.EN_PROCESO,
)


class _InstalacionMixin:
    """Las tres capas de autorización de la instalación."""

    model = Instalacion
    permiso_modulo = staticmethod(puede_ver_instalaciones)
    filtro_alcance = staticmethod(filtrar_instalaciones)
    regla_ver = staticmethod(puede_ver_instalacion)
    url_detalle = "portal:instalacion_detalle"


# ======================================================
# LISTADO
# ======================================================

class InstalacionListaView(
    _InstalacionMixin,
    AlcanceQuerysetMixin,
    ExportarCsvMixin,
    ListView,
):
    nombre_csv = "instalaciones"
    columnas_csv = staticmethod(columnas_instalacion)
    template_name = "portal/instalacion/lista.html"
    context_object_name = "instalaciones"
    paginate_by = 25

    def filtro_estado(self) -> str:
        estado = self.request.GET.get("estado", "abiertas")
        validos = {"abiertas", "todas", *EstadoInstalacionChoices.values}
        return estado if estado in validos else "abiertas"

    def get_queryset(self):
        queryset = super().get_queryset()
        estado = self.filtro_estado()

        if estado == "abiertas":
            queryset = queryset.filter(estado__in=ESTADOS_ABIERTOS)
        elif estado != "todas":
            queryset = queryset.filter(estado=estado)

        busqueda = self.request.GET.get("q", "").strip()

        if busqueda:
            queryset = queryset.filter(
                Q(codigo__icontains=busqueda)
                | Q(orden_trabajo__codigo__icontains=busqueda)
                | Q(orden_trabajo__titulo__icontains=busqueda)
                | Q(orden_trabajo__sucursal__nombre__icontains=busqueda)
            )

        return (
            queryset
            .select_related(
                "orden_trabajo",
                "orden_trabajo__sucursal",
                "orden_trabajo__sucursal__cuenta_cliente",
            )
            .order_by(
                F("fecha_programada").asc(nulls_last=True),
                "-created_at",
            )
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)

        for instalacion in contexto["instalaciones"]:
            instalacion.momento = (
                momento_programado(instalacion.fecha_programada)
                if instalacion.estado in ESTADOS_ABIERTOS
                else ""
            )

        contexto["estado"] = self.filtro_estado()
        contexto["q"] = self.request.GET.get("q", "").strip()
        contexto["estados"] = EstadoInstalacionChoices.choices

        return contexto


# ======================================================
# DETALLE
# ======================================================

class InstalacionDetalleView(_InstalacionMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/instalacion/detalle.html"
    context_object_name = "instalacion"

    def get_queryset(self):
        return super().get_queryset().select_related(
            "orden_trabajo",
            "orden_trabajo__sucursal",
            "orden_trabajo__sucursal__cuenta_cliente",
            "usuario_conformidad",
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        instalacion = self.object

        contexto["acciones"] = acciones_disponibles(
            usuario, instalacion, ACCIONES_INSTALACION,
        )
        contexto["dispositivos"] = instalacion.dispositivos.select_related(
            "dispositivo",
            "dispositivo__modelo",
            "dispositivo__modelo__marca",
        )
        contexto["tecnicos"] = (
            instalacion.tecnicos_asignados
            .select_related("tecnico")
            .order_by("-es_principal", "tecnico__first_name")
        )
        contexto["ver_credenciales"] = puede_ver_credenciales_instalacion(
            usuario, instalacion,
        )
        contexto["editar_dispositivos"] = puede_editar_dispositivos_instalacion(
            usuario, instalacion,
        )
        contexto["ver_orden"] = puede_ver_orden_trabajo(
            usuario, instalacion.orden_trabajo,
        )

        return contexto


class InstalacionAccionView(_InstalacionMixin, AccionView):
    registro = ACCIONES_INSTALACION


class InstalacionFirmaView(_InstalacionMixin, ObjetoAutorizadoMixin, DetailView):
    """Imagen de la firma de conformidad (con el mismo acceso que el detalle)."""

    def get(self, request, *args, **kwargs):
        instalacion = self.get_object()
        if not instalacion.firma_conformidad:
            raise Http404
        respuesta = FileResponse(instalacion.firma_conformidad.open("rb"), content_type="image/png")
        respuesta["Cache-Control"] = "private, max-age=3600"
        return respuesta


# ======================================================
# EQUIPOS INSTALADOS
# ======================================================

class DispositivoInstaladoView(_InstalacionMixin, ObjetoAutorizadoMixin, DetailView):
    """
    Alta (sin ``dispositivo_pk``) o edición de un equipo
    de la instalación.
    """

    template_name = "portal/instalacion/dispositivo_form.html"
    context_object_name = "instalacion"

    def dispatch(self, request, *args, **kwargs):
        self.dispositivo_pk = kwargs.get("dispositivo_pk")
        return super().dispatch(request, *args, **kwargs)

    def _preparar(self):
        self.object = instalacion = self.get_object()
        usuario = self.request.user

        if not puede_editar_dispositivos_instalacion(usuario, instalacion):
            messages.error(self.request, "No podés modificar los equipos de esta instalación.")
            return redirect(self.url_detalle, pk=instalacion.pk)

        if self.dispositivo_pk:
            self.equipo = (
                InstalacionDispositivo.objects
                .filter(pk=self.dispositivo_pk, instalacion=instalacion)
                .first()
            )
            if self.equipo is None:
                raise Http404
        else:
            self.equipo = InstalacionDispositivo(instalacion=instalacion)

        self.con_credenciales = puede_ver_credenciales_instalacion(usuario, instalacion)
        return None

    def _form(self, data=None):
        return DispositivoInstaladoForm(
            data,
            instance=self.equipo,
            con_credenciales=self.con_credenciales,
        )

    def get(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        return self.render_to_response(
            self.get_context_data(form=self._form(), equipo=self.equipo),
        )

    def post(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        form = self._form(request.POST)

        if form.is_valid():
            nuevo = not self.equipo.pk
            form.save()
            messages.success(
                request,
                "Equipo agregado." if nuevo else "Equipo actualizado.",
            )
            return redirect(self.url_detalle, pk=self.object.pk)

        return self.render_to_response(
            self.get_context_data(form=form, equipo=self.equipo),
        )
