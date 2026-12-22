"""
Circuito del remito.

    BORRADOR ──emitir──▶ EMITIDO ──anular──▶ ANULADO
        └───────────────anular──────────────────▲

    EMITIDO ──entregar──▶ ENTREGADO ──deshacer──▶ EMITIDO

Al emitir recibe el próximo número y queda fijo. Un emitido que se
anula conserva su número; un borrador descartado nunca lo tuvo.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.common.choices import (
    EstadoPresupuestoTelecomChoices as EstadoTelecom,
    EstadoRemitoChoices as Estado,
)
from apps.remito.habilitacion import app_habilitada, exigir_habilitada
from apps.remito.models import NumeradorRemito, Remito


def _bloquear(remito):
    return Remito.objects.select_for_update().get(pk=remito.pk)


def _origen_vigente(remito) -> bool:
    """Lo de un presupuesto cancelado o rechazado no se entrega."""

    presupuesto = remito.presupuesto_telecom

    return presupuesto is None or presupuesto.estado not in (
        EstadoTelecom.CANCELADO, EstadoTelecom.RECHAZADO,
    )


def acciones_disponibles(remito) -> set[str]:
    """Acciones que admite el remito (sin mirar permisos)."""

    if remito.estado == Estado.BORRADOR:
        return {"emitir", "anular"} if app_habilitada() else {"anular"}
    if remito.estado == Estado.ENTREGADO:
        return {"deshacer_entrega"}
    if remito.estado == Estado.EMITIDO:
        acciones = {"entregar"} if _origen_vigente(remito) else set()
        # El de Telecom sigue al presupuesto, que conserva su número.
        return acciones if remito.generado_por_telecom else acciones | {"anular"}
    return set()


def _proximo_numero():
    """(punto de venta, número). Se llama dentro de una transacción."""

    punto_venta = settings.REMITO_PUNTO_VENTA

    NumeradorRemito.objects.get_or_create(punto_venta=punto_venta)
    # Se relee bloqueada: el que espera ve el número ya tomado.
    numerador = NumeradorRemito.objects.select_for_update().get(punto_venta=punto_venta)
    numerador.ultimo_numero = max(
        numerador.ultimo_numero + 1, settings.REMITO_NUMERO_INICIAL,
    )
    numerador.save(update_fields=["ultimo_numero"])

    return punto_venta, numerador.ultimo_numero


@transaction.atomic
def emitir_remito(*, remito, usuario):
    """BORRADOR → EMITIDO: numera y fija el remito."""

    from .remito_pdf import texto_destino, texto_origen

    exigir_habilitada()

    objeto = _bloquear(remito)

    if objeto.estado != Estado.BORRADOR:
        raise ValidationError(_("Solo se emite un remito en borrador."))

    if not objeto.detalles.exists():
        raise ValidationError(_("Cargá al menos un ítem antes de emitirlo."))

    objeto.full_clean()

    objeto.origen_emitido = texto_origen(objeto)
    objeto.destino_emitido = texto_destino(objeto)
    objeto.punto_venta, objeto.numero = _proximo_numero()
    objeto.estado = Estado.EMITIDO
    objeto.fecha_emision = timezone.now()
    objeto.usuario_emision = usuario
    objeto.save()

    return objeto


@transaction.atomic
def anular_remito(*, remito, usuario, motivo):
    """BORRADOR o EMITIDO → ANULADO. Exige motivo."""

    objeto = _bloquear(remito)

    if objeto.estado == Estado.ANULADO:
        raise ValidationError(_("El remito ya está anulado."))

    if objeto.estado == Estado.ENTREGADO:
        raise ValidationError(_("Está entregado: deshacé la entrega antes de anularlo."))

    if objeto.generado_por_telecom:
        raise ValidationError(
            _("Es el remito del presupuesto Telecom: se cancela el presupuesto.")
        )

    motivo = (motivo or "").strip()
    if not motivo:
        raise ValidationError(_("Indicá el motivo de la anulación."))

    objeto.estado = Estado.ANULADO
    objeto.fecha_anulacion = timezone.now()
    objeto.usuario_anulacion = usuario
    objeto.motivo_anulacion = motivo
    objeto.save()

    return objeto


@transaction.atomic
def entregar_remito(*, remito, usuario, recibido_por, fecha=None, observaciones=""):
    """EMITIDO → ENTREGADO: cuándo se entregó y quién recibió."""

    from .seguimiento import registrar_seguimiento

    objeto = _bloquear(remito)

    if objeto.estado != Estado.EMITIDO:
        raise ValidationError(_("Solo se entrega un remito emitido."))

    if not _origen_vigente(objeto):
        raise ValidationError(_("El presupuesto está cancelado o rechazado."))

    recibido_por = (recibido_por or "").strip()
    if not recibido_por:
        raise ValidationError(_("Indicá quién recibió."))

    ahora = timezone.now()
    fecha = fecha or ahora
    if fecha > ahora:
        raise ValidationError(_("La fecha de entrega no puede ser futura."))

    objeto.estado = Estado.ENTREGADO
    objeto.fecha_entrega = fecha
    objeto.recibido_por = recibido_por
    objeto.usuario_entrega = usuario
    objeto.save()

    if (observaciones or "").strip():
        registrar_seguimiento(remito=objeto, usuario=usuario, comentario=observaciones)

    return objeto


@transaction.atomic
def deshacer_entrega(*, remito, usuario):
    """ENTREGADO → EMITIDO, por si se cargó mal. Queda en el seguimiento."""

    from .seguimiento import registrar_seguimiento

    objeto = _bloquear(remito)

    if objeto.estado != Estado.ENTREGADO:
        raise ValidationError(_("El remito no está entregado."))

    fecha = timezone.localtime(objeto.fecha_entrega)
    comentario = (
        f"Se deshizo la entrega del {fecha:%d/%m/%Y %H:%M} "
        f"(recibió {objeto.recibido_por})."
    )

    objeto.estado = Estado.EMITIDO
    objeto.fecha_entrega = None
    objeto.recibido_por = ""
    objeto.usuario_entrega = None
    objeto.save()

    registrar_seguimiento(remito=objeto, usuario=usuario, comentario=comentario)

    return objeto
