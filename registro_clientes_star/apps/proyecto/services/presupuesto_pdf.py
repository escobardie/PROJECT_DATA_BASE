"""
Presupuesto en PDF de un Proyecto, para enviar al cliente.

Sólo muestra precios de venta: nunca costos ni márgenes.
"""

from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from django.utils.text import slugify

from apps.common.pdf import (
    Columna,
    DocumentoPresupuesto,
    formatear_cantidad,
    formatear_importe,
    generar_presupuesto_pdf,
)
from apps.common.presupuesto_cliente import datos_cliente
from apps.proyecto.services.totales import calcular_importes_detalle

CERO = Decimal("0")


def armar_documento_proyecto(proyecto) -> DocumentoPresupuesto:
    detalles = list(
        proyecto.detalles
        .filter(is_active=True)
        .select_related("item_catalogo")
        .order_by("orden", "pk")
    )

    # Importes recalculados en memoria con la misma fórmula que la
    # planilla, por si alguna línea guardada quedó desactualizada.
    for d in detalles:
        calcular_importes_detalle(d)

    hay_descuentos = any((d.descuento_importe or CERO) > 0 for d in detalles)
    hay_impuestos = any((d.impuestos_importe or CERO) > 0 for d in detalles)

    columnas = [
        Columna("#", 0.5, numerica=True),
        Columna("Descripción", 5),
        Columna("Cant.", 0.9, numerica=True),
        Columna("Unidad", 1.1),
        Columna("P. unitario", 1.5, numerica=True),
    ]
    if hay_descuentos:
        columnas.append(Columna("Descuento", 1.3, numerica=True))
    if hay_impuestos:
        columnas.append(Columna("Impuestos", 1.3, numerica=True))
    columnas.append(Columna("Importe", 1.6, numerica=True))

    filas = []
    subtotal = descuentos = impuestos = CERO

    for numero, d in enumerate(detalles, start=1):
        descripcion = d.descripcion or (d.item_catalogo.nombre if d.item_catalogo_id else "")

        fila = [
            str(numero),
            descripcion,
            formatear_cantidad(d.cantidad),
            d.get_unidad_display() if d.unidad else "",
            formatear_importe(d.precio_unitario),
        ]
        if hay_descuentos:
            fila.append(formatear_importe(d.descuento_importe) if d.descuento_importe else "")
        if hay_impuestos:
            fila.append(formatear_importe(d.impuestos_importe) if d.impuestos_importe else "")
        fila.append(formatear_importe(d.total))
        filas.append(fila)

        subtotal += d.subtotal or CERO
        descuentos += d.descuento_importe or CERO
        impuestos += d.impuestos_importe or CERO

    moneda = proyecto.moneda or ""
    totales = [("Subtotal", formatear_importe(subtotal))]
    if descuentos:
        totales.append(("Descuentos", f"-{formatear_importe(descuentos)}"))
    if impuestos:
        totales.append(("Impuestos", formatear_importe(impuestos)))
    totales.append(
        (f"Total {moneda}".strip(), formatear_importe(subtotal - descuentos + impuestos))
    )

    referencia = [
        ("Proyecto", proyecto.nombre),
        ("Responsable", proyecto.responsable.get_full_name() if proyecto.responsable_id else ""),
        ("Moneda", proyecto.get_moneda_display() if proyecto.moneda else ""),
    ]

    return DocumentoPresupuesto(
        titulo="Presupuesto",
        codigo=proyecto.codigo,
        fecha=proyecto.fecha_envio_cliente or timezone.localdate(),
        cliente=datos_cliente(proyecto.sucursal),
        referencia=referencia,
        columnas=columnas,
        filas=filas,
        totales=totales,
        observaciones=proyecto.descripcion or "",
        validez_dias=getattr(settings, "PRESUPUESTO_VALIDEZ_DIAS", None),
        nombre_archivo=f"presupuesto-{slugify(proyecto.codigo)}.pdf",
    )


def generar_pdf_proyecto(proyecto):
    """
    Devuelve (bytes del PDF, nombre de archivo sugerido).
    """

    documento = armar_documento_proyecto(proyecto)

    return generar_presupuesto_pdf(documento), documento.nombre_archivo
