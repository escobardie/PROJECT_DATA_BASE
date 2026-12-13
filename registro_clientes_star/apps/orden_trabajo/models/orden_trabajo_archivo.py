from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import ArchivoDocumentalBase
from apps.usuarios.models import Usuario

from .orden_trabajo import OrdenTrabajo


class OrdenTrabajoArchivo(ArchivoDocumentalBase):
    """
    Representa un archivo asociado a una Orden de Trabajo.

    Puede corresponder a:

    - documentos;
    - fotografías;
    - evidencias;
    - informes;
    - actas;
    - archivos técnicos;
    - cualquier otra documentación relacionada
      con la ejecución de la OT.

    Los archivos forman parte del historial documental.

    Una vez registrados no deben modificarse ni eliminarse
    físicamente desde el flujo funcional normal.

    Si un archivo deja de ser válido, debe retirarse
    lógicamente conservando su trazabilidad.
    """

    # ======================================================
    # RELACIONES
    # ======================================================

    orden_trabajo = models.ForeignKey(
        OrdenTrabajo,
        on_delete=models.CASCADE,
        related_name="archivos",
        verbose_name=_("Orden de trabajo"),
    )

    usuario = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="archivos_ordenes_trabajo",
        editable=False,
        verbose_name=_("Cargado por"),
        help_text=_(
            "Usuario que registró formalmente "
            "el archivo en la orden de trabajo."
        ),
    )

    # ======================================================
    # ARCHIVO (fecha, descripción, origen y Drive en la base)
    # ======================================================

    archivo = models.FileField(
        upload_to="ordenes_trabajo/%Y/%m/",
        blank=True,
        default="",
        verbose_name=_("Archivo"),
        help_text=_(
            "Documento, fotografía o archivo técnico "
            "relacionado con la orden de trabajo."
        ),
    )

    usuario_retiro = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="archivos_ot_retirados",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Retirado por"),
        help_text=_(
            "Usuario que retiró formalmente "
            "el archivo."
        ),
    )

    # ======================================================
    # CONFIGURACIÓN
    # ======================================================

    class Meta(ArchivoDocumentalBase.Meta):
        verbose_name = _(
            "Archivo de orden de trabajo"
        )

        verbose_name_plural = _(
            "Archivos de órdenes de trabajo"
        )

        ordering = (
            "-is_active",
            "-fecha_documento",
            "-created_at",
        )

        indexes = [
            models.Index(
                fields=[
                    "orden_trabajo",
                    "is_active",
                ],
                name="idx_ot_arch_activo",
            ),
            models.Index(
                fields=[
                    "orden_trabajo",
                    "fecha_documento",
                ],
                name="idx_ot_arch_fecha",
            ),
        ]

    # ======================================================
    # REPRESENTACIÓN
    # ======================================================

    def __str__(self):
        return (
            f"{self.orden_trabajo.codigo} - "
            f"{self.nombre_archivo}"
        )