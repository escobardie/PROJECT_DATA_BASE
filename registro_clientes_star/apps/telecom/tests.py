"""
Tests de la app telecom: catálogo de conceptos, zonas,
presupuestos y sus líneas de detalle.
"""

from decimal import Decimal
from itertools import count

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.common import testing as t
from apps.common.choices import (
    EstadoPresupuestoTelecomChoices,
    MonedaChoices,
    TipoConceptoTelecomChoices,
    TipoRecargoTelecomChoices,
    TipoTrabajoTelecomChoices,
)
from apps.telecom.models import (
    ConceptoTelecom,
    DetallePresupuestoTelecom,
    PresupuestoTelecom,
    RecargoTelecom,
    ZonaTelecom,
)

_secuencia = count(1)


# ======================================================
# CONSTRUCTORES PRIVADOS
# ======================================================

def _crear_zona(provincia="Chaco", factor="1.00", **datos):
    datos.setdefault("ciudad_cabecera", "Ciudad cabecera")

    return ZonaTelecom.objects.create(
        provincia=provincia,
        factor_multiplicador=Decimal(factor),
        **datos,
    )


def _crear_recargo(
    tipo=TipoRecargoTelecomChoices.INSTALACION_NOCTURNO_0_50,
    factor="1.20",
):
    return RecargoTelecom.objects.create(
        tipo=tipo,
        factor=Decimal(factor),
    )


def _crear_concepto(
    tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
    precio="100.00",
    **datos,
):
    datos.setdefault("nombre", f"Concepto {next(_secuencia)}")
    datos.setdefault(
        "moneda",
        ConceptoTelecom.MONEDA_POR_TIPO[tipo],
    )

    return ConceptoTelecom.objects.create(
        tipo=tipo,
        precio_unitario=Decimal(precio),
        **datos,
    )


def _nuevo_presupuesto(sucursal=None, **datos):
    """
    Presupuesto sin guardar, para probar clean().
    """

    datos.setdefault("sitio_obra", "Sitio de prueba")
    datos.setdefault("tipo_trabajo", TipoTrabajoTelecomChoices.INSTALACION)

    return PresupuestoTelecom(
        sucursal=sucursal or t.crear_sucursal(),
        **datos,
    )


def _crear_presupuesto(sucursal=None, **datos):
    presupuesto = _nuevo_presupuesto(sucursal, **datos)
    presupuesto.full_clean()
    presupuesto.save()

    return presupuesto


# ======================================================
# CONCEPTOS
# ======================================================

class ConceptoTelecomTests(TestCase):
    """La moneda de un concepto depende de su tipo."""

    def test_mano_de_obra_en_dolares_es_rechazada(self):
        """Un concepto de mano de obra cargado en USD no valida."""

        concepto = ConceptoTelecom(
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
            nombre="Tendido",
            moneda=MonedaChoices.USD,
        )

        with self.assertRaises(ValidationError) as ctx:
            concepto.clean()

        self.assertIn("moneda", ctx.exception.message_dict)

    def test_material_en_pesos_es_rechazado(self):
        """Un concepto de material cargado en ARS no valida."""

        concepto = ConceptoTelecom(
            tipo=TipoConceptoTelecomChoices.MATERIAL,
            nombre="Cable",
            moneda=MonedaChoices.ARS,
        )

        with self.assertRaises(ValidationError) as ctx:
            concepto.clean()

        self.assertIn("moneda", ctx.exception.message_dict)

    def test_monedas_correctas_validan(self):
        """Mano de obra en ARS y material en USD son válidos."""

        ConceptoTelecom(
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
            nombre="Tendido",
            moneda=MonedaChoices.ARS,
        ).clean()

        ConceptoTelecom(
            tipo=TipoConceptoTelecomChoices.MATERIAL,
            nombre="Cable",
            moneda=MonedaChoices.USD,
        ).clean()


# ======================================================
# ZONAS
# ======================================================

class ZonaTelecomTests(TestCase):
    """Cobertura de provincias por zona."""

    @classmethod
    def setUpTestData(cls):
        cls.chaco = _crear_zona("Chaco")
        cls.amba = _crear_zona("AMBA y Capital")

    def test_cubre_su_misma_provincia(self):
        """Una zona cubre la provincia con su mismo nombre."""

        self.assertTrue(self.chaco.cubre_provincia("Chaco"))
        self.assertFalse(self.chaco.cubre_provincia("Corrientes"))

    def test_amba_cubre_caba_y_buenos_aires(self):
        """La zona «AMBA y Capital» abarca CABA y Buenos Aires."""

        self.assertTrue(
            self.amba.cubre_provincia("Ciudad Autónoma de Buenos Aires")
        )
        self.assertTrue(self.amba.cubre_provincia("Buenos Aires"))
        self.assertFalse(self.amba.cubre_provincia("Chaco"))

    def test_para_provincia_coincidencia_exacta(self):
        """para_provincia devuelve la zona de igual nombre."""

        self.assertEqual(ZonaTelecom.para_provincia("Chaco"), self.chaco)

    def test_para_provincia_usa_zona_comercial(self):
        """Sin zona propia, Buenos Aires cae en «AMBA y Capital»."""

        self.assertEqual(
            ZonaTelecom.para_provincia("Buenos Aires"),
            self.amba,
        )
        self.assertEqual(
            ZonaTelecom.para_provincia("Ciudad Autónoma de Buenos Aires"),
            self.amba,
        )

    def test_para_provincia_sin_zona(self):
        """Una provincia sin zona devuelve None."""

        self.assertIsNone(ZonaTelecom.para_provincia("Salta"))


# ======================================================
# PRESUPUESTO: VALIDACIÓN DE ZONA
# ======================================================

class PresupuestoTelecomZonaTests(TestCase):
    """clean() asigna o valida la zona según la sucursal."""

    @classmethod
    def setUpTestData(cls):
        cls.zona_chaco = _crear_zona("Chaco", factor="1.10")
        cls.zona_salta = _crear_zona("Salta")
        cls.sucursal_chaco = t.crear_sucursal(provincia="Chaco")

    def test_asigna_zona_desde_la_provincia(self):
        """Sin zona elegida, toma la de la provincia de la sucursal."""

        presupuesto = _nuevo_presupuesto(self.sucursal_chaco)
        presupuesto.clean()

        self.assertEqual(presupuesto.zona, self.zona_chaco)

    def test_error_si_no_hay_zona_para_la_provincia(self):
        """Sin zona para la provincia, clean() pide elegirla."""

        sucursal = t.crear_sucursal(provincia="Jujuy")
        presupuesto = _nuevo_presupuesto(sucursal)

        with self.assertRaises(ValidationError) as ctx:
            presupuesto.clean()

        self.assertIn("zona", ctx.exception.message_dict)

    def test_error_si_la_zona_no_cubre_la_provincia(self):
        """Una zona de otra provincia es rechazada."""

        presupuesto = _nuevo_presupuesto(
            self.sucursal_chaco,
            zona=self.zona_salta,
        )

        with self.assertRaises(ValidationError) as ctx:
            presupuesto.clean()

        self.assertIn("zona", ctx.exception.message_dict)

    def test_estado_por_defecto_borrador(self):
        """Un presupuesto nuevo queda en estado BORRADOR."""

        presupuesto = _crear_presupuesto(self.sucursal_chaco)

        self.assertEqual(
            presupuesto.estado,
            EstadoPresupuestoTelecomChoices.BORRADOR,
        )


# ======================================================
# PRESUPUESTO: FACTORES HISTÓRICOS
# ======================================================

class PresupuestoTelecomFactoresTests(TestCase):
    """Los factores de zona y recargo se congelan al crear."""

    def setUp(self):
        self.zona = _crear_zona("Chaco", factor="1.10")
        self.recargo = _crear_recargo(factor="1.20")
        self.sucursal = t.crear_sucursal(provincia="Chaco")

    def test_copia_factores_al_crear(self):
        """Al crearse copia el factor de la zona y del recargo."""

        presupuesto = _crear_presupuesto(
            self.sucursal,
            recargo=self.recargo,
        )

        self.assertEqual(presupuesto.factor_multiplicador_zona, Decimal("1.10"))
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))

    def test_sin_recargo_factor_uno(self):
        """Sin recargo, el factor de recargo es 1."""

        presupuesto = _crear_presupuesto(self.sucursal)

        self.assertEqual(presupuesto.factor_recargo, Decimal("1.00"))

    def test_no_recopia_factores_al_volver_a_guardar(self):
        """Cambios posteriores en el catálogo no alteran el presupuesto."""

        presupuesto = _crear_presupuesto(
            self.sucursal,
            recargo=self.recargo,
        )

        self.zona.factor_multiplicador = Decimal("2.00")
        self.zona.save()
        self.recargo.factor = Decimal("3.00")
        self.recargo.save()

        presupuesto.refresh_from_db()
        presupuesto.observaciones = "Editado"
        presupuesto.save()
        presupuesto.refresh_from_db()

        self.assertEqual(presupuesto.factor_multiplicador_zona, Decimal("1.10"))
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))


# ======================================================
# DETALLES Y TOTALES
# ======================================================

class DetallePresupuestoTelecomTests(TestCase):
    """Líneas de detalle, subtotales y totales del presupuesto."""

    def setUp(self):
        _crear_zona("Chaco", factor="1.50")
        recargo = _crear_recargo(factor="1.20")
        self.presupuesto = _crear_presupuesto(
            t.crear_sucursal(provincia="Chaco"),
            recargo=recargo,
        )
        self.mano_obra = _crear_concepto(
            TipoConceptoTelecomChoices.MANO_DE_OBRA,
            precio="1000.00",
        )
        self.material = _crear_concepto(
            TipoConceptoTelecomChoices.MATERIAL,
            precio="25.00",
        )

    def _agregar(self, concepto, cantidad):
        return DetallePresupuestoTelecom.objects.create(
            presupuesto=self.presupuesto,
            concepto=concepto,
            cantidad=Decimal(cantidad),
        )

    def test_copia_datos_del_concepto_al_crear(self):
        """El detalle copia nombre, tipo, moneda y precio del concepto."""

        detalle = self._agregar(self.material, "1")

        self.assertEqual(detalle.nombre_concepto, self.material.nombre)
        self.assertEqual(detalle.tipo, TipoConceptoTelecomChoices.MATERIAL)
        self.assertEqual(detalle.moneda, MonedaChoices.USD)
        self.assertEqual(detalle.precio_unitario, Decimal("25.00"))

    def test_subtotal_es_cantidad_por_precio(self):
        """subtotal = cantidad * precio unitario."""

        detalle = self._agregar(self.mano_obra, "3")

        self.assertEqual(detalle.subtotal, Decimal("3000.00"))

    def test_precio_historico_no_cambia_con_el_catalogo(self):
        """Cambiar el precio del concepto no altera un detalle existente."""

        detalle = self._agregar(self.mano_obra, "1")

        self.mano_obra.precio_unitario = Decimal("9999.00")
        self.mano_obra.save()

        detalle.refresh_from_db()
        detalle.cantidad = Decimal("2")
        detalle.save()

        self.assertEqual(detalle.precio_unitario, Decimal("1000.00"))
        self.assertEqual(detalle.subtotal, Decimal("2000.00"))

    def test_totales_separados_por_tipo(self):
        """Mano de obra y materiales se suman en subtotales separados."""

        self._agregar(self.mano_obra, "2")
        self._agregar(self.material, "4")

        self.presupuesto.refresh_from_db()

        self.assertEqual(self.presupuesto.subtotal_mano_obra, Decimal("2000.00"))
        self.assertEqual(self.presupuesto.subtotal_materiales, Decimal("100.00"))

    def test_borrar_detalle_recalcula_totales(self):
        """Eliminar un detalle actualiza los subtotales."""

        detalle = self._agregar(self.mano_obra, "2")
        detalle.delete()

        self.presupuesto.refresh_from_db()

        self.assertEqual(self.presupuesto.subtotal_mano_obra, Decimal("0"))

    def test_total_mano_obra_ajustado(self):
        """La mano de obra ajustada aplica factor de zona y de recargo."""

        self._agregar(self.mano_obra, "1")
        self._agregar(self.material, "1")

        self.presupuesto.refresh_from_db()

        # 1000 * 1.50 * 1.20; los materiales no se ajustan.
        self.assertEqual(
            self.presupuesto.total_mano_obra_ajustado,
            Decimal("1800.00"),
        )


# ======================================================
# PRESUPUESTO EN PDF
# ======================================================

class PresupuestoTelecomPdfTests(TestCase):
    """Totales por moneda y descarga del presupuesto Telecom en PDF."""

    @classmethod
    def setUpTestData(cls):
        from django.urls import reverse

        _crear_zona("Chaco", factor="1.50")
        cls.presupuesto = _crear_presupuesto(
            t.crear_sucursal(provincia="Chaco"),
            recargo=_crear_recargo(factor="1.20"),
        )
        DetallePresupuestoTelecom.objects.create(
            presupuesto=cls.presupuesto,
            concepto=_crear_concepto(TipoConceptoTelecomChoices.MANO_DE_OBRA, precio="1000.00"),
            cantidad=Decimal("2"),
        )
        DetallePresupuestoTelecom.objects.create(
            presupuesto=cls.presupuesto,
            concepto=_crear_concepto(TipoConceptoTelecomChoices.MATERIAL, precio="25.00"),
            cantidad=Decimal("4"),
        )
        cls.url_pdf = reverse(
            "admin:telecom_presupuestotelecom_presupuesto_pdf", args=[cls.presupuesto.pk]
        )

    def test_cliente_con_sucursal_sin_zona_ni_distancia(self):
        """Debajo del encabezado van cliente, sucursal y sitio; no zona ni distancia."""
        from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

        texto = contexto_presupuesto(self.presupuesto)["sitio"]

        self.assertIn(f"**Sucursal:** {self.presupuesto.sucursal.nombre}", texto)
        self.assertNotIn("Zona", texto)
        self.assertNotIn("Distancia", texto)

    def test_totales_por_moneda_con_factores(self):
        """Mano de obra 2.000 × 1,5 × 1,2 = 3.600 ARS; materiales 100 USD."""
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        totales = dict(armar_documento_telecom(self.presupuesto).totales)

        self.assertEqual(totales["Subtotal mano de obra ARS"], "2.000,00")
        self.assertEqual(totales["Factor de zona"], "× 1,50")
        self.assertEqual(totales["Recargo"], "× 1,20")
        self.assertEqual(totales["Total mano de obra ARS"], "3.600,00")
        self.assertEqual(totales["Total materiales USD"], "100,00")

    def test_moneda_segun_el_tipo_de_concepto(self):
        """Cada línea indica ARS (mano de obra) o USD (materiales)."""
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        monedas = [fila[4] for fila in armar_documento_telecom(self.presupuesto).filas]

        self.assertEqual(sorted(monedas), ["ARS", "USD"])

    def test_descarga_y_boton(self):
        """El superusuario ve el botón en la ficha y descarga el PDF."""
        from django.urls import reverse

        self.client.force_login(t.crear_usuario(superusuario=True))

        ficha = self.client.get(
            reverse("admin:telecom_presupuestotelecom_change", args=[self.presupuesto.pk]),
            HTTP_HOST="localhost",
        )
        self.assertContains(ficha, self.url_pdf)
        self.assertContains(ficha, 'id="resumen-planilla"')

        respuesta = self.client.get(self.url_pdf, HTTP_HOST="localhost")
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.content.startswith(b"%PDF"))
