"""Informes mensuales para gerencia: técnicos y ausencias para sueldos."""

from django.views.generic import TemplateView

from apps.perfil.permisos import puede_gestionar_personal

from .. import informes as inf
from ..exportar import respuesta_csv
from ..mixins import PortalAccesoMixin, respuesta_sin_acceso

INFORMES = (
    ("tecnicos", "Técnicos"),
    ("ausencias", "Ausencias para sueldos"),
)


class InformesView(PortalAccesoMixin, TemplateView):
    template_name = "portal/informes.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not puede_gestionar_personal(request.user):
            return respuesta_sin_acceso(request)
        return super().dispatch(request, *args, **kwargs)

    def informe(self):
        valor = self.request.GET.get("informe")
        return valor if valor in dict(INFORMES) else "tecnicos"

    def mes(self):
        return inf.Mes.desde_texto(self.request.GET.get("mes"))

    def get(self, request, *args, **kwargs):
        if request.GET.get("exportar") == "csv":
            mes, informe = self.mes(), self.informe()
            if informe == "ausencias":
                return respuesta_csv(f"ausencias-{mes.clave}", inf.COLUMNAS_AUSENCIAS, inf.ausencias_del_mes(mes))
            return respuesta_csv(f"tecnicos-{mes.clave}", inf.COLUMNAS_TECNICOS, inf.informe_tecnicos(mes))
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        mes, informe = self.mes(), self.informe()
        contexto.update(mes=mes, informe=informe, informes=INFORMES)
        if informe == "ausencias":
            ausencias = inf.ausencias_del_mes(mes)
            contexto.update(
                ausencias=ausencias,
                resumen=inf.resumen_por_empleado(ausencias),
                sin_certificado=sum(1 for a in ausencias if a.certificado is False),
            )
        else:
            filas = inf.informe_tecnicos(mes)
            contexto.update(filas=filas, total=inf.totales_tecnicos(filas))
        return contexto
