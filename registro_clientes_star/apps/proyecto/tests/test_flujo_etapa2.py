"""
Una sola regla por operación (etapa 2 del flujo):

- ítems fijos una vez aceptado el presupuesto (salvo superadmin);
- creado_por y alcance del rol creador;
- OT solo de orígenes aprobados; instalación solo desde su OT;
- equipos importados por ítem: cada instalación trae lo que falta;
- la instalación avanza solo con la OT en proceso;
- facturada = hito registrado;
- proyectos aprobados con OT iniciada pasan a en ejecución.
"""

import importlib
from datetime import timedelta

from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices,
    EstadoProyectoChoices,
    TipoOrdenTrabajoChoices,
)
from apps.instalacion.services.dispositivos import (
    avance_dispositivos_proyecto,
    cargar_dispositivos_desde_proyecto,
)
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.tests.utils import crear_instalacion
from apps.portal.alertas import _sin_cobrar, _sin_facturar
from apps.proyecto.models import Proyecto
from apps.proyecto.services.detalle import (
    actualizar_detalle_proyecto,
    crear_detalle_proyecto,
    eliminar_detalle_proyecto,
)
from apps.proyecto.services.orden_trabajo import crear_orden_trabajo_desde_proyecto
from apps.usuarios.permissions import puede_modificar_items_proyecto

from .test_flujo_proyecto import FlujoBase, _crear_dispositivo


class ItemsFijosTests(FlujoBase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        t.crear_roles()
        cls.gerente = t.crear_usuario(rol=t.ROL_GERENCIA)
        cls.superadmin = t.crear_usuario(superusuario=True)

    def test_services_rechazan_cambios_despues_de_aceptado(self):
        proyecto = self._aprobado()
        detalle = proyecto.detalles.get()

        with self.assertRaises(ValidationError):
            crear_detalle_proyecto(proyecto=proyecto, item_catalogo=t.crear_item())
        with self.assertRaises(ValidationError):
            actualizar_detalle_proyecto(detalle=detalle, observaciones="Cambio")
        with self.assertRaises(ValidationError):
            eliminar_detalle_proyecto(detalle=detalle)

    def test_forzar_permite_la_correccion(self):
        proyecto = self._aprobado()
        detalle = actualizar_detalle_proyecto(
            detalle=proyecto.detalles.get(), observaciones="Corregido", forzar=True
        )
        self.assertEqual(detalle.observaciones, "Corregido")

    def test_mientras_espera_respuesta_se_puede_corregir(self):
        proyecto = self._enviado()
        crear_detalle_proyecto(proyecto=proyecto, item_catalogo=t.crear_item())
        self.assertEqual(proyecto.detalles.count(), 2)

    def test_regla_solo_superadmin_despues_de_aceptado(self):
        enviado = self._enviado()
        aprobado = self._aprobado()

        self.assertTrue(puede_modificar_items_proyecto(self.gerente, enviado))
        self.assertFalse(puede_modificar_items_proyecto(self.gerente, aprobado))
        self.assertTrue(puede_modificar_items_proyecto(self.superadmin, aprobado))

    def test_admin_no_ofrece_editar_items_al_gerente(self):
        aprobado = self._aprobado()
        self.client.force_login(self.gerente)
        ficha = self.client.get(
            reverse("admin:proyecto_proyecto_change", args=[aprobado.pk]), HTTP_HOST="localhost"
        )
        inline = next(
            f for f in ficha.context["inline_admin_formsets"]
            if f.formset.model.__name__ == "ProyectoDetalle"
        )
        self.assertFalse(inline.has_change_permission)
        self.assertFalse(inline.has_add_permission)


class OrigenTests(FlujoBase):

    def test_ot_no_se_cuelga_de_un_proyecto_sin_aprobar(self):
        orden = OrdenTrabajo(
            titulo="OT", responsable=self.usuario, proyecto=self._enviado()
        )
        with self.assertRaises(ValidationError) as ctx:
            orden.full_clean()
        self.assertIn("proyecto", ctx.exception.message_dict)

    def test_instalacion_no_tiene_alta_manual_en_el_admin(self):
        t.crear_roles()
        self.client.force_login(t.crear_usuario(superusuario=True))
        respuesta = self.client.get(
            reverse("admin:instalacion_instalacion_add"), HTTP_HOST="localhost"
        )
        self.assertEqual(respuesta.status_code, 403)


class EquiposPorOrdenTests(FlujoBase):

    def setUp(self):
        self.proyecto = self._aprobado()
        self.camara = _crear_dispositivo()
        self.detalle = t.crear_detalle(
            proyecto=self.proyecto, item=self.camara.item_catalogo, cantidad="3"
        )

    def _instalacion(self, **datos):
        orden = crear_orden_trabajo_desde_proyecto(
            proyecto=self.proyecto, tipo=TipoOrdenTrabajoChoices.INSTALACION
        )
        return crear_instalacion(orden, **datos)

    def test_cada_instalacion_importa_lo_que_falta(self):
        primera = self._instalacion()
        cargar_dispositivos_desde_proyecto(instalacion=primera)
        primera.dispositivos.first().delete()  # se instalaron 2 de 3

        segunda = self._instalacion()
        creados = cargar_dispositivos_desde_proyecto(instalacion=segunda)

        self.assertEqual(len(creados), 1)
        self.assertEqual(creados[0].proyecto_detalle, self.detalle)
        avance = avance_dispositivos_proyecto(self.proyecto)
        self.assertEqual(
            (avance[0]["previstos"], avance[0]["cargados"], avance[0]["pendientes"]), (3, 3, 0)
        )

        with self.assertRaises(ValidationError):
            cargar_dispositivos_desde_proyecto(instalacion=self._instalacion())

    def test_instalacion_cancelada_libera_sus_equipos(self):
        primera = self._instalacion()
        cargar_dispositivos_desde_proyecto(instalacion=primera)
        primera.estado = EstadoInstalacionChoices.CANCELADA
        primera.save(update_fields=["estado"])

        creados = cargar_dispositivos_desde_proyecto(instalacion=self._instalacion())
        self.assertEqual(len(creados), 3)

    def test_ficha_del_portal_muestra_el_avance(self):
        cargar_dispositivos_desde_proyecto(instalacion=self._instalacion())
        t.crear_roles()
        self.client.force_login(t.crear_usuario(rol=t.ROL_GERENCIA))

        ficha = self.client.get(
            reverse("portal:proyecto_detalle", args=[self.proyecto.pk]), HTTP_HOST="localhost"
        )

        self.assertContains(ficha, "Equipos a instalar")
        self.assertContains(ficha, "3 de 3 cargados")


class FacturadaTests(FlujoBase):

    def test_fecha_cargada_a_mano_no_cuenta_como_facturada(self):
        orden = t.crear_orden_trabajo(
            estado=EstadoOrdenTrabajoChoices.FINALIZADA,
            fecha_facturacion=timezone.now(),
        )
        todas = OrdenTrabajo.objects.all()

        self.assertIn(orden, _sin_facturar(todas))
        self.assertNotIn(orden, _sin_cobrar(todas))

        OrdenTrabajo.objects.filter(pk=orden.pk).update(usuario_facturacion=self.usuario)
        self.assertNotIn(orden, _sin_facturar(todas))
        self.assertIn(orden, _sin_cobrar(todas))


class MigracionEnEjecucionTests(FlujoBase):

    def test_aprobado_con_ot_iniciada_pasa_a_en_ejecucion(self):
        migracion = importlib.import_module(
            "apps.proyecto.migrations.0015_proyectos_en_ejecucion"
        )
        con_ot = self._aprobado()
        sin_ot = self._aprobado()
        inicio = timezone.now() - timedelta(days=1)
        t.crear_orden_trabajo(
            proyecto=con_ot, estado=EstadoOrdenTrabajoChoices.EN_PROCESO, fecha_inicio=inicio
        )
        Proyecto.objects.filter(pk=con_ot.pk).update(estado=EstadoProyectoChoices.APROBADO)

        migracion.pasar_a_ejecucion(django_apps, None)

        con_ot.refresh_from_db()
        sin_ot.refresh_from_db()
        self.assertEqual(con_ot.estado, EstadoProyectoChoices.EN_EJECUCION)
        self.assertEqual(con_ot.fecha_inicio, timezone.localtime(inicio).date())
        self.assertEqual(sin_ot.estado, EstadoProyectoChoices.APROBADO)

