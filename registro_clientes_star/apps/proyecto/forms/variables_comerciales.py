from django import forms

from apps.proyecto.models import (
    ProyectoVariablesComerciales,
)


class ProyectoVariablesComercialesForm(
    forms.ModelForm
):
    """
    Formulario para administrar las variables
    comerciales asociadas a un proyecto.
    """

    class Meta:
        model = ProyectoVariablesComerciales

        fields = (
            "dolar_referencia",
            "iva_porcentaje",
            "markup_porcentaje",
            "markup_minimo_porcentaje",
            "comision_porcentaje",
            "inflacion_anual_porcentaje",
            "imprevistos_porcentaje",
        )

        widgets = {
            "dolar_referencia": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0.01",
                    "class": "variables-comerciales-input",
                }
            ),

            "iva_porcentaje": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0",
                    "class": "variables-comerciales-input",
                }
            ),

            "markup_porcentaje": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0",
                    "class": "variables-comerciales-input",
                }
            ),

            "markup_minimo_porcentaje": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0",
                    "class": "variables-comerciales-input",
                }
            ),

            "comision_porcentaje": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0",
                    "class": "variables-comerciales-input",
                }
            ),

            "inflacion_anual_porcentaje": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0",
                    "class": "variables-comerciales-input",
                }
            ),

            "imprevistos_porcentaje": forms.NumberInput(
                attrs={
                    "step": "0.01",
                    "min": "0",
                    "class": "variables-comerciales-input",
                }
            ),
        }