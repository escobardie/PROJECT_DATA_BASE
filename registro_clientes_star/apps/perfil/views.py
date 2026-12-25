"""
Mi perfil (/app/perfil/) y Personal (/app/personal/).

- Mi perfil: cada usuario ve sus datos, su documentación, sus
  vacaciones (y las pide), su actividad, su firma y su contraseña.
- Personal: gerencia y superadmin cargan los datos laborales y la
  documentación de cada empleado, abren los períodos de vacaciones,
  asignan o rechazan pedidos y consultan la actividad.

Las mismas plantillas sirven para los dos lados: ``modo`` es
"propio" o "gestion".
"""

from pathlib import Path

from django.contrib import messages
from django.contrib.auth.views import PasswordChangeView
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.portal.laboral import ficha_laboral
from apps.portal.mixins import PortalAccesoMixin, respuesta_sin_acceso
from apps.portal.views.inicio import nombres_roles

from . import servicios
from . import licencias as lic
from . import vacaciones as vac
from .actividad import CATEGORIAS, actividad
from .forms import (
    CertificadoForm,
    LicenciaForm,
    AbrirPeriodoForm,
    CambioContrasenaForm,
    DatosLaboralesForm,
    DatosPersonalesForm,
    DocumentoForm,
    FirmaForm,
    FotoForm,
    PeriodoForm,
    RespuestaForm,
    SolicitudForm,
)
from .models import DocumentoPersonal, Licencia, Perfil, PeriodoVacaciones, SolicitudVacaciones
from .permisos import personal_queryset, puede_gestionar_personal

ACTIVIDAD_POR_PAGINA = 50


def _mensaje_error(request, error):
    messages.error(request, " ".join(getattr(error, "messages", [str(error)])))


# ======================================================
# BASE
# ======================================================

class PersonaMixin(PortalAccesoMixin):
    """
    ``modo = "propio"``: la persona es el usuario del request.
    ``modo = "gestion"``: la persona sale de ``pk`` y hace falta
    poder gestionar al personal.
    """

    modo = "propio"
    seccion = ""

    def dispatch(self, request, *args, **kwargs):
        if (
            self.modo == "gestion"
            and request.user.is_authenticated
            and not puede_gestionar_personal(request.user)
        ):
            return respuesta_sin_acceso(request)
        return super().dispatch(request, *args, **kwargs)

    def persona(self):
        if not hasattr(self, "_persona"):
            if self.modo == "gestion":
                self._persona = get_object_or_404(personal_queryset(), pk=self.kwargs["pk"])
            else:
                self._persona = self.request.user
        return self._persona

    def url(self, nombre, *args):
        """URL de la sección en el modo actual (perfil:... o personal:...)."""
        if self.modo == "gestion":
            return reverse(f"personal:{nombre}", args=[self.persona().pk, *args])
        return reverse(f"perfil:{nombre}", args=args)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        persona = self.persona()
        perfil = servicios.perfil_de(persona)
        contexto.update(
            persona=persona,
            perfil=perfil,
            seccion=self.seccion,
            modo=self.modo,
            gestiona=self.modo == "gestion",
            base_template="perfil/personal/_base.html" if self.modo == "gestion" else "perfil/_base.html",
            de_vacaciones=vac.de_vacaciones_hoy(persona),
            de_licencia=lic.de_licencia_hoy(persona),
            hoy=timezone.localdate(),
            antiguedad=(
                vac.antiguedad_anios(perfil.fecha_ingreso, timezone.localdate())
                if perfil.fecha_ingreso else None
            ),
        )
        return contexto


# ======================================================
# DATOS
# ======================================================

class DatosView(PersonaMixin, TemplateView):
    """Mi perfil: datos personales, foto y (sólo lectura) datos laborales."""

    template_name = "perfil/datos.html"
    seccion = "datos"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.setdefault("form", DatosPersonalesForm(instance=self.request.user))
        contexto.setdefault("form_foto", FotoForm())
        contexto["roles"] = nombres_roles(self.request.user)
        contexto["ficha"] = ficha_laboral(self.request.user)
        contexto["documentos"] = self.request.user.documentos_personales.filter(is_active=True)
        return contexto

    def post(self, request, *args, **kwargs):
        form = DatosPersonalesForm(request.POST, instance=request.user)
        form_foto = FotoForm(request.POST, request.FILES)

        if form.is_valid() and form_foto.is_valid():
            form.save()

            perfil = servicios.perfil_de(request.user)
            foto = form_foto.cleaned_data.get("foto")
            if foto:
                servicios.guardar_foto(perfil, foto)
            elif form_foto.cleaned_data.get("quitar") and perfil.foto:
                servicios.guardar_foto(perfil, None)

            messages.success(request, "Se guardaron tus datos.")
            return redirect("perfil:datos")

        return self.render_to_response(
            self.get_context_data(form=form, form_foto=form_foto)
        )


class PersonaDatosView(PersonaMixin, TemplateView):
    """Personal: datos laborales y documentación de un empleado."""

    template_name = "perfil/personal/datos.html"
    modo = "gestion"
    seccion = "datos"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.setdefault("form", DatosLaboralesForm(instance=contexto["perfil"]))
        contexto.setdefault("form_documento", DocumentoForm())
        contexto["documentos"] = (
            self.persona().documentos_personales.filter(is_active=True).select_related("cargado_por")
        )
        contexto["roles"] = ", ".join(self.persona().groups.values_list("name", flat=True))
        return contexto

    def post(self, request, *args, **kwargs):
        form = DatosLaboralesForm(request.POST, instance=servicios.perfil_de(self.persona()))
        if form.is_valid():
            form.save()
            messages.success(request, "Se guardaron los datos laborales.")
            if "fecha_ingreso" in form.changed_data and PeriodoVacaciones.objects.filter(
                usuario=self.persona()
            ).exists():
                # Cambia la antigüedad: se recalculan los días de cada período.
                vac.recalcular(self.persona())
                messages.info(request, "Se recalcularon los días de vacaciones según la nueva fecha de alta.")
            return redirect(self.url("datos"))
        return self.render_to_response(self.get_context_data(form=form))


# ======================================================
# DOCUMENTACIÓN
# ======================================================

class DocumentoSubirView(PersonaMixin, TemplateView):
    template_name = "perfil/personal/datos.html"
    modo = "gestion"
    seccion = "datos"
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        form = DocumentoForm(request.POST, request.FILES)
        if form.is_valid():
            documento = form.save(commit=False)
            documento.usuario = self.persona()
            documento.cargado_por = request.user
            documento.nombre_original = Path(form.cleaned_data["archivo"].name).name[:255]
            documento.save()
            messages.success(request, "Se cargó el documento.")
        else:
            errores = [e for lista in form.errors.values() for e in lista]
            messages.error(request, "No se cargó el documento: " + " ".join(errores))
        return redirect(self.url("datos"))


class DocumentoView(PersonaMixin, View):
    """Descarga un documento: el propio, o cualquiera si gestiona."""

    def get(self, request, *args, **kwargs):
        documento = get_object_or_404(
            DocumentoPersonal, pk=kwargs["documento"], usuario=self.persona(), is_active=True,
        )
        return FileResponse(
            documento.archivo.open("rb"),
            as_attachment=True,
            filename=documento.nombre_original or Path(documento.archivo.name).name,
        )


class DocumentoRetirarView(PersonaMixin, View):
    modo = "gestion"

    def post(self, request, *args, **kwargs):
        documento = get_object_or_404(
            DocumentoPersonal, pk=kwargs["documento"], usuario=self.persona(), is_active=True,
        )
        documento.is_active = False
        documento.retirado_por = request.user
        documento.save()
        messages.success(request, "Se retiró el documento.")
        return redirect(self.url("datos"))


# ======================================================
# VACACIONES
# ======================================================

def _avisar_ordenes(request, persona, desde, hasta):
    from .disponibilidad import aviso_ordenes_en_vacaciones

    aviso = aviso_ordenes_en_vacaciones(persona, desde, hasta)
    if aviso:
        messages.warning(request, aviso)


def _marcar_cruces(solicitudes):
    """Agrega a cada solicitud pendiente las OT que se cruzan con sus fechas."""
    from .disponibilidad import ordenes_en_vacaciones

    for s in solicitudes:
        s.ot_cruzadas = (
            list(ordenes_en_vacaciones(s.usuario, s.fecha_desde, s.fecha_hasta)[:5])
            if s.estado == SolicitudVacaciones.Estado.PENDIENTE else []
        )
    return solicitudes


class VacacionesView(PersonaMixin, TemplateView):
    """
    Resumen, historial y alta. El empleado pide (queda pendiente);
    quien gestiona asigna directamente.
    """

    template_name = "perfil/vacaciones.html"
    seccion = "vacaciones"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        persona = self.persona()
        resumen = vac.resumen(persona)
        faltantes = vac.faltantes(persona)
        ingreso = contexto["perfil"].fecha_ingreso

        periodos = []
        for periodo in PeriodoVacaciones.objects.filter(usuario=persona).order_by("-anio"):
            periodo.tomados = periodo.dias_tomados()
            periodo.pedidos = periodo.dias_pedidos()
            periodo.restantes = periodo.dias_totales - periodo.tomados
            periodo.fecha_fin = vac.fecha_fin_periodo(periodo.anio)
            periodo.solicitudes_del_periodo = [
                s for s in periodo.solicitudes.all() if s.estado in ("aprobada", "pendiente")
            ]
            periodos.append(periodo)

        contexto.update(
            resumen=resumen,
            periodos=periodos,
            solicitudes=_marcar_cruces(list(
                SolicitudVacaciones.objects.filter(usuario=persona)
                .select_related("usuario", "periodo", "respondida_por", "solicitada_por")
            )) if contexto["gestiona"] else SolicitudVacaciones.objects.filter(usuario=persona)
            .select_related("periodo", "respondida_por", "solicitada_por"),
            anio_vigente=vac.anio_vigente(),
            faltantes=faltantes,
            primer_anio=vac.primer_anio(ingreso) if ingreso else None,
        )
        contexto.setdefault("form", SolicitudForm())
        return contexto

    def post(self, request, *args, **kwargs):
        form = SolicitudForm(request.POST)
        if form.is_valid():
            asignar = self.modo == "gestion"
            try:
                vac.solicitar(
                    self.persona(),
                    form.cleaned_data["fecha_desde"],
                    form.cleaned_data["fecha_hasta"],
                    form.cleaned_data["comentario"],
                    por=request.user,
                    asignar=asignar,
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request,
                    "Se asignaron las vacaciones." if asignar
                    else "Se envió tu pedido de vacaciones: queda pendiente de aprobación.",
                )
                if asignar:
                    _avisar_ordenes(
                        request, self.persona(),
                        form.cleaned_data["fecha_desde"], form.cleaned_data["fecha_hasta"],
                    )
                return redirect(self.url("vacaciones"))
        return self.render_to_response(self.get_context_data(form=form))


class SolicitudAccionView(PersonaMixin, View):
    """aprobar / rechazar / cancelar una solicitud."""

    def post(self, request, *args, **kwargs):
        persona = self.persona()
        solicitud = get_object_or_404(SolicitudVacaciones, pk=kwargs["solicitud"], usuario=persona)
        accion = kwargs["accion"]
        respuesta = RespuestaForm(request.POST)
        texto = respuesta.cleaned_data["respuesta"] if respuesta.is_valid() else ""

        try:
            if accion == "cancelar":
                vac.cancelar(solicitud, request.user, gestiona=self.modo == "gestion")
                messages.success(request, "Se canceló la solicitud.")
            elif self.modo == "gestion" and accion == "aprobar":
                vac.aprobar(solicitud, request.user, texto)
                messages.success(request, "Se asignaron las vacaciones.")
                _avisar_ordenes(request, persona, solicitud.fecha_desde, solicitud.fecha_hasta)
            elif self.modo == "gestion" and accion == "rechazar":
                vac.rechazar(solicitud, request.user, texto)
                messages.success(request, "Se rechazó la solicitud.")
            else:
                raise Http404
        except ValidationError as error:
            _mensaje_error(request, error)

        siguiente = request.POST.get("siguiente", "")
        if siguiente == "lista" and self.modo == "gestion":
            return redirect("personal:lista")
        return redirect(self.url("vacaciones"))


class AbrirPeriodoPersonaView(PersonaMixin, View):
    modo = "gestion"

    def post(self, request, *args, **kwargs):
        form = AbrirPeriodoForm(request.POST)
        if form.is_valid():
            try:
                creados = vac.generar_periodos(self.persona(), form.cleaned_data["anio"], request.user)
            except ValidationError as error:
                _mensaje_error(request, error)
            else:
                if not creados:
                    messages.info(request, "No faltaba ningún período.")
                elif len(creados) == 1:
                    p = creados[0]
                    messages.success(
                        request,
                        f"Se abrió el período {p.anio}: {p.dias_corresponden} días "
                        f"({vac.semanas_y_dias(p.dias_corresponden)}).",
                    )
                else:
                    messages.success(
                        request,
                        f"Se generaron {len(creados)} períodos ({creados[0].anio} a {creados[-1].anio}). "
                        "Cargá las vacaciones que ya se tomaron para que el saldo quede al día.",
                    )
        return redirect(self.url("vacaciones"))


class PeriodoEditarView(PersonaMixin, View):
    modo = "gestion"

    def post(self, request, *args, **kwargs):
        periodo = get_object_or_404(PeriodoVacaciones, pk=kwargs["periodo"], usuario=self.persona())
        form = PeriodoForm(request.POST)
        if form.is_valid():
            try:
                vac.ajustar_periodo(periodo, **form.cleaned_data)
            except ValidationError as error:
                _mensaje_error(request, error)
            else:
                messages.success(request, f"Se ajustó el período {periodo.anio}.")
        else:
            messages.error(request, "Revisá el ajuste: tiene que ser un número de días (puede ser negativo).")
        return redirect(self.url("vacaciones"))


# ======================================================
# ACTIVIDAD
# ======================================================

class ActividadView(PersonaMixin, TemplateView):
    template_name = "perfil/actividad.html"
    seccion = "actividad"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        categoria = self.request.GET.get("categoria", "")
        if categoria not in dict(CATEGORIAS):
            categoria = ""

        pagina = Paginator(actividad(self.persona(), categoria), ACTIVIDAD_POR_PAGINA).get_page(
            self.request.GET.get("page")
        )
        contexto.update(
            eventos=pagina.object_list,
            page_obj=pagina,
            is_paginated=pagina.has_other_pages(),
            categorias=CATEGORIAS,
            categoria=categoria,
        )
        return contexto


# ======================================================
# FIRMA, CONTRASEÑA E IMÁGENES (sólo lo propio)
# ======================================================

class FirmaView(PersonaMixin, TemplateView):
    template_name = "perfil/firma.html"
    seccion = "firma"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        perfil = contexto["perfil"]
        contexto.setdefault("form", FirmaForm(initial={"firma_texto": perfil.firma_texto}))
        contexto["texto_por_defecto"] = servicios.texto_firma_por_defecto(self.request.user)
        contexto["texto_firma"] = servicios.datos_firma(self.request.user)["texto"]
        return contexto

    def post(self, request, *args, **kwargs):
        form = FirmaForm(request.POST, request.FILES)

        if form.is_valid():
            perfil = servicios.perfil_de(request.user)
            perfil.firma_texto = form.cleaned_data["firma_texto"].strip()
            perfil.save()

            imagen = form.cleaned_data.get("firma_imagen")
            if imagen:
                servicios.guardar_firma(perfil, imagen)
            elif form.cleaned_data.get("quitar_imagen") and perfil.firma_imagen:
                servicios.guardar_firma(perfil, None)

            messages.success(request, "Se guardó tu firma.")
            return redirect("perfil:firma")

        return self.render_to_response(self.get_context_data(form=form))


class ContrasenaView(PersonaMixin, PasswordChangeView):
    """Mantiene la sesión abierta después del cambio (lo hace Django)."""

    template_name = "perfil/contrasena.html"
    form_class = CambioContrasenaForm
    success_url = reverse_lazy("perfil:datos")
    seccion = "contrasena"

    def form_valid(self, form):
        messages.success(self.request, "Se cambió tu contraseña.")
        return super().form_valid(form)


class ImagenView(PersonaMixin, View):
    """La foto o la firma: la propia, o la foto de un empleado si gestiona."""

    campo = "foto"

    def get(self, request, *args, **kwargs):
        archivo = getattr(servicios.perfil_de(self.persona()), self.campo)

        if not archivo:
            raise Http404

        respuesta = FileResponse(archivo.open("rb"))
        respuesta["Cache-Control"] = "private, max-age=86400"
        return respuesta


# ======================================================
# PERSONAL: LISTA
# ======================================================

class PersonalListaView(PortalAccesoMixin, TemplateView):
    template_name = "perfil/personal/lista.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not puede_gestionar_personal(request.user):
            return respuesta_sin_acceso(request)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        q = self.request.GET.get("q", "").strip()
        estado = self.request.GET.get("estado", "")

        personas = personal_queryset().select_related("perfil").order_by("first_name", "last_name")
        if q:
            personas = personas.filter(
                Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q)
                | Q(perfil__dni__icontains=q) | Q(cargo__icontains=q)
            )
        if estado == "sin_datos":
            personas = personas.filter(Q(perfil__isnull=True) | Q(perfil__fecha_ingreso__isnull=True))
        elif estado in Perfil.Estado.values:
            personas = personas.filter(perfil__estado=estado)
        elif estado != "todos":
            personas = personas.filter(is_active=True).exclude(perfil__estado=Perfil.Estado.BAJA)

        hoy = timezone.localdate()
        filas = []
        for persona in personas:
            perfil = getattr(persona, "perfil", None)
            filas.append({
                "persona": persona,
                "perfil": perfil,
                "resumen": vac.resumen(persona),
                "antiguedad": (
                    vac.antiguedad_anios(perfil.fecha_ingreso, hoy)
                    if perfil and perfil.fecha_ingreso else None
                ),
                "de_vacaciones": vac.de_vacaciones_hoy(persona, hoy),
                "de_licencia": lic.de_licencia_hoy(persona, hoy),
            })

        contexto.update(
            filas=filas,
            q=q,
            estado=estado,
            estados=Perfil.Estado.choices,
            licencias_pendientes=Licencia.objects.filter(
                estado=Licencia.Estado.PENDIENTE,
            ).select_related("usuario").order_by("fecha_desde"),
            pendientes=_marcar_cruces(list(SolicitudVacaciones.objects.filter(
                estado=SolicitudVacaciones.Estado.PENDIENTE,
            ).select_related("usuario", "periodo").order_by("fecha_desde"))),
            anio_vigente=vac.anio_vigente(),
        )
        return contexto


class AbrirPeriodoTodosView(PortalAccesoMixin, View):
    def post(self, request, *args, **kwargs):
        if not puede_gestionar_personal(request.user):
            return respuesta_sin_acceso(request)

        form = AbrirPeriodoForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Indicá un año válido.")
            return redirect("personal:lista")

        anio = form.cleaned_data["anio"]
        if anio > vac.anio_vigente():
            messages.error(
                request,
                f"El período {anio} se puede abrir a partir del {vac.fecha_inicio_periodo(anio):%d/%m/%Y}.",
            )
            return redirect("personal:lista")

        usuarios = (
            personal_queryset().filter(is_active=True)
            .exclude(perfil__estado=Perfil.Estado.BAJA)
        )
        r = vac.abrir_periodo_para_todos(usuarios, anio, request.user)

        messages.success(
            request,
            f"Período {anio}: se abrió para {r['abiertos']} empleado(s). "
            f"{r['ya_tenian']} ya lo tenían."
            + (f" {r['sin_fecha_ingreso']} no tienen fecha de alta cargada." if r["sin_fecha_ingreso"] else ""),
        )
        for detalle in r["otros"]:
            messages.warning(request, detalle)
        return redirect("personal:lista")


# ======================================================
# LICENCIAS
# ======================================================

class LicenciasView(PersonaMixin, TemplateView):
    """
    Licencias de la persona. El empleado las pide (quedan pendientes);
    quien gestiona al personal las carga ya aprobadas.
    """

    template_name = "perfil/licencias.html"
    seccion = "licencias"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        persona = self.persona()
        licencias = list(
            Licencia.objects.filter(usuario=persona)
            .select_related("solicitada_por", "respondida_por")
        )
        hoy = timezone.localdate()
        if contexto["gestiona"]:
            from .disponibilidad import ordenes_en_vacaciones

            for licencia in licencias:
                licencia.ot_cruzadas = (
                    list(ordenes_en_vacaciones(persona, licencia.fecha_desde, licencia.fecha_hasta)[:5])
                    if licencia.estado == Licencia.Estado.PENDIENTE else []
                )
        aprobadas_del_anio = [
            l for l in licencias if l.estado == Licencia.Estado.APROBADA and l.fecha_desde.year == hoy.year
        ]
        contexto.update(
            licencias=licencias,
            reglas=lic.reglas_para_mostrar(),
            de_licencia=lic.de_licencia_hoy(persona),
            dias_en_el_anio=sum(l.dias for l in aprobadas_del_anio),
            cantidad_en_el_anio=len(aprobadas_del_anio),
            certificado_form=CertificadoForm(),
        )
        contexto.setdefault("form", LicenciaForm())
        return contexto

    def post(self, request, *args, **kwargs):
        form = LicenciaForm(request.POST, request.FILES)
        if form.is_valid():
            aprobar = self.modo == "gestion"
            datos = form.cleaned_data
            try:
                licencia = lic.solicitar(
                    self.persona(), datos["tipo"], datos["fecha_desde"], datos["fecha_hasta"],
                    datos["motivo"], por=request.user, certificado=datos["certificado"], aprobar=aprobar,
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                messages.success(
                    request,
                    "Se cargó la licencia aprobada." if aprobar
                    else "Se envió tu pedido de licencia: queda pendiente de aprobación.",
                )
                if aprobar:
                    _avisar_ordenes(request, self.persona(), licencia.fecha_desde, licencia.fecha_hasta)
                return redirect(self.url("licencias"))
        return self.render_to_response(self.get_context_data(form=form))


class LicenciaAccionView(PersonaMixin, View):
    """aprobar / rechazar / cancelar / certificado."""

    def post(self, request, *args, **kwargs):
        persona = self.persona()
        licencia = get_object_or_404(Licencia, pk=kwargs["licencia"], usuario=persona)
        accion = kwargs["accion"]
        texto = (request.POST.get("respuesta") or "").strip()[:300]
        gestiona = self.modo == "gestion"

        try:
            if accion == "cancelar":
                lic.cancelar(licencia, request.user, gestiona=gestiona)
                messages.success(request, "Se canceló la licencia.")
            elif accion == "certificado":
                form = CertificadoForm(request.POST, request.FILES)
                if not form.is_valid():
                    raise ValidationError([e for lista in form.errors.values() for e in lista])
                lic.adjuntar_certificado(licencia, form.cleaned_data["certificado"], request.user)
                messages.success(request, "Se adjuntó el certificado.")
            elif gestiona and accion == "aprobar":
                lic.aprobar(licencia, request.user, texto)
                messages.success(request, "Se aprobó la licencia.")
                _avisar_ordenes(request, persona, licencia.fecha_desde, licencia.fecha_hasta)
            elif gestiona and accion == "rechazar":
                lic.rechazar(licencia, request.user, texto)
                messages.success(request, "Se rechazó la licencia.")
            else:
                raise Http404
        except ValidationError as error:
            _mensaje_error(request, error)

        if request.POST.get("siguiente") == "lista" and gestiona:
            return redirect("personal:lista")
        return redirect(self.url("licencias"))


class CertificadoView(PersonaMixin, View):
    """Descarga el certificado de una licencia: el propio, o cualquiera si gestiona."""

    def get(self, request, *args, **kwargs):
        licencia = get_object_or_404(Licencia, pk=kwargs["licencia"], usuario=self.persona())
        if not licencia.certificado:
            raise Http404
        return FileResponse(
            licencia.certificado.open("rb"),
            as_attachment=True,
            filename=licencia.certificado_nombre or Path(licencia.certificado.name).name,
        )
