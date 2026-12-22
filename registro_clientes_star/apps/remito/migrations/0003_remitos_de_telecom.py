"""Pasa a Remitos los que el «Remito PDF» de Telecom ya había numerado."""

from django.db import migrations

from apps.common.constants import MAX_ADDRESS_LENGTH, MAX_NAME_LENGTH, REMITO_CODE_PREFIX
from apps.common.choices import TipoTrabajoTelecomChoices
from apps.common.code_generator import generate_code


def registrar(apps, schema_editor):
    Presupuesto = apps.get_model("telecom", "PresupuestoTelecom")
    Remito = apps.get_model("remito", "Remito")
    trabajos = dict(TipoTrabajoTelecomChoices.choices)

    numerados = Presupuesto.objects.exclude(remito_numero=None).order_by(
        "remito_punto_venta", "remito_numero",
    )

    for p in numerados:
        if Remito.objects.filter(
            punto_venta=p.remito_punto_venta, numero=p.remito_numero,
        ).exists():
            continue

        referencia = str(trabajos.get(p.tipo_trabajo, p.tipo_trabajo))
        if p.codigo_wo:
            referencia += f" (WO {p.codigo_wo})"

        # Sin fecha_emision ni usuario: no quedó registrado quién lo generó.
        remito = Remito.objects.create(
            presupuesto_telecom=p,
            sucursal_id=p.sucursal_id,
            punto_venta=p.remito_punto_venta,
            numero=p.remito_numero,
            estado="EMITIDO",
            mostrar_precios=True,
            domicilio_entrega=p.sitio_obra[:MAX_ADDRESS_LENGTH],
            referencia=referencia[:MAX_NAME_LENGTH],
        )
        remito.codigo = generate_code(REMITO_CODE_PREFIX, remito.pk)
        remito.save(update_fields=["codigo"])


class Migration(migrations.Migration):

    dependencies = [
        ("remito", "0002_seguimiento"),
        ("telecom", "0016_nota_interna_del_item"),
    ]

    operations = [migrations.RunPython(registrar, migrations.RunPython.noop)]
