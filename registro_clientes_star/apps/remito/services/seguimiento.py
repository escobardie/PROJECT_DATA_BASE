"""Seguimiento del remito: lo que pasó, de lo más nuevo a lo más viejo."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from apps.common.choices import EstadoRemitoChoices as Estado
from apps.remito.models import SeguimientoRemito


def admite_seguimiento(remito) -> bool:
    return remito.estado in (Estado.EMITIDO, Estado.ENTREGADO)


def registrar_seguimiento(*, remito, usuario, comentario):
    if not admite_seguimiento(remito):
        raise ValidationError(_("Solo se cargan novedades en un remito emitido."))

    comentario = (comentario or "").strip()
    if not comentario:
        raise ValidationError(_("Escribí la novedad."))

    return SeguimientoRemito.objects.create(
        remito=remito, usuario=usuario, comentario=comentario,
    )


def historial(remito) -> list[dict]:
    """Novedades más la emisión, la entrega y la anulación."""

    eventos = [
        {"fecha": s.fecha, "usuario": s.usuario, "texto": s.comentario}
        for s in remito.seguimientos.select_related("usuario")
    ]

    if remito.fecha_anulacion:
        eventos.append({
            "fecha": remito.fecha_anulacion,
            "usuario": remito.usuario_anulacion,
            "texto": f"Remito anulado: {remito.motivo_anulacion}",
        })
    if remito.fecha_entrega:
        eventos.append({
            "fecha": remito.fecha_entrega,
            "usuario": remito.usuario_entrega,
            "texto": f"Entregado. Recibió: {remito.recibido_por}.",
        })
    if remito.fecha_emision:
        eventos.append({
            "fecha": remito.fecha_emision,
            "usuario": remito.usuario_emision,
            "texto": f"Remito N° {remito.numero_completo} generado.",
        })

    return sorted(eventos, key=lambda evento: evento["fecha"], reverse=True)
