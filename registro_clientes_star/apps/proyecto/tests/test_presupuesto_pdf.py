"""
Tests del presupuesto en PDF del Proyecto.
"""

from django.test import TestCase
from django.urls import reverse

from apps.common import testing as t
from apps.orden_trabajo.models import OrdenTrabajoTecnico
from apps.proyecto.services.presupuesto_pdf import armar_documento_proyecto


class DocumentoProyectoTests(TestCase):
    """Qué datos lleva el presupuesto del proyecto."""

    @classmethod
    def setUpTestData(cls):
        cls.proyecto = t.crear_proyecto(moneda="ARS")
        cls.item = t.crear_item(precio_venta="250.00", costo="100.00", nombre="Cámara IP")
        cls.detalle = t.crear_detalle(proyecto=cls.proyecto, item=cls.item, cantidad="2")
        baja = t.crear_detalle(proyecto=cls.proyecto, cantidad="5")
        baja.is_active = False
        baja.save()

    def test_solo_lineas_activas_con_precio_de_venta(self):
        """Lleva las líneas activas, con precio de venta y nunca el costo."""
        doc = armar_documento_proyecto(self.proyecto)

        self.assertEqual(len(doc.filas), 1)
        fila = doc.filas[0]
        self.assertIn("250,00", fila)
        self.assertIn("500,00", fila)
        self.assertNotIn("100,00", fila)

    def test_total_en_la_moneda_del_proyecto(self):
        """El total final indica la moneda."""
        doc = armar_documento_proyecto(self.proyecto)

        self.assertEqual(doc.totales[-1], ("Total ARS", "500,00"))

    def test_columnas_de_descuento_solo_si_hay(self):
        """Sin descuentos ni impuestos no se agregan esas columnas."""
        titulos = [c.titulo for c in armar_documento_proyecto(self.proyecto).columnas]

        self.assertNotIn("Descuento", titulos)
        self.assertNotIn("Impuestos", titulos)

    def test_datos_del_cliente(self):
        """El bloque del cliente lleva la razón social y la sucursal."""
        doc = armar_documento_proyecto(self.proyecto)
        cliente = dict(doc.cliente)

        self.assertEqual(cliente["Razón social"], self.proyecto.sucursal.cuenta_cliente.razon_social)
        self.assertEqual(cliente["Sucursal"], self.proyecto.sucursal.nombre)


class VistaPresupuestoPdfTests(TestCase):
    """El botón y la descarga respetan el permiso de ver importes."""

    @classmethod
    def setUpTestData(cls):
        t.crear_roles()
        cls.admin = t.crear_usuario(superusuario=True)
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.proyecto = t.crear_proyecto()
        t.crear_detalle(proyecto=cls.proyecto)
        ot = t.crear_orden_trabajo(proyecto=cls.proyecto)
        OrdenTrabajoTecnico.objects.create(orden_trabajo=ot, tecnico=cls.tecnico)

        cls.url_pdf = reverse("admin:proyecto_proyecto_presupuesto_pdf", args=[cls.proyecto.pk])
        cls.url_ficha = reverse("admin:proyecto_proyecto_change", args=[cls.proyecto.pk])

    def test_descarga_el_pdf(self):
        """Con permiso de importes se abre el PDF."""
        self.client.force_login(self.admin)

        respuesta = self.client.get(self.url_pdf, HTTP_HOST="localhost")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn(self.proyecto.codigo.lower(), respuesta["Content-Disposition"])
        self.assertTrue(respuesta.content.startswith(b"%PDF"))

    def test_la_ficha_muestra_el_boton(self):
        """La ficha del proyecto ofrece el botón."""
        self.client.force_login(self.admin)

        respuesta = self.client.get(self.url_ficha, HTTP_HOST="localhost")

        self.assertContains(respuesta, self.url_pdf)

    def test_tecnico_no_ve_ni_descarga_el_presupuesto(self):
        """Sin permiso de importes no hay botón y la descarga da 403."""
        self.client.force_login(self.tecnico)

        self.assertNotContains(
            self.client.get(self.url_ficha, HTTP_HOST="localhost"), self.url_pdf
        )
        self.assertEqual(
            self.client.get(self.url_pdf, HTTP_HOST="localhost").status_code, 403
        )
