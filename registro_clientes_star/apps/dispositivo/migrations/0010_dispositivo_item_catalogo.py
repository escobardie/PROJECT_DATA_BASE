"""
Unificación del catálogo: cada Dispositivo pasa a tener su
ItemCatalogo (tipo DISPOSITIVO), que guarda precio y costo.

1. Agrega Dispositivo.item_catalogo (temporalmente opcional).
2. Crea un ítem por dispositivo copiando precio_mercado y costo,
   en la categoría "Dispositivos".
3. Quita precio_mercado y costo de Dispositivo.
4. Hace obligatorio item_catalogo.
"""

import django.db.models.deletion
from django.db import migrations, models

CATEGORIA_NOMBRE = "Dispositivos"


def _codigo(prefijo, pk):
    return f"{prefijo}-{str(pk).zfill(6)}"


def crear_items(apps, schema_editor):
    Dispositivo = apps.get_model("dispositivo", "Dispositivo")
    ItemCatalogo = apps.get_model("catalogo", "ItemCatalogo")
    CategoriaCatalogo = apps.get_model("catalogo", "CategoriaCatalogo")

    if not Dispositivo.objects.exists():
        return

    categoria = CategoriaCatalogo.objects.filter(nombre=CATEGORIA_NOMBRE).first()
    if categoria is None:
        categoria = CategoriaCatalogo.objects.create(
            codigo="TMP-CATEGORIA",
            nombre=CATEGORIA_NOMBRE,
            descripcion="Ítems vendibles de tipo Dispositivo (fichas técnicas en Dispositivos).",
        )
        categoria.codigo = _codigo("CTC", categoria.pk)
        categoria.save(update_fields=["codigo"])

    usados = set(
        ItemCatalogo.objects.filter(categoria=categoria).values_list("nombre", flat=True)
    )

    for disp in Dispositivo.objects.select_related("modelo").order_by("pk"):
        nombre = disp.nombre_comercial
        if nombre in usados:
            nombre = f"{nombre} ({disp.modelo.nombre})"
        if nombre in usados:
            nombre = f"{nombre} [{disp.codigo}]"
        usados.add(nombre)

        item = ItemCatalogo.objects.create(
            codigo=f"TMP-{disp.pk}",
            categoria=categoria,
            tipo="DISPOSITIVO",
            nombre=nombre[:150],
            descripcion=disp.descripcion or "",
            unidad="UN",
            costo=disp.costo,
            precio_venta=disp.precio_mercado,
            controla_stock=False,
            orden=disp.orden,
            is_active=disp.is_active,
        )
        item.codigo = _codigo("ITC", item.pk)
        item.save(update_fields=["codigo"])

        disp.item_catalogo_id = item.pk
        disp.save(update_fields=["item_catalogo"])


def restaurar_precios(apps, schema_editor):
    """Reversa: devuelve precio y costo al dispositivo y borra los ítems creados."""
    Dispositivo = apps.get_model("dispositivo", "Dispositivo")
    ItemCatalogo = apps.get_model("catalogo", "ItemCatalogo")
    ids = []
    for disp in Dispositivo.objects.exclude(item_catalogo__isnull=True).select_related("item_catalogo"):
        disp.precio_mercado = disp.item_catalogo.precio_venta
        disp.costo = disp.item_catalogo.costo
        ids.append(disp.item_catalogo_id)
        disp.item_catalogo = None
        disp.save(update_fields=["precio_mercado", "costo", "item_catalogo"])
    ItemCatalogo.objects.filter(pk__in=ids, proyecto_detalles__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("catalogo", "0002_itemcatalogo_tipo_dispositivo"),
        ("dispositivo", "0009_remove_tipodispositivo_unique_tipo_dispositivo_nombre_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="dispositivo",
            name="item_catalogo",
            field=models.OneToOneField(
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="dispositivo",
                to="catalogo.itemcatalogo",
                verbose_name="Ítem de catálogo",
            ),
        ),
        migrations.RunPython(crear_items, restaurar_precios),
        migrations.RemoveField(model_name="dispositivo", name="precio_mercado"),
        migrations.RemoveField(model_name="dispositivo", name="costo"),
        migrations.AlterField(
            model_name="dispositivo",
            name="item_catalogo",
            field=models.OneToOneField(
                help_text="Ítem vendible (tipo Dispositivo) que define el precio y el costo de este dispositivo.",
                limit_choices_to={"tipo": "DISPOSITIVO"},
                on_delete=django.db.models.deletion.PROTECT,
                related_name="dispositivo",
                to="catalogo.itemcatalogo",
                verbose_name="Ítem de catálogo",
            ),
        ),
    ]
