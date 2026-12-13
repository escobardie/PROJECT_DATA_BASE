from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.catalogo.models import ItemCatalogo
from apps.common.choices import TipoItemCatalogoChoices
from apps.common.constants import (
    DEVICE_CODE_PREFIX,
    MAX_DESCRIPTION_LENGTH,
    MAX_NAME_LENGTH,
)

from apps.common.models import CodeModel

from .modelo_dispositivo import ModeloDispositivo


class Dispositivo(CodeModel):
    """
    Ficha técnica de un dispositivo (marca, modelo, tipo).

    El precio y el costo viven en su ítem de catálogo
    (tipo Dispositivo): el catálogo general es la única
    fuente de productos vendibles.

    No representa un equipo físico instalado.

    El equipo físico pertenece a InstalacionDispositivo.

    Ejemplo:

        Código:
            DIS-000001

        Producto:
            Cámara Hikvision DS-2CD2043G2-I

        Precio:
            $120000
    """

    CODE_PREFIX = DEVICE_CODE_PREFIX

    # ======================================================
    # RELACIÓN
    # ======================================================

    modelo = models.ForeignKey(
        ModeloDispositivo,
        on_delete=models.PROTECT,
        related_name="dispositivos",
        verbose_name=_("Modelo"),
        help_text=_(
            "Modelo técnico del dispositivo."
        ),
    )

    # ======================================================
    # INFORMACIÓN GENERAL
    # ======================================================

    nombre_comercial = models.CharField(
        max_length=MAX_NAME_LENGTH,
        verbose_name=_("Nombre comercial"),
        help_text=_(
            "Nombre utilizado internamente para el producto."
        ),
    )

    descripcion = models.TextField(
        max_length=MAX_DESCRIPTION_LENGTH,
        blank=True,
        verbose_name=_("Descripción"),
        help_text=_(
            "Descripción comercial del dispositivo."
        ),
    )

    # ======================================================
    # ÍTEM DE CATÁLOGO (precio y costo)
    # ======================================================

    item_catalogo = models.OneToOneField(
        ItemCatalogo,
        on_delete=models.PROTECT,
        related_name="dispositivo",
        limit_choices_to={
            "tipo": TipoItemCatalogoChoices.DISPOSITIVO,
        },
        verbose_name=_("Ítem de catálogo"),
        help_text=_(
            "Ítem vendible (tipo Dispositivo) que define "
            "el precio y el costo de este dispositivo."
        ),
    )

    # ======================================================
    # CONFIGURACIÓN
    # ======================================================

    orden = models.PositiveSmallIntegerField(
        default=0,
        db_index=True,
        verbose_name=_("Orden"),
        help_text=_(
            "Orden de visualización del catálogo."
        ),
    )

    # ======================================================
    # META
    # ======================================================

    class Meta:
        verbose_name = _("Dispositivo")
        verbose_name_plural = _("Dispositivos")

        ordering = (
            "orden",
            "nombre_comercial",
        )

        constraints = [
            models.UniqueConstraint(
                fields=[
                    "modelo",
                    "nombre_comercial",
                ],
                name="unique_dispositivo_modelo_nombre",
            ),
        ]

        indexes = [
            models.Index(
                fields=[
                    "orden",
                    "nombre_comercial",
                ],
                name="idx_dispositivo_orden_nombre",
            ),
        ]

    # ======================================================
    # REPRESENTACIÓN
    # ======================================================

    def __str__(self):
        return self.nombre_comercial

    # ======================================================
    # VALIDACIONES
    # ======================================================

    def clean(self):
        super().clean()

        if (
            self.item_catalogo_id
            and self.item_catalogo.tipo
            != TipoItemCatalogoChoices.DISPOSITIVO
        ):
            raise ValidationError(
                {
                    "item_catalogo": _(
                        "El ítem de catálogo debe ser "
                        "de tipo Dispositivo."
                    )
                }
            )

    # ======================================================
    # PRECIOS (desde el ítem de catálogo)
    # ======================================================

    @property
    def precio_venta(self):
        return self.item_catalogo.precio_venta

    @property
    def costo(self):
        return self.item_catalogo.costo