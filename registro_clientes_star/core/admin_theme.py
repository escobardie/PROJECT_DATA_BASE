"""
Configuración visual del panel administrativo (django-unfold).

El menú lateral se arma por módulos de negocio y se filtra
según los permisos de cada usuario: cada rol (interno,
técnico, cliente) ve únicamente lo que puede consultar.
"""

from django.templatetags.static import static
from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _

from apps.common.admin_layout import estatico_versionado

# ======================================================
# ESTRUCTURA DEL MENÚ LATERAL
# ======================================================
# (título del grupo, plegable, [(app_label, model_name, título, ícono)])
# Íconos: https://fonts.google.com/icons (Material Symbols)

MENU = (
    (
        _("Clientes"),
        False,
        (
            ("cuenta_cliente", "cuentacliente", _("Cuentas clientes"), "apartment"),
            ("cuenta_cliente", "sucursal", _("Sucursales"), "store"),
        ),
    ),
    (
        _("Operaciones"),
        False,
        (
            ("proyecto", "proyecto", _("Proyectos"), "folder_open"),
            ("orden_trabajo", "ordentrabajo", _("Órdenes de trabajo"), "assignment"),
            ("instalacion", "instalacion", _("Instalaciones"), "construction"),
            ("remito", "remito", _("Remitos"), "local_shipping"),
        ),
    ),
    (
        _("Comercial"),
        False,
        (
            ("telecom", "presupuestotelecom", _("Presupuestos telecom"), "request_quote"),
            ("common", "aclaracionpresupuesto", _("Aclaraciones de presupuesto"), "fact_check"),
            ("servicio", "serviciocontratado", _("Servicios contratados"), "handshake"),
            ("facturacion", "factura", _("Facturas"), "receipt_long"),
            ("facturacion", "pago", _("Pagos"), "payments"),
        ),
    ),
    (
        _("Catálogo"),
        True,
        (
            ("catalogo", "itemcatalogo", _("Ítems de catálogo"), "inventory_2"),
            ("catalogo", "categoriacatalogo", _("Categorías de catálogo"), "category"),
            ("servicio", "servicio", _("Servicios"), "design_services"),
            ("servicio", "categoriaservicio", _("Categorías de servicios"), "label"),
            ("servicio", "serviciosistema", _("Sistemas por servicio"), "hub"),
            ("sistema", "sistema", _("Sistemas"), "settings_input_component"),
            ("sistema", "categoriasistema", _("Categorías de sistemas"), "label"),
        ),
    ),
    (
        _("Dispositivos"),
        True,
        (
            ("dispositivo", "dispositivo", _("Dispositivos"), "devices"),
            ("dispositivo", "modelodispositivo", _("Modelos"), "memory"),
            ("dispositivo", "marca", _("Marcas"), "sell"),
            ("dispositivo", "tipodispositivo", _("Tipos"), "devices_other"),
        ),
    ),
    (
        _("Configuración telecom"),
        True,
        (
            ("telecom", "configuraciontelecom", _("Cliente Telecom"), "apartment"),
            ("telecom", "npatelecom", _("NPA"), "request_quote"),
            ("telecom", "conceptotelecom", _("Ítems de NPA"), "list_alt"),
            ("telecom", "zonatelecom", _("Zonas"), "map"),
            ("telecom", "recargotelecom", _("Recargos"), "trending_up"),
        ),
    ),
    (
        _("Registros detallados"),
        True,
        (
            ("proyecto", "proyectodetalle", _("Detalles de proyecto"), "list"),
            ("proyecto", "proyectoarchivo", _("Archivos de proyecto"), "attach_file"),
            ("orden_trabajo", "ordentrabajoseguimiento", _("Seguimientos de OT"), "timeline"),
            ("orden_trabajo", "ordentrabajotecnico", _("Técnicos de OT"), "engineering"),
            ("orden_trabajo", "ordentrabajoarchivo", _("Archivos de OT"), "attach_file"),
            ("instalacion", "instalaciondispositivo", _("Dispositivos instalados"), "router"),
            ("telecom", "detallepresupuestotelecom", _("Detalles presup. telecom"), "list"),
            ("facturacion", "detallefactura", _("Detalles de factura"), "list"),
            ("facturacion", "numeradorfactura", _("Numeradores de factura"), "pin"),
        ),
    ),
    (
        _("Personal"),
        True,
        (
            ("perfil", "perfil", _("Perfiles"), "badge"),
            ("perfil", "periodovacaciones", _("Períodos de vacaciones"), "beach_access"),
            ("perfil", "solicitudvacaciones", _("Solicitudes de vacaciones"), "event_available"),
            ("perfil", "licencia", _("Licencias"), "medical_information"),
            ("perfil", "documentopersonal", _("Documentación"), "folder_shared"),
            ("perfil", "registroingreso", _("Ingresos al sistema"), "login"),
        ),
    ),
    (
        _("Usuarios y roles"),
        True,
        (
            ("usuarios", "usuario", _("Usuarios"), "person"),
            ("auth", "group", _("Roles (grupos)"), "groups"),
        ),
    ),
)


def _changelist_url(app_label, model_name):
    try:
        return reverse(f"admin:{app_label}_{model_name}_changelist")
    except NoReverseMatch:
        return None


def sidebar_navigation(request):
    """
    Devuelve el menú lateral con sólo los modelos que el
    usuario actual puede ver. Los grupos vacíos se ocultan.
    """

    user = request.user
    navigation = [
        {
            "title": _("General"),
            "separator": False,
            "items": [
                {
                    "title": _("Inicio"),
                    "icon": "dashboard",
                    "link": reverse("admin:index"),
                },
            ],
        },
    ]

    for title, collapsible, entries in MENU:
        items = []
        for app_label, model_name, item_title, icon in entries:
            if not user.has_perm(f"{app_label}.view_{model_name}") and not user.has_perm(
                f"{app_label}.change_{model_name}"
            ):
                continue
            link = _changelist_url(app_label, model_name)
            if link:
                items.append({"title": item_title, "icon": icon, "link": link})

        if items:
            navigation.append(
                {
                    "title": title,
                    "separator": True,
                    "collapsible": collapsible,
                    "items": items,
                }
            )

    return navigation


# ======================================================
# CONFIGURACIÓN GENERAL DE UNFOLD
# ======================================================

UNFOLD = {
    "SITE_TITLE": "Registro Clientes Star",
    "SITE_HEADER": "Clientes Star",
    "SITE_SUBHEADER": _("Gestión de clientes y operaciones"),
    "SITE_SYMBOL": "hub",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "COLORS": {
        # Azul corporativo como color principal
        "primary": {
            "50": "oklch(97% .014 254.604)",
            "100": "oklch(93.2% .032 255.585)",
            "200": "oklch(88.2% .059 254.128)",
            "300": "oklch(80.9% .105 251.813)",
            "400": "oklch(70.7% .165 254.624)",
            "500": "oklch(62.3% .214 259.815)",
            "600": "oklch(54.6% .245 262.881)",
            "700": "oklch(48.8% .243 264.376)",
            "800": "oklch(42.4% .199 265.638)",
            "900": "oklch(37.9% .146 265.522)",
            "950": "oklch(28.2% .091 267.935)",
        },
    },
    # Compatibilidad de las plantillas propias (gestionar_*, botones extra)
    "STYLES": [
        lambda request: estatico_versionado("common/css/admin_legacy.css"),
        lambda request: estatico_versionado("common/css/planilla.css"),
    ],
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": sidebar_navigation,
    },
    "COMMAND": {
        "search_models": True,
    },
}
