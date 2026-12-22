"""
URLs del portal, montadas en /app/ (ver core/urls.py).
"""

from django.urls import path

from . import views
from .views import app


app_name = "portal"

urlpatterns = [
    path("", views.InicioView.as_view(), name="inicio"),

    # Órdenes de trabajo
    path("ot/", views.OrdenTrabajoListaView.as_view(), name="ot_lista"),
    path("ot/<int:pk>/", views.OrdenTrabajoDetalleView.as_view(), name="ot_detalle"),
    path(
        "ot/<int:pk>/accion/<slug:accion>/",
        views.OrdenTrabajoAccionView.as_view(),
        name="ot_accion",
    ),
    path(
        "ot/<int:pk>/seguimiento/",
        views.SeguimientoCrearView.as_view(),
        name="ot_seguimiento",
    ),
    path("ot/<int:pk>/tecnicos/", views.TecnicoAsignarView.as_view(), name="ot_tecnico_asignar"),
    path(
        "ot/<int:pk>/tecnicos/<int:asignacion_pk>/principal/",
        views.TecnicoPrincipalView.as_view(),
        name="ot_tecnico_principal",
    ),
    path(
        "ot/<int:pk>/tecnicos/<int:asignacion_pk>/desasignar/",
        views.TecnicoDesasignarView.as_view(),
        name="ot_tecnico_desasignar",
    ),
    path("ot/<int:pk>/archivos/", views.ArchivoSubirView.as_view(), name="ot_archivo_subir"),
    path(
        "ot/<int:pk>/archivos/<int:archivo_pk>/",
        views.ArchivoDescargarView.as_view(),
        name="ot_archivo",
    ),
    path(
        "ot/<int:pk>/archivos/<int:archivo_pk>/retirar/",
        views.ArchivoRetirarView.as_view(),
        name="ot_archivo_retirar",
    ),

    # Agenda semanal
    path("agenda/", views.AgendaView.as_view(), name="agenda"),
    path("agenda/obras/", views.AgendaObrasView.as_view(), name="agenda_obras"),
    path("informes/", views.InformesView.as_view(), name="informes"),
    path("manifest.webmanifest", app.manifiesto, name="manifiesto"),
    path("sw.js", app.service_worker, name="service_worker"),
    path("sin-conexion/", app.sin_conexion, name="sin_conexion"),
    path("cache/", app.CacheView.as_view(), name="cache"),

    # Instalaciones
    path("instalaciones/", views.InstalacionListaView.as_view(), name="instalacion_lista"),
    path(
        "instalaciones/<int:pk>/",
        views.InstalacionDetalleView.as_view(),
        name="instalacion_detalle",
    ),
    path(
        "instalaciones/<int:pk>/accion/<slug:accion>/",
        views.InstalacionAccionView.as_view(),
        name="instalacion_accion",
    ),
    path(
        "instalaciones/<int:pk>/firma/",
        views.InstalacionFirmaView.as_view(),
        name="instalacion_firma",
    ),
    path(
        "instalaciones/<int:pk>/equipos/nuevo/",
        views.DispositivoInstaladoView.as_view(),
        name="instalacion_equipo_nuevo",
    ),
    path(
        "instalaciones/<int:pk>/equipos/<int:dispositivo_pk>/",
        views.DispositivoInstaladoView.as_view(),
        name="instalacion_equipo",
    ),

    # Proyectos
    path("proyectos/", views.ProyectoListaView.as_view(), name="proyecto_lista"),
    path("proyectos/nuevo/", views.ProyectoCrearView.as_view(), name="proyecto_nuevo"),
    path("proyectos/<int:pk>/", views.ProyectoDetalleView.as_view(), name="proyecto_detalle"),
    path(
        "proyectos/<int:pk>/editar/",
        views.ProyectoEditarView.as_view(),
        name="proyecto_editar",
    ),
    path(
        "proyectos/<int:pk>/accion/<slug:accion>/",
        views.ProyectoAccionView.as_view(),
        name="proyecto_accion",
    ),
    path(
        "proyectos/<int:pk>/items/nuevo/",
        views.DetalleProyectoView.as_view(),
        name="proyecto_item_nuevo",
    ),
    path(
        "proyectos/<int:pk>/items/<int:detalle_pk>/",
        views.DetalleProyectoView.as_view(),
        name="proyecto_item",
    ),
    path(
        "proyectos/<int:pk>/items/<int:detalle_pk>/quitar/",
        views.DetalleProyectoEliminarView.as_view(),
        name="proyecto_item_quitar",
    ),
    path(
        "proyectos/<int:pk>/archivos/",
        views.ProyectoArchivoSubirView.as_view(),
        name="proyecto_archivo_subir",
    ),
    path(
        "proyectos/<int:pk>/archivos/<int:archivo_pk>/",
        views.ProyectoArchivoView.as_view(),
        name="proyecto_archivo",
    ),
    path(
        "proyectos/<int:pk>/archivos/<int:archivo_pk>/retirar/",
        views.ProyectoArchivoRetirarView.as_view(),
        name="proyecto_archivo_retirar",
    ),
    path(
        "proyectos/<int:pk>/presupuesto.pdf",
        views.ProyectoPresupuestoView.as_view(),
        name="proyecto_presupuesto",
    ),

    # Sucursales y clientes
    # Datos maestros (los "Agregar" y "Modificar" del admin).
    path("sucursales/nueva/", views.SucursalCrearView.as_view(), name="sucursal_nueva"),
    path("sucursales/<int:pk>/editar/", views.SucursalEditarView.as_view(), name="sucursal_editar"),
    path("clientes/nuevo/", views.ClienteCrearView.as_view(), name="cliente_nuevo"),
    path("clientes/<int:pk>/editar/", views.ClienteEditarView.as_view(), name="cliente_editar"),
    path("catalogo/", views.CatalogoListaView.as_view(), name="catalogo_lista"),
    path("catalogo/nuevo/", views.ItemCatalogoCrearView.as_view(), name="item_catalogo_nuevo"),
    path("catalogo/<int:pk>/editar/", views.ItemCatalogoEditarView.as_view(), name="item_catalogo_editar"),
    path("catalogo/categorias/nueva/", views.CategoriaCatalogoCrearView.as_view(), name="categoria_catalogo_nueva"),
    path("sucursales/", views.SucursalListaView.as_view(), name="sucursal_lista"),
    path("sucursales/<int:pk>/", views.SucursalDetalleView.as_view(), name="sucursal_detalle"),
    path(
        "sucursales/<int:pk>/ot/nueva/",
        views.SucursalOrdenNuevaView.as_view(),
        name="sucursal_ot_nueva",
    ),
    path(
        "sucursales/<int:pk>/servicios/nuevo/",
        views.SucursalServicioNuevoView.as_view(),
        name="sucursal_servicio_nuevo",
    ),
    path(
        "sucursales/<int:pk>/equipos/nuevo/",
        views.SucursalEquipoNuevoView.as_view(),
        name="sucursal_equipo_nuevo",
    ),
    # Presupuestos Telecom
    path("telecom/", views.TelecomListaView.as_view(), name="telecom_lista"),
    path("telecom/nuevo/", views.TelecomCrearView.as_view(), name="telecom_nuevo"),
    path("telecom/<int:pk>/", views.TelecomDetalleView.as_view(), name="telecom_detalle"),
    path("telecom/<int:pk>/editar/", views.TelecomEditarView.as_view(), name="telecom_editar"),
    path("telecom/<int:pk>/presupuesto.pdf", views.TelecomPresupuestoPdfView.as_view(), name="telecom_pdf"),
    path(
        "telecom/<int:pk>/accion/<slug:accion>/",
        views.TelecomAccionView.as_view(),
        name="telecom_accion",
    ),
    path(
        "telecom/<int:pk>/lineas/<slug:bloque>/nueva/",
        views.LineaTelecomView.as_view(),
        name="telecom_linea_nueva",
    ),
    path(
        "telecom/<int:pk>/lineas/<int:linea_pk>/",
        views.LineaTelecomView.as_view(),
        name="telecom_linea",
    ),
    path(
        "telecom/<int:pk>/lineas/<int:linea_pk>/quitar/",
        views.LineaTelecomEliminarView.as_view(),
        name="telecom_linea_quitar",
    ),
    # Remitos
    path("remitos/", views.RemitoListaView.as_view(), name="remito_lista"),
    path("remitos/diseno/", views.RemitoDisenoView.as_view(), name="remito_diseno"),
    path("remitos/nuevo/", views.RemitoCrearView.as_view(), name="remito_nuevo"),
    path(
        "remitos/desde/<slug:tipo>/<int:origen_pk>/",
        views.RemitoDesdeView.as_view(),
        name="remito_desde",
    ),
    path("remitos/<int:pk>/", views.RemitoDetalleView.as_view(), name="remito_detalle"),
    path("remitos/<int:pk>/editar/", views.RemitoEditarView.as_view(), name="remito_editar"),
    path("remitos/<int:pk>/modificar/", views.RemitoModificarView.as_view(), name="remito_modificar"),
    path("remitos/<int:pk>/remito.pdf", views.RemitoPdfView.as_view(), name="remito_pdf"),
    path(
        "remitos/<int:pk>/accion/<slug:accion>/",
        views.RemitoAccionView.as_view(),
        name="remito_accion",
    ),
    path(
        "remitos/<int:pk>/seguimiento/",
        views.RemitoSeguimientoView.as_view(),
        name="remito_seguimiento",
    ),
    path("remitos/<int:pk>/items/nuevo/", views.RemitoItemView.as_view(), name="remito_item_nuevo"),
    path(
        "remitos/<int:pk>/items/<int:item_pk>/",
        views.RemitoItemView.as_view(),
        name="remito_item",
    ),
    path(
        "remitos/<int:pk>/items/<int:item_pk>/quitar/",
        views.RemitoItemEliminarView.as_view(),
        name="remito_item_quitar",
    ),

    path("clientes/", views.ClienteListaView.as_view(), name="cliente_lista"),
    path("clientes/<int:pk>/", views.ClienteDetalleView.as_view(), name="cliente_detalle"),
]
