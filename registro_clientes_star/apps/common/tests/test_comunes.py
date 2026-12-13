"""
Tests del código compartido (apps/common): datos de prueba, campos
cifrados, archivos documentales, diseño ficha + pestañas del admin y
autocompletado.
"""

import re

from django.contrib.admin import AdminSite, ModelAdmin
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.common import testing as t
from apps.common.admin_layout import FichaAdminMixin
from apps.common.fields import EncryptedCharField
from apps.orden_trabajo.models import OrdenTrabajoArchivo


class DatosDePruebaTests(TestCase):
    """Los constructores de datos de prueba crean registros válidos."""

    def test_constructores(self):
        t.crear_roles()
        usuario = t.crear_usuario(rol=t.ROL_TECNICOS)
        self.assertTrue(usuario.groups.filter(name=t.ROL_TECNICOS).exists())

        detalle = t.crear_detalle(cantidad="3")
        self.assertTrue(detalle.proyecto.codigo.startswith("PRY-"))
        self.assertTrue(detalle.item_catalogo.codigo.startswith("ITC-"))

        ot = t.crear_orden_trabajo()
        self.assertTrue(ot.codigo.startswith("OT-"))
        self.assertEqual(ot.sucursal.cuenta_cliente.provincia, "Chaco")


# ======================================================
# CAMPOS CIFRADOS
# ======================================================



class EncryptedCharFieldTests(TestCase):
    """EncryptedCharField cifra al guardar y descifra al leer."""

    def setUp(self):
        self.campo = EncryptedCharField()

    def test_ida_y_vuelta(self):
        """Un valor cifrado se lee igual al original."""

        cifrado = self.campo.get_prep_value("clave-secreta")

        self.assertTrue(cifrado.startswith("enc:"))
        self.assertNotIn("clave-secreta", cifrado)
        self.assertEqual(
            self.campo.from_db_value(cifrado, None, None),
            "clave-secreta",
        )

    def test_valor_heredado_sin_cifrar_se_lee_tal_cual(self):
        """Un valor viejo sin prefijo "enc:" se devuelve sin cambios."""

        self.assertEqual(
            self.campo.from_db_value("texto-plano", None, None),
            "texto-plano",
        )

    def test_no_cifra_dos_veces_ni_valores_vacios(self):
        """Un valor ya cifrado o vacío no se vuelve a cifrar."""

        cifrado = self.campo.get_prep_value("x")

        self.assertEqual(self.campo.get_prep_value(cifrado), cifrado)
        self.assertEqual(self.campo.get_prep_value(""), "")

    def test_token_invalido_devuelve_vacio(self):
        """Un valor cifrado con otra clave se lee como cadena vacía."""

        self.assertEqual(
            self.campo.from_db_value("enc:no-es-un-token", None, None),
            "",
        )

    def test_se_guarda_cifrado_en_la_base(self):
        """En la base queda cifrado y el modelo lo lee descifrado."""

        from django.db import connection

        from apps.instalacion.models import Instalacion, InstalacionDispositivo

        instalacion = Instalacion.objects.create(
            orden_trabajo=t.crear_orden_trabajo(),
            fecha_programada=timezone.localdate(),
        )
        dispositivo = _crear_dispositivo()
        equipo = InstalacionDispositivo.objects.create(
            instalacion=instalacion,
            dispositivo=dispositivo,
            contrasena_acceso="admin123",
        )

        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT contrasena_acceso FROM "
                f"{InstalacionDispositivo._meta.db_table} WHERE id = %s",
                [equipo.pk],
            )
            crudo = cursor.fetchone()[0]

        self.assertTrue(crudo.startswith("enc:"))
        equipo.refresh_from_db()
        self.assertEqual(equipo.contrasena_acceso, "admin123")


def _crear_dispositivo():
    from apps.dispositivo.models import (
        Dispositivo,
        Marca,
        ModeloDispositivo,
        TipoDispositivo,
    )

    marca = Marca.objects.create(nombre=f"Marca {t._n()}")
    tipo = TipoDispositivo.objects.create(nombre=f"Tipo {t._n()}")
    modelo = ModeloDispositivo.objects.create(
        marca=marca,
        tipo_dispositivo=tipo,
        nombre=f"Modelo {t._n()}",
    )

    return Dispositivo.objects.create(
        modelo=modelo,
        nombre_comercial=f"Dispositivo {t._n()}",
        item_catalogo=t.crear_item(tipo="DISPOSITIVO"),
    )


# ======================================================
# ARCHIVOS DOCUMENTALES
# ======================================================

class ArchivoDocumentalTests(TestCase):
    """ArchivoDocumentalBase.clean, probado con OrdenTrabajoArchivo."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = t.crear_usuario()
        cls.ot = t.crear_orden_trabajo()

    def _archivo(self, **datos):
        return OrdenTrabajoArchivo(
            orden_trabajo=self.ot,
            usuario=self.usuario,
            **datos,
        )

    def _errores(self, archivo):
        with self.assertRaises(ValidationError) as ctx:
            archivo.clean()

        return ctx.exception.message_dict

    def test_local_valido(self):
        """Un archivo local con archivo y sin datos de Drive es válido."""

        self._archivo(archivo="ordenes_trabajo/acta.pdf").clean()

    def test_local_sin_archivo(self):
        """Un archivo local exige seleccionar el archivo."""

        self.assertIn("archivo", self._errores(self._archivo()))

    def test_local_con_datos_de_drive(self):
        """Un archivo local no puede tener datos de Google Drive."""

        archivo = self._archivo(
            archivo="ordenes_trabajo/acta.pdf",
            drive_file_id="abc",
        )

        self.assertIn("origen", self._errores(archivo))

    def test_drive_incompleto(self):
        """Google Drive exige id, nombre y enlace."""

        errores = self._errores(
            self._archivo(origen=OrdenTrabajoArchivo.Origen.GOOGLE_DRIVE)
        )

        for campo in ("drive_file_id", "drive_nombre", "drive_web_view_link"):
            self.assertIn(campo, errores)

    def test_drive_con_archivo_local(self):
        """Un archivo de Drive no puede tener además archivo local."""

        archivo = self._archivo(
            origen=OrdenTrabajoArchivo.Origen.GOOGLE_DRIVE,
            archivo="ordenes_trabajo/acta.pdf",
            drive_file_id="abc",
            drive_nombre="acta.pdf",
            drive_web_view_link="https://drive.google.com/file/d/abc",
        )

        self.assertEqual(set(self._errores(archivo)), {"archivo"})

    def test_drive_valido(self):
        """Un archivo de Drive completo y sin archivo local es válido."""

        self._archivo(
            origen=OrdenTrabajoArchivo.Origen.GOOGLE_DRIVE,
            drive_file_id="abc",
            drive_nombre="acta.pdf",
            drive_web_view_link="https://drive.google.com/file/d/abc",
        ).clean()

    def test_retirado_exige_datos_de_retiro(self):
        """Un archivo retirado exige fecha, usuario y motivo."""

        errores = self._errores(
            self._archivo(archivo="ordenes_trabajo/acta.pdf", is_active=False)
        )

        for campo in ("fecha_retiro", "usuario_retiro", "motivo_retiro"):
            self.assertIn(campo, errores)

    def test_retirado_completo_es_valido(self):
        """Un retiro con fecha, usuario y motivo es válido."""

        self._archivo(
            archivo="ordenes_trabajo/acta.pdf",
            is_active=False,
            fecha_retiro=timezone.now(),
            usuario_retiro=self.usuario,
            motivo_retiro="Duplicado",
        ).clean()

    def test_activo_con_datos_de_retiro(self):
        """Un archivo activo no puede tener datos de retiro."""

        archivo = self._archivo(
            archivo="ordenes_trabajo/acta.pdf",
            motivo_retiro="Duplicado",
        )

        self.assertIn("is_active", self._errores(archivo))

    def test_nombre_archivo(self):
        """nombre_archivo usa el nombre local o el de Drive."""

        local = self._archivo(archivo="ordenes_trabajo/2026/01/acta.pdf")
        drive = self._archivo(
            origen=OrdenTrabajoArchivo.Origen.GOOGLE_DRIVE,
            drive_nombre="foto.jpg",
        )

        self.assertEqual(local.nombre_archivo, "acta.pdf")
        self.assertEqual(drive.nombre_archivo, "foto.jpg")
        self.assertEqual(str(self._archivo().nombre_archivo), "Archivo sin cargar")


# ======================================================
# DISEÑO FICHA + PESTAÑAS
# ======================================================

class FichaAdminMixinTests(TestCase):
    """FichaAdminMixin.get_fieldsets reparte secciones en ficha y pestañas."""

    def _fieldsets(self, **atributos):
        from apps.telecom.models import ZonaTelecom

        atributos.setdefault(
            "fieldsets",
            (
                ("Ficha", {"fields": ("provincia",)}),
                (
                    "Región",
                    {
                        "fields": ("region",),
                        "classes": ("collapse",),
                        "description": "Texto de ayuda",
                    },
                ),
                ("Cabecera", {"fields": ("ciudad_cabecera",)}),
                ("Factor", {"fields": ("factor_multiplicador",)}),
            ),
        )

        clase = type(
            "AdminDePrueba",
            (FichaAdminMixin, ModelAdmin),
            atributos,
        )
        model_admin = clase(ZonaTelecom, AdminSite())

        return model_admin.get_fieldsets(RequestFactory().get("/"))

    def test_primera_seccion_queda_en_la_ficha(self):
        """Las primeras ficha_secciones secciones no se modifican."""

        fieldsets = self._fieldsets()

        self.assertEqual(fieldsets[0], ("Ficha", {"fields": ("provincia",)}))

    def test_resto_pasa_a_pestanas_sin_collapse(self):
        """El resto recibe la clase "tab" y pierde "collapse"."""

        fieldsets = self._fieldsets()

        for _nombre, opciones in fieldsets[1:]:
            self.assertIn("tab", opciones["classes"])
            self.assertNotIn("collapse", opciones["classes"])

        self.assertEqual(fieldsets[1][1]["description"], "Texto de ayuda")

    def test_ficha_secciones_configurable(self):
        """Con ficha_secciones=2 quedan dos secciones en la ficha."""

        fieldsets = self._fieldsets(ficha_secciones=2)

        self.assertEqual(fieldsets[1][1]["classes"], ("collapse",))
        self.assertIn("tab", fieldsets[2][1]["classes"])

    def test_ficha_pestanas_agrupa_secciones(self):
        """ficha_pestanas une varias secciones en una sola pestaña."""

        fieldsets = self._fieldsets(
            ficha_pestanas={"Datos": ("Región", "Factor")},
        )

        nombres = [nombre for nombre, _opciones in fieldsets]
        self.assertEqual(nombres, ["Ficha", "Datos", "Cabecera"])

        datos = fieldsets[1][1]
        self.assertEqual(datos["fields"], ("region", "factor_multiplicador"))
        # Una pestaña agrupada no conserva la descripción de una sección.
        self.assertNotIn("description", datos)


# ======================================================
# AUTOCOMPLETADO
# ======================================================

class AutocompletarTests(TestCase):
    """Endpoint de datos y mixin de autocompletado del admin."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = t.crear_usuario()
        cls.superusuario = t.crear_usuario(superusuario=True)
        cls.item = t.crear_item(precio_venta="150.00", costo="90.00")

    def _url(self, fuente, pk):
        return reverse("autocompletar_datos", args=(fuente, pk))

    def test_devuelve_campos_permitidos_y_etiquetas(self):
        """Un usuario staff recibe los campos de FUENTES y sus etiquetas."""

        self.client.force_login(self.staff)

        respuesta = self.client.get(
            self._url("catalogo.itemcatalogo", self.item.pk)
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["precio_venta"], "150.00")
        self.assertEqual(datos["nombre"], self.item.nombre)
        self.assertIn("unidad", datos["_etiquetas"])
        self.assertEqual(
            datos["_etiquetas"]["tipo"],
            str(self.item.get_tipo_display()),
        )
        # Solo los campos de la lista blanca, más las etiquetas.
        from apps.common.autocompletar import FUENTES

        self.assertEqual(
            set(datos) - {"_etiquetas"},
            set(FUENTES["catalogo.itemcatalogo"]),
        )

    def test_modelo_no_permitido_404(self):
        """Un modelo fuera de FUENTES responde 404."""

        self.client.force_login(self.staff)

        respuesta = self.client.get(self._url("usuarios.usuario", self.staff.pk))

        self.assertEqual(respuesta.status_code, 404)

    def test_elemento_inexistente_404(self):
        """Un pk inexistente responde 404."""

        self.client.force_login(self.staff)

        respuesta = self.client.get(self._url("catalogo.itemcatalogo", 999999))

        self.assertEqual(respuesta.status_code, 404)

    def test_anonimo_redirige_al_login(self):
        """Un usuario anónimo es redirigido al login del admin."""

        respuesta = self.client.get(
            self._url("catalogo.itemcatalogo", self.item.pk)
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertIn(reverse("admin:login"), respuesta["Location"])

    def _etiqueta_select(self, html, nombre):
        coincidencia = re.search(
            rf'<select[^>]*name="{re.escape(nombre)}"[^>]*>',
            html,
        )
        self.assertIsNotNone(coincidencia, f"No se encontró el select {nombre}")

        return coincidencia.group(0)

    def test_mixin_agrega_atributos_en_el_alta(self):
        """En el alta, los selects configurados llevan data-autocompletar-*."""

        self.client.force_login(self.superusuario)

        html = self.client.get(
            reverse("admin:telecom_presupuestotelecom_add")
        ).content.decode()

        zona = self._etiqueta_select(html, "zona")
        self.assertIn("data-autocompletar-url", zona)
        self.assertIn("data-autocompletar-campos", zona)
        # El inline de detalles también configura el concepto.
        concepto = self._etiqueta_select(html, "detalles-0-concepto")
        self.assertIn("data-autocompletar-url", concepto)

    def test_mixin_omite_campos_solo_al_crear_en_la_edicion(self):
        """Al editar, zona y recargo no llevan autocompletado; el concepto sí."""

        from apps.telecom.models import PresupuestoTelecom, ZonaTelecom

        ZonaTelecom.objects.create(provincia="Chaco", ciudad_cabecera="Resistencia")
        presupuesto = PresupuestoTelecom(
            sucursal=t.crear_sucursal(provincia="Chaco"),
            sitio_obra="Sitio",
            tipo_trabajo="INSTALACION",
        )
        presupuesto.full_clean()
        presupuesto.save()

        self.client.force_login(self.superusuario)

        html = self.client.get(
            reverse(
                "admin:telecom_presupuestotelecom_change",
                args=(presupuesto.pk,),
            )
        ).content.decode()

        self.assertNotIn("data-autocompletar-url", self._etiqueta_select(html, "zona"))
        self.assertNotIn(
            "data-autocompletar-url",
            self._etiqueta_select(html, "recargo"),
        )
        self.assertIn(
            "data-autocompletar-url",
            self._etiqueta_select(html, "detalles-0-concepto"),
        )
