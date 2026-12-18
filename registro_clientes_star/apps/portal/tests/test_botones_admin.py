"""
Botones que el admin ya ofrecía y ahora están en el portal:
circuito con el cliente de la OT, retiro de archivos de la OT
y archivos del proyecto.
"""

from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.common.choices import EstadoAceptacionOTChoices, EstadoOrdenTrabajoChoices as EstadoOT
from apps.orden_trabajo.tests.utils import crear_ot_proyecto

from .test_operacion import OperacionTestCase
from .test_proyectos import ProyectoTestCase


def _pdf(nombre="plano.pdf"):
    return SimpleUploadedFile(nombre, b"%PDF-1.4 contenido", "application/pdf")


class CircuitoClienteOTTests(OperacionTestCase):

    def setUp(self):
        self.orden = crear_ot_proyecto(titulo="Obra nueva", estado=EstadoOT.BORRADOR)
        self.entrar(self.gerente)

    def _acciones(self):
        respuesta = self.get("portal:ot_detalle", self.orden.pk)
        return [item["accion"].clave for item in respuesta.context["acciones"]]

    def _hasta_programada(self):
        self.accion_ot(self.orden, "recepcion")
        self.accion_ot(
            self.orden, "programar",
            {"fecha_programada": (timezone.localtime() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")},
        )
        self.orden.refresh_from_db()

    def test_recepcion_desde_el_portal(self):
        self.assertIn("recepcion", self._acciones())
        self.accion_ot(self.orden, "recepcion")

        self.orden.refresh_from_db()
        self.assertEqual(self.orden.usuario_recepcion_solicitud, self.gerente)
        self.assertNotIn("recepcion", self._acciones())

    def test_envio_y_aceptacion(self):
        self._hasta_programada()
        self.assertIn("envio", self._acciones())

        self.accion_ot(self.orden, "envio")
        self.orden.refresh_from_db()
        self.assertEqual(self.orden.usuario_envio_cliente, self.gerente)

        acciones = self._acciones()
        self.assertIn("aceptacion", acciones)
        self.assertIn("rechazo", acciones)

        self.accion_ot(self.orden, "aceptacion")
        self.orden.refresh_from_db()
        self.assertEqual(self.orden.estado_aceptacion, EstadoAceptacionOTChoices.ACEPTADA)
        self.assertContains(self.get("portal:ot_detalle", self.orden.pk), "Respuesta del cliente")

    def test_rechazo(self):
        self._hasta_programada()
        self.accion_ot(self.orden, "envio")
        self.accion_ot(self.orden, "rechazo")

        self.orden.refresh_from_db()
        self.assertEqual(self.orden.estado_aceptacion, EstadoAceptacionOTChoices.RECHAZADA)

    def test_ot_de_servicio_no_pide_aceptacion(self):
        orden = self.ot  # OT de servicio contratado
        respuesta = self.get("portal:ot_detalle", orden.pk)
        claves = [item["accion"].clave for item in respuesta.context["acciones"]]
        for clave in ("envio", "aceptacion", "rechazo"):
            self.assertNotIn(clave, claves)

    def test_auditor_no_ve_el_circuito(self):
        self.entrar(self.auditor)
        self.assertEqual(self._acciones(), [])


class RetiroArchivoOTTests(OperacionTestCase):

    def _subir(self):
        self.post("portal:ot_archivo_subir", self.ot.pk, datos={"archivo": _pdf()})
        return self.ot.archivos.get()

    def test_retirar_archivo(self):
        self.entrar(self.gerente)
        archivo = self._subir()

        self.assertContains(self.get("portal:ot_detalle", self.ot.pk), "Retirar archivo")
        self.post(
            "portal:ot_archivo_retirar", self.ot.pk, archivo.pk,
            datos={"motivo": "Se subió por error"},
        )

        archivo.refresh_from_db()
        self.assertFalse(archivo.is_active)
        self.assertEqual(archivo.motivo_retiro, "Se subió por error")
        self.assertEqual(self.get("portal:ot_archivo", self.ot.pk, archivo.pk).status_code, 404)

    def test_retiro_sin_motivo_no_hace_nada(self):
        self.entrar(self.gerente)
        archivo = self._subir()
        self.post("portal:ot_archivo_retirar", self.ot.pk, archivo.pk, datos={"motivo": ""})

        archivo.refresh_from_db()
        self.assertTrue(archivo.is_active)

    def test_auditor_no_retira(self):
        self.entrar(self.gerente)
        archivo = self._subir()

        self.entrar(self.auditor)
        self.assertNotContains(self.get("portal:ot_detalle", self.ot.pk), "Retirar archivo")
        self.post("portal:ot_archivo_retirar", self.ot.pk, archivo.pk, datos={"motivo": "x"})
        archivo.refresh_from_db()
        self.assertTrue(archivo.is_active)


@mock.patch("apps.portal.views.proyecto.google_drive_esta_conectado", return_value=False)
class ArchivosProyectoTests(ProyectoTestCase):

    def _subir(self, **extra):
        datos = {"archivo": _pdf(), "descripcion": "Plano de planta"}
        datos.update(extra)
        return self.post("portal:proyecto_archivo_subir", self.proyecto.pk, datos=datos)

    def test_adjuntar_ver_y_retirar(self, _drive):
        self.entrar(self.gerente)
        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)
        self.assertContains(ficha, "Adjuntar archivo")
        self.assertNotIn("origen", ficha.context["form_archivo"].fields)

        self._subir()
        archivo = self.proyecto.archivos.get()
        self.assertEqual(archivo.usuario, self.gerente)

        respuesta = self.get("portal:proyecto_archivo", self.proyecto.pk, archivo.pk)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta["Content-Disposition"].startswith("inline"))

        self.post(
            "portal:proyecto_archivo_retirar", self.proyecto.pk, archivo.pk,
            datos={"motivo": "Versión vieja"},
        )
        archivo.refresh_from_db()
        self.assertFalse(archivo.is_active)

    def test_con_drive_conectado_se_elige_donde_guardar(self, drive):
        drive.return_value = True
        self.entrar(self.gerente)
        form = self.get("portal:proyecto_detalle", self.proyecto.pk).context["form_archivo"]
        self.assertIn("origen", form.fields)

    def test_auditor_ve_pero_no_adjunta(self, _drive):
        self.entrar(self.gerente)
        self._subir()

        self.entrar(self.auditor)
        ficha = self.get("portal:proyecto_detalle", self.proyecto.pk)
        self.assertNotIn("form_archivo", ficha.context)
        self.assertContains(ficha, "plano")

        self._subir(descripcion="otro")
        self.assertEqual(self.proyecto.archivos.count(), 1)
