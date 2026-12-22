"""Formularios de Telecom compartidos por el admin y el portal."""

from django import forms
from django.db.models import Q

from .models import PresupuestoTelecom, RecargoTelecom, ZonaTelecom


class ZonaRecargoFormMixin:
    """
    Ofrece las zonas y los recargos activos más los que el
    presupuesto ya tiene: si se dieron de baja después, el
    presupuesto se puede seguir editando sin perderlos.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for campo, modelo in (("zona", ZonaTelecom), ("recargo", RecargoTelecom)):
            if campo in self.fields:
                self.fields[campo].queryset = modelo.objects.filter(
                    Q(is_active=True) | Q(pk=getattr(self.instance, f"{campo}_id"))
                )

    def _get_validation_exclusions(self):
        excluidos = super()._get_validation_exclusions()

        # El modelo solo admite recargos activos: el que ya
        # estaba elegido no se vuelve a controlar.
        if self.instance.pk and "recargo" not in self.changed_data:
            excluidos.add("recargo")

        return excluidos


class PresupuestoTelecomAdminForm(ZonaRecargoFormMixin, forms.ModelForm):
    class Meta:
        model = PresupuestoTelecom
        fields = "__all__"
