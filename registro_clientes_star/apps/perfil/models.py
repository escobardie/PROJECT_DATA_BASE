"""
Perfil de cada usuario y datos de personal.

- Perfil: foto y firma (las carga el usuario) y datos laborales
  (los carga quien gestiona al personal).
- DocumentoPersonal: archivos de la documentación del empleado.
- PeriodoVacaciones / SolicitudVacaciones: control de vacaciones.
- RegistroIngreso: cada inicio de sesión, para la actividad.

Los datos personales básicos (nombre, apellido, teléfono, cargo,
correo) viven en el propio Usuario.
"""

import uuid
from pathlib import Path

from django.conf import settings
from django.core.validators import FileExtensionValidator, RegexValidator
from django.db import models
from django.db.models import Sum

from apps.common.constants import MAX_ADDRESS_LENGTH, MAX_CITY_LENGTH, MAX_PROVINCE_LENGTH
from apps.common.models import BaseModel


def _ruta(instancia, nombre, tipo):
    extension = Path(nombre).suffix.lower() or ".png"
    # Un nombre nuevo en cada carga evita que el navegador muestre
    # la imagen anterior guardada en caché.
    return f"perfiles/{instancia.usuario_id}/{tipo}-{uuid.uuid4().hex[:8]}{extension}"


def ruta_foto(instancia, nombre):
    return _ruta(instancia, nombre, "foto")


def ruta_firma(instancia, nombre):
    return _ruta(instancia, nombre, "firma")


def ruta_documento(instancia, nombre):
    extension = Path(nombre).suffix.lower()
    return f"perfiles/{instancia.usuario_id}/documentos/{uuid.uuid4().hex}{extension}"


def validar_cuil(valor):
    """CUIL/CUIT con dígito verificador (acepta con o sin guiones)."""

    from django.core.exceptions import ValidationError

    numeros = valor.replace("-", "")
    if len(numeros) != 11 or not numeros.isdigit():
        raise ValidationError("El CUIL debe tener 11 números (por ejemplo 20-12345678-3).")

    pesos = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    resto = sum(int(n) * p for n, p in zip(numeros[:10], pesos)) % 11
    verificador = {0: 0, 1: 9}.get(resto, 11 - resto)

    if verificador != int(numeros[10]):
        raise ValidationError("El CUIL no es válido: revisá el dígito verificador.")


class Perfil(BaseModel):
    class Estado(models.TextChoices):
        ACTIVO = "activo", "Activo"
        LICENCIA = "licencia", "De licencia"
        SUSPENDIDO = "suspendido", "Suspendido"
        BAJA = "baja", "Baja"

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="perfil",
        verbose_name="Usuario",
    )

    # ------------------------------------------------------
    # Lo carga el usuario
    # ------------------------------------------------------

    foto = models.ImageField(
        upload_to=ruta_foto,
        blank=True,
        verbose_name="Foto",
    )

    firma_imagen = models.ImageField(
        upload_to=ruta_firma,
        blank=True,
        verbose_name="Imagen de la firma",
        help_text="Firma escaneada o fotografiada, preferentemente con fondo blanco o transparente.",
    )

    firma_texto = models.TextField(
        blank=True,
        default="",
        verbose_name="Datos debajo de la firma",
        help_text="Un dato por renglón. Si queda vacío se usan nombre, cargo, teléfono y correo.",
    )

    # ------------------------------------------------------
    # Datos laborales: los carga quien gestiona al personal
    # ------------------------------------------------------

    domicilio = models.CharField(
        max_length=MAX_ADDRESS_LENGTH, blank=True, default="", verbose_name="Domicilio",
    )
    localidad = models.CharField(
        max_length=MAX_CITY_LENGTH, blank=True, default="", verbose_name="Localidad",
    )
    provincia = models.CharField(
        max_length=MAX_PROVINCE_LENGTH, blank=True, default="", verbose_name="Provincia",
    )

    dni = models.CharField(
        max_length=10,
        blank=True,
        default="",
        validators=[RegexValidator(r"^\d{7,8}$", "El DNI debe tener 7 u 8 números, sin puntos.")],
        verbose_name="DNI",
    )
    cuil = models.CharField(
        max_length=13,
        blank=True,
        default="",
        validators=[validar_cuil],
        verbose_name="CUIL",
    )
    fecha_nacimiento = models.DateField(null=True, blank=True, verbose_name="Fecha de nacimiento")

    fecha_ingreso = models.DateField(
        null=True,
        blank=True,
        verbose_name="Fecha de alta en la empresa",
        help_text="Se usa para calcular la antigüedad y los días de vacaciones.",
    )
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.ACTIVO,
        verbose_name="Estado",
    )
    fecha_baja = models.DateField(null=True, blank=True, verbose_name="Fecha de baja")

    class Meta:
        verbose_name = "Perfil"
        verbose_name_plural = "Perfiles"

    def __str__(self):
        return f"Perfil de {self.usuario}"

    def save(self, *args, **kwargs):
        if self.cuil:
            numeros = self.cuil.replace("-", "")
            if len(numeros) == 11:
                self.cuil = f"{numeros[:2]}-{numeros[2:10]}-{numeros[10]}"
        super().save(*args, **kwargs)

    @property
    def domicilio_completo(self):
        return ", ".join(v for v in (self.domicilio, self.localidad, self.provincia) if v)


class DocumentoPersonal(BaseModel):
    """Un archivo de la documentación del empleado. ``is_active`` False = retirado."""

    class Tipo(models.TextChoices):
        DNI = "dni", "DNI"
        CUIL = "cuil", "Constancia de CUIL"
        ALTA_TEMPRANA = "alta_temprana", "Alta temprana"
        CONTRATO = "contrato", "Contrato"
        CERTIFICADO_MEDICO = "certificado_medico", "Certificado médico"
        TITULO = "titulo", "Título o certificado de estudios"
        CAPACITACION = "capacitacion", "Capacitación"
        OTRO = "otro", "Otro"

    EXTENSIONES = ("pdf", "jpg", "jpeg", "png", "webp")

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="documentos_personales",
        verbose_name="Empleado",
    )
    tipo = models.CharField(max_length=30, choices=Tipo.choices, verbose_name="Tipo")
    descripcion = models.CharField(max_length=200, blank=True, default="", verbose_name="Descripción")
    archivo = models.FileField(
        upload_to=ruta_documento,
        validators=[FileExtensionValidator(EXTENSIONES)],
        verbose_name="Archivo",
    )
    nombre_original = models.CharField(max_length=255, blank=True, default="", verbose_name="Nombre del archivo")
    vencimiento = models.DateField(null=True, blank=True, verbose_name="Vencimiento")
    cargado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="documentos_personales_cargados",
        verbose_name="Cargado por",
    )
    retirado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="documentos_personales_retirados",
        verbose_name="Retirado por",
    )

    class Meta:
        verbose_name = "Documento del personal"
        verbose_name_plural = "Documentos del personal"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.get_tipo_display()} – {self.usuario}"


class PeriodoVacaciones(BaseModel):
    """
    Vacaciones que corresponden a un año. El período ``anio`` se
    asigna desde el 1 de octubre de ese año; la antigüedad se toma
    al 31 de diciembre (art. 150 LCT).
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="periodos_vacaciones",
        verbose_name="Empleado",
    )
    anio = models.PositiveSmallIntegerField(verbose_name="Año")
    fecha_inicio = models.DateField(verbose_name="Asignado el")
    antiguedad_anios = models.PositiveSmallIntegerField(default=0, verbose_name="Antigüedad (años)")
    dias_corresponden = models.PositiveSmallIntegerField(verbose_name="Días que corresponden")
    dias_no_gozados = models.PositiveSmallIntegerField(
        default=0,
        verbose_name="Días no gozados de períodos anteriores",
        help_text="Se calcula: lo que quedó disponible del período anterior.",
    )
    dias_corresponden_manual = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Días que corresponden (manual)",
        help_text="Si se completa, reemplaza el cálculo por antigüedad.",
    )
    dias_no_gozados_manual = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name="Días no gozados (manual)",
        help_text="Si se completa, reemplaza lo arrastrado del período anterior.",
    )
    dias_ajuste = models.SmallIntegerField(
        default=0,
        verbose_name="Ajuste manual (días)",
        help_text="Suma (o resta, con signo menos) días al período.",
    )
    cerrado = models.BooleanField(
        default=False,
        verbose_name="Cerrado",
        help_text="Todos menos el último período quedan cerrados.",
    )
    observaciones = models.TextField(blank=True, default="", verbose_name="Observaciones")
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="periodos_vacaciones_creados",
        verbose_name="Abierto por",
    )

    class Meta:
        verbose_name = "Período de vacaciones"
        verbose_name_plural = "Períodos de vacaciones"
        ordering = ("-anio",)
        constraints = [
            models.UniqueConstraint(fields=("usuario", "anio"), name="perfil_periodo_vacaciones_unico"),
        ]

    def __str__(self):
        return f"Vacaciones {self.anio} – {self.usuario}"

    def _suma(self, estado, excluir=None):
        consulta = self.solicitudes.filter(estado=estado)
        if excluir is not None:
            consulta = consulta.exclude(pk=excluir.pk)
        return consulta.aggregate(total=Sum("dias"))["total"] or 0

    @property
    def tiene_valores_manuales(self):
        return self.dias_corresponden_manual is not None or self.dias_no_gozados_manual is not None

    @property
    def dias_totales(self):
        return self.dias_corresponden + self.dias_no_gozados + self.dias_ajuste

    def dias_tomados(self, excluir=None):
        return self._suma(SolicitudVacaciones.Estado.APROBADA, excluir)

    def dias_pedidos(self, excluir=None):
        return self._suma(SolicitudVacaciones.Estado.PENDIENTE, excluir)

    def dias_restantes(self, excluir=None):
        return self.dias_totales - self.dias_tomados(excluir)

    def dias_disponibles(self, excluir=None):
        """Lo que todavía se puede pedir (descuenta lo pedido sin respuesta)."""
        return self.dias_restantes(excluir) - self.dias_pedidos(excluir)


class SolicitudVacaciones(BaseModel):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        APROBADA = "aprobada", "Asignada"
        RECHAZADA = "rechazada", "Rechazada"
        CANCELADA = "cancelada", "Cancelada"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="solicitudes_vacaciones",
        verbose_name="Empleado",
    )
    periodo = models.ForeignKey(
        PeriodoVacaciones,
        on_delete=models.PROTECT,
        related_name="solicitudes",
        verbose_name="Período",
    )
    fecha_desde = models.DateField(verbose_name="Desde")
    fecha_hasta = models.DateField(verbose_name="Hasta")
    dias = models.PositiveSmallIntegerField(verbose_name="Días corridos")
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE, verbose_name="Estado",
    )
    comentario = models.TextField(blank=True, default="", verbose_name="Comentario")
    respuesta = models.TextField(blank=True, default="", verbose_name="Respuesta")
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="solicitudes_vacaciones_cargadas",
        verbose_name="Cargada por",
    )
    respondida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="solicitudes_vacaciones_respondidas",
        verbose_name="Respondida por",
    )
    fecha_respuesta = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de respuesta")

    class Meta:
        verbose_name = "Solicitud de vacaciones"
        verbose_name_plural = "Solicitudes de vacaciones"
        ordering = ("-fecha_desde",)

    def __str__(self):
        return f"{self.usuario}: {self.fecha_desde:%d/%m/%Y} al {self.fecha_hasta:%d/%m/%Y}"


class RegistroIngreso(models.Model):
    """Cada inicio de sesión (portal o admin)."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="ingresos",
        verbose_name="Usuario",
    )
    fecha = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    ip = models.GenericIPAddressField(null=True, blank=True, verbose_name="IP")
    navegador = models.CharField(max_length=255, blank=True, default="", verbose_name="Navegador")

    class Meta:
        verbose_name = "Ingreso"
        verbose_name_plural = "Ingresos"
        ordering = ("-fecha",)
        indexes = [models.Index(fields=("usuario", "-fecha"))]

    def __str__(self):
        return f"{self.usuario} – {self.fecha:%d/%m/%Y %H:%M}"


def ruta_certificado(instancia, nombre):
    extension = Path(nombre).suffix.lower()
    return f"perfiles/{instancia.usuario_id}/licencias/{uuid.uuid4().hex}{extension}"


class Licencia(BaseModel):
    """
    Licencia del empleado (enfermedad, examen, matrimonio, etc.).
    Igual que las vacaciones: el empleado la pide y gerencia la
    aprueba o la rechaza; gerencia también la puede cargar aprobada.
    Mientras está aprobada, el empleado no está disponible.
    """

    class Tipo(models.TextChoices):
        ENFERMEDAD = "enfermedad", "Enfermedad inculpable"
        ACCIDENTE = "accidente", "Accidente o enfermedad laboral (ART)"
        EXAMEN = "examen", "Examen de estudios"
        MATRIMONIO = "matrimonio", "Matrimonio"
        NACIMIENTO = "nacimiento", "Nacimiento de hijo"
        FALLECIMIENTO = "fallecimiento", "Fallecimiento de cónyuge, hijo o padres"
        FALLECIMIENTO_HERMANO = "fallecimiento_hermano", "Fallecimiento de hermano"
        MATERNIDAD = "maternidad", "Maternidad"
        OTRA = "otra", "Otra (según convenio o sin goce)"

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        APROBADA = "aprobada", "Aprobada"
        RECHAZADA = "rechazada", "Rechazada"
        CANCELADA = "cancelada", "Cancelada"

    EXTENSIONES = DocumentoPersonal.EXTENSIONES

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="licencias",
        verbose_name="Empleado",
    )
    tipo = models.CharField(max_length=30, choices=Tipo.choices, verbose_name="Tipo")
    fecha_desde = models.DateField(verbose_name="Desde")
    fecha_hasta = models.DateField(verbose_name="Hasta")
    dias = models.PositiveSmallIntegerField(default=0, verbose_name="Días corridos")
    estado = models.CharField(
        max_length=20, choices=Estado.choices, default=Estado.PENDIENTE, verbose_name="Estado",
    )
    motivo = models.CharField(max_length=300, blank=True, default="", verbose_name="Detalle")
    certificado = models.FileField(
        upload_to=ruta_certificado,
        validators=[FileExtensionValidator(EXTENSIONES)],
        blank=True,
        verbose_name="Certificado",
    )
    certificado_nombre = models.CharField(max_length=255, blank=True, default="", verbose_name="Nombre del certificado")
    respuesta = models.CharField(max_length=300, blank=True, default="", verbose_name="Respuesta")
    solicitada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="licencias_cargadas",
        verbose_name="Cargada por",
    )
    respondida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="licencias_respondidas",
        verbose_name="Respondida por",
    )
    fecha_respuesta = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de respuesta")

    class Meta:
        verbose_name = "Licencia"
        verbose_name_plural = "Licencias"
        ordering = ("-fecha_desde", "-pk")
        indexes = [models.Index(fields=("usuario", "estado", "fecha_desde"))]

    def __str__(self):
        return f"{self.usuario} – {self.get_tipo_display()} {self.fecha_desde:%d/%m/%Y}"

    @property
    def requiere_certificado(self):
        from .licencias import REGLAS

        return REGLAS[self.tipo].certificado

    @property
    def falta_certificado(self):
        return self.requiere_certificado and not self.certificado
