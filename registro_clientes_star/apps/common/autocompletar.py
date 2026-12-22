"""
Autocompletado dinámico de formularios del admin.

Al elegir un elemento (ítem de catálogo, concepto, servicio...)
en un campo de selección, el navegador pide sus datos y completa
las columnas de la misma fila (precio, unidad, tipo...) y
recalcula subtotales y totales sin guardar.

Uso en un ModelAdmin o inline::

    class MiInline(AutocompletarAdminMixin, TabularInline):
        autocompletar = {
            "item_catalogo": {
                # campo del formulario: dato del elemento
                "precio_unitario": "precio_venta",
                "unidad": "unidad",
            },
        }
        # Campos que sólo se completan si están vacíos.
        autocompletar_si_vacio = ("descripcion",)
        # Campos de ``autocompletar`` que no pisan lo escrito a mano:
        # se completan si están vacíos o tienen el dato anterior.
        autocompletar_conservar = ("sitio_obra",)
        # Valores que toman otros campos al vaciar la selección.
        autocompletar_al_vaciar = {"recargo": {"factor": "1.00"}}
        # Fórmulas recalculadas al cambiar cualquier valor de la fila.
        autocompletar_calculos = {
            "subtotal": "cantidad * precio_unitario",
        }

Los datos que puede leer el navegador de cada modelo están
limitados por FUENTES.
"""

import json
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.urls import path, reverse

# ======================================================
# DATOS PERMITIDOS POR MODELO
# ======================================================

FUENTES = {
    "catalogo.itemcatalogo": (
        "nombre",
        "tipo",
        "unidad",
        "costo",
        "precio_venta",
        "margen_bruto",
    ),
    "telecom.conceptotelecom": (
        "codigo_npa",
        "nombre",
        "tipo",
        "moneda",
        "precio_unitario",
    ),
    "telecom.zonatelecom": (
        "provincia",
        "factor_multiplicador",
    ),
    "telecom.recargotelecom": (
        "tipo",
        "factor",
    ),
    "cuenta_cliente.sucursal": (
        "nombre",
        "domicilio",
    ),
    "servicio.servicio": (
        "nombre",
        "precio_abono",
    ),
}


def _valor(objeto, campo):
    valor = getattr(objeto, campo, None)

    if callable(valor):
        valor = valor()

    if isinstance(valor, Decimal):
        return str(valor)

    if valor is None:
        return ""

    return valor if isinstance(valor, (int, float, bool)) else str(valor)


def datos_elemento(request, fuente, pk):
    """
    Devuelve en JSON los datos permitidos de un elemento.
    """

    campos = FUENTES.get(fuente)

    if campos is None:
        raise Http404

    from django.apps import apps

    app_label, model_name = fuente.split(".")
    modelo = apps.get_model(app_label, model_name)

    permiso = f"{app_label}.view_{model_name}"
    permiso_cambio = f"{app_label}.change_{model_name}"

    if not (
        request.user.has_perm(permiso)
        or request.user.has_perm(permiso_cambio)
        # Quien carga un detalle puede no tener acceso al
        # listado del catálogo, pero sí debe ver el precio
        # del elemento que elige.
        or request.user.is_staff
    ):
        raise PermissionDenied

    try:
        objeto = modelo.objects.get(pk=pk)
    except modelo.DoesNotExist:
        raise Http404

    datos = {campo: _valor(objeto, campo) for campo in campos}

    # Nombre visible de los campos con opciones (p. ej. "UN" -> "Unidad"),
    # para mostrarlo en las columnas de solo lectura.
    datos["_etiquetas"] = {
        campo: str(getattr(objeto, f"get_{campo}_display")())
        for campo in campos
        if hasattr(objeto, f"get_{campo}_display")
    }

    return JsonResponse(datos)


def urls():
    """
    URLs del autocompletado (protegidas por el login del admin).
    """

    return [
        path(
            "admin/autocompletar/<str:fuente>/<int:pk>/",
            admin.site.admin_view(datos_elemento),
            name="autocompletar_datos",
        ),
    ]


# ======================================================
# MIXIN PARA ADMINS E INLINES
# ======================================================

class AutocompletarAdminMixin:
    """
    Agrega a los campos de selección configurados los datos
    que usa autocompletar.js para completar la fila.
    """

    autocompletar = {}
    autocompletar_si_vacio = ()
    autocompletar_conservar = ()
    autocompletar_al_vaciar = {}
    autocompletar_calculos = {}
    # Campos que sólo se autocompletan en el alta (p. ej. valores
    # que el modelo copia una única vez al crear el registro).
    autocompletar_solo_al_crear = ()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        formfield = super().formfield_for_foreignkey(
            db_field,
            request,
            **kwargs,
        )

        mapa = self.autocompletar.get(db_field.name)

        if formfield is None or mapa is None:
            return formfield

        editando = bool(
            getattr(request, "resolver_match", None)
            and request.resolver_match.kwargs.get("object_id")
        )

        if editando and db_field.name in self.autocompletar_solo_al_crear:
            return formfield

        modelo = db_field.related_model._meta
        fuente = f"{modelo.app_label}.{modelo.model_name}"

        no_permitidos = set(mapa.values()) - set(FUENTES.get(fuente, ()))

        if no_permitidos:
            raise ValueError(
                f"Datos no expuestos en FUENTES[{fuente!r}]: "
                f"{sorted(no_permitidos)}"
            )

        formfield.widget.attrs.update(
            {
                "data-autocompletar-url": reverse(
                    "autocompletar_datos",
                    args=(fuente, 0),
                ),
                "data-autocompletar-campos": json.dumps(mapa),
                "data-autocompletar-si-vacio": json.dumps(
                    list(self.autocompletar_si_vacio)
                ),
                "data-autocompletar-conservar": json.dumps(
                    [c for c in self.autocompletar_conservar if c in mapa]
                ),
                "data-autocompletar-al-vaciar": json.dumps(
                    self.autocompletar_al_vaciar.get(db_field.name, {})
                ),
                "data-autocompletar-calculos": json.dumps(
                    self.autocompletar_calculos
                ),
            }
        )

        return formfield

    @property
    def media(self):
        from django import forms

        from apps.common.admin_layout import estatico_versionado

        return super().media + forms.Media(
            js=(estatico_versionado("common/js/autocompletar.js"),),
        )
