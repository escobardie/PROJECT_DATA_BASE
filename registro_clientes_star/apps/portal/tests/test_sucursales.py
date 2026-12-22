"""
Etapa 4 del portal: Sucursal 360 y ficha del cliente.
"""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoDispositivoInstaladoChoices as EstadoEquipo,
    EstadoServicioContratadoChoices as EstadoServicio,
    EstadoOrdenTrabajoChoices as EstadoOT,
    TipoOrdenTrabajoChoices,
)
from apps.instalacion.models import InstalacionDispositivo
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.tests.utils import crear_instalacion, crear_ot_servicio

from .test_operacion import OperacionTestCase, crear_dispositivo_catalogo


class SucursalTestCase(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.sucursal = cls.ot.sucursal

        cls.ot_instalacion = crear_ot_servicio(
            tipo=TipoOrdenTrabajoChoices.INSTALACION,
            estado=EstadoOT.EN_PROCESO,
            sucursal=cls.sucursal,
            titulo="CCTV oficina",
        )
        cls.instalacion = crear_instalacion(cls.ot_instalacion)

        cls.equipo = InstalacionDispositivo.objects.create(
            instalacion=cls.instalacion,
            dispositivo=crear_dispositivo_catalogo(),
            ubicacion="Recepción",
            numero_serie="SN-123",
            contrasena_acceso="secreta",
        )
        cls.retirado = InstalacionDispositivo.objects.create(
            instalacion=cls.instalacion,
            dispositivo=crear_dispositivo_catalogo(),
            ubicacion="Pasillo",
            estado=EstadoEquipo.RETIRADO,
        )

        cls.proyecto = t.crear_proyecto(sucursal=cls.sucursal, nombre="Ampliación cámaras")
        cls.otra_sucursal = cls.ot_ajena.sucursal


class ListadoTests(SucursalTestCase):

    def test_gerencia_ve_sucursales_con_conteos(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:sucursal_lista")

        self.assertEqual(respuesta.status_code, 200)
        fila = next(s for s in respuesta.context["sucursales"] if s.pk == self.sucursal.pk)
        self.assertEqual(fila.ot_abiertas, 2)
        self.assertEqual(fila.equipos, 1)  # el retirado no cuenta

    def test_busqueda(self):
        self.entrar(self.auditor)
        respuesta = self.get("portal:sucursal_lista", q=self.sucursal.nombre)
        self.assertEqual([s.pk for s in respuesta.context["sucursales"]], [self.sucursal.pk])

    def test_inactivas_solo_si_se_piden(self):
        inactiva = t.crear_sucursal(nombre="Cerrada", is_active=False)

        self.entrar(self.gerente)
        self.assertNotIn(inactiva, self.get("portal:sucursal_lista").context["sucursales"])
        self.assertIn(
            inactiva, self.get("portal:sucursal_lista", inactivas="1").context["sucursales"],
        )

    def test_creador_no_ve_sucursales(self):
        # El técnico sí las consulta: ver TecnicoConsultaSucursalesTests.
        for usuario in (self.creador,):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)

                self.assertEqual(self.get("portal:sucursal_lista").status_code, 403)
                self.assertEqual(
                    self.get("portal:sucursal_detalle", self.sucursal.pk).status_code, 403,
                )
                etiquetas = [e["etiqueta"] for e in self.get("portal:inicio").context["menu"]]
                self.assertNotIn("Sucursales", etiquetas)


class FichaTests(SucursalTestCase):

    def test_ficha_reune_todo_lo_de_la_sucursal(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:sucursal_detalle", self.sucursal.pk)
        contexto = respuesta.context

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(set(contexto["ordenes"]), {self.ot, self.ot_instalacion})
        self.assertNotIn(self.ot_ajena, contexto["ordenes"])
        self.assertEqual(contexto["ot_abiertas"], 2)
        self.assertEqual(list(contexto["proyectos"]), [self.proyecto])
        self.assertEqual(list(contexto["instalaciones"]), [self.instalacion])
        self.assertEqual(contexto["equipos"], [self.equipo])
        self.assertEqual(contexto["equipos_historicos"], [self.retirado])
        self.assertIn(self.ot.servicio_contratado, contexto["servicios"])

        self.assertContains(respuesta, "SN-123")
        self.assertContains(respuesta, "Retirados, reemplazados o fuera de servicio (1)")

    def test_la_ficha_no_muestra_credenciales(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:sucursal_detalle", self.sucursal.pk)
        self.assertNotContains(respuesta, "secreta")

    def test_link_a_todas_las_ot_de_la_sucursal(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:ot_lista", estado="todas", sucursal=self.sucursal.pk)

        self.assertEqual(set(respuesta.context["ordenes"]), {self.ot, self.ot_instalacion})
        self.assertEqual(respuesta.context["sucursal_filtro"], self.sucursal)
        self.assertContains(respuesta, 'name="sucursal"')

    def test_ficha_de_otra_sucursal_inexistente_es_404(self):
        self.entrar(self.gerente)
        self.assertEqual(self.get("portal:sucursal_detalle", 999999).status_code, 404)


class ClienteTests(SucursalTestCase):

    def test_ficha_del_cliente_con_sus_sucursales(self):
        cliente = self.sucursal.cuenta_cliente
        segunda = t.crear_sucursal(cliente=cliente, nombre="Anexo")

        self.entrar(self.auditor)
        respuesta = self.get("portal:cliente_detalle", cliente.pk)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(set(respuesta.context["sucursales"]), {self.sucursal, segunda})
        self.assertNotIn(self.otra_sucursal, respuesta.context["sucursales"])

    def test_link_al_cliente_desde_la_sucursal(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:sucursal_detalle", self.sucursal.pk)
        self.assertContains(respuesta, f"/app/clientes/{self.sucursal.cuenta_cliente.pk}/")

    def test_tecnico_no_ve_clientes(self):
        self.entrar(self.tecnico)
        respuesta = self.get("portal:cliente_detalle", self.sucursal.cuenta_cliente.pk)
        self.assertIn(respuesta.status_code, (403, 404))


class ClienteListaTests(SucursalTestCase):
    """Menú y listado de clientes."""

    def _ids(self, respuesta):
        return {c.pk for c in respuesta.context["clientes"]}

    def test_menu_solo_para_acceso_global(self):
        for usuario, ve in (
            (self.gerente, True),
            (self.auditor, True),
            (self.creador, False),
            (self.tecnico, False),
        ):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                inicio = self.get("portal:inicio")
                self.assertEqual('href="/app/clientes/"' in inicio.content.decode(), ve)
                lista = self.get("portal:cliente_lista")
                self.assertEqual(lista.status_code == 200, ve)

    def test_listado_con_conteos(self):
        cliente = self.sucursal.cuenta_cliente
        t.crear_sucursal(cliente=cliente, nombre="Anexo")
        t.crear_sucursal(cliente=cliente, nombre="Cerrada", is_active=False)

        self.entrar(self.gerente)
        respuesta = self.get("portal:cliente_lista")

        fila = next(c for c in respuesta.context["clientes"] if c.pk == cliente.pk)
        self.assertEqual(fila.sucursales_activas, 2)
        self.assertEqual(
            fila.ot_abiertas,
            OrdenTrabajo.objects.filter(
                sucursal__cuenta_cliente=cliente, estado__in=(
                    EstadoOT.BORRADOR, EstadoOT.PENDIENTE, EstadoOT.PROGRAMADA,
                    EstadoOT.EN_PROCESO, EstadoOT.PAUSADA,
                ),
            ).count(),
        )
        self.assertEqual(fila.proyectos_en_curso, 1)
        self.assertContains(respuesta, "Nuevo cliente")

    def test_busqueda_y_filtros(self):
        empresa = t.crear_cliente(razon_social="Acme Seguridad SA", cuit="30-71234567-9")
        inactivo = t.crear_cliente(razon_social="Cerrado SRL")
        type(inactivo).objects.filter(pk=inactivo.pk).update(is_active=False)

        self.entrar(self.gerente)

        self.assertEqual(self._ids(self.get("portal:cliente_lista", q="71234567")), {empresa.pk})
        self.assertEqual(self._ids(self.get("portal:cliente_lista", q="acme")), {empresa.pk})
        self.assertNotIn(inactivo.pk, self._ids(self.get("portal:cliente_lista")))
        self.assertIn(inactivo.pk, self._ids(self.get("portal:cliente_lista", estado="inactivos")))
        self.assertNotIn(empresa.pk, self._ids(self.get("portal:cliente_lista", tipo="PERSONA")))
        self.assertIn(empresa.pk, self._ids(self.get("portal:cliente_lista", tipo="EMPRESA")))

    def test_ficha_resume_la_actividad_y_filtra_los_listados(self):
        cliente = self.sucursal.cuenta_cliente
        self.entrar(self.gerente)

        ficha = self.get("portal:cliente_detalle", cliente.pk)
        resumen = {dato["titulo"]: dato for dato in ficha.context["resumen"]}
        self.assertEqual(resumen["Proyectos en curso"]["total"], 1)
        self.assertContains(ficha, f"/app/ot/?cliente={cliente.pk}")

        ordenes = self.get("portal:ot_lista", cliente=cliente.pk)
        self.assertEqual(ordenes.context["cliente_filtro"], cliente)
        self.assertTrue(ordenes.context["ordenes"])
        self.assertTrue(all(o.sucursal.cuenta_cliente_id == cliente.pk for o in ordenes.context["ordenes"]))
        self.assertNotIn(self.ot_ajena, list(ordenes.context["ordenes"]))

        proyectos = self.get("portal:proyecto_lista", cliente=cliente.pk)
        self.assertEqual(list(proyectos.context["proyectos"]), [self.proyecto])


# ======================================================
# NUEVA OT DESDE LA SUCURSAL
# ======================================================

class NuevaOrdenTests(SucursalTestCase):

    def _datos(self, origen, **extra):
        datos = {
            "origen": origen,
            "tipo": TipoOrdenTrabajoChoices.REPARACION,
            "titulo": "Cámara sin imagen",
            "descripcion": "Llamó el encargado.",
            "prioridad": "ALTA",
            "responsable": self.gerente.pk,
        }
        datos.update(extra)
        return datos

    def _crear(self, datos):
        return self.post("portal:sucursal_ot_nueva", self.sucursal.pk, datos=datos)

    def test_desde_un_servicio_contratado(self):
        servicio = self.ot.servicio_contratado

        self.entrar(self.gerente)
        respuesta = self._crear(self._datos(f"servicio-{servicio.pk}"))

        orden = OrdenTrabajo.objects.get(titulo="Cámara sin imagen")
        self.assertRedirects(respuesta, f"/app/ot/{orden.pk}/", fetch_redirect_response=False)
        self.assertEqual(orden.sucursal, self.sucursal)
        self.assertEqual(orden.servicio_contratado, servicio)
        self.assertEqual(orden.estado, EstadoOT.BORRADOR)

    def test_desde_una_instalacion_y_programada(self):
        self.entrar(self.gerente)
        self._crear(
            self._datos(
                f"instalacion-{self.instalacion.pk}",
                fecha_programada=(timezone.localtime() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
            )
        )

        orden = OrdenTrabajo.objects.get(titulo="Cámara sin imagen")
        self.assertEqual(orden.instalacion_relacionada, self.instalacion)
        self.assertEqual(orden.sucursal, self.sucursal)
        self.assertEqual(orden.estado, EstadoOT.PROGRAMADA)

    def test_sin_origen_o_con_origen_de_otra_sucursal_no_se_crea(self):
        ajeno = self.ot_ajena.servicio_contratado

        self.entrar(self.gerente)
        for origen in ("", f"servicio-{ajeno.pk}", "servicio-999999"):
            with self.subTest(origen=origen):
                respuesta = self._crear(self._datos(origen))
                self.assertEqual(respuesta.status_code, 200)
                self.assertIn("origen", respuesta.context["form"].errors)

        self.assertFalse(OrdenTrabajo.objects.filter(titulo="Cámara sin imagen").exists())

    def test_no_ofrece_servicios_cancelados(self):
        servicio = self.ot.servicio_contratado
        type(servicio).objects.filter(pk=servicio.pk).update(estado=EstadoServicio.CANCELADO)

        self.entrar(self.gerente)
        form = self.get("portal:sucursal_ot_nueva", self.sucursal.pk).context["form"]
        self.assertNotIn(f"servicio-{servicio.pk}", form.servicios)
        self.assertIn(f"instalacion-{self.instalacion.pk}", form.instalaciones)

    def test_origen_preelegido_por_url(self):
        origen = f"instalacion-{self.instalacion.pk}"

        self.entrar(self.gerente)
        form = self.get("portal:sucursal_ot_nueva", self.sucursal.pk, origen=origen).context["form"]
        self.assertEqual(form.initial["origen"], origen)
        self.assertEqual(form.initial["responsable"], self.gerente.pk)

    def test_sucursal_sin_origenes(self):
        vacia = t.crear_sucursal(nombre="Recién dada de alta")

        self.entrar(self.gerente)
        respuesta = self.get("portal:sucursal_ot_nueva", vacia.pk)
        self.assertContains(respuesta, "no tiene servicios contratados vigentes")

    def test_auditor_no_crea_ot(self):
        self.entrar(self.auditor)

        self.assertNotContains(self.get("portal:sucursal_detalle", self.sucursal.pk), "Nueva OT")
        self.assertEqual(self.get("portal:sucursal_ot_nueva", self.sucursal.pk).status_code, 302)

        self._crear(self._datos(f"servicio-{self.ot.servicio_contratado.pk}"))
        self.assertFalse(OrdenTrabajo.objects.filter(titulo="Cámara sin imagen").exists())

    def test_gerencia_ve_el_boton(self):
        self.entrar(self.gerente)
        self.assertContains(self.get("portal:sucursal_detalle", self.sucursal.pk), "Nueva OT")


# ======================================================
# ALTAS DESDE CADA BLOQUE DE LA FICHA
# ======================================================

class AltasDesdeSucursalTests(SucursalTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        from apps.servicio.models import CategoriaServicio, Servicio

        categoria = CategoriaServicio.objects.create(nombre="Monitoreo")
        cls.monitoreo = Servicio.objects.create(
            categoria=categoria, nombre="Monitoreo 24 h", precio_abono=Decimal("15000.00"),
        )

    def test_botones_de_cada_bloque_para_gerencia(self):
        self.entrar(self.gerente)
        ficha = self.get("portal:sucursal_detalle", self.sucursal.pk)

        for texto in ("Nueva OT", "Nuevo proyecto", "Nuevo servicio", "Nueva instalación", "Agregar equipo"):
            with self.subTest(boton=texto):
                self.assertContains(ficha, texto)

        self.assertContains(ficha, f"/app/proyectos/nuevo/?sucursal={self.sucursal.pk}")

    def test_auditor_no_ve_botones_de_alta(self):
        self.entrar(self.auditor)
        ficha = self.get("portal:sucursal_detalle", self.sucursal.pk)

        for texto in ("Nueva OT", "Nuevo proyecto", "Nuevo servicio", "Nueva instalación", "Agregar equipo"):
            with self.subTest(boton=texto):
                self.assertNotContains(ficha, texto)

    # Proyecto ------------------------------------------------

    def test_nuevo_proyecto_con_la_sucursal_elegida(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:proyecto_nuevo", sucursal=self.sucursal.pk)

        self.assertEqual(respuesta.context["form"].initial["sucursal"], self.sucursal.pk)
        self.assertContains(respuesta, f"/app/sucursales/{self.sucursal.pk}/")

    # Servicio contratado -------------------------------------

    def _alta_servicio(self, **extra):
        datos = {
            "servicio": self.monitoreo.pk,
            "nombre_comercial": "",
            "precio_abono": "",
            "descuento_porcentaje": "0",
            "fecha_alta": timezone.localdate().isoformat(),
            "estado": EstadoServicio.PENDIENTE,
            "renovacion_automatica": "on",
            "facturar": "on",
        }
        datos.update(extra)
        return self.post("portal:sucursal_servicio_nuevo", self.sucursal.pk, datos=datos)

    def test_alta_de_servicio_con_valores_del_catalogo(self):
        from apps.servicio.models import ServicioContratado

        self.entrar(self.gerente)
        respuesta = self._alta_servicio()

        contratado = ServicioContratado.objects.get(sucursal=self.sucursal, servicio=self.monitoreo)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(contratado.precio_abono, Decimal("15000.00"))
        self.assertEqual(contratado.nombre_comercial, "Monitoreo 24 h")

        # Ya contratado: no se vuelve a ofrecer.
        form = self.get("portal:sucursal_servicio_nuevo", self.sucursal.pk).context["form"]
        self.assertNotIn(self.monitoreo, form.fields["servicio"].queryset)

    def test_alta_de_servicio_con_precio_propio(self):
        from apps.servicio.models import ServicioContratado

        self.entrar(self.gerente)
        self._alta_servicio(precio_abono="12000", nombre_comercial="Monitoreo depósito")

        contratado = ServicioContratado.objects.get(sucursal=self.sucursal, servicio=self.monitoreo)
        self.assertEqual(contratado.precio_abono, Decimal("12000.00"))
        self.assertEqual(contratado.nombre_comercial, "Monitoreo depósito")

    def test_auditor_no_da_de_alta_servicios(self):
        from apps.servicio.models import ServicioContratado

        self.entrar(self.auditor)
        self.assertEqual(self.get("portal:sucursal_servicio_nuevo", self.sucursal.pk).status_code, 302)
        self._alta_servicio()
        self.assertFalse(ServicioContratado.objects.filter(servicio=self.monitoreo).exists())

    # Instalación ---------------------------------------------

    def test_nueva_instalacion_arranca_con_una_ot_de_instalacion(self):
        self.entrar(self.gerente)
        respuesta = self.get(
            "portal:sucursal_ot_nueva", self.sucursal.pk, tipo=TipoOrdenTrabajoChoices.INSTALACION,
        )

        self.assertEqual(respuesta.context["form"].initial["tipo"], TipoOrdenTrabajoChoices.INSTALACION)
        self.assertTrue(respuesta.context["para_instalacion"])
        self.assertContains(respuesta, "Generar instalación")

    # Equipos -------------------------------------------------

    def test_agregar_equipo_lleva_al_formulario_de_la_instalacion(self):
        self.entrar(self.gerente)
        respuesta = self.get(
            "portal:sucursal_equipo_nuevo", self.sucursal.pk, instalacion=self.instalacion.pk,
        )
        self.assertRedirects(
            respuesta,
            f"/app/instalaciones/{self.instalacion.pk}/equipos/nuevo/",
            fetch_redirect_response=False,
        )

    def test_agregar_equipo_en_instalacion_ajena_o_invalida(self):
        ajena = crear_instalacion(
            crear_ot_servicio(tipo=TipoOrdenTrabajoChoices.INSTALACION, estado=EstadoOT.EN_PROCESO)
        )

        self.entrar(self.gerente)
        for valor in (ajena.pk, "nada"):
            with self.subTest(instalacion=valor):
                respuesta = self.get(
                    "portal:sucursal_equipo_nuevo", self.sucursal.pk, instalacion=valor,
                )
                self.assertRedirects(
                    respuesta,
                    f"/app/sucursales/{self.sucursal.pk}/#equipos",
                    fetch_redirect_response=False,
                )


# ======================================================
# CARGAS DINÁMICAS
# ======================================================

class CargasDinamicasTests(SucursalTestCase):
    """Los formularios declaran el comportamiento con data-*."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        from apps.servicio.models import CategoriaServicio, Servicio

        categoria = CategoriaServicio.objects.create(nombre="Monitoreo")
        cls.monitoreo = Servicio.objects.create(
            categoria=categoria, nombre="Monitoreo 24 h", precio_abono=Decimal("15000.00"),
        )

    def test_el_portal_carga_el_script(self):
        self.entrar(self.gerente)
        ficha = self.get("portal:sucursal_detalle", self.sucursal.pk)
        self.assertContains(ficha, "portal/js/portal.js")

    def test_servicio_trae_datos_del_catalogo(self):
        import json

        self.entrar(self.gerente)
        form = self.get("portal:sucursal_servicio_nuevo", self.sucursal.pk).context["form"]
        attrs = form.fields["servicio"].widget.attrs

        self.assertIn("data-buscador", attrs)
        datos = json.loads(attrs["data-autocompletar"])[str(self.monitoreo.pk)]
        self.assertEqual(
            datos["campos"],
            {"nombre_comercial": "Monitoreo 24 h", "precio_abono": "15000.00"},
        )
        self.assertEqual(form.fields["descuento_porcentaje"].widget.attrs["data-calculo"], "servicio")
        self.assertEqual(
            form.fields["fecha_instalacion"].widget.attrs["data-mostrar-si"],
            "estado=ACTIVO|SUSPENDIDO|FINALIZADO",
        )

    def test_nueva_ot_resalta_la_fecha_de_una_instalacion(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:sucursal_ot_nueva", self.sucursal.pk)

        self.assertContains(respuesta, 'data-mostrar-si="tipo=INSTALACION" hidden')
        attrs = respuesta.context["form"].fields["fecha_programada"].widget.attrs
        self.assertEqual(attrs["data-modo"], "resaltar")


# ======================================================
# TÉCNICO: CONSULTA SIN ALTAS NI EDICIÓN
# ======================================================

class TecnicoConsultaSucursalesTests(SucursalTestCase):
    """El técnico consulta las sucursales sin botones ni URLs de alta."""

    def test_ve_el_listado_y_la_ficha(self):
        from apps.common import testing as t

        otra = t.crear_sucursal(nombre="Sucursal de otro cliente")
        self.entrar(self.tecnico)

        listado = self.get("portal:sucursal_lista")
        self.assertEqual(listado.status_code, 200)
        self.assertContains(listado, self.sucursal.nombre)
        self.assertContains(listado, otra.nombre)
        self.assertEqual(self.get("portal:sucursal_detalle", otra.pk).status_code, 200)
        self.assertContains(self.get("portal:inicio"), "Sucursales")

    def test_sin_botones_de_alta_ni_edicion(self):
        self.entrar(self.tecnico)
        ficha = self.get("portal:sucursal_detalle", self.sucursal.pk)
        for texto in (
            "Nueva OT", "Nuevo proyecto", "Nuevo servicio", "Nueva instalación",
            "Agregar equipo", "Editar sucursal",
        ):
            with self.subTest(boton=texto):
                self.assertNotContains(ficha, texto)

        listado = self.get("portal:sucursal_lista")
        self.assertNotContains(listado, "Nueva sucursal")
        self.assertNotContains(listado, "Nuevo cliente")

    def test_urls_de_alta_y_edicion_bloqueadas(self):
        from apps.cuenta_cliente.models import Sucursal

        self.entrar(self.tecnico)
        self.assertEqual(self.get("portal:sucursal_nueva").status_code, 403)
        self.assertEqual(self.get("portal:sucursal_editar", self.sucursal.pk).status_code, 403)
        self.post("portal:sucursal_editar", self.sucursal.pk, datos={"nombre": "Cambiada"})
        self.assertNotEqual(Sucursal.objects.get(pk=self.sucursal.pk).nombre, "Cambiada")

        for nombre in ("portal:sucursal_ot_nueva", "portal:sucursal_servicio_nuevo"):
            with self.subTest(url=nombre):
                self.assertRedirects(
                    self.get(nombre, self.sucursal.pk),
                    f"/app/sucursales/{self.sucursal.pk}/",
                    fetch_redirect_response=False,
                )
        self.assertRedirects(
            self.get("portal:sucursal_equipo_nuevo", self.sucursal.pk, instalacion=self.instalacion.pk),
            f"/app/sucursales/{self.sucursal.pk}/#equipos",
            fetch_redirect_response=False,
        )
