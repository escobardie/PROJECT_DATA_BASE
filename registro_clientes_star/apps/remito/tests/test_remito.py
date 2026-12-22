"""
Remitos: numeración, circuito, generación desde un presupuesto
Telecom o un proyecto, PDF y admin.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.common import testing as t
from apps.common.choices import (
    EstadoPresupuestoTelecomChoices,
    EstadoProyectoChoices,
    EstadoRemitoChoices as Estado,
    TipoConceptoTelecomChoices as TipoConcepto,
)
from apps.remito.models import DetalleRemito, Remito
from apps.remito.services.crear import crear_remito_desde
from apps.remito.services.estado import anular_remito, emitir_remito
from apps.remito.services.remito_pdf import armar_documento, generar_pdf_remito
from apps.telecom.models import DetallePresupuestoTelecom, PresupuestoTelecom
from apps.telecom.tests import _crear_concepto, _crear_presupuesto, _crear_zona

HOST = {"HTTP_HOST": "localhost"}


def crear_remito(items=1, **datos):
    remito = Remito.objects.create(sucursal=datos.pop("sucursal", None) or t.crear_sucursal(), **datos)
    for n in range(items):
        DetalleRemito.objects.create(
            remito=remito, descripcion=f"Cable {n}", cantidad=Decimal("2"),
            precio_unitario=Decimal("10.50"),
        )
    return remito


def presupuesto_aprobado(cantidad="10"):
    _crear_zona(provincia="Chaco")
    presupuesto = _crear_presupuesto(codigo_wo="55")
    DetallePresupuestoTelecom.objects.create(
        presupuesto=presupuesto,
        concepto=_crear_concepto(TipoConcepto.MANO_DE_OBRA, nombre="Instalar"),
    )
    DetallePresupuestoTelecom.objects.create(
        presupuesto=presupuesto,
        concepto=_crear_concepto(TipoConcepto.MATERIAL, precio="2.50", nombre="Cable UTP"),
        cantidad=Decimal(cantidad),
    )
    PresupuestoTelecom.objects.filter(pk=presupuesto.pk).update(
        estado=EstadoPresupuestoTelecomChoices.APROBADO,
    )
    presupuesto.refresh_from_db()
    return presupuesto


@override_settings(REMITO_APP_HABILITADA=True)
class CircuitoTests(TestCase):

    def setUp(self):
        self.usuario = t.crear_usuario(superusuario=True)

    @override_settings(REMITO_PUNTO_VENTA=2, REMITO_NUMERO_INICIAL=100)
    def test_numero_correlativo_solo_al_emitir(self):
        """La vista previa no gasta números y un anulado conserva el suyo."""

        borrador, primero, segundo = crear_remito(), crear_remito(), crear_remito()
        generar_pdf_remito(borrador, self.usuario)
        borrador.refresh_from_db()
        self.assertIsNone(borrador.numero)

        primero = emitir_remito(remito=primero, usuario=self.usuario)
        self.assertEqual(primero.numero_completo, "0002-00000100")

        anulado = anular_remito(remito=primero, usuario=self.usuario, motivo="Error")
        self.assertEqual(anulado.numero_completo, "0002-00000100")

        segundo = emitir_remito(remito=segundo, usuario=self.usuario)
        self.assertEqual(segundo.numero_completo, "0002-00000101")

    def test_no_repite_numeros_del_pdf_de_telecom(self):
        from django.conf import settings

        self.assertNotEqual(settings.REMITO_PUNTO_VENTA, settings.TELECOM_REMITO_PUNTO_VENTA)

    def test_emitir_exige_items_y_borrador(self):
        with self.assertRaises(ValidationError):
            emitir_remito(remito=crear_remito(items=0), usuario=self.usuario)

        remito = emitir_remito(remito=crear_remito(), usuario=self.usuario)
        with self.assertRaises(ValidationError):
            emitir_remito(remito=remito, usuario=self.usuario)

    def test_emitido_no_se_modifica(self):
        remito = emitir_remito(remito=crear_remito(), usuario=self.usuario)

        with self.assertRaises(ValidationError):
            remito.full_clean()
        with self.assertRaises(ValidationError):
            DetalleRemito(remito=remito, descripcion="Otro").full_clean()

    def test_anular_exige_motivo(self):
        with self.assertRaises(ValidationError):
            anular_remito(remito=crear_remito(), usuario=self.usuario, motivo="  ")

    def test_item_sin_descripcion_toma_la_del_catalogo(self):
        remito = crear_remito(items=0)
        detalle = DetalleRemito(remito=remito, item_catalogo=t.crear_item(nombre="Cámara IP"))
        detalle.full_clean()
        self.assertEqual(detalle.descripcion, "Cámara IP")

        with self.assertRaises(ValidationError):
            DetalleRemito(remito=remito).full_clean()


@override_settings(REMITO_APP_HABILITADA=True)
class DesdeTelecomTests(TestCase):

    def test_copia_solo_los_materiales(self):
        presupuesto = presupuesto_aprobado()
        remito = crear_remito_desde(presupuesto)

        detalle = remito.detalles.get()
        self.assertEqual(remito.presupuesto_telecom, presupuesto)
        self.assertEqual(remito.sucursal, presupuesto.sucursal)
        self.assertEqual(remito.referencia, "Instalación (WO 55)")
        self.assertEqual(
            (detalle.descripcion, detalle.cantidad, detalle.moneda, detalle.precio_unitario),
            ("Cable UTP", Decimal("10"), "USD", Decimal("2.50")),
        )
        # El presupuesto no toma número de remito por esto.
        presupuesto.refresh_from_db()
        self.assertIsNone(presupuesto.remito_numero)

    def test_entrega_parcial(self):
        """El siguiente remito trae lo que falta; lo anulado vuelve a faltar."""

        presupuesto = presupuesto_aprobado("10")
        primero = crear_remito_desde(presupuesto)
        primero.detalles.update(cantidad=Decimal("4"))

        segundo = crear_remito_desde(presupuesto)
        self.assertEqual(segundo.detalles.get().cantidad, Decimal("6"))

        with self.assertRaises(ValidationError):
            crear_remito_desde(presupuesto)

        anular_remito(remito=primero, usuario=t.crear_usuario(), motivo="No se entregó")
        self.assertEqual(
            crear_remito_desde(presupuesto).detalles.get().cantidad, Decimal("4"),
        )

    def test_exige_presupuesto_aprobado(self):
        presupuesto = presupuesto_aprobado()
        PresupuestoTelecom.objects.update(estado=EstadoPresupuestoTelecomChoices.BORRADOR)

        with self.assertRaises(ValidationError):
            crear_remito_desde(presupuesto)


@override_settings(REMITO_APP_HABILITADA=True)
class DesdeProyectoTests(TestCase):

    def test_copia_lo_que_se_entrega(self):
        proyecto = t.crear_proyecto(estado=EstadoProyectoChoices.APROBADO)
        t.crear_detalle(
            proyecto, t.crear_item(nombre="Cámara", precio_venta="100.00", costo="60.00"),
            cantidad="2", descuento_importe=Decimal("20.00"),
        )
        t.crear_detalle(proyecto, t.crear_item(tipo="MANO_OBRA"))

        remito = crear_remito_desde(proyecto)
        detalle = remito.detalles.get()

        self.assertEqual(detalle.descripcion, "Cámara")
        self.assertEqual(detalle.moneda, proyecto.moneda)
        # Precio de venta con el descuento repartido.
        self.assertEqual(detalle.precio_unitario, Decimal("90.00"))

    def test_exige_proyecto_aprobado(self):
        proyecto = t.crear_proyecto()
        t.crear_detalle(proyecto)

        with self.assertRaises(ValidationError):
            crear_remito_desde(proyecto)

    def test_la_sucursal_es_la_del_proyecto(self):
        proyecto = t.crear_proyecto()
        remito = Remito(sucursal=t.crear_sucursal(), proyecto=proyecto)

        with self.assertRaises(ValidationError):
            remito.full_clean(exclude=["codigo"])


@override_settings(REMITO_APP_HABILITADA=True)
class PdfTests(TestCase):

    def setUp(self):
        self.usuario = t.crear_usuario(superusuario=True)

    def test_precios_segun_el_remito(self):
        for mostrar in (False, True):
            with self.subTest(mostrar=mostrar):
                remito = crear_remito(mostrar_precios=mostrar)
                documento = armar_documento(remito, self.usuario)
                self.assertEqual(documento.mostrar_precios, mostrar)
                self.assertEqual(documento.mostrar_totales, mostrar)
                self.assertTrue(documento.recibi_conforme)
                self.assertTrue(generar_pdf_remito(remito)[0].startswith(b"%PDF"))

    def test_monedas_por_separado(self):
        remito = crear_remito()
        DetalleRemito.objects.create(
            remito=remito, descripcion="X", moneda="USD", precio_unitario=Decimal("5"),
        )
        self.assertEqual(
            armar_documento(remito).bloques[0].totales,
            [("Total ARS", "21,00"), ("Total USD", "5,00")],
        )

    def test_leyenda_por_estado(self):
        remito = crear_remito()
        self.assertIn("BORRADOR", armar_documento(remito).leyenda)
        remito = emitir_remito(remito=remito, usuario=self.usuario)
        self.assertEqual(armar_documento(remito).leyenda, "")
        remito = anular_remito(remito=remito, usuario=self.usuario, motivo="Error")
        self.assertEqual(armar_documento(remito).leyenda, "ANULADO")
        self.assertTrue(generar_pdf_remito(remito)[0].startswith(b"%PDF"))

    def test_emitido_conserva_textos_y_firma(self):
        """No cambia aunque se edite el cliente ni según quién lo baje."""

        remito = emitir_remito(remito=crear_remito(), usuario=self.usuario)
        antes = armar_documento(remito, self.usuario)

        cliente = remito.sucursal.cuenta_cliente
        cliente.razon_social = "Otra razón social"
        cliente.save()
        remito = Remito.objects.get(pk=remito.pk)
        despues = armar_documento(remito, t.crear_usuario())

        self.assertEqual(despues.destino, antes.destino)
        self.assertEqual(despues.firma, antes.firma)


@override_settings(REMITO_APP_HABILITADA=True)
class AdminTests(TestCase):

    def setUp(self):
        self.usuario = t.crear_usuario(superusuario=True)
        self.client.force_login(self.usuario)

    def _get(self, nombre, *args):
        return self.client.get(reverse(f"admin:{nombre}", args=args), **HOST)

    def _post(self, nombre, *args, datos=None):
        return self.client.post(reverse(f"admin:{nombre}", args=args), datos or {}, **HOST)

    def test_alta_suelta_con_items(self):
        sucursal = t.crear_sucursal()
        respuesta = self._post("remito_remito_add", datos={
            "fecha": "2026-12-21",
            "sucursal": sucursal.pk,
            "domicilio_entrega": "",
            "referencia": "Entrega",
            "observaciones": "",
            "detalles-TOTAL_FORMS": "1",
            "detalles-INITIAL_FORMS": "0",
            "detalles-0-item_catalogo": "",
            "detalles-0-codigo": "",
            "detalles-0-descripcion": "Gabinete",
            "detalles-0-cantidad": "3",
            "detalles-0-unidad": "UN",
            "detalles-0-moneda": "ARS",
            "detalles-0-precio_unitario": "0",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Remito.objects.get().detalles.get().descripcion, "Gabinete")

    def test_ficha_listado_y_circuito(self):
        remito = crear_remito()
        self.assertContains(self._get("remito_remito_change", remito.pk), "Emitir")

        self._post("remito_remito_circuito", remito.pk, "emitir")
        remito.refresh_from_db()
        self.assertEqual(remito.estado, Estado.EMITIDO)

        ficha = self._get("remito_remito_change", remito.pk)
        self.assertContains(ficha, "Anular")
        self.assertNotContains(ficha, 'name="_save"')
        self.assertContains(self._get("remito_remito_changelist"), remito.numero_completo)
        self.assertEqual(
            self._get("remito_remito_pdf", remito.pk)["Content-Type"], "application/pdf",
        )
        # Un número emitido no se puede borrar.
        self.assertEqual(self._get("remito_remito_delete", remito.pk).status_code, 403)

    def test_boton_en_telecom_y_proyecto(self):
        presupuesto = presupuesto_aprobado()
        proyecto = t.crear_proyecto(estado=EstadoProyectoChoices.APROBADO)
        t.crear_detalle(proyecto)

        for nombre, tipo, origen in (
            ("telecom_presupuestotelecom_change", "telecom", presupuesto),
            ("proyecto_proyecto_change", "proyecto", proyecto),
        ):
            with self.subTest(tipo=tipo):
                self.assertContains(self._get(nombre, origen.pk), "Generar remito")
                self._post("remito_remito_desde", tipo, origen.pk)
                self.assertEqual(origen.remitos.count(), 1)

    def test_auditor_no_puede_emitir(self):
        t.crear_roles()
        self.client.force_login(t.crear_usuario(rol=t.ROL_AUDITORES))
        remito = crear_remito()

        self.assertEqual(self._get("remito_remito_pdf", remito.pk).status_code, 200)
        self.assertEqual(
            self._post("remito_remito_circuito", remito.pk, "emitir").status_code, 403,
        )


@override_settings(REMITO_APP_HABILITADA=False)
class AppApagadaTests(TestCase):
    """Por ahora los remitos salen solo del «Remito PDF» de Telecom."""

    def setUp(self):
        self.usuario = t.crear_usuario(superusuario=True)
        self.client.force_login(self.usuario)

    def _get(self, nombre, *args):
        return self.client.get(reverse(f"admin:{nombre}", args=args), **HOST)

    def test_no_se_crean_ni_se_emiten(self):
        with self.assertRaises(ValidationError):
            crear_remito_desde(presupuesto_aprobado())

        remito = crear_remito()
        with self.assertRaises(ValidationError):
            emitir_remito(remito=remito, usuario=self.usuario)

        self.assertEqual(self._get("remito_remito_add").status_code, 403)

    def test_uno_anterior_se_ve_y_se_anula(self):
        remito = crear_remito()

        self.assertEqual(self._get("remito_remito_change", remito.pk).status_code, 200)
        remito = anular_remito(remito=remito, usuario=self.usuario, motivo="Duplicado")
        self.assertEqual(remito.estado, Estado.ANULADO)

    def test_sin_botones_para_generar(self):
        presupuesto = presupuesto_aprobado()
        proyecto = t.crear_proyecto(estado=EstadoProyectoChoices.APROBADO)

        ficha = self._get("telecom_presupuestotelecom_change", presupuesto.pk)
        self.assertContains(ficha, "Remito PDF")
        self.assertNotContains(ficha, "Generar remito")
        self.assertContains(ficha, reverse("admin:remito_remito_changelist"))
        self.assertNotContains(
            self._get("proyecto_proyecto_change", proyecto.pk), "Generar remito",
        )

    def _circuito(self, remito, accion, **datos):
        self.client.post(
            reverse("admin:remito_remito_circuito", args=[remito.pk, accion]), datos, **HOST,
        )
        remito.refresh_from_db()

    def test_remito_de_telecom_en_el_admin(self):
        presupuesto = presupuesto_aprobado()
        self._get("telecom_presupuestotelecom_presupuesto_pdf", presupuesto.pk)
        remito = presupuesto.remitos.get()

        self.assertContains(self._get("remito_remito_changelist"), remito.numero_completo)
        ficha = self._get("remito_remito_change", remito.pk)
        for texto in ("Cable UTP", "Total materiales USD", "Registrar entrega", "generado."):
            self.assertContains(ficha, texto)
        self.assertEqual(self._get("remito_remito_pdf", remito.pk).status_code, 302)

        self._circuito(remito, "novedad", comentario="Sale mañana")
        self._circuito(remito, "entregar", recibido_por="")
        self.assertEqual(remito.estado, Estado.EMITIDO)
        self._circuito(remito, "entregar", recibido_por="Ana Encargada")
        self.assertEqual((remito.estado, remito.recibido_por), (Estado.ENTREGADO, "Ana Encargada"))
        ficha = self._get("remito_remito_change", remito.pk)
        for texto in ("Sale mañana", "Recibió: Ana Encargada", "Deshacer entrega"):
            self.assertContains(ficha, texto)

        # Auditoría consulta sin poder registrar nada.
        t.crear_roles()
        self.client.force_login(t.crear_usuario(rol=t.ROL_AUDITORES))
        ficha = self._get("remito_remito_change", remito.pk)
        self.assertContains(ficha, "Sale mañana")
        self.assertNotContains(ficha, "Registrar novedad")
        self._circuito(remito, "deshacer_entrega")
        self.assertEqual(remito.estado, Estado.ENTREGADO)

    def test_modificar_el_remito(self):
        from apps.common.presupuesto_opciones import cargar_opciones
        from apps.remito.services.telecom import documento_telecom
        from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

        presupuesto = presupuesto_aprobado()
        self._get("telecom_presupuestotelecom_presupuesto_pdf", presupuesto.pk)
        remito = presupuesto.remitos.get()
        url = (
            reverse("admin:telecom_presupuestotelecom_presupuesto_pdf_preparar", args=[presupuesto.pk])
            + "?desde=remito"
        )

        self.assertContains(self._get("remito_remito_change", remito.pk), url)
        pagina = self.client.get(url, **HOST)
        self.assertContains(pagina, "Volver al remito")
        self.assertContains(pagina, 'name="mostrar_membrete"')

        # Lo destildado no viaja en el formulario.
        presupuesto.refresh_from_db()
        actuales = cargar_opciones(presupuesto, contexto_presupuesto(presupuesto))
        datos = {k: v for k, v in actuales.items() if k != "aclaraciones" and v is not False}
        del datos["mostrar_empresa"], datos["mostrar_firma"]
        datos |= {
            "fecha": "2026-11-05", "destino": "Otro destino\r\nCalle 1",
            "mostrar_recibi_conforme": "on", "accion": "guardar",
            "aclaraciones-TOTAL_FORMS": "0", "aclaraciones-INITIAL_FORMS": "0",
        }
        self.assertRedirects(self.client.post(url, datos, **HOST), url, fetch_redirect_response=False)

        remito.refresh_from_db()
        self.assertEqual(str(remito.fecha), "2026-11-05")
        doc = documento_telecom(remito)
        self.assertEqual(
            (doc.mostrar_empresa, doc.mostrar_datos_fiscales, doc.recibi_conforme, doc.firma),
            (False, True, True, None),
        )
        novedad = remito.seguimientos.get().comentario
        for texto in ("Fecha", "Destino", "Encabezado: empresa", "Firma de quien emite"):
            self.assertIn(texto, novedad)
        self.assertNotIn("Origen", novedad)
        self.assertContains(self._get("remito_remito_change", remito.pk), "Otro destino")
        self.assertEqual(
            self._get("telecom_presupuestotelecom_presupuesto_pdf", presupuesto.pk).status_code, 200,
        )

        # Guardar sin cambios no suma novedades; auditoría no ve el botón.
        self.client.post(url, datos, **HOST)
        self.assertEqual(remito.seguimientos.count(), 1)
        t.crear_roles()
        self.client.force_login(t.crear_usuario(rol=t.ROL_AUDITORES))
        self.assertNotContains(self._get("remito_remito_change", remito.pk), "Modificar remito")

    def test_diseno_base_en_el_admin(self):
        from apps.remito.services.diseno import datos_diseno

        url = reverse("admin:remito_remito_diseno")
        self.assertContains(self._get("remito_remito_changelist"), url)
        self.assertContains(self.client.get(url, **HOST), 'name="mostrar_membrete"')

        npas = {
            campo.name: campo.value()
            for campo in self.client.get(url, **HOST).context["form"].campos_npa
        }
        previa = self.client.post(url, {**npas, "empresa": "X", "accion": "vista_previa"}, **HOST)
        self.assertEqual(previa["Content-Type"], "application/pdf")
        self.assertEqual(datos_diseno(), {})

        self.client.post(url, {**npas, "empresa": "Star Norte", "accion": "guardar"}, **HOST)
        self.assertEqual(datos_diseno()["empresa"], "Star Norte")
        self.assertFalse(datos_diseno()["mostrar_firma"])
        self.assertContains(self.client.get(url, **HOST), "Volver al original")

        t.crear_roles()
        self.client.force_login(t.crear_usuario(rol=t.ROL_AUDITORES))
        self.assertNotContains(self._get("remito_remito_changelist"), url)
        self.assertEqual(self.client.get(url, **HOST).status_code, 403)
