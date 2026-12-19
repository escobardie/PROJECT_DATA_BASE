"""Horas trabajadas: tramos entre inicio/reanudación y pausa/fin."""

from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import EstadoOrdenTrabajoChoices as EstadoOT
from apps.orden_trabajo.models import OrdenTrabajoTramo
from apps.orden_trabajo.services import (
    asignar_tecnico_ot,
    cancelar_orden_trabajo,
    finalizar_orden_trabajo,
    iniciar_orden_trabajo,
    pausar_orden_trabajo,
    reanudar_orden_trabajo,
)
from apps.orden_trabajo.services.tramos import formato_horas, horas_de
from apps.orden_trabajo.tests.utils import crear_ot_servicio

HOST = {"HTTP_HOST": "localhost"}


class TramosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        t.crear_roles()
        cls.superadmin = t.crear_usuario(superusuario=True)
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)

    def setUp(self):
        self.ot = crear_ot_servicio(titulo="Cámaras", estado=EstadoOT.PENDIENTE)
        asignar_tecnico_ot(orden_trabajo=self.ot, tecnico=self.tecnico, usuario=self.superadmin, es_principal=True)
        self.base = timezone.now().replace(microsecond=0) - timedelta(hours=5)

    def en(self, minutos):
        return mock.patch("django.utils.timezone.now", return_value=self.base + timedelta(minutes=minutos))

    def test_las_pausas_no_cuentan(self):
        with self.en(0):
            iniciar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)
        with self.en(120):
            pausar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)
        with self.en(180):   # 1 h de almuerzo
            reanudar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)
        with self.en(270):
            finalizar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)

        tramos = list(self.ot.tramos.all())
        self.assertEqual([t.motivo_fin for t in tramos], ["pausa", "finalizacion"])
        self.assertEqual(tramos[0].usuario_fin, self.tecnico)
        horas = horas_de(self.ot)
        self.assertEqual((horas.horas, horas.tramos, horas.en_curso, horas.estimadas), (3.5, 2, False, False))
        self.assertEqual(horas.texto, "3 h 30 min")

    def test_en_curso_cuenta_hasta_ahora(self):
        with self.en(0):
            iniciar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)
        horas = horas_de(self.ot, ahora=self.base + timedelta(minutes=45))
        self.assertEqual((horas.texto, horas.en_curso), ("45 min", True))

    def test_cancelar_cierra_el_tramo(self):
        with self.en(0):
            iniciar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)
        with self.en(30):
            cancelar_orden_trabajo(orden_trabajo=self.ot, usuario=self.superadmin, motivo="Cliente ausente")
        tramo = self.ot.tramos.get()
        self.assertEqual((tramo.motivo_fin, tramo.segundos()), ("cancelacion", 1800))

    def test_fin_con_fecha_anterior_no_deja_tramo_negativo(self):
        with self.en(60):
            iniciar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico)
        finalizar_orden_trabajo(orden_trabajo=self.ot, usuario=self.tecnico, fecha=self.base + timedelta(minutes=90))
        self.assertEqual(self.ot.tramos.get().segundos(), 1800)

    def test_ot_vieja_sin_tramos_se_estima(self):
        self.ot.fecha_inicio = self.base
        self.ot.fecha_finalizacion = self.base + timedelta(hours=5)
        horas = horas_de(self.ot)
        self.assertEqual((horas.horas, horas.estimadas), (5.0, True))
        self.ot.fecha_finalizacion = None
        self.assertIsNone(horas_de(self.ot))

    def test_formato(self):
        self.assertEqual(
            [formato_horas(s) for s in (59, 3600, 3660, 27000)], ["1 min", "1 h", "1 h 01 min", "7 h 30 min"],
        )

    def test_portal_pausa_y_muestra_las_horas(self):
        self.client.force_login(self.tecnico)
        accion = lambda nombre: self.client.post(  # noqa: E731
            reverse("portal:ot_accion", args=[self.ot.pk, nombre]), {}, **HOST,
        )
        with self.en(0):
            accion("iniciar")
        with self.en(60):
            accion("pausar")
        with self.en(90):
            accion("reanudar")
        with self.en(150):
            accion("finalizar")
        self.assertEqual(OrdenTrabajoTramo.objects.filter(orden_trabajo=self.ot).count(), 2)
        detalle = self.client.get(reverse("portal:ot_detalle", args=[self.ot.pk]), **HOST)
        self.assertContains(detalle, "Horas trabajadas")
        self.assertContains(detalle, "2 h")
        self.assertContains(detalle, "2 tramos, sin contar las pausas")
