"""
Diseño base del remito: de acá toma cada remito nuevo el encabezado y
lo que se imprime. Después cada uno se modifica por separado.

Al cambiar la base, los remitos ya generados se quedan con lo que
tenían (ver _fijar_generados): lo emitido no cambia solo.
"""

from decimal import Decimal

from django.db import transaction

from apps.common.presupuesto_opciones import SECCIONES, SECCIONES_REMITO
from apps.remito.models import DisenoRemito, Remito

CLAVE = 1

CAMPOS = (
    "empresa",
    "datos_fiscales",
    *(clave for clave, _, _ in SECCIONES if clave != "mostrar_aclaraciones"),
    *(clave for clave, _, _ in SECCIONES_REMITO),
)


def diseno_guardado():
    return DisenoRemito.objects.select_related("actualizado_por").filter(pk=CLAVE).first()


def datos_diseno() -> dict:
    """Lo guardado en el diseño base; {} si nunca se modificó."""

    diseno = diseno_guardado()

    return {k: v for k, v in (diseno.datos if diseno else {}).items() if k in CAMPOS}


def opciones_diseno(datos=None) -> dict:
    """El diseño completo: lo guardado más los valores originales."""

    from apps.common.presupuesto_opciones import opciones_por_defecto

    opciones = opciones_por_defecto({"base": datos_diseno() if datos is None else datos})

    return {campo: opciones[campo] for campo in CAMPOS}


def _fijar_generados():
    """
    Deja escrito en cada remito ya generado el diseño actual, en lo
    que no tenga definido por su cuenta.
    """

    from django.contrib.contenttypes.models import ContentType

    from apps.common.models import ConfiguracionPresupuestoPDF
    from apps.telecom.models import PresupuestoTelecom

    actual = opciones_diseno()
    tipo = ContentType.objects.get_for_model(PresupuestoTelecom)
    configuraciones = {
        c.object_id: c
        for c in ConfiguracionPresupuestoPDF.objects.filter(content_type=tipo)
    }

    generados = (
        PresupuestoTelecom.objects.exclude(remito_numero=None).values_list("pk", flat=True)
    )
    nuevas, cambiadas = [], []

    for pk in generados:
        config = configuraciones.get(pk)
        if config is None:
            nuevas.append(
                ConfiguracionPresupuestoPDF(content_type=tipo, object_id=pk, datos=actual)
            )
        elif any(campo not in config.datos for campo in CAMPOS):
            config.datos = {**actual, **config.datos}
            cambiadas.append(config)

    ConfiguracionPresupuestoPDF.objects.bulk_create(nuevas)
    ConfiguracionPresupuestoPDF.objects.bulk_update(cambiadas, ["datos"])


def fijar_npa(npa_pk):
    """
    Antes de modificar una NPA: deja escritas las listas en los remitos
    ya generados que la usan, si no las tienen por su cuenta.
    """

    from django.contrib.contenttypes.models import ContentType

    from apps.common.models import ConfiguracionPresupuestoPDF
    from apps.telecom.models import PresupuestoTelecom
    from apps.telecom.services.presupuesto_pdf import listas_npa

    tipo = ContentType.objects.get_for_model(PresupuestoTelecom)
    presupuestos = PresupuestoTelecom.objects.exclude(remito_numero=None).filter(
        detalles__concepto__npa=npa_pk,
    ).distinct()

    for presupuesto in presupuestos:
        config, _ = ConfiguracionPresupuestoPDF.objects.get_or_create(
            content_type=tipo, object_id=presupuesto.pk,
        )
        if "npa" not in config.datos:
            config.datos = {**config.datos, "npa": listas_npa(presupuesto)}
            config.save(update_fields=["datos"])


def npas_vigentes():
    from apps.telecom.models import NpaTelecom

    return list(NpaTelecom.objects.filter(vigente=True).order_by("tipo", "pk"))


@transaction.atomic
def guardar_diseno(datos, usuario):
    """Vale para los remitos que se generen desde ahora. {} = original."""

    _fijar_generados()

    DisenoRemito.objects.update_or_create(
        pk=CLAVE,
        defaults={
            "datos": {k: v for k, v in datos.items() if k in CAMPOS},
            "actualizado_por": usuario,
        },
    )


def pdf_muestra(datos, usuario, npas=None):
    """(bytes, nombre) de un remito de ejemplo con ese diseño."""

    from django.utils import timezone

    from apps.common.pdf import (
        BloqueRemito,
        DocumentoRemito,
        aplicar_opciones_remito,
        generar_remito_pdf,
    )
    from apps.common.presupuesto_opciones import con_firma
    from apps.telecom.services.presupuesto_pdf import NOTA_MONEDAS, _columnas, texto_npa

    documento = DocumentoRemito(
        numero="0000-00000000",
        fecha=timezone.localdate(),
        leyenda="MUESTRA – sin validez",
        bloques=[
            BloqueRemito(
                titulo="Mano de obra (ARS)",
                columnas=_columnas(),
                filas=[["1", "0001", "Ejemplo de mano de obra", "1", "1.000,00", "1.000,00"]],
                clave="mano_obra",
                detalles=["Descripción del ítem de mano de obra."],
                notas_items=["nota interna del ítem."],
                totales=[("Total ajustado", "1.000,00")],
                importes_en_letras=[("", "ARS", Decimal("1000"))],
            ),
            BloqueRemito(
                titulo="Materiales (USD)",
                columnas=_columnas(),
                filas=[["1", "0002", "Ejemplo de material", "2", "50,00", "100,00"]],
                clave="materiales",
                detalles=["Descripción del material."],
                notas_items=["nota interna del ítem."],
                totales=[("Total materiales USD", "100,00")],
                importes_en_letras=[("", "USD", Decimal("100"))],
            ),
        ],
        nota_monedas=NOTA_MONEDAS,
        notas=[texto_npa(npa) for npa in (npas_vigentes() if npas is None else npas)],
    )
    # Sin "npa": las listas del ejemplo son las vigentes.
    opciones = {
        **opciones_diseno(datos),
        "origen": "Sucursal – dirección – tipo de trabajo (WO)",
        "destino": "Razón social del cliente\nDirección\nCuit",
        "observaciones": "Observaciones del presupuesto.",
    }

    return (
        generar_remito_pdf(aplicar_opciones_remito(documento, con_firma(opciones, usuario))),
        "remito-muestra.pdf",
    )


def procesar_diseno(data, usuario):
    """
    Formulario de la pantalla (portal y admin). Devuelve
    (formulario, resultado): resultado es un PDF, "guardado",
    "restablecido" o None si hay que mostrar el formulario.
    """

    from apps.portal.forms import DisenoRemitoForm

    npas = npas_vigentes() if usuario.has_perm("telecom.change_npatelecom") else []
    form = DisenoRemitoForm(data, initial=opciones_diseno(), npas=npas)
    accion = (data or {}).get("accion")

    if accion == "restablecer":
        guardar_diseno({}, usuario)
        return form, "restablecido"

    if data is None or not form.is_valid():
        return form, None

    if accion == "vista_previa":
        return form, pdf_muestra(form.cleaned_data, usuario, form.npas_editadas() or None)

    with transaction.atomic():
        guardar_diseno(form.cleaned_data, usuario)
        for npa in form.npas_editadas(solo_cambios=True):
            npa.save()
    return form, "guardado"


MENSAJES = {
    "guardado": "Se guardó el diseño. Lo toman los remitos que se generen desde ahora.",
    "restablecido": "Se volvió al diseño original para los remitos que se generen desde ahora.",
}
