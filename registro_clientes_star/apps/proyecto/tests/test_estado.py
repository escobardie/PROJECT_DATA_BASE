"""
Tests del ciclo comercial y operativo del proyecto
(apps.proyecto.services.estado).

Flujo: recepción -> planificación -> envío -> aceptación / rechazo
-> finalización.

Se usan fechas fijas en el pasado para que los tests no dependan
de la hora en que se ejecutan.
"""

import unittest
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoOrdenTrabajoChoices,
    EstadoProyectoChoices,
    RespuestaClienteProyectoChoices,
)
from apps.proyecto.models import Proyecto
from apps.proyecto.services.estado import (
    finalizar_proyecto,
    planificar_proyecto,
    registrar_aceptacion_proyecto,
    registrar_envio_proyecto,
    registrar_recepcion_proyecto,
    registrar_rechazo_proyecto,
)


def _fecha_hora(anio, mes, dia, hora=12):
    """Fecha/hora consciente de zona horaria (hora local del proyecto)."""
    return timezone.make_aware(datetime(anio, mes, dia, hora, 0))


FECHA_CREACION = date(2026, 1, 5)
FECHA_RECEPCION = _fecha_hora(2026, 1, 5)
FECHA_PLANIFICADA = date(2026, 1, 6)
FECHA_ENVIO = _fecha_hora(2026, 1, 7)
FECHA_RESPUESTA = _fecha_hora(2026, 1, 8)
FECHA_INICIO = date(2026, 1, 9)


class FlujoProyectoBase(TestCase):
    """Utilidades para llevar un proyecto hasta cada etapa del flujo."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()
        cls.otro_usuario = t.crear_usuario()

    def _nuevo(self, **datos):
        datos.setdefault("fecha_creacion", FECHA_CREACION)
        return t.crear_proyecto(**datos)

    def _recibido(self):
        proyecto = self._nuevo()
        return registrar_recepcion_proyecto(
            proyecto=proyecto, usuario=self.usuario, fecha=FECHA_RECEPCION
        )

    def _planificado(self, fecha_planificada=FECHA_PLANIFICADA):
        return planificar_proyecto(
            proyecto=self._recibido(), fecha_planificada=fecha_planificada
        )

    def _enviado(self):
        return registrar_envio_proyecto(
            proyecto=self._planificado(), usuario=self.usuario, fecha=FECHA_ENVIO
        )

    def _aceptado(self):
        return registrar_aceptacion_proyecto(
            proyecto=self._enviado(), usuario=self.otro_usuario, fecha=FECHA_RESPUESTA
        )


# ======================================================
# RECEPCIÓN
# ======================================================

class RegistrarRecepcionTests(FlujoProyectoBase):
    """registrar_recepcion_proyecto."""

    def test_registra_fecha_y_usuario_sin_cambiar_estado(self):
        """Guarda fecha y usuario de recepción; el proyecto sigue en BORRADOR."""
        proyecto = self._recibido()

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.fecha_recepcion_solicitud, FECHA_RECEPCION)
        self.assertEqual(proyecto.usuario_recepcion_solicitud, self.usuario)
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.BORRADOR)

    def test_sin_fecha_usa_la_hora_actual(self):
        """Sin fecha indicada ni precargada se usa timezone.now()."""
        antes = timezone.now()

        proyecto = registrar_recepcion_proyecto(
            proyecto=self._nuevo(), usuario=self.usuario
        )

        self.assertGreaterEqual(proyecto.fecha_recepcion_solicitud, antes)
        self.assertLessEqual(proyecto.fecha_recepcion_solicitud, timezone.now())

    def test_conserva_fecha_precargada(self):
        """Si la fecha ya estaba cargada (desde el Admin) se conserva."""
        proyecto = self._nuevo(fecha_recepcion_solicitud=FECHA_RECEPCION)

        proyecto = registrar_recepcion_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertEqual(proyecto.fecha_recepcion_solicitud, FECHA_RECEPCION)

    def test_no_permite_registrar_dos_veces(self):
        """Una segunda recepción lanza ValidationError."""
        proyecto = self._recibido()

        with self.assertRaises(ValidationError) as ctx:
            registrar_recepcion_proyecto(proyecto=proyecto, usuario=self.otro_usuario)

        self.assertIn("usuario_recepcion_solicitud", ctx.exception.message_dict)

    def test_solo_en_borrador(self):
        """La recepción solo se registra con el proyecto en BORRADOR."""
        proyecto = self._nuevo(estado=EstadoProyectoChoices.CANCELADO)

        with self.assertRaises(ValidationError) as ctx:
            registrar_recepcion_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_exige_usuario_y_proyecto_guardados(self):
        """Usuario o proyecto nulos/sin guardar lanzan ValueError."""
        proyecto = self._nuevo()

        with self.assertRaises(ValueError):
            registrar_recepcion_proyecto(proyecto=proyecto, usuario=None)

        with self.assertRaises(ValueError):
            registrar_recepcion_proyecto(proyecto=Proyecto(), usuario=self.usuario)


# ======================================================
# PLANIFICACIÓN
# ======================================================

class PlanificarProyectoTests(FlujoProyectoBase):
    """planificar_proyecto."""

    def test_pasa_a_planificado_con_fecha_indicada(self):
        """Cambia el estado a PLANIFICADO y guarda la fecha planificada."""
        proyecto = self._planificado()

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PLANIFICADO)
        self.assertEqual(proyecto.fecha_planificada, FECHA_PLANIFICADA)

    def test_sin_fecha_usa_la_fecha_actual(self):
        """Sin fecha indicada ni precargada se usa timezone.localdate()."""
        proyecto = planificar_proyecto(proyecto=self._recibido())

        self.assertEqual(proyecto.fecha_planificada, timezone.localdate())

    def test_exige_recepcion_previa(self):
        """No se puede planificar sin registrar la recepción."""
        with self.assertRaises(ValidationError) as ctx:
            planificar_proyecto(proyecto=self._nuevo())

        self.assertIn("fecha_recepcion_solicitud", ctx.exception.message_dict)

    def test_no_permite_planificar_dos_veces(self):
        """Un proyecto ya planificado no está en BORRADOR."""
        proyecto = self._planificado()

        with self.assertRaises(ValidationError) as ctx:
            planificar_proyecto(proyecto=proyecto)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_fecha_anterior_a_la_recepcion_es_invalida(self):
        """La validación del modelo impide planificar antes de la recepción."""
        with self.assertRaises(ValidationError) as ctx:
            planificar_proyecto(
                proyecto=self._recibido(),
                fecha_planificada=FECHA_RECEPCION.date() - timedelta(days=1),
            )

        self.assertIn("fecha_planificada", ctx.exception.message_dict)

    def test_recepcion_y_planificacion_de_noche_el_mismo_dia(self):
        """Recibir y planificar a las 23:30 (hora local) debería funcionar."""
        # 02:30 UTC del 10/05 = 23:30 del 09/05 en Buenos Aires.
        ahora = datetime(2026, 5, 10, 2, 30, tzinfo=dt_timezone.utc)
        proyecto = self._nuevo(fecha_creacion=date(2026, 5, 1))

        with mock.patch("django.utils.timezone.now", return_value=ahora):
            registrar_recepcion_proyecto(proyecto=proyecto, usuario=self.usuario)
            proyecto = planificar_proyecto(proyecto=proyecto)

        self.assertEqual(proyecto.fecha_planificada, date(2026, 5, 9))


# ======================================================
# ENVÍO
# ======================================================

class RegistrarEnvioTests(FlujoProyectoBase):
    """registrar_envio_proyecto."""

    def test_pasa_a_pendiente_aprobacion(self):
        """Registra fecha y usuario de envío y deja la respuesta PENDIENTE."""
        proyecto = self._enviado()

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PENDIENTE_APROBACION)
        self.assertEqual(proyecto.fecha_envio_cliente, FECHA_ENVIO)
        self.assertEqual(proyecto.usuario_envio_cliente, self.usuario)
        self.assertEqual(proyecto.respuesta_cliente, RespuestaClienteProyectoChoices.PENDIENTE)

    def test_exige_proyecto_planificado(self):
        """Un proyecto recibido pero no planificado no puede enviarse."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_envio_proyecto(proyecto=self._recibido(), usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_exige_recepcion_previa(self):
        """Sin recepción el envío se rechaza."""
        proyecto = self._nuevo(estado=EstadoProyectoChoices.PLANIFICADO)

        with self.assertRaises(ValidationError) as ctx:
            registrar_envio_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertIn("fecha_envio_cliente", ctx.exception.message_dict)

    def test_no_permite_enviar_dos_veces(self):
        """Un segundo envío lanza ValidationError."""
        proyecto = self._enviado()

        with self.assertRaises(ValidationError) as ctx:
            registrar_envio_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertIn("usuario_envio_cliente", ctx.exception.message_dict)

    def test_envio_antes_de_la_fecha_planificada(self):
        """
        La fecha planificada es el inicio previsto de la obra:
        el presupuesto se puede enviar antes.
        """
        proyecto = registrar_envio_proyecto(
            proyecto=self._planificado(fecha_planificada=date(2026, 3, 2)),
            usuario=self.usuario,
            fecha=_fecha_hora(2026, 1, 5, 18),
        )

        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PENDIENTE_APROBACION)

    def test_envio_anterior_a_la_recepcion_es_invalido(self):
        """El envío sigue sin poder ser anterior a la recepción."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_envio_proyecto(
                proyecto=self._planificado(),
                usuario=self.usuario,
                fecha=_fecha_hora(2026, 1, 4, 18),
            )

        self.assertIn("fecha_envio_cliente", ctx.exception.message_dict)


# ======================================================
# ACEPTACIÓN Y RECHAZO
# ======================================================

class RegistrarRespuestaClienteTests(FlujoProyectoBase):
    """registrar_aceptacion_proyecto y registrar_rechazo_proyecto."""

    def test_aceptacion_aprueba_el_proyecto(self):
        """La aceptación deja el proyecto APROBADO y registra quién y cuándo."""
        proyecto = self._aceptado()

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.APROBADO)
        self.assertEqual(proyecto.respuesta_cliente, RespuestaClienteProyectoChoices.ACEPTADO)
        self.assertEqual(proyecto.fecha_respuesta_cliente, FECHA_RESPUESTA)
        self.assertEqual(proyecto.usuario_respuesta_cliente, self.otro_usuario)

    def test_rechazo_mantiene_pendiente_aprobacion(self):
        """El rechazo registra la respuesta pero no cambia el estado."""
        proyecto = registrar_rechazo_proyecto(
            proyecto=self._enviado(), usuario=self.otro_usuario, fecha=FECHA_RESPUESTA
        )

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PENDIENTE_APROBACION)
        self.assertEqual(proyecto.respuesta_cliente, RespuestaClienteProyectoChoices.RECHAZADO)
        self.assertEqual(proyecto.usuario_respuesta_cliente, self.otro_usuario)
        self.assertEqual(proyecto.fecha_respuesta_cliente, FECHA_RESPUESTA)

    def test_aceptacion_exige_envio_previo(self):
        """No se puede aceptar un proyecto que no fue enviado."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_aceptacion_proyecto(proyecto=self._planificado(), usuario=self.usuario)

        self.assertIn("fecha_respuesta_cliente", ctx.exception.message_dict)

    def test_rechazo_exige_envio_previo(self):
        """No se puede rechazar un proyecto que no fue enviado."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_rechazo_proyecto(proyecto=self._planificado(), usuario=self.usuario)

        self.assertIn("fecha_respuesta_cliente", ctx.exception.message_dict)

    def test_no_permite_aceptar_un_proyecto_ya_aceptado(self):
        """Un proyecto aprobado ya no está pendiente de aprobación."""
        proyecto = self._aceptado()

        with self.assertRaises(ValidationError) as ctx:
            registrar_aceptacion_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_no_permite_aceptar_despues_de_un_rechazo(self):
        """Tras un rechazo la respuesta ya fue registrada."""
        proyecto = registrar_rechazo_proyecto(
            proyecto=self._enviado(), usuario=self.usuario, fecha=FECHA_RESPUESTA
        )

        with self.assertRaises(ValidationError) as ctx:
            registrar_aceptacion_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertIn("respuesta_cliente", ctx.exception.message_dict)

    def test_no_permite_rechazar_dos_veces(self):
        """Un segundo rechazo lanza ValidationError."""
        proyecto = registrar_rechazo_proyecto(
            proyecto=self._enviado(), usuario=self.usuario, fecha=FECHA_RESPUESTA
        )

        with self.assertRaises(ValidationError) as ctx:
            registrar_rechazo_proyecto(proyecto=proyecto, usuario=self.usuario)

        self.assertIn("respuesta_cliente", ctx.exception.message_dict)

    def test_respuesta_anterior_al_envio_es_invalida(self):
        """La fecha de respuesta no puede ser anterior al envío."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_aceptacion_proyecto(
                proyecto=self._enviado(),
                usuario=self.usuario,
                fecha=_fecha_hora(2026, 1, 7, 8),
            )

        self.assertIn("fecha_respuesta_cliente", ctx.exception.message_dict)

    def test_aceptacion_exige_usuario(self):
        """Sin usuario la aceptación lanza ValueError."""
        with self.assertRaises(ValueError):
            registrar_aceptacion_proyecto(proyecto=self._enviado(), usuario=None)


# ======================================================
# FINALIZACIÓN
# ======================================================

class FinalizarProyectoTests(FlujoProyectoBase):
    """finalizar_proyecto."""

    def _aceptado_con_inicio(self):
        proyecto = self._aceptado()
        Proyecto.objects.filter(pk=proyecto.pk).update(fecha_inicio=FECHA_INICIO)
        proyecto.refresh_from_db()
        return proyecto

    def _ot(self, proyecto, estado, fin=None):
        datos = {"proyecto": proyecto, "estado": estado}
        if fin:
            datos["fecha_inicio"] = _fecha_hora(2026, 1, 10)
            datos["fecha_finalizacion"] = fin
        return t.crear_orden_trabajo(**datos)

    def test_finaliza_con_todas_las_ot_cerradas(self):
        """Con OT finalizadas o canceladas el proyecto pasa a FINALIZADO."""
        proyecto = self._aceptado_con_inicio()
        self._ot(proyecto, EstadoOrdenTrabajoChoices.FINALIZADA, fin=_fecha_hora(2026, 1, 12))
        self._ot(proyecto, EstadoOrdenTrabajoChoices.CANCELADA)

        proyecto = finalizar_proyecto(proyecto=proyecto, fecha_finalizacion=date(2026, 1, 15))

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.FINALIZADO)
        self.assertEqual(proyecto.fecha_finalizacion, date(2026, 1, 15))

    def test_exige_proyecto_aprobado_o_en_ejecucion(self):
        """Un proyecto pendiente de aprobación no puede finalizarse."""
        with self.assertRaises(ValidationError) as ctx:
            finalizar_proyecto(proyecto=self._enviado())

        self.assertIn("estado", ctx.exception.message_dict)

    def test_exige_fecha_de_inicio(self):
        """Sin fecha de inicio no se puede finalizar."""
        with self.assertRaises(ValidationError) as ctx:
            finalizar_proyecto(proyecto=self._aceptado())

        self.assertIn("fecha_inicio", ctx.exception.message_dict)

    def test_exige_al_menos_una_ot(self):
        """Sin órdenes de trabajo no se puede finalizar."""
        with self.assertRaises(ValidationError) as ctx:
            finalizar_proyecto(proyecto=self._aceptado_con_inicio())

        self.assertIn("estado", ctx.exception.message_dict)

    def test_rechaza_ot_abiertas(self):
        """Una OT en proceso impide finalizar y se informa su código."""
        proyecto = self._aceptado_con_inicio()
        abierta = self._ot(proyecto, EstadoOrdenTrabajoChoices.EN_PROCESO)

        with self.assertRaises(ValidationError) as ctx:
            finalizar_proyecto(proyecto=proyecto)

        self.assertIn(abierta.codigo, str(ctx.exception.message_dict["estado"]))

    def test_rechaza_ot_finalizada_sin_fecha(self):
        """Una OT FINALIZADA sin fecha de finalización impide cerrar el proyecto."""
        proyecto = self._aceptado_con_inicio()
        self._ot(proyecto, EstadoOrdenTrabajoChoices.FINALIZADA)

        with self.assertRaises(ValidationError) as ctx:
            finalizar_proyecto(proyecto=proyecto)

        self.assertIn("fecha_finalizacion", ctx.exception.message_dict)

    def test_fecha_anterior_a_la_ultima_ot_es_invalida(self):
        """La finalización no puede ser anterior a la última OT finalizada."""
        proyecto = self._aceptado_con_inicio()
        self._ot(proyecto, EstadoOrdenTrabajoChoices.FINALIZADA, fin=_fecha_hora(2026, 1, 20))

        with self.assertRaises(ValidationError) as ctx:
            finalizar_proyecto(proyecto=proyecto, fecha_finalizacion=date(2026, 1, 15))

        self.assertIn("fecha_finalizacion", ctx.exception.message_dict)
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.APROBADO)
