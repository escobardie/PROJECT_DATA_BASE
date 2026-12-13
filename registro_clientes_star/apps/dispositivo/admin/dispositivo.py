from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from apps.dispositivo.models import Dispositivo
from unfold.admin import ModelAdmin


@admin.register(Dispositivo)
class DispositivoAdmin(ModelAdmin):
    """
    Fichas técnicas de dispositivos. El precio y el
    costo se administran en su ítem de catálogo.
    """

    # ======================================================
    # LISTADO
    # ======================================================

    list_display = (
        "codigo",
        "nombre_comercial",
        "modelo",
        "item_catalogo",
        "precio_venta",
        "costo",
        "margen",
        "is_active",
        "created_at",
    )

    list_display_links = (
        "codigo",
        "nombre_comercial",
    )

    # ======================================================
    # BÚSQUEDA
    # ======================================================

    search_fields = (
        "codigo",
        "nombre_comercial",
        "modelo__nombre",
        "modelo__marca__nombre",
        "item_catalogo__codigo",
        "item_catalogo__nombre",
    )

    # ======================================================
    # FILTROS
    # ======================================================

    list_filter = (
        "modelo__marca",
        "modelo__tipo_dispositivo",
        "is_active",
        "created_at",
    )

    # ======================================================
    # RELACIONES
    # ======================================================

    autocomplete_fields = (
        "modelo",
        "item_catalogo",
    )

    list_select_related = (
        "modelo",
        "item_catalogo",
    )

    # ======================================================
    # ORDENAMIENTO
    # ======================================================

    ordering = (
        "nombre_comercial",
    )

    # ======================================================
    # PAGINACIÓN
    # ======================================================

    list_per_page = 30

    # ======================================================
    # SOLO LECTURA
    # ======================================================

    readonly_fields = (
        "codigo",
        "precio_venta",
        "costo",
        "margen",
        "created_at",
        "updated_at",
    )

    # ======================================================
    # CAMPOS CALCULADOS
    # ======================================================

    @admin.display(
        description=_("Precio de venta"),
        ordering="item_catalogo__precio_venta",
    )
    def precio_venta(self, obj):
        return obj.item_catalogo.precio_venta if obj.item_catalogo_id else "-"

    @admin.display(
        description=_("Costo"),
        ordering="item_catalogo__costo",
    )
    def costo(self, obj):
        return obj.item_catalogo.costo if obj.item_catalogo_id else "-"

    @admin.display(
        description=_("Margen"),
    )
    def margen(self, obj):
        """
        Margen comercial del ítem de catálogo.
        """

        return obj.item_catalogo.margen_bruto if obj.item_catalogo_id else "-"

    # ======================================================
    # FORMULARIO
    # ======================================================

    fieldsets = (
        (
            _("Identificación"),
            {
                "fields": (
                    "codigo",
                    "modelo",
                    "nombre_comercial",
                    "descripcion",
                )
            },
        ),

        (
            _("Ítem de catálogo (precio y costo)"),
            {
                "fields": (
                    "item_catalogo",
                    "precio_venta",
                    "costo",
                    "margen",
                ),
                "description": _(
                    "El precio y el costo se editan en el "
                    "ítem de catálogo de tipo Dispositivo."
                ),
            },
        ),

        (
            _("Configuración"),
            {
                "fields": (
                    "orden",
                    "is_active",
                )
            },
        ),

        (
            _("Auditoría"),
            {
                "fields": (
                    "created_at",
                    "updated_at",
                ),
                "classes": (
                    "collapse",
                ),
            },
        ),
    )