"""
Proyectos en el portal: listado, ficha, alta y edición,
ítems del presupuesto, flujo comercial y PDF.

Los importes (precios, totales, margen y el PDF del presupuesto)
solo los ve quien puede ver costos del proyecto: superadmin,
gerencia y auditoría. Es la misma regla que usa el admin.
"""

from datetime import datetime
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import DetailView, FormView, ListView

from apps.common import presupuesto_opciones
from apps.common.choices import EstadoProyectoChoices
from apps.cuenta_cliente.models import CuentaCliente
from apps.orden_trabajo.models import OrdenTrabajo
from apps.proyecto.models import Proyecto, ProyectoArchivo, ProyectoDetalle
from apps.proyecto.services.archivo import (
    adjuntar_archivo_google_drive_proyecto,
    adjuntar_archivo_proyecto,
    retirar_archivo_proyecto,
)
from apps.proyecto.services.google_drive import (
    GoogleDriveServiceError,
    google_drive_esta_conectado,
)
from apps.proyecto.services.detalle import (
    actualizar_detalle_proyecto,
    crear_detalle_proyecto,
    eliminar_detalle_proyecto,
)
from apps.proyecto.services.presupuesto_pdf import (
    contexto_presupuesto,
    generar_pdf_proyecto,
)
from apps.usuarios.permissions import (
    puede_finalizar_proyecto,
    puede_adjuntar_archivo_proyecto,
    puede_retirar_archivo_proyecto,
    puede_ver_archivo_proyecto,
    puede_ver_costos_del_proyecto,
    puede_ver_proyecto,
)
from apps.usuarios.services.permisos import (
    puede_crear_proyectos,
    puede_ver_costos_proyecto,
    puede_ver_ordenes_trabajo,
    puede_ver_proyectos,
)
from apps.usuarios.services.roles import es_superadmin
from apps.usuarios.services.querysets import (
    filtrar_ordenes_trabajo,
    filtrar_proyectos,
)

from ..acciones import ACCIONES_PROYECTO, acciones_disponibles
from ..alertas import proyectos_esperando_respuesta
from ..forms import (
    ArchivoProyectoForm,
    DetalleProyectoForm,
    ProyectoForm,
    RetirarArchivoForm,
)
from ..mixins import (
    AlcanceQuerysetMixin,
    ObjetoAutorizadoMixin,
    PermisoModuloMixin,
)
from ..reglas import (
    ESTADOS_PROYECTO_CERRADOS,
    puede_editar_datos_proyecto,
    puede_editar_items_proyecto,
    puede_ver_agenda_obras,
)
from ..exportar import columnas_proyecto
from .base import (
    AccionView,
    ExportarCsvMixin,
    ObjetoPostView,
    entregar_archivo,
    errores_de_formulario,
    mensajes_de_error,
)


CERO = Decimal("0.00")


class _ProyectoMixin:
    """Las tres capas de autorización del proyecto."""

    model = Proyecto
    permiso_modulo = staticmethod(puede_ver_proyectos)
    filtro_alcance = staticmethod(filtrar_proyectos)
    regla_ver = staticmethod(puede_ver_proyecto)
    url_detalle = "portal:proyecto_detalle"


# ======================================================
# LISTADO
# ======================================================

class ProyectoListaView(
    _ProyectoMixin,
    AlcanceQuerysetMixin,
    ExportarCsvMixin,
    ListView,
):
    """
    Proyectos en curso por defecto (sin finalizados ni cancelados),
    los más recientes primero.
    """

    nombre_csv = "proyectos"
    columnas_csv = staticmethod(columnas_proyecto)
    template_name = "portal/proyecto/lista.html"
    context_object_name = "proyectos"
    paginate_by = 25

    def filtro_estado(self) -> str:
        estado = self.request.GET.get("estado", "abiertas")
        validos = {"abiertas", "todas", *EstadoProyectoChoices.values}
        return estado if estado in validos else "abiertas"

    def get_queryset(self):
        self.esperando_respuesta = self.request.GET.get("alerta") == "esperando_respuesta"

        if self.esperando_respuesta:
            # Mismo criterio (y alcance) que la alerta del inicio.
            queryset = proyectos_esperando_respuesta(self.request.user)
        else:
            queryset = super().get_queryset()
            estado = self.filtro_estado()

            if estado == "abiertas":
                queryset = queryset.exclude(estado__in=ESTADOS_PROYECTO_CERRADOS)
            elif estado != "todas":
                queryset = queryset.filter(estado=estado)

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
                | Q(nombre__icontains=busqueda)
                | Q(sucursal__nombre__icontains=busqueda)
                | Q(sucursal__cuenta_cliente__razon_social__icontains=busqueda)
            )

        return (
            queryset
            .select_related("sucursal", "sucursal__cuenta_cliente", "responsable")
            .order_by("-fecha_creacion", "-created_at")
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user

        contexto.update(
            {
                "estado": self.filtro_estado(),
                "estados": EstadoProyectoChoices.choices,
                "q": self.request.GET.get("q", "").strip(),
                "esperando_respuesta": self.esperando_respuesta,
                "cliente_filtro": self.cliente,
                "ver_importes": puede_ver_costos_proyecto(usuario),
                "puede_crear": puede_crear_proyectos(usuario),
            }
        )
        return contexto


# ======================================================
# FICHA
# ======================================================

def _avance_equipos(proyecto):
    """Equipos previstos vs. cargados en instalaciones (desde aprobado)."""

    if proyecto.estado not in (
        EstadoProyectoChoices.APROBADO,
        EstadoProyectoChoices.EN_EJECUCION,
        EstadoProyectoChoices.FINALIZADO,
    ):
        return []

    from apps.instalacion.services.dispositivos import avance_dispositivos_proyecto

    return avance_dispositivos_proyecto(proyecto)


def _hitos(proyecto) -> list[dict]:
    """Línea de tiempo del flujo comercial."""

    def nombre(usuario):
        return usuario.get_full_name() if usuario else ""

    respuesta = ""
    if proyecto.fecha_respuesta_cliente:
        respuesta = proyecto.get_respuesta_cliente_display()

    hitos = [
        {
            "titulo": "Creación",
            "fecha": proyecto.fecha_creacion,
            "hecho": True,
        },
        {
            "titulo": "Recepción de la solicitud",
            "fecha": proyecto.fecha_recepcion_solicitud,
            "usuario": nombre(proyecto.usuario_recepcion_solicitud),
            "hecho": bool(proyecto.usuario_recepcion_solicitud_id),
        },
        {
            "titulo": "Planificación",
            "fecha": proyecto.fecha_planificada,
            "hecho": proyecto.estado != EstadoProyectoChoices.BORRADOR
            and bool(proyecto.fecha_planificada),
        },
        {
            "titulo": "Envío al cliente",
            "fecha": proyecto.fecha_envio_cliente,
            "usuario": nombre(proyecto.usuario_envio_cliente),
            "hecho": bool(proyecto.usuario_envio_cliente_id),
        },
        {
            "titulo": f"Respuesta del cliente{': ' + respuesta.lower() if respuesta else ''}",
            "fecha": proyecto.fecha_respuesta_cliente,
            "usuario": nombre(proyecto.usuario_respuesta_cliente),
            "hecho": bool(respuesta),
        },
        {
            "titulo": "Inicio de la ejecución",
            "fecha": proyecto.fecha_inicio,
            "hecho": bool(proyecto.fecha_inicio),
        },
        {
            "titulo": "Finalización",
            "fecha": proyecto.fecha_finalizacion,
            "hecho": proyecto.estado == EstadoProyectoChoices.FINALIZADO,
        },
    ]

    for hito in hitos:
        hito["fecha_texto"] = _fecha_texto(hito["fecha"])

    return hitos


def _fecha_texto(valor) -> str:
    if not valor:
        return ""
    if isinstance(valor, datetime):
        return timezone.localtime(valor).strftime("%d/%m/%Y %H:%M")
    return valor.strftime("%d/%m/%Y")


class ProyectoDetalleView(_ProyectoMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/proyecto/detalle.html"
    context_object_name = "proyecto"

    def get_queryset(self):
        return (
            super().get_queryset()
            .select_related(
                "sucursal",
                "sucursal__cuenta_cliente",
                "responsable",
                "usuario_recepcion_solicitud",
                "usuario_envio_cliente",
                "usuario_respuesta_cliente",
            )
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        proyecto = self.object
        ver_importes = puede_ver_costos_del_proyecto(usuario, proyecto)

        detalles = list(
            proyecto.detalles
            .filter(is_active=True)
            .select_related("item_catalogo")
            .order_by("orden", "codigo")
        )

        margen = None
        if ver_importes:
            margen = sum(
                (
                    (detalle.subtotal or CERO)
                    - (detalle.descuento_importe or CERO)
                    - (detalle.cantidad or CERO) * detalle.item_catalogo.costo
                    for detalle in detalles
                    if detalle.item_catalogo_id
                ),
                CERO,
            ).quantize(CERO)

        ordenes = None
        if puede_ver_ordenes_trabajo(usuario):
            ordenes = (
                filtrar_ordenes_trabajo(usuario, OrdenTrabajo.objects.all())
                .filter(proyecto=proyecto)
                .order_by("-created_at")
            )

        archivos = [
            archivo
            for archivo in (
                proyecto.archivos
                .filter(is_active=True)
                .select_related("usuario")
                .order_by("-fecha_documento", "-created_at")
            )
            if puede_ver_archivo_proyecto(usuario, archivo)
        ]
        for archivo in archivos:
            archivo.puede_retirar = puede_retirar_archivo_proyecto(usuario, archivo)

        contexto.update(
            {
                "acciones": acciones_disponibles(usuario, proyecto, ACCIONES_PROYECTO),
                "listo_para_finalizar": puede_finalizar_proyecto(usuario, proyecto),
                "avance_equipos": _avance_equipos(proyecto),
                "hitos": _hitos(proyecto),
                "detalles": detalles,
                "ver_importes": ver_importes,
                "margen": margen,
                "ordenes": ordenes,
                "editar_datos": puede_editar_datos_proyecto(usuario, proyecto),
                "editar_items": puede_editar_items_proyecto(usuario, proyecto),
                "archivos": archivos,
                "form_retirar": RetirarArchivoForm(auto_id=False),
                "ver_agenda_obras": puede_ver_agenda_obras(usuario),
            }
        )

        if puede_adjuntar_archivo_proyecto(usuario, proyecto):
            contexto["form_archivo"] = ArchivoProyectoForm(
                google_drive=google_drive_esta_conectado(),
            )

        return contexto


class ProyectoAccionView(_ProyectoMixin, AccionView):
    registro = ACCIONES_PROYECTO


# ======================================================
# ARCHIVOS DEL PROYECTO
# ======================================================

class _ArchivoProyectoMixin(_ProyectoMixin):

    def redirigir(self):
        return redirect(
            reverse("portal:proyecto_detalle", args=[self.object.pk]) + "#archivos"
        )

    def archivo_activo(self, proyecto):
        return (
            ProyectoArchivo.objects
            .filter(pk=self.kwargs["archivo_pk"], proyecto=proyecto, is_active=True)
            .first()
        )


class ProyectoArchivoSubirView(_ArchivoProyectoMixin, ObjetoPostView):

    def post(self, request, *args, **kwargs):
        self.object = proyecto = self.get_object()

        if not puede_adjuntar_archivo_proyecto(request.user, proyecto):
            messages.error(request, "No podés adjuntar archivos a este proyecto.")
            return self.redirigir()

        form = ArchivoProyectoForm(
            request.POST, request.FILES, google_drive=google_drive_esta_conectado(),
        )
        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        datos = form.cleaned_data
        adjuntar = (
            adjuntar_archivo_google_drive_proyecto
            if datos.get("origen") == ProyectoArchivo.Origen.GOOGLE_DRIVE
            else adjuntar_archivo_proyecto
        )

        try:
            adjuntar(
                proyecto=proyecto,
                usuario=request.user,
                archivo=datos["archivo"],
                descripcion=datos["descripcion"],
                fecha_documento=datos.get("fecha_documento"),
            )
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        except GoogleDriveServiceError as exc:
            messages.error(request, f"No se pudo subir a Google Drive: {exc}")
        else:
            messages.success(request, "Archivo adjuntado.")

        return self.redirigir()


class ProyectoArchivoView(_ArchivoProyectoMixin, ObjetoAutorizadoMixin, DetailView):
    """Ver o descargar un archivo, validando el acceso como el admin."""

    def get(self, request, *args, **kwargs):
        proyecto = self.get_object()
        archivo = self.archivo_activo(proyecto)

        if archivo is None or not puede_ver_archivo_proyecto(request.user, archivo):
            raise Http404

        return entregar_archivo(archivo)


class ProyectoArchivoRetirarView(_ArchivoProyectoMixin, ObjetoPostView):
    """Retiro lógico: el archivo queda en el historial del proyecto."""

    def post(self, request, *args, **kwargs):
        self.object = proyecto = self.get_object()
        archivo = self.archivo_activo(proyecto)

        if archivo is None or not puede_retirar_archivo_proyecto(request.user, archivo):
            messages.error(request, "No podés retirar ese archivo.")
            return self.redirigir()

        form = RetirarArchivoForm(request.POST)
        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        try:
            retirar_archivo_proyecto(
                archivo_proyecto=archivo,
                usuario=request.user,
                motivo=form.cleaned_data["motivo"],
            )
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        else:
            messages.success(request, "Archivo retirado.")

        return self.redirigir()


# ======================================================
# ALTA Y EDICIÓN DE DATOS GENERALES
# ======================================================

class ProyectoCrearView(PermisoModuloMixin, FormView):
    template_name = "portal/proyecto/form.html"
    form_class = ProyectoForm
    permiso_modulo = staticmethod(puede_crear_proyectos)

    def get_initial(self):
        inicial = {
            "fecha_creacion": timezone.localdate(),
            "responsable": self.request.user.pk,
        }

        # Desde la ficha de una sucursal llega ya elegida.
        sucursal = self.request.GET.get("sucursal", "")
        if sucursal.isdigit():
            inicial["sucursal"] = int(sucursal)

        return inicial

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        sucursal = self.request.GET.get("sucursal", "")
        if sucursal.isdigit():
            contexto["volver_sucursal"] = int(sucursal)
        return contexto

    def form_valid(self, form):
        form.instance.creado_por = self.request.user
        proyecto = form.save()
        messages.success(
            self.request,
            f"Proyecto {proyecto.codigo} creado. Ahora cargá los ítems del presupuesto.",
        )
        return redirect("portal:proyecto_detalle", pk=proyecto.pk)


class ProyectoEditarView(_ProyectoMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/proyecto/form.html"
    context_object_name = "proyecto"

    def _preparar(self):
        self.object = self.get_object()

        if not puede_editar_datos_proyecto(self.request.user, self.object):
            messages.error(self.request, "No podés modificar este proyecto.")
            return redirect(self.url_detalle, pk=self.object.pk)

        return None

    def get(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        return self.render_to_response(
            self.get_context_data(form=ProyectoForm(instance=self.object)),
        )

    def post(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        form = ProyectoForm(request.POST, instance=self.object)

        if form.is_valid():
            form.save()
            messages.success(request, "Datos del proyecto actualizados.")
            return redirect(self.url_detalle, pk=self.object.pk)

        return self.render_to_response(self.get_context_data(form=form))


# ======================================================
# ÍTEMS DEL PRESUPUESTO
# ======================================================

class DetalleProyectoView(_ProyectoMixin, ObjetoAutorizadoMixin, DetailView):
    """
    Alta (sin ``detalle_pk``) o edición de un ítem. Guarda
    siempre con los servicios de la app Proyecto, que
    recalculan importes y totales.
    """

    template_name = "portal/proyecto/detalle_form.html"
    context_object_name = "proyecto"

    def _preparar(self):
        self.object = proyecto = self.get_object()
        usuario = self.request.user

        if not puede_editar_items_proyecto(usuario, proyecto):
            messages.error(
                self.request,
                "El presupuesto ya fue aceptado: sus ítems no se pueden modificar.",
            )
            return redirect(self.url_detalle, pk=proyecto.pk)

        self.detalle = None
        detalle_pk = self.kwargs.get("detalle_pk")

        if detalle_pk:
            self.detalle = (
                ProyectoDetalle.objects
                .filter(pk=detalle_pk, proyecto=proyecto, is_active=True)
                .select_related("item_catalogo")
                .first()
            )
            if self.detalle is None:
                raise Http404

        self.con_precios = puede_ver_costos_del_proyecto(usuario, proyecto)
        return None

    def _form(self, data=None):
        inicial = DetalleProyectoForm.inicial_desde(self.detalle) if self.detalle else None
        return DetalleProyectoForm(data, initial=inicial, con_precios=self.con_precios)

    def _contexto(self, form):
        return self.get_context_data(form=form, detalle=self.detalle)

    def get(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        return self.render_to_response(self._contexto(self._form()))

    def _guardar(self, form):
        datos = form.cleaned_data
        valores = {
            "item_catalogo": datos["item_catalogo"],
            "descripcion": datos.get("descripcion", ""),
            "cantidad": datos["cantidad"],
            "observaciones": datos.get("observaciones", ""),
        }

        if self.con_precios:
            # Precio vacío o cero: el servicio toma el de lista.
            valores["precio_unitario"] = datos.get("precio_unitario") or CERO
            valores["descuento_importe"] = datos.get("descuento_importe") or CERO
            valores["impuestos_importe"] = datos.get("impuestos_importe") or CERO

        if self.detalle is None:
            crear_detalle_proyecto(
                proyecto=self.object,
                forzar=es_superadmin(self.request.user),
                **valores,
            )
            return "Ítem agregado."

        cambio_item = "item_catalogo" in form.changed_data

        if cambio_item:
            # Otro ítem: descripción y precio vuelven a salir del
            # catálogo, salvo que se hayan escrito a mano ahora.
            if "descripcion" not in form.changed_data:
                valores.pop("descripcion")
            if "precio_unitario" not in form.changed_data:
                valores.pop("precio_unitario", None)

        actualizar_detalle_proyecto(
            detalle=self.detalle,
            reiniciar_desde_origen=cambio_item,
            forzar=es_superadmin(self.request.user),
            **valores,
        )
        return "Ítem actualizado."

    def post(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        form = self._form(request.POST)

        if form.is_valid():
            try:
                mensaje = self._guardar(form)
            except ValidationError as exc:
                form.add_error(None, mensajes_de_error(exc))
            else:
                messages.success(request, mensaje)
                return redirect(reverse(self.url_detalle, args=[self.object.pk]) + "#items")

        return self.render_to_response(self._contexto(form))


class DetalleProyectoEliminarView(_ProyectoMixin, ObjetoPostView):
    def post(self, request, *args, **kwargs):
        self.object = proyecto = self.get_object()

        if not puede_editar_items_proyecto(request.user, proyecto):
            messages.error(
                request,
                "El presupuesto ya fue aceptado: sus ítems no se pueden modificar.",
            )
            return self.redirigir()

        detalle = (
            ProyectoDetalle.objects
            .filter(pk=kwargs["detalle_pk"], proyecto=proyecto)
            .first()
        )
        if detalle is None:
            raise Http404

        eliminar_detalle_proyecto(detalle=detalle, forzar=es_superadmin(request.user))
        messages.success(request, "Ítem quitado.")
        return self.redirigir()


# ======================================================
# PRESUPUESTO EN PDF
# ======================================================

class ProyectoPresupuestoView(_ProyectoMixin, ObjetoAutorizadoMixin, DetailView):
    """
    El PDF del presupuesto con lo guardado desde el admin
    (leyendas, aclaraciones...). Lleva precios: solo para
    quien puede ver los importes del proyecto.
    """

    def get(self, request, *args, **kwargs):
        proyecto = self.get_object()

        if not puede_ver_costos_del_proyecto(request.user, proyecto):
            raise Http404

        opciones = presupuesto_opciones.cargar_opciones(
            proyecto, contexto_presupuesto(proyecto),
        )
        contenido, nombre = generar_pdf_proyecto(
            proyecto, presupuesto_opciones.con_firma(opciones, request.user),
        )

        respuesta = HttpResponse(contenido, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'
        return respuesta
