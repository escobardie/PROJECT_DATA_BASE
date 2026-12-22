"""
Órdenes de trabajo en el portal: listado, detalle, acciones
de estado, seguimiento y archivos.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Prefetch, Q
from django.http import Http404
from django.shortcuts import redirect
from django.views.generic import DetailView, ListView

from apps.common.choices import EstadoOrdenTrabajoChoices
from apps.cuenta_cliente.models import CuentaCliente, Sucursal
from apps.orden_trabajo.models import (
    OrdenTrabajo,
    OrdenTrabajoArchivo,
    OrdenTrabajoTecnico,
)
from apps.orden_trabajo.services import (
    adjuntar_archivo_ot,
    asignar_tecnico_ot,
    desasignar_tecnico_ot,
    establecer_tecnico_principal_ot,
    registrar_seguimiento_ot,
    retirar_archivo_ot,
)
from apps.usuarios.permissions import (
    puede_adjuntar_archivo_ot,
    puede_asignar_tecnico_ot,
    puede_desasignar_tecnico_ot,
    puede_establecer_tecnico_principal_ot,
    puede_ver_archivo_ot,
    puede_ver_instalacion,
    puede_ver_orden_trabajo,
    puede_registrar_seguimiento_ot,
    puede_retirar_archivo_ot,
)
from apps.usuarios.services.permisos import puede_ver_ordenes_trabajo
from apps.usuarios.services.querysets import filtrar_ordenes_trabajo
from apps.usuarios.services.roles import es_tecnico, tiene_acceso_global

from ..acciones import ACCIONES_OT, acciones_disponibles
from ..alertas import aplicar_alerta
from ..forms import (
    ArchivosOTForm,
    AsignarTecnicoForm,
    RetirarArchivoForm,
    SeguimientoForm,
    usuarios_tecnicos,
)
from ..mixins import AlcanceQuerysetMixin, ObjetoAutorizadoMixin
from ..exportar import columnas_ot
from ..reglas import faltantes_para_instalacion
from .base import (
    AccionView,
    ExportarCsvMixin,
    ObjetoPostView,
    entregar_archivo,
    errores_de_formulario,
    mensajes_de_error,
    momento_programado,
)


# BORRADOR incluido: así nace la OT generada desde un proyecto.
ESTADOS_ABIERTOS = (
    EstadoOrdenTrabajoChoices.BORRADOR,
    EstadoOrdenTrabajoChoices.PENDIENTE,
    EstadoOrdenTrabajoChoices.PROGRAMADA,
    EstadoOrdenTrabajoChoices.EN_PROCESO,
    EstadoOrdenTrabajoChoices.PAUSADA,
)


class _OrdenTrabajoMixin:
    """Las tres capas de autorización de la OT."""

    model = OrdenTrabajo
    permiso_modulo = staticmethod(puede_ver_ordenes_trabajo)
    filtro_alcance = staticmethod(filtrar_ordenes_trabajo)
    regla_ver = staticmethod(puede_ver_orden_trabajo)
    url_detalle = "portal:ot_detalle"


def _prefetch_tecnicos_activos():
    return Prefetch(
        "tecnicos",
        queryset=(
            OrdenTrabajoTecnico.objects
            .filter(is_active=True)
            .select_related("tecnico")
            .order_by("-es_principal", "tecnico__first_name")
        ),
        to_attr="tecnicos_activos",
    )


# ======================================================
# LISTADO
# ======================================================

class OrdenTrabajoListaView(
    _OrdenTrabajoMixin,
    AlcanceQuerysetMixin,
    ExportarCsvMixin,
    ListView,
):
    """
    Listado de OT. Por defecto muestra las abiertas, de la más
    urgente (fecha programada más vieja) a la más lejana.
    Para un técnico es su "Mi día": solo ve las suyas.
    """

    nombre_csv = "ordenes-de-trabajo"
    columnas_csv = staticmethod(columnas_ot)
    template_name = "portal/ot/lista.html"
    context_object_name = "ordenes"
    paginate_by = 25

    def filtro_estado(self) -> str:
        estado = self.request.GET.get("estado", "abiertas")
        validos = {"abiertas", "todas", *EstadoOrdenTrabajoChoices.values}
        return estado if estado in validos else "abiertas"

    def filtro_tecnico(self):
        """Técnico elegido en el filtro (solo para quien ve varios)."""

        if es_tecnico(self.request.user) and not tiene_acceso_global(self.request.user):
            return None

        valor = self.request.GET.get("tecnico", "")
        return int(valor) if valor.isdigit() else None

    def get_queryset(self):
        queryset = super().get_queryset()

        # Una alerta trae su propio criterio de estado.
        queryset, self.alerta = aplicar_alerta(
            self.request.user, queryset, self.request.GET.get("alerta", ""),
        )

        if self.alerta is None:
            estado = self.filtro_estado()

            if estado == "abiertas":
                queryset = queryset.filter(estado__in=ESTADOS_ABIERTOS)
            elif estado != "todas":
                queryset = queryset.filter(estado=estado)

        tecnico = self.filtro_tecnico()

        if tecnico:
            queryset = queryset.filter(
                tecnicos__tecnico_id=tecnico,
                tecnicos__is_active=True,
            ).distinct()

        self.sucursal = None
        valor = self.request.GET.get("sucursal", "")

        if valor.isdigit():
            self.sucursal = Sucursal.objects.filter(pk=int(valor)).select_related("cuenta_cliente").first()
            # El queryset ya viene con el alcance del rol; si la sucursal
            # no existe, la lista queda vacía.
            queryset = queryset.filter(sucursal_id=int(valor))

        self.cliente = None
        valor = self.request.GET.get("cliente", "")

        if valor.isdigit():
            # Desde la ficha del cliente: todas sus sucursales. El
            # queryset ya trae el alcance del rol.
            self.cliente = CuentaCliente.objects.filter(pk=int(valor)).first()
            queryset = queryset.filter(sucursal__cuenta_cliente_id=int(valor))

        busqueda = self.request.GET.get("q", "").strip()

        if busqueda:
            queryset = queryset.filter(
                Q(codigo__icontains=busqueda)
                | Q(titulo__icontains=busqueda)
                | Q(sucursal__nombre__icontains=busqueda)
                | Q(sucursal__cuenta_cliente__razon_social__icontains=busqueda)
            )

        return (
            queryset
            .select_related("sucursal", "sucursal__cuenta_cliente")
            .prefetch_related(_prefetch_tecnicos_activos())
            .order_by(
                F("fecha_programada").asc(nulls_last=True),
                "-created_at",
            )
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)

        for orden in contexto["ordenes"]:
            orden.momento = (
                momento_programado(orden.fecha_programada)
                if orden.estado in ESTADOS_ABIERTOS
                else ""
            )

        contexto["estado"] = self.filtro_estado()
        contexto["q"] = self.request.GET.get("q", "").strip()
        contexto["estados"] = EstadoOrdenTrabajoChoices.choices
        contexto["alerta"] = self.alerta
        contexto["sucursal_filtro"] = self.sucursal
        contexto["cliente_filtro"] = self.cliente

        if not (es_tecnico(self.request.user) and not tiene_acceso_global(self.request.user)):
            contexto["tecnicos"] = usuarios_tecnicos()
            contexto["tecnico"] = self.filtro_tecnico()

        return contexto


# ======================================================
# DETALLE
# ======================================================

class OrdenTrabajoDetalleView(_OrdenTrabajoMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/ot/detalle.html"
    context_object_name = "orden"

    def get_queryset(self):
        return (
            super().get_queryset()
            .select_related(
                "sucursal",
                "sucursal__cuenta_cliente",
                "proyecto",
                "responsable",
                "usuario_facturacion",
                "usuario_cobro",
                "usuario_recepcion_solicitud",
                "usuario_envio_cliente",
                "usuario_aceptacion",
            )
            .prefetch_related(_prefetch_tecnicos_activos())
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        orden = self.object

        contexto["acciones"] = acciones_disponibles(usuario, orden, ACCIONES_OT)
        contexto["faltantes_instalacion"] = faltantes_para_instalacion(orden)

        from apps.orden_trabajo.services.tramos import horas_de

        contexto["tramos"] = list(orden.tramos.select_related("usuario_inicio", "usuario_fin"))
        contexto["horas"] = horas_de(orden, contexto["tramos"])
        contexto["seguimientos"] = (
            orden.seguimientos
            .select_related("usuario")
            .order_by("-fecha_seguimiento", "-pk")
        )
        contexto["archivos"] = list(
            orden.archivos
            .filter(is_active=True)
            .select_related("usuario")
            .order_by("-created_at")
        )

        if puede_registrar_seguimiento_ot(usuario, orden):
            contexto["form_seguimiento"] = SeguimientoForm()

        if puede_adjuntar_archivo_ot(usuario, orden):
            contexto["form_archivo"] = ArchivosOTForm()

        for archivo in contexto["archivos"]:
            archivo.puede_retirar = puede_retirar_archivo_ot(usuario, archivo)
        # Sin ids: se repite un formulario por archivo.
        contexto["form_retirar"] = RetirarArchivoForm(auto_id=False)

        # Equipo técnico: qué puede hacer el usuario con cada asignación.
        for asignacion in orden.tecnicos_activos:
            asignacion.puede_hacer_principal = (
                not asignacion.es_principal
                and puede_establecer_tecnico_principal_ot(usuario, asignacion)
            )
            asignacion.puede_desasignar = puede_desasignar_tecnico_ot(usuario, asignacion)

        if puede_asignar_tecnico_ot(usuario, orden):
            contexto["form_tecnico"] = AsignarTecnicoForm(orden_trabajo=orden)

        if orden.tiene_instalacion and puede_ver_instalacion(usuario, orden.instalacion):
            contexto["instalacion"] = orden.instalacion

        return contexto


# ======================================================
# ACCIONES, SEGUIMIENTO Y ARCHIVOS
# ======================================================

class OrdenTrabajoAccionView(_OrdenTrabajoMixin, AccionView):
    registro = ACCIONES_OT


class SeguimientoCrearView(_OrdenTrabajoMixin, ObjetoPostView):

    def post(self, request, *args, **kwargs):
        self.object = orden = self.get_object()

        if not puede_registrar_seguimiento_ot(request.user, orden):
            messages.error(request, "No podés registrar novedades en esta orden.")
            return self.redirigir()

        form = SeguimientoForm(request.POST)

        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        try:
            registrar_seguimiento_ot(
                orden_trabajo=orden,
                usuario=request.user,
                comentario=form.cleaned_data["comentario"],
            )
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        else:
            messages.success(request, "Novedad registrada.")

        return self.redirigir()


class ArchivoSubirView(_OrdenTrabajoMixin, ObjetoPostView):

    def post(self, request, *args, **kwargs):
        self.object = orden = self.get_object()

        if not puede_adjuntar_archivo_ot(request.user, orden):
            messages.error(request, "No podés adjuntar archivos a esta orden.")
            return self.redirigir()

        form = ArchivosOTForm(request.POST, request.FILES)

        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        archivos = form.cleaned_data["archivo"]
        try:
            # Todos o ninguno: si uno falla no queda la mitad subida.
            with transaction.atomic():
                for archivo in archivos:
                    adjuntar_archivo_ot(
                        orden_trabajo=orden,
                        usuario=request.user,
                        archivo=archivo,
                        descripcion=form.cleaned_data["descripcion"],
                    )
        except ValidationError as exc:
            nombre = f" ({archivo.name})" if len(archivos) > 1 else ""
            messages.error(request, f"{mensajes_de_error(exc)}{nombre}")
        else:
            messages.success(
                request, "Archivo adjuntado." if len(archivos) == 1 else f"Se adjuntaron {len(archivos)} archivos.",
            )

        return self.redirigir()


class ArchivoDescargarView(_OrdenTrabajoMixin, ObjetoAutorizadoMixin, DetailView):
    """
    Entrega un archivo de la OT después de validar el acceso,
    como la descarga del admin. Los de Google Drive se abren
    en Drive.
    """

    def get(self, request, *args, **kwargs):
        orden = self.get_object()

        archivo_ot = (
            OrdenTrabajoArchivo.objects
            .filter(pk=kwargs["archivo_pk"], orden_trabajo=orden, is_active=True)
            .first()
        )

        if archivo_ot is None or not puede_ver_archivo_ot(request.user, archivo_ot):
            raise Http404

        return entregar_archivo(archivo_ot)


class ArchivoRetirarView(_OrdenTrabajoMixin, ObjetoPostView):
    """Retiro lógico de un archivo de la OT (queda en el historial)."""

    def post(self, request, *args, **kwargs):
        self.object = orden = self.get_object()
        archivo_ot = (
            OrdenTrabajoArchivo.objects
            .filter(pk=kwargs["archivo_pk"], orden_trabajo=orden, is_active=True)
            .first()
        )

        if archivo_ot is None or not puede_retirar_archivo_ot(request.user, archivo_ot):
            messages.error(request, "No podés retirar ese archivo.")
            return self.redirigir()

        form = RetirarArchivoForm(request.POST)
        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        try:
            retirar_archivo_ot(
                archivo_ot=archivo_ot,
                usuario=request.user,
                motivo=form.cleaned_data["motivo"],
            )
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        else:
            messages.success(request, "Archivo retirado.")

        return self.redirigir()


# ======================================================
# EQUIPO TÉCNICO
# ======================================================

class TecnicoAsignarView(_OrdenTrabajoMixin, ObjetoPostView):

    def post(self, request, *args, **kwargs):
        self.object = orden = self.get_object()

        if not puede_asignar_tecnico_ot(request.user, orden):
            messages.error(request, "No podés modificar el equipo técnico de esta orden.")
            return self.redirigir()

        form = AsignarTecnicoForm(request.POST, orden_trabajo=orden)

        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        try:
            asignar_tecnico_ot(
                orden_trabajo=orden,
                tecnico=form.cleaned_data["tecnico"],
                usuario=request.user,
                es_principal=form.cleaned_data["es_principal"],
            )
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        else:
            messages.success(request, "Técnico asignado.")

        return self.redirigir()


class _AsignacionView(_OrdenTrabajoMixin, ObjetoPostView):
    """Base para las acciones sobre una asignación de la OT."""

    regla_asignacion = None
    mensaje = ""

    def ejecutar(self, asignacion):
        raise NotImplementedError

    def post(self, request, *args, **kwargs):
        self.object = orden = self.get_object()

        asignacion = (
            orden.tecnicos
            .filter(pk=kwargs["asignacion_pk"])
            .select_related("orden_trabajo", "tecnico")
            .first()
        )

        if asignacion is None:
            raise Http404

        if not self.regla_asignacion(request.user, asignacion):
            messages.error(request, "No podés modificar el equipo técnico de esta orden.")
            return self.redirigir()

        try:
            self.ejecutar(asignacion)
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        else:
            messages.success(request, self.mensaje)

        return self.redirigir()


class TecnicoPrincipalView(_AsignacionView):
    regla_asignacion = staticmethod(puede_establecer_tecnico_principal_ot)
    mensaje = "Técnico principal actualizado."

    def ejecutar(self, asignacion):
        establecer_tecnico_principal_ot(asignacion=asignacion, usuario=self.request.user)


class TecnicoDesasignarView(_AsignacionView):
    regla_asignacion = staticmethod(puede_desasignar_tecnico_ot)
    mensaje = "Técnico desasignado."

    def ejecutar(self, asignacion):
        desasignar_tecnico_ot(asignacion=asignacion, usuario=self.request.user)
