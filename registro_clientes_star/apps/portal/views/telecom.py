"""
Presupuestos Telecom en el portal: listado, alta y edición,
ficha con el circuito (enviar, aprobar, rechazar, volver a
borrador, cancelar, generar OT), líneas de mano de obra y de
materiales y el resumen con los factores de zona y recargo.

Todo pasa por los mismos modelos y servicios que el admin
(apps/telecom): el portal no agrega reglas de negocio propias.
"""

from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import DetailView, FormView, ListView

from apps.common import presupuesto_opciones
from apps.common.choices import (
    EstadoOrdenTrabajoChoices,
    EstadoPresupuestoTelecomChoices as Estado,
    TipoConceptoTelecomChoices as TipoConcepto,
    TipoTrabajoTelecomChoices,
)
from apps.cuenta_cliente.models import Sucursal
from apps.telecom.models import DetallePresupuestoTelecom, PresupuestoTelecom, ZonaTelecom
from apps.usuarios.services.roles import tiene_acceso_global

from ..acciones import ACCIONES_TELECOM, acciones_disponibles
from ..exportar import columnas_presupuesto_telecom
from ..forms import LineaTelecomForm, PresupuestoTelecomForm, sucursales_telecom
from ..mixins import AlcanceQuerysetMixin, ObjetoAutorizadoMixin, PermisoModuloMixin
from ..reglas import (
    puede_consultar_telecom,
    puede_crear_presupuesto_telecom,
    puede_editar_datos_telecom,
    puede_editar_lineas_telecom,
)
from .base import AccionView, ExportarCsvMixin, ObjetoPostView, mensajes_de_error


ESTADOS_ABIERTOS = (Estado.BORRADOR, Estado.ENVIADO, Estado.APROBADO)

# Bloques de líneas: slug de la URL → tipo de ítem y títulos.
BLOQUES = {
    "mano-de-obra": {
        "tipo": TipoConcepto.MANO_DE_OBRA,
        "titulo": "Mano de obra (ARS)",
        "item": "ítem de mano de obra",
    },
    "materiales": {
        "tipo": TipoConcepto.MATERIAL,
        "titulo": "Materiales (USD)",
        "item": "material",
    },
}
SLUG_DE_TIPO = {datos["tipo"]: slug for slug, datos in BLOQUES.items()}


def filtrar_presupuestos_telecom(usuario, queryset):
    """Alcance: como en clientes y sucursales, el acceso global."""

    return queryset if tiene_acceso_global(usuario) else queryset.none()


def _ver_presupuesto(usuario, presupuesto) -> bool:
    return puede_consultar_telecom(usuario)


class _TelecomMixin:
    model = PresupuestoTelecom
    permiso_modulo = staticmethod(puede_consultar_telecom)
    filtro_alcance = staticmethod(filtrar_presupuestos_telecom)
    regla_ver = staticmethod(_ver_presupuesto)
    url_detalle = "portal:telecom_detalle"


# ======================================================
# LISTADO
# ======================================================

def _por_numero_remito(texto):
    """Filtro por remito: "0001-00000015" o "15"."""

    punto_venta, _, numero = texto.rpartition("-")
    if not numero.isdecimal() or len(numero) > 9:
        return Q(pk__in=())

    filtro = Q(remito_numero=int(numero))
    if punto_venta.isdecimal() and len(punto_venta) <= 4:
        filtro &= Q(remito_punto_venta=int(punto_venta))
    return filtro


class TelecomListaView(_TelecomMixin, AlcanceQuerysetMixin, ExportarCsvMixin, ListView):
    template_name = "portal/telecom/lista.html"
    context_object_name = "presupuestos"
    paginate_by = 25
    nombre_csv = "presupuestos-telecom"
    columnas_csv = staticmethod(columnas_presupuesto_telecom)

    def filtro_estado(self) -> str:
        estado = self.request.GET.get("estado", "abiertas")
        validos = {"abiertas", "todas", *Estado.values}
        return estado if estado in validos else "abiertas"

    def filtro_tipo(self) -> str:
        valor = self.request.GET.get("tipo", "")
        return valor if valor in TipoTrabajoTelecomChoices.values else ""

    def filtro_zona(self):
        valor = self.request.GET.get("zona", "")
        return int(valor) if valor.isdigit() else None

    def filtro_remito(self) -> str:
        valor = self.request.GET.get("remito", "")
        return valor if valor in ("con", "sin") else ""

    def get_queryset(self):
        queryset = super().get_queryset()

        if self.filtro_remito():
            queryset = queryset.filter(remito_numero__isnull=self.filtro_remito() == "sin")

        estado = self.filtro_estado()
        if estado == "abiertas":
            queryset = queryset.filter(estado__in=ESTADOS_ABIERTOS)
        elif estado != "todas":
            queryset = queryset.filter(estado=estado)

        if self.filtro_tipo():
            queryset = queryset.filter(tipo_trabajo=self.filtro_tipo())

        if self.filtro_zona():
            queryset = queryset.filter(zona_id=self.filtro_zona())

        self.sucursal = None
        valor = self.request.GET.get("sucursal", "")
        if valor.isdigit():
            queryset = queryset.filter(sucursal_id=int(valor))
            self.sucursal = Sucursal.objects.filter(pk=int(valor)).first()

        busqueda = self.request.GET.get("q", "").strip()
        if busqueda:
            # Lo mismo que busca el admin.
            queryset = queryset.filter(
                _por_numero_remito(busqueda)
                | Q(codigo__icontains=busqueda)
                | Q(codigo_wo__icontains=busqueda)
                | Q(sitio_obra__icontains=busqueda)
                | Q(sucursal__nombre__icontains=busqueda)
                | Q(sucursal__cuenta_cliente__codigo__icontains=busqueda)
                | Q(sucursal__cuenta_cliente__razon_social__icontains=busqueda)
            )

        return (
            queryset
            .select_related("sucursal", "sucursal__cuenta_cliente", "zona")
            .order_by("-fecha_solicitud", "-created_at")
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(
            {
                "estado": self.filtro_estado(),
                "estados": Estado.choices,
                "tipo": self.filtro_tipo(),
                "tipos": TipoTrabajoTelecomChoices.choices,
                "zona": self.filtro_zona(),
                "remito": self.filtro_remito(),
                "zonas": ZonaTelecom.objects.filter(is_active=True).order_by("provincia"),
                "q": self.request.GET.get("q", "").strip(),
                "sucursal_filtro": self.sucursal,
                "puede_crear": puede_crear_presupuesto_telecom(self.request.user),
            }
        )
        return contexto


# ======================================================
# ALTA Y EDICIÓN
# ======================================================

class TelecomCrearView(PermisoModuloMixin, FormView):
    template_name = "portal/telecom/form.html"
    form_class = PresupuestoTelecomForm
    permiso_modulo = staticmethod(puede_crear_presupuesto_telecom)

    def _sucursal_inicial(self):
        valor = self.request.GET.get("sucursal", "")
        return int(valor) if valor.isdigit() else None

    def get_initial(self):
        inicial = {"fecha_solicitud": timezone.localdate()}
        if self._sucursal_inicial():
            inicial["sucursal"] = self._sucursal_inicial()
            sucursal = sucursales_telecom().filter(pk=inicial["sucursal"]).first()
            if sucursal:
                inicial["sitio_obra"] = sucursal.domicilio
        return inicial

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["volver_sucursal"] = self._sucursal_inicial()
        return contexto

    def form_valid(self, form):
        presupuesto = form.save()
        messages.success(
            self.request,
            f"Presupuesto {presupuesto.codigo} creado. Ahora cargá la mano de obra y los materiales.",
        )
        return redirect("portal:telecom_detalle", pk=presupuesto.pk)


class TelecomEditarView(_TelecomMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/telecom/form.html"
    context_object_name = "presupuesto"

    def _preparar(self):
        self.object = self.get_object()
        if not puede_editar_datos_telecom(self.request.user, self.object):
            messages.error(self.request, "No podés modificar este presupuesto en su estado actual.")
            return redirect(self.url_detalle, pk=self.object.pk)
        return None

    def get(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta
        form = PresupuestoTelecomForm(instance=self.object)
        return self.render_to_response(self.get_context_data(form=form))

    def post(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        form = PresupuestoTelecomForm(request.POST, instance=self.object)
        if form.is_valid():
            form.save()
            messages.success(request, "Datos del presupuesto actualizados.")
            return redirect(self.url_detalle, pk=self.object.pk)

        return self.render_to_response(self.get_context_data(form=form))


# ======================================================
# FICHA
# ======================================================

def resumen_presupuesto(presupuesto, lineas) -> dict:
    """
    Lo mismo que el resumen del admin: composición, mano de obra
    con los factores y los totales (pesos y dólares por separado,
    sin inventar un tipo de cambio).
    """

    composicion = []
    for slug, bloque in BLOQUES.items():
        propias = [linea for linea in lineas if linea.tipo == bloque["tipo"]]
        composicion.append(
            {
                "titulo": "Mano de obra" if slug == "mano-de-obra" else "Materiales",
                "cantidad": len(propias),
                "total": sum((linea.subtotal for linea in propias), Decimal("0")),
                "moneda": "ARS" if slug == "mano-de-obra" else "USD",
            }
        )

    return {
        "composicion": composicion,
        "subtotal_mano_obra": presupuesto.subtotal_mano_obra,
        "factor_zona": presupuesto.factor_multiplicador_zona,
        "factor_recargo": presupuesto.factor_recargo,
        "total_mano_obra": presupuesto.total_mano_obra_ajustado,
        "materiales": presupuesto.subtotal_materiales,
    }


class TelecomDetalleView(_TelecomMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/telecom/detalle.html"
    context_object_name = "presupuesto"

    def get_queryset(self):
        return super().get_queryset().select_related(
            "sucursal",
            "sucursal__cuenta_cliente",
            "zona",
            "recargo",
            "usuario_envio",
            "usuario_respuesta",
            "usuario_cancelacion",
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        presupuesto = self.object

        lineas = list(presupuesto.detalles.order_by("id"))
        bloques = [
            {
                "slug": slug,
                "titulo": bloque["titulo"],
                "item": bloque["item"],
                "lineas": [linea for linea in lineas if linea.tipo == bloque["tipo"]],
            }
            for slug, bloque in BLOQUES.items()
        ]

        contexto.update(
            {
                "acciones": acciones_disponibles(usuario, presupuesto, ACCIONES_TELECOM),
                "bloques": bloques,
                "resumen": resumen_presupuesto(presupuesto, lineas),
                "ordenes": presupuesto.ordenes_trabajo.order_by("pk"),
                "editar_datos": puede_editar_datos_telecom(usuario, presupuesto),
                "editar_lineas": puede_editar_lineas_telecom(usuario, presupuesto),
                "es_borrador": presupuesto.estado == Estado.BORRADOR,
                "estado_ot_cancelada": EstadoOrdenTrabajoChoices.CANCELADA,
            }
        )
        return contexto


class TelecomAccionView(_TelecomMixin, AccionView):
    registro = ACCIONES_TELECOM


class TelecomPresupuestoPdfView(_TelecomMixin, ObjetoAutorizadoMixin, DetailView):
    """El PDF con las opciones guardadas desde el admin (leyendas, firma...)."""

    def get(self, request, *args, **kwargs):
        from apps.telecom.services.presupuesto_pdf import (
            contexto_presupuesto,
            generar_pdf_telecom,
        )

        presupuesto = self.get_object()
        opciones = presupuesto_opciones.cargar_opciones(
            presupuesto, contexto_presupuesto(presupuesto),
        )
        contenido, nombre = generar_pdf_telecom(
            presupuesto, presupuesto_opciones.con_firma(opciones, request.user),
        )

        respuesta = HttpResponse(contenido, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'
        return respuesta


# ======================================================
# LÍNEAS
# ======================================================

# Campos que el modelo copia del ítem al guardar (no los valida
# full_clean antes de esa copia).
CAMPOS_COPIADOS = ("codigo_npa", "nombre_concepto", "tipo", "moneda", "precio_unitario", "subtotal")


class LineaTelecomView(_TelecomMixin, ObjetoAutorizadoMixin, DetailView):
    """
    Alta de una línea en un bloque (``bloque`` = mano-de-obra o
    materiales) o cambio de cantidad y nota de una existente
    (``linea_pk``). Guarda con el modelo, que copia el precio del
    ítem y recalcula los totales del presupuesto.
    """

    template_name = "portal/telecom/linea_form.html"
    context_object_name = "presupuesto"

    def _preparar(self):
        self.object = presupuesto = self.get_object()

        if not puede_editar_lineas_telecom(self.request.user, presupuesto):
            messages.error(
                self.request,
                "Las líneas solo se cambian con el presupuesto en borrador. Usá «Volver a borrador».",
            )
            return redirect(self.url_detalle, pk=presupuesto.pk)

        self.linea = None
        linea_pk = self.kwargs.get("linea_pk")

        if linea_pk:
            self.linea = presupuesto.detalles.filter(pk=linea_pk).first()
            if self.linea is None:
                raise Http404
            self.slug = SLUG_DE_TIPO[self.linea.tipo]
        else:
            self.slug = self.kwargs["bloque"]
            if self.slug not in BLOQUES:
                raise Http404

        self.bloque = BLOQUES[self.slug]
        return None

    def _form(self, data=None):
        inicial = {"cantidad": self.linea.cantidad, "nota": self.linea.nota} if self.linea else None
        return LineaTelecomForm(data, initial=inicial, tipo=self.bloque["tipo"], detalle=self.linea)

    def _contexto(self, form):
        return self.get_context_data(form=form, linea=self.linea, bloque=self.bloque, slug=self.slug)

    def get(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta
        return self.render_to_response(self._contexto(self._form()))

    def post(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        form = self._form(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    if self.linea is None:
                        linea = DetallePresupuestoTelecom(
                            presupuesto=self.object,
                            concepto=form.cleaned_data["concepto"],
                            cantidad=form.cleaned_data["cantidad"],
                            nota=form.cleaned_data["nota"],
                        )
                        mensaje = "Línea agregada."
                    else:
                        linea = self.linea
                        linea.cantidad = form.cleaned_data["cantidad"]
                        linea.nota = form.cleaned_data["nota"]
                        mensaje = "Línea actualizada."

                    linea.full_clean(exclude=CAMPOS_COPIADOS)
                    linea.save()
            except ValidationError as exc:
                form.add_error(None, mensajes_de_error(exc))
            else:
                messages.success(request, mensaje)
                return redirect(_url_ficha(self.object, self.slug))

        return self.render_to_response(self._contexto(form))


def _url_ficha(presupuesto, ancla=""):
    url = reverse("portal:telecom_detalle", args=[presupuesto.pk])
    return f"{url}#{ancla}" if ancla else url


class LineaTelecomEliminarView(_TelecomMixin, ObjetoPostView):
    def post(self, request, *args, **kwargs):
        self.object = presupuesto = self.get_object()

        if not puede_editar_lineas_telecom(request.user, presupuesto):
            messages.error(request, "Las líneas solo se cambian con el presupuesto en borrador.")
            return self.redirigir()

        linea = presupuesto.detalles.filter(pk=kwargs["linea_pk"]).first()
        if linea is None:
            raise Http404

        slug = SLUG_DE_TIPO[linea.tipo]
        linea.delete()
        messages.success(request, "Línea quitada.")
        return redirect(_url_ficha(presupuesto, slug))
