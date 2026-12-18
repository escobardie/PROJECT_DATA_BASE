"""
Piezas comunes de las vistas del portal.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect
from django.utils import timezone
from django.views import View
from django.views.generic.detail import SingleObjectMixin

from ..exportar import puede_exportar, respuesta_csv
from ..mixins import ObjetoAutorizadoMixin, respuesta_sin_acceso


def mensajes_de_error(exc: ValidationError) -> str:
    return " ".join(str(mensaje) for mensaje in exc.messages)


def errores_de_formulario(form) -> str:
    return " ".join(
        f"{form.fields[campo].label}: {' '.join(errores)}"
        if campo in form.fields
        else " ".join(errores)
        for campo, errores in form.errors.items()
    )


def ejecutar_accion(request, objeto, accion) -> bool:
    """
    Regla → formulario → servicio → mensaje.

    Devuelve True si la acción se ejecutó.
    """

    if not accion.regla(request.user, objeto):
        messages.error(
            request,
            f"No se puede «{accion.etiqueta.lower()}» en el estado actual.",
        )
        return False

    datos = {}

    if accion.formulario:
        form = accion.formulario(request.POST, prefix=accion.clave)

        if not form.is_valid():
            messages.error(request, errores_de_formulario(form))
            return False

        datos = form.cleaned_data

    try:
        accion.ejecutar(request.user, objeto, datos)
    except ValidationError as exc:
        messages.error(request, mensajes_de_error(exc))
        return False

    messages.success(request, accion.mensaje)
    return True


class ObjetoPostView(ObjetoAutorizadoMixin, SingleObjectMixin, View):
    """
    Vista que solo recibe POST sobre un objeto autorizado
    y vuelve a su detalle (patrón POST → redirect → GET).
    """

    http_method_names = ["post"]
    url_detalle = None  # nombre de la URL del detalle

    def redirigir(self):
        return redirect(self.url_detalle, pk=self.object.pk)


class AccionView(ObjetoPostView):
    """
    Ejecuta una acción del registro (ver apps/portal/acciones.py).
    """

    registro = None

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        accion = self.registro.get(kwargs["accion"])

        if accion is None:
            raise Http404

        ejecutar_accion(request, self.object, accion)

        return self.redirigir()


def momento_programado(fecha_programada) -> str:
    """
    Ubica una fecha programada respecto de hoy:
    "atrasada", "hoy", "proxima" o "" si no tiene fecha.
    """

    if not fecha_programada:
        return ""

    if hasattr(fecha_programada, "hour"):
        fecha_programada = timezone.localtime(fecha_programada).date()

    hoy = timezone.localdate()

    if fecha_programada < hoy:
        return "atrasada"

    if fecha_programada == hoy:
        return "hoy"

    return "proxima"


class ExportarCsvMixin:
    """
    Agrega a un listado la descarga en CSV (``?formato=csv``)
    con el mismo queryset, es decir, el mismo alcance y los
    mismos filtros que la pantalla, sin paginar.

    Va antes de ListView en la herencia:

        class OrdenTrabajoListaView(..., ExportarCsvMixin, ListView):
            nombre_csv = "ordenes-de-trabajo"
            columnas_csv = staticmethod(columnas_ot)
    """

    nombre_csv = None
    columnas_csv = None

    def get(self, request, *args, **kwargs):
        if request.GET.get("formato") != "csv":
            return super().get(request, *args, **kwargs)

        if not puede_exportar(request.user):
            return respuesta_sin_acceso(request, "Tu rol no puede exportar este listado.")

        return respuesta_csv(
            self.nombre_csv,
            self.columnas_csv(request.user),
            self.get_queryset().iterator(chunk_size=500),
        )

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["puede_exportar"] = puede_exportar(self.request.user)
        return contexto


# ======================================================
# ARCHIVOS ADJUNTOS (OT y proyecto)
# ======================================================

# Solo imágenes y PDF se abren en el navegador; el resto
# (incluido HTML subido por usuarios) se descarga.
EXTENSIONES_EN_LINEA = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf")


def entregar_archivo(archivo):
    """
    Respuesta para ver o descargar un ArchivoDocumentalBase ya
    autorizado. Los de Google Drive se abren en Drive.
    """

    from django.http import FileResponse

    if archivo.es_google_drive:
        if not archivo.drive_web_view_link:
            raise Http404
        return redirect(archivo.drive_web_view_link)

    if not archivo.archivo:
        raise Http404

    try:
        contenido = archivo.archivo.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404

    nombre = str(archivo.nombre_archivo)
    return FileResponse(
        contenido,
        as_attachment=not nombre.lower().endswith(EXTENSIONES_EN_LINEA),
        filename=nombre,
    )
