"""
Ficha laboral del bloque superior del inicio: quién es el usuario
en la empresa (estado, antigüedad, documentación) y sus vacaciones.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone

from apps.perfil import vacaciones as vac
from apps.perfil.models import DocumentoPersonal, Perfil
from apps.perfil.licencias import de_licencia_hoy
from apps.perfil.servicios import perfil_de

from .tecnicos import DIAS_AVISO_DOCUMENTOS, MisVacaciones, mis_vacaciones

# Durante cuántos días se anuncia que se abrió un período nuevo.
DIAS_AVISO_PERIODO_NUEVO = 30


@dataclass
class FichaLaboral:
    perfil: Perfil
    hoy: date
    antiguedad: int | None
    vacaciones: MisVacaciones
    documentos_vencidos: int
    documentos_por_vencer: int

    licencia: object = None

    @property
    def estado(self):
        """(clave CSS, texto) del estado laboral de hoy."""
        if self.licencia:
            return "licencia", "De licencia"
        if self.vacaciones.actuales:
            return "vacaciones", "De vacaciones"
        estado = self.perfil.estado
        return estado, self.perfil.get_estado_display()

    @property
    def periodo_nuevo(self):
        """El período vigente, si se abrió hace poco (para anunciarlo)."""
        periodo = self.vacaciones.resumen.periodo
        if (
            periodo
            and periodo.anio == vac.anio_vigente(self.hoy)
            and periodo.created_at >= timezone.now() - timedelta(days=DIAS_AVISO_PERIODO_NUEVO)
        ):
            return periodo
        return None

    @property
    def antiguedad_texto(self):
        if self.antiguedad is None:
            return ""
        if self.antiguedad == 0:
            return "Menos de un año"
        return f"{self.antiguedad} año{'s' if self.antiguedad != 1 else ''}"

    @property
    def documentos_aviso(self):
        partes = []
        if self.documentos_vencidos:
            partes.append(f"{self.documentos_vencidos} vencido{'s' if self.documentos_vencidos != 1 else ''}")
        if self.documentos_por_vencer:
            partes.append(f"{self.documentos_por_vencer} por vencer")
        return " · ".join(partes)


def ficha_laboral(usuario, hoy=None) -> FichaLaboral:
    hoy = hoy or timezone.localdate()
    perfil = perfil_de(usuario)
    documentos = DocumentoPersonal.objects.filter(
        usuario=usuario, is_active=True, vencimiento__isnull=False,
    )

    return FichaLaboral(
        perfil=perfil,
        hoy=hoy,
        antiguedad=vac.antiguedad_anios(perfil.fecha_ingreso, hoy) if perfil.fecha_ingreso else None,
        vacaciones=mis_vacaciones(usuario, hoy),
        licencia=de_licencia_hoy(usuario, hoy),
        documentos_vencidos=documentos.filter(vencimiento__lt=hoy).count(),
        documentos_por_vencer=documentos.filter(
            vencimiento__gte=hoy, vencimiento__lte=hoy + timedelta(days=DIAS_AVISO_DOCUMENTOS),
        ).count(),
    )
