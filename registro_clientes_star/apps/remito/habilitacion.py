"""
Por ahora los remitos salen únicamente del botón «Remito PDF» de los
presupuestos Telecom (apps/telecom/services/presupuesto_pdf.py). Esta
app queda sin generar remitos hasta activar REMITO_APP_HABILITADA; los
que ya existan se pueden consultar y anular.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


def app_habilitada() -> bool:
    return settings.REMITO_APP_HABILITADA


def exigir_habilitada():
    if not app_habilitada():
        raise ValidationError(
            _(
                "Por ahora los remitos se generan solo con «Remito PDF», "
                "en el presupuesto Telecom."
            )
        )
