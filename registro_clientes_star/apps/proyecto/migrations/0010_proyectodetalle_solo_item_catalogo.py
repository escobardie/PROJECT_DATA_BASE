"""
Los detalles de proyecto apuntan sólo a un ítem de catálogo.
Los que apuntaban a un Dispositivo pasan a su ítem (creado en
dispositivo.0010) y se quita el campo dispositivo.
"""

import django.db.models.deletion
from django.db import migrations, models


def detalle_a_item(apps, schema_editor):
    ProyectoDetalle = apps.get_model("proyecto", "ProyectoDetalle")
    for det in ProyectoDetalle.objects.filter(dispositivo__isnull=False).select_related("dispositivo"):
        det.item_catalogo_id = det.dispositivo.item_catalogo_id
        det.tipo = "DISPOSITIVO"
        det.save(update_fields=["item_catalogo", "tipo"])


def item_a_detalle(apps, schema_editor):
    ProyectoDetalle = apps.get_model("proyecto", "ProyectoDetalle")
    for det in ProyectoDetalle.objects.filter(item_catalogo__dispositivo__isnull=False).select_related("item_catalogo__dispositivo"):
        det.dispositivo_id = det.item_catalogo.dispositivo.pk
        det.item_catalogo = None
        det.save(update_fields=["dispositivo", "item_catalogo"])


class Migration(migrations.Migration):

    dependencies = [
        ("proyecto", "0009_proyectoarchivo_drive_file_id_and_more"),
        ("dispositivo", "0010_dispositivo_item_catalogo"),
    ]

    operations = [
        migrations.RunPython(detalle_a_item, item_a_detalle),
        migrations.RemoveField(model_name="proyectodetalle", name="dispositivo"),
        migrations.AlterField(
            model_name="proyectodetalle",
            name="item_catalogo",
            field=models.ForeignKey(
                help_text="Dispositivo, material, insumo, mano de obra, servicio, licencia o viático del detalle.",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="proyecto_detalles",
                to="catalogo.itemcatalogo",
                verbose_name="Ítem de catálogo",
            ),
        ),
    ]
