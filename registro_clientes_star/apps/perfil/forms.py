from django import forms
from django.contrib.auth.forms import PasswordChangeForm

from apps.usuarios.models import Usuario

TAMANIO_MAXIMO = 4 * 1024 * 1024   # 4 MB
TIPOS_IMAGEN = "image/jpeg,image/png,image/webp"


def _validar_imagen(archivo):
    if archivo and archivo.size > TAMANIO_MAXIMO:
        raise forms.ValidationError("La imagen no puede superar los 4 MB.")
    return archivo


class DatosPersonalesForm(forms.ModelForm):
    """Lo que cada usuario puede corregir de sí mismo."""

    class Meta:
        model = Usuario
        fields = ("first_name", "last_name", "telefono", "cargo")
        widgets = {
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "telefono": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
        }


class FotoForm(forms.Form):
    foto = forms.ImageField(
        label="Nueva foto",
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": TIPOS_IMAGEN}),
        help_text="JPG, PNG o WEBP de hasta 4 MB. Se recorta a 512 px.",
    )
    quitar = forms.BooleanField(label="Quitar la foto actual", required=False)

    def clean_foto(self):
        return _validar_imagen(self.cleaned_data.get("foto"))


class FirmaForm(forms.Form):
    firma_texto = forms.CharField(
        label="Datos debajo de la firma",
        required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Un dato por renglón. El primero sale destacado. "
                  "Si lo dejás vacío se usan tu nombre, cargo, teléfono y correo.",
    )
    firma_imagen = forms.ImageField(
        label="Imagen de la firma",
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": TIPOS_IMAGEN}),
        help_text="Firma escaneada o fotografiada, con fondo blanco o transparente. Hasta 4 MB.",
    )
    quitar_imagen = forms.BooleanField(label="Quitar la imagen actual", required=False)

    def clean_firma_imagen(self):
        return _validar_imagen(self.cleaned_data.get("firma_imagen"))


class CambioContrasenaForm(PasswordChangeForm):
    """El de Django, con autocompletado correcto para el navegador."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].widget.attrs["autocomplete"] = "current-password"
        self.fields["new_password1"].widget.attrs["autocomplete"] = "new-password"
        self.fields["new_password2"].widget.attrs["autocomplete"] = "new-password"


# ======================================================
# PERSONAL (lo cargan gerencia y superadmin)
# ======================================================

from .models import DocumentoPersonal, Perfil  # noqa: E402

TAMANIO_MAXIMO_DOCUMENTO = 10 * 1024 * 1024   # 10 MB
_FECHA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class DatosLaboralesForm(forms.ModelForm):
    class Meta:
        model = Perfil
        fields = (
            "domicilio", "localidad", "provincia", "dni", "cuil", "fecha_nacimiento",
            "fecha_ingreso", "estado", "fecha_baja",
        )
        widgets = {
            "fecha_nacimiento": _FECHA,
            "fecha_ingreso": _FECHA,
            "fecha_baja": _FECHA,
            "dni": forms.TextInput(attrs={"inputmode": "numeric"}),
            "cuil": forms.TextInput(attrs={"placeholder": "20-12345678-3"}),
        }

    def clean_dni(self):
        return self.cleaned_data["dni"].replace(".", "").strip()

    def clean(self):
        datos = super().clean()
        estado, baja = datos.get("estado"), datos.get("fecha_baja")
        if estado == Perfil.Estado.BAJA and not baja:
            self.add_error("fecha_baja", "Indicá la fecha de baja.")
        ingreso = datos.get("fecha_ingreso")
        if ingreso and baja and baja < ingreso:
            self.add_error("fecha_baja", "La baja no puede ser anterior al alta.")
        return datos


class DocumentoForm(forms.ModelForm):
    class Meta:
        model = DocumentoPersonal
        fields = ("tipo", "descripcion", "vencimiento", "archivo")
        widgets = {
            "vencimiento": _FECHA,
            "archivo": forms.ClearableFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png,.webp"}),
        }
        help_texts = {"archivo": "PDF, JPG, PNG o WEBP de hasta 10 MB."}

    def clean_archivo(self):
        archivo = self.cleaned_data.get("archivo")
        if archivo and archivo.size > TAMANIO_MAXIMO_DOCUMENTO:
            raise forms.ValidationError("El archivo no puede superar los 10 MB.")
        return archivo


# ======================================================
# VACACIONES
# ======================================================

class SolicitudForm(forms.Form):
    fecha_desde = forms.DateField(label="Desde", widget=_FECHA)
    fecha_hasta = forms.DateField(label="Hasta (incluido)", widget=_FECHA)
    comentario = forms.CharField(
        label="Comentario", required=False, widget=forms.Textarea(attrs={"rows": 2}),
    )

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("fecha_desde"), datos.get("fecha_hasta")
        if desde and hasta and hasta < desde:
            self.add_error("fecha_hasta", "No puede ser anterior a la fecha desde.")
        return datos


class RespuestaForm(forms.Form):
    respuesta = forms.CharField(label="Respuesta", required=False, max_length=500)


class PeriodoForm(forms.Form):
    dias_ajuste = forms.IntegerField(
        label="Ajuste (días)", min_value=-365, max_value=365,
        help_text="Suma días al período; con signo menos, los resta.",
    )
    observaciones = forms.CharField(
        label="Observaciones", required=False, widget=forms.Textarea(attrs={"rows": 2}),
    )


class AbrirPeriodoForm(forms.Form):
    anio = forms.IntegerField(label="Año", min_value=2000, max_value=2100)


# ======================================================
# LICENCIAS
# ======================================================

_CERTIFICADO = forms.ClearableFileInput(attrs={"accept": ".pdf,.jpg,.jpeg,.png,.webp"})


def _validar_certificado(archivo):
    if archivo and archivo.size > TAMANIO_MAXIMO_DOCUMENTO:
        raise forms.ValidationError("El archivo no puede superar los 10 MB.")
    if archivo:
        from pathlib import Path

        from .models import Licencia

        if Path(archivo.name).suffix.lower().lstrip(".") not in Licencia.EXTENSIONES:
            raise forms.ValidationError("Subí un PDF, JPG, PNG o WEBP.")
    return archivo


class LicenciaForm(forms.Form):
    tipo = forms.ChoiceField(label="Tipo de licencia")
    fecha_desde = forms.DateField(label="Desde", widget=_FECHA)
    fecha_hasta = forms.DateField(label="Hasta (incluido)", widget=_FECHA)
    motivo = forms.CharField(label="Detalle", required=False, max_length=300)
    certificado = forms.FileField(
        label="Certificado", required=False, widget=_CERTIFICADO,
        help_text="PDF, JPG, PNG o WEBP de hasta 10 MB. Si todavía no lo tenés, lo podés adjuntar después.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import Licencia

        self.fields["tipo"].choices = [("", "Elegí el tipo")] + list(Licencia.Tipo.choices)

    def clean_certificado(self):
        return _validar_certificado(self.cleaned_data.get("certificado"))

    def clean(self):
        datos = super().clean()
        desde, hasta = datos.get("fecha_desde"), datos.get("fecha_hasta")
        if desde and hasta and hasta < desde:
            self.add_error("fecha_hasta", "No puede ser anterior a la fecha desde.")
        return datos


class CertificadoForm(forms.Form):
    certificado = forms.FileField(label="Certificado", widget=_CERTIFICADO)

    def clean_certificado(self):
        return _validar_certificado(self.cleaned_data.get("certificado"))
