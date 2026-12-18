"""
Disponibilidad de los técnicos (vacaciones, licencia) al asignar y
programar OT, y apertura automática del período de vacaciones.
"""

from datetime import date, datetime, time, timedelta
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.common.testing import crear_orden_trabajo, crear_roles, crear_usuario
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.services.estado import programar_orden_trabajo
from apps.orden_trabajo.services.tecnico import asignar_tecnico_ot
from apps.orden_trabajo.tests.utils import crear_ot_servicio
from apps.perfil import disponibilidad, servicios
from apps.perfil import vacaciones as vac
from apps.perfil.models import PeriodoVacaciones, Perfil
from apps.portal.forms import AsignarTecnicoForm
from apps.portal.laboral import ficha_laboral
from apps.portal.tecnicos import pendientes_de_respuesta
from apps.usuarios.services.roles import ROL_GERENCIA, ROL_TECNICOS


def a_las_10(dia):
    return timezone.make_aware(datetime.combine(dia, time(10)))


class DisponibilidadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA)
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS, first_name="Ana", last_name="Ruiz")
        cls.otro = crear_usuario(rol=ROL_TECNICOS, first_name="Beto")
        perfil = servicios.perfil_de(cls.tecnico)
        perfil.fecha_ingreso = date(2018, 1, 1)
        perfil.save()
        vac.generar_periodos(cls.tecnico, vac.anio_vigente(), cls.gerente)

    def setUp(self):
        self.desde = timezone.localdate() + timedelta(days=5)
        self.hasta = self.desde + timedelta(days=4)
        if vac.anio_de_fecha(self.hasta) != vac.anio_vigente():
            self.skipTest("Fin de período: las fechas caen en el período siguiente.")

    def vacaciones(self, asignar=True):
        return vac.solicitar(self.tecnico, self.desde, self.hasta, "", self.gerente if asignar else self.tecnico, asignar=asignar)

    def ot(self, dia, estado=EstadoOT.PROGRAMADA):
        orden = crear_orden_trabajo(responsable=self.gerente)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(estado=estado, fecha_programada=a_las_10(dia) if dia else None)
        orden.refresh_from_db()
        return orden

    # ---------------- asignar ----------------

    def test_no_se_asigna_un_tecnico_de_vacaciones_ese_dia(self):
        self.vacaciones()
        orden = self.ot(self.desde + timedelta(days=1))
        with self.assertRaisesMessage(ValidationError, "está de vacaciones"):
            asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)

        # Otro día sí.
        otra = self.ot(self.hasta + timedelta(days=1))
        asignar_tecnico_ot(orden_trabajo=otra, tecnico=self.tecnico, usuario=self.gerente)

    def test_vacaciones_pedidas_sin_respuesta_no_bloquean(self):
        self.vacaciones(asignar=False)
        orden = self.ot(self.desde)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)

    def test_licencia_bloquea_aunque_la_ot_no_tenga_fecha(self):
        Perfil.objects.filter(usuario=self.tecnico).update(estado=Perfil.Estado.LICENCIA)
        orden = self.ot(None, estado=EstadoOT.PENDIENTE)
        with self.assertRaisesMessage(ValidationError, "está de licencia"):
            asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)

    def test_ot_en_curso_se_controla_con_el_dia_de_hoy(self):
        hoy = timezone.localdate()
        if vac.anio_de_fecha(hoy) == vac.anio_vigente():
            vac.solicitar(self.tecnico, hoy, hoy, "", self.gerente, asignar=True)
            orden = self.ot(hoy - timedelta(days=20), estado=EstadoOT.EN_PROCESO)
            with self.assertRaises(ValidationError):
                asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)

    # ---------------- programar ----------------

    def test_no_se_programa_en_dias_de_vacaciones_del_equipo(self):
        self.vacaciones()
        orden = crear_ot_servicio(responsable=self.gerente)   # en borrador, sin fecha
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.otro, usuario=self.gerente)

        with self.assertRaisesMessage(ValidationError, "Ana Ruiz está de vacaciones"):
            programar_orden_trabajo(orden_trabajo=orden, fecha_programada=a_las_10(self.desde))

        programar_orden_trabajo(orden_trabajo=orden, fecha_programada=a_las_10(self.hasta + timedelta(days=1)))
        orden.refresh_from_db()
        self.assertEqual(orden.estado, EstadoOT.PROGRAMADA)

    # ---------------- avisos ----------------

    def test_formulario_del_portal_marca_al_no_disponible(self):
        self.vacaciones()
        form = AsignarTecnicoForm(orden_trabajo=self.ot(self.desde))
        etiquetas = [etiqueta for _valor, etiqueta in form.fields["tecnico"].choices]
        self.assertTrue(any("Ana Ruiz — no disponible: está de vacaciones" in e for e in etiquetas))
        self.assertTrue(any(e.startswith("Beto") and "no disponible" not in e for e in etiquetas))

    def test_asignar_vacaciones_avisa_las_ot_que_se_cruzan(self):
        orden = self.ot(self.desde + timedelta(days=2))
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=self.tecnico, usuario=self.gerente)
        solicitud = self.vacaciones(asignar=False)

        self.client.force_login(self.gerente)
        lista = self.client.get(reverse("personal:lista"), HTTP_HOST="localhost")
        self.assertContains(lista, "Tiene OT programadas en esas fechas")

        url = reverse("personal:solicitud_accion", args=[self.tecnico.pk, solicitud.pk, "aprobar"])
        r = self.client.post(url, follow=True, HTTP_HOST="localhost")
        self.assertContains(r, f"hay que reasignar o reprogramar: {orden.codigo}")

        # Queda como pendiente en el inicio de gerencia.
        titulos = {p.titulo: p for p in pendientes_de_respuesta(self.gerente)}
        pendiente = titulos["OT asignadas a técnicos que no estarán disponibles"]
        self.assertEqual(pendiente.cantidad, 1)
        self.assertIn(orden.codigo, pendiente.detalle[0])
        self.assertEqual(list(disponibilidad.asignaciones_no_disponibles())[0].orden_trabajo, orden)

    def test_agenda_marca_los_dias_de_vacaciones(self):
        self.vacaciones()
        self.client.force_login(self.gerente)
        url = reverse("portal:agenda") + f"?semana={self.desde.isoformat()}"
        r = self.client.get(url, HTTP_HOST="localhost")
        self.assertContains(r, "linea__celda--ausente")
        self.assertContains(r, "Ana Ruiz: Vacaciones")
        self.assertContains(r, "no disponible")


class AperturaAutomaticaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.tecnico = crear_usuario(rol=ROL_TECNICOS)
        perfil = servicios.perfil_de(cls.tecnico)
        perfil.fecha_ingreso = date(2018, 1, 1)
        perfil.save()
        cls.sin_ingreso = crear_usuario(rol=ROL_TECNICOS)
        cls.de_baja = crear_usuario(rol=ROL_TECNICOS)
        Perfil.objects.create(usuario=cls.de_baja, fecha_ingreso=date(2018, 1, 1), estado=Perfil.Estado.BAJA)

    def correr(self, *args):
        salida = StringIO()
        call_command("abrir_periodo_vacaciones", *args, stdout=salida, stderr=StringIO())
        return salida.getvalue()

    def test_abre_el_periodo_vigente_y_se_puede_repetir(self):
        anio = vac.anio_vigente()
        salida = self.correr()
        self.assertIn(f"Período {anio}: abierto para 1 empleado(s)", salida)
        self.assertIn("sin fecha de ingreso cargada", salida)
        self.assertTrue(PeriodoVacaciones.objects.filter(usuario=self.tecnico, anio=anio).exists())
        # Arma la cadena desde el ingreso.
        self.assertEqual(PeriodoVacaciones.objects.filter(usuario=self.tecnico).count(), anio - 2018 + 1)
        self.assertFalse(PeriodoVacaciones.objects.filter(usuario=self.de_baja).exists())

        self.assertIn("abierto para 0 empleado(s); 1 ya lo tenían", self.correr())

    def test_no_abre_un_periodo_futuro(self):
        with self.assertRaisesMessage(CommandError, "se puede abrir a partir del"):
            self.correr("--anio", str(vac.anio_vigente() + 1))

    def test_la_ficha_anuncia_el_periodo_nuevo(self):
        self.correr()
        ficha = ficha_laboral(self.tecnico)
        self.assertEqual(ficha.periodo_nuevo.anio, vac.anio_vigente())

        PeriodoVacaciones.objects.filter(usuario=self.tecnico).update(
            created_at=timezone.now() - timedelta(days=40),
        )
        self.assertIsNone(ficha_laboral(self.tecnico).periodo_nuevo)

        self.client.force_login(self.tecnico)
        PeriodoVacaciones.objects.filter(usuario=self.tecnico).update(created_at=timezone.now())
        r = self.client.get(reverse("portal:inicio"), HTTP_HOST="localhost")
        self.assertContains(r, f"Se abrió tu período {vac.anio_vigente()}")
