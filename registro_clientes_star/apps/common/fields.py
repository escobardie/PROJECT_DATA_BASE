"""
Campos de modelo reutilizables.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models

_PREFIJO = "enc:"


def _fernet():
    """
    Clave de cifrado de campos.

    Usa FIELD_ENCRYPTION_KEY si está definida en settings
    (una clave Fernet generada con
    ``Fernet.generate_key()``); si no, deriva una de
    SECRET_KEY. Si se cambia la clave, los valores ya
    cifrados dejan de poder leerse.
    """

    clave = getattr(settings, "FIELD_ENCRYPTION_KEY", "") or ""

    if not clave:
        clave = base64.urlsafe_b64encode(
            hashlib.sha256(
                ("campos:" + settings.SECRET_KEY).encode("utf-8")
            ).digest()
        )

    return Fernet(clave)


class EncryptedCharField(models.CharField):
    """
    CharField que se guarda cifrado en la base (Fernet)
    y se lee descifrado en Python.

    Los valores guardados antes de cifrar (sin el prefijo
    "enc:") se leen tal cual y se cifran al volver a
    guardarse.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_length", 500)
        super().__init__(*args, **kwargs)

    def from_db_value(self, value, expression, connection):
        if not value or not value.startswith(_PREFIJO):
            return value

        try:
            return (
                _fernet()
                .decrypt(value[len(_PREFIJO):].encode("utf-8"))
                .decode("utf-8")
            )
        except InvalidToken:
            # Clave distinta a la usada al cifrar.
            return ""

    def get_prep_value(self, value):
        value = super().get_prep_value(value)

        if not value or value.startswith(_PREFIJO):
            return value

        return _PREFIJO + (
            _fernet().encrypt(value.encode("utf-8")).decode("utf-8")
        )
