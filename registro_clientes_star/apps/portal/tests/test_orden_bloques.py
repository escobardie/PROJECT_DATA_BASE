"""
Orden de los bloques en todas las pantallas del portal:

1. Arriba: encabezado, título, descripción, avisos y acciones.
2. En el medio: los datos y el trabajo propio de cada pantalla.
3. Al final: seguimiento e historial, marcados con ``panel--historial``.

Se revisan las plantillas, así la regla alcanza también a las nuevas.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

CARPETAS = (
    "portal/templates/portal",
    "perfil/templates/perfil",
    "notificaciones/templates/notificaciones",
)
MARCA = "panel--historial"

# Contenido que solo puede estar en un bloque final.
SEGUIMIENTO = re.compile(
    r"<h[23][^>]*>\s*(?:Seguimiento|Historial|Historia)\b"
    r'|class="(?:historial|hitos)"'
    r"|inicio/_historial\.html"
)
# Lo que no puede venir después de un bloque final.
OTRO_BLOQUE = re.compile(
    r'<section class="(?![^"]*panel--historial)[^"]*"'
    r'|<div class="(?:columnas|tarjetas)[ "][^>]*>(?=\s*<section)'
    r"|_parciales/acciones\.html"
    r"|<h1"
)


def paginas():
    """Plantillas de página completa (las parciales no extienden a otra)."""
    for carpeta in CARPETAS:
        for ruta in sorted((Path(settings.BASE_DIR) / "apps" / carpeta).rglob("*.html")):
            texto = ruta.read_text(encoding="utf-8")
            if "{% extends" in texto:
                yield ruta.relative_to(settings.BASE_DIR).as_posix(), texto


class OrdenDeBloquesTests(SimpleTestCase):

    def test_seguimiento_e_historial_van_al_final(self):
        con_historial = 0

        for nombre, texto in paginas():
            with self.subTest(plantilla=nombre):
                inicio = texto.find(MARCA)
                primero = SEGUIMIENTO.search(texto)

                if primero:
                    self.assertNotEqual(inicio, -1, "El seguimiento va en un bloque «panel--historial».")
                    self.assertGreater(primero.start(), inicio, "Hay seguimiento antes del bloque final.")

                if inicio != -1:
                    con_historial += 1
                    otro = OTRO_BLOQUE.search(texto, inicio)
                    self.assertIsNone(otro, "Hay otro bloque después del seguimiento o historial.")

        self.assertGreaterEqual(con_historial, 9)

    def test_el_titulo_va_antes_que_los_bloques(self):
        for nombre, texto in paginas():
            titulo = texto.find("<h1")
            if titulo == -1:
                continue
            with self.subTest(plantilla=nombre):
                panel = texto.find('class="panel')
                self.assertTrue(panel == -1 or titulo < panel, "El título va antes que los paneles.")
