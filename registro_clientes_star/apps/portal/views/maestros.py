"""
Datos maestros en el portal: clientes, sucursales y catálogo.

Son los mismos botones "Agregar" y "Modificar" del admin,
con sus permisos de modelo (hoy los gestiona gerencia) y la
validación del modelo (``clean`` y restricciones únicas).
"""

from django.contrib import messages
from django.db.models import Q
from django.urls import reverse
from django.views.generic import CreateView, ListView, UpdateView

from apps.catalogo.models import CategoriaCatalogo, ItemCatalogo
from apps.common.choices import TipoItemCatalogoChoices
from apps.cuenta_cliente.models import CuentaCliente, Sucursal
from apps.usuarios.permissions import puede_ver_cuenta_cliente, puede_ver_sucursal
from apps.usuarios.services.permisos import puede_ver_costos_proyecto
from apps.usuarios.services.querysets import filtrar_cuentas_cliente, filtrar_sucursales

from ..forms import (
    CAMPOS_DOMICILIO,
    CategoriaCatalogoForm,
    CuentaClienteForm,
    ItemCatalogoForm,
    SucursalForm,
)
from ..mixins import ObjetoAutorizadoMixin, PermisoModuloMixin
from ..reglas import (
    puede_consultar_catalogo,
    puede_crear_categorias_catalogo,
    puede_crear_clientes,
    puede_crear_sucursales,
    puede_editar_clientes,
    puede_editar_sucursales,
    puede_gestionar_catalogo,
)


class _FormularioMaestroMixin:
    """Formulario común: título, botón, volver y mensaje."""

    template_name = "portal/maestros/form.html"
    titulo = ""
    boton = "Guardar"
    mensaje = "Datos guardados."

    def volver(self) -> tuple[str, str]:
        raise NotImplementedError

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        url, texto = self.volver()
        contexto.update(
            {
                "titulo": self.get_titulo(),
                "boton": self.boton,
                "volver_url": url,
                "volver_texto": texto,
            }
        )
        return contexto

    def get_titulo(self):
        return self.titulo

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        messages.success(self.request, self.mensaje.format(objeto=self.object))
        return respuesta


# ======================================================
# CLIENTES
# ======================================================

class ClienteCrearView(PermisoModuloMixin, _FormularioMaestroMixin, CreateView):
    model = CuentaCliente
    form_class = CuentaClienteForm
    permiso_modulo = staticmethod(puede_crear_clientes)
    titulo = "Nuevo cliente"
    boton = "Crear cliente"
    mensaje = "Cliente {objeto.codigo} creado. Ahora cargá su primera sucursal."

    def volver(self):
        return reverse("portal:sucursal_lista"), "Sucursales"

    def get_success_url(self):
        return reverse("portal:sucursal_nueva") + f"?cliente={self.object.pk}"


class ClienteEditarView(ObjetoAutorizadoMixin, _FormularioMaestroMixin, UpdateView):
    model = CuentaCliente
    form_class = CuentaClienteForm
    permiso_modulo = staticmethod(puede_editar_clientes)
    filtro_alcance = staticmethod(filtrar_cuentas_cliente)
    regla_ver = staticmethod(puede_ver_cuenta_cliente)
    mensaje = "Cliente {objeto.codigo} actualizado."

    def get_titulo(self):
        return f"Editar {self.object}"

    def volver(self):
        return reverse("portal:cliente_detalle", args=[self.object.pk]), str(self.object)

    def get_success_url(self):
        return reverse("portal:cliente_detalle", args=[self.object.pk])


# ======================================================
# SUCURSALES
# ======================================================

class SucursalCrearView(PermisoModuloMixin, _FormularioMaestroMixin, CreateView):
    model = Sucursal
    form_class = SucursalForm
    permiso_modulo = staticmethod(puede_crear_sucursales)
    titulo = "Nueva sucursal"
    boton = "Crear sucursal"
    mensaje = "Sucursal {objeto.nombre} creada."

    def cliente_elegido(self):
        valor = self.request.GET.get("cliente", "")
        if not valor.isdigit():
            return None
        return filtrar_cuentas_cliente(
            self.request.user, CuentaCliente.objects.filter(pk=int(valor)),
        ).first()

    def get_initial(self):
        inicial = super().get_initial()
        cliente = self.cliente_elegido()
        if cliente:
            inicial["cuenta_cliente"] = cliente.pk
            # Se parte del domicilio del cliente; la primera
            # sucursal suele ser la casa central.
            if not cliente.sucursales.exists():
                inicial["nombre"] = "Casa central"
            for campo in CAMPOS_DOMICILIO:
                inicial[campo] = getattr(cliente, campo)
        return inicial

    def volver(self):
        cliente = self.cliente_elegido()
        if cliente:
            return reverse("portal:cliente_detalle", args=[cliente.pk]), str(cliente)
        return reverse("portal:sucursal_lista"), "Sucursales"

    def get_success_url(self):
        return reverse("portal:sucursal_detalle", args=[self.object.pk])


class SucursalEditarView(ObjetoAutorizadoMixin, _FormularioMaestroMixin, UpdateView):
    model = Sucursal
    form_class = SucursalForm
    permiso_modulo = staticmethod(puede_editar_sucursales)
    filtro_alcance = staticmethod(filtrar_sucursales)
    regla_ver = staticmethod(puede_ver_sucursal)
    mensaje = "Sucursal {objeto.nombre} actualizada."

    def get_titulo(self):
        return f"Editar {self.object.nombre}"

    def volver(self):
        return reverse("portal:sucursal_detalle", args=[self.object.pk]), self.object.nombre

    def get_success_url(self):
        return reverse("portal:sucursal_detalle", args=[self.object.pk])


# ======================================================
# CATÁLOGO
# ======================================================

class CatalogoListaView(PermisoModuloMixin, ListView):
    template_name = "portal/maestros/catalogo.html"
    context_object_name = "items"
    permiso_modulo = staticmethod(puede_consultar_catalogo)
    paginate_by = 50

    def get_queryset(self):
        items = ItemCatalogo.objects.select_related("categoria").order_by(
            "categoria__orden", "categoria__nombre", "orden", "nombre",
        )
        parametros = self.request.GET

        if not parametros.get("inactivos"):
            items = items.filter(is_active=True)

        q = parametros.get("q", "").strip()
        if q:
            items = items.filter(
                Q(nombre__icontains=q)
                | Q(codigo__icontains=q)
                | Q(descripcion__icontains=q)
                | Q(categoria__nombre__icontains=q)
            )

        categoria = parametros.get("categoria", "")
        if categoria.isdigit():
            items = items.filter(categoria_id=int(categoria))

        tipo = parametros.get("tipo", "")
        if tipo in TipoItemCatalogoChoices.values:
            items = items.filter(tipo=tipo)

        return items

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        usuario = self.request.user
        parametros = self.request.GET
        contexto.update(
            {
                "q": parametros.get("q", ""),
                "categoria_elegida": parametros.get("categoria", ""),
                "tipo_elegido": parametros.get("tipo", ""),
                "inactivos": bool(parametros.get("inactivos")),
                "categorias": CategoriaCatalogo.objects.filter(is_active=True).order_by("orden", "nombre"),
                "tipos": TipoItemCatalogoChoices.choices,
                # Costos y precios: misma regla que en los proyectos.
                "ver_importes": puede_ver_costos_proyecto(usuario),
                "puede_gestionar": puede_gestionar_catalogo(usuario),
                "puede_crear_categoria": puede_crear_categorias_catalogo(usuario),
            }
        )
        return contexto


class ItemCatalogoCrearView(PermisoModuloMixin, _FormularioMaestroMixin, CreateView):
    model = ItemCatalogo
    form_class = ItemCatalogoForm
    permiso_modulo = staticmethod(puede_gestionar_catalogo)
    titulo = "Nuevo ítem del catálogo"
    boton = "Crear ítem"
    mensaje = "Ítem {objeto.codigo} · {objeto.nombre} creado."

    def get_initial(self):
        inicial = super().get_initial()
        categoria = self.request.GET.get("categoria", "")
        if categoria.isdigit():
            inicial["categoria"] = int(categoria)
        return inicial

    def volver(self):
        return reverse("portal:catalogo_lista"), "Catálogo"

    def get_success_url(self):
        return reverse("portal:catalogo_lista") + f"?q={self.object.codigo}"


class ItemCatalogoEditarView(PermisoModuloMixin, _FormularioMaestroMixin, UpdateView):
    model = ItemCatalogo
    form_class = ItemCatalogoForm
    permiso_modulo = staticmethod(puede_gestionar_catalogo)
    mensaje = "Ítem {objeto.codigo} actualizado."

    def get_titulo(self):
        return f"Editar {self.object.codigo} · {self.object.nombre}"

    def volver(self):
        return reverse("portal:catalogo_lista"), "Catálogo"

    def get_success_url(self):
        return reverse("portal:catalogo_lista") + f"?q={self.object.codigo}"


class CategoriaCatalogoCrearView(PermisoModuloMixin, _FormularioMaestroMixin, CreateView):
    model = CategoriaCatalogo
    form_class = CategoriaCatalogoForm
    permiso_modulo = staticmethod(puede_crear_categorias_catalogo)
    titulo = "Nueva categoría del catálogo"
    boton = "Crear categoría"
    mensaje = "Categoría {objeto.nombre} creada. Ya podés cargarle ítems."

    def volver(self):
        return reverse("portal:catalogo_lista"), "Catálogo"

    def get_success_url(self):
        return reverse("portal:item_catalogo_nuevo") + f"?categoria={self.object.pk}"
