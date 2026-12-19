"""
Horas trabajadas en una OT.

Cada inicio o reanudación abre un tramo; cada pausa, finalización
o cancelación cierra el que esté abierto. Las horas trabajadas son
la suma de los tramos: no cuentan las pausas.

Las OT anteriores a este registro no tienen tramos: para ellas se
estima con el tiempo entre inicio y finalización (pausas incluidas)
y se avisa que es una estimación.
"""

from dataclasses import dataclass
from datetime import datetime

from django.utils import timezone

from ..models import OrdenTrabajo, OrdenTrabajoTramo


def abrir_tramo(orden: OrdenTrabajo, momento: datetime | None = None, usuario=None) -> OrdenTrabajoTramo:
    """Abre un tramo (si ya hay uno abierto, lo deja como está)."""

    abierto = orden.tramos.filter(fin__isnull=True).first()
    if abierto:
        return abierto
    return OrdenTrabajoTramo.objects.create(
        orden_trabajo=orden, inicio=momento or timezone.now(), usuario_inicio=usuario,
    )


def cerrar_tramo(orden: OrdenTrabajo, momento: datetime | None = None, usuario=None, motivo: str = ""):
    """Cierra el tramo abierto, si hay. Nunca antes de su inicio."""

    abierto = orden.tramos.filter(fin__isnull=True).first()
    if abierto is None:
        return None
    abierto.fin = max(momento or timezone.now(), abierto.inicio)
    abierto.usuario_fin = usuario
    abierto.motivo_fin = motivo
    abierto.save(update_fields=["fin", "usuario_fin", "motivo_fin", "updated_at"])
    return abierto


@dataclass
class HorasOT:
    segundos: float
    tramos: int
    en_curso: bool
    estimadas: bool   # sin tramos: inicio → finalización, pausas incluidas

    @property
    def horas(self) -> float:
        return round(self.segundos / 3600, 2)

    @property
    def texto(self) -> str:
        return formato_horas(self.segundos)


def formato_horas(segundos: float) -> str:
    minutos = int(round(segundos / 60))
    horas, minutos = divmod(minutos, 60)
    if not horas:
        return f"{minutos} min"
    return f"{horas} h {minutos:02d} min" if minutos else f"{horas} h"


def horas_de(orden: OrdenTrabajo, tramos=None, ahora=None) -> HorasOT | None:
    """
    Horas trabajadas de la OT, o None si nunca se inició.
    ``tramos``: lista ya cargada (para no consultar de nuevo).
    """

    ahora = ahora or timezone.now()
    tramos = list(orden.tramos.all()) if tramos is None else tramos
    if tramos:
        return HorasOT(
            segundos=sum(t.segundos(ahora) for t in tramos),
            tramos=len(tramos),
            en_curso=any(t.fin is None for t in tramos),
            estimadas=False,
        )
    if orden.fecha_inicio and orden.fecha_finalizacion and orden.fecha_finalizacion > orden.fecha_inicio:
        return HorasOT(
            segundos=(orden.fecha_finalizacion - orden.fecha_inicio).total_seconds(),
            tramos=0, en_curso=False, estimadas=True,
        )
    return None
