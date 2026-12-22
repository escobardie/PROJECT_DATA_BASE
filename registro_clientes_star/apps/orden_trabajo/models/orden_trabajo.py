from django.core.exceptions import (
    ObjectDoesNotExist,
    ValidationError,
)
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.common.choices import (
    EstadoAceptacionOTChoices,
    EstadoOrdenTrabajoChoices,
    PrioridadOrdenTrabajoChoices,
    TipoOrdenTrabajoChoices,
)
from apps.common.constants import (
    MAX_TITLE_LENGTH,
    ORDER_CODE_PREFIX,
)
from apps.common.models import CodeModel

from apps.cuenta_cliente.models import Sucursal
from apps.proyecto.models import Proyecto
from apps.servicio.models import ServicioContratado
from apps.telecom.models import PresupuestoTelecom
from apps.usuarios.models import Usuario


class OrdenTrabajo(CodeModel):
    """
    Representa una orden de trabajo operativa.

    Gestiona la planificación, aprobación, ejecución
    y trazabilidad de trabajos técnicos relacionados
    con una sucursal, proyecto, servicio contratado,
    presupuesto Telecom o instalación existente.

    Las OT originadas desde Proyecto o PresupuestoTelecom
    requieren envío y aceptación del cliente antes
    de iniciar los trabajos.

    Las OT relacionadas únicamente con un
    ServicioContratado no requieren aceptación
    comercial obligatoria.

    Una orden de trabajo puede generar una instalación,
    pero no almacena información económica.
    """

    CODE_PREFIX = ORDER_CODE_PREFIX

    # ======================================================
    # RELACIONES
    # ======================================================

    sucursal = models.ForeignKey(
        Sucursal,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo",
        blank=True,
        null=True,
        verbose_name=_("Sucursal"),
        help_text=_(
            "Sucursal de la orden de trabajo. Si se deja "
            "vacía, se toma del proyecto, servicio, "
            "presupuesto o instalación de origen."
        ),
    )

    proyecto = models.ForeignKey(
        Proyecto,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo",
        blank=True,
        null=True,
        verbose_name=_("Proyecto"),
        help_text=_(
            "Proyecto relacionado con la orden de trabajo, "
            "si corresponde."
        ),
    )

    servicio_contratado = models.ForeignKey(
        ServicioContratado,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo",
        blank=True,
        null=True,
        verbose_name=_("Servicio contratado"),
        help_text=_(
            "Servicio contratado relacionado con la orden "
            "de trabajo, si corresponde."
        ),
    )

    presupuesto_telecom = models.ForeignKey(
        PresupuestoTelecom,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo",
        blank=True,
        null=True,
        verbose_name=_("Presupuesto Telecom"),
        help_text=_(
            "Presupuesto Telecom relacionado con la orden "
            "de trabajo, si corresponde."
        ),
    )

    instalacion_relacionada = models.ForeignKey(
        "instalacion.Instalacion",
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_relacionadas",
        blank=True,
        null=True,
        verbose_name=_("Instalación relacionada"),
        help_text=_(
            "Instalación existente sobre la cual "
            "se realizará el trabajo."
        ),
    )

    # ======================================================
    # INFORMACIÓN GENERAL
    # ======================================================

    titulo = models.CharField(
        max_length=MAX_TITLE_LENGTH,
        verbose_name=_("Título"),
        help_text=_(
            "Título descriptivo de la orden de trabajo."
        ),
    )

    descripcion = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Descripción"),
        help_text=_(
            "Descripción detallada del trabajo "
            "que debe realizarse."
        ),
    )

    # ======================================================
    # CLASIFICACIÓN
    # ======================================================

    tipo = models.CharField(
        max_length=30,
        choices=TipoOrdenTrabajoChoices.choices,
        default=TipoOrdenTrabajoChoices.INSTALACION,
        db_index=True,
        verbose_name=_("Tipo"),
    )

    estado = models.CharField(
        max_length=30,
        choices=EstadoOrdenTrabajoChoices.choices,
        default=EstadoOrdenTrabajoChoices.BORRADOR,
        db_index=True,
        verbose_name=_("Estado"),
    )

    prioridad = models.CharField(
        max_length=20,
        choices=PrioridadOrdenTrabajoChoices.choices,
        default=PrioridadOrdenTrabajoChoices.MEDIA,
        db_index=True,
        verbose_name=_("Prioridad"),
    )

    # ======================================================
    # RECEPCIÓN DE LA SOLICITUD
    # ======================================================

    fecha_recepcion_solicitud = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_(
            "Fecha de recepción de la solicitud"
        ),
        help_text=_(
            "Fecha y hora en que la empresa recibió "
            "la solicitud del cliente."
        ),
    )

    usuario_recepcion_solicitud = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_recibidas",
        blank=True,
        null=True,
        verbose_name=_("Recepcionado por"),
        help_text=_(
            "Usuario que registró la recepción "
            "de la solicitud."
        ),
    )

    # ======================================================
    # PLANIFICACIÓN Y EJECUCIÓN
    # ======================================================

    responsable = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_responsable",
        verbose_name=_("Responsable"),
        help_text=_(
            "Usuario responsable de coordinar "
            "la orden de trabajo."
        ),
    )

    fecha_programada = models.DateTimeField(
        blank=True,
        null=True,
        db_index=True,
        verbose_name=_("Fecha programada"),
        help_text=_(
            "Fecha y hora programadas para ejecutar "
            "la orden."
        ),
    )

    fecha_inicio = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de inicio"),
        help_text=_(
            "Fecha y hora en que comenzó "
            "la ejecución de la orden."
        ),
    )

    usuario_inicio = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_iniciadas",
        blank=True,
        null=True,
        verbose_name=_("Iniciado por"),
        help_text=_(
            "Usuario que registró el inicio "
            "de la orden."
        ),
    )

    fecha_finalizacion = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de finalización"),
        help_text=_(
            "Fecha y hora en que finalizó "
            "la ejecución de la orden."
        ),
    )

    usuario_finalizacion = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_finalizadas",
        blank=True,
        null=True,
        verbose_name=_("Finalizado por"),
        help_text=_(
            "Usuario que registró la finalización "
            "de la orden."
        ),
    )

    # ======================================================
    # ENVÍO AL CLIENTE
    # ======================================================

    fecha_envio_cliente = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de envío al cliente"),
        help_text=_(
            "Fecha y hora en que se envió al cliente "
            "la propuesta asociada a la orden."
        ),
    )

    usuario_envio_cliente = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_enviadas",
        blank=True,
        null=True,
        verbose_name=_("Enviado por"),
        help_text=_(
            "Usuario que registró el envío "
            "al cliente."
        ),
    )

    # ======================================================
    # RESPUESTA DEL CLIENTE
    # ======================================================

    estado_aceptacion = models.CharField(
        max_length=20,
        choices=EstadoAceptacionOTChoices.choices,
        default=EstadoAceptacionOTChoices.PENDIENTE,
        db_index=True,
        verbose_name=_("Respuesta del cliente"),
        help_text=_(
            "Indica si el cliente todavía no respondió, "
            "aceptó o rechazó la propuesta."
        ),
    )

    fecha_aceptacion = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de respuesta del cliente"),
        help_text=_(
            "Fecha y hora en que el cliente respondió "
            "la propuesta."
        ),
    )

    usuario_aceptacion = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_aceptadas",
        blank=True,
        null=True,
        verbose_name=_("Respuesta registrada por"),
        help_text=_(
            "Usuario que registró la respuesta "
            "del cliente."
        ),
    )

    # ======================================================
    # FACTURACIÓN
    # ======================================================

    fecha_facturacion = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de facturación"),
        help_text=_(
            "Fecha y hora en que se facturó la orden."
        ),
    )

    usuario_facturacion = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_facturadas",
        blank=True,
        null=True,
        verbose_name=_("Facturado por"),
        help_text=_(
            "Usuario que registró la facturación "
            "de la orden."
        ),
    )

    # ======================================================
    # COBRO
    # ======================================================

    fecha_cobro = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de cobro"),
        help_text=_(
            "Fecha y hora en que se registró "
            "el cobro de la orden."
        ),
    )

    usuario_cobro = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_cobradas",
        blank=True,
        null=True,
        verbose_name=_("Cobrado por"),
        help_text=_(
            "Usuario que registró el cobro "
            "de la orden."
        ),
    )

    # ======================================================
    # CANCELACIÓN
    # ======================================================

    fecha_cancelacion = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name=_("Fecha de cancelación"),
    )

    usuario_cancelacion = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="ordenes_trabajo_canceladas",
        blank=True,
        null=True,
        verbose_name=_("Cancelado por"),
    )

    motivo_cancelacion = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Motivo de cancelación"),
        help_text=_("Por qué se canceló la orden."),
    )

    # ======================================================
    # OBSERVACIONES
    # ======================================================

    observaciones = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Observaciones"),
        help_text=_(
            "Observaciones generales sobre "
            "la orden de trabajo."
        ),
    )

    # ======================================================
    # CONFIGURACIÓN
    # ======================================================

    class Meta:
        verbose_name = _("Orden de trabajo")
        verbose_name_plural = _("Órdenes de trabajo")

        ordering = (
            "-created_at",
        )

        indexes = [
            models.Index(
                fields=[
                    "proyecto",
                    "estado",
                ],
                name="idx_ot_proy_estado",
            ),
            models.Index(
                fields=[
                    "servicio_contratado",
                    "estado",
                ],
                name="idx_ot_serv_estado",
            ),
            models.Index(
                fields=[
                    "responsable",
                    "fecha_programada",
                ],
                name="idx_ot_resp_fecha",
            ),
        ]

    # ======================================================
    # VALIDACIONES
    # ======================================================

    def clean(self):
        """
        Valida el origen y la coherencia temporal
        de la orden de trabajo.
        """

        super().clean()

        errores = {}

        # ==================================================
        # ORIGEN
        # ==================================================

        # Una OT nueva no puede colgarse de un proyecto que el
        # cliente todavía no aceptó (o que ya se cerró), ni de un
        # presupuesto Telecom que no esté aprobado: sería un
        # segundo circuito de aprobación.
        if self._state.adding:
            from apps.common.choices import (
                EstadoPresupuestoTelecomChoices,
                EstadoProyectoChoices,
            )

            if self.proyecto_id and self.proyecto.estado not in (
                EstadoProyectoChoices.APROBADO,
                EstadoProyectoChoices.EN_EJECUCION,
            ):
                errores["proyecto"] = _(
                    "Solo se generan órdenes de proyectos aprobados "
                    "o en ejecución."
                )

            if (
                self.presupuesto_telecom_id
                and self.presupuesto_telecom.estado
                != EstadoPresupuestoTelecomChoices.APROBADO
            ):
                errores["presupuesto_telecom"] = _(
                    "Solo se generan órdenes de presupuestos Telecom "
                    "aprobados."
                )

        tiene_origen = any(
            (
                self.proyecto_id,
                self.servicio_contratado_id,
                self.presupuesto_telecom_id,
                # Service o reparación sobre una instalación
                # ya hecha: no necesita origen comercial.
                self.instalacion_relacionada_id,
            )
        )

        if not tiene_origen:
            mensaje = _(
                "La orden de trabajo debe estar relacionada "
                "con un proyecto, un servicio contratado, "
                "un presupuesto Telecom o una instalación existente."
            )

            errores["proyecto"] = mensaje
            errores["servicio_contratado"] = mensaje
            errores["presupuesto_telecom"] = mensaje
            errores["instalacion_relacionada"] = mensaje

        # ==================================================
        # TIPO DE FLUJO COMERCIAL
        # ==================================================

        requiere_aceptacion_cliente = bool(
            self.proyecto_id
            or self.presupuesto_telecom_id
        )

        # ==================================================
        # ENVÍO AL CLIENTE
        # ==================================================

        if (
            self.fecha_envio_cliente
            and self.fecha_recepcion_solicitud
            and self.fecha_envio_cliente
            < self.fecha_recepcion_solicitud
        ):
            errores["fecha_envio_cliente"] = _(
                "La fecha de envío al cliente no puede ser "
                "anterior a la recepción de la solicitud."
            )

        # ==================================================
        # RESPUESTA DEL CLIENTE
        # ==================================================

        if requiere_aceptacion_cliente:
            if (
                self.estado_aceptacion
                != EstadoAceptacionOTChoices.PENDIENTE
                and not self.fecha_envio_cliente
            ):
                errores["estado_aceptacion"] = _(
                    "Debe registrar el envío al cliente "
                    "antes de registrar su respuesta."
                )

            if (
                self.fecha_aceptacion
                and not self.fecha_envio_cliente
            ):
                errores["fecha_aceptacion"] = _(
                    "Debe registrar el envío al cliente "
                    "antes de registrar la respuesta."
                )

            if (
                self.fecha_envio_cliente
                and self.fecha_aceptacion
                and self.fecha_aceptacion
                < self.fecha_envio_cliente
            ):
                errores["fecha_aceptacion"] = _(
                    "La fecha de respuesta del cliente "
                    "no puede ser anterior a la fecha "
                    "de envío."
                )

            if (
                self.estado_aceptacion
                != EstadoAceptacionOTChoices.PENDIENTE
                and not self.fecha_aceptacion
            ):
                errores["fecha_aceptacion"] = _(
                    "Debe indicar la fecha en que "
                    "el cliente respondió la propuesta."
                )

            if (
                self.estado_aceptacion
                == EstadoAceptacionOTChoices.PENDIENTE
                and self.fecha_aceptacion
            ):
                errores["estado_aceptacion"] = _(
                    "Debe indicar si el cliente aceptó "
                    "o rechazó la propuesta."
                )

        # ==================================================
        # INICIO
        # ==================================================

        if (
            self.fecha_inicio
            and self.fecha_recepcion_solicitud
            and self.fecha_inicio
            < self.fecha_recepcion_solicitud
        ):
            errores["fecha_inicio"] = _(
                "La fecha de inicio no puede ser anterior "
                "a la recepción de la solicitud."
            )

        if (
            self.fecha_inicio
            and self.fecha_programada
            and self.fecha_inicio
            < self.fecha_programada
        ):
            errores["fecha_inicio"] = _(
                "La fecha de inicio no puede ser anterior "
                "a la fecha programada."
            )

        if (
            self.fecha_inicio
            and requiere_aceptacion_cliente
            and self.estado_aceptacion
            != EstadoAceptacionOTChoices.ACEPTADA
        ):
            errores["fecha_inicio"] = _(
                "No puede iniciar la orden de trabajo "
                "hasta que el cliente haya aceptado "
                "la propuesta."
            )

        if (
            self.fecha_inicio
            and requiere_aceptacion_cliente
            and self.fecha_aceptacion
            and self.fecha_inicio
            < self.fecha_aceptacion
        ):
            errores["fecha_inicio"] = _(
                "La fecha de inicio no puede ser anterior "
                "a la aceptación del cliente."
            )

        # ==================================================
        # FINALIZACIÓN
        # ==================================================

        if (
            self.fecha_finalizacion
            and not self.fecha_inicio
        ):
            errores["fecha_finalizacion"] = _(
                "Debe registrar la fecha de inicio antes "
                "de indicar la fecha de finalización."
            )

        if (
            self.fecha_inicio
            and self.fecha_finalizacion
            and self.fecha_finalizacion
            < self.fecha_inicio
        ):
            errores["fecha_finalizacion"] = _(
                "La fecha de finalización no puede ser anterior "
                "a la fecha de inicio."
            )

        # ==================================================
        # FINALIZACIÓN DE INSTALACIÓN → FINALIZACIÓN OT
        # ==================================================

        if (
            self.pk
            and self.tipo
            == TipoOrdenTrabajoChoices.INSTALACION
            and self.fecha_finalizacion
        ):
            try:
                instalacion = self.instalacion

            except ObjectDoesNotExist:
                instalacion = None

            if (
                instalacion
                and instalacion.fecha_finalizacion
                and self.fecha_finalizacion
                < instalacion.fecha_finalizacion
            ):
                errores["fecha_finalizacion"] = _(
                    "La fecha de finalización de la orden "
                    "no puede ser anterior a la fecha de "
                    "finalización de la instalación."
                )

        # ==================================================
        # FACTURACIÓN
        # ==================================================

        if (
            self.fecha_facturacion
            and not self.fecha_finalizacion
        ):
            errores["fecha_facturacion"] = _(
                "Debe finalizar la orden antes "
                "de registrar su facturación."
            )

        if (
            self.fecha_finalizacion
            and self.fecha_facturacion
            and self.fecha_facturacion
            < self.fecha_finalizacion
        ):
            errores["fecha_facturacion"] = _(
                "La fecha de facturación no puede ser anterior "
                "a la finalización de la orden."
            )

        # ==================================================
        # COBRO
        # ==================================================

        if (
            self.fecha_cobro
            and not self.fecha_facturacion
        ):
            errores["fecha_cobro"] = _(
                "Debe registrar la facturación antes "
                "de registrar el cobro."
            )

        if (
            self.fecha_facturacion
            and self.fecha_cobro
            and self.fecha_cobro
            < self.fecha_facturacion
        ):
            errores["fecha_cobro"] = _(
                "La fecha de cobro no puede ser anterior "
                "a la fecha de facturación."
            )

        # ==================================================
        # SUCURSAL COHERENTE CON EL ORIGEN
        # ==================================================

        self._completar_sucursal_desde_origen()

        for campo, sucursal_id in self._sucursales_de_origen():
            if (
                sucursal_id
                and self.sucursal_id
                and sucursal_id != self.sucursal_id
            ):
                errores[campo] = _(
                    "Pertenece a otra sucursal. La sucursal "
                    "de la orden de trabajo debe coincidir "
                    "con la de su origen."
                )

        if not self.sucursal_id and not errores:
            errores["sucursal"] = _(
                "No se pudo determinar la sucursal. "
                "Selecciónela o asigne un origen que "
                "tenga sucursal."
            )

        if errores:
            raise ValidationError(
                errores
            )

    # ======================================================
    # SUCURSAL
    # ======================================================

    def _sucursales_de_origen(self):
        """
        Devuelve (campo, sucursal_id) de cada origen
        cargado en la OT que tenga sucursal.
        """

        resultado = []

        if self.proyecto_id:
            resultado.append(
                ("proyecto", self.proyecto.sucursal_id)
            )

        if self.servicio_contratado_id:
            resultado.append(
                (
                    "servicio_contratado",
                    self.servicio_contratado.sucursal_id,
                )
            )

        if self.presupuesto_telecom_id:
            resultado.append(
                (
                    "presupuesto_telecom",
                    self.presupuesto_telecom.sucursal_id,
                )
            )

        if self.instalacion_relacionada_id:
            resultado.append(
                (
                    "instalacion_relacionada",
                    self.instalacion_relacionada
                    .orden_trabajo.sucursal_id,
                )
            )

        return resultado

    def _completar_sucursal_desde_origen(self):
        """
        Si la OT no tiene sucursal, la toma
        del primer origen que tenga una.
        """

        if self.sucursal_id:
            return

        for _campo, sucursal_id in self._sucursales_de_origen():
            if sucursal_id:
                self.sucursal_id = sucursal_id
                return

    def save(self, *args, **kwargs):
        self._completar_sucursal_desde_origen()
        super().save(*args, **kwargs)

    # ======================================================
    # REPRESENTACIÓN
    # ======================================================

    def __str__(self):
        return (
            f"{self.codigo} - "
            f"{self.titulo}"
        )

    # ======================================================
    # PROPIEDADES DE INSTALACIÓN
    # ======================================================

    @property
    def tiene_instalacion(self):
        """
        Indica si la orden generó una instalación.
        """

        try:
            self.instalacion

        except ObjectDoesNotExist:
            return False

        return True

    @property
    def tiene_instalacion_relacionada(self):
        """
        Indica si la OT se ejecuta sobre
        una instalación existente.
        """

        return (
            self.instalacion_relacionada_id
            is not None
        )

    # ======================================================
    # PROPIEDADES DE ESTADO
    # ======================================================

    @property
    def esta_finalizada(self):
        return (
            self.estado
            == EstadoOrdenTrabajoChoices.FINALIZADA
        )

    @property
    def esta_facturada(self):
        return (
            self.fecha_facturacion is not None
        )

    @property
    def esta_cobrada(self):
        return (
            self.fecha_cobro is not None
        )

    @property
    def fue_enviada_cliente(self):
        return (
            self.fecha_envio_cliente is not None
        )

    @property
    def fue_aceptada(self):
        """
        Indica si el cliente aceptó la propuesta.
        """

        return (
            self.estado_aceptacion
            == EstadoAceptacionOTChoices.ACEPTADA
        )

    @property
    def fue_rechazada(self):
        """
        Indica si el cliente rechazó la propuesta.
        """

        return (
            self.estado_aceptacion
            == EstadoAceptacionOTChoices.RECHAZADA
        )

    @property
    def respuesta_cliente_pendiente(self):
        """
        Indica si todavía no existe respuesta
        del cliente.
        """

        return (
            self.estado_aceptacion
            == EstadoAceptacionOTChoices.PENDIENTE
        )

    # ======================================================
    # PROPIEDADES DE ORIGEN
    # ======================================================

    @property
    def tiene_proyecto(self):
        return (
            self.proyecto_id is not None
        )

    @property
    def tiene_servicio_contratado(self):
        return (
            self.servicio_contratado_id is not None
        )

    @property
    def tiene_presupuesto_telecom(self):
        return (
            self.presupuesto_telecom_id is not None
        )

    @property
    def requiere_aceptacion_cliente(self):
        """
        Indica si la OT requiere aprobación comercial
        del cliente antes de iniciar.

        Proyecto y PresupuestoTelecom requieren
        aceptación.

        ServicioContratado por sí solo no la requiere.
        """

        return bool(
            self.proyecto_id
            or self.presupuesto_telecom_id
        )

    @property
    def origen_principal(self):
        """
        Devuelve el origen principal de la OT.
        """

        if self.proyecto_id:
            return self.proyecto

        if self.servicio_contratado_id:
            return self.servicio_contratado

        if self.presupuesto_telecom_id:
            return self.presupuesto_telecom

        return None