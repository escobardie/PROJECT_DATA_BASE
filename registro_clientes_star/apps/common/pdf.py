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

_fuentes = None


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


def fuentes():
    """
    (normal, negrita) registradas en reportlab. Segoe UI si está
    disponible; si no, Calibri, Carlito o Helvetica.
    """

    global _fuentes

    if _fuentes:
        return _fuentes

    carpetas = list(_CARPETAS_FUENTES)
    propia = getattr(settings, "PRESUPUESTO_FUENTES_DIR", "")
    if propia:
        carpetas.insert(0, Path(propia))

    for familia, archivos in _FAMILIAS:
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

        _fuentes = (normal, negrita)
        return _fuentes

    _fuentes = ("Helvetica", "Helvetica-Bold")
    return _fuentes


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

def _estilos():
    normal, negrita = fuentes()
    base = ParagraphStyle(
        "base", fontName=normal, fontSize=10, leading=13.5, textColor=TINTA,
    )
    fila = dict(fontSize=TAMANIO_MINIMO, leading=13)

    return {
        "normal": base,
        "documento": ParagraphStyle(
            "documento", parent=base, fontName=negrita, fontSize=22, leading=25,
            textColor=ACENTO,
        ),
        "trabajo": ParagraphStyle(
            "trabajo", parent=base, fontName=negrita, fontSize=12, leading=15,
            spaceBefore=2,
        ),
        "meta_etiqueta": ParagraphStyle(
            "meta_etiqueta", parent=base, textColor=GRIS_TEXTO, **fila,
        ),
        "meta_valor": ParagraphStyle(
            "meta_valor", parent=base, fontName=negrita, fontSize=11, leading=14,
            alignment=TA_RIGHT,
        ),
        "rotulo": ParagraphStyle(
            "rotulo", parent=base, fontName=negrita, textColor=ACENTO,
            spaceAfter=2, **fila,
        ),
        "parte_nombre": ParagraphStyle(
            "parte_nombre", parent=base, fontName=negrita, fontSize=11, leading=14,
        ),
        "parte": ParagraphStyle("parte", parent=base, fontSize=10, leading=13.5),
        "chico": ParagraphStyle("chico", parent=base, textColor=GRIS_TEXTO, **fila),
        "celda": ParagraphStyle("celda", parent=base, **fila),
        "celda_num": ParagraphStyle("celda_num", parent=base, alignment=TA_RIGHT, **fila),
        "cabecera": ParagraphStyle(
            "cabecera", parent=base, fontName=negrita, textColor=colors.white, **fila,
        ),
        "cabecera_num": ParagraphStyle(
            "cabecera_num", parent=base, fontName=negrita, textColor=colors.white,
            alignment=TA_RIGHT, **fila,
        ),
        "seccion": ParagraphStyle(
            "seccion", parent=base, fontName=negrita, fontSize=10.5, leading=13.5,
            textColor=ACENTO,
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

    if not filas:
        filas = [[_p("Sin ítems.", est["chico"])] + [""] * (len(columnas) - 1)]

    tabla = Table([cabecera, *filas], colWidths=anchos, repeatRows=1)

    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), ACENTO),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("LINEBELOW", (0, 1), (-1, -2), 0.4, LINEA_SUAVE),
        ("LINEBELOW", (0, -1), (-1, -1), 1, ACENTO),
    ]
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
    normal, negrita = fuentes()

    filas = []
    for i, (etiqueta, importe) in enumerate(doc.totales):
        fuerte = i >= corte
        if fuerte and doc.mas_iva:
            etiqueta = f"{etiqueta} + IVA"
        estilo = ParagraphStyle(
            f"total{i}", parent=est["normal"], alignment=TA_RIGHT,
            fontName=negrita if fuerte else normal,
            fontSize=12 if fuerte else 10.5,
            leading=15 if fuerte else 13.5,
            textColor=colors.white if fuerte else (GRIS_TEXTO if i < corte else TINTA),
        )
        valor = ParagraphStyle(
            f"total_valor{i}", parent=estilo, textColor=colors.white if fuerte else TINTA,
        )
        filas.append([_p(etiqueta, estilo), _p(importe, valor)])

    tabla = Table(filas, colWidths=[ancho * 0.42, ancho * 0.19], hAlign="RIGHT")

    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5 * mm),
        ("BACKGROUND", (0, corte), (-1, -1), ACENTO),
    ]
    if corte > 0:
        estilo.append(("LINEBELOW", (0, 0), (-1, corte - 1), 0.4, LINEA_SUAVE))
    if destacados > 1:
        estilo.append(("LINEBELOW", (0, corte), (-1, -2), 0.6, colors.white))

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

def _pie_de_pagina(total_paginas):
    empresa = _empresa()

    lineas = [
        (empresa.get("razon_social") or "").upper(),
        empresa.get("direccion") or "",
        " – ".join(v for v in (empresa.get("telefono"), empresa.get("web")) if v),
    ]
    lineas = [l for l in lineas if l]

    membrete = MEMBRETE if MEMBRETE.is_file() else None
    logo = LOGO_PIE if LOGO_PIE.is_file() else None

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

        canvas.setFont(fuentes()[0], 10)
        canvas.setFillColor(colors.black)
        alto_linea = 12
        y = DISTANCIA_PIE + alto_logo + 2 * mm + alto_linea * (len(lineas) - 1)
        for linea in lineas:
            canvas.drawCentredString(A4[0] / 2, y, linea)
            y -= alto_linea

        if isinstance(total_paginas, int) and total_paginas > 1:
            canvas.setFont(fuentes()[0], 10)
            canvas.setFillColor(GRIS_TEXTO)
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


def generar_presupuesto_pdf(doc: DocumentoPresupuesto) -> bytes:
    """
    Devuelve el PDF del presupuesto como bytes.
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
            title=f"Presupuesto {doc.codigo}",
            author=empresa.get("razon_social") or "",
        )
        ancho = A4[0] - MARGEN_IZQUIERDO - MARGEN_DERECHO
        pie = _pie_de_pagina(total_paginas)
        plantilla.build(_contenido(doc, ancho), onFirstPage=pie, onLaterPages=pie)

        return salida.getvalue(), plantilla.page

    # Dos pasadas: la primera cuenta las páginas para el pie.
    _, total = construir(None)
    contenido, _ = construir(total)

    return contenido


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
