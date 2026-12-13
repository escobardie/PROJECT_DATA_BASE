"""
Tests de los detalles de proyecto: servicios de alta, modificación
y baja (apps.proyecto.services.detalle), validaciones del modelo
ProyectoDetalle y del formulario ProyectoDetalleForm.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.forms import modelform_factory
from django.test import TestCase

from apps.common import testing as t
from apps.proyecto.forms import ProyectoDetalleForm
from apps.proyecto.models import Proyecto, ProyectoDetalle
from apps.proyecto.services.detalle import (
    actualizar_detalle_proyecto,
    crear_detalle_proyecto,
    eliminar_detalle_proyecto,
)


def _crear_dispositivo(item):
    """Crea la ficha técnica de Dispositivo asociada a un ítem."""

    from apps.dispositivo.models import (
        Dispositivo,
        Marca,
        ModeloDispositivo,
        TipoDispositivo,
    )

    tipo = TipoDispositivo.objects.create(nombre="Cámara IP")
    marca = Marca.objects.create(nombre="Marca de prueba")
    modelo = ModeloDispositivo.objects.create(
        marca=marca,
        tipo_dispositivo=tipo,
        nombre="Modelo X1",
    )

    return Dispositivo.objects.create(
        modelo=modelo,
        nombre_comercial="Cámara domo X1",
        item_catalogo=item,
    )


# ======================================================
# SERVICIOS
# ======================================================

class CrearDetalleProyectoTests(TestCase):
    """crear_detalle_proyecto completa, calcula, valida y recalcula totales."""

    @classmethod
    def setUpTestData(cls):
        cls.item = t.crear_item(
            tipo="MATERIAL",
            precio_venta="100.00",
            costo="60.00",
            nombre="Cable UTP",
            unidad="M",
        )

    def setUp(self):
        self.proyecto = t.crear_proyecto()

    def test_completa_desde_item_y_calcula_importes(self):
        """El detalle toma tipo, unidad, descripción y precio del ítem."""
        detalle = crear_detalle_proyecto(
            proyecto=self.proyecto,
            item_catalogo=self.item,
            cantidad=Decimal("3"),
        )

        detalle.refresh_from_db()
        self.assertEqual(detalle.tipo, "MATERIAL")
        self.assertEqual(detalle.unidad, "M")
        self.assertEqual(detalle.descripcion, "Cable UTP")
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))
        self.assertEqual(detalle.subtotal, Decimal("300.00"))
        self.assertEqual(detalle.total, Decimal("300.00"))

    def test_asigna_orden_correlativo(self):
        """Sin orden explícito se usa el máximo existente + 1."""
        primero = crear_detalle_proyecto(proyecto=self.proyecto, item_catalogo=self.item)
        t.crear_detalle(proyecto=self.proyecto, orden=7)
        siguiente = crear_detalle_proyecto(proyecto=self.proyecto, item_catalogo=self.item)

        self.assertEqual(primero.orden, 1)
        self.assertEqual(siguiente.orden, 8)

    def test_recalcula_totales_del_proyecto(self):
        """Al crear el detalle se actualizan los totales del proyecto."""
        crear_detalle_proyecto(
            proyecto=self.proyecto,
            item_catalogo=self.item,
            cantidad=Decimal("2"),
            descuento_importe=Decimal("20.00"),
            impuestos_importe=Decimal("37.80"),
        )

        proyecto = Proyecto.objects.get(pk=self.proyecto.pk)
        self.assertEqual(proyecto.subtotal, Decimal("200.00"))
        self.assertEqual(proyecto.descuento_total, Decimal("20.00"))
        self.assertEqual(proyecto.impuestos, Decimal("37.80"))
        self.assertEqual(proyecto.total, Decimal("217.80"))

    def test_genera_codigo_con_prefijo(self):
        """El detalle recibe un código PRD-000000 basado en su pk."""
        detalle = crear_detalle_proyecto(proyecto=self.proyecto, item_catalogo=self.item)

        self.assertEqual(detalle.codigo, f"PRD-{detalle.pk:06d}")

    def test_sin_item_lanza_validation_error(self):
        """El ítem de catálogo es obligatorio."""
        with self.assertRaises(ValidationError) as ctx:
            crear_detalle_proyecto(proyecto=self.proyecto, item_catalogo=None)

        self.assertIn("item_catalogo", ctx.exception.message_dict)
        self.assertFalse(self.proyecto.detalles.exists())

    def test_descuento_mayor_al_bruto_lanza_validation_error(self):
        """No se permite un descuento mayor que cantidad * precio."""
        with self.assertRaises(ValidationError) as ctx:
            crear_detalle_proyecto(
                proyecto=self.proyecto,
                item_catalogo=self.item,
                cantidad=Decimal("1"),
                descuento_importe=Decimal("100.01"),
            )

        self.assertIn("descuento_importe", ctx.exception.message_dict)
        self.assertFalse(self.proyecto.detalles.exists())

    def test_orden_repetido_lanza_validation_error(self):
        """El orden debe ser único dentro del proyecto."""
        crear_detalle_proyecto(proyecto=self.proyecto, item_catalogo=self.item, orden=1)

        with self.assertRaises(ValidationError):
            crear_detalle_proyecto(proyecto=self.proyecto, item_catalogo=self.item, orden=1)

    def test_proyecto_sin_guardar_lanza_value_error(self):
        """El proyecto debe existir en la base."""
        with self.assertRaises(ValueError):
            crear_detalle_proyecto(proyecto=Proyecto(nombre="Nuevo"), item_catalogo=self.item)

        with self.assertRaises(ValueError):
            crear_detalle_proyecto(proyecto=None, item_catalogo=self.item)


class ActualizarDetalleProyectoTests(TestCase):
    """actualizar_detalle_proyecto modifica solo lo indicado y recalcula."""

    def setUp(self):
        self.proyecto = t.crear_proyecto()
        self.item = t.crear_item(
            tipo="MATERIAL", precio_venta="100.00", costo="60.00", nombre="Caño"
        )
        self.detalle = crear_detalle_proyecto(
            proyecto=self.proyecto,
            item_catalogo=self.item,
            descripcion="Caño corrugado 3/4",
            precio_unitario=Decimal("90.00"),
        )

    def test_cambio_de_cantidad_recalcula_detalle_y_proyecto(self):
        """Cambiar la cantidad recalcula subtotal y totales del proyecto."""
        detalle = actualizar_detalle_proyecto(detalle=self.detalle, cantidad=Decimal("5"))

        self.assertEqual(detalle.subtotal, Decimal("450.00"))
        proyecto = Proyecto.objects.get(pk=self.proyecto.pk)
        self.assertEqual(proyecto.total, Decimal("450.00"))

    def test_campos_no_informados_se_conservan(self):
        """Los campos que no se pasan al servicio no cambian."""
        detalle = actualizar_detalle_proyecto(detalle=self.detalle, observaciones="Nota")

        self.assertEqual(detalle.descripcion, "Caño corrugado 3/4")
        self.assertEqual(detalle.precio_unitario, Decimal("90.00"))
        self.assertEqual(detalle.observaciones, "Nota")

    def test_reiniciar_desde_origen_restaura_descripcion_y_precio(self):
        """reiniciar_desde_origen vuelve a tomar descripción y precio del ítem."""
        detalle = actualizar_detalle_proyecto(
            detalle=self.detalle,
            reiniciar_desde_origen=True,
        )

        self.assertEqual(detalle.descripcion, "Caño")
        self.assertEqual(detalle.precio_unitario, Decimal("100.00"))

    def test_cambio_de_item_actualiza_tipo_y_unidad(self):
        """Al cambiar el ítem se copian su tipo y su unidad."""
        servicio = t.crear_item(
            tipo="MANO_OBRA", precio_venta="5000.00", costo="0.00", unidad="H"
        )

        detalle = actualizar_detalle_proyecto(detalle=self.detalle, item_catalogo=servicio)

        self.assertEqual(detalle.tipo, "MANO_OBRA")
        self.assertEqual(detalle.unidad, "H")
        # El precio manual distinto de cero se conserva.
        self.assertEqual(detalle.precio_unitario, Decimal("90.00"))

    def test_detalle_sin_guardar_lanza_value_error(self):
        """Solo se pueden actualizar detalles guardados."""
        with self.assertRaises(ValueError):
            actualizar_detalle_proyecto(detalle=ProyectoDetalle())

        with self.assertRaises(ValueError):
            actualizar_detalle_proyecto(detalle=None)

    def test_valores_invalidos_no_se_guardan(self):
        """Si la validación falla, el detalle guardado no cambia."""
        with self.assertRaises(ValidationError):
            actualizar_detalle_proyecto(
                detalle=self.detalle,
                descuento_importe=Decimal("1000.00"),
            )

        self.detalle.refresh_from_db()
        self.assertEqual(self.detalle.descuento_importe, Decimal("0.00"))


class EliminarDetalleProyectoTests(TestCase):
    """eliminar_detalle_proyecto borra el detalle y recalcula totales."""

    def test_elimina_y_recalcula_totales(self):
        """Al eliminar un detalle los totales del proyecto se ajustan."""
        proyecto = t.crear_proyecto()
        item = t.crear_item(precio_venta="100.00", costo="60.00")
        a_borrar = crear_detalle_proyecto(proyecto=proyecto, item_catalogo=item)
        crear_detalle_proyecto(
            proyecto=proyecto, item_catalogo=item, cantidad=Decimal("2")
        )

        eliminados, _ = eliminar_detalle_proyecto(detalle=a_borrar)

        self.assertEqual(eliminados, 1)
        self.assertFalse(ProyectoDetalle.objects.filter(pk=a_borrar.pk).exists())
        proyecto.refresh_from_db()
        self.assertEqual(proyecto.total, Decimal("200.00"))

    def test_detalle_nulo_o_sin_guardar_lanza_value_error(self):
        """Solo se pueden eliminar detalles guardados."""
        with self.assertRaises(ValueError):
            eliminar_detalle_proyecto(detalle=None)

        with self.assertRaises(ValueError):
            eliminar_detalle_proyecto(detalle=ProyectoDetalle())


# ======================================================
# MODELO
# ======================================================

class ProyectoDetalleModeloTests(TestCase):
    """Validaciones y propiedades del modelo ProyectoDetalle."""

    @classmethod
    def setUpTestData(cls):
        cls.proyecto = t.crear_proyecto()
        cls.material = t.crear_item(tipo="MATERIAL", precio_venta="10.00", costo="5.00")

    def _detalle(self, **datos):
        datos.setdefault("proyecto", self.proyecto)
        datos.setdefault("item_catalogo", self.material)
        datos.setdefault("tipo", "MATERIAL")
        datos.setdefault("orden", 1)
        datos.setdefault("cantidad", Decimal("1"))
        datos.setdefault("precio_unitario", Decimal("10.00"))
        return ProyectoDetalle(**datos)

    def test_clean_exige_item_catalogo(self):
        """Sin ítem de catálogo la validación falla."""
        detalle = self._detalle(item_catalogo=None)

        with self.assertRaises(ValidationError) as ctx:
            detalle.clean()

        self.assertIn("item_catalogo", ctx.exception.message_dict)

    def test_clean_exige_tipo_coincidente_con_item(self):
        """El tipo del detalle debe ser el del ítem."""
        detalle = self._detalle(tipo="SERVICIO")

        with self.assertRaises(ValidationError) as ctx:
            detalle.clean()

        self.assertIn("__all__", ctx.exception.message_dict)

    def test_clean_acepta_detalle_coherente(self):
        """Un detalle con tipo correcto y descuento válido no da error."""
        detalle = self._detalle(descuento_importe=Decimal("10.00"))

        detalle.clean()

    def test_dispositivo_devuelve_ficha_del_item(self):
        """Para un ítem DISPOSITIVO, `dispositivo` devuelve su ficha técnica."""
        item = t.crear_item(tipo="DISPOSITIVO", precio_venta="120000.00", costo="80000.00")
        ficha = _crear_dispositivo(item)
        detalle = self._detalle(item_catalogo=item, tipo="DISPOSITIVO")

        self.assertEqual(detalle.dispositivo, ficha)
        self.assertTrue(detalle.es_dispositivo)

    def test_dispositivo_es_none_si_el_item_no_tiene_ficha(self):
        """Un ítem sin Dispositivo vinculado devuelve None."""
        detalle = self._detalle()

        self.assertIsNone(detalle.dispositivo)
        self.assertFalse(detalle.es_dispositivo)

    def test_dispositivo_es_none_sin_item(self):
        """Sin ítem, `dispositivo` es None."""
        self.assertIsNone(self._detalle(item_catalogo=None).dispositivo)

    def test_controla_stock_segun_item_inventariable(self):
        """controla_stock refleja si el ítem es inventariable."""
        inventariable = t.crear_item(tipo="INSUMO", controla_stock=True)

        self.assertTrue(
            self._detalle(item_catalogo=inventariable, tipo="INSUMO").controla_stock
        )
        self.assertFalse(self._detalle().controla_stock)


# ======================================================
# FORMULARIO
# ======================================================

class ProyectoDetalleFormTests(TestCase):
    """Validaciones de ProyectoDetalleForm."""

    @classmethod
    def setUpTestData(cls):
        cls.proyecto = t.crear_proyecto()
        cls.item = t.crear_item(
            tipo="LICENCIA", precio_venta="300.00", costo="100.00", unidad="LIC"
        )

    def _datos(self, **datos):
        base = {
            "proyecto": self.proyecto.pk,
            "item_catalogo": self.item.pk,
            "tipo": "LICENCIA",
            "descripcion": "Licencia anual",
            "orden": 1,
            "cantidad": "1",
            "unidad": "LIC",
            "precio_unitario": "300.00",
            "descuento_importe": "0.00",
            "impuestos_importe": "0.00",
            "observaciones": "",
            "is_active": True,
        }
        base.update(datos)
        return base

    def test_formulario_valido(self):
        """Con datos coherentes el formulario es válido."""
        form = ProyectoDetalleForm(data=self._datos())

        self.assertTrue(form.is_valid(), form.errors)

    def test_item_obligatorio(self):
        """Sin ítem el formulario informa el error en item_catalogo."""
        form = ProyectoDetalleForm(data=self._datos(item_catalogo=""))

        self.assertFalse(form.is_valid())
        self.assertIn("item_catalogo", form.errors)

    def test_tipo_distinto_al_del_item_es_invalido(self):
        """Si se envía un tipo distinto al del ítem el formulario no valida."""
        form = ProyectoDetalleForm(data=self._datos(tipo="SERVICIO"))

        self.assertFalse(form.is_valid())

    def test_completa_tipo_y_unidad_cuando_no_se_editan(self):
        """Con tipo y unidad fuera del form, se completan desde el ítem."""
        FormSinTipo = modelform_factory(
            ProyectoDetalle,
            form=ProyectoDetalleForm,
            exclude=("tipo", "unidad"),
        )
        datos = self._datos()
        datos.pop("tipo")
        datos.pop("unidad")

        form = FormSinTipo(data=datos)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.instance.tipo, "LICENCIA")
        self.assertEqual(form.instance.unidad, "LIC")
