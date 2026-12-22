from django.db import models
from django.utils.translation import gettext_lazy as _


class SeguimientoRemito(models.Model):
    """Novedad cargada a mano sobre la entrega de un remito."""

    remito = models.ForeignKey(
        "remito.Remito",
        on_delete=models.CASCADE,
        related_name="seguimientos",
        verbose_name=_("Remito"),
    )

    usuario = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.PROTECT,
        related_name="seguimientos_remito",
        verbose_name=_("Usuario"),
    )

    fecha = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_("Fecha"),
    )

    comentario = models.TextField(verbose_name=_("Novedad"))

    class Meta:
        verbose_name = _("Seguimiento de remito")
        verbose_name_plural = _("Seguimientos de remitos")
        ordering = ("-fecha", "-pk")

    def __str__(self):
        return f"{self.remito} – {self.fecha:%d/%m/%Y}"
