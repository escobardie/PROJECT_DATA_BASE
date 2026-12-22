from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class DisenoRemito(models.Model):
    """
    Diseño base: encabezado y opciones con las que nace cada remito.
    Hay un solo registro (ver services/diseno.py).
    """

    datos = models.JSONField(
        default=dict,
        blank=True,
        verbose_name=_("Opciones"),
    )

    actualizado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("Actualizado por"),
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name=_("Última actualización"),
    )

    class Meta:
        verbose_name = _("Diseño del remito")
        verbose_name_plural = _("Diseño del remito")

    def __str__(self):
        return "Diseño del remito"
