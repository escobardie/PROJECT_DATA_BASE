"""
Sucursal 360: todo lo de una sucursal en una sola ficha
(proyectos, OT, instalaciones, equipos instalados y servicios
contratados), más la ficha del cliente con sus sucursales.

Hoy solo la ven los roles con acceso global (superadmin,
gerencia y auditoría), con las mismas reglas que el admin.
Cada bloque de la ficha pasa además por el permiso y el
alcance de su propio módulo.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import DetailView, ListView

from apps.common.choices import (
    EstadoDispositivoInstaladoChoices,
    EstadoServicioContratadoChoices,
    TipoClienteChoices,
    TipoOrdenTrabajoChoices,
)
from apps.cuenta_cliente.models import CuentaCliente, Sucursal
from apps.instalacion.models import Instalacion, InstalacionDispositivo
from apps.orden_trabajo.models import OrdenTrabajo
from apps.proyecto.models import Proyecto
from apps.servicio.models import ServicioContratado
from apps.orden_trabajo.services import programar_orden_trabajo
from apps.usuarios.permissions import puede_ver_cuenta_cliente, puede_ver_sucursal
from apps.usuarios.services.permisos import (
    puede_crear_ordenes_trabajo,
    puede_crear_proyectos,
    puede_ver_clientes,
    puede_ver_instalaciones,
    puede_ver_ordenes_trabajo,
    puede_ver_proyectos,
)
from apps.usuarios.services.querysets import (
    filtrar_cuentas_cliente,
    filtrar_dispositivos_instalados,
    filtrar_instalaciones,
    filtrar_ordenes_trabajo,
    filtrar_proyectos,
    filtrar_sucursales,
)

from ..forms import NuevaOrdenTrabajoForm, ServicioContratadoForm
from ..mixins import AlcanceQuerysetMixin, ObjetoAutorizadoMixin
from ..reglas import (
    ESTADOS_PROYECTO_CERRADOS,
    puede_consultar_clientes,
    puede_consultar_sucursales,
    puede_consultar_telecom,
    puede_crear_presupuesto_telecom,
    puede_editar_dispositivos_instalacion,
    solo_consulta_sucursales,
)
from .base import mensajes_de_error
from .ot import ESTADOS_ABIERTOS as ESTADOS_OT_ABIERTOS


# Cuántas OT recientes se muestran en la ficha; el resto,
# en el listado de OT filtrado por la sucursal.
OT_EN_FICHA = 10


def _conteos_sucursal(queryset):
    """OT abiertas y equipos instalados por sucursal."""

    return queryset.annotate(
        ot_abiertas=Count(
            "ordenes_trabajo",
            filter=Q(ordenes_trabajo__estado__in=ESTADOS_OT_ABIERTOS),
            distinct=True,
        ),
        equipos=Count(
            "ordenes_trabajo__instalacion__dispositivos",
            filter=Q(
                ordenes_trabajo__instalacion__dispositivos__estado=(
                    EstadoDispositivoInstaladoChoices.INSTALADO
                ),
            ),
            distinct=True,
        ),
    )


def puede_ver_servicios_contratados(usuario) -> bool:
    return bool(usuario.has_perm("servicio.view_serviciocontratado"))


def puede_crear_servicios_contratados(usuario) -> bool:
    return bool(usuario.has_perm("servicio.add_serviciocontratado"))


def instalaciones_con_equipos_editables(usuario, sucursal):
    """Instalaciones de la sucursal donde el usuario puede cargar equipos."""

    if not puede_ver_instalaciones(usuario):
        return Instalacion.objects.none()

    instalaciones = list(
        filtrar_instalaciones(
            usuario, Instalacion.objects.filter(orden_trabajo__sucursal=sucursal),
        ).select_related("orden_trabajo")
    )
    return Instalacion.objects.filter(
        pk__in=[i.pk for i in instalaciones if puede_editar_dispositivos_instalacion(usuario, i)],
    ).select_related("orden_trabajo").order_by("-created_at")


# ======================================================
# SUCURSALES
# ======================================================

class _SucursalMixin:
    model = Sucursal
    permiso_modulo = staticmethod(puede_consultar_sucursales)
    filtro_alcance = staticmethod(filtrar_sucursales)
    regla_ver = staticmethod(puede_ver_sucursal)


class SucursalListaView(_SucursalMixin, AlcanceQuerysetMixin, ListView):
    template_name = "portal/sucursal/lista.html"
    context_object_name = "sucursales"
    paginate_by = 30

    def get_queryset(self):
        queryset = super().get_queryset()

        if self.request.GET.get("inactivas") != "1":
            queryset = queryset.filter(is_active=True)

        busqueda = self.request.GET.get("q", "").strip()

        if busqueda:
            queryset = queryset.filter(
                Q(codigo__icontains=busqueda)
                | Q(nombre__icontains=busqueda)
                | Q(ciudad__icontains=busqueda)
                | Q(direccion__icontains=busqueda)
                | Q(cuenta_cliente__codigo__icontains=busqueda)
                | Q(cuenta_cliente__razon_social__icontains=busqueda)
                | Q(cuenta_cliente__nombre__icontains=busqueda)
                | Q(cuenta_cliente__apellido__icontains=busqueda)
            )

        return _conteos_sucursal(
            queryset
            .select_related("cuenta_cliente")
            .order_by("cuenta_cliente__razon_social", "cuenta_cliente__apellido", "nombre")
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["q"] = self.request.GET.get("q", "").strip()
        contexto["inactivas"] = self.request.GET.get("inactivas") == "1"
        return contexto


class SucursalDetalleView(_SucursalMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/sucursal/detalle.html"
    context_object_name = "sucursal"

    def get_queryset(self):
        return super().get_queryset().select_related("cuenta_cliente")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        sucursal = self.object

        if puede_ver_proyectos(usuario):
            contexto["proyectos"] = (
                filtrar_proyectos(usuario, Proyecto.objects.filter(sucursal=sucursal))
                .order_by("-fecha_creacion", "-created_at")
            )
            contexto["proyectos_en_curso"] = sum(
                1 for p in contexto["proyectos"] if p.estado not in ESTADOS_PROYECTO_CERRADOS
            )

        if puede_ver_ordenes_trabajo(usuario):
            ordenes = filtrar_ordenes_trabajo(
                usuario, OrdenTrabajo.objects.filter(sucursal=sucursal),
            )
            contexto["ordenes"] = ordenes.order_by("-created_at")[:OT_EN_FICHA]
            contexto["total_ordenes"] = ordenes.count()
            contexto["ot_abiertas"] = ordenes.filter(estado__in=ESTADOS_OT_ABIERTOS).count()

        if puede_ver_instalaciones(usuario):
            contexto["instalaciones"] = (
                filtrar_instalaciones(
                    usuario,
                    Instalacion.objects.filter(orden_trabajo__sucursal=sucursal),
                )
                .select_related("orden_trabajo")
                .order_by("-created_at")
            )

            equipos = (
                filtrar_dispositivos_instalados(
                    usuario,
                    InstalacionDispositivo.objects.filter(
                        instalacion__orden_trabajo__sucursal=sucursal,
                    ),
                )
                .select_related("dispositivo", "instalacion")
                .order_by("estado", "ubicacion", "codigo")
            )
            contexto["equipos"] = [
                e for e in equipos if e.estado == EstadoDispositivoInstaladoChoices.INSTALADO
            ]
            contexto["equipos_historicos"] = [
                e for e in equipos if e.estado != EstadoDispositivoInstaladoChoices.INSTALADO
            ]

        if puede_ver_servicios_contratados(usuario):
            contexto["servicios"] = (
                ServicioContratado.objects
                .filter(sucursal=sucursal)
                .select_related("servicio")
                .order_by("-fecha_alta")
            )

        if puede_consultar_telecom(usuario):
            from apps.telecom.models import ConfiguracionTelecom, PresupuestoTelecom

            presupuestos = (
                PresupuestoTelecom.objects.filter(sucursal=sucursal)
                .order_by("-fecha_solicitud", "-created_at")
            )
            cliente_telecom = ConfiguracionTelecom.cliente_id()
            es_de_telecom = cliente_telecom is None or sucursal.cuenta_cliente_id == cliente_telecom
            # Solo en sucursales de Telecom (o que ya tengan alguno).
            if es_de_telecom or presupuestos.exists():
                contexto["presupuestos_telecom"] = presupuestos[:OT_EN_FICHA]
                contexto["total_presupuestos_telecom"] = presupuestos.count()
                contexto["puede_crear_telecom"] = (
                    es_de_telecom and sucursal.is_active and puede_crear_presupuesto_telecom(usuario)
                )

        contexto["ver_cliente"] = puede_ver_cuenta_cliente(usuario, sucursal.cuenta_cliente)
        # El técnico solo consulta: sin botones de alta.
        altas = not solo_consulta_sucursales(usuario)
        contexto["puede_crear_ot"] = altas and puede_crear_ordenes_trabajo(usuario)
        contexto["puede_crear_proyecto"] = altas and puede_crear_proyectos(usuario)
        contexto["puede_crear_servicio"] = altas and puede_crear_servicios_contratados(usuario)
        contexto["instalaciones_para_equipos"] = (
            instalaciones_con_equipos_editables(usuario, sucursal) if altas else []
        )
        return contexto


# ======================================================
# ALTAS DESDE LA SUCURSAL
# ======================================================

class _AltaDesdeSucursalView(_SucursalMixin, ObjetoAutorizadoMixin, DetailView):
    """
    Formulario de alta que cuelga de una sucursal: la sucursal
    tiene que ser visible (alcance y regla) y el usuario tener
    el permiso de alta del módulo.
    """

    context_object_name = "sucursal"
    permiso_alta = None
    mensaje_sin_permiso = "Tu rol no puede hacer esta alta."

    def _preparar(self):
        self.object = self.get_object()

        if solo_consulta_sucursales(self.request.user) or not self.permiso_alta(self.request.user):
            messages.error(self.request, self.mensaje_sin_permiso)
            return redirect("portal:sucursal_detalle", pk=self.object.pk)

        return None

    def inicial(self) -> dict:
        return {}

    def crear_form(self, data=None):
        raise NotImplementedError

    def guardar(self, form):
        """Guarda y devuelve la respuesta (redirect) a la que ir."""
        raise NotImplementedError

    def get(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        return self.render_to_response(self.get_context_data(form=self.crear_form()))

    def post(self, request, *args, **kwargs):
        respuesta = self._preparar()
        if respuesta:
            return respuesta

        form = self.crear_form(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    return self.guardar(form)
            except ValidationError as exc:
                form.add_error(None, mensajes_de_error(exc))

        return self.render_to_response(self.get_context_data(form=form))


class SucursalOrdenNuevaView(_AltaDesdeSucursalView):
    """
    Nueva OT desde la ficha de la sucursal ("el cliente llama
    porque una cámara no anda"). El origen se elige entre sus
    servicios contratados e instalaciones; el modelo no admite
    una OT sin origen.

    Con ``?tipo=INSTALACION`` es el primer paso de una
    instalación nueva: la instalación se genera después
    desde la OT, como siempre.
    """

    template_name = "portal/sucursal/ot_form.html"
    permiso_alta = staticmethod(puede_crear_ordenes_trabajo)
    mensaje_sin_permiso = "Tu rol no puede crear órdenes de trabajo."

    def crear_form(self, data=None):
        inicial = {"responsable": self.request.user.pk}

        # Se puede llegar con el origen o el tipo elegidos.
        for campo in ("origen", "tipo"):
            valor = self.request.GET.get(campo)
            if valor:
                inicial[campo] = valor

        return NuevaOrdenTrabajoForm(data, initial=inicial, sucursal=self.object)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["para_instalacion"] = (
            self.request.GET.get("tipo") == TipoOrdenTrabajoChoices.INSTALACION
        )
        return contexto

    def guardar(self, form):
        orden = form.save()
        fecha = form.cleaned_data.get("fecha_programada")
        if fecha:
            programar_orden_trabajo(orden_trabajo=orden, fecha_programada=fecha)

        siguiente = (
            "Cuando esté lista, generá la instalación desde la orden."
            if orden.tipo == TipoOrdenTrabajoChoices.INSTALACION
            else "Asigná el técnico desde su ficha."
        )
        messages.success(self.request, f"Orden {orden.codigo} creada. {siguiente}")
        return redirect("portal:ot_detalle", pk=orden.pk)


class SucursalServicioNuevoView(_AltaDesdeSucursalView):
    template_name = "portal/sucursal/servicio_form.html"
    permiso_alta = staticmethod(puede_crear_servicios_contratados)
    mensaje_sin_permiso = "Tu rol no puede dar de alta servicios contratados."

    def crear_form(self, data=None):
        return ServicioContratadoForm(
            data,
            initial={"fecha_alta": timezone.localdate()},
            sucursal=self.object,
        )

    def guardar(self, form):
        servicio = form.save()
        messages.success(self.request, f"Servicio «{servicio.nombre_comercial}» dado de alta.")
        return redirect(
            reverse("portal:sucursal_detalle", args=[self.object.pk]) + "#servicios"
        )


class SucursalEquipoNuevoView(_SucursalMixin, ObjetoAutorizadoMixin, DetailView):
    """
    "Agregar equipo" de la ficha: los equipos viven dentro de una
    instalación, así que se elige cuál y se sigue en su formulario.
    """

    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        sucursal = self.get_object()
        valor = request.GET.get("instalacion", "")
        instalacion = None

        if valor.isdigit() and not solo_consulta_sucursales(request.user):
            instalacion = (
                instalaciones_con_equipos_editables(request.user, sucursal)
                .filter(pk=int(valor))
                .first()
            )

        if instalacion is None:
            messages.error(request, "Elegí una instalación de la sucursal en la que puedas cargar equipos.")
            return redirect(reverse("portal:sucursal_detalle", args=[sucursal.pk]) + "#equipos")

        return redirect("portal:instalacion_equipo_nuevo", pk=instalacion.pk)


# ======================================================
# CLIENTE
# ======================================================

def _conteos_cliente(queryset):
    """Sucursales activas, OT abiertas y proyectos en curso por cliente."""

    return queryset.annotate(
        sucursales_activas=Count(
            "sucursales",
            filter=Q(sucursales__is_active=True),
            distinct=True,
        ),
        ot_abiertas=Count(
            "sucursales__ordenes_trabajo",
            filter=Q(sucursales__ordenes_trabajo__estado__in=ESTADOS_OT_ABIERTOS),
            distinct=True,
        ),
        proyectos_en_curso=Count(
            "sucursales__proyectos",
            filter=~Q(sucursales__proyectos__estado__in=ESTADOS_PROYECTO_CERRADOS),
            distinct=True,
        ),
    )


class _ClienteMixin:
    model = CuentaCliente
    permiso_modulo = staticmethod(puede_consultar_clientes)
    filtro_alcance = staticmethod(filtrar_cuentas_cliente)
    regla_ver = staticmethod(puede_ver_cuenta_cliente)


class ClienteListaView(_ClienteMixin, AlcanceQuerysetMixin, ListView):
    template_name = "portal/cliente/lista.html"
    context_object_name = "clientes"
    paginate_by = 30

    ESTADOS = ("activos", "inactivos", "todos")

    def filtro_estado(self) -> str:
        valor = self.request.GET.get("estado", "activos")
        return valor if valor in self.ESTADOS else "activos"

    def filtro_tipo(self) -> str:
        valor = self.request.GET.get("tipo", "")
        return valor if valor in TipoClienteChoices.values else ""

    def get_queryset(self):
        queryset = super().get_queryset()

        estado = self.filtro_estado()
        if estado == "activos":
            queryset = queryset.filter(is_active=True)
        elif estado == "inactivos":
            queryset = queryset.filter(is_active=False)

        tipo = self.filtro_tipo()
        if tipo:
            queryset = queryset.filter(tipo_cliente=tipo)

        busqueda = self.request.GET.get("q", "").strip()
        if busqueda:
            # Lo mismo que busca el admin de cuentas cliente.
            queryset = queryset.filter(
                Q(codigo__icontains=busqueda)
                | Q(razon_social__icontains=busqueda)
                | Q(nombre__icontains=busqueda)
                | Q(apellido__icontains=busqueda)
                | Q(cuit__icontains=busqueda)
                | Q(dni__icontains=busqueda)
                | Q(telefono__icontains=busqueda)
                | Q(celular__icontains=busqueda)
                | Q(email__icontains=busqueda)
            )

        return _conteos_cliente(queryset).order_by("razon_social", "apellido", "nombre", "codigo")

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(
            {
                "q": self.request.GET.get("q", "").strip(),
                "estado": self.filtro_estado(),
                "tipo": self.filtro_tipo(),
                "tipos": TipoClienteChoices.choices,
            }
        )
        return contexto


class ClienteDetalleView(_ClienteMixin, ObjetoAutorizadoMixin, DetailView):
    template_name = "portal/sucursal/cliente.html"
    context_object_name = "cliente"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        cliente = self.object

        # Actividad de todas sus sucursales; cada número lleva
        # al listado filtrado por el cliente.
        resumen = []
        if puede_ver_proyectos(usuario):
            resumen.append(
                {
                    "titulo": "Proyectos en curso",
                    "total": filtrar_proyectos(
                        usuario, Proyecto.objects.filter(sucursal__cuenta_cliente=cliente)
                    ).exclude(estado__in=ESTADOS_PROYECTO_CERRADOS).count(),
                    "url": reverse("portal:proyecto_lista") + f"?cliente={cliente.pk}",
                }
            )
        if puede_ver_ordenes_trabajo(usuario):
            resumen.append(
                {
                    "titulo": "OT abiertas",
                    "total": filtrar_ordenes_trabajo(
                        usuario, OrdenTrabajo.objects.filter(sucursal__cuenta_cliente=cliente)
                    ).filter(estado__in=ESTADOS_OT_ABIERTOS).count(),
                    "url": reverse("portal:ot_lista") + f"?cliente={cliente.pk}",
                }
            )
        if puede_ver_servicios_contratados(usuario):
            resumen.append(
                {
                    "titulo": "Servicios activos",
                    "total": ServicioContratado.objects.filter(
                        sucursal__cuenta_cliente=cliente,
                        estado=EstadoServicioContratadoChoices.ACTIVO,
                    ).count(),
                    "url": "",
                }
            )
        if puede_consultar_telecom(usuario):
            from apps.telecom.models import PresupuestoTelecom

            abiertos = PresupuestoTelecom.objects.filter(
                sucursal__cuenta_cliente=cliente,
                estado__in=("BORRADOR", "ENVIADO", "APROBADO"),
            )
            # Solo para clientes que tienen presupuestos Telecom.
            if PresupuestoTelecom.objects.filter(sucursal__cuenta_cliente=cliente).exists():
                resumen.append(
                    {
                        "titulo": "Presupuestos Telecom abiertos",
                        "total": abiertos.count(),
                        "url": reverse("portal:telecom_lista") + f"?q={cliente.codigo}",
                    }
                )
        contexto["resumen"] = resumen

        if puede_consultar_sucursales(usuario):
            contexto["sucursales"] = _conteos_sucursal(
                filtrar_sucursales(usuario, self.object.sucursales.all()).order_by("nombre")
            )

        return contexto
