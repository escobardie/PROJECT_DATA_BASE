"""
Presupuesto Telecom en PDF.

La mano de obra se cotiza en pesos y se ajusta por el factor de
la zona y el recargo; los materiales se cotizan en dólares. Por
eso el documento cierra con dos totales, uno por moneda.
"""

from decimal import Decimal

from django.conf import settings
from django.utils import timezone
from django.utils.text import slugify

from apps.common.choices import TipoConceptoTelecomChoices
from apps.common.pdf import (
    Columna,
    DocumentoPresupuesto,
    formatear_cantidad,
    formatear_importe,
    generar_presupuesto_pdf,
)
from apps.common.presupuesto_cliente import datos_cliente

CERO = Decimal("0")
UNO = Decimal("1")


def _factor(valor):
    return formatear_importe(valor or UNO)


def armar_documento_telecom(presupuesto) -> DocumentoPresupuesto:
    detalles = list(
        presupuesto.detalles.select_related("concepto").order_by("tipo", "pk")
    )

    columnas = [
        Columna("#", 0.5, numerica=True),
        Columna("Concepto", 5),
        Columna("Tipo", 1.6),
        Columna("Cant.", 0.9, numerica=True),
        Columna("Mon.", 1.0),
        Columna("P. unitario", 1.6, numerica=True),
        Columna("Importe", 1.7, numerica=True),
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

    referencia = [
        ("Código WO", presupuesto.codigo_wo),
        ("Sitio de obra", presupuesto.sitio_obra),
        ("Tipo de trabajo", presupuesto.get_tipo_trabajo_display()),
        ("Zona", str(presupuesto.zona) if presupuesto.zona_id else ""),
        ("Recargo", presupuesto.recargo.get_tipo_display() if presupuesto.recargo_id else ""),
        (
            "Distancia",
            f"{formatear_cantidad(presupuesto.distancia_km)} km"
            if presupuesto.distancia_km else "",
        ),
    ]

    return DocumentoPresupuesto(
        titulo="Presupuesto",
        codigo=presupuesto.codigo,
        fecha=presupuesto.fecha_solicitud or timezone.localdate(),
        cliente=datos_cliente(presupuesto.sucursal),
        referencia=referencia,
        columnas=columnas,
        filas=filas,
        totales=totales,
        totales_destacados=2,
        notas_totales=[
            "La mano de obra se cotiza en pesos argentinos y los "
            "materiales en dólares estadounidenses.",
        ],
        observaciones=presupuesto.observaciones or "",
        validez_dias=getattr(settings, "PRESUPUESTO_VALIDEZ_DIAS", None),
        nombre_archivo=f"presupuesto-{slugify(presupuesto.codigo)}.pdf",
    )


def generar_pdf_telecom(presupuesto):
    """
    Devuelve (bytes del PDF, nombre de archivo sugerido).
    """

    documento = armar_documento_telecom(presupuesto)

    return generar_presupuesto_pdf(documento), documento.nombre_archivo
