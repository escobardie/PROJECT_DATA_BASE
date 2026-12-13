from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from .base import BaseModel


class ArchivoDocumentalBase(BaseModel):
    """
    Base común de los archivos adjuntos (Proyecto, OT, ...).

    Reúne lo que comparten todos los historiales
    documentales:

    - origen del archivo: local o Google Drive;
    - datos de Google Drive;
    - descripción y fecha del documento;
    - retiro lógico con trazabilidad (fecha, usuario, motivo).

    Cada modelo concreto define:

    - la relación con su entidad (proyecto, orden_trabajo...);
    - ``usuario`` y ``usuario_retiro`` (con sus related_name);
    - ``archivo`` (FileField con su ``upload_to``);
    - su ``Meta`` y ``__str__``.

    Los archivos no se eliminan físicamente: si dejan
    de ser válidos se retiran lógicamente.
    """

    # ======================================================
    # ORIGEN DEL ARCHIVO
    # ======================================================

    class Origen(models.TextChoices):
        LOCAL = (
            "LOCAL",
            _("Archivo local"),
        )

        GOOGLE_DRIVE = (
            "GOOGLE_DRIVE",
            _("Google Drive"),
        )

    origen = models.CharField(
        max_length=20,
        choices=Origen.choices,
        default=Origen.LOCAL,
        db_index=True,
        verbose_name=_("Origen"),
        help_text=_(
            "Indica dónde se encuentra almacenado "
            "el documento."
        ),
    )

    # ======================================================
    # DOCUMENTO
    # ======================================================

    fecha_documento = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha del documento"),
        help_text=_(
            "Fecha y hora asociada al documento, "
            "fotografía o evidencia."
        ),
    )

    descripcion = models.CharField(
        max_length=150,
        blank=True,
        default="",
        verbose_name=_("Descripción"),
        help_text=_(
            "Descripción breve del contenido "
            "del archivo."
        ),
    )

    # ======================================================
    # GOOGLE DRIVE
    # ======================================================

    drive_file_id = models.CharField(
        max_length=255,
        blank=True,
        default="",
        db_index=True,
        editable=False,
        verbose_name=_("ID de Google Drive"),
        help_text=_(
            "Identificador único asignado por Google Drive."
        ),
    )

    drive_nombre = models.CharField(
        max_length=255,
        blank=True,
        default="",
        editable=False,
        verbose_name=_("Nombre en Google Drive"),
    )

    drive_mime_type = models.CharField(
        max_length=255,
        blank=True,
        default="",
        editable=False,
        verbose_name=_("Tipo MIME de Google Drive"),
    )

    drive_web_view_link = models.URLField(
        max_length=1000,
        blank=True,
        default="",
        editable=False,
        verbose_name=_("Enlace de Google Drive"),
        help_text=_(
            "Enlace para abrir el documento en Google Drive."
        ),
    )

    # ======================================================
    # RETIRO LÓGICO
    # ======================================================

    fecha_retiro = models.DateTimeField(
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Fecha de retiro"),
    )

    motivo_retiro = models.CharField(
        max_length=250,
        blank=True,
        default="",
        editable=False,
        verbose_name=_("Motivo del retiro"),
    )

    class Meta:
        abstract = True

    # ======================================================
    # VALIDACIONES
    # ======================================================

    def clean(self):
        """
        Mantiene consistencia entre archivo local,
        Google Drive, estado documental y retiro.
        """

        super().clean()

        errores = {}

        for campo in (
            "descripcion",
            "drive_file_id",
            "drive_nombre",
            "drive_mime_type",
            "drive_web_view_link",
            "motivo_retiro",
        ):
            setattr(
                self,
                campo,
                (getattr(self, campo) or "").strip(),
            )

        tiene_drive = bool(
            self.drive_file_id
            or self.drive_nombre
            or self.drive_mime_type
            or self.drive_web_view_link
        )

        # ---------- archivo local ----------
        if self.origen == self.Origen.LOCAL:
            if not self.archivo:
                errores["archivo"] = _(
                    "Debe seleccionar un archivo local."
                )

            if tiene_drive:
                errores["origen"] = _(
                    "Un archivo local no puede contener "
                    "información de Google Drive."
                )

        # ---------- Google Drive ----------
        elif self.origen == self.Origen.GOOGLE_DRIVE:
            if self.archivo:
                errores["archivo"] = _(
                    "Un archivo de Google Drive no debe "
                    "almacenarse también como archivo local."
                )

            if not self.drive_file_id:
                errores["drive_file_id"] = _(
                    "Debe existir un identificador "
                    "de Google Drive."
                )

            if not self.drive_nombre:
                errores["drive_nombre"] = _(
                    "Debe existir un nombre "
                    "para el archivo de Google Drive."
                )

            if not self.drive_web_view_link:
                errores["drive_web_view_link"] = _(
                    "Debe existir un enlace para abrir "
                    "el archivo en Google Drive."
                )

        else:
            errores["origen"] = _(
                "El origen del archivo no es válido."
            )

        # ---------- retiro ----------
        if not self.is_active:
            if not self.fecha_retiro:
                errores["fecha_retiro"] = _(
                    "Un archivo retirado debe tener "
                    "fecha de retiro."
                )

            if not self.usuario_retiro_id:
                errores["usuario_retiro"] = _(
                    "Un archivo retirado debe indicar "
                    "quién realizó el retiro."
                )

            if not self.motivo_retiro:
                errores["motivo_retiro"] = _(
                    "Debe indicar el motivo del retiro."
                )

        elif (
            self.fecha_retiro
            or self.usuario_retiro_id
            or self.motivo_retiro
        ):
            errores["is_active"] = _(
                "Un archivo activo no puede contener "
                "información de retiro."
            )

        # ---------- coherencia temporal ----------
        if (
            self.fecha_documento
            and self.fecha_retiro
            and self.fecha_retiro < self.fecha_documento
        ):
            errores["fecha_retiro"] = _(
                "La fecha de retiro no puede ser anterior "
                "a la fecha del documento."
            )

        if errores:
            raise ValidationError(errores)

    # ======================================================
    # PROPIEDADES
    # ======================================================

    @property
    def nombre_archivo(self):
        """
        Nombre visible del documento, sea cual sea su origen.
        """

        if self.origen == self.Origen.GOOGLE_DRIVE:
            return (
                self.drive_nombre
                or _("Archivo de Google Drive")
            )

        if not self.archivo:
            return _("Archivo sin cargar")

        return self.archivo.name.rsplit("/", 1)[-1]

    @property
    def es_local(self):
        return self.origen == self.Origen.LOCAL

    @property
    def es_google_drive(self):
        return self.origen == self.Origen.GOOGLE_DRIVE

    @property
    def esta_disponible(self):
        """
        Indica si el documento sigue activo en el historial.
        """

        return bool(self.is_active)
