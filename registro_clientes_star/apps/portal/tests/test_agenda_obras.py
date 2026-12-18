"""
Días estimados de obra y agenda de obras mensual.
"""

from datetime import date

from django.test import SimpleTestCase

from apps.common import testing as t
from apps.common.choices import EstadoPresupuestoTelecomChoices, EstadoProyectoChoices, RespuestaClienteProyectoChoices
from apps.common.dias_habiles import dias_de_obra, fin_de_obra
from apps.telecom.models import PresupuestoTelecom
from apps.telecom.tests import _crear_presupuesto, _crear_zona

from .test_operacion import OperacionTestCase

# Jueves 3 de diciembre de 2026.
JUEVES = date(2026, 12, 3)


class DiasHabilesTests(SimpleTestCase):

    def test_saltea_fines_de_semana(self):
        self.assertEqual(
            dias_de_obra(JUEVES, 5),
            [date(2026, 12, d) for d in (3, 4, 7, 8, 9)],
        )
        self.assertEqual(fin_de_obra(JUEVES, 5), date(2026, 12, 9))

    def test_si_arranca_un_sabado_empieza_el_lunes(self):
        self.assertEqual(dias_de_obra(date(2026, 12, 5), 2), [date(2026, 12, 7), date(2026, 12, 8)])

    def test_sin_datos(self):
        self.assertEqual(dias_de_obra(None, 3), [])
        self.assertEqual(dias_de_obra(JUEVES, None), [])
        self.assertIsNone(fin_de_obra(JUEVES, 0))


class AgendaObrasTests(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.confirmado = t.crear_proyecto(nombre="CCTV depósito")
        type(cls.confirmado).objects.filter(pk=cls.confirmado.pk).update(
            estado=EstadoProyectoChoices.APROBADO, fecha_planificada=JUEVES, dias_estimados=5,
        )
        cls.tentativo = t.crear_proyecto(nombre="Alarma oficina")
        type(cls.tentativo).objects.filter(pk=cls.tentativo.pk).update(
            estado=EstadoProyectoChoices.PLANIFICADO, fecha_planificada=date(2026, 12, 14), dias_estimados=2,
        )
        cls.borrador = t.crear_proyecto(nombre="Borrador sin agenda")
        type(cls.borrador).objects.filter(pk=cls.borrador.pk).update(
            fecha_planificada=JUEVES, dias_estimados=3,
        )
        _crear_zona()
        cls.telecom = _crear_presupuesto(
            fecha_inicio_prevista=date(2026, 12, 21), dias_estimados=3,
        )
        PresupuestoTelecom.objects.filter(pk=cls.telecom.pk).update(
            estado=EstadoPresupuestoTelecomChoices.APROBADO,
        )

    def _agenda(self, **params):
        return self.get("portal:agenda_obras", mes="2026-12", **params)

    def _codigos(self, respuesta):
        return {obra.codigo for obra in respuesta.context["obras"]}

    def test_muestra_obras_confirmadas_y_tentativas(self):
        self.entrar(self.gerente)
        respuesta = self._agenda()

        self.confirmado.refresh_from_db()
        self.assertEqual(
            self._codigos(respuesta),
            {self.confirmado.codigo, self.tentativo.codigo, self.telecom.codigo},
        )
        obras = {o.codigo: o for o in respuesta.context["obras"]}
        self.assertTrue(obras[self.confirmado.codigo].confirmada)
        self.assertFalse(obras[self.tentativo.codigo].confirmada)
        self.assertEqual(obras[self.confirmado.codigo].fin, date(2026, 12, 9))
        self.assertContains(respuesta, "Agenda de obras")

    def test_carga_por_dia(self):
        self.entrar(self.gerente)
        columnas = self._agenda().context["columnas"]
        carga = {c["fecha"]: c["carga"] for c in columnas}

        self.assertEqual(len(columnas), 31)
        self.assertEqual(carga[date(2026, 12, 4)], 1)
        self.assertEqual(carga[date(2026, 12, 5)], 0)  # sábado
        self.assertEqual(carga[date(2026, 12, 22)], 1)  # Telecom

    def test_una_fila_por_obra_y_el_finde_corta_la_barra(self):
        self.entrar(self.gerente)
        filas = {f["obra"].titulo: f for f in self._agenda().context["filas"]}

        # CCTV: jue 3, vie 4 | lun 7 a mié 9 -> dos tramos (columna = día + 1).
        tramos = [(t["desde"], t["hasta"]) for t in filas["CCTV depósito"]["tramos"]]
        self.assertEqual(tramos, [(4, 6), (8, 11)])
        self.assertTrue(filas["CCTV depósito"]["tramos"][0]["primero"])
        self.assertTrue(filas["CCTV depósito"]["tramos"][-1]["termina"])

    def test_quincena(self):
        self.entrar(self.gerente)
        primera = self._agenda(vista="quincena")
        self.assertEqual(len(primera.context["columnas"]), 15)
        self.assertEqual(primera.context["siguiente"], {"mes": "2026-12", "q": "2"})
        self.assertNotIn(self.telecom.codigo, self._codigos(primera))  # 21/12

        segunda = self._agenda(vista="quincena", q="2")
        self.assertEqual(segunda.context["columnas"][0]["fecha"], date(2026, 12, 16))
        self.assertIn(self.telecom.codigo, self._codigos(segunda))
        self.assertEqual(segunda.context["siguiente"], {"mes": "2027-01", "q": "1"})

    def test_obra_que_viene_del_periodo_anterior(self):
        self.entrar(self.gerente)
        respuesta = self._agenda(vista="quincena", q="2")
        filas = {f["obra"].titulo: f for f in respuesta.context["filas"]}
        self.assertNotIn("CCTV depósito", filas)  # terminó el 9/12

    def test_rechazado_no_ocupa_la_agenda(self):
        rechazado = t.crear_proyecto(nombre="Rechazado")
        type(rechazado).objects.filter(pk=rechazado.pk).update(
            estado=EstadoProyectoChoices.PENDIENTE_APROBACION,
            respuesta_cliente=RespuestaClienteProyectoChoices.RECHAZADO,
            fecha_planificada=JUEVES,
            dias_estimados=3,
        )
        self.entrar(self.gerente)
        self.assertNotIn(rechazado.codigo, self._codigos(self._agenda()))

    def test_filtros(self):
        self.entrar(self.gerente)
        self.assertNotIn(self.tentativo.codigo, self._codigos(self._agenda(confirmadas="1")))
        self.assertEqual(self._codigos(self._agenda(tipo="telecom")), {self.telecom.codigo})

    def test_otro_mes_vacio(self):
        self.entrar(self.gerente)
        respuesta = self.get("portal:agenda_obras", mes="2027-03")
        self.assertEqual(respuesta.context["obras"], [])
        self.assertContains(respuesta, "No hay obras con días estimados")

    def test_solo_acceso_global(self):
        for usuario, esperado in (
            (self.auditor, 200), (self.superadmin, 200),
            (self.tecnico, 403), (self.creador, 403),
        ):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertEqual(self._agenda().status_code, esperado)

    def test_ficha_y_formulario_del_proyecto(self):
        self.entrar(self.gerente)
        ficha = self.get("portal:proyecto_detalle", self.confirmado.pk)
        self.assertContains(ficha, "5 días hábiles")
        self.assertContains(ficha, "al 09/12/2026")
        self.assertContains(ficha, "Ver en la agenda de obras")

        form = self.get("portal:proyecto_editar", self.tentativo.pk)
        attrs = form.context["form"].fields["dias_estimados"].widget.attrs
        self.assertEqual(attrs["data-calculo"], "fin_obra")
        self.assertEqual(attrs["data-desde"], "2026-12-14")


class MenuAgendasTests(OperacionTestCase):
    """/app/agenda/obras/ empieza como /app/agenda/: una sola activa."""

    def _activas(self, nombre):
        menu = self.get(nombre).context["menu"]
        return [e["etiqueta"] for e in menu if e["activa"]]

    def test_una_sola_entrada_activa(self):
        self.entrar(self.gerente)
        self.assertEqual(self._activas("portal:agenda_obras"), ["Agenda de obras"])
        self.assertEqual(self._activas("portal:agenda"), ["Agenda"])
        self.assertEqual(self._activas("portal:inicio"), ["Inicio"])
