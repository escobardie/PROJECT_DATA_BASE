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
    ConfiguracionTelecom,
    NpaTelecom,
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


def _npa_vigente(tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA):
    npa = NpaTelecom.objects.filter(tipo=tipo, vigente=True).first()

    return npa or NpaTelecom.objects.create(
        numero=f"76000{next(_secuencia):05d}",
        tipo=tipo,
    )


def _crear_concepto(
    tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
    precio="100.00",
    **datos,
):
    datos.setdefault("nombre", f"Concepto {next(_secuencia)}")
    datos.setdefault("npa", _npa_vigente(tipo))

    return ConceptoTelecom.objects.create(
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
    """Los ítems pertenecen a una NPA, que define tipo y moneda."""

    def test_tipo_y_moneda_salen_de_la_npa(self):
        """Un ítem de la NPA de materiales queda como material en USD."""

        npa = _npa_vigente(TipoConceptoTelecomChoices.MATERIAL)
        concepto = ConceptoTelecom(
            npa=npa,
            nombre="Cable",
            # Aunque venga otro valor, manda la NPA.
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
            moneda=MonedaChoices.ARS,
        )
        concepto.full_clean()
        concepto.save()

        self.assertEqual(concepto.tipo, TipoConceptoTelecomChoices.MATERIAL)
        self.assertEqual(concepto.moneda, MonedaChoices.USD)

    def test_mano_de_obra_en_pesos(self):
        """Un ítem de la NPA de mano de obra queda en ARS."""

        concepto = _crear_concepto(TipoConceptoTelecomChoices.MANO_DE_OBRA)

        self.assertEqual(concepto.moneda, MonedaChoices.ARS)

    def test_codigo_npa_repetido_en_la_misma_npa(self):
        """Dos ítems de la misma NPA no pueden tener el mismo código."""

        existente = _crear_concepto(codigo_npa="MO-001")
        repetido = ConceptoTelecom(
            npa=existente.npa,
            codigo_npa="MO-001",
            nombre="Otro",
        )

        with self.assertRaises(ValidationError) as ctx:
            repetido.full_clean()

        self.assertIn("codigo_npa", ctx.exception.message_dict)

    def test_str_muestra_el_codigo_npa(self):
        concepto = _crear_concepto(codigo_npa="MO-002", nombre="Rack")

        self.assertEqual(str(concepto), "MO-002 - Rack")


class NpaTelecomTests(TestCase):
    """Solo hay una NPA vigente por tipo."""

    def test_nueva_npa_vigente_reemplaza_a_la_anterior(self):
        anterior = NpaTelecom.objects.get(numero="7600035323")
        materiales = NpaTelecom.objects.get(numero="7600035344")

        nueva = NpaTelecom.objects.create(
            numero="7600099999",
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
        )

        anterior.refresh_from_db()
        materiales.refresh_from_db()

        self.assertTrue(nueva.vigente)
        self.assertFalse(anterior.vigente)
        # La de otro tipo no se toca.
        self.assertTrue(materiales.vigente)

    def test_migracion_cargo_las_npa_vigentes(self):
        """Las NPA vigentes que entregó Telecom vienen cargadas."""

        self.assertEqual(
            dict(
                NpaTelecom.objects
                .filter(vigente=True)
                .values_list("numero", "tipo")
            ),
            {
                "7600035323": TipoConceptoTelecomChoices.MANO_DE_OBRA,
                "7600035344": TipoConceptoTelecomChoices.MATERIAL,
            },
        )


class ConfiguracionTelecomTests(TestCase):
    """Telecom es un único cliente: sus sucursales son las únicas válidas."""

    def setUp(self):
        _crear_zona("Chaco")
        self.telecom = t.crear_cliente()
        ConfiguracionTelecom.objects.create(cuenta_cliente=self.telecom)

    def test_sucursal_del_cliente_telecom_valida(self):
        _nuevo_presupuesto(
            t.crear_sucursal(cliente=self.telecom, provincia="Chaco")
        ).full_clean()

    def test_sucursal_de_otro_cliente_se_rechaza(self):
        presupuesto = _nuevo_presupuesto(t.crear_sucursal(provincia="Chaco"))

        with self.assertRaises(ValidationError) as ctx:
            presupuesto.full_clean()

        self.assertIn("sucursal", ctx.exception.message_dict)

    def test_sin_configuracion_acepta_cualquier_sucursal(self):
        ConfiguracionTelecom.objects.all().delete()

        _nuevo_presupuesto(t.crear_sucursal(provincia="Chaco")).full_clean()

    def test_solo_una_configuracion(self):
        otra = ConfiguracionTelecom(cuenta_cliente=t.crear_cliente())

        with self.assertRaises(ValidationError):
            otra.full_clean()

    def test_autocompletar_sucursal_solo_ofrece_las_de_telecom(self):
        """El buscador de sucursal del presupuesto filtra por el cliente Telecom."""
        from django.urls import reverse

        propia = t.crear_sucursal(cliente=self.telecom, nombre="Sucursal Telecom")
        ajena = t.crear_sucursal(nombre="Sucursal ajena")
        self.client.force_login(t.crear_usuario(superusuario=True))

        respuesta = self.client.get(
            reverse("admin:autocomplete"),
            {
                "app_label": "telecom",
                "model_name": "presupuestotelecom",
                "field_name": "sucursal",
                "term": "Sucursal",
            },
            HTTP_HOST="localhost",
        )

        ids = {r["id"] for r in respuesta.json()["results"]}
        self.assertIn(str(propia.pk), ids)
        self.assertNotIn(str(ajena.pk), ids)

    # --------------------------------------------------
    # Telecom no usa proyectos (ítems del catálogo)
    # --------------------------------------------------

    def test_proyecto_nuevo_con_sucursal_telecom_se_rechaza(self):
        from apps.proyecto.models import Proyecto
        from django.utils import timezone

        proyecto = Proyecto(
            sucursal=t.crear_sucursal(cliente=self.telecom),
            responsable=t.crear_usuario(),
            nombre="Obra Telecom",
            fecha_creacion=timezone.localdate(),
        )

        with self.assertRaises(ValidationError) as ctx:
            proyecto.full_clean()

        self.assertIn("sucursal", ctx.exception.message_dict)

    def test_proyecto_existente_de_telecom_sigue_editable(self):
        """Un proyecto cargado antes de la regla se puede seguir editando."""

        proyecto = t.crear_proyecto(sucursal=t.crear_sucursal(cliente=self.telecom))
        proyecto.nombre = "Renombrado"

        proyecto.full_clean()

    def test_proyecto_no_puede_pasar_a_sucursal_telecom(self):
        proyecto = t.crear_proyecto()
        proyecto.sucursal = t.crear_sucursal(cliente=self.telecom)

        with self.assertRaises(ValidationError) as ctx:
            proyecto.full_clean()

        self.assertIn("sucursal", ctx.exception.message_dict)

    def test_autocompletar_sucursal_de_proyecto_excluye_telecom(self):
        from django.urls import reverse

        propia = t.crear_sucursal(cliente=self.telecom, nombre="Sucursal Telecom")
        ajena = t.crear_sucursal(nombre="Sucursal ajena")
        self.client.force_login(t.crear_usuario(superusuario=True))

        respuesta = self.client.get(
            reverse("admin:autocomplete"),
            {
                "app_label": "proyecto",
                "model_name": "proyecto",
                "field_name": "sucursal",
                "term": "Sucursal",
            },
            HTTP_HOST="localhost",
        )

        ids = {r["id"] for r in respuesta.json()["results"]}
        self.assertIn(str(ajena.pk), ids)
        self.assertNotIn(str(propia.pk), ids)


# ======================================================
# BLOQUES DE ÍTEMS (MANO DE OBRA / MATERIALES)
# ======================================================

class BloquesPresupuestoTelecomTests(TestCase):
    """El presupuesto separa sus ítems Telecom en dos bloques."""

    def setUp(self):
        _crear_zona("Chaco")
        self.usuario = t.crear_usuario(superusuario=True)
        self.presupuesto = _crear_presupuesto(t.crear_sucursal(provincia="Chaco"))
        self.mano_obra = _crear_concepto(
            TipoConceptoTelecomChoices.MANO_DE_OBRA, nombre="Ítem mano de obra"
        )
        self.material = _crear_concepto(
            TipoConceptoTelecomChoices.MATERIAL, nombre="Ítem material"
        )
        self.linea_mo = DetallePresupuestoTelecom.objects.create(
            presupuesto=self.presupuesto, concepto=self.mano_obra
        )
        self.linea_mat = DetallePresupuestoTelecom.objects.create(
            presupuesto=self.presupuesto, concepto=self.material
        )

    def _request(self):
        from django.test import RequestFactory

        request = RequestFactory().get("/", HTTP_HOST="localhost")
        request.user = self.usuario
        return request

    def _formset(self, inline_cls, concepto):
        from django.contrib import admin

        inline = inline_cls(PresupuestoTelecom, admin.site)
        formset_cls = inline.get_formset(self._request(), self.presupuesto)
        prefijo = formset_cls.get_default_prefix()
        datos = {
            f"{prefijo}-TOTAL_FORMS": "1",
            f"{prefijo}-INITIAL_FORMS": "0",
            f"{prefijo}-0-concepto": str(concepto.pk),
            f"{prefijo}-0-cantidad": "1",
        }
        return formset_cls(
            data=datos,
            instance=self.presupuesto,
            prefix=prefijo,
            queryset=inline.get_queryset(self._request()),
        )

    def test_ficha_muestra_los_dos_bloques_con_sus_lineas(self):
        from django.urls import reverse

        self.client.force_login(self.usuario)
        ficha = self.client.get(
            reverse("admin:telecom_presupuestotelecom_change", args=[self.presupuesto.pk]),
            HTTP_HOST="localhost",
        )

        self.assertContains(ficha, 'data-inline="mano_de_obra materiales"')
        self.assertContains(ficha, 'id="resumen-planilla"')

        bloques = {
            f.formset.prefix: {o.pk for o in f.formset.get_queryset()}
            for f in ficha.context["inline_admin_formsets"]
        }
        self.assertEqual(bloques["mano_de_obra"], {self.linea_mo.pk})
        self.assertEqual(bloques["materiales"], {self.linea_mat.pk})

    def test_bloque_mano_de_obra_rechaza_un_material(self):
        from apps.telecom.admin import DetalleManoDeObraInline

        formset = self._formset(DetalleManoDeObraInline, self.material)

        self.assertFalse(formset.is_valid())
        self.assertIn("concepto", formset.forms[0].errors)

    def test_bloque_materiales_acepta_un_material(self):
        from apps.telecom.admin import DetalleMaterialInline

        formset = self._formset(DetalleMaterialInline, self.material)

        self.assertTrue(formset.is_valid(), formset.errors)

    def test_nota_interna_se_guarda_y_no_sale_en_el_pdf(self):
        from apps.telecom.admin import DetalleMaterialInline
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        formset = self._formset(DetalleMaterialInline, self.material)
        formset.data["materiales-0-nota"] = "NOTA-SECRETA"
        self.assertTrue(formset.is_valid(), formset.errors)
        formset.save()

        self.assertTrue(self.presupuesto.detalles.filter(nota="NOTA-SECRETA").exists())
        documento = repr(armar_documento_telecom(self.presupuesto))
        self.assertIn(self.material.nombre, documento)
        self.assertNotIn("NOTA-SECRETA", documento)

    def test_bloque_materiales_rechaza_mano_de_obra(self):
        from apps.telecom.admin import DetalleMaterialInline

        formset = self._formset(DetalleMaterialInline, self.mano_obra)

        self.assertFalse(formset.is_valid())

    def test_buscador_de_cada_bloque_ofrece_solo_su_tipo(self):
        from django.urls import reverse

        self.client.force_login(self.usuario)

        def buscar(tipo):
            respuesta = self.client.get(
                reverse("admin:autocomplete"),
                {
                    "app_label": "telecom",
                    "model_name": "detallepresupuestotelecom",
                    "field_name": "concepto",
                    "term": "Ítem",
                    "tipo": tipo,
                },
                HTTP_HOST="localhost",
            )
            return {r["id"] for r in respuesta.json()["results"]}

        materiales = buscar(TipoConceptoTelecomChoices.MATERIAL)
        mano_obra = buscar(TipoConceptoTelecomChoices.MANO_DE_OBRA)

        self.assertEqual(materiales, {str(self.material.pk)})
        self.assertEqual(mano_obra, {str(self.mano_obra.pk)})

    def test_buscador_de_cada_bloque_pide_su_tipo(self):
        """El widget de cada bloque agrega ?tipo= a la URL del buscador."""
        from django.contrib import admin
        from apps.telecom.admin import DetalleMaterialInline

        inline = DetalleMaterialInline(PresupuestoTelecom, admin.site)
        formset_cls = inline.get_formset(self._request(), self.presupuesto)
        widget = formset_cls.form.base_fields["concepto"].widget

        self.assertIn("tipo=MATERIAL", widget.widget.get_url())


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
    """Los factores de zona y recargo se copian al elegirlos."""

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


    def test_cambiar_recargo_en_borrador_copia_su_factor(self):
        """Solo se actualiza el factor de lo que se cambió."""

        presupuesto = _crear_presupuesto(self.sucursal, recargo=self.recargo)
        self.zona.factor_multiplicador = Decimal("2.00")
        self.zona.save()

        presupuesto.recargo = _crear_recargo(
            TipoRecargoTelecomChoices.DOMINGO, factor="1.50"
        )
        presupuesto.full_clean()
        presupuesto.save()
        presupuesto.refresh_from_db()

        self.assertEqual(presupuesto.factor_recargo, Decimal("1.50"))
        self.assertEqual(presupuesto.factor_multiplicador_zona, Decimal("1.10"))

        presupuesto.recargo = None
        presupuesto.save()
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.00"))

    def test_cambiar_zona_en_borrador_copia_su_factor(self):
        amba = _crear_zona("AMBA y Capital", factor="1.00")
        propia = _crear_zona("Buenos Aires", factor="1.50")
        presupuesto = _crear_presupuesto(
            t.crear_sucursal(provincia="Buenos Aires"), zona=amba
        )

        presupuesto.zona = propia
        presupuesto.full_clean()
        presupuesto.save()
        presupuesto.refresh_from_db()

        self.assertEqual(presupuesto.factor_multiplicador_zona, Decimal("1.50"))

    def test_despues_de_enviado_no_se_cambian(self):
        presupuesto = _crear_presupuesto(self.sucursal)
        presupuesto.estado = EstadoPresupuestoTelecomChoices.ENVIADO
        presupuesto.save()
        presupuesto.full_clean()

        presupuesto.recargo = self.recargo

        with self.assertRaises(ValidationError):
            presupuesto.full_clean()

    # --------------------------------------------------
    # Ficha del admin
    # --------------------------------------------------

    def _guardar_en_admin(self, presupuesto, **cambios):
        from django.urls import reverse

        self.client.force_login(t.crear_usuario(superusuario=True))
        datos = {
            "codigo_wo": "",
            "fecha_solicitud": "2026-12-01",
            "tipo_trabajo": presupuesto.tipo_trabajo,
            "sucursal": presupuesto.sucursal_id,
            "sitio_obra": presupuesto.sitio_obra,
            "zona": presupuesto.zona_id,
            "recargo": presupuesto.recargo_id or "",
            "distancia_km": "0",
            "is_active": "on",
            "mano_de_obra-TOTAL_FORMS": "0",
            "mano_de_obra-INITIAL_FORMS": "0",
            "materiales-TOTAL_FORMS": "0",
            "materiales-INITIAL_FORMS": "0",
        }
        datos.update(cambios)
        respuesta = self.client.post(
            reverse("admin:telecom_presupuestotelecom_change", args=[presupuesto.pk]),
            datos,
            HTTP_HOST="localhost",
        )
        presupuesto.refresh_from_db()
        return respuesta

    def test_admin_cambia_el_recargo_en_borrador(self):
        presupuesto = _crear_presupuesto(self.sucursal)

        respuesta = self._guardar_en_admin(presupuesto, recargo=self.recargo.pk)

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(presupuesto.recargo, self.recargo)
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))

    def test_admin_conserva_un_recargo_dado_de_baja(self):
        presupuesto = _crear_presupuesto(self.sucursal, recargo=self.recargo)
        self.recargo.is_active = False
        self.recargo.save()

        respuesta = self._guardar_en_admin(presupuesto, codigo_wo="WO-7")

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(presupuesto.codigo_wo, "WO-7")
        self.assertEqual(presupuesto.recargo, self.recargo)
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))

    def test_admin_no_cambia_el_recargo_despues_de_enviado(self):
        presupuesto = _crear_presupuesto(self.sucursal)
        presupuesto.estado = EstadoPresupuestoTelecomChoices.ENVIADO
        presupuesto.save()

        respuesta = self._guardar_en_admin(
            presupuesto, recargo=self.recargo.pk, codigo_wo="WO-8"
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(presupuesto.codigo_wo, "WO-8")
        self.assertIsNone(presupuesto.recargo)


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

    def test_copia_el_codigo_npa(self):
        """La línea guarda el código NPA del ítem."""

        self.material.codigo_npa = "MAT-010"
        self.material.save()

        detalle = self._agregar(self.material, "1")

        self.assertEqual(detalle.codigo_npa, "MAT-010")

    def test_linea_nueva_con_npa_no_vigente_se_rechaza(self):
        """Solo se cargan ítems de NPA vigentes."""

        NpaTelecom.objects.create(
            numero="7600011111",
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
        )
        self.mano_obra.npa.refresh_from_db()
        detalle = DetallePresupuestoTelecom(
            presupuesto=self.presupuesto,
            concepto=self.mano_obra,
            cantidad=Decimal("1"),
        )

        with self.assertRaises(ValidationError) as ctx:
            detalle.full_clean()

        self.assertIn("concepto", ctx.exception.message_dict)

    def test_linea_existente_se_respeta_si_la_npa_deja_de_estar_vigente(self):
        detalle = self._agregar(self.mano_obra, "1")

        NpaTelecom.objects.create(
            numero="7600022222",
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
        )
        detalle.refresh_from_db()

        detalle.full_clean()

    def test_autocompletar_concepto_solo_ofrece_npa_vigentes(self):
        """El buscador de ítems de la planilla excluye los de NPA no vigentes."""
        from django.urls import reverse

        vieja = self.mano_obra
        NpaTelecom.objects.create(
            numero="7600033333",
            tipo=TipoConceptoTelecomChoices.MANO_DE_OBRA,
        )
        nueva = _crear_concepto(nombre="Concepto vigente")
        self.client.force_login(t.crear_usuario(superusuario=True))

        respuesta = self.client.get(
            reverse("admin:autocomplete"),
            {
                "app_label": "telecom",
                "model_name": "detallepresupuestotelecom",
                "field_name": "concepto",
                "term": "Concepto",
            },
            HTTP_HOST="localhost",
        )

        ids = {r["id"] for r in respuesta.json()["results"]}
        self.assertIn(str(nueva.pk), ids)
        self.assertNotIn(str(vieja.pk), ids)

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

    def test_origen_y_destino(self):
        """Origen: sucursal, sitio y trabajo; destino: el cliente. Sin zona ni distancia."""
        from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

        self.presupuesto.codigo_wo = "WO-77"
        contexto = contexto_presupuesto(self.presupuesto)
        cliente = self.presupuesto.sucursal.cuenta_cliente

        self.assertIn(self.presupuesto.sucursal.nombre, contexto["origen"])
        self.assertIn(self.presupuesto.get_tipo_trabajo_display(), contexto["origen"])
        self.assertIn("(WO WO-77)", contexto["origen"])
        self.assertNotIn("Zona", contexto["origen"])
        self.assertNotIn("Distancia", contexto["origen"])
        self.assertTrue(contexto["destino"].startswith(cliente.razon_social or cliente.apellido))

    def test_bloques_y_totales_por_moneda(self):
        """Mano de obra 2.000 × 1,5 × 1,2 = 3.600 ARS; materiales 100 USD, en bloques separados."""
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        mano_obra, materiales = armar_documento_telecom(self.presupuesto).bloques
        totales = dict(mano_obra.totales)

        self.assertEqual((mano_obra.titulo, len(mano_obra.filas)), ("Mano de obra (ARS)", 1))
        self.assertEqual((materiales.titulo, len(materiales.filas)), ("Materiales (USD)", 1))
        self.assertEqual(totales["Subtotal"], "2.000,00")
        zona, recargo = (e for e in totales if e.startswith("Factor"))
        self.assertEqual(totales[zona], "× 1,50")
        self.assertEqual(totales[recargo], "× 1,20")
        self.assertEqual(totales["Total ajustado"], "3.600,00")
        self.assertEqual(dict(materiales.totales)["Total materiales USD"], "100,00")

    def test_leyenda_de_cada_factor(self):
        """Cada factor dice de dónde sale: la zona y el tipo de recargo."""
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        etiquetas = [e for e, _ in armar_documento_telecom(self.presupuesto).bloques[0].totales]

        self.assertIn(f"Factor de zona\nZona {self.presupuesto.zona.provincia}", "\n".join(etiquetas))
        self.assertIn(
            f"Factor de recargo\n{self.presupuesto.recargo.get_tipo_display()}", etiquetas,
        )

    def test_factores_en_1_tambien_se_muestran(self):
        """Como en el resumen de la ficha: factor de zona y de recargo aunque valgan 1."""
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom, leyenda_zona

        self.presupuesto.factor_multiplicador_zona = Decimal("1.00")
        self.presupuesto.factor_recargo = Decimal("1.00")
        self.presupuesto.recargo = None
        totales = dict(armar_documento_telecom(self.presupuesto).bloques[0].totales)

        self.assertEqual(totales[f"Factor de zona\n{leyenda_zona(self.presupuesto)}"], "× 1,00")
        self.assertEqual(totales["Factor de recargo\nSin recargo (valor base del catálogo)"], "× 1,00")
        self.assertEqual(totales["Total ajustado"], "2.000,00")

    def test_codigo_y_numero_de_npa(self):
        """Cada línea muestra su código NPA y las notas, las NPA usadas."""
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        documento = armar_documento_telecom(self.presupuesto)
        npas = NpaTelecom.objects.filter(vigente=True)

        self.assertEqual(documento.bloques[0].columnas[1].titulo, "Cód. NPA")
        for npa in npas:
            self.assertTrue(
                any(npa.numero in nota for nota in documento.notas),
                npa.numero,
            )

    def test_sin_aclaraciones_comerciales(self):
        """El remito no lleva aclaraciones, aunque haya en el catálogo."""
        from apps.common.models import AclaracionPresupuesto
        from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

        AclaracionPresupuesto.objects.create(titulo="Pago", texto="30 días", por_defecto=True)

        self.assertFalse(hasattr(armar_documento_telecom(self.presupuesto), "aclaraciones"))

    def test_numero_de_remito_correlativo(self):
        """El número se asigna al generar, no cambia y sigue la serie configurada."""
        from django.test import override_settings

        from apps.telecom.services.presupuesto_pdf import generar_pdf_telecom

        otro = _crear_presupuesto(self.presupuesto.sucursal)

        with override_settings(TELECOM_REMITO_PUNTO_VENTA=1, TELECOM_REMITO_NUMERO_INICIAL=11318):
            _, nombre = generar_pdf_telecom(self.presupuesto)
            generar_pdf_telecom(self.presupuesto)
            generar_pdf_telecom(otro)

        self.presupuesto.refresh_from_db()
        otro.refresh_from_db()
        self.assertEqual(self.presupuesto.remito, "0001-00011318")
        self.assertEqual(nombre, "remito-0001-00011318.pdf")
        self.assertEqual(otro.remito, "0001-00011319")

    def test_descarga_y_boton(self):
        """El superusuario ve el botón en la ficha y descarga el PDF."""
        from django.urls import reverse

        self.client.force_login(t.crear_usuario(superusuario=True))

        ficha = self.client.get(
            reverse("admin:telecom_presupuestotelecom_change", args=[self.presupuesto.pk]),
            HTTP_HOST="localhost",
        )
        self.assertContains(ficha, self.url_pdf)
        self.assertContains(ficha, "Remito PDF")
        self.assertNotContains(ficha, "Presupuesto PDF")
        self.assertContains(ficha, 'id="resumen-planilla"')

        respuesta = self.client.get(self.url_pdf, HTTP_HOST="localhost")
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.content.startswith(b"%PDF"))

        preparar = self.client.get(f"{self.url_pdf}preparar/", HTTP_HOST="localhost")
        self.assertContains(preparar, "Preparar remito")
        self.assertContains(preparar, 'name="destino"')
        self.assertNotContains(preparar, "Aclaraciones comerciales</h2>")


# ======================================================
# CIRCUITO DE ESTADOS
# ======================================================

class CircuitoPresupuestoTelecomTests(TestCase):
    """Borrador → Enviado → Aprobado/Rechazado, cancelación y OT."""

    def setUp(self):
        from apps.telecom.services import estado as circuito

        self.circuito = circuito
        self.usuario = t.crear_usuario(superusuario=True)
        _crear_zona("Chaco")
        self.presupuesto = _crear_presupuesto(
            t.crear_sucursal(provincia="Chaco"),
            codigo_wo="WO-123",
        )
        DetallePresupuestoTelecom.objects.create(
            presupuesto=self.presupuesto,
            concepto=_crear_concepto(precio="1000.00"),
            cantidad=Decimal("1"),
        )

    def _enviar(self):
        return self.circuito.enviar_presupuesto(
            presupuesto=self.presupuesto, usuario=self.usuario
        )

    def _aprobar(self):
        self._enviar()
        return self.circuito.aprobar_presupuesto(
            presupuesto=self.presupuesto, usuario=self.usuario
        )

    def test_enviar_registra_fecha_y_usuario(self):
        presupuesto = self._enviar()

        self.assertEqual(presupuesto.estado, EstadoPresupuestoTelecomChoices.ENVIADO)
        self.assertIsNotNone(presupuesto.fecha_envio)
        self.assertEqual(presupuesto.usuario_envio, self.usuario)

    def test_no_se_envia_sin_lineas(self):
        vacio = _crear_presupuesto(t.crear_sucursal(provincia="Chaco"))

        with self.assertRaises(ValidationError):
            self.circuito.enviar_presupuesto(presupuesto=vacio, usuario=self.usuario)

    def test_no_se_aprueba_un_borrador(self):
        with self.assertRaises(ValidationError):
            self.circuito.aprobar_presupuesto(
                presupuesto=self.presupuesto, usuario=self.usuario
            )

    def test_aprobar(self):
        presupuesto = self._aprobar()

        self.assertEqual(presupuesto.estado, EstadoPresupuestoTelecomChoices.APROBADO)
        self.assertEqual(presupuesto.usuario_respuesta, self.usuario)

    def test_rechazar_y_volver_a_borrador(self):
        """El rechazo guarda el motivo y, al reabrir, queda en observaciones."""

        self._enviar()
        rechazado = self.circuito.rechazar_presupuesto(
            presupuesto=self.presupuesto, usuario=self.usuario, motivo="Muy caro"
        )
        self.assertEqual(rechazado.estado, EstadoPresupuestoTelecomChoices.RECHAZADO)
        self.assertEqual(rechazado.motivo_rechazo, "Muy caro")

        borrador = self.circuito.volver_a_borrador(
            presupuesto=self.presupuesto, usuario=self.usuario
        )

        self.assertEqual(borrador.estado, EstadoPresupuestoTelecomChoices.BORRADOR)
        self.assertIsNone(borrador.fecha_envio)
        self.assertIsNone(borrador.fecha_respuesta)
        self.assertIn("Muy caro", borrador.observaciones)

    def test_cancelar_exige_motivo(self):
        with self.assertRaises(ValidationError):
            self.circuito.cancelar_presupuesto(
                presupuesto=self.presupuesto, usuario=self.usuario, motivo=" "
            )

        cancelado = self.circuito.cancelar_presupuesto(
            presupuesto=self.presupuesto, usuario=self.usuario, motivo="Sin obra"
        )
        self.assertEqual(cancelado.estado, EstadoPresupuestoTelecomChoices.CANCELADO)
        self.assertEqual(cancelado.usuario_cancelacion, self.usuario)

    def test_lineas_bloqueadas_fuera_de_borrador(self):
        self._enviar()
        detalle = DetallePresupuestoTelecom(
            presupuesto=PresupuestoTelecom.objects.get(pk=self.presupuesto.pk),
            concepto=_crear_concepto(),
            cantidad=Decimal("1"),
        )

        with self.assertRaises(ValidationError):
            detalle.full_clean()

    def test_generar_ot_hereda_la_aprobacion(self):
        from apps.common.choices import EstadoAceptacionOTChoices, TipoOrdenTrabajoChoices

        self._aprobar()
        orden = self.circuito.generar_orden_trabajo(
            presupuesto=self.presupuesto, usuario=self.usuario
        )

        self.assertEqual(orden.presupuesto_telecom_id, self.presupuesto.pk)
        self.assertEqual(orden.sucursal_id, self.presupuesto.sucursal_id)
        self.assertEqual(orden.tipo, TipoOrdenTrabajoChoices.INSTALACION)
        self.assertEqual(orden.estado_aceptacion, EstadoAceptacionOTChoices.ACEPTADA)
        self.assertIn("WO-123", orden.titulo)

        # Una sola OT activa, y con OT activa no se cancela.
        self.presupuesto.refresh_from_db()
        self.assertEqual(
            self.circuito.acciones_disponibles(self.presupuesto), {"ver_ot"}
        )
        with self.assertRaises(ValidationError):
            self.circuito.generar_orden_trabajo(
                presupuesto=self.presupuesto, usuario=self.usuario
            )
        with self.assertRaises(ValidationError):
            self.circuito.cancelar_presupuesto(
                presupuesto=self.presupuesto, usuario=self.usuario, motivo="x"
            )

    def test_no_se_genera_ot_de_un_presupuesto_no_aprobado(self):
        with self.assertRaises(ValidationError):
            self.circuito.generar_orden_trabajo(
                presupuesto=self.presupuesto, usuario=self.usuario
            )

    def test_ot_a_mano_exige_presupuesto_aprobado(self):
        """Crear la OT desde su admin tampoco saltea la aprobación."""
        from apps.orden_trabajo.models import OrdenTrabajo

        orden = OrdenTrabajo(
            presupuesto_telecom=self.presupuesto,
            sucursal=self.presupuesto.sucursal,
            titulo="OT",
            responsable=self.usuario,
        )

        with self.assertRaises(ValidationError) as ctx:
            orden.full_clean()

        self.assertIn("presupuesto_telecom", ctx.exception.message_dict)

    def test_botones_en_el_admin(self):
        """La ficha muestra los botones del estado y el POST cambia el estado."""
        from django.urls import reverse

        self.client.force_login(self.usuario)
        ficha_url = reverse(
            "admin:telecom_presupuestotelecom_change", args=[self.presupuesto.pk]
        )
        enviar_url = reverse(
            "admin:telecom_presupuestotelecom_circuito",
            args=[self.presupuesto.pk, "enviar"],
        )

        ficha = self.client.get(ficha_url, HTTP_HOST="localhost")
        self.assertContains(ficha, enviar_url)
        self.assertNotContains(ficha, 'name="estado"')

        self.assertEqual(
            self.client.get(enviar_url, HTTP_HOST="localhost").status_code, 405
        )
        respuesta = self.client.post(enviar_url, HTTP_HOST="localhost")
        self.assertRedirects(respuesta, ficha_url, fetch_redirect_response=False)

        self.presupuesto.refresh_from_db()
        self.assertEqual(self.presupuesto.estado, EstadoPresupuestoTelecomChoices.ENVIADO)

        ficha = self.client.get(ficha_url, HTTP_HOST="localhost")
        self.assertContains(
            ficha,
            reverse(
                "admin:telecom_presupuestotelecom_circuito",
                args=[self.presupuesto.pk, "aprobar"],
            ),
        )

    def test_generar_ot_desde_el_admin_redirige_a_la_ot(self):
        from django.urls import reverse

        self._aprobar()
        self.client.force_login(self.usuario)

        respuesta = self.client.post(
            reverse("admin:telecom_presupuestotelecom_generar_ot", args=[self.presupuesto.pk]),
            HTTP_HOST="localhost",
        )

        orden = self.presupuesto.ordenes_trabajo.get()
        self.assertRedirects(
            respuesta,
            reverse("admin:orden_trabajo_ordentrabajo_change", args=[orden.pk]),
            fetch_redirect_response=False,
        )
