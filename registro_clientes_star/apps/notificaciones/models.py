from django.conf import settings
from django.db import models
from django.db.models import Q


class Notificacion(models.Model):
    """
    Aviso para un usuario: se ve en la campana del portal y, si está
    activado, también le llega por mail.
    """

    class Tipo(models.TextChoices):
        OT_ASIGNADA = "ot_asignada", "OT asignada"
        OT_PROGRAMADA = "ot_programada", "OT programada"
        OT_ATRASADA = "ot_atrasada", "OT atrasada"
        OT_NO_DISPONIBLE = "ot_no_disponible", "OT con técnico no disponible"
        VACACIONES_PEDIDO = "vacaciones_pedido", "Pedido de vacaciones"
        VACACIONES_RESPUESTA = "vacaciones_respuesta", "Respuesta de vacaciones"
        VACACIONES_PERIODO = "vacaciones_periodo", "Período de vacaciones"
        DOCUMENTO_VENCE = "documento_vence", "Documento por vencer"
        LICENCIA_PEDIDO = "licencia_pedido", "Pedido de licencia"
        LICENCIA_RESPUESTA = "licencia_respuesta", "Respuesta de licencia"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notificaciones",
        verbose_name="Usuario",
    )
    tipo = models.CharField("Tipo", max_length=30, choices=Tipo.choices)
    titulo = models.CharField("Título", max_length=200)
    texto = models.TextField("Detalle", blank=True)
    url = models.CharField("Enlace", max_length=300, blank=True)
    # Evita repetir el mismo aviso (por ejemplo, los diarios).
    clave = models.CharField("Clave", max_length=120, blank=True)
    leida_en = models.DateTimeField("Leída", null=True, blank=True)
    enviada_por_mail = models.BooleanField("Enviada por mail", default=False)
    created_at = models.DateTimeField("Fecha", auto_now_add=True)

    class Meta:
        verbose_name = "Notificación"
        verbose_name_plural = "Notificaciones"
        ordering = ("-created_at", "-pk")
        indexes = [models.Index(fields=["usuario", "leida_en"])]
        constraints = [
            models.UniqueConstraint(
                fields=["usuario", "clave"],
                condition=~Q(clave=""),
                name="notificacion_unica_por_clave",
            ),
        ]

    def __str__(self):
        return f"{self.usuario} · {self.titulo}"

    @property
    def leida(self):
        return self.leida_en is not None
