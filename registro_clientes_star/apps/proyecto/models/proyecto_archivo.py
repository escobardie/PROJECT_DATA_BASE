from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.models import ArchivoDocumentalBase
from apps.usuarios.models import Usuario

from .proyecto import Proyecto


class ProyectoArchivo(ArchivoDocumentalBase):
    """
    Representa un archivo asociado a un Proyecto.

    El documento puede almacenarse en:

    - almacenamiento local administrado por Django;
    - Google Drive.

    Los archivos forman parte del historial documental
    del Proyecto.

    Una vez registrados no deben modificarse ni eliminarse
    directamente desde el flujo funcional.

    Si un documento deja de ser válido debe retirarse
    lógicamente conservando toda su trazabilidad.
    """

    # ======================================================
    # RELACIONES
    # ======================================================

    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.CASCADE,
        related_name="archivos",
        verbose_name=_("Proyecto"),
    )

    usuario = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="archivos_proyectos",
        editable=False,
        verbose_name=_("Cargado por"),
        help_text=_(
            "Usuario que registró formalmente "
            "el archivo en el proyecto."
        ),
    )

    # ======================================================
    # ARCHIVO LOCAL
    # ======================================================

    archivo = models.FileField(
        upload_to="proyectos/%Y/%m/",
        blank=True,
        default="",
        verbose_name=_("Archivo local"),
        help_text=_(
            "Documento almacenado localmente "
            "por la aplicación."
        ),
    )

    # ======================================================
    # RETIRO LÓGICO (resto de campos en la base)
    # ======================================================

    usuario_retiro = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="archivos_proyecto_retirados",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Retirado por"),
    )

    # ======================================================
    # CONFIGURACIÓN
    # ======================================================

    class Meta(ArchivoDocumentalBase.Meta):
        verbose_name = _(
            "Archivo de proyecto"
        )

        verbose_name_plural = _(
            "Archivos de proyectos"
        )

        ordering = (
            "-is_active",
            "-fecha_documento",
            "-created_at",
        )

        indexes = [
            models.Index(
                fields=[
                    "proyecto",
                    "is_active",
                ],
                name="idx_proy_arch_act",
            ),
            models.Index(
                fields=[
                    "proyecto",
                    "fecha_documento",
                ],
                name="idx_proy_arch_fec",
            ),
            models.Index(
                fields=[
                    "proyecto",
                    "origen",
                ],
                name="idx_proy_arch_ori",
            ),
        ]

    # ======================================================
    # REPRESENTACIÓN
    # ======================================================

    def __str__(self):
        return (
            f"{self.proyecto.codigo} - "
            f"{self.nombre_archivo}"
        )