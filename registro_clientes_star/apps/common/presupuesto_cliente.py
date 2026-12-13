"""
Cliente y sitio tal como se imprimen en los presupuestos en PDF
(Proyecto y Telecom), con el formato del modelo STAR BASE:

    Cliente: AIR LIQUIDE ARG SA.
    Sitio: RN 16 - Nicolas Avellaneda - km 17 – Resistencia, Chaco.
"""


def nombre_cliente(cliente):
    if cliente.razon_social:
        return cliente.razon_social

    return ", ".join(p for p in (cliente.apellido, cliente.nombre) if p)


def _provincia(obj):
    if hasattr(obj, "get_provincia_display"):
        return obj.get_provincia_display()

    return obj.provincia or ""


def localidad(obj):
    """ "Resistencia, Chaco" """

    return ", ".join(p for p in (obj.ciudad, _provincia(obj)) if p)


def calle(obj):
    partes = [
        " ".join(p for p in (obj.direccion, obj.numero) if p),
        f"Piso {obj.piso}" if getattr(obj, "piso", "") else "",
        f"Dto. {obj.departamento}" if getattr(obj, "departamento", "") else "",
    ]

    return ", ".join(p for p in partes if p)


def sitio(lugar, sucursal):
    """
    "<lugar> – <ciudad>, <provincia>."; si no hay lugar propio se
    usa la dirección de la sucursal.
    """

    lugar = lugar or calle(sucursal)
    texto = " – ".join(p for p in (lugar, localidad(sucursal)) if p)

    return f"{texto}." if texto and not texto.endswith(".") else texto
