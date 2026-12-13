"""
Presupuesto Telecom en PDF.

La mano de obra se cotiza en pesos y se ajusta por el factor de
la zona y el recargo; los materiales se cotizan en dólares. Por
eso el documento cierra con dos totales, uno por moneda.
"""

from decimal import Decimal

from django.utils import timezone
from django.utils.text import slugify

from apps.common.choices import TipoConceptoTelecomChoices
from apps.common.pdf import (
    Columna,
    DocumentoPresupuesto,
    aplicar_opciones,
    formatear_cantidad,
    formatear_importe,
    generar_presupuesto_pdf,
)
from apps.common.presupuesto_cliente import nombre_cliente, sitio
from apps.common.presupuesto_opciones import opciones_por_defecto

CERO = Decimal("0")
UNO = Decimal("1")


def _factor(valor):
    return formatear_importe(valor or UNO)


def contexto_presupuesto(presupuesto) -> dict:
    """
    Textos sugeridos para "Preparar presupuesto".
    """

    sucursal = presupuesto.sucursal
    lineas = [
        f"**Cliente:** {nombre_cliente(sucursal.cuenta_cliente)}",
        f"**Sucursal:** {sucursal.nombre}",
        f"**Sitio:** {sitio(presupuesto.sitio_obra, sucursal)}",
    ]
    if presupuesto.codigo_wo:
        lineas.append(f"**Código WO:** {presupuesto.codigo_wo}")

    return {
        "fecha": presupuesto.fecha_solicitud or timezone.localdate(),
        "titulo": presupuesto.get_tipo_trabajo_display(),
        "sitio": "\n".join(lineas),
        "descripcion": "",
        "observaciones": presupuesto.observaciones or "",
        "moneda": "pesos argentinos (mano de obra) y dólares estadounidenses (materiales)",
    }


def armar_documento_telecom(presupuesto, opciones=None) -> DocumentoPresupuesto:
    detalles = list(
        presupuesto.detalles.select_related("concepto").order_by("tipo", "pk")
    )

    columnas = [
        Columna("#", 0.5, numerica=True),
        Columna("Concepto", 4.5),
        Columna("Tipo", 2.1),
        Columna("Cant.", 1.0, numerica=True),
        Columna("Mon.", 1.0),
        Columna("P. unitario", 1.6, numerica=True, es_precio=True),
        Columna("Importe", 1.7, numerica=True, es_precio=True),
    ]

    filas = []
    mano_obra = materiales = CERO

    for numero, d in enumerate(detalles, start=1):
        # La moneda la define el tipo (regla de ConceptoTelecom), así
        # no dependemos de valores viejos guardados en la línea.
        es_mano_obra = d.tipo == TipoConceptoTelecomChoices.MANO_DE_OBRA
        moneda = "ARS" if es_mano_obra else "USD"
        filas.append([
            str(numero),
            d.nombre_concepto or (d.concepto.nombre if d.concepto_id else ""),
            d.get_tipo_display(),
            formatear_cantidad(d.cantidad),
            moneda,
            formatear_importe(d.precio_unitario),
            formatear_importe(d.subtotal),
        ])

        if es_mano_obra:
            mano_obra += d.subtotal or CERO
        else:
            materiales += d.subtotal or CERO

    factor_zona = presupuesto.factor_multiplicador_zona or UNO
    factor_recargo = presupuesto.factor_recargo or UNO
    mano_obra_ajustada = mano_obra * factor_zona * factor_recargo

    totales = [("Subtotal mano de obra ARS", formatear_importe(mano_obra))]

    if factor_zona != UNO:
        totales.append(("Factor de zona", f"× {_factor(factor_zona)}"))
    if factor_recargo != UNO:
        totales.append(("Recargo", f"× {_factor(factor_recargo)}"))

    totales += [
        ("Total mano de obra ARS", formatear_importe(mano_obra_ajustada)),
        ("Total materiales USD", formatear_importe(materiales)),
    ]

    documento = DocumentoPresupuesto(
        codigo=presupuesto.codigo,
        fecha=timezone.localdate(),
        columnas=columnas,
        filas=filas,
        totales=totales,
        totales_destacados=2,
        importes_en_letras=[
            ("Mano de obra", "ARS", mano_obra_ajustada),
            ("Materiales", "USD", materiales),
        ],
        notas_totales=[
            "La mano de obra se cotiza en pesos argentinos y los "
            "materiales en dólares estadounidenses.",
        ],
        nombre_archivo=f"presupuesto-{slugify(presupuesto.codigo)}.pdf",
    )

    if opciones is None:
        opciones = opciones_por_defecto(contexto_presupuesto(presupuesto))

    return aplicar_opciones(documento, opciones)


def generar_pdf_telecom(presupuesto, opciones=None):
    """
    Devuelve (bytes del PDF, nombre de archivo sugerido).
    """

    documento = armar_documento_telecom(presupuesto, opciones)

    return generar_presupuesto_pdf(documento), documento.nombre_archivo
