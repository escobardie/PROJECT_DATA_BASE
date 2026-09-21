from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.proyecto.models import (
    Proyecto,
    ProyectoVariablesComerciales,
)


# ======================================================
# VALIDACIONES INTERNAS
# ======================================================

def _validar_proyecto_guardado(
    proyecto: Proyecto,
):
    """
    Comprueba que el proyecto recibido
    exista en base de datos.
    """

    if (
        proyecto is None
        or not proyecto.pk
    ):
        raise ValueError(
            "El proyecto debe estar guardado."
        )


# ======================================================
# BLOQUEAR PROYECTO
# ======================================================

def _bloquear_proyecto(
    proyecto: Proyecto,
) -> Proyecto:
    """
    Recupera y bloquea el proyecto durante
    la transacción.
    """

    _validar_proyecto_guardado(
        proyecto
    )

    return (
        Proyecto.objects
        .select_for_update()
        .get(
            pk=proyecto.pk
        )
    )


# ======================================================
# OBTENER / CREAR
# ======================================================

@transaction.atomic
def obtener_o_crear_variables_comerciales_proyecto(
    *,
    proyecto: Proyecto,
) -> ProyectoVariablesComerciales:
    """
    Devuelve las variables comerciales del proyecto.

    Si todavía no existen, crea el conjunto inicial
    utilizando los valores por defecto definidos
    en el modelo.
    """

    proyecto_bloqueado = (
        _bloquear_proyecto(
            proyecto
        )
    )

    variables, _ = (
        ProyectoVariablesComerciales.objects
        .get_or_create(
            proyecto=proyecto_bloqueado
        )
    )

    return variables


# ======================================================
# ACTUALIZAR
# ======================================================

@transaction.atomic
def actualizar_variables_comerciales_proyecto(
    *,
    proyecto: Proyecto,
    dolar_referencia: Decimal,
    iva_porcentaje: Decimal,
    markup_porcentaje: Decimal,
    markup_minimo_porcentaje: Decimal,
    comision_porcentaje: Decimal,
    inflacion_anual_porcentaje: Decimal,
    imprevistos_porcentaje: Decimal,
) -> ProyectoVariablesComerciales:
    """
    Actualiza las variables comerciales asociadas
    a un proyecto.

    El modelo realiza la validación definitiva
    antes de persistir los cambios.
    """

    proyecto_bloqueado = (
        _bloquear_proyecto(
            proyecto
        )
    )

    variables, _ = (
        ProyectoVariablesComerciales.objects
        .select_for_update()
        .get_or_create(
            proyecto=proyecto_bloqueado
        )
    )

    variables.dolar_referencia = (
        dolar_referencia
    )

    variables.iva_porcentaje = (
        iva_porcentaje
    )

    variables.markup_porcentaje = (
        markup_porcentaje
    )

    variables.markup_minimo_porcentaje = (
        markup_minimo_porcentaje
    )

    variables.comision_porcentaje = (
        comision_porcentaje
    )

    variables.inflacion_anual_porcentaje = (
        inflacion_anual_porcentaje
    )

    variables.imprevistos_porcentaje = (
        imprevistos_porcentaje
    )

    variables.full_clean()

    variables.save(
        update_fields=(
            "dolar_referencia",
            "iva_porcentaje",
            "markup_porcentaje",
            "markup_minimo_porcentaje",
            "comision_porcentaje",
            "inflacion_anual_porcentaje",
            "imprevistos_porcentaje",
            "updated_at",
        )
    )

    return variables