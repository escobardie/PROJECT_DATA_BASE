from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse, HttpResponseNotAllowed, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.admin import ModelAdmin, TabularInline

from apps.common.admin_layout import FichaAdminMixin
from apps.common.autocompletar import AutocompletarAdminMixin

from .habilitacion import app_habilitada
from .models import DetalleRemito, Remito


class DetalleRemitoInline(AutocompletarAdminMixin, TabularInline):
    model = DetalleRemito
    extra = 1

    fields = (
        "item_catalogo",
        "codigo",
        "descripcion",
        "cantidad",
        "unidad",
        "moneda",
        "precio_unitario",
    )
    autocomplete_fields = ("item_catalogo",)

    autocompletar = {
        "item_catalogo": {
            "descripcion": "nombre",
            "unidad": "unidad",
            "precio_unitario": "precio_venta",
        },
    }
    # Lo escrito a mano no se pisa.
    autocompletar_conservar = ("descripcion",)

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "descripcion":
            campo.widget.attrs.update({"rows": 2, "style": "min-width: 14rem; height: 3.4rem"})
        return campo

    # Los ítems solo se tocan en borrador.
    def _editable(self, obj):
        return obj is None or obj.es_borrador

    def has_add_permission(self, request, obj=None):
        return self._editable(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return self._editable(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        # Quitar un renglón del borrador es editarlo.
        return self._editable(obj) and super().has_change_permission(request, obj)


@admin.register(Remito)
class RemitoAdmin(FichaAdminMixin, AutocompletarAdminMixin, ModelAdmin):

    ficha_secciones = 1
    planilla_inline = "detalles"
    change_form_template = "admin/remito/remito/change_form.html"
    change_list_template = "admin/remito/remito/change_list.html"

    inlines = (DetalleRemitoInline,)

    list_display = (
        "numero_impreso",
        "codigo",
        "estado",
        "fecha",
        "sucursal",
        "referencia",
        "origen",
        "fecha_entrega",
        "recibido_por",
    )
    list_display_links = ("numero_impreso", "codigo")
    list_filter = ("estado", "fecha", "punto_venta")
    list_select_related = (
        "sucursal__cuenta_cliente", "presupuesto_telecom", "proyecto",
    )
    date_hierarchy = "fecha"

    search_fields = (
        "codigo",
        "=numero",
        "referencia",
        "recibido_por",
        "presupuesto_telecom__codigo_wo",
        "sucursal__nombre",
        "sucursal__cuenta_cliente__razon_social",
        "sucursal__cuenta_cliente__apellido",
        "presupuesto_telecom__codigo",
        "proyecto__codigo",
    )

    autocomplete_fields = ("sucursal",)
    autocompletar = {"sucursal": {"domicilio_entrega": "domicilio"}}
    autocompletar_conservar = ("domicilio_entrega",)

    readonly_fields = (
        "codigo",
        "numero_impreso",
        "estado",
        "origen",
        "fecha_emision",
        "usuario_emision",
        "fecha_entrega",
        "recibido_por",
        "usuario_entrega",
        "fecha_anulacion",
        "usuario_anulacion",
        "motivo_anulacion",
        "created_at",
        "updated_at",
    )

    fieldsets = (
        (
            "Datos del remito",
            {
                "fields": (
                    ("codigo", "numero_impreso", "estado"),
                    ("fecha", "sucursal"),
                    ("domicilio_entrega", "referencia"),
                    ("origen", "mostrar_precios"),
                    "observaciones",
                ),
            },
        ),
        (
            "Fechas y responsables",
            {
                "fields": (
                    ("fecha_emision", "usuario_emision"),
                    ("fecha_entrega", "recibido_por", "usuario_entrega"),
                    ("fecha_anulacion", "usuario_anulacion"),
                    "motivo_anulacion",
                ),
            },
        ),
        ("Auditoría", {"fields": ("created_at", "updated_at")}),
    )

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None or not obj.generado_por_telecom:
            return fieldsets

        # Precios y observaciones los define el presupuesto.
        nombre, opciones = fieldsets[0]
        campos = (
            ("codigo", "numero_impreso", "estado"),
            ("fecha", "sucursal"),
            ("domicilio_entrega", "referencia"),
            "origen",
        )
        return [(nombre, {**opciones, "fields": campos}), *fieldsets[1:]]

    def get_inlines(self, request, obj):
        # Los ítems del de Telecom son los del presupuesto: van en el
        # panel de abajo (ver change_form.html).
        if obj is not None and obj.generado_por_telecom:
            return ()
        return super().get_inlines(request, obj)

    # ------------------------------------------------------
    # Columnas
    # ------------------------------------------------------

    @admin.display(description="Número", ordering="numero")
    def numero_impreso(self, obj):
        return (obj and obj.numero_completo) or "Sin número"

    @admin.display(description="Generado desde")
    def origen(self, obj):
        documento = obj.documento_origen if obj else None
        if documento is None:
            return "Remito suelto"

        opts = documento._meta
        return format_html(
            '<a href="{}">{}</a>',
            reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[documento.pk]),
            documento.codigo,
        )

    # ------------------------------------------------------
    # Permisos: emitido o anulado, solo lectura
    # ------------------------------------------------------

    def has_add_permission(self, request):
        return app_habilitada() and super().has_add_permission(request)

    def _puede_gestionar(self, request):
        """El permiso, sin mirar el estado (para emitir y anular)."""
        return super().has_change_permission(request)

    def has_change_permission(self, request, obj=None):
        if obj is not None and not obj.es_borrador:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        # Un número emitido no puede desaparecer: se anula.
        if obj is not None and obj.numero is not None:
            return False
        return super().has_delete_permission(request, obj)

    # ------------------------------------------------------
    # Botones
    # ------------------------------------------------------

    def get_urls(self):
        vista = self.admin_site.admin_view
        return [
            path(
                "desde/<slug:tipo>/<int:origen_pk>/",
                vista(self.desde_view),
                name="remito_remito_desde",
            ),
            path("diseno/", vista(self.diseno_view), name="remito_remito_diseno"),
            path("<int:pk>/pdf/", vista(self.pdf_view), name="remito_remito_pdf"),
            path(
                "<int:pk>/circuito/<slug:accion>/",
                vista(self.circuito_view),
                name="remito_remito_circuito",
            ),
            *super().get_urls(),
        ]

    def _ficha(self, remito):
        return HttpResponseRedirect(reverse("admin:remito_remito_change", args=[remito.pk]))

    def _remito(self, request, pk):
        remito = self.get_object(request, str(pk))
        if remito is None:
            raise Http404
        return remito

    def changelist_view(self, request, extra_context=None):
        return super().changelist_view(
            request,
            {**(extra_context or {}), "puede_disenar_remito": self._puede_gestionar(request)},
        )

    def diseno_view(self, request):
        """Diseño base, del que parte cada remito nuevo."""

        from .services.diseno import MENSAJES, diseno_guardado, procesar_diseno

        if not self._puede_gestionar(request):
            raise PermissionDenied

        form, resultado = procesar_diseno(
            request.POST if request.method == "POST" else None, request.user,
        )

        if resultado is None:
            return TemplateResponse(
                request,
                "admin/remito/remito/diseno.html",
                {
                    **self.admin_site.each_context(request),
                    "title": _("Diseño del remito"),
                    "opts": self.model._meta,
                    "form": form,
                    "diseno": diseno_guardado(),
                },
            )

        if resultado in MENSAJES:
            self.message_user(request, MENSAJES[resultado], level=messages.SUCCESS)
            return HttpResponseRedirect(request.path)

        contenido, nombre = resultado
        respuesta = HttpResponse(contenido, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'
        return respuesta

    def pdf_view(self, request, pk):
        from .services.remito_pdf import generar_pdf_remito

        remito = self._remito(request, pk)
        if not self.has_view_permission(request, remito):
            raise PermissionDenied
        if remito.generado_por_telecom:
            return HttpResponseRedirect(
                reverse(
                    "admin:telecom_presupuestotelecom_presupuesto_pdf",
                    args=[remito.presupuesto_telecom_id],
                )
            )

        contenido, nombre = generar_pdf_remito(remito, request.user)
        respuesta = HttpResponse(contenido, content_type="application/pdf")
        respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'
        return respuesta

    @staticmethod
    def _datos(form):
        """Datos validados del formulario, o ValidationError."""

        if not form.is_valid():
            raise ValidationError(
                [
                    f"{form.fields[campo].label}: {error}"
                    for campo, errores in form.errors.items()
                    for error in errores
                ]
            )
        return form.cleaned_data

    def circuito_view(self, request, pk, accion):
        from apps.portal.forms import EntregaRemitoForm, SeguimientoForm

        from .services.estado import (
            anular_remito, deshacer_entrega, emitir_remito, entregar_remito,
        )
        from .services.seguimiento import registrar_seguimiento

        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])

        remito = self._remito(request, pk)
        if not self._puede_gestionar(request):
            raise PermissionDenied

        try:
            if accion == "emitir":
                remito = emitir_remito(remito=remito, usuario=request.user)
                mensaje = _("Remito %(numero)s emitido.") % {"numero": remito.numero_completo}
            elif accion == "anular":
                anular_remito(
                    remito=remito, usuario=request.user, motivo=request.POST.get("motivo", ""),
                )
                mensaje = _("Remito anulado.")
            elif accion == "entregar":
                entregar_remito(
                    remito=remito, usuario=request.user,
                    **self._datos(EntregaRemitoForm(request.POST)),
                )
                mensaje = _("Entrega registrada.")
            elif accion == "deshacer_entrega":
                deshacer_entrega(remito=remito, usuario=request.user)
                mensaje = _("El remito vuelve a estar emitido.")
            elif accion == "novedad":
                registrar_seguimiento(
                    remito=remito, usuario=request.user,
                    **self._datos(SeguimientoForm(request.POST)),
                )
                mensaje = _("Novedad registrada.")
            else:
                raise Http404
        except ValidationError as exc:
            self.message_user(request, " ".join(exc.messages), level=messages.ERROR)
        else:
            self.message_user(request, mensaje, level=messages.SUCCESS)

        return self._ficha(remito)

    def desde_view(self, request, tipo, origen_pk):
        from .services.crear import crear_remito_desde
        from .services.origen import buscar_origen

        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        if not self.has_add_permission(request):
            raise PermissionDenied

        origen = buscar_origen(request.user, tipo, origen_pk)
        if origen is None:
            raise Http404

        try:
            remito = crear_remito_desde(origen)
        except ValidationError as exc:
            self.message_user(request, " ".join(exc.messages), level=messages.ERROR)
            opts = origen._meta
            return HttpResponseRedirect(
                reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[origen.pk])
            )

        self.message_user(
            request,
            _("Borrador de remito creado. Ajustá lo que se entrega y emitilo."),
            level=messages.SUCCESS,
        )
        return self._ficha(remito)

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        from apps.portal.forms import EntregaRemitoForm, SeguimientoForm

        from .services.estado import acciones_disponibles
        from .services.seguimiento import admite_seguimiento, historial
        from .services.telecom import documento_telecom

        extra_context = dict(extra_context or {})
        remito = self.get_object(request, object_id) if object_id else None
        if remito is not None and self.has_view_permission(request, remito):
            extra_context["historial_remito"] = historial(remito)
            if remito.generado_por_telecom:
                extra_context["documento_remito"] = documento_telecom(remito)

                extra_context["puede_modificar_pdf"] = self._puede_gestionar(
                    request
                ) and request.user.has_perm("telecom.change_presupuestotelecom")

            if self._puede_gestionar(request):
                acciones = acciones_disponibles(remito)
                extra_context["acciones_remito"] = acciones
                if "entregar" in acciones:
                    extra_context["form_entrega"] = EntregaRemitoForm()
                if admite_seguimiento(remito):
                    extra_context["form_novedad"] = SeguimientoForm()

        return super().changeform_view(request, object_id, form_url, extra_context)
