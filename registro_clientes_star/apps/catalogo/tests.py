"""
Tests de reglas de negocio de la app catalogo
(CategoriaCatalogo e ItemCatalogo).
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.catalogo.models import CategoriaCatalogo, ItemCatalogo
from apps.common import testing as t


def _item_sin_guardar(**datos):
    """ItemCatalogo en memoria, listo para validar con full_clean()."""
    datos.setdefault("categoria", t.crear_categoria())
    datos.setdefault("tipo", "MATERIAL")
    datos.setdefault("nombre", "Ítem a validar")
    datos.setdefault("unidad", "UN")
    datos.setdefault("costo", Decimal("60.00"))
    datos.setdefault("precio_venta", Decimal("100.00"))
    return ItemCatalogo(**datos)


# ======================================================
# CATEGORÍA
# ======================================================

class CategoriaCatalogoTests(TestCase):
    """Comportamiento básico de CategoriaCatalogo."""

    def test_genera_codigo_con_prefijo_y_relleno(self):
        """El código es CTC- seguido del pk con 6 dígitos."""
        categoria = t.crear_categoria(nombre="Cableado")

        self.assertEqual(categoria.codigo, f"CTC-{categoria.pk:06d}")
        self.assertEqual(str(categoria), f"{categoria.codigo} - Cableado")

    def test_nombre_unico(self):
        """No puede haber dos categorías con el mismo nombre."""
        t.crear_categoria(nombre="Herrajes")

        with self.assertRaises(IntegrityError), transaction.atomic():
            CategoriaCatalogo.objects.create(nombre="Herrajes")

    def test_ordena_por_orden_y_nombre(self):
        """El orden por defecto es (orden, nombre)."""
        b = t.crear_categoria(nombre="B", orden=1)
        a = t.crear_categoria(nombre="A", orden=1)
        primera = t.crear_categoria(nombre="Z", orden=0)

        self.assertEqual(list(CategoriaCatalogo.objects.all()), [primera, a, b])


# ======================================================
# ÍTEM: VALIDACIONES
# ======================================================

class ItemCatalogoValidacionTests(TestCase):
    """Validaciones de ItemCatalogo.clean()."""

    def test_precio_menor_al_costo_es_invalido(self):
        """Con precio de venta > 0, no puede ser menor que el costo."""
        item = _item_sin_guardar(precio_venta=Decimal("50.00"), costo=Decimal("60.00"))

        with self.assertRaises(ValidationError) as ctx:
            item.full_clean()

        self.assertIn("precio_venta", ctx.exception.message_dict)

    def test_precio_igual_al_costo_es_valido(self):
        """Vender al costo está permitido."""
        _item_sin_guardar(precio_venta=Decimal("60.00"), costo=Decimal("60.00")).full_clean()

    def test_precio_cero_no_se_compara_con_el_costo(self):
        """Un ítem sin precio de venta (0) puede tener costo."""
        _item_sin_guardar(precio_venta=Decimal("0.00"), costo=Decimal("60.00")).full_clean()

    def test_controla_stock_permitido_en_tipos_inventariables(self):
        """DISPOSITIVO, MATERIAL e INSUMO pueden controlar stock."""
        for tipo in ("DISPOSITIVO", "MATERIAL", "INSUMO"):
            with self.subTest(tipo=tipo):
                _item_sin_guardar(
                    tipo=tipo, controla_stock=True, nombre=f"Ítem {tipo}"
                ).full_clean()

    def test_controla_stock_rechazado_en_otros_tipos(self):
        """Servicios, mano de obra, licencias, etc. no controlan stock."""
        for tipo in ("MANO_OBRA", "SERVICIO", "LICENCIA", "VIATICO", "OTRO"):
            with self.subTest(tipo=tipo):
                item = _item_sin_guardar(tipo=tipo, controla_stock=True)

                with self.assertRaises(ValidationError) as ctx:
                    item.full_clean()

                self.assertIn("controla_stock", ctx.exception.message_dict)

    def test_precio_y_costo_no_pueden_ser_negativos(self):
        """Los validadores impiden importes negativos."""
        item = _item_sin_guardar(costo=Decimal("-1.00"), precio_venta=Decimal("0.00"))

        with self.assertRaises(ValidationError) as ctx:
            item.full_clean()

        self.assertIn("costo", ctx.exception.message_dict)


# ======================================================
# ÍTEM: UNICIDAD, CÓDIGO Y NORMALIZACIÓN
# ======================================================

class ItemCatalogoPersistenciaTests(TestCase):
    """Unicidad (categoria, nombre), código y normalización del nombre."""

    @classmethod
    def setUpTestData(cls):
        cls.categoria = t.crear_categoria()

    def test_genera_codigo_itc(self):
        """El código es ITC- seguido del pk con 6 dígitos."""
        item = t.crear_item(categoria=self.categoria, nombre="Conector RJ45")

        self.assertEqual(item.codigo, f"ITC-{item.pk:06d}")
        self.assertRegex(item.codigo, r"^ITC-\d{6}$")
        self.assertEqual(str(item), f"{item.codigo} - Conector RJ45")

    def test_nombre_repetido_en_misma_categoria_falla_en_base(self):
        """La base rechaza dos ítems con el mismo nombre en una categoría."""
        t.crear_item(categoria=self.categoria, nombre="Tornillo")

        with self.assertRaises(IntegrityError), transaction.atomic():
            t.crear_item(categoria=self.categoria, nombre="Tornillo")

    def test_nombre_repetido_en_misma_categoria_falla_en_full_clean(self):
        """full_clean informa la restricción de unicidad."""
        t.crear_item(categoria=self.categoria, nombre="Tarugo")

        with self.assertRaises(ValidationError):
            _item_sin_guardar(categoria=self.categoria, nombre="Tarugo").full_clean()

    def test_mismo_nombre_en_otra_categoria_es_valido(self):
        """El mismo nombre puede repetirse en distintas categorías."""
        t.crear_item(categoria=self.categoria, nombre="Abrazadera")

        otro = t.crear_item(categoria=t.crear_categoria(), nombre="Abrazadera")

        self.assertIsNotNone(otro.pk)

    def test_normaliza_espacios_del_nombre_al_guardar(self):
        """save() quita espacios sobrantes del nombre."""
        item = t.crear_item(categoria=self.categoria, nombre="  Cable    coaxial  RG6 ")

        self.assertEqual(item.nombre, "Cable coaxial RG6")


# ======================================================
# ÍTEM: PROPIEDADES
# ======================================================

class ItemCatalogoPropiedadesTests(TestCase):
    """Propiedades calculadas de ItemCatalogo."""

    def test_margen_bruto(self):
        """margen_bruto = precio_venta - costo."""
        item = _item_sin_guardar(precio_venta=Decimal("150.00"), costo=Decimal("100.00"))

        self.assertEqual(item.margen_bruto, Decimal("50.00"))

    def test_porcentaje_margen_sobre_costo(self):
        """porcentaje_margen = margen / costo * 100."""
        item = _item_sin_guardar(precio_venta=Decimal("150.00"), costo=Decimal("100.00"))

        self.assertEqual(item.porcentaje_margen, Decimal("50"))

    def test_porcentaje_margen_con_costo_cero(self):
        """Con costo cero el porcentaje de margen es 0."""
        item = _item_sin_guardar(precio_venta=Decimal("150.00"), costo=Decimal("0.00"))

        self.assertEqual(item.porcentaje_margen, Decimal("0.00"))

    def test_es_dispositivo(self):
        """es_dispositivo solo es verdadero para el tipo DISPOSITIVO."""
        self.assertTrue(_item_sin_guardar(tipo="DISPOSITIVO").es_dispositivo)
        self.assertFalse(_item_sin_guardar(tipo="MATERIAL").es_dispositivo)

    def test_es_inventariable(self):
        """Inventariable = controla stock y tipo admitido."""
        self.assertTrue(
            _item_sin_guardar(tipo="DISPOSITIVO", controla_stock=True).es_inventariable
        )
        self.assertFalse(
            _item_sin_guardar(tipo="MATERIAL", controla_stock=False).es_inventariable
        )
        self.assertFalse(
            _item_sin_guardar(tipo="SERVICIO", controla_stock=True).es_inventariable
        )
