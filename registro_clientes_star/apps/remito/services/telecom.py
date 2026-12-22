"""
Registro de los remitos que genera el «Remito PDF» de Telecom.

El número lo asigna el presupuesto (apps/telecom, serie propia). Acá
queda el remito que lo representa, para verlo y seguirlo. No copia
las líneas: la ficha las lee del presupuesto, igual que el PDF.
"""

from django.utils import timezone

from apps.common.choices import EstadoRemitoChoices as Estado
from apps.common.constants import MAX_ADDRESS_LENGTH, MAX_NAME_LENGTH
from apps.remito.models import Remito, SeguimientoRemito


def _opciones(presupuesto):
    """Lo guardado en «Preparar remito», o lo sugerido."""

    from apps.common.presupuesto_opciones import cargar_opciones
    from apps.telecom.services.presupuesto_pdf import contexto_presupuesto

    return cargar_opciones(presupuesto, contexto_presupuesto(presupuesto))


def _datos(presupuesto):
    from apps.common.presupuesto_opciones import fecha_de

    referencia = presupuesto.get_tipo_trabajo_display()
    if presupuesto.codigo_wo:
        referencia += f" (WO {presupuesto.codigo_wo})"

    return {
        "fecha": fecha_de(_opciones(presupuesto)),
        "sucursal_id": presupuesto.sucursal_id,
        "domicilio_entrega": presupuesto.sitio_obra[:MAX_ADDRESS_LENGTH],
        "referencia": referencia[:MAX_NAME_LENGTH],
    }


def registrar_remito_telecom(presupuesto, usuario=None):
    """
    El remito del presupuesto ya numerado: lo crea la primera vez y
    después solo lo pone al día.
    """

    datos = _datos(presupuesto)

    remito, creado = Remito.objects.get_or_create(
        punto_venta=presupuesto.remito_punto_venta,
        numero=presupuesto.remito_numero,
        defaults={
            **datos,
            "presupuesto_telecom": presupuesto,
            "estado": Estado.EMITIDO,
            "mostrar_precios": True,
            "fecha_emision": timezone.now(),
            "usuario_emision": usuario,
        },
    )

    if (
        not creado
        and remito.presupuesto_telecom_id == presupuesto.pk
        and any(getattr(remito, campo) != valor for campo, valor in datos.items())
    ):
        Remito.objects.filter(pk=remito.pk).update(**datos)
        remito.refresh_from_db()

    return remito


def documento_telecom(remito):
    """Lo que imprime hoy el «Remito PDF» de este remito."""

    from apps.telecom.services.presupuesto_pdf import armar_documento_telecom

    presupuesto = remito.presupuesto_telecom

    return armar_documento_telecom(presupuesto, _opciones(presupuesto))


def remito_de(presupuesto):
    """El remito ya generado del presupuesto, o None."""

    if presupuesto.remito_numero is None:
        return None

    return Remito.objects.filter(
        presupuesto_telecom=presupuesto,
        punto_venta=presupuesto.remito_punto_venta,
        numero=presupuesto.remito_numero,
    ).first()


def registrar_cambios_pdf(presupuesto, usuario, anteriores, nuevas):
    """
    Se guardó «Preparar remito»: pone al día la fecha del remito y
    deja en el seguimiento qué se cambió.
    """

    from apps.common.presupuesto_opciones import PreparacionPresupuestoForm

    remito = remito_de(presupuesto)
    if remito is None:
        return

    registrar_remito_telecom(presupuesto, usuario)

    def normal(valor):
        # El navegador manda los renglones con \r\n.
        return valor.replace("\r\n", "\n").strip() if isinstance(valor, str) else valor

    cambios = [
        str(campo.label)
        for nombre, campo in PreparacionPresupuestoForm().fields.items()
        if normal(anteriores.get(nombre)) != normal(nuevas.get(nombre))
    ]
    if cambios:
        SeguimientoRemito.objects.create(
            remito=remito, usuario=usuario,
            comentario=f"Se modificó el remito: {'; '.join(cambios)}.",
        )
