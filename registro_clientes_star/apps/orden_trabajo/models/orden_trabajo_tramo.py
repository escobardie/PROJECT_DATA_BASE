from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel
from apps.usuarios.models import Usuario

from .orden_trabajo import OrdenTrabajo


class OrdenTrabajoTramo(BaseModel):
    """
    Un tramo de trabajo efectivo de la OT: va de un inicio o
    reanudación a la siguiente pausa, finalización o cancelación.

    Las horas trabajadas de la OT son la suma de sus tramos,
    sin las pausas. Un tramo sin ``fin`` está en curso.
    """

    orden_trabajo = models.ForeignKey(
        OrdenTrabajo,
        on_delete=models.CASCADE,
        related_name="tramos",
        verbose_name=_("Orden de trabajo"),
    )
    inicio = models.DateTimeField(verbose_name=_("Inicio"))
    fin = models.DateTimeField(blank=True, null=True, verbose_name=_("Fin"))
    usuario_inicio = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="tramos_ot_iniciados",
        blank=True,
        null=True,
        verbose_name=_("Iniciado por"),
    )
    usuario_fin = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="tramos_ot_cerrados",
        blank=True,
        null=True,
        verbose_name=_("Cerrado por"),
    )
    motivo_fin = models.CharField(
        max_length=20,
        blank=True,
        default="",
        verbose_name=_("Cierre"),
        help_text=_("Pausa, finalización o cancelación."),
    )

    class Meta:
        verbose_name = _("Tramo de trabajo")
        verbose_name_plural = _("Tramos de trabajo")
        ordering = ("inicio",)
        constraints = [
            models.UniqueConstraint(
                fields=("orden_trabajo",),
                condition=models.Q(fin__isnull=True),
                name="ot_un_solo_tramo_abierto",
            ),
        ]

    def __str__(self):
        return f"{self.orden_trabajo} · {self.inicio:%d/%m/%Y %H:%M}"

    def clean(self):
        super().clean()
        if self.fin and self.inicio and self.fin < self.inicio:
            raise ValidationError({"fin": _("El fin no puede ser anterior al inicio.")})

    def segundos(self, hasta=None) -> float:
        from django.utils import timezone

        fin = self.fin or hasta or timezone.now()
        return max((fin - self.inicio).total_seconds(), 0)
