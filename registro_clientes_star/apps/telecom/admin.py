from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.http import HttpResponseNotAllowed, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.translation import gettext_lazy as _

from django.contrib.admin.widgets import AutocompleteSelect

from apps.common.choices import (
    EstadoPresupuestoTelecomChoices,
    TipoConceptoTelecomChoices,
)

from .forms import PresupuestoTelecomAdminForm
from .models import (
    ZonaTelecom,
    NpaTelecom,
    ConceptoTelecom,
    ConfiguracionTelecom,
    RecargoTelecom,
    PresupuestoTelecom,
    DetallePresupuestoTelecom,
)
from unfold.admin import ModelAdmin, TabularInline
from apps.common.admin_layout import FichaAdminMixin
from apps.common.presupuesto_admin import PresupuestoPDFAdminMixin

from apps.common.autocompletar import AutocompletarAdminMixin


# ======================================================
# ZONA
# ======================================================

@admin.register(ZonaTelecom)
class ZonaTelecomAdmin(ModelAdmin):

    list_display = (
        "codigo",
        "provincia",
        "region",
        "ciudad_cabecera",
        "factor_multiplicador",
        "is_active",
    )

    search_fields = (
        "codigo",
        "provincia",
        "region",
        "ciudad_cabecera",
    )

    list_filter = (
        "region",
        "is_active",
    )

    readonly_fields = (
        "codigo",
    )

    ordering = (
        "provincia",
    )


# ======================================================
# CONFIGURACIÓN (cliente Telecom)
# ======================================================

@admin.register(ConfiguracionTelecom)
class ConfiguracionTelecomAdmin(ModelAdmin):

    list_display = (
        "__str__",
        "cuenta_cliente",
        "updated_at",
    )

    autocomplete_fields = (
        "cuenta_cliente",
    )

    readonly_fields = (
        "updated_at",
    )

    def has_add_permission(self, request):
        # Es una sola fila: una vez creada, se edita.
        return (
            super().has_add_permission(request)
            and not ConfiguracionTelecom.objects.exists()
        )

    def has_delete_permission(self, request, obj=None):
        return False


# ======================================================
# NPA (listas de precios de Telecom)
# ======================================================

class ItemNpaInline(TabularInline):
    model = ConceptoTelecom

    extra = 0

    fields = (
        "codigo_npa",
        "nombre",
        "precio_unitario",
        "is_active",
    )

    show_change_link = True

    ordering = (
        "codigo_npa",
        "nombre",
    )


@admin.register(NpaTelecom)
class NpaTelecomAdmin(ModelAdmin):

    list_display = (
        "numero",
        "tipo",
        "descripcion",
        "vigente",
        "cantidad_items",
        "is_active",
    )

    search_fields = (
        "numero",
        "descripcion",
    )

    list_filter = (
        "tipo",
        "vigente",
    )

    inlines = (
        ItemNpaInline,
    )

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            _cantidad_items=Count("items"),
        )

    @admin.display(description="Ítems", ordering="_cantidad_items")
    def cantidad_items(self, obj):
        return obj._cantidad_items


# ======================================================
# ÍTEM DE NPA (ConceptoTelecom)
# ======================================================

@admin.register(ConceptoTelecom)
class ConceptoTelecomAdmin(ModelAdmin):

    list_display = (
        "codigo_npa",
        "nombre",
        "npa",
        "tipo",
        "moneda",
        "precio_unitario",
        "is_active",
    )

    list_display_links = (
        "codigo_npa",
        "nombre",
    )

    search_fields = (
        "codigo",
        "codigo_npa",
        "nombre",
        "descripcion",
        "npa__numero",
    )

    list_filter = (
        "npa",
        "tipo",
        "is_active",
    )

    fields = (
        "codigo",
        "npa",
        ("codigo_npa", "tipo", "moneda"),
        "nombre",
        "descripcion",
        "precio_unitario",
        "is_active",
    )

    readonly_fields = (
        "codigo",
        "tipo",
        "moneda",
    )

    list_select_related = (
        "npa",
    )

    ordering = (
        "tipo",
        "codigo_npa",
        "nombre",
    )

    def get_search_results(self, request, queryset, search_term):
        """
        Al buscar un ítem desde una línea de presupuesto
        (autocompletar), solo se ofrecen los activos de una
        NPA vigente.
        """

        queryset, duplicados = super().get_search_results(
            request, queryset, search_term
        )

        if request.GET.get("model_name") == "detallepresupuestotelecom":
            queryset = queryset.filter(is_active=True, npa__vigente=True)

            # Bloque de mano de obra o de materiales.
            tipo = request.GET.get("tipo")

            if tipo in TipoConceptoTelecomChoices.values:
                queryset = queryset.filter(tipo=tipo)

        return queryset, duplicados


# ======================================================
# RECARGO
# ======================================================

@admin.register(RecargoTelecom)
class RecargoTelecomAdmin(ModelAdmin):

    list_display = (
        "codigo",
        "tipo",
        "factor",
        "is_active",
    )

    search_fields = (
        "codigo",
    )

    list_filter = (
        "is_active",
    )

    readonly_fields = (
        "codigo",
    )

    ordering = (
        "tipo",
    )


# ======================================================
# INLINE DETALLE
# ======================================================

class _AutocompletarItemPorTipo(AutocompleteSelect):
    """
    Buscador de ítems que solo ofrece los de un tipo
    (lo filtra ConceptoTelecomAdmin.get_search_results).
    """

    def __init__(self, *args, tipo, **kwargs):
        super().__init__(*args, **kwargs)
        self.tipo = tipo

    def get_url(self):
        return f"{super().get_url()}?tipo={self.tipo}"


class DetallePresupuestoTelecomInline(AutocompletarAdminMixin, TabularInline):
    """
    Bloque de líneas de un tipo de ítem Telecom. El
    presupuesto tiene dos: mano de obra y materiales.
    """

    model = DetallePresupuestoTelecom

    # Tipo de ítem del bloque y prefijo de su formulario.
    tipo_bloque = None
    prefijo = None

    extra = 1

    fields = (
        "concepto",
        "codigo_npa",
        "tipo",
        "moneda",
        "cantidad",
        "precio_unitario",
        "subtotal",
        "nota",
    )

    readonly_fields = (
        "codigo_npa",
        "tipo",
        "moneda",
        "precio_unitario",
        "subtotal",
    )

    autocomplete_fields = (
        "concepto",
    )

    # Al elegir el concepto se muestran sus datos y precio,
    # y se recalcula el subtotal (ver common/autocompletar.py).
    autocompletar = {
        "concepto": {
            "codigo_npa": "codigo_npa",
            "nombre_concepto": "nombre",
            "tipo": "tipo",
            "moneda": "moneda",
            "precio_unitario": "precio_unitario",
        },
    }

    autocompletar_calculos = {
        "subtotal": "cantidad * precio_unitario",
    }

    def get_queryset(self, request):
        return super().get_queryset(request).filter(tipo=self.tipo_bloque)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        prefijo = self.prefijo

        return type(
            formset.__name__,
            (formset,),
            {"get_default_prefix": classmethod(lambda cls: prefijo)},
        )

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)

        # Compacta, para que entre en la fila de la planilla.
        if db_field.name == "nota":
            campo.widget.attrs.update({"rows": 2, "style": "min-width: 11rem; height: 3.4rem"})

        return campo

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # Cada bloque solo acepta y ofrece ítems Telecom de su tipo.
        if db_field.name == "concepto":
            kwargs["queryset"] = ConceptoTelecom.objects.filter(
                tipo=self.tipo_bloque
            )
            kwargs["widget"] = _AutocompletarItemPorTipo(
                db_field,
                self.admin_site,
                tipo=self.tipo_bloque,
                using=kwargs.get("using"),
            )

        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    # Las líneas solo se cargan o cambian en borrador.
    def _editable(self, obj):
        return obj is None or obj.estado == EstadoPresupuestoTelecomChoices.BORRADOR

    def has_add_permission(self, request, obj=None):
        return self._editable(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return self._editable(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._editable(obj) and super().has_delete_permission(request, obj)


class DetalleManoDeObraInline(DetallePresupuestoTelecomInline):
    tipo_bloque = TipoConceptoTelecomChoices.MANO_DE_OBRA
    prefijo = "mano_de_obra"
    verbose_name = _("Ítem de mano de obra")
    verbose_name_plural = _("Mano de obra (ARS)")


class DetalleMaterialInline(DetallePresupuestoTelecomInline):
    tipo_bloque = TipoConceptoTelecomChoices.MATERIAL
    prefijo = "materiales"
    verbose_name = _("Ítem de material")
    verbose_name_plural = _("Materiales (USD)")



# ======================================================
# PRESUPUESTO
# ======================================================

@admin.register(PresupuestoTelecom)
class PresupuestoTelecomAdmin(
    PresupuestoPDFAdminMixin, FichaAdminMixin, AutocompletarAdminMixin, ModelAdmin
):

    form = PresupuestoTelecomAdminForm

    # Diseño: ficha + pestañas (ver common/admin_layout.py).
    ficha_secciones = 1
    # Dos bloques de ítems Telecom con un resumen común.
    planilla_inline = ("mano_de_obra", "materiales")
    planilla_resumen_template = (
        "admin/telecom/presupuestotelecom/resumen_planilla.html"
    )
    # Agrega el botón "Remito PDF" a la ficha común.
    change_form_template = "admin/telecom/presupuestotelecom/change_form.html"

    # ======================================================
    # PRESUPUESTO EN PDF (con carácter de remito)
    # ======================================================

    presupuesto_pdf_formato = "remito"

    def presupuesto_pdf_contexto(self, obj):
        from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

        return contexto_presupuesto(obj)

    def presupuesto_pdf_generar(self, obj, opciones):
        from apps.telecom.services.presupuesto_pdf import generar_pdf_telecom

        return generar_pdf_telecom(obj, opciones)

    def presupuesto_pdf_volver(self, request, obj):
        # Se abrió con «Modificar remito», desde la app Remitos.
        if request.GET.get("desde") == "remito" and request.user.has_perm("remito.view_remito"):
            from apps.remito.services.telecom import remito_de

            remito = remito_de(obj)
            if remito:
                return (
                    reverse("admin:remito_remito_change", args=[remito.pk]),
                    "Volver al remito",
                )

        return super().presupuesto_pdf_volver(request, obj)

    def presupuesto_pdf_guardado(self, request, obj, anteriores, nuevas):
        from apps.remito.services.telecom import registrar_cambios_pdf

        registrar_cambios_pdf(obj, request.user, anteriores, nuevas)


    # ======================================================
    # LISTADO
    # ======================================================

    list_display = (
        "codigo",
        "numero_remito",
        "codigo_wo",
        "sitio_obra",
        "cliente",
        "tipo_trabajo",
        "estado",
        "zona",
        "fecha_solicitud",
        "total_mano_obra_ajustado",
        "subtotal_materiales",
        "is_active",
    )

    list_display_links = (
        "codigo",
        "sitio_obra",
    )

    ordering = (
        "-fecha_solicitud",
    )

    # ======================================================
    # BÚSQUEDA
    # ======================================================

    search_fields = (
        "codigo",
        "=remito_numero",
        "codigo_wo",
        "sitio_obra",
        "sucursal__nombre",
        "sucursal__cuenta_cliente__codigo",
        "sucursal__cuenta_cliente__razon_social",
        "sucursal__cuenta_cliente__apellido",
    )

    # ======================================================
    # FILTROS
    # ======================================================

    list_filter = (
        "estado",
        "tipo_trabajo",
        "zona",
        "recargo",
        "fecha_solicitud",
        "is_active",
    )

    date_hierarchy = "fecha_solicitud"

    # ======================================================
    # RELACIONES
    # ======================================================

    autocomplete_fields = (
        "sucursal",
        "zona",
        "recargo",
    )

    # Al elegir la sucursal se carga su dirección como sitio de
    # obra. Al elegir zona o recargo se muestra su factor y el
    # resumen recalcula la mano de obra ajustada.
    autocompletar = {
        "sucursal": {
            "sitio_obra": "domicilio",
        },
        "zona": {
            "factor_multiplicador_zona": "factor_multiplicador",
        },
        "recargo": {
            "factor_recargo": "factor",
        },
    }

    # El sitio de obra escrito a mano no se pisa.
    autocompletar_conservar = ("sitio_obra",)

    # Sin recargo, el factor vuelve a 1.
    autocompletar_al_vaciar = {
        "recargo": {"factor_recargo": "1.00"},
    }

    list_select_related = (
        "sucursal",
        "zona",
        "recargo",
    )

    # ======================================================
    # SOLO LECTURA
    # ======================================================

    readonly_fields = (
        "codigo",
        "numero_remito",
        "estado",
        "fecha_envio",
        "usuario_envio",
        "fecha_respuesta",
        "usuario_respuesta",
        "motivo_rechazo",
        "fecha_cancelacion",
        "usuario_cancelacion",
        "motivo_cancelacion",
        "ordenes_de_trabajo",
        "factor_multiplicador_zona",
        "factor_recargo",
        "subtotal_mano_obra",
        "subtotal_materiales",
        "total_mano_obra_ajustado",
        "created_at",
        "updated_at",
    )

    # ======================================================
    # INLINES
    # ======================================================

    inlines = (
        DetalleManoDeObraInline,
        DetalleMaterialInline,
    )

    # ======================================================
    # ORGANIZACIÓN
    # ======================================================

    fieldsets = (
        (
            "Datos del presupuesto",
            {
                "fields": (
                    (
                        "codigo",
                        "numero_remito",
                        "codigo_wo",
                    ),
                    (
                        "fecha_solicitud",
                        "tipo_trabajo",
                        "estado",
                    ),
                    (
                        "fecha_inicio_prevista",
                        "dias_estimados",
                    ),
                    (
                        "sucursal",
                        "sitio_obra",
                    ),
                    (
                        "zona",
                        "recargo",
                        "distancia_km",
                    ),
                ),
            },
        ),

        (
            "Factores aplicados",
            {
                # En filas separadas: el resumen en vivo los
                # ubica por la clase field-<campo> de cada fila.
                "fields": (
                    "factor_multiplicador_zona",
                    "factor_recargo",
                ),
                "description": (
                    "Se copian de la zona y el recargo al elegirlos. Un "
                    "cambio posterior en el catálogo no los modifica."
                ),
            },
        ),

        (
            "Seguimiento",
            {
                "fields": (
                    ("fecha_envio", "usuario_envio"),
                    ("fecha_respuesta", "usuario_respuesta"),
                    "motivo_rechazo",
                    ("fecha_cancelacion", "usuario_cancelacion"),
                    "motivo_cancelacion",
                    "ordenes_de_trabajo",
                ),
                "description": (
                    "El estado cambia con los botones de arriba: "
                    "Enviar, Aprobar, Rechazar, Volver a borrador, "
                    "Cancelar y Generar OT."
                ),
            },
        ),

        (
            "Observaciones",
            {
                "fields": (
                    "observaciones",
                ),
            },
        ),

        (
            "Auditoría",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                    "is_active",
                ),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        campos = super().get_readonly_fields(request, obj)

        # Definen lo cotizado: después de enviado no se tocan.
        if obj and obj.estado != EstadoPresupuestoTelecomChoices.BORRADOR:
            return (*campos, "sucursal", "zona", "recargo")

        return campos

    # ======================================================
    # COLUMNAS CALCULADAS
    # ======================================================

    @admin.display(description="Remito N°", ordering="remito_numero")
    def numero_remito(self, obj):
        return (obj and obj.remito) or "Sin generar"

    @admin.display(description="Órdenes de trabajo")
    def ordenes_de_trabajo(self, obj):
        from django.utils.html import format_html_join

        if not obj or not obj.pk:
            return "-"

        ordenes = obj.ordenes_trabajo.order_by("pk")
        if not ordenes:
            return "-"

        return format_html_join(
            ", ",
            '<a href="{}">{}</a> ({})',
            (
                (
                    reverse("admin:orden_trabajo_ordentrabajo_change", args=[o.pk]),
                    o.codigo,
                    o.get_estado_display(),
                )
                for o in ordenes
            ),
        )

    @admin.display(
        description="Cliente",
    )
    def cliente(self, obj):

        if obj.sucursal:
            return obj.sucursal.cuenta_cliente

        return "-"

    # ======================================================
    # PERSISTENCIA
    # ======================================================

    def save_related(
        self,
        request,
        form,
        formsets,
        change,
    ):
        """
        Recalcula automáticamente los totales luego
        de guardar los detalles.
        """

        super().save_related(
            request,
            form,
            formsets,
            change,
        )

        form.instance.recalcular_totales()

    # ======================================================
    # CIRCUITO DE ESTADOS (ver services/estado.py)
    # ======================================================

    ACCIONES = {
        "enviar": _("Presupuesto enviado al cliente."),
        "aprobar": _("Presupuesto aprobado."),
        "rechazar": _("Presupuesto rechazado."),
        "volver_a_borrador": _("El presupuesto volvió a borrador."),
        "cancelar": _("Presupuesto cancelado."),
    }

    def get_urls(self):
        propias = [
            path(
                "<path:object_id>/circuito/<str:accion>/",
                self.admin_site.admin_view(self.circuito_view),
                name="telecom_presupuestotelecom_circuito",
            ),
            path(
                "<path:object_id>/generar-ot/",
                self.admin_site.admin_view(self.generar_ot_view),
                name="telecom_presupuestotelecom_generar_ot",
            ),
        ]

        return propias + super().get_urls()

    def _ficha(self, obj):
        return HttpResponseRedirect(
            reverse("admin:telecom_presupuestotelecom_change", args=[obj.pk])
        )

    def _error(self, request, exc):
        mensajes = (
            [str(m) for lista in exc.message_dict.values() for m in lista]
            if hasattr(exc, "error_dict")
            else [str(m) for m in exc.messages]
        )
        self.message_user(request, " ".join(mensajes), level=messages.ERROR)

    def _presupuesto_para_accion(self, request, object_id):
        presupuesto = get_object_or_404(PresupuestoTelecom, pk=object_id)

        if not self.has_change_permission(request, presupuesto):
            from django.core.exceptions import PermissionDenied

            raise PermissionDenied

        return presupuesto

    def circuito_view(self, request, object_id, accion):
        from apps.telecom.services import estado as circuito

        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        presupuesto = self._presupuesto_para_accion(request, object_id)

        funciones = {
            "enviar": lambda: circuito.enviar_presupuesto(
                presupuesto=presupuesto, usuario=request.user
            ),
            "aprobar": lambda: circuito.aprobar_presupuesto(
                presupuesto=presupuesto, usuario=request.user
            ),
            "rechazar": lambda: circuito.rechazar_presupuesto(
                presupuesto=presupuesto,
                usuario=request.user,
                motivo=request.POST.get("motivo", ""),
            ),
            "volver_a_borrador": lambda: circuito.volver_a_borrador(
                presupuesto=presupuesto, usuario=request.user
            ),
            "cancelar": lambda: circuito.cancelar_presupuesto(
                presupuesto=presupuesto,
                usuario=request.user,
                motivo=request.POST.get("motivo", ""),
            ),
        }

        if accion not in funciones:
            from django.http import Http404

            raise Http404

        try:
            funciones[accion]()
        except ValidationError as exc:
            self._error(request, exc)
        else:
            self.message_user(request, self.ACCIONES[accion], level=messages.SUCCESS)

        return self._ficha(presupuesto)

    def puede_generar_ot(self, request):
        return request.user.has_perm("orden_trabajo.add_ordentrabajo")

    def generar_ot_view(self, request, object_id):
        from apps.telecom.services.estado import generar_orden_trabajo

        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        presupuesto = self._presupuesto_para_accion(request, object_id)

        if not self.puede_generar_ot(request):
            from django.core.exceptions import PermissionDenied

            raise PermissionDenied

        try:
            orden = generar_orden_trabajo(presupuesto=presupuesto, usuario=request.user)
        except ValidationError as exc:
            self._error(request, exc)
            return self._ficha(presupuesto)

        self.message_user(
            request,
            _("Orden de trabajo %(codigo)s generada.") % {"codigo": orden.codigo},
            level=messages.SUCCESS,
        )

        return HttpResponseRedirect(
            reverse("admin:orden_trabajo_ordentrabajo_change", args=[orden.pk])
        )

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        from apps.telecom.services.estado import acciones_disponibles, ordenes_activas

        extra_context = extra_context or {}

        if object_id:
            presupuesto = self.get_object(request, object_id)

            if presupuesto and self.has_change_permission(request, presupuesto):
                acciones = acciones_disponibles(presupuesto)

                if not self.puede_generar_ot(request):
                    acciones.discard("generar_ot")

                extra_context["acciones_circuito"] = acciones
                if "ver_ot" in acciones:
                    extra_context["ot_activa"] = ordenes_activas(presupuesto).first()

        return super().changeform_view(request, object_id, form_url, extra_context)


# ======================================================
# DETALLE (registro independiente, además del inline)
# ======================================================

@admin.register(DetallePresupuestoTelecom)
class DetallePresupuestoTelecomAdmin(AutocompletarAdminMixin, ModelAdmin):

    list_display = (
        "presupuesto",
        "nombre_concepto",
        "tipo",
        "moneda",
        "cantidad",
        "precio_unitario",
        "subtotal",
    )

    search_fields = (
        "nombre_concepto",
        "presupuesto__codigo",
        "concepto__codigo",
    )

    list_filter = (
        "tipo",
        "moneda",
    )

    readonly_fields = (
        "nombre_concepto",
        "tipo",
        "moneda",
        "precio_unitario",
        "subtotal",
    )

    autocomplete_fields = (
        "presupuesto",
        "concepto",
    )

    # Al elegir el concepto se muestran sus datos y precio,
    # y se recalcula el subtotal (ver common/autocompletar.py).
    autocompletar = {
        "concepto": {
            "nombre_concepto": "nombre",
            "tipo": "tipo",
            "moneda": "moneda",
            "precio_unitario": "precio_unitario",
        },
    }

    autocompletar_calculos = {
        "subtotal": "cantidad * precio_unitario",
    }

    ordering = (
        "presupuesto",
        "id",
    )
