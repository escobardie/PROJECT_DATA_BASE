"""
Mixins de acceso del portal.

Reutilizan las tres capas de autorización que ya existen:

1. Permisos por modelo (``apps.usuarios.services.permisos``):
   deciden si el usuario puede entrar a un módulo.
2. Alcance por rol (``apps.usuarios.services.querysets``):
   todo listado pasa por la función ``filtrar_*`` del modelo.
3. Reglas por objeto (``apps.usuarios.permissions``):
   el detalle de un objeto exige su regla ``puede_ver_*``.

Las reglas y los filtros se declaran con ``staticmethod``
para que Python no los convierta en métodos de la vista::

    class OrdenTrabajoDetalleView(ObjetoAutorizadoMixin, DetailView):
        model = OrdenTrabajo
        permiso_modulo = staticmethod(puede_ver_ordenes_trabajo)
        filtro_alcance = staticmethod(filtrar_ordenes_trabajo)
        regla_ver = staticmethod(puede_ver_orden_trabajo)
"""

from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404
from django.shortcuts import redirect, render

from apps.usuarios.services.roles import es_usuario_interno

from .navegacion import entradas_menu


def puede_usar_portal(usuario) -> bool:
    """
    Indica si el usuario puede trabajar en el portal.

    Por ahora es solo para roles internos. Los usuarios
    externos (clientes y proveedores) siguen en el admin
    hasta que exista su portal.
    """

    return bool(
        usuario
        and usuario.is_authenticated
        and usuario.is_active
        and es_usuario_interno(usuario)
    )


def respuesta_sin_acceso(request, mensaje=None):
    """
    Página 403 con el diseño del portal.
    """

    return render(
        request,
        "portal/sin_acceso.html",
        {"mensaje": mensaje},
        status=403,
    )


class PortalAccesoMixin(AccessMixin):
    """
    Base de toda vista del portal.

    - Sin sesión: redirige al login (``LOGIN_URL``).
    - Usuario externo con acceso al admin: lo manda al admin,
      que es donde trabaja hoy.
    - Cualquier otro usuario sin rol interno: 403.

    Además agrega al contexto el menú según el rol.
    """

    def dispatch(self, request, *args, **kwargs):
        usuario = request.user

        if not usuario.is_authenticated:
            return self.handle_no_permission()

        if not puede_usar_portal(usuario):
            if usuario.is_active and usuario.is_staff:
                return redirect("admin:index")

            return respuesta_sin_acceso(request)

        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["menu"] = entradas_menu(self.request)
        return contexto


class PermisoModuloMixin(PortalAccesoMixin):
    """
    Exige un permiso de módulo, por ejemplo
    ``puede_ver_ordenes_trabajo`` de services/permisos.py.
    """

    permiso_modulo = None

    def tiene_permiso_modulo(self) -> bool:
        if self.permiso_modulo is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} debe definir permiso_modulo."
            )

        return bool(self.permiso_modulo(self.request.user))

    def dispatch(self, request, *args, **kwargs):
        # Primero se valida la sesión y el rol (PortalAccesoMixin);
        # el permiso del módulo se revisa después.
        if request.user.is_authenticated and puede_usar_portal(request.user):
            if not self.tiene_permiso_modulo():
                return respuesta_sin_acceso(request)

        return super().dispatch(request, *args, **kwargs)


class AlcanceQuerysetMixin(PermisoModuloMixin):
    """
    Limita el queryset a lo que el rol puede ver,
    con la misma función ``filtrar_*`` que usa el admin.
    """

    filtro_alcance = None

    def get_queryset(self):
        if self.filtro_alcance is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} debe definir filtro_alcance."
            )

        return self.filtro_alcance(
            self.request.user,
            super().get_queryset(),
        )


class ObjetoAutorizadoMixin(AlcanceQuerysetMixin):
    """
    Para vistas de detalle: además del alcance, el objeto
    tiene que pasar su regla ``puede_ver_*``.

    Si no la pasa se responde 404 (no 403), para no revelar
    que el registro existe.
    """

    regla_ver = None

    def get_object(self, queryset=None):
        objeto = super().get_object(queryset)

        if self.regla_ver is None:
            raise ImproperlyConfigured(
                f"{type(self).__name__} debe definir regla_ver."
            )

        if not self.regla_ver(self.request.user, objeto):
            raise Http404

        return objeto
