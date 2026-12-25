"""
Formularios del portal.

Los formularios de acción solo recogen los datos que piden
los servicios (fechas, comentarios...). Las validaciones de
negocio siguen en los servicios de cada app.
"""

import json

from django import forms

from apps.catalogo.models import CategoriaCatalogo, ItemCatalogo
from apps.cuenta_cliente.models import CuentaCliente, Sucursal
from apps.dispositivo.models import Dispositivo
from apps.common.presupuesto_opciones import PreparacionPresupuestoForm
from apps.common.choices import (
    EstadoInstalacionChoices,
    EstadoServicioContratadoChoices,
    TipoClienteChoices,
    TipoItemCatalogoChoices,
    TipoOrdenTrabajoChoices,
)
from apps.instalacion.models import Instalacion, InstalacionDispositivo
from apps.orden_trabajo.models import OrdenTrabajo
from apps.servicio.models import Servicio, ServicioContratado
from apps.proyecto.models import Proyecto
from apps.remito.models import DetalleRemito, Remito
from apps.telecom.forms import ZonaRecargoFormMixin
from apps.telecom.models import PresupuestoTelecom
from apps.usuarios.models import Usuario
from apps.usuarios.services.roles import ROLES_INTERNOS, ROL_TECNICOS

from .firma import FirmaField


# ======================================================
# COMPORTAMIENTO DINÁMICO (static/portal/js/portal.js)
# ======================================================
# Los formularios declaran qué hacer con atributos data-*;
# el JavaScript los lee. Sin JavaScript todo sigue
# funcionando y el servidor valida igual.

def buscador(campo):
    """Lista con buscador: se filtran las opciones al escribir."""

    campo.widget.attrs["data-buscador"] = ""
    return campo


def autocompletar(campo, opciones: dict):
    """
    Al elegir una opción se completan otros campos del mismo
    formulario. ``opciones`` es {pk: {"campos": {nombre: valor},
    "info": "texto de ayuda"}}. Solo se pisa un campo vacío o
    que conserva el valor completado antes.
    """

    campo.widget.attrs["data-autocompletar"] = json.dumps(
        {str(clave): valor for clave, valor in opciones.items()},
        ensure_ascii=False,
    )
    return campo


def mostrar_si(campo, controlador: str, *valores, resaltar=False):
    """
    El campo se muestra solo si ``controlador`` vale alguno de
    ``valores``; con ``resaltar`` siempre se ve y se destaca.
    """

    campo.widget.attrs["data-mostrar-si"] = f"{controlador}={'|'.join(valores)}"
    if resaltar:
        campo.widget.attrs["data-modo"] = "resaltar"
    return campo


def calculo(campo, nombre: str):
    """Muestra un resultado en vivo (ver CALCULOS en portal.js)."""

    campo.widget.attrs["data-calculo"] = nombre
    return campo


def usuarios_tecnicos():
    """Usuarios activos con rol de técnico, por nombre."""

    return (
        Usuario.objects
        .filter(is_active=True, groups__name=ROL_TECNICOS)
        .order_by("first_name", "last_name")
        .distinct()
    )


FORMATO_FECHA_HORA = "%Y-%m-%dT%H:%M"


class FechaHoraInput(forms.DateTimeInput):
    """Selector nativo de fecha y hora (cómodo en el celular)."""

    input_type = "datetime-local"

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, format=FORMATO_FECHA_HORA)


class FechaInput(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        super().__init__(attrs=attrs, format="%Y-%m-%d")


def campo_fecha_hora(etiqueta, requerido=False, ayuda=""):
    return forms.DateTimeField(
        label=etiqueta,
        required=requerido,
        input_formats=[FORMATO_FECHA_HORA],
        widget=FechaHoraInput(),
        help_text=ayuda,
    )


# ======================================================
# ACCIONES
# ======================================================

class FechaOpcionalForm(forms.Form):
    """Inicio o finalización: si la fecha queda vacía, se usa la actual."""

    fecha = campo_fecha_hora(
        "Fecha y hora",
        ayuda="Vacía: se registra la fecha y hora actual.",
    )


class FinalizarOrdenForm(FechaOpcionalForm):
    """
    Cierre de la OT. Opcionalmente, quien recibe el trabajo firma
    en la pantalla: la firma queda como archivo de la OT.
    """

    recibido_por = forms.CharField(
        label="Recibido por",
        required=False,
        max_length=150,
        help_text="Nombre de quien recibe el trabajo (opcional).",
    )
    firma = FirmaField(label="Firma de quien recibe", required=False)

    def clean(self):
        datos = super().clean()
        if datos.get("firma") and not datos.get("recibido_por"):
            self.add_error("recibido_por", "Indicá quién firma.")
        return datos


class ProgramarOrdenForm(forms.Form):
    fecha_programada = campo_fecha_hora("Fecha programada", requerido=True)


class ProgramarInstalacionForm(forms.Form):
    fecha_programada = forms.DateField(
        label="Fecha programada",
        widget=FechaInput(),
    )


class CrearInstalacionForm(forms.Form):
    fecha_programada = forms.DateField(
        label="Fecha programada de la instalación",
        widget=FechaInput(),
    )


class ConformidadForm(forms.Form):
    recibido_por = forms.CharField(
        label="Recibido por",
        max_length=150,
        help_text="Nombre de quien recibe la instalación.",
    )
    fecha = campo_fecha_hora(
        "Fecha y hora",
        ayuda="Vacía: se registra la fecha y hora actual.",
    )
    observaciones = forms.CharField(
        label="Observaciones",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    firma = FirmaField(label="Firma de quien recibe", required=False)


# ======================================================
# SEGUIMIENTO Y ARCHIVOS DE OT
# ======================================================

class EntregaRemitoForm(ConformidadForm):
    """Como la conformidad, sin firma: el remito se firma en papel."""

    firma = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recibido_por"].help_text = "Nombre de quien recibió la entrega."


class ModificarRemitoForm(PreparacionPresupuestoForm):
    """«Preparar remito» del admin, solo con lo que lleva un remito."""

    titulo = None
    sitio = None
    descripcion = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["mostrar_aclaraciones"]
        self.fields["empresa"].help_text = "El primer renglón va destacado. Un dato por renglón."
        self.fields["datos_fiscales"].help_text = "Un dato por renglón."

    @property
    def campos_texto(self):
        return [c for c in self if not isinstance(c.field, forms.BooleanField)]

    @property
    def campos_visibles(self):
        return [c for c in self if isinstance(c.field, forms.BooleanField)]


class DisenoRemitoForm(ModificarRemitoForm):
    """Diseño base: lo que no depende de cada presupuesto."""

    fecha = None
    origen = None
    destino = None
    observaciones = None
    npa = None

    def __init__(self, *args, npas=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.npas = list(npas)

        # NPA vigentes: se modifican en el catálogo de Telecom.
        for npa in self.npas:
            tipo = npa.get_tipo_display()
            self.fields[f"npa_{npa.pk}_numero"] = forms.CharField(
                label=f"NPA de {tipo.lower()}: número", max_length=30, initial=npa.numero,
            )
            self.fields[f"npa_{npa.pk}_descripcion"] = forms.CharField(
                label=f"NPA de {tipo.lower()}: descripción", max_length=255,
                required=False, initial=npa.descripcion,
            )

    @property
    def campos_npa(self):
        return [c for c in self if c.name.startswith("npa_")]

    @property
    def campos_texto(self):
        return [c for c in super().campos_texto if not c.name.startswith("npa_")]

    def clean(self):
        from apps.telecom.models import NpaTelecom

        datos = super().clean()
        vistos = set()

        for npa in self.npas:
            campo = f"npa_{npa.pk}_numero"
            numero = datos.get(campo)
            if numero and (
                numero in vistos
                or NpaTelecom.objects.filter(numero=numero).exclude(pk=npa.pk).exists()
            ):
                self.add_error(campo, "Ya hay otra NPA con ese número.")
            vistos.add(numero)

        return datos

    def npas_editadas(self, solo_cambios=False):
        """Las NPA con los datos del formulario, sin guardar."""

        editadas = []
        for npa in self.npas:
            antes = (npa.numero, npa.descripcion)
            npa.numero = self.cleaned_data[f"npa_{npa.pk}_numero"]
            npa.descripcion = self.cleaned_data[f"npa_{npa.pk}_descripcion"]
            if not solo_cambios or antes != (npa.numero, npa.descripcion):
                editadas.append(npa)

        return editadas


class SeguimientoForm(forms.Form):
    comentario = forms.CharField(
        label="Novedad",
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "¿Qué se hizo o qué pasó?"}),
    )


class ArchivoForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo o foto",
        # En el celular ofrece cámara o galería.
        widget=forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf,.doc,.docx,.xls,.xlsx"}),
    )
    descripcion = forms.CharField(
        label="Descripción",
        required=False,
        max_length=255,
    )


MAXIMO_ARCHIVOS_POR_ENVIO = 10


class VariosArchivosInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariosArchivosField(forms.FileField):
    """Devuelve una lista de archivos (uno o más)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", VariosArchivosInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            archivos = [super(VariosArchivosField, self).clean(d, initial) for d in data if d]
            if not archivos and self.required:
                raise forms.ValidationError(self.error_messages["required"], code="required")
            return archivos
        archivo = super().clean(data, initial)
        return [archivo] if archivo else []


class ArchivosOTForm(forms.Form):
    """
    Archivos y fotos de la OT. Desde el celular se pueden elegir
    varias fotos juntas (cámara o galería); el navegador las achica
    antes de enviarlas (ver portal.js, data-comprimir-fotos).
    """

    archivo = VariosArchivosField(
        label="Archivos o fotos",
        widget=VariosArchivosInput(attrs={
            "accept": "image/*,application/pdf,.doc,.docx,.xls,.xlsx",
            "multiple": True,
            "data-comprimir-fotos": "",
        }),
        help_text=f"Podés elegir hasta {MAXIMO_ARCHIVOS_POR_ENVIO} juntos. Las fotos grandes se achican antes de enviarse.",
    )
    descripcion = forms.CharField(
        label="Descripción",
        required=False,
        max_length=255,
    )

    def clean_archivo(self):
        archivos = self.cleaned_data["archivo"]
        if len(archivos) > MAXIMO_ARCHIVOS_POR_ENVIO:
            raise forms.ValidationError(f"Podés subir hasta {MAXIMO_ARCHIVOS_POR_ENVIO} archivos por vez.")
        return archivos


class RetirarArchivoForm(forms.Form):
    """El retiro es lógico: el archivo queda en el historial."""

    motivo = forms.CharField(
        label="Motivo del retiro",
        max_length=250,
        widget=forms.TextInput(attrs={"placeholder": "Ej.: se subió por error"}),
    )


class ArchivoProyectoForm(ArchivoForm):
    """
    Documentación del proyecto. Si Google Drive está conectado
    se puede guardar ahí, como en el admin.
    """

    fecha_documento = campo_fecha_hora("Fecha del documento", ayuda="Opcional. Vacía: ahora.")

    def __init__(self, *args, google_drive=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["archivo"].label = "Archivo"
        self.fields["archivo"].widget.attrs["accept"] = (
            "image/*,application/pdf,.doc,.docx,.xls,.xlsx,.dwg,.zip"
        )
        if google_drive:
            from apps.proyecto.models import ProyectoArchivo

            self.fields["origen"] = forms.ChoiceField(
                label="Guardar en",
                choices=ProyectoArchivo.Origen.choices,
                initial=ProyectoArchivo.Origen.GOOGLE_DRIVE,
            )


# ======================================================
# DISPOSITIVOS INSTALADOS
# ======================================================

class DispositivoInstaladoForm(forms.ModelForm):
    """
    Alta y edición de un equipo físico de la instalación.

    Las credenciales se incluyen solo si el usuario puede verlas
    (``con_credenciales``). La contraseña nunca se muestra en el
    campo: si se deja vacía, se conserva la guardada.
    """

    contrasena_acceso = forms.CharField(
        label="Contraseña de acceso",
        required=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text="Dejala vacía para conservar la actual.",
    )

    class Meta:
        model = InstalacionDispositivo
        fields = (
            "dispositivo",
            "ubicacion",
            "estado",
            "numero_serie",
            "direccion_mac",
            "direccion_ip",
            "usuario_acceso",
            "contrasena_acceso",
            "observaciones",
        )
        widgets = {
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, con_credenciales=False, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["dispositivo"].queryset = (
            Dispositivo.objects
            .filter(is_active=True)
            .select_related("modelo", "modelo__marca")
            .order_by("modelo__marca__nombre", "modelo__nombre")
        )
        buscador(self.fields["dispositivo"])

        # Al editar, el producto ya no cambia.
        if self.instance.pk:
            self.fields["dispositivo"].disabled = True

        if not con_credenciales:
            del self.fields["usuario_acceso"]
            del self.fields["contrasena_acceso"]

    def clean_contrasena_acceso(self):
        nueva = self.cleaned_data.get("contrasena_acceso", "")

        if not nueva and self.instance.pk:
            return self.instance.contrasena_acceso

        return nueva



# ======================================================
# EQUIPO TÉCNICO DE LA OT
# ======================================================

class AsignarTecnicoForm(forms.Form):
    tecnico = forms.ModelChoiceField(
        label="Técnico",
        queryset=Usuario.objects.none(),
        empty_label="Elegí un técnico",
    )
    es_principal = forms.BooleanField(
        label="Es el técnico principal",
        required=False,
    )

    def __init__(self, *args, orden_trabajo, **kwargs):
        super().__init__(*args, **kwargs)

        from apps.orden_trabajo.services.tecnico import fecha_de_trabajo
        from apps.perfil.disponibilidad import motivo_no_disponible

        asignados = orden_trabajo.tecnicos.filter(is_active=True).values("tecnico_id")
        self.fields["tecnico"].queryset = usuarios_tecnicos().exclude(pk__in=asignados)

        # Se avisa en la lista quién no está disponible ese día
        # (el servicio igual rechaza la asignación).
        fecha = fecha_de_trabajo(orden_trabajo)
        motivos = {}
        if fecha:
            for usuario in self.fields["tecnico"].queryset:
                motivo = motivo_no_disponible(usuario, fecha)
                if motivo:
                    motivos[usuario.pk] = motivo

        self.fields["tecnico"].label_from_instance = lambda usuario: (
            (usuario.get_full_name() or usuario.email)
            + (f" — no disponible: {motivos[usuario.pk]}" if usuario.pk in motivos else "")
        )
        buscador(self.fields["tecnico"])

        # Si todavía no hay principal, se sugiere marcarlo.
        if not orden_trabajo.tecnicos.filter(is_active=True, es_principal=True).exists():
            self.fields["es_principal"].initial = True


# ======================================================
# PROYECTOS
# ======================================================

class PlanificarProyectoForm(forms.Form):
    fecha_planificada = forms.DateField(
        label="Fecha planificada",
        widget=FechaInput(),
        help_text="Fecha prevista para empezar la ejecución.",
    )


class MotivoCancelacionForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo",
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Queda registrado junto con la fecha y quién canceló.",
    )


class GenerarOrdenForm(forms.Form):
    tipo = forms.ChoiceField(
        label="Tipo de orden",
        help_text=(
            "Instalación: para finalizarla hace falta cargar la "
            "instalación con sus equipos."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.proyecto.services.orden_trabajo import TIPOS_OT_DESDE_PROYECTO

        self.fields["tipo"].choices = [("", "Elegí el tipo")] + [
            (tipo.value, tipo.label) for tipo in TIPOS_OT_DESDE_PROYECTO
        ]


class FinalizarProyectoForm(forms.Form):
    fecha_finalizacion = forms.DateField(
        label="Fecha de finalización",
        required=False,
        widget=FechaInput(),
        help_text="Vacía: se registra la fecha de hoy.",
    )


def usuarios_internos():
    """Usuarios activos con algún rol interno (responsables posibles)."""

    return (
        Usuario.objects
        .filter(is_active=True, groups__name__in=ROLES_INTERNOS)
        .order_by("first_name", "last_name")
        .distinct()
    )


class _ElegirUsuario(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return obj.get_full_name() or obj.email


class _ElegirSucursal(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.cuenta_cliente} · {obj.nombre}"


class ProyectoForm(forms.ModelForm):
    """
    Datos generales del proyecto. Estado, respuesta del cliente
    y los usuarios de cada hito los maneja el flujo (acciones).
    """

    class Meta:
        model = Proyecto
        fields = (
            "sucursal",
            "nombre",
            "descripcion",
            "responsable",
            "prioridad",
            "moneda",
            "fecha_creacion",
            "fecha_inicio",
            "dias_estimados",
            "observaciones",
        )
        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 3}),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
            "fecha_creacion": FechaInput(),
            "fecha_inicio": FechaInput(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        sucursal = self.fields["sucursal"]
        self.fields["sucursal"] = _ElegirSucursal(
            queryset=(
                Sucursal.objects
                .filter(is_active=True)
                .select_related("cuenta_cliente")
                .order_by("cuenta_cliente__razon_social", "nombre")
            ),
            label=sucursal.label,
            help_text=sucursal.help_text,
        )

        responsable = self.fields["responsable"]
        self.fields["responsable"] = _ElegirUsuario(
            queryset=usuarios_internos(),
            label=responsable.label,
            help_text=responsable.help_text,
        )
        buscador(self.fields["sucursal"])
        buscador(self.fields["responsable"])

        # Fin estimado en vivo: desde la fecha de inicio cargada
        # en el formulario o, si no, la planificada.
        dias = self.fields["dias_estimados"]
        dias.widget.attrs.update({"min": "1", "data-calculo": "fin_obra"})
        planificada = self.instance.fecha_planificada
        if planificada:
            dias.widget.attrs["data-desde"] = planificada.isoformat()

        if not self.instance.pk:
            # La fecha de inicio se carga cuando arranca el trabajo.
            del self.fields["fecha_inicio"]


def importe_texto(valor) -> str:
    """1234.5 → "1.234,50"."""
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


class _ElegirItem(forms.ModelChoiceField):
    def __init__(self, *args, con_precios=False, **kwargs):
        self.con_precios = con_precios
        super().__init__(*args, **kwargs)

    def label_from_instance(self, obj):
        texto = f"{obj.nombre} ({obj.get_tipo_display().lower()}, {obj.unidad})"
        if self.con_precios:
            texto += f" · ${importe_texto(obj.precio_venta)}"
        return texto


class DetalleProyectoForm(forms.Form):
    """
    Un ítem del presupuesto. Quien no puede ver importes
    (creador de proyectos, técnico) no ve ni carga precios:
    se toma el precio de lista del catálogo.
    """

    item_catalogo = forms.Field(label="Ítem del catálogo")
    descripcion = forms.CharField(
        label="Descripción",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Vacía: se usa el nombre del ítem.",
    )
    cantidad = forms.DecimalField(
        label="Cantidad",
        min_value=0.01,
        max_digits=12,
        decimal_places=2,
        initial=1,
    )
    precio_unitario = forms.DecimalField(
        label="Precio unitario",
        required=False,
        min_value=0,
        max_digits=14,
        decimal_places=2,
        help_text="Vacío: precio de lista del ítem.",
    )
    descuento_importe = forms.DecimalField(
        label="Descuento ($)",
        required=False,
        min_value=0,
        max_digits=14,
        decimal_places=2,
    )
    impuestos_importe = forms.DecimalField(
        label="Impuestos ($)",
        required=False,
        min_value=0,
        max_digits=14,
        decimal_places=2,
    )
    observaciones = forms.CharField(
        label="Observaciones",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    CAMPOS_PRECIO = ("precio_unitario", "descuento_importe", "impuestos_importe")

    def __init__(self, *args, con_precios=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.con_precios = con_precios

        items = ItemCatalogo.objects.filter(is_active=True).order_by("tipo", "nombre")
        self.fields["item_catalogo"] = _ElegirItem(
            queryset=items,
            label="Ítem del catálogo",
            con_precios=con_precios,
        )

        if not con_precios:
            for campo in self.CAMPOS_PRECIO:
                del self.fields[campo]

        # Al elegir el ítem: descripción y (si ve importes) precio de lista.
        opciones = {}
        for item in items:
            campos = {"descripcion": item.nombre}
            info = f"Unidad: {item.unidad}."
            if con_precios:
                campos["precio_unitario"] = str(item.precio_venta)
                info += f" Precio de lista: ${importe_texto(item.precio_venta)}."
            opciones[item.pk] = {"campos": campos, "info": info}

        buscador(autocompletar(self.fields["item_catalogo"], opciones))
        if con_precios:
            calculo(self.fields["cantidad"], "item")

    @classmethod
    def inicial_desde(cls, detalle) -> dict:
        return {
            "item_catalogo": detalle.item_catalogo_id,
            "descripcion": detalle.descripcion,
            "cantidad": detalle.cantidad,
            "precio_unitario": detalle.precio_unitario,
            "descuento_importe": detalle.descuento_importe,
            "impuestos_importe": detalle.impuestos_importe,
            "observaciones": detalle.observaciones,
        }



# ======================================================
# NUEVA OT DESDE UNA SUCURSAL
# ======================================================

def servicios_para_ot(sucursal):
    """Servicios de la sucursal que pueden originar una OT."""

    return (
        ServicioContratado.objects
        .filter(sucursal=sucursal, is_active=True)
        .exclude(
            estado__in=(
                EstadoServicioContratadoChoices.FINALIZADO,
                EstadoServicioContratadoChoices.CANCELADO,
            )
        )
        .select_related("servicio")
        .order_by("-fecha_alta")
    )


def instalaciones_para_ot(sucursal):
    """Instalaciones de la sucursal sobre las que se puede pedir un service."""

    return (
        Instalacion.objects
        .filter(orden_trabajo__sucursal=sucursal)
        .exclude(estado=EstadoInstalacionChoices.CANCELADA)
        .select_related("orden_trabajo")
        .order_by("-created_at")
    )


class NuevaOrdenTrabajoForm(forms.ModelForm):
    """
    Alta de una OT desde la ficha de la sucursal.

    El modelo exige un origen: acá se elige entre los servicios
    contratados y las instalaciones de la sucursal. La sucursal
    sale del origen y el modelo valida que coincidan.
    """

    origen = forms.ChoiceField(
        label="Origen",
        help_text="El servicio contratado o la instalación sobre la que se trabaja.",
    )
    fecha_programada = campo_fecha_hora(
        "Fecha programada",
        ayuda="Opcional. Si la cargás, la orden queda programada.",
    )

    class Meta:
        model = OrdenTrabajo
        fields = ("tipo", "titulo", "descripcion", "prioridad", "responsable")
        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 3, "placeholder": "¿Qué pidió el cliente?"}),
        }

    def __init__(self, *args, sucursal, **kwargs):
        super().__init__(*args, **kwargs)
        self.sucursal = sucursal

        self.servicios = {f"servicio-{s.pk}": s for s in servicios_para_ot(sucursal)}
        self.instalaciones = {f"instalacion-{i.pk}": i for i in instalaciones_para_ot(sucursal)}

        grupos = []
        if self.servicios:
            grupos.append(
                (
                    "Servicios contratados",
                    [
                        (clave, f"{s.nombre_comercial or s.servicio.nombre} ({s.get_estado_display().lower()})")
                        for clave, s in self.servicios.items()
                    ],
                )
            )
        if self.instalaciones:
            grupos.append(
                (
                    "Instalaciones (service o reparación)",
                    [
                        (clave, f"{i.codigo} · {i.orden_trabajo.titulo}")
                        for clave, i in self.instalaciones.items()
                    ],
                )
            )

        self.fields["origen"].choices = [("", "---------"), *grupos]
        buscador(self.fields["origen"])

        responsable = self.fields["responsable"]
        self.fields["responsable"] = _ElegirUsuario(
            queryset=usuarios_internos(),
            label=responsable.label,
            required=False,
            help_text=responsable.help_text,
        )
        buscador(self.fields["responsable"])

        # En una instalación conviene acordar la fecha con el cliente.
        mostrar_si(
            self.fields["fecha_programada"], "tipo",
            TipoOrdenTrabajoChoices.INSTALACION, resaltar=True,
        )

        # Lo habitual desde una sucursal es un service, no una obra nueva.
        if not self.is_bound:
            self.initial.setdefault("tipo", TipoOrdenTrabajoChoices.MANTENIMIENTO)

        # Campos en el orden en que se piensan.
        self.order_fields(
            ["origen", "tipo", "titulo", "descripcion", "prioridad", "fecha_programada", "responsable"]
        )

    @property
    def hay_origenes(self) -> bool:
        return bool(self.servicios or self.instalaciones)

    def clean(self):
        datos = super().clean()
        clave = datos.get("origen")

        # Antes de la validación del modelo (_post_clean),
        # que exige el origen y lo compara con la sucursal.
        self.instance.sucursal = self.sucursal
        self.instance.servicio_contratado = self.servicios.get(clave)
        self.instance.instalacion_relacionada = self.instalaciones.get(clave)

        return datos

    # Campos del modelo que el formulario reemplaza con "origen".
    CAMPOS_DE_ORIGEN = (
        "sucursal",
        "proyecto",
        "servicio_contratado",
        "presupuesto_telecom",
        "instalacion_relacionada",
    )

    def _update_errors(self, errors):
        """
        El modelo informa los errores de origen en sus propios
        campos, que acá no existen: se muestran en "origen".
        """

        if hasattr(errors, "error_dict"):
            por_campo = {}
            for campo, lista in errors.error_dict.items():
                destino = "origen" if campo in self.CAMPOS_DE_ORIGEN else campo
                for error in lista:
                    if str(error.message) not in {str(e.message) for e in por_campo.get(destino, [])}:
                        por_campo.setdefault(destino, []).append(error)
            errors = forms.ValidationError(por_campo)

        super()._update_errors(errors)


# ======================================================
# SERVICIO CONTRATADO DESDE UNA SUCURSAL
# ======================================================

class _ElegirServicio(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.nombre} · abono ${importe_texto(obj.precio_abono)}"


class ServicioContratadoForm(forms.ModelForm):
    """
    Alta de un servicio contratado para la sucursal.

    Igual que en el admin: si el nombre comercial o el abono
    quedan vacíos se toman del servicio elegido. La base no
    admite el mismo servicio dos veces en una sucursal, así que
    se ofrecen solo los que todavía no tiene.
    """

    class Meta:
        model = ServicioContratado
        fields = (
            "servicio",
            "nombre_comercial",
            "precio_abono",
            "descuento_porcentaje",
            "fecha_alta",
            "fecha_instalacion",
            "estado",
            "proyecto",
            "renovacion_automatica",
            "facturar",
            "observaciones",
        )
        widgets = {
            "fecha_alta": FechaInput(),
            "fecha_instalacion": FechaInput(),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, sucursal, **kwargs):
        super().__init__(*args, **kwargs)
        self.sucursal = sucursal
        self.instance.sucursal = sucursal

        ya_contratados = ServicioContratado.objects.filter(sucursal=sucursal).values("servicio_id")
        servicio = self.fields["servicio"]
        self.fields["servicio"] = _ElegirServicio(
            queryset=(
                Servicio.objects
                .filter(is_active=True)
                .exclude(pk__in=ya_contratados)
                .order_by("nombre")
            ),
            label=servicio.label,
            help_text=servicio.help_text,
        )

        self.fields["precio_abono"].required = False
        self.fields["precio_abono"].help_text = "Vacío: el abono del servicio."
        self.fields["nombre_comercial"].help_text = "Vacío: el nombre del servicio."

        proyectos = Proyecto.objects.filter(sucursal=sucursal).order_by("-fecha_creacion")
        self.fields["proyecto"].queryset = proyectos
        self.fields["proyecto"].label_from_instance = lambda p: f"{p.codigo} · {p.nombre}"
        self.fields["proyecto"].help_text = "Opcional: el proyecto que dio origen al servicio."

        # Al elegir el servicio: nombre comercial y abono del catálogo.
        buscador(autocompletar(self.fields["servicio"], {
            s.pk: {
                "campos": {"nombre_comercial": s.nombre, "precio_abono": str(s.precio_abono)},
                "info": f"Abono de lista: ${importe_texto(s.precio_abono)}.",
            }
            for s in self.fields["servicio"].queryset
        }))
        buscador(self.fields["proyecto"])
        calculo(self.fields["descuento_porcentaje"], "servicio")

        # Un servicio pendiente o cancelado no tiene fecha de instalación.
        mostrar_si(
            self.fields["fecha_instalacion"], "estado",
            EstadoServicioContratadoChoices.ACTIVO,
            EstadoServicioContratadoChoices.SUSPENDIDO,
            EstadoServicioContratadoChoices.FINALIZADO,
        )

    @property
    def hay_servicios(self) -> bool:
        return self.fields["servicio"].queryset.exists()

    def clean(self):
        datos = super().clean()
        servicio = datos.get("servicio")

        if servicio:
            if datos.get("precio_abono") in (None, ""):
                datos["precio_abono"] = servicio.precio_abono
                self.instance.precio_abono = servicio.precio_abono
            if not datos.get("nombre_comercial"):
                datos["nombre_comercial"] = servicio.nombre
                self.instance.nombre_comercial = servicio.nombre

        return datos


# ======================================================
# CLIENTES Y SUCURSALES
# ======================================================

CAMPOS_DOMICILIO = (
    "direccion",
    "numero",
    "piso",
    "departamento",
    "provincia",
    "ciudad",
    "codigo_postal",
)


class _ConEstadoMixin:
    """``is_active`` solo al editar: lo nuevo nace activo."""

    def quitar_estado_si_es_alta(self):
        if not self.instance.pk:
            self.fields.pop("is_active", None)
        else:
            self.fields["is_active"].label = "Activo"


class CuentaClienteForm(_ConEstadoMixin, forms.ModelForm):
    """
    Alta y edición de un cliente. Según el tipo se piden
    los datos de la persona o los de la empresa (el modelo
    lo valida igual en ``clean``).
    """

    class Meta:
        model = CuentaCliente
        fields = (
            "tipo_cliente",
            "razon_social",
            "cuit",
            "nombre",
            "apellido",
            "dni",
            *CAMPOS_DOMICILIO,
            "telefono",
            "celular",
            "email",
            "observaciones",
            "is_active",
        )
        widgets = {"observaciones": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.quitar_estado_si_es_alta()

        persona = TipoClienteChoices.PERSONA
        # Razón social y CUIT se piden siempre: en una empresa son
        # obligatorios (lo valida el modelo) y una persona física
        # puede tener CUIT (monotributo) y nombre de fantasía.
        # Ocultarlos dejaba esos datos sin forma de editarse.
        mostrar_si(self.fields["dni"], "tipo_cliente", persona)
        self.fields["razon_social"].help_text = (
            "Obligatoria en una empresa. En una persona física: nombre de fantasía (opcional)."
        )
        self.fields["cuit"].help_text = "Obligatorio en una empresa; opcional en una persona física."
        self.fields["nombre"].help_text = "En una empresa: la persona de contacto."
        self.fields["provincia"].widget.attrs["data-buscador"] = ""


class SucursalForm(_ConEstadoMixin, forms.ModelForm):
    """
    Alta y edición de una sucursal. Al elegir el cliente se
    puede partir de su domicilio. El cliente no cambia al editar.
    """

    class Meta:
        model = Sucursal
        fields = (
            "cuenta_cliente",
            "nombre",
            *CAMPOS_DOMICILIO,
            "telefono",
            "email",
            "observaciones",
            "is_active",
        )
        widgets = {"observaciones": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.quitar_estado_si_es_alta()

        clientes = CuentaCliente.objects.filter(is_active=True).order_by("razon_social", "apellido", "nombre")
        if self.instance.pk:
            clientes = CuentaCliente.objects.filter(pk=self.instance.cuenta_cliente_id)
        campo = self.fields["cuenta_cliente"]
        campo.queryset = clientes
        campo.label = "Cliente"

        if self.instance.pk:
            campo.disabled = True
        else:
            buscador(autocompletar(campo, {
                cliente.pk: {
                    "campos": {nombre: getattr(cliente, nombre) or "" for nombre in CAMPOS_DOMICILIO},
                    "info": "Se completa con el domicilio del cliente; cambialo si la sucursal está en otro lugar.",
                }
                for cliente in clientes
            }))

        self.fields["provincia"].widget.attrs["data-buscador"] = ""


# ======================================================
# CATÁLOGO
# ======================================================

class CategoriaCatalogoForm(_ConEstadoMixin, forms.ModelForm):

    class Meta:
        model = CategoriaCatalogo
        fields = ("nombre", "descripcion", "orden", "is_active")
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.quitar_estado_si_es_alta()


class ItemCatalogoForm(_ConEstadoMixin, forms.ModelForm):
    """
    Ítem del catálogo, con el margen en vivo. El modelo valida
    que el precio no quede por debajo del costo y qué tipos
    pueden controlar stock.
    """

    class Meta:
        model = ItemCatalogo
        fields = (
            "categoria",
            "tipo",
            "nombre",
            "descripcion",
            "unidad",
            "costo",
            "precio_venta",
            "controla_stock",
            "orden",
            "is_active",
        )
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.quitar_estado_si_es_alta()

        categorias = CategoriaCatalogo.objects.filter(is_active=True)
        if self.instance.pk and self.instance.categoria_id:
            categorias = CategoriaCatalogo.objects.filter(
                models_q_activa_o(self.instance.categoria_id)
            )
        self.fields["categoria"].queryset = categorias.order_by("orden", "nombre")
        buscador(self.fields["categoria"])

        calculo(self.fields["precio_venta"], "margen")
        mostrar_si(
            self.fields["controla_stock"], "tipo",
            TipoItemCatalogoChoices.DISPOSITIVO,
            TipoItemCatalogoChoices.MATERIAL,
            TipoItemCatalogoChoices.INSUMO,
        )


def models_q_activa_o(pk):
    """Categorías activas más la actual (aunque esté inactiva)."""
    from django.db.models import Q

    return Q(is_active=True) | Q(pk=pk)


# ======================================================
# TELECOM
# ======================================================

def sucursales_telecom():
    """Sucursales activas del cliente Telecom (Configuración Telecom)."""

    from apps.telecom.models import ConfiguracionTelecom

    sucursales = Sucursal.objects.filter(is_active=True).select_related("cuenta_cliente")
    cliente_id = ConfiguracionTelecom.cliente_id()
    if cliente_id:
        sucursales = sucursales.filter(cuenta_cliente_id=cliente_id)
    return sucursales.order_by("nombre")


class _ElegirSucursalTelecom(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.nombre} · {obj.ciudad}, {obj.provincia}"


def _factor_texto(valor) -> str:
    return f"{valor:.2f}".replace(".", ",")


class PresupuestoTelecomForm(ZonaRecargoFormMixin, forms.ModelForm):
    """
    Datos del presupuesto Telecom. Zona y recargo se cambian
    mientras está en borrador: el presupuesto copia su factor al
    elegirlos (igual que en el admin).
    """

    class Meta:
        model = PresupuestoTelecom
        fields = (
            "codigo_wo",
            "fecha_solicitud",
            "tipo_trabajo",
            "sucursal",
            "sitio_obra",
            "zona",
            "recargo",
            "distancia_km",
            "fecha_inicio_prevista",
            "dias_estimados",
            "observaciones",
        )
        widgets = {
            "fecha_solicitud": FechaInput(),
            "fecha_inicio_prevista": FechaInput(),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        from apps.common.choices import EstadoPresupuestoTelecomChoices

        super().__init__(*args, **kwargs)

        sucursal = self.fields["sucursal"]
        self.fields["sucursal"] = _ElegirSucursalTelecom(
            queryset=sucursales_telecom(),
            label=sucursal.label,
            help_text="La zona se toma de su provincia si no elegís otra.",
        )
        buscador(self.fields["sucursal"])

        # Al elegir la sucursal, su dirección va como sitio de obra.
        autocompletar(
            self.fields["sucursal"],
            {
                s.pk: {"campos": {"sitio_obra": s.domicilio}}
                for s in self.fields["sucursal"].queryset
            },
        )

        zona, recargo = self.fields["zona"], self.fields["recargo"]
        zona.empty_label = "La de la provincia de la sucursal"
        zona.help_text = "Tiene que corresponder a la provincia de la sucursal."
        recargo.empty_label = "Sin recargo"
        self._mostrar_factor("zona", "factor_multiplicador", "factor_multiplicador_zona")
        self._mostrar_factor("recargo", "factor", "factor_recargo")

        if self.instance.pk and self.instance.estado != EstadoPresupuestoTelecomChoices.BORRADOR:
            # Cambiarlos después de enviado alteraría lo cotizado.
            for nombre in ("sucursal", "zona", "recargo"):
                self.fields[nombre].disabled = True
                self.fields[nombre].help_text = "Solo se cambia con el presupuesto en borrador."

        dias = self.fields["dias_estimados"]
        dias.widget.attrs.update({"min": "1"})

    def _mostrar_factor(self, nombre, factor, copiado):
        """Al elegir, muestra el factor (el ya copiado, si no cambia)."""

        actual = getattr(self.instance, f"{nombre}_id")
        autocompletar(
            self.fields[nombre],
            {
                opcion.pk: {
                    "campos": {},
                    "info": "Factor de %s × %s" % (
                        nombre,
                        _factor_texto(
                            getattr(self.instance, copiado)
                            if self.instance.pk and opcion.pk == actual
                            else getattr(opcion, factor)
                        ),
                    ),
                }
                for opcion in self.fields[nombre].queryset
            },
        )


class _ElegirConcepto(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        codigo = f"{obj.codigo_npa} · " if obj.codigo_npa else ""
        return f"{codigo}{obj.nombre} ({obj.moneda} {importe_texto(obj.precio_unitario)})"


def conceptos_telecom(tipo):
    """Ítems activos de NPA vigentes (lo que acepta una línea nueva)."""

    from apps.telecom.models import ConceptoTelecom

    return (
        ConceptoTelecom.objects
        .filter(tipo=tipo, is_active=True, npa__vigente=True)
        .order_by("codigo_npa", "nombre")
    )


class LineaTelecomForm(forms.Form):
    """
    Una línea del presupuesto Telecom. El precio, la moneda y el
    código NPA salen del ítem (el modelo los copia al crearla);
    en la edición solo cambian la cantidad y la nota interna.
    """

    concepto = forms.Field(label="Ítem")
    cantidad = forms.DecimalField(
        label="Cantidad",
        min_value=0.01,
        max_digits=12,
        decimal_places=2,
        initial=1,
    )
    nota = forms.CharField(
        label="Nota interna",
        required=False,
        help_text="Descripción o nota del ítem. Sale en el remito solo si se tilda «Nota interna».",
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, tipo, detalle=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.detalle = detalle

        if detalle is not None:
            del self.fields["concepto"]
            cantidad = self.fields["cantidad"]
            cantidad.widget.attrs.update(
                {"data-precio": str(detalle.precio_unitario), "data-moneda": detalle.moneda}
            )
            calculo(cantidad, "linea_telecom")
            return

        conceptos = conceptos_telecom(tipo)
        self.fields["concepto"] = _ElegirConcepto(queryset=conceptos, label="Ítem")
        opciones = {
            c.pk: {
                "campos": {"precio_unitario": str(c.precio_unitario), "moneda": c.moneda},
                "info": (
                    (f"NPA {c.codigo_npa} · " if c.codigo_npa else "")
                    + f"{c.get_moneda_display()} · precio unitario {importe_texto(c.precio_unitario)}"
                ),
            }
            for c in conceptos
        }
        buscador(autocompletar(self.fields["concepto"], opciones))
        calculo(self.fields["cantidad"], "linea_telecom")


class MotivoRechazoForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo del rechazo",
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2}),
    )


# ======================================================
# REMITOS
# ======================================================

class MotivoAnulacionForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo de la anulación",
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 2}),
    )


class RemitoForm(forms.ModelForm):
    class Meta:
        model = Remito
        fields = (
            "fecha",
            "sucursal",
            "domicilio_entrega",
            "referencia",
            "mostrar_precios",
            "observaciones",
        )
        widgets = {
            "fecha": FechaInput(),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        sucursal = self.fields["sucursal"]
        activas = Sucursal.objects.filter(is_active=True)
        if self.instance.sucursal_id:
            activas = Sucursal.objects.filter(models_q_activa_o(self.instance.sucursal_id))
        sucursal.queryset = activas.select_related("cuenta_cliente").order_by(
            "cuenta_cliente__razon_social", "nombre",
        )

        if self.instance.documento_origen:
            sucursal.disabled = True
            sucursal.help_text = f"Es la de {self.instance.documento_origen.codigo}."
            return

        buscador(sucursal)
        autocompletar(
            sucursal,
            {s.pk: {"campos": {"domicilio_entrega": s.domicilio}} for s in sucursal.queryset},
        )


class DetalleRemitoForm(forms.ModelForm):
    class Meta:
        model = DetalleRemito
        fields = (
            "item_catalogo",
            "codigo",
            "descripcion",
            "cantidad",
            "unidad",
            "moneda",
            "precio_unitario",
        )
        widgets = {"descripcion": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        item = self.fields["item_catalogo"]
        activos = ItemCatalogo.objects.filter(is_active=True)
        if self.instance.item_catalogo_id:
            activos = ItemCatalogo.objects.filter(
                models_q_activa_o(self.instance.item_catalogo_id)
            )
        item.queryset = activos.order_by("nombre")
        item.empty_label = "Sin ítem del catálogo"
        item.label_from_instance = lambda i: f"{i.nombre} ({i.get_tipo_display().lower()})"
        buscador(
            autocompletar(
                item,
                {
                    i.pk: {
                        "campos": {
                            "descripcion": i.nombre,
                            "unidad": i.unidad,
                            "precio_unitario": str(i.precio_venta),
                        }
                    }
                    for i in item.queryset
                },
            )
        )
