from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.choices import EstadoRemitoChoices
from apps.common.constants import (
    MAX_ADDRESS_LENGTH,
    MAX_NAME_LENGTH,
    REMITO_CODE_PREFIX,
)
from apps.common.models import CodeModel


class NumeradorRemito(models.Model):
    """
    Último número emitido de cada punto de venta. La fila se bloquea
    al emitir, así dos remitos nunca toman el mismo número.
    """

    punto_venta = models.PositiveSmallIntegerField(
        unique=True,
        verbose_name=_("Punto de venta"),
    )

    ultimo_numero = models.PositiveIntegerField(
        default=0,
        verbose_name=_("Último número"),
    )

    class Meta:
        verbose_name = _("Numerador de remitos")
        verbose_name_plural = _("Numeradores de remitos")

    def __str__(self):
        return f"{self.punto_venta:04d}-{self.ultimo_numero:08d}"


class Remito(CodeModel):
    """
    Constancia de lo que se entrega en una sucursal.

    Es independiente de los presupuestos: puede cargarse suelto, o
    armarse a partir de un presupuesto Telecom o de un proyecto, de
    los que solo copia las líneas. Los del «Remito PDF» de Telecom
    llegan ya numerados (ver services/telecom.py).

    El número se asigna al emitir. Desde ahí el remito no se modifica:
    si está mal, se anula (conserva el número) y se hace otro.
    """

    CODE_PREFIX = REMITO_CODE_PREFIX

    # ======================================================
    # RELACIONES
    # ======================================================

    sucursal = models.ForeignKey(
        "cuenta_cliente.Sucursal",
        on_delete=models.PROTECT,
        related_name="remitos",
        verbose_name=_("Sucursal"),
        help_text=_("Dónde se entrega. El destinatario es su cliente."),
    )

    presupuesto_telecom = models.ForeignKey(
        "telecom.PresupuestoTelecom",
        on_delete=models.PROTECT,
        related_name="remitos",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Presupuesto Telecom"),
    )

    proyecto = models.ForeignKey(
        "proyecto.Proyecto",
        on_delete=models.PROTECT,
        related_name="remitos",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Proyecto"),
    )

    # ======================================================
    # DATOS DEL REMITO
    # ======================================================

    fecha = models.DateField(
        default=timezone.localdate,
        verbose_name=_("Fecha"),
    )

    domicilio_entrega = models.CharField(
        max_length=MAX_ADDRESS_LENGTH,
        blank=True,
        verbose_name=_("Domicilio de entrega"),
        help_text=_("Si queda vacío, se usa la dirección de la sucursal."),
    )

    referencia = models.CharField(
        max_length=MAX_NAME_LENGTH,
        blank=True,
        verbose_name=_("Referencia"),
        help_text=_("Trabajo o motivo de la entrega. Se imprime en «Origen»."),
    )

    mostrar_precios = models.BooleanField(
        default=False,
        verbose_name=_("Mostrar precios"),
        help_text=_("Imprime precio unitario, importe y totales."),
    )

    observaciones = models.TextField(
        blank=True,
        verbose_name=_("Observaciones"),
        help_text=_("Se imprimen en el remito."),
    )

    # ======================================================
    # CIRCUITO (ver services/estado.py)
    # ======================================================

    estado = models.CharField(
        max_length=20,
        choices=EstadoRemitoChoices.choices,
        default=EstadoRemitoChoices.BORRADOR,
        db_index=True,
        editable=False,
        verbose_name=_("Estado"),
    )

    punto_venta = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Punto de venta"),
    )

    numero = models.PositiveIntegerField(
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Número"),
    )

    # Textos tal como se emitieron: no cambian aunque después se
    # modifiquen los datos del cliente o de la sucursal.
    origen_emitido = models.TextField(blank=True, editable=False)
    destino_emitido = models.TextField(blank=True, editable=False)

    fecha_emision = models.DateTimeField(
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Emitido el"),
    )

    usuario_emision = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.PROTECT,
        related_name="remitos_emitidos",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Emitido por"),
    )

    fecha_entrega = models.DateTimeField(
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Entregado el"),
    )

    recibido_por = models.CharField(
        max_length=MAX_NAME_LENGTH,
        blank=True,
        editable=False,
        verbose_name=_("Recibido por"),
    )

    usuario_entrega = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.PROTECT,
        related_name="remitos_entregados",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Entrega registrada por"),
    )

    fecha_anulacion = models.DateTimeField(
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Anulado el"),
    )

    usuario_anulacion = models.ForeignKey(
        "usuarios.Usuario",
        on_delete=models.PROTECT,
        related_name="remitos_anulados",
        blank=True,
        null=True,
        editable=False,
        verbose_name=_("Anulado por"),
    )

    motivo_anulacion = models.TextField(
        blank=True,
        editable=False,
        verbose_name=_("Motivo de la anulación"),
    )

    class Meta:
        verbose_name = _("Remito")
        verbose_name_plural = _("Remitos")

        ordering = ("-fecha", "-pk")

        constraints = [
            models.UniqueConstraint(
                fields=("punto_venta", "numero"),
                name="remito_numero_unico",
            ),
        ]

    def __str__(self):
        return self.numero_completo or f"{self.codigo} ({self.get_estado_display()})"

    # ======================================================
    # PROPIEDADES
    # ======================================================

    @property
    def numero_completo(self):
        """ "0002-00000001", o "" si todavía no se emitió. """

        if self.numero is None:
            return ""

        return f"{self.punto_venta or 0:04d}-{self.numero:08d}"

    @property
    def es_borrador(self):
        return self.estado == EstadoRemitoChoices.BORRADOR

    @property
    def documento_origen(self):
        """El presupuesto o proyecto del que salió, o None si es suelto."""

        return self.presupuesto_telecom or self.proyecto

    @property
    def generado_por_telecom(self):
        """
        Salió del «Remito PDF» del presupuesto, que le dio el número:
        su detalle y su PDF son los del presupuesto.
        """

        presupuesto = self.presupuesto_telecom

        return bool(
            presupuesto
            and self.numero is not None
            and (self.punto_venta, self.numero)
            == (presupuesto.remito_punto_venta, presupuesto.remito_numero)
        )

    # ======================================================
    # VALIDACIÓN
    # ======================================================

    def clean(self):
        super().clean()

        if self.pk and not self.es_borrador:
            raise ValidationError(
                _("Un remito ya emitido no se modifica.")
            )

        if self.presupuesto_telecom_id and self.proyecto_id:
            raise ValidationError(
                _("El remito sale de un presupuesto Telecom o de un proyecto, no de ambos.")
            )

        origen = self.documento_origen
        if origen and self.sucursal_id and origen.sucursal_id != self.sucursal_id:
            raise ValidationError(
                {
                    "sucursal": _(
                        "Tiene que ser la sucursal de %(origen)s, de donde sale el remito."
                    )
                    % {"origen": origen.codigo}
                }
            )
