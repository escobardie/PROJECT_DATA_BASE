"""
Tests del ciclo de vida de la orden de trabajo
(apps.orden_trabajo.services.estado).
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoAceptacionOTChoices,
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices as Estado,
    TipoOrdenTrabajoChoices,
)
from apps.orden_trabajo.services import (
    cancelar_orden_trabajo,
    finalizar_orden_trabajo,
    iniciar_orden_trabajo,
    pausar_orden_trabajo,
    programar_orden_trabajo,
    reanudar_orden_trabajo,
    registrar_aceptacion_cliente,
    registrar_cobro_ot,
    registrar_envio_cliente,
    registrar_facturacion_ot,
    registrar_recepcion_solicitud,
    registrar_rechazo_cliente,
)

from .utils import crear_instalacion, crear_ot_proyecto, crear_ot_servicio


class BaseEstadoTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()
        cls.otro_usuario = t.crear_usuario()

    # --- atajos para llevar una OT a un estado dado ---

    def _recibida(self, orden):
        return registrar_recepcion_solicitud(orden_trabajo=orden, usuario=self.usuario)

    def _en_proceso(self, orden):
        self._recibida(orden)
        return iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

    def _finalizada(self, orden):
        self._en_proceso(orden)
        return finalizar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

    def _proyecto_enviada(self):
        orden = crear_ot_proyecto()
        self._recibida(orden)
        return registrar_envio_cliente(orden_trabajo=orden, usuario=self.usuario)


class RecepcionYProgramacionTests(BaseEstadoTests):

    def test_recepcion_pasa_a_pendiente_y_registra_usuario(self):
        """La recepción pasa la OT de Borrador a Pendiente con usuario y fecha."""
        orden = self._recibida(crear_ot_servicio())

        orden.refresh_from_db()
        self.assertEqual(orden.estado, Estado.PENDIENTE)
        self.assertEqual(orden.usuario_recepcion_solicitud, self.usuario)
        self.assertIsNotNone(orden.fecha_recepcion_solicitud)

    def test_recepcion_respeta_la_fecha_indicada(self):
        """Si se indica la fecha de recepción, se usa esa."""
        fecha = timezone.now() - timedelta(days=2)

        orden = registrar_recepcion_solicitud(
            orden_trabajo=crear_ot_servicio(), usuario=self.usuario, fecha=fecha,
        )

        self.assertEqual(orden.fecha_recepcion_solicitud, fecha)

    def test_recepcion_no_puede_registrarse_dos_veces(self):
        """Una segunda recepción se rechaza."""
        orden = crear_ot_servicio()
        self._recibida(orden)

        with self.assertRaises(ValidationError) as ctx:
            self._recibida(orden)

        self.assertIn("usuario_recepcion_solicitud", ctx.exception.message_dict)

    def test_recepcion_requiere_usuario(self):
        """Sin usuario la operación no se ejecuta."""
        with self.assertRaises(ValueError):
            registrar_recepcion_solicitud(orden_trabajo=crear_ot_servicio(), usuario=None)

    def test_programar_desde_borrador_guarda_fecha(self):
        """Programar deja la OT en Programada con la fecha indicada."""
        fecha = timezone.now() + timedelta(days=3)

        orden = programar_orden_trabajo(
            orden_trabajo=crear_ot_servicio(), fecha_programada=fecha,
        )

        self.assertEqual(orden.estado, Estado.PROGRAMADA)
        self.assertEqual(orden.fecha_programada, fecha)

    def test_programar_ot_en_proceso_es_transicion_invalida(self):
        """No se puede volver a programar una OT en proceso."""
        orden = crear_ot_servicio()
        self._en_proceso(orden)

        with self.assertRaises(ValidationError) as ctx:
            programar_orden_trabajo(orden_trabajo=orden)

        self.assertIn("estado", ctx.exception.message_dict)


class EnvioYRespuestaClienteTests(BaseEstadoTests):

    def test_envio_no_aplica_a_ot_de_servicio(self):
        """Una OT de servicio no tiene flujo de aprobación comercial."""
        orden = crear_ot_servicio()
        self._recibida(orden)

        with self.assertRaises(ValidationError) as ctx:
            registrar_envio_cliente(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("fecha_envio_cliente", ctx.exception.message_dict)

    def test_envio_requiere_recepcion_previa(self):
        """No se puede enviar al cliente sin haber recibido la solicitud."""
        with self.assertRaises(ValidationError):
            registrar_envio_cliente(orden_trabajo=crear_ot_proyecto(), usuario=self.usuario)

    def test_envio_registra_usuario_y_fecha(self):
        """El envío al cliente registra quién y cuándo."""
        orden = self._proyecto_enviada()

        self.assertEqual(orden.usuario_envio_cliente, self.usuario)
        self.assertIsNotNone(orden.fecha_envio_cliente)
        self.assertTrue(orden.fue_enviada_cliente)

    def test_aceptacion_requiere_envio_previo(self):
        """Sin envío, no puede registrarse la aceptación."""
        orden = crear_ot_proyecto()
        self._recibida(orden)

        with self.assertRaises(ValidationError) as ctx:
            registrar_aceptacion_cliente(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("fecha_aceptacion", ctx.exception.message_dict)

    def test_aceptacion_registra_respuesta(self):
        """La aceptación deja la OT Aceptada con usuario y fecha."""
        orden = registrar_aceptacion_cliente(
            orden_trabajo=self._proyecto_enviada(), usuario=self.otro_usuario,
        )

        self.assertEqual(orden.estado_aceptacion, EstadoAceptacionOTChoices.ACEPTADA)
        self.assertEqual(orden.usuario_aceptacion, self.otro_usuario)
        self.assertIsNotNone(orden.fecha_aceptacion)

    def test_rechazo_impide_una_segunda_respuesta(self):
        """Tras un rechazo, no puede registrarse una aceptación."""
        orden = self._proyecto_enviada()
        registrar_rechazo_cliente(orden_trabajo=orden, usuario=self.usuario)
        orden.refresh_from_db()
        self.assertEqual(orden.estado_aceptacion, EstadoAceptacionOTChoices.RECHAZADA)

        with self.assertRaises(ValidationError):
            registrar_aceptacion_cliente(orden_trabajo=orden, usuario=self.usuario)

    def test_ot_rechazada_no_puede_iniciarse(self):
        """Una OT con propuesta rechazada no puede iniciarse."""
        orden = self._proyecto_enviada()
        registrar_rechazo_cliente(orden_trabajo=orden, usuario=self.usuario)

        with self.assertRaises(ValidationError) as ctx:
            iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("estado_aceptacion", ctx.exception.message_dict)


class EjecucionTests(BaseEstadoTests):

    def test_iniciar_ot_de_proyecto_sin_aceptacion_falla(self):
        """Una OT de proyecto no se inicia hasta que el cliente acepta."""
        orden = crear_ot_proyecto()
        self._recibida(orden)

        with self.assertRaises(ValidationError) as ctx:
            iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("estado_aceptacion", ctx.exception.message_dict)

    def test_iniciar_ot_de_proyecto_aceptada(self):
        """Con la aceptación registrada, la OT de proyecto puede iniciarse."""
        orden = self._proyecto_enviada()
        registrar_aceptacion_cliente(orden_trabajo=orden, usuario=self.usuario)

        orden = iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertEqual(orden.estado, Estado.EN_PROCESO)

    def test_iniciar_registra_usuario_y_fecha(self):
        """El inicio deja la OT en proceso con usuario y fecha."""
        orden = self._en_proceso(crear_ot_servicio())

        self.assertEqual(orden.estado, Estado.EN_PROCESO)
        self.assertEqual(orden.usuario_inicio, self.usuario)
        self.assertIsNotNone(orden.fecha_inicio)

    def test_iniciar_desde_borrador_es_transicion_invalida(self):
        """Borrador no puede pasar directamente a En proceso."""
        with self.assertRaises(ValidationError) as ctx:
            iniciar_orden_trabajo(orden_trabajo=crear_ot_servicio(), usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_pausar_y_reanudar(self):
        """Una OT en proceso se pausa y luego se reanuda."""
        orden = self._en_proceso(crear_ot_servicio())

        orden = pausar_orden_trabajo(orden_trabajo=orden)
        self.assertEqual(orden.estado, Estado.PAUSADA)

        orden = reanudar_orden_trabajo(orden_trabajo=orden)
        self.assertEqual(orden.estado, Estado.EN_PROCESO)

    def test_pausar_ot_pendiente_falla(self):
        """Solo se pausa una OT en proceso."""
        orden = self._recibida(crear_ot_servicio())

        with self.assertRaises(ValidationError):
            pausar_orden_trabajo(orden_trabajo=orden)

    def test_cancelar_ot_pendiente(self):
        """Una OT pendiente puede cancelarse."""
        orden = cancelar_orden_trabajo(orden_trabajo=self._recibida(crear_ot_servicio()))

        self.assertEqual(orden.estado, Estado.CANCELADA)

    def test_ot_finalizada_no_puede_cancelarse(self):
        """Una OT finalizada es un estado final."""
        orden = self._finalizada(crear_ot_servicio())

        with self.assertRaises(ValidationError):
            cancelar_orden_trabajo(orden_trabajo=orden)


class FinalizacionTests(BaseEstadoTests):

    def _ot_instalacion_en_proceso(self):
        orden = crear_ot_servicio(tipo=TipoOrdenTrabajoChoices.INSTALACION)
        return self._en_proceso(orden)

    def test_finalizar_ot_no_instalacion_registra_usuario_y_fecha(self):
        """Una OT que no es de instalación se finaliza sin más requisitos."""
        orden = self._finalizada(crear_ot_servicio())

        self.assertEqual(orden.estado, Estado.FINALIZADA)
        self.assertEqual(orden.usuario_finalizacion, self.usuario)
        self.assertIsNotNone(orden.fecha_finalizacion)

    def test_finalizar_ot_pendiente_es_transicion_invalida(self):
        """No se puede finalizar una OT que no está en proceso."""
        orden = self._recibida(crear_ot_servicio())

        with self.assertRaises(ValidationError) as ctx:
            finalizar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_ot_de_instalacion_sin_instalacion_no_finaliza(self):
        """Una OT de instalación exige haber generado la instalación."""
        orden = self._ot_instalacion_en_proceso()

        with self.assertRaises(ValidationError) as ctx:
            finalizar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_ot_de_instalacion_con_instalacion_no_finalizada_no_finaliza(self):
        """La instalación asociada debe estar finalizada."""
        orden = self._ot_instalacion_en_proceso()
        crear_instalacion(orden, estado=EstadoInstalacionChoices.EN_PROCESO)

        with self.assertRaises(ValidationError) as ctx:
            finalizar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_fecha_finalizacion_ot_no_puede_ser_anterior_a_la_instalacion(self):
        """La OT no puede finalizar antes que su instalación."""
        orden = self._ot_instalacion_en_proceso()
        ahora = timezone.now()
        crear_instalacion(
            orden,
            estado=EstadoInstalacionChoices.FINALIZADA,
            fecha_inicio=ahora,
            fecha_finalizacion=ahora + timedelta(hours=2),
        )

        with self.assertRaises(ValidationError) as ctx:
            finalizar_orden_trabajo(
                orden_trabajo=orden, usuario=self.usuario,
                fecha=ahora + timedelta(hours=1),
            )

        self.assertIn("fecha_finalizacion", ctx.exception.message_dict)

    def test_ot_de_instalacion_finalizada_puede_finalizar(self):
        """Con la instalación finalizada, la OT se finaliza."""
        orden = self._ot_instalacion_en_proceso()
        ahora = timezone.now()
        crear_instalacion(
            orden,
            estado=EstadoInstalacionChoices.FINALIZADA,
            fecha_inicio=ahora - timedelta(hours=2),
            fecha_finalizacion=ahora - timedelta(hours=1),
        )

        orden = finalizar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario)

        self.assertEqual(orden.estado, Estado.FINALIZADA)


class FacturacionYCobroTests(BaseEstadoTests):

    def test_facturar_requiere_ot_finalizada(self):
        """No se factura una OT que no está finalizada."""
        orden = self._en_proceso(crear_ot_servicio())

        with self.assertRaises(ValidationError) as ctx:
            registrar_facturacion_ot(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("fecha_facturacion", ctx.exception.message_dict)

    def test_facturar_registra_usuario_y_fecha(self):
        """La facturación registra quién y cuándo."""
        orden = registrar_facturacion_ot(
            orden_trabajo=self._finalizada(crear_ot_servicio()), usuario=self.otro_usuario,
        )

        self.assertTrue(orden.esta_facturada)
        self.assertEqual(orden.usuario_facturacion, self.otro_usuario)

    def test_cobro_requiere_facturacion(self):
        """No se registra el cobro de una OT sin facturar."""
        orden = self._finalizada(crear_ot_servicio())

        with self.assertRaises(ValidationError) as ctx:
            registrar_cobro_ot(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("fecha_cobro", ctx.exception.message_dict)

    def test_cobro_registra_y_no_se_repite(self):
        """El cobro se registra una sola vez."""
        orden = self._finalizada(crear_ot_servicio())
        registrar_facturacion_ot(orden_trabajo=orden, usuario=self.usuario)

        orden = registrar_cobro_ot(orden_trabajo=orden, usuario=self.usuario)
        self.assertTrue(orden.esta_cobrada)
        self.assertEqual(orden.usuario_cobro, self.usuario)

        with self.assertRaises(ValidationError) as ctx:
            registrar_cobro_ot(orden_trabajo=orden, usuario=self.usuario)

        self.assertIn("usuario_cobro", ctx.exception.message_dict)
