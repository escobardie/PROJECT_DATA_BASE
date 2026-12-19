"""
Los avisos de cada hecho del sistema. Los servicios llaman a estas
funciones; acá se decide a quién se avisa y con qué texto.
"""

from django.urls import reverse
from django.utils import timezone

from .models import Notificacion
from .servicios import gestores, notificar

Tipo = Notificacion.Tipo


def _nombre(usuario):
    return usuario.get_full_name() or usuario.email


def _fecha_hora(valor):
    return timezone.localtime(valor).strftime("%d/%m/%Y %H:%M") if valor else "sin fecha"


def _url_ot(orden):
    return reverse("portal:ot_detalle", args=[orden.pk])


# ---------------------------------------------------------------- OT

def ot_asignada(asignacion, por=None):
    orden = asignacion.orden_trabajo
    rol = "técnico principal" if asignacion.es_principal else "técnico"
    notificar(
        asignacion.tecnico, Tipo.OT_ASIGNADA,
        f"Te asignaron la {orden.codigo} – {orden.titulo}",
        f"Quedaste como {rol}. Programada: {_fecha_hora(orden.fecha_programada)}.",
        _url_ot(orden), excluir=por,
    )


def ot_programada(orden):
    tecnicos = [a.tecnico for a in orden.tecnicos.filter(is_active=True).select_related("tecnico")]
    notificar(
        tecnicos, Tipo.OT_PROGRAMADA,
        f"{orden.codigo} programada para el {_fecha_hora(orden.fecha_programada)}",
        orden.titulo, _url_ot(orden),
    )


# --------------------------------------------------------- Vacaciones

def _rango(solicitud):
    return f"del {solicitud.fecha_desde:%d/%m/%Y} al {solicitud.fecha_hasta:%d/%m/%Y} ({solicitud.dias} días)"


def vacaciones_pedidas(solicitud):
    notificar(
        gestores(), Tipo.VACACIONES_PEDIDO,
        f"{_nombre(solicitud.usuario)} pidió vacaciones {_rango(solicitud)}",
        solicitud.comentario,
        reverse("personal:vacaciones", args=[solicitud.usuario_id]),
        excluir=solicitud.usuario,
    )


def vacaciones_respondidas(solicitud, por=None):
    estado = "asignaron" if solicitud.estado == solicitud.Estado.APROBADA else "rechazaron"
    texto = f"Motivo: {solicitud.respuesta}" if solicitud.respuesta else ""
    notificar(
        solicitud.usuario, Tipo.VACACIONES_RESPUESTA,
        f"Te {estado} las vacaciones {_rango(solicitud)}",
        texto, reverse("perfil:vacaciones"), excluir=por,
    )


def licencia_pedida(licencia):
    notificar(
        gestores(), Tipo.LICENCIA_PEDIDO,
        f"{_nombre(licencia.usuario)} pidió licencia por {licencia.get_tipo_display().lower()} "
        f"del {licencia.fecha_desde:%d/%m/%Y} al {licencia.fecha_hasta:%d/%m/%Y}",
        licencia.motivo + (" · Falta el certificado." if licencia.falta_certificado else ""),
        reverse("personal:licencias", args=[licencia.usuario_id]),
        excluir=licencia.usuario,
    )


def licencia_respondida(licencia, por=None):
    estado = "aprobaron" if licencia.estado == licencia.Estado.APROBADA else "rechazaron"
    notificar(
        licencia.usuario, Tipo.LICENCIA_RESPUESTA,
        f"Te {estado} la licencia por {licencia.get_tipo_display().lower()} "
        f"del {licencia.fecha_desde:%d/%m/%Y} al {licencia.fecha_hasta:%d/%m/%Y}",
        f"Motivo: {licencia.respuesta}" if licencia.respuesta else "",
        reverse("perfil:licencias"), excluir=por,
    )


def periodo_abierto(periodo):
    notificar(
        periodo.usuario, Tipo.VACACIONES_PERIODO,
        f"Se abrió tu período de vacaciones {periodo.anio}",
        f"Te corresponden {periodo.dias_corresponden} días"
        + (f", más {periodo.dias_no_gozados} no gozados de períodos anteriores." if periodo.dias_no_gozados else "."),
        reverse("perfil:vacaciones"), clave=f"periodo-{periodo.anio}",
    )


# ------------------------------------------------------ Avisos diarios

def avisos_diarios(hoy=None) -> dict:
    """
    Revisa lo que necesita atención y avisa. Cada aviso lleva una
    clave, así que correrlo varias veces el mismo día no repite nada.
    Devuelve cuántos avisos se crearon de cada tipo.
    """

    from datetime import timedelta

    from apps.orden_trabajo.models import OrdenTrabajo
    from apps.perfil.disponibilidad import asignaciones_no_disponibles
    from apps.perfil.models import DocumentoPersonal
    from apps.portal.alertas import _atrasadas
    from apps.portal.tecnicos import DIAS_AVISO_DOCUMENTOS

    hoy = hoy or timezone.localdate()
    equipo_gestion = gestores()
    creados = {"atrasadas": 0, "no_disponibles": 0, "documentos": 0}

    # OT atrasadas: a sus técnicos, una vez por fecha programada; a
    # gerencia, un resumen por día.
    atrasadas = list(
        _atrasadas(OrdenTrabajo.objects.all())
        .prefetch_related("tecnicos__tecnico")
        .order_by("fecha_programada")
    )
    for orden in atrasadas:
        programada = timezone.localtime(orden.fecha_programada)
        tecnicos = [a.tecnico for a in orden.tecnicos.all() if a.is_active]
        creados["atrasadas"] += len(notificar(
            tecnicos, Tipo.OT_ATRASADA,
            f"La {orden.codigo} está atrasada (era el {programada:%d/%m/%Y})",
            orden.titulo, _url_ot(orden),
            clave=f"atrasada-{orden.pk}-{programada:%Y%m%d}",
        ))
    if atrasadas:
        creados["atrasadas"] += len(notificar(
            equipo_gestion, Tipo.OT_ATRASADA,
            f"Hay {len(atrasadas)} OT atrasada{'s' if len(atrasadas) != 1 else ''}",
            ", ".join(o.codigo for o in atrasadas[:10]) + ("…" if len(atrasadas) > 10 else ""),
            reverse("portal:ot_lista") + "?alerta=atrasadas",
            clave=f"atrasadas-{hoy:%Y%m%d}",
        ))

    # OT asignadas a técnicos que no estarán disponibles ese día.
    for asignacion in asignaciones_no_disponibles(hoy):
        orden = asignacion.orden_trabajo
        programada = timezone.localtime(orden.fecha_programada)
        creados["no_disponibles"] += len(notificar(
            equipo_gestion, Tipo.OT_NO_DISPONIBLE,
            f"{orden.codigo} ({programada:%d/%m}): {_nombre(asignacion.tecnico)} no estará disponible",
            "Reasigná la orden o cambiá la fecha.", _url_ot(orden),
            clave=f"no-disponible-{asignacion.pk}-{programada:%Y%m%d}",
        ))

    # Documentación vencida o por vencer: a su dueño.
    for documento in (
        DocumentoPersonal.objects.filter(
            is_active=True, vencimiento__isnull=False,
            vencimiento__lte=hoy + timedelta(days=DIAS_AVISO_DOCUMENTOS),
        ).select_related("usuario")
    ):
        verbo = "venció" if documento.vencimiento < hoy else "vence"
        creados["documentos"] += len(notificar(
            documento.usuario, Tipo.DOCUMENTO_VENCE,
            f"Tu {documento.get_tipo_display().lower()} {verbo} el {documento.vencimiento:%d/%m/%Y}",
            "Cargá la versión actualizada o avisá a gerencia.",
            reverse("perfil:datos"),
            clave=f"documento-{documento.pk}-{documento.vencimiento:%Y%m%d}",
        ))

    return creados
