"""
Versión de los estilos y el JavaScript del portal.

Los archivos estáticos no llevan un hash en el nombre, así que el
celular puede seguir usando una copia vieja de portal.js después de
una actualización. Se agrega ``?v=<hash del contenido>`` a los
enlaces: cambia solo cuando cambia el archivo.
"""

import hashlib
from functools import lru_cache

from django.conf import settings
from django.contrib.staticfiles import finders

ARCHIVOS = ("portal/css/portal.css", "portal/js/portal.js", "perfil/perfil.css")


def _calcular() -> str:
    resumen = hashlib.sha256()
    for ruta in ARCHIVOS:
        encontrado = finders.find(ruta)
        if encontrado:
            with open(encontrado, "rb") as archivo:
                resumen.update(archivo.read())
    return resumen.hexdigest()[:10]


_en_cache = lru_cache(maxsize=1)(_calcular)


def version_estaticos() -> str:
    # En desarrollo se recalcula para ver los cambios sin reiniciar.
    return _calcular() if settings.DEBUG else _en_cache()


def estaticos(request):
    return {"version_estaticos": version_estaticos()}
