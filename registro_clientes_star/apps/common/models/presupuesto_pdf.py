"""
Modelos de apoyo para los presupuestos en PDF.

- AclaracionPresupuesto: catálogo de aclaraciones comerciales
  ("IVA", "Moneda", "Higiene y Seguridad"...) que se ofrecen al
  preparar cada presupuesto.
- ConfiguracionPresupuestoPDF: lo que el usuario eligió mostrar
  en el PDF de un presupuesto concreto (Proyecto, Presupuesto
  Telecom...), para que se regenere igual.
"""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import BaseModel


class AclaracionPresupuesto(BaseModel):
    """
    Aclaración comercial reutilizable.

    En el texto, **así** se imprime en negrita y {moneda} se
    reemplaza por la moneda del presupuesto.
    """

    titulo = models.CharField(
        max_length=100,
        verbose_name=_("Título"),
        help_text=_("Se imprime en negrita. Ej.: Higiene y Seguridad"),
    )

    texto = models.TextField(
        verbose_name=_("Texto"),
        help_text=_(
            "Escribí **entre dobles asteriscos** lo que va en negrita. "
            "{moneda} se reemplaza por la moneda del presupuesto."
        ),
    )

    orden = models.PositiveIntegerField(
        default=0,
        verbose_name=_("Orden"),
    )

    por_defecto = models.BooleanField(
        default=True,
        verbose_name=_("Incluida por defecto"),
        help_text=_("Aparece tildada al preparar un presupuesto nuevo."),
    )

    class Meta:
        ordering = ("orden", "titulo")
        verbose_name = _("Aclaración comercial")
        verbose_name_plural = _("Aclaraciones comerciales")

    def __str__(self):
        return self.titulo


class ConfiguracionPresupuestoPDF(models.Model):
    """
    Opciones elegidas para el PDF de un presupuesto concreto.
    """

    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
    )

    object_id = models.PositiveBigIntegerField()

    documento = GenericForeignKey("content_type", "object_id")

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
        verbose_name = _("Configuración de presupuesto PDF")
        verbose_name_plural = _("Configuraciones de presupuesto PDF")
        constraints = [
            models.UniqueConstraint(
                fields=("content_type", "object_id"),
                name="config_presupuesto_pdf_unica",
            ),
        ]

    def __str__(self):
        return f"{self.content_type} #{self.object_id}"
