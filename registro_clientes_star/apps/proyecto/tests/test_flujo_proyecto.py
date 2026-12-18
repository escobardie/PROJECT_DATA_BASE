"""
Flujo del proyecto con sus órdenes de trabajo e instalaciones:

- recotizar después de un rechazo;
- cancelar el proyecto (con sus OT que no empezaron);
- pasar a "en ejecución" cuando arranca la primera OT;
- elegir el tipo de OT al generarla;
- cancelar una OT (con su instalación abierta);
- importar dispositivos solo de ítems activos y en
  instalaciones abiertas.
"""

from datetime import date, datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices,
    EstadoProyectoChoices,
    RespuestaClienteProyectoChoices,
    TipoOrdenTrabajoChoices,
)
from apps.dispositivo.models import Dispositivo, Marca, ModeloDispositivo, TipoDispositivo
from apps.instalacion.services.dispositivos import cargar_dispositivos_desde_proyecto
from apps.orden_trabajo.services.estado import (
    cancelar_orden_trabajo,
    iniciar_orden_trabajo,
    programar_orden_trabajo,
)
from apps.orden_trabajo.tests.utils import crear_instalacion
from apps.proyecto.services.estado import (
    cancelar_proyecto,
    planificar_proyecto,
    recotizar_proyecto,
    registrar_aceptacion_proyecto,
    registrar_envio_proyecto,
    registrar_recepcion_proyecto,
    registrar_rechazo_proyecto,
)
from apps.proyecto.services.orden_trabajo import (
    crear_orden_trabajo_desde_proyecto,
    tipo_ot_sugerido,
)


def _fecha_hora(anio, mes, dia, hora=12):
    return timezone.make_aware(datetime(anio, mes, dia, hora, 0))


def _crear_dispositivo():
    modelo = ModeloDispositivo.objects.create(
        marca=Marca.objects.create(nombre=f"Marca {t._n()}"),
        tipo_dispositivo=TipoDispositivo.objects.create(nombre=f"Cámara {t._n()}"),
        nombre="Modelo de prueba",
    )
    return Dispositivo.objects.create(
        modelo=modelo,
        nombre_comercial="Cámara de prueba",
        item_catalogo=t.crear_item(tipo="DISPOSITIVO"),
    )


class FlujoBase(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()

    def _enviado(self, **datos):
        datos.setdefault("fecha_creacion", date(2026, 1, 5))
        proyecto = t.crear_proyecto(**datos)
        t.crear_detalle(proyecto=proyecto)
        registrar_recepcion_proyecto(proyecto=proyecto, usuario=self.usuario, fecha=_fecha_hora(2026, 1, 5))
        planificar_proyecto(proyecto=proyecto, fecha_planificada=date(2026, 2, 2))
        return registrar_envio_proyecto(proyecto=proyecto, usuario=self.usuario, fecha=_fecha_hora(2026, 1, 7))

    def _aprobado(self, **datos):
        return registrar_aceptacion_proyecto(
            proyecto=self._enviado(**datos), usuario=self.usuario, fecha=_fecha_hora(2026, 1, 8)
        )

    def _rechazado(self):
        return registrar_rechazo_proyecto(
            proyecto=self._enviado(), usuario=self.usuario, fecha=_fecha_hora(2026, 1, 8)
        )

    def _ot_en_proceso(self, proyecto, inicio=None):
        orden = crear_orden_trabajo_desde_proyecto(
            proyecto=proyecto, tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO
        )
        programar_orden_trabajo(orden_trabajo=orden, fecha_programada=_fecha_hora(2026, 1, 10))
        return iniciar_orden_trabajo(
            orden_trabajo=orden, usuario=self.usuario, fecha=inicio or _fecha_hora(2026, 1, 12)
        )


class RecotizarTests(FlujoBase):

    def test_vuelve_a_planificado_y_deja_el_rechazo_anotado(self):
        proyecto = recotizar_proyecto(proyecto=self._rechazado(), usuario=self.usuario)

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PLANIFICADO)
        self.assertEqual(proyecto.respuesta_cliente, RespuestaClienteProyectoChoices.PENDIENTE)
        self.assertIsNone(proyecto.fecha_envio_cliente)
        self.assertIsNone(proyecto.fecha_respuesta_cliente)
        self.assertIn("Recotizado", proyecto.observaciones)
        self.assertIn("07/01/2026", proyecto.observaciones)

        # Se puede volver a enviar.
        registrar_envio_proyecto(proyecto=proyecto, usuario=self.usuario, fecha=_fecha_hora(2026, 1, 9))
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PENDIENTE_APROBACION)

    def test_solo_si_fue_rechazado(self):
        with self.assertRaises(ValidationError):
            recotizar_proyecto(proyecto=self._enviado(), usuario=self.usuario)


class CancelarProyectoTests(FlujoBase):

    def test_exige_motivo(self):
        with self.assertRaises(ValidationError) as ctx:
            cancelar_proyecto(proyecto=self._rechazado(), usuario=self.usuario, motivo="  ")
        self.assertIn("motivo_cancelacion", ctx.exception.message_dict)

    def test_cancela_el_rechazado_con_motivo(self):
        proyecto = cancelar_proyecto(
            proyecto=self._rechazado(), usuario=self.usuario, motivo="Eligió otro proveedor"
        )

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.CANCELADO)
        self.assertEqual(proyecto.motivo_cancelacion, "Eligió otro proveedor")
        self.assertEqual(proyecto.usuario_cancelacion, self.usuario)
        self.assertIsNotNone(proyecto.fecha_cancelacion)

    def test_cancela_las_ot_que_no_empezaron(self):
        proyecto = self._aprobado()
        orden = crear_orden_trabajo_desde_proyecto(proyecto=proyecto, tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO)

        cancelar_proyecto(proyecto=proyecto, usuario=self.usuario, motivo="Se suspendió la obra")

        orden.refresh_from_db()
        self.assertEqual(orden.estado, EstadoOrdenTrabajoChoices.CANCELADA)
        self.assertIn(proyecto.codigo, orden.motivo_cancelacion)

    def test_no_cancela_con_ot_en_curso(self):
        proyecto = self._aprobado()
        orden = self._ot_en_proceso(proyecto)

        with self.assertRaises(ValidationError) as ctx:
            cancelar_proyecto(proyecto=proyecto, usuario=self.usuario, motivo="x")

        self.assertIn(orden.codigo, str(ctx.exception))
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.EN_EJECUCION)

    def test_cancelado_no_se_vuelve_a_cancelar(self):
        proyecto = cancelar_proyecto(proyecto=self._rechazado(), usuario=self.usuario, motivo="x")
        with self.assertRaises(ValidationError):
            cancelar_proyecto(proyecto=proyecto, usuario=self.usuario, motivo="y")


class EnEjecucionTests(FlujoBase):

    def test_primera_ot_pone_el_proyecto_en_ejecucion(self):
        proyecto = self._aprobado()
        self._ot_en_proceso(proyecto)

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.EN_EJECUCION)
        self.assertEqual(proyecto.fecha_inicio, date(2026, 1, 12))

    def test_en_ejecucion_se_pueden_generar_mas_ot(self):
        proyecto = self._aprobado()
        self._ot_en_proceso(proyecto)
        proyecto.refresh_from_db()

        segunda = crear_orden_trabajo_desde_proyecto(proyecto=proyecto, tipo=TipoOrdenTrabajoChoices.REPARACION)
        self.assertEqual(segunda.tipo, TipoOrdenTrabajoChoices.REPARACION)

    def test_inicio_el_mismo_dia_de_la_aceptacion(self):
        """La fecha de inicio puede coincidir con la de aceptación."""
        proyecto = self._aprobado()
        orden = crear_orden_trabajo_desde_proyecto(proyecto=proyecto, tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO)
        programar_orden_trabajo(orden_trabajo=orden, fecha_programada=_fecha_hora(2026, 1, 8, 13))
        iniciar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario, fecha=_fecha_hora(2026, 1, 8, 14))

        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.EN_EJECUCION)
        self.assertEqual(proyecto.fecha_inicio, date(2026, 1, 8))

    def test_la_obra_puede_arrancar_antes_de_lo_planificado(self):
        """Planificada para el 2/2, arranca el 12/1."""
        proyecto = self._aprobado()
        self._ot_en_proceso(proyecto, inicio=_fecha_hora(2026, 1, 12))
        proyecto.refresh_from_db()
        self.assertLess(proyecto.fecha_inicio, proyecto.fecha_planificada)


class TipoDeOrdenTests(FlujoBase):

    def test_sin_dispositivos_no_sugiere_instalacion(self):
        proyecto = self._aprobado()
        self.assertIsNone(tipo_ot_sugerido(proyecto))
        orden = crear_orden_trabajo_desde_proyecto(proyecto=proyecto)
        self.assertEqual(orden.tipo, TipoOrdenTrabajoChoices.MANTENIMIENTO)

    def test_con_dispositivos_sugiere_instalacion(self):
        proyecto = self._aprobado()
        t.crear_detalle(proyecto=proyecto, item=_crear_dispositivo().item_catalogo)
        self.assertEqual(tipo_ot_sugerido(proyecto), TipoOrdenTrabajoChoices.INSTALACION)

    def test_respeta_el_tipo_elegido(self):
        orden = crear_orden_trabajo_desde_proyecto(
            proyecto=self._aprobado(), tipo=TipoOrdenTrabajoChoices.VISITA_TECNICA
        )
        self.assertEqual(orden.tipo, TipoOrdenTrabajoChoices.VISITA_TECNICA)

    def test_tipo_no_admitido(self):
        with self.assertRaises(ValidationError) as ctx:
            crear_orden_trabajo_desde_proyecto(
                proyecto=self._aprobado(), tipo=TipoOrdenTrabajoChoices.DESINSTALACION
            )
        self.assertIn("tipo", ctx.exception.message_dict)


class CancelarOrdenTests(FlujoBase):

    def _orden_con_instalacion(self, estado):
        orden = crear_orden_trabajo_desde_proyecto(
            proyecto=self._aprobado(), tipo=TipoOrdenTrabajoChoices.INSTALACION
        )
        instalacion = crear_instalacion(orden, estado=estado)
        return orden, instalacion

    def test_registra_motivo_y_usuario(self):
        orden = crear_orden_trabajo_desde_proyecto(proyecto=self._aprobado(), tipo=TipoOrdenTrabajoChoices.MANTENIMIENTO)
        cancelar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario, motivo="Duplicada")

        orden.refresh_from_db()
        self.assertEqual(orden.estado, EstadoOrdenTrabajoChoices.CANCELADA)
        self.assertEqual(orden.motivo_cancelacion, "Duplicada")
        self.assertEqual(orden.usuario_cancelacion, self.usuario)

    def test_cancela_la_instalacion_abierta(self):
        orden, instalacion = self._orden_con_instalacion(EstadoInstalacionChoices.PENDIENTE)
        cancelar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario, motivo="x")

        instalacion.refresh_from_db()
        self.assertEqual(instalacion.estado, EstadoInstalacionChoices.CANCELADA)

    def test_con_instalacion_cancelada_se_puede_cancelar(self):
        orden, _ = self._orden_con_instalacion(EstadoInstalacionChoices.CANCELADA)
        cancelar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario, motivo="x")
        orden.refresh_from_db()
        self.assertEqual(orden.estado, EstadoOrdenTrabajoChoices.CANCELADA)

    def test_con_instalacion_finalizada_no_se_cancela(self):
        orden, _ = self._orden_con_instalacion(EstadoInstalacionChoices.FINALIZADA)
        with self.assertRaises(ValidationError):
            cancelar_orden_trabajo(orden_trabajo=orden, usuario=self.usuario, motivo="x")


class CargarDispositivosTests(FlujoBase):

    def setUp(self):
        self.proyecto = self._aprobado()
        self.camara = _crear_dispositivo()
        self.activo = t.crear_detalle(proyecto=self.proyecto, item=self.camara.item_catalogo, cantidad="2")
        baja = _crear_dispositivo()
        t.crear_detalle(proyecto=self.proyecto, item=baja.item_catalogo, cantidad="3", is_active=False)
        self.orden = crear_orden_trabajo_desde_proyecto(
            proyecto=self.proyecto, tipo=TipoOrdenTrabajoChoices.INSTALACION
        )

    def test_solo_importa_items_activos(self):
        instalacion = crear_instalacion(self.orden)
        creados = cargar_dispositivos_desde_proyecto(instalacion=instalacion)

        self.assertEqual(len(creados), 2)
        self.assertTrue(all(c.dispositivo == self.camara for c in creados))

    def test_no_importa_en_instalacion_cerrada(self):
        instalacion = crear_instalacion(self.orden, estado=EstadoInstalacionChoices.CANCELADA)
        with self.assertRaises(ValidationError):
            cargar_dispositivos_desde_proyecto(instalacion=instalacion)


class AdminFlujoTests(FlujoBase):
    """Los botones nuevos del admin usan los mismos services."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        t.crear_roles()
        cls.admin = t.crear_usuario(superusuario=True)

    def setUp(self):
        self.client.force_login(self.admin)

    def _post(self, nombre, pk, datos=None):
        from django.urls import reverse

        return self.client.post(reverse(nombre, args=[pk]), datos or {}, HTTP_HOST="localhost")

    def test_ficha_ofrece_recotizar_y_cancelar(self):
        from django.urls import reverse

        proyecto = self._rechazado()
        ficha = self.client.get(
            reverse("admin:proyecto_proyecto_change", args=[proyecto.pk]), HTTP_HOST="localhost"
        )
        self.assertContains(ficha, "Recotizar")
        self.assertContains(ficha, "Cancelar proyecto")

    def test_recotizar_y_cancelar(self):
        proyecto = self._rechazado()
        self._post("admin:proyecto_proyecto_recotizar", proyecto.pk)
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PLANIFICADO)

        self._post("admin:proyecto_proyecto_cancelar", proyecto.pk, {"motivo_cancelacion": ""})
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.PLANIFICADO)

        self._post("admin:proyecto_proyecto_cancelar", proyecto.pk, {"motivo_cancelacion": "Desistió"})
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.estado, EstadoProyectoChoices.CANCELADO)

    def test_generar_ot_con_tipo_y_cancelarla(self):
        proyecto = self._aprobado()
        self._post("admin:proyecto_proyecto_generar_ot", proyecto.pk, {"tipo": "INSPECCION"})
        orden = proyecto.ordenes_trabajo.get()
        self.assertEqual(orden.tipo, TipoOrdenTrabajoChoices.INSPECCION)

        self._post("admin:orden_trabajo_ordentrabajo_cancelar", orden.pk, {"motivo_cancelacion": "Error"})
        orden.refresh_from_db()
        self.assertEqual(orden.estado, EstadoOrdenTrabajoChoices.CANCELADA)
        self.assertEqual(orden.motivo_cancelacion, "Error")
