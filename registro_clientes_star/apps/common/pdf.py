"""
Generación de presupuestos en PDF (reportlab).

Diseño institucional sobre el modelo "0000_PRESUPUESTO":

- Membrete de página completa en cada hoja (logo STAR, GRUPOSTAR
  e ISO, línea verde) y pie centrado con razón social, casa
  central, contacto y el logo GRUPOSTAR.
- Cabecera: "PRESUPUESTO" y el título del trabajo a la izquierda;
  N° y fecha de emisión en un recuadro a la derecha.
- Dos tarjetas del mismo alto: datos del emisor (editables) y del
  cliente (cliente, sucursal, sitio...).
- "Detalle del presupuesto": descripción y tabla de ítems.
- Totales a la derecha, el final resaltado en verde.
- Observaciones y "Aclaraciones comerciales" (un renglón por
  aclaración: título a la izquierda, texto a la derecha).
- Segoe UI en grafito azulado, con un mínimo de 10 pt.

Lo opcional se elige antes de generar (ver presupuesto_opciones.py).
"""

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ======================================================
# MODELO INSTITUCIONAL
# ======================================================

# Diseño "Ejecutivo": grafito azulado; el verde queda en el membrete.
ACENTO = colors.HexColor("#2f3e4c")          # títulos, cabecera de tabla, total
ACENTO_OSCURO = colors.HexColor("#1c2833")
ACENTO_LINEA = colors.HexColor("#aab6c2")    # línea bajo los títulos de sección
TINTA = colors.HexColor("#222b33")           # texto
FONDO_SUAVE = colors.HexColor("#f3f5f7")     # tarjetas y filas alternas
LINEA_SUAVE = colors.HexColor("#d8dee4")
GRIS_TEXTO = colors.HexColor("#5f6b76")

MARGEN_SUPERIOR = 25 * mm
MARGEN_INFERIOR = 32 * mm    # deja lugar al pie de 3 líneas + logo
MARGEN_IZQUIERDO = 22.5 * mm
MARGEN_DERECHO = 18.4 * mm
DISTANCIA_PIE = 8 * mm
# reportlab deja 6 pt de relleno dentro del marco: se descuenta
# para que el texto quede justo en los márgenes del modelo.
RELLENO_MARCO = 6

IMAGENES = Path(__file__).parent / "static" / "common" / "img"
MEMBRETE = IMAGENES / "membrete_presupuesto.png"
LOGO_PIE = IMAGENES / "grupostar.png"


# ======================================================
# FUENTE (Segoe UI)
# ======================================================
# Segoe UI es de Microsoft y no se incluye en el repositorio: se
# toma del sistema (Windows la trae) o de la carpeta
# PRESUPUESTO_FUENTES_DIR. Si no está, se prueban Calibri, Carlito
# (libre) y, en último caso, Helvetica.

TAMANIO_MINIMO = 10

_CARPETAS_FUENTES = (
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/msttcorefonts"),
    Path("/usr/share/fonts/truetype/crosextra"),
    Path("/usr/share/fonts/truetype"),
    Path("/usr/share/fonts"),
    Path("/Library/Fonts"),
)

_FAMILIAS = (
    # La "negrita" de Segoe UI es la Semibold: más elegante.
    ("SegoeUI", ("segoeui.ttf", "seguisb.ttf", "segoeuii.ttf", "seguisbi.ttf")),
    ("Calibri", ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf")),
    ("Carlito", ("Carlito-Regular.ttf", "Carlito-Bold.ttf", "Carlito-Italic.ttf", "Carlito-BoldItalic.ttf")),
)

_fuentes = {}


def _buscar_archivo(nombre, carpetas):
    for carpeta in carpetas:
        if not carpeta.is_dir():
            continue
        directo = carpeta / nombre
        if directo.is_file():
            return directo
        for encontrado in carpeta.rglob(nombre):
            return encontrado
        for encontrado in carpeta.rglob(nombre.lower()):
            return encontrado
    return None


def fuentes(preferida=None):
    """
    (normal, negrita) registradas en reportlab. Segoe UI si está
    disponible; si no, Calibri, Carlito o Helvetica.

    Con ``preferida`` (por ejemplo "Calibri") se prueba primero esa
    familia; para Calibri, Carlito es su reemplazo libre, con las
    mismas medidas.
    """

    if preferida in _fuentes:
        return _fuentes[preferida]

    carpetas = list(_CARPETAS_FUENTES)
    propia = getattr(settings, "PRESUPUESTO_FUENTES_DIR", "")
    if propia:
        carpetas.insert(0, Path(propia))

    familias = list(_FAMILIAS)
    if preferida:
        primero = {"Calibri": ("Calibri", "Carlito")}.get(preferida, (preferida,))
        por_nombre = dict(familias)
        familias = [
            *((n, por_nombre[n]) for n in primero if n in por_nombre),
            *(f for f in familias if f[0] not in primero),
        ]

    for familia, archivos in familias:
        rutas = [_buscar_archivo(a, carpetas) for a in archivos]
        if not all(rutas[:2]):
            continue

        normal, negrita = familia, f"{familia}-Bold"
        cursiva = f"{familia}-Italic" if rutas[2] else normal
        ambas = f"{familia}-BoldItalic" if rutas[3] else negrita

        for nombre, ruta in zip((normal, negrita, cursiva, ambas), rutas):
            if ruta and nombre not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(nombre, str(ruta)))

        # Para que <b> y <i> dentro de los párrafos usen la familia.
        addMapping(familia, 0, 0, normal)
        addMapping(familia, 1, 0, negrita)
        addMapping(familia, 0, 1, cursiva)
        addMapping(familia, 1, 1, ambas)

        _fuentes[preferida] = (normal, negrita)
        return _fuentes[preferida]

    _fuentes[preferida] = ("Helvetica", "Helvetica-Bold")
    return _fuentes[preferida]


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
    """
    Fecha como en el modelo: "27/07/2026".
    """

    if not valor:
        return ""

    if hasattr(valor, "hour") and timezone.is_aware(valor):
        valor = timezone.localtime(valor)

    return valor.strftime("%d/%m/%Y")


# ======================================================
# DATOS DEL DOCUMENTO
# ======================================================

@dataclass
class Columna:
    titulo: str
    ancho: float           # proporción del ancho útil
    numerica: bool = False
    es_precio: bool = False  # se oculta si no se muestran precios


@dataclass
class DocumentoPresupuesto:
    """
    Todo lo que se imprime en un presupuesto.

    ``filas`` son listas de textos ya formateados, en el orden de
    ``columnas``. ``totales`` es una lista de (etiqueta, importe);
    los últimos ``totales_destacados`` se resaltan.
    ``aclaraciones`` es una lista de (título, texto); en el texto
    **así** sale en negrita.
    """

    codigo: str
    fecha: object
    columnas: list[Columna]
    filas: list[list[str]]
    totales: list[tuple[str, str]]
    titulo: str = ""
    # Bloque debajo de "PRESUPUESTO"; None = datos de settings.EMPRESA.
    empresa: str | None = None
    datos_fiscales: str | None = None
    sitio: str = ""
    descripcion: str = ""
    observaciones: str = ""
    aclaraciones: list[tuple[str, str]] = field(default_factory=list)
    totales_destacados: int = 1
    notas_totales: list[str] = field(default_factory=list)
    # (prefijo, moneda, importe) de cada total que se escribe en letras.
    importes_en_letras: list[tuple[str, str, object]] = field(default_factory=list)
    mostrar_importe_en_letras: bool = True
    # Leyenda "+ IVA" en los totales destacados (el IVA no se calcula).
    mas_iva: bool = False
    mostrar_items: bool = True
    mostrar_precios: bool = True
    mostrar_totales: bool = True
    # Firma de quien emite (Mi perfil): {"texto": str, "imagen": ruta o None}
    firma: dict | None = None
    nombre_archivo: str = "presupuesto.pdf"


# ======================================================
# ESTILOS
# ======================================================

# Tema: tamaño y colores del texto. El presupuesto usa el de
# siempre; el remito, texto negro de 9 pt (TEMA_REMITO).
TEMA_PRESUPUESTO = {
    "familia": None,                 # None = Segoe UI (ver fuentes())
    "tamanio": None,                 # None = tamaños propios de cada estilo
    "tinta": TINTA,
    "gris": GRIS_TEXTO,
    "acento": ACENTO,
    "fondo_cabecera": ACENTO,        # cabecera de tabla y totales destacados
    "texto_cabecera": colors.white,
}
TEMA_REMITO = {
    "familia": "Calibri",
    "tamanio": 9,
    "tinta": colors.black,
    "gris": colors.black,
    "acento": colors.black,
    "fondo_cabecera": colors.HexColor("#e3e7eb"),
    "texto_cabecera": colors.black,
}


def _estilos(tema=None):
    tema = tema or TEMA_PRESUPUESTO
    normal, negrita = fuentes(tema["familia"])
    fijo = tema["tamanio"]

    def tam(tamanio, interlineado):
        """(fontSize, leading) propios, o el tamaño fijo del tema."""
        if fijo:
            return dict(fontSize=fijo, leading=round(fijo * 1.35, 1))
        return dict(fontSize=tamanio, leading=interlineado)

    tinta, gris, acento = tema["tinta"], tema["gris"], tema["acento"]
    texto_cabecera = tema["texto_cabecera"]

    base = ParagraphStyle("base", fontName=normal, textColor=tinta, **tam(10, 13.5))
    fila = tam(TAMANIO_MINIMO, 13)

    return {
        "tema": tema,
        "normal": base,
        "documento": ParagraphStyle(
            "documento", parent=base, fontName=negrita, textColor=acento, **tam(22, 25),
        ),
        "trabajo": ParagraphStyle(
            "trabajo", parent=base, fontName=negrita, spaceBefore=2, **tam(12, 15),
        ),
        "meta_etiqueta": ParagraphStyle(
            "meta_etiqueta", parent=base, textColor=gris, **fila,
        ),
        "meta_valor": ParagraphStyle(
            "meta_valor", parent=base, fontName=negrita, alignment=TA_RIGHT, **tam(11, 14),
        ),
        "rotulo": ParagraphStyle(
            "rotulo", parent=base, fontName=negrita, textColor=acento,
            spaceAfter=2, **fila,
        ),
        "parte_nombre": ParagraphStyle(
            "parte_nombre", parent=base, fontName=negrita, **tam(11, 14),
        ),
        "parte": ParagraphStyle("parte", parent=base, **tam(10, 13.5)),
        "chico": ParagraphStyle("chico", parent=base, textColor=gris, **fila),
        "celda": ParagraphStyle("celda", parent=base, **fila),
        "celda_num": ParagraphStyle("celda_num", parent=base, alignment=TA_RIGHT, **fila),
        "cabecera": ParagraphStyle(
            "cabecera", parent=base, fontName=negrita, textColor=texto_cabecera, **fila,
        ),
        "cabecera_num": ParagraphStyle(
            "cabecera_num", parent=base, fontName=negrita, textColor=texto_cabecera,
            alignment=TA_RIGHT, **fila,
        ),
        "seccion": ParagraphStyle(
            "seccion", parent=base, fontName=negrita, textColor=acento, **tam(10.5, 13.5),
        ),
        # Totales: comunes y destacados.
        "total": ParagraphStyle(
            "total", parent=base, alignment=TA_RIGHT, textColor=gris, **tam(10.5, 13.5),
        ),
        "total_valor": ParagraphStyle(
            "total_valor", parent=base, alignment=TA_RIGHT, **tam(10.5, 13.5),
        ),
        "total_fuerte": ParagraphStyle(
            "total_fuerte", parent=base, alignment=TA_RIGHT, fontName=negrita,
            textColor=texto_cabecera, **tam(12, 15),
        ),
    }


def _texto(valor, negritas=False):
    """
    Texto escapado para Paragraph (los datos vienen del usuario).
    Con ``negritas``, **así** se convierte en negrita.
    """

    texto = escape(str(valor or ""))

    if negritas:
        texto = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", texto)

    return texto.replace("\n", "<br/>")


def _p(valor, estilo, negritas=False):
    return Paragraph(_texto(valor, negritas), estilo)


def _lineas(texto):
    return [l.strip() for l in (texto or "").splitlines() if l.strip()]


def _empresa():
    return getattr(settings, "EMPRESA", {}) or {}


# ======================================================
# BLOQUES DEL CUERPO
# ======================================================

def _encabezado_seccion(texto, ancho, est):
    """Título de sección: mayúsculas verdes con una línea fina debajo."""

    return [
        Paragraph(escape(texto.upper()), est["seccion"]),
        HRFlowable(
            width=ancho, thickness=0.8, color=ACENTO_LINEA, spaceBefore=2.5, spaceAfter=3 * mm,
        ),
    ]


def _cabecera(doc, est, ancho):
    """
    "PRESUPUESTO" y el título del trabajo a la izquierda; número y
    fecha en un recuadro a la derecha.
    """

    izquierda = [_p("PRESUPUESTO", est["documento"])]
    if doc.titulo:
        izquierda.append(_p(doc.titulo, est["trabajo"]))

    ancho_meta = ancho * 0.38
    meta = Table(
        [
            [_p("Presupuesto N°", est["meta_etiqueta"]), _p(doc.codigo, est["meta_valor"])],
            [_p("Fecha", est["meta_etiqueta"]),
             _p(formatear_fecha(doc.fecha), est["meta_valor"])],
        ],
        colWidths=[ancho_meta * 0.52, ancho_meta * 0.48],
    )
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), FONDO_SUAVE),
        ("LINEABOVE", (0, 0), (-1, 0), 2, ACENTO),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, LINEA_SUAVE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.8 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
    ]))

    tabla = Table([[izquierda, meta]], colWidths=[ancho - ancho_meta, ancho_meta])
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    return [Spacer(1, 1 * mm), tabla, Spacer(1, 6 * mm)]


def _partes(doc, est, ancho):
    """
    Dos tarjetas del mismo alto: datos del emisor (editables) y del
    cliente (cliente, sucursal, sitio...).
    """

    if doc.empresa is None or doc.datos_fiscales is None:
        from apps.common.presupuesto_opciones import empresa_por_defecto

        empresa, fiscales = empresa_por_defecto()
    else:
        empresa, fiscales = doc.empresa, doc.datos_fiscales

    lineas_empresa = _lineas(empresa)
    emisor = [_p("DATOS DEL EMISOR", est["rotulo"])]
    if lineas_empresa:
        emisor.append(_p(lineas_empresa[0], est["parte_nombre"], negritas=True))
        emisor += [_p(l, est["parte"], negritas=True) for l in lineas_empresa[1:]]
    # Mismo formato que los renglones de la empresa.
    emisor += [_p(l, est["parte"], negritas=True) for l in _lineas(fiscales)]

    cliente = [_p("DATOS DEL CLIENTE", est["rotulo"])]
    cliente += [_p(l, est["parte"], negritas=True) for l in _lineas(doc.sitio)]

    separacion = 5 * mm
    columna = (ancho - separacion) / 2

    tabla = Table([[emisor, "", cliente]], colWidths=[columna, separacion, columna])
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, 0), FONDO_SUAVE),
        ("BACKGROUND", (2, 0), (2, 0), FONDO_SUAVE),
        ("LINEABOVE", (0, 0), (0, 0), 2, ACENTO),
        ("LINEABOVE", (2, 0), (2, 0), 2, ACENTO),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4 * mm),
        ("LEFTPADDING", (1, 0), (1, 0), 0),
        ("RIGHTPADDING", (1, 0), (1, 0), 0),
    ]))

    return [tabla, Spacer(1, 6.5 * mm)]


def _columnas_visibles(doc):
    return [
        i for i, c in enumerate(doc.columnas)
        if doc.mostrar_precios or not c.es_precio
    ]


def _tabla_items(doc, est, ancho):
    indices = _columnas_visibles(doc)
    columnas = [doc.columnas[i] for i in indices]

    total_prop = sum(c.ancho for c in columnas)
    anchos = [ancho * c.ancho / total_prop for c in columnas]

    cabecera = [
        _p(c.titulo, est["cabecera_num" if c.numerica else "cabecera"])
        for c in columnas
    ]

    filas = [
        [
            _p(fila[i], est["celda_num" if doc.columnas[i].numerica else "celda"])
            for i in indices
        ]
        for fila in doc.filas
    ]

    # Descripción y nota de cada ítem, debajo del concepto (sólo remitos).
    extras = [[] for _ in filas]
    if getattr(doc, "mostrar_detalles", False):
        for extra, detalle in zip(extras, doc.detalles):
            extra += _lineas(detalle)
    if getattr(doc, "mostrar_notas_items", False):
        for extra, nota in zip(extras, doc.notas_items):
            if _lineas(nota):
                extra += _lineas(f"Nota: {nota.strip()}")

    con_detalle = any(extras)
    if con_detalle:
        columna = next(n for n, c in enumerate(columnas) if c.titulo == "Concepto")
        for fila, extra in zip(filas, extras):
            if extra:
                fila[columna] = [fila[columna], *(_p(l, est["chico"]) for l in extra)]

    if not filas:
        filas = [[_p("Sin ítems.", est["chico"])] + [""] * (len(columnas) - 1)]

    tabla = Table([cabecera, *filas], colWidths=anchos, repeatRows=1)

    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), est["tema"]["fondo_cabecera"]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, LINEA_SUAVE),
        ("LINEBELOW", (0, -1), (-1, -1), 1, est["tema"]["acento"]),
    ]
    if con_detalle:
        estilo.append(("VALIGN", (0, 1), (-1, -1), "TOP"))
    for i in range(2, len(filas) + 1, 2):
        estilo.append(("BACKGROUND", (0, i), (-1, i), FONDO_SUAVE))

    tabla.setStyle(TableStyle(estilo))

    return [tabla, Spacer(1, 4 * mm)]


def _detalle(doc, est, ancho):
    if not (doc.descripcion or doc.mostrar_items):
        return []

    bloque = _encabezado_seccion("Detalle del presupuesto", ancho, est)

    if doc.descripcion:
        bloque += [_p(doc.descripcion, est["normal"], negritas=True), Spacer(1, 4 * mm)]

    if not doc.mostrar_items:
        return [KeepTogether(bloque), Spacer(1, 3 * mm)]

    tabla, espacio = _tabla_items(doc, est, ancho)
    # El título de la sección no queda solo al pie de una página.
    return [KeepTogether([*bloque, tabla]), espacio]


def _totales(doc, est, ancho):
    destacados = max(1, doc.totales_destacados)
    corte = len(doc.totales) - destacados
    tema = est["tema"]

    filas = []
    for i, (etiqueta, importe) in enumerate(doc.totales):
        fuerte = i >= corte
        if fuerte and doc.mas_iva:
            etiqueta = f"{etiqueta} + IVA"
        estilo = est["total_fuerte"] if fuerte else est["total"]
        valor = est["total_fuerte"] if fuerte else est["total_valor"]
        filas.append([_p(etiqueta, estilo), _p(importe, valor)])

    tabla = Table(filas, colWidths=[ancho * 0.42, ancho * 0.19], hAlign="RIGHT")

    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5 * mm),
        ("BACKGROUND", (0, corte), (-1, -1), tema["fondo_cabecera"]),
    ]
    if corte > 0:
        estilo.append(("LINEBELOW", (0, 0), (-1, corte - 1), 0.4, LINEA_SUAVE))
    if destacados > 1:
        estilo.append(("LINEBELOW", (0, corte), (-1, -2), 0.6, colors.white))
    if tema is not TEMA_PRESUPUESTO:
        estilo.append(("LINEABOVE", (0, corte), (-1, corte), 0.8, tema["acento"]))

    tabla.setStyle(TableStyle(estilo))

    bloque = [tabla]

    if doc.mostrar_importe_en_letras and doc.importes_en_letras:
        from apps.common.letras import importe_en_letras

        letras = ParagraphStyle("letras", parent=est["normal"], alignment=TA_RIGHT)
        bloque.append(Spacer(1, 2 * mm))
        for prefijo, moneda, importe in doc.importes_en_letras:
            texto = importe_en_letras(importe, moneda)
            if prefijo:
                texto = f"{prefijo}: {texto[0].lower()}{texto[1:]}"
            if doc.mas_iva:
                texto += " más IVA"
            bloque.append(Paragraph(_texto(f"{texto}."), letras))

    nota = ParagraphStyle("nota", parent=est["chico"], alignment=TA_RIGHT)
    for texto in doc.notas_totales:
        bloque += [Spacer(1, 1.5 * mm), Paragraph(f"<i>{_texto(texto)}</i>", nota)]

    return [KeepTogether(bloque), Spacer(1, 6.5 * mm)]


def _observaciones(doc, est, ancho):
    if not doc.observaciones:
        return []

    return [
        KeepTogether([
            *_encabezado_seccion("Observaciones", ancho, est),
            _p(doc.observaciones, est["normal"], negritas=True),
        ]),
        Spacer(1, 8 * mm),
    ]


def _aclaraciones(doc, est, ancho):
    """
    Cada aclaración en un renglón: el título a la izquierda, sobre
    fondo suave con una barra verde, y el texto a la derecha.
    """

    if not doc.aclaraciones:
        return []

    titulo_estilo = ParagraphStyle(
        "aclaracion_titulo", parent=est["normal"], fontName=fuentes()[1],
        fontSize=10, leading=13.5, textColor=ACENTO_OSCURO,
    )
    texto_estilo = ParagraphStyle(
        "aclaracion_texto", parent=est["normal"], fontSize=10, leading=13.5,
    )

    filas = []
    for titulo, texto in doc.aclaraciones:
        titulo = (titulo or "").strip().rstrip(":")
        texto = (texto or "").strip()
        filas.append([
            _p(titulo, titulo_estilo) if titulo else "",
            _p(texto, texto_estilo, negritas=True) if texto else "",
        ])

    anchos = [ancho * 0.27, ancho * 0.73]

    def tabla(grupo, ultima):
        t = Table(grupo, colWidths=anchos)
        estilo = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5 * mm),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.7 * mm),
            ("LEFTPADDING", (0, 0), (0, -1), 3.5 * mm),
            ("LEFTPADDING", (1, 0), (1, -1), 3.5 * mm),
            ("RIGHTPADDING", (1, 0), (1, -1), 0),
            ("LINEBEFORE", (0, 0), (0, -1), 2, ACENTO),
            ("BACKGROUND", (0, 0), (0, -1), FONDO_SUAVE),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINEA_SUAVE),
        ]
        if ultima:
            estilo.append(("LINEBELOW", (0, -1), (-1, -1), 0, colors.white))
        t.setStyle(TableStyle(estilo))
        return t

    resto = filas[1:]
    bloque = [
        # El encabezado nunca queda solo al pie de una página.
        KeepTogether([
            *_encabezado_seccion("Aclaraciones comerciales", ancho, est),
            tabla(filas[:1], ultima=not resto),
        ]),
    ]
    if resto:
        bloque.append(tabla(resto, ultima=True))

    return [*bloque, Spacer(1, 6 * mm)]


# ======================================================
# MEMBRETE Y PIE (en cada página)
# ======================================================

def _pie_de_pagina(total_paginas, tema=None):
    tema = tema or TEMA_PRESUPUESTO
    tamanio = tema["tamanio"] or 10
    empresa = _empresa()

    lineas = [
        (empresa.get("razon_social") or "").upper(),
        empresa.get("direccion") or "",
        " – ".join(v for v in (empresa.get("telefono"), empresa.get("web")) if v),
    ]
    lineas = [l for l in lineas if l]

    con_membrete = tema.get("membrete", True)
    if not con_membrete:
        lineas = []

    membrete = MEMBRETE if con_membrete and MEMBRETE.is_file() else None
    logo = LOGO_PIE if con_membrete and LOGO_PIE.is_file() else None

    def dibujar(canvas, plantilla):
        canvas.saveState()

        if membrete:
            canvas.drawImage(
                str(membrete), 0, 0, width=A4[0], height=A4[1],
                preserveAspectRatio=False, mask="auto",
            )

        alto_logo = 3.6 * mm if logo else 0
        if logo:
            ancho_logo = alto_logo * 6.4   # proporción del logo GRUPOSTAR
            canvas.drawImage(
                str(logo), (A4[0] - ancho_logo) / 2, DISTANCIA_PIE,
                width=ancho_logo, height=alto_logo, mask="auto",
            )

        canvas.setFont(fuentes(tema["familia"])[0], tamanio)
        canvas.setFillColor(colors.black)
        alto_linea = tamanio * 1.2
        y = DISTANCIA_PIE + alto_logo + 2 * mm + alto_linea * (len(lineas) - 1)
        for linea in lineas:
            canvas.drawCentredString(A4[0] / 2, y, linea)
            y -= alto_linea

        if isinstance(total_paginas, int) and total_paginas > 1:
            canvas.setFont(fuentes(tema["familia"])[0], tamanio)
            canvas.setFillColor(tema["gris"])
            canvas.drawRightString(
                A4[0] - MARGEN_DERECHO, DISTANCIA_PIE,
                f"Página {plantilla.page} de {total_paginas}",
            )

        canvas.restoreState()

    return dibujar


FIRMA_ANCHO_MAXIMO = 55 * mm
FIRMA_ALTO_MAXIMO = 22 * mm


def _imagen_firma(ruta):
    """La imagen de la firma achicada a su caja, o None si no se puede leer."""

    # Sólo archivos locales: reportlab también abriría una URL.
    if not ruta or not Path(ruta).is_file():
        return None

    try:
        ancho, alto = ImageReader(str(ruta)).getSize()
    except Exception:  # archivo dañado: la firma sale sin imagen
        return None

    escala = min(FIRMA_ANCHO_MAXIMO / ancho, FIRMA_ALTO_MAXIMO / alto, 1)
    imagen = Image(str(ruta), width=ancho * escala, height=alto * escala)
    imagen.hAlign = "CENTER"

    return imagen


def _firma(doc, est, ancho):
    """
    Firma de quien emite, a la derecha al final del documento:
    imagen (si hay), línea y los datos, el primero en negrita.
    """

    if not doc.firma or not (doc.firma.get("texto") or doc.firma.get("imagen")):
        return []

    ancho_firma = ancho * 0.4
    centrado = ParagraphStyle("firma", parent=est["parte"], alignment=1)
    centrado_nombre = ParagraphStyle("firma_nombre", parent=est["parte_nombre"], alignment=1)

    bloque = []
    if doc.firma.get("imagen"):
        imagen = _imagen_firma(doc.firma["imagen"])
        if imagen is not None:
            bloque.append(imagen)

    bloque.append(HRFlowable(width="100%", thickness=0.8, color=ACENTO_LINEA,
                             spaceBefore=2, spaceAfter=4))

    lineas = _lineas(doc.firma.get("texto", ""))
    for indice, linea in enumerate(lineas):
        bloque.append(_p(linea, centrado_nombre if indice == 0 else centrado))

    tabla = Table([[bloque]], colWidths=[ancho_firma], hAlign="RIGHT")
    tabla.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))

    return [Spacer(1, 10 * mm), KeepTogether([tabla])]


# ======================================================
# GENERACIÓN
# ======================================================

def _contenido(doc, ancho):
    est = _estilos()

    contenido = [
        *_cabecera(doc, est, ancho),
        *_partes(doc, est, ancho),
        *_detalle(doc, est, ancho),
    ]

    if doc.mostrar_totales and doc.totales:
        contenido += _totales(doc, est, ancho)

    contenido += _observaciones(doc, est, ancho)
    contenido += _aclaraciones(doc, est, ancho)
    contenido += _firma(doc, est, ancho)

    return contenido


def _construir_pdf(titulo, contenido, tema=None):
    """
    PDF A4 con el membrete y el pie institucionales. ``contenido``
    recibe el ancho útil y devuelve la lista de flowables.
    """

    empresa = _empresa()

    def construir(total_paginas):
        salida = BytesIO()
        plantilla = SimpleDocTemplate(
            salida,
            pagesize=A4,
            leftMargin=MARGEN_IZQUIERDO - RELLENO_MARCO,
            rightMargin=MARGEN_DERECHO - RELLENO_MARCO,
            topMargin=MARGEN_SUPERIOR - RELLENO_MARCO,
            bottomMargin=MARGEN_INFERIOR - RELLENO_MARCO,
            title=titulo,
            author=empresa.get("razon_social") or "",
        )
        ancho = A4[0] - MARGEN_IZQUIERDO - MARGEN_DERECHO
        pie = _pie_de_pagina(total_paginas, tema)
        plantilla.build(contenido(ancho), onFirstPage=pie, onLaterPages=pie)

        return salida.getvalue(), plantilla.page

    # Dos pasadas: la primera cuenta las páginas para el pie.
    _, total = construir(None)
    resultado, _ = construir(total)

    return resultado


def generar_presupuesto_pdf(doc: DocumentoPresupuesto) -> bytes:
    """
    Devuelve el PDF del presupuesto como bytes.
    """

    return _construir_pdf(
        f"Presupuesto {doc.codigo}", lambda ancho: _contenido(doc, ancho),
    )


def aplicar_opciones(doc: DocumentoPresupuesto, opciones: dict) -> DocumentoPresupuesto:
    """
    Vuelca en el documento lo elegido en "Preparar presupuesto".
    """

    from apps.common.presupuesto_opciones import fecha_de

    doc.fecha = fecha_de(opciones)
    doc.empresa = opciones.get("empresa")
    doc.datos_fiscales = opciones.get("datos_fiscales")
    doc.titulo = opciones.get("titulo", "")
    doc.sitio = opciones.get("sitio", "")
    doc.descripcion = opciones.get("descripcion", "")
    doc.observaciones = (
        opciones.get("observaciones", "") if opciones.get("mostrar_observaciones", True) else ""
    )
    doc.mostrar_items = opciones.get("mostrar_items", True)
    doc.mostrar_precios = opciones.get("mostrar_precios", True)
    doc.mostrar_totales = opciones.get("mostrar_totales", True)
    doc.mas_iva = opciones.get("mas_iva", True)
    doc.mostrar_importe_en_letras = opciones.get("mostrar_importe_en_letras", True)
    # "_firma" no se guarda: la agrega quien genera el PDF (ver Mi perfil).
    doc.firma = opciones.get("_firma") if opciones.get("mostrar_firma", True) else None
    doc.aclaraciones = (
        [
            (a.get("titulo", ""), a.get("texto", ""))
            for a in opciones.get("aclaraciones", [])
            if a.get("incluir")
        ]
        if opciones.get("mostrar_aclaraciones", True)
        else []
    )

    return doc


# ======================================================
# REMITO (presupuesto Telecom)
# ======================================================
# Mismo membrete y pie, pero con carácter de remito:
#
# - Arriba, la empresa a la izquierda; "Remito", el número, la
#   fecha y los datos fiscales a la derecha.
# - Debajo, "Origen" (de dónde sale el trabajo) y "Destino" (el
#   cliente), separados por líneas finas.
# - El cuerpo son bloques independientes (mano de obra y
#   materiales), cada uno con su tabla y sus totales.
# - Sin aclaraciones comerciales.

@dataclass
class BloqueRemito:
    """Un bloque del cuerpo: título, tabla de ítems y sus totales."""

    titulo: str
    columnas: list[Columna]
    filas: list[list[str]]
    totales: list[tuple[str, str]] = field(default_factory=list)
    totales_destacados: int = 1
    # (prefijo, moneda, importe), como en DocumentoPresupuesto.
    importes_en_letras: list[tuple[str, str, object]] = field(default_factory=list)
    notas_totales: list[str] = field(default_factory=list)
    # "mano_obra" o "materiales": qué opciones muestran detalles y notas.
    clave: str = ""
    # Descripción de cada fila, en el mismo orden.
    detalles: list[str] = field(default_factory=list)
    mostrar_detalles: bool = False
    # Nota interna de cada fila, en el mismo orden.
    notas_items: list[str] = field(default_factory=list)
    mostrar_notas_items: bool = False
    # Los copia el remito al generar (ver _bloque_remito).
    mostrar_precios: bool = True
    mas_iva: bool = False
    mostrar_importe_en_letras: bool = True


@dataclass
class DocumentoRemito:
    """Todo lo que se imprime en un remito."""

    numero: str
    fecha: object
    bloques: list[BloqueRemito]
    origen: str = ""
    destino: str = ""
    # None = datos de settings.EMPRESA.
    empresa: str | None = None
    datos_fiscales: str | None = None
    notas: list[str] = field(default_factory=list)
    observaciones: str = ""
    mas_iva: bool = False
    mostrar_items: bool = True
    mostrar_precios: bool = True
    mostrar_totales: bool = True
    mostrar_importe_en_letras: bool = True
    firma: dict | None = None
    nombre_archivo: str = "remito.pdf"
    mostrar_membrete: bool = True
    mostrar_empresa: bool = True
    mostrar_datos_fiscales: bool = True
    mostrar_origen_destino: bool = True
    # En qué moneda se cotiza cada bloque; va antes de las notas.
    nota_monedas: str = ""
    mostrar_nota_monedas: bool = True
    mostrar_notas: bool = True
    # Aviso debajo del número ("ANULADO", sólo apps/remito).
    leyenda: str = ""
    # Renglones para que firme quien recibe.
    recibi_conforme: bool = False


def _estilos_remito(est):
    fuerte = ParagraphStyle("remito_fuerte", parent=est["parte"], fontName=fuentes(est["tema"]["familia"])[1])

    return {"fuerte": fuerte, "documento": fuerte, "numero": fuerte, "rotulo": fuerte}


def _cabecera_remito(doc, est, ancho):
    """
    Empresa | Remito, N°, fecha y datos fiscales;
    Origen | Destino. Cada renglón cerrado por una línea fina.
    """

    er = _estilos_remito(est)

    if doc.empresa is None or doc.datos_fiscales is None:
        from apps.common.presupuesto_opciones import empresa_por_defecto

        empresa, fiscales = empresa_por_defecto()
    else:
        empresa, fiscales = doc.empresa, doc.datos_fiscales

    if not doc.mostrar_empresa:
        empresa = ""
    if not doc.mostrar_datos_fiscales:
        fiscales = ""

    emisor = [_p(l, er["fuerte"], negritas=True) for l in _lineas(empresa)] or ""

    datos = [
        _p("Remito", er["documento"]),
        _p(f"N° {doc.numero}", er["numero"]),
        *([_p(doc.leyenda, er["fuerte"])] if doc.leyenda else []),
        _p(f"Fecha: {formatear_fecha(doc.fecha)}", est["parte"]),
        *(_p(l, est["parte"], negritas=True) for l in _lineas(fiscales)),
    ]

    origen = [_p("Origen", er["rotulo"])]
    origen += [_p(l, est["parte"], negritas=True) for l in _lineas(doc.origen)]

    destino = [_p("Destino", er["rotulo"])]
    destino += [_p(l, est["parte"], negritas=True) for l in _lineas(doc.destino)]

    derecha = ancho * 0.36
    filas = [[emisor, datos]]
    if doc.mostrar_origen_destino:
        filas.append([origen, destino])

    tabla = Table(
        filas,
        colWidths=[ancho - derecha, derecha],
    )
    tabla.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, -1), 4 * mm),
        ("RIGHTPADDING", (1, 0), (1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, 0), 1 * mm),
        *([("TOPPADDING", (0, 1), (-1, 1), 3 * mm)] if doc.mostrar_origen_destino else []),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3 * mm),
        ("LINEBELOW", (0, 0), (-1, -1), 0.8, est["tema"]["acento"]),
    ]))

    return [Spacer(1, 1 * mm), tabla, Spacer(1, 7 * mm)]


def _bloque_remito(doc, bloque, est, ancho):
    from dataclasses import replace

    bloque = replace(
        bloque,
        mostrar_precios=doc.mostrar_precios,
        mas_iva=doc.mas_iva,
        mostrar_importe_en_letras=doc.mostrar_importe_en_letras,
    )

    titulo = _encabezado_seccion(bloque.titulo, ancho, est)
    contenido = []

    if doc.mostrar_items:
        tabla, espacio = _tabla_items(bloque, est, ancho)
        # El título no queda solo al pie de una página.
        contenido += [KeepTogether([*titulo, tabla]), espacio]
        titulo = []

    if doc.mostrar_totales and bloque.totales:
        totales = _totales(bloque, est, ancho)
        if titulo:
            totales[0] = KeepTogether([*titulo, totales[0]])
        contenido += totales
    elif titulo:
        return []

    return contenido


def _notas_remito(doc, est):
    notas = [doc.nota_monedas] if doc.nota_monedas and doc.mostrar_nota_monedas else []
    if doc.mostrar_notas:
        notas += doc.notas

    if not notas:
        return []

    return [
        KeepTogether([
            Paragraph(f"<i>{_texto(nota)}</i>", est["chico"])
            for nota in notas
        ]),
        Spacer(1, 6 * mm),
    ]


def _recibi_conforme(doc, est, ancho):
    """Renglones en blanco para quien recibe la entrega."""

    if not doc.recibi_conforme:
        return []

    fuerte = _estilos_remito(est)["fuerte"]
    celdas = ["Firma", "Aclaración", "DNI", "Fecha"]
    separacion = 5 * mm
    ancho_celda = (ancho - separacion * (len(celdas) - 1)) / len(celdas)

    fila, anchos, estilo = [], [], [
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1 * mm),
    ]
    for i, texto in enumerate(celdas):
        if i:
            fila.append("")
            anchos.append(separacion)
        estilo.append(("LINEABOVE", (len(fila), 0), (len(fila), 0), 0.6, est["tema"]["acento"]))
        fila.append(_p(texto, est["chico"]))
        anchos.append(ancho_celda)

    tabla = Table([fila], colWidths=anchos)
    tabla.setStyle(TableStyle(estilo))

    return [KeepTogether([
        Spacer(1, 8 * mm), _p("Recibí conforme", fuerte), Spacer(1, 13 * mm), tabla,
    ])]


def _contenido_remito(doc, ancho):
    est = _estilos(TEMA_REMITO)

    contenido = _cabecera_remito(doc, est, ancho)

    for bloque in doc.bloques:
        if bloque.filas:
            contenido += _bloque_remito(doc, bloque, est, ancho)

    contenido += _notas_remito(doc, est)
    contenido += _observaciones(doc, est, ancho)
    contenido += _firma(doc, est, ancho)
    contenido += _recibi_conforme(doc, est, ancho)

    return contenido


def generar_remito_pdf(doc: DocumentoRemito) -> bytes:
    """
    Devuelve el PDF del remito como bytes.
    """

    return _construir_pdf(
        f"Remito {doc.numero}",
        lambda ancho: _contenido_remito(doc, ancho),
        {**TEMA_REMITO, "membrete": doc.mostrar_membrete},
    )


def aplicar_opciones_remito(doc: DocumentoRemito, opciones: dict) -> DocumentoRemito:
    """
    Vuelca en el remito lo elegido en "Preparar remito". Las
    aclaraciones comerciales no se usan.
    """

    from apps.common.presupuesto_opciones import fecha_de

    doc.fecha = fecha_de(opciones)
    doc.empresa = opciones.get("empresa")
    doc.datos_fiscales = opciones.get("datos_fiscales")
    doc.origen = opciones.get("origen", "")
    doc.destino = opciones.get("destino", "")
    doc.observaciones = (
        opciones.get("observaciones", "") if opciones.get("mostrar_observaciones", True) else ""
    )
    doc.mostrar_items = opciones.get("mostrar_items", True)
    for bloque in doc.bloques:
        bloque.mostrar_detalles = opciones.get(f"mostrar_detalle_{bloque.clave}", False)
        bloque.mostrar_notas_items = opciones.get(f"mostrar_nota_{bloque.clave}", False)
        if not bloque.mostrar_notas_items:
            # Es interna: sin pedirla, ni siquiera queda en el documento.
            bloque.notas_items = []
    doc.mostrar_precios = opciones.get("mostrar_precios", True)
    doc.mostrar_totales = opciones.get("mostrar_totales", True)
    doc.mas_iva = opciones.get("mas_iva", True)
    doc.mostrar_importe_en_letras = opciones.get("mostrar_importe_en_letras", True)
    doc.mostrar_membrete = opciones.get("mostrar_membrete", True)
    doc.mostrar_empresa = opciones.get("mostrar_empresa", True)
    doc.mostrar_datos_fiscales = opciones.get("mostrar_datos_fiscales", True)
    doc.mostrar_origen_destino = opciones.get("mostrar_origen_destino", True)
    if "npa" in opciones:
        doc.notas = _lineas(opciones["npa"])
    doc.mostrar_nota_monedas = opciones.get("mostrar_nota_monedas", True)
    doc.mostrar_notas = opciones.get("mostrar_notas", True)
    doc.recibi_conforme = opciones.get("mostrar_recibi_conforme", False)
    doc.firma = opciones.get("_firma") if opciones.get("mostrar_firma", True) else None

    return doc
