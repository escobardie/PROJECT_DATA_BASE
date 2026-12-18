from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from apps.proyecto.forms import ProyectoDetalleForm
from apps.proyecto.models import ProyectoDetalle

from apps.usuarios.permissions import (
    puede_modificar_items_proyecto,
    puede_editar_proyecto,
    puede_ver_proyecto,
)

from apps.usuarios.services.permisos import (
    puede_crear_proyectos,
    puede_ver_costos_proyecto,
)

from apps.usuarios.services.roles import (
    es_auditor,
    es_superadmin,
    es_usuario_cliente,
)
from unfold.admin import TabularInline

from apps.common.autocompletar import AutocompletarAdminMixin


def _formatear(valor):
    """1234.5 -> "1.234,50" (formato de la planilla)."""
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")



class ProyectoDetalleInline(AutocompletarAdminMixin, TabularInline):
    """
    Detalles comerciales y técnicos incluidos
    dentro de un proyecto.
    """

    model = ProyectoDetalle

    form = ProyectoDetalleForm

    extra = 1

    autocomplete_fields = (
        "item_catalogo",
    )

    # Al elegir el ítem se completan tipo, unidad y precio,
    # y se recalculan subtotal y total (ver common/autocompletar.py).
    autocompletar = {
        "item_catalogo": {
            "tipo": "tipo",
            "unidad": "unidad",
            "precio_unitario": "precio_venta",
            "costo_ref": "costo",
        },
    }

    autocompletar_si_vacio = (
        "descripcion",
    )

    autocompletar_calculos = {
        "subtotal": "cantidad * precio_unitario",
        "total": "subtotal - descuento_importe + impuestos_importe",
        "margen_linea": "subtotal - descuento_importe - cantidad * costo_ref",
    }

    ordering = (
        "orden",
        "codigo",
    )

    show_change_link = True

    verbose_name = _("Detalle del proyecto")
    verbose_name_plural = _("Planilla de ítems")

    # ======================================================
    # DEFINICIÓN DE CAMPOS
    # ======================================================

    CAMPOS_COMPLETOS = (
        "orden",
        "tipo",
        "item_catalogo",
        "descripcion",
        "cantidad",
        "unidad",
        "precio_unitario",
        "descuento_importe",
        "impuestos_importe",
        "subtotal",
        "total",
        "costo_ref",
        "margen_linea",
    )

    # Las observaciones de cada línea se editan desde el
    # detalle (enlace de la fila), para que la planilla
    # quede compacta como una hoja de ventas.
    CAMPOS_SIN_COSTOS = (
        "orden",
        "tipo",
        "item_catalogo",
        "descripcion",
        "cantidad",
        "unidad",
    )

    CAMPOS_AUTOMATICOS = (
        "tipo",
        "unidad",
        "subtotal",
        "total",
        "costo_ref",
        "margen_linea",
    )

    # ======================================================
    # COLUMNAS CALCULADAS (costo y margen de la línea)
    # ======================================================

    @admin.display(description=_("Costo unit."))
    def costo_ref(self, obj):
        """
        Costo unitario de referencia del ítem de catálogo.
        """

        if obj is None or not obj.item_catalogo_id:
            return "-"

        return _formatear(obj.item_catalogo.costo)

    @admin.display(description=_("Margen"))
    def margen_linea(self, obj):
        """
        Venta neta de la línea menos su costo estimado.
        """

        if obj is None or not obj.item_catalogo_id:
            return "-"

        neto = (obj.subtotal or 0) - (obj.descuento_importe or 0)
        costo = (obj.cantidad or 0) * obj.item_catalogo.costo

        return _formatear(neto - costo)

    # ======================================================
    # VISIBILIDAD
    # ======================================================

    def get_fields(self, request, obj=None):
        """
        Define los campos visibles según el permiso
        para consultar información económica.
        """

        if puede_ver_costos_proyecto(
            request.user
        ):
            return self.CAMPOS_COMPLETOS

        return self.CAMPOS_SIN_COSTOS

    # ======================================================
    # SOLO LECTURA
    # ======================================================

    def get_readonly_fields(
        self,
        request,
        obj=None,
    ):
        """
        Define los campos que no pueden editarse.

        El superadministrador conserva acceso completo.
        """

        campos_visibles = self.get_fields(
            request,
            obj,
        )

        # Superadmin tiene prioridad sobre cualquier otro rol.
        if es_superadmin(request.user):
            return tuple(
                campo
                for campo in self.CAMPOS_AUTOMATICOS
                if campo in campos_visibles
            )

        if (
            es_auditor(request.user)
            or es_usuario_cliente(request.user)
        ):
            return tuple(campos_visibles)

        if (
            obj is not None
            and not puede_editar_proyecto(
                request.user,
                obj,
            )
        ):
            return tuple(campos_visibles)

        if (
            obj is None
            and not puede_crear_proyectos(
                request.user,
            )
        ):
            return tuple(campos_visibles)

        return tuple(
            campo
            for campo in self.CAMPOS_AUTOMATICOS
            if campo in campos_visibles
        )

    # ======================================================
    # CONSULTA
    # ======================================================

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("item_catalogo")
        )

    # ======================================================
    # FILAS VACÍAS
    # ======================================================

    def get_extra(
        self,
        request,
        obj=None,
        **kwargs,
    ):
        if self.has_add_permission(
            request,
            obj,
        ):
            return 1

        return 0

    # ======================================================
    # PERMISOS
    # ======================================================

    def has_view_permission(
        self,
        request,
        obj=None,
    ):
        if not super().has_view_permission(
            request,
            obj,
        ):
            return False

        if obj is None:
            return request.user.has_perm(
                "proyecto.view_proyectodetalle"
            )

        return puede_ver_proyecto(
            request.user,
            obj,
        )

    def has_add_permission(
        self,
        request,
        obj=None,
    ):
        """
        Permite agregar detalles según el rol
        y el alcance sobre el proyecto.
        """

        if (
            not request.user.is_authenticated
            or not request.user.is_active
        ):
            return False

        # Superadmin tiene acceso total.
        if es_superadmin(request.user):
            return True

        if (
            es_auditor(request.user)
            or es_usuario_cliente(request.user)
        ):
            return False

        if obj is None:
            return puede_crear_proyectos(
                request.user,
            )

        return puede_modificar_items_proyecto(
            request.user,
            obj,
        )

    def has_change_permission(
        self,
        request,
        obj=None,
    ):
        """
        Permite modificar detalles según el rol
        y el alcance sobre el proyecto.
        """

        if (
            not request.user.is_authenticated
            or not request.user.is_active
        ):
            return False

        # Superadmin tiene acceso total.
        if es_superadmin(request.user):
            return True

        if (
            es_auditor(request.user)
            or es_usuario_cliente(request.user)
        ):
            return False

        if obj is None:
            return puede_crear_proyectos(
                request.user,
            )

        return puede_modificar_items_proyecto(
            request.user,
            obj,
        )

    def has_delete_permission(
        self,
        request,
        obj=None,
    ):
        """
        Controla la eliminación de detalles.
        """

        if (
            not request.user.is_authenticated
            or not request.user.is_active
        ):
            return False

        # Superadmin tiene prioridad.
        if es_superadmin(request.user):
            return True

        if (
            es_auditor(request.user)
            or es_usuario_cliente(request.user)
        ):
            return False

        tiene_permiso = request.user.has_perm(
            "proyecto.delete_proyectodetalle"
        )

        if obj is None:
            return tiene_permiso

        return bool(
            tiene_permiso
            and puede_modificar_items_proyecto(
                request.user,
                obj,
            )
        )