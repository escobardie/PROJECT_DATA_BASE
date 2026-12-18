"""
Etapa 5 del portal: facturación y cobro de la OT
y exportación de los listados a CSV.
"""

import csv
import io
from decimal import Decimal

from apps.common import testing as t
from apps.common.choices import (
    EstadoOrdenTrabajoChoices as EstadoOT,
    TipoOrdenTrabajoChoices,
)
from apps.orden_trabajo.services import (
    finalizar_orden_trabajo,
    iniciar_orden_trabajo,
    registrar_seguimiento_ot,
)
from apps.orden_trabajo.tests.utils import crear_instalacion, crear_ot_servicio
from apps.proyecto.services.detalle import crear_detalle_proyecto

from .test_operacion import OperacionTestCase


class AuditoriaTestCase(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        # Finalizada con el flujo real (el servicio de facturación
        # exige la finalización registrada, no solo el estado).
        cls.terminada = crear_ot_servicio(titulo="Terminada", estado=EstadoOT.PENDIENTE)
        cls._asignar(cls.terminada, cls.tecnico)
        iniciar_orden_trabajo(orden_trabajo=cls.terminada, usuario=cls.tecnico)
        registrar_seguimiento_ot(
            orden_trabajo=cls.terminada, usuario=cls.tecnico, comentario="Listo",
        )
        finalizar_orden_trabajo(orden_trabajo=cls.terminada, usuario=cls.tecnico)
        cls.terminada.refresh_from_db()

    def refrescar(self, orden):
        orden.refresh_from_db()
        return orden

    def claves_acciones(self, orden):
        return [a["accion"].clave for a in self.get("portal:ot_detalle", orden.pk).context["acciones"]]

    def leer_csv(self, respuesta):
        contenido = b"".join(respuesta.streaming_content).decode("utf-8")
        self.assertTrue(contenido.startswith("﻿"))
        return list(csv.reader(io.StringIO(contenido.lstrip("﻿")), delimiter=";"))


# ======================================================
# FACTURACIÓN Y COBRO
# ======================================================

class FacturacionCobroTests(AuditoriaTestCase):

    def test_gerencia_factura_y_cobra(self):
        self.entrar(self.gerente)

        claves = self.claves_acciones(self.terminada)
        self.assertIn("facturar", claves)
        self.assertNotIn("cobrar", claves)  # primero se factura

        self.accion_ot(self.terminada, "facturar")
        orden = self.refrescar(self.terminada)
        self.assertEqual(orden.usuario_facturacion, self.gerente)
        self.assertIsNotNone(orden.fecha_facturacion)

        self.assertEqual(self.claves_acciones(orden), ["cobrar"])

        self.accion_ot(orden, "cobrar")
        orden = self.refrescar(orden)
        self.assertEqual(orden.usuario_cobro, self.gerente)

        ficha = self.get("portal:ot_detalle", orden.pk)
        self.assertContains(ficha, "Facturación")
        self.assertContains(ficha, "Cobro")

    def test_no_se_factura_una_ot_abierta(self):
        self.entrar(self.gerente)
        self.assertNotIn("facturar", self.claves_acciones(self.ot))

        self.accion_ot(self.ot, "facturar")
        self.assertIsNone(self.refrescar(self.ot).usuario_facturacion_id)

    def test_auditor_y_tecnico_no_facturan(self):
        for usuario in (self.auditor, self.tecnico):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertNotIn("facturar", self.claves_acciones(self.terminada))
                self.accion_ot(self.terminada, "facturar")

        self.assertIsNone(self.refrescar(self.terminada).usuario_facturacion_id)


# ======================================================
# EXPORTACIÓN
# ======================================================

class ExportacionTests(AuditoriaTestCase):

    def test_auditor_exporta_ot_con_los_filtros_del_listado(self):
        self.entrar(self.auditor)

        listado = self.get("portal:ot_lista")
        self.assertContains(listado, "Exportar CSV")

        respuesta = self.get("portal:ot_lista", estado="todas", formato="csv")
        self.assertEqual(respuesta["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", respuesta["Content-Disposition"])

        filas = self.leer_csv(respuesta)
        self.assertEqual(filas[0][:3], ["Código", "Tipo", "Título"])
        codigos = {fila[0] for fila in filas[1:]}
        self.assertEqual(codigos, {self.ot.codigo, self.ot_ajena.codigo, self.terminada.codigo})

        # Mismos filtros que la pantalla.
        abiertas = self.leer_csv(self.get("portal:ot_lista", formato="csv"))
        self.assertNotIn(self.terminada.codigo, {fila[0] for fila in abiertas[1:]})

        por_tecnico = self.leer_csv(
            self.get("portal:ot_lista", estado="todas", tecnico=self.otro_tecnico.pk, formato="csv")
        )
        self.assertEqual([fila[0] for fila in por_tecnico[1:]], [self.ot_ajena.codigo])

    def test_tecnicos_en_la_columna(self):
        self.entrar(self.gerente)
        filas = self.leer_csv(self.get("portal:ot_lista", estado="todas", formato="csv"))

        indice = filas[0].index("Técnicos")
        fila = next(f for f in filas[1:] if f[0] == self.ot.codigo)
        self.assertEqual(fila[indice], f"{self.tecnico.get_full_name()} (principal)")

    def test_proyectos_con_importes_en_formato_argentino(self):
        proyecto = t.crear_proyecto(nombre="CCTV")
        crear_detalle_proyecto(
            proyecto=proyecto,
            item_catalogo=t.crear_item(precio_venta="1234.50"),
            cantidad=Decimal("2"),
        )

        self.entrar(self.auditor)
        filas = self.leer_csv(self.get("portal:proyecto_lista", formato="csv"))

        self.assertIn("Total", filas[0])
        fila = next(f for f in filas[1:] if f[0] == proyecto.codigo)
        self.assertEqual(fila[filas[0].index("Total")], "2469,00")

    def test_instalaciones(self):
        orden = crear_ot_servicio(tipo=TipoOrdenTrabajoChoices.INSTALACION, estado=EstadoOT.EN_PROCESO)
        instalacion = crear_instalacion(orden)

        self.entrar(self.gerente)
        filas = self.leer_csv(self.get("portal:instalacion_lista", formato="csv"))

        self.assertEqual([fila[0] for fila in filas[1:]], [instalacion.codigo])

    def test_sin_acceso_global_no_se_exporta(self):
        for usuario, url in (
            (self.tecnico, "portal:ot_lista"),
            (self.creador, "portal:proyecto_lista"),
        ):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                self.assertNotContains(self.get(url), "Exportar CSV")
                self.assertEqual(self.get(url, formato="csv").status_code, 403)
