"""
Tests de roles y permisos: helpers de roles, permisos generales
(services/permisos.py) y reglas sobre objetos concretos
(permissions/rules.py), con los grupos reales de crear_roles.
"""


from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.instalacion.models import Instalacion
from apps.orden_trabajo.models import OrdenTrabajoTecnico
from apps.proyecto.models import Proyecto
from apps.usuarios.permissions import rules
from apps.usuarios.services import permisos, roles
from apps.usuarios.services.querysets import filtrar_proyectos


def _asignar_tecnico(orden_trabajo, tecnico):
    return OrdenTrabajoTecnico.objects.create(
        orden_trabajo=orden_trabajo,
        tecnico=tecnico,
    )


class _ConRoles(TestCase):
    """Base: un usuario por rol, con los permisos reales."""

    @classmethod
    def setUpTestData(cls):
        t.crear_roles()

        cls.superadmin = t.crear_usuario(superusuario=True)
        cls.gerencia = t.crear_usuario(rol=t.ROL_GERENCIA)
        cls.auditor = t.crear_usuario(rol=t.ROL_AUDITORES)
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.creador = t.crear_usuario(rol=t.ROL_CREADORES_PROYECTO)
        cls.sin_rol = t.crear_usuario()


# ======================================================
# ROLES
# ======================================================

class RolesTests(_ConRoles):
    """Helpers de pertenencia a roles (services/roles.py)."""

    def test_es_superadmin_por_superusuario_o_grupo(self):
        """Es superadmin el superusuario o quien está en SUPERADMIN."""

        del_grupo = t.crear_usuario(rol=t.ROL_SUPERADMIN)

        self.assertTrue(roles.es_superadmin(self.superadmin))
        self.assertTrue(roles.es_superadmin(del_grupo))
        self.assertFalse(roles.es_superadmin(self.gerencia))

    def test_usuario_anonimo_no_tiene_roles(self):
        """Un anónimo o None no pertenece a ningún rol."""

        for usuario in (None, AnonymousUser()):
            with self.subTest(usuario=usuario):
                self.assertFalse(roles.es_superadmin(usuario))
                self.assertFalse(roles.es_gerencia(usuario))
                self.assertEqual(roles.obtener_nombres_grupos(usuario), set())

    def test_roles_especificos(self):
        """Cada helper reconoce únicamente su grupo."""

        self.assertTrue(roles.es_gerencia(self.gerencia))
        self.assertTrue(roles.es_auditor(self.auditor))
        self.assertTrue(roles.es_tecnico(self.tecnico))
        self.assertTrue(roles.es_creador_proyecto(self.creador))
        self.assertFalse(roles.es_tecnico(self.gerencia))
        self.assertFalse(roles.es_auditor(self.tecnico))

    def test_interno_externo(self):
        """Clasifica usuarios internos y externos según su rol."""

        cliente = t.crear_usuario(rol=t.ROL_USUARIOS_CLIENTE)

        self.assertTrue(roles.es_usuario_interno(self.tecnico))
        self.assertTrue(roles.es_usuario_interno(self.superadmin))
        self.assertFalse(roles.es_usuario_interno(cliente))
        self.assertTrue(roles.es_usuario_externo(cliente))
        self.assertFalse(roles.es_usuario_interno(self.sin_rol))

    def test_acceso_global(self):
        """Superadmin, gerencia y auditores tienen acceso global."""

        self.assertTrue(roles.tiene_acceso_global(self.superadmin))
        self.assertTrue(roles.tiene_acceso_global(self.gerencia))
        self.assertTrue(roles.tiene_acceso_global(self.auditor))
        self.assertFalse(roles.tiene_acceso_global(self.tecnico))
        self.assertFalse(roles.tiene_acceso_global(self.creador))

    def test_pertenece_a_todos(self):
        """pertenece_a_todos exige todos los grupos; vacío es True."""

        self.assertTrue(roles.pertenece_a_todos(self.tecnico, []))
        self.assertTrue(
            roles.pertenece_a_todos(self.tecnico, [t.ROL_TECNICOS])
        )
        self.assertFalse(
            roles.pertenece_a_todos(
                self.tecnico,
                [t.ROL_TECNICOS, t.ROL_GERENCIA],
            )
        )


# ======================================================
# PERMISOS GENERALES
# ======================================================

class PermisosGeneralesTests(_ConRoles):
    """Permisos por rol de services/permisos.py."""

    def test_costos_de_proyecto(self):
        """Solo superadmin, gerencia y auditores ven costos."""

        self.assertTrue(permisos.puede_ver_costos_proyecto(self.superadmin))
        self.assertTrue(permisos.puede_ver_costos_proyecto(self.gerencia))
        self.assertTrue(permisos.puede_ver_costos_proyecto(self.auditor))
        self.assertFalse(permisos.puede_ver_costos_proyecto(self.tecnico))
        self.assertFalse(permisos.puede_ver_costos_proyecto(self.creador))

    def test_usuario_inactivo_sin_permisos(self):
        """Un usuario inactivo pierde todos los permisos."""

        inactivo = t.crear_usuario(rol=t.ROL_GERENCIA, is_active=False)

        self.assertFalse(permisos.puede_ver_costos_proyecto(inactivo))
        self.assertFalse(permisos.puede_ver_proyectos(inactivo))

    def test_crear_proyectos(self):
        """Pueden crear proyectos gerencia y creadores, no técnicos ni auditores."""

        self.assertTrue(permisos.puede_crear_proyectos(self.gerencia))
        self.assertTrue(permisos.puede_crear_proyectos(self.creador))
        self.assertFalse(permisos.puede_crear_proyectos(self.auditor))
        self.assertFalse(permisos.puede_crear_proyectos(self.tecnico))

    def test_eliminar_proyectos_solo_superadmin(self):
        """Solo un superadministrador puede eliminar proyectos."""

        self.assertTrue(permisos.puede_eliminar_proyectos(self.superadmin))
        self.assertFalse(permisos.puede_eliminar_proyectos(self.gerencia))

    def test_facturar_orden_trabajo(self):
        """Facturan OT superadmin y gerencia; técnicos no."""

        self.assertTrue(permisos.puede_facturar_orden_trabajo(self.gerencia))
        self.assertFalse(permisos.puede_facturar_orden_trabajo(self.tecnico))
        self.assertFalse(permisos.puede_facturar_orden_trabajo(self.auditor))

    def test_cerrar_orden_trabajo(self):
        """Técnicos y gerencia pueden cerrar OT; auditores no."""

        self.assertTrue(permisos.puede_cerrar_orden_trabajo(self.tecnico))
        self.assertTrue(permisos.puede_cerrar_orden_trabajo(self.gerencia))
        self.assertFalse(permisos.puede_cerrar_orden_trabajo(self.auditor))

    def test_credenciales_de_dispositivo(self):
        """Técnicos ven credenciales; auditores y clientes no."""

        cliente = t.crear_usuario(rol=t.ROL_USUARIOS_CLIENTE)

        self.assertTrue(permisos.puede_ver_credenciales_dispositivo(self.tecnico))
        self.assertFalse(permisos.puede_ver_credenciales_dispositivo(self.auditor))
        self.assertFalse(permisos.puede_ver_credenciales_dispositivo(cliente))

    def test_administrar_roles_solo_superadmin(self):
        """Solo un superadministrador administra roles."""

        self.assertTrue(permisos.puede_administrar_roles(self.superadmin))
        self.assertFalse(permisos.puede_administrar_roles(self.gerencia))


# ======================================================
# REGLAS SOBRE PROYECTOS
# ======================================================

class ReglasProyectoTests(_ConRoles):
    """Alcance y edición de proyectos concretos."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.cliente_cuenta = t.crear_cliente()
        cls.proyecto_tecnico = t.crear_proyecto(
            sucursal=t.crear_sucursal(cliente=cls.cliente_cuenta),
        )
        cls.proyecto_ajeno = t.crear_proyecto()

        ot = t.crear_orden_trabajo(proyecto=cls.proyecto_tecnico)
        _asignar_tecnico(ot, cls.tecnico)

        cls.usuario_cliente = t.crear_usuario(
            rol=t.ROL_USUARIOS_CLIENTE,
            cuenta_cliente=cls.cliente_cuenta,
        )

    def _visibles(self, usuario):
        return set(filtrar_proyectos(usuario, Proyecto.objects.all()))

    def test_filtrar_proyectos_acceso_global(self):
        """Gerencia y auditores ven todos los proyectos."""

        todos = {self.proyecto_tecnico, self.proyecto_ajeno}

        self.assertEqual(self._visibles(self.gerencia), todos)
        self.assertEqual(self._visibles(self.auditor), todos)

    def test_filtrar_proyectos_tecnico(self):
        """Un técnico solo ve proyectos con OT donde está asignado."""

        self.assertEqual(self._visibles(self.tecnico), {self.proyecto_tecnico})

    def test_filtrar_proyectos_usuario_cliente(self):
        """Un usuario cliente solo ve los proyectos de su cuenta."""

        self.assertEqual(
            self._visibles(self.usuario_cliente),
            {self.proyecto_tecnico},
        )

    def test_filtrar_proyectos_sin_rol(self):
        """Un usuario sin rol no ve proyectos."""

        self.assertEqual(self._visibles(self.sin_rol), set())

    def test_puede_ver_proyecto_usuario_cliente(self):
        """El usuario cliente ve el proyecto de su cuenta y no el ajeno."""

        self.assertTrue(
            rules.puede_ver_proyecto(self.usuario_cliente, self.proyecto_tecnico)
        )
        self.assertFalse(
            rules.puede_ver_proyecto(self.usuario_cliente, self.proyecto_ajeno)
        )

    def test_tecnico_ve_solo_los_proyectos_de_sus_ot(self):
        """
        El técnico consulta los proyectos de las OT a las que está
        asignado (en modo lectura), y ningún otro.
        """

        self.assertTrue(rules.puede_ver_proyecto(self.tecnico, self.proyecto_tecnico))
        self.assertFalse(rules.puede_ver_proyecto(self.tecnico, self.proyecto_ajeno))

    def test_tecnico_abre_el_proyecto_sin_precios(self):
        """
        En el admin, el técnico ve la planilla con ítems y cantidades,
        pero ni precios ni costos ni el resumen con importes.
        """

        t.crear_detalle(proyecto=self.proyecto_tecnico, cantidad="2")
        self.client.force_login(self.tecnico)

        respuesta = self.client.get(
            reverse("admin:proyecto_proyecto_change", args=[self.proyecto_tecnico.pk]),
            HTTP_HOST="localhost",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'id="planilla-ventas"')
        self.assertContains(respuesta, "field-cantidad")
        for oculto in ("field-precio_unitario", "field-costo_ref", 'data-rp="total"'):
            self.assertNotContains(respuesta, oculto)

    def test_tecnico_no_abre_proyectos_ajenos(self):
        """Un proyecto sin OT del técnico no se puede abrir."""

        self.client.force_login(self.tecnico)

        respuesta = self.client.get(
            reverse("admin:proyecto_proyecto_change", args=[self.proyecto_ajeno.pk]),
            HTTP_HOST="localhost",
        )

        self.assertIn(respuesta.status_code, (302, 403, 404))

    def test_puede_editar_proyecto_por_rol(self):
        """Editan gerencia y el creador (solo los suyos); auditores y técnicos no."""

        proyecto = self.proyecto_tecnico

        self.assertTrue(rules.puede_editar_proyecto(self.gerencia, proyecto))
        # Sin creador registrado (proyectos anteriores): solo gerencia.
        self.assertFalse(rules.puede_editar_proyecto(self.creador, proyecto))
        proyecto.creado_por = self.creador
        self.assertTrue(rules.puede_editar_proyecto(self.creador, proyecto))
        proyecto.creado_por = self.gerencia
        self.assertFalse(rules.puede_editar_proyecto(self.creador, proyecto))
        proyecto.creado_por = None
        self.assertFalse(rules.puede_editar_proyecto(self.auditor, proyecto))
        self.assertFalse(rules.puede_editar_proyecto(self.tecnico, proyecto))

    def test_costos_del_proyecto_concreto(self):
        """El técnico ve el proyecto pero no sus costos; el auditor sí."""

        proyecto = self.proyecto_tecnico

        self.assertTrue(rules.puede_ver_costos_del_proyecto(self.auditor, proyecto))
        self.assertFalse(rules.puede_ver_costos_del_proyecto(self.tecnico, proyecto))
        self.assertFalse(
            rules.puede_ver_costos_del_proyecto(self.usuario_cliente, proyecto)
        )

    def test_proyecto_sin_guardar_no_es_visible(self):
        """Un proyecto sin guardar nunca es visible."""

        self.assertFalse(rules.puede_ver_proyecto(self.gerencia, Proyecto()))


# ======================================================
# REGLAS SOBRE OT E INSTALACIONES
# ======================================================

class ReglasOrdenTrabajoTests(_ConRoles):
    """Visibilidad y edición de OT e instalaciones por técnicos."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        cls.ot_asignada = t.crear_orden_trabajo()
        cls.ot_ajena = t.crear_orden_trabajo()
        _asignar_tecnico(cls.ot_asignada, cls.tecnico)

        hoy = timezone.localdate()
        cls.instalacion_asignada = Instalacion.objects.create(
            orden_trabajo=cls.ot_asignada,
            fecha_programada=hoy,
        )
        cls.instalacion_ajena = Instalacion.objects.create(
            orden_trabajo=cls.ot_ajena,
            fecha_programada=hoy,
        )

    def test_tecnico_ve_solo_ot_asignadas(self):
        """El técnico ve únicamente las OT donde está asignado."""

        self.assertTrue(rules.puede_ver_orden_trabajo(self.tecnico, self.ot_asignada))
        self.assertFalse(rules.puede_ver_orden_trabajo(self.tecnico, self.ot_ajena))

    def test_tecnico_edita_solo_ot_asignadas(self):
        """El técnico edita únicamente las OT donde está asignado."""

        self.assertTrue(
            rules.puede_editar_orden_trabajo(self.tecnico, self.ot_asignada)
        )
        self.assertFalse(
            rules.puede_editar_orden_trabajo(self.tecnico, self.ot_ajena)
        )

    def test_tecnico_desasignado_no_edita(self):
        """Una asignación inactiva no habilita la edición."""

        tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        asignacion = _asignar_tecnico(self.ot_ajena, tecnico)
        asignacion.is_active = False
        asignacion.save()

        self.assertFalse(rules.puede_editar_orden_trabajo(tecnico, self.ot_ajena))

    def test_auditor_ve_pero_no_edita_ot(self):
        """El auditor consulta cualquier OT pero no la modifica."""

        self.assertTrue(rules.puede_ver_orden_trabajo(self.auditor, self.ot_ajena))
        self.assertFalse(rules.puede_editar_orden_trabajo(self.auditor, self.ot_ajena))

    def test_gerencia_ve_todas_las_instalaciones(self):
        """Gerencia ve cualquier instalación."""

        self.assertTrue(
            rules.puede_ver_instalacion(self.gerencia, self.instalacion_ajena)
        )

    def test_tecnico_ve_instalacion_solo_si_esta_asignado_a_la_ot(self):
        """El técnico ve la instalación solo si está asignado a su OT."""

        self.assertTrue(
            rules.puede_ver_instalacion(self.tecnico, self.instalacion_asignada)
        )
        self.assertFalse(
            rules.puede_ver_instalacion(self.tecnico, self.instalacion_ajena)
        )


class CacheGruposTests(TestCase):
    """La consulta de grupos se guarda en el usuario y se renueva sola."""

    def test_los_roles_se_consultan_una_vez(self):
        usuario = t.crear_usuario(rol=t.ROL_TECNICOS)

        with self.assertNumQueries(1):
            self.assertTrue(roles.es_tecnico(usuario))
            self.assertFalse(roles.es_gerencia(usuario))
            self.assertTrue(roles.es_usuario_interno(usuario))
            self.assertFalse(roles.tiene_acceso_global(usuario))

    def test_cambiar_grupos_limpia_la_cache(self):
        from django.contrib.auth.models import Group

        usuario = t.crear_usuario(rol=t.ROL_TECNICOS)
        self.assertFalse(roles.es_gerencia(usuario))

        gerencia, _ = Group.objects.get_or_create(name=t.ROL_GERENCIA)
        usuario.groups.add(gerencia)
        self.assertTrue(roles.es_gerencia(usuario))

        usuario.groups.clear()
        self.assertFalse(roles.es_tecnico(usuario))
