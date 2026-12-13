from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.common.models import AclaracionPresupuesto


@admin.register(AclaracionPresupuesto)
class AclaracionPresupuestoAdmin(ModelAdmin):
    """
    Catálogo de aclaraciones comerciales que se ofrecen al
    preparar un presupuesto en PDF.
    """

    list_display = ("titulo", "texto_corto", "orden", "por_defecto", "is_active")
    list_editable = ("orden", "por_defecto", "is_active")
    list_filter = ("por_defecto", "is_active")
    search_fields = ("titulo", "texto")
    fields = ("titulo", "texto", "orden", "por_defecto", "is_active")

    @admin.display(description="Texto")
    def texto_corto(self, obj):
        texto = obj.texto.replace("**", "")
        return texto if len(texto) <= 90 else f"{texto[:87]}…"
