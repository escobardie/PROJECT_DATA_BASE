from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import CodeModel
from apps.common.constants import (
    CONCEPT_TELECOM_CODE_PREFIX,
    MAX_NAME_LENGTH,
    MAX_PRICE_DIGITS,
    PRICE_DECIMAL_PLACES,
    DEFAULT_AMOUNT,
)
from apps.common.choices import (
    TipoConceptoTelecomChoices,
    MonedaChoices,
)

from .npa import NpaTelecom


class ConceptoTelecom(CodeModel):
    """
    Ítem de una NPA de Telecom: una tarea de mano de obra
    o un material, con su código y precio unitario según
    la lista que entrega Telecom.

    El tipo y la moneda los define la NPA a la que
    pertenece (mano de obra en pesos, materiales en
    dólares).

    Un presupuesto no apunta directamente a los cambios de
    precio de este catálogo: cada línea de presupuesto
    (DetallePresupuestoTelecom) guarda una copia histórica
    del precio al momento de agregarse.
    """

    CODE_PREFIX = CONCEPT_TELECOM_CODE_PREFIX

    # ======================================================
    # INFORMACIÓN GENERAL
    # ======================================================

    npa = models.ForeignKey(
        NpaTelecom,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name=_("NPA"),
    )

    codigo_npa = models.CharField(
        max_length=30,
        blank=True,
        db_index=True,
        verbose_name=_("Código NPA"),
        help_text=_("Código o posición del ítem en la NPA de Telecom."),
    )

    tipo = models.CharField(
        max_length=20,
        choices=TipoConceptoTelecomChoices.choices,
        editable=False,
        verbose_name=_("Tipo"),
        help_text=_("Lo define la NPA."),
    )

    nombre = models.CharField(
        max_length=MAX_NAME_LENGTH,
        verbose_name=_("Nombre"),
        help_text=_(
            "Nombre corto del ítem, para listados y "
            "selección rápida."
        ),
    )

    descripcion = models.TextField(
        blank=True,
        verbose_name=_("Descripción"),
        help_text=_(
            "Detalle completo de lo que incluye el ítem."
        ),
    )

    # ======================================================
    # INFORMACIÓN COMERCIAL
    # ======================================================

    moneda = models.CharField(
        max_length=10,
        choices=MonedaChoices.choices,
        default=MonedaChoices.ARS,
        editable=False,
        verbose_name=_("Moneda"),
        help_text=_("La define la NPA."),
    )

    precio_unitario = models.DecimalField(
        max_digits=MAX_PRICE_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default=DEFAULT_AMOUNT,
        verbose_name=_("Precio unitario"),
    )

    class Meta:
        verbose_name = _("Ítem de NPA")
        verbose_name_plural = _("Ítems de NPA")

        ordering = (
            "tipo",
            "codigo_npa",
            "nombre",
        )

        constraints = [
            models.UniqueConstraint(
                fields=(
                    "npa",
                    "nombre",
                ),
                name="unique_concepto_telecom_npa_nombre",
            )
        ]

    def __str__(self):
        if self.codigo_npa:
            return f"{self.codigo_npa} - {self.nombre}"

        return self.nombre

    # ======================================================
    # TIPO Y MONEDA SEGÚN LA NPA
    # ======================================================
    # El presupuesto Telecom suma la mano de obra en pesos
    # y los materiales en dólares (ver PresupuestoTelecom).
    # Por eso el tipo sale de la NPA y la moneda, del tipo.

    MONEDA_POR_TIPO = {
        TipoConceptoTelecomChoices.MANO_DE_OBRA: MonedaChoices.ARS,
        TipoConceptoTelecomChoices.MATERIAL: MonedaChoices.USD,
    }

    def _tomar_tipo_de_la_npa(self):
        if self.npa_id:
            self.tipo = self.npa.tipo
            self.moneda = self.MONEDA_POR_TIPO[self.tipo]

    def clean(self):
        super().clean()

        self._tomar_tipo_de_la_npa()

        if self.npa_id and self.codigo_npa:
            repetido = (
                ConceptoTelecom.objects
                .filter(npa_id=self.npa_id, codigo_npa=self.codigo_npa)
                .exclude(pk=self.pk)
                .exists()
            )

            if repetido:
                raise ValidationError(
                    {
                        "codigo_npa": _(
                            "Ya hay un ítem con ese código en esta NPA."
                        )
                    }
                )

    def save(self, *args, **kwargs):
        self._tomar_tipo_de_la_npa()

        super().save(*args, **kwargs)
