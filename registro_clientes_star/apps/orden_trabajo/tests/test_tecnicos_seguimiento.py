"""
Tests de técnicos asignados y seguimientos de la OT
(apps.orden_trabajo.services.tecnico / seguimiento).
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import EstadoOrdenTrabajoChoices
from apps.orden_trabajo.models import OrdenTrabajoTecnico
from apps.orden_trabajo.services import (
    asignar_tecnico_ot,
    cancelar_orden_trabajo,
    desasignar_tecnico_ot,
    establecer_tecnico_principal_ot,
    registrar_seguimiento_ot,
)

from .utils import crear_instalacion, crear_ot_servicio, crear_tecnico


class AsignacionTecnicosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()
        cls.tecnico_a = crear_tecnico()
        cls.tecnico_b = crear_tecnico()

    def setUp(self):
        self.orden = crear_ot_servicio()

    def _asignar(self, tecnico, **datos):
        return asignar_tecnico_ot(
            orden_trabajo=self.orden, tecnico=tecnico, usuario=self.usuario, **datos,
        )

    def test_asignar_registra_usuario_y_fecha(self):
        """La asignación queda activa con quién la registró y cuándo."""
        asignacion = self._asignar(self.tecnico_a, observaciones="  turno mañana  ")

        self.assertTrue(asignacion.is_active)
        self.assertEqual(asignacion.usuario_asignacion, self.usuario)
        self.assertIsNotNone(asignacion.fecha_asignacion)
        self.assertEqual(asignacion.observaciones, "turno mañana")

    def test_usuario_sin_rol_tecnico_es_rechazado(self):
        """Solo se asignan usuarios con rol de técnico."""
        with self.assertRaises(ValidationError) as ctx:
            self._asignar(t.crear_usuario())

        self.assertIn("tecnico", ctx.exception.message_dict)

    def test_tecnico_inactivo_es_rechazado(self):
        """Un usuario inactivo no puede asignarse."""
        with self.assertRaises(ValidationError):
            self._asignar(crear_tecnico(is_active=False))

    def test_tecnico_duplicado_es_rechazado(self):
        """El mismo técnico no se asigna dos veces a la misma OT."""
        self._asignar(self.tecnico_a)

        with self.assertRaises(ValidationError) as ctx:
            self._asignar(self.tecnico_a)

        self.assertIn("tecnico", ctx.exception.message_dict)

    def test_no_se_asigna_un_segundo_principal(self):
        """Si ya hay un principal activo, asignar otro como principal falla."""
        self._asignar(self.tecnico_a, es_principal=True)

        with self.assertRaises(ValidationError) as ctx:
            self._asignar(self.tecnico_b, es_principal=True)

        self.assertIn("es_principal", ctx.exception.message_dict)

    def test_establecer_principal_deja_un_solo_principal(self):
        """Cambiar el principal quita la marca al anterior."""
        primera = self._asignar(self.tecnico_a, es_principal=True)
        segunda = self._asignar(self.tecnico_b)

        establecer_tecnico_principal_ot(asignacion=segunda, usuario=self.usuario)

        primera.refresh_from_db()
        segunda.refresh_from_db()
        self.assertFalse(primera.es_principal)
        self.assertTrue(segunda.es_principal)
        self.assertEqual(
            self.orden.tecnicos.filter(es_principal=True, is_active=True).count(), 1,
        )

    def test_desasignar_conserva_registro_inactivo(self):
        """Desasignar marca la asignación inactiva y registra quién y cuándo."""
        asignacion = self._asignar(self.tecnico_a, es_principal=True)

        desasignar_tecnico_ot(asignacion=asignacion, usuario=self.usuario)

        asignacion.refresh_from_db()
        self.assertFalse(asignacion.is_active)
        self.assertFalse(asignacion.es_principal)
        self.assertEqual(asignacion.usuario_desasignacion, self.usuario)
        self.assertIsNotNone(asignacion.fecha_desasignacion)

    def test_desasignar_dos_veces_falla(self):
        """No se puede desasignar un técnico ya desasignado."""
        asignacion = self._asignar(self.tecnico_a)
        desasignar_tecnico_ot(asignacion=asignacion, usuario=self.usuario)

        with self.assertRaises(ValidationError):
            desasignar_tecnico_ot(asignacion=asignacion, usuario=self.usuario)

    def test_principal_desasignado_no_puede_establecerse(self):
        """Una asignación inactiva no puede pasar a principal."""
        asignacion = self._asignar(self.tecnico_a)
        desasignar_tecnico_ot(asignacion=asignacion, usuario=self.usuario)

        with self.assertRaises(ValidationError):
            establecer_tecnico_principal_ot(asignacion=asignacion, usuario=self.usuario)

    def test_reasignar_reactiva_el_registro_historico(self):
        """Volver a asignar a un técnico desasignado reutiliza su registro."""
        asignacion = self._asignar(self.tecnico_a)
        desasignar_tecnico_ot(asignacion=asignacion, usuario=self.usuario)

        reactivada = self._asignar(self.tecnico_a)

        self.assertEqual(reactivada.pk, asignacion.pk)
        self.assertTrue(reactivada.is_active)
        self.assertIsNone(reactivada.fecha_desasignacion)
        self.assertIsNone(reactivada.usuario_desasignacion)
        self.assertEqual(
            OrdenTrabajoTecnico.objects.filter(orden_trabajo=self.orden).count(), 1,
        )

    def test_ot_cancelada_no_modifica_tecnicos(self):
        """En una OT cancelada no se asignan técnicos."""
        cancelar_orden_trabajo(orden_trabajo=self.orden)

        with self.assertRaises(ValidationError) as ctx:
            self._asignar(self.tecnico_a)

        self.assertIn("orden_trabajo", ctx.exception.message_dict)

    def test_ot_con_instalacion_congela_el_equipo(self):
        """Generada la instalación, el equipo técnico de la OT no cambia."""
        asignacion = self._asignar(self.tecnico_a)
        crear_instalacion(self.orden)

        with self.assertRaises(ValidationError):
            self._asignar(self.tecnico_b)

        with self.assertRaises(ValidationError):
            desasignar_tecnico_ot(asignacion=asignacion, usuario=self.usuario)


class SeguimientoTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()

    def setUp(self):
        self.orden = crear_ot_servicio()

    def test_registrar_seguimiento(self):
        """El seguimiento guarda usuario, fecha y comentario sin espacios."""
        fecha = timezone.now() - timedelta(hours=1)

        seguimiento = registrar_seguimiento_ot(
            orden_trabajo=self.orden, usuario=self.usuario,
            comentario="  Se relevó el lugar  ", fecha=fecha,
        )

        self.assertEqual(seguimiento.comentario, "Se relevó el lugar")
        self.assertEqual(seguimiento.usuario, self.usuario)
        self.assertEqual(seguimiento.fecha_seguimiento, fecha)
        self.assertEqual(self.orden.seguimientos.count(), 1)

    def test_seguimiento_sin_comentario_falla(self):
        """Un comentario vacío no se acepta."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_seguimiento_ot(
                orden_trabajo=self.orden, usuario=self.usuario, comentario="   ",
            )

        self.assertIn("comentario", ctx.exception.message_dict)

    def test_seguimiento_en_ot_cancelada_falla(self):
        """No se agregan seguimientos a una OT cerrada."""
        self.orden.estado = EstadoOrdenTrabajoChoices.CANCELADA
        self.orden.save(update_fields=["estado"])

        with self.assertRaises(ValidationError) as ctx:
            registrar_seguimiento_ot(
                orden_trabajo=self.orden, usuario=self.usuario, comentario="Novedad",
            )

        self.assertIn("orden_trabajo", ctx.exception.message_dict)
