"""
Etapa 1 del portal: OT e instalaciones según el rol.

Cada acción se prueba de punta a punta (POST → servicio →
estado guardado) y con los roles que no deben poder hacerla.
"""

import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoOrdenTrabajoChoices as EstadoOT,
    TipoOrdenTrabajoChoices,
)
from apps.instalacion.models import InstalacionDispositivo
from apps.orden_trabajo.services import asignar_tecnico_ot
from apps.orden_trabajo.tests.utils import crear_instalacion, crear_ot_servicio


HOST = {"HTTP_HOST": "localhost"}
MEDIA_TEMPORAL = tempfile.mkdtemp(prefix="portal-tests-")


def crear_dispositivo_catalogo():
    from apps.dispositivo.models import (
        Dispositivo,
        Marca,
        ModeloDispositivo,
        TipoDispositivo,
    )

    modelo = ModeloDispositivo.objects.create(
        marca=Marca.objects.create(nombre=f"Marca {t._n()}"),
        tipo_dispositivo=TipoDispositivo.objects.create(nombre=f"Tipo {t._n()}"),
        nombre=f"Modelo {t._n()}",
    )

    return Dispositivo.objects.create(
        modelo=modelo,
        nombre_comercial=f"Cámara {t._n()}",
        item_catalogo=t.crear_item(tipo="DISPOSITIVO"),
    )


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class OperacionTestCase(TestCase):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        t.crear_roles()

        cls.superadmin = t.crear_usuario(superusuario=True)
        cls.gerente = t.crear_usuario(rol=t.ROL_GERENCIA)
        cls.auditor = t.crear_usuario(rol=t.ROL_AUDITORES)
        cls.creador = t.crear_usuario(rol=t.ROL_CREADORES_PROYECTO)
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.otro_tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)

        cls.ot = crear_ot_servicio(
            titulo="Mantenimiento de cámaras",
            estado=EstadoOT.PENDIENTE,
        )
        cls.ot_ajena = crear_ot_servicio(
            titulo="Revisión de alarma",
            estado=EstadoOT.PENDIENTE,
        )

        cls._asignar(cls.ot, cls.tecnico)
        cls._asignar(cls.ot_ajena, cls.otro_tecnico)

    @classmethod
    def _asignar(cls, orden, tecnico):
        asignar_tecnico_ot(
            orden_trabajo=orden,
            tecnico=tecnico,
            usuario=cls.superadmin,
            es_principal=True,
        )

    def entrar(self, usuario):
        self.client.force_login(usuario)

    def get(self, nombre, *args, **params):
        return self.client.get(reverse(nombre, args=args), params, **HOST)

    def post(self, nombre, *args, datos=None, **extra):
        return self.client.post(reverse(nombre, args=args), datos or {}, **HOST, **extra)

    def accion_ot(self, orden, accion, datos=None):
        return self.post("portal:ot_accion", orden.pk, accion, datos=datos)

    def mensajes(self, respuesta):
        return [str(m) for m in respuesta.wsgi_request._messages]


# ======================================================
# LISTADO DE OT
# ======================================================

class ListadoOTTests(OperacionTestCase):

    def _codigos(self, respuesta):
        return {orden.codigo for orden in respuesta.context["ordenes"]}

    def test_tecnico_ve_solo_las_suyas(self):
        self.entrar(self.tecnico)
        self.assertEqual(self._codigos(self.get("portal:ot_lista")), {self.ot.codigo})

    def test_gerencia_y_auditoria_ven_todas(self):
        for usuario in (self.gerente, self.auditor):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertEqual(
                    self._codigos(self.get("portal:ot_lista")),
                    {self.ot.codigo, self.ot_ajena.codigo},
                )

    def test_creador_de_proyectos_no_tiene_el_modulo(self):
        self.entrar(self.creador)
        self.assertEqual(self.get("portal:ot_lista").status_code, 403)

    def test_busqueda_y_filtro(self):
        self.entrar(self.gerente)
        self.assertEqual(
            self._codigos(self.get("portal:ot_lista", q="alarma")),
            {self.ot_ajena.codigo},
        )
        self.assertEqual(
            self._codigos(self.get("portal:ot_lista", estado=EstadoOT.FINALIZADA)),
            set(),
        )

    def test_avisa_ot_sin_tecnico(self):
        crear_ot_servicio(titulo="Sin nadie", estado=EstadoOT.PENDIENTE)
        self.entrar(self.gerente)
        self.assertContains(self.get("portal:ot_lista"), "Sin técnico asignado")

    def test_para_hoy_en_el_inicio(self):
        self.ot.estado = EstadoOT.EN_PROCESO
        self.ot.save(update_fields=["estado"])

        self.entrar(self.tecnico)
        respuesta = self.get("portal:inicio")

        self.assertEqual([o.pk for o in respuesta.context["para_hoy"]], [self.ot.pk])
        self.assertContains(respuesta, "Para hoy")


# ======================================================
# DETALLE Y ACCIONES DE OT
# ======================================================

class DetalleOTTests(OperacionTestCase):

    def test_tecnico_abre_su_ot_con_acciones(self):
        self.entrar(self.tecnico)
        respuesta = self.get("portal:ot_detalle", self.ot.pk)

        self.assertEqual(respuesta.status_code, 200)
        claves = [item["accion"].clave for item in respuesta.context["acciones"]]
        self.assertIn("iniciar", claves)
        self.assertIn("form_seguimiento", respuesta.context)
        self.assertIn("form_archivo", respuesta.context)

    def test_ot_ajena_es_404(self):
        self.entrar(self.tecnico)
        self.assertEqual(self.get("portal:ot_detalle", self.ot_ajena.pk).status_code, 404)
        self.assertEqual(self.accion_ot(self.ot_ajena, "iniciar").status_code, 404)

    def test_auditor_ve_sin_acciones(self):
        self.entrar(self.auditor)
        respuesta = self.get("portal:ot_detalle", self.ot.pk)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["acciones"], [])
        self.assertNotIn("form_seguimiento", respuesta.context)

    def test_cancelar_ot_con_motivo(self):
        self.entrar(self.tecnico)
        self.accion_ot(self.ot, "cancelar", {"cancelar-motivo": "No corresponde"})
        self.ot.refresh_from_db()
        self.assertNotEqual(self.ot.estado, EstadoOT.CANCELADA)

        self.entrar(self.gerente)
        self.accion_ot(self.ot, "cancelar", {})
        self.ot.refresh_from_db()
        self.assertNotEqual(self.ot.estado, EstadoOT.CANCELADA)

        self.accion_ot(self.ot, "cancelar", {"cancelar-motivo": "Cliente reprogramó todo"})
        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.CANCELADA)
        self.assertEqual(self.ot.usuario_cancelacion, self.gerente)
        ficha = self.get("portal:ot_detalle", self.ot.pk)
        self.assertContains(ficha, "Cliente reprogramó todo")

    def test_ciclo_iniciar_pausar_reanudar_finalizar(self):
        self.entrar(self.tecnico)

        for accion, estado in (
            ("iniciar", EstadoOT.EN_PROCESO),
            ("pausar", EstadoOT.PAUSADA),
            ("reanudar", EstadoOT.EN_PROCESO),
            ("finalizar", EstadoOT.FINALIZADA),
        ):
            with self.subTest(accion=accion):
                respuesta = self.accion_ot(self.ot, accion)
                self.assertRedirects(
                    respuesta,
                    reverse("portal:ot_detalle", args=[self.ot.pk]),
                    fetch_redirect_response=False,
                )
                self.ot.refresh_from_db()
                self.assertEqual(self.ot.estado, estado)

        self.assertEqual(self.ot.usuario_finalizacion, self.tecnico)

    def test_iniciar_con_fecha_indicada(self):
        self.entrar(self.tecnico)
        self.accion_ot(self.ot, "iniciar", {"iniciar-fecha": "2026-12-01T08:30"})

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.EN_PROCESO)
        self.assertEqual(self.ot.fecha_inicio.strftime("%d/%m %H:%M"), "01/12 11:30")  # UTC

    def test_accion_no_permitida_avisa_y_no_cambia(self):
        self.entrar(self.auditor)
        respuesta = self.accion_ot(self.ot, "iniciar")

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.PENDIENTE)
        self.assertTrue(any("No se puede" in m for m in self.mensajes(respuesta)))

    def test_accion_fuera_de_estado(self):
        self.entrar(self.tecnico)
        self.accion_ot(self.ot, "pausar")  # todavía no se inició

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.PENDIENTE)

    def test_accion_inexistente_y_get(self):
        self.entrar(self.gerente)
        self.assertEqual(self.accion_ot(self.ot, "borrar").status_code, 404)
        self.assertEqual(
            self.client.get(
                reverse("portal:ot_accion", args=[self.ot.pk, "iniciar"]), **HOST,
            ).status_code,
            405,
        )

    def test_programar_requiere_fecha(self):
        self.entrar(self.gerente)
        respuesta = self.accion_ot(self.ot, "programar")

        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.PENDIENTE)
        self.assertTrue(self.mensajes(respuesta))

        self.accion_ot(self.ot, "programar", {"programar-fecha_programada": "2027-01-10T09:00"})
        self.ot.refresh_from_db()
        self.assertEqual(self.ot.estado, EstadoOT.PROGRAMADA)


# ======================================================
# SEGUIMIENTO Y ARCHIVOS
# ======================================================

class SeguimientoArchivosTests(OperacionTestCase):

    def test_tecnico_registra_novedad(self):
        self.entrar(self.tecnico)
        self.post("portal:ot_seguimiento", self.ot.pk, datos={"comentario": "Se cambió la fuente."})

        seguimiento = self.ot.seguimientos.get()
        self.assertEqual(seguimiento.usuario, self.tecnico)
        self.assertContains(
            self.get("portal:ot_detalle", self.ot.pk), "Se cambió la fuente.",
        )

    def test_auditor_no_registra_novedades(self):
        self.entrar(self.auditor)
        self.post("portal:ot_seguimiento", self.ot.pk, datos={"comentario": "Hola"})
        self.assertFalse(self.ot.seguimientos.exists())

    def test_novedad_vacia(self):
        self.entrar(self.tecnico)
        self.post("portal:ot_seguimiento", self.ot.pk, datos={"comentario": ""})
        self.assertFalse(self.ot.seguimientos.exists())

    def test_adjuntar_y_ver_foto(self):
        self.entrar(self.tecnico)
        self.post(
            "portal:ot_archivo_subir",
            self.ot.pk,
            datos={
                "archivo": SimpleUploadedFile("foto.jpg", b"\xff\xd8contenido", "image/jpeg"),
                "descripcion": "Tablero",
            },
        )

        archivo = self.ot.archivos.get()
        self.assertEqual(archivo.usuario, self.tecnico)

        respuesta = self.get("portal:ot_archivo", self.ot.pk, archivo.pk)
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta["Content-Disposition"].startswith("inline"))

    def test_html_subido_se_descarga(self):
        self.entrar(self.gerente)
        self.post(
            "portal:ot_archivo_subir",
            self.ot.pk,
            datos={"archivo": SimpleUploadedFile("nota.html", b"<script>x</script>", "text/html")},
        )

        archivo = self.ot.archivos.get()
        respuesta = self.get("portal:ot_archivo", self.ot.pk, archivo.pk)
        self.assertTrue(respuesta["Content-Disposition"].startswith("attachment"))

    def test_archivo_de_ot_ajena_es_404(self):
        self.entrar(self.gerente)
        self.post(
            "portal:ot_archivo_subir",
            self.ot_ajena.pk,
            datos={"archivo": SimpleUploadedFile("a.pdf", b"%PDF", "application/pdf")},
        )
        archivo = self.ot_ajena.archivos.get()

        self.entrar(self.tecnico)
        self.assertEqual(self.get("portal:ot_archivo", self.ot_ajena.pk, archivo.pk).status_code, 404)
        # Tampoco sirve combinar su OT con el archivo de otra.
        self.assertEqual(self.get("portal:ot_archivo", self.ot.pk, archivo.pk).status_code, 404)


# ======================================================
# INSTALACIONES
# ======================================================

class InstalacionTests(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.ot_instalacion = crear_ot_servicio(
            tipo=TipoOrdenTrabajoChoices.INSTALACION,
            titulo="Instalación CCTV",
            estado=EstadoOT.EN_PROCESO,
        )
        cls._asignar(cls.ot_instalacion, cls.tecnico)
        cls.dispositivo = crear_dispositivo_catalogo()

    def _instalacion(self):
        self.ot_instalacion.refresh_from_db()
        return self.ot_instalacion.instalacion

    def _accion(self, instalacion, accion, datos=None):
        return self.post("portal:instalacion_accion", instalacion.pk, accion, datos=datos)

    def test_flujo_completo_del_tecnico(self):
        self.entrar(self.tecnico)

        # 1. El detalle avisa que falta el seguimiento; lo registra
        #    y genera la instalación desde la OT.
        respuesta = self.get("portal:ot_detalle", self.ot_instalacion.pk)
        self.assertEqual(
            respuesta.context["faltantes_instalacion"],
            ["registrar al menos una novedad de seguimiento"],
        )
        self.post(
            "portal:ot_seguimiento",
            self.ot_instalacion.pk,
            datos={"comentario": "Relevamiento hecho."},
        )
        self.assertEqual(
            self.get("portal:ot_detalle", self.ot_instalacion.pk).context["faltantes_instalacion"],
            [],
        )
        respuesta = self.accion_ot(
            self.ot_instalacion,
            "crear_instalacion",
            {"crear_instalacion-fecha_programada": timezone.localdate().isoformat()},
        )
        self.assertEqual(self.mensajes(respuesta), ["Instalación generada."])
        instalacion = self._instalacion()
        self.assertEqual(instalacion.estado, EstadoInstalacionChoices.PENDIENTE)

        # 2. La ve y aparece en su listado.
        self.assertEqual(self.get("portal:instalacion_detalle", instalacion.pk).status_code, 200)
        self.assertIn(
            instalacion, list(self.get("portal:instalacion_lista").context["instalaciones"]),
        )

        # 3. Programa e inicia.
        hoy = timezone.localdate().isoformat()
        self._accion(instalacion, "programar", {"programar-fecha_programada": hoy})
        respuesta = self._accion(instalacion, "iniciar")
        self.assertIn("Instalación iniciada.", self.mensajes(respuesta))
        instalacion.refresh_from_db()
        self.assertEqual(instalacion.estado, EstadoInstalacionChoices.EN_PROCESO)

        # 4. Sin equipos no se puede finalizar: el servicio lo explica.
        respuesta = self._accion(instalacion, "finalizar")
        instalacion.refresh_from_db()
        self.assertEqual(instalacion.estado, EstadoInstalacionChoices.EN_PROCESO)
        self.assertTrue(any("dispositivo" in m for m in self.mensajes(respuesta)))

        # 5. Carga un equipo con credenciales.
        self.post(
            "portal:instalacion_equipo_nuevo",
            instalacion.pk,
            datos={
                "dispositivo": self.dispositivo.pk,
                "ubicacion": "Recepción",
                "estado": "INSTALADO",
                "numero_serie": "sn-001",
                "direccion_ip": "192.168.0.10",
                "usuario_acceso": "admin",
                "contrasena_acceso": "secreta",
            },
        )
        equipo = instalacion.dispositivos.get()
        self.assertEqual(equipo.numero_serie, "SN-001")
        self.assertEqual(equipo.contrasena_acceso, "secreta")

        # 6. Finaliza y registra la conformidad.
        self._accion(instalacion, "finalizar")
        self._accion(instalacion, "conformidad", {"conformidad-recibido_por": "Juana Gómez"})
        instalacion.refresh_from_db()
        self.assertEqual(instalacion.estado, EstadoInstalacionChoices.FINALIZADA)
        self.assertEqual(instalacion.recibido_por, "Juana Gómez")
        self.assertEqual(instalacion.usuario_conformidad, self.tecnico)

    def test_editar_equipo_conserva_la_contrasena(self):
        instalacion = crear_instalacion(self.ot_instalacion)
        equipo = InstalacionDispositivo.objects.create(
            instalacion=instalacion,
            dispositivo=self.dispositivo,
            ubicacion="Depósito",
            contrasena_acceso="original",
        )

        self.entrar(self.tecnico)
        respuesta = self.get("portal:instalacion_equipo", instalacion.pk, equipo.pk)
        self.assertNotContains(respuesta, "original")  # no se precarga en el formulario

        self.post(
            "portal:instalacion_equipo",
            instalacion.pk,
            equipo.pk,
            datos={"ubicacion": "Oficina", "estado": "INSTALADO", "contrasena_acceso": ""},
        )
        equipo.refresh_from_db()
        self.assertEqual(equipo.ubicacion, "Oficina")
        self.assertEqual(equipo.contrasena_acceso, "original")
        self.assertEqual(equipo.dispositivo, self.dispositivo)

    def test_credenciales_solo_para_quien_puede_verlas(self):
        instalacion = crear_instalacion(self.ot_instalacion)
        InstalacionDispositivo.objects.create(
            instalacion=instalacion,
            dispositivo=self.dispositivo,
            ubicacion="Depósito",
            usuario_acceso="admin",
            contrasena_acceso="clave-equipo",
        )

        self.entrar(self.tecnico)
        self.assertContains(self.get("portal:instalacion_detalle", instalacion.pk), "clave-equipo")

        self.entrar(self.auditor)
        respuesta = self.get("portal:instalacion_detalle", instalacion.pk)
        self.assertNotContains(respuesta, "clave-equipo")
        self.assertFalse(respuesta.context["editar_dispositivos"])
        self.assertEqual(
            self.get("portal:instalacion_equipo_nuevo", instalacion.pk).status_code, 302,
        )

    def test_tecnico_ajeno_no_ve_la_instalacion(self):
        instalacion = crear_instalacion(self.ot_instalacion)

        self.entrar(self.otro_tecnico)
        self.assertEqual(self.get("portal:instalacion_detalle", instalacion.pk).status_code, 404)
        self.assertEqual(
            self.get("portal:instalacion_equipo_nuevo", instalacion.pk).status_code, 404,
        )
        self.assertEqual(self._accion(instalacion, "cancelar").status_code, 404)

    def test_muestra_los_tecnicos_de_la_ot(self):
        instalacion = crear_instalacion(self.ot_instalacion)

        self.entrar(self.gerente)
        respuesta = self.get("portal:instalacion_detalle", instalacion.pk)
        self.assertEqual(
            [a.tecnico for a in respuesta.context["tecnicos"]], [self.tecnico],
        )
