from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.choices import MonedaChoices, UnidadMedidaChoices
from apps.common.constants import MAX_PRICE_DIGITS, PRICE_DECIMAL_PLACES

from .remito import Remito


class DetalleRemito(models.Model):
    """
    Un renglón del remito. Es una copia: no cambia aunque después
    cambie el catálogo, el presupuesto o el proyecto.
    """

    remito = models.ForeignKey(
        Remito,
        on_delete=models.CASCADE,
        related_name="detalles",
        verbose_name=_("Remito"),
    )

    item_catalogo = models.ForeignKey(
        "catalogo.ItemCatalogo",
        on_delete=models.PROTECT,
        related_name="detalles_remito",
        blank=True,
        null=True,
        verbose_name=_("Ítem del catálogo"),
        help_text=_("Opcional: completa la descripción, la unidad y el precio."),
    )

    # Línea de la que se copió: sirve para saber cuánto falta entregar.
    detalle_telecom = models.ForeignKey(
        "telecom.DetallePresupuestoTelecom",
        on_delete=models.SET_NULL,
        related_name="detalles_remito",
        blank=True,
        null=True,
        editable=False,
    )

    detalle_proyecto = models.ForeignKey(
        "proyecto.ProyectoDetalle",
        on_delete=models.SET_NULL,
        related_name="detalles_remito",
        blank=True,
        null=True,
        editable=False,
    )

    codigo = models.CharField(
        max_length=30,
        blank=True,
        verbose_name=_("Código"),
    )

    descripcion = models.TextField(
        blank=True,
        verbose_name=_("Descripción"),
        help_text=_("Vacía: se usa el nombre del ítem del catálogo."),
    )

    cantidad = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.01"))],
        verbose_name=_("Cantidad"),
    )

    unidad = models.CharField(
        max_length=10,
        choices=UnidadMedidaChoices.choices,
        default=UnidadMedidaChoices.UNIDAD,
        verbose_name=_("Unidad"),
    )

    moneda = models.CharField(
        max_length=10,
        choices=MonedaChoices.choices,
        default=MonedaChoices.ARS,
        verbose_name=_("Moneda"),
    )

    precio_unitario = models.DecimalField(
        max_digits=MAX_PRICE_DIGITS,
        decimal_places=PRICE_DECIMAL_PLACES,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        verbose_name=_("Precio unitario"),
        help_text=_("Solo se imprime si el remito muestra precios."),
    )

    class Meta:
        verbose_name = _("Ítem del remito")
        verbose_name_plural = _("Ítems del remito")

        ordering = ("remito", "id")

    def __str__(self):
        return self.descripcion

    @property
    def subtotal(self):
        return (self.cantidad * self.precio_unitario).quantize(Decimal("0.01"))

    def clean(self):
        super().clean()

        if self.remito_id and not self.remito.es_borrador:
            raise ValidationError(
                _("Los ítems solo se cambian con el remito en borrador.")
            )

        self.descripcion = (self.descripcion or "").strip()

        if not self.descripcion and self.item_catalogo_id:
            self.descripcion = self.item_catalogo.nombre

        if not self.descripcion:
            raise ValidationError(
                {"descripcion": _("Elegí un ítem del catálogo o escribí la descripción.")}
            )
