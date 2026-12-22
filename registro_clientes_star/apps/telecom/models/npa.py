from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from apps.common.choices import TipoConceptoTelecomChoices
from apps.common.models import BaseModel


class NpaTelecom(BaseModel):
    """
    Lista de precios que entrega Telecom (NPA).

    Hay una NPA de mano de obra (en pesos) y otra de
    materiales (en dólares). Cada ítem del catálogo
    (ConceptoTelecom) pertenece a una NPA y toma de ella
    su tipo.

    Solo puede haber una NPA vigente por tipo: al marcar
    una como vigente, la anterior del mismo tipo deja de
    estarlo. Los presupuestos ya cargados no cambian,
    porque cada línea guarda una copia del precio.
    """

    numero = models.CharField(
        max_length=30,
        unique=True,
        verbose_name=_("Número de NPA"),
    )

    tipo = models.CharField(
        max_length=20,
        choices=TipoConceptoTelecomChoices.choices,
        verbose_name=_("Tipo"),
        help_text=_(
            "Mano de obra (se cotiza en pesos) o "
            "materiales (se cotizan en dólares)."
        ),
    )

    descripcion = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("Descripción"),
        help_text=_("Por ejemplo: «Materiales - obras menores»."),
    )

    vigente = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name=_("Vigente"),
        help_text=_(
            "Solo los ítems de NPA vigentes se ofrecen al "
            "cargar un presupuesto. Al marcarla, la NPA "
            "vigente anterior del mismo tipo deja de serlo."
        ),
    )

    class Meta:
        verbose_name = _("NPA de telecom")
        verbose_name_plural = _("NPA de telecom")

        ordering = (
            "-vigente",
            "tipo",
            "-numero",
        )

    def __str__(self):
        texto = f"NPA {self.numero} - {self.get_tipo_display()}"

        if self.descripcion:
            texto += f" ({self.descripcion})"

        return texto

    def save(self, *args, **kwargs):
        from apps.remito.services.diseno import fijar_npa

        with transaction.atomic():
            # Los remitos ya generados conservan la que imprimieron.
            if self.pk and (
                NpaTelecom.objects
                .filter(pk=self.pk)
                .exclude(numero=self.numero, descripcion=self.descripcion, tipo=self.tipo)
                .exists()
            ):
                fijar_npa(self.pk)

            super().save(*args, **kwargs)

            if self.vigente:
                (
                    NpaTelecom.objects
                    .filter(tipo=self.tipo, vigente=True)
                    .exclude(pk=self.pk)
                    .update(vigente=False)
                )
