from django.contrib import admin

from .models import CuentaCliente, Sucursal
from unfold.admin import ModelAdmin


@admin.register(CuentaCliente)
class CuentaClienteAdmin(ModelAdmin):
    list_display = (
        "codigo",
        "tipo_cliente",
        "nombre_mostrar",
        "telefono",
        "celular",
        "email",
        "is_active",
        "created_at",
    )

    search_fields = (
        "codigo",
        "nombre",
        "apellido",
        "razon_social",
        "dni",
        "cuit",
        "telefono",
        "celular",
        "email",
    )

    list_filter = (
        "tipo_cliente",
        "is_active",
    )

    ordering = (
        "codigo",
    )

    @admin.display(description="Cliente")
    def nombre_mostrar(self, obj):
        if obj.razon_social:
            return obj.razon_social
        return f"{obj.apellido or ''}, {obj.nombre or ''}".strip(", ")
    

@admin.register(Sucursal)
class SucursalAdmin(ModelAdmin):
    list_display = (
        "codigo",
        "nombre",
        "cuenta_cliente",
        "ciudad",
        "provincia",
        "telefono",
        "is_active",
        "created_at",
    )

    search_fields = (
        "codigo",
        "nombre",
        "cuenta_cliente__codigo",
        "cuenta_cliente__nombre",
        "cuenta_cliente__apellido",
        "cuenta_cliente__razon_social",
        "ciudad",
        "provincia",
        "telefono",
        "email",
    )

    list_filter = (
        "provincia",
        "ciudad",
        "is_active",
    )

    ordering = (
        "codigo",
    )


    def get_search_results(self, request, queryset, search_term):
        """
        Al elegir la sucursal de un presupuesto Telecom
        (autocompletar), solo se ofrecen las del cliente
        Telecom, si está configurado; en un proyecto, se
        ofrecen todas menos las de Telecom.
        """

        queryset, duplicados = super().get_search_results(
            request, queryset, search_term
        )

        modelo = request.GET.get("model_name")

        if modelo in ("presupuestotelecom", "proyecto"):
            from apps.telecom.models import ConfiguracionTelecom

            cliente_id = ConfiguracionTelecom.cliente_id()

            # Telecom solo trabaja con sus ítems: sus sucursales
            # van en presupuestos Telecom y no en proyectos.
            if cliente_id and modelo == "presupuestotelecom":
                queryset = queryset.filter(cuenta_cliente_id=cliente_id)
            elif cliente_id:
                queryset = queryset.exclude(cuenta_cliente_id=cliente_id)

        return queryset, duplicados
