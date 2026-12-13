from django import forms
from django.utils.translation import gettext_lazy as _

from apps.proyecto.models import ProyectoDetalle


class ProyectoDetalleForm(forms.ModelForm):
    """
    Formulario utilizado para crear y modificar
    detalles de proyectos.

    Completa los campos automáticos antes de ejecutar
    la validación del modelo.
    """

    class Meta:
        model = ProyectoDetalle
        fields = "__all__"

    def clean(self):
        """
        Valida el origen seleccionado y completa
        tipo y unidad en la instancia.
        """

        cleaned_data = super().clean()

        item_catalogo = cleaned_data.get(
            "item_catalogo"
        )

        # ==================================================
        # VALIDACIÓN DEL ORIGEN
        # ==================================================

        if not item_catalogo:
            self.add_error(
                "item_catalogo",
                _(
                    "Debe seleccionar un ítem de catálogo "
                    "(los dispositivos también son ítems)."
                ),
            )

            return cleaned_data

        # ==================================================
        # CAMPOS AUTOMÁTICOS
        # ==================================================

        self.instance.tipo = (
            item_catalogo.tipo
        )

        self.instance.unidad = (
            item_catalogo.unidad
        )

        return cleaned_data
