"""
Tests de la app instalacion: técnicos tomados de la OT,
ciclo de vida, conformidad, carga de dispositivos desde
el proyecto y cifrado de la contraseña de acceso.
"""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from apps.common import testing as t
from apps.common.choices import (
    EstadoOrdenTrabajoChoices,
    EstadoInstalacionChoices as Estado,
    TipoItemCatalogoChoices,
)
from apps.instalacion.models import Instalacion, InstalacionDispositivo
from apps.instalacion.services import (
    cancelar_instalacion,
    cargar_dispositivos_desde_proyecto,
    finalizar_instalacion,
    iniciar_instalacion,
    programar_instalacion,
    registrar_conformidad_instalacion,
)
from apps.orden_trabajo.models import OrdenTrabajoTecnico


# ======================================================
# DATOS DE PRUEBA
# ======================================================

def _crear_servicio_contratado():
    from apps.servicio.models import CategoriaServicio, Servicio, ServicioContratado

    n = t._n()
    categoria = CategoriaServicio.objects.create(nombre=f"Categoría servicio {n}")
    servicio = Servicio.objects.create(categoria=categoria, nombre=f"Servicio {n}")

    return ServicioContratado.objects.create(
        sucursal=t.crear_sucursal(), servicio=servicio, fecha_alta=timezone.localdate(),
    )


def _crear_instalacion(orden_trabajo=None, **datos):
    """
    Instalación creada directamente, con fecha programada
    de ayer para que cualquier inicio "ahora" sea válido.
    """

    if orden_trabajo is None:
        # La instalación solo avanza con su OT en proceso.
        orden_trabajo = t.crear_orden_trabajo(
            servicio_contratado=_crear_servicio_contratado(),
            estado=EstadoOrdenTrabajoChoices.EN_PROCESO,
        )

    datos.setdefault("fecha_programada", timezone.localdate() - timedelta(days=1))

    return Instalacion.objects.create(orden_trabajo=orden_trabajo, **datos)


def _asignar(orden_trabajo, tecnico, es_principal=False, is_active=True):
    """
    Asignación directa de un técnico a la OT (sin service,
    para poder preparar escenarios inválidos).
    """

    return OrdenTrabajoTecnico.objects.create(
        orden_trabajo=orden_trabajo, tecnico=tecnico,
        es_principal=es_principal, is_active=is_active,
    )


def _crear_dispositivo(item=None):
    """
    Dispositivo con su marca, tipo, modelo e ítem de catálogo.
    """

    from apps.dispositivo.models import (
        Dispositivo,
        Marca,
        ModeloDispositivo,
        TipoDispositivo,
    )

    n = t._n()
    modelo = ModeloDispositivo.objects.create(
        marca=Marca.objects.create(nombre=f"Marca {n}"),
        tipo_dispositivo=TipoDispositivo.objects.create(nombre=f"Tipo {n}"),
        nombre=f"Modelo {n}",
    )

    return Dispositivo.objects.create(
        modelo=modelo,
        nombre_comercial=f"Cámara {n}",
        item_catalogo=item or t.crear_item(tipo=TipoItemCatalogoChoices.DISPOSITIVO),
    )


def _agregar_dispositivo(instalacion, ubicacion="Acceso principal", **datos):
    return InstalacionDispositivo.objects.create(
        instalacion=instalacion, dispositivo=_crear_dispositivo(),
        ubicacion=ubicacion, **datos,
    )


# ======================================================
# TÉCNICOS (desde la OT)
# ======================================================

class TecnicosDesdeOTTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.principal = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.ayudante = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.desasignado = t.crear_usuario(rol=t.ROL_TECNICOS)

    def test_tecnicos_asignados_son_los_activos_de_la_ot(self):
        """Solo se listan las asignaciones activas de la OT."""
        instalacion = _crear_instalacion()
        orden = instalacion.orden_trabajo
        _asignar(orden, self.principal, es_principal=True)
        _asignar(orden, self.ayudante)
        _asignar(orden, self.desasignado, is_active=False)

        tecnicos = {a.tecnico for a in instalacion.tecnicos_asignados}

        self.assertEqual(tecnicos, {self.principal, self.ayudante})

    def test_tecnico_responsable_es_el_principal_de_la_ot(self):
        """El responsable es el técnico principal activo de la OT."""
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.ayudante)
        _asignar(instalacion.orden_trabajo, self.principal, es_principal=True)

        self.assertEqual(instalacion.tecnico_responsable, self.principal)

    def test_sin_principal_no_hay_responsable(self):
        """Sin técnico principal, el responsable es None."""
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.ayudante)

        self.assertIsNone(instalacion.tecnico_responsable)


# ======================================================
# CICLO DE VIDA
# ======================================================

class CicloDeVidaTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.usuario = t.crear_usuario()

    def _lista_para_finalizar(self):
        """Instalación en proceso, con dispositivo ubicado y técnico principal."""
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.tecnico, es_principal=True)
        _agregar_dispositivo(instalacion)
        return iniciar_instalacion(instalacion=instalacion)

    def test_programar_guarda_fecha_y_duracion(self):
        """Programar deja la instalación Programada con fecha y duración."""
        fecha = timezone.localdate() + timedelta(days=5)

        instalacion = programar_instalacion(
            instalacion=_crear_instalacion(),
            fecha_programada=fecha, duracion_estimada=timedelta(hours=3),
        )

        instalacion.refresh_from_db()
        self.assertEqual(instalacion.estado, Estado.PROGRAMADA)
        self.assertEqual(instalacion.fecha_programada, fecha)
        self.assertEqual(instalacion.duracion_estimada, timedelta(hours=3))

    def test_programar_instalacion_en_proceso_falla(self):
        """No se vuelve a programar una instalación en proceso."""
        instalacion = iniciar_instalacion(instalacion=_crear_instalacion())

        with self.assertRaises(ValidationError) as ctx:
            programar_instalacion(instalacion=instalacion)

        self.assertIn("estado", ctx.exception.message_dict)

    def test_iniciar_registra_fecha_y_estado(self):
        """El inicio deja la instalación en proceso con fecha de inicio."""
        instalacion = iniciar_instalacion(instalacion=_crear_instalacion())

        self.assertEqual(instalacion.estado, Estado.EN_PROCESO)
        self.assertIsNotNone(instalacion.fecha_inicio)

    def test_iniciar_antes_de_la_fecha_programada_falla(self):
        """La fecha de inicio no puede ser anterior a la programada."""
        instalacion = _crear_instalacion(
            fecha_programada=timezone.localdate() + timedelta(days=10),
        )

        with self.assertRaises(ValidationError) as ctx:
            iniciar_instalacion(instalacion=instalacion)

        self.assertIn("fecha_inicio", ctx.exception.message_dict)

    def test_finalizar_registra_fecha_y_estado(self):
        """Con dispositivos y técnico principal, la instalación se finaliza."""
        instalacion = finalizar_instalacion(instalacion=self._lista_para_finalizar())

        instalacion.refresh_from_db()
        self.assertEqual(instalacion.estado, Estado.FINALIZADA)
        self.assertIsNotNone(instalacion.fecha_finalizacion)

    def test_finalizar_instalacion_pendiente_falla(self):
        """Pendiente no puede pasar directamente a Finalizada."""
        with self.assertRaises(ValidationError) as ctx:
            finalizar_instalacion(instalacion=_crear_instalacion())

        self.assertIn("estado", ctx.exception.message_dict)

    def test_no_avanza_con_la_ot_pausada(self):
        """Con la OT pausada (o no iniciada) la instalación no se inicia."""
        orden = t.crear_orden_trabajo(
            servicio_contratado=_crear_servicio_contratado(),
            estado=EstadoOrdenTrabajoChoices.PAUSADA,
        )
        instalacion = _crear_instalacion(orden_trabajo=orden, estado=Estado.PROGRAMADA)

        with self.assertRaises(ValidationError) as ctx:
            iniciar_instalacion(instalacion=instalacion)

        self.assertIn("pausada", str(ctx.exception))

    def test_finalizar_sin_dispositivos_falla(self):
        """Debe existir al menos un dispositivo registrado."""
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.tecnico, es_principal=True)
        iniciar_instalacion(instalacion=instalacion)

        with self.assertRaises(ValidationError) as ctx:
            finalizar_instalacion(instalacion=instalacion)

        self.assertIn("dispositivos", ctx.exception.message_dict)

    def test_finalizar_con_dispositivo_sin_ubicacion_falla(self):
        """Todos los dispositivos deben tener ubicación."""
        instalacion = self._lista_para_finalizar()
        _agregar_dispositivo(instalacion, ubicacion="   ")

        with self.assertRaises(ValidationError) as ctx:
            finalizar_instalacion(instalacion=instalacion)

        self.assertIn("dispositivos", ctx.exception.message_dict)

    def test_finalizar_sin_tecnicos_en_la_ot_falla(self):
        """La OT debe tener al menos un técnico activo."""
        instalacion = _crear_instalacion()
        _agregar_dispositivo(instalacion)
        iniciar_instalacion(instalacion=instalacion)

        with self.assertRaises(ValidationError) as ctx:
            finalizar_instalacion(instalacion=instalacion)

        self.assertIn("tecnicos", ctx.exception.message_dict)

    def test_finalizar_sin_tecnico_principal_en_la_ot_falla(self):
        """La OT debe tener un técnico principal para finalizar la instalación."""
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.tecnico, es_principal=False)
        _agregar_dispositivo(instalacion)
        iniciar_instalacion(instalacion=instalacion)

        with self.assertRaises(ValidationError) as ctx:
            finalizar_instalacion(instalacion=instalacion)

        self.assertIn("tecnicos", ctx.exception.message_dict)
        self.assertIn("responsable", " ".join(ctx.exception.message_dict["tecnicos"]))

    def test_principal_desasignado_no_cuenta_para_finalizar(self):
        """Un principal inactivo en la OT no habilita la finalización."""
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.tecnico, is_active=False)
        _agregar_dispositivo(instalacion)
        iniciar_instalacion(instalacion=instalacion)

        with self.assertRaises(ValidationError):
            finalizar_instalacion(instalacion=instalacion)

    def test_cancelar_instalacion_pendiente(self):
        """Una instalación pendiente puede cancelarse."""
        instalacion = cancelar_instalacion(instalacion=_crear_instalacion())

        self.assertEqual(instalacion.estado, Estado.CANCELADA)

    def test_instalacion_finalizada_no_puede_cancelarse(self):
        """Finalizada es un estado final."""
        instalacion = finalizar_instalacion(instalacion=self._lista_para_finalizar())

        with self.assertRaises(ValidationError):
            cancelar_instalacion(instalacion=instalacion)


# ======================================================
# CONFORMIDAD
# ======================================================

class ConformidadTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.tecnico = t.crear_usuario(rol=t.ROL_TECNICOS)
        cls.usuario = t.crear_usuario()

    def _finalizada(self):
        instalacion = _crear_instalacion()
        _asignar(instalacion.orden_trabajo, self.tecnico, es_principal=True)
        _agregar_dispositivo(instalacion)
        iniciar_instalacion(instalacion=instalacion)
        return finalizar_instalacion(instalacion=instalacion)

    def test_conformidad_requiere_instalacion_finalizada(self):
        """No se registra conformidad de una instalación sin finalizar."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_conformidad_instalacion(
                instalacion=_crear_instalacion(), usuario=self.usuario, recibido_por="Juan",
            )

        self.assertIn("fecha_conformidad", ctx.exception.message_dict)

    def test_conformidad_requiere_recibido_por(self):
        """Debe indicarse quién recibió la instalación."""
        with self.assertRaises(ValidationError) as ctx:
            registrar_conformidad_instalacion(
                instalacion=self._finalizada(), usuario=self.usuario, recibido_por="  ",
            )

        self.assertIn("recibido_por", ctx.exception.message_dict)

    def test_conformidad_registra_datos_y_no_se_repite(self):
        """La conformidad guarda quién recibió, quién registró y cuándo, una sola vez."""
        instalacion = registrar_conformidad_instalacion(
            instalacion=self._finalizada(), usuario=self.usuario,
            recibido_por="  Juan Pérez ", observaciones=" Todo OK ",
        )

        instalacion.refresh_from_db()
        self.assertEqual(instalacion.recibido_por, "Juan Pérez")
        self.assertEqual(instalacion.usuario_conformidad, self.usuario)
        self.assertEqual(instalacion.observaciones_conformidad, "Todo OK")
        self.assertIsNotNone(instalacion.fecha_conformidad)

        with self.assertRaises(ValidationError) as ctx:
            registrar_conformidad_instalacion(
                instalacion=instalacion, usuario=self.usuario, recibido_por="Otro",
            )

        self.assertIn("usuario_conformidad", ctx.exception.message_dict)


# ======================================================
# CARGA DE DISPOSITIVOS DESDE EL PROYECTO
# ======================================================

class CargarDispositivosDesdeProyectoTests(TestCase):

    def setUp(self):
        self.proyecto = t.crear_proyecto()
        self.orden = t.crear_orden_trabajo(proyecto=self.proyecto)
        self.instalacion = _crear_instalacion(self.orden)

    def _detalle_dispositivo(self, cantidad):
        dispositivo = _crear_dispositivo()
        t.crear_detalle(
            proyecto=self.proyecto, item=dispositivo.item_catalogo, cantidad=cantidad,
        )
        return dispositivo

    def test_crea_una_unidad_por_cada_cantidad(self):
        """Cada unidad comercial genera un dispositivo instalado (varias unidades)."""
        camara = self._detalle_dispositivo("3")
        sensor = self._detalle_dispositivo("2")

        creados = cargar_dispositivos_desde_proyecto(instalacion=self.instalacion)

        self.assertEqual(len(creados), 5)
        self.assertEqual(self.instalacion.dispositivos.filter(dispositivo=camara).count(), 3)
        self.assertEqual(self.instalacion.dispositivos.filter(dispositivo=sensor).count(), 2)

    def test_regresion_varias_unidades_no_pisan_gettext(self):
        """
        Regresión: la variable del bucle tapaba a gettext `_`
        y la carga fallaba con UnboundLocalError.
        """
        self._detalle_dispositivo("4")

        try:
            creados = cargar_dispositivos_desde_proyecto(instalacion=self.instalacion)
        except UnboundLocalError as exc:  # pragma: no cover
            self.fail(f"La carga de dispositivos falló: {exc}")

        self.assertEqual(len(creados), 4)

    def test_ignora_detalles_que_no_son_dispositivos(self):
        """Materiales e ítems Dispositivo sin ficha técnica no se importan."""
        self._detalle_dispositivo("1")
        t.crear_detalle(proyecto=self.proyecto, item=t.crear_item(), cantidad="10")
        t.crear_detalle(
            proyecto=self.proyecto,
            item=t.crear_item(tipo=TipoItemCatalogoChoices.DISPOSITIVO),
            cantidad="2",
        )

        creados = cargar_dispositivos_desde_proyecto(instalacion=self.instalacion)

        self.assertEqual(len(creados), 1)

    def test_proyecto_sin_dispositivos_falla(self):
        """Si el proyecto no tiene dispositivos, se informa el error."""
        t.crear_detalle(proyecto=self.proyecto, item=t.crear_item(), cantidad="1")

        with self.assertRaises(ValidationError) as ctx:
            cargar_dispositivos_desde_proyecto(instalacion=self.instalacion)

        self.assertIn("dispositivos", ctx.exception.message_dict)

    def test_instalacion_con_dispositivos_no_reimporta(self):
        """No se importa sobre una instalación que ya tiene dispositivos."""
        self._detalle_dispositivo("1")
        _agregar_dispositivo(self.instalacion)

        with self.assertRaises(ValidationError) as ctx:
            cargar_dispositivos_desde_proyecto(instalacion=self.instalacion)

        self.assertIn("dispositivos", ctx.exception.message_dict)

    def test_ot_sin_proyecto_falla(self):
        """La instalación debe venir de una OT con proyecto."""
        instalacion = _crear_instalacion()

        with self.assertRaises(ValidationError) as ctx:
            cargar_dispositivos_desde_proyecto(instalacion=instalacion)

        self.assertIn("orden_trabajo", ctx.exception.message_dict)

    def test_cantidad_no_entera_no_crea_nada(self):
        """Una cantidad fraccionaria aborta la carga completa."""
        self._detalle_dispositivo("2")
        self._detalle_dispositivo("1.5")

        with self.assertRaises(ValidationError) as ctx:
            cargar_dispositivos_desde_proyecto(instalacion=self.instalacion)

        self.assertIn("cantidad", ctx.exception.message_dict)
        self.assertFalse(self.instalacion.dispositivos.exists())


# ======================================================
# CONTRASEÑA CIFRADA
# ======================================================

class ContrasenaCifradaTests(TestCase):

    def _valor_crudo(self, dispositivo):
        meta = InstalacionDispositivo._meta
        columna = meta.get_field("contrasena_acceso").column
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {columna} FROM {meta.db_table} WHERE {meta.pk.column} = %s",
                [dispositivo.pk],
            )
            return cursor.fetchone()[0]

    def test_contrasena_se_guarda_cifrada_y_se_lee_en_claro(self):
        """En la base se guarda con prefijo enc:, en Python se lee en claro."""
        dispositivo = _agregar_dispositivo(
            _crear_instalacion(), usuario_acceso="admin", contrasena_acceso="Secreta#123",
        )

        crudo = self._valor_crudo(dispositivo)

        self.assertTrue(crudo.startswith("enc:"))
        self.assertNotIn("Secreta#123", crudo)

        dispositivo.refresh_from_db()
        self.assertEqual(dispositivo.contrasena_acceso, "Secreta#123")
        self.assertTrue(dispositivo.tiene_credenciales)

    def test_contrasena_vacia_no_se_cifra(self):
        """Una contraseña vacía se guarda vacía."""
        dispositivo = _agregar_dispositivo(_crear_instalacion())

        self.assertEqual(self._valor_crudo(dispositivo), "")
