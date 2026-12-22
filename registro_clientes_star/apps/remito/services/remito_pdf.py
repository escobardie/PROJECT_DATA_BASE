"""
Remito en PDF: el mismo diseño del remito de ejemplo (empresa y
número arriba, origen y destino debajo), con los ítems entregados y
el «Recibí conforme» para firmar.
"""

from decimal import Decimal

from apps.common.choices import EstadoRemitoChoices, MonedaChoices
from apps.common.pdf import (
    BloqueRemito,
    Columna,
    DocumentoRemito,
    formatear_cantidad,
    formatear_importe,
    generar_remito_pdf,
)
from apps.common.presupuesto_cliente import calle, localidad, nombre_cliente, sitio


def texto_origen(remito) -> str:
    """ "Sucursal – dirección – trabajo – PRY-000012" """

    origen = remito.documento_origen

    return " – ".join(
        parte for parte in (
            remito.sucursal.nombre,
            sitio(remito.domicilio_entrega, remito.sucursal).rstrip("."),
            remito.referencia,
            origen.codigo if origen else "",
        ) if parte
    )


def texto_destino(remito) -> str:
    """Razón social, dirección y CUIT, un dato por renglón."""

    cliente = remito.sucursal.cuenta_cliente
    lugar = " - ".join(p for p in (calle(cliente), localidad(cliente)) if p)

    return "\n".join(
        linea for linea in (
            nombre_cliente(cliente),
            lugar,
            f"Cuit: {cliente.cuit}" if cliente.cuit else "",
        ) if linea
    )


def armar_documento(remito, usuario=None) -> DocumentoRemito:
    """
    ``usuario`` firma la vista previa de un borrador; un remito
    emitido lleva siempre la firma de quien lo emitió.
    """

    from apps.perfil.servicios import datos_firma

    detalles = list(remito.detalles.order_by("pk"))
    monedas = [
        m for m in MonedaChoices.values if any(d.moneda == m for d in detalles)
    ]

    columnas = [
        Columna("#", 0.5, numerica=True),
        Columna("Código", 1.7),
        Columna("Descripción", 4.0),
        Columna("Cant.", 1.0, numerica=True),
        Columna("Unidad", 1.2),
        Columna("P. unitario", 2.1, numerica=True, es_precio=True),
        Columna("Importe", 2.3, numerica=True, es_precio=True),
    ]
    filas = [
        [
            str(orden),
            d.codigo,
            d.descripcion,
            formatear_cantidad(d.cantidad),
            d.get_unidad_display(),
            f"{d.moneda} {formatear_importe(d.precio_unitario)}",
            f"{d.moneda} {formatear_importe(d.subtotal)}",
        ]
        for orden, d in enumerate(detalles, start=1)
    ]

    # Pesos y dólares por separado: no se inventa un tipo de cambio.
    totales = {
        m: sum((d.subtotal for d in detalles if d.moneda == m), Decimal("0"))
        for m in monedas
    }

    borrador = remito.es_borrador
    if remito.estado == EstadoRemitoChoices.ANULADO:
        leyenda = "ANULADO"
    elif borrador:
        leyenda = "BORRADOR – sin validez"
    else:
        leyenda = ""

    return DocumentoRemito(
        numero=remito.numero_completo or "sin número",
        fecha=remito.fecha,
        leyenda=leyenda,
        origen=remito.origen_emitido or texto_origen(remito),
        destino=remito.destino_emitido or texto_destino(remito),
        bloques=[
            BloqueRemito(
                titulo="Detalle de la entrega",
                columnas=columnas,
                filas=filas,
                totales=[(f"Total {m}", formatear_importe(t)) for m, t in totales.items()],
                totales_destacados=len(totales) or 1,
                importes_en_letras=[("", m, t) for m, t in totales.items()],
            ),
        ],
        observaciones=remito.observaciones,
        mostrar_precios=remito.mostrar_precios,
        mostrar_totales=remito.mostrar_precios,
        mas_iva=True,
        recibi_conforme=True,
        firma=datos_firma(remito.usuario_emision or usuario),
        nombre_archivo=f"remito-{remito.numero_completo or remito.codigo}.pdf",
    )


def generar_pdf_remito(remito, usuario=None):
    """(bytes del PDF, nombre de archivo). No numera ni guarda nada."""

    documento = armar_documento(remito, usuario)

    return generar_remito_pdf(documento), documento.nombre_archivo
