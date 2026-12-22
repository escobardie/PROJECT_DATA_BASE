"""
Menú del portal según el rol.

Cada entrada declara la URL y la función de permiso que decide
si se muestra. Las entradas cuya URL todavía no existe
(pantallas de etapas futuras) se omiten solas, así el menú
crece a medida que se agregan las vistas.
"""

from dataclasses import dataclass
from collections.abc import Callable

from django.urls import NoReverseMatch, reverse

from apps.usuarios.services.permisos import (
    puede_ver_instalaciones,
    puede_ver_ordenes_trabajo,
    puede_ver_proyectos,
)

from apps.perfil.permisos import puede_gestionar_personal

from .reglas import (
    puede_consultar_catalogo,
    puede_consultar_clientes,
    puede_consultar_sucursales,
    puede_consultar_telecom,
    puede_ver_agenda_obras,
    puede_consultar_remitos,
)


def _siempre(usuario) -> bool:
    return True


def _accede_al_admin(usuario) -> bool:
    return bool(usuario.is_active and usuario.is_staff)


@dataclass(frozen=True)
class EntradaMenu:
    etiqueta: str
    nombre_url: str
    visible: Callable[[object], bool] = _siempre
    # Sale del portal (por ejemplo, al admin).
    externa: bool = False


ENTRADAS = (
    EntradaMenu("Inicio", "portal:inicio"),
    EntradaMenu(
        "Órdenes de trabajo",
        "portal:ot_lista",
        puede_ver_ordenes_trabajo,
    ),
    EntradaMenu(
        "Agenda",
        "portal:agenda",
        puede_ver_ordenes_trabajo,
    ),
    EntradaMenu(
        "Agenda de obras",
        "portal:agenda_obras",
        puede_ver_agenda_obras,
    ),
    EntradaMenu(
        "Instalaciones",
        "portal:instalacion_lista",
        puede_ver_instalaciones,
    ),
    EntradaMenu(
        "Proyectos",
        "portal:proyecto_lista",
        puede_ver_proyectos,
    ),
    EntradaMenu(
        "Telecom",
        "portal:telecom_lista",
        puede_consultar_telecom,
    ),
    EntradaMenu(
        "Remitos",
        "portal:remito_lista",
        puede_consultar_remitos,
    ),
    EntradaMenu(
        "Clientes",
        "portal:cliente_lista",
        puede_consultar_clientes,
    ),
    EntradaMenu(
        "Sucursales",
        "portal:sucursal_lista",
        puede_consultar_sucursales,
    ),
    EntradaMenu(
        "Catálogo",
        "portal:catalogo_lista",
        puede_consultar_catalogo,
    ),
    EntradaMenu(
        "Personal",
        "personal:lista",
        puede_gestionar_personal,
    ),
    EntradaMenu(
        "Informes",
        "portal:informes",
        puede_gestionar_personal,
    ),
    EntradaMenu(
        "Administración",
        "admin:index",
        _accede_al_admin,
        externa=True,
    ),
)


def entradas_menu(request) -> list[dict]:
    """
    Devuelve las entradas visibles para el usuario del request,
    marcando como activa la que corresponde a la URL actual.
    """

    usuario = request.user
    ruta_actual = request.path
    resultado = []

    for entrada in ENTRADAS:
        if not entrada.visible(usuario):
            continue

        try:
            url = reverse(entrada.nombre_url)
        except NoReverseMatch:
            # Pantalla de una etapa que todavía no se implementó.
            continue

        if entrada.nombre_url == "portal:inicio":
            coincide = ruta_actual == url
        else:
            coincide = not entrada.externa and ruta_actual.startswith(url)

        resultado.append(
            {
                "etiqueta": entrada.etiqueta,
                "url": url,
                "activa": False,
                "externa": entrada.externa,
                "_coincide": coincide,
            }
        )

    # Una sola activa: la de URL más larga que coincide
    # (/app/agenda/obras/ es "Agenda de obras", no "Agenda").
    candidatas = [e for e in resultado if e["_coincide"]]
    if candidatas:
        max(candidatas, key=lambda e: len(e["url"]))["activa"] = True
    for entrada in resultado:
        del entrada["_coincide"]

    return resultado
