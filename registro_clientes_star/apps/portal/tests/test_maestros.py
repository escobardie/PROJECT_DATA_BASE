"""
Datos maestros desde el portal: clientes, sucursales y
catálogo (los "Agregar" y "Modificar" del admin).
"""

from decimal import Decimal

from apps.catalogo.models import CategoriaCatalogo, ItemCatalogo
from apps.common import testing as t
from apps.cuenta_cliente.models import CuentaCliente, Sucursal

from .test_operacion import OperacionTestCase

DOMICILIO = {
    "direccion": "Av. Sarmiento",
    "numero": "1500",
    "provincia": "Chaco",
    "ciudad": "Resistencia",
    "codigo_postal": "3500",
}


class ClientesTests(OperacionTestCase):

    def test_gerencia_crea_una_empresa(self):
        self.entrar(self.gerente)
        respuesta = self.post("portal:cliente_nuevo", datos={
            "tipo_cliente": "EMPRESA",
            "razon_social": "Seguridad del Norte SA",
            "cuit": "30712345678",
            **DOMICILIO,
        })

        cliente = CuentaCliente.objects.get(razon_social="Seguridad del Norte SA")
        self.assertTrue(cliente.codigo)
        self.assertTrue(cliente.is_active)
        # Sigue a cargar la primera sucursal, con el domicilio del cliente.
        self.assertRedirects(
            respuesta, f"/app/sucursales/nueva/?cliente={cliente.pk}", fetch_redirect_response=False,
        )
        form = self.get("portal:sucursal_nueva", cliente=cliente.pk).context["form"]
        self.assertEqual(form.initial["cuenta_cliente"], cliente.pk)
        self.assertEqual(form.initial["direccion"], "Av. Sarmiento")
        self.assertEqual(form.initial["nombre"], "Casa central")

    def test_valida_como_el_modelo(self):
        self.entrar(self.gerente)
        respuesta = self.post("portal:cliente_nuevo", datos={"tipo_cliente": "EMPRESA", **DOMICILIO})

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Una empresa debe tener razón social.")
        self.assertFalse(CuentaCliente.objects.filter(direccion="Av. Sarmiento").exists())

    def test_editar_cliente(self):
        cliente = t.crear_cliente()
        self.entrar(self.gerente)
        self.assertContains(self.get("portal:cliente_detalle", cliente.pk), "Editar cliente")

        datos = {
            "tipo_cliente": cliente.tipo_cliente,
            "razon_social": "Nuevo nombre SA",
            "cuit": cliente.cuit,
            **DOMICILIO,
            "is_active": "on",
        }
        self.post("portal:cliente_editar", cliente.pk, datos=datos)
        cliente.refresh_from_db()
        self.assertEqual(cliente.razon_social, "Nuevo nombre SA")

    def test_auditor_no_crea_ni_edita(self):
        cliente = t.crear_cliente()
        self.entrar(self.auditor)

        self.assertEqual(self.get("portal:cliente_nuevo").status_code, 403)
        self.assertEqual(self.get("portal:cliente_editar", cliente.pk).status_code, 403)
        self.assertNotContains(self.get("portal:sucursal_lista"), "Nuevo cliente")
        self.assertNotContains(self.get("portal:cliente_detalle", cliente.pk), "Editar cliente")


class SucursalesTests(OperacionTestCase):

    def test_crear_sucursal(self):
        cliente = t.crear_cliente()
        self.entrar(self.gerente)
        self.assertContains(self.get("portal:sucursal_lista"), "Nueva sucursal")

        self.post("portal:sucursal_nueva", datos={
            "cuenta_cliente": cliente.pk, "nombre": "Depósito", **DOMICILIO,
        })
        sucursal = Sucursal.objects.get(cuenta_cliente=cliente, nombre="Depósito")
        self.assertTrue(sucursal.codigo)

    def test_no_repite_nombre_en_el_mismo_cliente(self):
        sucursal = t.crear_sucursal(nombre="Depósito")
        self.entrar(self.gerente)
        respuesta = self.post("portal:sucursal_nueva", datos={
            "cuenta_cliente": sucursal.cuenta_cliente_id, "nombre": "Depósito", **DOMICILIO,
        })

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Sucursal.objects.filter(nombre="Depósito").count(), 1)

    def test_editar_sin_cambiar_el_cliente(self):
        sucursal = t.crear_sucursal()
        otro = t.crear_cliente()
        self.entrar(self.gerente)
        self.assertContains(self.get("portal:sucursal_detalle", sucursal.pk), "Editar sucursal")

        self.post("portal:sucursal_editar", sucursal.pk, datos={
            "cuenta_cliente": otro.pk, "nombre": "Renombrada", **DOMICILIO, "is_active": "on",
        })
        sucursal.refresh_from_db()
        self.assertEqual(sucursal.nombre, "Renombrada")
        self.assertNotEqual(sucursal.cuenta_cliente, otro)

    def test_domicilio_del_cliente_para_autocompletar(self):
        import json

        cliente = t.crear_cliente(direccion="Güemes")
        self.entrar(self.gerente)
        form = self.get("portal:sucursal_nueva").context["form"]
        datos = json.loads(form.fields["cuenta_cliente"].widget.attrs["data-autocompletar"])
        self.assertEqual(datos[str(cliente.pk)]["campos"]["direccion"], "Güemes")


class CatalogoTests(OperacionTestCase):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.categoria = t.crear_categoria(nombre="Cámaras")
        cls.item = t.crear_item(nombre="Domo 4MP", categoria=cls.categoria)

    def test_menu_y_listado(self):
        for usuario in (self.gerente, self.auditor, self.creador, self.tecnico):
            with self.subTest(usuario=usuario.email):
                self.entrar(usuario)
                respuesta = self.get("portal:catalogo_lista")
                self.assertEqual(respuesta.status_code, 200)
                self.assertContains(respuesta, "Domo 4MP")

    def test_importes_solo_para_quien_ve_costos(self):
        self.entrar(self.gerente)
        self.assertContains(self.get("portal:catalogo_lista"), "Costo $")
        self.entrar(self.creador)
        self.assertNotContains(self.get("portal:catalogo_lista"), "Costo $")

    def test_crear_y_editar_item(self):
        self.entrar(self.gerente)
        self.post("portal:item_catalogo_nuevo", datos={
            "categoria": self.categoria.pk, "tipo": "MATERIAL", "nombre": "Cable UTP",
            "unidad": self.item.unidad, "costo": "100", "precio_venta": "150", "orden": "0",
        })
        item = ItemCatalogo.objects.get(nombre="Cable UTP")
        self.assertTrue(item.codigo)
        self.assertEqual(item.precio_venta, Decimal("150.00"))

        datos = {
            "categoria": self.categoria.pk, "tipo": item.tipo, "nombre": "Cable UTP cat6",
            "unidad": item.unidad, "costo": "100", "precio_venta": "180", "orden": "0", "is_active": "on",
        }
        self.post("portal:item_catalogo_editar", item.pk, datos=datos)
        item.refresh_from_db()
        self.assertEqual(item.nombre, "Cable UTP cat6")

    def test_precio_menor_al_costo(self):
        self.entrar(self.gerente)
        datos = {
            "categoria": self.categoria.pk, "tipo": self.item.tipo, "nombre": self.item.nombre,
            "unidad": self.item.unidad, "costo": "100", "precio_venta": "50", "orden": "0", "is_active": "on",
        }
        respuesta = self.post("portal:item_catalogo_editar", self.item.pk, datos=datos)
        self.assertContains(respuesta, "no puede ser menor que el costo")

    def test_nueva_categoria_sigue_al_alta_de_item(self):
        self.entrar(self.gerente)
        respuesta = self.post("portal:categoria_catalogo_nueva", datos={"nombre": "Alarmas", "orden": "0"})
        categoria = CategoriaCatalogo.objects.get(nombre="Alarmas")
        self.assertRedirects(
            respuesta, f"/app/catalogo/nuevo/?categoria={categoria.pk}", fetch_redirect_response=False,
        )

    def test_solo_gerencia_gestiona(self):
        self.entrar(self.auditor)
        self.assertNotContains(self.get("portal:catalogo_lista"), "Nuevo ítem")
        self.assertEqual(self.get("portal:item_catalogo_nuevo").status_code, 403)
        self.assertEqual(self.get("portal:item_catalogo_editar", self.item.pk).status_code, 403)
