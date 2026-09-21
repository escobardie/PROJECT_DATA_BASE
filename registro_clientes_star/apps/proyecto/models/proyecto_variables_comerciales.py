from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import BaseModel

from .proyecto import Proyecto


class ProyectoVariablesComerciales(BaseModel):
    """
    Variables económicas utilizadas para la confección
    y análisis comercial de un proyecto.

    Cada proyecto conserva su propia copia de estos valores
    para mantener la trazabilidad histórica aunque los
    parámetros comerciales generales cambien posteriormente.

    Los porcentajes se almacenan como valores porcentuales:

        21.00 = 21 %
        46.00 = 46 %
        5.00  = 5 %
    """

    # ======================================================
    # RELACIÓN
    # ======================================================

    proyecto = models.OneToOneField(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="variables_comerciales",
        verbose_name=_("Proyecto"),
    )

    # ======================================================
    # COTIZACIÓN
    # ======================================================

    dolar_referencia = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("1550.00"),
        validators=[
            MinValueValidator(
                Decimal("0.01")
            ),
        ],
        verbose_name=_("Dólar de referencia"),
        help_text=_(
            "Cotización del dólar utilizada como referencia "
            "para el proyecto."
        ),
    )

    # ======================================================
    # IMPUESTOS
    # ======================================================

    iva_porcentaje = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("21.00"),
        validators=[
            MinValueValidator(
                Decimal("0.00")
            ),
        ],
        verbose_name=_("IVA (%)"),
    )

    # ======================================================
    # MARKUP
    # ======================================================

    markup_porcentaje = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("46.00"),
        validators=[
            MinValueValidator(
                Decimal("0.00")
            ),
        ],
        verbose_name=_("Markup (%)"),
        help_text=_(
            "Markup comercial previsto para el proyecto."
        ),
    )

    markup_minimo_porcentaje = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("30.00"),
        validators=[
            MinValueValidator(
                Decimal("0.00")
            ),
        ],
        verbose_name=_("Markup mínimo (%)"),
        help_text=_(
            "Markup mínimo utilizado como parámetro "
            "de control comercial."
        ),
    )

    # ======================================================
    # COMISIÓN
    # ======================================================

    comision_porcentaje = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("5.00"),
        validators=[
            MinValueValidator(
                Decimal("0.00")
            ),
        ],
        verbose_name=_("Comisión (%)"),
    )

    # ======================================================
    # PROYECCIÓN
    # ======================================================

    inflacion_anual_porcentaje = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("30.00"),
        validators=[
            MinValueValidator(
                Decimal("0.00")
            ),
        ],
        verbose_name=_("Inflación anual (%)"),
    )

    # ======================================================
    # IMPREVISTOS
    # ======================================================

    imprevistos_porcentaje = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=[
            MinValueValidator(
                Decimal("0.00")
            ),
        ],
        verbose_name=_("Imprevistos (%)"),
    )

    # ======================================================
    # CONFIGURACIÓN
    # ======================================================

    class Meta:
        verbose_name = _(
            "Variables comerciales del proyecto"
        )
        verbose_name_plural = _(
            "Variables comerciales de los proyectos"
        )

    # ======================================================
    # REPRESENTACIÓN
    # ======================================================

    def __str__(self):
        return (
            f"{self.proyecto.codigo} - "
            f"{_('Variables comerciales')}"
        )