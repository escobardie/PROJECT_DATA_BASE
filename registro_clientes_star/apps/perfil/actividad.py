"""
Actividad de un usuario en la plataforma.

No hay un registro único de acciones: se arma juntando lo que ya
guarda cada módulo (quién inició o finalizó una OT, quién envió un
presupuesto, seguimientos, archivos...), los cambios hechos desde
el admin y los ingresos al sistema.
"""

from dataclasses import dataclass
from datetime import datetime, time

from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

LIMITE_POR_FUENTE = 300

CATEGORIAS = (
    ("ingresos", "Ingresos"),
    ("ot", "Órdenes de trabajo"),
    ("proyectos", "Proyectos"),
    ("instalaciones", "Instalaciones"),
    ("archivos", "Archivos"),
    ("vacaciones", "Vacaciones"),
    ("licencias", "Licencias"),
    ("personal", "Documentación"),
    ("admin", "Administración"),
)


@dataclass
class Evento:
    fecha: datetime
    categoria: str
    texto: str
    url: str = ""

    @property
    def categoria_nombre(self):
        return dict(CATEGORIAS).get(self.categoria, self.categoria)


def _url(nombre, pk):
    try:
        return reverse(nombre, args=[pk])
    except NoReverseMatch:
        return ""


def _como_fecha_hora(valor):
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor if timezone.is_aware(valor) else timezone.make_aware(valor)
    return timezone.make_aware(datetime.combine(valor, time.min))


def _eventos_por_campo(modelo, campos, categoria, texto, url_nombre, usuario, select=()):
    """
    Un evento por registro donde ``usuario`` figura en el campo de
    usuario indicado. ``campos``: [(campo_usuario, campo_fecha, verbo)].
    """

    eventos = []
    for campo_usuario, campo_fecha, verbo in campos:
        consulta = (
            modelo.objects.filter(**{campo_usuario: usuario})
            .exclude(**{f"{campo_fecha}__isnull": True})
            .select_related(*select)
            .order_by(f"-{campo_fecha}")[:LIMITE_POR_FUENTE]
        )
        for obj in consulta:
            eventos.append(Evento(
                fecha=_como_fecha_hora(getattr(obj, campo_fecha)),
                categoria=categoria,
                texto=texto(verbo, obj),
                url=_url(url_nombre, obj.pk) if url_nombre else "",
            ))
    return eventos


def _ordenes_trabajo(usuario):
    from apps.orden_trabajo.models import OrdenTrabajo

    def texto(verbo, ot):
        return f"{verbo} la OT {ot.codigo} – {ot.titulo}"

    return _eventos_por_campo(OrdenTrabajo, (
        ("usuario_recepcion_solicitud", "fecha_recepcion_solicitud", "Recibió la solicitud de"),
        ("usuario_inicio", "fecha_inicio", "Inició"),
        ("usuario_finalizacion", "fecha_finalizacion", "Finalizó"),
        ("usuario_envio_cliente", "fecha_envio_cliente", "Envió al cliente"),
        ("usuario_aceptacion", "fecha_aceptacion", "Registró la respuesta del cliente de"),
        ("usuario_facturacion", "fecha_facturacion", "Registró la facturación de"),
        ("usuario_cobro", "fecha_cobro", "Registró el cobro de"),
        ("usuario_cancelacion", "fecha_cancelacion", "Canceló"),
    ), "ot", texto, "portal:ot_detalle", usuario)


def _tecnicos(usuario):
    from apps.orden_trabajo.models import OrdenTrabajoTecnico

    eventos = []
    asignaciones = (
        OrdenTrabajoTecnico.objects.filter(tecnico=usuario)
        .select_related("orden_trabajo")
        .order_by("-fecha_asignacion")[:LIMITE_POR_FUENTE]
    )
    for a in asignaciones:
        ot = a.orden_trabajo
        eventos.append(Evento(
            _como_fecha_hora(a.fecha_asignacion), "ot",
            f"Fue asignado a la OT {ot.codigo} – {ot.titulo}",
            _url("portal:ot_detalle", ot.pk),
        ))

    def texto(verbo, a):
        return f"{verbo} a {a.tecnico.get_full_name() or a.tecnico.email} en la OT {a.orden_trabajo.codigo}"

    for evento in _eventos_por_campo(OrdenTrabajoTecnico, (
        ("usuario_asignacion", "fecha_asignacion", "Asignó"),
        ("usuario_desasignacion", "fecha_desasignacion", "Quitó"),
    ), "ot", texto, None, usuario, select=("tecnico", "orden_trabajo")):
        eventos.append(evento)

    return eventos


def _seguimientos(usuario):
    from apps.orden_trabajo.models import OrdenTrabajoSeguimiento

    consulta = (
        OrdenTrabajoSeguimiento.objects.filter(usuario=usuario)
        .select_related("orden_trabajo")
        .order_by("-fecha_seguimiento")[:LIMITE_POR_FUENTE]
    )
    return [
        Evento(
            _como_fecha_hora(s.fecha_seguimiento), "ot",
            f"Cargó un seguimiento en la OT {s.orden_trabajo.codigo}: {s.comentario[:120]}",
            _url("portal:ot_detalle", s.orden_trabajo_id),
        )
        for s in consulta
    ]


def _proyectos(usuario):
    from apps.proyecto.models import Proyecto

    def texto(verbo, p):
        return f"{verbo} el proyecto {p.codigo} – {p.nombre}"

    return _eventos_por_campo(Proyecto, (
        ("creado_por", "created_at", "Creó"),
        ("usuario_recepcion_solicitud", "fecha_recepcion_solicitud", "Recibió la solicitud de"),
        ("usuario_envio_cliente", "fecha_envio_cliente", "Envió al cliente"),
        ("usuario_respuesta_cliente", "fecha_respuesta_cliente", "Registró la respuesta del cliente de"),
        ("usuario_cancelacion", "fecha_cancelacion", "Canceló"),
    ), "proyectos", texto, "portal:proyecto_detalle", usuario)


def _instalaciones(usuario):
    from apps.instalacion.models import Instalacion

    def texto(verbo, i):
        return f"{verbo} de la instalación {i.codigo}"

    return _eventos_por_campo(Instalacion, (
        ("usuario_conformidad", "fecha_conformidad", "Registró la conformidad"),
    ), "instalaciones", texto, "portal:instalacion_detalle", usuario)


def _archivos(usuario):
    from apps.orden_trabajo.models import OrdenTrabajoArchivo
    from apps.proyecto.models import ProyectoArchivo

    def texto_ot(verbo, a):
        return f"{verbo} un archivo en la OT {a.orden_trabajo.codigo}"

    def texto_proyecto(verbo, a):
        return f"{verbo} un archivo en el proyecto {a.proyecto.codigo}"

    eventos = _eventos_por_campo(OrdenTrabajoArchivo, (
        ("usuario", "created_at", "Subió"),
        ("usuario_retiro", "updated_at", "Retiró"),
    ), "archivos", texto_ot, None, usuario, select=("orden_trabajo",))
    eventos += _eventos_por_campo(ProyectoArchivo, (
        ("usuario", "created_at", "Subió"),
        ("usuario_retiro", "updated_at", "Retiró"),
    ), "archivos", texto_proyecto, None, usuario, select=("proyecto",))
    return eventos


def _presupuestos(usuario):
    from apps.common.models import ConfiguracionPresupuestoPDF

    consulta = (
        ConfiguracionPresupuestoPDF.objects.filter(actualizado_por=usuario)
        .select_related("content_type")
        .order_by("-updated_at")[:LIMITE_POR_FUENTE]
    )
    return [
        Evento(
            c.updated_at, "proyectos",
            f"Preparó el PDF del presupuesto ({c.content_type.name} {c.documento or c.object_id})",
        )
        for c in consulta
    ]


def _licencias(usuario):
    from .models import Licencia

    eventos = []
    for l in Licencia.objects.filter(usuario=usuario).order_by("-created_at")[:LIMITE_POR_FUENTE]:
        rango = f"{l.fecha_desde:%d/%m/%Y} al {l.fecha_hasta:%d/%m/%Y}"
        tipo = l.get_tipo_display().lower()
        if l.solicitada_por_id == usuario.pk:
            eventos.append(Evento(l.created_at, "licencias", f"Pidió licencia por {tipo} del {rango}"))
        if l.fecha_respuesta:
            eventos.append(Evento(
                l.fecha_respuesta, "licencias", f"Licencia por {tipo} del {rango}: {l.get_estado_display().lower()}",
            ))

    for l in (
        Licencia.objects.filter(respondida_por=usuario).exclude(usuario=usuario)
        .select_related("usuario").order_by("-fecha_respuesta")[:LIMITE_POR_FUENTE]
    ):
        eventos.append(Evento(
            l.fecha_respuesta, "licencias",
            f"Licencia de {l.usuario.get_full_name() or l.usuario.email} por {l.get_tipo_display().lower()} "
            f"({l.fecha_desde:%d/%m/%Y} al {l.fecha_hasta:%d/%m/%Y}): {l.get_estado_display().lower()}",
            _url("personal:licencias", l.usuario_id),
        ))
    return eventos


def _vacaciones(usuario):
    from .models import SolicitudVacaciones

    eventos = []
    propias = SolicitudVacaciones.objects.filter(usuario=usuario).order_by("-created_at")[:LIMITE_POR_FUENTE]
    for s in propias:
        rango = f"{s.fecha_desde:%d/%m/%Y} al {s.fecha_hasta:%d/%m/%Y} ({s.dias} días)"
        if s.solicitada_por_id == usuario.pk:
            eventos.append(Evento(s.created_at, "vacaciones", f"Pidió vacaciones del {rango}"))
        if s.fecha_respuesta:
            eventos.append(Evento(
                s.fecha_respuesta, "vacaciones",
                f"Vacaciones del {rango}: {s.get_estado_display().lower()}",
            ))

    respondidas = (
        SolicitudVacaciones.objects.filter(respondida_por=usuario)
        .exclude(usuario=usuario)
        .select_related("usuario")
        .order_by("-fecha_respuesta")[:LIMITE_POR_FUENTE]
    )
    for s in respondidas:
        eventos.append(Evento(
            s.fecha_respuesta, "vacaciones",
            f"Vacaciones de {s.usuario.get_full_name() or s.usuario.email} "
            f"({s.fecha_desde:%d/%m/%Y} al {s.fecha_hasta:%d/%m/%Y}): {s.get_estado_display().lower()}",
            _url("personal:vacaciones", s.usuario_id),
        ))
    return eventos


def _documentacion(usuario):
    from .models import DocumentoPersonal

    consulta = (
        DocumentoPersonal.objects.filter(cargado_por=usuario)
        .select_related("usuario")
        .order_by("-created_at")[:LIMITE_POR_FUENTE]
    )
    return [
        Evento(
            d.created_at, "personal",
            f"Cargó {d.get_tipo_display()} de {d.usuario.get_full_name() or d.usuario.email}",
        )
        for d in consulta
    ]


ACCIONES_ADMIN = {ADDITION: "Agregó", CHANGE: "Modificó", DELETION: "Eliminó"}


def _admin(usuario):
    consulta = (
        LogEntry.objects.filter(user=usuario)
        .select_related("content_type")
        .order_by("-action_time")[:LIMITE_POR_FUENTE]
    )
    return [
        Evento(
            e.action_time, "admin",
            f"{ACCIONES_ADMIN.get(e.action_flag, 'Cambió')} "
            f"{e.content_type.name if e.content_type else 'registro'}: {e.object_repr}",
        )
        for e in consulta
    ]


def _ingresos(usuario):
    from .models import RegistroIngreso

    consulta = RegistroIngreso.objects.filter(usuario=usuario)[:LIMITE_POR_FUENTE]
    return [Evento(i.fecha, "ingresos", "Ingresó al sistema") for i in consulta]


FUENTES = (
    _ingresos, _ordenes_trabajo, _tecnicos, _seguimientos, _proyectos, _instalaciones,
    _archivos, _presupuestos, _vacaciones, _licencias, _documentacion, _admin,
)


def actividad(usuario, categoria: str = "") -> list[Evento]:
    """Eventos del usuario, del más reciente al más antiguo."""

    eventos = []
    for fuente in FUENTES:
        eventos.extend(e for e in fuente(usuario) if e.fecha)

    if categoria:
        eventos = [e for e in eventos if e.categoria == categoria]

    eventos.sort(key=lambda e: e.fecha, reverse=True)
    return eventos
