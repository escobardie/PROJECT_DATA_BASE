"""
Diseño común de los formularios del admin: ficha + planilla + pestañas.

- Las primeras ``ficha_secciones`` secciones (fieldsets) quedan
  visibles arriba, como ficha compacta.
- El resto pasa a pestañas. ``ficha_pestanas`` permite agrupar
  varias secciones en una sola pestaña.
- Si se indica ``planilla_inline`` (prefijo del inline, p. ej.
  "detalles"), ese inline se muestra como planilla de ventas
  inmediatamente debajo de la ficha, con el resumen en vivo de
  ``planilla_resumen_template`` al lado (ver common/js/planilla.js).
  Puede ser una tupla de prefijos: varios bloques de líneas, uno
  debajo del otro, con un solo resumen que los suma a todos.

Uso::

    class MiAdmin(FichaAdminMixin, ModelAdmin):
        ficha_secciones = 1
        ficha_pestanas = {
            "Seguimiento": ("Recepción", "Envío", "Respuesta"),
        }
        planilla_inline = "detalles"
        planilla_resumen_template = "admin/app/modelo/resumen.html"
"""

from django import forms

PLANTILLA_FICHA = "admin/common/ficha_planilla.html"


class FichaAdminMixin:

    ficha_secciones = 1
    ficha_pestanas = {}
    planilla_inline = None
    planilla_resumen_template = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Los formularios sin plantilla propia usan la común.
        if self.planilla_inline and not self.change_form_template:
            self.change_form_template = PLANTILLA_FICHA

    @property
    def planilla_prefijos(self):
        """Prefijos de los inlines que forman la planilla."""

        if not self.planilla_inline:
            return ()

        if isinstance(self.planilla_inline, str):
            return (self.planilla_inline,)

        return tuple(self.planilla_inline)

    # ------------------------------------------------------
    # Secciones -> ficha + pestañas
    # ------------------------------------------------------

    def get_fieldsets(self, request, obj=None):
        fieldsets = list(super().get_fieldsets(request, obj))

        if len(fieldsets) <= self.ficha_secciones:
            return fieldsets

        ficha = fieldsets[: self.ficha_secciones]
        resto = fieldsets[self.ficha_secciones:]

        grupo_de = {
            str(seccion): str(pestana)
            for pestana, secciones in self.ficha_pestanas.items()
            for seccion in secciones
        }

        pestanas = []
        indice = {}

        for nombre, opciones in resto:
            pestana = grupo_de.get(str(nombre), nombre)
            campos = tuple(opciones.get("fields", ()))

            if str(pestana) in indice:
                anterior = pestanas[indice[str(pestana)]][1]
                anterior["fields"] = tuple(anterior["fields"]) + campos
                continue

            nuevas = dict(opciones)
            nuevas["fields"] = campos
            nuevas["classes"] = tuple(
                c for c in opciones.get("classes", ()) if c != "collapse"
            ) + (() if "tab" in opciones.get("classes", ()) else ("tab",))

            if str(pestana) != str(nombre):
                # Una pestaña que agrupa varias secciones no
                # conserva la descripción de una sola.
                nuevas.pop("description", None)

            indice[str(pestana)] = len(pestanas)
            pestanas.append((pestana, nuevas))

        return ficha + pestanas

    # ------------------------------------------------------
    # Recursos
    # ------------------------------------------------------

    @property
    def media(self):
        media = super().media

        if self.planilla_inline:
            media += forms.Media(
                js=(estatico_versionado("common/js/planilla.js"),),
            )

        return media


def estatico_versionado(ruta):
    """
    URL de un archivo estático con ?v=<fecha de modificación>, para
    que el navegador descargue la versión nueva tras cada cambio en
    lugar de usar la copia vieja de su caché.
    """

    from django.contrib.staticfiles import finders
    from django.templatetags.static import static
    import os

    archivo = finders.find(ruta)
    version = int(os.path.getmtime(archivo)) if archivo else 0

    return f"{static(ruta)}?v={version}"
