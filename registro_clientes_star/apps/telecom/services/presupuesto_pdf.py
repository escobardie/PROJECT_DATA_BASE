"""
Presupuesto Telecom en PDF, con carácter de remito.

Arriba: la empresa y "Remito N° 0001-00011318" con la fecha y los
datos fiscales; debajo, el origen (sucursal, dirección, tipo de
trabajo y WO) y el destino (el cliente Telecom).

El cuerpo son dos bloques separados: la mano de obra, cotizada en
pesos y ajustada por el factor de la zona y el recargo, y los
materiales, cotizados en dólares. Cada bloque cierra con su total.
No lleva aclaraciones comerciales.

El número de remito se asigna la primera vez que se genera el PDF
(ver asignar_numero_remito) y queda fijo.
"""

from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.text import slugify

from apps.common.choices import TipoConceptoTelecomChoices
from apps.common.pdf import (
    BloqueRemito,
    Columna,
    DocumentoRemito,
    aplicar_opciones_remito,
    formatear_cantidad,
    formatear_importe,
    generar_remito_pdf,
)
from apps.common.presupuesto_cliente import calle, localidad, nombre_cliente, sitio
from apps.common.presupuesto_opciones import opciones_por_defecto

CERO = Decimal("0")
UNO = Decimal("1")

NOTA_MONEDAS = (
    "La mano de obra se cotiza en pesos argentinos. "
    "Los materiales se cotizan en dólares estadounidenses."
)


def _factor(valor):
    return formatear_importe(valor or UNO)


def leyenda_zona(presupuesto):
    """ "Zona Chaco (NEA) – ciudad cabecera Resistencia" """

    zona = presupuesto.zona if presupuesto.zona_id else None
    if zona is None:
        return "Sin zona"

    texto = f"Zona {zona.provincia}"
    if zona.region:
        texto += f" ({zona.region})"
    if zona.ciudad_cabecera:
        texto += f" – ciudad cabecera {zona.ciudad_cabecera}"

    return texto


def leyenda_recargo(presupuesto):
    """ "Instalación nocturna (+50 km)", o "Sin recargo". """

    if not presupuesto.recargo_id:
        return "Sin recargo (valor base del catálogo)"

    return presupuesto.recargo.get_tipo_display()


# ======================================================
# NÚMERO DE REMITO
# ======================================================

def asignar_numero_remito(presupuesto):
    """
    Le da al presupuesto el próximo número de remito del punto de
    venta configurado, si todavía no tiene. Devuelve "0001-00011318".
    """

    if presupuesto.remito_numero is not None:
        return presupuesto.remito

    from apps.telecom.models import PresupuestoTelecom

    punto_venta = settings.TELECOM_REMITO_PUNTO_VENTA
    inicial = settings.TELECOM_REMITO_NUMERO_INICIAL

    for _ in range(5):
        try:
            with transaction.atomic():
                actual = (
                    PresupuestoTelecom.objects
                    .select_for_update()
                    .filter(pk=presupuesto.pk)
                    .values_list("remito_punto_venta", "remito_numero")
                    .first()
                )
                if actual and actual[1] is not None:
                    # Otro pedido lo numeró mientras tanto.
                    presupuesto.remito_punto_venta, presupuesto.remito_numero = actual
                    return presupuesto.remito

                ultimo = (
                    PresupuestoTelecom.objects
                    .filter(remito_punto_venta=punto_venta)
                    .aggregate(ultimo=Max("remito_numero"))["ultimo"]
                ) or 0

                PresupuestoTelecom.objects.filter(pk=presupuesto.pk).update(
                    remito_punto_venta=punto_venta,
                    remito_numero=max(ultimo + 1, inicial),
                )
                presupuesto.remito_punto_venta = punto_venta
                presupuesto.remito_numero = max(ultimo + 1, inicial)

            return presupuesto.remito
        except IntegrityError:
            # Dos remitos pidieron el mismo número: se reintenta.
            continue

    raise RuntimeError("No se pudo asignar el número de remito.")


# ======================================================
# TEXTOS
# ======================================================

def _origen(presupuesto):
    """ "Sucursal – dirección – Instalación (WO 12345)" """

    trabajo = presupuesto.get_tipo_trabajo_display()
    if presupuesto.codigo_wo:
        trabajo = f"{trabajo} (WO {presupuesto.codigo_wo})"

    partes = [
        presupuesto.sucursal.nombre,
        sitio(presupuesto.sitio_obra, presupuesto.sucursal).rstrip("."),
        trabajo,
    ]

    return " – ".join(p for p in partes if p)


def _destino(cliente):
    """Razón social, dirección y CUIT del cliente, un dato por renglón."""

    lugar = " - ".join(
        p for p in (calle(cliente), cliente.ciudad or localidad(cliente)) if p
    )

    return "\n".join(
        l for l in (
            nombre_cliente(cliente),
            lugar,
            f"Cuit: {cliente.cuit}" if cliente.cuit else "",
        ) if l
    )


def texto_npa(npa) -> str:
    """ "NPA Nro 7600035323: Mano de obra." """

    return f"NPA Nro {npa.numero}: {npa.descripcion or npa.get_tipo_display()}."


def listas_npa(presupuesto) -> str:
    """Las NPA de los ítems del presupuesto, una por renglón."""

    from apps.telecom.models import NpaTelecom

    npas = NpaTelecom.objects.filter(
        items__in=presupuesto.detalles.values("concepto"),
    ).distinct().order_by("tipo", "pk")

    return "\n".join(texto_npa(npa) for npa in npas)


def contexto_presupuesto(presupuesto) -> dict:
    """
    Textos sugeridos para "Preparar remito".
    """

    from apps.remito.services.diseno import datos_diseno

    return {
        "fecha": presupuesto.fecha_solicitud or timezone.localdate(),
        "titulo": presupuesto.get_tipo_trabajo_display(),
        "origen": _origen(presupuesto),
        "destino": _destino(presupuesto.sucursal.cuenta_cliente),
        "observaciones": presupuesto.observaciones or "",
        "npa": listas_npa(presupuesto),
        "base": datos_diseno(),
        "moneda": "pesos argentinos (mano de obra) y dólares estadounidenses (materiales)",
    }


# ======================================================
# DOCUMENTO
# ======================================================

def _columnas():
    return [
        Columna("#", 0.5, numerica=True),
        Columna("Cód. NPA", 1.3),
        Columna("Concepto", 5.0),
        Columna("Cant.", 1.0, numerica=True),
        Columna("P. unitario", 1.6, numerica=True, es_precio=True),
        Columna("Importe", 1.7, numerica=True, es_precio=True),
    ]


def armar_documento_telecom(presupuesto, opciones=None) -> DocumentoRemito:
    detalles = list(
        presupuesto.detalles.select_related("concepto__npa").order_by("tipo", "pk")
    )

    filas = {"mano_obra": [], "materiales": []}
    # Salen debajo de cada ítem sólo si se tildan sus opciones.
    descripciones = {"mano_obra": [], "materiales": []}
    notas_items = {"mano_obra": [], "materiales": []}
    mano_obra = materiales = CERO
    npas = {}

    for d in detalles:
        # La moneda la define el tipo (regla de ConceptoTelecom), así
        # no dependemos de valores viejos guardados en la línea.
        es_mano_obra = d.tipo == TipoConceptoTelecomChoices.MANO_DE_OBRA
        clave = "mano_obra" if es_mano_obra else "materiales"
        grupo = filas[clave]
        descripciones[clave].append(d.concepto.descripcion if d.concepto_id else "")
        notas_items[clave].append(d.nota)
        grupo.append([
            str(len(grupo) + 1),
            d.codigo_npa or (d.concepto.codigo_npa if d.concepto_id else ""),
            d.nombre_concepto or (d.concepto.nombre if d.concepto_id else ""),
            formatear_cantidad(d.cantidad),
            formatear_importe(d.precio_unitario),
            formatear_importe(d.subtotal),
        ])

        if d.concepto_id:
            npas[d.concepto.npa.numero] = d.concepto.npa

        if es_mano_obra:
            mano_obra += d.subtotal or CERO
        else:
            materiales += d.subtotal or CERO

    factor_zona = presupuesto.factor_multiplicador_zona or UNO
    factor_recargo = presupuesto.factor_recargo or UNO
    mano_obra_ajustada = mano_obra * factor_zona * factor_recargo

    # Igual que el resumen de la ficha: los factores van siempre,
    # aunque valgan 1.
    totales_mano_obra = [
        ("Subtotal", formatear_importe(mano_obra)),
        (f"Factor de zona\n{leyenda_zona(presupuesto)}", f"× {_factor(factor_zona)}"),
        (f"Factor de recargo\n{leyenda_recargo(presupuesto)}", f"× {_factor(factor_recargo)}"),
        ("Total ajustado", formatear_importe(mano_obra_ajustada)),
    ]

    bloques = [
        BloqueRemito(
            titulo="Mano de obra (ARS)",
            columnas=_columnas(),
            filas=filas["mano_obra"],
            clave="mano_obra",
            detalles=descripciones["mano_obra"],
            notas_items=notas_items["mano_obra"],
            totales=totales_mano_obra,
            importes_en_letras=[("", "ARS", mano_obra_ajustada)],
        ),
        BloqueRemito(
            titulo="Materiales (USD)",
            columnas=_columnas(),
            filas=filas["materiales"],
            clave="materiales",
            detalles=descripciones["materiales"],
            notas_items=notas_items["materiales"],
            totales=[("Total materiales USD", formatear_importe(materiales))],
            importes_en_letras=[("", "USD", materiales)],
        ),
    ]

    numero = presupuesto.remito or "—"

    documento = DocumentoRemito(
        numero=numero,
        fecha=timezone.localdate(),
        bloques=bloques,
        nota_monedas=NOTA_MONEDAS,
        notas=[texto_npa(npa) for npa in sorted(npas.values(), key=lambda npa: npa.tipo)],
        nombre_archivo=(
            f"remito-{numero}.pdf" if presupuesto.remito
            else f"remito-{slugify(presupuesto.codigo)}.pdf"
        ),
    )

    if opciones is None:
        opciones = opciones_por_defecto(contexto_presupuesto(presupuesto))

    return aplicar_opciones_remito(documento, opciones)


def generar_pdf_telecom(presupuesto, opciones=None):
    """
    Devuelve (bytes del PDF, nombre de archivo sugerido). Numera el
    remito si todavía no tiene número y lo deja en la app Remitos.
    """

    from apps.remito.services.telecom import registrar_remito_telecom

    asignar_numero_remito(presupuesto)
    registrar_remito_telecom(presupuesto, (opciones or {}).get("_usuario"))
    documento = armar_documento_telecom(presupuesto, opciones)

    return generar_remito_pdf(documento), documento.nombre_archivo
