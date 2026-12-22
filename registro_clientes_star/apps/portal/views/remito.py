"""
Remitos en el portal: listado, alta suelta o desde un presupuesto
Telecom o un proyecto, ítems, emisión, anulación y PDF.

Las reglas son las de apps/remito, las mismas que usa el admin.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import OuterRef, Q, Subquery
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, FormView, ListView, TemplateView

from apps.common import presupuesto_opciones
from apps.common.choices import EstadoRemitoChoices as Estado
from apps.remito.models import DetalleRemito, Remito, SeguimientoRemito
from apps.remito.services.crear import crear_remito_desde
from apps.remito.services.diseno import MENSAJES, diseno_guardado, procesar_diseno
from apps.remito.services.origen import buscar_origen
from apps.remito.services.remito_pdf import generar_pdf_remito
from apps.remito.services.seguimiento import historial, registrar_seguimiento
from apps.remito.services.telecom import documento_telecom, registrar_cambios_pdf
from apps.usuarios.services.roles import tiene_acceso_global

from ..acciones import ACCIONES_REMITO, acciones_disponibles
from ..exportar import columnas_remito
from ..forms import DetalleRemitoForm, ModificarRemitoForm, RemitoForm, SeguimientoForm
from ..mixins import AlcanceQuerysetMixin, ObjetoAutorizadoMixin, PermisoModuloMixin
from ..reglas import (
    puede_consultar_remitos,
    puede_consultar_telecom,
    puede_crear_remitos,
    puede_editar_remito,
    puede_gestionar_remitos,
    puede_modificar_pdf_remito,
    puede_registrar_seguimiento_remito,
)
from .base import (
    AccionView,
    ExportarCsvMixin,
    ObjetoPostView,
    errores_de_formulario,
    mensajes_de_error,
)


SOLO_BORRADOR = "El remito solo se modifica en borrador."


def _respuesta_pdf(contenido, nombre):
    respuesta = HttpResponse(contenido, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'
    return respuesta


class _RemitoMixin:
    model = Remito
    permiso_modulo = staticmethod(puede_consultar_remitos)
    filtro_alcance = staticmethod(
        lambda usuario, queryset: queryset if tiene_acceso_global(usuario) else queryset.none()
    )
    regla_ver = staticmethod(lambda usuario, remito: puede_consultar_remitos(usuario))
    url_detalle = "portal:remito_detalle"


class RemitoListaView(_RemitoMixin, AlcanceQuerysetMixin, ExportarCsvMixin, ListView):
    template_name = "portal/remito/lista.html"
    context_object_name = "remitos"
    paginate_by = 25
    nombre_csv = "remitos"
    columnas_csv = staticmethod(columnas_remito)

    def filtro_estado(self) -> str:
        estado = self.request.GET.get("estado", "")
        return estado if estado in Estado.values else ""

    def get_queryset(self):
        queryset = super().get_queryset().select_related(
            "sucursal__cuenta_cliente", "presupuesto_telecom", "proyecto", "usuario_emision",
        ).annotate(
            ultima_novedad=Subquery(
                SeguimientoRemito.objects.filter(remito=OuterRef("pk"))
                .order_by("-fecha", "-pk")
                .values("comentario")[:1]
            ),
        )

        if self.filtro_estado():
            queryset = queryset.filter(estado=self.filtro_estado())

        q = self.request.GET.get("q", "").strip()
        if q:
            filtro = (
                Q(codigo__icontains=q)
                | Q(referencia__icontains=q)
                | Q(sucursal__nombre__icontains=q)
                | Q(sucursal__cuenta_cliente__razon_social__icontains=q)
                | Q(sucursal__cuenta_cliente__apellido__icontains=q)
                | Q(presupuesto_telecom__codigo__icontains=q)
                | Q(presupuesto_telecom__codigo_wo__icontains=q)
                | Q(domicilio_entrega__icontains=q)
                | Q(proyecto__codigo__icontains=q)
            )
            # "0002-00000015" o "15"
            punto_venta, _, numero = q.rpartition("-")
            if numero.isdecimal() and len(numero) <= 9:
                por_numero = Q(numero=int(numero))
                if punto_venta.isdecimal() and len(punto_venta) <= 4:
                    por_numero &= Q(punto_venta=int(punto_venta))
                filtro |= por_numero
            queryset = queryset.filter(filtro)

        return queryset.order_by("-fecha", "-pk")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(
            {
                "estado": self.filtro_estado(),
                "estados": Estado.choices,
                "q": self.request.GET.get("q", "").strip(),
                "puede_disenar": puede_gestionar_remitos(self.request.user),
                "puede_crear": puede_crear_remitos(self.request.user),
            }
        )
        return contexto


# ======================================================
# ALTA Y EDICIÓN
# ======================================================

class RemitoCrearView(PermisoModuloMixin, FormView):
    template_name = "portal/remito/form.html"
    form_class = RemitoForm
    permiso_modulo = staticmethod(puede_crear_remitos)

    def get_initial(self):
        return {"fecha": timezone.localdate()}

    def form_valid(self, form):
        remito = form.save()
        messages.success(self.request, "Borrador creado. Ahora cargá los ítems que se entregan.")
        return redirect("portal:remito_detalle", pk=remito.pk)


class RemitoDesdeView(PermisoModuloMixin, View):
    """Borrador con lo que falta entregar de un presupuesto o proyecto."""

    http_method_names = ["post"]
    permiso_modulo = staticmethod(puede_crear_remitos)

    def post(self, request, tipo, origen_pk):
        origen = buscar_origen(request.user, tipo, origen_pk)
        if origen is None:
            raise Http404

        try:
            remito = crear_remito_desde(origen)
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
            return redirect(f"portal:{tipo}_detalle", pk=origen.pk)

        messages.success(request, "Borrador creado. Ajustá lo que se entrega y emitilo.")
        return redirect("portal:remito_detalle", pk=remito.pk)


class _EdicionRemitoView(_RemitoMixin, ObjetoAutorizadoMixin, DetailView):
    """GET y POST de un formulario sobre un remito en borrador."""

    context_object_name = "remito"

    def crear_form(self, data=None):
        raise NotImplementedError

    def dispatch_borrador(self, data=None):
        self.object = self.get_object()

        if not puede_editar_remito(self.request.user, self.object):
            messages.error(self.request, SOLO_BORRADOR)
            return redirect(self.url_detalle, pk=self.object.pk)

        form = self.crear_form(data)
        if data is not None and form.is_valid():
            form.save()
            messages.success(self.request, "Remito actualizado.")
            return redirect(self.url_detalle, pk=self.object.pk)

        return self.render_to_response(self.get_context_data(form=form))

    def get(self, request, *args, **kwargs):
        return self.dispatch_borrador()

    def post(self, request, *args, **kwargs):
        return self.dispatch_borrador(request.POST)


class RemitoEditarView(_EdicionRemitoView):
    template_name = "portal/remito/form.html"

    def crear_form(self, data=None):
        return RemitoForm(data, instance=self.object)


class RemitoItemView(_EdicionRemitoView):
    template_name = "portal/remito/item_form.html"

    def crear_form(self, data=None):
        item_pk = self.kwargs.get("item_pk")
        if item_pk:
            self.item = self.object.detalles.filter(pk=item_pk).first()
            if self.item is None:
                raise Http404
            return DetalleRemitoForm(data, instance=self.item)

        self.item = None
        return DetalleRemitoForm(data, instance=DetalleRemito(remito=self.object))

    def get_context_data(self, **kwargs):
        return super().get_context_data(item=self.item, **kwargs)


class RemitoItemEliminarView(_RemitoMixin, ObjetoPostView):
    def post(self, request, *args, **kwargs):
        self.object = self.get_object()

        if not puede_editar_remito(request.user, self.object):
            messages.error(request, SOLO_BORRADOR)
            return self.redirigir()

        item = self.object.detalles.filter(pk=kwargs["item_pk"]).first()
        if item is None:
            raise Http404

        item.delete()
        messages.success(request, "Ítem quitado.")
        return self.redirigir()


# ======================================================
# FICHA, ACCIONES Y PDF
# ======================================================

class RemitoDetalleView(_RemitoMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/remito/detalle.html"
    context_object_name = "remito"

    def get_queryset(self):
        return super().get_queryset().select_related(
            "sucursal__cuenta_cliente",
            "presupuesto_telecom",
            "proyecto",
            "usuario_emision",
            "usuario_entrega",
            "usuario_anulacion",
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario, remito = self.request.user, self.object
        contexto.update(
            {
                "acciones": acciones_disponibles(usuario, remito, ACCIONES_REMITO),
                "documento": documento_telecom(remito) if remito.generado_por_telecom else None,
                "items": remito.detalles.order_by("pk"),
                "editar": puede_editar_remito(usuario, remito),
                "modificar": puede_modificar_pdf_remito(usuario, remito),
                "ver_telecom": puede_consultar_telecom(usuario),
                "historial": historial(remito),
                "form_seguimiento": (
                    SeguimientoForm()
                    if puede_registrar_seguimiento_remito(usuario, remito) else None
                ),
            }
        )
        return contexto


class RemitoDisenoView(PermisoModuloMixin, TemplateView):
    """Diseño base, del que parte cada remito nuevo."""

    template_name = "portal/remito/diseno.html"
    permiso_modulo = staticmethod(puede_gestionar_remitos)

    def get(self, request, *args, **kwargs):
        form, _ = procesar_diseno(None, request.user)
        return self.render_to_response(self.get_context_data(form=form, diseno=diseno_guardado()))

    def post(self, request, *args, **kwargs):
        form, resultado = procesar_diseno(request.POST, request.user)

        if resultado is None:
            return self.render_to_response(
                self.get_context_data(form=form, diseno=diseno_guardado())
            )
        if resultado in MENSAJES:
            messages.success(request, MENSAJES[resultado])
            return redirect("portal:remito_diseno")

        return _respuesta_pdf(*resultado)


class RemitoModificarView(_RemitoMixin, ObjetoAutorizadoMixin, DetailView):
    """
    Textos del remito y qué se imprime. Es lo mismo que «Preparar
    remito» del admin: se guarda en el presupuesto Telecom.
    """

    template_name = "portal/remito/modificar.html"
    context_object_name = "remito"

    def dispatch_modificar(self, data=None):
        from apps.telecom.services.presupuesto_pdf import (
            contexto_presupuesto,
            generar_pdf_telecom,
        )

        op = presupuesto_opciones
        usuario = self.request.user
        self.object = remito = self.get_object()

        if not puede_modificar_pdf_remito(usuario, remito):
            messages.error(self.request, "No podés modificar este remito.")
            return redirect(self.url_detalle, pk=remito.pk)

        presupuesto = remito.presupuesto_telecom
        contexto = contexto_presupuesto(presupuesto)
        opciones = op.cargar_opciones(presupuesto, contexto)
        form = ModificarRemitoForm(data, initial={**opciones, "fecha": op.fecha_de(opciones)})
        accion = (data or {}).get("accion")

        if accion == "restablecer":
            nuevas = op.opciones_por_defecto(contexto)
        elif data is not None and form.is_valid():
            nuevas = {
                **opciones, **form.cleaned_data,
                "fecha": form.cleaned_data["fecha"].isoformat(),
            }
        else:
            return self.render_to_response(
                self.get_context_data(
                    form=form, tiene_configuracion=op.tiene_configuracion(presupuesto),
                )
            )

        if accion == "vista_previa":
            contenido, nombre = generar_pdf_telecom(presupuesto, op.con_firma(nuevas, usuario))
            return _respuesta_pdf(contenido, nombre)

        op.guardar_opciones(presupuesto, nuevas, usuario, contexto)
        registrar_cambios_pdf(presupuesto, usuario, opciones, nuevas)
        messages.success(self.request, "Se guardaron los cambios del remito.")
        return redirect(self.url_detalle, pk=remito.pk)

    def get(self, request, *args, **kwargs):
        return self.dispatch_modificar()

    def post(self, request, *args, **kwargs):
        return self.dispatch_modificar(request.POST)


class RemitoAccionView(_RemitoMixin, AccionView):
    registro = ACCIONES_REMITO


class RemitoSeguimientoView(_RemitoMixin, ObjetoPostView):
    def post(self, request, *args, **kwargs):
        self.object = remito = self.get_object()

        if not puede_registrar_seguimiento_remito(request.user, remito):
            messages.error(request, "No podés registrar novedades en este remito.")
            return self.redirigir()

        form = SeguimientoForm(request.POST)
        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return self.redirigir()

        try:
            registrar_seguimiento(
                remito=remito, usuario=request.user, comentario=form.cleaned_data["comentario"],
            )
        except ValidationError as exc:
            messages.error(request, mensajes_de_error(exc))
        else:
            messages.success(request, "Novedad registrada.")

        return self.redirigir()


class RemitoPdfView(_RemitoMixin, ObjetoAutorizadoMixin, DetailView):
    def get(self, request, *args, **kwargs):
        remito = self.get_object()
        if remito.generado_por_telecom:
            return redirect("portal:telecom_pdf", pk=remito.presupuesto_telecom_id)

        contenido, nombre = generar_pdf_remito(remito, request.user)
        return _respuesta_pdf(contenido, nombre)
