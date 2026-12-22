"""
Presupuestos Telecom en el portal: permisos, listado, alta,
líneas, resumen, circuito y conexiones con sucursal y cliente.
"""

from decimal import Decimal

from apps.common import testing as t
from apps.common.choices import (
    EstadoPresupuestoTelecomChoices as Estado,
    TipoConceptoTelecomChoices as TipoConcepto,
)
from apps.telecom.models import PresupuestoTelecom
from apps.telecom.tests import _crear_concepto, _crear_presupuesto, _crear_recargo, _crear_zona

from .test_operacion import OperacionTestCase


class TelecomTestCase(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.zona = _crear_zona(provincia="Chaco", factor="1.50")
        cls.recargo = _crear_recargo(factor="1.20")
        cls.sucursal_telecom = t.crear_sucursal(nombre="OTN Resistencia", provincia="Chaco")
        cls.mano_obra = _crear_concepto(
            tipo=TipoConcepto.MANO_DE_OBRA, precio="1000.00", nombre="Instalación CCTV",
        )
        cls.material = _crear_concepto(
            tipo=TipoConcepto.MATERIAL, precio="2.50", nombre="Cable UTP",
        )

    def _presupuesto(self, **datos):
        datos.setdefault("zona", self.zona)
        return _crear_presupuesto(sucursal=self.sucursal_telecom, **datos)

    def _datos_alta(self, **extra):
        datos = {
            "codigo_wo": "WO-123",
            "fecha_solicitud": "2026-12-01",
            "tipo_trabajo": "INSTALACION",
            "sucursal": self.sucursal_telecom.pk,
            "sitio_obra": "Belgrano 2451",
            "zona": self.zona.pk,
            "recargo": self.recargo.pk,
            "distancia_km": "35",
        }
        datos.update(extra)
        return datos


class PermisosTests(TelecomTestCase):

    def test_menu_y_listado_por_rol(self):
        for usuario, ve in (
            (self.gerente, True),
            (self.auditor, True),
            (self.creador, False),
            (self.tecnico, False),
        ):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                inicio = self.get("portal:inicio")
                self.assertEqual('href="/app/telecom/"' in inicio.content.decode(), ve)
                self.assertEqual(self.get("portal:telecom_lista").status_code == 200, ve)

    def test_auditor_consulta_sin_botones(self):
        presupuesto = self._presupuesto()
        self.entrar(self.auditor)

        ficha = self.get("portal:telecom_detalle", presupuesto.pk)

        self.assertEqual(ficha.status_code, 200)
        self.assertEqual(ficha.context["acciones"], [])
        self.assertFalse(ficha.context["editar_lineas"])
        self.assertNotEqual(self.get("portal:telecom_nuevo").status_code, 200)
        self.post("portal:telecom_accion", presupuesto.pk, "enviar")
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.estado, Estado.BORRADOR)


class ListadoTests(TelecomTestCase):

    def test_filtros_y_busqueda(self):
        abierto = self._presupuesto(sitio_obra="Belgrano 2451", codigo_wo="WO-9")
        cancelado = self._presupuesto(sitio_obra="Mitre 100")
        PresupuestoTelecom.objects.filter(pk=cancelado.pk).update(estado=Estado.CANCELADO)

        self.entrar(self.gerente)

        ids = lambda r: {p.pk for p in r.context["presupuestos"]}
        self.assertEqual(ids(self.get("portal:telecom_lista")), {abierto.pk})
        self.assertEqual(ids(self.get("portal:telecom_lista", estado="todas")), {abierto.pk, cancelado.pk})
        self.assertEqual(ids(self.get("portal:telecom_lista", q="WO-9")), {abierto.pk})
        self.assertEqual(ids(self.get("portal:telecom_lista", estado="CANCELADO")), {cancelado.pk})

    def test_exportar_csv(self):
        self._presupuesto(sitio_obra="Belgrano 2451")
        self.entrar(self.gerente)

        respuesta = self.get("portal:telecom_lista", formato="csv")

        contenido = b"".join(respuesta.streaming_content).decode("utf-8-sig")
        self.assertIn("Mano de obra ajustada ARS", contenido)
        self.assertIn("Belgrano 2451", contenido)


class AltaYLineasTests(TelecomTestCase):

    def test_alta_congela_factores(self):
        self.entrar(self.gerente)

        respuesta = self.post("portal:telecom_nuevo", datos=self._datos_alta())

        presupuesto = PresupuestoTelecom.objects.get(codigo_wo="WO-123")
        self.assertRedirects(respuesta, f"/app/telecom/{presupuesto.pk}/", fetch_redirect_response=False)
        self.assertEqual(presupuesto.factor_multiplicador_zona, Decimal("1.50"))
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))

    def test_editar_cambia_recargo_solo_en_borrador(self):
        presupuesto = self._presupuesto()
        self.entrar(self.gerente)

        self.post("portal:telecom_editar", presupuesto.pk, datos=self._datos_alta())
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.recargo, self.recargo)
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))

        PresupuestoTelecom.objects.filter(pk=presupuesto.pk).update(estado=Estado.ENVIADO)
        self.post(
            "portal:telecom_editar", presupuesto.pk,
            datos=self._datos_alta(recargo="", codigo_wo="WO-ENVIADO"),
        )
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.codigo_wo, "WO-ENVIADO")
        self.assertEqual(presupuesto.recargo, self.recargo)
        self.assertEqual(presupuesto.factor_recargo, Decimal("1.20"))

    def test_sitio_de_obra_sale_de_la_sucursal(self):
        import json

        self.entrar(self.gerente)
        domicilio = self.sucursal_telecom.domicilio
        self.assertTrue(domicilio)

        form = self.get("portal:telecom_nuevo").context["form"]
        opciones = json.loads(form.fields["sucursal"].widget.attrs["data-autocompletar"])
        self.assertEqual(
            opciones[str(self.sucursal_telecom.pk)]["campos"]["sitio_obra"], domicilio
        )

        form = self.get("portal:telecom_nuevo", sucursal=self.sucursal_telecom.pk).context["form"]
        self.assertEqual(form.initial["sitio_obra"], domicilio)

    def test_zona_de_otra_provincia_se_rechaza(self):
        otra = _crear_zona(provincia="Misiones")
        self.entrar(self.gerente)

        respuesta = self.post("portal:telecom_nuevo", datos=self._datos_alta(zona=otra.pk))

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("zona", respuesta.context["form"].errors)

    def test_lineas_y_resumen(self):
        presupuesto = self._presupuesto(recargo=self.recargo)
        self.entrar(self.gerente)

        self.post(
            "portal:telecom_linea_nueva", presupuesto.pk, "mano-de-obra",
            datos={"concepto": self.mano_obra.pk, "cantidad": "2"},
        )
        self.post(
            "portal:telecom_linea_nueva", presupuesto.pk, "materiales",
            datos={"concepto": self.material.pk, "cantidad": "10"},
        )
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.subtotal_mano_obra, Decimal("2000.00"))
        self.assertEqual(presupuesto.subtotal_materiales, Decimal("25.00"))

        ficha = self.get("portal:telecom_detalle", presupuesto.pk)
        resumen = ficha.context["resumen"]
        self.assertEqual(resumen["total_mano_obra"], Decimal("3600.00"))  # 2000 × 1,5 × 1,2
        self.assertEqual(resumen["materiales"], Decimal("25.00"))
        self.assertContains(ficha, "Instalación CCTV")

        # Cambiar la cantidad y quitar.
        linea = presupuesto.detalles.get(tipo=TipoConcepto.MATERIAL)
        self.post("portal:telecom_linea", presupuesto.pk, linea.pk, datos={"cantidad": "4"})
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.subtotal_materiales, Decimal("10.00"))

        self.post("portal:telecom_linea_quitar", presupuesto.pk, linea.pk)
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.subtotal_materiales, Decimal("0"))

    def test_nota_interna_de_la_linea(self):
        presupuesto = self._presupuesto()
        self.entrar(self.gerente)

        self.post(
            "portal:telecom_linea_nueva", presupuesto.pk, "materiales",
            datos={"concepto": self.material.pk, "cantidad": "1", "nota": "Pedir en depósito"},
        )
        linea = presupuesto.detalles.get()
        self.assertEqual(linea.nota, "Pedir en depósito")
        self.assertContains(self.get("portal:telecom_detalle", presupuesto.pk), "Pedir en depósito")
        form = self.get("portal:telecom_linea", presupuesto.pk, linea.pk).context["form"]
        self.assertEqual(form.initial["nota"], "Pedir en depósito")

        self.post(
            "portal:telecom_linea", presupuesto.pk, linea.pk,
            datos={"cantidad": "1", "nota": "Ya está"},
        )
        linea.refresh_from_db()
        self.assertEqual(linea.nota, "Ya está")

    def test_bloque_solo_ofrece_items_de_su_tipo(self):
        presupuesto = self._presupuesto()
        self.entrar(self.gerente)

        respuesta = self.post(
            "portal:telecom_linea_nueva", presupuesto.pk, "materiales",
            datos={"concepto": self.mano_obra.pk, "cantidad": "1"},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(presupuesto.detalles.exists())


class CircuitoTests(TelecomTestCase):

    def test_circuito_completo_y_lineas_bloqueadas(self):
        presupuesto = self._presupuesto()
        self.entrar(self.gerente)
        self.post(
            "portal:telecom_linea_nueva", presupuesto.pk, "mano-de-obra",
            datos={"concepto": self.mano_obra.pk, "cantidad": "1"},
        )

        self.post("portal:telecom_accion", presupuesto.pk, "enviar")
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.estado, Estado.ENVIADO)

        # Enviado: las líneas ya no se tocan.
        bloqueada = self.get("portal:telecom_linea_nueva", presupuesto.pk, "materiales")
        self.assertEqual(bloqueada.status_code, 302)

        self.post("portal:telecom_accion", presupuesto.pk, "rechazar", datos={"rechazar-motivo": "Caro"})
        presupuesto.refresh_from_db()
        self.assertEqual((presupuesto.estado, presupuesto.motivo_rechazo), (Estado.RECHAZADO, "Caro"))

        self.post("portal:telecom_accion", presupuesto.pk, "volver_a_borrador")
        self.post("portal:telecom_accion", presupuesto.pk, "enviar")
        self.post("portal:telecom_accion", presupuesto.pk, "aprobar")
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.estado, Estado.APROBADO)

        self.post("portal:telecom_accion", presupuesto.pk, "generar_ot")
        orden = presupuesto.ordenes_trabajo.get()
        ficha = self.get("portal:telecom_detalle", presupuesto.pk)
        self.assertContains(ficha, orden.codigo)
        self.assertNotIn("generar_ot", [a["accion"].clave for a in ficha.context["acciones"]])

    def test_cancelar_exige_motivo(self):
        presupuesto = self._presupuesto()
        self.entrar(self.gerente)

        self.post("portal:telecom_accion", presupuesto.pk, "cancelar", datos={"cancelar-motivo": ""})
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.estado, Estado.BORRADOR)

        self.post("portal:telecom_accion", presupuesto.pk, "cancelar", datos={"cancelar-motivo": "Sin obra"})
        presupuesto.refresh_from_db()
        self.assertEqual((presupuesto.estado, presupuesto.motivo_cancelacion), (Estado.CANCELADO, "Sin obra"))

    def test_pdf(self):
        presupuesto = self._presupuesto()
        self.entrar(self.auditor)

        respuesta = self.get("portal:telecom_pdf", presupuesto.pk)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertContains(self.get("portal:telecom_detalle", presupuesto.pk), "Remito PDF")


class RemitoTests(TelecomTestCase):

    def test_remito_pdf_numera_y_se_encuentra_en_el_listado(self):
        presupuesto, otro = self._presupuesto(), self._presupuesto()
        self.entrar(self.gerente)

        self.get("portal:telecom_pdf", presupuesto.pk)
        presupuesto.refresh_from_db()
        numero = presupuesto.remito
        self.assertTrue(numero)

        # Volver a generarlo no gasta otro número.
        self.get("portal:telecom_pdf", presupuesto.pk)
        presupuesto.refresh_from_db()
        self.assertEqual(presupuesto.remito, numero)

        self.assertContains(self.get("portal:telecom_detalle", presupuesto.pk), numero)
        for filtro, esperado in (
            ({"q": numero}, [presupuesto]),
            ({"remito": "con"}, [presupuesto]),
            ({"remito": "sin"}, [otro]),
        ):
            with self.subTest(filtro=filtro):
                lista = self.get("portal:telecom_lista", **filtro)
                self.assertEqual(list(lista.context["presupuestos"]), esperado)


class ConexionesTests(TelecomTestCase):

    def test_sucursal_y_cliente_muestran_los_presupuestos(self):
        presupuesto = self._presupuesto(sitio_obra="Belgrano 2451")
        self.entrar(self.gerente)

        sucursal = self.get("portal:sucursal_detalle", self.sucursal_telecom.pk)
        self.assertEqual(list(sucursal.context["presupuestos_telecom"]), [presupuesto])
        self.assertContains(sucursal, f"/app/telecom/nuevo/?sucursal={self.sucursal_telecom.pk}")

        cliente = self.get("portal:cliente_detalle", self.sucursal_telecom.cuenta_cliente.pk)
        resumen = {dato["titulo"]: dato["total"] for dato in cliente.context["resumen"]}
        self.assertEqual(resumen["Presupuestos Telecom abiertos"], 1)

    def test_alta_desde_la_sucursal_la_trae_elegida(self):
        self.entrar(self.gerente)
        form = self.get("portal:telecom_nuevo", sucursal=self.sucursal_telecom.pk).context["form"]
        self.assertEqual(form.initial["sucursal"], self.sucursal_telecom.pk)
