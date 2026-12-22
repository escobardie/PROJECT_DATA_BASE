"""Presupuesto o proyecto del que puede salir un remito."""

from apps.proyecto.models import Proyecto
from apps.telecom.models import PresupuestoTelecom
from apps.usuarios.services.querysets import filtrar_proyectos


def tipo_de(origen) -> str:
    return "telecom" if isinstance(origen, PresupuestoTelecom) else "proyecto"


def buscar_origen(usuario, tipo, pk):
    """El documento, si existe y el usuario puede verlo; si no, None."""

    if tipo == "telecom" and usuario.has_perm("telecom.view_presupuestotelecom"):
        return PresupuestoTelecom.objects.filter(pk=pk).first()

    if tipo == "proyecto" and usuario.has_perm("proyecto.view_proyecto"):
        return filtrar_proyectos(usuario, Proyecto.objects.all()).filter(pk=pk).first()

    return None
