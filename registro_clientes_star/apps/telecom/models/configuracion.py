from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.cuenta_cliente.models.cliente import CuentaCliente


class ConfiguracionTelecom(models.Model):
    """
    Configuración única de Telecom.

    Telecom es un solo cliente con muchas sucursales: acá se
    indica cuál es, y los presupuestos Telecom solo aceptan
    sucursales de ese cliente. Hay una única fila
    (ver actual()).
    """

    cuenta_cliente = models.ForeignKey(
        CuentaCliente,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name=_("Cliente Telecom"),
        help_text=_(
            "Cliente al que pertenecen las sucursales de "
            "los presupuestos Telecom."
        ),
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name=_("Última actualización"),
    )

    class Meta:
        verbose_name = _("Configuración Telecom")
        verbose_name_plural = _("Configuración Telecom")

    def __str__(self):
        return str(_("Configuración Telecom"))

    def clean(self):
        super().clean()

        if ConfiguracionTelecom.objects.exclude(pk=self.pk).exists():
            raise ValidationError(
                _("Ya existe la configuración Telecom: editá esa.")
            )

    @classmethod
    def actual(cls):
        return cls.objects.select_related("cuenta_cliente").first()

    @classmethod
    def cliente_id(cls):
        """
        Id del cliente Telecom, o None si todavía no se
        configuró.
        """

        return (
            cls.objects
            .values_list("cuenta_cliente_id", flat=True)
            .first()
        )
