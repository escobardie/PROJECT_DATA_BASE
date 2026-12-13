from django.contrib import admin

from .models import (
    ZonaTelecom,
    ConceptoTelecom,
    RecargoTelecom,
    PresupuestoTelecom,
    DetallePresupuestoTelecom,
)
from unfold.admin import ModelAdmin, TabularInline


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

class DetallePresupuestoTelecomInline(TabularInline):
    model = DetallePresupuestoTelecom

    extra = 1

    fields = (
        "concepto",
        "cantidad",
        "precio_unitario",
        "subtotal",
    )

    readonly_fields = (
        "precio_unitario",
        "subtotal",
    )

    autocomplete_fields = (
        "concepto",
    )



# ======================================================
# PRESUPUESTO
# ======================================================

# @admin.register(PresupuestoTelecom)
# class PresupuestoTelecomAdmin(ModelAdmin):

#     list_display = (
#         "codigo",
#         "sitio_obra",
#         "zona",
#         "tipo_trabajo",
#         "fecha_solicitud",
#         "subtotal_mano_obra",
#         "mostrar_total_mano_obra_ajustado",
#         "subtotal_materiales",
#         "is_active",
#     )

#     search_fields = (
#         "codigo",
#         "sitio_obra",
#         "zona__provincia",
#     )

#     list_filter = (
#         "tipo_trabajo",
#         "zona",
#         "fecha_solicitud",
#         "is_active",
#     )

#     readonly_fields = (
#         "codigo",
#         "factor_multiplicador_zona",
#         "factor_recargo",
#         "subtotal_mano_obra",
#         "subtotal_materiales",
#         "mostrar_total_mano_obra_ajustado",
#     )

#     autocomplete_fields = (
#         "zona",
#         "recargo",
#     )

#     inlines = (
#         DetallePresupuestoTelecomInline,
#     )

#     ordering = (
#         "-fecha_solicitud",
#     )

#     @admin.display(
#         description="Mano de obra ajustada (ARS)"
#     )
#     def mostrar_total_mano_obra_ajustado(self, obj):
#         return obj.total_mano_obra_ajustado

@admin.register(PresupuestoTelecom)
class PresupuestoTelecomAdmin(ModelAdmin):

    # ======================================================
    # LISTADO
    # ======================================================

    list_display = (
        "codigo",
        "codigo_wo",
        "sitio_obra",
        "cliente",
        "tipo_trabajo",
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
            "Información general",
            {
                "fields": (
                    "codigo",
                    "codigo_wo",
                    "fecha_solicitud",
                    "tipo_trabajo",
                ),
            },
        ),

        (
            "Ubicación",
            {
                "fields": (
                    "sucursal",
                    "sitio_obra",
                    "zona",
                    "distancia_km",
                ),
            },
        ),

        (
            "Factores aplicados",
            {
                "fields": (
                    "recargo",
                    "factor_multiplicador_zona",
                    "factor_recargo",
                ),
            },
        ),

        (
            "Totales",
            {
                "fields": (
                    "subtotal_mano_obra",
                    "total_mano_obra_ajustado",
                    "subtotal_materiales",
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
                "classes": (
                    "collapse",
                ),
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
class DetallePresupuestoTelecomAdmin(ModelAdmin):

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

    ordering = (
        "presupuesto",
        "id",
    )
