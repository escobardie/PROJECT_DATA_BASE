"""
Firma en la pantalla del celular.

El navegador dibuja en un <canvas> y manda la firma como PNG en
base64 dentro de un campo oculto (ver portal.js, data-firma). Acá
se valida que sea una imagen PNG de verdad, de tamaño razonable y
con algo dibujado, y se devuelve como archivo listo para guardar.
"""

import base64
import binascii
from io import BytesIO

from django import forms
from django.core.files.base import ContentFile

PREFIJO = "data:image/png;base64,"
TAMANIO_MAXIMO = 512 * 1024   # 512 KB: una firma pesa 10 a 60 KB.


class FirmaWidget(forms.HiddenInput):
    template_name = "portal/_parciales/firma.html"
    # campos.html no la envuelve en <label>: un toque en el lienzo
    # activaría el botón "Borrar".
    sin_label = True

    @property
    def is_hidden(self):
        # Se muestra como un campo más del formulario.
        return False


class FirmaField(forms.CharField):
    widget = FirmaWidget

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label", "Firma")
        kwargs.setdefault("help_text", "Firmá con el dedo dentro del recuadro.")
        kwargs.setdefault("strip", True)
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        texto = super().to_python(value)
        if not texto:
            return None
        if not texto.startswith(PREFIJO) or len(texto) > TAMANIO_MAXIMO * 4 // 3 + len(PREFIJO) + 4:
            raise forms.ValidationError("La firma no es válida. Borrala y volvé a firmar.")
        try:
            datos = base64.b64decode(texto[len(PREFIJO):], validate=True)
        except (binascii.Error, ValueError):
            raise forms.ValidationError("La firma no es válida. Borrala y volvé a firmar.")

        from PIL import Image, UnidentifiedImageError

        try:
            with Image.open(BytesIO(datos)) as imagen:
                if imagen.format != "PNG" or imagen.width > 3000 or imagen.height > 3000:
                    raise forms.ValidationError("La firma no es válida. Borrala y volvé a firmar.")
                imagen.load()
                alfa = imagen.convert("RGBA").getchannel("A")
                if alfa.getbbox() is None:
                    raise forms.ValidationError("La firma está vacía.")
        except (UnidentifiedImageError, OSError):
            raise forms.ValidationError("La firma no es válida. Borrala y volvé a firmar.")

        return ContentFile(datos, name="firma.png")

    def validate(self, value):
        if value is None and self.required:
            raise forms.ValidationError(self.error_messages["required"], code="required")

    def run_validators(self, value):
        # Los validadores de texto (largo, etc.) no aplican al archivo.
        return
