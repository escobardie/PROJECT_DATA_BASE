"""
Pantalla "Preparar presupuesto" y descarga del PDF, comunes a
todos los ModelAdmin que emiten presupuestos.

Uso::

    class ProyectoAdmin(PresupuestoPDFAdminMixin, ModelAdmin):
        def presupuesto_pdf_contexto(self, obj): ...
        def presupuesto_pdf_generar(self, obj, opciones): ...

URLs que agrega (por objeto):
    <app>_<modelo>_presupuesto_pdf           → PDF con lo guardado
    <app>_<modelo>_presupuesto_pdf_preparar  → edición previa
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from apps.common import presupuesto_opciones as op


class PresupuestoPDFAdminMixin:

    plantilla_preparar_presupuesto = "admin/common/presupuesto_pdf_preparar.html"
    # "remito": origen y destino en lugar de cliente y título, sin
    # aclaraciones comerciales (presupuestos Telecom).
    presupuesto_pdf_formato = "presupuesto"

    # --------------------------------------------------
    # A definir en cada ModelAdmin
    # --------------------------------------------------

    def presupuesto_pdf_contexto(self, obj) -> dict:
        raise NotImplementedError

    def presupuesto_pdf_generar(self, obj, opciones):
        """Devuelve (bytes del PDF, nombre de archivo)."""
        raise NotImplementedError

    def puede_ver_presupuesto_pdf(self, request, obj):
        return self.has_view_permission(request, obj)

    def puede_guardar_presupuesto_pdf(self, request, obj):
        return (
            self.puede_ver_presupuesto_pdf(request, obj)
            and self.has_change_permission(request, obj)
        )

    def presupuesto_pdf_volver(self, request, obj):
        """(dirección, texto) del enlace para salir de "Preparar"."""
        opts = self.model._meta
        return (
            reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[obj.pk]),
            "Volver a la ficha",
        )

    def presupuesto_pdf_guardado(self, request, obj, anteriores, nuevas):
        """Se llama después de guardar las opciones."""

    # --------------------------------------------------
    # URLs
    # --------------------------------------------------

    def _nombre_url_presupuesto(self, sufijo=""):
        opts = self.model._meta
        return f"{opts.app_label}_{opts.model_name}_presupuesto_pdf{sufijo}"

    def get_urls(self):
        return [
            path(
                "<path:object_id>/presupuesto-pdf/",
                self.admin_site.admin_view(self.presupuesto_pdf_view),
                name=self._nombre_url_presupuesto(),
            ),
            path(
                "<path:object_id>/presupuesto-pdf/preparar/",
                self.admin_site.admin_view(self.presupuesto_pdf_preparar_view),
                name=self._nombre_url_presupuesto("_preparar"),
            ),
            *super().get_urls(),
        ]

    # --------------------------------------------------
    # Vistas
    # --------------------------------------------------

    def _documento_presupuesto(self, request, object_id):
        obj = self.get_object(request, object_id)

        if obj is None:
            raise Http404

        if not self.puede_ver_presupuesto_pdf(request, obj):
            raise PermissionDenied

        return obj

    def _respuesta_pdf(self, request, obj, opciones):
        contenido, nombre = self.presupuesto_pdf_generar(
            obj, op.con_firma(opciones, request.user),
        )

        respuesta = HttpResponse(contenido, content_type="application/pdf")
        # inline: se abre en el navegador, desde donde se descarga.
        respuesta["Content-Disposition"] = f'inline; filename="{nombre}"'

        return respuesta

    def presupuesto_pdf_view(self, request, object_id):
        obj = self._documento_presupuesto(request, object_id)
        opciones = op.cargar_opciones(obj, self.presupuesto_pdf_contexto(obj))

        return self._respuesta_pdf(request, obj, opciones)

    def presupuesto_pdf_preparar_view(self, request, object_id):
        obj = self._documento_presupuesto(request, object_id)
        contexto = self.presupuesto_pdf_contexto(obj)
        opciones = op.cargar_opciones(obj, contexto)
        puede_guardar = self.puede_guardar_presupuesto_pdf(request, obj)

        if request.method == "POST":
            form, formset = op.formularios(opciones, request.POST)

            if form.is_valid() and formset.is_valid():
                nuevas = op.opciones_desde_formularios(form, formset)
                accion = request.POST.get("accion")

                if accion == "vista_previa":
                    return self._respuesta_pdf(request, obj, nuevas)

                if accion == "restablecer":
                    nuevas = op.opciones_por_defecto(contexto)

                if not puede_guardar:
                    raise PermissionDenied

                op.guardar_opciones(obj, nuevas, request.user, contexto)
                self.presupuesto_pdf_guardado(request, obj, opciones, nuevas)

                if accion == "guardar_y_ver":
                    return HttpResponseRedirect(
                        reverse(
                            f"admin:{self._nombre_url_presupuesto()}",
                            args=[obj.pk],
                        )
                    )

                messages.success(
                    request,
                    "Se guardaron los cambios del remito."
                    if self.presupuesto_pdf_formato == "remito"
                    else "Se guardó la configuración del presupuesto.",
                )
                return HttpResponseRedirect(request.get_full_path())
        else:
            form, formset = op.formularios(opciones)

        opts = self.model._meta
        es_remito = self.presupuesto_pdf_formato == "remito"
        url_volver, texto_volver = self.presupuesto_pdf_volver(request, obj)

        return TemplateResponse(
            request,
            self.plantilla_preparar_presupuesto,
            {
                **self.admin_site.each_context(request),
                "title": f"Preparar {'remito' if es_remito else 'presupuesto'} {obj}",
                "es_remito": es_remito,
                "opts": opts,
                "original": obj,
                "form": form,
                "formset": formset,
                "puede_guardar": puede_guardar,
                "tiene_configuracion": op.tiene_configuracion(obj),
                "url_ficha": reverse(
                    f"admin:{opts.app_label}_{opts.model_name}_change", args=[obj.pk]
                ),
                "url_volver": url_volver,
                "texto_volver": texto_volver,
                "url_pdf": reverse(f"admin:{self._nombre_url_presupuesto()}", args=[obj.pk]),
            },
        )
