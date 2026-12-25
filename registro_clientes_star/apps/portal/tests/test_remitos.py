"""Remitos en el portal: permisos, alta, ítems, circuito y PDF."""

from decimal import Decimal

from django.test import override_settings
from django.urls import reverse

from apps.common import testing as t
from apps.common.choices import EstadoProyectoChoices, EstadoRemitoChoices as Estado
from apps.remito.models import Remito
from apps.remito.tests.test_remito import crear_remito, presupuesto_aprobado
from apps.telecom.tests import _crear_presupuesto

from .test_operacion import OperacionTestCase


@override_settings(REMITO_APP_HABILITADA=True)
class RemitosPortalTests(OperacionTestCase):

    def test_acceso_por_rol(self):
        remito = crear_remito()
        for usuario, ve in (
            (self.gerente, True), (self.auditor, True),
            (self.creador, False), (self.tecnico, False),
        ):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertEqual(
                    'href="/app/remitos/"' in self.get("portal:inicio").content.decode(), ve,
                )
                for nombre, args in (
                    ("remito_lista", ()), ("remito_detalle", (remito.pk,)),
                    ("remito_pdf", (remito.pk,)),
                ):
                    self.assertEqual(self.get(f"portal:{nombre}", *args).status_code == 200, ve)

    def test_auditor_solo_consulta(self):
        remito = crear_remito()
        presupuesto = presupuesto_aprobado()
        self.entrar(self.auditor)

        self.assertEqual(self.get("portal:remito_detalle", remito.pk).context["acciones"], [])
        self.assertEqual(self.get("portal:remito_nuevo").status_code, 403)
        self.post("portal:remito_accion", remito.pk, "emitir")
        self.post("portal:remito_item_quitar", remito.pk, remito.detalles.get().pk)
        self.post("portal:remito_desde", "telecom", presupuesto.pk)

        remito.refresh_from_db()
        self.assertEqual(remito.estado, Estado.BORRADOR)
        self.assertEqual(remito.detalles.count(), 1)
        self.assertEqual(presupuesto.remitos.count(), 0)

    def test_remito_suelto_de_punta_a_punta(self):
        self.entrar(self.gerente)
        sucursal = t.crear_sucursal()

        self.assertEqual(self.get("portal:remito_nuevo").status_code, 200)
        self.post("portal:remito_nuevo", datos={
            "fecha": "2026-12-21", "sucursal": sucursal.pk, "referencia": "Repuestos",
        })
        remito = Remito.objects.get()
        self.assertFalse(remito.mostrar_precios)

        self.assertEqual(self.get("portal:remito_item_nuevo", remito.pk).status_code, 200)
        self.post("portal:remito_item_nuevo", remito.pk, datos={
            "descripcion": "Fuente 12V", "cantidad": "2", "unidad": "UN",
            "moneda": "ARS", "precio_unitario": "100",
        })
        item = remito.detalles.get()
        self.post("portal:remito_item", remito.pk, item.pk, datos={
            "descripcion": "Fuente 12V", "cantidad": "5", "unidad": "UN",
            "moneda": "ARS", "precio_unitario": "100",
        })
        item.refresh_from_db()
        self.assertEqual(item.cantidad, Decimal("5"))

        self.assertNotContains(self.get("portal:remito_detalle", remito.pk), "ARS")
        self.post("portal:remito_editar", remito.pk, datos={
            "fecha": "2026-12-21", "sucursal": sucursal.pk, "mostrar_precios": "on",
        })
        self.assertContains(self.get("portal:remito_detalle", remito.pk), "ARS")

        self.post("portal:remito_accion", remito.pk, "emitir")
        remito.refresh_from_db()
        self.assertEqual(remito.estado, Estado.EMITIDO)
        self.assertEqual(remito.usuario_emision, self.gerente)

        # Emitido: ya no se toca.
        self.post("portal:remito_item_quitar", remito.pk, item.pk)
        self.assertEqual(self.get("portal:remito_editar", remito.pk).status_code, 302)
        self.assertEqual(remito.detalles.count(), 1)

        self.post("portal:remito_accion", remito.pk, "anular", datos={"anular-motivo": "Error"})
        remito.refresh_from_db()
        self.assertEqual(remito.estado, Estado.ANULADO)
        self.assertContains(self.get("portal:remito_detalle", remito.pk), "Error")

    def test_busqueda_y_csv(self):
        self.entrar(self.gerente)
        remito, otro = crear_remito(referencia="Uno"), crear_remito(referencia="Dos")
        self.post("portal:remito_accion", remito.pk, "emitir")
        remito.refresh_from_db()

        for q in (remito.numero_completo, "Uno"):
            with self.subTest(q=q):
                lista = self.get("portal:remito_lista", q=q)
                self.assertEqual(list(lista.context["remitos"]), [remito])
        # Un guion suelto o un número enorme no rompen la búsqueda.
        for q in ("-", "9" * 30, "1-²"):
            self.assertEqual(self.get("portal:remito_lista", q=q).status_code, 200)

        csv = self.get("portal:remito_lista", formato="csv", estado="EMITIDO")
        texto = b"".join(csv.streaming_content).decode()
        self.assertIn(remito.numero_completo, texto)
        self.assertNotIn(otro.codigo, texto)

    def test_desde_telecom_y_proyecto(self):
        presupuesto = presupuesto_aprobado()
        proyecto = t.crear_proyecto(estado=EstadoProyectoChoices.APROBADO)
        t.crear_detalle(proyecto)
        self.entrar(self.gerente)

        for tipo, origen in (("telecom", presupuesto), ("proyecto", proyecto)):
            with self.subTest(tipo=tipo):
                self.assertContains(self.get(f"portal:{tipo}_detalle", origen.pk), "Generar remito")
                self.post("portal:remito_desde", tipo, origen.pk)
                remito = origen.remitos.get()
                self.assertContains(self.get(f"portal:{tipo}_detalle", origen.pk), remito.codigo)
                self.assertContains(self.get("portal:remito_detalle", remito.pk), origen.codigo)
                self.assertEqual(self.get("portal:remito_editar", remito.pk).status_code, 200)

    def test_creador_no_ve_el_panel_en_el_proyecto(self):
        proyecto = t.crear_proyecto(estado=EstadoProyectoChoices.APROBADO)
        self.entrar(self.creador)
        self.assertNotContains(self.get("portal:proyecto_detalle", proyecto.pk), 'id="remitos"')


@override_settings(REMITO_APP_HABILITADA=False)
class RemitosApagadosTests(OperacionTestCase):

    def test_solo_telecom_genera_remitos(self):
        presupuesto = presupuesto_aprobado()
        proyecto = t.crear_proyecto(estado=EstadoProyectoChoices.APROBADO)
        self.entrar(self.gerente)

        self.assertContains(self.get("portal:inicio"), 'href="/app/remitos/"')
        self.assertNotContains(self.get("portal:remito_lista"), "Nuevo remito")
        self.assertEqual(self.get("portal:remito_nuevo").status_code, 403)
        for tipo, origen in (("telecom", presupuesto), ("proyecto", proyecto)):
            with self.subTest(tipo=tipo):
                self.assertNotContains(
                    self.get(f"portal:{tipo}_detalle", origen.pk), "Generar remito",
                )
                self.post("portal:remito_desde", tipo, origen.pk)
        self.assertFalse(Remito.objects.exists())


@override_settings(REMITO_APP_HABILITADA=False)
class RemitosDeTelecomTests(OperacionTestCase):
    """El «Remito PDF» de Telecom deja el remito en el portal."""

    def setUp(self):
        self.presupuesto = presupuesto_aprobado()
        self.entrar(self.gerente)

    def _generar(self):
        self.assertEqual(self.get("portal:telecom_pdf", self.presupuesto.pk).status_code, 200)
        self.presupuesto.refresh_from_db()
        return self.presupuesto.remitos.get()

    def test_se_registra_una_sola_vez(self):
        remito = self._generar()

        self.assertEqual(remito.numero_completo, self.presupuesto.remito)
        self.assertEqual(
            (remito.estado, remito.usuario_emision, remito.sucursal),
            (Estado.EMITIDO, self.gerente, self.presupuesto.sucursal),
        )

        # Volver a generarlo lo pone al día, sin duplicarlo.
        type(self.presupuesto).objects.filter(pk=self.presupuesto.pk).update(codigo_wo="77")
        self.assertIn("77", self._generar().referencia)

    def test_ficha_listado_y_pdf(self):
        remito = self._generar()

        self.assertContains(self.get("portal:remito_lista"), remito.numero_completo)
        ficha = self.get("portal:remito_detalle", remito.pk)
        for texto in ("Instalar", "Cable UTP", "Total materiales USD", self.presupuesto.codigo,
                      f"Remito N° {remito.numero_completo} generado."):
            self.assertContains(ficha, texto)
        self.assertNotContains(ficha, "Anular remito")
        pdf = self.client.get(
            reverse("portal:remito_pdf", args=[remito.pk]), follow=True, HTTP_HOST="localhost",
        )
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn(remito.numero_completo, pdf["Content-Disposition"])

    def test_no_se_anula_por_separado(self):
        remito = self._generar()
        self.post("portal:remito_accion", remito.pk, "anular", datos={"anular-motivo": "Error"})
        remito.refresh_from_db()
        self.assertEqual(remito.estado, Estado.EMITIDO)

    def test_seguimiento(self):
        remito = self._generar()
        self.post("portal:remito_seguimiento", remito.pk, datos={"comentario": "Entregado en obra"})
        self.post("portal:remito_seguimiento", remito.pk, datos={"comentario": "  "})

        self.assertEqual(remito.seguimientos.get().usuario, self.gerente)
        self.assertContains(self.get("portal:remito_detalle", remito.pk), "Entregado en obra")
        self.assertContains(self.get("portal:remito_lista"), "Entregado en obra")

        # Auditoría lo ve pero no carga novedades.
        self.entrar(self.auditor)
        ficha = self.get("portal:remito_detalle", remito.pk)
        self.assertContains(ficha, "Entregado en obra")
        self.assertNotContains(ficha, "Registrar novedad")
        self.post("portal:remito_seguimiento", remito.pk, datos={"comentario": "Otra"})
        self.assertEqual(remito.seguimientos.count(), 1)

    def _entregar(self, remito, **datos):
        datos = {"recibido_por": "Ana Encargada", "fecha": "", "observaciones": "", **datos}
        self.post("portal:remito_accion", remito.pk, "entregar",
                  datos={f"entregar-{k}": v for k, v in datos.items()})
        remito.refresh_from_db()

    def test_entrega_y_deshacer(self):
        remito = self._generar()
        ficha = self.get("portal:remito_detalle", remito.pk)
        self.assertContains(ficha, "Registrar entrega")
        self.assertNotContains(ficha, "Firma de quien recibe")

        # Sin nombre o con fecha futura no se registra.
        self._entregar(remito, recibido_por="")
        self._entregar(remito, fecha="2099-01-01T10:00")
        self.assertEqual(remito.estado, Estado.EMITIDO)

        self._entregar(remito, observaciones="Faltó una caja")
        self.assertEqual(
            (remito.estado, remito.recibido_por, remito.usuario_entrega),
            (Estado.ENTREGADO, "Ana Encargada", self.gerente),
        )
        self.assertIsNotNone(remito.fecha_entrega)
        ficha = self.get("portal:remito_detalle", remito.pk)
        for texto in ("Entregado. Recibió: Ana Encargada.", "Faltó una caja", "Deshacer entrega"):
            self.assertContains(ficha, texto)
        self.assertContains(self.get("portal:remito_lista", estado="ENTREGADO"), "Ana Encargada")

        # Generar otra vez el PDF no cambia la entrega.
        self.assertEqual(self._generar().estado, Estado.ENTREGADO)

        self.post("portal:remito_accion", remito.pk, "deshacer_entrega")
        remito.refresh_from_db()
        self.assertEqual(
            (remito.estado, remito.recibido_por, remito.fecha_entrega), (Estado.EMITIDO, "", None),
        )
        self.assertContains(self.get("portal:remito_detalle", remito.pk), "Se deshizo la entrega")

    def test_modificar(self):
        from apps.common.presupuesto_opciones import _config
        from apps.remito.services.telecom import documento_telecom

        remito = self._generar()
        url = reverse("portal:remito_modificar", args=[remito.pk])
        self.assertContains(self.get("portal:remito_detalle", remito.pk), url)
        form = self.get("portal:remito_modificar", remito.pk).context["form"]
        self.assertNotIn("mostrar_aclaraciones", form.fields)

        # Lo destildado no viaja en el formulario.
        datos = {n: v for n in form.fields if (v := form.initial[n]) is not False}
        del datos["mostrar_membrete"], datos["mostrar_firma"]
        datos |= {"fecha": "2026-11-05", "origen": "Depósito central", "accion": "vista_previa"}

        # La vista previa no guarda.
        previa = self.post("portal:remito_modificar", remito.pk, datos=datos)
        self.assertEqual(previa["Content-Type"], "application/pdf")
        self.assertIsNone(_config(self.presupuesto))

        self.post("portal:remito_modificar", remito.pk, datos={**datos, "accion": "guardar", "fecha": ""})
        self.assertIsNone(_config(self.presupuesto))

        self.post("portal:remito_modificar", remito.pk, datos={**datos, "accion": "guardar"})
        remito.refresh_from_db()
        self.assertEqual(str(remito.fecha), "2026-11-05")
        doc = documento_telecom(remito)
        self.assertEqual(
            (doc.origen, doc.mostrar_membrete, doc.mostrar_empresa), ("Depósito central", False, True),
        )
        novedad = remito.seguimientos.get().comentario
        self.assertIn("Origen", novedad)
        self.assertNotIn("Título", novedad)
        self.assertContains(self.get("portal:remito_detalle", remito.pk), "Depósito central")

        self.post("portal:remito_modificar", remito.pk, datos={"accion": "restablecer"})
        self.assertTrue(documento_telecom(remito).mostrar_membrete)

        # Auditoría no puede.
        self.entrar(self.auditor)
        self.assertNotContains(self.get("portal:remito_detalle", remito.pk), "Modificar remito")
        self.post("portal:remito_modificar", remito.pk, datos={**datos, "accion": "guardar"})
        self.assertTrue(documento_telecom(remito).mostrar_membrete)

    def test_diseno_base(self):
        from apps.remito.services.telecom import documento_telecom

        def impreso(remito):
            doc = documento_telecom(Remito.objects.get(pk=remito.pk))
            return doc.empresa, doc.mostrar_membrete, doc.recibi_conforme

        anterior = self._generar()
        original = impreso(anterior)
        self.assertContains(self.get("portal:remito_lista"), "Diseño del remito")

        form = self.get("portal:remito_diseno").context["form"]
        self.assertFalse({"fecha", "origen", "destino", "observaciones"} & set(form.fields))
        datos = {
            n: v for n, c in form.fields.items()
            if (v := form.get_initial_for_field(c, n)) is not False
        }
        del datos["mostrar_membrete"]
        datos |= {"empresa": "Star Norte", "mostrar_recibi_conforme": "on"}

        previa = self.post("portal:remito_diseno", datos={**datos, "accion": "vista_previa"})
        self.assertEqual(previa["Content-Type"], "application/pdf")
        self.assertEqual(self.get("portal:remito_diseno").context["form"].initial["empresa"],
                         form.initial["empresa"])

        self.post("portal:remito_diseno", datos={**datos, "accion": "guardar"})

        # El ya generado no cambia; el nuevo parte de la base.
        self.assertEqual(impreso(anterior), original)
        self.presupuesto = _crear_presupuesto()
        nuevo = self._generar()
        self.assertEqual(impreso(nuevo), ("Star Norte", False, True))
        self.assertEqual(nuevo.seguimientos.count(), 0)

        # Cambiarla otra vez, o volver al original, tampoco lo toca.
        self.post("portal:remito_diseno", datos={"accion": "restablecer"})
        self.assertEqual(impreso(nuevo), ("Star Norte", False, True))
        self.assertEqual(impreso(anterior), original)

        # «Volver al diseño base» en un remito toma la base actual.
        self.post("portal:remito_modificar", nuevo.pk, datos={"accion": "restablecer"})
        self.assertEqual(impreso(nuevo), original)

        # Auditoría no lo cambia.
        self.entrar(self.auditor)
        self.assertNotContains(self.get("portal:remito_lista"), "Diseño del remito")
        self.assertEqual(self.get("portal:remito_diseno").status_code, 403)

    def test_detalle_de_los_items(self):
        from apps.remito.services.telecom import documento_telecom

        remito = self._generar()
        linea = self.presupuesto.detalles.filter(tipo="MATERIAL").first()
        linea.concepto.descripcion = "Incluye accesorios"
        linea.concepto.save()
        linea.nota = "Interna"
        linea.save()

        def bloques():
            return documento_telecom(Remito.objects.get(pk=remito.pk)).bloques

        self.assertEqual([b.mostrar_detalles for b in bloques()], [False, False])
        self.assertContains(
            self.get("portal:remito_modificar", remito.pk), "Detalle de cada ítem: materiales",
        )
        self.post("portal:remito_modificar", remito.pk, datos={
            "fecha": "2026-12-22", "mostrar_items": "on",
            "mostrar_detalle_materiales": "on", "accion": "guardar",
        })
        mano_obra, materiales = bloques()
        self.assertEqual((mano_obra.mostrar_detalles, materiales.mostrar_detalles), (False, True))
        self.assertIn("Incluye accesorios", materiales.detalles)

        # La nota interna, solo si se tilda la suya.
        self.assertFalse(materiales.mostrar_notas_items)
        self.post("portal:remito_modificar", remito.pk, datos={
            "fecha": "2026-12-22", "mostrar_items": "on",
            "mostrar_nota_materiales": "on", "accion": "guardar",
        })
        mano_obra, materiales = bloques()
        self.assertFalse(mano_obra.mostrar_notas_items or materiales.mostrar_detalles)
        self.assertTrue(materiales.mostrar_notas_items)
        self.assertIn("Interna", materiales.notas_items)

    def test_npa_modificable(self):
        from apps.remito.services.telecom import documento_telecom
        from apps.telecom.models import NpaTelecom

        def notas(remito):
            return documento_telecom(Remito.objects.get(pk=remito.pk)).notas

        def enviar(vista, *args, cambios, accion="guardar"):
            form = self.get(f"portal:{vista}", *args).context["form"]
            datos = {
                n: v for n, c in form.fields.items()
                if (v := form.get_initial_for_field(c, n)) is not False
            }
            return self.post(f"portal:{vista}", *args, datos={**datos, **cambios, "accion": accion})

        remito = self._generar()
        originales = notas(remito)
        self.assertEqual(len(originales), 2)
        npa = NpaTelecom.objects.get(tipo="MATERIAL", vigente=True)
        otra = NpaTelecom.objects.get(tipo="MANO_DE_OBRA", vigente=True)
        campo = f"npa_{npa.pk}_numero"

        # Número repetido: no guarda. La vista previa tampoco.
        enviar("remito_diseno", cambios={campo: otra.numero})
        enviar("remito_diseno", cambios={campo: "7600099999"}, accion="vista_previa")
        npa.refresh_from_db()
        self.assertNotEqual(npa.numero, "7600099999")

        # Actualizada: el remito generado conserva la suya.
        enviar("remito_diseno", cambios={campo: "7600099999"})
        npa.refresh_from_db()
        self.assertEqual((npa.numero, npa.vigente), ("7600099999", True))
        self.assertEqual(notas(remito), originales)

        # «Volver al diseño base» toma la nueva; también se corrige a mano.
        self.post("portal:remito_modificar", remito.pk, datos={"accion": "restablecer"})
        self.assertIn("7600099999", " ".join(notas(remito)))
        enviar("remito_modificar", remito.pk, cambios={"npa": "NPA Nro 1: Especial."})
        self.assertEqual(notas(remito), ["NPA Nro 1: Especial."])
        self.assertIn("Listas NPA", remito.seguimientos.first().comentario)
        npa.numero = "7600088888"
        npa.save()
        self.assertEqual(notas(remito), ["NPA Nro 1: Especial."])

    def test_npa_sin_tocar_sigue_a_los_items(self):
        """Guardar otros datos antes de generar no congela las listas."""
        from apps.common import presupuesto_opciones as op
        from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

        contexto = contexto_presupuesto(self.presupuesto)
        opciones = op.opciones_por_defecto(contexto)
        op.guardar_opciones(
            self.presupuesto, {**opciones, "npa": opciones["npa"].replace("\n", "\r\n")},
            self.gerente, contexto,
        )
        self.assertNotIn("npa", op._config(self.presupuesto).datos)

    def test_entrega_no_permitida(self):
        remito = self._generar()
        self.entrar(self.auditor)
        self._entregar(remito)
        self.assertEqual(remito.estado, Estado.EMITIDO)

        type(self.presupuesto).objects.filter(pk=self.presupuesto.pk).update(estado="CANCELADO")
        self.entrar(self.gerente)
        self._entregar(remito)
        self.assertEqual(remito.estado, Estado.EMITIDO)
        self.assertNotContains(self.get("portal:remito_detalle", remito.pk), "Registrar entrega")

    def test_migracion_trae_los_ya_numerados(self):
        from importlib import import_module

        from django.apps import apps

        type(self.presupuesto).objects.filter(pk=self.presupuesto.pk).update(
            remito_punto_venta=1, remito_numero=9,
        )
        registrar = import_module("apps.remito.migrations.0003_remitos_de_telecom").registrar
        registrar(apps, None)
        registrar(apps, None)

        remito = self.presupuesto.remitos.get()
        self.assertEqual((remito.numero_completo, remito.estado), ("0001-00000009", Estado.EMITIDO))
        self.assertTrue(remito.codigo.startswith("REM-"))
        self.assertEqual(self.get("portal:remito_detalle", remito.pk).status_code, 200)
