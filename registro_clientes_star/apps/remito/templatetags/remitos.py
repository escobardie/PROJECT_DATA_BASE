"""
Botón «Generar remito» y listado de remitos en las fichas de
presupuesto Telecom y de proyecto (admin y portal).
"""

from django import template

from apps.remito.habilitacion import app_habilitada
from apps.remito.services.crear import admite_remito
from apps.remito.services.origen import tipo_de

register = template.Library()


@register.inclusion_tag("remito/boton_admin.html", takes_context=True)
def boton_generar_remito(context, origen):
    usuario = context["request"].user

    return {
        "mostrar": usuario.has_perm("remito.add_remito") and admite_remito(origen),
        "origen": origen,
        "tipo": tipo_de(origen),
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("remito/panel_portal.html", takes_context=True)
def panel_remitos(context, origen):
    from apps.portal.reglas import puede_consultar_remitos, puede_crear_remitos

    usuario = context["request"].user
    ver = puede_consultar_remitos(usuario)

    if ver and not app_habilitada():
        # Solo si quedó alguno cargado de antes.
        ver = origen.remitos.exists()

    return {
        "ver": ver,
        "generar": puede_crear_remitos(usuario) and admite_remito(origen),
        "remitos": origen.remitos.order_by("-pk") if ver else (),
        "origen": origen,
        "tipo": tipo_de(origen),
        "csrf_token": context.get("csrf_token"),
    }
