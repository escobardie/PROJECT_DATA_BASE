from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Notificacion


@admin.register(Notificacion)
class NotificacionAdmin(ModelAdmin):
    list_display = ("created_at", "usuario", "tipo", "titulo", "leida_en", "enviada_por_mail")
    list_filter = ("tipo", "enviada_por_mail", ("leida_en", admin.EmptyFieldListFilter))
    search_fields = ("titulo", "texto", "usuario__email", "usuario__first_name", "usuario__last_name")
    date_hierarchy = "created_at"
    readonly_fields = [f.name for f in Notificacion._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
