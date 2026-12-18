"""
Etapa 3 del portal: proyectos (listado, ficha, flujo
comercial, ítems del presupuesto y PDF) según el rol.
"""

from decimal import Decimal

from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoOrdenTrabajoChoices as EstadoOT,
    EstadoProyectoChoices as EstadoProyecto,
    RespuestaClienteProyectoChoices as Respuesta,
)
from apps.orden_trabajo.models import OrdenTrabajo
from apps.proyecto.models import Proyecto
from apps.proyecto.services.estado import (
    planificar_proyecto,
    registrar_aceptacion_proyecto,
    registrar_envio_proyecto,
    registrar_recepcion_proyecto,
)
from apps.proyecto.services.detalle import crear_detalle_proyecto

from .test_operacion import OperacionTestCase


class ProyectoTestCase(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.item = t.crear_item(precio_venta="100.00", costo="60.00", nombre="Cámara domo")
        cls.otro_item = t.crear_item(precio_venta="50.00", costo="20.00", nombre="Fuente 12V")

        cls.proyecto = t.crear_proyecto(
            nombre="CCTV depósito", responsable=cls.gerente, creado_por=cls.creador,
        )
        # Con el servicio, que calcula importes y totales.
        cls.detalle = crear_detalle_proyecto(
            proyecto=cls.proyecto, item_catalogo=cls.item, cantidad=Decimal("2"),
        )

    def accion(self, proyecto, clave, datos=None):
        return self.post("portal:proyecto_accion", proyecto.pk, clave, datos=datos)

    def refrescar(self, proyecto=None):
        proyecto = proyecto or self.proyecto
        proyecto.refresh_from_db()
        return proyecto

    def llevar_hasta_aprobado(self, proyecto):
        hoy = timezone.localdate()
        registrar_recepcion_proyecto(proyecto=proyecto, usuario=self.gerente)
        planificar_proyecto(proyecto=proyecto, fecha_planificada=hoy)
        registrar_envio_proyecto(proyecto=proyecto, usuario=self.gerente)
        registrar_aceptacion_proyecto(proyecto=proyecto, usuario=self.gerente)
        return self.refrescar(proyecto)


# ======================================================
# LISTADO Y FICHA
# ======================================================

class ListadoFichaTests(ProyectoTestCase):

    def test_gerencia_ve_listado_con_importes(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:proyecto_lista")

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(self.proyecto, respuesta.context["proyectos"])
        self.assertTrue(respuesta.context["ver_importes"])
        self.assertContains(respuesta, "Nuevo proyecto")

    def test_creador_no_ve_importes(self):
        self.entrar(self.creador)

        lista = self.get("portal:proyecto_lista")
        self.assertFalse(lista.context["ver_importes"])
        self.assertContains(lista, "Nuevo proyecto")

        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)
        self.assertFalse(ficha.context["ver_importes"])
        self.assertIsNone(ficha.context["margen"])
        self.assertNotContains(ficha, "Margen estimado")
        self.assertNotContains(ficha, "Ver PDF")
        self.assertContains(ficha, "Cámara domo")

    def test_ficha_de_gerencia_con_totales_y_margen(self):
        self.entrar(self.gerente)
        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)

        # 2 × 100 de venta, 2 × 60 de costo.
        self.assertEqual(ficha.context["margen"], Decimal("80.00"))
        self.assertContains(ficha, "Margen estimado")
        self.assertContains(ficha, "Ver PDF")

    def test_auditor_ve_pero_no_edita(self):
        self.entrar(self.auditor)
        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)

        self.assertEqual(ficha.status_code, 200)
        self.assertEqual(ficha.context["acciones"], [])
        self.assertFalse(ficha.context["editar_datos"])
        self.assertFalse(ficha.context["editar_items"])
        self.assertNotContains(self.get("portal:proyecto_lista"), "Nuevo proyecto")

    def test_tecnico_solo_ve_proyectos_de_sus_ot(self):
        propio = t.crear_proyecto(nombre="Proyecto de mi OT")
        OrdenTrabajo.objects.filter(pk=self.ot.pk).update(proyecto=propio)

        self.entrar(self.tecnico)
        proyectos = list(self.get("portal:proyecto_lista").context["proyectos"])

        self.assertEqual(proyectos, [propio])
        self.assertEqual(self.get("portal:proyecto_detalle", self.proyecto.pk).status_code, 404)

    def test_filtro_por_estado_y_busqueda(self):
        cerrado = t.crear_proyecto(nombre="Viejo", estado=EstadoProyecto.FINALIZADO)

        self.entrar(self.gerente)
        en_curso = self.get("portal:proyecto_lista").context["proyectos"]
        self.assertNotIn(cerrado, en_curso)

        todos = self.get("portal:proyecto_lista", estado="todas").context["proyectos"]
        self.assertIn(cerrado, todos)

        buscados = self.get("portal:proyecto_lista", estado="todas", q="depósito")
        self.assertEqual(list(buscados.context["proyectos"]), [self.proyecto])

    def test_alerta_esperando_respuesta(self):
        hoy = timezone.localdate()
        registrar_recepcion_proyecto(proyecto=self.proyecto, usuario=self.gerente)
        planificar_proyecto(proyecto=self.proyecto, fecha_planificada=hoy)
        registrar_envio_proyecto(proyecto=self.proyecto, usuario=self.gerente)

        self.entrar(self.gerente)
        alertas = self.get("portal:inicio").context["alertas"]
        alerta = next(a for a in alertas if a["titulo"].startswith("Proyectos"))
        self.assertEqual(alerta["url"], "/app/proyectos/?alerta=esperando_respuesta")

        lista = self.get("portal:proyecto_lista", alerta="esperando_respuesta")
        self.assertEqual(list(lista.context["proyectos"]), [self.proyecto])
        self.assertContains(lista, "Quitar filtro")


# ======================================================
# PDF
# ======================================================

class PresupuestoPdfTests(ProyectoTestCase):

    def test_gerencia_descarga_el_pdf(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:proyecto_presupuesto", self.proyecto.pk)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertTrue(respuesta.content.startswith(b"%PDF"))

    def test_sin_importes_no_hay_pdf(self):
        self.entrar(self.creador)
        respuesta = self.get("portal:proyecto_presupuesto", self.proyecto.pk)
        self.assertEqual(respuesta.status_code, 404)


# ======================================================
# FLUJO COMERCIAL
# ======================================================

class FlujoTests(ProyectoTestCase):

    def test_flujo_completo_hasta_generar_ot(self):
        hoy = timezone.localdate().isoformat()
        self.entrar(self.gerente)

        self.accion(self.proyecto, "recepcion")
        self.assertTrue(self.refrescar().usuario_recepcion_solicitud_id)

        self.accion(self.proyecto, "planificar", {"planificar-fecha_planificada": hoy})
        self.assertEqual(self.refrescar().estado, EstadoProyecto.PLANIFICADO)

        self.accion(self.proyecto, "envio")
        self.assertEqual(self.refrescar().estado, EstadoProyecto.PENDIENTE_APROBACION)

        self.accion(self.proyecto, "aceptacion")
        proyecto = self.refrescar()
        self.assertEqual(proyecto.estado, EstadoProyecto.APROBADO)
        self.assertEqual(proyecto.respuesta_cliente, Respuesta.ACEPTADO)

        # Sin tipo no se genera: hay que elegirlo.
        self.accion(self.proyecto, "generar_ot", {})
        self.assertFalse(OrdenTrabajo.objects.filter(proyecto=self.proyecto).exists())

        respuesta = self.accion(self.proyecto, "generar_ot", {"generar_ot-tipo": "MANTENIMIENTO"})
        self.assertRedirects(
            respuesta, f"/app/proyectos/{self.proyecto.pk}/", fetch_redirect_response=False,
        )

        orden = OrdenTrabajo.objects.get(proyecto=self.proyecto)
        self.assertEqual(orden.estado, EstadoOT.BORRADOR)
        self.assertEqual(orden.tipo, "MANTENIMIENTO")

        # La OT nueva aparece en la ficha y en el listado de OT abiertas.
        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)
        self.assertIn(orden, ficha.context["ordenes"])
        self.assertIn(orden, self.get("portal:ot_lista").context["ordenes"])

    def test_planificar_sin_fecha_muestra_error(self):
        self.entrar(self.gerente)
        self.accion(self.proyecto, "recepcion")

        respuesta = self.accion(self.proyecto, "planificar", {})

        self.assertEqual(self.refrescar().estado, EstadoProyecto.BORRADOR)
        self.assertTrue(any("Fecha planificada" in m for m in self.mensajes(respuesta)))

    def test_rechazo(self):
        hoy = timezone.localdate()
        registrar_recepcion_proyecto(proyecto=self.proyecto, usuario=self.gerente)
        planificar_proyecto(proyecto=self.proyecto, fecha_planificada=hoy)
        registrar_envio_proyecto(proyecto=self.proyecto, usuario=self.gerente)

        self.entrar(self.creador)
        self.accion(self.proyecto, "rechazo")

        self.assertEqual(self.refrescar().respuesta_cliente, Respuesta.RECHAZADO)

    def test_rechazo_recotizar_y_cancelar(self):
        hoy = timezone.localdate()
        registrar_recepcion_proyecto(proyecto=self.proyecto, usuario=self.gerente)
        planificar_proyecto(proyecto=self.proyecto, fecha_planificada=hoy)
        registrar_envio_proyecto(proyecto=self.proyecto, usuario=self.gerente)
        self.entrar(self.gerente)
        self.accion(self.proyecto, "rechazo")

        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)
        claves = [a["accion"].clave for a in ficha.context["acciones"]]
        self.assertIn("recotizar", claves)
        self.assertIn("cancelar", claves)
        self.assertContains(ficha, "rechazó el presupuesto")

        self.accion(self.proyecto, "recotizar")
        self.assertEqual(self.refrescar().estado, EstadoProyecto.PLANIFICADO)

        # Cancelar exige motivo.
        self.accion(self.proyecto, "cancelar", {})
        self.assertEqual(self.refrescar().estado, EstadoProyecto.PLANIFICADO)
        self.accion(self.proyecto, "cancelar", {"cancelar-motivo": "El cliente desistió"})
        proyecto = self.refrescar()
        self.assertEqual(proyecto.estado, EstadoProyecto.CANCELADO)
        self.assertContains(self.get("portal:proyecto_detalle", proyecto.pk), "El cliente desistió")

    def test_generar_ot_sugiere_tipo(self):
        self.llevar_hasta_aprobado(self.proyecto)
        self.entrar(self.gerente)
        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)
        accion = next(a for a in ficha.context["acciones"] if a["accion"].clave == "generar_ot")
        # El proyecto no tiene dispositivos: no sugiere instalación.
        self.assertEqual(accion["form"]["tipo"].value(), "")

    def test_auditor_no_ejecuta_acciones(self):
        self.entrar(self.auditor)
        respuesta = self.accion(self.proyecto, "recepcion")

        self.assertIsNone(self.refrescar().usuario_recepcion_solicitud_id)
        self.assertTrue(any("No se puede" in m for m in self.mensajes(respuesta)))

    def test_accion_desconocida_es_404(self):
        self.entrar(self.gerente)
        self.assertEqual(self.accion(self.proyecto, "inventada").status_code, 404)


# ======================================================
# ALTA Y EDICIÓN
# ======================================================

class AltaEdicionTests(ProyectoTestCase):

    def _datos(self, **extra):
        datos = {
            "sucursal": self.proyecto.sucursal.pk,
            "nombre": "Alarma oficina central",
            "descripcion": "",
            "responsable": self.creador.pk,
            "prioridad": "NORMAL",
            "moneda": "ARS",
            "fecha_creacion": timezone.localdate().isoformat(),
            "observaciones": "",
        }
        datos.update(extra)
        return datos

    def test_creador_crea_un_proyecto(self):
        self.entrar(self.creador)

        formulario = self.get("portal:proyecto_nuevo")
        self.assertEqual(formulario.context["form"].initial["responsable"], self.creador.pk)

        respuesta = self.post("portal:proyecto_nuevo", datos=self._datos())

        proyecto = Proyecto.objects.get(nombre="Alarma oficina central")
        self.assertRedirects(
            respuesta, f"/app/proyectos/{proyecto.pk}/", fetch_redirect_response=False,
        )
        self.assertEqual(proyecto.estado, EstadoProyecto.BORRADOR)
        self.assertEqual(proyecto.creado_por, self.creador)

    def test_sin_permiso_no_se_crea(self):
        for usuario in (self.auditor, self.tecnico):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertEqual(self.get("portal:proyecto_nuevo").status_code, 403)
                self.post("portal:proyecto_nuevo", datos=self._datos(nombre="No va"))

        self.assertFalse(Proyecto.objects.filter(nombre="No va").exists())

    def test_responsable_solo_usuarios_internos(self):
        cliente = t.crear_usuario(rol=t.ROL_USUARIOS_CLIENTE)

        self.entrar(self.gerente)
        respuesta = self.post("portal:proyecto_nuevo", datos=self._datos(responsable=cliente.pk))

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("responsable", respuesta.context["form"].errors)

    def test_editar_datos(self):
        self.entrar(self.gerente)
        self.post(
            "portal:proyecto_editar",
            self.proyecto.pk,
            datos=self._datos(nombre="CCTV depósito norte", responsable=self.gerente.pk),
        )
        self.assertEqual(self.refrescar().nombre, "CCTV depósito norte")

    def test_auditor_no_edita_datos(self):
        self.entrar(self.auditor)
        respuesta = self.post(
            "portal:proyecto_editar", self.proyecto.pk, datos=self._datos(nombre="Cambiado"),
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.refrescar().nombre, "CCTV depósito")

    def test_proyecto_cerrado_no_se_edita(self):
        Proyecto.objects.filter(pk=self.proyecto.pk).update(estado=EstadoProyecto.FINALIZADO)

        self.entrar(self.gerente)
        self.assertEqual(self.get("portal:proyecto_editar", self.proyecto.pk).status_code, 302)


# ======================================================
# ÍTEMS DEL PRESUPUESTO
# ======================================================

class ItemsTests(ProyectoTestCase):

    def test_gerencia_agrega_con_precio_propio(self):
        self.entrar(self.gerente)
        self.post(
            "portal:proyecto_item_nuevo",
            self.proyecto.pk,
            datos={"item_catalogo": self.otro_item.pk, "cantidad": "3", "precio_unitario": "45"},
        )

        nuevo = self.proyecto.detalles.get(item_catalogo=self.otro_item)
        self.assertEqual(nuevo.precio_unitario, Decimal("45.00"))
        self.assertEqual(nuevo.descripcion, "Fuente 12V")
        # 2 × 100 + 3 × 45
        self.assertEqual(self.refrescar().total, Decimal("335.00"))

    def test_creador_agrega_con_precio_de_lista(self):
        self.entrar(self.creador)

        formulario = self.get("portal:proyecto_item_nuevo", self.proyecto.pk).context["form"]
        self.assertNotIn("precio_unitario", formulario.fields)

        self.post(
            "portal:proyecto_item_nuevo",
            self.proyecto.pk,
            # Un precio enviado igual se ignora: no tiene ese campo.
            datos={"item_catalogo": self.otro_item.pk, "cantidad": "1", "precio_unitario": "1"},
        )

        nuevo = self.proyecto.detalles.get(item_catalogo=self.otro_item)
        self.assertEqual(nuevo.precio_unitario, Decimal("50.00"))

    def test_editar_cantidad(self):
        self.entrar(self.gerente)
        self.post(
            "portal:proyecto_item",
            self.proyecto.pk,
            self.detalle.pk,
            datos={
                "item_catalogo": self.item.pk,
                "cantidad": "5",
                "precio_unitario": "100",
                "descripcion": self.detalle.descripcion,
            },
        )

        self.detalle.refresh_from_db()
        self.assertEqual(self.detalle.cantidad, Decimal("5.00"))
        self.assertEqual(self.refrescar().total, Decimal("500.00"))

    def test_cambiar_de_item_toma_su_precio(self):
        self.entrar(self.creador)
        self.post(
            "portal:proyecto_item",
            self.proyecto.pk,
            self.detalle.pk,
            datos={
                "item_catalogo": self.otro_item.pk,
                "cantidad": "2",
                "descripcion": self.detalle.descripcion,
            },
        )

        self.detalle.refresh_from_db()
        self.assertEqual(self.detalle.item_catalogo, self.otro_item)
        self.assertEqual(self.detalle.precio_unitario, Decimal("50.00"))
        self.assertEqual(self.detalle.descripcion, "Fuente 12V")

    def test_quitar_item(self):
        self.entrar(self.gerente)
        self.post("portal:proyecto_item_quitar", self.proyecto.pk, self.detalle.pk)

        self.assertFalse(self.proyecto.detalles.exists())
        self.assertEqual(self.refrescar().total, Decimal("0.00"))

    def test_aprobado_los_items_quedan_fijos(self):
        self.llevar_hasta_aprobado(self.proyecto)

        self.entrar(self.gerente)
        self.assertEqual(self.get("portal:proyecto_item_nuevo", self.proyecto.pk).status_code, 302)
        self.post("portal:proyecto_item_quitar", self.proyecto.pk, self.detalle.pk)

        self.assertTrue(self.proyecto.detalles.filter(pk=self.detalle.pk).exists())
        self.assertFalse(
            self.get("portal:proyecto_detalle", self.proyecto.pk).context["editar_items"],
        )

    def test_auditor_no_toca_items(self):
        self.entrar(self.auditor)
        self.post("portal:proyecto_item_quitar", self.proyecto.pk, self.detalle.pk)
        self.assertTrue(self.proyecto.detalles.filter(pk=self.detalle.pk).exists())

    def test_item_de_otro_proyecto_es_404(self):
        ajeno = t.crear_detalle(item=self.item)

        self.entrar(self.gerente)
        respuesta = self.get("portal:proyecto_item", self.proyecto.pk, ajeno.pk)
        self.assertEqual(respuesta.status_code, 404)


class ItemDinamicoTests(ProyectoTestCase):
    """El precio de lista solo viaja a la página de quien ve importes."""

    def _datos_item(self, usuario):
        import json

        self.entrar(usuario)
        form = self.get("portal:proyecto_item_nuevo", self.proyecto.pk).context["form"]
        return form, json.loads(form.fields["item_catalogo"].widget.attrs["data-autocompletar"])

    def test_gerente_recibe_precio_y_calculo(self):
        form, datos = self._datos_item(self.gerente)
        uno = next(iter(datos.values()))

        self.assertIn("precio_unitario", uno["campos"])
        self.assertIn("Precio de lista", uno["info"])
        self.assertEqual(form.fields["cantidad"].widget.attrs["data-calculo"], "item")

    def test_creador_no_recibe_precios(self):
        form, datos = self._datos_item(self.creador)
        uno = next(iter(datos.values()))

        self.assertNotIn("precio_unitario", uno["campos"])
        self.assertNotIn("Precio", uno["info"])
        self.assertNotIn("data-calculo", form.fields["cantidad"].widget.attrs)
