from datetime import date, datetime, time, timedelta
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.common.testing import crear_orden_trabajo, crear_roles, crear_usuario
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.services.estado import programar_orden_trabajo
from apps.orden_trabajo.services.tecnico import asignar_tecnico_ot
from apps.orden_trabajo.tests.utils import crear_ot_servicio
from apps.perfil import servicios
from apps.perfil import vacaciones as vac
from apps.perfil.models import DocumentoPersonal
from apps.usuarios.services.roles import ROL_GERENCIA, ROL_TECNICOS

from .eventos import avisos_diarios
from .models import Notificacion
from .servicios import notificar

H = {"HTTP_HOST": "localhost"}
Tipo = Notificacion.Tipo


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA, first_name="Gabi")
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS, first_name="Ana", last_name="Ruiz")
        perfil = servicios.perfil_de(cls.tecnico)
        perfil.fecha_ingreso = date(2018, 1, 1)
        perfil.save()

    def avisos(self, usuario, tipo=None):
        consulta = Notificacion.objects.filter(usuario=usuario)
        return list(consulta.filter(tipo=tipo) if tipo else consulta)


class EventosTests(Base):
    def test_ot_asignada_avisa_al_tecnico_y_no_a_quien_asigna(self):
        orden = crear_orden_trabajo(responsable=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente, es_principal=True)

        aviso, = self.avisos(self.tecnico, Tipo.OT_ASIGNADA)
        self.assertIn(orden.codigo, aviso.titulo)
        self.assertIn("técnico principal", aviso.texto)
        self.assertEqual(aviso.url, reverse("portal:ot_detalle", args=[orden.pk]))
        self.assertEqual(self.avisos(self.gerente), [])

    def test_ot_programada_avisa_al_equipo(self):
        orden = crear_ot_servicio(responsable=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)
        programar_orden_trabajo(orden_trabajo=orden, fecha_programada=timezone.now() + timedelta(days=60))
        self.assertEqual(len(self.avisos(self.tecnico, Tipo.OT_PROGRAMADA)), 1)

    def test_circuito_de_vacaciones(self):
        vac.generar_periodos(self.tecnico, vac.anio_vigente(), self.gerente)
        desde = timezone.localdate() + timedelta(days=3)
        if vac.anio_de_fecha(desde + timedelta(days=10)) != vac.anio_vigente():
            self.skipTest("Fin de período.")

        pedida = vac.solicitar(self.tecnico, desde, desde + timedelta(days=2), "Viaje", self.tecnico)
        aviso, = self.avisos(self.gerente, Tipo.VACACIONES_PEDIDO)
        self.assertIn("Ana Ruiz pidió vacaciones", aviso.titulo)
        self.assertEqual(self.avisos(self.tecnico), [])

        vac.aprobar(pedida, self.gerente)
        self.assertIn("Te asignaron", self.avisos(self.tecnico, Tipo.VACACIONES_RESPUESTA)[0].titulo)

        otra = vac.solicitar(self.tecnico, desde + timedelta(days=8), desde + timedelta(days=8), "", self.tecnico)
        vac.rechazar(otra, self.gerente, "Obra grande")
        rechazo = Notificacion.objects.filter(usuario=self.tecnico, titulo__startswith="Te rechazaron").get()
        self.assertEqual(rechazo.texto, "Motivo: Obra grande")

    def test_una_simulacion_no_deja_avisos(self):
        vac.generar_periodos(self.tecnico, vac.anio_vigente(), self.gerente)
        desde = timezone.localdate() + timedelta(days=3)
        if vac.anio_de_fecha(desde) != vac.anio_vigente():
            self.skipTest("Fin de período.")
        vac.simular(lambda: vac.solicitar(self.tecnico, desde, desde, "", self.tecnico))
        self.assertFalse(Notificacion.objects.exists())

    def test_periodo_abierto_se_avisa_una_sola_vez(self):
        call_command("abrir_periodo_vacaciones", stdout=StringIO())
        call_command("abrir_periodo_vacaciones", stdout=StringIO())
        aviso, = self.avisos(self.tecnico, Tipo.VACACIONES_PERIODO)
        self.assertIn(f"período de vacaciones {vac.anio_vigente()}", aviso.titulo)


class AvisosDiariosTests(Base):
    def test_atrasadas_documentos_y_sin_repetir(self):
        orden = crear_orden_trabajo(responsable=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(
            estado=EstadoOT.PROGRAMADA, fecha_programada=timezone.now() - timedelta(days=3),
        )
        DocumentoPersonal.objects.create(
            usuario=self.tecnico, tipo="certificado_medico", archivo="x.pdf", cargado_por=self.gerente,
            vencimiento=timezone.localdate() + timedelta(days=5),
        )

        creados = avisos_diarios()
        self.assertEqual(creados, {"atrasadas": 2, "no_disponibles": 0, "documentos": 1})
        self.assertIn("está atrasada", self.avisos(self.tecnico, Tipo.OT_ATRASADA)[0].titulo)
        self.assertEqual(self.avisos(self.gerente, Tipo.OT_ATRASADA)[0].titulo, "Hay 1 OT atrasada")
        self.assertIn("vence el", self.avisos(self.tecnico, Tipo.DOCUMENTO_VENCE)[0].titulo)

        self.assertEqual(avisos_diarios(), {"atrasadas": 0, "no_disponibles": 0, "documentos": 0})

    def test_comando_tareas_diarias(self):
        salida = StringIO()
        call_command("tareas_diarias", stdout=salida)
        self.assertIn("Período", salida.getvalue())
        self.assertIn("Avisos:", salida.getvalue())


class MailTests(Base):
    @override_settings(NOTIFICACIONES_POR_MAIL=True, SITE_URL="https://portal.test")
    def test_se_manda_al_confirmar(self):
        with self.captureOnCommitCallbacks(execute=True):
            notificar(self.tecnico, Tipo.OT_ASIGNADA, "Te asignaron la OT-1", "Detalle", "/app/ot/1/")
        enviado, = mail.outbox
        self.assertEqual(enviado.to, [self.tecnico.email])
        self.assertEqual(enviado.subject, "[Star] Te asignaron la OT-1")
        self.assertIn("https://portal.test/app/ot/1/", enviado.body)
        self.assertTrue(Notificacion.objects.get().enviada_por_mail)

    def test_sin_activar_no_se_manda(self):
        with self.captureOnCommitCallbacks(execute=True):
            notificar(self.tecnico, Tipo.OT_ASIGNADA, "Aviso")
        self.assertEqual(mail.outbox, [])


class PortalTests(Base):
    def test_campana_bandeja_y_lectura(self):
        n1, = notificar(self.tecnico, Tipo.OT_ASIGNADA, "Primera", url=reverse("portal:inicio"))
        notificar(self.tecnico, Tipo.OT_ASIGNADA, "Segunda")
        ajena, = notificar(self.gerente, Tipo.OT_ASIGNADA, "De otro")

        self.client.force_login(self.tecnico)
        inicio = self.client.get(reverse("portal:inicio"), **H)
        self.assertContains(inicio, 'class="campana__cantidad">2<')

        lista = self.client.get(reverse("notificaciones:lista"), **H)
        self.assertContains(lista, "Primera")
        self.assertNotContains(lista, "De otro")

        r = self.client.get(reverse("notificaciones:abrir", args=[n1.pk]), **H)
        self.assertRedirects(r, reverse("portal:inicio"), fetch_redirect_response=False)
        n1.refresh_from_db()
        self.assertTrue(n1.leida)

        self.assertEqual(self.client.get(reverse("notificaciones:abrir", args=[ajena.pk]), **H).status_code, 404)

        self.client.post(reverse("notificaciones:marcar_todas"), **H)
        self.assertFalse(Notificacion.objects.filter(usuario=self.tecnico, leida_en__isnull=True).exists())
        self.assertNotContains(self.client.get(reverse("portal:inicio"), **H), "campana__cantidad")

    def test_no_redirige_afuera(self):
        n, = notificar(self.tecnico, Tipo.OT_ASIGNADA, "Rara", url="https://otro.sitio/x")
        self.client.force_login(self.tecnico)
        r = self.client.get(reverse("notificaciones:abrir", args=[n.pk]), **H)
        self.assertRedirects(r, reverse("notificaciones:lista"), fetch_redirect_response=False)
