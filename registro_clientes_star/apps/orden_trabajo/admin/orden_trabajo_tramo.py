from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline

from apps.orden_trabajo.models import OrdenTrabajoTramo
from apps.orden_trabajo.services.tramos import formato_horas


class OrdenTrabajoTramoInline(TabularInline):
    """
    Tramos de trabajo efectivo (inicio/reanudación a pausa/fin).

    Se crean solos con los cambios de estado. Desde acá solo se
    corrigen los horarios (por ejemplo, si alguien se olvidó de
    pausar): no se agregan ni se borran.
    """

    model = OrdenTrabajoTramo
    extra = 0
    can_delete = False
    fields = ("inicio", "fin", "duracion", "motivo_fin", "usuario_inicio", "usuario_fin")
    readonly_fields = ("duracion", "motivo_fin", "usuario_inicio", "usuario_fin")
    verbose_name_plural = _("Horas trabajadas (tramos sin pausas)")

    def has_add_permission(self, request, obj=None):
        return False

    def duracion(self, obj):
        if not obj.pk:
            return "-"
        return formato_horas(obj.segundos()) + ("" if obj.fin else " (en curso)")

    duracion.short_description = _("Duración")
