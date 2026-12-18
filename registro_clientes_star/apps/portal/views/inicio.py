from django.contrib.auth.views import LoginView, LogoutView
from django.views.generic import TemplateView

from apps.usuarios.services.roles import (
    ROL_AUDITORES,
    ROL_CREADORES_PROYECTO,
    ROL_GERENCIA,
    ROL_SUPERADMIN,
    ROL_TECNICOS,
    es_superadmin,
    obtener_nombres_grupos,
)

from ..mixins import PortalAccesoMixin
from ..alertas import resumen_alertas
from ..resumen import ordenes_para_hoy, resumen_inicio
from .. import tecnicos as resumen_tecnicos
from ..laboral import ficha_laboral
from .base import momento_programado


# Nombre visible de cada rol interno, en el orden en que
# se muestra cuando un usuario tiene más de uno.
NOMBRES_ROLES = {
    ROL_SUPERADMIN: "Superadministrador",
    ROL_GERENCIA: "Gerencia",
    ROL_AUDITORES: "Auditoría",
    ROL_CREADORES_PROYECTO: "Creación de proyectos",
    ROL_TECNICOS: "Técnico",
}


def nombres_roles(usuario) -> list[str]:
    grupos = obtener_nombres_grupos(usuario)

    if es_superadmin(usuario):
        grupos.add(ROL_SUPERADMIN)

    return [
        nombre
        for rol, nombre in NOMBRES_ROLES.items()
        if rol in grupos
    ]


class PortalLoginView(LoginView):
    """
    Ingreso al portal. El admin conserva su propio login.
    """

    template_name = "portal/login.html"
    redirect_authenticated_user = True


class PortalLogoutView(LogoutView):
    """
    Cierre de sesión (solo por POST, como exige Django).
    """

    next_page = "login"


class InicioView(PortalAccesoMixin, TemplateView):
    """
    Pantalla de inicio: resumen de lo abierto según el rol.
    """

    template_name = "portal/inicio.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user

        contexto["roles"] = nombres_roles(usuario)
        contexto["ficha"] = ficha_laboral(usuario)
        contexto["tarjetas"] = resumen_inicio(usuario)
        contexto["alertas"] = resumen_alertas(usuario)

        para_hoy = ordenes_para_hoy(usuario)
        if para_hoy is not None:
            for orden in para_hoy:
                orden.momento = momento_programado(orden.fecha_programada)
        contexto["para_hoy"] = para_hoy

        if resumen_tecnicos.ve_inicio_tecnico(usuario):
            contexto["mis_pendientes"] = resumen_tecnicos.mis_pendientes(usuario)

        if resumen_tecnicos.ve_resumen_tecnicos(usuario):
            equipo = resumen_tecnicos.resumen_equipo()
            contexto["equipo"] = equipo
            contexto["equipo_totales"] = resumen_tecnicos.totales_equipo(equipo)
            contexto["pendientes"] = resumen_tecnicos.pendientes_de_respuesta(usuario)
            contexto["historial"] = resumen_tecnicos.historial_tecnicos()
            contexto["dias_historial"] = resumen_tecnicos.DIAS_HISTORIAL

        return contexto
