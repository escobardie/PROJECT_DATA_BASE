"""
Resumen del equipo técnico para el inicio de gerencia y superadmin:
qué está haciendo cada técnico, su carga de OT, lo que espera una
aprobación o un rechazo, y el historial reciente.
"""

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

from django.db.models import Count, Exists, Max, OuterRef, Q
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from apps.common.choices import (
    EstadoAceptacionOTChoices,
    EstadoOrdenTrabajoChoices as EstadoOT,
    EstadoPresupuestoTelecomChoices,
)
from apps.instalacion.models import Instalacion
from apps.orden_trabajo.models import (
    OrdenTrabajo,
    OrdenTrabajoArchivo,
    OrdenTrabajoSeguimiento,
    OrdenTrabajoTecnico,
)
from apps.perfil.models import Perfil, SolicitudVacaciones
from apps.perfil.permisos import puede_gestionar_personal
from apps.perfil.licencias import de_licencia_hoy
from apps.perfil.vacaciones import de_vacaciones_hoy
from apps.usuarios.models import Usuario
from apps.usuarios.services.roles import ROL_TECNICOS

from .alertas import proyectos_esperando_respuesta

DIAS_HISTORIAL = 7
LIMITE_HISTORIAL = 15
POR_ESPERAR = (EstadoOT.PENDIENTE, EstadoOT.PROGRAMADA)


def ve_resumen_tecnicos(usuario) -> bool:
    return puede_gestionar_personal(usuario)


def _url(nombre, *args, query=""):
    try:
        return reverse(nombre, args=args) + query
    except NoReverseMatch:
        return ""


def tecnicos():
    return (
        Usuario.objects.filter(groups__name=ROL_TECNICOS, is_active=True)
        .exclude(perfil__estado=Perfil.Estado.BAJA)
        .select_related("perfil")
        .distinct()
        .order_by("first_name", "last_name")
    )


# ======================================================
# EQUIPO
# ======================================================

@dataclass
class FilaTecnico:
    tecnico: Usuario
    abiertas: int
    en_proceso: int
    pausadas: int
    atrasadas: int
    para_hoy: int
    finalizadas: int
    trabajando_en: OrdenTrabajo | None
    proxima: OrdenTrabajo | None
    ultimo_movimiento: datetime | None
    vacaciones: SolicitudVacaciones | None
    licencia: object = None

    @property
    def estado(self):
        """(clave, texto) de lo que está haciendo hoy."""
        if self.licencia:
            return "licencia", f"De licencia hasta el {self.licencia.fecha_hasta:%d/%m}"
        if self.vacaciones:
            return "vacaciones", f"De vacaciones hasta el {self.vacaciones.fecha_hasta:%d/%m}"
        if self.trabajando_en:
            return "trabajando", f"Trabajando en {self.trabajando_en.codigo}"
        if self.para_hoy:
            return "hoy", f"{self.para_hoy} OT para hoy"
        if self.abiertas or self.pausadas:
            return "asignado", "Con OT asignadas"
        return "libre", "Sin OT asignadas"

    @property
    def perfil(self):
        return getattr(self.tecnico, "perfil", None)


def resumen_equipo(hoy=None) -> list[FilaTecnico]:
    hoy = hoy or timezone.localdate()
    ahora = timezone.now()
    desde_finalizadas = timezone.make_aware(datetime.combine(hoy - timedelta(days=DIAS_HISTORIAL), time.min))
    # Rangos y no __date: __date necesita las zonas horarias de MySQL.
    inicio_hoy = timezone.make_aware(datetime.combine(hoy, time.min))

    asignada = Q(ordenes_trabajo_asignadas__is_active=True)
    estado = "ordenes_trabajo_asignadas__orden_trabajo__estado"
    programada = "ordenes_trabajo_asignadas__orden_trabajo__fecha_programada"

    lista = tecnicos().annotate(
        n_abiertas=Count("ordenes_trabajo_asignadas", filter=asignada & Q(**{f"{estado}__in": POR_ESPERAR}), distinct=True),
        n_en_proceso=Count("ordenes_trabajo_asignadas", filter=asignada & Q(**{estado: EstadoOT.EN_PROCESO}), distinct=True),
        n_pausadas=Count("ordenes_trabajo_asignadas", filter=asignada & Q(**{estado: EstadoOT.PAUSADA}), distinct=True),
        n_atrasadas=Count(
            "ordenes_trabajo_asignadas",
            filter=asignada & Q(**{f"{estado}__in": POR_ESPERAR, f"{programada}__lt": inicio_hoy}),
            distinct=True,
        ),
        n_hoy=Count(
            "ordenes_trabajo_asignadas",
            filter=asignada & Q(**{
                f"{estado}__in": POR_ESPERAR,
                f"{programada}__gte": inicio_hoy,
                f"{programada}__lt": inicio_hoy + timedelta(days=1),
            }),
            distinct=True,
        ),
        n_finalizadas=Count(
            "ordenes_trabajo_asignadas",
            filter=Q(**{
                estado: EstadoOT.FINALIZADA,
                "ordenes_trabajo_asignadas__orden_trabajo__fecha_finalizacion__gte": desde_finalizadas,
            }),
            distinct=True,
        ),
        ultimo_seguimiento=Max("seguimientos_ordenes_trabajo__fecha_seguimiento"),
    )

    filas = []
    for tecnico in lista:
        ot_activas = OrdenTrabajo.objects.filter(tecnicos__tecnico=tecnico, tecnicos__is_active=True)
        trabajando_en = ot_activas.filter(estado=EstadoOT.EN_PROCESO).order_by("fecha_inicio").first()
        proxima = (
            ot_activas.filter(estado__in=POR_ESPERAR, fecha_programada__gte=ahora)
            .order_by("fecha_programada").first()
        )
        movimientos = [tecnico.ultimo_seguimiento]
        hitos = OrdenTrabajo.objects.filter(
            Q(usuario_inicio=tecnico) | Q(usuario_finalizacion=tecnico)
        ).aggregate(inicio=Max("fecha_inicio"), fin=Max("fecha_finalizacion"))
        movimientos += [hitos["inicio"], hitos["fin"]]

        filas.append(FilaTecnico(
            tecnico=tecnico,
            abiertas=tecnico.n_abiertas,
            en_proceso=tecnico.n_en_proceso,
            pausadas=tecnico.n_pausadas,
            atrasadas=tecnico.n_atrasadas,
            para_hoy=tecnico.n_hoy,
            finalizadas=tecnico.n_finalizadas,
            trabajando_en=trabajando_en,
            proxima=proxima,
            ultimo_movimiento=max((m for m in movimientos if m), default=None),
            vacaciones=de_vacaciones_hoy(tecnico, hoy),
            licencia=de_licencia_hoy(tecnico, hoy),
        ))

    return filas


def totales_equipo(filas: list[FilaTecnico]) -> list[dict]:
    claves = [f.estado[0] for f in filas]
    return [
        {"titulo": "Técnicos", "valor": len(filas)},
        {"titulo": "Trabajando ahora", "valor": claves.count("trabajando")},
        {"titulo": "Con OT para hoy", "valor": sum(1 for f in filas if f.para_hoy)},
        {"titulo": "De vacaciones o licencia", "valor": claves.count("vacaciones") + claves.count("licencia")},
        {"titulo": "Sin OT asignadas", "valor": claves.count("libre"), "aviso": True},
        {"titulo": "OT atrasadas", "valor": sum(f.atrasadas for f in filas), "aviso": True},
    ]


# ======================================================
# PENDIENTES DE APROBAR O RECHAZAR
# ======================================================

@dataclass
class Pendiente:
    titulo: str
    cantidad: int
    url: str
    detalle: list[str] = field(default_factory=list)

    @property
    def mas(self):
        return max(self.cantidad - len(self.detalle), 0)


def pendientes_de_respuesta(usuario) -> list[Pendiente]:
    """Lo que espera que gerencia apruebe, rechace o registre una respuesta."""

    resultado = []

    vacaciones = (
        SolicitudVacaciones.objects.filter(estado=SolicitudVacaciones.Estado.PENDIENTE)
        .select_related("usuario").order_by("fecha_desde")
    )
    if vacaciones:
        resultado.append(Pendiente(
            "Vacaciones para aprobar o rechazar",
            len(vacaciones),
            _url("personal:lista"),
            [
                f"{s.usuario.get_full_name() or s.usuario.email}: "
                f"{s.fecha_desde:%d/%m} al {s.fecha_hasta:%d/%m} ({s.dias} días)"
                for s in vacaciones[:3]
            ],
        ))

    from apps.perfil.models import Licencia

    licencias = list(
        Licencia.objects.filter(estado=Licencia.Estado.PENDIENTE)
        .select_related("usuario").order_by("fecha_desde")[:50]
    )
    if licencias:
        resultado.append(Pendiente(
            "Licencias para aprobar o rechazar",
            len(licencias),
            _url("personal:lista"),
            [
                f"{l.usuario.get_full_name() or l.usuario.email}: {l.get_tipo_display().lower()}, "
                f"{l.fecha_desde:%d/%m} al {l.fecha_hasta:%d/%m}"
                + (" (falta certificado)" if l.falta_certificado else "")
                for l in licencias[:3]
            ],
        ))

    ot_sin_respuesta = (
        OrdenTrabajo.objects.filter(
            fecha_envio_cliente__isnull=False,
            estado_aceptacion=EstadoAceptacionOTChoices.PENDIENTE,
        )
        .exclude(estado=EstadoOT.CANCELADA)
        .order_by("fecha_envio_cliente")
    )
    if ot_sin_respuesta:
        resultado.append(Pendiente(
            "OT enviadas, esperando respuesta del cliente",
            len(ot_sin_respuesta),
            _url("portal:ot_lista", query="?alerta=esperando_respuesta"),
            [f"{ot.codigo} – {ot.titulo} (enviada el {ot.fecha_envio_cliente:%d/%m})" for ot in ot_sin_respuesta[:3]],
        ))

    proyectos = list(proyectos_esperando_respuesta(usuario).order_by("fecha_envio_cliente")[:50])
    if proyectos:
        resultado.append(Pendiente(
            "Proyectos esperando respuesta del cliente",
            len(proyectos),
            _url("portal:proyecto_lista", query="?alerta=esperando_respuesta"),
            [f"{p.codigo} – {p.nombre}" for p in proyectos[:3]],
        ))

    from apps.perfil.disponibilidad import asignaciones_no_disponibles

    cruces = list(asignaciones_no_disponibles()[:50])
    if cruces:
        resultado.insert(0, Pendiente(
            "OT asignadas a técnicos que no estarán disponibles",
            len(cruces),
            _url("portal:agenda"),
            [
                f"{a.orden_trabajo.codigo} ({timezone.localtime(a.orden_trabajo.fecha_programada):%d/%m}): "
                f"{a.tecnico.get_full_name() or a.tecnico.email}"
                for a in cruces[:3]
            ],
        ))

    from apps.telecom.models import PresupuestoTelecom

    telecom = PresupuestoTelecom.objects.filter(estado=EstadoPresupuestoTelecomChoices.ENVIADO)
    if telecom:
        resultado.append(Pendiente(
            "Presupuestos Telecom enviados sin respuesta",
            len(telecom),
            _url("admin:telecom_presupuestotelecom_changelist", query="?estado__exact=ENVIADO"),
            [str(p.codigo) for p in telecom[:3]],
        ))

    return resultado


# ======================================================
# HISTORIAL RECIENTE
# ======================================================

@dataclass
class Movimiento:
    fecha: datetime
    tecnico: Usuario
    texto: str
    url: str = ""


def historial_tecnicos(hoy=None) -> list[Movimiento]:
    hoy = hoy or timezone.localdate()
    desde = timezone.make_aware(datetime.combine(hoy - timedelta(days=DIAS_HISTORIAL), time.min))
    equipo = list(tecnicos())
    movimientos = []

    def ot_url(pk):
        return _url("portal:ot_detalle", pk)

    for campo_usuario, campo_fecha, verbo in (
        ("usuario_inicio", "fecha_inicio", "Inició"),
        ("usuario_finalizacion", "fecha_finalizacion", "Finalizó"),
    ):
        consulta = (
            OrdenTrabajo.objects.filter(**{f"{campo_usuario}__in": equipo, f"{campo_fecha}__gte": desde})
            .select_related(campo_usuario).order_by(f"-{campo_fecha}")[:LIMITE_HISTORIAL]
        )
        for ot in consulta:
            movimientos.append(Movimiento(
                getattr(ot, campo_fecha), getattr(ot, campo_usuario),
                f"{verbo} la OT {ot.codigo} – {ot.titulo}", ot_url(ot.pk),
            ))

    for s in (
        OrdenTrabajoSeguimiento.objects.filter(usuario__in=equipo, fecha_seguimiento__gte=desde)
        .select_related("usuario", "orden_trabajo").order_by("-fecha_seguimiento")[:LIMITE_HISTORIAL]
    ):
        movimientos.append(Movimiento(
            s.fecha_seguimiento, s.usuario,
            f"Seguimiento en {s.orden_trabajo.codigo}: {s.comentario[:90]}", ot_url(s.orden_trabajo_id),
        ))

    for a in (
        OrdenTrabajoArchivo.objects.filter(usuario__in=equipo, created_at__gte=desde)
        .select_related("usuario", "orden_trabajo").order_by("-created_at")[:LIMITE_HISTORIAL]
    ):
        movimientos.append(Movimiento(
            a.created_at, a.usuario, f"Subió un archivo a {a.orden_trabajo.codigo}", ot_url(a.orden_trabajo_id),
        ))

    for i in (
        Instalacion.objects.filter(usuario_conformidad__in=equipo, fecha_conformidad__gte=desde)
        .select_related("usuario_conformidad").order_by("-fecha_conformidad")[:LIMITE_HISTORIAL]
    ):
        movimientos.append(Movimiento(
            i.fecha_conformidad, i.usuario_conformidad,
            f"Registró la conformidad de la instalación {i.codigo}", _url("portal:instalacion_detalle", i.pk),
        ))

    movimientos.sort(key=lambda m: m.fecha, reverse=True)
    return movimientos[:LIMITE_HISTORIAL]


# ======================================================
# INICIO DEL TÉCNICO: SUS VACACIONES Y SUS PENDIENTES
# ======================================================

DIAS_PROXIMAS = 7
DIAS_AVISO_DOCUMENTOS = 30
DIAS_RESPUESTAS = 15


def ve_inicio_tecnico(usuario) -> bool:
    from apps.usuarios.services.roles import es_tecnico

    return es_tecnico(usuario)


@dataclass
class MisVacaciones:
    resumen: object
    actuales: SolicitudVacaciones | None
    proximas: list
    pedidas: list
    respondidas: list   # rechazadas o asignadas hace poco

    @property
    def dias_para_las_proximas(self):
        if not self.proximas:
            return None
        return (self.proximas[0].fecha_desde - timezone.localdate()).days


def mis_vacaciones(usuario, hoy=None) -> MisVacaciones:
    from apps.perfil.vacaciones import resumen

    hoy = hoy or timezone.localdate()
    propias = SolicitudVacaciones.objects.filter(usuario=usuario)
    estado = SolicitudVacaciones.Estado

    actuales = de_vacaciones_hoy(usuario, hoy)
    proximas = list(propias.filter(estado=estado.APROBADA, fecha_desde__gt=hoy).order_by("fecha_desde")[:3])
    # Las que ya se muestran como actuales o próximas no se repiten.
    ya_mostradas = [s.pk for s in [actuales, *proximas] if s]

    return MisVacaciones(
        resumen=resumen(usuario),
        actuales=actuales,
        proximas=proximas,
        pedidas=list(propias.filter(estado=estado.PENDIENTE).order_by("fecha_desde")),
        respondidas=list(
            propias.filter(
                estado__in=(estado.APROBADA, estado.RECHAZADA),
                fecha_respuesta__gte=timezone.now() - timedelta(days=DIAS_RESPUESTAS),
            )
            .exclude(pk__in=ya_mostradas)
            .exclude(solicitada_por=usuario, respondida_por=usuario)
            .order_by("-fecha_respuesta")[:3]
        ),
    )


def mis_pendientes(usuario, hoy=None) -> list[Pendiente]:
    """Lo que el técnico tiene por hacer o atender, además de lo de hoy."""

    from apps.perfil.models import DocumentoPersonal
    from apps.usuarios.services.querysets import filtrar_ordenes_trabajo

    hoy = hoy or timezone.localdate()
    inicio_hoy = timezone.make_aware(datetime.combine(hoy, time.min))
    manana = inicio_hoy + timedelta(days=1)
    mias = filtrar_ordenes_trabajo(usuario, OrdenTrabajo.objects.all()).filter(
        tecnicos__tecnico=usuario, tecnicos__is_active=True,
    ).distinct()
    lista = "portal:ot_lista"
    resultado = []

    def agregar(titulo, consulta, url, detalle):
        consulta = list(consulta[:50])
        if consulta:
            resultado.append(Pendiente(titulo, len(consulta), url, [detalle(x) for x in consulta[:3]]))

    agregar(
        "OT atrasadas",
        mias.filter(estado__in=POR_ESPERAR, fecha_programada__lt=inicio_hoy).order_by("fecha_programada"),
        _url(lista, query="?alerta=atrasadas"),
        lambda ot: f"{ot.codigo} – {ot.titulo} (era el {timezone.localtime(ot.fecha_programada):%d/%m})",
    )
    agregar(
        "OT en curso sin seguimiento de hoy",
        mias.filter(estado=EstadoOT.EN_PROCESO)
        .exclude(Exists(OrdenTrabajoSeguimiento.objects.filter(
            orden_trabajo=OuterRef("pk"), is_active=True, fecha_seguimiento__gte=inicio_hoy,
        )))
        .order_by("fecha_inicio"),
        _url(lista, query=f"?estado={EstadoOT.EN_PROCESO}"),
        lambda ot: f"{ot.codigo} – {ot.titulo}",
    )
    agregar(
        "OT pausadas para retomar",
        mias.filter(estado=EstadoOT.PAUSADA).order_by("fecha_programada"),
        _url(lista, query=f"?estado={EstadoOT.PAUSADA}"),
        lambda ot: f"{ot.codigo} – {ot.titulo}",
    )
    agregar(
        f"Próximas OT (siguientes {DIAS_PROXIMAS} días)",
        mias.filter(
            estado__in=POR_ESPERAR,
            fecha_programada__gte=manana,
            fecha_programada__lt=manana + timedelta(days=DIAS_PROXIMAS),
        ).order_by("fecha_programada"),
        _url("portal:agenda"),
        lambda ot: f"{timezone.localtime(ot.fecha_programada):%d/%m %H:%M} · {ot.codigo} – {ot.titulo}",
    )
    agregar(
        "OT asignadas sin fecha",
        mias.filter(estado__in=POR_ESPERAR, fecha_programada__isnull=True).order_by("created_at"),
        _url(lista),
        lambda ot: f"{ot.codigo} – {ot.titulo}",
    )
    agregar(
        "Documentación vencida o por vencer",
        DocumentoPersonal.objects.filter(
            usuario=usuario, is_active=True,
            vencimiento__isnull=False, vencimiento__lte=hoy + timedelta(days=DIAS_AVISO_DOCUMENTOS),
        ).order_by("vencimiento"),
        _url("perfil:datos"),
        lambda d: f"{d.get_tipo_display()}: {'venció' if d.vencimiento < hoy else 'vence'} el {d.vencimiento:%d/%m/%Y}",
    )

    from apps.perfil.licencias import REGLAS
    from apps.perfil.models import Licencia

    con_certificado = [t for t, regla in REGLAS.items() if regla.certificado]
    agregar(
        "Licencias sin certificado",
        Licencia.objects.filter(
            usuario=usuario,
            estado__in=(Licencia.Estado.PENDIENTE, Licencia.Estado.APROBADA),
            tipo__in=con_certificado,
            certificado="",
        ).order_by("fecha_desde"),
        _url("perfil:licencias"),
        lambda l: f"{l.get_tipo_display()}: {l.fecha_desde:%d/%m} al {l.fecha_hasta:%d/%m}",
    )

    return resultado
