"""
Tests de la generación de órdenes de trabajo desde un proyecto
(apps.proyecto.services.orden_trabajo).
"""

from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoAceptacionOTChoices,
    EstadoOrdenTrabajoChoices,
    EstadoProyectoChoices,
    PrioridadOrdenTrabajoChoices,
    PrioridadProyectoChoices,
    RespuestaClienteProyectoChoices,
)
from apps.proyecto.models import Proyecto
from apps.proyecto.services.estado import (
    planificar_proyecto,
    registrar_aceptacion_proyecto,
    registrar_envio_proyecto,
    registrar_recepcion_proyecto,
)
from apps.proyecto.services.orden_trabajo import crear_orden_trabajo_desde_proyecto


def _fecha_hora(anio, mes, dia, hora=12):
    return timezone.make_aware(datetime(anio, mes, dia, hora, 0))


class CrearOrdenTrabajoDesdeProyectoTests(TestCase):
    """crear_orden_trabajo_desde_proyecto."""

    @classmethod
    def setUpTestData(cls):
        cls.receptor = t.crear_usuario()
        cls.vendedor = t.crear_usuario()
        cls.aprobador = t.crear_usuario()

    def _proyecto(self, aceptar=True, con_detalle=True, **datos):
        """Proyecto recorrido por el flujo real hasta el envío (y aceptación)."""
        datos.setdefault("fecha_creacion", date(2026, 1, 5))
        proyecto = t.crear_proyecto(**datos)
        if con_detalle:
            t.crear_detalle(proyecto=proyecto)

        registrar_recepcion_proyecto(
            proyecto=proyecto, usuario=self.receptor, fecha=_fecha_hora(2026, 1, 5)
        )
        planificar_proyecto(proyecto=proyecto, fecha_planificada=date(2026, 1, 6))
        registrar_envio_proyecto(
            proyecto=proyecto, usuario=self.vendedor, fecha=_fecha_hora(2026, 1, 7)
        )
        if aceptar:
            registrar_aceptacion_proyecto(
                proyecto=proyecto, usuario=self.aprobador, fecha=_fecha_hora(2026, 1, 8)
            )

        proyecto.refresh_from_db()
        return proyecto

    def test_crea_ot_con_datos_del_proyecto(self):
        """La OT hereda proyecto, sucursal, responsable, título y descripción."""
        proyecto = self._proyecto(descripcion="Instalación de CCTV")

        ot = crear_orden_trabajo_desde_proyecto(proyecto=proyecto)

        ot.refresh_from_db()
        self.assertEqual(ot.proyecto, proyecto)
        self.assertEqual(ot.sucursal, proyecto.sucursal)
        self.assertEqual(ot.responsable, proyecto.responsable)
        self.assertEqual(ot.titulo, proyecto.nombre)
        self.assertEqual(ot.descripcion, "Instalación de CCTV")
        self.assertEqual(ot.estado, EstadoOrdenTrabajoChoices.BORRADOR)
        self.assertIsNone(ot.fecha_programada)

    def test_hereda_trazabilidad_comercial(self):
        """Recepción, envío y aceptación del proyecto pasan a la OT."""
        proyecto = self._proyecto()

        ot = crear_orden_trabajo_desde_proyecto(proyecto=proyecto)

        self.assertEqual(ot.fecha_recepcion_solicitud, proyecto.fecha_recepcion_solicitud)
        self.assertEqual(ot.usuario_recepcion_solicitud, self.receptor)
        self.assertEqual(ot.fecha_envio_cliente, proyecto.fecha_envio_cliente)
        self.assertEqual(ot.usuario_envio_cliente, self.vendedor)
        self.assertEqual(ot.estado_aceptacion, EstadoAceptacionOTChoices.ACEPTADA)
        self.assertEqual(ot.fecha_aceptacion, proyecto.fecha_respuesta_cliente)
        self.assertEqual(ot.usuario_aceptacion, self.aprobador)

    def test_mapea_prioridad_normal_a_media(self):
        """La prioridad NORMAL del proyecto se convierte en MEDIA en la OT."""
        ot = crear_orden_trabajo_desde_proyecto(proyecto=self._proyecto())

        self.assertEqual(ot.prioridad, PrioridadOrdenTrabajoChoices.MEDIA)

    def test_mapea_prioridad_urgente(self):
        """La prioridad URGENTE se conserva."""
        proyecto = self._proyecto(prioridad=PrioridadProyectoChoices.URGENTE)

        ot = crear_orden_trabajo_desde_proyecto(proyecto=proyecto)

        self.assertEqual(ot.prioridad, PrioridadOrdenTrabajoChoices.URGENTE)

    def test_exige_proyecto_aprobado(self):
        """Un proyecto pendiente de aprobación no genera OT."""
        proyecto = self._proyecto(aceptar=False)

        with self.assertRaises(ValidationError) as ctx:
            crear_orden_trabajo_desde_proyecto(proyecto=proyecto)

        self.assertIn("estado", ctx.exception.message_dict)
        self.assertFalse(proyecto.ordenes_trabajo.exists())

    def test_exige_detalles_activos(self):
        """Un proyecto aprobado sin detalles activos no genera OT."""
        proyecto = self._proyecto(con_detalle=False)
        t.crear_detalle(proyecto=proyecto, is_active=False)

        with self.assertRaises(ValidationError) as ctx:
            crear_orden_trabajo_desde_proyecto(proyecto=proyecto)

        self.assertIn("proyecto", ctx.exception.message_dict)

    def test_exige_aceptacion_del_cliente(self):
        """Estado APROBADO sin respuesta ACEPTADO del cliente no alcanza."""
        proyecto = self._proyecto(aceptar=False)
        Proyecto.objects.filter(pk=proyecto.pk).update(
            estado=EstadoProyectoChoices.APROBADO,
            respuesta_cliente=RespuestaClienteProyectoChoices.PENDIENTE,
        )

        with self.assertRaises(ValidationError) as ctx:
            crear_orden_trabajo_desde_proyecto(proyecto=proyecto)

        self.assertIn("proyecto", ctx.exception.message_dict)

    def test_proyecto_nulo_o_sin_guardar_lanza_value_error(self):
        """Proyecto None o sin guardar lanza ValueError."""
        with self.assertRaises(ValueError):
            crear_orden_trabajo_desde_proyecto(proyecto=None)

        with self.assertRaises(ValueError):
            crear_orden_trabajo_desde_proyecto(proyecto=Proyecto())
