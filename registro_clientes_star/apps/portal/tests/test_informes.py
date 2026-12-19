"""Informes mensuales: técnicos y ausencias para sueldos."""

from datetime import date, datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.common.testing import crear_orden_trabajo, crear_roles, crear_usuario
from apps.orden_trabajo.models import OrdenTrabajo
from apps.orden_trabajo.services.tecnico import asignar_tecnico_ot
from apps.perfil import licencias as lic
from apps.perfil import servicios
from apps.perfil import vacaciones as vac
from apps.portal import informes as inf
from apps.usuarios.services.roles import ROL_GERENCIA, ROL_TECNICOS

H = {"HTTP_HOST": "localhost"}


def momento(dia, hora):
    return timezone.make_aware(datetime.combine(dia, time(hora)))


class MesTests(TestCase):
    def test_mes(self):
        mes = inf.Mes.desde_texto("2026-02")
        self.assertEqual((mes.primero, mes.ultimo, mes.nombre), (date(2026, 2, 1), date(2026, 2, 28), "Febrero 2026"))
        self.assertEqual((mes.anterior.clave, mes.siguiente.clave), ("2026-01", "2026-03"))
        self.assertEqual(inf.Mes.desde_texto("2026-13", date(2025, 5, 3)).clave, "2025-05")
        self.assertEqual(inf.Mes.desde_texto("basura", date(2025, 5, 3)).clave, "2025-05")
        self.assertEqual(inf.dias_en_el_mes(date(2026, 1, 28), date(2026, 2, 3), mes), 3)


class InformesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        crear_roles()
        cls.gerente = crear_usuario(rol=ROL_GERENCIA)
        cls.ana = crear_usuario(rol=ROL_TECNICOS, first_name="Ana", last_name="Ruiz")
        cls.beto = crear_usuario(rol=ROL_TECNICOS, first_name="Beto", last_name="Sosa")
        for tecnico in (cls.ana, cls.beto):
            perfil = servicios.perfil_de(tecnico)
            perfil.fecha_ingreso = date(2015, 1, 1)
            perfil.cuil = "20-12345678-6" if tecnico == cls.ana else ""
            perfil.save()
        cls.hoy = timezone.localdate()
        cls.mes = inf.Mes(cls.hoy.year, cls.hoy.month)

    def finalizada(self, tecnico, programada, inicio, fin):
        orden = crear_orden_trabajo(responsable=self.gerente)
        asignar_tecnico_ot(orden_trabajo=orden, tecnico=tecnico, usuario=self.gerente)
        OrdenTrabajo.objects.filter(pk=orden.pk).update(
            estado=EstadoOT.FINALIZADA, fecha_programada=programada, fecha_inicio=inicio, fecha_finalizacion=fin,
        )
        return orden

    def test_informe_tecnicos(self):
        primero = self.mes.primero
        # A tiempo: 3 horas.
        self.finalizada(self.ana, momento(primero, 9), momento(primero, 9), momento(primero, 12))
        # Empezada 2 días tarde: 5 horas.
        self.finalizada(
            self.ana, momento(primero, 9), momento(primero + timedelta(days=2), 8),
            momento(primero + timedelta(days=2), 13),
        )
        # Finalizada el mes anterior: no cuenta.
        anterior = self.mes.anterior.primero
        self.finalizada(self.beto, momento(anterior, 9), momento(anterior, 9), momento(anterior, 10))

        lic.solicitar(self.beto, "otra", primero, primero + timedelta(days=1), "", self.gerente, aprobar=True)

        filas = {f.tecnico: f for f in inf.informe_tecnicos(self.mes)}
        ana, beto = filas[self.ana], filas[self.beto]
        self.assertEqual((ana.finalizadas, ana.a_tiempo, ana.con_atraso), (2, 1, 1))
        self.assertEqual((ana.porcentaje_a_tiempo, ana.atraso_promedio, ana.duracion_promedio), (50, 2.0, 4.0))
        self.assertEqual(ana.asignadas, 2)
        self.assertEqual((beto.finalizadas, beto.dias_licencia), (0, 2))
        self.assertEqual(inf.totales_tecnicos(list(filas.values())).finalizadas, 2)

    def test_ausencias_recortadas_al_mes(self):
        anio = vac.anio_de_fecha(self.mes.primero)
        vac.generar_periodos(self.ana, anio, self.gerente)
        # Vacaciones que empiezan 2 días antes del mes.
        desde = self.mes.primero - timedelta(days=2)
        if vac.anio_de_fecha(desde) == anio:
            vac.solicitar(self.ana, desde, desde + timedelta(days=6), "", self.gerente, asignar=True)
        lic.solicitar(
            self.beto, "enfermedad", self.mes.ultimo, self.mes.ultimo + timedelta(days=4), "Gripe", self.gerente,
            aprobar=True,
        )
        lic.solicitar(self.beto, "otra", self.mes.primero + timedelta(days=9), self.mes.primero + timedelta(days=9),
                      "", self.beto)   # pendiente: no cuenta

        ausencias = inf.ausencias_del_mes(self.mes)
        licencia = next(a for a in ausencias if a.empleado == self.beto)
        self.assertEqual((licencia.dias_en_el_mes, licencia.dias_totales, licencia.certificado), (1, 5, False))
        self.assertEqual(len([a for a in ausencias if a.empleado == self.beto]), 1)
        if vac.anio_de_fecha(desde) == anio:
            vacaciones = next(a for a in ausencias if a.empleado == self.ana)
            self.assertEqual((vacaciones.dias_en_el_mes, vacaciones.cuil), (5, "20-12345678-6"))

        resumen = {r.nombre: r for r in inf.resumen_por_empleado(ausencias)}
        self.assertEqual(resumen["Beto Sosa"].licencias, {"Enfermedad inculpable": 1})

    def test_pantalla_y_exportacion(self):
        lic.solicitar(self.beto, "otra", self.hoy, self.hoy, "Trámite", self.gerente, aprobar=True)
        self.client.force_login(self.gerente)
        url = reverse("portal:informes")

        pagina = self.client.get(url, **H)
        self.assertContains(pagina, "Ana Ruiz")
        self.assertContains(pagina, self.mes.nombre)

        pagina = self.client.get(url + "?informe=ausencias", **H)
        self.assertContains(pagina, "Licencia: Otra")

        csv = self.client.get(url + f"?informe=ausencias&mes={self.mes.clave}&exportar=csv", **H)
        self.assertEqual(csv["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn(f"ausencias-{self.mes.clave}", csv["Content-Disposition"])
        contenido = b"".join(csv.streaming_content).decode("utf-8")
        self.assertIn("Empleado;CUIL;Tipo", contenido)
        self.assertIn("Beto Sosa;;Licencia: Otra", contenido)

        csv = self.client.get(url + "?exportar=csv", **H)
        self.assertIn("Técnico;OT finalizadas", b"".join(csv.streaming_content).decode("utf-8"))

    def test_solo_gerencia(self):
        self.client.force_login(self.ana)
        self.assertNotEqual(self.client.get(reverse("portal:informes"), **H).status_code, 200)
        self.client.force_login(self.gerente)
        inicio = self.client.get(reverse("portal:inicio"), **H)
        self.assertContains(inicio, reverse("portal:informes"))
