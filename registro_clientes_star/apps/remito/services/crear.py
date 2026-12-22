"""
Remitos a partir de un presupuesto Telecom o de un proyecto.

Se copian las líneas que todavía no están en otro remito, así un
mismo trabajo puede entregarse en varias veces. El borrador después
se ajusta a mano. Los importes son siempre de venta, nunca costos.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils.translation import gettext_lazy as _

from apps.common.choices import (
    EstadoPresupuestoTelecomChoices,
    EstadoProyectoChoices,
    EstadoRemitoChoices,
    TipoConceptoTelecomChoices,
    TipoProyectoDetalleChoices,
    UnidadMedidaChoices,
)
from apps.common.constants import MAX_ADDRESS_LENGTH, MAX_NAME_LENGTH
from apps.proyecto.models import Proyecto
from apps.remito.habilitacion import app_habilitada, exigir_habilitada
from apps.remito.models import DetalleRemito, Remito
from apps.telecom.models import PresupuestoTelecom

CERO = Decimal("0")

ESTADOS_PROYECTO = (
    EstadoProyectoChoices.APROBADO,
    EstadoProyectoChoices.PLANIFICADO,
    EstadoProyectoChoices.EN_EJECUCION,
    EstadoProyectoChoices.FINALIZADO,
)

# Lo que no se entrega físicamente no va en un remito.
TIPOS_PROYECTO_SIN_ENTREGA = (
    TipoProyectoDetalleChoices.MANO_OBRA,
    TipoProyectoDetalleChoices.SERVICIO,
    TipoProyectoDetalleChoices.VIATICO,
)


def admite_remito(origen) -> bool:
    """
    La app está habilitada y el cliente ya aprobó el presupuesto o
    proyecto.
    """

    if not app_habilitada():
        return False

    if isinstance(origen, PresupuestoTelecom):
        return origen.estado == EstadoPresupuestoTelecomChoices.APROBADO

    return origen.estado in ESTADOS_PROYECTO


def _pendientes(lineas, campo):
    """[(línea, cantidad sin remitir)] de las que falta entregar."""

    remitido = dict(
        DetalleRemito.objects
        .filter(**{f"{campo}__in": lineas})
        .exclude(remito__estado=EstadoRemitoChoices.ANULADO)
        .order_by()
        .values_list(campo)
        .annotate(total=Sum("cantidad"))
    )

    pendientes = ((l, l.cantidad - (remitido.get(l.pk) or CERO)) for l in lineas)

    return [(l, falta) for l, falta in pendientes if falta > 0]


def _lineas_telecom(presupuesto):
    lineas = list(
        presupuesto.detalles
        .filter(tipo=TipoConceptoTelecomChoices.MATERIAL)
        .order_by("pk")
    )

    return [
        {
            "detalle_telecom": linea,
            "codigo": linea.codigo_npa,
            "descripcion": linea.nombre_concepto,
            "cantidad": cantidad,
            "unidad": UnidadMedidaChoices.UNIDAD,
            "moneda": linea.moneda,
            "precio_unitario": linea.precio_unitario,
        }
        for linea, cantidad in _pendientes(lineas, "detalle_telecom")
    ]


def _precio_con_descuento(linea):
    """Unitario con el descuento de la línea ya repartido."""

    descuento = (linea.descuento_importe or CERO) / linea.cantidad

    return max(linea.precio_unitario - descuento, CERO).quantize(Decimal("0.01"))


def _lineas_proyecto(proyecto):
    lineas = list(
        proyecto.detalles
        .filter(is_active=True)
        .exclude(tipo__in=TIPOS_PROYECTO_SIN_ENTREGA)
        .select_related("item_catalogo")
        .order_by("orden", "pk")
    )

    return [
        {
            "detalle_proyecto": linea,
            "item_catalogo": linea.item_catalogo,
            "codigo": linea.item_catalogo.codigo,
            "descripcion": linea.descripcion or linea.item_catalogo.nombre,
            "cantidad": cantidad,
            "unidad": linea.unidad,
            "moneda": proyecto.moneda,
            "precio_unitario": _precio_con_descuento(linea),
        }
        for linea, cantidad in _pendientes(lineas, "detalle_proyecto")
    ]


@transaction.atomic
def crear_remito_desde(origen):
    """
    Borrador de remito con lo que falta entregar de ``origen``
    (PresupuestoTelecom o Proyecto).
    """

    exigir_habilitada()

    # Bloqueado: dos clics seguidos no copian dos veces lo mismo.
    origen = type(origen).objects.select_for_update().get(pk=origen.pk)

    if not admite_remito(origen):
        raise ValidationError(
            _("El remito se genera cuando el cliente aprobó %(codigo)s.")
            % {"codigo": origen.codigo}
        )

    if isinstance(origen, Proyecto):
        lineas = _lineas_proyecto(origen)
        datos = {
            "proyecto": origen,
            "domicilio_entrega": origen.sucursal.domicilio,
            "referencia": origen.nombre,
        }
    else:
        lineas = _lineas_telecom(origen)
        referencia = origen.get_tipo_trabajo_display()
        if origen.codigo_wo:
            referencia += f" (WO {origen.codigo_wo})"
        datos = {
            "presupuesto_telecom": origen,
            "domicilio_entrega": origen.sitio_obra[:MAX_ADDRESS_LENGTH],
            "referencia": referencia,
        }

    if not lineas:
        raise ValidationError(
            _(
                "%(codigo)s no tiene ítems pendientes de entregar: ya están "
                "en otros remitos o no lleva materiales."
            )
            % {"codigo": origen.codigo}
        )

    datos["referencia"] = datos["referencia"][:MAX_NAME_LENGTH]
    remito = Remito(sucursal=origen.sucursal, **datos)
    remito.full_clean(exclude=["codigo"])
    remito.save()

    for linea in lineas:
        detalle = DetalleRemito(remito=remito, **linea)
        detalle.full_clean()
        detalle.save()

    return remito
