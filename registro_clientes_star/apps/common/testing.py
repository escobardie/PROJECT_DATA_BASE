"""
Datos de prueba reutilizables para los tests de todas las apps.

Cada función crea un registro válido con valores por defecto
razonables; los argumentos con nombre permiten ajustar lo que
cada test necesita. Ejemplo::

    from apps.common import testing as t

    usuario = t.crear_usuario(rol=t.ROL_TECNICOS)
    proyecto = t.crear_proyecto()
    item = t.crear_item(precio_venta="100.00", costo="60.00")
"""

import io
from decimal import Decimal
from itertools import count

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.utils import timezone

from apps.usuarios.services.roles import (  # noqa: F401  (reexportados)
    ROL_AUDITORES,
    ROL_CREADORES_PROYECTO,
    ROL_GERENCIA,
    ROL_PROVEEDORES,
    ROL_SUPERADMIN,
    ROL_TECNICOS,
    ROL_USUARIOS_CLIENTE,
)

_secuencia = count(1)


def _n():
    return next(_secuencia)


# ======================================================
# USUARIOS Y ROLES
# ======================================================

def crear_roles():
    """
    Crea los grupos y permisos reales del sistema (comando crear_roles).
    """

    call_command("crear_roles", verbosity=0, stdout=io.StringIO())


def crear_usuario(rol=None, superusuario=False, **datos):
    """
    Usuario activo de staff. ``rol`` es el nombre de un grupo
    (ROL_TECNICOS, ROL_GERENCIA...). Si el grupo no existe se crea
    vacío; para tener sus permisos reales llamar antes a crear_roles().
    """

    from apps.usuarios.models import Usuario

    n = _n()
    datos.setdefault("email", f"usuario{n}@prueba.test")
    datos.setdefault("first_name", "Usuario")
    datos.setdefault("last_name", f"Prueba {n}")
    datos.setdefault("is_staff", True)

    if superusuario:
        usuario = Usuario.objects.create_superuser(password="clave-prueba-123", **datos)
    else:
        usuario = Usuario.objects.create_user(password="clave-prueba-123", **datos)

    if rol:
        grupo, _ = Group.objects.get_or_create(name=rol)
        usuario.groups.add(grupo)

    return usuario


# ======================================================
# CLIENTES
# ======================================================

def crear_cliente(**datos):
    from apps.common.choices import TipoClienteChoices
    from apps.cuenta_cliente.models import CuentaCliente

    n = _n()
    datos.setdefault("tipo_cliente", TipoClienteChoices.EMPRESA)
    datos.setdefault("razon_social", f"Cliente de prueba {n} SA")
    datos.setdefault("cuit", f"30{n:08d}9"[:11])
    datos.setdefault("direccion", "Av. Siempre Viva")
    datos.setdefault("numero", "742")
    datos.setdefault("provincia", "Chaco")
    datos.setdefault("ciudad", "Resistencia")
    datos.setdefault("codigo_postal", "3500")

    return CuentaCliente.objects.create(**datos)


def crear_sucursal(cliente=None, **datos):
    from apps.cuenta_cliente.models import Sucursal

    n = _n()
    datos.setdefault("nombre", f"Sucursal {n}")
    datos.setdefault("direccion", "Calle Falsa")
    datos.setdefault("numero", "123")
    datos.setdefault("provincia", "Chaco")
    datos.setdefault("ciudad", "Resistencia")
    datos.setdefault("codigo_postal", "3500")

    return Sucursal.objects.create(
        cuenta_cliente=cliente or crear_cliente(),
        **datos,
    )


# ======================================================
# CATÁLOGO
# ======================================================

def crear_categoria(**datos):
    from apps.catalogo.models import CategoriaCatalogo

    datos.setdefault("nombre", f"Categoría {_n()}")

    return CategoriaCatalogo.objects.create(**datos)


def crear_item(tipo="MATERIAL", precio_venta="100.00", costo="60.00", **datos):
    from apps.catalogo.models import ItemCatalogo

    datos.setdefault("nombre", f"Ítem {_n()}")
    datos.setdefault("unidad", "UN")

    return ItemCatalogo.objects.create(
        categoria=datos.pop("categoria", None) or crear_categoria(),
        tipo=tipo,
        precio_venta=Decimal(precio_venta),
        costo=Decimal(costo),
        **datos,
    )


# ======================================================
# PROYECTOS
# ======================================================

def crear_proyecto(sucursal=None, responsable=None, **datos):
    from apps.proyecto.models import Proyecto

    datos.setdefault("nombre", f"Proyecto {_n()}")
    datos.setdefault("fecha_creacion", timezone.localdate())

    return Proyecto.objects.create(
        sucursal=sucursal or crear_sucursal(),
        responsable=responsable or crear_usuario(),
        **datos,
    )


def crear_detalle(proyecto=None, item=None, cantidad="1", **datos):
    """
    Detalle de proyecto con tipo, unidad y precio tomados del ítem.
    """

    from apps.proyecto.models import ProyectoDetalle

    item = item or crear_item()
    proyecto = proyecto or crear_proyecto()

    datos.setdefault("orden", proyecto.detalles.count() + 1)
    datos.setdefault("precio_unitario", item.precio_venta)

    return ProyectoDetalle.objects.create(
        proyecto=proyecto,
        item_catalogo=item,
        tipo=item.tipo,
        unidad=item.unidad,
        cantidad=Decimal(cantidad),
        **datos,
    )


# ======================================================
# ÓRDENES DE TRABAJO
# ======================================================

def crear_orden_trabajo(responsable=None, **datos):
    from apps.orden_trabajo.models import OrdenTrabajo

    if "sucursal" not in datos and not any(
        k in datos for k in ("proyecto", "servicio_contratado", "presupuesto_telecom")
    ):
        datos["sucursal"] = crear_sucursal()

    datos.setdefault("titulo", f"OT {_n()}")

    return OrdenTrabajo.objects.create(
        responsable=responsable or crear_usuario(),
        **datos,
    )
