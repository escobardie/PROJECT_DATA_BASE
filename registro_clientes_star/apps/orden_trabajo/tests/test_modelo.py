"""
Tests del modelo OrdenTrabajo: sucursal tomada del origen
y coherencia entre la sucursal de la OT y la de su origen.
"""

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.common import testing as t
from apps.orden_trabajo.models import OrdenTrabajo

from .utils import (
    crear_instalacion,
    crear_ot_servicio,
    crear_servicio_contratado,
)


class SucursalDesdeOrigenTests(TestCase):
    """
    La sucursal de la OT se completa desde su origen
    cuando se deja vacía.
    """

    @classmethod
    def setUpTestData(cls):
        cls.responsable = t.crear_usuario()
        cls.sucursal = t.crear_sucursal()

    def test_save_toma_la_sucursal_del_proyecto(self):
        """Al guardar sin sucursal, se usa la del proyecto."""
        proyecto = t.crear_proyecto(sucursal=self.sucursal)

        orden = OrdenTrabajo.objects.create(
            titulo="OT", responsable=self.responsable, proyecto=proyecto,
        )

        self.assertEqual(orden.sucursal_id, self.sucursal.pk)

    def test_clean_toma_la_sucursal_del_servicio_contratado(self):
        """clean() completa la sucursal desde el servicio contratado."""
        servicio = crear_servicio_contratado(sucursal=self.sucursal)
        orden = OrdenTrabajo(
            titulo="OT", responsable=self.responsable, servicio_contratado=servicio,
        )

        orden.full_clean()

        self.assertEqual(orden.sucursal_id, self.sucursal.pk)

    def test_save_toma_la_sucursal_de_la_instalacion_relacionada(self):
        """Una OT sobre una instalación existente hereda la sucursal de su OT."""
        orden_original = crear_ot_servicio(
            servicio_contratado=crear_servicio_contratado(sucursal=self.sucursal),
        )
        instalacion = crear_instalacion(orden_original)

        orden = OrdenTrabajo.objects.create(
            titulo="OT sobre instalación",
            responsable=self.responsable,
            instalacion_relacionada=instalacion,
        )

        self.assertEqual(orden.sucursal_id, self.sucursal.pk)

    def test_sucursal_explicita_no_se_pisa(self):
        """Si la sucursal ya está cargada y coincide, no se modifica."""
        proyecto = t.crear_proyecto(sucursal=self.sucursal, estado="APROBADO")
        orden = OrdenTrabajo(
            titulo="OT", responsable=self.responsable,
            proyecto=proyecto, sucursal=self.sucursal,
        )

        orden.full_clean()

        self.assertEqual(orden.sucursal_id, self.sucursal.pk)


class SucursalIncoherenteTests(TestCase):
    """
    Una sucursal distinta a la del origen se informa
    sobre el campo de ese origen.
    """

    @classmethod
    def setUpTestData(cls):
        cls.responsable = t.crear_usuario()
        cls.sucursal_ot = t.crear_sucursal()
        cls.otra_sucursal = t.crear_sucursal()

    def _errores(self, orden):
        with self.assertRaises(ValidationError) as ctx:
            orden.full_clean()
        return ctx.exception.message_dict

    def test_proyecto_de_otra_sucursal_da_error_en_proyecto(self):
        """El error de sucursal se informa en el campo proyecto."""
        orden = OrdenTrabajo(
            titulo="OT", responsable=self.responsable,
            sucursal=self.sucursal_ot,
            proyecto=t.crear_proyecto(sucursal=self.otra_sucursal),
        )

        self.assertIn("proyecto", self._errores(orden))

    def test_servicio_de_otra_sucursal_da_error_en_servicio(self):
        """El error de sucursal se informa en servicio_contratado."""
        orden = OrdenTrabajo(
            titulo="OT", responsable=self.responsable,
            sucursal=self.sucursal_ot,
            servicio_contratado=crear_servicio_contratado(sucursal=self.otra_sucursal),
        )

        errores = self._errores(orden)

        self.assertIn("servicio_contratado", errores)
        self.assertNotIn("proyecto", errores)

    def test_instalacion_relacionada_de_otra_sucursal_da_error(self):
        """La instalación relacionada debe pertenecer a la misma sucursal."""
        instalacion = crear_instalacion(
            crear_ot_servicio(
                servicio_contratado=crear_servicio_contratado(
                    sucursal=self.otra_sucursal,
                ),
            )
        )
        orden = OrdenTrabajo(
            titulo="OT", responsable=self.responsable,
            servicio_contratado=crear_servicio_contratado(sucursal=self.sucursal_ot),
            instalacion_relacionada=instalacion,
        )

        self.assertIn("instalacion_relacionada", self._errores(orden))

    def test_sin_sucursal_ni_origen_no_valida(self):
        """Sin sucursal ni origen, la OT no pasa la validación."""
        orden = OrdenTrabajo(titulo="OT", responsable=self.responsable)

        errores = self._errores(orden)

        self.assertIn("proyecto", errores)
        self.assertIsNone(orden.sucursal_id)


class PropiedadesOrigenTests(TestCase):
    """
    El tipo de origen define si se requiere aceptación del cliente.
    """

    def test_ot_de_proyecto_requiere_aceptacion(self):
        """Proyecto requiere aceptación comercial."""
        orden = t.crear_orden_trabajo(proyecto=t.crear_proyecto())

        self.assertTrue(orden.requiere_aceptacion_cliente)

    def test_ot_de_servicio_no_requiere_aceptacion(self):
        """Un servicio contratado por sí solo no requiere aceptación."""
        orden = crear_ot_servicio()

        self.assertFalse(orden.requiere_aceptacion_cliente)


class OtSobreInstalacionExistenteTests(TestCase):
    """
    Una OT de service o reparación sobre una instalación ya hecha
    no necesita proyecto, servicio ni presupuesto de origen.
    """

    @classmethod
    def setUpTestData(cls):
        cls.sucursal = t.crear_sucursal()
        orden_original = crear_ot_servicio(
            servicio_contratado=crear_servicio_contratado(sucursal=cls.sucursal),
        )
        cls.instalacion = crear_instalacion(orden_original)

    def _orden(self):
        return OrdenTrabajo(
            titulo="Service de cámaras",
            responsable=t.crear_usuario(),
            instalacion_relacionada=self.instalacion,
        )

    def test_la_instalacion_es_origen_valido(self):
        """Valida sin otro origen y toma la sucursal de la instalación."""
        orden = self._orden()

        orden.full_clean()

        self.assertEqual(orden.sucursal_id, self.sucursal.pk)

    def test_no_requiere_aceptacion_del_cliente(self):
        """Como un servicio, no pasa por envío y aceptación del cliente."""
        orden = self._orden()
        orden.save()

        self.assertFalse(orden.requiere_aceptacion_cliente)
