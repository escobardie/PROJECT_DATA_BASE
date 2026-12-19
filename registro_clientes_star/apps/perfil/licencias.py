"""
Licencias del personal.

Topes en días corridos según la Ley de Contrato de Trabajo
(art. 158 licencias especiales, art. 177 maternidad). Enfermedad y
accidente no tienen un tope fijo por licencia (art. 208 y la ART):
se justifican con certificado. "Otra" queda a criterio de gerencia.
"""

from dataclasses import dataclass
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import Licencia, Perfil, SolicitudVacaciones

Tipo = Licencia.Tipo
Estado = Licencia.Estado
VIGENTES = (Estado.PENDIENTE, Estado.APROBADA)


@dataclass(frozen=True)
class Regla:
    tope: int | None          # días corridos por licencia (None: sin tope)
    certificado: bool         # se justifica con certificado
    tope_anual: int | None = None
    ayuda: str = ""


REGLAS = {
    Tipo.ENFERMEDAD: Regla(None, True, ayuda="Con certificado médico."),
    Tipo.ACCIDENTE: Regla(None, True, ayuda="Con la denuncia o el alta de la ART."),
    Tipo.EXAMEN: Regla(2, True, tope_anual=10, ayuda="2 días por examen, hasta 10 por año. Con constancia."),
    Tipo.MATRIMONIO: Regla(10, True, ayuda="10 días corridos. Con el acta."),
    Tipo.NACIMIENTO: Regla(2, True, ayuda="2 días corridos. Con la partida."),
    Tipo.FALLECIMIENTO: Regla(3, True, ayuda="3 días corridos. Con el acta de defunción."),
    Tipo.FALLECIMIENTO_HERMANO: Regla(1, True, ayuda="1 día. Con el acta de defunción."),
    Tipo.MATERNIDAD: Regla(90, True, ayuda="90 días. Con certificado médico."),
    Tipo.OTRA: Regla(None, False, ayuda="Según convenio o sin goce de haberes."),
}


def dias_corridos(desde, hasta) -> int:
    return (hasta - desde).days + 1


def _validar(usuario, tipo, desde, hasta, excluir=None):
    if tipo not in REGLAS:
        raise ValidationError("Elegí el tipo de licencia.")
    if hasta < desde:
        raise ValidationError("La fecha hasta no puede ser anterior a la fecha desde.")

    perfil = Perfil.objects.filter(usuario=usuario).only("fecha_ingreso").first()
    if perfil and perfil.fecha_ingreso and desde < perfil.fecha_ingreso:
        raise ValidationError(f"Esas fechas son anteriores a su ingreso ({perfil.fecha_ingreso:%d/%m/%Y}).")

    regla = REGLAS[tipo]
    dias = dias_corridos(desde, hasta)
    etiqueta = Tipo(tipo).label

    if regla.tope and dias > regla.tope:
        raise ValidationError(
            f"La licencia por {etiqueta.lower()} es de hasta {regla.tope} día{'s' if regla.tope != 1 else ''} "
            f"corrido{'s' if regla.tope != 1 else ''}; pediste {dias}."
        )

    if regla.tope_anual:
        usados = sum(
            Licencia.objects.filter(
                usuario=usuario, tipo=tipo, estado__in=VIGENTES, fecha_desde__year=desde.year,
            ).exclude(pk=getattr(excluir, "pk", None)).values_list("dias", flat=True)
        )
        if usados + dias > regla.tope_anual:
            raise ValidationError(
                f"La licencia por {etiqueta.lower()} es de hasta {regla.tope_anual} días por año: "
                f"en {desde.year} ya tiene {usados}."
            )

    otras = Licencia.objects.filter(
        usuario=usuario, estado__in=VIGENTES, fecha_desde__lte=hasta, fecha_hasta__gte=desde,
    ).exclude(pk=getattr(excluir, "pk", None))
    if otras.exists():
        raise ValidationError("Ya hay una licencia pedida o aprobada en esas fechas.")

    vacaciones = SolicitudVacaciones.objects.filter(
        usuario=usuario,
        estado__in=(SolicitudVacaciones.Estado.PENDIENTE, SolicitudVacaciones.Estado.APROBADA),
        fecha_desde__lte=hasta,
        fecha_hasta__gte=desde,
    )
    if vacaciones.exists():
        raise ValidationError(
            "Esas fechas se cruzan con vacaciones pedidas o asignadas: cancelalas o ajustalas primero."
        )

    return dias


def superpuestas(usuario, desde, hasta):
    """Licencias pedidas o aprobadas que se cruzan con esas fechas (para las vacaciones)."""
    return Licencia.objects.filter(
        usuario=usuario, estado__in=VIGENTES, fecha_desde__lte=hasta, fecha_hasta__gte=desde,
    )


@transaction.atomic
def solicitar(usuario, tipo, desde, hasta, motivo, por, certificado=None, aprobar=False) -> Licencia:
    """
    El empleado pide una licencia (queda pendiente). Con ``aprobar``,
    quien gestiona al personal la carga ya aprobada.
    """

    dias = _validar(usuario, tipo, desde, hasta)
    ahora = timezone.now()

    licencia = Licencia(
        usuario=usuario,
        tipo=tipo,
        fecha_desde=desde,
        fecha_hasta=hasta,
        dias=dias,
        motivo=(motivo or "").strip(),
        solicitada_por=por,
        estado=Estado.APROBADA if aprobar else Estado.PENDIENTE,
        respondida_por=por if aprobar else None,
        fecha_respuesta=ahora if aprobar else None,
    )
    if certificado:
        licencia.certificado = certificado
        licencia.certificado_nombre = Path(certificado.name).name[:255]
    licencia.full_clean()
    licencia.save()

    from apps.notificaciones import eventos

    if aprobar:
        eventos.licencia_respondida(licencia, por=por)
    else:
        eventos.licencia_pedida(licencia)
    return licencia


def adjuntar_certificado(licencia, archivo, por):
    if licencia.estado not in VIGENTES:
        raise ValidationError("Esta licencia ya no admite cambios.")
    licencia.certificado = archivo
    licencia.certificado_nombre = Path(archivo.name).name[:255]
    licencia.full_clean()
    licencia.save(update_fields=["certificado", "certificado_nombre", "updated_at"])
    return licencia


def _responder(licencia, estado, por, respuesta=""):
    licencia.estado = estado
    licencia.respondida_por = por
    licencia.fecha_respuesta = timezone.now()
    licencia.respuesta = respuesta
    licencia.save(update_fields=["estado", "respondida_por", "fecha_respuesta", "respuesta", "updated_at"])


def _bloquear(licencia):
    return Licencia.objects.select_for_update().get(pk=licencia.pk)


@transaction.atomic
def aprobar(licencia, por, respuesta=""):
    licencia = _bloquear(licencia)
    if licencia.estado != Estado.PENDIENTE:
        raise ValidationError("Sólo se pueden aprobar licencias pendientes.")
    _responder(licencia, Estado.APROBADA, por, (respuesta or "").strip())

    from apps.notificaciones import eventos

    eventos.licencia_respondida(licencia, por=por)
    return licencia


@transaction.atomic
def rechazar(licencia, por, respuesta):
    licencia = _bloquear(licencia)
    if licencia.estado != Estado.PENDIENTE:
        raise ValidationError("Sólo se pueden rechazar licencias pendientes.")
    if not (respuesta or "").strip():
        raise ValidationError("Indicá el motivo del rechazo.")
    _responder(licencia, Estado.RECHAZADA, por, respuesta.strip())

    from apps.notificaciones import eventos

    eventos.licencia_respondida(licencia, por=por)
    return licencia


@transaction.atomic
def cancelar(licencia, por, gestiona=False):
    """El empleado cancela una pendiente suya; quien gestiona, también una aprobada."""

    licencia = _bloquear(licencia)
    permitidos = [Estado.PENDIENTE] + ([Estado.APROBADA] if gestiona else [])
    if licencia.estado not in permitidos:
        raise ValidationError("Esta licencia ya no se puede cancelar.")
    if not gestiona and licencia.usuario_id != por.pk:
        raise ValidationError("Sólo podés cancelar tus propias licencias.")
    _responder(licencia, Estado.CANCELADA, por, licencia.respuesta)
    return licencia


def de_licencia_hoy(usuario, hoy=None) -> Licencia | None:
    hoy = hoy or timezone.localdate()
    return Licencia.objects.filter(
        usuario=usuario, estado=Estado.APROBADA, fecha_desde__lte=hoy, fecha_hasta__gte=hoy,
    ).first()


def reglas_para_mostrar():
    return [(Tipo(t).label, r) for t, r in REGLAS.items()]
