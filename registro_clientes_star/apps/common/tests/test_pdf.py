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
            cliente=[("Cliente", "ACME <S.A.> & Cía")],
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

    def test_sin_filas(self):
        """Un presupuesto sin ítems también se genera."""
        contenido = generar_presupuesto_pdf(self._documento(filas=[]))

        self.assertTrue(contenido.startswith(b"%PDF"))
