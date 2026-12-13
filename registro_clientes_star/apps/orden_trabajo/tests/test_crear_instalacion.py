"""
Tests de la generación de una instalación desde la OT
(apps.orden_trabajo.services.instalacion).
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices,
    PrioridadInstalacionChoices,
    PrioridadOrdenTrabajoChoices,
    TipoOrdenTrabajoChoices,
)
from apps.orden_trabajo.services import (
    asignar_tecnico_ot,
    crear_instalacion_desde_ot,
    iniciar_orden_trabajo,
    programar_orden_trabajo,
    registrar_recepcion_solicitud,
    registrar_seguimiento_ot,
)

from .utils import crear_ot_servicio, crear_tecnico


class CrearInstalacionDesdeOTTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()
        cls.tecnico = crear_tecnico()
        cls.ayudante = crear_tecnico()

    def _ot_en_proceso(self, tipo=TipoOrdenTrabajoChoices.INSTALACION, **datos):
        orden = crear_ot_servicio(tipo=tipo, **datos)
        registrar_recepcion_solicitud(orden_trabajo=orden, usuario=self.usuario)
        iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)
        return orden

    def _completar_requisitos(self, orden, principal=True, seguimiento=True):
        asignar_tecnico_ot(
            orden_trabajo=orden, tecnico=self.tecnico,
            usuario=self.usuario, es_principal=principal,
        )
        if seguimiento:
            registrar_seguimiento_ot(
                orden_trabajo=orden, usuario=self.usuario, comentario="Avance",
            )

    def _ot_lista(self, **datos):
        orden = self._ot_en_proceso(**datos)
        self._completar_requisitos(orden)
        return orden

    def _mensajes(self, ctx):
        return " ".join(
            str(m) for msgs in ctx.exception.message_dict.values() for m in msgs
        )

    def test_crea_instalacion_pendiente_con_datos_de_la_ot(self):
        """La instalación nace Pendiente y hereda prioridad y observaciones."""
        orden = self._ot_lista(
            prioridad=PrioridadOrdenTrabajoChoices.ALTA, observaciones="Acceso por portón",
        )
        fecha = timezone.localdate()

        instalacion = crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=fecha)

        self.assertEqual(instalacion.orden_trabajo, orden)
        self.assertEqual(instalacion.estado, EstadoInstalacionChoices.PENDIENTE)
        self.assertEqual(instalacion.prioridad, PrioridadInstalacionChoices.ALTA)
        self.assertEqual(instalacion.fecha_programada, fecha)
        self.assertEqual(instalacion.observaciones, "Acceso por portón")

    def test_prioridad_media_se_mapea_a_normal(self):
        """La prioridad Media de la OT equivale a Normal en la instalación."""
        orden = self._ot_lista(prioridad=PrioridadOrdenTrabajoChoices.MEDIA)

        instalacion = crear_instalacion_desde_ot(
            orden_trabajo=orden, fecha_programada=timezone.localdate(),
        )

        self.assertEqual(instalacion.prioridad, PrioridadInstalacionChoices.NORMAL)

    def test_usa_la_fecha_programada_de_la_ot(self):
        """Sin fecha explícita, toma la fecha (local) programada en la OT."""
        orden = crear_ot_servicio(tipo=TipoOrdenTrabajoChoices.INSTALACION)
        registrar_recepcion_solicitud(orden_trabajo=orden, usuario=self.usuario)
        programada = timezone.now() - timedelta(hours=1)
        programar_orden_trabajo(orden_trabajo=orden, fecha_programada=programada)
        iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)
        self._completar_requisitos(orden)

        instalacion = crear_instalacion_desde_ot(orden_trabajo=orden)

        self.assertEqual(
            instalacion.fecha_programada, timezone.localtime(programada).date(),
        )

    def test_no_modifica_el_estado_de_la_ot(self):
        """Generar la instalación no cambia el estado de la OT."""
        orden = self._ot_lista()

        crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        orden.refresh_from_db()
        self.assertEqual(orden.estado, EstadoOrdenTrabajoChoices.EN_PROCESO)

    def test_sin_fecha_programada_falla(self):
        """Sin fecha indicada ni programada en la OT, no se genera."""
        orden = self._ot_lista()

        with self.assertRaises(ValidationError) as ctx:
            crear_instalacion_desde_ot(orden_trabajo=orden)

        self.assertIn("fecha_programada", ctx.exception.message_dict)

    def test_ot_que_no_es_de_instalacion_falla(self):
        """Solo una OT de tipo Instalación genera instalación."""
        orden = self._ot_en_proceso(tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO)
        self._completar_requisitos(orden)

        with self.assertRaises(ValidationError) as ctx:
            crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        self.assertIn("tipo", ctx.exception.message_dict)

    def test_ot_que_no_esta_en_proceso_falla(self):
        """La OT debe estar en proceso."""
        orden = crear_ot_servicio(tipo=TipoOrdenTrabajoChoices.INSTALACION)
        registrar_recepcion_solicitud(orden_trabajo=orden, usuario=self.usuario)
        self._completar_requisitos(orden)

        with self.assertRaises(ValidationError) as ctx:
            crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        self.assertIn("estado", ctx.exception.message_dict)

    def test_sin_tecnicos_ni_seguimientos_informa_ambos_faltantes(self):
        """Los requisitos faltantes se informan todos juntos."""
        orden = self._ot_en_proceso()

        with self.assertRaises(ValidationError) as ctx:
            crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        self.assertEqual(len(ctx.exception.message_dict["orden_trabajo"]), 2)
        mensajes = self._mensajes(ctx)
        self.assertIn("técnico", mensajes)
        self.assertIn("seguimiento", mensajes)

    def test_sin_tecnico_principal_falla(self):
        """Debe existir un técnico principal."""
        orden = self._ot_en_proceso()
        self._completar_requisitos(orden, principal=False)

        with self.assertRaises(ValidationError) as ctx:
            crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        self.assertIn("principal", self._mensajes(ctx))

    def test_no_se_genera_dos_veces(self):
        """Una OT genera una sola instalación."""
        orden = self._ot_lista()
        crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        with self.assertRaises(ValidationError) as ctx:
            crear_instalacion_desde_ot(orden_trabajo=orden, fecha_programada=timezone.localdate())

        self.assertIn("orden_trabajo", ctx.exception.message_dict)

    def test_instalacion_toma_los_tecnicos_de_la_ot(self):
        """El responsable de la instalación es el técnico principal de la OT."""
        orden = self._ot_lista()
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.ayudante, usuario=self.usuario)

        instalacion = crear_instalacion_desde_ot(
            orden_trabajo=orden, fecha_programada=timezone.localdate(),
        )

        self.assertEqual(instalacion.tecnico_responsable, self.tecnico)
        self.assertEqual(
            {a.tecnico for a in instalacion.tecnicos_asignados},
            {self.tecnico, self.ayudante},
        )
