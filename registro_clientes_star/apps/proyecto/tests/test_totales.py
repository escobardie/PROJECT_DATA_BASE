"""
Tests de los servicios económicos de proyectos
(apps.proyecto.services.totales).
"""

from decimal import Decimal

from django.test import TestCase

from apps.common import testing as t
from apps.proyecto.models import Proyecto, ProyectoDetalle
from apps.proyecto.services.totales import (
    actualizar_totales_proyecto,
    calcular_importes_detalle,
    completar_detalle_desde_origen,
)


class CompletarDetalleDesdeOrigenTests(TestCase):
    """completar_detalle_desde_origen toma los datos del ítem de catálogo."""

    @classmethod
    def setUpTestData(cls):
        cls.item = t.crear_item(
            tipo="SERVICIO",
            precio_venta="250.00",
            costo="100.00",
            nombre="Mantenimiento mensual",
            unidad="MES",
        )

    def _detalle(self, **datos):
        datos.setdefault("item_catalogo", self.item)
        return ProyectoDetalle(**datos)

    def test_copia_tipo_y_unidad_del_item_siempre(self):
        """El tipo y la unidad se reemplazan siempre por los del ítem."""
        detalle = self._detalle(tipo="MATERIAL", unidad="UN")

        completar_detalle_desde_origen(detalle)

        self.assertEqual(detalle.tipo, "SERVICIO")
        self.assertEqual(detalle.unidad, "MES")

    def test_completa_descripcion_solo_si_esta_vacia(self):
        """Sin descripción se usa el nombre del ítem."""
        detalle = self._detalle(descripcion="")

        completar_detalle_desde_origen(detalle)

        self.assertEqual(detalle.descripcion, "Mantenimiento mensual")

    def test_conserva_descripcion_cargada_manualmente(self):
        """Una descripción ingresada a mano no se pisa."""
        detalle = self._detalle(descripcion="Texto propio del proyecto")

        completar_detalle_desde_origen(detalle)

        self.assertEqual(detalle.descripcion, "Texto propio del proyecto")

    def test_completa_precio_solo_si_es_cero(self):
        """Con precio cero se toma el precio de venta del ítem."""
        detalle = self._detalle(precio_unitario=Decimal("0.00"))

        completar_detalle_desde_origen(detalle)

        self.assertEqual(detalle.precio_unitario, Decimal("250.00"))

    def test_conserva_precio_cargado_manualmente(self):
        """Un precio distinto de cero no se reemplaza."""
        detalle = self._detalle(precio_unitario=Decimal("199.90"))

        completar_detalle_desde_origen(detalle)

        self.assertEqual(detalle.precio_unitario, Decimal("199.90"))

    def test_sin_item_no_modifica_el_detalle(self):
        """Si el detalle no tiene ítem, no se toca ningún campo."""
        detalle = ProyectoDetalle(tipo="OTRO", descripcion="", unidad="UN")

        resultado = completar_detalle_desde_origen(detalle)

        self.assertIs(resultado, detalle)
        self.assertEqual(detalle.tipo, "OTRO")
        self.assertEqual(detalle.descripcion, "")


class CalcularImportesDetalleTests(TestCase):
    """calcular_importes_detalle calcula subtotal y total redondeados."""

    def test_subtotal_es_cantidad_por_precio(self):
        """subtotal = cantidad * precio_unitario."""
        detalle = ProyectoDetalle(
            cantidad=Decimal("3"),
            precio_unitario=Decimal("100.00"),
        )

        calcular_importes_detalle(detalle)

        self.assertEqual(detalle.subtotal, Decimal("300.00"))
        self.assertEqual(detalle.total, Decimal("300.00"))

    def test_total_resta_descuento_y_suma_impuestos(self):
        """total = subtotal - descuento + impuestos."""
        detalle = ProyectoDetalle(
            cantidad=Decimal("2"),
            precio_unitario=Decimal("500.00"),
            descuento_importe=Decimal("100.00"),
            impuestos_importe=Decimal("189.00"),
        )

        calcular_importes_detalle(detalle)

        self.assertEqual(detalle.subtotal, Decimal("1000.00"))
        self.assertEqual(detalle.total, Decimal("1089.00"))

    def test_redondea_precio_antes_de_multiplicar(self):
        """El precio se redondea (mitad hacia arriba) a 2 decimales antes del subtotal."""
        detalle = ProyectoDetalle(
            cantidad=Decimal("3"),
            precio_unitario=Decimal("10.555"),
        )

        calcular_importes_detalle(detalle)

        self.assertEqual(detalle.precio_unitario, Decimal("10.56"))
        self.assertEqual(detalle.subtotal, Decimal("31.68"))

    def test_redondea_subtotal_con_cantidad_fraccionaria(self):
        """El subtotal de una cantidad fraccionaria queda con 2 decimales."""
        detalle = ProyectoDetalle(
            cantidad=Decimal("1.25"),
            precio_unitario=Decimal("10.01"),
        )

        calcular_importes_detalle(detalle)

        # 1.25 * 10.01 = 12.5125 -> 12.51
        self.assertEqual(detalle.subtotal, Decimal("12.51"))

    def test_valores_nulos_se_toman_como_cero(self):
        """Descuento, impuestos y precio en None se consideran cero."""
        detalle = ProyectoDetalle(cantidad=Decimal("4"))
        detalle.precio_unitario = None
        detalle.descuento_importe = None
        detalle.impuestos_importe = None

        calcular_importes_detalle(detalle)

        self.assertEqual(detalle.precio_unitario, Decimal("0.00"))
        self.assertEqual(detalle.descuento_importe, Decimal("0.00"))
        self.assertEqual(detalle.impuestos_importe, Decimal("0.00"))
        self.assertEqual(detalle.total, Decimal("0.00"))


class ActualizarTotalesProyectoTests(TestCase):
    """actualizar_totales_proyecto suma los importes de los detalles."""

    def setUp(self):
        self.proyecto = t.crear_proyecto()

    def _detalle(self, subtotal, descuento="0.00", impuestos="0.00", **datos):
        return t.crear_detalle(
            proyecto=self.proyecto,
            subtotal=Decimal(subtotal),
            descuento_importe=Decimal(descuento),
            impuestos_importe=Decimal(impuestos),
            **datos,
        )

    def test_suma_importes_de_los_detalles(self):
        """Subtotal, descuento e impuestos son la suma de los detalles."""
        self._detalle("1000.00", descuento="100.00", impuestos="210.00")
        self._detalle("500.00", descuento="0.00", impuestos="105.00")

        actualizar_totales_proyecto(self.proyecto)

        self.assertEqual(self.proyecto.subtotal, Decimal("1500.00"))
        self.assertEqual(self.proyecto.descuento_total, Decimal("100.00"))
        self.assertEqual(self.proyecto.impuestos, Decimal("315.00"))
        self.assertEqual(self.proyecto.total, Decimal("1715.00"))

    def test_persiste_totales_en_la_base(self):
        """Con guardar=True (por defecto) los totales quedan guardados."""
        self._detalle("800.00")

        actualizar_totales_proyecto(self.proyecto)

        guardado = Proyecto.objects.get(pk=self.proyecto.pk)
        self.assertEqual(guardado.total, Decimal("800.00"))

    def test_guardar_false_no_persiste(self):
        """Con guardar=False solo se actualiza la instancia en memoria."""
        self._detalle("800.00")

        actualizar_totales_proyecto(self.proyecto, guardar=False)

        self.assertEqual(self.proyecto.total, Decimal("800.00"))
        guardado = Proyecto.objects.get(pk=self.proyecto.pk)
        self.assertEqual(guardado.total, Decimal("0.00"))

    def test_proyecto_sin_detalles_queda_en_cero(self):
        """Sin detalles todos los totales quedan en cero."""
        actualizar_totales_proyecto(self.proyecto)

        self.assertEqual(self.proyecto.subtotal, Decimal("0.00"))
        self.assertEqual(self.proyecto.total, Decimal("0.00"))

    def test_excluye_detalles_inactivos(self):
        """Los detalles inactivos no deberían sumar en los totales."""
        self._detalle("1000.00")
        self._detalle("999.00", is_active=False)

        actualizar_totales_proyecto(self.proyecto)

        self.assertEqual(self.proyecto.subtotal, Decimal("1000.00"))

    def test_rechaza_proyecto_nulo_o_sin_guardar(self):
        """Un proyecto None o sin guardar lanza ValueError."""
        with self.assertRaises(ValueError):
            actualizar_totales_proyecto(None)

        with self.assertRaises(ValueError):
            actualizar_totales_proyecto(Proyecto(nombre="Sin guardar"))
