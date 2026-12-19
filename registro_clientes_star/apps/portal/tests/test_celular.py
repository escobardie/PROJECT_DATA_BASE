"""Uso desde el celular: app instalable, varias fotos y firma en pantalla."""

import base64
import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.common import testing as t
from apps.common.choices import EstadoInstalacionChoices
from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.instalacion.models import Instalacion
from apps.orden_trabajo.models import OrdenTrabajoArchivo, OrdenTrabajoSeguimiento
from apps.orden_trabajo.services import asignar_tecnico_ot
from apps.orden_trabajo.tests.utils import crear_instalacion, crear_ot_servicio
from apps.portal.firma import FirmaField

HOST = {"HTTP_HOST": "localhost"}
MEDIA_TEMPORAL = tempfile.mkdtemp(prefix="portal-celular-")


def firma_png(con_trazo=True, formato="PNG"):
    imagen = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    if con_trazo:
        ImageDraw.Draw(imagen).line((20, 80, 120, 30, 260, 90), fill=(17, 24, 39, 255), width=3)
    salida = BytesIO()
    imagen.convert("RGB" if formato == "JPEG" else "RGBA").save(salida, formato)
    tipo = "png" if formato == "PNG" else "jpeg"
    return f"data:image/{tipo};base64," + base64.b64encode(salida.getvalue()).decode()


class AppInstalableTests(TestCase):
    def test_manifiesto_service_worker_y_sin_conexion_son_publicos(self):
        manifiesto = self.client.get(reverse("portal:manifiesto"), **HOST)
        self.assertEqual(manifiesto.status_code, 200)
        datos = manifiesto.json()
        self.assertEqual((datos["start_url"], datos["scope"], datos["display"]), ("/app/", "/app/", "standalone"))
        self.assertTrue(any(i.get("purpose") == "maskable" for i in datos["icons"]))

        sw = self.client.get(reverse("portal:service_worker"), **HOST)
        self.assertEqual(sw["Service-Worker-Allowed"], "/app/")
        self.assertIn(b"/app/sin-conexion/", sw.content)

        self.assertContains(self.client.get(reverse("portal:sin_conexion"), **HOST), "Sin conexión")

    def test_el_portal_enlaza_el_manifiesto(self):
        t.crear_roles()
        self.client.force_login(t.crear_usuario(rol=t.ROL_GERENCIA))
        inicio = self.client.get(reverse("portal:inicio"), **HOST)
        self.assertContains(inicio, 'rel="manifest"')
        self.assertContains(inicio, 'data-service-worker="/app/sw.js"')


class FirmaFieldTests(SimpleTestCase):
    def test_valida_la_firma(self):
        campo = FirmaField(required=False)
        archivo = campo.clean(firma_png())
        self.assertTrue(archivo.read().startswith(b"\x89PNG"))
        self.assertIsNone(campo.clean(""))

        for valor, mensaje in (
            (firma_png(con_trazo=False), "La firma está vacía."),
            (firma_png(formato="JPEG"), "La firma no es válida"),
            ("data:image/png;base64,no-es-base64!!", "La firma no es válida"),
            ("data:image/png;base64," + base64.b64encode(b"texto").decode(), "La firma no es válida"),
        ):
            with self.subTest(mensaje=mensaje), self.assertRaisesMessage(Exception, mensaje):
                campo.clean(valor)

        with self.assertRaisesMessage(Exception, "obligatorio"):
            FirmaField(required=True).clean("")


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class FotosYFirmaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        t.crear_roles()
        cls.superadmin = t.crear_usuario(superusuario=True)
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.ot = crear_ot_servicio(titulo="Cámaras", estado=EstadoOT.PENDIENTE)
        asignar_tecnico_ot(orden_trabajo=cls.ot, tecnico=cls.tecnico, usuario=cls.superadmin, es_principal=True)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    def subir(self, archivos, descripcion=""):
        return self.client.post(
            reverse("portal:ot_archivo_subir", args=[self.ot.pk]),
            {"archivo": archivos, "descripcion": descripcion}, follow=True, **HOST,
        )

    def foto(self, nombre):
        return SimpleUploadedFile(nombre, b"\xff\xd8contenido", "image/jpeg")

    def test_varias_fotos_juntas(self):
        self.client.force_login(self.tecnico)
        respuesta = self.subir([self.foto("a.jpg"), self.foto("b.jpg"), self.foto("c.jpg")], "Tablero")
        self.assertContains(respuesta, "Se adjuntaron 3 archivos.")
        self.assertEqual(OrdenTrabajoArchivo.objects.filter(orden_trabajo=self.ot, descripcion="Tablero").count(), 3)

    def test_si_una_falla_no_se_sube_ninguna(self):
        from unittest import mock

        from django.core.exceptions import ValidationError

        from apps.orden_trabajo.services.archivo import adjuntar_archivo_ot

        def falla_la_segunda(**datos):
            if datos["archivo"].name == "b.jpg":
                raise ValidationError("No se pudo guardar.")
            return adjuntar_archivo_ot(**datos)

        self.client.force_login(self.tecnico)
        with mock.patch("apps.portal.views.ot.adjuntar_archivo_ot", side_effect=falla_la_segunda):
            respuesta = self.subir([self.foto("a.jpg"), self.foto("b.jpg")])
        self.assertContains(respuesta, "No se pudo guardar. (b.jpg)")
        self.assertFalse(OrdenTrabajoArchivo.objects.filter(orden_trabajo=self.ot).exists())

    def test_tope_de_archivos_por_envio(self):
        self.client.force_login(self.tecnico)
        respuesta = self.subir([self.foto(f"{n}.jpg") for n in range(11)])
        self.assertContains(respuesta, "hasta 10 archivos")
        self.assertFalse(OrdenTrabajoArchivo.objects.filter(orden_trabajo=self.ot).exists())

    def finalizar(self, datos):
        self.client.force_login(self.tecnico)
        accion = reverse("portal:ot_accion", args=[self.ot.pk, "iniciar"])
        self.client.post(accion, {}, **HOST)
        return self.client.post(
            reverse("portal:ot_accion", args=[self.ot.pk, "finalizar"]), datos, follow=True, **HOST,
        )

    def test_finalizar_ot_con_firma(self):
        self.finalizar({"finalizar-recibido_por": "Juana Gómez", "finalizar-firma": firma_png()})
        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.FINALIZADA)
        archivo = OrdenTrabajoArchivo.objects.get(orden_trabajo=self.ot)
        self.assertEqual(archivo.descripcion, "Firma de conformidad de Juana Gómez")
        self.assertTrue(archivo.archivo.name.endswith(".png"))

    def test_finalizar_sin_firma_deja_novedad_con_el_nombre(self):
        self.finalizar({"finalizar-recibido_por": "Juana Gómez"})
        self.assertTrue(
            OrdenTrabajoSeguimiento.objects.filter(
                orden_trabajo=self.ot, comentario__contains="recibido por Juana Gómez",
            ).exists()
        )

    def test_firma_sin_nombre_no_finaliza(self):
        respuesta = self.finalizar({"finalizar-firma": firma_png()})
        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.EN_PROCESO)
        self.assertContains(respuesta, "Indicá quién firma.")
        self.assertFalse(OrdenTrabajoArchivo.objects.filter(orden_trabajo=self.ot).exists())

    def test_conformidad_de_instalacion_con_firma(self):
        instalacion = crear_instalacion(self.ot)
        ahora = timezone.now()
        Instalacion.objects.filter(pk=instalacion.pk).update(
            estado=EstadoInstalacionChoices.FINALIZADA, fecha_inicio=ahora, fecha_finalizacion=ahora,
        )
        self.client.force_login(self.superadmin)
        self.client.post(
            reverse("portal:instalacion_accion", args=[instalacion.pk, "conformidad"]),
            {"conformidad-recibido_por": "Juana Gómez", "conformidad-firma": firma_png()}, **HOST,
        )
        instalacion = Instalacion.objects.get(pk=instalacion.pk)
        self.assertEqual(instalacion.recibido_por, "Juana Gómez")
        self.assertTrue(instalacion.firma_conformidad.name.endswith(".png"))

        detalle = self.client.get(reverse("portal:instalacion_detalle", args=[instalacion.pk]), **HOST)
        self.assertContains(detalle, reverse("portal:instalacion_firma", args=[instalacion.pk]))
        imagen = self.client.get(reverse("portal:instalacion_firma", args=[instalacion.pk]), **HOST)
        self.assertEqual((imagen.status_code, imagen["Content-Type"]), (200, "image/png"))
        imagen.close()

        # Sin acceso a la instalación, tampoco a la firma.
        self.client.force_login(t.crear_usuario(rol=t.ROL_TECNICOS))
        ajena = self.client.get(reverse("portal:instalacion_firma", args=[instalacion.pk]), **HOST)
        self.assertNotEqual(ajena.status_code, 200)


class VersionEstaticosTests(TestCase):
    def test_los_enlaces_llevan_la_version_del_contenido(self):
        from apps.portal.context_processors import version_estaticos

        login = self.client.get(reverse("login"), **HOST)
        self.assertContains(login, f"portal/css/portal.css?v={version_estaticos()}")
