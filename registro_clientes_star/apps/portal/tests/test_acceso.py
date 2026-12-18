"""
Acceso al portal según el rol: login, redirecciones, menú,
resumen de inicio y mixins de permisos.
"""

from django.db import connection
from django.http import Http404, HttpResponse
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.views.generic import DetailView

from apps.common import testing as t
from apps.common.choices import EstadoOrdenTrabajoChoices
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.services import asignar_tecnico_ot
from apps.portal.mixins import ObjetoAutorizadoMixin
from apps.usuarios.permissions import puede_ver_orden_trabajo
from apps.usuarios.services.permisos import puede_ver_ordenes_trabajo
from apps.usuarios.services.querysets import filtrar_ordenes_trabajo


HOST = {"HTTP_HOST": "localhost"}
CLAVE = "clave-prueba-123"


class PortalTestCase(TestCase):

    @classmethod
    def setUpTestData(cls):
        t.crear_roles()

        cls.superadmin = t.crear_usuario(superusuario=True)
        cls.gerente = t.crear_usuario(rol=t.ROL_GERENCIA, first_name="Gerda")
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS, first_name="Tomás")
        cls.otro_tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.creador = t.crear_usuario(rol=t.ROL_CREADORES_PROYECTO)

        # Una OT asignada al técnico y otra a un compañero.
        cls.ot_propia = t.crear_orden_trabajo(
            estado=EstadoOrdenTrabajoChoices.PENDIENTE,
        )
        cls.ot_ajena = t.crear_orden_trabajo(
            estado=EstadoOrdenTrabajoChoices.EN_PROCESO,
        )

        for orden, tecnico in (
            (cls.ot_propia, cls.tecnico),
            (cls.ot_ajena, cls.otro_tecnico),
        ):
            asignar_tecnico_ot(
                orden_trabajo=orden,
                tecnico=tecnico,
                usuario=cls.superadmin,
            )

        t.crear_proyecto()

    def get(self, nombre_o_url, usuario=None):
        if usuario:
            self.client.force_login(usuario)

        url = nombre_o_url if nombre_o_url.startswith("/") else reverse(nombre_o_url)

        return self.client.get(url, **HOST)


# ======================================================
# LOGIN, LOGOUT Y REDIRECCIONES
# ======================================================

class LoginTests(PortalTestCase):

    def test_raiz_lleva_al_portal(self):
        respuesta = self.get("/")
        self.assertRedirects(
            respuesta, reverse("portal:inicio"), fetch_redirect_response=False,
        )

    def test_sin_sesion_pide_login(self):
        respuesta = self.get("portal:inicio")
        self.assertRedirects(
            respuesta,
            f"{reverse('login')}?next={reverse('portal:inicio')}",
            fetch_redirect_response=False,
        )

    def test_pagina_de_login(self):
        respuesta = self.get("login")
        self.assertEqual(respuesta.status_code, 200)
        self.assertTemplateUsed(respuesta, "portal/login.html")

    def test_login_correcto_va_al_inicio(self):
        respuesta = self.client.post(
            reverse("login"),
            {"username": self.tecnico.email, "password": CLAVE},
            **HOST,
        )
        self.assertRedirects(
            respuesta, reverse("portal:inicio"), fetch_redirect_response=False,
        )

    def test_login_incorrecto_muestra_error(self):
        respuesta = self.client.post(
            reverse("login"),
            {"username": self.tecnico.email, "password": "otra"},
            **HOST,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["form"].errors)

    def test_con_sesion_el_login_redirige(self):
        respuesta = self.get("login", self.tecnico)
        self.assertRedirects(
            respuesta, reverse("portal:inicio"), fetch_redirect_response=False,
        )

    def test_logout_por_post(self):
        self.client.force_login(self.tecnico)
        respuesta = self.client.post(reverse("logout"), **HOST)
        self.assertRedirects(respuesta, reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_el_admin_sigue_funcionando(self):
        respuesta = self.get("admin:index", self.superadmin)
        self.assertEqual(respuesta.status_code, 200)


# ======================================================
# ACCESO SEGÚN EL ROL
# ======================================================

class AccesoPorRolTests(PortalTestCase):

    def test_roles_internos_entran(self):
        for usuario in (
            self.superadmin, self.gerente, self.tecnico, self.creador,
        ):
            with self.subTest(usuario=usuario.email):
                respuesta = self.get("portal:inicio", usuario)
                self.assertEqual(respuesta.status_code, 200)
                self.assertTemplateUsed(respuesta, "portal/inicio.html")

    def test_auditor_entra(self):
        auditor = t.crear_usuario(rol=t.ROL_AUDITORES)
        self.assertEqual(self.get("portal:inicio", auditor).status_code, 200)

    def test_externo_con_admin_vuelve_al_admin(self):
        cliente = t.crear_usuario(rol=t.ROL_USUARIOS_CLIENTE)
        respuesta = self.get("portal:inicio", cliente)
        self.assertRedirects(
            respuesta, reverse("admin:index"), fetch_redirect_response=False,
        )

    def test_externo_sin_admin_no_tiene_acceso(self):
        proveedor = t.crear_usuario(rol=t.ROL_PROVEEDORES, is_staff=False)
        respuesta = self.get("portal:inicio", proveedor)
        self.assertEqual(respuesta.status_code, 403)
        self.assertTemplateUsed(respuesta, "portal/sin_acceso.html")

    def test_usuario_sin_rol_no_tiene_acceso(self):
        sin_rol = t.crear_usuario(is_staff=False)
        self.assertEqual(self.get("portal:inicio", sin_rol).status_code, 403)


# ======================================================
# MENÚ Y RESUMEN DE INICIO
# ======================================================

class InicioTests(PortalTestCase):

    def _tarjetas(self, respuesta):
        return {tarjeta.titulo: tarjeta for tarjeta in respuesta.context["tarjetas"]}

    def test_tecnico_ve_solo_sus_ot(self):
        tarjetas = self._tarjetas(self.get("portal:inicio", self.tecnico))

        ot = tarjetas["Mis órdenes de trabajo abiertas"]
        self.assertEqual(ot.total, 1)
        self.assertIn(("Pendiente", 1), ot.por_estado)
        self.assertIn(("En proceso", 0), ot.por_estado)
        self.assertIn("Mis instalaciones pendientes", tarjetas)
        self.assertNotIn("Proyectos en curso", tarjetas)

    def test_gerencia_ve_todo(self):
        tarjetas = self._tarjetas(self.get("portal:inicio", self.gerente))

        self.assertEqual(tarjetas["Órdenes de trabajo abiertas"].total, 2)
        self.assertIn("Instalaciones pendientes", tarjetas)
        self.assertIn("Proyectos en curso", tarjetas)

    def test_creador_de_proyectos_no_ve_ot(self):
        tarjetas = self._tarjetas(self.get("portal:inicio", self.creador))

        self.assertEqual(list(tarjetas), ["Proyectos en curso"])

    def test_saludo_y_rol(self):
        respuesta = self.get("portal:inicio", self.tecnico)
        self.assertContains(respuesta, "Hola, Tomás")
        self.assertEqual(respuesta.context["roles"], ["Técnico"])

    def test_menu_marca_inicio_y_ofrece_el_admin_al_staff(self):
        menu = self.get("portal:inicio", self.tecnico).context["menu"]
        etiquetas = [entrada["etiqueta"] for entrada in menu]

        self.assertEqual(etiquetas[0], "Inicio")
        self.assertTrue(menu[0]["activa"])
        self.assertIn("Administración", etiquetas)

    def test_menu_sin_admin_para_quien_no_es_staff(self):
        tecnico = t.crear_usuario(rol=t.ROL_TECNICOS, is_staff=False)
        etiquetas = [
            entrada["etiqueta"]
            for entrada in self.get("portal:inicio", tecnico).context["menu"]
        ]
        self.assertNotIn("Administración", etiquetas)

    def test_consultas_acotadas(self):
        """Los roles se consultan una sola vez por request."""
        self.client.force_login(self.gerente)
        self.client.get(reverse("portal:inicio"), **HOST)  # calienta la sesión

        with CaptureQueriesContext(connection) as consultas:
            self.client.get(reverse("portal:inicio"), **HOST)

        consultas_grupos = [
            consulta["sql"]
            for consulta in consultas.captured_queries
            if 'SELECT "auth_group"."name"' in consulta["sql"]
        ]
        self.assertEqual(len(consultas_grupos), 1)


# ======================================================
# MIXINS DE PERMISOS
# ======================================================

class _VistaOrdenPrueba(ObjetoAutorizadoMixin, DetailView):
    """Vista mínima que usa las tres capas de autorización."""

    model = OrdenTrabajo
    permiso_modulo = staticmethod(puede_ver_ordenes_trabajo)
    filtro_alcance = staticmethod(filtrar_ordenes_trabajo)
    regla_ver = staticmethod(puede_ver_orden_trabajo)

    def get(self, request, *args, **kwargs):
        return HttpResponse(self.get_object().pk)


class MixinsTests(PortalTestCase):

    def _llamar(self, usuario, orden):
        request = RequestFactory().get("/", **HOST)
        request.user = usuario
        return _VistaOrdenPrueba.as_view()(request, pk=orden.pk)

    def test_tecnico_ve_su_ot(self):
        respuesta = self._llamar(self.tecnico, self.ot_propia)
        self.assertEqual(respuesta.status_code, 200)

    def test_tecnico_no_ve_ot_ajena(self):
        with self.assertRaises(Http404):
            self._llamar(self.tecnico, self.ot_ajena)

    def test_gerencia_ve_cualquier_ot(self):
        respuesta = self._llamar(self.gerente, self.ot_ajena)
        self.assertEqual(respuesta.status_code, 200)

    def test_sin_permiso_de_modulo_es_403(self):
        respuesta = self._llamar(self.creador, self.ot_propia)
        self.assertEqual(respuesta.status_code, 403)
