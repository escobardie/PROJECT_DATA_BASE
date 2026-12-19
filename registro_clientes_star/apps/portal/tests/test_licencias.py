"""Licencias: reglas, circuito, pantallas y efecto en la disponibilidad."""

import shutil
import tempfile
from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.common.testing import crear_orden_trabajo, crear_roles, crear_usuario
from apps.notificaciones.models import Notificacion
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.services.tecnico import asignar_tecnico_ot
from apps.perfil import licencias as lic
from apps.perfil import servicios
from apps.perfil import vacaciones as vac
from apps.perfil.models import Licencia
from apps.portal.laboral import ficha_laboral
from apps.portal.tecnicos import mis_pendientes, pendientes_de_respuesta, resumen_equipo
from apps.usuarios.services.roles import ROL_GERENCIA, ROL_TECNICOS

MEDIA_PRUEBA = tempfile.mkdtemp()
H = {"HTTP_HOST": "localhost"}
Tipo = Licencia.Tipo


def pdf(nombre="certificado.pdf"):
    return SimpleUploadedFile(nombre, b"%PDF-1.4 prueba", content_type="application/pdf")


@override_settings(MEDIA_ROOT=MEDIA_PRUEBA)
class LicenciasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA)
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS, first_name="Ana", last_name="Ruiz")
        perfil = servicios.perfil_de(cls.tecnico)
        perfil.fecha_ingreso = date(2018, 1, 1)
        perfil.save()
        cls.hoy = timezone.localdate()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_PRUEBA, ignore_errors=True)

    def pedir(self, tipo, desde, dias=1, aprobar=False, **kw):
        return lic.solicitar(
            self.tecnico, tipo, desde, desde + timedelta(days=dias - 1), "", self.gerente if aprobar else self.tecnico,
            aprobar=aprobar, **kw,
        )

    # ------------------------------------------------------------ reglas

    def test_topes_por_tipo(self):
        with self.assertRaisesMessage(ValidationError, "hasta 10 días corridos; pediste 11"):
            self.pedir(Tipo.MATRIMONIO, self.hoy, dias=11)
        with self.assertRaisesMessage(ValidationError, "hasta 1 día corrido"):
            self.pedir(Tipo.FALLECIMIENTO_HERMANO, self.hoy, dias=2)
        licencia = self.pedir(Tipo.ENFERMEDAD, self.hoy, dias=30)   # sin tope
        self.assertEqual(licencia.dias, 30)

    def test_examen_hasta_diez_dias_por_anio(self):
        inicio = date(self.hoy.year, 1, 5)
        for numero in range(5):
            self.pedir(Tipo.EXAMEN, inicio + timedelta(days=numero * 7), dias=2)
        with self.assertRaisesMessage(ValidationError, "hasta 10 días por año"):
            self.pedir(Tipo.EXAMEN, inicio + timedelta(days=60), dias=1)
        # Al año siguiente vuelve a empezar.
        self.pedir(Tipo.EXAMEN, date(self.hoy.year + 1, 1, 5), dias=2)

    def test_no_se_superpone_con_otras_licencias_ni_vacaciones(self):
        self.pedir(Tipo.ENFERMEDAD, self.hoy, dias=3)
        with self.assertRaisesMessage(ValidationError, "Ya hay una licencia"):
            self.pedir(Tipo.OTRA, self.hoy + timedelta(days=2))

        vac.generar_periodos(self.tecnico, vac.anio_vigente(), self.gerente)
        desde = self.hoy + timedelta(days=10)
        if vac.anio_de_fecha(desde + timedelta(days=5)) == vac.anio_vigente():
            vac.solicitar(self.tecnico, desde, desde + timedelta(days=4), "", self.gerente, asignar=True)
            with self.assertRaisesMessage(ValidationError, "se cruzan con vacaciones"):
                self.pedir(Tipo.OTRA, desde + timedelta(days=1))
            with self.assertRaisesMessage(ValidationError, "se cruzan con una licencia"):
                vac.solicitar(self.tecnico, self.hoy + timedelta(days=1), self.hoy + timedelta(days=1), "", self.tecnico)

    def test_no_antes_del_ingreso(self):
        with self.assertRaisesMessage(ValidationError, "anteriores a su ingreso"):
            self.pedir(Tipo.OTRA, date(2017, 6, 1))

    # ---------------------------------------------------------- circuito

    def test_circuito_y_avisos(self):
        licencia = self.pedir(Tipo.ENFERMEDAD, self.hoy, dias=2)
        self.assertEqual(licencia.estado, Licencia.Estado.PENDIENTE)
        self.assertTrue(licencia.falta_certificado)
        aviso = Notificacion.objects.get(usuario=self.gerente)
        self.assertIn("Ana Ruiz pidió licencia por enfermedad inculpable", aviso.titulo)
        self.assertIn("Falta el certificado", aviso.texto)

        with self.assertRaisesMessage(ValidationError, "motivo"):
            lic.rechazar(licencia, self.gerente, "")
        lic.aprobar(licencia, self.gerente)
        self.assertTrue(
            Notificacion.objects.filter(usuario=self.tecnico, titulo__startswith="Te aprobaron la licencia").exists()
        )
        with self.assertRaises(ValidationError):
            lic.cancelar(licencia, self.tecnico)   # el empleado no cancela una aprobada
        lic.cancelar(licencia, self.gerente, gestiona=True)

    # --------------------------------------------------- disponibilidad

    def test_licencia_aprobada_bloquea_y_se_muestra(self):
        self.pedir(Tipo.ENFERMEDAD, self.hoy, dias=5, aprobar=True)

        orden = crear_orden_trabajo(responsable=self.gerente)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(
            estado=EstadoOT.PROGRAMADA,
            fecha_programada=timezone.make_aware(datetime.combine(self.hoy + timedelta(days=2), time(10))),
        )
        orden.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "está de licencia (enfermedad inculpable)"):
            asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)

        fila = next(f for f in resumen_equipo() if f.tecnico == self.tecnico)
        self.assertEqual(fila.estado[0], "licencia")
        self.assertEqual(ficha_laboral(self.tecnico).estado, ("licencia", "De licencia"))

        self.client.force_login(self.gerente)
        agenda = self.client.get(reverse("portal:agenda") + f"?semana={self.hoy.isoformat()}", **H)
        self.assertContains(agenda, "Ana Ruiz: Licencia")

    def test_pendientes(self):
        self.pedir(Tipo.MATRIMONIO, self.hoy + timedelta(days=30), dias=10)
        titulos = {p.titulo for p in pendientes_de_respuesta(self.gerente)}
        self.assertIn("Licencias para aprobar o rechazar", titulos)
        self.assertIn("Licencias sin certificado", {p.titulo for p in mis_pendientes(self.tecnico)})

    # ---------------------------------------------------------- pantallas

    def test_empleado_pide_con_certificado_y_lo_descarga(self):
        self.client.force_login(self.tecnico)
        url = reverse("perfil:licencias")
        r = self.client.post(url, {
            "tipo": Tipo.NACIMIENTO, "fecha_desde": self.hoy.isoformat(),
            "fecha_hasta": (self.hoy + timedelta(days=1)).isoformat(), "motivo": "Nació Juan",
            "certificado": pdf("partida.pdf"),
        }, **H)
        self.assertRedirects(r, url, fetch_redirect_response=False)
        licencia = Licencia.objects.get()
        self.assertEqual((licencia.estado, licencia.certificado_nombre), ("pendiente", "partida.pdf"))

        pagina = self.client.get(url, **H)
        self.assertContains(pagina, "Nacimiento de hijo")
        self.assertContains(pagina, "Certificado: partida.pdf")

        descarga = self.client.get(reverse("perfil:certificado", args=[licencia.pk]), **H)
        self.assertEqual(descarga.status_code, 200)
        descarga.close()

        # Un técnico no entra a la sección de gerencia.
        r = self.client.get(reverse("personal:licencias", args=[self.tecnico.pk]), **H)
        self.assertNotEqual(r.status_code, 200)

    def test_gerencia_carga_aprobada_y_responde_desde_la_lista(self):
        self.client.force_login(self.gerente)
        url = reverse("personal:licencias", args=[self.tecnico.pk])
        self.client.post(url, {
            "tipo": Tipo.OTRA, "fecha_desde": self.hoy.isoformat(), "fecha_hasta": self.hoy.isoformat(),
        }, **H)
        self.assertEqual(Licencia.objects.get().estado, Licencia.Estado.APROBADA)

        pedida = self.pedir(Tipo.ENFERMEDAD, self.hoy + timedelta(days=5))
        lista = self.client.get(reverse("personal:lista"), **H)
        self.assertContains(lista, "Licencias pendientes de respuesta (1)")

        accion = reverse("personal:licencia_accion", args=[self.tecnico.pk, pedida.pk, "rechazar"])
        self.client.post(accion, {"respuesta": "Sin certificado", "siguiente": "lista"}, **H)
        pedida.refresh_from_db()
        self.assertEqual((pedida.estado, pedida.respuesta), ("rechazada", "Sin certificado"))

    def test_adjuntar_certificado_despues(self):
        licencia = self.pedir(Tipo.ENFERMEDAD, self.hoy)
        self.client.force_login(self.tecnico)
        r = self.client.post(
            reverse("perfil:licencia_accion", args=[licencia.pk, "certificado"]),
            {"certificado": pdf("medico.pdf")}, follow=True, **H,
        )
        licencia.refresh_from_db()
        self.assertEqual(licencia.certificado_nombre, "medico.pdf")
        self.assertFalse(licencia.falta_certificado)

        r = self.client.post(
            reverse("perfil:licencia_accion", args=[licencia.pk, "certificado"]),
            {"certificado": SimpleUploadedFile("virus.exe", b"MZ")}, follow=True, **H,
        )
        self.assertContains(r, "Subí un PDF, JPG, PNG o WEBP")
