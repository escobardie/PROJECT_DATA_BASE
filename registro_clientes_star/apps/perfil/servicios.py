"""
Operaciones del perfil: obtenerlo, guardar imágenes y armar la
firma que se imprime en los presupuestos.
"""

import logging
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .models import Perfil

logger = logging.getLogger(__name__)

LADO_MAXIMO_FOTO = 512
LADO_MAXIMO_FIRMA = 1200


def perfil_de(usuario) -> Perfil:
    perfil, _ = Perfil.objects.get_or_create(usuario=usuario)
    return perfil


def _achicar(archivo, lado_maximo, formato):
    """
    Devuelve la imagen achicada (sin datos EXIF y con la rotación
    de la cámara aplicada) como ContentFile.
    """

    imagen = ImageOps.exif_transpose(Image.open(archivo))
    imagen.thumbnail((lado_maximo, lado_maximo))

    if formato == "JPEG" and imagen.mode not in ("RGB", "L"):
        imagen = imagen.convert("RGB")

    salida = BytesIO()
    imagen.save(salida, format=formato, **({"quality": 88} if formato == "JPEG" else {}))

    return ContentFile(salida.getvalue())


def _reemplazar(perfil, campo, archivo, lado_maximo, formato, extension):
    actual = getattr(perfil, campo)
    anterior = actual.name if actual else ""

    if archivo:
        contenido = _achicar(archivo, lado_maximo, formato)
        actual.save(f"{campo}{extension}", contenido, save=False)
    else:
        setattr(perfil, campo, "")

    perfil.save()

    # Se borra el archivo anterior recién cuando el nuevo ya quedó guardado.
    if anterior and anterior != getattr(perfil, campo).name:
        try:
            actual.storage.delete(anterior)
        except OSError:
            logger.warning("No se pudo borrar la imagen anterior del perfil: %s", anterior)


def guardar_foto(perfil, archivo):
    """``archivo`` None quita la foto."""
    _reemplazar(perfil, "foto", archivo, LADO_MAXIMO_FOTO, "JPEG", ".jpg")


def guardar_firma(perfil, archivo):
    """PNG, para conservar la transparencia. ``archivo`` None la quita."""
    _reemplazar(perfil, "firma_imagen", archivo, LADO_MAXIMO_FIRMA, "PNG", ".png")


def texto_firma_por_defecto(usuario) -> str:
    contacto = " – ".join(v for v in (
        f"Tel. {usuario.telefono}" if getattr(usuario, "telefono", "") else "",
        usuario.email,
    ) if v)

    lineas = [usuario.get_full_name(), getattr(usuario, "cargo", ""), contacto]
    return "\n".join(l for l in lineas if l)


def datos_firma(usuario) -> dict | None:
    """
    Lo que se imprime al pie del presupuesto: texto e imagen de la
    firma (ruta en disco, o None). None si no hay usuario.
    """

    if usuario is None:
        return None

    perfil = Perfil.objects.filter(usuario=usuario).first()
    texto = (perfil.firma_texto.strip() if perfil else "") or texto_firma_por_defecto(usuario)

    imagen = None
    if perfil and perfil.firma_imagen:
        try:
            imagen = perfil.firma_imagen.path
        except (NotImplementedError, ValueError):
            imagen = None

    return {"texto": texto, "imagen": imagen}
