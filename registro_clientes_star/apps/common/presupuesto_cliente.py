"""
Datos del cliente y de la sucursal tal como se imprimen
en los presupuestos en PDF (Proyecto y Telecom).
"""


def _direccion(obj):
    partes = [
        " ".join(p for p in (obj.direccion, obj.numero) if p),
        f"Piso {obj.piso}" if getattr(obj, "piso", "") else "",
        f"Dto. {obj.departamento}" if getattr(obj, "departamento", "") else "",
    ]
    calle = ", ".join(p for p in partes if p)
    localidad = ", ".join(
        p for p in (
            obj.ciudad,
            obj.get_provincia_display() if hasattr(obj, "get_provincia_display") else obj.provincia,
        ) if p
    )
    if obj.codigo_postal:
        localidad = f"({obj.codigo_postal}) {localidad}"

    return " — ".join(p for p in (calle, localidad) if p)


def nombre_cliente(cliente):
    if cliente.razon_social:
        return cliente.razon_social

    return ", ".join(p for p in (cliente.apellido, cliente.nombre) if p)


def datos_cliente(sucursal):
    """
    Lista de (etiqueta, valor) para el bloque "Cliente".
    """

    cliente = sucursal.cuenta_cliente

    return [
        ("Razón social" if cliente.razon_social else "Cliente", nombre_cliente(cliente)),
        ("CUIT" if cliente.cuit else "DNI", cliente.cuit or cliente.dni),
        ("Sucursal", sucursal.nombre),
        ("Dirección", _direccion(sucursal)),
        ("Teléfono", sucursal.telefono or cliente.telefono or cliente.celular),
        ("Email", sucursal.email or cliente.email),
    ]
