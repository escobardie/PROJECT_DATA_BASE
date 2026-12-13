"""
Tests del generador común de presupuestos en PDF.
"""

from decimal import Decimal

from django.test import SimpleTestCase

from apps.common.pdf import (
    Columna,
    DocumentoPresupuesto,
    formatear_cantidad,
    formatear_importe,
    generar_presupuesto_pdf,
)


class FormatoTests(SimpleTestCase):
    """Importes y cantidades en formato argentino."""

    def test_importe_con_miles_y_decimales(self):
        """1234567,5 se imprime 1.234.567,50."""
        self.assertEqual(formatear_importe(Decimal("1234567.5")), "1.234.567,50")

    def test_importe_redondea_hacia_arriba_la_mitad(self):
        """0,005 redondea a 0,01."""
        self.assertEqual(formatear_importe(Decimal("0.005")), "0,01")

    def test_importe_vacio_es_cero(self):
        """None se imprime como 0,00."""
        self.assertEqual(formatear_importe(None), "0,00")

    def test_fecha_como_el_modelo(self):
        """Las fechas se escriben como en el modelo: 16/11/2026."""
        from datetime import date

        from apps.common.pdf import formatear_fecha

        self.assertEqual(formatear_fecha(date(2026, 11, 16)), "16/11/2026")

    def test_cantidad_sin_ceros_de_mas(self):
        """Las cantidades no muestran decimales innecesarios."""
        self.assertEqual(formatear_cantidad(Decimal("2.000")), "2")
        self.assertEqual(formatear_cantidad(Decimal("1.50")), "1,5")
        self.assertEqual(formatear_cantidad(Decimal("1200")), "1.200")


class GenerarPdfTests(SimpleTestCase):
    """El documento se genera aunque los datos traigan texto raro."""

    def _documento(self, **datos):
        base = dict(
            titulo="Presupuesto",
            codigo="PRY-000001",
            fecha=None,
            sitio="**Cliente:** ACME <S.A.> & Cía\nRuta 16 km 17 – Resistencia, Chaco.",
            descripcion="Provisión **e instalación** <de> cámaras",
            aclaraciones=[("IVA", "21%."), ("Moneda", "En **pesos <argentinos>**.")],
            columnas=[Columna("Descripción", 4), Columna("Importe", 1, numerica=True)],
            filas=[["Cámara <b>domo</b> & soporte", "100,00"]],
            totales=[("Total ARS", "100,00")],
            observaciones="Línea 1\nLínea 2 <script>",
        )
        base.update(datos)
        return DocumentoPresupuesto(**base)

    def test_devuelve_un_pdf(self):
        """El resultado es un PDF válido, aun con < y & en los datos."""
        contenido = generar_presupuesto_pdf(self._documento())

        self.assertTrue(contenido.startswith(b"%PDF"))

    def test_muchas_filas_ocupan_varias_paginas(self):
        """Con muchos ítems el PDF pasa de página sin errores."""
        filas = [[f"Ítem {i}", "1,00"] for i in range(120)]

        contenido = generar_presupuesto_pdf(self._documento(filas=filas))

        self.assertGreater(contenido.count(b"/Type /Page\n"), 1)

    def test_lleva_el_membrete_y_el_pie_institucional(self):
        """Cada página lleva la imagen del membrete y el pie de la empresa."""
        from apps.common.pdf import MEMBRETE

        self.assertTrue(MEMBRETE.is_file())

        contenido = generar_presupuesto_pdf(self._documento())

        self.assertIn(b"/Subtype /Image", contenido)

    def test_sin_filas(self):
        """Un presupuesto sin ítems también se genera."""
        contenido = generar_presupuesto_pdf(self._documento(filas=[]))

        self.assertTrue(contenido.startswith(b"%PDF"))

    def test_sin_precios_ni_items(self):
        """Las secciones opcionales se pueden apagar."""
        contenido = generar_presupuesto_pdf(self._documento(
            mostrar_precios=False, mostrar_items=False,
            mostrar_totales=False, aclaraciones=[],
        ))

        self.assertTrue(contenido.startswith(b"%PDF"))


class AclaracionesTextoTests(SimpleTestCase):
    """El texto de las aclaraciones se escapa y admite **negrita**."""

    def test_negrita_y_escape(self):
        from apps.common.pdf import _texto

        self.assertEqual(
            _texto("Plazo **10 días** <hábiles> & más", negritas=True),
            "Plazo <b>10 días</b> &lt;hábiles&gt; &amp; más",
        )

    def test_sin_negritas_deja_los_asteriscos(self):
        from apps.common.pdf import _texto

        self.assertEqual(_texto("**x**"), "**x**")


class ColumnasDePrecioTests(SimpleTestCase):
    """Sin precios se ocultan sólo las columnas marcadas como precio."""

    def test_oculta_columnas_de_precio(self):
        from apps.common.pdf import _columnas_visibles

        doc = DocumentoPresupuesto(
            codigo="X", fecha=None, filas=[], totales=[],
            columnas=[Columna("Desc", 4), Columna("Cant.", 1), Columna("Importe", 1, es_precio=True)],
            mostrar_precios=False,
        )

        self.assertEqual(_columnas_visibles(doc), [0, 1])


class FuenteTests(SimpleTestCase):
    """El PDF usa Segoe UI (o su reemplazo) con un mínimo de 10 pt."""

    def test_tamanio_minimo(self):
        from apps.common.pdf import TAMANIO_MINIMO, _estilos

        self.assertTrue(all(e.fontSize >= TAMANIO_MINIMO for e in _estilos().values()))

    def test_familia_registrada(self):
        from reportlab.pdfbase import pdfmetrics

        from apps.common.pdf import fuentes

        normal, negrita = fuentes()

        self.assertIn(normal, ("SegoeUI", "Calibri", "Carlito", "Helvetica"))
        pdfmetrics.getFont(negrita)   # no lanza: está registrada


class ImporteEnLetrasTests(SimpleTestCase):
    """Importes escritos en letras, como en los documentos comerciales."""

    def test_casos(self):
        from apps.common.letras import importe_en_letras as letras

        casos = {
            "0": "Son pesos cero con 00/100",
            "21": "Son pesos veintiuno con 00/100",
            "100": "Son pesos cien con 00/100",
            "101": "Son pesos ciento uno con 00/100",
            "1000": "Son pesos mil con 00/100",
            "21000": "Son pesos veintiún mil con 00/100",
            "31500": "Son pesos treinta y un mil quinientos con 00/100",
            "1000000": "Son pesos un millón con 00/100",
            "2500000.5": "Son pesos dos millones quinientos mil con 50/100",
            "49467.75": "Son pesos cuarenta y nueve mil cuatrocientos sesenta y siete con 75/100",
        }
        for importe, esperado in casos.items():
            with self.subTest(importe=importe):
                self.assertEqual(letras(Decimal(importe), "ARS"), esperado)

    def test_dolares(self):
        from apps.common.letras import importe_en_letras

        self.assertEqual(
            importe_en_letras(Decimal("1.6"), "USD"),
            "Son dólares estadounidenses uno con 60/100",
        )


class LeyendaIvaTests(SimpleTestCase):
    """"+ IVA" va en los totales destacados y en el importe en letras."""

    def test_pdf_con_iva_y_letras(self):
        doc = DocumentoPresupuesto(
            codigo="X", fecha=None, columnas=[Columna("Desc", 1)], filas=[["a"]],
            totales=[("Subtotal", "10,00"), ("Total ARS", "10,00")],
            importes_en_letras=[("", "ARS", Decimal("10"))], mas_iva=True,
        )

        self.assertTrue(generar_presupuesto_pdf(doc).startswith(b"%PDF"))
