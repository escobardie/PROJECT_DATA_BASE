"""
Admin de perfil y personal.

El trabajo diario se hace en el portal (Personal), pero desde acá
se pueden corregir los valores: cada cambio en un período o en una
solicitud vuelve a calcular la cadena de vacaciones del empleado y
se rechaza si deja algún período con saldo negativo.
"""

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action

from . import vacaciones as vac
from . import licencias as lic
from .models import DocumentoPersonal, Licencia, Perfil, PeriodoVacaciones, RegistroIngreso, SolicitudVacaciones


def _nombre(usuario):
    return usuario.get_full_name() or usuario.email


# ======================================================
# PERFIL
# ======================================================

@admin.register(Perfil)
class PerfilAdmin(ModelAdmin):
    list_display = ("usuario", "estado", "fecha_ingreso", "dni", "tiene_foto", "tiene_firma")
    list_filter = ("estado",)
    search_fields = ("usuario__email", "usuario__first_name", "usuario__last_name", "dni", "cuil")
    autocomplete_fields = ("usuario",)
    actions = ("generar_periodos", "recalcular_vacaciones")
    fieldsets = (
        (None, {"fields": ("usuario",)}),
        ("Datos laborales", {"fields": (
            "estado", "fecha_ingreso", "fecha_baja", "dni", "cuil", "fecha_nacimiento",
            "domicilio", "localidad", "provincia",
        )}),
        ("Foto y firma", {"fields": ("foto", "firma_imagen", "firma_texto")}),
    )

    @admin.display(boolean=True, description="Foto")
    def tiene_foto(self, obj):
        return bool(obj.foto)

    @admin.display(boolean=True, description="Firma")
    def tiene_firma(self, obj):
        return bool(obj.firma_imagen)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "fecha_ingreso" in form.changed_data and obj.usuario.periodos_vacaciones.exists():
            vac.recalcular(obj.usuario)
            messages.info(request, "Se recalcularon los días de vacaciones según la nueva fecha de alta.")

    @action(description="Generar períodos de vacaciones desde el ingreso")
    def generar_periodos(self, request, queryset):
        creados, errores = 0, []
        for perfil in queryset.select_related("usuario"):
            try:
                creados += len(vac.generar_periodos(perfil.usuario, vac.anio_vigente(), request.user))
            except ValidationError as error:
                errores.append(f"{_nombre(perfil.usuario)}: {' '.join(error.messages)}")
        self.message_user(request, f"Se generaron {creados} período(s).")
        for error in errores:
            self.message_user(request, error, messages.WARNING)

    @action(description="Recalcular vacaciones")
    def recalcular_vacaciones(self, request, queryset):
        for perfil in queryset.select_related("usuario"):
            vac.recalcular(perfil.usuario)
        self.message_user(request, "Se recalcularon las vacaciones.")


@admin.register(DocumentoPersonal)
class DocumentoPersonalAdmin(ModelAdmin):
    list_display = ("usuario", "tipo", "descripcion", "vencimiento", "is_active", "created_at")
    list_filter = ("tipo", "is_active")
    search_fields = ("usuario__email", "usuario__first_name", "usuario__last_name", "descripcion")
    autocomplete_fields = ("usuario",)
    readonly_fields = ("cargado_por", "retirado_por", "nombre_original")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.cargado_por = request.user
            if obj.archivo:
                obj.nombre_original = obj.archivo.name.rsplit("/", 1)[-1][:255]
        super().save_model(request, obj, form, change)


# ======================================================
# PERÍODOS
# ======================================================

class PeriodoVacacionesForm(forms.ModelForm):
    class Meta:
        model = PeriodoVacaciones
        fields = (
            "usuario", "anio", "dias_corresponden_manual", "dias_no_gozados_manual",
            "dias_ajuste", "observaciones",
        )

    def _post_clean(self):
        super()._post_clean()
        if self.errors:
            return

        periodo = self.instance
        nuevo = periodo._state.adding

        if nuevo:
            ingreso = vac._fecha_ingreso(periodo.usuario)
            if not ingreso:
                self.add_error("usuario", "El empleado no tiene fecha de alta en la empresa.")
                return
            if periodo.anio < vac.primer_anio(ingreso):
                self.add_error("anio", f"Ingresó en {ingreso.year}: no puede tener período {periodo.anio}.")
                return
            if periodo.anio > vac.anio_vigente():
                self.add_error("anio", f"El período {periodo.anio} se asigna el 01/10/{periodo.anio}.")
                return
            periodo.fecha_inicio = vac.fecha_inicio_periodo(periodo.anio)
            if periodo.dias_corresponden is None:
                periodo.dias_corresponden = 0

        def cambio():
            periodo.save()
            vac.recalcular(periodo.usuario)
            vac.validar_saldos(periodo.usuario)

        error = vac.simular(cambio)

        if nuevo:   # la simulación le dio un id que ya no existe
            periodo.pk = None
            periodo._state.adding = True

        if error is not None:
            self.add_error(None, error)


class SolicitudInline(TabularInline):
    model = SolicitudVacaciones
    fk_name = "periodo"
    extra = 0
    fields = ("fecha_desde", "fecha_hasta", "dias", "estado", "respuesta")
    readonly_fields = fields
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PeriodoVacaciones)
class PeriodoVacacionesAdmin(ModelAdmin):
    form = PeriodoVacacionesForm
    list_display = (
        "usuario", "anio", "dias_corresponden", "dias_no_gozados", "dias_ajuste", "total",
        "tomados", "restantes", "manual", "cerrado",
    )
    list_filter = ("anio", "cerrado")
    search_fields = ("usuario__email", "usuario__first_name", "usuario__last_name")
    autocomplete_fields = ("usuario",)
    ordering = ("usuario__first_name", "usuario__last_name", "-anio")
    inlines = (SolicitudInline,)
    actions = ("recalcular",)
    readonly_fields = (
        "fecha_inicio", "antiguedad_anios", "dias_corresponden", "dias_no_gozados", "total",
        "tomados", "pedidos", "restantes", "cerrado", "creado_por",
    )

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return (
                (None, {
                    "fields": ("usuario", "anio"),
                    "description": "Lo habitual es generar los períodos desde el portal o con la acción "
                                   "\"Generar períodos\" de Perfiles. Los días se calculan al guardar.",
                }),
                ("Ajustes", {"fields": (
                    "dias_corresponden_manual", "dias_no_gozados_manual", "dias_ajuste", "observaciones",
                )}),
            )
        return (
            (None, {"fields": ("usuario", "anio", "fecha_inicio", "antiguedad_anios", "cerrado")}),
            ("Valores en uso", {
                "fields": ("dias_corresponden", "dias_no_gozados", "total", "tomados", "pedidos", "restantes"),
                "description": "Calculados por antigüedad y por lo que arrastra el período anterior, "
                               "salvo que se carguen valores manuales.",
            }),
            ("Ajustes", {
                "fields": ("dias_corresponden_manual", "dias_no_gozados_manual", "dias_ajuste", "observaciones"),
                "description": "Dejá vacíos los valores manuales para volver al cálculo automático. "
                               "Al guardar se recalculan los períodos siguientes.",
            }),
            ("Registro", {"fields": ("creado_por",)}),
        )

    def get_readonly_fields(self, request, obj=None):
        campos = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            campos += ["usuario", "anio"]
        return campos

    @admin.display(description="Total")
    def total(self, obj):
        return obj.dias_totales if obj.pk else "–"

    @admin.display(description="Tomados")
    def tomados(self, obj):
        return obj.dias_tomados() if obj.pk else "–"

    @admin.display(description="Pedidos")
    def pedidos(self, obj):
        return obj.dias_pedidos() if obj.pk else "–"

    @admin.display(description="Restantes")
    def restantes(self, obj):
        return obj.dias_restantes() if obj.pk else "–"

    @admin.display(boolean=True, description="Manual")
    def manual(self, obj):
        return obj.tiene_valores_manuales or bool(obj.dias_ajuste)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if not change:
            obj.creado_por = request.user
        super().save_model(request, obj, form, change)
        vac.recalcular(obj.usuario)

    def delete_model(self, request, obj):
        usuario = obj.usuario
        super().delete_model(request, obj)
        vac.recalcular(usuario)

    def delete_queryset(self, request, queryset):
        usuarios = {p.usuario for p in queryset.select_related("usuario")}
        super().delete_queryset(request, queryset)
        for usuario in usuarios:
            vac.recalcular(usuario)

    @action(description="Recalcular la cadena de vacaciones")
    def recalcular(self, request, queryset):
        for usuario in {p.usuario for p in queryset.select_related("usuario")}:
            vac.recalcular(usuario)
        self.message_user(request, "Se recalcularon las vacaciones.")


# ======================================================
# SOLICITUDES
# ======================================================

class SolicitudVacacionesForm(forms.ModelForm):
    class Meta:
        model = SolicitudVacaciones
        fields = ("usuario", "fecha_desde", "fecha_hasta", "estado", "comentario", "respuesta")

    def _post_clean(self):
        super()._post_clean()
        if self.errors:
            return

        solicitud = self.instance
        nueva = solicitud._state.adding
        desde, hasta = solicitud.fecha_desde, solicitud.fecha_hasta

        if hasta < desde:
            self.add_error("fecha_hasta", "No puede ser anterior a la fecha desde.")
            return

        anio = vac.anio_de_fecha(desde)
        periodo = PeriodoVacaciones.objects.filter(usuario=solicitud.usuario, anio=anio).first()
        if periodo is None:
            self.add_error(
                "fecha_desde",
                f"Corresponde al período {anio}, que el empleado todavía no tiene. "
                "Generalo primero (Perfiles → acción \"Generar períodos\").",
            )
            return

        activa = solicitud.estado in (SolicitudVacaciones.Estado.PENDIENTE, SolicitudVacaciones.Estado.APROBADA)
        if activa and vac._superpuestas(solicitud.usuario, desde, hasta, excluir=None if nueva else solicitud):
            self.add_error(None, "Ya hay vacaciones pedidas o asignadas en esas fechas.")
            return

        solicitud.periodo = periodo
        solicitud.dias = (hasta - desde).days + 1
        if nueva and not solicitud.solicitada_por_id:
            solicitud.solicitada_por = self.usuario_admin

        def cambio():
            solicitud.save()
            vac.recalcular(solicitud.usuario)
            vac.validar_saldos(solicitud.usuario)

        error = vac.simular(cambio)

        if nueva:
            solicitud.pk = None
            solicitud._state.adding = True

        if error is not None:
            self.add_error(None, error)


@admin.register(SolicitudVacaciones)
class SolicitudVacacionesAdmin(ModelAdmin):
    form = SolicitudVacacionesForm
    list_display = ("usuario", "fecha_desde", "fecha_hasta", "dias", "periodo_anio", "estado")
    list_filter = ("estado", "periodo__anio")
    search_fields = ("usuario__email", "usuario__first_name", "usuario__last_name")
    autocomplete_fields = ("usuario",)
    readonly_fields = ("periodo", "dias", "solicitada_por", "respondida_por", "fecha_respuesta")
    fields = (
        "usuario", "fecha_desde", "fecha_hasta", "dias", "periodo", "estado", "comentario",
        "respuesta", "solicitada_por", "respondida_por", "fecha_respuesta",
    )

    @admin.display(description="Período", ordering="periodo__anio")
    def periodo_anio(self, obj):
        return obj.periodo.anio

    def get_readonly_fields(self, request, obj=None):
        campos = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            campos.append("usuario")
        return campos

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.usuario_admin = request.user
        return form

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if "estado" in form.changed_data or not change:
            if obj.estado != SolicitudVacaciones.Estado.PENDIENTE:
                obj.respondida_por = request.user
                obj.fecha_respuesta = timezone.now()
        super().save_model(request, obj, form, change)
        vac.recalcular(obj.usuario)

        if "estado" in form.changed_data or not change:
            from apps.notificaciones import eventos

            if obj.estado in (SolicitudVacaciones.Estado.APROBADA, SolicitudVacaciones.Estado.RECHAZADA):
                eventos.vacaciones_respondidas(obj, por=request.user)
            elif obj.estado == SolicitudVacaciones.Estado.PENDIENTE:
                eventos.vacaciones_pedidas(obj)

    def delete_model(self, request, obj):
        usuario = obj.usuario
        super().delete_model(request, obj)
        vac.recalcular(usuario)

    def delete_queryset(self, request, queryset):
        usuarios = {s.usuario for s in queryset.select_related("usuario")}
        super().delete_queryset(request, queryset)
        for usuario in usuarios:
            vac.recalcular(usuario)


class LicenciaAdminForm(forms.ModelForm):
    class Meta:
        model = Licencia
        fields = "__all__"

    def clean(self):
        datos = super().clean()
        usuario, tipo = datos.get("usuario") or getattr(self.instance, "usuario", None), datos.get("tipo")
        desde, hasta = datos.get("fecha_desde"), datos.get("fecha_hasta")
        if usuario and tipo and desde and hasta and datos.get("estado") in lic.VIGENTES:
            try:
                lic._validar(usuario, tipo, desde, hasta, excluir=self.instance if self.instance.pk else None)
            except ValidationError as error:
                raise ValidationError(error.messages)
        return datos


@admin.register(Licencia)
class LicenciaAdmin(ModelAdmin):
    form = LicenciaAdminForm
    list_display = ("usuario", "tipo", "fecha_desde", "fecha_hasta", "dias", "estado", "tiene_certificado")
    list_filter = ("estado", "tipo")
    search_fields = ("usuario__email", "usuario__first_name", "usuario__last_name", "motivo")
    autocomplete_fields = ("usuario",)
    date_hierarchy = "fecha_desde"
    readonly_fields = ("dias", "solicitada_por", "respondida_por", "fecha_respuesta", "certificado_nombre")
    fields = (
        "usuario", "tipo", "fecha_desde", "fecha_hasta", "dias", "estado", "motivo",
        "certificado", "certificado_nombre", "respuesta", "solicitada_por", "respondida_por", "fecha_respuesta",
    )

    @admin.display(description="Certificado", boolean=True)
    def tiene_certificado(self, obj):
        return bool(obj.certificado)

    def get_readonly_fields(self, request, obj=None):
        campos = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            campos.append("usuario")
        return campos

    def save_model(self, request, obj, form, change):
        obj.dias = lic.dias_corridos(obj.fecha_desde, obj.fecha_hasta)
        if not change:
            obj.solicitada_por = request.user
        if "certificado" in form.changed_data and obj.certificado:
            obj.certificado_nombre = obj.certificado.name.rsplit("/", 1)[-1][:255]
        cambio_estado = "estado" in form.changed_data or not change
        if cambio_estado and obj.estado != Licencia.Estado.PENDIENTE:
            obj.respondida_por = request.user
            obj.fecha_respuesta = timezone.now()
        super().save_model(request, obj, form, change)

        if cambio_estado:
            from apps.notificaciones import eventos

            if obj.estado in (Licencia.Estado.APROBADA, Licencia.Estado.RECHAZADA):
                eventos.licencia_respondida(obj, por=request.user)
            elif obj.estado == Licencia.Estado.PENDIENTE:
                eventos.licencia_pedida(obj)


@admin.register(RegistroIngreso)
class RegistroIngresoAdmin(ModelAdmin):
    list_display = ("usuario", "fecha", "ip")
    search_fields = ("usuario__email",)
    date_hierarchy = "fecha"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
