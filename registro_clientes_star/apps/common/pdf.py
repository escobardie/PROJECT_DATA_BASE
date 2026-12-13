"""
Generación de presupuestos en PDF (reportlab).

Un único diseño para todos los presupuestos que se envían al
cliente: encabezado con los datos de la empresa, bloque del
cliente, tabla de ítems, totales, observaciones y condiciones.

Cada módulo arma un ``DocumentoPresupuesto`` con sus datos y
llama a ``generar_presupuesto_pdf``, que devuelve los bytes del
archivo. Los datos de la empresa salen de ``settings.EMPRESA``.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from xml.sax.saxutils import escape

# ======================================================
# PALETA
# ======================================================

COLOR_PRINCIPAL = colors.HexColor("#1e3a8a")
COLOR_SUAVE = colors.HexColor("#eef2ff")
COLOR_LINEA = colors.HexColor("#cbd5e1")
COLOR_TEXTO_SECUNDARIO = colors.HexColor("#64748b")
COLOR_CEBRA = colors.HexColor("#f8fafc")

MARGEN = 16 * mm


# ======================================================
# FORMATO
# ======================================================

def formatear_importe(valor, decimales=2):
    """
    1234567.5 → "1.234.567,50" (formato argentino).
    """

    valor = Decimal(valor or 0).quantize(
        Decimal(1).scaleb(-decimales),
        rounding=ROUND_HALF_UP,
    )
    texto = f"{valor:,.{decimales}f}"

    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def formatear_cantidad(valor):
    """
    Cantidades sin decimales de más: 2 → "2", 1.5 → "1,5".
    """

    valor = Decimal(valor or 0).normalize()
    texto = format(valor, "f")

    if "." in texto:
        entero, decimales = texto.split(".")
        return f"{formatear_importe(entero, 0)},{decimales}"

    return formatear_importe(texto, 0)


def formatear_fecha(valor):
    if not valor:
        return ""

    if hasattr(valor, "hour"):
        valor = timezone.localtime(valor) if timezone.is_aware(valor) else valor

    return valor.strftime("%d/%m/%Y")


# ======================================================
# DATOS DEL DOCUMENTO
# ======================================================

@dataclass
class Columna:
    titulo: str
    ancho: float           # proporción del ancho útil
    numerica: bool = False


@dataclass
class DocumentoPresupuesto:
    """
    Todo lo que se imprime en un presupuesto.

    ``filas`` son listas de textos ya formateados, en el orden de
    ``columnas``. ``totales`` es una lista de (etiqueta, importe)
    y el último se resalta como total final; ``totales_destacados``
    permite resaltar más de uno (p. ej. totales en dos monedas).
    """

    titulo: str
    codigo: str
    fecha: object
    cliente: list[tuple[str, str]]
    columnas: list[Columna]
    filas: list[list[str]]
    totales: list[tuple[str, str]]
    referencia: list[tuple[str, str]] = field(default_factory=list)
    totales_destacados: int = 1
    observaciones: str = ""
    notas_totales: list[str] = field(default_factory=list)
    validez_dias: int | None = None
    nombre_archivo: str = "presupuesto.pdf"


# ======================================================
# ESTILOS
# ======================================================

def _estilos():
    base = getSampleStyleSheet()

    normal = ParagraphStyle(
        "normal", parent=base["Normal"], fontName="Helvetica",
        fontSize=9, leading=12,
    )

    return {
        "normal": normal,
        "chico": ParagraphStyle("chico", parent=normal, fontSize=8, leading=10,
                                textColor=COLOR_TEXTO_SECUNDARIO),
        "empresa": ParagraphStyle("empresa", parent=normal, fontName="Helvetica-Bold",
                                  fontSize=14, leading=17, textColor=COLOR_PRINCIPAL),
        "titulo": ParagraphStyle("titulo", parent=normal, fontName="Helvetica-Bold",
                                 fontSize=16, leading=19, alignment=TA_RIGHT,
                                 textColor=COLOR_PRINCIPAL),
        "derecha": ParagraphStyle("derecha", parent=normal, alignment=TA_RIGHT),
        "seccion": ParagraphStyle("seccion", parent=normal, fontName="Helvetica-Bold",
                                  fontSize=9, textColor=COLOR_PRINCIPAL, spaceAfter=3),
        "celda": ParagraphStyle("celda", parent=normal, fontSize=8.5, leading=10.5),
        "celda_num": ParagraphStyle("celda_num", parent=normal, fontSize=8.5,
                                    leading=10.5, alignment=TA_RIGHT),
        "cabecera": ParagraphStyle("cabecera", parent=normal, fontName="Helvetica-Bold",
                                   fontSize=8.5, textColor=colors.white),
        "cabecera_num": ParagraphStyle("cabecera_num", parent=normal,
                                       fontName="Helvetica-Bold", fontSize=8.5,
                                       textColor=colors.white, alignment=TA_RIGHT),
    }


def _p(texto, estilo):
    """Párrafo con el texto escapado (los datos vienen del usuario)."""

    return Paragraph(escape(str(texto or "")).replace("\n", "<br/>"), estilo)


# ======================================================
# BLOQUES
# ======================================================

def _empresa():
    return getattr(settings, "EMPRESA", {}) or {}


def _bloque_encabezado(doc, est, ancho):
    empresa = _empresa()

    datos_empresa = [_p(empresa.get("nombre") or "", est["empresa"])]
    for clave in ("cuit", "direccion", "telefono", "email", "web"):
        valor = empresa.get(clave)
        if valor:
            prefijo = "CUIT " if clave == "cuit" else ""
            datos_empresa.append(_p(f"{prefijo}{valor}", est["chico"]))

    logo = empresa.get("logo")
    columna_empresa = datos_empresa

    if logo and Path(logo).is_file():
        imagen = Image(str(logo))
        proporcion = imagen.imageWidth / float(imagen.imageHeight or 1)
        imagen.drawHeight = 16 * mm
        imagen.drawWidth = min(16 * mm * proporcion, ancho * 0.35)
        imagen.hAlign = "LEFT"
        columna_empresa = [imagen, Spacer(1, 2 * mm), *datos_empresa]

    columna_doc = [
        _p(doc.titulo, est["titulo"]),
        Spacer(1, 1.5 * mm),
        _p(f"N° {doc.codigo}", est["derecha"]),
        _p(f"Fecha: {formatear_fecha(doc.fecha)}", est["derecha"]),
    ]

    if doc.validez_dias:
        columna_doc.append(
            _p(f"Válido por {doc.validez_dias} días", est["derecha"])
        )

    tabla = Table(
        [[columna_empresa, columna_doc]],
        colWidths=[ancho * 0.55, ancho * 0.45],
    )
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, COLOR_PRINCIPAL),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4 * mm),
    ]))

    return tabla


def _bloque_datos(titulo, pares, est, ancho):
    """Recuadro con pares etiqueta / valor en dos columnas."""

    pares = [(e, v) for e, v in pares if v]
    if not pares:
        return None

    celdas = []
    for etiqueta, valor in pares:
        celdas.append(
            Paragraph(
                f"<font color='#64748b'>{escape(etiqueta)}:</font> "
                f"{escape(str(valor))}",
                est["normal"],
            )
        )

    if len(celdas) % 2:
        celdas.append("")

    filas = [celdas[i:i + 2] for i in range(0, len(celdas), 2)]

    tabla = Table(
        [[_p(titulo, est["seccion"]), ""], *filas],
        colWidths=[ancho / 2, ancho / 2],
    )
    tabla.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, -1), COLOR_SUAVE),
        ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 1.2 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2 * mm),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))

    return tabla


def _bloque_items(doc, est, ancho):
    total_prop = sum(c.ancho for c in doc.columnas)
    anchos = [ancho * c.ancho / total_prop for c in doc.columnas]

    cabecera = [
        _p(c.titulo, est["cabecera_num" if c.numerica else "cabecera"])
        for c in doc.columnas
    ]

    filas = [
        [
            _p(valor, est["celda_num" if col.numerica else "celda"])
            for valor, col in zip(fila, doc.columnas)
        ]
        for fila in doc.filas
    ]

    if not filas:
        filas = [[_p("Sin ítems.", est["chico"])] + [""] * (len(doc.columnas) - 1)]

    tabla = Table([cabecera, *filas], colWidths=anchos, repeatRows=1)

    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), COLOR_PRINCIPAL),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, COLOR_LINEA),
    ]
    for i in range(2, len(filas) + 1, 2):
        estilo.append(("BACKGROUND", (0, i), (-1, i), COLOR_CEBRA))

    tabla.setStyle(TableStyle(estilo))

    return tabla


def _bloque_totales(doc, est, ancho):
    destacados = max(1, doc.totales_destacados)
    corte = len(doc.totales) - destacados

    filas = []
    for i, (etiqueta, importe) in enumerate(doc.totales):
        fuerte = i >= corte
        estilo_valor = ParagraphStyle(
            f"tot{i}", parent=est["derecha"],
            fontName="Helvetica-Bold" if fuerte else "Helvetica",
            fontSize=11 if fuerte else 9,
            textColor=colors.white if fuerte else colors.black,
        )
        filas.append([_p(etiqueta, estilo_valor), _p(importe, estilo_valor)])

    tabla = Table(filas, colWidths=[ancho * 0.28, ancho * 0.2], hAlign="RIGHT")

    estilo = [
        ("TOPPADDING", (0, 0), (-1, -1), 1.4 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),  # alineado con la tabla de ítems
    ]
    if corte > 0:
        estilo.append(("LINEBELOW", (0, 0), (-1, corte - 1), 0.4, COLOR_LINEA))
    estilo.append(("BACKGROUND", (0, corte), (-1, -1), COLOR_PRINCIPAL))

    tabla.setStyle(TableStyle(estilo))

    bloque = [tabla]
    for nota in doc.notas_totales:
        bloque.append(Spacer(1, 1 * mm))
        bloque.append(_p(nota, ParagraphStyle("nota", parent=est["chico"],
                                              alignment=TA_RIGHT)))

    return KeepTogether(bloque)


def _bloque_texto(titulo, texto, est):
    if not texto:
        return []

    return [
        Spacer(1, 5 * mm),
        _p(titulo, est["seccion"]),
        _p(texto, est["normal"]),
    ]


# ======================================================
# PIE DE PÁGINA
# ======================================================

def _dibujar_pie(pie, total):
    def dibujar(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(COLOR_TEXTO_SECUNDARIO)
        y = 9 * mm
        canvas.drawString(MARGEN, y, pie)
        canvas.drawRightString(
            A4[0] - MARGEN, y, f"Página {doc.page} de {total}"
        )
        canvas.restoreState()

    return dibujar


# ======================================================
# GENERACIÓN
# ======================================================

def _armar_contenido(doc, ancho):
    est = _estilos()
    contenido = [_bloque_encabezado(doc, est, ancho), Spacer(1, 5 * mm)]

    cliente = _bloque_datos("Cliente", doc.cliente, est, ancho)
    if cliente:
        contenido += [cliente, Spacer(1, 3 * mm)]

    referencia = _bloque_datos("Referencia", doc.referencia, est, ancho)
    if referencia:
        contenido += [referencia, Spacer(1, 3 * mm)]

    contenido += [
        Spacer(1, 2 * mm),
        _bloque_items(doc, est, ancho),
        Spacer(1, 4 * mm),
        _bloque_totales(doc, est, ancho),
    ]

    contenido += _bloque_texto("Observaciones", doc.observaciones, est)
    contenido += _bloque_texto(
        "Condiciones", _empresa().get("condiciones_presupuesto", ""), est
    )

    return contenido


def generar_presupuesto_pdf(doc: DocumentoPresupuesto) -> bytes:
    """
    Devuelve el PDF del presupuesto como bytes.
    """

    empresa = _empresa()
    pie = " · ".join(
        v for v in (empresa.get("nombre"), f"{doc.titulo} {doc.codigo}") if v
    )

    def construir(total_paginas):
        salida = BytesIO()
        plantilla = SimpleDocTemplate(
            salida,
            pagesize=A4,
            leftMargin=MARGEN,
            rightMargin=MARGEN,
            topMargin=MARGEN,
            bottomMargin=MARGEN + 4 * mm,
            title=f"{doc.titulo} {doc.codigo}",
            author=empresa.get("nombre") or "",
        )
        ancho = A4[0] - 2 * MARGEN
        pie_paginas = _dibujar_pie(pie, total_paginas)
        plantilla.build(
            _armar_contenido(doc, ancho),
            onFirstPage=pie_paginas,
            onLaterPages=pie_paginas,
        )
        return salida.getvalue(), plantilla.page

    # Dos pasadas: la primera cuenta las páginas para el pie.
    _, total = construir("?")
    contenido, _ = construir(total)

    return contenido
