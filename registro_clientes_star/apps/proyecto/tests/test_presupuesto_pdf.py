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

    def test_encabezado_como_el_modelo(self):
        """
        Por defecto: título = nombre del proyecto; en "SITIO -
        UBICACIÓN" van el cliente, la sucursal y su dirección.
        """
        doc = armar_documento_proyecto(self.proyecto)
        sucursal = self.proyecto.sucursal

        self.assertEqual(doc.titulo, self.proyecto.nombre)
        self.assertIn(sucursal.cuenta_cliente.razon_social, doc.sitio)
        self.assertIn(sucursal.nombre, doc.sitio)
        self.assertIn("Calle Falsa 123 – Resistencia, Chaco.", doc.sitio)

    def test_aclaraciones_por_defecto_con_la_moneda(self):
        """Salen las aclaraciones marcadas por defecto, con la moneda en texto."""
        doc = armar_documento_proyecto(self.proyecto)
        textos = dict(doc.aclaraciones)

        self.assertIn("IVA", textos)
        self.assertIn("pesos argentinos", textos["Moneda"])

    def test_opciones_elegidas(self):
        """Lo elegido al preparar el presupuesto llega al documento."""
        from apps.common.presupuesto_opciones import opciones_por_defecto
        from apps.proyecto.services.presupuesto_pdf import contexto_presupuesto

        opciones = opciones_por_defecto(contexto_presupuesto(self.proyecto))
        opciones.update(titulo="Otro título", mostrar_precios=False)
        for a in opciones["aclaraciones"]:
            a["incluir"] = a["titulo"] == "IVA"

        doc = armar_documento_proyecto(self.proyecto, opciones)

        self.assertEqual(doc.titulo, "Otro título")
        self.assertFalse(doc.mostrar_precios)
        self.assertEqual([t for t, _ in doc.aclaraciones], ["IVA"])

    def test_iva_y_letras_por_defecto(self):
        """Por defecto: leyenda "+ IVA" y el total en letras."""
        doc = armar_documento_proyecto(self.proyecto)

        self.assertTrue(doc.mas_iva)
        self.assertTrue(doc.mostrar_importe_en_letras)
        self.assertEqual(doc.importes_en_letras[0][1], "ARS")

    def test_aclaraciones_de_validez_pago_y_plazo(self):
        """El catálogo ofrece validez de la oferta, forma de pago y plazo."""
        titulos = [t for t, _ in armar_documento_proyecto(self.proyecto).aclaraciones]

        for titulo in ("Validez de la oferta", "Forma de pago", "Plazo de ejecución"):
            self.assertIn(titulo, titulos)

    def test_bloque_de_empresa_editable(self):
        """El bloque debajo de "PRESUPUESTO" sale de las opciones."""
        from apps.common.presupuesto_opciones import opciones_por_defecto
        from apps.proyecto.services.presupuesto_pdf import contexto_presupuesto

        opciones = opciones_por_defecto(contexto_presupuesto(self.proyecto))
        self.assertIn("Star Servicios Empresarios", opciones["empresa"])
        self.assertIn("Cuit: 30-66971340-8", opciones["datos_fiscales"])

        opciones.update(empresa="Otra empresa\nOtra dirección", datos_fiscales="Cuit: 1")
        doc = armar_documento_proyecto(self.proyecto, opciones)

        self.assertEqual(doc.empresa, "Otra empresa\nOtra dirección")
        self.assertEqual(doc.datos_fiscales, "Cuit: 1")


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


class PrepararPresupuestoTests(TestCase):
    """Antes de generar el PDF se elige qué mostrar y se guarda."""

    @classmethod
    def setUpTestData(cls):
        t.crear_roles()
        cls.admin = t.crear_usuario(superusuario=True)
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.proyecto = t.crear_proyecto(moneda="ARS")
        t.crear_detalle(proyecto=cls.proyecto)
        ot = t.crear_orden_trabajo(proyecto=cls.proyecto)
        OrdenTrabajoTecnico.objects.create(orden_trabajo=ot, tecnico=cls.tecnico)

        cls.url = reverse(
            "admin:proyecto_proyecto_presupuesto_pdf_preparar", args=[cls.proyecto.pk]
        )

    def _primer_renglon_vacio(self):
        """Índice del primer renglón libre (después del catálogo)."""
        from apps.common.models import AclaracionPresupuesto

        return AclaracionPresupuesto.objects.filter(is_active=True).count()

    def _datos(self, **cambios):
        """POST con los valores que muestra la pantalla, más ``cambios``."""
        from apps.common.presupuesto_opciones import formularios, opciones_por_defecto
        from apps.proyecto.services.presupuesto_pdf import contexto_presupuesto

        form, formset = formularios(opciones_por_defecto(contexto_presupuesto(self.proyecto)))
        datos = {}

        for f in [form, *formset.forms]:
            for campo in f:
                valor = campo.value()
                if isinstance(valor, bool):
                    if valor:
                        datos[campo.html_name] = "on"
                elif valor is not None:
                    datos[campo.html_name] = str(valor)

        datos.update({
            "aclaraciones-TOTAL_FORMS": str(formset.total_form_count()),
            "aclaraciones-INITIAL_FORMS": "0",
        })
        datos.update(cambios)

        return {k: v for k, v in datos.items() if v is not None}

    def test_muestra_el_formulario(self):
        """La pantalla trae los textos sugeridos y las aclaraciones."""
        self.client.force_login(self.admin)

        respuesta = self.client.get(self.url, HTTP_HOST="localhost")

        self.assertContains(respuesta, self.proyecto.nombre)
        self.assertContains(respuesta, "Higiene y Seguridad")
        self.assertContains(respuesta, "Vista previa")

    def test_vista_previa_no_guarda(self):
        """La vista previa devuelve el PDF sin guardar nada."""
        from apps.common.models import ConfiguracionPresupuestoPDF

        self.client.force_login(self.admin)

        respuesta = self.client.post(
            self.url, self._datos(accion="vista_previa"), HTTP_HOST="localhost"
        )

        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertFalse(ConfiguracionPresupuestoPDF.objects.exists())

    def test_guardar_y_el_pdf_usa_lo_guardado(self):
        """Lo guardado se usa cada vez que se genera el PDF."""
        from apps.common.models import ConfiguracionPresupuestoPDF
        from apps.common.presupuesto_opciones import cargar_opciones
        from apps.proyecto.services.presupuesto_pdf import contexto_presupuesto

        self.client.force_login(self.admin)

        datos = self._datos(accion="guardar_y_ver", titulo="Título a mano", mostrar_precios=None)
        datos.pop("aclaraciones-0-incluir", None)   # destilda IVA
        n = self._primer_renglon_vacio()
        datos.update({f"aclaraciones-{n}-incluir": "on", f"aclaraciones-{n}-titulo": "Garantía",
                      f"aclaraciones-{n}-texto": "Doce meses."})

        respuesta = self.client.post(self.url, datos, HTTP_HOST="localhost")

        self.assertRedirects(
            respuesta,
            reverse("admin:proyecto_proyecto_presupuesto_pdf", args=[self.proyecto.pk]),
            fetch_redirect_response=False,
        )
        config = ConfiguracionPresupuestoPDF.objects.get()
        self.assertEqual(config.actualizado_por, self.admin)

        opciones = cargar_opciones(self.proyecto, contexto_presupuesto(self.proyecto))
        incluidas = [a["titulo"] for a in opciones["aclaraciones"] if a["incluir"]]
        self.assertEqual(opciones["titulo"], "Título a mano")
        self.assertFalse(opciones["mostrar_precios"])
        self.assertNotIn("IVA", incluidas)
        self.assertIn("Garantía", incluidas)

        pdf = self.client.get(respuesta["Location"], HTTP_HOST="localhost")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_aclaracion_tildada_sin_texto_es_error(self):
        """No se puede incluir una aclaración vacía."""
        self.client.force_login(self.admin)

        datos = self._datos(accion="guardar")
        n = self._primer_renglon_vacio()
        datos[f"aclaraciones-{n}-incluir"] = "on"

        respuesta = self.client.post(self.url, datos, HTTP_HOST="localhost")

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["formset"].errors[n])

    def test_tecnico_no_puede_prepararlo(self):
        """Sin permiso de importes, la pantalla da 403."""
        self.client.force_login(self.tecnico)

        self.assertEqual(self.client.get(self.url, HTTP_HOST="localhost").status_code, 403)
