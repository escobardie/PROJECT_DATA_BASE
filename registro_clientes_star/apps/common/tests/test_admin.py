"""
Prueba de humo del admin: con un superusuario, todas las páginas
de listado, alta y edición de los modelos registrados responden
sin errores.
"""

import logging

from django.contrib import admin
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.telecom.models import PresupuestoTelecom, ZonaTelecom


def _url(modelo, vista, *args):
    meta = modelo._meta

    return reverse(
        f"admin:{meta.app_label}_{meta.model_name}_{vista}",
        args=args,
    )


class AdminSmokeTests(TestCase):
    """Todas las páginas del admin cargan para un superusuario."""

    @classmethod
    def setUpTestData(cls):
        from apps.dispositivo.models import (
            Dispositivo,
            Marca,
            ModeloDispositivo,
            TipoDispositivo,
        )
        from apps.instalacion.models import Instalacion

        t.crear_roles()
        cls.superusuario = t.crear_usuario(superusuario=True)

        # Datos para las páginas de edición.
        cls.detalle = t.crear_detalle(cantidad="2")
        cls.proyecto = cls.detalle.proyecto
        cls.ot = t.crear_orden_trabajo(proyecto=cls.proyecto)
        cls.item = t.crear_item()

        Instalacion.objects.create(
            orden_trabajo=t.crear_orden_trabajo(),
            fecha_programada=timezone.localdate(),
        )

        ZonaTelecom.objects.create(provincia="Chaco", ciudad_cabecera="Resistencia")
        cls.presupuesto = PresupuestoTelecom(
            sucursal=t.crear_sucursal(provincia="Chaco"),
            sitio_obra="Sitio",
            tipo_trabajo="INSTALACION",
        )
        cls.presupuesto.full_clean()
        cls.presupuesto.save()

        modelo = ModeloDispositivo.objects.create(
            marca=Marca.objects.create(nombre="Marca de prueba"),
            tipo_dispositivo=TipoDispositivo.objects.create(nombre="Cámara"),
            nombre="Modelo de prueba",
        )
        cls.dispositivo = Dispositivo.objects.create(
            modelo=modelo,
            nombre_comercial="Cámara de prueba",
            item_catalogo=t.crear_item(tipo="DISPOSITIVO"),
        )

    def setUp(self):
        self.client.force_login(self.superusuario)

        self.request = RequestFactory().get("/admin/")
        self.request.user = self.superusuario

    def _registrados(self):
        return sorted(
            admin.site._registry.items(),
            key=lambda par: par[0]._meta.label,
        )

    def test_listados(self):
        """El listado de cada modelo registrado responde 200."""

        for modelo, _model_admin in self._registrados():
            with self.subTest(modelo=modelo._meta.label):
                respuesta = self.client.get(_url(modelo, "changelist"))

                self.assertEqual(respuesta.status_code, 200)

    def test_altas(self):
        """El alta responde 200, o 403 si el admin no permite agregar."""

        # Los 403 esperados no ensucian la salida con su traza.
        registro = logging.getLogger("django.request")
        nivel = registro.level
        registro.setLevel(logging.CRITICAL)
        self.addCleanup(registro.setLevel, nivel)

        for modelo, model_admin in self._registrados():
            with self.subTest(modelo=modelo._meta.label):
                esperado = (
                    200 if model_admin.has_add_permission(self.request) else 403
                )

                respuesta = self.client.get(_url(modelo, "add"))

                self.assertEqual(respuesta.status_code, esperado)

    def test_ediciones(self):
        """La edición del primer registro de cada modelo responde 200."""

        probados = set()

        for modelo, _model_admin in self._registrados():
            objeto = modelo._default_manager.order_by("pk").first()

            if objeto is None:
                continue

            with self.subTest(modelo=modelo._meta.label):
                respuesta = self.client.get(_url(modelo, "change", objeto.pk))

                self.assertEqual(respuesta.status_code, 200)
                probados.add(modelo._meta.label)

        # Los modelos principales tienen datos y fueron probados.
        for etiqueta in (
            "proyecto.Proyecto",
            "orden_trabajo.OrdenTrabajo",
            "telecom.PresupuestoTelecom",
            "catalogo.ItemCatalogo",
            "dispositivo.Dispositivo",
        ):
            self.assertIn(etiqueta, probados)

    def test_proyecto_muestra_planilla_y_resumen(self):
        """La edición de un proyecto muestra la planilla y el resumen."""

        respuesta = self.client.get(
            _url(self.proyecto.__class__, "change", self.proyecto.pk)
        )

        self.assertContains(respuesta, 'id="resumen-planilla"')
        self.assertContains(respuesta, 'id="planilla-ventas"')

    def test_alta_presupuesto_telecom_muestra_resumen(self):
        """El alta de un presupuesto de telecom muestra el resumen en vivo."""

        respuesta = self.client.get(_url(PresupuestoTelecom, "add"))

        self.assertContains(respuesta, 'id="resumen-planilla"')
        self.assertContains(respuesta, 'id="planilla-ventas"')
