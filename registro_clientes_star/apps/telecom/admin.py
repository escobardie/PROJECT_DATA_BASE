from django.contrib import admin

from .models import (
    ZonaTelecom,
    ConceptoTelecom,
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
# CONCEPTO
# ======================================================

@admin.register(ConceptoTelecom)
class ConceptoTelecomAdmin(ModelAdmin):

    list_display = (
        "codigo",
        "nombre",
        "tipo",
        "moneda",
        "precio_unitario",
        "is_active",
    )

    search_fields = (
        "codigo",
        "nombre",
        "descripcion",
    )

    list_filter = (
        "tipo",
        "moneda",
        "is_active",
    )

    readonly_fields = (
        "codigo",
    )

    ordering = (
        "tipo",
        "nombre",
    )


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

class DetallePresupuestoTelecomInline(AutocompletarAdminMixin, TabularInline):
    model = DetallePresupuestoTelecom

    extra = 1

    fields = (
        "concepto",
        "tipo",
        "moneda",
        "cantidad",
        "precio_unitario",
        "subtotal",
    )

    readonly_fields = (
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
            "nombre_concepto": "nombre",
            "tipo": "tipo",
            "moneda": "moneda",
            "precio_unitario": "precio_unitario",
        },
    }

    autocompletar_calculos = {
        "subtotal": "cantidad * precio_unitario",
    }



# ======================================================
# PRESUPUESTO
# ======================================================

@admin.register(PresupuestoTelecom)
class PresupuestoTelecomAdmin(
    PresupuestoPDFAdminMixin, FichaAdminMixin, AutocompletarAdminMixin, ModelAdmin
):

    # Diseño: ficha + pestañas (ver common/admin_layout.py).
    ficha_secciones = 1
    planilla_inline = "detalles"
    planilla_resumen_template = (
        "admin/telecom/presupuestotelecom/resumen_planilla.html"
    )
    # Agrega el botón "Presupuesto PDF" a la ficha común.
    change_form_template = "admin/telecom/presupuestotelecom/change_form.html"

    # ======================================================
    # PRESUPUESTO EN PDF
    # ======================================================

    def presupuesto_pdf_contexto(self, obj):
        from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

        return contexto_presupuesto(obj)

    def presupuesto_pdf_generar(self, obj, opciones):
        from apps.telecom.services.presupuesto_pdf import generar_pdf_telecom

        return generar_pdf_telecom(obj, opciones)


    # ======================================================
    # LISTADO
    # ======================================================

    list_display = (
        "codigo",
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

    # Al elegir zona o recargo se muestra su factor y el
    # resumen recalcula la mano de obra ajustada. Sólo en el
    # alta: el presupuesto congela los factores al crearse.
    autocompletar = {
        "zona": {
            "factor_multiplicador_zona": "factor_multiplicador",
        },
        "recargo": {
            "factor_recargo": "factor",
        },
    }

    autocompletar_solo_al_crear = (
        "zona",
        "recargo",
    )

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
        DetallePresupuestoTelecomInline,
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
                    "Se copian de la zona y el recargo al crear el "
                    "presupuesto y no cambian después."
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

    # ======================================================
    # COLUMNAS CALCULADAS
    # ======================================================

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
