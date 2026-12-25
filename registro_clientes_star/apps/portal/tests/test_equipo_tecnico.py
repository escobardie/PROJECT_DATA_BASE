"""Resumen del equipo técnico en el inicio de gerencia y superadmin."""

from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.common.testing import crear_orden_trabajo, crear_roles, crear_usuario
from apps.orden_trabajo.models import OrdenTrabajo, OrdenTrabajoSeguimiento
from apps.orden_trabajo.services.tecnico import asignar_tecnico_ot
from apps.perfil import servicios
from apps.perfil import vacaciones as vac
from apps.perfil.models import Perfil
from apps.portal import tecnicos as resumen
from apps.usuarios.services.roles import ROL_GERENCIA, ROL_TECNICOS


class EquipoTecnicoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA)
        cls.ana = crear_usuario(rol=ROL_TECNICOS, first_name="Ana", last_name="Ruiz")
        cls.beto = crear_usuario(rol=ROL_TECNICOS, first_name="Beto", last_name="Sosa")
        cls.carla = crear_usuario(rol=ROL_TECNICOS, first_name="Carla", last_name="Vera")
        cls.ahora = timezone.now()

    def ot(self, tecnico, estado, **datos):
        orden = crear_orden_trabajo(responsable=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=tecnico, usuario=self.gerente, es_principal=True)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(estado=estado, **datos)
        orden.refresh_from_db()
        return orden

    def fila(self, filas, tecnico):
        return next(f for f in filas if f.tecnico == tecnico)

    def test_carga_y_estado_de_cada_tecnico(self):
        en_curso = self.ot(self.ana, EstadoOT.EN_PROCESO, fecha_inicio=self.ahora, usuario_inicio=self.ana)
        self.ot(self.ana, EstadoOT.PROGRAMADA, fecha_programada=self.ahora - timedelta(days=3))   # atrasada
        self.ot(self.beto, EstadoOT.PROGRAMADA, fecha_programada=timezone.localtime().replace(hour=23, minute=0))
        self.ot(self.beto, EstadoOT.FINALIZADA, fecha_finalizacion=self.ahora - timedelta(days=2))

        filas = resumen.resumen_equipo()
        self.assertEqual([f.tecnico for f in filas], [self.ana, self.beto, self.carla])

        ana = self.fila(filas, self.ana)
        self.assertEqual((ana.en_proceso, ana.abiertas, ana.atrasadas), (1, 1, 1))
        self.assertEqual(ana.trabajando_en, en_curso)
        self.assertEqual(ana.estado[0], "trabajando")
        self.assertIsNotNone(ana.ultimo_movimiento)

        beto = self.fila(filas, self.beto)
        self.assertEqual((beto.para_hoy, beto.finalizadas), (1, 1))
        self.assertEqual(beto.estado[0], "hoy")

        self.assertEqual(self.fila(filas, self.carla).estado, ("libre", "Sin OT asignadas"))

        totales = {t["titulo"]: t["valor"] for t in resumen.totales_equipo(filas)}
        self.assertEqual(totales["Técnicos"], 3)
        self.assertEqual(totales["Trabajando ahora"], 1)
        self.assertEqual(totales["OT atrasadas"], 1)

    def test_vacaciones_y_bajas(self):
        perfil = servicios.perfil_de(self.carla)
        perfil.fecha_ingreso = date(2018, 1, 1)
        perfil.save()
        vac.generar_periodos(self.carla, vac.anio_vigente(), self.gerente)
        hoy = timezone.localdate()
        if vac.anio_de_fecha(hoy) == vac.anio_vigente():
            vac.solicitar(self.carla, hoy, hoy + timedelta(days=2), "", self.gerente, asignar=True)
            self.assertEqual(self.fila(resumen.resumen_equipo(), self.carla).estado[0], "vacaciones")

        Perfil.objects.filter(usuario=self.carla).update(estado=Perfil.Estado.BAJA)
        self.assertNotIn(self.carla, [f.tecnico for f in resumen.resumen_equipo()])

    def test_pendientes_e_historial(self):
        orden = self.ot(self.ana, EstadoOT.EN_PROCESO, fecha_inicio=self.ahora, usuario_inicio=self.ana)
        OrdenTrabajoSeguimiento.objects.create(
            orden_trabajo=orden, usuario=self.ana, fecha_seguimiento=self.ahora, comentario="Cableado listo",
        )
        crear_orden_trabajo(responsable=self.gerente, estado=EstadoOT.PENDIENTE)   # sin técnico
        OrdenTrabajo.objects.filter(pk=orden.pk).update(fecha_envio_cliente=self.ahora)

        titulos = {p.titulo: p.cantidad for p in resumen.pendientes_de_respuesta(self.gerente)}
        self.assertNotIn("OT abiertas sin técnico asignado", titulos)   # ya es una alerta del inicio
        self.assertEqual(titulos["OT enviadas, esperando respuesta del cliente"], 1)

        textos = [m.texto for m in resumen.historial_tecnicos()]
        self.assertTrue(any("Cableado listo" in t for t in textos))
        self.assertTrue(any(f"Inició la OT {orden.codigo}" in t for t in textos))

    def test_bloque_solo_para_gerencia_y_superadmin(self):
        self.ot(self.ana, EstadoOT.EN_PROCESO, fecha_inicio=self.ahora, usuario_inicio=self.ana)
        url = reverse("portal:inicio")

        self.client.force_login(self.gerente)
        r = self.client.get(url, HTTP_HOST="localhost")
        self.assertContains(r, "Equipo técnico")
        self.assertContains(r, "Ana Ruiz")
        self.assertContains(r, "Pendientes de aprobar o responder")

        self.client.force_login(crear_usuario(superusuario=True))
        self.assertContains(self.client.get(url, HTTP_HOST="localhost"), "Equipo técnico")

        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(url, HTTP_HOST="localhost"), "Equipo técnico")

    def test_listado_filtra_ot_esperando_respuesta(self):
        orden = self.ot(self.ana, EstadoOT.PROGRAMADA)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(fecha_envio_cliente=self.ahora)
        self.client.force_login(self.gerente)
        r = self.client.get(reverse("portal:ot_lista") + "?alerta=esperando_respuesta", HTTP_HOST="localhost")
        self.assertContains(r, orden.codigo)


class InicioTecnicoTests(TestCase):
    """El técnico ve en el inicio sus vacaciones y sus pendientes."""

    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA)
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS, first_name="Ana")
        cls.otro = crear_usuario(rol=ROL_TECNICOS)

    def ot(self, tecnico, estado, **datos):
        orden = crear_orden_trabajo(responsable=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=tecnico, usuario=self.gerente, es_principal=True)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(estado=estado, **datos)
        orden.refresh_from_db()
        return orden

    def test_pendientes(self):
        ahora = timezone.now()
        atrasada = self.ot(self.tecnico, EstadoOT.PROGRAMADA, fecha_programada=ahora - timedelta(days=2))
        en_curso = self.ot(self.tecnico, EstadoOT.EN_PROCESO, fecha_inicio=ahora)
        con_seguimiento = self.ot(self.tecnico, EstadoOT.EN_PROCESO, fecha_inicio=ahora)
        OrdenTrabajoSeguimiento.objects.create(
            orden_trabajo=con_seguimiento, usuario=self.tecnico, fecha_seguimiento=ahora, comentario="Avance",
        )
        self.ot(self.tecnico, EstadoOT.PAUSADA)
        proxima = self.ot(self.tecnico, EstadoOT.PROGRAMADA, fecha_programada=ahora + timedelta(days=3))
        self.ot(self.otro, EstadoOT.PAUSADA)   # de otro técnico: no cuenta

        pendientes = {p.titulo: p for p in resumen.mis_pendientes(self.tecnico)}
        self.assertEqual(pendientes["OT atrasadas"].cantidad, 1)
        self.assertIn(atrasada.codigo, pendientes["OT atrasadas"].detalle[0])
        self.assertEqual(pendientes["OT en curso sin seguimiento de hoy"].cantidad, 1)
        self.assertIn(en_curso.codigo, pendientes["OT en curso sin seguimiento de hoy"].detalle[0])
        self.assertEqual(pendientes["OT pausadas para retomar"].cantidad, 1)
        self.assertIn(proxima.codigo, pendientes["Próximas OT (siguientes 7 días)"].detalle[0])

    def test_documento_por_vencer(self):
        from apps.perfil.models import DocumentoPersonal

        DocumentoPersonal.objects.create(
            usuario=self.tecnico, tipo="certificado_medico", archivo="x.pdf", cargado_por=self.gerente,
            vencimiento=timezone.localdate() + timedelta(days=10),
        )
        pendientes = {p.titulo: p for p in resumen.mis_pendientes(self.tecnico)}
        self.assertIn("vence el", pendientes["Documentación vencida o por vencer"].detalle[0])

    def test_vacaciones(self):
        perfil = servicios.perfil_de(self.tecnico)
        perfil.fecha_ingreso = date(2018, 1, 1)
        perfil.save()
        vac.generar_periodos(self.tecnico, vac.anio_vigente(), self.gerente)
        hoy = timezone.localdate()
        desde = hoy + timedelta(days=5)
        if vac.anio_de_fecha(desde) != vac.anio_vigente():
            self.skipTest("Fin de período: las fechas caen en el período siguiente.")

        vac.solicitar(self.tecnico, desde, desde + timedelta(days=6), "", self.gerente, asignar=True)
        pedida = vac.solicitar(self.tecnico, desde + timedelta(days=10), desde + timedelta(days=11), "", self.tecnico)
        rechazada = vac.solicitar(self.tecnico, desde + timedelta(days=15), desde + timedelta(days=15), "", self.tecnico)
        vac.rechazar(rechazada, self.gerente, "Obra grande esa semana")

        v = resumen.mis_vacaciones(self.tecnico)
        self.assertEqual(v.dias_para_las_proximas, 5)
        self.assertEqual(v.pedidas, [pedida])
        self.assertIn(rechazada, v.respondidas)
        self.assertEqual(v.resumen.restantes, v.resumen.totales - 7)

        self.client.force_login(self.tecnico)
        perfil = self.client.get(reverse("perfil:datos"), HTTP_HOST="localhost")
        self.assertContains(perfil, "Mis vacaciones")
        self.assertContains(perfil, "empiezan en 5 días")
        self.assertContains(perfil, "Obra grande esa semana")
        r = self.client.get(reverse("portal:inicio"), HTTP_HOST="localhost")
        self.assertNotContains(r, "Mis vacaciones")
        self.assertContains(r, "Mis pendientes")
        self.assertNotContains(r, "Equipo técnico")

    def test_gerencia_no_ve_los_bloques_del_tecnico(self):
        self.client.force_login(self.gerente)
        r = self.client.get(reverse("portal:inicio"), HTTP_HOST="localhost")
        self.assertNotContains(r, "Mis pendientes")
        self.assertNotContains(r, "Mi jornada")
        self.assertContains(r, "Requiere atención")
        self.assertNotContains(r, "Mis vacaciones")
        # La ficha laboral es para todos, en Mi perfil.
        perfil = self.client.get(reverse("perfil:datos"), HTTP_HOST="localhost")
        self.assertContains(perfil, "Mis vacaciones")


class FichaLaboralTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA)
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS, first_name="Ana")

    def test_datos_de_la_ficha(self):
        from apps.perfil.models import DocumentoPersonal
        from apps.portal.laboral import ficha_laboral

        hoy = timezone.localdate()
        perfil = servicios.perfil_de(self.tecnico)
        perfil.fecha_ingreso = hoy.replace(year=hoy.year - 6) - timedelta(days=1)
        perfil.save()
        for dias in (-3, 10, 90):
            DocumentoPersonal.objects.create(
                usuario=self.tecnico, tipo="certificado_medico", archivo="x.pdf",
                cargado_por=self.gerente, vencimiento=hoy + timedelta(days=dias),
            )

        ficha = ficha_laboral(self.tecnico)
        self.assertEqual(ficha.antiguedad_texto, "6 años")
        self.assertEqual(ficha.estado, ("activo", "Activo"))
        self.assertEqual(ficha.documentos_aviso, "1 vencido · 1 por vencer")

        self.client.force_login(self.tecnico)
        r = self.client.get(reverse("portal:inicio"), HTTP_HOST="localhost")
        for texto in ("Hola, Ana", "Mi jornada", "Indicadores"):
            self.assertContains(r, texto)
        self.assertNotContains(r, "ficha-laboral")
        perfil = self.client.get(reverse("perfil:datos"), HTTP_HOST="localhost")
        for texto in ("ficha-laboral", "6 años", "1 vencido · 1 por vencer", 'id="documentacion"'):
            self.assertContains(perfil, texto)
        self.assertNotContains(r, "Requiere atención")

    def test_sin_fecha_de_ingreso(self):
        self.client.force_login(self.tecnico)
        r = self.client.get(reverse("perfil:datos"), HTTP_HOST="localhost")
        self.assertContains(r, "Sin cargar")
        self.assertContains(r, "Todavía no tenés un período asignado")
