"""
Etapa 2 del portal: alertas, equipo técnico y agenda.
"""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoOrdenTrabajoChoices as EstadoOT,
    TipoOrdenTrabajoChoices,
)
from apps.orden_trabajo.services import registrar_seguimiento_ot
from apps.orden_trabajo.tests.utils import crear_instalacion, crear_ot_servicio

from .test_operacion import HOST, OperacionTestCase


# ======================================================
# ALERTAS
# ======================================================

class AlertasTests(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        ayer = timezone.now() - timedelta(days=1)

        # Una OT de cada caso (además de ot y ot_ajena, que están bien).
        cls.sin_tecnico = crear_ot_servicio(titulo="Sin técnico", estado=EstadoOT.PENDIENTE)

        cls.sin_seguimiento = crear_ot_servicio(titulo="En curso", estado=EstadoOT.EN_PROCESO)
        cls._asignar(cls.sin_seguimiento, cls.tecnico)

        cls.atrasada = crear_ot_servicio(
            titulo="Atrasada", estado=EstadoOT.PROGRAMADA, fecha_programada=ayer,
        )
        cls._asignar(cls.atrasada, cls.tecnico)

        cls.sin_facturar = crear_ot_servicio(titulo="Terminada", estado=EstadoOT.EN_PROCESO)
        cls._asignar(cls.sin_facturar, cls.tecnico)
        registrar_seguimiento_ot(
            orden_trabajo=cls.sin_facturar, usuario=cls.tecnico, comentario="Listo",
        )
        type(cls.sin_facturar).objects.filter(pk=cls.sin_facturar.pk).update(
            estado=EstadoOT.FINALIZADA,
        )

        proyecto = t.crear_proyecto()
        proyecto.fecha_envio_cliente = timezone.now()
        proyecto.save(update_fields=["fecha_envio_cliente"])

    def _alertas(self, usuario):
        self.entrar(usuario)
        return {
            alerta["titulo"]: alerta["cantidad"]
            for alerta in self.get("portal:inicio").context["alertas"]
        }

    def test_gerencia_ve_todas(self):
        alertas = self._alertas(self.gerente)

        self.assertEqual(alertas["OT abiertas sin técnico"], 1)
        self.assertEqual(alertas["OT en curso sin seguimiento"], 1)
        self.assertEqual(alertas["OT atrasadas"], 1)
        self.assertEqual(alertas["OT finalizadas sin facturar"], 1)
        self.assertEqual(alertas["Proyectos esperando respuesta del cliente"], 1)
        self.assertNotIn("OT facturadas sin cobrar", alertas)  # sin casos, no aparece

    def test_seguimiento_saca_la_alerta(self):
        registrar_seguimiento_ot(
            orden_trabajo=self.sin_seguimiento, usuario=self.tecnico, comentario="Avance",
        )
        self.assertNotIn("OT en curso sin seguimiento", self._alertas(self.gerente))

    def test_tecnico_no_ve_alertas(self):
        self.assertEqual(self._alertas(self.tecnico), {})

    def test_creador_solo_ve_proyectos(self):
        self.assertEqual(
            list(self._alertas(self.creador)),
            ["Proyectos esperando respuesta del cliente"],
        )

    def test_listado_filtrado_por_alerta(self):
        self.entrar(self.gerente)

        for clave, esperada in (
            ("sin_tecnico", self.sin_tecnico),
            ("sin_seguimiento", self.sin_seguimiento),
            ("atrasadas", self.atrasada),
            ("sin_facturar", self.sin_facturar),
        ):
            with self.subTest(alerta=clave):
                respuesta = self.get("portal:ot_lista", alerta=clave)
                self.assertEqual(
                    [orden.pk for orden in respuesta.context["ordenes"]], [esperada.pk],
                )
                self.assertContains(respuesta, "Quitar filtro")

    def test_alerta_desconocida_se_ignora(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:ot_lista", alerta="inventada")
        self.assertIsNone(respuesta.context["alerta"])

    def test_filtro_por_tecnico(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:ot_lista", estado="todas", tecnico=self.otro_tecnico.pk)
        self.assertEqual([o.pk for o in respuesta.context["ordenes"]], [self.ot_ajena.pk])

    def test_el_tecnico_no_puede_filtrar_por_otro(self):
        self.entrar(self.tecnico)
        respuesta = self.get("portal:ot_lista", tecnico=self.otro_tecnico.pk)

        self.assertNotIn(self.ot_ajena, respuesta.context["ordenes"])
        self.assertNotIn("tecnicos", respuesta.context)


# ======================================================
# EQUIPO TÉCNICO
# ======================================================

class EquipoTecnicoTests(OperacionTestCase):

    def _asignar_post(self, orden, tecnico, principal=False):
        datos = {"tecnico": tecnico.pk}
        if principal:
            datos["es_principal"] = "on"
        return self.post("portal:ot_tecnico_asignar", orden.pk, datos=datos)

    def test_gerencia_asigna_y_cambia_el_principal(self):
        self.entrar(self.gerente)
        self._asignar_post(self.ot, self.otro_tecnico)

        nueva = self.ot.tecnicos.get(tecnico=self.otro_tecnico, is_active=True)
        self.assertFalse(nueva.es_principal)

        self.post("portal:ot_tecnico_principal", self.ot.pk, nueva.pk)

        nueva.refresh_from_db()
        self.assertTrue(nueva.es_principal)
        self.assertEqual(self.ot.tecnicos.filter(is_active=True, es_principal=True).count(), 1)

    def test_gerencia_desasigna(self):
        asignacion = self.ot.tecnicos.get(tecnico=self.tecnico)

        self.entrar(self.gerente)
        self.post("portal:ot_tecnico_desasignar", self.ot.pk, asignacion.pk)

        asignacion.refresh_from_db()
        self.assertFalse(asignacion.is_active)

    def test_el_formulario_ofrece_solo_tecnicos_libres(self):
        self.entrar(self.gerente)
        form = self.get("portal:ot_detalle", self.ot.pk).context["form_tecnico"]

        opciones = set(form.fields["tecnico"].queryset)
        self.assertIn(self.otro_tecnico, opciones)
        self.assertNotIn(self.tecnico, opciones)  # ya está asignado
        self.assertNotIn(self.gerente, opciones)  # no es técnico

    def test_no_se_asigna_a_quien_no_es_tecnico(self):
        self.entrar(self.gerente)
        self._asignar_post(self.ot, self.auditor)
        self.assertFalse(self.ot.tecnicos.filter(tecnico=self.auditor).exists())

    def test_tecnico_y_auditor_no_gestionan_el_equipo(self):
        asignacion = self.ot.tecnicos.get(tecnico=self.tecnico)

        for usuario in (self.tecnico, self.auditor):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertNotIn(
                    "form_tecnico", self.get("portal:ot_detalle", self.ot.pk).context,
                )
                self._asignar_post(self.ot, self.otro_tecnico)
                self.post("portal:ot_tecnico_desasignar", self.ot.pk, asignacion.pk)

        self.assertFalse(self.ot.tecnicos.filter(tecnico=self.otro_tecnico).exists())
        asignacion.refresh_from_db()
        self.assertTrue(asignacion.is_active)

    def test_asignacion_de_otra_ot_es_404(self):
        ajena = self.ot_ajena.tecnicos.get()

        self.entrar(self.gerente)
        respuesta = self.post("portal:ot_tecnico_desasignar", self.ot.pk, ajena.pk)
        self.assertEqual(respuesta.status_code, 404)

    def test_con_instalacion_el_equipo_queda_cerrado(self):
        orden = crear_ot_servicio(
            tipo=TipoOrdenTrabajoChoices.INSTALACION, estado=EstadoOT.EN_PROCESO,
        )
        self._asignar(orden, self.tecnico)
        crear_instalacion(orden)

        self.entrar(self.gerente)
        self.assertNotIn("form_tecnico", self.get("portal:ot_detalle", orden.pk).context)
        self._asignar_post(orden, self.otro_tecnico)
        self.assertFalse(orden.tecnicos.filter(tecnico=self.otro_tecnico).exists())


# ======================================================
# AGENDA
# ======================================================

class AgendaTests(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.hoy = timezone.localdate()
        manana_10 = timezone.now().replace(hour=13, minute=0) + timedelta(days=1)

        for orden in (cls.ot, cls.ot_ajena):
            orden.fecha_programada = manana_10
            orden.save(update_fields=["fecha_programada"])

        cls.ot_instalacion = crear_ot_servicio(
            tipo=TipoOrdenTrabajoChoices.INSTALACION, estado=EstadoOT.EN_PROCESO,
        )
        cls._asignar(cls.ot_instalacion, cls.tecnico)
        cls.instalacion = crear_instalacion(cls.ot_instalacion, fecha_programada=cls.hoy)

    def _codigos(self, respuesta):
        return {item["codigo"] for dia in respuesta.context["dias"] for item in dia["items"]}

    def test_gerencia_ve_la_semana(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:agenda", semana=self.hoy.isoformat())

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(len(respuesta.context["dias"]), 7)
        self.assertEqual(respuesta.context["lunes"].weekday(), 0)

        # La OT de mañana puede caer en la semana siguiente (si hoy es domingo).
        codigos = self._codigos(respuesta) | self._codigos(
            self.get("portal:agenda", semana=respuesta.context["semana_siguiente"])
        )
        self.assertTrue({self.ot.codigo, self.ot_ajena.codigo, self.instalacion.codigo} <= codigos)

    def test_tecnico_ve_solo_lo_suyo(self):
        self.entrar(self.tecnico)

        codigos = set()
        for semana in (self.hoy, self.hoy + timedelta(days=7)):
            codigos |= self._codigos(self.get("portal:agenda", semana=semana.isoformat()))

        self.assertIn(self.ot.codigo, codigos)
        self.assertIn(self.instalacion.codigo, codigos)
        self.assertNotIn(self.ot_ajena.codigo, codigos)

    def test_filtro_por_tecnico(self):
        self.entrar(self.gerente)

        codigos = set()
        for semana in (self.hoy, self.hoy + timedelta(days=7)):
            codigos |= self._codigos(
                self.get("portal:agenda", semana=semana.isoformat(), tecnico=self.otro_tecnico.pk)
            )

        self.assertEqual(codigos, {self.ot_ajena.codigo})

    def test_semana_invalida_usa_la_actual(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:agenda", semana="cualquier-cosa")
        self.assertTrue(respuesta.context["es_semana_actual"])

    def test_sin_permiso_de_ot_no_entra(self):
        self.entrar(self.creador)
        self.assertEqual(self.get("portal:agenda").status_code, 403)

    def _filas(self, respuesta):
        return {
            fila["nombre"]: {i["codigo"] for c in fila["celdas"] for i in c["items"]}
            for fila in respuesta.context["filas"]
        }

    def _dos_semanas(self, **extra):
        return self.get("portal:agenda", semana=self.hoy.isoformat(), vista="quincena", **extra)

    def test_una_fila_por_tecnico(self):
        self.entrar(self.gerente)
        filas = self._filas(self._dos_semanas())

        self.assertIn(self.ot.codigo, filas[self.tecnico.get_full_name()])
        self.assertIn(self.instalacion.codigo, filas[self.tecnico.get_full_name()])
        self.assertEqual(filas[self.otro_tecnico.get_full_name()], {self.ot_ajena.codigo})

    def test_trabajo_sin_tecnico_va_a_su_fila(self):
        self.ot_ajena.tecnicos.update(is_active=False)

        self.entrar(self.gerente)
        respuesta = self._dos_semanas()
        self.assertEqual(self._filas(respuesta)["Sin técnico"], {self.ot_ajena.codigo})
        self.assertEqual(respuesta.context["filas"][-1]["nombre"], "Sin técnico")
        self.assertEqual(respuesta.context["sin_tecnico"], 1)

    def test_dos_semanas_y_carga(self):
        self.entrar(self.gerente)
        respuesta = self._dos_semanas()

        self.assertEqual(len(respuesta.context["columnas"]), 14)
        self.assertEqual(sum(c["carga"] for c in respuesta.context["columnas"]), respuesta.context["total"])
        self.assertEqual(
            respuesta.context["semana_siguiente"],
            (respuesta.context["lunes"] + timedelta(days=14)).isoformat(),
        )

    def test_mes_completo(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:agenda", semana="2027-02-17", vista="mes")

        self.assertEqual(respuesta.context["lunes"], date(2027, 2, 1))
        self.assertEqual(len(respuesta.context["columnas"]), 28)
        self.assertEqual(respuesta.context["titulo_mes"], "Febrero 2027")
        self.assertEqual(respuesta.context["semana_anterior"], "2027-01-01")
        self.assertEqual(respuesta.context["semana_siguiente"], "2027-03-01")

    def test_mes_actual_incluye_lo_programado(self):
        self.entrar(self.gerente)
        codigos = set()
        # Mañana puede caer en el mes siguiente.
        for dia in (self.hoy, self.hoy + timedelta(days=1)):
            codigos |= self._codigos(self.get("portal:agenda", semana=dia.isoformat(), vista="mes"))
        self.assertTrue({self.ot.codigo, self.ot_ajena.codigo, self.instalacion.codigo} <= codigos)

    def test_tecnico_solo_ve_su_fila(self):
        self.entrar(self.tecnico)
        filas = self._filas(self._dos_semanas())
        self.assertEqual(list(filas), [self.tecnico.get_full_name()])

    def test_agenda_en_el_menu(self):
        self.entrar(self.tecnico)
        etiquetas = [e["etiqueta"] for e in self.get("portal:inicio").context["menu"]]
        self.assertIn("Agenda", etiquetas)
