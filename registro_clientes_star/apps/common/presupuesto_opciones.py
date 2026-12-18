"""
Opciones editables de un presupuesto en PDF.

Antes de generar el PDF, el usuario revisa y elige qué mostrar:
textos del encabezado, tabla de ítems, precios, totales,
observaciones y aclaraciones comerciales. Lo
elegido se guarda por presupuesto (ConfiguracionPresupuestoPDF).

Cada módulo aporta un "contexto" con sus valores sugeridos:

    {
        "titulo": "...", "sitio": "...", "descripcion": "...",
        "observaciones": "...", "moneda": "pesos argentinos",
        "fecha": date,
    }
"""

from datetime import date

from django import forms
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from apps.common.models import AclaracionPresupuesto, ConfiguracionPresupuestoPDF

# Interruptores de secciones: (clave, etiqueta, valor por defecto).
SECCIONES = (
    ("mostrar_items", "Tabla de ítems", True),
    ("mostrar_precios", "Precio unitario e importe de cada ítem", True),
    ("mostrar_totales", "Totales", True),
    ("mas_iva", "Leyenda \"+ IVA\" en los totales (el IVA no se calcula)", True),
    ("mostrar_importe_en_letras", "Importe en letras debajo de los totales", True),
    ("mostrar_observaciones", "Observaciones", True),
    ("mostrar_aclaraciones", "Aclaraciones comerciales", True),
    ("mostrar_firma", "Firma de quien emite (se carga en Mi perfil)", True),
)


def con_firma(opciones: dict, usuario) -> dict:
    """
    Copia de las opciones con la firma de ``usuario`` para el PDF.
    La firma no forma parte de lo guardado: es de quien lo genera.
    """

    from apps.perfil.servicios import datos_firma

    return {**opciones, "_firma": datos_firma(usuario)}


# ======================================================
# VALORES
# ======================================================

def _reemplazar_moneda(texto, moneda):
    return (texto or "").replace("{moneda}", moneda or "")


def empresa_por_defecto():
    """
    Bloque debajo de "PRESUPUESTO": empresa a la izquierda y datos
    fiscales a la derecha, un dato por renglón. La fecha y el número
    de presupuesto se agregan solos a la derecha.
    """

    empresa = getattr(settings, "EMPRESA", {}) or {}

    izquierda = [empresa.get("nombre_comercial"), empresa.get("direccion_corta")]
    derecha = [
        f"Cuit: {empresa['cuit']}" if empresa.get("cuit") else "",
        f"C. M. N° {empresa['convenio_multilateral']}" if empresa.get("convenio_multilateral") else "",
        f"Inicio de Actividad: {empresa['inicio_actividad']}" if empresa.get("inicio_actividad") else "",
    ]

    return (
        "\n".join(l for l in izquierda if l),
        "\n".join(l for l in derecha if l),
    )


def opciones_por_defecto(contexto):
    moneda = contexto.get("moneda", "")
    fecha = contexto.get("fecha") or timezone.localdate()
    empresa, datos_fiscales = empresa_por_defecto()

    return {
        "fecha": fecha.isoformat(),
        "empresa": empresa,
        "datos_fiscales": datos_fiscales,
        "titulo": contexto.get("titulo", ""),
        "sitio": contexto.get("sitio", ""),
        "descripcion": contexto.get("descripcion", ""),
        "observaciones": contexto.get("observaciones", ""),
        **{clave: valor for clave, _, valor in SECCIONES},
        "aclaraciones": [
            {
                "titulo": a.titulo,
                "texto": _reemplazar_moneda(a.texto, moneda),
                "incluir": a.por_defecto,
            }
            for a in AclaracionPresupuesto.objects.filter(is_active=True)
        ],
    }


def _config(documento):
    return ConfiguracionPresupuestoPDF.objects.filter(
        content_type=ContentType.objects.get_for_model(documento),
        object_id=documento.pk,
    ).first()


def cargar_opciones(documento, contexto):
    """
    Opciones guardadas del presupuesto, completadas con los
    valores por defecto para lo que no se haya guardado.
    """

    opciones = opciones_por_defecto(contexto)
    config = _config(documento)

    if config and config.datos:
        opciones.update(
            {k: v for k, v in config.datos.items() if k in opciones}
        )

    return opciones


def tiene_configuracion(documento):
    return _config(documento) is not None


def guardar_opciones(documento, opciones, usuario=None):
    ConfiguracionPresupuestoPDF.objects.update_or_create(
        content_type=ContentType.objects.get_for_model(documento),
        object_id=documento.pk,
        defaults={"datos": opciones, "actualizado_por": usuario},
    )


def fecha_de(opciones):
    try:
        return date.fromisoformat(opciones.get("fecha") or "")
    except ValueError:
        return timezone.localdate()


# ======================================================
# FORMULARIO
# ======================================================

class PreparacionPresupuestoForm(forms.Form):
    fecha = forms.DateField(
        label="Fecha",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    empresa = forms.CharField(
        label="Empresa",
        required=False,
        help_text="Tarjeta \"Datos del emisor\": el primer renglón va destacado. Un dato por renglón.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    datos_fiscales = forms.CharField(
        label="Datos fiscales",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Se imprimen debajo de la empresa, con el mismo formato. Un dato por renglón.",
    )
    titulo = forms.CharField(
        label="Título del trabajo",
        required=False,
        max_length=200,
    )
    sitio = forms.CharField(
        label="Cliente y ubicación",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Cliente, sitio y dirección, un dato por renglón.",
    )
    descripcion = forms.CharField(
        label="Descripción del trabajo",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )
    observaciones = forms.CharField(
        label="Observaciones",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for clave, etiqueta, _ in SECCIONES:
            self.fields[clave] = forms.BooleanField(label=etiqueta, required=False)

    @property
    def campos_secciones(self):
        return [self[clave] for clave, _, _ in SECCIONES]


class AclaracionForm(forms.Form):
    incluir = forms.BooleanField(label="Incluir", required=False)
    titulo = forms.CharField(label="Título", required=False, max_length=100)
    texto = forms.CharField(
        label="Texto",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )

    def clean(self):
        datos = super().clean()

        if datos.get("incluir") and not (datos.get("titulo") or datos.get("texto")):
            raise forms.ValidationError("Completá el título o el texto de la aclaración.")

        return datos


AclaracionFormSet = forms.formset_factory(AclaracionForm, extra=2)


def formularios(opciones, data=None):
    """
    (formulario principal, formset de aclaraciones) a partir de
    las opciones actuales, o de los datos enviados.
    """

    iniciales = {k: v for k, v in opciones.items() if k != "aclaraciones"}
    iniciales["fecha"] = fecha_de(opciones)

    form = PreparacionPresupuestoForm(data, initial=iniciales)
    formset = AclaracionFormSet(
        data,
        initial=opciones.get("aclaraciones", []),
        prefix="aclaraciones",
    )

    return form, formset


def opciones_desde_formularios(form, formset):
    datos = dict(form.cleaned_data)
    datos["fecha"] = datos["fecha"].isoformat()
    datos["aclaraciones"] = [
        {
            "titulo": (f.get("titulo") or "").strip(),
            "texto": (f.get("texto") or "").strip(),
            "incluir": bool(f.get("incluir")),
        }
        for f in formset.cleaned_data
        if f and (f.get("titulo") or f.get("texto"))
    ]

    return datos
